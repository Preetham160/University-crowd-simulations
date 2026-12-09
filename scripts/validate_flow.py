"""Validation 2: flow through doors and bottlenecks (people per metre of width per second).

    .venv/bin/python scripts/validate_flow.py        # ~1 min

(a) Our walking engine (JuPedSim, same model + agent size + time step as our crowd runs) in a simple
    bottleneck test: a room empties through an opening of width b; specific flow Js = (N-1) / (t_last - t_first) / b,
    measured where the opening is, like Table 2 of Seyfried et al. (2009). Repeated with 3 random seeds.
(b) Building doors in the fire drill: an ASSUMED fixed flow (assumptions evacuation.specific_flow_p_per_m_s) —
    we check the busiest minute of the trigger building's outflow.
(c) Event gates: the busiest minute per gate (as recorded by the run).
"""
import json

import jupedsim as jps
import numpy as np
from shapely import Polygon

from campustwin.config import RUNS, load_assumptions
from campustwin.validation import save

A = load_assumptions()
EV = A["evacuation"]
R, DT = EV["agent_radius_m"], EV["dt_s"]


def bottleneck(b: float, n: int = 60, seed: int = 1, length: float = 2.0, time_gap: float = 1.0) -> float:
    """Room 8 x 8 m, opening of width b and `length` m on the right wall, exit behind it. Returns Js (1/(m s))."""
    y0, y1 = 4 - b / 2, 4 + b / 2
    area = Polygon([(0, 0), (8, 0), (8, y0), (8 + length, y0), (8 + length, 0), (12, 0), (12, 8),
                    (8 + length, 8), (8 + length, y1), (8, y1), (8, 8), (0, 8)])
    sim = jps.Simulation(model=jps.CollisionFreeSpeedModel(), geometry=area, dt=DT)
    ex = sim.add_exit_stage(Polygon([(11, 0.5), (12, 0.5), (12, 7.5), (11, 7.5)]))
    jr = sim.add_journey(jps.JourneyDescription([ex]))
    rng = np.random.default_rng(seed)
    ws = A["walking_speed"]
    pos = jps.distribute_by_number(polygon=Polygon([(0.5, 0.5), (7, 0.5), (7, 7.5), (0.5, 7.5)]), number_of_agents=n,
                                   distance_to_agents=2 * R + 0.05, distance_to_polygon=0.25, seed=seed)
    for p in pos:
        v = float(np.clip(rng.normal(ws["mean"], ws["sd"]), ws["min"], ws["max"]))
        sim.add_agent(jps.CollisionFreeSpeedModelAgentParameters(journey_id=jr, stage_id=ex, position=p,
                                                                 desired_speed=v, radius=R, time_gap=time_gap))
    xm, crossed, last = 8 + length / 2, [], {}
    while sim.agent_count() and sim.elapsed_time() < 300:
        sim.iterate()
        for ag in sim.agents():
            if last.get(ag.id, 0) < xm <= ag.position[0]:
                crossed.append(sim.elapsed_time())
            last[ag.id] = ag.position[0]
    return (len(crossed) - 1) / (crossed[-1] - crossed[0]) / b


widths = [0.8, 0.9, 1.0, 1.1, 1.2]
engine = {b: [round(bottleneck(b, seed=s), 2) for s in (1, 2, 3)] for b in widths}
print("(a) walking engine, room emptying through an opening (60 people, 3 seeds):")
print("    width  Js [people/(m s)]     Seyfried et al. 2009, Table 2 (N=60, measured)")
SEY = {0.8: 1.61, 0.9: 1.86, 1.0: 1.90, 1.1: 1.93, 1.2: 1.97}
for b in widths:
    print(f"    {b:.1f} m  {np.mean(engine[b]):.2f} ({min(engine[b]):.2f}-{max(engine[b]):.2f})       {SEY[b]:.2f}")

# (a2) sensitivity: the engine's time gap (default 1 s, what our runs use) is the main capacity knob
gaps = {g: round(float(np.mean([bottleneck(1.0, seed=s, time_gap=g) for s in (1, 2, 3)])), 2) for g in (1.0, 0.7, 0.5)}
print("    time gap (s) -> Js at 1.0 m:", gaps)

# (b) fire drill trigger building: busiest 60 s of outflow / total door width
doors = {}
for rid in ("evac-main-block-1130-1500", "evac-main-block-1130-5000"):
    f = RUNS / rid / "replay.json"
    if not f.exists():
        continue
    r = json.loads(f.read_text())
    bld = next(b for b in r["buildings"] if b.get("trigger"))
    n_doors = sum(d["building"] == bld["name"] for d in r["doors"])
    s = np.array(bld["series"], dtype=float)                      # people inside, one value per frame (1 s)
    out60 = (s[:-60] - s[60:]).max() / 60 if len(s) > 60 else float("nan")
    doors[rid] = {"building": bld["name"], "doors": n_doors, "door_width_m": EV["exit_width_m"],
                  "peak_flow_p_s": round(out60, 2), "specific_flow": round(out60 / (n_doors * EV["exit_width_m"]), 2)}
    print(f"(b) {rid}: {bld['name']} {n_doors} doors x {EV['exit_width_m']} m, busiest minute {out60:.2f} people/s "
          f"= {doors[rid]['specific_flow']} people/(m s)  (assumed {EV['specific_flow_p_per_m_s']})")

# (c) event gates
gates = []
f = RUNS / "event-stadium-3000-1800/replay.json"
if f.exists():
    for g in json.loads(f.read_text())["gates"]:
        gates.append({k: g[k] for k in ("name", "width_m", "people", "peak_specific_flow", "max_ingress_queue")})
        print(f"(c) event gate {g['name']}: {g['width_m']} m wide, busiest minute {g['peak_specific_flow']} people/(m s)")

save("flow", {"engine_bottleneck": engine, "time_gap_sensitivity_1m": gaps, "seyfried_2009_table2_N60": SEY, "fire_drill_doors": doors,
              "event_gates": gates, "assumed_door_flow": EV["specific_flow_p_per_m_s"]})
