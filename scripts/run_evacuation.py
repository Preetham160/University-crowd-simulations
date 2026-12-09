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

ap = argparse.ArgumentParser()
ap.add_argument("--trigger", default="Main Block", help="building name (as in the viewer)")
ap.add_argument("--time", default="11:30", help="alarm time HH:MM")
ap.add_argument("--agents", type=int, default=None, help="population (default from assumptions)")
ap.add_argument("--seed", type=int, default=3)
args = ap.parse_args()

a = load_assumptions()
campus = json.loads((ROOT / "data/campus.json").read_text())
day_file = ROOT / "output/runs/normal_day/replay.json"
if not day_file.exists():
    normal_day.write(normal_day.run())
day = json.loads(day_file.read_text())
n = min(args.agents or a["population"]["default"], day["meta"]["agents"])
trigger = next((b for b in campus["buildings"] if b["name"].lower() == args.trigger.lower()), None)
if trigger is None:
    raise SystemExit(f"Unknown building '{args.trigger}'. Options: {', '.join(b['name'] for b in campus['buildings'])}")

print(f"Evacuation: alarm {args.time} in {trigger['name']}, population {n}")
r = run_evacuation(campus, day, a, hm(args.time), trigger["id"], n, args.seed)

run_id = f"evac-{re.sub(r'[^a-z0-9]+', '-', trigger['name'].lower()).strip('-')}-{args.time.replace(':', '')}-{n}"
out = ROOT / "output/runs" / run_id
out.mkdir(parents=True, exist_ok=True)
(out / "traj.bin").write_bytes(r.pop("frames").tobytes())   # Int16 [frame][agent][x*10, y*10]
meta = {"scenario": "evacuation", "run_id": run_id, "trigger": trigger["name"], "trigger_id": trigger["id"],
        "alarm_time": args.time, "agents": n, "frame_dt": a["evacuation"]["record_every_s"],
        "frames": len(r["series"]["t"]), "thresholds": a["density_thresholds"],
        "note": "Indoor egress is a hydraulic approximation (no floor plans). Pre-movement, exits, "
                "flows and assembly points are ASSUMPTIONS until calibrated with a fire drill."}
(out / "replay.json").write_text(json.dumps({"meta": meta, **r}, separators=(",", ":")))

# index of runs for the viewer's scenario picker
idx_file = ROOT / "output/runs/index.json"
idx = json.loads(idx_file.read_text()) if idx_file.exists() else []
idx = [x for x in idx if x["id"] != run_id] + [{"id": run_id, "scenario": "evacuation",
       "label": f"Evacuation · {trigger['name']} · {args.time} · {n}"}]
idx_file.write_text(json.dumps(idx, indent=1))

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
