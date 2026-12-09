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
config/assumptions.yaml   all assumed numbers (editable)
data/                     OSM extract + zones.json (Stage 2)
campustwin/               python package
  config.py               loads assumptions.yaml
  agents/ peds/ traffic/ metrics/ scenarios/
scripts/                  runnable entry points (check_install, hello_*)
web/                      static viewer (Stage 2+)
output/                   run outputs (gitignored)
tests/                    pytest
```
Coordinates: one local metric frame (UTM 43N, origin at campus centroid) shared by SUMO,
JuPedSim and the viewer.

## How to run
```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e . pytest
.venv/bin/python scripts/check_install.py
.venv/bin/python scripts/hello_sumo.py
.venv/bin/python scripts/hello_jupedsim.py
.venv/bin/python -m pytest -q
```

## Stage checklist
- [x] 1. Plan + CLAUDE.md + scaffold + install check (SUMO & JuPedSim hello-world pass)
- [ ] 2. REVA map import (Nominatim verify → OSM) → SUMO net + zones + 3D static viewer
- [ ] 3. Agents + timetable + normal-day replay in viewer
- [ ] 4. Evacuation scenario (JuPedSim) + metrics  ← user's priority
- [ ] 5. Event/fest crowd + density danger flags
- [ ] 6. Class-change, canteen, library scenarios
- [ ] 7. SUMO bus/parking/gate traffic + pedestrian coupling
- [ ] 8. What-if control panel + before/after comparison
- [ ] 9. Optimizer (AI feature A)
- [ ] 10. Natural-language control (AI feature B) + live streaming
- [ ] 11. Tests, README, validation vs benchmarks, calibration data list

## Notes / gotchas
- SUMO flows: don't combine `end` + `number` with `period`.
- JuPedSim pulls in PySide6/VTK (its optional visualiser) — large but harmless.
