"""Smoke test: a tiny version of every scenario, end to end, in a temporary output folder (real runs untouched).

    .venv/bin/python scripts/smoke_test.py          # ~1-2 min; exit code 0 = all scenarios produced their files

Checks that each run script finishes and writes replay.json (+ traj.bin for crowd runs) and an index entry.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable

FIRST = ("normal day", ["run_normal_day.py", "--agents", "400"], [])          # the others read this plan
REST = [
    ("evacuation", ["run_evacuation.py", "--agents", "200", "--mode", "preview"], ["traj.bin"]),
    ("event", ["run_event.py", "--attendance", "150", "--duration", "5", "--mode", "preview"], ["traj.bin"]),
    ("class change", ["run_class_change.py", "--agents", "400", "--mode", "preview"], ["traj.bin"]),
    ("canteen & library", ["run_facilities.py", "--agents", "400"], []),
    ("buses & parking", ["run_traffic.py", "--agents", "400"], []),
]


def run(name, cmd, extra, env):
    t = time.time()
    p = subprocess.run([PY, str(ROOT / "scripts" / cmd[0]), *cmd[1:]], env=env, capture_output=True, text=True)
    out = [l for l in p.stdout.splitlines() if l.startswith("wrote")]
    problems = [] if p.returncode == 0 else [f"exit code {p.returncode}: {p.stderr.strip().splitlines()[-1:]}"]
    if out:
        run_dir = Path(out[-1].split()[1])
        run_dir = run_dir if run_dir.is_absolute() else ROOT / run_dir
        run_dir = run_dir.parent if run_dir.suffix else run_dir               # some scripts print the file
        problems += [f"missing {f}" for f in ["replay.json", *extra] if not (run_dir / f).exists()]
    elif not problems:
        problems.append("no 'wrote <folder>' line")
    return name, time.time() - t, problems


def main():
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="campustwin-smoke-") as tmp:
        env = {**os.environ, "CAMPUSTWIN_OUTPUT": tmp, "PYTHONWARNINGS": "ignore"}
        results = [run(*FIRST, env)]
        if not results[0][2]:
            with ThreadPoolExecutor(len(REST)) as ex:
                results += list(ex.map(lambda r: run(*r, env), REST))
        idx = Path(tmp) / "runs/index.json"
        indexed = len(json.loads(idx.read_text())) if idx.exists() else 0
    bad = 0
    for name, secs, problems in results:
        bad += bool(problems)
        print(f"  {'FAIL' if problems else 'ok  '}  {name:<18} {secs:5.0f} s  {'; '.join(problems)}")
    print(f"{len(results) - bad}/{1 + len(REST)} scenarios ok, {indexed} runs indexed, "
          f"{time.time() - t0:.0f} s in total")
    sys.exit(1 if bad or len(results) < 1 + len(REST) else 0)


if __name__ == "__main__":
    main()
