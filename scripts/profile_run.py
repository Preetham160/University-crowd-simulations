"""Profile a run script by phase: .venv/bin/python scripts/profile_run.py run_event.py --attendance 3000

Runs the script under cProfile and reports the time spent in each phase (cumulative time of the
phase's top-level functions; phases do not overlap). Nothing is written except the run's own output.
"""
import cProfile
import pstats
import runpy
import sys
import time

from campustwin.config import ROOT

# phase -> function names (file fragment, function) whose cumulative time is that phase
PHASES = {
    "normal-day plan (re-plan / load replay)": [("normal_day.py", "run"), ("decoder.py", "decode")],
    "geometry setup (walkable area, gates, doors)": [("common.py", "walkable_area"), ("common.py", "gate_openings"),
                                                     ("common.py", "building_doors"), ("event.py", "venue_spots")],
    "JuPedSim: build simulation (geometry, stages)": [("simulation.py", "__init__")],
    "JuPedSim: iterate (CFSM model steps)": [("simulation.py", "iterate")],
    "JuPedSim: add agents / free spots": [("simulation.py", "add_agent"), ("common.py", "free_spot")],
    "JuPedSim: read agent positions": [("simulation.py", "agents"), ("simulation.py", "agents_in_range")],
    "density grid (per frame)": [("density.py", "add_frame"), ("density.py", "density"), ("density.py", "update_peak")],
    "SUMO: simulation step": [("simulation.py", "simulationStep")],
    "SUMO: TraCI queries / commands": [("_vehicle.py", ""), ("_person.py", ""), ("_simulation.py", "findIntermodalRoute"),
                                       ("domain.py", "_getUniversal")],
    "SUMO: routing in Python (sumolib)": [("net/__init__.py", "getShortestPath")],
    "export (json + traj.bin)": [("__init__.py", "dumps"), ("pathlib.py", "write_text"), ("pathlib.py", "write_bytes")],
}

script, argv = sys.argv[1], sys.argv[2:]
sys.argv = [script, *argv]
prof = cProfile.Profile()
t0 = time.time()
prof.enable()
try:
    runpy.run_path(str(ROOT / "scripts" / script), run_name="__main__")
finally:
    prof.disable()
wall = time.time() - t0

st = pstats.Stats(prof).stats       # (file, line, func) -> (cc, nc, tt, ct, callers)
rows, seen = [], 0.0
for phase, keys in PHASES.items():
    ct = 0.0
    for (f, _, fn), (_, _, _, cum, callers) in st.items():
        for frag, name in keys:
            # count a function only where it is called from outside its own phase (no double counting)
            if f.endswith(frag) and (not name or fn == name):
                outer = [c for c in callers if not any(c[0].endswith(k[0]) and (not k[1] or c[2] == k[1]) for k in keys)]
                ct += sum(callers[c][3] for c in outer) if outer else (cum if not callers else 0)
    if ct > 0.01:
        rows.append((phase, ct))
        seen += ct
print(f"\n=== {script} {' '.join(argv)}   wall {wall:.1f} s")
for phase, ct in sorted(rows, key=lambda r: -r[1]):
    print(f"  {phase:48s} {ct:8.1f} s  {100 * ct / wall:5.1f}%")
print(f"  {'other (python glue, queues, metrics)':48s} {wall - seen:8.1f} s  {100 * (wall - seen) / wall:5.1f}%")
