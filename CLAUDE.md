# CampusTwin — AI-assisted digital twin of REVA University

Crowd + traffic simulation of REVA University (Kattigenahalli, Yelahanka, Bengaluru) for
evacuation safety, event crowd safety, class-change / canteen / library load, bus & parking.

## Working rules (from the user — follow strictly)
- Build ONE stage at a time. After each: run it, show it works, summarise in ≤5 lines, STOP,
  wait for "next". Update this file + commit after every stage.
- User is on a limited plan: be economical, no subagents unless asked.
- Never invent real REVA data: every unknown number goes in `config/assumptions.yaml`
  labelled ASSUMPTION. UI must show "Numbers are assumed until calibrated."
- No real personal data. Agents are synthetic.
- Keep code simple + commented; no heavy frameworks. Keep the repo structure clean.
- Frontend must look **very modern and beautiful** (dark, glassy panels, good typography,
  smooth motion) — Three.js via CDN ES modules, no npm build.

## Stack
Python 3.12 (venv via `uv`; system Python 3.14 is too new for the wheels) ·
SUMO 1.29 (pip `eclipse-sumo`, `traci`, `sumolib`) for road traffic ·
JuPedSim 1.4 for dense pedestrian crowds · plain Python (Mesa only if needed) for agents ·
Three.js static web viewer replaying exported trajectory JSON (WebSocket live only in Stage 10).
`SUMO_HOME` is set in code from `sumo.SUMO_HOME` — no shell setup needed.

## Folder layout
```
config/assumptions.yaml     all assumed numbers (editable)
data/campus_overrides.yaml  USER-EDITABLE: building use/storeys/capacity per OSM id, gates,
                            assembly points, bus bay, extra (schematic) buildings
data/osm/                   cached Overpass downloads (committed; ODbL attribution)
data/campus.json            GENERATED campus model used by sims + viewer (committed)
data/sumo/campus.net.xml    GENERATED SUMO network (gitignored)
campustwin/                 python package
  config.py  geo.py         assumptions loader; LocalFrame lat/lon <-> metres
  campus/                   osm_fetch.py, build.py (-> campus.json), sumo_net.py (netconvert)
  agents/ peds/ traffic/ metrics/ scenarios/   (later stages)
scripts/                    check_install, hello_*, build_campus, serve
web/                        index.html, css/app.css, js/main.js (UI) + js/scene.js (Three.js)
output/                     run outputs (gitignored)
tests/                      pytest
```
Coordinates: local metres, x = east, y = north of campus centre (13.1154027 N, 77.6357699 E),
equirectangular (campustwin/geo.py). Three.js maps (x, y) -> (x, height, -y).
SUMO net keeps its own UTM projection; convert via sumolib net.convertLonLat2XY.

## How to run
```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e . pytest
.venv/bin/python scripts/check_install.py
.venv/bin/python scripts/hello_sumo.py
.venv/bin/python scripts/hello_jupedsim.py
.venv/bin/python scripts/build_campus.py        # OSM -> data/campus.json + SUMO net (--refresh re-downloads)
.venv/bin/python scripts/serve.py               # viewer at http://localhost:8000/web/  (?view=top)
.venv/bin/python -m pytest -q
```

## Stage checklist
- [x] 1. Plan + CLAUDE.md + scaffold + install check (SUMO & JuPedSim hello-world pass)
- [x] 2. REVA map import (Nominatim verify → OSM) → SUMO net + zones + 3D static viewer
- [ ] 3. Agents + timetable + normal-day replay in viewer
- [ ] 4. Evacuation scenario (JuPedSim) + metrics  ← user's priority
- [ ] 5. Event/fest crowd + density danger flags
- [ ] 6. Class-change, canteen, library scenarios
- [ ] 7. SUMO bus/parking/gate traffic + pedestrian coupling
- [ ] 8. What-if control panel + before/after comparison
- [ ] 9. Optimizer (AI feature A)
- [ ] 10. Natural-language control (AI feature B) + live streaming
- [ ] 11. Tests, README, validation vs benchmarks, calibration data list

## Campus facts (Stage 2)
- Nominatim: OSM way 353766456 "REVA University, Bellahalli Main Road, Kogilu" — 13.1 ha polygon.
- OSM has 14 campus buildings (7 named). Uses of unnamed ones, hostels, main gate (NW gate to
  Bellahalli Main Rd), assembly points, bus bay are ASSUMPTIONS in campus_overrides.yaml.
- Total assumed capacity ~16k. SUMO net: 455 edges, 262 car/bus, 16 pedestrian-only.

## Notes / gotchas
- SUMO flows: don't combine `end` + `number` with `period`.
- JuPedSim pulls in PySide6/VTK (its optional visualiser) — large but harmless.
- Viewer screenshot check: headless Chrome with `--use-angle=swiftshader --enable-unsafe-swiftshader
  --virtual-time-budget=8000 --screenshot=...` works for WebGL.
- Viewer labels are auto-decluttered by priority (scene.js `declutter`).
