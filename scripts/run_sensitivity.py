"""Stage 12 B: which assumption matters most? One-at-a-time sensitivity analysis.

    .venv/bin/python scripts/run_sensitivity.py --scenario evacuation [--inputs exits,door_width] [--seeds 5]
        [--seed0 1] [--max-runs 200] [--force] [--full] [scenario flags as run_ensemble.py] [--whatif '{...}']

Each input of config/assumptions.yaml `uncertainty.inputs` that applies to the scenario goes to its low and high
value while the others stay at base; every point runs with the same seeds. Prints the number of runs first and
refuses above --max-runs unless --force. Writes output/sensitivity/<id>/summary.json + runs.csv + tornado.csv.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from campustwin import uncertainty as U, whatif
from campustwin.config import load_assumptions

a = load_assumptions()
cfg = a["uncertainty"]["sensitivity"]
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--scenario", required=True, choices=list(U.SCENARIO))
ap.add_argument("--inputs", default=None, help=f"comma list (default: all that apply): {','.join(a['uncertainty']['inputs'])}")
ap.add_argument("--seeds", type=int, default=cfg["seeds"], help="runs per point")
ap.add_argument("--seed0", type=int, default=1)
ap.add_argument("--max-runs", type=int, default=cfg["max_runs"], help="refuse more runs than this (unless --force)")
ap.add_argument("--force", action="store_true")
ap.add_argument("--full", action="store_true", help="Full Accuracy instead of Fast Preview")
ap.add_argument("--parallel", type=int, default=None)
ap.add_argument("--whatif", default=None, help="what-if JSON applied to every run")
for k in ("trigger", "time", "agents", "venue", "attendance", "start", "period", "source"):
    ap.add_argument(f"--{k}", default=None)
args = ap.parse_args()

sc = U.SCENARIO[args.scenario]
flags = whatif.SCENARIOS[sc][1]
run_args = dict(a["optimizer"]["defaults"][sc])            # same baseline settings as run_ensemble / the optimizer
run_args.update({k: getattr(args, k) for k in flags if getattr(args, k) is not None})
for k in ("agents", "attendance", "period"):
    if k in run_args:
        run_args[k] = int(run_args[k])

only = args.inputs.split(",") if args.inputs else None
ins = U.inputs_for(args.scenario, a, only)
if not ins:
    raise SystemExit(f"No input applies to {args.scenario}.")
for inp in ins.values():
    if (msg := U.base_check(inp, a)):
        print(msg)
n_runs = U.count_runs(len(ins), args.seeds)
preview = not args.full and sc in whatif.PREVIEW
print(f"Sensitivity: {args.scenario} {run_args}; inputs: {', '.join(v['label'] for v in ins.values())}")
print(f"{n_runs} runs = {args.seeds} seeds x (1 base + 2 x {len(ins)} inputs), "
      + ("Fast Preview – approximate (use --full for Full Accuracy)" if preview else "Full Accuracy")
      + " (runs already on disk come from the cache)")
if (msg := U.check_budget(n_runs, args.max_runs, args.force)):
    raise SystemExit(msg)

t0 = time.time()
s = U.sensitivity(args.scenario, a, run_args, whatif.parse(args.whatif), args.seeds, args.seed0, args.full, only,
                  batch=U.queue_batch(args.parallel or U.default_parallel(a)))
sid = U.save_sensitivity(s)
print()
print(U.sens_report(s))
print(f"\nwrote output/sensitivity/{sid}  ({time.time() - t0:.0f} s)")
