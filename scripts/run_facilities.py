"""Canteen + library load over the normal day: .venv/bin/python scripts/run_facilities.py --agents 5000

Uses the normal-day plan (run scripts/run_normal_day.py first). Seats, counters and gates come from
`facilities:` in config/assumptions.yaml; override counters for a what-if with --counters "Reva Canteen=4".
Writes output/runs/<run>/replay.json and adds the run to output/runs/index.json.
"""
import argparse
import json

from campustwin.config import ROOT, load_assumptions
from campustwin.scenarios.facilities import run_facilities
from campustwin.scenarios.normal_day import run as run_normal_day, write
from campustwin import whatif
from campustwin.timing import PH

a = load_assumptions()
ap = argparse.ArgumentParser()
ap.add_argument("--agents", type=int, default=a["population"]["max"], help="first N agents of the normal day")
ap.add_argument("--counters", action="append", default=[], help='what-if: "Place name=4" (repeatable)')
ap.add_argument("--source", default="normal_day", help="normal_day or normal_day_exam (run_normal_day.py --exam)")
ap.add_argument("--seed", type=int, default=6)
whatif.add_run_args(ap)
args = ap.parse_args()
args.mode = "full"   # Fast Preview gains nothing here (see whatif.PREVIEW)
wi = whatif.parse(args.whatif)
for kv in args.counters:    # --counters is shorthand for the what-if "counters"
    name, v = kv.rsplit("=", 1)
    wi.setdefault("counters", {})[name] = int(v)
a = whatif.apply(a, wi)
a = whatif.apply_mode(a, args.mode)

replay = json.loads((ROOT / "output/runs" / args.source / "replay.json").read_text())
exam = replay["meta"].get("exam_season", False)
if wi.keys() & whatif.PLAN_KEYS:   # rain / timings / gates change the day: re-plan it (same seed)
    replay = run_normal_day(replay["meta"]["agents"], replay["meta"]["seed"], a=a, exam=exam)
PH.lap("load inputs / re-plan normal day")
r = run_facilities(replay, a, args.agents, args.seed)
PH.lap("metrics + result assembly")

base_id = f"facilities-{args.agents}" + ("-exam" if exam else "")
run_id = whatif.run_id(base_id, wi, args.mode, args.seed, 6)
source = args.source
if wi.keys() & whatif.PLAN_KEYS:   # the viewer replays this re-planned day around the canteens
    source = f"{run_id}-day"
    write(replay, ROOT / "output/runs" / source)
out = ROOT / "output/runs" / run_id
out.mkdir(parents=True, exist_ok=True)
food = [f for f in r["facilities"] if f["kind"] == "food"]
served = sum(f["metrics"]["served"] for f in food)
avg_wait = sum(f["metrics"]["wait_mean_s"] * f["metrics"]["served"] for f in food) / max(1, served)
meta = {"scenario": "facilities", "run_id": run_id, "source": source, "agents": args.agents, "exam_season": exam,
        "canteen_avg_wait_s": round(avg_wait, 1), "thresholds": a["density_thresholds"], "whatif": wi,
        "periods": a["timetable"]["periods"], "lunch": a["timetable"]["lunch"], "facilities_cfg": a["facilities"],
        "note": "Synthetic visits from the normal-day plan. Seats, counters, service and eating times are ASSUMPTIONS."}
(out / "replay.json").write_text(json.dumps({"meta": meta, **r}, separators=(",", ":")))

whatif.register(run_id, "facilities", f"Canteen & library · {args.agents}" + (" · exam season" if exam else ""),
                {"meta": meta, **r}, {"agents": args.agents, "source": args.source}, wi, base_id,
                mode=args.mode, seed=args.seed, hidden=args.no_frames)

hm = lambda s: f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}"
mmss = lambda s: f"{int(s // 60)}:{int(s % 60):02d}"
for f in r["facilities"]:
    m = f["metrics"]
    if f["kind"] == "food":
        print(f"{f['name'][:22]:22s} seats {f['seats']:4d} counters {f['counters']:2d}  visits {m['visits']:5d}  "
              f"queue peak {m['peak_queue']:4d} @ {hm(m['peak_queue_at'])}  wait mean {mmss(m['wait_mean_s'])} "
              f"p90 {mmss(m['wait_p90_s'])} max {mmss(m['wait_max_s'])}  gave up {m['gave_up']}  "
              f"seats peak {m['seat_use_peak_pct']}% (full {m['seats_full_min']} min)  standing {m['peak_standing']}")
    else:
        print(f"{f['name'][:22]:22s} seats {f['seats']:4d} gates {f['gates']:2d}     visits {m['visits']:5d}  "
              f"inside peak {m['peak_inside']} @ {hm(m['peak_inside_at'])} ({m['seat_use_peak_pct']}%, over {m['over_capacity_min']} min)  "
              f"entry queue {m['peak_queue']}  wait mean {mmss(m['wait_mean_s'])} max {mmss(m['wait_max_s'])}")
print(f"average canteen queue time {mmss(avg_wait)} (over {served} served)")
print(f"wrote {out}")
PH.lap("export (json, traj.bin, index)")
print(PH.table())
