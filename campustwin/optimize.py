"""Stage 9 optimizer (AI feature A): test variants of a scenario, rank them by one metric, recommend a change.

Simple and transparent, no ML:
  1. baseline (cached)
  2. screening — Fast Preview where available (evacuation, event, class change), all in parallel, at most
     `budget` runs: every single change first (randomly sampled if too many), then combinations of the best few
  3. verification — the top_k in Full Accuracy with `seeds` seeds each (+ the baseline), ranked by Full means
  4. noise — a gain counts only if it beats noise_factor x the baseline's seed-to-seed std AND the seed ranges
     do not overlap; otherwise the result says "within noise".
Search ranges and cost labels: config/assumptions.yaml `optimizer` (ASSUMPTIONS). Runs go through campustwin.runner
(cache + parallel queue). `batch` is injectable so tests can run the search logic without simulations.
"""
import csv
import hashlib
import io
import itertools
import json
import random
import statistics
import time

from campustwin import runner, whatif
from campustwin.config import ROOT

OUT = ROOT / "output/optimizer"

# metric id -> (KPI key in metrics/compare.py, label, which variant families apply). Lower is better for all.
METRICS = {
    "evacuation": {"clear_time": ("t_total", "time until everyone is safe", ["exit_add", "exit_width"]),
                   "door_wait": ("door_wait", "longest wait at a door", ["exit_add", "exit_width"])},
    "event": {"peak_density": ("worst_density", "crowding at the busiest gate or path", ["gate_shift", "gate_close", "gate_width"]),
              "clear_time": ("egress_all", "time until everyone has left", ["gate_shift", "gate_close", "gate_width"])},
    "class_change": {"path_density": ("path_peak", "crowding on the busiest path", ["offsets", "exit_add", "exit_width"]),
                     "queue_time": ("door_wait_mean", "average wait at a door", ["offsets", "exit_add", "exit_width"]),
                     "corridor_density": ("corridor", "corridor crowding (a rough estimate, not simulated)",
                                          ["offsets", "exit_add", "exit_width"])},
    "facilities": {"canteen_queue_time": ("canteen_wait", "average wait in the canteen queue", ["counters", "offsets"]),
                   "library_queue_time": ("lib_wait", "average wait to enter the library", ["library_gates", "offsets"])},
    "traffic": {"gate_wait": ("gate_am", "average wait for vehicles at the gate in the morning", ["extra_shuttles", "gate_check"]),
                "gate_queue": ("gate_queue_max", "longest queue of vehicles at the gate in the morning", ["extra_shuttles", "gate_check"])},
}
FILTERS = {"all": {"free", "low", "medium", "construction"}, "no_construction": {"free", "low", "medium"},
           "free_only": {"free"}}


# ------------------------------------------------------------------ variants
def variants(scenario: str, metric: str, a: dict, campus: dict, cost_filter: str = "all") -> list[dict]:
    """All single changes for this scenario/metric: [{name, wi, slot, cost, category}]. slot = what it changes
    (two variants with the same slot are alternatives and are never combined)."""
    oc, out = a["optimizer"], []
    fam = METRICS[scenario][metric][2]
    V = oc["variants"]
    short = lambda s: s.split(" (")[0]
    gates = [p for p in campus["points"] if p["kind"] == "gate" and not p.get("internal")]

    def add(family, name, wi, slot):
        c = oc["costs"][V[family]["cost"]]
        out.append({"name": name, "wi": wi, "slot": slot, "family": family, "cost": c["label"], "category": c["category"]})

    if "offsets" in fam:
        for b in a["timetable"]["department_offset_min"]:
            for v in V["offsets"]["values"]:
                add("offsets", f"Start {short(b)} classes {v} minutes later", {"offsets": {b: v}}, f"offset:{b}")
    for b in oc["exit_candidates"] if "exit_add" in fam else []:
        add("exit_add", f"Add an exit to {short(b)}", {"exit_delta": {b: V["exit_add"]["delta"]}}, f"exit:{b}")
    for b in oc["exit_candidates"] if "exit_width" in fam else []:
        w = V["exit_width"]["width_m"]
        add("exit_width", f"Widen the doors of {short(b)} to {w:g} m", {"exit_width": {b: w}}, f"width:{b}")
    if "gate_shift" in fam:
        for g1, g2 in itertools.permutations([g["name"] for g in gates], 2):
            f = V["gate_shift"]["fraction"]
            add("gate_shift", f"Send {'half' if f == 0.5 else f'{int(100 * f)}%'} of the people who use {short(g1)} to {short(g2)}",
                {"gate_shift": [[g1, g2, f]]}, f"shift:{g1}")
    for g in gates if "gate_close" in fam else []:
        add("gate_close", f"Close {short(g['name'])}", {"closed_gates": [g["name"]]}, f"gate:{g['name']}")
    for g in gates if "gate_width" in fam else []:
        w = (g.get("width_m") or 4) + V["gate_width"]["add_m"]
        add("gate_width", f"Widen {short(g['name'])} to {w:g} m", {"gate_width": {g["name"]: w}}, f"gatew:{g['name']}")
    for p, n in a["facilities"]["canteen"]["counters"].items() if "counters" in fam else []:
        for k in V["counters"]["add"]:
            add("counters", f"Add {k} food counter{'s' if k > 1 else ''} at {p} ({n + k} in total)", {"counters": {p: n + k}}, f"counters:{p}")
    if "library_gates" in fam:
        n = a["facilities"]["library"]["entry_gates"]
        for k in V["library_gates"]["add"]:
            add("library_gates", f"Add {k} entry gate{'s' if k > 1 else ''} at the library ({n + k} in total)", {"library_gates": n + k}, "libgates")
    for v in V["extra_shuttles"]["values"] if "extra_shuttles" in fam else []:
        add("extra_shuttles", f"Run {v} extra buses", {"extra_shuttles": v}, "shuttles")
    for v in V["gate_check"]["values"] if "gate_check" in fam else []:
        add("gate_check", f"Speed up the gate security check to {v:g} seconds per car", {"gate_check": v}, "gatecheck")
    return [v for v in out if v["category"] in FILTERS[cost_filter]]


