"""Scenario 1 — Normal day: timetable-driven movement of the synthetic population.

Produces a compact replay: shared walking paths + each agent's list of trips.
The viewer interpolates positions, so the file stays small even for 5,000 agents.
"""
import copy
import json
from pathlib import Path

from campustwin.agents.population import PURPOSES, DayPlanner
from campustwin.campus.walkgraph import WalkGraph, all_paths, build_places
from campustwin.config import ROOT, load_assumptions
from campustwin.geo import LocalFrame
from campustwin.whatif import load_campus


def with_exam_season(a: dict) -> dict:
    """Assumptions with the `exam_season:` overrides merged in (timetable + departure)."""
    a = copy.deepcopy(a)
    for section in ("timetable", "departure"):
        a[section].update(a["exam_season"].get(section, {}))
    return a


def run(n_agents: int | None = None, seed: int = 7, a: dict | None = None, exam: bool = False,
        arrivals: dict | None = None) -> dict:
    a = a or load_assumptions()
    exam = exam or a["exam_season"]["enabled"]
    if exam:
        a = with_exam_season(a)
    campus = load_campus(a)                       # what-if: closed gates removed
    frame = LocalFrame(a["campus"]["center_lat"], a["campus"]["center_lon"])
    graph = WalkGraph(ROOT / "data" / "osm" / "features.json", frame)
    places = build_places(campus, graph)
    paths, index = all_paths(places, graph)

    planner = DayPlanner(a, places, lambda i, j: 0.0 if i == j else paths[index[(i, j)]]["len"], seed)
    agents = planner.make_agents(n_agents or a["population"]["max"], arrivals)

    # Flatten trips: per agent a start offset into one flat [depart, path_id, dest, purpose, ...] list.
    trips, starts = [], []
    for ag in agents:
        starts.append(len(trips) // 4)
        for depart, i, j, purpose in ag.trips:
            trips += [depart, index[(i, j)], j, purpose]
    starts.append(len(trips) // 4)

    return {
        "meta": {
            "scenario": "normal_day", "seed": seed, "agents": len(agents), "exam_season": exam,
            "department_offset_min": a["timetable"].get("department_offset_min", {}),
            "default_population": a["population"]["default"],
            "day": [6 * 3600 + 1800, 19 * 3600 + 1800],
            "periods": a["timetable"]["periods"], "lunch": a["timetable"]["lunch"],
            "buses_needed": planner.buses_needed, "purposes": PURPOSES,
            "note": "Synthetic agents. Timetable, arrival times and choices are ASSUMPTIONS.",
        },
        "places": [{k: p[k] for k in ("id", "name", "kind", "xy", "open")} |
                   {k: p[k] for k in ("capacity", "radius") if p.get(k)} for p in places],
        "paths": paths,
        "agents": {
            "role": [ag.role for ag in agents],
            "home": [ag.home for ag in agents],
            "speed": [ag.speed for ag in agents],
            "gone": [ag.gone_at for ag in agents],
            "origin": [ag.origin for ag in agents],
            "arrive": [ag.arrive_t for ag in agents],
            "bus": [ag.bus for ag in agents],
            "start": starts,
        },
        "trips": trips,
    }


def write(replay: dict, out_dir: Path = ROOT / "output" / "runs" / "normal_day") -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "replay.json"
    out.write_text(json.dumps(replay, separators=(",", ":")))
    return out
