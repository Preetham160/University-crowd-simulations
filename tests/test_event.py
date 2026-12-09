"""Event scenario: venue packing respects assumptions, everyone gets in and out, gates are measured."""
import json
import random

import numpy as np
import pytest
from shapely.geometry import Point, Polygon

from campustwin.config import ROOT, load_assumptions
from campustwin.metrics.density import DensityGrid
from campustwin.peds.common import gate_openings
from campustwin.peds.event import run_event, venue_spots

CAMPUS = json.loads((ROOT / "data/campus.json").read_text())


def test_gate_openings_cross_the_wall():
    boundary = Polygon(CAMPUS["boundary"])
    for g in gate_openings(CAMPUS):
        assert boundary.contains(Point(g["inside_xy"])) and not boundary.contains(Point(g["outside_xy"]))


def test_venue_packing_matches_assumed_front_density():
    venue = Polygon(CAMPUS["zones"]["event_venues"][0]["polygon"])
    spots, over, room = venue_spots(venue, "north", 2000, 4.0, 0.8, random.Random(1))
    assert len(spots) == 2000 and not over and room > 2000
    a = np.array(spots)
    d = np.hypot(a[:, None, 0] - a[None, :200, 0], a[:, None, 1] - a[None, :200, 1])
    assert d[d > 0].min() >= 0.4                       # nobody overlaps (2 x agent radius)
    peak = DensityGrid(venue.bounds, 1.0).density(a).max()
    assert 3.0 < peak < 5.0                             # ~ the assumed 4 p/m² at the front


@pytest.fixture(scope="module")
def small_event():
    a = load_assumptions()
    return run_event(CAMPUS, a, "Central Lawn", 250, "18:00", 30, seed=2, progress=lambda *_: None)


def test_everyone_arrives_and_leaves(small_event):
    m, ag = small_event["metrics"], small_event["agents"]
    assert m["attendance"] == 250 and m["turned_away"] == 0
    assert all(t is not None for t in ag["in_venue"]) and all(t is not None for t in ag["left"])
    assert sum(g["people"] for g in small_event["gates"]) <= 250


def test_frames_and_segments_consistent(small_event):
    seg = small_event["segments"]
    assert small_event["frames"].shape[0] == seg[0]["n"] + seg[1]["n"]
    assert seg[1]["t0"] > seg[0]["t0"]
