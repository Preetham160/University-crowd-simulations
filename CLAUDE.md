# CampusTwin — AI-assisted digital twin of REVA University

Crowd + traffic simulation of REVA University (Kattigenahalli, Yelahanka, Bengaluru) for
evacuation safety, event crowd safety, class-change / canteen / library load, bus & parking.

first read [PROJECT_SPEC.md](PROJECT_SPEC.md) for the full context before proceeding further in this file

## Working rules (from the user — follow strictly)
- Build ONE stage at a time. After each: run it, show it works, summarise in ≤5 lines, STOP,
  wait for "next". Update this file + commit after every stage.
- User is on a limited plan: be economical, no subagents unless asked.
- UI and printed results use plain, everyday words (user request): e.g. "Find the best change", "too small to trust",
  "Our suggestion", "people/m²". Keep the required labels "preview – approximate" and the calibration notice.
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
  config.py  geo.py         assumptions loader, OUTPUT/RUNS (CAMPUSTWIN_OUTPUT moves outputs); LocalFrame lat/lon <-> m
  calibration.py            data/calibration.yaml (measured values, key = dotted path, file assumptions|campus_overrides)
                            -> load_assumptions() overlay / build.py overlay; check(), status() (N of 148 measured),
                            fingerprint() joins the run cache key only when measurements exist
  validation/               weidmann_speed, save() for scripts/validate_*.py
  replay_io.py              read_replay / read_traj (traj.bin -> times + positions, NaN = off the map) for tests/validation
  nlp/                      Stage 10 natural-language control: schema.py (SCHEMA = single source of truth, check_raw,
                            Vocab name matching, validate -> ParsedRequest), keywords.py (offline parser), ai.py
                            (Anthropic API: key/.env, model, cache, daily cap), __init__.py (parse, explain)
  uncertainty.py            Stage 12: statistics (describe, bootstrap_ci, wilson, risk, convergence), ensemble() over
                            seeds via runner.Queue (injectable batch), save() -> output/ensembles/<id>/, report();
                            sensitivity() one-at-a-time (point, effect, rank, check_budget) -> output/sensitivity/<id>/
  plain.py                  Stage 12 addendum: everyday-words layer. fmt_time ("9 min 45 s"), fmt_chance ("about 1 run in
                            10"), density levels + verdicts (Low risk / Watch / High risk), run_plain (index entry "plain":
                            summary, meaning, verdict, callouts, levels), ensemble_plain, sensitivity_plain (matters, actions)
  optimize.py               Stage 9 optimizer: METRICS, variants() from assumptions `optimizer`, combine(),
                            optimize() (screen -> verify -> noise verdict), save() -> output/optimizer/<id>/
  runner.py                 run manager: cache (sha1 of request -> output/runs/cache.json), Queue (parallel
                            subprocesses, @@progress parsing, cancel). Used by serve.py and the optimizer
  timing.py                 PH.lap() wall-clock phase timer + progress() '@@progress <pct> <phase>' lines + live()
                            '@@live {t, xy, m}' frames (only when CAMPUSTWIN_LIVE=1, max 4/s)
  websocket.py              minimal RFC 6455 helpers (handshake key, send, recv) for /ws/live
  whatif.py                 Stage 8: what-if dict -> changed assumptions/campus (apply, load_campus), run ids,
                            register() into index.json (+KPIs), panel spec + script commands (SCENARIOS)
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
  metrics/compare.py        headline KPIs (+ better direction) and one main curve per scenario (before/after)
  traffic/sim.py            scenario 7: SUMO via TraCI — buses (bus-bay busStops), cars/two-wheelers to lots
                            (live occupancy), gate check stop, through traffic, SUMO pedestrians; NetGeo
scripts/                    check_install, hello_*, build_campus, run_normal_day, run_evacuation, run_event,
                            run_class_change, run_facilities, run_traffic, reindex (KPIs + cache keys for old
                            runs), run_presets (demo presets, cached),
                            run_optimizer, run_ensemble + run_sensitivity (Stage 12), check_readability, build_static (dist/ for static hosting), serve (static + /api/whatif/spec + /api/runs [+ /<job>, /<job>/cancel]
                            + /api/optimize [+ /cancel] + /api/ask + /api/explain + WS /ws/live?job=)
