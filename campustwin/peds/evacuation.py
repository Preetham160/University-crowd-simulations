"""Scenario 6 — Emergency evacuation to assembly points (JuPedSim).

Two coupled parts:
  1. Indoor egress (no floor plans yet): each occupant gets a ready time
        alarm + pre-movement + internal walk + stair descent (storey * time per storey)
     and leaves through one of the building's exit doors. Each door passes at most
     specific_flow * width persons per second, and only when the spot outside is free,
     so door queues form naturally.
  2. Outdoor movement: released people are simulated in JuPedSim (Collision Free Speed
     Model) on the open campus ground (campus minus buildings) to the nearest assembly point.

Everything indoors is a labelled ASSUMPTION until REVA floor plans / drill data exist.
"""
import math
import random
import time
from dataclasses import dataclass, field

import jupedsim as jps
import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import nearest_points, unary_union

from campustwin.agents.state import states_at
from campustwin.metrics.density import DensityGrid

SENTINEL = -32768   # "not on the outdoor map" marker in the Int16 trajectory


@dataclass
class Door:
    building: int
    xy: tuple
    spawn: tuple
    flow: float                        # persons per second
    queue: list = field(default_factory=list)   # [(ready_t, agent_idx)], sorted
    next_free: float = 0.0
    max_queue: int = 0
    max_wait: float = 0.0
    passed: int = 0


def walkable_area(campus: dict) -> Polygon:
    """Open ground inside the campus: boundary minus building footprints (largest piece)."""
    ground = Polygon(campus["boundary"]).buffer(0)
    blocks = unary_union([Polygon(b["footprint"]).buffer(0.3) for b in campus["buildings"]])
    area = ground.difference(blocks)
    if area.geom_type == "MultiPolygon":
        area = max(area.geoms, key=lambda g: g.area)
    return area.simplify(0.2)


def _inside(inner: Polygon, xy) -> tuple:
    """xy if it lies in the walkable area, else the nearest point safely inside it."""
    p = Point(xy)
    return tuple(xy) if inner.contains(p) else tuple(nearest_points(inner.buffer(-0.3), p)[0].coords[0])


def _occupied(sim, xy, r) -> bool:
    # agents_in_range returns an iterator (always truthy), so test for a first element
    return next(iter(sim.agents_in_range(xy, r)), None) is not None


def building_doors(b: dict, door_xy, inner: Polygon, ev: dict) -> list[tuple]:
    """Exit positions on a building's facade: the path-facing door plus extra ones spread evenly."""
    poly = Polygon(b["footprint"])
    ring = poly.exterior
    n = max(1, min(4, round(ring.length / 100 * ev["exits_per_100m_perimeter"])))
    start = ring.project(Point(door_xy))
    doors = []
    for k in range(n):
        p = ring.interpolate((start + k * ring.length / n) % ring.length)
        c = poly.centroid
        dx, dy = p.x - c.x, p.y - c.y
        L = math.hypot(dx, dy) or 1
        spawn = _inside(inner, (p.x + dx / L * 1.2, p.y + dy / L * 1.2))   # step just outside
        doors.append(((round(p.x, 1), round(p.y, 1)), spawn))
    return doors


