"""Stage 12: reproducibility (same seed -> same result), ensemble statistics, what-if keys for the uncertainty tools."""
import numpy as np
import pytest

from campustwin import runner, uncertainty as U, whatif
from campustwin.agents.population import hm
from campustwin.config import load_assumptions
from campustwin.peds.class_change import run_class_change
from campustwin.peds.evacuation import run_evacuation
from campustwin.peds.event import run_event
from campustwin.scenarios import normal_day
from campustwin.scenarios.facilities import run_facilities


# ------------------------------------------------------------------ reproducibility (small runs, Fast Preview)
@pytest.fixture(scope="module")
def setup():
    a = whatif.apply_mode(load_assumptions(), "preview")
    campus = whatif.load_campus(a)
    return a, campus, normal_day.run(400, 7, a=a)


def _clean(m: dict) -> dict:
    """Metrics without wall-clock timings (those differ between identical runs)."""
    return {k: v for k, v in m.items() if "wall" not in k}


def test_same_seed_same_result(setup):
    a, campus, day = setup
    trig = next(b["id"] for b in campus["buildings"] if b["name"] == "Main Block")
    runs = {
        "evacuation": lambda s: _clean(run_evacuation(campus, day, a, hm("11:30"), trig, 200, s, progress=lambda *_: None)["metrics"]),
        "event": lambda s: _clean(run_event(campus, a, "Stadium", 150, "18:00", 5, s, progress=lambda *_: None)["metrics"]),
        "class_change": lambda s: _clean(run_class_change(campus, day, a, 3, 400, s, progress=lambda *_: None)["metrics"]),
        "facilities": lambda s: [f["metrics"] for f in run_facilities(day, a, 400, s)["facilities"]],
    }
    for name, run in runs.items():
        first, again, other = run(11), run(11), run(12)
        assert first == again, f"{name}: same seed gave a different result"
        assert first != other, f"{name}: a different seed gave exactly the same result (is the seed used?)"


# ------------------------------------------------------------------ statistics on a fake dataset
def test_describe_known_values():
    x = list(range(1, 21))                                     # 1..20
    d = U.describe(x)
    assert d["n"] == 20 and d["mean"] == 10.5 and d["median"] == 10.5
    assert d["sd"] == pytest.approx(np.std(x, ddof=1), abs=1e-3)
    assert d["p5"] == pytest.approx(np.percentile(x, 5)) and d["p95"] == pytest.approx(np.percentile(x, 95))
    assert d["ci_lo"] < 10.5 < d["ci_hi"]
    assert d["ci_hi"] - d["ci_lo"] == pytest.approx(2 * 1.96 * np.std(x) / np.sqrt(20), rel=0.2)   # ~ normal CI
    assert U.describe([None, 3.0])["n"] == 1                   # failed runs are left out
    assert U.describe([2.0, 2.0, 2.0])["ci_lo"] == U.describe([2.0, 2.0, 2.0])["ci_hi"] == 2.0


def test_wilson_and_risk():
    lo, hi = U.wilson(0, 20)
    assert lo == 0 and hi == pytest.approx(0.161, abs=0.002)   # 0 of 20 is not "impossible"
    lo, hi = U.wilson(20, 20)
    assert hi == 1 and lo == pytest.approx(0.839, abs=0.002)
    r = U.risk([4.0, 5.5, 6.0, 3.0], threshold=5.0, min_runs=20)
    assert (r["over"], r["n"], r["p"]) == (2, 4, 0.5) and "warning" in r
    assert "warning" not in U.risk([1.0] * 20, 5.0, 20)


def test_convergence_settled_vs_drifting():
    rng = np.random.default_rng(1)
    steady = list(100 + rng.normal(0, 1, 40))
    assert U.convergence(steady, "s")["settled"]
    drifting = [100 + 10 * i for i in range(20)]               # keeps growing: never settles
    c = U.convergence(drifting, "s")
    assert not c["settled"] and "--n 40" in c["note"]
    assert not U.convergence([1, 2, 3], "s")["settled"]        # too few runs


def test_ensemble_with_fake_runs():
    """ensemble() with an injected batch: one fake index entry per seed (no simulations)."""
    def batch(reqs):
        return [{"id": f"fake-{i}", "kpis": [{"k": "t_total", "v": 500 + i}, {"k": "t90", "v": 400},
                                             {"k": "door_wait", "v": 100}, {"k": "peak", "v": 6.0 if i < 5 else 1.0}]}
                for i, _ in enumerate(reqs)]
    s = U.ensemble("evacuation", load_assumptions(), {"agents": 100}, {}, n=20, seed0=1, batch=batch)
    t = next(m for m in s["metrics"] if m["key"] == "t_total")
    assert t["n"] == 20 and t["mean"] == 509.5 and t["min"] == 500 and t["max"] == 519
    assert s["risk"]["danger"]["over"] == 5 and s["risk"]["danger"]["p"] == 0.25
    assert s["mode"] == "preview" and "20 simulated runs" in s["note"]
    assert len(U.runs_csv(s).strip().splitlines()) == 21       # header + one row per seed


