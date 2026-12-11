"""Stage 12 A: run one scenario with many random seeds and report ranges instead of single numbers.

    .venv/bin/python scripts/run_ensemble.py --scenario evacuation --n 20 --seed0 1 [--trigger "Main Block"
        --time 11:30 --agents 1500] [--full] [--vary-day] [--parallel 9] [--whatif '{...}']
    scenarios: evacuation | event (--venue --attendance --start) | class_change (--period --agents)
               | canteen | library (--agents --source)

Fast Preview (approximate) is used where it exists (evacuation, event, class change) unless --full. Identical runs
come from the run cache. Writes output/ensembles/<id>/summary.json + runs.csv (seed, parameters, metrics).
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from campustwin import uncertainty as U, whatif
from campustwin.config import load_assumptions

a = load_assumptions()
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--scenario", required=True, choices=list(U.SCENARIO))
ap.add_argument("--n", type=int, default=a["uncertainty"]["ensemble"]["n"], help="number of runs (seeds)")
ap.add_argument("--seed0", type=int, default=1, help="first seed; runs use seed0 .. seed0+n-1")
ap.add_argument("--full", action="store_true", help="Full Accuracy instead of Fast Preview")
ap.add_argument("--vary-day", action="store_true", help="also re-plan the normal day (who is where) with each seed")
ap.add_argument("--parallel", type=int, default=None, help="runs at once (default: cores - 1, max runs.max_parallel)")
ap.add_argument("--whatif", default=None, help="what-if JSON applied to every run")
for k in ("trigger", "time", "agents", "venue", "attendance", "start", "period", "source"):
    ap.add_argument(f"--{k}", default=None)
args = ap.parse_args()

sc = U.SCENARIO[args.scenario]
flags = whatif.SCENARIOS[sc][1]
run_args = dict(a["optimizer"]["defaults"][sc])           # same baseline settings as the optimizer / presets
run_args.update({k: getattr(args, k) for k in flags if getattr(args, k) is not None})
for k in ("agents", "attendance", "period"):
    if k in run_args:
        run_args[k] = int(run_args[k])
for k in vars(args):                                       # say so if a setting does not apply to this scenario
    if k in ("trigger", "time", "agents", "venue", "attendance", "start", "period", "source") \
            and getattr(args, k) is not None and k not in flags:
        print(f"note: --{k} is not a setting of {args.scenario}; ignored")

preview = not args.full and sc in whatif.PREVIEW
print(f"Ensemble: {args.scenario} {run_args}, {args.n} runs (seeds {args.seed0}–{args.seed0 + args.n - 1}), "
      + ("Fast Preview – approximate (use --full for Full Accuracy)" if preview else "Full Accuracy"))
if args.n < a["uncertainty"]["ensemble"]["min_runs_for_chance"]:
    print(f"note: fewer than {a['uncertainty']['ensemble']['min_runs_for_chance']} runs – chances will carry a warning")
t0 = time.time()
batch = U.queue_batch(args.parallel or U.default_parallel(a))
s = U.ensemble(args.scenario, a, run_args, whatif.parse(args.whatif), args.n, args.seed0, args.full,
               args.vary_day, batch=batch)
eid = U.save(s)
print()
print(U.report(s))
print(f"\nwrote output/ensembles/{eid}  ({time.time() - t0:.0f} s)")
