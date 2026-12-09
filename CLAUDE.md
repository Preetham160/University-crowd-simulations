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
  campus/                   osm_fetch.py, build.py (-> campus.json), sumo_net.py (netconvert),
                            walkgraph.py (OSM walking graph, places, all-pairs shortest paths)
  agents/population.py      synthetic agents + DayPlanner (timetable-driven trips)
  agents/state.py           states_at(replay, T): who is in which building / outdoors at time T
  scenarios/normal_day.py   scenario 1 -> replay dict (paths + flat trips)
  peds/common.py            gate_openings (wall gaps of gate width), walkable_area, free_spot, occupied
  peds/evacuation.py        scenario 6: indoor hydraulic egress (doors, flow, queues) + JuPedSim outdoors
  peds/event.py             scenario 5: ingress -> venue packing (venue_spots) -> simultaneous egress
  metrics/density.py        DensityGrid (1 m cells, 3x3 window), peak map, hotspots
  traffic/                  (Stage 7)
scripts/                    check_install, hello_*, build_campus, run_normal_day, run_evacuation, run_event, serve
web/                        index.html, css/app.css
  js/main.js                core: load run, scenario picker, layers, info panel, player, picking
  js/scene.js               Three.js scene (sky, trees, facades, labels, cameras, focusPoint)
  js/agents.js              Crowd: normal-day trip replay (InstancedMesh)
  js/frames.js              FrameCrowd: segment/frame replay + "parked" people + density colours + heatmap
  js/modes/{normal,evacuation,event}.js        per-scenario UI (setup(ctx) -> mode object)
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
.venv/bin/python scripts/run_normal_day.py      # -> output/runs/normal_day/replay.json (5,000 agents)
.venv/bin/python scripts/run_evacuation.py --trigger "Main Block" --time 11:30 --agents 1500
.venv/bin/python scripts/run_event.py --venue Stadium --attendance 3000 --start 18:00   (~3 min)
.venv/bin/python scripts/serve.py               # viewer at http://localhost:8000/web/
                                                # URL opts: ?scenario=<run id> &t=12:05|<sec> &view=top &play
.venv/bin/python -m pytest -q
```

## Stage checklist
- [x] 1. Plan + CLAUDE.md + scaffold + install check (SUMO & JuPedSim hello-world pass)
- [x] 2. REVA map import (Nominatim verify → OSM) → SUMO net + zones + 3D static viewer
- [x] 3. Agents + timetable + normal-day replay in viewer (+ realistic sky/trees/facades)
- [x] 4. Evacuation scenario (JuPedSim) + metrics  ← user's priority
- [x] 5. Event/fest crowd + density danger flags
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

## Replay format (Stage 3) — reuse for later scenarios
`output/runs/<scenario>/replay.json`: meta (day window, periods, lunch, purposes), places
[{id,name,kind,xy,open}], paths [{pts:[x,y,...], len}], agents {role, home, speed, gone, origin,
start}, trips = flat [depart_s, path_id, dest_place, purpose] * n. The viewer interpolates
positions (no per-second frames). Population slider = first N agents (no re-run needed).
Stage 4 (JuPedSim) will need per-frame trajectories instead -> add a second, frame-based format.

## Evacuation (Stage 4)
- Run = output/runs/evac-<building>-<hhmm>-<n>/ replay.json (meta, metrics, series, buildings+doors,
  hotspots, density grid, assembly_points) + traj.bin (Int16 [frame][agent][x*10,y*10], -32768 = absent,
  frame k at (k+1)*frame_dt). output/runs/index.json lists runs for the viewer picker.
- Results (assumed params): 1500 ppl @ Main Block 11:30 -> all safe 9:45, worst door wait 3:12;
  5000 ppl -> 21:07, Main Block door queue 563 / 14 min wait. Outdoor density stays < 1 p/m²:
  indoor exits are the bottleneck on this open campus (exits per building is the key assumption).
- Mode modules expose: title, range, startT, speeds, sunHour, clock, ticks, layers, population,
  legendHTML, update, summaryHTML, bindSummary, buildingStats, tooltipExtra, refresh.

## Event (Stage 5)
- Venues in campus_overrides.yaml `event_venues` (Stadium, Central Lawn, North Lawn); gate widths
  `width_m` (8/4/3 m assumed). Wall is closed except gate openings (common.gate_openings).
- Replay: segments [{t0, dt, f0, n}] (ingress 4 s frames, egress 1 s) + agents.in_venue/spot/left;
  viewer parks people at their spot between in_venue and time.end.
- Venue packing: triangular lattice 0.42 m + R2 low-discrepancy thinning; density front_density at
  the stage -> back_density at the rear of the crowd. Measured peak ≈ front_density + ~0.2.
- 3000 @ Stadium 18:00: worst = venue front 4.22 (WARN); paths 3.67 near SV Block; Main Gate 3.1;
  all out 14:12. Sim ~3 min (JuPedSim CFSM dominates; dt 0.05).

## Notes / gotchas
- SUMO flows: don't combine `end` + `number` with `period`.
- JuPedSim exit stages must be convex polygons (use .convex_hull). Hold agents with
  desired_speed=0 and release via sim.agent(id).model.desired_speed = v.
- JuPedSim: `agents_in_range` returns an iterator (always truthy) -> use next(iter(...), None).
  add_agent fails if < 2*radius from another agent -> spawn via free_spot(). Agents already inside
  an exit stage count as arrived (don't add them).
- JuPedSim pulls in PySide6/VTK (its optional visualiser) — large but harmless.
- Viewer screenshot check: headless Chrome with `--use-angle=swiftshader --enable-unsafe-swiftshader
  --virtual-time-budget=8000 --screenshot=...` works for WebGL.
- Viewer labels are auto-decluttered by priority (scene.js `declutter`).
