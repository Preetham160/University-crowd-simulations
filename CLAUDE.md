# CampusTwin — AI-assisted digital twin of REVA University

Crowd + traffic simulation of REVA University (Kattigenahalli, Yelahanka, Bengaluru) for
evacuation safety, event crowd safety, class-change / canteen / library load, bus & parking.

first read [PROJECT_SPEC.md](PROJECT_SPEC.md) for the full context before proceeding further in this file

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
  scenarios/normal_day.py   scenario 1 -> replay dict (paths + flat trips); exam season; dept offsets
  scenarios/facilities.py   scenario 6b: canteen (counters, seats, give-up) + library (entry gates) queues
  peds/common.py            gate_openings (wall gaps of gate width), walkable_area, free_spot, occupied,
                            building_doors (exit doors on a facade)
  peds/class_change.py      scenario 6a: door queues + JuPedSim between periods, late-to-class, corridor est.
  peds/evacuation.py        scenario 6: indoor hydraulic egress (doors, flow, queues) + JuPedSim outdoors
  peds/event.py             scenario 5: ingress -> venue packing (venue_spots) -> simultaneous egress
  metrics/density.py        DensityGrid (1 m cells, 3x3 window), peak map, hotspots
  traffic/sim.py            scenario 7: SUMO via TraCI — buses (bus-bay busStops), cars/two-wheelers to lots
                            (live occupancy), gate check stop, through traffic, SUMO pedestrians; NetGeo
scripts/                    check_install, hello_*, build_campus, run_normal_day, run_evacuation, run_event,
                            run_class_change, run_facilities, run_traffic, serve
web/                        index.html, css/app.css
  js/main.js                core: load run, scenario picker, layers, info panel, player, picking
  js/scene.js               Three.js scene (sky, trees, facades, labels, cameras, focusPoint)
  js/agents.js              Crowd: normal-day trip replay (InstancedMesh)
  js/frames.js              DensityHeat (live density grid + ground heatmap), FrameCrowd (frame replay,
                            "parked" people, density colours)
  js/modes/{normal,evacuation,event,classchange,facilities,traffic}.js   per-scenario UI (setup(ctx) ->
                            mode object, may be async; facilities/traffic wrap normal and load meta.source)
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
.venv/bin/python scripts/run_normal_day.py --exam          # -> output/runs/normal_day_exam/
.venv/bin/python scripts/run_class_change.py --period 3 [--offset "Main Block=5"]       (~30 s)
.venv/bin/python scripts/run_facilities.py [--source normal_day_exam] [--counters "TFC=3"]
.venv/bin/python scripts/run_traffic.py [--extra-shuttles 5] [--vph 300] [--gate-check 8] [--no-walkers]  (~4 min)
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
- [x] 6. Class-change, canteen, library scenarios (+ exam season, department offsets, corridor estimate)
- [x] 7. SUMO bus/parking/gate traffic + pedestrian coupling
- [ ] 8. What-if control panel + before/after comparison
- [ ] 9. Optimizer (AI feature A)
- [ ] 10. Natural-language control (AI feature B) + live streaming
- [ ] 11. Tests, README, validation vs benchmarks, calibration data list

## Campus facts (Stage 2)
- Nominatim: OSM way 353766456 "REVA University, Bellahalli Main Road, Kogilu" — 13.1 ha polygon.
- OSM has 14 campus buildings (7 named). Uses of unnamed ones, hostels, main gate (NW gate to
  Bellahalli Main Rd), assembly points, bus bay are ASSUMPTIONS in campus_overrides.yaml.
- Total assumed capacity ~16k. SUMO net: 454 edges, 434 car/bus (campus service roads opened to
  vehicles via data/sumo/campus.typ.xml, generated from traffic.road_speed_kmh), 16 pedestrian-only.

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

## Stage 6 requirements (from the user's original spec — keep satisfied)
- Class-change rush: many agents switch buildings at once.
- Canteen lunch rush with queueing; metric: average queue time. Canteen capacity (seats, counters)
  is an editable ASSUMPTION in assumptions.yaml (`facilities.canteen`), not real REVA data.
- Library occupancy over the day, with an exam-season toggle (`exam_season:` / `--exam`).
- Metrics: occupancy per building, max corridor density (p/m²), average queue time.
- Density heatmap like Stages 4–5 (class change and canteen & library views).
- Class timing offsets per department (`timetable.department_offset_min`, one department per
  academic block = ASSUMPTION placeholder) and canteen capacity live in assumptions.yaml:
  Stage 8's what-if panel changes them.
