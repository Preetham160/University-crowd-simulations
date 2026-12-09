"""Normal-day scenario: every synthetic agent has a sane, time-ordered day."""
from collections import Counter

import pytest

from campustwin.scenarios.normal_day import run


@pytest.fixture(scope="module")
def replay():
    return run(n_agents=800, seed=1)


def test_every_agent_arrives_and_leaves(replay):
    starts, trips = replay["agents"]["start"], replay["trips"]
    purposes = replay["meta"]["purposes"]
    for i in range(replay["meta"]["agents"]):
        own = [trips[k * 4:(k + 1) * 4] for k in range(starts[i], starts[i + 1])]
        assert own, f"agent {i} has no trips"
        assert purposes[own[0][3]] == "arrive" and purposes[own[-1][3]] == "leave"
        times = [t[0] for t in own]
        assert times == sorted(times), f"agent {i} trips out of order"


def test_walking_speeds_within_assumed_bounds(replay):
    sp = replay["agents"]["speed"]
    assert 0.6 <= min(sp) and max(sp) <= 2.0
    assert 1.2 < sum(sp) / len(sp) < 1.45       # mean ~1.34 m/s (Weidmann)


def test_paths_are_walkable_lengths(replay):
    lens = [p["len"] for p in replay["paths"]]
    assert min(lens) >= 0 and max(lens) < 2000   # campus-scale walks only


def test_population_mix(replay):
    roles = Counter(replay["agents"]["role"])
    assert roles["student"] > roles["faculty"] > 0