def combine(vs: list[dict]) -> dict:
    """One variant made of several single changes (different slots)."""
    wi = {}
    for v in vs:
        for k, val in v["wi"].items():
            if isinstance(val, dict):
                wi[k] = {**wi.get(k, {}), **val}
            elif isinstance(val, list):
                wi[k] = wi.get(k, []) + val
            else:
                wi[k] = val
    rank = ["free", "low", "medium", "construction"]
    worst = max(vs, key=lambda v: rank.index(v["category"]))
    return {"name": combined_name(vs), "wi": wi, "slot": "+".join(v["slot"] for v in vs),
            "family": "combo", "cost": worst["cost"],
            "category": worst["category"], "parts": len(vs)}


def and_list(xs: list[str]) -> str:
    """['a'] -> 'a'; ['a', 'b', 'c'] -> 'a, b and c'."""
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def combined_name(vs: list[dict]) -> str:
    """'Start classes 5 minutes later in Main Block and East Block, and add 1 food counter at TFC'."""
    by_min, parts = {}, []
    for v in vs:
        if v["family"] == "offsets":
            (b, m), = v["wi"]["offsets"].items()
            by_min.setdefault(m, []).append(b.split(" (")[0])
        else:
            parts.append(v["name"])
    parts = [f"Start classes {m} minutes later in {and_list(bs)}" if len(bs) > 1 else f"Start {bs[0]} classes {m} minutes later"
             for m, bs in by_min.items()] + parts
    parts = [parts[0]] + [p[0].lower() + p[1:] for p in parts[1:]]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + (", and " if len(parts) > 2 else " and ") + parts[-1]


def rank_rows(rows: list[dict]) -> list[dict]:
    """Lower metric is better; rows without a value (failed runs) go last."""
    return sorted(rows, key=lambda r: (r["value"] is None, r["value"] if r["value"] is not None else 0))


def kpi(entry: dict | None, key: str):
    if not entry:
        return None
    return next((k["v"] for k in entry["kpis"] if k["k"] == key), None)


