"""Static demo build for hosting (e.g. Vercel): pre-computed runs only, no Python server.

.venv/bin/python scripts/build_static.py                     # all runs in output/runs/index.json -> dist/
.venv/bin/python scripts/build_static.py --runs "evac-*" "event-stadium-3000-1800" normal_day
.venv/bin/python scripts/build_static.py --frame-step 2      # every 2nd frame of the moving-people files (half size)

dist/ layout = the same relative paths the viewer uses with scripts/serve.py, so dist/ can be the site root:
  index.html (-> web/) · web/ · data/campus.json · output/runs/index.json · output/runs/<id>/{replay.json, traj.bin}
dist/web/index.html gets window.CAMPUSTWIN_STATIC: the viewer then calls no /api endpoint, shows a demo banner
and hides What-if / Best change / Ask (they need the local app).

Files in output/ are never changed. A traj.bin over --max-file-mb is thinned (every k-th frame kept) and the run's
replay.json gets "traj_segments" so the people still move at the right times (charts keep full detail).
"""
import argparse
import fnmatch
import json
import math
import re
import shutil
import sys
from pathlib import Path

import numpy as np
import yaml

from campustwin import calibration
from campustwin.config import ROOT, RUNS

DIST = ROOT / "dist"
HOSTING_LIMITS_MB = {"Vercel Hobby (CLI upload)": 100, "Vercel Pro (CLI upload)": 1000}
SECRET = re.compile(rb"sk-ant-[A-Za-z0-9_-]{10,}|CAMPUSTWIN_ANTHROPIC_KEY\s*=\s*\S")


def frame_segments(replay: dict) -> list[dict]:
    """Frame timing of traj.bin, as the viewer reads it ([{t0, dt, f0, n}])."""
    if "segments" in replay:
        return replay["segments"]
    m = replay["meta"]                                   # evacuation: frame k at (k+1)*frame_dt after the alarm
    return [{"t0": m["frame_dt"], "dt": m["frame_dt"], "f0": 0, "n": m["frames"]}]


def thin(traj: Path, replay: dict, step: int) -> tuple[bytes, list[dict], str]:
    """Keep every step-th frame of each segment -> (bytes, new segments, what was lost)."""
    n = replay["meta"]["agents"]
    xy = np.fromfile(traj, dtype=np.int16).reshape(-1, n, 2)
    keep, segs, f0 = [], [], 0
    for s in frame_segments(replay):
        idx = list(range(s["f0"], s["f0"] + s["n"], step))
        keep += idx
        segs.append({"t0": s["t0"], "dt": s["dt"] * step, "f0": f0, "n": len(idx)})
        f0 += len(idx)
    dts = sorted({s["dt"] for s in frame_segments(replay)})
    lost = (f"kept 1 frame in {step} (people positions every {', '.join(f'{d * step:g}' for d in dts)} s "
            f"instead of {', '.join(f'{d:g}' for d in dts)} s; the last <{step} frames of each part dropped)")
    return xy[keep].tobytes(), segs, lost


