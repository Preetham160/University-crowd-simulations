"""Scenario 6a — Class change: everyone moving between two periods at the same time (JuPedSim).

Takes the normal-day plan (same synthetic people, same timetable) and simulates, in JuPedSim,
every trip that starts in the window before a period begins:
  1. Leaving the room: walk to the stair + stairs down (indoor ASSUMPTIONS from evacuation:),
     then out through one of the building's doors. Each door passes at most
     specific_flow * width persons/s, so queues form when a whole block empties at the bell.
  2. Outdoors: JuPedSim Collision Free Speed Model on the open campus to the destination
     (next class block, food point, lawn, library...). JuPedSim routes the geometric shortest
     path over open ground, so people cut across lawns (OSM paths are not enforced).
  3. Entering: stairs up to the new room.

Measured: door queues/waits, path density + hotspots, who reaches class after it starts (each
block's start includes its department offset), occupancy per building, and an ESTIMATED average
corridor density (people walking indoors / assumed corridor area) — information only, never a flag.
"""
import math
import random
import time
from dataclasses import dataclass, field

import jupedsim as jps
import numpy as np
from shapely.geometry import Point

from campustwin.agents.population import CLASS, PURPOSES, WORK, hm
from campustwin.agents.state import states_at
from campustwin.metrics.density import DensityGrid
from campustwin.timing import PH, live, progress as report_pct
from campustwin.peds.common import building_doors, door_lanes, free_spot, gate_openings, inside, occupied, walkable_area, door_width

SENTINEL = -32768


@dataclass
class Door:
    building: int
    xy: tuple
    spawn: tuple
    flow: float                                   # persons per second
    queue: list = field(default_factory=list)     # [(ready_t, trip_idx)]
    next_free: float = 0.0
    max_queue: int = 0
    max_wait: float = 0.0
    waits: list = field(default_factory=list)
    lanes: list = field(default_factory=list)     # release spots across the door width (door_lanes)


