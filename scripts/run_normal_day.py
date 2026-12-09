"""Generate the normal-day replay: .venv/bin/python scripts/run_normal_day.py [--agents N] [--seed S]

Writes output/runs/normal_day/replay.json (viewer population slider shows the first N of these).
"""
import argparse
import time
from collections import Counter

from campustwin.scenarios.normal_day import run, write

ap = argparse.ArgumentParser()
ap.add_argument("--agents", type=int, default=None, help="default: population.max from assumptions")
ap.add_argument("--seed", type=int, default=7)
args = ap.parse_args()

t0 = time.time()
r = run(args.agents, args.seed)
out = write(r)
n, trips = r["meta"]["agents"], len(r["trips"]) // 4
purposes = Counter(r["meta"]["purposes"][p] for p in r["trips"][3::4])
print(f"agents {n:,}  trips {trips:,}  paths {len(r['paths']):,}  places {len(r['places'])}  "
      f"buses {r['meta']['buses_needed']}  ({time.time() - t0:.1f}s)")
print("homes  ", dict(Counter(r["agents"]["home"])))
print("trips  ", dict(purposes))
print(f"wrote  {out}  ({out.stat().st_size / 1e6:.1f} MB)")
