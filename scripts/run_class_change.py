"""Run a class change: .venv/bin/python scripts/run_class_change.py --period 3 --agents 5000

Uses the normal-day plan (run scripts/run_normal_day.py first) and simulates every trip that starts
in the window before the chosen period in JuPedSim. Defaults: `class_change:` in config/assumptions.yaml.
Writes output/runs/<run>/replay.json + traj.bin and adds the run to output/runs/index.json.
"""
import argparse
import json

from campustwin.config import load_assumptions, RUNS
from campustwin.peds.class_change import run_class_change
from campustwin.scenarios.normal_day import run as run_normal_day
from campustwin import whatif
from campustwin.timing import PH

a = load_assumptions()
ap = argparse.ArgumentParser()
ap.add_argument("--period", type=int, default=a["class_change"]["period"], help="1-based period people walk to")
ap.add_argument("--agents", type=int, default=a["population"]["max"], help="first N agents of the normal day")
ap.add_argument("--seed", type=int, default=4)
ap.add_argument("--offset", action="append", default=[],
                help='what-if department timing: "Main Block=5" minutes later (repeatable); re-plans the day')
whatif.add_run_args(ap)
args = ap.parse_args()
wi = whatif.parse(args.whatif)
for kv in args.offset:     # --offset is shorthand for the what-if "offsets"
    name, v = kv.rsplit("=", 1)
    wi.setdefault("offsets", {})[name] = float(v)
a = whatif.apply(a, wi)
a = whatif.apply_mode(a, args.mode)

campus = whatif.load_campus(a)
if whatif.replans(wi):   # stagger / rain / gates / day seed: re-plan the normal day (same seed unless "day")
    replay = run_normal_day(*whatif.day_plan(wi), a=a)
else:
    replay = json.loads((RUNS / "normal_day/replay.json").read_text())
start = a["timetable"]["periods"][args.period - 1][0]
print(f"Class change into period {args.period} ({start}), {args.agents} agents")
PH.lap("load inputs / re-plan normal day")
r = run_class_change(campus, replay, a, args.period, args.agents, args.seed)
PH.lap("metrics + result assembly")

base_id = f"class-change-p{args.period}-{args.agents}"
run_id = whatif.run_id(base_id, wi, args.mode, args.seed, 4)
out = RUNS / run_id
out.mkdir(parents=True, exist_ok=True)
frames = r.pop("frames")
if not args.no_frames:
    (out / "traj.bin").write_bytes(frames.tobytes())
meta = {"scenario": "class_change", "run_id": run_id, "period": args.period, "class_start": start,
        "population": args.agents, "agents": r["metrics"]["trips"], "thresholds": a["density_thresholds"],
        "department_offset_min": a["timetable"]["department_offset_min"], "whatif": wi,
        "places": [{"name": p["name"], "kind": p["kind"], "xy": p["xy"]} for p in replay["places"]],
        "note": "Synthetic people from the normal-day plan. Timetable, stair times, door count/width are ASSUMPTIONS."}
(out / "replay.json").write_text(json.dumps({"meta": meta, **r}, separators=(",", ":")))

whatif.register(run_id, "class_change", f"Class change · period {args.period} ({start}) · {args.agents}",
                {"meta": meta, **r}, {"period": args.period, "agents": args.agents}, wi, base_id,
                mode=args.mode, seed=args.seed, hidden=args.no_frames)

m = r["metrics"]
mmss = lambda s: f"{int(s // 60)}:{int(s % 60):02d}"
print(f"{m['trips']} trips by {m['people']} people in {m['window'][0]}–{m['window'][1]}; peak walking {m['peak_walking']}")
print(f"to class {m['to_class']}: late {m['late']} (of which because of door queues/crowding {m['late_due_to_crowding']}); "
      f"crowding delay mean {m['crowding_delay_mean_s']} s, p90 {m['crowding_delay_p90_s']} s")
print(f"door wait mean {mmss(m['door_wait_mean_s'])}  p90 {mmss(m['door_wait_p90_s'])}  max {mmss(m['door_wait_max_s'])}")
print(f"path peak {m['path_peak_density']} p/m² ({m['path_level']})  all arrived {m['all_arrived']}  missing {m['not_arrived']}")
print(f"estimated average corridor density peak {m['corridor_peak_est']} p/m² ({m['corridor_peak_where']}; info only)")
for b in r["buildings"][:6]:
    print(f"  {b['name'][:30]:30s} out {b['out']:5d} in {b['in']:5d}  doors {b['doors']}  "
          f"max queue {b['max_queue']:4d}  wait max {mmss(b['max_wait_s'])} mean {mmss(b['mean_wait_s'])}")
for h in r["hotspots"][:4]:
    print(f"  hotspot {h['peak']} p/m² ({h['level']}) near {h['near']}")
print(f"wrote {out}  (sim {m['sim_wall_s']}s)")
PH.lap("export (json, traj.bin, index)")
print(PH.table())