web/                        index.html, css/app.css
  js/main.js                core: load run, scenario picker, layers, info panel, player, picking
  js/scene.js               Three.js scene (sky, trees, facades, labels, cameras, focusPoint)
  js/agents.js              Crowd: normal-day trip replay (InstancedMesh)
  js/whatif.js              What-if sheet (form from /api/whatif/spec, runs + polls) and Compare sheet
                            (KPI table with change, verdict cards, overlaid curves); ?compare=<id> ?whatif
  js/plain.js               Stage 12 addendum: Simple card (verdict badge, summary, best/typical/worst bars, What does this
                            mean? / What can I do about it?, crowding levels, limits, Export report), glossary tooltips
                            (termify + one floating #tip), Simple/Detailed switch (localStorage ct-detailed, body.detailed
                            shows .details-only), "How to read this", ensembleFor / sensitivityFor lookups
  js/uncertainty.js         Stage 12 "Uncertainty" sheet (?uncertainty[=<ensemble id>]): Simple card + "Which assumption
                            matters most?" chart; Detailed: chances, stats rows, sparkline, table (@detailed-start/end)
  js/report.js              printable one-page report (report.html?run=&ens=&sens=; print -> PDF), SVG mini-map of callouts
  glossary.json / .html     words explained (single source for tooltips, glossary page, check_readability.py)
  js/live.js                Stage 10 B live view (?live=<job>): WebSocket frames -> people in the 3D scene, LIVE badge,
                            progress, pause/cancel; opens the normal replay at the end or if streaming fails
  js/frames.js              DensityHeat (live density grid + ground heatmap), FrameCrowd (frame replay,
                            "parked" people, density colours)
  js/modes/{normal,evacuation,event,classchange,facilities,traffic}.js   per-scenario UI (setup(ctx) ->
                            mode object, may be async; facilities/traffic wrap normal and load meta.source)
output/                     run outputs (gitignored)
dist/                       GENERATED static demo site (gitignored; scripts/build_static.py)
tests/                      pytest
```
Coordinates: local metres, x = east, y = north of campus centre (13.1154027 N, 77.6357699 E),
equirectangular (campustwin/geo.py). Three.js maps (x, y) -> (x, height, -y).
SUMO net keeps its own UTM projection; convert via sumolib net.convertLonLat2XY.

## How to run
```bash
make run                                        # = setup + build campus + normal day (when missing) + serve
                                                #   "Port 8000 is already in use" = a viewer is still running: open it, stop it, or make run PORT=8001
make uncertainty [SCENARIOS="evacuation event"] [N=20] [SEEDS=5]   # Stage 12 ensembles + sensitivity (~6 min default set)
make reindex · make readability · make test (pytest + readability) · make clean (also output/ensembles, output/sensitivity)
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
.venv/bin/python scripts/run_class_change.py --whatif '{"rain": true, "exit_delta": {"Main Block": 1}}'  (any run_*)
.venv/bin/python scripts/run_event.py --mode preview [--no-frames] [--seed 9]   # Fast Preview / metrics only
.venv/bin/python scripts/reindex.py             # recompute KPIs + cache keys in output/runs/index.json
.venv/bin/python scripts/run_presets.py         # pre-compute the demo presets + baselines (parallel, cached)
.venv/bin/python scripts/run_optimizer.py --scenario evacuation --metric door_wait --budget 30 [--seeds 3]
    [--filter all|no_construction|free_only] [--args '{"agents": 5000}']     # -> output/optimizer/<id>/
.venv/bin/python scripts/run_ensemble.py --scenario evacuation|event|class_change|canteen|library --n 20 --seed0 1
    [scenario flags as run_*: --trigger --time --agents --venue --attendance --start --period --source] [--full]
    [--vary-day] [--parallel K] [--whatif '{...}']                          # -> output/ensembles/<id>/
.venv/bin/python scripts/run_sensitivity.py --scenario evacuation [--inputs exits,door_width] [--seeds 5]
    [--max-runs 200] [--force] [--full] [scenario flags]                    # -> output/sensitivity/<id>/
.venv/bin/python scripts/check_readability.py   # jargon shown in Simple mode without an explanation (exit 1 if any)
.venv/bin/python scripts/serve.py               # viewer at http://localhost:8000/web/ (+ what-if API)
                                                # URL opts: ?scenario=<run id> &t=12:05|<sec> &view=top &play
                                                #           &compare=<before run id> &whatif &optimize &ask=<text>
                                                #           &uncertainty[=<ensemble id>]
