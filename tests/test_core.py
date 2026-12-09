"""Stage 11: focused tests for pieces that had none — campus graph, assumption labels, run-output readers,
density grid, evacuation monotonicity."""
import json
import re

import numpy as np
import pytest

from campustwin.agents.population import hm
from campustwin.campus.walkgraph import WalkGraph, build_places
from campustwin.config import ROOT, load_assumptions
from campustwin.geo import LocalFrame
from campustwin.metrics.density import DensityGrid
from campustwin.peds.evacuation import run_evacuation
from campustwin.replay_io import read_traj
from campustwin.scenarios import normal_day

CAMPUS = json.loads((ROOT / "data/campus.json").read_text())


def test_every_place_is_reachable_on_the_walk_graph():
    """Every place people walk to (buildings, gates, canteens, lawns ...) connects to the walking network."""
    a = load_assumptions()
    g = WalkGraph(ROOT / "data/osm/features.json", LocalFrame(a["campus"]["center_lat"], a["campus"]["center_lon"]))
    places = build_places(CAMPUS, g)
    assert len(places) > 10
    dist, _ = g.dijkstra(places[0]["node"])
    unreachable = [p["name"] for p in places if p["node"] not in dist]
    assert not unreachable, unreachable


# Sections that need no ASSUMPTION label: app / engine settings (not claims about REVA) and `campus`
# (location verified from OpenStreetMap / Nominatim).
TECHNICAL = {"preview", "runs", "presets", "nlp", "campus"}


def test_every_assumption_section_is_labelled():
    """Each top-level block of assumptions.yaml that describes the campus says ASSUMPTION somewhere inside."""
    text = (ROOT / "config/assumptions.yaml").read_text()
    blocks = re.split(r"\n(?=[a-z_]+:)", text)
    missing = [b.split(":")[0] for b in blocks if re.match(r"[a-z_]+:", b)
               and b.split(":")[0] not in TECHNICAL and "ASSUMPTION" not in b]
    assert not missing, f"sections without an ASSUMPTION label: {missing}"


def test_density_grid_known_values():
    g = DensityGrid((0, 0, 20, 20), cell=1.0)
    assert g.density(np.zeros((0, 2))).max() == 0
    nine = np.array([[10.5 + dx, 10.5 + dy] for dx in (-1, 0, 1) for dy in (-1, 0, 1)])   # 1 person per m²
    assert g.density(nine).max() == pytest.approx(1.0)
    stack = np.repeat([[5.5, 5.5]], 18, axis=0)                                           # 18 people in one cell
    assert g.density(stack).max() == pytest.approx(2.0)                                   # spread over 3x3 m


@pytest.fixture(scope="module")
def evac_runs():
    a = load_assumptions()
    day = normal_day.run(n_agents=1200, seed=2)
    return {n: run_evacuation(CAMPUS, day, a, hm("11:30"), "b-362345636", n, seed=1, progress=lambda *_: None)
            for n in (300, 1200)}


def test_more_people_never_clear_faster(evac_runs):
    small, big = evac_runs[300]["metrics"], evac_runs[1200]["metrics"]
    for k in ("t_total_s", "t_all_out_of_buildings_s", "t90_s"):
        assert big[k] >= small[k] - 1, k


def test_trajectory_reader_matches_replay():
    """read_traj understands every saved crowd run that is on disk (skipped when none were simulated)."""
    idx = json.loads((ROOT / "output/runs/index.json").read_text()) if (ROOT / "output/runs/index.json").exists() else []
    checked = 0
    for e in idx:
        if e["scenario"] in ("evacuation", "event", "class_change") and (ROOT / "output/runs" / e["id"] / "traj.bin").exists():
            t, xy = read_traj(e["id"])
            assert xy.ndim == 3 and xy.shape[2] == 2 and len(t) == len(xy)
            assert np.all(np.diff(t) > 0)
            on = xy[~np.isnan(xy[..., 0])]
            assert len(on) and np.abs(on).max() < 2000                   # metres around the campus centre
            checked += 1
            if checked == 3:
                break
    if not checked:
        pytest.skip("no crowd runs on disk")


def test_weidmann_curve_matches_published_points():
    from campustwin.validation import weidmann_speed
    assert weidmann_speed(0.01) == pytest.approx(1.34, abs=0.01)     # free speed at near-zero density
    assert weidmann_speed(5.4) == pytest.approx(0, abs=1e-6)         # walking stops at the maximum density
    assert 0 < weidmann_speed(2.0) < weidmann_speed(1.0) < 1.34      # slower in denser crowds


def test_doors_release_people_across_their_width():
    """A 1.8 m door has 3 release spots and a 2.4 m door 4, one body width (0.5 m) apart, all outside the building."""
    from shapely.geometry import Point, Polygon
    from campustwin.peds.common import building_doors, door_lanes, walkable_area
    from campustwin.whatif import load_campus
    campus = load_campus()
    a = load_assumptions()
    inner = walkable_area(campus)
    b = next(x for x in campus["buildings"] if x["name"] == "Main Block")
    dxy, sxy = building_doors(b, b["center"], inner, a["evacuation"])[0]
    assert len(door_lanes(b, dxy, sxy, inner, 1.8, 0.5)) == 3
    lanes = door_lanes(b, dxy, sxy, inner, 2.4, 0.5)
    assert len(lanes) == 4
    assert all(np.hypot(p[0] - q[0], p[1] - q[1]) >= 0.45 for i, p in enumerate(lanes) for q in lanes[i + 1:])
    assert not any(Polygon(b["footprint"]).contains(Point(p)) for p in lanes)
