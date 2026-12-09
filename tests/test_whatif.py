"""Stage 8: what-if layer (assumption changes, closures, naming) and comparison KPIs."""
import json

from campustwin import whatif
from campustwin.config import load_assumptions
from campustwin.metrics.compare import curve, kpis
from campustwin.peds.common import building_doors
from campustwin.scenarios.normal_day import run as run_normal_day

A = load_assumptions()


def test_rain_shifts_choices_indoors_and_speeds_up():
    a = whatif.apply(A, {"rain": True})
    assert a["walking_speed"]["mean"] > A["walking_speed"]["mean"]
    for key in ("free_period", "lunch_choice"):
        p0, p1 = A["timetable"][key], a["timetable"][key]
        assert abs(sum(p1.values()) - 1) < 1e-9 and p1["lawn"] < p0["lawn"]
    assert A["timetable"]["free_period"]["lawn"] > 0          # the original is untouched


def test_closed_gate_is_gone_from_the_day():
    a = whatif.apply(A, {"closed_gates": ["Back Gate"]})
    assert "Back Gate" not in [p["name"] for p in whatif.load_campus(a)["points"]]
    day = run_normal_day(300, a=a)
    assert "Back Gate" not in [p["name"] for p in day["places"]]
    assert "Back Gate" in [p["name"] for p in run_normal_day(300)["places"]]


def test_exit_delta_changes_doors_but_keeps_one():
    from shapely.geometry import Polygon
    campus = whatif.load_campus(A)
    b = next(x for x in campus["buildings"] if x["name"] == "Main Block")
    inner = Polygon(campus["boundary"])
    n = lambda wi: len(building_doors(b, b["center"], inner, whatif.apply(A, wi)["evacuation"]))
    assert n({"exit_delta": {"Main Block": 1}}) == n({}) + 1
    assert n({"exit_delta": {"Main Block": -9}}) == 1


def test_run_ids_and_commands():
    assert whatif.run_id("class-change-p3-5000", {}) == "class-change-p3-5000"
    wi = {"offsets": {"Main Block": 5}}
    assert whatif.run_id("x", wi) == whatif.run_id("x", json.loads(json.dumps(wi))) != "x"
    cmd = whatif.command("class_change", {"period": 3, "agents": 400}, {**wi, "counters": {"TFC": 2}})
    assert cmd[1:5] == ["--period", "3", "--agents", "400"]
    assert json.loads(cmd[cmd.index("--whatif") + 1]) == wi            # controls of other scenarios dropped
    assert "Main Block +5 min" in whatif.describe(wi)


def test_normal_day_kpis_and_curve():
    r = run_normal_day(300)
    k = {x["k"]: x for x in kpis("normal_day", r)}
    c = curve("normal_day", r)
    assert k["trips"]["v"] == len(r["trips"]) // 4 and k["peak_walking"]["v"] == max(c["v"]) > 0
    assert all(x["better"] in ("lower", "higher", "none") for x in k.values())


def test_presets_are_valid_requests():
    from campustwin import runner
    for pr in A["presets"]:
        run, base = whatif.preset_requests(pr)
        assert run["scenario"] in whatif.SCENARIOS and base["whatif"] == {}
        assert run["mode"] == base["mode"] == "full"                       # demos are Full Accuracy
        assert runner.key(run) != runner.key(base)                         # a preset differs from its baseline


def test_curves_have_matching_lengths():
    from campustwin.metrics.compare import curves
    for c in curves("normal_day", run_normal_day(300)):
        assert len(c["t"]) == len(c["v"]) > 0
