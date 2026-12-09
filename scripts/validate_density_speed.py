"""Validation 3: walking speed vs local crowd density (the "fundamental diagram") in our crowd runs,
compared with Weidmann's (1993) curve.

    .venv/bin/python scripts/validate_density_speed.py [run ids ...]     # default: event + class change + fire drill

Speed = distance between consecutive 1 s frames. Density = our 3x3 m measure around each person (as in the viewer).
Only people who are already walking count (from their first move > 0.1 m until they vanish), so people still waiting
for their reaction time do not pull the speeds down. People inside a venue (event ingress) are not in the 1 s frames.
"""
import sys

import numpy as np

from campustwin.config import RUNS
from campustwin.metrics.density import DensityGrid
from campustwin.replay_io import read_replay, read_traj
from campustwin.validation import save, weidmann_speed

RUNS_DEFAULT = ["event-stadium-3000-1800", "class-change-p3-5000", "evac-main-block-1130-5000"]
BINS = [0, 0.25, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 6.0]


def pairs(run_id: str):
    """(density, speed) for every walking person in every pair of consecutive 1 s frames."""
    rep = read_replay(run_id)
    t, xy = read_traj(run_id, rep)
    ok = ~np.isnan(xy[..., 0])
    on = xy[ok]
    grid = DensityGrid((on[:, 0].min() - 2, on[:, 1].min() - 2, on[:, 0].max() + 2, on[:, 1].max() + 2))
    started = np.zeros(xy.shape[1], dtype=bool)
    rho_all, v_all = [], []
    for k in range(len(t) - 1):
        dt = t[k + 1] - t[k]
        if dt != 1:                                       # only the 1 s frames (skip coarse ingress frames)
            continue
        both = ok[k] & ok[k + 1]
        step = np.linalg.norm(xy[k + 1] - xy[k], axis=1)
        started |= both & (step > 0.1)
        use = both & started
        if not use.any():
            continue
        d = grid.density(xy[k][ok[k]])
        p = xy[k][use]
        ix = ((p[:, 0] - grid.x0) / grid.cell).astype(int)
        iy = ((p[:, 1] - grid.y0) / grid.cell).astype(int)
        rho_all.append(d[iy, ix])
        v_all.append(step[use] / dt)
    return np.concatenate(rho_all), np.concatenate(v_all)


def main():
    ids = sys.argv[1:] or [r for r in RUNS_DEFAULT if (RUNS / r / "traj.bin").exists()]
    rho, v = map(np.concatenate, zip(*(pairs(r) for r in ids)))
    print(f"runs: {', '.join(ids)}  ({len(v):,} person-seconds of walking)")
    print("density (p/m²)   samples   our mean speed (m/s)   Weidmann (m/s)   ours / Weidmann")
    rows = []
    for lo, hi in zip(BINS, BINS[1:]):
        m = (rho >= lo) & (rho < hi)
        if m.sum() < 50:
            continue
        mid = float(np.median(rho[m]))
        ours, wm = float(v[m].mean()), float(weidmann_speed(mid))
        rows.append({"bin": [lo, hi], "median_density": round(mid, 2), "n": int(m.sum()), "speed": round(ours, 2),
                     "speed_p25": round(float(np.percentile(v[m], 25)), 2), "speed_p75": round(float(np.percentile(v[m], 75)), 2),
                     "weidmann": round(wm, 2)})
        print(f"{lo:4.2f}-{hi:<4.2f}       {m.sum():9,}   {ours:5.2f} ({rows[-1]['speed_p25']:.2f}-{rows[-1]['speed_p75']:.2f})"
              f"          {wm:5.2f}            {ours / wm:4.2f}")
    save("density_speed", {"runs": ids, "rows": rows, "max_density_seen": round(float(rho.max()), 2)})


if __name__ == "__main__":
    main()
