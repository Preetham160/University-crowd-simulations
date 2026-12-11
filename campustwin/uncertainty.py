"""Stage 12: uncertainty (the same run with many random seeds) and, later, sensitivity (which assumption matters).

Ensemble = one scenario run N times with seeds seed0 .. seed0+N-1 through the run manager (cache + parallel
queue). Per metric: n, mean, median, sd, 5th-95th percentile and a bootstrap 95% confidence interval of the mean;
the chance that peak density goes over the danger threshold (Wilson interval); and a convergence check
(has the running mean settled?). Output: output/ensembles/<id>/{summary.json, runs.csv} + index.json.

What a seed changes: the scenario's own random draws (reaction times, floors, start spots, service times, arrival
draws). Who is in which building comes from the saved normal-day plan unless vary_day=True (then the day is
re-planned with the same seed too). These ranges show simulation randomness with ASSUMED inputs, not real-world
prediction. `batch` is injectable so tests can check the statistics without simulations.
"""
import csv
import hashlib
import io
import json
import math
import os

import numpy as np

from campustwin import calibration, runner, whatif
from campustwin.config import OUTPUT
from campustwin.optimize import kpi

OUT_ENS = OUTPUT / "ensembles"
NOTE = ("Based on {n} simulated runs with assumed inputs. These ranges show simulation randomness and "
        "assumed-input sensitivity, not real-world prediction.")

# ensemble name -> run scenario (canteen and library are the same canteen & library run, different metrics)
SCENARIO = {"evacuation": "evacuation", "event": "event", "class_change": "class_change",
            "canteen": "facilities", "library": "facilities"}
# ensemble name -> [(KPI key in metrics/compare.py, plain label, unit)]. Lower is better for all of them.
METRICS = {
    "evacuation": [("t_total", "Time until everyone is safe", "s"), ("t90", "Time until 90% are safe", "s"),
                   ("door_wait", "Longest wait at a door", "s"), ("peak", "Most crowded spot outside", "p/m2")],
    "event": [("worst_density", "Most crowded gate or path", "p/m2"), ("path_peak", "Most crowded path", "p/m2"),
              ("egress_all", "Time until everyone has left", "s")],           # + one density per gate (replay.json)
    "class_change": [("path_peak", "Most crowded path", "p/m2"), ("door_wait_mean", "Average wait at a door", "s"),
                     ("door_wait", "Longest wait at a door", "s"), ("late", "Late for class", "")],
    "canteen": [("canteen_wait", "Average wait in the canteen line", "s"), ("canteen_queue", "Longest canteen line", "")],
    "library": [("lib_wait", "Average wait to enter the library", "s"), ("lib_queue", "Longest line to enter the library", "")],
}
# the peak-density metric used for the "chance of going over the danger level" figure
DENSITY_METRIC = {"evacuation": "peak", "event": "worst_density", "class_change": "path_peak"}
# convergence: the CI half-width is "small" below 5% of the mean or below this many units (for means near 0)
ABS_TOL = {"s": 2.0, "p/m2": 0.05, "": 1.0, "%": 1.0}


# ------------------------------------------------------------------ statistics
def bootstrap_ci(values, n_boot: int = 2000, level: float = 0.95, seed: int = 0) -> tuple[float, float]:
    """Percentile bootstrap CI of the mean (resample the runs with replacement; fixed rng = reproducible)."""
    x = np.asarray(values, float)
    if len(x) < 2:
        return float(x[0]), float(x[0])
    means = np.random.default_rng(seed).choice(x, size=(n_boot, len(x)), replace=True).mean(axis=1)
    lo, hi = np.percentile(means, [100 * (1 - level) / 2, 100 * (1 + level) / 2])
    return float(lo), float(hi)