# ------------------------------------------------------------------ the search
def optimize(scenario: str, metric: str, a: dict, campus: dict, *, args: dict | None = None, budget: int | None = None,
             seeds: int | None = None, cost_filter: str = "all", batch=None, progress=lambda *_: None,
             cancelled=lambda: False) -> dict:
    """Run the search. batch(requests, phase) -> list of index entries (None = failed); default: runner queue."""
    oc = a["optimizer"]
    budget = budget or oc["budget"]
    seeds = seeds or oc["seeds"]
    key, label, _ = METRICS[scenario][metric]
    args = {**oc["defaults"][scenario], **(args or {})}
    screen_mode = "preview" if scenario in whatif.PREVIEW else "full"
    batch = batch or queue_batch(a, progress, cancelled)
    rng = random.Random(oc["random_seed"])
    t0 = time.time()
    req = lambda wi, mode=screen_mode, seed=None, frames=False: runner.request(scenario, args, wi, mode, seed, frames)

    # 1-2a. baseline + single changes (sampled if they do not fit; room is kept for combinations)
    singles = variants(scenario, metric, a, campus, cost_filter)
    reserve = min(4, max(0, budget - 2)) if len(singles) > 1 else 0
    room = max(0, budget - 1 - reserve)
    tested_all = len(singles) <= room
    if not tested_all:
        singles = rng.sample(singles, room)
    entries = batch([req({})] + [req(v["wi"]) for v in singles], "trying each change on its own")
    base = kpi(entries[0], key)
    rows = [{**v, "value": kpi(e, key), "mode": screen_mode, "run_id": e and e["id"]} for v, e in zip(singles, entries[1:])]
    runs_used = 1 + len(singles)

    # 2b. combinations of the best few improving singles (different slots), within the remaining budget
    good = [r for r in rank_rows(rows) if r["value"] is not None and base is not None and r["value"] < base]
    best, slots = [], set()
    for r in good:
        if r["slot"] not in slots:
            best.append(r)
            slots.add(r["slot"])
        if len(best) == oc["combine_top"]:
            break
    combos = [combine(list(c)) for n in range(2, len(best) + 1) for c in itertools.combinations(best, n)]
    combos = combos[:max(0, budget - runs_used)]
    if combos and not cancelled():
        ce = batch([req(c["wi"]) for c in combos], "trying the best changes together")
        rows += [{**c, "value": kpi(e, key), "mode": screen_mode, "run_id": e and e["id"]} for c, e in zip(combos, ce)]
        runs_used += len(combos)
    for r in rows:
        r["pct"] = None if r["value"] is None or not base else round(100 * (r["value"] - base) / base, 1)
    rows = rank_rows(rows)

    # 3. verification in Full Accuracy: top_k + baseline, `seeds` seeds each (default seed keeps frames for the viewer)
    # only variants that beat the baseline in screening are worth Full Accuracy runs
    top = [r for r in rows if r["value"] is not None and base is not None and r["value"] < base][:oc["top_k"]]
    seed_list = [None] + [101 * k for k in range(1, seeds)]
    vreq = [req({}, "full", s, s is None) for s in seed_list]
    for r in top:
        vreq += [req(r["wi"], "full", s, s is None) for s in seed_list]
    ve = batch(vreq, "re-checking the best changes carefully") if top and not cancelled() else []
    groups = [ve[i:i + len(seed_list)] for i in range(0, len(ve), len(seed_list))]
    base_vals = [kpi(e, key) for e in (groups[0] if groups else [])]
    base_vals = [v for v in base_vals if v is not None]
    base_mean = statistics.mean(base_vals) if base_vals else None
    noise = statistics.pstdev(base_vals) if len(base_vals) > 1 else 0.0
    verified = []
    for r, g in zip(top, groups[1:]):
        vals = [v for v in (kpi(e, key) for e in g) if v is not None]
        if not vals or base_mean is None:
            continue
        mean = statistics.mean(vals)
        gain = base_mean - mean
        real = gain > oc["noise_factor"] * noise and max(vals) < min(base_vals)
        worse = -gain > oc["noise_factor"] * noise and min(vals) > max(base_vals)
        verified.append({**r, "mode": "full", "value": round(mean, 2), "min": min(vals), "max": max(vals),
                         "n_seeds": len(vals), "pct": round(100 * (mean - base_mean) / base_mean, 1) if base_mean else None,
                         "within_noise": not real and not worse, "worse": worse, "run_id": g[0] and g[0]["id"], "screen_value": r["value"]})
    verified = rank_rows(verified)

    # 4. recommendation (only a real, verified gain)
    rec = next((v for v in verified if not v["within_noise"] and v["value"] < base_mean), None)
    base_id = groups[0][0]["id"] if groups and groups[0] and groups[0][0] else None
    unit = next((k["unit"] for k in (entries[0] or {}).get("kpis", []) if k["k"] == key), "")
    result = {
        "scenario": scenario, "metric": metric, "metric_label": label, "unit": unit, "args": args,
        "budget": budget, "seeds": seeds, "cost_filter": cost_filter, "screen_mode": screen_mode,
        "runs_screening": runs_used, "runs_verification": len(vreq) if ve else 0, "sampled": not tested_all,
        "baseline": {"preview" if screen_mode == "preview" else "screen": base, "full_mean": base_mean,
                     "full_min": min(base_vals, default=None), "full_max": max(base_vals, default=None),
                     "noise_std": round(noise, 3), "run_id": base_id},
        "verified": verified, "screened": rows, "cancelled": cancelled(),
        "recommendation": rec and {**rec, "sentence": sentence(rec, label, unit, base_mean)},
        "no_recommendation": None if rec else no_rec_sentence(verified, label, unit, noise),
        "seconds": round(time.time() - t0, 1),
    }
    return result


