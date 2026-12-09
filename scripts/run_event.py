"""Run an event / fest crowd: .venv/bin/python scripts/run_event.py --venue Stadium --attendance 3000 --start 18:00

Defaults come from the `event:` section of config/assumptions.yaml.
Writes output/runs/<run>/replay.json + traj.bin and adds the run to output/runs/index.json.
"""
import argparse
import json

from campustwin.config import ROOT, load_assumptions
from campustwin.peds.event import run_event

a = load_assumptions()
cfg = a["event"]
ap = argparse.ArgumentParser()
ap.add_argument("--venue", default=cfg["venue"], help="Stadium / Central Lawn / North Lawn (campus_overrides.yaml)")
ap.add_argument("--attendance", type=int, default=cfg["attendance"])
ap.add_argument("--start", default=cfg["start"], help="event start HH:MM")
ap.add_argument("--duration", type=int, default=cfg["duration_min"], help="minutes")
ap.add_argument("--seed", type=int, default=5)
args = ap.parse_args()

campus = json.loads((ROOT / "data/campus.json").read_text())
print(f"Event: {args.venue}, {args.attendance} people, {args.start} for {args.duration} min")
r = run_event(campus, a, args.venue, args.attendance, args.start, args.duration, args.seed)

run_id = f"event-{args.venue.lower().replace(' ', '-')}-{args.attendance}-{args.start.replace(':', '')}"
out = ROOT / "output/runs" / run_id
out.mkdir(parents=True, exist_ok=True)
(out / "traj.bin").write_bytes(r.pop("frames").tobytes())
meta = {"scenario": "event", "run_id": run_id, "venue": args.venue, "attendance": args.attendance,
        "agents": r["metrics"]["attendance"], "start": args.start, "duration_min": args.duration,
        "thresholds": a["density_thresholds"],
        "note": "Synthetic attendees. Arrival times, origins, gate widths and venue packing are ASSUMPTIONS."}
(out / "replay.json").write_text(json.dumps({"meta": meta, **r}, separators=(",", ":")))

idx_file = ROOT / "output/runs/index.json"
idx = json.loads(idx_file.read_text()) if idx_file.exists() else []
idx = [x for x in idx if x["id"] != run_id] + [{"id": run_id, "scenario": "event",
       "label": f"Event · {args.venue} · {args.attendance} · {args.start}"}]
idx_file.write_text(json.dumps(idx, indent=1))

m = r["metrics"]
mmss = lambda s: "–" if s is None else f"{int(s // 60)}:{int(s % 60):02d}"
print(f"attendance {m['attendance']} (turned away {m['turned_away']})  venue {m['venue_area_m2']} m²  "
      f"mean {m['venue_mean_density']} p/m²  peak {m['venue_peak_density']} ({m['venue_level']})"
      f"{'  OVER CAPACITY' if m['venue_over_capacity'] else ''}")
print(f"last arrival {m['last_arrival']}   egress 90% {mmss(m['egress_90_s'])}  all out {mmss(m['egress_total_s'])}")
print(f"path peak {m['path_peak_density']} p/m² ({m['path_level']})   WORST: {m['worst']}")
for g in r["gates"]:
    print(f"  {g['name'][:26]:26s} {g['width_m']:>4} m  people {g['people']:5d}  peak {g['peak_density']:5.2f} p/m² ({g['level']})  "
          f"flow {g['peak_flow_per_min']}/min ({g['peak_specific_flow']} p/m/s)  ingress queue {g['max_ingress_queue']}  "
          f"clear {mmss(g['egress_clear_s'])}")
for h in r["hotspots"][:5]:
    print(f"  hotspot {h['peak']} p/m² ({h['level']}) near {h['near']}  xy={h['xy']}")
print(f"wrote {out}  (sim {m['sim_wall_s']}s)")