def describe(values, n_boot: int = 2000) -> dict:
    """n, mean, median, sd (sample), 5th/95th percentile, min, max, bootstrap 95% CI of the mean."""
    x = np.asarray([v for v in values if v is not None], float)
    if len(x) == 0:
        return {"n": 0}
    lo, hi = bootstrap_ci(x, n_boot)
    r = lambda v: round(float(v), 3)
    return {"n": len(x), "mean": r(x.mean()), "median": r(np.median(x)), "sd": r(x.std(ddof=1)) if len(x) > 1 else 0.0,
            "p5": r(np.percentile(x, 5)), "p95": r(np.percentile(x, 95)), "min": r(x.min()), "max": r(x.max()),
            "ci_lo": r(lo), "ci_hi": r(hi)}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score 95% interval for a proportion k/n (sensible even for 0/n and n/n)."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def risk(values, threshold: float, min_runs: int = 20) -> dict:
    """Chance that the value goes over `threshold`: count / n with its Wilson interval (+ a warning if n is small)."""
    x = [v for v in values if v is not None]
    k, n = sum(v > threshold for v in x), len(x)
    lo, hi = wilson(k, n)
    out = {"threshold": threshold, "over": k, "n": n, "p": round(k / n, 3) if n else None,
           "lo": round(lo, 3), "hi": round(hi, 3)}
    if n < min_runs:
        out["warning"] = f"Only {n} runs – too few to trust this chance (use at least {min_runs})."
    return out


def convergence(values, unit: str = "", n_boot: int = 1000, rel_tol: float = 0.05) -> dict:
    """Running mean and running 95% CI as runs are added (in seed order), and whether they have settled:
    settled = the running mean over the last quarter of the runs stays inside the final CI AND the final CI is
    narrow (half-width < rel_tol of the mean, or < ABS_TOL[unit] for means near 0)."""
    x = [float(v) for v in values if v is not None]
    n = len(x)
    if n < 4:
        return {"n": list(range(1, n + 1)), "mean": x, "lo": x, "hi": x, "settled": False,
                "note": f"Only {n} runs – too few to tell whether the result has settled."}
    ks = list(range(2, n + 1))
    mean = [round(float(np.mean(x[:k])), 3) for k in ks]
    cis = [bootstrap_ci(x[:k], n_boot) for k in ks]
    lo, hi = cis[-1]
    half = (hi - lo) / 2
    tail = mean[ks.index(max(2, math.ceil(0.75 * n))):]
    inside = all(lo - 1e-9 <= m <= hi + 1e-9 for m in tail)
    narrow = half <= max(rel_tol * abs(mean[-1]), ABS_TOL.get(unit, 1.0))
    settled = inside and narrow
    note = ("Settled: adding more runs no longer moves the average much." if settled else
            f"Not settled yet ({'the average still moves' if not inside else 'the range of the average is still wide'})"
            f" – try --n {2 * n}.")
    return {"n": ks, "mean": mean, "lo": [round(c[0], 3) for c in cis], "hi": [round(c[1], 3) for c in cis],
            "settled": settled, "note": note}


# ------------------------------------------------------------------ runs
def metric_values(name: str, entry: dict | None) -> dict:
    """{metric key: value} of one finished run (index entry KPIs; event gates read from the run's replay.json)."""
    if not entry:
        return {}
    vals = {k: kpi(entry, k) for k, _, _ in METRICS[name]}
    if name == "event":
        f = whatif.RUNS / entry["id"] / "replay.json"
        if f.exists():
            for g in json.loads(f.read_text()).get("gates", []):
                vals[f"gate:{g['name']}"] = g["peak_density"]
    return vals


def metric_label(name: str, key: str) -> tuple[str, str]:
    if key.startswith("gate:"):
        return f"Most crowded spot at {key[5:].split(' (')[0]}", "p/m2"
    return next((lab, u) for k, lab, u in METRICS[name] if k == key)


def reuse(req: dict) -> dict:
    """Same request with or without frames: reuse whichever is already on disk (never re-run / overwrite it)."""
    if runner.cached(req):
        return req
    other = {**req, "frames": not req["frames"]}
    return other if runner.cached(other) else req