def wanted(run_id: str, patterns: list[str] | None) -> bool:
    return patterns is None or any(fnmatch.fnmatch(run_id, p) for p in patterns)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", nargs="+", help="run ids or patterns (default: every run in index.json)")
    ap.add_argument("--frame-step", type=int, default=1, help="keep every N-th frame of every traj.bin")
    ap.add_argument("--max-file-mb", type=float, default=50, help="thin any traj.bin bigger than this")
    ap.add_argument("--out", type=Path, default=DIST)
    a = ap.parse_args()

    out: Path = a.out.resolve()
    protected = [ROOT / d for d in ("web", "data", "output", "campustwin", "scripts", "config")] + [RUNS]
    if out == ROOT or out in ROOT.parents or any(out == p or p in out.parents for p in protected):
        sys.exit(f"refusing to replace {out} (it holds the project's own files)")
    if out.exists():
        shutil.rmtree(out)

    # viewer + campus model
    shutil.copytree(ROOT / "web", out / "web", ignore=shutil.ignore_patterns(".*"))
    (out / "data").mkdir(parents=True)
    shutil.copy2(ROOT / "data" / "campus.json", out / "data" / "campus.json")
    (out / "index.html").write_text(
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>CampusTwin</title>'
        '<link rel="icon" href="data:,">'
        '<meta http-equiv="refresh" content="0; url=web/"><script>location.replace("web/" + location.search)</script>'
        '</head><body><a href="web/">Open the CampusTwin viewer</a></body></html>\n')

    # static flag + calibration count for the notice (the server normally answers /api/calibration)
    cal = calibration.status(yaml.safe_load((ROOT / "config" / "assumptions.yaml").read_text()))
    flag = {"calibration": {"measured": cal["measured"], "inputs": cal["inputs"],
                            "keys": [e["key"] for e in calibration.entries()]}}
    page = out / "web" / "index.html"
    html = page.read_text()
    html = html.replace("</head>", f"  <script>window.CAMPUSTWIN_STATIC = {json.dumps(flag)};</script>\n</head>", 1)
    page.write_text(html)

    # runs: chosen index entries + the normal-day plans they read (meta.source), recursively
    index = json.loads((RUNS / "index.json").read_text())
    chosen = [e for e in index if wanted(e["id"], a.runs) and (RUNS / e["id"] / "replay.json").exists()]
    todo, done, notes = [e["id"] for e in chosen], set(), []
    while todo:
        rid = todo.pop()
        if rid in done:
            continue
        done.add(rid)
        src, dst = RUNS / rid, out / "output" / "runs" / rid
        dst.mkdir(parents=True)
        replay = json.loads((src / "replay.json").read_text())
        if (s := replay["meta"].get("source")) and (RUNS / s / "replay.json").exists():
            todo.append(s)
        traj = src / "traj.bin"
        if traj.exists():
            mb = traj.stat().st_size / 1e6
            step = max(a.frame_step, math.ceil(mb / a.max_file_mb))
            if step > 1:
                data, segs, lost = thin(traj, replay, step)
                replay["traj_segments"] = segs
                (dst / "traj.bin").write_bytes(data)
                notes.append(f"{rid}: traj.bin {mb:.0f} -> {len(data) / 1e6:.0f} MB, {lost}")
            else:
                shutil.copy2(traj, dst / "traj.bin")
        # same content, written compactly (no indentation): nothing is lost
        (dst / "replay.json").write_text(json.dumps(replay, separators=(",", ":")))
    ids = {e["id"] for e in chosen}
    (out / "output" / "runs" / "index.json").write_text(json.dumps([e for e in index if e["id"] in ids]))
    # Stage 12: Uncertainty sheet results (small JSON summaries + CSVs, copied as they are)
    for kind in ("ensembles", "sensitivity"):
        src = RUNS.parent / kind
        if (src / "index.json").exists():
            shutil.copytree(src, out / "output" / kind)

    # safety: no secrets, no .env files
    files = [p for p in out.rglob("*") if p.is_file()]
    bad = [p for p in files if p.name.startswith(".env") or p.name.endswith(".env")]
    bad += [p for p in files if p.suffix in (".html", ".js", ".css", ".json") and SECRET.search(p.read_bytes())]
    if bad:
        shutil.rmtree(out)
        sys.exit(f"STOPPED: secret-looking content in {[str(p.relative_to(out)) for p in bad]} (dist/ removed)")

    # report
    total = sum(p.stat().st_size for p in files)
    print(f"wrote {out}: {len(ids)} runs listed ({len(done)} folders incl. the plans they read), "
          f"{len(files)} files, {total / 1e6:.1f} MB")
    for n in notes:
        print("  reduced:", n)
    for p in sorted(files, key=lambda p: -p.stat().st_size):
        if p.stat().st_size > 50e6:
            print(f"  WARNING: {p.relative_to(out)} is {p.stat().st_size / 1e6:.0f} MB (> 50 MB)")
    for name, mb in HOSTING_LIMITS_MB.items():
        print(f"  {name} limit {mb} MB: {'fits' if total / 1e6 <= mb else 'TOO BIG'}")


if __name__ == "__main__":
    main()
