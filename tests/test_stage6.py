"""Stage 6: class change (JuPedSim) and canteen/library queue model, on the normal-day plan."""
import json
import random

import pytest

from campustwin.config import ROOT, load_assumptions
from campustwin.peds.class_change import run_class_change
from campustwin.scenarios.facilities import run_canteen, run_facilities, run_library
from campustwin.scenarios.normal_day import run as run_normal_day

CAMPUS = json.loads((ROOT / "data/campus.json").read_text())
A = load_assumptions()


@pytest.fixture(scope="module")
def day():
    return run_normal_day(400)


def test_class_change_everyone_arrives(day):
    r = run_class_change(CAMPUS, day, A, 3, 400, progress=lambda *_: None)
    m = r["metrics"]
    assert m["trips"] > 50 and m["not_arrived"] == 0
    assert r["frames"].shape == (r["segments"][0]["n"], m["trips"], 2)
    assert 0 <= m["late_due_to_crowding"] <= m["late"] <= m["to_class"]
    assert sum(b["out"] for b in r["buildings"]) <= m["trips"]
    assert m["crowding_delay_mean_s"] >= 0 and m["corridor_peak_est"] >= 0
    for b in r["buildings"]:                       # occupancy + corridor series align with the frames
        assert len(b["occupancy"]) == len(b["corridor"]) == len(r["series"]["t"])
        assert min(b["occupancy"]) >= 0


def test_department_offset_shifts_classes():
    import copy
    a = copy.deepcopy(A)
    a["timetable"]["department_offset_min"] = {"Main Block": 10}
    day = run_normal_day(300, a=a)
    main = next(i for i, p in enumerate(day["places"]) if p["name"] == "Main Block")
    tr = day["trips"]
    # class trips into Main Block for period 3 (11:10) now aim at 11:20: none depart after 11:20 - 1 min
    departs = [tr[k] for k in range(0, len(tr), 4) if tr[k + 2] == main and tr[k + 3] == 1 and 39000 < tr[k] < 41400]
    assert departs and max(departs) > 11 * 3600 + 10 * 60 - 60   # some leave after the plain 11:10 deadline


def test_exam_season_fills_the_library():
    lib = lambda d: sum(1 for k in range(3, len(d["trips"]), 4) if d["trips"][k] == 3)   # purpose LIBRARY
    assert lib(run_normal_day(400, exam=True)) > 1.5 * lib(run_normal_day(400))


def test_canteen_queue_counts_add_up():
    cfg = A["facilities"]["canteen"] | {"service_s": [60, 60], "eat_min": [10, 10]}
    visits = [(1000 + k, 1000 + 3600) for k in range(100)]           # 100 people within 100 s, 1 h to stay
    r = run_canteen(visits, seats=40, counters=10, cfg=cfg, d0=0, d1=8000, rng=random.Random(1))
    m = r["metrics"]
    assert m["served"] + m["gave_up"] == 100
    assert m["peak_seated"] <= 40 and m["peak_standing"] > 0          # 40 seats, more people eating at once
    assert 400 < m["wait_max_s"] < 600                               # 10 counters x 60 s -> ~9 min for the last


def test_library_entry_gates_limit_flow():
    cfg = {"entry_gates": 1, "entry_s_per_person": 5}
    r = run_library([(100, 2000)] * 50, seats=30, cfg=cfg, d0=0, d1=3000)
    assert r["metrics"]["wait_max_s"] == pytest.approx(49 * 5)
    assert r["metrics"]["peak_inside"] == 50 and r["metrics"]["over_capacity_min"] > 0


def test_facilities_run(day):
    r = run_facilities(day, A, 400)
    kinds = {f["kind"] for f in r["facilities"]}
    assert kinds == {"food", "library"}
    for f in r["facilities"]:
        assert len(f["series"]["queue"]) == len(f["series"]["wait"])