def seed_request(name: str, args: dict, wi: dict, mode: str, seed: int, vary_day: bool) -> dict:
    """One ensemble member. The script's own default seed maps to the plain run id (cache key seed None, frames
    kept, like the optimizer) so the existing baseline run is reused, never overwritten."""
    sc = SCENARIO[name]
    w = {**wi, "day": {"seed": seed}} if vary_day else dict(wi)
    default = seed == whatif.DEFAULT_SEEDS[sc]
    return reuse(runner.request(sc, args, w, mode, None if default else seed, frames=default and not vary_day))


def queue_batch(parallel: int, progress=print):
    """Run requests through the run manager's queue (cache, at most `parallel` at once) -> index entries."""
    q = runner.Queue(parallel)

    def batch(reqs: list[dict]) -> list:
        jobs = [q.submit(r) for r in reqs]
        last = [-1]

        def update(js):
            done = sum(j.state in ("done", "cached", "error", "cancelled") for j in js)
            if done != last[0]:
                last[0] = done
                cached = sum(j.state == "cached" for j in js)
                progress(f"  {done}/{len(js)} runs finished ({cached} from the cache)")
        q.wait(jobs, on_update=update, poll=1.0)
        for j in jobs:
            if j.state == "error":
                progress(f"  run failed: {j.error}")
        return [runner.index_entry(j.run_id) if j.state in ("done", "cached") else None for j in jobs]
    return batch


def default_parallel(a: dict) -> int:
    return max(1, min(a["runs"]["max_parallel"], (os.cpu_count() or 2) - 1))


def ensemble(name: str, a: dict, args: dict | None = None, wi: dict | None = None, n: int = 20, seed0: int = 1,
             full: bool = False, vary_day: bool = False, batch=None, progress=print) -> dict:
    """Run the scenario with n seeds and summarise every metric. Returns the summary (see save())."""
    sc, args, wi = SCENARIO[name], dict(args or {}), dict(wi or {})
    mode = "full" if full or sc not in whatif.PREVIEW else "preview"
    cfg = a["uncertainty"]["ensemble"]
    seeds = list(range(seed0, seed0 + n))
    batch = batch or queue_batch(default_parallel(a), progress)
    entries = batch([seed_request(name, args, wi, mode, s, vary_day) for s in seeds])
    rows = [{"seed": s, "run_id": e["id"] if e else None, **metric_values(name, e)} for s, e in zip(seeds, entries)]

    keys = [k for k, _, _ in METRICS[name]] + sorted({k for r in rows for k in r if k.startswith("gate:")})
    metrics = []
    for k in keys:
        label, unit = metric_label(name, k)
        vals = [r.get(k) for r in rows]
        metrics.append({"key": k, "label": label, "unit": unit, **describe(vals, cfg["bootstrap"]),
                        "convergence": convergence(vals, unit)})
    th = a["density_thresholds"]
    dk = DENSITY_METRIC.get(name)
    dvals = [r.get(dk) for r in rows] if dk else []
    ok = sum(e is not None for e in entries)
    return {
        "name": name, "scenario": sc, "label": label_of(name, args), "args": args, "whatif": wi, "mode": mode,
        "seeds": seeds, "seed0": seed0, "n": ok, "n_requested": n, "failed": n - ok, "vary_day": vary_day,
        "what_varies": ("the scenario's own random draws and the normal-day plan (who is where)" if vary_day else
                        "the scenario's own random draws (reaction times, floors, start spots, service or arrival "
                        "times); who is in which building comes from the saved normal-day plan"
                        if sc != "event" else "the scenario's own random draws (arrival times, origins, speeds, spots)"),
        "note": NOTE.format(n=ok),
        "preview_note": "Fast Preview – approximate (use --full for Full Accuracy)" if mode == "preview" else None,
        "measured": calibration.fingerprint(), "model": runner.MODEL_VERSION.get(sc),
        "thresholds": th, "metrics": metrics,
        "risk": {"metric": dk, "label": metric_label(name, dk)[0],
                 "danger": risk(dvals, th["danger"], cfg["min_runs_for_chance"]),
                 "warn": risk(dvals, th["warn"], cfg["min_runs_for_chance"])} if dk else None,
        "runs": rows,
    }


