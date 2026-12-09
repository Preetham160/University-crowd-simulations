"""Pre-compute the demo presets (config/assumptions.yaml `presets`) and their baselines, in parallel, Full
Accuracy, cached: .venv/bin/python scripts/run_presets.py   (already-simulated runs are skipped instantly)
"""
import time

from campustwin import runner, whatif
from campustwin.config import load_assumptions

a = load_assumptions()
q = runner.Queue(a["runs"]["max_parallel"])
jobs = {}
for pr in a["presets"]:
    run, base = whatif.preset_requests(pr)
    jobs[pr["name"]] = (q.submit(run, pr["name"]), q.submit(base, pr["name"] + " (baseline)"))
t0 = time.time()
q.wait([j for pair in jobs.values() for j in pair],
       on_update=lambda js: print(f"\r  {sum(j.state in ("done", "cached") for j in js)}/{len(js)} ready "
                                  f"({time.time() - t0:.0f} s)", end="", flush=True), poll=2)
print()
for name, (run, base) in jobs.items():
    print(f"{name:22s} {run.state:9s} {run.run_id}  vs  {base.run_id}  {run.error or base.error or ''}")
