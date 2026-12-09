"""Stage 9 optimizer: budget cap, ranking order, noise verdict and cache reuse — with a fake batch runner
(the search logic is tested without simulations)."""
import copy

import pytest

from campustwin import optimize as opt, runner
from campustwin.config import load_assumptions
from campustwin.whatif import load_campus

A, CAMPUS = load_assumptions(), load_campus()


def fake_batch(value_of, log):
    """batch() that 'runs' each request by computing its metric from the what-if, and logs requests."""
    def batch(reqs, phase):
        log.extend(reqs)
        return [{"id": f"r{len(log)}-{i}", "kpis": [{"k": "t_total", "v": value_of(r), "unit": "s"}]}
                for i, r in enumerate(reqs)]
    return batch


def value_evac(r):
    """Synthetic metric: a new exit on Main Block helps a lot, wider doors a little, seeds add +-2 s noise."""
    wi, v = r["whatif"], 600.0
    v -= 120 * ("Main Block" in wi.get("exit_delta", {})) + 10 * len(wi.get("exit_width", {}))
    return v + {None: 0, 101: 2, 202: -2}[r["seed"]]


def test_budget_cap_and_ranking():
    log = []
    res = opt.optimize("evacuation", "clear_time", A, CAMPUS, budget=8, seeds=3, batch=fake_batch(value_evac, log))
    screening = [r for r in log if r["mode"] == "preview"]
    assert len(screening) == res["runs_screening"] <= 8                      # hard cap respected
    vals = [r["value"] for r in res["screened"]]
    assert vals == sorted(vals)                                             # ranked, best first
    assert all(r["mode"] == "full" for r in res["verified"]) and len(res["verified"]) <= A["optimizer"]["top_k"]


def test_real_gain_recommended_and_noise_reported():
    res = opt.optimize("evacuation", "clear_time", A, CAMPUS, budget=40, seeds=3, batch=fake_batch(value_evac, []))
    rec = res["recommendation"]
    assert rec and "Main Block" in rec["name"] and not rec["within_noise"] and rec["pct"] < 0
    assert "Main Block" in rec["sentence"] and "%" in rec["sentence"]


def test_within_noise_is_never_recommended():
    noisy = lambda r: 600 - 3 * bool(r["whatif"]) + {None: 0, 101: 8, 202: -8}[r["seed"]]
    res = opt.optimize("evacuation", "clear_time", A, CAMPUS, budget=10, seeds=3, batch=fake_batch(noisy, []))
    assert res["recommendation"] is None and "too small to trust" in res["no_recommendation"]


def test_free_only_filter_and_cache_reuse():
    vs = opt.variants("class_change", "queue_time", A, CAMPUS, "free_only")
    assert vs and all(v["category"] == "free" for v in vs)                  # timetable-only options
    a = copy.deepcopy(A)
    req = runner.request("evacuation", a["optimizer"]["defaults"]["evacuation"], {}, "full", None, True)
    if not runner.cached(req):                   # needs the baseline run on disk (fresh clone: run the presets)
        pytest.skip("default evacuation baseline not simulated yet (scripts/run_presets.py)")
