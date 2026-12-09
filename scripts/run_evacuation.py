"""Run an evacuation: .venv/bin/python scripts/run_evacuation.py --trigger "Main Block" --time 11:30 --agents 1500

Starts from the normal-day state at --time, raises the alarm in --trigger, and simulates everyone
to the assembly points. Writes output/runs/<run>/replay.json + traj.bin and updates output/runs/index.json.
"""
import argparse
import json
import re

from campustwin.agents.population import hm
from campustwin.config import ROOT, load_assumptions
from campustwin.peds.evacuation import run_evacuation
from campustwin.scenarios import normal_day
from campustwin import whatif
from campustwin.timing import PH

ap = argparse.ArgumentParser()
ap.add_argument("--trigger", default="Main Block", help="building name (as in the viewer)")
ap.add_argument("--time", default="11:30", help="alarm time HH:MM")
ap.add_argument("--agents", type=int, default=None, help="population (default from assumptions)")
ap.add_argument("--seed", type=int, default=3)
whatif.add_run_args(ap)
args = ap.parse_args()

wi = whatif.parse(args.whatif)
a = whatif.apply(load_assumptions(), wi)
a = whatif.apply_mode(a, args.mode)
campus = whatif.load_campus(a)
day_file = ROOT / "output/runs/normal_day/replay.json"
if wi.keys() & whatif.PLAN_KEYS:            # rain / gates / timings change who is where: re-plan the day
    day = normal_day.run(a=a)
else:
    if not day_file.exists():
        normal_day.write(normal_day.run())
    day = json.loads(day_file.read_text())
n = min(args.agents or a["population"]["default"], day["meta"]["agents"])
trigger = next((b for b in campus["buildings"] if b["name"].lower() == args.trigger.lower()), None)
if trigger is None:
    raise SystemExit(f"Unknown building '{args.trigger}'. Options: {', '.join(b['name'] for b in campus['buildings'])}")

print(f"Evacuation: alarm {args.time} in {trigger['name']}, population {n}")
PH.lap("load inputs / re-plan normal day")
r = run_evacuation(campus, day, a, hm(args.time), trigger["id"], n, args.seed)
PH.lap("metrics + result assembly")

base_id = f"evac-{re.sub(r'[^a-z0-9]+', '-', trigger['name'].lower()).strip('-')}-{args.time.replace(':', '')}-{n}"
run_id = whatif.run_id(base_id, wi, args.mode, args.seed, 3)
out = ROOT / "output/runs" / run_id
out.mkdir(parents=True, exist_ok=True)
frames = r.pop("frames")
if not args.no_frames:
    (out / "traj.bin").write_bytes(frames.tobytes())   # Int16 [frame][agent][x*10, y*10]
meta = {"scenario": "evacuation", "run_id": run_id, "trigger": trigger["name"], "trigger_id": trigger["id"],
        "alarm_time": args.time, "agents": n, "frame_dt": a["evacuation"]["record_every_s"],
        "frames": len(r["series"]["t"]), "thresholds": a["density_thresholds"], "whatif": wi,
        "note": "Indoor egress is a hydraulic approximation (no floor plans). Pre-movement, exits, "
                "flows and assembly points are ASSUMPTIONS until calibrated with a fire drill."}
(out / "replay.json").write_text(json.dumps({"meta": meta, **r}, separators=(",", ":")))

# index of runs for the viewer's scenario picker (+ KPIs for comparisons)
whatif.register(run_id, "evacuation", f"Evacuation · {trigger['name']} · {args.time} · {n}", {"meta": meta, **r},
                {"trigger": trigger["name"], "time": args.time, "agents": n}, wi, base_id,
                mode=args.mode, seed=args.seed, hidden=args.no_frames)

m = r["metrics"]
fmt = lambda s: "–" if s is None else f"{int(s // 60)}:{int(s % 60):02d}"
print(f"people {m['people']}  (in buildings {m['in_buildings_at_alarm']}, outdoors {m['outdoors_at_alarm']})")
print(f"all out of buildings {fmt(m['t_all_out_of_buildings_s'])}   50% safe {fmt(m['t50_s'])}   "
      f"90% {fmt(m['t90_s'])}   all safe {fmt(m['t_total_s'])}   not arrived {m['not_arrived']}")
print(f"peak density {m['peak_density']} p/m² ({m['peak_density_level']})   "
      f"worst door: {m['worst_door']['building']} wait {m['worst_door']['max_wait_s']}s queue {m['worst_door']['max_queue']}")
for h in r["hotspots"][:5]:
    print(f"  hotspot {h['peak']} p/m² near {h['near']} at t={fmt(h['t'])}  xy={h['xy']}")
print(f"wrote {out}  (sim {m['sim_wall_s']}s)")
PH.lap("export (json, traj.bin, index)")
print(PH.table())
