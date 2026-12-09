"""Validation 1: free walking speeds we sample vs published free speeds.

    .venv/bin/python scripts/validate_speeds.py      # reads output/runs/normal_day (run_normal_day.py first)
"""
import json

import numpy as np

from campustwin.config import RUNS, load_assumptions
from campustwin.validation import save

a = load_assumptions()["walking_speed"]
v = np.array(json.loads((RUNS / "normal_day/replay.json").read_text())["agents"]["speed"])
ours = {"n": len(v), "mean": round(v.mean(), 3), "sd": round(v.std(), 3),
        "p5": round(np.percentile(v, 5), 2), "p50": round(np.percentile(v, 50), 2), "p95": round(np.percentile(v, 95), 2),
        "min": round(v.min(), 2), "max": round(v.max(), 2), "config": a}
published = {
    "weidmann_1993_free_speed": 1.34,                       # as quoted by Seyfried et al. 2005
    "seyfried_2005_single_person_manual": [1.24, 0.15],     # mean, sd; test persons told not to hurry
    "seyfried_2005_single_person_auto": [1.37, 0.21],
}
print(f"our sampled free speeds ({ours['n']:,} people): mean {ours['mean']} m/s, sd {ours['sd']}, "
      f"5-95% {ours['p5']}-{ours['p95']}, range {ours['min']}-{ours['max']}")
print(f"evacuation speeds (x{a['evacuation_factor']}): mean {ours['mean'] * a['evacuation_factor']:.2f} m/s")
print("published: Weidmann free speed 1.34 m/s; Seyfried et al. 2005 single walker 1.24 (sd 0.15) / 1.37 (sd 0.21) m/s")
inside = 1.24 <= ours["mean"] <= 1.37
print(f"mean inside the published 1.24-1.37 m/s: {inside}")
save("speeds", {"ours": ours, "published": published, "mean_inside": inside})