def test_default_seed_reuses_the_baseline_request():
    """The script's default seed maps to the plain baseline request (seed None, frames kept) -> never overwritten."""
    r = U.seed_request("evacuation", {"agents": 1500}, {}, "full", whatif.DEFAULT_SEEDS["evacuation"], False)
    assert r["seed"] is None and r["frames"] in (True, False)  # frames: whichever is on disk (default True)
    r2 = U.seed_request("evacuation", {"agents": 1500}, {}, "full", 1, False)
    assert r2["seed"] == 1
    r3 = U.seed_request("canteen", {"agents": 5000}, {}, "full", 1, True)
    assert r3["whatif"] == {"day": {"seed": 1}}


# ------------------------------------------------------------------ what-if keys of the uncertainty tools
def test_empty_new_keys_change_nothing():
    base = runner.request("evacuation", {"agents": 1500}, {})
    assert runner.request("evacuation", {"agents": 1500}, {"assume": {}, "day": {}}) == base
    assert whatif.run_id("x", whatif.parse('{"assume": {}}')) == "x"
    assert not whatif.replans({}) and not whatif.replans({"exit_delta": {"Main Block": 1}})
    assert whatif.replans({"day": {"seed": 2}}) and whatif.replans({"assume": {"walking_speed.mean": 1.2}})
    assert not whatif.replans({"assume": {"evacuation.exit_width_m": 2.4}})
    a = whatif.apply(load_assumptions(), {"assume": {"evacuation.exit_width_m": 2.4}})
    assert a["evacuation"]["exit_width_m"] == 2.4
    assert whatif.day_plan({"day": {"seed": 3}}, 400, 7) == (400, 3)


# ------------------------------------------------------------------ sensitivity (Part B)
def test_budget_cap():
    assert U.count_runs(5, 5) == 55 and U.count_runs(0, 3) == 3
    assert U.check_budget(55, 200) is None
    msg = U.check_budget(550, 200)
    assert msg and "550" in msg and "--force" in msg
    assert U.check_budget(550, 200, force=True) is None


def test_ranking_on_a_toy_model():
    """Toy evacuation: clear time = 600 - 200 (door width - 1.8) + 0.1 (people - 1500) + small noise.
    Door width must rank first, then population; inputs that do nothing are 'too small to tell apart'."""
    def toy(req):
        w = req["whatif"].get("assume", {})
        seed = req["seed"] or whatif.DEFAULT_SEEDS["evacuation"]
        noise = np.random.default_rng([seed, len(str(req["whatif"]))]).normal(0, 3)
        return 600 - 200 * (w.get("evacuation.exit_width_m", 1.8) - 1.8) + 0.1 * (req["args"]["agents"] - 1500) + noise

    def batch(reqs):
        return [{"id": f"toy{i}", "kpis": [{"k": k, "v": toy(r)} for k in ("t_total", "t90", "door_wait", "peak")]}
                for i, r in enumerate(reqs)]
    a = load_assumptions()
    s = U.sensitivity("evacuation", a, {"agents": 1500}, {}, seeds=5, batch=batch, buildings=["Main Block"])
    assert s["n_runs"] == U.count_runs(5, 5)
    m = next(m for m in s["metrics"] if m["key"] == "t_total")
    order = [r["input"] for r in m["inputs"]]
    assert order[:2] == ["door_width", "population"]
    assert [r["rank"] for r in m["inputs"][:2]] == [1, 2]
    assert m["inputs"][0]["effect"] == pytest.approx(-240, abs=10)      # 1.2 m -> 2.4 m
    for r in m["inputs"][2:]:                                           # exits, walking speed, pre-movement: no effect
        assert not r["clear"] and r["rank"] is None
    assert m["sentence"].startswith("Time until everyone is safe is most sensitive to: door width, then number of people.")
    assert "main_gate_share" not in s["inputs"]                         # event-only input


def test_points_change_one_input_only():
    a = load_assumptions()
    inp = a["uncertainty"]["inputs"]
    args, wi = U.point("event", inp["main_gate_share"], "high", a, {"attendance": 3000}, {}, [])
    sh = wi["assume"]["event.arrival_share"]
    assert sh["Main Gate (assumed)"] == 0.7 and sum(sh.values()) == pytest.approx(1, abs=1e-3)
    args, wi = U.point("class_change", inp["population"], "high", a, {"agents": 5000, "period": 3}, {}, [])
    assert args["agents"] == 6500 and wi == {"day": {"agents": 6500}}  # more people than the saved day plan
    args, wi = U.point("evacuation", inp["premovement"], "low", a, {"agents": 1500}, {}, [])
    assert wi["assume"]["evacuation.premovement_s.trigger"] == [15, 45]
    assert whatif.apply(a, wi)["evacuation"]["premovement_s"]["others"] == [30, 90]
