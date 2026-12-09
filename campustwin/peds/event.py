"""Scenario 5 — College event / fest: ingress, crowd in the venue, simultaneous egress (JuPedSim).

  1. Ingress: attendees arrive at the gates (or from hostels) over a time window and walk to the
     venue. Gate openings have their real (assumed) widths, so queues form at narrow gates.
  2. Event: everyone stands in the venue; density is highest at the stage and thins out
     towards the back (front/back densities are ASSUMPTIONS). Early arrivals get the front.
  3. Egress: when the event ends everyone leaves within a short reaction window, back to the
     gate or hostel they came from. This is usually the riskiest phase.

Measured: peak density per gate zone and on paths, gate flows, venue density, danger flags.
"""
import math
import random
import time

import jupedsim as jps
import numpy as np
from shapely.geometry import Point, Polygon

from campustwin.agents.population import hm
from campustwin.metrics.density import DensityGrid
from campustwin.timing import PH, live, progress as report_pct
from campustwin.peds.common import free_spot, gate_openings, inside, walkable_area

SENTINEL = -32768


def venue_spots(venue: Polygon, stage_side: str, n: int, front: float, back: float, rng: random.Random):
    """Standing spots inside the venue, sorted front (stage) to back.

    Points on a triangular lattice (0.42 m spacing -> people never overlap, max ~6.5 p/m²) are
    kept with probability target_density / lattice_density. If there is not enough room,
    densities are raised step by step (and the venue is flagged as over capacity).
    """
    s = 0.42
    lattice_d = 1 / (s * s * math.sqrt(3) / 2)
    x0, y0, x1, y1 = venue.bounds
    pts = []                                   # (x, y, u): u = evenly spread "random" number (R2 sequence)
    i_row, y = 0, y0 + s / 2
    while y < y1:
        j, x = 0, x0 + s / 2 + (s / 2 if i_row % 2 else 0)
        while x < x1:
            if venue.contains(Point(x, y)):
                pts.append((x, y, (0.5 + i_row * 0.7548776662 + j * 0.5698402910) % 1.0))
            x += s
            j += 1
        y += s * math.sqrt(3) / 2
        i_row += 1
    # distance from the stage edge, normalised 0 (front) .. 1 (back)
    key = {"north": lambda p: y1 - p[1], "south": lambda p: p[1] - y0,
           "east": lambda p: x1 - p[0], "west": lambda p: p[0] - x0}[stage_side]
    full = max(key(p) for p in pts) or 1
    pts.sort(key=key)

    def pick(depth, scale=1.0):
        # density falls from `front` at the stage to `back` at the rear of the crowd (depth metres)
        return [(x, y) for x, y, u in pts if key((x, y)) <= depth and
                u < scale * (front + (back - front) * min(1.0, key((x, y)) / depth)) / lattice_d]

    depth, scale, over = 5.0, 1.0, False
    while True:
        chosen = pick(depth, scale)
        if len(chosen) >= n:
            break
        if depth < full:
            depth = min(full, depth * 1.1 + 1)      # let the crowd extend further back
        elif scale < 20:
            scale *= 1.15                           # venue full at assumed densities: pack tighter
            over = True
        else:
            break
    room = len(pick(full))                          # how many fit at the assumed densities
    return sorted(chosen, key=key)[:n], over, room


