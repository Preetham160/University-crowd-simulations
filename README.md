# CampusTwin

**A crowd and traffic "digital twin" of REVA University (Kattigenahalli, Yelahanka, Bengaluru).**
It simulates thousands of synthetic students and staff walking, queuing, evacuating and driving on a 3D model
of the real campus, so you can ask *"what happens if…"* before it happens on the real campus.

> **Numbers are assumed until calibrated.** Building uses, capacities, exits, timetables and travel habits are
> placeholders (see [`config/assumptions.yaml`](config/assumptions.yaml)). Results show *how the campus could
> behave under these assumptions*: they are **not predictions** until real REVA data replaces them
> (see [docs/calibration_checklist.md](docs/calibration_checklist.md)).

![Normal day: people moving between buildings at a class change](docs/img/normal-day.png)

## What problems it helps with

| Question | Scenario |
|---|---|
| If the fire alarm goes off in a building, how long until everyone is safe, and which doors jam? | Fire drill (evacuation) |
| Can 3,000 people leave the stadium after a fest without dangerous crowding at the gates? | Event / fest |
| Do classes ending at the same time crowd the paths and doors, and make people late? | Class change |
| How long are the canteen queues at lunch? Is the library full during exam season? | Canteen & library |
| How long do cars wait at the gate in the morning? When does the car park fill up? Do buses run late? | Buses & parking |
| What does an ordinary day look like, hour by hour? | Normal day |

## Features

- **Six scenarios** on a 3D campus built from OpenStreetMap:
  - **Normal day:** 5,000 people follow a timetable (arrive, attend class, eat, use the library, leave).
  - **Fire drill:** indoor stairs and door queues, then people walk outdoors to the assembly points. Reports the time until everyone is safe, the worst door and the most crowded spot.
  - **Event:** people arrive, fill the venue from front to back, then all leave at once. Shows crowd density (people/m²) with warning and danger flags.
  - **Class change:** reports late arrivals (and how many were late *because of crowding*), door queues and path crowding. Also gives an estimate of corridor crowding.
  - **Canteen & library:** canteen counters, seats and people who give up waiting; library entry gates; an exam-season switch.
  - **Buses & parking** (SUMO road traffic): buses, cars and two-wheelers, the gate security check, car parks filling up, people crossing the road, morning and evening.
- **Viewer** (browser, Three.js):
  - replay with a time slider, speed and crowd-size controls;
  - density heat map, hotspots, per-building numbers;
  - 3D or top view.
- **What-if panel:** rain, close a gate or road, add or remove exits, stagger class times, extra shuttle buses, canteen counters, crowd size and time. Gives a before/after **Compare** with plain-language verdicts and charts. Ready-made presets: gate blocked, staggered classes, exam season, rain.
- **Best change (optimizer):** tries many changes, re-runs the best few several times, and suggests one only if it helps by more than the normal run-to-run variation. Filter by cost: free, no building work, any.
- **Ask box:** type a request in plain English, e.g. *"evacuate Main Block at 11:30 with 3000 people and add an exit"*.
  - It shows what it understood and what it assumed before running, and asks when a name is unclear.
  - It then explains the result in plain words.
  - Works offline with a keyword parser; an Anthropic API key is optional, for better understanding.
- **Live view:** watch a crowd run while it is simulated, with pause and cancel.
- **Fast Preview mode** for quick, approximate runs (labelled *preview – approximate*), and a cache so identical runs are instant.

| Fire drill (5,000 people, 7 min after the alarm) | Event egress (3,000 people) |
|---|---|
| ![Evacuation](docs/img/evacuation.png) | ![Event](docs/img/event.png) |

![Best change panel](docs/img/optimizer.png)

## Quick start

```bash
make run          # first time: installs, builds the campus, simulates a normal day; then serves the viewer
```

Then open http://localhost:8000/web/. `make help` lists the other commands: `presets`, `test`, `smoke`, `validate`, `campus` and `clean`.

## Setup

