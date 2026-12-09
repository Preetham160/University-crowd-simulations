# Calibration checklist: real REVA data to collect

> **Numbers are assumed until calibrated.** Today every campus input is an assumption: the viewer shows
> "Numbers are assumed until calibrated · 0 of 148 inputs measured". Each row below replaces assumptions with
> measurements. You can load them **without code changes** (see [How to load measurements](#how-to-load-measurements)).

**Privacy:** collect **counts, times, widths and averages only**. Never collect names, roll numbers, phone numbers,
photos of identifiable people, or anything about a single person. For videos (drills, gates), count on the spot or
from footage that is deleted after counting, and follow REVA's own rules on recording.

**Priority:**
- **★★★:** large effect on the main results, or flagged by [validation.md](validation.md).
- **★★:** clear effect on one scenario.
- **★:** fine-tuning.

## The checklist

Keys are dotted paths:
- **`assumptions:`** keys point into `config/assumptions.yaml`.
- **`campus:`** keys point into `data/campus_overrides.yaml`. Gate and building numbers (e.g. `3669882341`) are the OpenStreetMap ids listed in that file.

| # | What to collect | How | Key(s) it replaces | Affects most | Priority |
|---|---|---|---|---|---|
| 1 | **Real exits per building**: number of external exit doors, plus the narrowest clear width of each exit route | Facilities / estate team drawings, checked on a site walk with a tape measure | assumptions: `evacuation.exits_by_building.<building name>`, `evacuation.exit_width_by_building.<building name>`; fallbacks `evacuation.exits_per_100m_perimeter`, `evacuation.exit_width_m` | Fire drill (time until safe, door waits), class-change door queues | ★★★ |
| 2 | **Floors, use and normal occupancy of each building**, plus floor plans (corridor and stair layout) | Estate office; building register; timetable room allocation | campus: `buildings.<id>.type`, `.levels`, `.capacity`, `.name`; assumptions: `buildings.m2_per_person.*`, `buildings.usable_floor_fraction`, `corridors.area_fraction_of_floor`, `evacuation.internal_walk_m` | Everything indoors: who is where at a given time, evacuation, the corridor estimate | ★★★ |
| 3 | **Headcounts at each gate by time of day**: people in / out per 15 minutes, on foot and by vehicle, on 2–3 normal days | Observers or security gate registers (totals only) | assumptions: `arrival.gate_share.*`, `arrival.hostel`, `arrival.walk_in`, `arrival.parking`, `arrival.faculty_staff`, `departure.faculty_leave`, `population.home_zone_share.*` | Normal day, buses & parking, gate crowding, closed-gate what-ifs | ★★★ |
| 4 | **People on campus on a normal day**: students, faculty, staff, hostel residents | Registrar / HR / hostel office (totals only) | assumptions: `population.max`, `population.default`, `population.share.*`, `population.home_zone_share.hostel` | All scenarios (crowd size) | ★★★ |
| 5 | **Door and gate flow counts**: people per minute through one busy door at a class change, and at the main gate at peak | Count from a doorway for 5–10 minutes (stopwatch or video, counts only); measure the door width | assumptions: `walking_speed.time_gap_s` (crowd engine), `evacuation.specific_flow_p_per_m_s` | Every crowd result: door waits, gate crowding, clear times (validation §2: the engine is too slow at doors) | ★★★ |
| 6 | **Fire drill observations**: time from alarm to first person moving, time to empty each building, time to reach the assembly point | Timed during the official drill (observers with stopwatches at doors and stairs) | assumptions: `evacuation.premovement_s.trigger`, `.others`, `evacuation.alarm_delay_other_buildings_s`, `evacuation.stair_time_per_storey_s` | Fire drill (time until safe) — the only direct check of evacuation results | ★★★ |
| 7 | **Real timetable and department-to-block mapping**: period start/end times, lunch window, which department uses which block, and how full classes are | Timetable office (aggregate class sizes per block and period) | assumptions: `timetable.periods`, `timetable.lunch`, `timetable.department_offset_min.<block>`, `timetable.class_prob`, `timetable.home_block_prob` | Class change, canteen lunch rush, normal day | ★★★ |
| 8 | **Canteen data**: seats and serving counters per canteen, serving time per person, typical eating time, how long people wait before giving up | Canteen operators (seats, counters); stopwatch at the counter for 30+ customers | assumptions: `facilities.canteen.seats.<canteen>`, `.counters.<canteen>`, `.service_s`, `.eat_min`, `.give_up_margin_s`; campus: `point_venues` food `capacity` | Canteen queue time, people giving up | ★★ |
| 9 | **Library data**: seats, entry gates, entry time per person, occupancy by hour on normal and exam days | Library office; gate-counter totals per hour (no member data) | assumptions: `facilities.library.seats.*`, `.entry_gates`, `.entry_s_per_person`, `exam_season.*` (library and linger choices) | Library occupancy and entry queue, exam-season preset | ★★ |
| 10 | **Walking speeds**: time 50–100 people walking a marked 20 m stretch on a path at a quiet time (and some in rain) | Stopwatch observation; record only the times | assumptions: `walking_speed.mean`, `.sd`, `.min`, `.max`; `rain.speed_factor_outdoor` | All crowd results (Indian campus speeds may differ from the European lab values; validation §1) | ★★ |
| 11 | **Bus schedules**: arrival and departure times, number of buses, seats per bus, how long buses stop | Transport office | assumptions: `arrival.bus_times`, `arrival.bus_capacity`, `departure.bus_times`, `traffic.bus_min_dwell_s`, `traffic.bus_alight_s_per_person`, `traffic.pm.*` | Buses & parking, late-for-class from traffic, extra-shuttle what-if | ★★ |
| 12 | **Parking**: spaces per car park (cars and two-wheelers), occupancy every 30 minutes, share of people coming by car / two-wheeler | Security office counts; a walk-round count of spaces | assumptions: `traffic.parking.m2_per_car_space`, `traffic.parking.two_wheeler_space`, `traffic.mode_split.*` | Car parks filling up, gate queues | ★★ |
| 13 | **Gate security check**: seconds per car and per two-wheeler at the main gate | Stopwatch for 30+ vehicles at peak | assumptions: `traffic.gate_check_s.car`, `traffic.gate_check_s.two_wheeler` | Gate queue time and length (morning jam) | ★★ |
| 14 | **Road traffic past the campus**: vehicles per hour on Bellahalli Main Road each way, and the vehicle mix | 15-minute manual count at peak, or local traffic data | assumptions: `traffic.background_vph_per_direction`, `traffic.background_mix.*`, `traffic.from_north_share` | Buses & parking (jam on the main road) | ★★ |
| 15 | **Gate widths and which gates are open when** | Tape measure; security office | campus: `gates.<id>.width_m` (Main Gate `3669882341`, Back Gate `11027573765`, West Gate `11395683786`) | Event entry and exit, gate crowding, traffic | ★★ |
| 16 | **Official assembly points**: location and usable area of each | Safety officer / fire plan | campus: `assembly_points.<n>.center`, `assembly_points.<n>.radius` (n = 0, 1, 2 …) | Fire drill (walking distance, space per person at the assembly point) | ★★ |
| 17 | **Event attendance records**: attendance, arrival times, gates used, how people spread inside the venue, how quickly they leave | Events office records; gate counts during a fest; crowd photos to estimate density (people per m²) | assumptions: `event.attendance`, `event.arrival.*`, `event.arrival_share.*`, `event.front_density`, `event.back_density`, `event.egress_reaction_s`; campus: `event_venues` | Event crowding and clear time | ★★ |
| 18 | **Free-period, lunch and after-class habits**: share going to the library, canteen, lawns or staying put | Short anonymous survey (aggregate percentages) or headcounts at those places | assumptions: `timetable.free_period.*`, `timetable.lunch_choice.*`, `departure.linger_prob`, `departure.linger_choice.*` | Canteen and library load, normal day | ★ |
| 19 | **Rain behaviour**: how much indoor places fill up on rainy days | Headcounts in the canteen and library on rainy vs dry days | assumptions: `rain.indoor_preference` | Rain presets | ★ |

**Extra checks** (these confirm results rather than replace a key):
- photos with known floor areas at busy spots during a class change and a fest, giving people per m²;
- the time until everyone is safe in a real drill.

Compare both with the matching run in the viewer.

## How to load measurements

1. **Fill in the template:** copy `data/calibration_template.csv` and fill in the `value`, `source` and `date` columns. Rows with an empty value are skipped. Values are written like `1.8`, `4` or `[20, 75]`.

   ```csv
   key,value,file,source,date,notes
   evacuation.exits_by_building.Main Block,4,assumptions,site walk with estate team,2027-01-15,
   gates.3669882341.width_m,7.5,campus_overrides,tape measure,2027-01-15,Main Gate
   ```

2. **Check, then import:**

   ```bash
   .venv/bin/python scripts/import_calibration.py my_counts.csv --dry-run   # checks every row, writes nothing
   .venv/bin/python scripts/import_calibration.py my_counts.csv             # writes data/calibration.yaml
   .venv/bin/python scripts/import_calibration.py --status                  # "N of 148 assumed numbers are measured"
   ```

   The importer refuses the whole file if any row is wrong. It reports the line, for example:
   - an unknown key;
   - text where a number is expected;
   - a list of the wrong length;
   - a missing source or date;
   - an app setting rather than a campus input.

   It also refuses any column other than `key, value, file, source, date, notes`, so personal data cannot slip in.
3. **Rebuild the campus, if needed:** after changing `campus_overrides` values, run `.venv/bin/python scripts/build_campus.py`. Assumption values apply automatically to every new run.
4. **Re-run:** runs with measured values get new cache keys, so old runs made with the assumptions are not reused for them. Re-run the scenarios you need (`scripts/run_presets.py` re-creates the demo set). Then re-run the `scripts/validate_*.py` checks.

You can also edit `data/calibration.yaml` by hand. Each entry is a key, value, source and date, with an optional `file` and `notes`. The measured values sit **on top of** `assumptions.yaml`. The original assumptions stay in place, so you can always see what was assumed and what was measured.

**The warning stays.** The viewer keeps "Numbers are assumed until calibrated" and adds "· N of 148 inputs measured". Hovering over it lists the measured keys. The notice stays until the model has been checked against real outcomes (item 6 and the extra checks), not merely when some inputs have been measured.