- Corridor density is an ESTIMATE (people walking indoors / `corridors.area_fraction_of_floor` of
  floor area), shown as "estimated average corridor density", separate from the simulated outdoor
  path density. It never drives danger flags: flags come only from simulated density.

## Class change + facilities (Stage 6)
- Both read the normal-day plan (output/runs/normal_day or normal_day_exam): same synthetic people.
- Class change: trips departing in [bell, class start + 5 min] -> indoor stair time -> door queue
  (1.3 p/m/s x 1.8 m per door) -> JuPedSim to the destination door -> stairs up. "Late because of
  crowding" uses crowding delay = door wait + (outdoor time - walked distance / free speed).
  Replay = event-style segments + buildings[{occupancy[], corridor[] per frame}], doors, hotspots.
- 5000 pop, period 3 (11:10), same bell: 2,589 trips, 948 walking at peak, paths 1.78 p/m² (ok),
  door waits <= 8 s, 209 late (89 because of crowding, mean delay 26 s), corridor est. <= 0.18 p/m².
  Staggered what-if (SV +5, East +10 min): peak walking 496, but 456 late — tight transfers between
  blocks — and East Block door queue 98 (2:20) as leavers meet arrivals at the same door.
- Facilities (assumed 6/6/1 counters): average canteen queue time 10:03, 1,203 give up at Reva
  Canteen; library peak 459 (55%) but entry queue 246 (2 gates). Exam season: canteen 12:18,
  library ~200% of seats for hours, entry queue ~890.

## Traffic (Stage 7)
- Spec: scenario 7 "bus + parking congestion at arrival AND departure times", coupled with pedestrians;
  metric "average gate queue time"; what-if "extra shuttle buses" (arrival/departure.extra_shuttles).
- run_traffic.py: MORNING SUMO run (traffic.window) from the normal-day plan -> arrivals {agent: (t, lot)}
  -> normal_day.run(arrivals=...) re-plans with the SAME random draws (only those arrivals move) ->
  EVENING run (traffic.window_pm) on that day -> actual departures overwrite agents.gone ->
  output/runs/normal_day_traffic*/ (= meta.source). Run replay = {meta, am, pm}.
- Morning: buses (planner: 50 riders/bus, 4 slots, ~11 buses per slot) stop in a bay busStop (lay-by,
  ASSUMPTION) and riders step off; cars/two-wheelers (per-agent mode & side, same both periods) go to
  Parking 1 (59 spaces, inside, Main Gate check stop) until full, then REVA College Parking (outside).
  Evening: riders walk gate -> bay as SUMO pedestrians; a bus leaves when loaded (>= its time) or
  bus_max_wait_min after it (latecomers take the next bus); late riders pooled into extra shuttles;
  vehicles leave their own lot (planner: drivers return to ag.origin).
- Riders + outside-lot drivers are SUMO pedestrians (striping) at crossings. Gate queue time = time
  each gate vehicle spends slow (< 1 m/s) before/at the gate edge (incl. the check).
- 5000 pop (all ASSUMED): MORNING 2,545 vehicles, 3,043 walkers; worst jam = Bellahalli Main Rd at the
  bus bay / Main Gate (gate-check queue spills onto the road, max 74 veh, avg gate queue time 5:45);
  buses arrive 17 min late on average; 565 late for first class because of traffic; Parking 1 full
  105 min. EVENING 3,036 vehicles; buses leave 6 min late avg, riders wait 10 min at the bay (most
  arrive early for their timetabled bus); exit gate queue time 2:05; 49 riders whose bus never reached
  the bay in the window are reported as not_delivered. Crossing waits ~4 min both periods.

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
- SUMO: netconvert's default type map closes highway=service to cars -> custom --type-files; --lefthand
  (India). Lot destinations: try every access edge near the lot (a fixed one caused U-turn gridlock).
  Sublane model (two-wheeler filtering) stalls vehicles mid-road here -> off (traffic.sublane_m: 0).
  Gridlock guards: --ignore-junction-blocker 20, --pedestrian.striping.jamtime 60. Net xy has a
  netOffset: subtract net.getLocationOffset() before the inverse projection (NetGeo.to_local). Lane 0 is
  often the sidewalk (lane_for). TraCI person.add(depart=-3) = now. sumolib needs pyproj for geo.