def label_of(name: str, args: dict) -> str:
    title = {"evacuation": "Evacuation", "event": "Event", "class_change": "Class change",
             "canteen": "Canteen", "library": "Library"}[name]
    return " · ".join([title] + [str(v) for v in args.values()])


# ------------------------------------------------------------------ output
def fmt(v, unit: str) -> str:
    if v is None:
        return "–"
    if unit == "s" and v < 10:
        return f"{v:.1f} s"                    # short waits: 0.4 s, not 0:00
    if unit == "s":
        v = int(round(v))
        return f"{v // 60}:{v % 60:02d}"
    return f"{v:.2f} p/m²" if unit == "p/m2" else f"{round(v, 1):g}"


def runs_csv(s: dict) -> str:
    """One row per seed: seed, run id, every parameter, every metric (enough to reproduce each run)."""
    keys = [m["key"] for m in s["metrics"]]
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["seed", "run_id", "scenario", "mode", "vary_day", *[f"arg_{k}" for k in s["args"]], "whatif", *keys])
    for r in s["runs"]:
        w.writerow([r["seed"], r["run_id"], s["scenario"], s["mode"], s["vary_day"], *s["args"].values(),
                    json.dumps(s["whatif"]) if s["whatif"] else "", *[r.get(k) for k in keys]])
    return f.getvalue()


def ensemble_id(s: dict) -> str:
    h = hashlib.sha1(json.dumps([s["name"], s["args"], s["whatif"], s["mode"], s["seeds"], s["vary_day"],
                                 s["measured"]], sort_keys=True).encode()).hexdigest()[:6]
    return f"{s['name']}-{h}"


def save(s: dict, out=OUT_ENS) -> str:
    """out/<id>/summary.json + runs.csv, and out/index.json (newest last) for the viewer; returns the id."""
    eid = s["id"] = ensemble_id(s)
    d = out / eid
    d.mkdir(parents=True, exist_ok=True)
    (d / "summary.json").write_text(json.dumps(s, indent=1))
    (d / "runs.csv").write_text(runs_csv(s))
    f = out / "index.json"
    idx = [x for x in (json.loads(f.read_text()) if f.exists() else []) if x["id"] != eid]
    idx.append({"id": eid, "name": s["name"], "scenario": s["scenario"], "label": s["label"], "n": s["n"],
                "mode": s["mode"]})
    f.write_text(json.dumps(idx, indent=1))
    return eid


def report(s: dict) -> str:
    """Plain-language text summary for the terminal."""
    L = [s["label"] + f"  ({s['n']} runs, seeds {s['seeds'][0]}–{s['seeds'][-1]}, "
         f"{'Fast Preview – approximate' if s['mode'] == 'preview' else 'Full Accuracy'})",
         s["note"], f"What changes between runs: {s['what_varies']}."]
    if s["failed"]:
        L.append(f"WARNING: {s['failed']} runs failed and are left out.")
    for m in s["metrics"]:
        if not m["n"]:
            continue
        u = m["unit"]
        L.append(f"- {m['label']}: middle {fmt(m['median'], u)}, 90% of runs between {fmt(m['p5'], u)} and "
                 f"{fmt(m['p95'], u)}; average {fmt(m['mean'], u)} (95% sure it is between {fmt(m['ci_lo'], u)} and "
                 f"{fmt(m['ci_hi'], u)}; sd {fmt(m['sd'], u) if u != 's' else f'{m["sd"]:.0f} s'}). "
                 f"{m['convergence']['note']}")
    if s["risk"]:
        for lvl in ("danger", "warn"):
            r = s["risk"][lvl]
            L.append(f"- Chance that '{s['risk']['label'].lower()}' goes over the {lvl} level ({r['threshold']:g} p/m²): "
                     f"{r['over']} of {r['n']} runs = {100 * (r['p'] or 0):.0f}% (95% interval {100 * r['lo']:.0f}–"
                     f"{100 * r['hi']:.0f}%)." + (f" {r['warning']}" if r.get("warning") else ""))
    return "\n".join(L)
