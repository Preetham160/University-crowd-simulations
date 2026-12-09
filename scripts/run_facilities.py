"""Canteen + library load over the normal day: .venv/bin/python scripts/run_facilities.py --agents 5000

Uses the normal-day plan (run scripts/run_normal_day.py first). Seats, counters and gates come from
`facilities:` in config/assumptions.yaml; override counters for a what-if with --counters "Reva Canteen=4".
Writes output/runs/<run>/replay.json and adds the run to output/runs/index.json.
"""
import argparse
import json

from campustwin.config import ROOT, load_assumptions
from campustwin.scenarios.facilities import run_facilities

a = load_assumptions()
ap = argparse.ArgumentParser()
ap.add_argument("--agents", type=int, default=a["population"]["max"], help="first N agents of the normal day")
ap.add_argument("--counters", action="append", default=[], help='what-if: "Place name=4" (repeatable)')
ap.add_argument("--source", default="normal_day", help="normal_day or normal_day_exam (run_normal_day.py --exam)")
ap.add_argument("--seed", type=int, default=6)
args = ap.parse_args()
for kv in args.counters:
    name, v = kv.rsplit("=", 1)
    a["facilities"]["canteen"]["counters"][name] = int(v)

replay = json.loads((ROOT / "output/runs" / args.source / "replay.json").read_text())
exam = replay["meta"].get("exam_season", False)
r = run_facilities(replay, a, args.agents, args.seed)

run_id = f"facilities-{args.agents}" + ("-exam" if exam else "") + ("-whatif" if args.counters else "")
out = ROOT / "output/runs" / run_id
out.mkdir(parents=True, exist_ok=True)
food = [f for f in r["facilities"] if f["kind"] == "food"]
served = sum(f["metrics"]["served"] for f in food)
avg_wait = sum(f["metrics"]["wait_mean_s"] * f["metrics"]["served"] for f in food) / max(1, served)
meta = {"scenario": "facilities", "run_id": run_id, "source": args.source, "agents": args.agents, "exam_season": exam,
        "canteen_avg_wait_s": round(avg_wait, 1), "thresholds": a["density_thresholds"],
        "periods": a["timetable"]["periods"], "lunch": a["timetable"]["lunch"], "facilities_cfg": a["facilities"],
        "note": "Synthetic visits from the normal-day plan. Seats, counters, service and eating times are ASSUMPTIONS."}
(out / "replay.json").write_text(json.dumps({"meta": meta, **r}, separators=(",", ":")))

idx_file = ROOT / "output/runs/index.json"
idx = json.loads(idx_file.read_text()) if idx_file.exists() else []
idx = [x for x in idx if x["id"] != run_id] + [{"id": run_id, "scenario": "facilities",
       "label": f"Canteen & library · {args.agents}" + (" · exam season" if exam else "") + (" · what-if" if args.counters else "")}]
idx_file.write_text(json.dumps(idx, indent=1))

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