def run_class_change(campus: dict, replay: dict, a: dict, period: int, n_agents: int,
                     seed: int = 4, progress=print) -> dict:
    ev, cc, thr = a["evacuation"], a["class_change"], a["density_thresholds"]
    rng = random.Random(seed)
    gates = gate_openings(campus)
    area = walkable_area(campus, gates)
    inner = area.buffer(-0.4)
    radius, clearance = ev["agent_radius_m"], 2 * ev["agent_radius_m"] + 0.1
    places, paths = replay["places"], replay["paths"]
    bidx = {b["id"]: i for i, b in enumerate(campus["buildings"])}
    building_of = [bidx.get(p["id"]) if not p["open"] else None for p in places]

    periods = [(hm(s), hm(e)) for s, e in a["timetable"]["periods"]]
    t_class = periods[period - 1][0]                 # the bell; departments may start later (offsets)
    offs = a["timetable"].get("department_offset_min") or {}
    off_s = [int(offs.get(p["name"], 0) * 60) for p in places]
    w0 = t_class + min(off_s) - cc["window_before_s"]
    w1 = t_class + max(off_s) + cc["window_after_s"]

    # ----- trips in the window (taken from the normal-day plan) -----
    ag, tr = replay["agents"], replay["trips"]
    trips = []                                    # (agent, depart, from_place, to_place, purpose, speed, path_len)
    for i in range(min(n_agents, replay["meta"]["agents"])):
        here = ag["origin"][i]
        for k in range(ag["start"][i], ag["start"][i + 1]):
            depart, pid, dest, purpose = tr[k * 4: k * 4 + 4]
            if w0 <= depart <= w1:
                trips.append((i, depart, here, dest, purpose, ag["speed"][i], paths[pid]["len"]))
            here = dest
    n = len(trips)
    if n == 0:
        raise ValueError(f"no trips between {hhmm(w0)} and {hhmm(w1)}")

    # ----- building doors -----
    doors: list[Door] = []
    b_doors: dict[int, list[int]] = {}
    for pi, p in enumerate(places):
        bi = building_of[pi]
        if bi is None:
            continue
        for dxy, sxy in building_doors(campus["buildings"][bi], p["xy"], inner, ev):
            b_doors.setdefault(bi, []).append(len(doors))
            w = door_width(campus["buildings"][bi], ev)
            doors.append(Door(bi, dxy, sxy, ev["specific_flow_p_per_m_s"] * w,
                              lanes=door_lanes(campus["buildings"][bi], dxy, sxy, inner, w, clearance)))

    def indoor_s(bi, v):
        """Walk to/from the stair + stairs for a random storey of building bi (0 if not a building)."""
        if bi is None:
            return 0.0
        storey = rng.randrange(campus["buildings"][bi]["levels"])
        return ev["internal_walk_m"] / v + storey * ev["stair_time_per_storey_s"]

    def place_xy(pi):
        return inside(inner, places[pi]["xy"])

    # ----- destinations: one JuPedSim exit stage per (place, door) -----
    sim = jps.Simulation(model=jps.CollisionFreeSpeedModel(), geometry=area, dt=ev["dt_s"])
    stage_cache = {}

    def dest_stage(pi, from_xy):
        bi = building_of[pi]
        if bi is not None:   # enter through the door closest to where you come from
            d = min(b_doors[bi], key=lambda k: math.dist(doors[k].spawn, from_xy))
            key, xy, r = (pi, d), doors[d].spawn, 1.5
        else:
            p = places[pi]
            r = min(10.0, p.get("radius", 8) * 0.5) if p["kind"] == "lawn" else 3.0
            key, xy = (pi, -1), place_xy(pi)
        if key not in stage_cache:
            poly = Point(xy).buffer(r, 12).intersection(inner).convex_hull
            stage = sim.add_exit_stage(poly)
            stage_cache[key] = (stage, sim.add_journey(jps.JourneyDescription([stage])))
        return stage_cache[key]

    # who leaves through which door / spawns where
    ready = [0.0] * n                    # time at the building door (or at the open place)
    indoor_in = [0.0] * n                # stairs up at the destination
    door_of = [-1] * n
    open_pending = []                    # trips starting at an open place: [ready, trip]
    for t, (i, depart, src, dst, purpose, v, plen) in enumerate(trips):
        ready[t] = depart + indoor_s(building_of[src], v)
        indoor_in[t] = indoor_s(building_of[dst], v)
        bi = building_of[src]
        if bi is not None:
            # door that gets you out soonest, plus the extra walk from it towards your destination
            goal = places[dst]["xy"]
            best = min(b_doors[bi], key=lambda k: max(ready[t], doors[k].next_free) +
                       math.dist(doors[k].spawn, goal) / v)
            doors[best].next_free = max(ready[t], doors[best].next_free) + 1 / doors[best].flow
            doors[best].queue.append((ready[t], t))
            door_of[t] = best
        else:
            open_pending.append((ready[t], t))
    for d in doors:
        d.queue.sort()
        d.next_free = 0.0                 # was only used to spread people over doors
    open_pending.sort()

    # ----- simulate -----
    x0, y0, x1, y1 = area.bounds
    grid = DensityGrid((x0, y0, x1, y1), ev["density_cell_m"])
    t0 = min(ready) - 1
    rec = max(1, round(cc["record_every_s"] / ev["dt_s"]))
    frames, series = [], {"t": [], "walking": [], "waiting": [], "path_max_density": []}
    out_t, arrive_t = [None] * n, [None] * n
    jps_to_trip = {}
    op, waiting_open = 0, []
    wall0, step, n_arrived = time.time(), 0, 0
    PH.lap("setup (trips, doors, geometry, JuPedSim build)")

    def add(t, xy):
        i, depart, src, dst, purpose, v, plen = trips[t]
        stage, journey = dest_stage(dst, xy)
        aid = sim.add_agent(jps.CollisionFreeSpeedModelAgentParameters(
            journey_id=journey, stage_id=stage, position=xy, desired_speed=v, radius=radius,
            time_gap=a["walking_speed"].get("time_gap_s", 1.0)))
        jps_to_trip[aid] = t
        out_t[t] = round(T, 1)

    while True:
        T = t0 + sim.elapsed_time()
        # building doors: release the queue head when the flow allows and the step outside is free
        queued = 0
        for d in doors:
            while d.queue and d.queue[0][0] <= T and T >= d.next_free:
                lane = next((q for q in d.lanes if not occupied(sim, q, clearance)), None)
                if lane is None:
                    break                                        # every spot outside the door is taken
                r_t, t = d.queue.pop(0)
                add(t, lane)
                d.waits.append(T - r_t)
                d.max_wait = max(d.max_wait, T - r_t)
                d.next_free = T + 1 / d.flow
            waiting = sum(1 for r_t, _ in d.queue if r_t <= T)
            d.max_queue = max(d.max_queue, waiting)
            queued += waiting
        # open places (lawns, food points): step in wherever there is room
        while op < len(open_pending) and open_pending[op][0] <= T:
            waiting_open.append(open_pending[op][1]); op += 1
        still = []
        for t in waiting_open:
            spot = free_spot(sim, inner, place_xy(trips[t][2]), clearance, max_r=6)
            if spot is None:
                still.append(t)
            else:
                add(t, spot)
        waiting_open = still
        PH.lap("door queues + spawning (free_spot, add_agent)")

        sim.iterate()
        PH.lap("JuPedSim iterate")
        step += 1
        for aid in sim.removed_agents():
            t = jps_to_trip[aid]
            arrive_t[t] = round(t0 + sim.elapsed_time(), 1)
            n_arrived += 1
        if step % rec == 0:
            frame = np.full((n, 2), SENTINEL, dtype=np.int16)
            pos = []
            for a_ in sim.agents():
                x, y = a_.position
                frame[jps_to_trip[a_.id]] = (round(x * 10), round(y * 10))
                pos.append((x, y))
            frames.append(frame)
            PH.lap("read positions -> frames")
            Tn = t0 + sim.elapsed_time()
            d = grid.density(np.array(pos) if pos else np.zeros((0, 2)))
            series["t"].append(round(Tn, 1))
            series["walking"].append(len(pos))
            series["waiting"].append(queued + len(waiting_open))
            series["path_max_density"].append(round(grid.update_peak(d, Tn), 2))
            PH.lap("density grid")
            report_pct(100 * n_arrived / max(1, n), "people walking between buildings")
            live(Tn, lambda: pos, {"arrived": n_arrived, "total": n, "walking": len(pos),
                                   "max_density": series["path_max_density"][-1]})
            if step % (rec * 120) == 0:
                progress(f"  {hhmm(Tn)}  walking {len(pos):4d}  queued at doors {queued:4d}  "
                         f"arrived {sum(1 for x in arrive_t if x):5d}/{n}  ({time.time() - wall0:.0f}s wall)")
        done = op >= len(open_pending) and not waiting_open and all(not d.queue for d in doors)
        if (done and sim.agent_count() == 0) or sim.elapsed_time() > cc["max_duration_s"]:
            break

    # ----- metrics -----
    level = lambda x: "danger" if x >= thr["danger"] else "warn" if x >= thr["warn"] else "ok"
    to_class = [t for t in range(n) if trips[t][4] in (CLASS, WORK) and places[trips[t][3]]["kind"] == "academic"]
    in_room = [None if arrive_t[t] is None else arrive_t[t] + indoor_in[t] for t in range(n)]
    starts = [t_class + off_s[trips[t][3]] for t in range(n)]           # class start in the destination block
    # crowding delay = door queue wait + (time walking outdoors - distance actually walked / free speed)
    F = np.stack(frames).astype(np.float32) / 10 if frames else np.zeros((0, n, 2), np.float32)
    ok = F[..., 0] != SENTINEL / 10
    step_len = np.linalg.norm(F[1:] - F[:-1], axis=2) * (ok[1:] & ok[:-1])
    walked = step_len.sum(axis=0) if len(F) > 1 else np.zeros(n)
    delay = [0.0] * n
    for t in range(n):
        if arrive_t[t] is not None and out_t[t] is not None:
            outdoor = arrive_t[t] - out_t[t]
            delay[t] = float(max(0.0, out_t[t] - ready[t]) + max(0.0, outdoor - walked[t] / trips[t][5] - 2 * cc["record_every_s"]))
    late = {t for t in to_class if in_room[t] is None or in_room[t] > starts[t]}
    late_crowd = {t for t in late if in_room[t] is not None and in_room[t] - delay[t] <= starts[t]}

    # ----- occupancy per building + ESTIMATED average corridor density (no floor plans) -----
    # inside = present at the start - left through a door + came in through a door;
    # in corridors = walking indoors (room -> door incl. door queue, door -> room).
    times = np.array(series["t"]) if series["t"] else np.zeros(1)
    nb = len(campus["buildings"])
    occ0 = np.zeros(nb)
    for st in states_at(replay, int(t0), min(n_agents, replay["meta"]["agents"])):
        if st.where == "building" and building_of[st.place] is not None:
            occ0[building_of[st.place]] += 1
    occ = np.tile(occ0[:, None], (1, len(times)))
    corr = np.zeros((nb, len(times)))
    idx = lambda x: int(np.searchsorted(times, x))
    for t in range(n):
        src_b, dst_b = building_of[trips[t][2]], building_of[trips[t][3]]
        if src_b is not None:
            # people already counted at t0 leave the room count when they step out
            out_i = idx(out_t[t]) if out_t[t] is not None else len(times)
            occ[src_b, out_i:] -= 1
            corr[src_b, idx(trips[t][1]):out_i] += 1
        if dst_b is not None and arrive_t[t] is not None:
            occ[dst_b, idx(arrive_t[t]):] += 1
            corr[dst_b, idx(arrive_t[t]):idx(in_room[t])] += 1
    frac = a["corridors"]["area_fraction_of_floor"]
    corr_area = np.array([max(1.0, b["area_m2"] * b["levels"] * frac) for b in campus["buildings"]])
    corr_d = corr / corr_area[:, None]
    all_waits = [w for d in doors for w in d.waits]
    hot = grid.hotspots(thr["warn"] * 0.5)
    named = campus["buildings"]
    for h in hot:
        h["near"] = min(named, key=lambda b: math.dist(h["xy"], b["center"]))["name"]
        h["level"] = level(h["peak"])
    b_out = []
    for bi, ks in b_doors.items():
        ds = [doors[k] for k in ks]
        out_n = sum(len(d.waits) for d in ds)
        in_n = sum(1 for t in range(n) if building_of[trips[t][3]] == bi)
        if not out_n and not in_n:
            continue
        b_out.append({"name": campus["buildings"][bi]["name"], "id": campus["buildings"][bi]["id"], "index": bi,
                      "offset_min": off_s[next(k for k, x in enumerate(building_of) if x == bi)] // 60,
                      "corridor_area_m2": round(float(corr_area[bi])),
                      "corridor_peak_est": round(float(corr_d[bi].max()), 3),
                      "occupancy": [int(x) for x in occ[bi]], "corridor": [int(x) for x in corr[bi]],
                      "xy": campus["buildings"][bi]["center"], "out": out_n, "in": in_n, "doors": len(ds),
                      "max_queue": max(d.max_queue for d in ds), "max_wait_s": round(max(d.max_wait for d in ds), 1),
                      "mean_wait_s": round(sum(sum(d.waits) for d in ds) / out_n, 1) if out_n else 0})
    b_out.sort(key=lambda b: -b["max_wait_s"])
    path_peak = max(series["path_max_density"], default=0)
    done_t = [x for x in arrive_t if x is not None]
    metrics = {
        "period": period, "class_start": hhmm(t_class), "window": [hhmm(w0), hhmm(w1)],
        "staggered": any(off_s),
        "trips": n, "people": len({tr_[0] for tr_ in trips}), "to_class": len(to_class),
        "late": len(late), "late_due_to_crowding": len(late_crowd),
        "crowding_delay_mean_s": round(sum(delay) / n, 1),
        "crowding_delay_p90_s": round(sorted(delay)[int(0.9 * (n - 1))], 1),
        "door_wait_mean_s": round(sum(all_waits) / len(all_waits), 1) if all_waits else 0,
        "door_wait_p90_s": round(sorted(all_waits)[int(0.9 * (len(all_waits) - 1))], 1) if all_waits else 0,
        "door_wait_max_s": round(max(all_waits), 1) if all_waits else 0,
        "corridor_peak_est": round(float(corr_d.max()), 3),
        "corridor_peak_where": campus["buildings"][int(corr_d.max(axis=1).argmax())]["name"],
        "peak_walking": max(series["walking"], default=0),
        "path_peak_density": path_peak, "path_level": level(path_peak),
        "all_arrived": hhmm(max(done_t)) if done_t else None,
        "not_arrived": n - len(done_t),
        "sim_wall_s": round(time.time() - wall0, 1),
    }
    return {
        "metrics": metrics, "buildings": b_out, "hotspots": hot, "series": series,
        "frames": np.stack(frames) if frames else np.zeros((0, n, 2), dtype=np.int16),
        "segments": [{"kind": "change", "t0": round(t0 + rec * ev["dt_s"], 1), "dt": cc["record_every_s"],
                      "f0": 0, "n": len(frames)}],
        "doors": [{"building": campus["buildings"][d.building]["name"], "xy": list(d.xy), "max_queue": d.max_queue,
                   "max_wait_s": round(d.max_wait, 1), "passed": len(d.waits)} for d in doors if d.waits],
        "agents": {"depart": [tr_[1] for tr_ in trips], "purpose": [tr_[4] for tr_ in trips],
                   "to": [trips[t][3] for t in range(n)], "out": out_t, "arrive": arrive_t,
                   "late": [int(t in late) for t in range(n)]},
        "purposes": PURPOSES,
        "density": {"x0": round(x0, 2), "y0": round(y0, 2), "cell": grid.cell, "nx": grid.nx, "ny": grid.ny,
                    "peak": grid.sparse_peak()},
        "time": {"class_start": t_class, "first": round(t0), "last": round(max(done_t) if done_t else w1),
                 "bell": periods[period - 2][1] if period > 1 else w0},
    }


def hhmm(t: float) -> str:
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}"
