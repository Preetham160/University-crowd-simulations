"""Run an event / fest crowd: .venv/bin/python scripts/run_event.py --venue Stadium --attendance 3000 --start 18:00

Defaults come from the `event:` section of config/assumptions.yaml.
Writes output/runs/<run>/replay.json + traj.bin and adds the run to output/runs/index.json.
"""
import argparse
import json

from campustwin.config import ROOT, load_assumptions
from campustwin.peds.event import run_event
from campustwin import whatif
from campustwin.timing import PH

a = load_assumptions()
cfg = a["event"]
ap = argparse.ArgumentParser()
ap.add_argument("--venue", default=cfg["venue"], help="Stadium / Central Lawn / North Lawn (campus_overrides.yaml)")
ap.add_argument("--attendance", type=int, default=cfg["attendance"])
ap.add_argument("--start", default=cfg["start"], help="event start HH:MM")
ap.add_argument("--duration", type=int, default=cfg["duration_min"], help="minutes")
ap.add_argument("--seed", type=int, default=5)
whatif.add_run_args(ap)
args = ap.parse_args()
wi = whatif.parse(args.whatif)
a = whatif.apply(a, wi)
a = whatif.apply_mode(a, args.mode)

campus = whatif.load_campus(a)
print(f"Event: {args.venue}, {args.attendance} people, {args.start} for {args.duration} min")
PH.lap("load inputs / re-plan normal day")
r = run_event(campus, a, args.venue, args.attendance, args.start, args.duration, args.seed)
PH.lap("metrics + result assembly")

base_id = f"event-{args.venue.lower().replace(' ', '-')}-{args.attendance}-{args.start.replace(':', '')}"
run_id = whatif.run_id(base_id, wi, args.mode, args.seed, 5)
out = ROOT / "output/runs" / run_id
out.mkdir(parents=True, exist_ok=True)
frames = r.pop("frames")
if not args.no_frames:
    (out / "traj.bin").write_bytes(frames.tobytes())
meta = {"scenario": "event", "run_id": run_id, "venue": args.venue, "attendance": args.attendance,
        "agents": r["metrics"]["attendance"], "start": args.start, "duration_min": args.duration,
        "thresholds": a["density_thresholds"], "whatif": wi,
        "note": "Synthetic attendees. Arrival times, origins, gate widths and venue packing are ASSUMPTIONS."}
(out / "replay.json").write_text(json.dumps({"meta": meta, **r}, separators=(",", ":")))

whatif.register(run_id, "event", f"Event · {args.venue} · {args.attendance} · {args.start}", {"meta": meta, **r},
                {"venue": args.venue, "attendance": args.attendance, "start": args.start}, wi, base_id,
                mode=args.mode, seed=args.seed, hidden=args.no_frames)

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
PH.lap("export (json, traj.bin, index)")
print(PH.table())