# ------------------------------------------------------------------ text, files, runner glue
def fmt(v, unit):
    if v is None:
        return "–"
    if unit == "s":
        s = int(v + 0.5)                       # round halves up, like the viewer
        return f"{s // 60}:{s % 60:02d}"
    if unit == "p/m2":
        return f"{v:.2f} people/m²"
    return f"{v:,.0f}"


def sentence(r: dict, label: str, unit: str, base: float) -> str:
    """One plain-language sentence a non-expert can read."""
    return (f"{r['name']}. This should reduce the {label} from {fmt(base, unit)} to about {fmt(r['value'], unit)}, "
            f"which is {abs(r['pct']):.0f}% better. In {r['n_seeds']} repeat runs the result always stayed "
            + (f"at {fmt(r['min'], unit)}" if fmt(r['min'], unit) == fmt(r['max'], unit)
               else f"between {fmt(r['min'], unit)} and {fmt(r['max'], unit)}")
            + ", so the improvement is real and not just chance. "
            + f"Cost: {r['cost'][0].lower() + r['cost'][1:]}.")


def no_rec_sentence(verified: list[dict], label: str, unit: str, noise: float) -> str:
    if not verified:
        return (f"None of the changes we tried reduced the {label}. The current setup is already the best "
                f"of these options.")
    if all(v.get("worse") for v in verified):
        return f"When we checked them carefully, all of the best changes made the {label} worse. Keep the current setup."
    b = verified[0]
    return (f"There is no clear winner. The best change was “{b['name'][0].lower() + b['name'][1:]}”, which gave "
            f"{fmt(b['value'], unit)}. But the result naturally varies by about ±{fmt(noise, unit)} from one run to "
            f"the next, so this difference is too small to trust.")


def csv_text(res: dict) -> str:
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["rank", "variant", "parameters", "metric", "value", "unit", "pct_vs_baseline", "cost", "mode",
                "seeds", "min", "max", "within_noise", "run_id"])
    w.writerow([0, "baseline", "", res["metric_label"], res["baseline"]["full_mean"], res["unit"], 0, "", "full",
                res["seeds"], res["baseline"]["full_min"], res["baseline"]["full_max"], "", res["baseline"]["run_id"]])
    for i, r in enumerate(res["verified"] + res["screened"], 1):
        w.writerow([i, r["name"], whatif.describe(r["wi"]), res["metric_label"], r["value"], res["unit"], r["pct"],
                    r["cost"], r["mode"] if r["mode"] == "full" else "preview – approximate", r.get("n_seeds", 1),
                    r.get("min"), r.get("max"), r.get("within_noise", ""), r["run_id"]])
    return f.getvalue()


def save(res: dict) -> str:
    """output/optimizer/<id>/{result.json, table.csv} + output/optimizer/index.json; returns the id."""
    h = hashlib.sha1(json.dumps([res["scenario"], res["metric"], res["args"], res["budget"], res["seeds"],
                                 res["cost_filter"]], sort_keys=True).encode()).hexdigest()[:6]
    oid = f"{res['scenario']}-{res['metric']}-{h}"
    d = OUT / oid
    d.mkdir(parents=True, exist_ok=True)
    res["id"] = oid
    (d / "result.json").write_text(json.dumps(res, indent=1))
    (d / "table.csv").write_text(csv_text(res))
    f = OUT / "index.json"
    idx = [x for x in (json.loads(f.read_text()) if f.exists() else []) if x["id"] != oid]
    idx.append({"id": oid, "scenario": res["scenario"], "metric": res["metric"], "label": res["metric_label"],
                "recommended": res["recommendation"] and res["recommendation"]["name"]})
    f.write_text(json.dumps(idx, indent=1))
    return oid


def queue_batch(a: dict, progress, cancelled):
    """Default batch runner: the run manager's queue, cores-1 in parallel, with progress and cancel."""
    q = runner.Queue(a["runs"]["max_parallel"])

    def batch(reqs: list[dict], phase: str) -> list:
        jobs = [q.submit(r) for r in reqs]

        def update(js):
            if cancelled():
                for j in js:
                    q.cancel(j.id)
            done = sum(j.state in ("done", "cached", "error", "cancelled") for j in js)
            progress(phase, done, len(js), sum(j.pct for j in js) / max(1, len(js)))
        q.wait(jobs, on_update=update, poll=1.0)
        return [runner.index_entry(j.run_id) if j.state in ("done", "cached") else None for j in jobs]
    return batch
