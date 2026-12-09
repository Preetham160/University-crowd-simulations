"""Evacuation: everyone reaches an assembly point, doors respect their flow capacity, metrics exist."""
import json

import pytest

from campustwin.agents.population import hm
from campustwin.config import ROOT, load_assumptions
from campustwin.peds.evacuation import run_evacuation
from campustwin.scenarios import normal_day


@pytest.fixture(scope="module")
def result():
    a = load_assumptions()
    campus = json.loads((ROOT / "data/campus.json").read_text())
    day = normal_day.run(n_agents=300, seed=2)
    return a, run_evacuation(campus, day, a, hm("11:30"), "b-362345636", 300, seed=1, progress=lambda *_: None)


def test_everyone_reaches_safety(result):
    _, r = result
    m = r["metrics"]
    assert m["people"] > 200 and m["not_arrived"] == 0
    assert 0 < m["t50_s"] <= m["t90_s"] <= m["t_total_s"]


def test_door_flow_capacity_respected(result):
    a, r = result
    ev = a["evacuation"]
    flow = ev["specific_flow_p_per_m_s"] * ev["exit_width_m"]
    for b in r["buildings"]:
        total_passed = sum(d["passed"] for d in b["doors"])
        assert total_passed == b["occupants"]
        # n people through k doors need at least n / (k * flow) seconds
        assert b["cleared_s"] >= total_passed / (len(b["doors"]) * flow) - 1


def test_trajectory_shape(result):
    _, r = result
    frames = r["frames"]
    assert frames.ndim == 3 and frames.shape[1] == len(r["agents"]["ap"]) and frames.shape[2] == 2
    assert len(r["series"]["t"]) == frames.shape[0]
