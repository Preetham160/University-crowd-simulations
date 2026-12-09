"""Stage 7: SUMO traffic at the campus edge, coupled with the pedestrians."""
import copy
import json
import os

import numpy as np
import pytest
import sumo

os.environ.setdefault("SUMO_HOME", sumo.SUMO_HOME)
import sumolib  # noqa: E402

from campustwin.config import ROOT, load_assumptions  # noqa: E402
from campustwin.geo import LocalFrame  # noqa: E402
from campustwin.scenarios.normal_day import run as run_normal_day  # noqa: E402
from campustwin.traffic.sim import NetGeo, nearest_edge, run_traffic  # noqa: E402

NET = ROOT / "data/sumo/campus.net.xml"
CAMPUS = json.loads((ROOT / "data/campus.json").read_text())
A = load_assumptions()


@pytest.fixture(scope="module")
def geo():
    return NetGeo(sumolib.net.readNet(str(NET), withPedestrianConnections=True),
                  LocalFrame(A["campus"]["center_lat"], A["campus"]["center_lon"]))


def test_campus_roads_take_vehicles(geo):
    gate = next(p for p in CAMPUS["points"] if p["name"] == A["traffic"]["vehicle_gate"])
    assert nearest_edge(geo, gate["xy"], "passenger", r=30)      # service roads are open to cars


def test_net_to_local_round_trip(geo):
    x, y = geo.to_net((-190.0, 190.0))
    assert np.allclose(geo.to_local(np.array([[x, y]]))[0], (-190.0, 190.0), atol=0.05)


@pytest.fixture(scope="module")
def small_run():
    a = copy.deepcopy(A)
    a["traffic"]["window"] = ["07:55", "08:40"]
    a["traffic"]["background_vph_per_direction"] = 60
    plan = run_normal_day(300)
    return plan, run_traffic(CAMPUS, plan, a, NET, 300, progress=lambda *_: None)


def test_everyone_is_delivered(small_run):
    plan, r = small_run
    m, ag = r["metrics"], plan["agents"]
    riders = [i for i in range(300) if ag["home"][i] == "bus"]
    drivers = [i for i in range(300) if ag["home"][i] == "parking"]
    assert m["not_delivered"] == 0 and m["unrouted"] == 0
    assert all(i in r["arrivals"] for i in riders + drivers)
    for lot in r["lots"]:
        assert lot["peak"] <= lot["spaces"] + 1e-6


def test_coupling_only_moves_arrivals(small_run):
    plan, r = small_run
    day = run_normal_day(300, arrivals=r["arrivals"])
    ag0, ag1 = plan["agents"], day["agents"]
    for i in range(300):
        if i not in r["arrivals"]:          # everyone else keeps exactly the same day
            s0, e0, s1, e1 = ag0["start"][i], ag0["start"][i + 1], ag1["start"][i], ag1["start"][i + 1]
            assert plan["trips"][s0 * 4:e0 * 4] == day["trips"][s1 * 4:e1 * 4]
        else:
            assert ag1["arrive"][i] == r["arrivals"][i][0]


def test_evening_buses_leave_when_loaded(small_run):
    plan, r = small_run
    a = copy.deepcopy(A)
    a["traffic"]["window_pm"] = ["15:45", "17:45"]
    a["traffic"]["background_vph_per_direction"] = 60
    day = run_normal_day(300, arrivals=r["arrivals"])
    pm = run_traffic(CAMPUS, day, a, NET, 300, progress=lambda *_: None, period="pm")
    assert pm["metrics"]["not_delivered"] == 0
    for b in pm["buses"]:
        assert b["left"] is not None and b["left"] >= b["scheduled"]     # never before the timetable
    gone = [t for i, t in pm["departures"].items() if day["agents"]["home"][i] == "bus"]
    assert gone