.venv/bin/python -m pytest -q
.venv/bin/python scripts/smoke_test.py          # tiny run of every scenario in a temp folder (~30 s)
```

### AI key (optional, Stage 10)
Without a key everything works: the "Ask" box uses the keyword parser and standard summaries.
To use the AI parser: `cp .env.example .env` and set `CAMPUSTWIN_ANTHROPIC_KEY=<your Anthropic API key>` (from
console.anthropic.com; NOT `ANTHROPIC_API_KEY`), or export it in the shell before `scripts/serve.py`. Optional
`CAMPUSTWIN_MODEL` (default `nlp.default_model` in assumptions: claude-opus-5-5; claude-haiku-5-5 is much cheaper).
`.env` is git-ignored; the key is never printed or logged. Cost caps: assumptions `nlp` (max_tokens, daily_call_cap).

## Stage checklist
- [x] 1. Plan + CLAUDE.md + scaffold + install check (SUMO & JuPedSim hello-world pass)
- [x] 2. REVA map import (Nominatim verify → OSM) → SUMO net + zones + 3D static viewer
- [x] 3. Agents + timetable + normal-day replay in viewer (+ realistic sky/trees/facades)
- [x] 4. Evacuation scenario (JuPedSim) + metrics  ← user's priority
- [x] 5. Event/fest crowd + density danger flags
- [x] 6. Class-change, canteen, library scenarios (+ exam season, department offsets, corridor estimate)
- [x] 7. SUMO bus/parking/gate traffic + pedestrian coupling
- [x] 8. What-if control panel + before/after comparison
- [x] 9. Optimizer (AI feature A)
- [x] 10. Natural-language control (AI feature B) + live streaming
- [x] 11. Tests, README, validation vs benchmarks, calibration data list
- [x] 12. Uncertainty + sensitivity: A ensembles, B one-at-a-time sensitivity, C viewer "Uncertainty" sheet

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
  5000 ppl -> 20:15, Main Block door queue 531 / 13:35 wait (normal-day plan regenerated in Stage 7). Outdoor density stays < 1 p/m²:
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

## What-if + compare (Stage 8)
- Spec controls: population, time of day, sim speed (= player bar), canteen capacity, close a gate / road /
  stairwell, add an exit, stagger class timings, rain, extra shuttle buses. Mapping (whatif.SCENARIOS):
  normal day: rain, offsets, closed_gates · evacuation: trigger/time/agents, rain, exit_delta ·
  event: venue/attendance/start, rain, closed_gates · class change: period/agents, rain, offsets, exit_delta ·
  facilities: rain, offsets, counters, seats, closed_gates · traffic: extra_shuttles, no_campus_parking
  ("close a road": the campus road to cars -> Parking 1 unusable), gate_check, vph, footbridge.
- Every run_* script takes --whatif JSON -> whatif.apply(a) (copy; a["whatif"] kept) + whatif.load_campus(a)
  (closed gates removed from points, dropped from gate_share/arrival_share). PLAN_KEYS (rain, offsets,
  closed_gates, extra_shuttles) re-plan the normal day in-process with the same seed. Old flags (--offset,
  --counters, --vph, ...) are shorthands for what-if keys.
- Rain (assumptions `rain`, ASSUMPTION): walking speed x1.1; 0.3 of the lawn probability moves to indoor
  choices (free period, lunch, linger). exit_delta: building_doors count + delta, min 1.
- Run id = baseline id, or <baseline>-wi-<sha1(whatif)[:6]>; index entry {id, scenario, label (+ "what-if: ..."),
  args, kpis, curve, whatif, base}. Compare only reads index.json (no replays). Corridor estimate KPI is
  better: "none" (info only, never a verdict).
- serve.py runs one job at a time (subprocess, argument list, no shell); run id from the script's "wrote" line.
- Checked: facilities Reva 10 / TFC 3 counters -> avg canteen queue 10:03 -> 9:40. Class change rain + Main Block
  +1 exit -> late 209 -> 204, crowding-late 89 -> 68, peak walking 948 -> 791. Evacuation 1500 Main Block +1
  exit -> all safe 9:46 -> 9:13, worst door wait 3:12 -> 2:27 (but all out of buildings +0:23: doors reassigned).

## What-if features (Stage 8 part B)
- Instant (player bar, no re-run): time of day, playback speed, population slider (normal-day based views:
  normal day, canteen & library, traffic). Crowd runs (evacuation/event/class change): population is a run
  setting (fewer people = less congestion) -> re-run control in the what-if sheet.
- Re-run controls: see Stage 8 above. Server (serve.py + runner.Queue): POST /api/runs -> job with pct + phase
  (from '@@progress' lines), cancel, queue (runs.ui_parallel, default 1; runs.max_parallel for batches).
- Presets (assumptions `presets`, pre-computed by run_presets.py, Full Accuracy, cached; sheet shows "ready"):
  Gate blocked (event, Main Gate shut — a LUNCH block has no effect yet because the plan has no off-campus
  lunch trips, so nobody crosses a gate at lunch: ASSUMPTION to revisit), Staggered +5 min (class change:
  SV/Science/Central +5 -> late 209 -> 340, peak walking 948 -> 708), Exam season (canteen & library vs
  normal day), Rain (class change), Rain at lunch (canteen & library).
- Compare: headline-metric one-liner ("After is worse by 63% on late for class (209 -> 340), but better on
  ..."), verdict cards, KPI difference table, 2 charts over time per scenario (compare.curves; index "curves").
  Notice "Numbers are assumed until calibrated" stays above the sheets.

## Optimizer (Stage 9)
- Metrics (lower = better, KPI keys of metrics/compare.py): evacuation clear_time (t_total) | door_wait;
  event peak_density (worst gate/path) | clear_time (egress_all); class change path_density | queue_time
  (door_wait_mean) | corridor_density (ESTIMATE, labelled); facilities canteen_queue_time | library_queue_time;
  traffic gate_wait (gate_am) | gate_queue (gate_queue_max).
- Variants + cost labels in assumptions `optimizer` (ASSUMPTION): offsets 5/10/15 per block (free: timetable),
  new exit / wider doors 2.4 m on exit_candidates (construction), gate_shift 50% gate->gate (free: signage),
  close a gate (low: staff), widen a gate +2 m (construction), counters +1..3 / library gates +1..2 (low),
  extra shuttles 2..10 (medium: bus), gate check 6/4 s (low: procedure). New what-if keys: exit_width,
  gate_width, gate_shift, library_gates. Filters: all | no_construction | free_only.
- Search: baseline + singles (Preview where whatif.PREVIEW, else full; random sample if > budget-5) ->
  pairs + all of the best combine_top improving singles (different slots) within budget -> top_k verified in
  Full with `seeds` seeds (None, 101, 202; default seed keeps frames) -> real gain only if mean gain >
  noise_factor x baseline pstdev AND max(variant) < min(baseline); otherwise "within noise", never recommended.
- UI: Optimize button (sheet: metric, budget, seeds, filter, progress/cancel, recommended box with seed range +
  plain sentence, ranked table with Full/preview/within-noise tags, show-filter, CSV, compare baseline vs rec).
- Bug found + fixed: parallel runs overwrote each other's index.json entries -> whatif.locked() (fcntl) +
  atomic replace for index.json and cache.json; cache hit requires the index entry.
- Results (5000 unless noted, ASSUMED inputs): evacuation 1500 clear time -> no reliable improvement (best
  -2.6% within ±14 s noise). Evacuation 5000 worst door wait: new Main Block exit 13:34 -> 12:48 (-6%, seeds
  12:34–13:09 vs baseline 13:20–13:48) = real gain, 1:45 wall. Canteen queue time: SV + Main + East Block +5 min
  10:00 -> 8:48 (-12%), 8 s — but staggering raised late-for-class in Stage 6/8 (single-metric optimizer:
  always check trade-offs in Compare). Class change, timetable only: SV Block +10 min -> peak path density
  1.89 -> 1.07 p/m² (-43%, real gain, 72 s); average door queue time is < 1 s at baseline -> nothing to gain
  (only screening winners are verified; clearly worse = "worse", not "within noise").
- Model limit (fixed after Stage 11, see the door fix in Stage 11): wider doors gave no gain because each door
  released people at ONE spawn point outside.

## Natural-language control (Stage 10 part A)
- "Ask" button: typed request -> POST /api/ask -> confirm card (summary, AI/keyword badge + note, "I assumed",
  "Please note", questions with choice buttons) -> Edit (what-if form pre-filled via ?whatif&prefill=, or optimizer
  via ?optimize&metric=&filter=) or Run (Stage 8 /api/runs + starting-point run for compare, or Stage 9
  /api/optimize) -> POST /api/explain (template, or AI text that may only use numbers present in the run's facts;
  otherwise the template replaces it).
- One RAW schema (nlp/schema.py SCHEMA) for both parsers; AI uses structured output (output_config.format
  json_schema, effort low) and its answer is re-checked by check_raw (reject -> keyword parser). validate():
  names via aliases ("SV block", "library"), unknown names -> question with choices (never guessed), ranges from
  assumptions `nlp.ranges` -> question, changes a scenario can't make -> note. Routes: run | optimise | ask.
- Fallback to keyword parser: no key, daily cap reached, API error/refusal, invalid JSON/schema. Cache by text +
  model in output/nlp/cache.json; usage per day in output/nlp/usage.json.
- Keyword parser reads clause by clause ("add an exit to X and close a stairwell in Y during a fire in Z").
- "Main gate blocked at lunch" parses to canteen & library with the gate closed, and says honestly that nobody
  leaves campus at lunch in this model (little effect expected; the event "Gate blocked" preset shows one).
- Checked: "evacuate Main Block at 11:30 with 3000 people and add an exit to Main Block" -> run + compare ->
  "Time until everyone is safe went from 13:42 to 13:32, 1% better ... most crowded spot outside got worse".

## Live streaming (Stage 10 part B)
- POST /api/runs {..., live: true} streams the run if it is a crowd run (evacuation, event, class change), not
  cached, and no other run is streaming (runner.Queue.streaming()); the runner sets CAMPUSTWIN_LIVE=1 for that
  subprocess only, so batch / optimizer runs never pay for it.
- Sims call timing.live(clock, lambda: positions, numbers) next to report_pct; runner keeps the newest frame
  (job.live, job.live_n). serve.py /ws/live?job=: hello (density thresholds) -> frame / status messages -> end
  {state, run_id, base}; client sends pause | resume | cancel. Pause = SIGSTOP / SIGCONT of the sim process.
  One viewer at a time (STREAM lock; others get "busy" and fall back). HTTP/1.1 101 (browsers need it).
- Viewer: "Watch live" button in the What-if / Ask progress -> ?live=<job>[&base=|&basejob=] -> walking people
  drawn as capsules scaled like the replay, coloured by local 3x3 m density; numbers panel; player bar hidden.
  End -> full replay (+ compare); socket error / busy / not streamed -> "NOT LIVE", polls the job, then opens
  the replay. Static replay path unchanged (live mode only when ?live= is present).
- Checked: evacuation 4000 streamed 62 frames in 20 s, pause held progress for 3 s, resume continued, end
  carried the run id; screenshots of an event streaming (3,000 people, live density) via Chrome DevTools.
- Screenshot tip: Chrome --screenshot waits for the page to go idle, which never happens with an open WebSocket
  -> start Chrome with --remote-debugging-port and call Page.captureScreenshot. macOS has no `timeout` command.

## Run speed (Stage 8 part A)
- Profiled by phase (cProfile can't see inside JuPedSim/SUMO C++ -> PH.lap timers; every run prints the table).
  Before: event 197 s (JuPedSim steps 96%), traffic 196 s (TraCI per-vehicle getX() 79%), class change 26 s
  (JuPedSim 84%), evacuation 5000 22 s (JuPedSim 83%), canteen/library 0.2 s.
- Changes: TraCI subscriptions (one batch call per record step) -> traffic 84 s, metrics identical (one jam
  total 1376 vs 1377 veh-min). Cache by request hash -> identical runs instant (viewer, CLI, optimizer).
  Fast Preview (`preview:` in assumptions: JuPedSim dt 0.1 vs 0.05, coarser recording, SAME population):
  event 98 s, class change 13 s, evacuation 5000 12 s. Parallel: runner.Queue, cap runs.max_parallel (9).
  Not done (profile shows no gain): skipping heatmap/frames (<10%), reusing pre-T state (no shared part).
- Preview only where it helps (whatif.PREVIEW = evacuation, event, class change); traffic preview measured 79 s
  vs 84 s, so traffic/canteen/normal day always run full. --no-frames = metrics only (no traj.bin, hidden).
- Accuracy guard (preview vs full): evacuation 5000 times -4..-8% (optimistic), door queue/density equal;
  event densities -7..+6%, all-out +3%; class change late +7%, crowding-late +12%, path density +25%,
  door wait +21% (8.1 vs 9.8 s). => Preview is for screening/ranking only; the UI labels it
  "preview – approximate", warns when a comparison mixes preview and full, and never overwrites full runs
  (separate id suffix -preview).

## Stage 11
- A: tests/test_core.py (places reachable on the walk graph, every assumptions section labelled ASSUMPTION except
  technical ones + verified `campus`, density grid known values, more people never clear faster, traj reader).
  scripts/smoke_test.py runs all 6 scenarios small with CAMPUSTWIN_OUTPUT=<temp dir> (30 s, real runs untouched).
  Fresh-clone check (clone -> uv venv -> install -> build_campus -> smoke -> pytest): passed after fixing scripts that
  read the plan from a fixed output path; the optimizer cache test skips when no baseline is on disk.
  Removed scripts/profile_run.py (every run prints its phase table) and unused imports/variables (ruff F401/F841).
- B: README.md (problems, features, setup, running, data-flow diagram, layout, limitations, credits). Screenshots in
  docs/img/ (headless Chrome; evacuation ?t= takes seconds after the alarm, e.g. t=420). Licences read from installed
  package metadata (SUMO EPL-2.0 OR GPL-2.0+, JuPedSim LGPL-3.0+, numpy/shapely BSD-3, pyyaml/pyproj/pytest MIT,
  anthropic Apache-2.0), three.js MIT from its package.json, OSM ODbL + fonts OFL-1.1 from official pages.
  Project licence: existing Apache-2.0 LICENSE kept.
- C: docs/validation.md + scripts/validate_{speeds,flow,density_speed,evacuation}.py (helpers campustwin/validation,
  JSON in output/validation/). Sources read in full text (arXiv PDFs via pypdf in a uvx env): Seyfried 2005, Seyfried
  2009 (bottleneck Table 1/2), Kretz 2009 (Weidmann params). Findings: free speeds OK (1.34). KNOWN ISSUES:
  (1) JuPedSim CFSM default time_gap 1 s -> bottleneck flow 0.9-1.0 p/(m s) vs 1.6-2.0 measured (0.5 s -> 1.41);
  (2) building doors release at ONE outside spot -> achieved 0.41-0.44 p/(m s) vs assumed 1.3 -> evacuation building
  clear times 2-2.5x the hand calculation (consistent when the achieved flow is used); also why wider doors don't help;
  (3) crowded speeds 25-55% of Weidmann above 1.5 p/m²; (4) warn 4 p/m² is lenient for moving crowds (Still: 2-4).
  NBC 2016 Part 4: only the 500 mm exit unit confirmed; travel distance / occupants per unit unverified.
- D: docs/calibration_checklist.md (19 rows: what, how, key, affects, priority; privacy rules). data/calibration.yaml +
  scripts/import_calibration.py (CSV key,value,file,source,date,notes; refuses unknown columns, unknown keys, text for
  numbers, wrong list length, app-setting sections; new names only for *_by_building / campus items; list index ok:
  assembly_points.0.center). New settable keys (defaults keep results identical): evacuation.exits_by_building,
  evacuation.exit_width_by_building, walking_speed.time_gap_s (JuPedSim CFSM gap, all crowd sims). Viewer notice:
  "Numbers are assumed until calibrated · 0 of 148 inputs measured" (GET /api/calibration). 148 = numeric leaves outside
  NOT_INPUTS sections, minus TECHNICAL_KEYS (dt, recording, ...).
- Door fix (after Stage 11): door_lanes() in peds/common.py = release spots across the door width (one per 2R+0.1 m,
  centre first) for evacuation + class change; runner.MODEL_VERSION {evacuation: 2, class_change: 2} re-keys their cache.
  Evac 1500: all safe 9:45 -> 8:50, worst door wait 3:12 -> 2:23; 5000: 20:15 -> 19:53, Main Block doors 0.44 -> 0.70
  p/(m s); wider Main Block doors now help (90% safe 14:00 -> 11:12). Class change unchanged (late 209 / 89), path peak
  1.89 -> 2.22 p/m² (people leave faster). Presets + saved optimizer results re-run.
- Known issues (open): doors still ~1/2 of assumed flow (people keep the door chosen at the start -> uneven doors);
  engine time gap untuned (bottleneck flow ~half of experiments); warn 4 p/m² late for moving crowds; nobody leaves
  campus at lunch; Fast Preview up to ±25%; indoor movement and SUMO traffic unvalidated; NBC figures unverified.

## Uncertainty (Stage 12 part A: ensembles)
- Every scenario already took --seed (defaults: normal day 7, evacuation 3, class change 4, event 5, facilities 6,
  traffic 8 = whatif.DEFAULT_SEEDS). tests/test_uncertainty.py checks same seed -> same metrics, other seed -> different.
- What a seed changes: the scenario's own draws (reaction, floor, spot, service/arrival times). Who is where comes from
  the saved normal-day plan unless --vary-day (what-if "day": {seed} re-plans the day with that seed).
- New what-if keys (uncertainty tools only; empty = old run ids / cache keys): "assume" {dotted.path: value} (set any
  assumption, via calibration._walk) and "day" {seed, agents}. whatif.replans(wi) = PLAN_KEYS, "day", or an "assume"
  under walking_speed/arrival/departure/timetable/population/exam_season -> scripts re-plan the normal day.
- run_ensemble.py: seeds seed0..seed0+n-1 through runner.Queue (cores-1), cache reused; Fast Preview where it exists
  unless --full (printed). Ensemble runs are hidden/metrics only; the script's default seed maps to the plain baseline
  request (frames kept) and uncertainty.reuse() takes whichever frames variant is on disk -> existing runs never rewritten.
- Per metric: n, mean, median, sd, p5-p95, bootstrap 95% CI of the mean (2000 resamples, fixed rng). Risk = runs over
  density_thresholds.danger (and warn) / n with Wilson 95% interval; warning below uncertainty.ensemble.min_runs_for_chance
  (20). Convergence: running mean + CI; settled = last quarter of running means inside the final CI and half-width
  < 5% of the mean (or < 2 s / 0.05 p/m² / 1 for means near 0); else "try --n 2N".
- Output output/ensembles/<id>/summary.json {name, scenario, label, args, whatif, mode, seeds, n, failed, vary_day,
  what_varies, note, preview_note, measured, model, thresholds, metrics[{key,label,unit,n,mean,median,sd,p5,p95,min,max,
  ci_lo,ci_hi,convergence{n,mean,lo,hi,settled,note}}], risk{metric,label,danger,warn}, runs[{seed,run_id,<metric>...}]}
  + runs.csv (seed, run id, scenario, mode, vary_day, arg_*, whatif, metrics) + output/ensembles/index.json.
  Event adds one "gate:<name>" density metric per gate (from replay.json).
- Results (20 seeds, ASSUMED inputs): evacuation 1500 preview: all safe 8:15–8:59 (p5–p95), door wait 1:37–2:17, outdoor
  peak 0.89–1.00 p/m², P(> danger) 0/20 (0–16%), 20 s. Class change 5000 preview: path peak 1.56–2.22 p/m², late
  201–249 (single run said 209), 75 s. Canteen 5000: avg queue 9:56–10:07, 6 s. All settled at n = 20.

## Sensitivity (Stage 12 part B: one at a time)
- assumptions `uncertainty.sensitivity` {seeds 5, max_runs 200} + `uncertainty.inputs` (each: label, kind, low/base/high,
  applies, comment on why that range; ASSUMPTION): exits (exit_delta -1/0/+1 on every building), door_width
  (set evacuation.exit_width_m 1.2/1.8/2.4), walk_speed (set walking_speed.mean 1.15/1.34/1.5 -> re-plans the day),
  population (people x0.7/1/1.3; above population.max the day is re-planned via what-if "day": {agents}),
  premovement (scale evacuation.premovement_s.* and event.egress_reaction_s x0.5/1/2), main_gate_share
  (share event.arrival_share Main Gate 0.40/0.55/0.70, others rescaled). Pre-movement already existed (no new one).
- Points = base (plain run, no what-if) + each input low/high, the SAME seeds at every point (paired). Effect =
  mean(high) - mean(low), bootstrap CI of the per-seed differences; "clear" only if the CI excludes 0 AND the low/high
  [min, max] ranges overlap < 50% of the narrower one; otherwise "too small to tell apart from randomness", never ranked.
  Rank = clear effects by |effect|. Budget: runs = seeds x (1 + 2 x inputs), printed first, refused above --max-runs
  unless --force.
- Output output/sensitivity/<id>/summary.json {name, scenario, label, args, whatif, mode, seeds, n_runs, n_ok, inputs,
  not_used, note, preview_note, metrics[{key, label, unit, base{describe}, inputs[{input, label, low_value, base_value,
  high_value, low{describe}, high{describe}, effect, effect_lo, effect_hi, overlap, clear, effect_pct, rank}], sentence}],
  runs[{input, level, seed, run_id, args, whatif, metrics}]} + runs.csv + tornado.csv + index.json.
- Results (5 seeds, Fast Preview, ASSUMED): evacuation 1500 (55 runs, 51 s): all-safe time most sensitive to pre-movement
  delay (+30% low->high), then people (+18%), walking speed (-11%), exits (-11%), door width (-5%); worst door wait to
  people (+94%), then exits (-82%), door width; outdoor peak density only door width and people are clear. Canteen
  (25 runs, 9 s): average queue to people (+19%), then walking speed (+9%, faster walkers reach the counters together).
- Optional Latin hypercube + rank correlation (combined effects): NOT done (skipped to save usage).

## Uncertainty sheet (Stage 12 part C)
- "Uncertainty" button in the actions bar (also in the static demo). Reads ../output/ensembles/index.json +
  ../output/sensitivity/index.json and the chosen summary.json (no API). Picks the newest ensemble of the current
  scenario (facilities -> canteen, library) and the newest sensitivity with the same name.
- Shows: fixed label "Based on N simulated runs with assumed inputs. These ranges show simulation randomness and
  assumed-input sensitivity, not real-world prediction." + "Numbers are assumed until calibrated" (top notice stays);
  preview warning; n + seeds + what changes between runs; danger/warn chance cards (count of n, 95% interval, <20 warning);
  per metric: median, band 5-95% + mean CI + median tick, running mean + CI sparkline with settled / not settled chip;
  tornado per metric (tabs): bars low/high mean around the base mean, ranks, faded = too small to tell apart, sentence.
- build_static.py copies output/ensembles and output/sensitivity into dist/ when they exist.
- Gotcha: an older serve.py left running on a port serves OLD API code (e.g. a stale calibration count) — check
  serve.log for "Port ... already in use" before trusting a screenshot.

## Plain language for everyone (Stage 12 addendum; replaced the first Part C look)
- Audience: students, parents, college staff. Everything readable in everyday words; "people", never "agents";
  "p/m²" -> "people per m²" everywhere in the viewer; legend levels renamed Room to move / Crowded / Very crowded.
- campustwin/plain.py writes all sentences from templates with ONLY numbers from the runs (or config limits); tests
  (tests/test_plain.py) check every number in the text can be made from the data, the formats, and the levels at the
  thresholds. Stored: index entries "plain" (whatif.register + reindex.py), ensembles/sensitivity summary.json "plain"
  (save + reindex.py refreshes the wording without re-running anything).
- assumptions `plain_language` (NOT_INPUTS, count stays 148): density_levels (Room to move < 2 [UK event planning], Crowded 2,
  Very crowded = warn 4, Dangerous = danger 5 [G. K. Still], each with meaning + source tooltip); risk_crowd (Watch from 2,
  High from warn, or any run over danger) on the WORST case (95th percentile, or the single run); risk_wait canteen 10/20 min,
  library 5/15 min, gate 2/5 min = ASSUMPTIONS (no standard); actions per sensitivity input (text, helps higher|lower, cost key
  -> Free / Low cost / Costs money / Needs construction). A suggestion is shown only if its effect is clear AND moving the input
  in the actionable direction improves the headline result. Input labels now plain ("Number of exits", "How long people take
  to start moving").
- Viewer: run panel = Simple card (+ ranges when an ensemble with the same settings exists, + suggestions from the newest
  sensitivity of that scenario) and the old panel under Detailed. Map callouts (CSS2DObject at height 26, z-index 1000):
  icon + level word + "Main Gate: crowded at 20:07 (3.1 people per m²)", click -> two lines. Uncertainty sheet: How to read
  this (dismissible), Simple card, chart with plain labels + caption "Longer bar = this assumption changes the result more.";
  Detailed adds the statistics. report.html = one printable page (title, one-sentence situation, verdict, summary, ranges,
  mini-map + callouts, top 3 suggestions, limits box). glossary.html. Text >= 16px in the new parts; phone layout for sheets.
- Gotcha (fixed): nothing may be awaited in main.js between setting `mode` and showSummary() — the per-frame refresh then
  hits a missing panel element, throws, and stops the render loop (black scene, no labels). Plain data loads before the mode.
- Bug found + fixed (pre-Stage 12): optimizer screening of facilities (full mode, no frames, default seed) re-used the baseline
  id and flipped facilities-5000 to hidden; whatif.register now never hides an existing visible run with the same id.
- check_readability.py scans generated plain texts + web/js/plain.js + uncertainty.js (outside @detailed-start/end, without
  <code>, comments, ${code}): REPLACE list (median, percentile, confidence interval, p/m², agents, seed, egress, settings
  names like density_thresholds.warn ...) and EXPLAIN list (must be in glossary.json). Currently: OK.
- Not done: the rest of the app's phone layout (side panels overlap on small screens) predates this stage.

## Static demo deploy (Vercel)
- `.venv/bin/python scripts/build_static.py [--runs <ids or patterns>] [--frame-step N] [--max-file-mb 50]` -> dist/
  (index.html -> web/, web/, data/campus.json, output/runs/<id>/ + index.json; same relative paths as serve.py).
  Adds the normal-day plans that facilities/traffic runs read (meta.source). replay.json rewritten compactly (no loss).
  traj.bin > 50 MB (or --frame-step) keeps 1 frame in k -> replay.traj_segments (people only; charts keep full detail).
  Never touches output/. Stops if a .env file or key-like text ends up in dist/. Prints size vs Vercel CLI limits.
- dist/web/index.html gets window.CAMPUSTWIN_STATIC {calibration}: viewer makes no /api calls, shows the demo banner,
  keeps only Compare (What-if / Best change / Ask / live removed); OSM attribution + assumed-numbers notice stay.
- All runs = 695 MB: fits Vercel Pro (1 GB CLI upload), NOT Hobby (100 MB). Hobby: pick runs, e.g. `--frame-step 2
  --runs normal_day evac-main-block-1130-1500 "evac-main-block-1130-1500-wi-*" event-stadium-3000-1800
  class-change-p3-5000 facilities-5000 facilities-5000-exam traffic-5000` (45 MB).
- Deploy: `npx vercel@latest login` once, then `cd dist && npx vercel@latest deploy --prod` (static, no build step).
- Checked: python -m http.server in dist/ + headless Chrome via DevTools protocol (8 URLs: root redirect, evacuation,
  thinned event 6000, class change, facilities, traffic, compare, ?whatif&live ignored): no console errors, no 404s.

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
