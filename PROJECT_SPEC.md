# PROJECT: CampusTwin – an AI-assisted digital twin of REVA University

## Goal
Build a crowd + traffic simulation of REVA University's campus (Rukmini Knowledge Park,
Kattigenahalli, Yelahanka, Bengaluru) where I can change real-world conditions and watch
the campus respond. Main real-world use: evacuation safety and event crowd safety, plus
class-change congestion, canteen/library load, and bus/parking congestion.

## Working rules (important – I'm on a Claude Code Pro plan with limited usage)
1. Start in PLAN MODE. Show me the architecture and file tree and wait for my approval.
2. Build ONE stage at a time. After each stage: run it, show me it works, summarise in
   <=5 lines, then STOP and wait for me to say "next".
3. Create a CLAUDE.md first with: stack, folder layout, how to run, stage checklist.
   Update it after every stage so a fresh session can resume.
4. Keep code simple and commented. No heavy frameworks. Commit after each stage.
5. Never invent real REVA data. Anything I haven't given you (building footprints,
   headcounts, timetables, capacities) must be a clearly labelled ASSUMPTION in
   `config/assumptions.yaml`, easy for me to edit. Show a note in the UI that numbers
   are assumed until calibrated.
6. No real student personal data anywhere. Agents are synthetic.

## Stack
- Python 3.11+: simulation core.
- SUMO (install via pip: eclipse-sumo, traci, sumolib) for ROAD TRAFFIC: buses,
  cars, parking, gate queues. Do NOT clone SUMO source.
- JuPedSim (pip: jupedsim) for DENSE PEDESTRIAN CROWDS: corridors, canteen, gates,
  evacuation. SUMO's built-in "striping" pedestrian model may be used for light
  walking on sidewalks/crossings.
- Mesa (or plain Python) for the agent layer: timetables, decision logic.
- Frontend: single-page web viewer with Three.js (3D, simple extruded buildings,
  instanced agents) with a top-down toggle. Simulation runs in Python and exports
  trajectory JSON for replay first; live streaming (WebSocket) only in the last stage.

## Campus model
- Fetch the REVA campus area from OpenStreetMap (osmnx or SUMO's osmWebWizard /
  netconvert) using the real coordinates (verify them via Nominatim first and tell me
  what you found). Extract roads, building footprints, gates, paths.
- Build zones: lecture blocks, library, canteen/food court, auditorium, hostels,
  sports area, bus bay, parking lots, main gate(s), emergency assembly points.
- If OSM data is incomplete, generate a simplified layout and mark it as "schematic".
  Provide a simple JSON/YAML way for me to correct building positions and capacities.

## Agents
- Student/faculty agents with: home zone (hostel/gate/bus/parking), timetable, walking
  speed (sampled from a realistic distribution), and behaviour states:
  arriving, walking to class, in class, lunch queue, library, leaving.
- Population slider: 200 to 5,000 agents (keep it smooth in the browser).

## Scenarios (one button each)
1. Normal day (timetable-driven)
2. Class-change rush (many agents switch buildings at once)
3. Canteen lunch rush with queueing
4. Library occupancy over the day (exam-season toggle)
5. College event / fest crowd distribution (pick venue + attendance)
6. Emergency evacuation to assembly points (pick trigger building + time)
7. Bus + parking congestion at arrival and departure times

## What-if controls
Population, time of day, simulation speed, canteen capacity, close a gate/road/stairwell,
add an exit, stagger class timings (offset in minutes per department), rain on/off
(faster walking, more indoor crowding), extra shuttle buses.

## Metrics and visuals
- Live density heatmap over the 3D map; occupancy per building
- Average queue time (canteen, gate); max corridor density (people/m²)
- Evacuation: time to clear, time to reach assembly points, bottleneck locations
- Event: peak density per gate/path and a danger flag when density exceeds a threshold
  (put the threshold in the assumptions file, with a comment on its source)
- Charts of metrics over time and a before/after comparison of two runs

## AI features (last stages)
A. Optimizer: given a scenario, automatically test variants (staggered timings, extra
   exit, different gate usage) and rank them by the metric I choose. Show results as a
   table + "recommended change" with the expected improvement.
B. Natural-language control: a text box where I type e.g. "what if the main gate is
   blocked during lunch?" and the app converts it into scenario parameters (use the
   Anthropic API if I provide a key via env var; otherwise a simple keyword parser).

## Stages (stop after each)
1. Plan + CLAUDE.md + project scaffold + install check (SUMO, JuPedSim run a hello-world)
2. REVA map import -> SUMO network + building/zone data + 3D viewer showing the static campus
3. Agents + timetable + normal-day replay in the viewer
4. Evacuation scenario with JuPedSim + metrics (my priority use case)
5. Event/fest crowd scenario + density danger flags
6. Class-change, canteen, library scenarios
7. SUMO bus/parking/gate traffic and its coupling with pedestrians
8. What-if control panel + before/after comparison
9. Optimizer (AI feature A)
10. Natural-language control (AI feature B) + live streaming if time permits
11. Tests, README, a short validation section comparing results with published
    evacuation/crowd benchmarks, and a list of data I need to collect on campus to
    calibrate (headcounts at gates, timetable, canteen capacity, walking-speed samples)

Begin with Stage 1 in plan mode.