"""Generate the normal-day replay: .venv/bin/python scripts/run_normal_day.py [--agents N] [--seed S] [--exam]

Writes output/runs/normal_day/replay.json (viewer population slider shows the first N of these).
--exam (exam season, `exam_season:` in assumptions.yaml) writes output/runs/normal_day_exam/ instead
and lists it in the viewer's scenario picker.
"""
import argparse
import json
import time
from collections import Counter

from campustwin.config import ROOT
from campustwin.scenarios.normal_day import run, write

ap = argparse.ArgumentParser()
ap.add_argument("--agents", type=int, default=None, help="default: population.max from assumptions")
ap.add_argument("--seed", type=int, default=7)
ap.add_argument("--exam", action="store_true", help="exam season (more library, longer stays)")
args = ap.parse_args()

t0 = time.time()
r = run(args.agents, args.seed, exam=args.exam)
run_id = "normal_day_exam" if r["meta"]["exam_season"] else "normal_day"
out = write(r, ROOT / "output/runs" / run_id)
if run_id != "normal_day":                    # the plain normal day is always in the picker
    idx_file = ROOT / "output/runs/index.json"
    idx = json.loads(idx_file.read_text()) if idx_file.exists() else []
    idx = [x for x in idx if x["id"] != run_id] + [{"id": run_id, "scenario": "normal_day", "label": "Normal day · exam season"}]
    idx_file.write_text(json.dumps(idx, indent=1))
n, trips = r["meta"]["agents"], len(r["trips"]) // 4
purposes = Counter(r["meta"]["purposes"][p] for p in r["trips"][3::4])
print(f"agents {n:,}  trips {trips:,}  paths {len(r['paths']):,}  places {len(r['places'])}  "
      f"buses {r['meta']['buses_needed']}  ({time.time() - t0:.1f}s)")
print("homes  ", dict(Counter(r["agents"]["home"])))
print("trips  ", dict(purposes))
print(f"wrote  {out}  ({out.stat().st_size / 1e6:.1f} MB)")