def run_evacuation(campus: dict, replay: dict, a: dict, alarm_time: int, trigger_id: str,
                   n_agents: int, seed: int = 3, closed_doors: set | None = None, progress=print) -> dict:
    ev, rng = a["evacuation"], random.Random(seed)
    speed_factor = a["walking_speed"]["evacuation_factor"]
    area = walkable_area(campus)
    inner = area.buffer(-0.4)
    places = replay["places"]
    bidx = {b["id"]: i for i, b in enumerate(campus["buildings"])}

    # ----- assembly points (exit stages) -----
    aps = campus["zones"]["assembly_points"]
    ap_polys = [Point(ap["center"]).buffer(ap["radius"] * 0.6, 16).intersection(inner) for ap in aps]

    sim = jps.Simulation(model=jps.CollisionFreeSpeedModel(), geometry=area, dt=ev["dt_s"])
    ap_stage = [sim.add_exit_stage(p) for p in ap_polys]
    ap_journey = [sim.add_journey(jps.JourneyDescription([s])) for s in ap_stage]

    def nearest_ap(xy):
        return min(range(len(aps)), key=lambda k: math.dist(xy, aps[k]["center"]))

    # ----- who is where at the alarm -----
    states = states_at(replay, alarm_time, n_agents)
    N = len(states)
    origin_b = [-1] * N                 # building index the agent evacuates from (-1 = outdoors)
    exit_t = [None] * N                 # time agent left the building
    arrive_t = [None] * N               # time agent reached an assembly point
    ap_of = [-1] * N
    jps_to_idx = {}

    def spawn(i, xy):
        k = nearest_ap(xy)
        ap_of[i] = k
        aid = sim.add_agent(jps.CollisionFreeSpeedModelAgentParameters(
            journey_id=ap_journey[k], stage_id=ap_stage[k], position=xy,
            desired_speed=min(2.2, states[i].speed * speed_factor), radius=ev["agent_radius_m"]))
        jps_to_idx[aid] = i

    clearance = 2 * ev["agent_radius_m"] + 0.1

    def free_spot(xy):
        """xy if nobody is standing there, else the nearest free spot on small rings around it."""
        for r in (0, 0.6, 1.2, 1.8, 2.4, 3.0):
            for k in range(1 if r == 0 else 10):
                c = (xy[0] + r * math.cos(k * 0.628), xy[1] + r * math.sin(k * 0.628))
                if inner.contains(Point(c)) and not _occupied(sim, c, clearance):
                    return c
        return None

    # ----- doors and the indoor queue -----
    doors: list[Door] = []
    b_doors: dict[int, list[int]] = {}
    for p in places:
        if p["id"] in bidx:
            bi = bidx[p["id"]]
            b = campus["buildings"][bi]
            for k, (dxy, sxy) in enumerate(building_doors(b, p["xy"], inner, ev)):
                if closed_doors and f"{b['id']}#{k}" in closed_doors:
                    continue
                b_doors.setdefault(bi, []).append(len(doors))
                doors.append(Door(bi, dxy, sxy, ev["specific_flow_p_per_m_s"] * ev["exit_width_m"]))

    occupants: dict[int, int] = {}
    outdoor_start = []
    for st in states:
        if st.where == "offsite":
            continue
        if st.where == "outdoor":
            if Polygon(campus["boundary"]).buffer(5).contains(Point(st.xy)):
                outdoor_start.append(st)
            continue
        bi = bidx.get(places[st.place]["id"])
        if bi is None or bi not in b_doors:
            continue
        b = campus["buildings"][bi]
        trigger = b["id"] == trigger_id
        pre = rng.uniform(*ev["premovement_s"]["trigger" if trigger else "others"])
        alarm = 0 if trigger else ev["alarm_delay_other_buildings_s"]
        storey = rng.randrange(b["levels"])
        ready = alarm + pre + ev["internal_walk_m"] / (st.speed * speed_factor) + storey * ev["stair_time_per_storey_s"]
        origin_b[st.idx] = bi
        occupants[bi] = occupants.get(bi, 0) + 1
        # choose the door that will be free soonest (people spread over exits)
        best = min(b_doors[bi], key=lambda d: max(ready, doors[d].next_free))
        doors[best].next_free = max(ready, doors[best].next_free) + 1 / doors[best].flow
        doors[best].queue.append((ready, st.idx))
    for d in doors:
        d.queue.sort()
        d.next_free = 0.0

    # outdoor people start moving after the alarm + a short reaction (they hear it outside)
    for st in outdoor_start:
        xy = _inside(inner, st.xy)
        delay = ev["alarm_delay_other_buildings_s"] + rng.uniform(5, 30)   # campus siren + reaction
        exit_t[st.idx] = delay
        # stagger with tiny jitter so co-located people don't overlap
        jitter = (rng.uniform(-1.5, 1.5), rng.uniform(-1.5, 1.5))
        st.xy = _inside(inner, (xy[0] + jitter[0], xy[1] + jitter[1]))
    # people already standing inside an assembly area are safe once they react
    already_safe = []
    for st in outdoor_start:
        k = nearest_ap(st.xy)
        if math.dist(st.xy, aps[k]["center"]) <= aps[k]["radius"]:
            ap_of[st.idx], arrive_t[st.idx] = k, round(exit_t[st.idx], 1)
            already_safe.append(st.idx)
    pending_outdoor = sorted((s for s in outdoor_start if s.idx not in set(already_safe)), key=lambda s: exit_t[s.idx])

    # ----- main loop -----
    dt, rec_every = ev["dt_s"], ev["record_every_s"]
    steps_per_rec = max(1, round(rec_every / dt))
    x0, y0, x1, y1 = area.bounds
    grid = DensityGrid((x0, y0, x1, y1), ev["density_cell_m"])
    frames, series = [], {"t": [], "inside": [], "moving": [], "arrived": [], "max_density": []}
    inside_by_b = {bi: n for bi, n in occupants.items()}
    b_series = {bi: [] for bi in occupants}
    cleared = {}
    total = sum(occupants.values()) + len(outdoor_start)
    arrived = len(already_safe)
    t, step, wall0 = 0.0, 0, time.time()
    while t <= ev["max_duration_s"]:
        # release outdoor people whose reaction time has passed
        if pending_outdoor and exit_t[pending_outdoor[0].idx] <= t:
            still = []
            for st in pending_outdoor:
                spot = free_spot(st.xy) if exit_t[st.idx] <= t else None
                if spot is None:
                    still.append(st)                             # crowded or not yet: retry next step
                else:
                    spawn(st.idx, spot)
            pending_outdoor = still
        # release building occupants through doors (flow-limited, only into free space)
        for d in doors:
            while d.queue and d.queue[0][0] <= t and d.next_free <= t:
                if _occupied(sim, d.spawn, clearance):
                    break                                        # exit blocked by people outside
                ready, i = d.queue.pop(0)
                spawn(i, d.spawn)
                exit_t[i] = t
                d.max_wait = max(d.max_wait, t - ready)
                d.next_free = t + 1 / d.flow
                d.passed += 1
                bi = d.building
                inside_by_b[bi] -= 1
                if inside_by_b[bi] == 0:
                    cleared[bi] = t

        sim.iterate()
        step += 1
        t = sim.elapsed_time()
        for aid in sim.removed_agents():
            arrive_t[jps_to_idx[aid]] = round(t, 1)
            arrived += 1

        if step % steps_per_rec == 0:
            frame = np.full((N, 2), SENTINEL, dtype=np.int16)
            pos = []
            for ag in sim.agents():
                x, y = ag.position
                frame[jps_to_idx[ag.id]] = (round(x * 10), round(y * 10))
                pos.append((x, y))
            frames.append(frame)
            xy = np.array(pos) if pos else np.zeros((0, 2))
            series["t"].append(round(t, 1))
            series["inside"].append(sum(inside_by_b.values()))
            series["moving"].append(len(pos))
            series["arrived"].append(arrived)
            series["max_density"].append(round(grid.add_frame(xy, t), 2))
            for bi in b_series:
                b_series[bi].append(inside_by_b[bi])
            for d in doors:                                     # people ready but still waiting at the door
                d.max_queue = max(d.max_queue, sum(1 for r, _ in d.queue if r <= t))
            if step % (steps_per_rec * 60) == 0:
                progress(f"  t={t:5.0f}s  inside {sum(inside_by_b.values()):5d}  moving {len(pos):5d}  "
                         f"arrived {arrived:5d}/{total}  ({time.time() - wall0:.0f}s wall)")
        if arrived >= total and not any(d.queue for d in doors):
            break

    # ----- metrics -----
    thr = a["density_thresholds"]
    arrivals = sorted(x for x in arrive_t if x is not None)
    pct = lambda q: arrivals[min(len(arrivals) - 1, int(q * len(arrivals)))] if arrivals else None
    hot = grid.hotspots(thr["warn"])
    for h in hot:   # label hotspot with the nearest named place
        h["near"] = min(campus["buildings"] + [{"name": ap["name"], "center": ap["center"]} for ap in aps],
                        key=lambda b: math.dist(h["xy"], b["center"]))["name"]
    peak = max(series["max_density"]) if series["max_density"] else 0
    buildings_out = []
    for bi, n in sorted(occupants.items(), key=lambda kv: -kv[1]):
        b = campus["buildings"][bi]
        ds = [doors[d] for d in b_doors[bi]]
        buildings_out.append({
            "id": b["id"], "name": b["name"], "occupants": n, "cleared_s": round(cleared.get(bi, t), 1),
            "trigger": b["id"] == trigger_id, "series": b_series[bi],
            "doors": [{"xy": list(d.xy), "width": ev["exit_width_m"], "passed": d.passed,
                       "max_queue": d.max_queue, "max_wait_s": round(d.max_wait, 1)} for d in ds]})
    worst_door = max((dd | {"building": bo["name"]} for bo in buildings_out for dd in bo["doors"]),
                     key=lambda d: d["max_wait_s"], default=None)
    metrics = {
        "people": total, "in_buildings_at_alarm": sum(occupants.values()), "outdoors_at_alarm": len(outdoor_start),
        "arrived": arrived, "not_arrived": total - arrived,
        "t_all_out_of_buildings_s": round(max(cleared.values(), default=0), 1),
        "t50_s": pct(0.5), "t90_s": pct(0.9), "t95_s": pct(0.95), "t_total_s": arrivals[-1] if arrivals else None,
        "peak_density": peak, "peak_density_level": "danger" if peak >= thr["danger"] else "warn" if peak >= thr["warn"] else "ok",
        "worst_door": worst_door,
        "per_assembly_point": [{"name": ap["name"], "people": sum(1 for k in ap_of if k == j),
                                "area_m2": ap["area_m2"],
                                "m2_per_person": round(ap["area_m2"] / max(1, sum(1 for k in ap_of if k == j)), 2)}
                               for j, ap in enumerate(aps)],
        "sim_wall_s": round(time.time() - wall0, 1),
    }
    return {
        "metrics": metrics, "series": series, "buildings": buildings_out, "hotspots": hot,
        "frames": np.stack(frames) if frames else np.zeros((0, N, 2), dtype=np.int16),
        "agents": {"ap": ap_of, "origin": origin_b, "exit": [None if x is None else round(x, 1) for x in exit_t],
                   "arrive": arrive_t},
        "density": {"x0": round(x0, 2), "y0": round(y0, 2), "cell": grid.cell, "nx": grid.nx, "ny": grid.ny,
                    "peak": grid.sparse_peak()},
        "doors": [{"xy": list(d.xy), "building": campus["buildings"][d.building]["name"]} for d in doors],
        "assembly_points": [{"name": ap["name"], "center": ap["center"], "radius": ap["radius"]} for ap in aps],
        "end_t": round(t, 1),
    }
