"""Run manager (Stage 8): cache, queue, parallel runs, progress, cancel. Used by scripts/serve.py and the optimizer.

A run request = {scenario, args, whatif, mode ("full"|"preview"), seed (None = script default), frames (bool)}.
cache key = sha1 of that request (canonical JSON) -> output/runs/cache.json maps key -> run id. A request whose
run still exists on disk is answered instantly from the cache ("cached"), never re-simulated.

Each run is its own process (scripts/run_*.py), so runs in parallel use separate cores (cap: runs.max_parallel).
The scripts print '@@progress <pct> <phase>' lines (campustwin/timing.progress) and finish with 'wrote <dir>'.
"""
import hashlib
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

from campustwin import whatif
from campustwin.config import ROOT

CACHE = whatif.RUNS / "cache.json"
_cache_lock = threading.Lock()


def request(scenario: str, args: dict | None = None, wi: dict | None = None, mode: str = "full",
            seed: int | None = None, frames: bool = True) -> dict:
    """Normalised run request (only what changes the result goes into the cache key)."""
    _, flags, controls, _ = whatif.SCENARIOS[scenario]
    return {"scenario": scenario, "args": {k: v for k, v in (args or {}).items() if k in flags and v not in (None, "")},
            "whatif": {k: v for k, v in whatif.parse(json.dumps(wi or {})).items() if k in controls},
            "mode": mode if scenario in whatif.PREVIEW else "full", "seed": seed, "frames": frames}


def key(req: dict) -> str:
    return hashlib.sha1(json.dumps(req, sort_keys=True).encode()).hexdigest()[:16]


def cached(req: dict) -> str | None:
    """Run id for an identical earlier request whose output still exists, else None."""
    if not CACHE.exists():
        return None
    rid = json.loads(CACHE.read_text()).get(key(req))
    return rid if rid and (whatif.RUNS / rid / "replay.json").exists() and index_entry(rid) else None


def remember(req: dict, rid: str):
    with _cache_lock, whatif.locked("cache"):
        c = json.loads(CACHE.read_text()) if CACHE.exists() else {}
        c[key(req)] = rid
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps(c, indent=0))
        tmp.replace(CACHE)


def index_entry(rid: str) -> dict | None:
    f = whatif.RUNS / "index.json"
    return next((e for e in json.loads(f.read_text()) if e["id"] == rid), None) if f.exists() else None


class Job:
    """One run request and its live state: queued -> running -> done | error | cancelled (or cached)."""
    _n = 0

    def __init__(self, req: dict, label: str = ""):
        Job._n += 1
        self.id, self.req, self.label = f"j{Job._n}", req, label
        self.state, self.pct, self.phase = "queued", 0, "waiting in the queue"
        self.log, self.run_id, self.error, self.proc = [], None, None, None
        self.t_start = self.t_end = None

    def view(self) -> dict:
        return {"id": self.id, "label": self.label, "scenario": self.req["scenario"], "mode": self.req["mode"],
                "state": self.state, "pct": self.pct, "phase": self.phase, "log": self.log[-6:],
                "run_id": self.run_id, "error": self.error, "eta": whatif.SCENARIOS[self.req["scenario"]][3],
                "seconds": round((self.t_end or time.time()) - self.t_start, 1) if self.t_start else 0}


class Queue:
    """Runs jobs in subprocesses, at most `parallel` at once, in submission order."""

    def __init__(self, parallel: int = 1):
        self.parallel, self.jobs, self.lock = max(1, parallel), [], threading.Lock()

    def submit(self, req: dict, label: str = "") -> Job:
        job = Job(req, label)
        rid = cached(req)
        if rid:                                   # identical run already on disk: instant
            job.state, job.pct, job.phase, job.run_id = "cached", 100, "from cache", rid
        with self.lock:
            self.jobs.append(job)
        self._pump()
        return job

    def get(self, jid: str) -> Job | None:
        return next((j for j in self.jobs if j.id == jid), None)

    def cancel(self, jid: str) -> bool:
        job = self.get(jid)
        if not job or job.state not in ("queued", "running"):
            return False
        if job.proc:
            job.proc.terminate()
        job.state, job.phase = "cancelled", "cancelled"
        self._pump()
        return True

    def busy(self) -> bool:
        return any(j.state in ("queued", "running") for j in self.jobs)

    def wait(self, jobs: list[Job], on_update=None, poll: float = 1.0):
        while any(j.state in ("queued", "running") for j in jobs):
            if on_update:
                on_update(jobs)
            time.sleep(poll)
        if on_update:
            on_update(jobs)

    # ----- internals -----
    def _pump(self):
        with self.lock:
            running = sum(1 for j in self.jobs if j.state == "running")
            for j in self.jobs:
                if running >= self.parallel:
                    break
                if j.state == "queued":
                    j.state, j.phase, j.t_start = "running", "starting", time.time()
                    running += 1
                    threading.Thread(target=self._run, args=(j,), daemon=True).start()

    def _run(self, job: Job):
        r = job.req
        cmd = whatif.command(r["scenario"], r["args"], r["whatif"])
        cmd += ["--mode", r["mode"]] + (["--seed", str(r["seed"])] if r["seed"] is not None else []) \
            + ([] if r["frames"] else ["--no-frames"])
        job.proc = subprocess.Popen([sys.executable, "-u", "-W", "ignore", *cmd], cwd=ROOT, text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for line in job.proc.stdout:
            line = line.rstrip()
            if line.startswith("@@progress"):
                _, p, *phase = line.split(" ")
                job.pct, job.phase = int(p), " ".join(phase)
                continue
            if line and "rtree" not in line and "Retrying" not in line:
                job.log = (job.log + [line])[-40:]
            if line.startswith("wrote"):
                job.run_id = Path(line.split()[1]).name
        job.proc.wait()
        job.t_end = time.time()
        if job.state != "cancelled":
            if job.proc.returncode == 0 and job.run_id:
                job.state, job.pct, job.phase = "done", 100, "done"
                remember(r, job.run_id)
            else:
                job.state, job.error = "error", job.log[-1] if job.log else "failed"
        self._pump()