def run_event(campus: dict, a: dict, venue_name: str, attendance: int, start: str, duration_min: int,
              seed: int = 5, progress=print) -> dict:
    ev, cfg, thr = a["evacuation"], a["event"], a["density_thresholds"]
    rng = random.Random(seed)
    gates = gate_openings(campus)
    area = walkable_area(campus, gates)
    inner = area.buffer(-0.4)
    radius, clearance = ev["agent_radius_m"], 2 * ev["agent_radius_m"] + 0.1

    venue_def = next(v for v in campus["zones"]["event_venues"] if v["name"].lower() == venue_name.lower())
    venue = Polygon(venue_def["polygon"]).intersection(inner.buffer(-0.5))
    spots, over_capacity, room = venue_spots(venue, venue_def["stage_side"], attendance,
                                             cfg["front_density"], cfg["back_density"], rng)
    n = len(spots)

    # ----- attendees: origin, arrival time, speed -----
    gate_by_name = {g["name"]: k for k, g in enumerate(gates)}
    hostels = [b for b in campus["buildings"] if b["type"] == "hostel"]
    vc = venue.centroid
    hostel_doors = []
    for b in hostels:   # hostel door = wall point facing the venue
        poly = Polygon(b["footprint"])
        p = poly.exterior.interpolate(poly.exterior.project(vc))
        hostel_doors.append(inside(inner, (p.x + (vc.x - p.x) * 0.02, p.y + (vc.y - p.y) * 0.02)))
    share = cfg["arrival_share"]
    names = [k for k in share if k == "hostel" or k in gate_by_name]
    t_start, t_end = hm(start), hm(start) + duration_min * 60
    arr = cfg["arrival"]
    ws = a["walking_speed"]
    origin, arrive_clock, speed = [], [], []
    for _ in range(n):
        o = rng.choices(names, weights=[share[k] for k in names])[0]
        origin.append(("hostel", rng.randrange(len(hostel_doors))) if o == "hostel" else ("gate", gate_by_name[o]))
        t = rng.gauss(t_start - arr["mean_before_start_min"] * 60, arr["sd_min"] * 60)
        arrive_clock.append(min(max(t, t_start - arr["earliest_min"] * 60), t_start + arr["latest_after_min"] * 60))
        v = rng.gauss(ws["mean"], ws["sd"])
        speed.append(min(ws["max"], max(ws["min"], v)))
    origin_xy = lambda i: gates[origin[i][1]]["outside_xy"] if origin[i][0] == "gate" else hostel_doors[origin[i][1]]

    x0, y0, x1, y1 = area.bounds
    grid = DensityGrid((x0, y0, x1, y1), ev["density_cell_m"])
    vmask = grid.mask(venue.buffer(1))
    gmask = [grid.mask(Point(g["inside_xy"]).buffer(cfg["gate_zone_radius_m"]).union(g["throat"])) for g in gates]
    gate_peak = [0.0] * len(gates)
    frames, series = [], {"t": [], "in_venue": [], "moving": [], "path_max_density": [], "gate_density": []}
    wall0 = time.time()

    def record(sim, idx_of, T, in_venue):
        frame = np.full((n, 2), SENTINEL, dtype=np.int16)
        pos = []
        for ag in sim.agents():
            x, y = ag.position
            frame[idx_of[ag.id]] = (round(x * 10), round(y * 10))
            pos.append((x, y))
        frames.append(frame)
        PH.lap("read positions -> frames")
        d = grid.density(np.array(pos) if pos else np.zeros((0, 2)))
        gd = [float(d[m].max()) if m.any() else 0.0 for m in gmask]
        for k, v in enumerate(gd):
            gate_peak[k] = max(gate_peak[k], v)
        d[vmask] = 0                      # venue crowding is reported separately
        live(T, lambda: pos, {"walking": len(pos), "in_venue": in_venue, "total": n,
                              "max_density": round(max([float(d.max()), *gd]), 2)})
        series["t"].append(round(T, 1))
        series["in_venue"].append(in_venue)
        series["moving"].append(len(pos))
        series["path_max_density"].append(round(grid.update_peak(d, T), 2))
        series["gate_density"].append([round(v, 2) for v in gd])
        PH.lap("density grid")

    # ----- 1. ingress -----
    order = sorted(range(n), key=lambda i: arrive_clock[i])
    t0 = arrive_clock[order[0]] - 1
    sim = jps.Simulation(model=jps.CollisionFreeSpeedModel(), geometry=area, dt=ev["dt_s"])
    venue_stage = sim.add_exit_stage(venue.buffer(-1.0) if venue.buffer(-1.0).area > 50 else venue)
    venue_journey = sim.add_journey(jps.JourneyDescription([venue_stage]))
    idx_of, in_venue_at = {}, [None] * n
    pending, k = [], 0
    max_gate_queue = [0] * len(gates)
    rec_in = max(1, round(cfg["ingress_record_every_s"] / ev["dt_s"]))
    step = 0
    PH.lap("setup (venue packing, geometry, JuPedSim build)")
    while True:
        T = t0 + sim.elapsed_time()
        while k < n and arrive_clock[order[k]] <= T:
            pending.append(order[k]); k += 1
        still = []
        for i in pending:
            spot = free_spot(sim, inner, origin_xy(i), clearance, max_r=2.4)
            if spot is None:
                still.append(i)
                continue
            aid = sim.add_agent(jps.CollisionFreeSpeedModelAgentParameters(
                journey_id=venue_journey, stage_id=venue_stage, position=spot, desired_speed=speed[i], radius=radius,
            time_gap=a["walking_speed"].get("time_gap_s", 1.0)))
            idx_of[aid] = i
        pending = still
        for g in range(len(gates)):
            max_gate_queue[g] = max(max_gate_queue[g], sum(1 for i in pending if origin[i] == ("gate", g)))
        PH.lap("ingress: gate queues + spawning (free_spot, add_agent)")
        sim.iterate()
        PH.lap("JuPedSim iterate (ingress)")
        step += 1
        for aid in sim.removed_agents():
            i = idx_of[aid]
            in_venue_at[i] = round(t0 + sim.elapsed_time(), 1)
        if step % rec_in == 0:
            record(sim, idx_of, t0 + sim.elapsed_time(), sum(1 for x in in_venue_at if x is not None))
            report_pct(50 * series["in_venue"][-1] / n, "arriving at the venue")
            if step % (rec_in * 150) == 0:
                progress(f"  ingress {hhmm(t0 + sim.elapsed_time())}  walking {sim.agent_count():4d}  "
                         f"in venue {series['in_venue'][-1]:5d}/{n}  ({time.time() - wall0:.0f}s wall)")
        if k >= n and not pending and sim.agent_count() == 0:
            break
    n_ingress = len(frames)
    ingress_t0 = t0 + rec_in * ev["dt_s"]

    # assign standing spots: earliest arrivals get the front
    spot_of = [None] * n
    for rank, i in enumerate(sorted(range(n), key=lambda i: in_venue_at[i])):
        spot_of[i] = spots[rank]
    venue_grid = DensityGrid(venue.bounds, ev["density_cell_m"])
    venue_d = venue_grid.density(np.array(spots))
    venue_peak = float(venue_d.max())

    # ----- 3. egress -----
    sim = jps.Simulation(model=jps.CollisionFreeSpeedModel(), geometry=area, dt=ev["dt_s"])
    gate_stage = [sim.add_exit_stage(g["exit"]) for g in gates]
    gate_journey = [sim.add_journey(jps.JourneyDescription([s])) for s in gate_stage]
    # JuPedSim exit areas must be convex
    hostel_stage = [sim.add_exit_stage(Point(d).buffer(2.0, 12).intersection(inner).convex_hull) for d in hostel_doors]
    hostel_journey = [sim.add_journey(jps.JourneyDescription([s])) for s in hostel_stage]
    idx_of, agent_of = {}, [None] * n
    for i in range(n):
        kind, j = origin[i]
        journey, stage = (gate_journey[j], gate_stage[j]) if kind == "gate" else (hostel_journey[j], hostel_stage[j])
        aid = sim.add_agent(jps.CollisionFreeSpeedModelAgentParameters(
            journey_id=journey, stage_id=stage, position=spot_of[i], desired_speed=0.0, radius=radius,
            time_gap=a["walking_speed"].get("time_gap_s", 1.0)))
        idx_of[aid], agent_of[i] = i, aid
    react = [rng.uniform(*cfg["egress_reaction_s"]) for _ in range(n)]
    started = [False] * n
    release = sorted(range(n), key=lambda i: react[i])
    nxt = 0
    left_at = [None] * n
    gate_count_min = [dict() for _ in gates]          # minute -> people through the gate
    rec_out = max(1, round(cfg["egress_record_every_s"] / ev["dt_s"]))
    step = 0
    PH.lap("egress setup (place everyone, JuPedSim build)")
    while sim.agent_count() and sim.elapsed_time() < 3600:
        t = sim.elapsed_time()
        while nxt < n and react[release[nxt]] <= t:          # people start leaving
            i = release[nxt]
            sim.agent(agent_of[i]).model.desired_speed = speed[i]
            started[i] = True
            nxt += 1
        sim.iterate()
        PH.lap("JuPedSim iterate (egress)")
        step += 1
        for aid in sim.removed_agents():
            i = idx_of[aid]
            left_at[i] = round(t_end + sim.elapsed_time(), 1)
            if origin[i][0] == "gate":
                mnt = int(sim.elapsed_time() // 60)
                gate_count_min[origin[i][1]][mnt] = gate_count_min[origin[i][1]].get(mnt, 0) + 1
        if step % rec_out == 0:
            record(sim, idx_of, t_end + sim.elapsed_time(), n - nxt)
            report_pct(50 + 50 * (n - sim.agent_count()) / n, "leaving the venue")
            if step % (rec_out * 120) == 0:
                progress(f"  egress  T+{sim.elapsed_time():5.0f}s  still on site {sim.agent_count():5d}  "
                         f"({time.time() - wall0:.0f}s wall)")
    n_egress = len(frames) - n_ingress

    # ----- metrics -----
    level = lambda d: "danger" if d >= thr["danger"] else "warn" if d >= thr["warn"] else "ok"
    left = [x for x in left_at if x is not None]
    hot = grid.hotspots(thr["warn"] * 0.75)
    named = campus["buildings"] + [{"name": g["name"], "center": g["inside_xy"]} for g in gates]
    for h in hot:
        h["near"] = min(named, key=lambda b: math.dist(h["xy"], b["center"]))["name"]
        h["level"] = level(h["peak"])
    gates_out = []
    for k, g in enumerate(gates):
        users = [i for i in range(n) if origin[i] == ("gate", k)]
        flows = gate_count_min[k]
        peak_min = max(flows.values(), default=0)
        gates_out.append({
            "name": g["name"], "width_m": g["width"], "xy": [round(v, 1) for v in g["xy"]],
            "people": len(users), "peak_density": round(gate_peak[k], 2), "level": level(gate_peak[k]),
            "peak_flow_per_min": peak_min, "peak_specific_flow": round(peak_min / 60 / g["width"], 2),
            "max_ingress_queue": max_gate_queue[k],
            "egress_clear_s": round(max((left_at[i] for i in users if left_at[i]), default=t_end) - t_end, 1)})
    path_peak = max(series["path_max_density"], default=0)
    worst = max([("venue", venue_peak), ("paths", path_peak)] + [(g["name"], g["peak_density"]) for g in gates_out],
                key=lambda x: x[1])
    metrics = {
        "attendance_requested": attendance, "attendance": n, "turned_away": attendance - n,
        "venue": venue_def["name"], "venue_area_m2": round(venue.area), "venue_room_at_assumed_density": room,
        "venue_over_capacity": over_capacity, "venue_peak_density": round(venue_peak, 2),
        "venue_mean_density": round(n / venue.area, 2), "venue_level": level(venue_peak),
        "path_peak_density": path_peak, "path_level": level(path_peak),
        "egress_total_s": round(max(left) - t_end, 1) if left else None,
        "egress_90_s": round(sorted(left)[int(0.9 * (len(left) - 1))] - t_end, 1) if left else None,
        "last_arrival": hhmm(max(x for x in in_venue_at if x)), "worst": {"where": worst[0], "density": round(worst[1], 2),
                                                                         "level": level(worst[1])},
        "sim_wall_s": round(time.time() - wall0, 1),
    }
    return {
        "metrics": metrics, "gates": gates_out, "hotspots": hot, "series": series,
        "frames": np.stack(frames) if frames else np.zeros((0, n, 2), dtype=np.int16),
        "segments": [{"kind": "ingress", "t0": round(ingress_t0, 1), "dt": cfg["ingress_record_every_s"], "f0": 0, "n": n_ingress},
                     {"kind": "egress", "t0": round(t_end + rec_out * ev["dt_s"], 1), "dt": cfg["egress_record_every_s"],
                      "f0": n_ingress, "n": n_egress}],
        "agents": {"in_venue": in_venue_at, "spot": [[round(x, 2), round(y, 2)] for x, y in spot_of], "left": left_at,
                   "origin": [g if kind == "gate" else -1 for kind, g in origin]},
        "venue": {"name": venue_def["name"], "polygon": venue_def["polygon"], "stage_side": venue_def["stage_side"]},
        "gate_shapes": [{"name": g["name"], "throat": [list(c) for c in g["throat"].exterior.coords]} for g in gates],
        "density": {"x0": round(x0, 2), "y0": round(y0, 2), "cell": grid.cell, "nx": grid.nx, "ny": grid.ny,
                    "peak": grid.sparse_peak()},
        "time": {"start": t_start, "end": t_end, "first": round(t0), "last": round(max(left) if left else t_end)},
    }


def hhmm(t: float) -> str:
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}"
