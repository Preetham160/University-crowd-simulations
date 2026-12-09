"""Stage 11 D: measured values replace assumptions without code changes, wrong rows are refused, runs re-key."""
import yaml

from campustwin import calibration as cal, runner
from campustwin.config import load_assumptions
from campustwin.peds.common import building_doors, walkable_area
from campustwin.whatif import load_campus


def write(tmp_path, entries):
    f = tmp_path / "calibration.yaml"
    f.write_text(yaml.safe_dump({"measured": entries}))
    return f


def test_measured_values_replace_assumptions(tmp_path):
    f = write(tmp_path, [{"key": "walking_speed.mean", "value": 1.2, "source": "timed walk", "date": "2027-01-15"},
                         {"key": "evacuation.exits_by_building.Main Block", "value": 4, "source": "site", "date": "2027"}])
    a = cal.apply(load_assumptions(measured=False), "assumptions", f)
    assert a["walking_speed"]["mean"] == 1.2 and a["evacuation"]["exits_by_building"] == {"Main Block": 4}
    s = cal.status(load_assumptions(measured=False), f)
    assert s["measured"] == 1 and s["inputs"] > 100           # the per-building count is a new value, not a replaced one


def test_counted_exits_are_used_by_the_fire_drill():
    campus = load_campus()
    b = next(x for x in campus["buildings"] if x["name"] == "Main Block")
    ev = dict(load_assumptions()["evacuation"], exits_by_building={"Main Block": 2})
    assert len(building_doors(b, b["center"], walkable_area(campus), ev)) == 2


def test_wrong_rows_are_refused():
    base = load_assumptions(measured=False)
    row = lambda k, v, **x: {"key": k, "value": v, "source": "s", "date": "d", **x}
    assert "number" in cal.check(row("walking_speed.mean", "fast"), base)
    assert "app settings" in cal.check(row("nlp.max_tokens", 5), base)
    assert "unknown key" in cal.check(row("evacuation.nope", 3), base)
    assert "list of 2" in cal.check(row("evacuation.premovement_s.trigger", [1, 2, 3]), base)
    assert "missing source" in cal.check({"key": "walking_speed.mean", "value": 1.3, "date": "d"}, base)
    assert cal.check(row("walking_speed.sd", 0.2), base) is None


def test_measurements_change_the_run_cache_key(tmp_path, monkeypatch):
    req = runner.request("evacuation", {"agents": 1500})
    assert "measured" not in req                              # no measurements: same keys as before Stage 11
    monkeypatch.setattr(cal, "FILE", write(tmp_path, [{"key": "walking_speed.mean", "value": 1.2, "source": "s", "date": "d"}]))
    assert runner.key(runner.request("evacuation", {"agents": 1500})) != runner.key(req)