Needs **Python 3.12** and [uv](https://docs.astral.sh/uv/). SUMO and JuPedSim come as pip wheels, so nothing else needs installing. Python 3.14 is too new for some of the wheels.

```bash
git clone <this repo> && cd crowdSimulations
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e . pytest
.venv/bin/python scripts/check_install.py        # SUMO, JuPedSim, config: should end with "ALL OK"
.venv/bin/python scripts/build_campus.py         # campus model + SUMO road network (uses cached OSM data)
.venv/bin/python scripts/smoke_test.py           # tiny run of every scenario (~30 s)
```

## Running

Each script writes a run to `output/runs/<id>/` and lists it in the viewer's scenario picker.

```bash
.venv/bin/python scripts/run_normal_day.py [--agents 5000] [--exam]            # needed first: the day plan
.venv/bin/python scripts/run_evacuation.py --trigger "Main Block" --time 11:30 --agents 1500
.venv/bin/python scripts/run_event.py --venue Stadium --attendance 3000 --start 18:00      # ~3 min
.venv/bin/python scripts/run_class_change.py --period 3
.venv/bin/python scripts/run_facilities.py [--source normal_day_exam]
.venv/bin/python scripts/run_traffic.py [--extra-shuttles 5]                               # ~1.5 min
.venv/bin/python scripts/run_presets.py          # all demo presets + their baselines (parallel, cached)
.venv/bin/python scripts/run_optimizer.py --scenario evacuation --metric door_wait --budget 30
```

Options shared by every `run_*` script:
- `--whatif '{"rain": true, "exit_delta": {"Main Block": 1}}'`: any what-if change;
- `--mode preview`: a fast, approximate run;
- `--no-frames`: numbers only, no replay.

**Open the viewer:**

```bash
.venv/bin/python scripts/serve.py                # then open http://localhost:8000/web/
```

Useful URL options:
- `?scenario=<run id>&t=12:05`: open a run at a time;
- `&view=top`: start in the top view;
- `&play`: start playing;
- `&compare=<before run id>`: open a before/after comparison;
- `&whatif`, `&optimize`, `&ask=<text>`: open a panel.

**Optional AI key:**
1. Run `cp .env.example .env`.
2. Set `CAMPUSTWIN_ANTHROPIC_KEY=` to a key from [console.anthropic.com](https://console.anthropic.com).
3. Optionally, set `CAMPUSTWIN_MODEL` to change the model.

Without a key, the Ask box uses the keyword parser. The key is never logged, and a daily call limit is set in `assumptions.yaml` (`nlp`).

**Tests:** `.venv/bin/python -m pytest -q` takes about 40 s.

## How it works

```
OpenStreetMap (Overpass, cached in data/osm/)  +  data/campus_overrides.yaml (assumed uses, gates, exits)
        │  scripts/build_campus.py
        ▼
data/campus.json  (buildings, gates, venues, walking network)   +  data/sumo/campus.net.xml (roads)
        │  campustwin/agents  (synthetic people + timetable, config/assumptions.yaml)
        ▼
normal-day plan  (who walks where, when)
        │
        ├── JuPedSim (pedestrian dynamics) ──► fire drill · event · class change
        ├── queue models ────────────────────► canteen & library · indoor stairs/doors
        └── SUMO via TraCI (road traffic) ──► buses & parking (re-plans arrivals of the day)
        ▼
output/runs/<id>/replay.json + traj.bin  (+ index.json with headline numbers)
        │  scripts/serve.py  (static files + run / what-if / optimizer / ask APIs + live WebSocket)
        ▼
web/  Three.js viewer (replay, heat maps, What-if, Compare, Best change, Ask, Live)
```

```
config/assumptions.yaml     every assumed number (edit freely)
data/                       OSM cache, campus_overrides.yaml, campus.json (generated)
campustwin/                 Python package
  campus/                   OSM download, campus build, SUMO network, walking graph
  agents/  scenarios/       synthetic population, day planner, normal day, canteen & library
  peds/                     JuPedSim scenarios: evacuation, event, class change
  traffic/                  SUMO buses / parking / gate
  metrics/                  density grid, headline numbers and curves for Compare
  whatif.py optimize.py     what-if changes, optimizer
  runner.py                 run queue, cache, progress, live frames
  nlp/                      Ask box: schema, keyword parser, AI parser, explanations
scripts/                    run_*, serve, smoke_test, build_campus, …
web/                        viewer (index.html, css/, js/ — no build step)
tests/                      pytest
docs/                       validation, calibration checklist, screenshots
data/calibration.yaml       measured values that replace assumptions (empty until you add some)
```

Coordinates are local metres around the campus centre (x = east, y = north). Developer notes for every stage are in [CLAUDE.md](CLAUDE.md).

## Assumptions and limitations

- **Map vs. guesses:**
  - From OpenStreetMap: building footprints, roads and the campus outline.
  - Assumed: what each unnamed building is used for, number of floors, capacity, exits and door widths, the gates and their widths, assembly points, the bus bay, and a few schematic buildings. See `data/campus_overrides.yaml`.
- **Assumed people and habits:** the timetable, department-to-block mapping, arrival times, how people travel (bus, car, two-wheeler, walking), walking speeds, lunch and library habits, canteen counters and service times, and bus schedules. All of these are in `config/assumptions.yaml`, labelled ASSUMPTION.
- **Agents are synthetic.** No real personal data is used anywhere.
- **Indoors is simplified:**
  - Stairs and doors are queue models, not simulated corridors.
  - *Corridor crowding* is only an **estimate** (people walking indoors ÷ an assumed corridor area). It is labelled as such and never raises danger flags.
  - Danger flags come only from simulated outdoor density.
- **Model limits:**
  - Doors pass only about half the assumed flow: people keep the door chosen at the start, and the crowd outside moves slowly.
  - Nobody leaves campus at lunch, so closing a gate at lunch has little effect.
  - Fast Preview is approximate: up to ±25% on some measures. It is used only for screening, and always labelled.
- **Not predictions:**
  - The model has **not been calibrated** against real REVA observations.
  - [docs/validation.md](docs/validation.md) compares the engine against published research. That checks plausibility, not accuracy for REVA.

## Calibrating with real REVA data

Right now **0 of 148 assumed inputs are measured**, and the viewer says so next to "Numbers are assumed until calibrated".
[docs/calibration_checklist.md](docs/calibration_checklist.md) lists what to collect (counts and averages only, no
personal data), how to collect it, which setting it replaces and which results it changes. Measured values go into
`data/calibration.yaml`, by hand or from a CSV, with no code changes:

```bash
.venv/bin/python scripts/import_calibration.py my_counts.csv --dry-run   # check every row first
.venv/bin/python scripts/import_calibration.py my_counts.csv             # then write data/calibration.yaml
.venv/bin/python scripts/import_calibration.py --status                  # how many inputs are measured
```

[docs/validation.md](docs/validation.md) compares the engine with published research. Walking speeds match, but
crowds move too slowly through doors and dense spots, so evacuation times are pessimistic. Re-run the
`scripts/validate_*.py` checks after calibrating.

## Credits and licences

This project's code is under the **Apache License 2.0** ([LICENSE](LICENSE)).

| Component | Used for | Licence |
|---|---|---|
| [OpenStreetMap](https://www.openstreetmap.org/copyright) data | campus outline, buildings, roads, paths | **ODbL 1.0** — Map data © OpenStreetMap contributors (shown in the viewer) |
| [Eclipse SUMO](https://eclipse.dev/sumo/) 1.29 (`eclipse-sumo`, `traci`, `sumolib`) | road traffic | EPL-2.0 OR GPL-2.0-or-later |
| [JuPedSim](https://www.jupedsim.org/) 1.4 | pedestrian dynamics | LGPL-3.0-or-later |
| [NumPy](https://numpy.org/) | arrays | BSD-3-Clause (and bundled permissive licences) |
| [Shapely](https://shapely.readthedocs.io/) | geometry | BSD-3-Clause |
| [PyYAML](https://pyyaml.org/) | config files | MIT |
| [pyproj](https://pyproj4.github.io/pyproj/) | map projections | MIT |
| [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python) | optional Ask-box AI | Apache-2.0 |
| [pytest](https://pytest.org/) | tests | MIT |
| [three.js](https://threejs.org/) r170 (CDN) | 3D viewer | MIT |
| [Inter](https://rsms.me/inter/) and [JetBrains Mono](https://www.jetbrains.com/lp/mono/) (Google Fonts) | viewer fonts | SIL Open Font License 1.1 |

The licences of the Python packages were read from their installed package metadata. three.js was checked from its published `package.json`/LICENSE, and OSM, Inter and JetBrains Mono from their official pages. JuPedSim also installs PySide6 and VTK, through its optional visualiser; CampusTwin does not use them.

Campus location verified with Nominatim (OSM way 353766456). Data was downloaded once through the Overpass API and is cached in `data/osm/`.
