"""Optimizer (Stage 9): .venv/bin/python scripts/run_optimizer.py --scenario evacuation --metric clear_time --budget 30

Tests variants of a scenario (ranges in config/assumptions.yaml `optimizer`), screens them in Fast Preview in
parallel, verifies the best in Full Accuracy over several seeds and recommends a change only if the gain is
bigger than the seed-to-seed noise. Writes output/optimizer/<id>/result.json + table.csv.
Metrics: evacuation clear_time|door_wait · event peak_density|clear_time · class_change path_density|queue_time|
corridor_density · facilities canteen_queue_time|library_queue_time · traffic gate_wait|gate_queue
"""
import argparse
import json
import sys

from campustwin import optimize as opt
from campustwin.config import load_assumptions
from campustwin.whatif import load_campus

ap = argparse.ArgumentParser()
ap.add_argument("--scenario", required=True, choices=list(opt.METRICS))
ap.add_argument("--metric", required=True)
ap.add_argument("--budget", type=int, default=None, help="max screening runs (default optimizer.budget)")
ap.add_argument("--seeds", type=int, default=None, help="Full Accuracy seeds per verified variant (default optimizer.seeds)")
ap.add_argument("--filter", choices=list(opt.FILTERS), default="all",
                help="all | no_construction | free_only (timetable / signage changes only)")
ap.add_argument("--args", default=None, help='baseline settings as JSON, e.g. \'{"agents": 5000}\'')
args = ap.parse_args()
if args.metric not in opt.METRICS[args.scenario]:
    sys.exit(f"metric for {args.scenario}: {', '.join(opt.METRICS[args.scenario])}")

a = load_assumptions()
last = {"p": None}


def progress(phase, done, total, pct):
    msg = f"{phase}: {done}/{total} runs ({pct:.0f}%)"
    if msg != last["p"]:
        last["p"] = msg
        print("\r  " + msg + " " * 10, end="", flush=True)


res = opt.optimize(args.scenario, args.metric, a, load_campus(), args=json.loads(args.args) if args.args else None,
                   budget=args.budget, seeds=args.seeds, cost_filter=args.filter, progress=progress)
oid = opt.save(res)
print()
u, b = res["unit"], res["baseline"]
print(f"{res['scenario']} · goal: lower {res['metric_label']} · tried {res['runs_screening']} quick runs "
      f"+ {res['runs_verification']} careful re-runs · {res['seconds']:.0f} s")
print(f"now ({res['seeds']} careful runs): {opt.fmt(b['full_mean'], u)}  range {opt.fmt(b['full_min'], u)}–"
      f"{opt.fmt(b['full_max'], u)}  normal run-to-run change ±{opt.fmt(b['noise_std'], u)}")
print("BEST CHANGES, CHECKED CAREFULLY (Full Accuracy):")
for r in res["verified"]:
    print(f"  {r['name'][:58]:58s} {opt.fmt(r['value'], u):>10s} {r['pct']:+6.1f}%  [{opt.fmt(r['min'], u)}–{opt.fmt(r['max'], u)}]"
          f"  {'makes it worse' if r.get('worse') else 'too small to trust' if r['within_noise'] else 'clear gain'}  {r['cost']}")
print("ALL CHANGES TRIED (quick runs, preview – approximate):" if res["screen_mode"] == "preview" else "ALL CHANGES TRIED (one run each):")
for r in res["screened"][:10]:
    print(f"  {r['name'][:58]:58s} {opt.fmt(r['value'], u):>10s} {r['pct'] if r['pct'] is not None else 0:+6.1f}%  {r['cost']}")
print("RESULT: " + (res["recommendation"]["sentence"] if res["recommendation"] else res["no_recommendation"]))
print(f"wrote output/optimizer/{oid}/ (result.json, table.csv)")
