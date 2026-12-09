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
from campustwin.config import load_assumptions
from campustwin.scenarios.normal_day import run, write
from campustwin import whatif

ap = argparse.ArgumentParser()
ap.add_argument("--agents", type=int, default=None, help="default: population.max from assumptions")
ap.add_argument("--seed", type=int, default=7)
ap.add_argument("--exam", action="store_true", help="exam season (more library, longer stays)")
whatif.add_run_args(ap)
args = ap.parse_args()
args.mode = "full"   # Fast Preview gains nothing here (see whatif.PREVIEW)

t0 = time.time()
wi = whatif.parse(args.whatif)
r = run(args.agents, args.seed, a=whatif.apply(load_assumptions(), wi), exam=args.exam)
r["meta"]["whatif"] = wi
base_id = "normal_day_exam" if r["meta"]["exam_season"] else "normal_day"
run_id = whatif.run_id(base_id, wi, args.mode, args.seed, 7)
out = write(r, ROOT / "output/runs" / run_id)
whatif.register(run_id, "normal_day", "Normal day" + (" · exam season" if r["meta"]["exam_season"] else ""), r,
                {"agents": r["meta"]["agents"], "exam": r["meta"]["exam_season"]}, wi, base_id,
                mode=args.mode, seed=args.seed, hidden=args.no_frames)
n, trips = r["meta"]["agents"], len(r["trips"]) // 4
purposes = Counter(r["meta"]["purposes"][p] for p in r["trips"][3::4])
print(f"agents {n:,}  trips {trips:,}  paths {len(r['paths']):,}  places {len(r['places'])}  "
      f"buses {r['meta']['buses_needed']}  ({time.time() - t0:.1f}s)")
print("homes  ", dict(Counter(r["agents"]["home"])))
print("trips  ", dict(purposes))
print(f"wrote  {out}  ({out.stat().st_size / 1e6:.1f} MB)")
