# Validation against published research

> **Numbers are assumed until calibrated.** This page checks whether the *simulation engine* behaves like real
> crowds measured in published research. It says nothing about whether the *REVA inputs* (buildings, exits,
> timetables) are right: only real campus data can do that (see [calibration_checklist.md](calibration_checklist.md)).

Checked on 2026-12-09 with the runs on disk (5,000-person normal day, the 1,500- and 5,000-person Main Block fire
drills, the 3,000-person Stadium event and the period-3 class change). Rerun the checks with:

```bash
.venv/bin/python scripts/validate_speeds.py          # 1. walking speeds
.venv/bin/python scripts/validate_flow.py            # 2. flow through doors and openings (~5 s)
.venv/bin/python scripts/validate_density_speed.py   # 3. speed vs crowding
.venv/bin/python scripts/validate_evacuation.py      # 4. fire drill vs hand calculation
```

Each script prints a table and saves its numbers in `output/validation/*.json`. Every published figure below
was read in the cited source. Figures marked **unverified** could not be confirmed in a primary source, and they
are left out of the conclusions.

## Plain-language summary

| # | What we checked | Ours | Published | Verdict |
|---|---|---|---|---|
| 1 | Free walking speed | mean 1.34 m/s (sd 0.25) | 1.24–1.37 m/s | ✅ within |
| 2a | How many people the engine gets through a 0.8–1.2 m opening | 0.88–1.01 people per metre per second | 1.61–1.97 measured | ❌ about half |
| 2b | How fast people leave the fire-drill building doors | 0.51–0.70 people/(m s) achieved (was 0.41–0.44 before the door fix) | assumed 1.3 (guideline); 1.6–2.3 measured | ❌ below |
| 3 | Speed in crowds | 72–88% of Weidmann's speed up to 1 p/m², 25–55% above 1.5 p/m² | Weidmann (1993) curve | ❌ too slow when crowded |
| 4 | Time to empty the alarm building | 5:49 (552 people), 16:49 (1,890 people) | hand calculation: 3:33 and 6:44 | ❌ ~1.6–2.5× longer |
| 5 | Danger levels | warn 4, danger 5 people/m² | critical 2–4 (moving), 5 upper limit (standing) | ⚠️ lenient for moving crowds |

**In short:**
- **Walking speeds match** the research.
- **Crowded movement is too slow.** As soon as people bunch up (at doors, gates and busy paths), the simulated crowd moves more slowly than real crowds do.
- **Doors and gates are the cause.** The engine passes about half as many people through an opening as experiments measured. The building doors pass about half the flow the model assumes: people step out slowly into the crowd outside, and each person keeps the door chosen at the start.

**What this means for results:**
- Times like "everyone is safe after 20 minutes" and door waiting times are **pessimistic**: likely longer than reality for the same inputs.
- Peak crowding at doors and gates may be **overstated**, because queues build up more than they should.
- Comparisons between options (before/after, the optimizer's ranking) are less affected, since both sides share the same bias.

## 1. Free walking speed

| | Value |
|---|---|
| **Ours** | 5,000 synthetic people: mean **1.34 m/s**, sd 0.25, 5–95% range 0.91–1.75 m/s, clipped to 0.6–2.0 (`walking_speed` in assumptions). Fire drill speeds × 1.2 (mean 1.61 m/s, ASSUMPTION). |
| **Published** | Weidmann's free speed **1.34 m/s** (Weidmann 1993, as quoted by Seyfried et al. 2005 and Kretz 2009). Single walkers in the Seyfried et al. (2005) experiment: **1.24 m/s (sd 0.15)** measured by hand and **1.37 m/s (sd 0.21)** measured automatically. The test persons were told not to hurry. |
| **Within?** | ✅ Mean within 1.24–1.37 m/s. Our spread (sd 0.25) is a little wider than the 0.15–0.21 measured for single walkers. |
| **Meaning** | The speeds people choose when walking freely are realistic for a European lab population. |

- **Our sd of 0.26:** the source of the value in `assumptions.yaml` could not be found. It is **unverified**.
- **A higher sd:** a 0.37 m/s standard deviation attributed to Daamen (2004) appeared only in a secondary summary, so it is also **unverified**.
- **Indian walking speeds** may differ. Rastogi, Thaniarasu & Chandra (2011) studied Indian pedestrians, but their figures were not accessible here (**unverified**). Measuring REVA students is item 7 of the calibration checklist.

## 2. Flow through doors and bottlenecks

"Specific flow" means people per metre of opening width per second.

### 2a. The walking engine in a bottleneck test

`validate_flow.py` (a) copies the experiment's setup: 60 people in an 8 × 8 m room leave through an opening 2 m long. It uses the same model, body size (0.2 m radius) and time step as our crowd runs, with 3 random seeds per width.

| Width | Ours (3 seeds) | Seyfried et al. (2009), Table 2, N = 60 |
|---|---|---|
| 0.8 m | 0.98 | 1.61 |
| 0.9 m | 0.90 | 1.86 |
| 1.0 m | 0.88 | 1.90 |
| 1.1 m | 0.96 | 1.93 |
| 1.2 m | 1.01 | 1.97 |

- **Published range:**
  - Experiments: **1.61–2.31** people/(m s) for widths of 0.8–1.2 m (Seyfried et al. 2009, Table 2, all group sizes).
  - The same paper's Table 1: capacities used in planning guidelines (SFPE, Predtechenskii & Milinskii, Weidmann) correspond to **1.2–1.6** people/(m s). For example, the SFPE value at 1.0 m width is 1.30 people/s.
- **Within?** ❌ Ours is about **half** the measured flow, and below even the guidelines.
- **Meaning:** with its default setting, the engine is too cautious in queues. Each simulated person keeps a 1-second gap to the person in front (`time_gap`).
- **Sensitivity:** at 1.0 m width, a gap of 1.0 s gives 0.88, 0.7 s gives 1.11 and 0.5 s gives 1.41 people/(m s). The gap is therefore the main thing to calibrate against REVA video counts. It is not changed yet: changing it would alter every crowd result, and it should be set from observation.

### 2b. Building doors in the fire drill

- **The assumption:** each door passes at most 1.3 people/(m s) (`evacuation.specific_flow_p_per_m_s`, an SFPE-style guideline value), and only when the spot just outside the door is free.
- **Door fix (2026-12-09):** at first each door released people at **one** spot outside. Main Block's 3 doors (1.8 m each) then let out only 2.2–2.4 people/s in the busiest minute, i.e. 0.41–0.44 people/(m s), and wider doors showed no gain. Now each door has release spots side by side across its width (one per 0.5 m body width: 3 for a 1.8 m door), and a person steps out at any free one.
- **What the doors achieve now:** 2.75–3.78 people/s in the busiest minute, i.e. **0.51–0.70 people/(m s)**, still about half the assumed value. Per door, the busiest minute reaches 1.1–1.7 of the 2.34 people/s limit.
- **Why it is still below:**
  - people step out into a crowd that moves slowly (the engine gap, 2a);
  - everyone is assigned a door at the start and doesn't switch, so one door finished after 7 minutes while another ran until 17 minutes (5,000-person run).
- **Wider doors now help:** in the 5,000-person drill, 2.4 m doors on Main Block cut the time until 90% are safe from 14:00 to 11:12. The optimizer verifies a 10% shorter longest door wait (13:18 → 11:54 for its best option).
- **Next:** calibrate the engine gap (2a), and consider letting waiting people switch to a free door.

### 2c. Event gates

The busiest minute at the Stadium event gates was 0.87 people/(m s) at Main Gate (8 m wide), 0.34 at Back Gate and 0.36 at West Gate. None formed a queue (`max_ingress_queue` = 0). These numbers show how many people *wanted* to pass, not the gates' capacity, so they are not a capacity check.

## 3. Speed vs crowding (fundamental diagram)

- **How we measured it:** `validate_density_speed.py` takes every walking person, every second, in the event, class-change and 5,000-person fire-drill runs (1.9 million person-seconds; rerun after the door fix). For each, it records walking speed and the local density (our 3 × 3 m measure). People still waiting to start are excluded.
- **The published curve:** Weidmann (1993), as given by Kretz (2009): v = 1.34 · (1 − exp(−1.913 · (1/ρ − 1/5.4))).

| Density (people/m²) | Samples | Our mean speed (m/s) (middle 50%) | Weidmann (m/s) | Ours / Weidmann |
|---|---|---|---|---|
| 0–0.25 | 702,670 | 1.18 (0.99–1.36) | 1.34 | 0.88 |
| 0.25–0.5 | 561,614 | 0.96 (0.80–1.10) | 1.33 | 0.72 |
| 0.5–1.0 | 280,026 | 0.92 (0.80–1.03) | 1.23 | 0.75 |
| 1.0–1.5 | 133,553 | 0.68 (0.50–0.82) | 0.94 | 0.72 |
| 1.5–2.0 | 71,349 | 0.40 (0.28–0.51) | 0.73 | 0.55 |
| 2.0–2.5 | 77,832 | 0.26 (0.14–0.36) | 0.53 | 0.48 |
| 2.5–3.0 | 38,079 | 0.14 (0.00–0.22) | 0.41 | 0.34 |
| 3.0–4.0 | 32,708 | 0.07 (0.00–0.10) | 0.29 | 0.25 |

- **Within?** Roughly at low density (0.88 of Weidmann's speed). ❌ Below the curve when crowded: 25–55% of it above 1.5 people/m².
- **Meaning:** the same cautious gap as in 2a. Dense places in our runs move too slowly, and the people stuck there also raise the measured density. This is a likely reason the event venue front and the Main Gate reach "warn" levels.
- **Caveats:**
  - Low-density speeds include people turning corners and slowing near their destination.
  - Weidmann's curve combines many studies and does not separate one-way from two-way streams (Seyfried et al. 2005).
  - The fundamental diagram is known to differ between cultures and facilities (Seyfried et al. 2005). An Indian campus crowd may differ: **unverified**.

## 4. Fire drill: time to empty the alarm building

**Hand calculation** (hydraulic model), with the same inputs as the simulation:
- pre-movement: 60 s, the mean of the assumed 30–90 s;
- walk to the stair: 25 m at 1.34 m/s;
- stairs from the average floor: 3.5 floors × 16 s;
- queue: people ÷ (3 doors × 1.8 m × specific flow).

The two runs share these inputs and differ only in how many people are inside the building.

| Run | People inside | Simulation | Hand calc @ 1.3 (guideline) | @ 1.9 (measured) | @ flow the doors really achieve |
|---|---|---|---|---|---|
| 1,500 on campus | 552 | **5:49** | 3:33 | 3:08 | 5:35 (0.51) |
| 5,000 on campus | 1,890 | **16:49** | 6:44 | 5:19 | 10:34 (0.70) |

- **Within?** ❌ The simulation takes 1.6–2.5× longer than the hand calculation with the guideline flow (before the door fix: 1.8–2.5×).
- **Plausibility:** using the flow the doors actually achieve in their busiest minute, the hand calculation matches the 1,500-person run (5:35 vs 5:49). For 5,000 people it predicts 10:34 against the simulated 16:49. The difference is the uneven use of doors (2b): the last door to finish sets the time.
- **Meaning:** evacuation times are **pessimistic** for the assumed doors. Remember too that the number of doors and their widths are themselves ASSUMPTIONS (1 exit per 100 m of facade, 1.8 m wide).

**India's National Building Code 2016, Part 4 (Fire and Life Safety)** is a sanity check here, not proof of compliance:
- **Exit width:** measured in units of 500 mm, with a remaining 250 mm counting as half a unit (BIS 2016, as reproduced in a hosted copy of the code text). Our assumed 1.8 m doors are 3.5 units each, and Main Block's 3 doors make 10.5 units.
- **Occupants allowed per unit for educational buildings** (Table 4): **unverified**, because secondary summaries disagree and the official table could not be read.
- **Maximum travel distance for educational buildings:** **unverified**. Secondary summaries give 22.5 m or 30 m, depending on construction type and sprinklers. Our assumed average walk to a stair is 25 m.

  The official BIS text must be read before saying anything about compliance. The real REVA exits and floor plans are needed anyway (calibration checklist, items 5–6).
- **Pre-movement:** the 30–180 s range in `assumptions.yaml` cites BS PD 7974-6 / the SFPE Handbook, but the figure was not checked against those documents: **unverified**.

## 5. Crowd-safety density thresholds

| | People per m² |
|---|---|
| **Ours** (`density_thresholds`) | **warn 4.0**, **danger 5.0**. The viewer also colours ≥ 2 as "Dense". |
| **Still (gkstill.com), standing crowds** | UK event guidance typically assesses safety limits at **2 per m²**; **5 per m²** is the upper limit for standing or viewing areas. |
| **Still (gkstill.com), moving crowds** | critical density at **2–4 per m²**; flow stops rising beyond 2–3 per m². |
| **Stockton-on-Tees Council event guide** | a crowd is unstable above **4 per m²**; **2 per m²** is recommended for open-air capacity calculations. |
| **Weidmann (1993)** | maximum density 5.4 per m² (walking stops). |

- **Within?** ⚠️ Danger at 5 matches the standing-crowd upper limit. Warn at 4 is the **top** of the moving-crowd critical range, so for walking crowds (gates, paths, egress) our "warn" comes late.
- **Meaning:** treat the viewer's "Dense (≥ 2)" colour as the planning signal for moving crowds, and "warn" as already serious. A lower warn level for moving crowds (2–3 people/m²) is worth considering; that decision is the user's.
- **Fruin's walkway levels of service:** the old config comment cited them, but the exact thresholds could not be confirmed in a primary source here, so they are **unverified** and no longer cited.

## What this does NOT prove

- **Not REVA:** nothing here is checked against REVA itself. The buildings' uses, capacities, exits, door widths, timetables, travel habits and event attendances are all assumptions. A model can match every published curve and still be wrong about REVA.
- **Not a fire-safety assessment:** this is no compliance check against the National Building Code, and no substitute for a fire-safety assessment by a qualified engineer. The NBC numbers we could not read are marked unverified.
- **Labs are not campuses:** the experiments are mostly European students and staff in a lab, walking calmly. A real emergency, an Indian campus crowd, a fest crowd at night, or a crowd in rain may behave differently.
- **Indoors is not simulated:** only the outdoor movement is a crowd simulation. Stairs and corridors are queue models plus an *estimate* of corridor crowding, and they were not validated here.
- **Traffic is not validated:** buses, cars, the gate check and parking (SUMO) were not compared with any measurements in this check.
- **Matching is not truth:** even where we are "within" a range, a match only shows plausibility. Real counts and video from REVA are needed to calibrate (see [calibration_checklist.md](calibration_checklist.md)).

## Sources

- **Kretz, T. (2009).** "Pedestrian Traffic: on the Quickest Path." *J. Stat. Mech.* P03012. doi:[10.1088/1742-5468/2009/03/P03012](https://doi.org/10.1088/1742-5468/2009/03/P03012) · [arXiv:0901.0170](https://arxiv.org/abs/0901.0170). Used for Weidmann's parameters: free speed 1.34 m/s, γ = 1.913, maximum density 5.4 per m².
- **Seyfried, A., Steffen, B., Klingsch, W., Boltes, M. (2005).** "The Fundamental Diagram of Pedestrian Movement Revisited." *J. Stat. Mech.* P10002. doi:[10.1088/1742-5468/2005/10/P10002](https://doi.org/10.1088/1742-5468/2005/10/P10002) · [arXiv:physics/0506170](https://arxiv.org/abs/physics/0506170). Used for single-walker free speeds (Table 1), Weidmann's 1.34 m/s and 5.4 per m², and the caveats about cultures and stream direction.
- **Seyfried, A., Passon, O., Steffen, B., Boltes, M., Rupprecht, T., Klingsch, W. (2009).** "New Insights into Pedestrian Flow Through Bottlenecks." *Transportation Science* 43(3), 395–406. doi:[10.1287/trsc.1090.0263](https://doi.org/10.1287/trsc.1090.0263) · [arXiv:physics/0702004](https://arxiv.org/abs/physics/0702004). Used for the measured specific flows (Table 2) and the guideline capacities (SFPE, Predtechenskii & Milinskii, Weidmann; Table 1).
- **Weidmann, U. (1993).** *Transporttechnik der Fussgänger.* Schriftenreihe des IVT Nr. 90, ETH Zürich. Not read directly: its values are taken as quoted in the two papers above.
- **Still, G. K.** "Static crowd density (general)" [gkstill.com/Support/crowd-density/CrowdDensity-1.html](https://gkstill.com/Support/crowd-density/CrowdDensity-1.html) and "Crowd density – moving crowds" [gkstill.com/Support/crowd-flow/MovingDensity.html](https://gkstill.com/Support/crowd-flow/MovingDensity.html). Undated web pages, accessed 2026-12-09.
- **Stockton-on-Tees Borough Council.** Event planning guide, "Crowd dynamics." [stockton.gov.uk/2i-crowd-dynamics](https://stockton.gov.uk/2i-crowd-dynamics). Accessed 2026-12-09.
- **Bureau of Indian Standards (2016).** *National Building Code of India 2016*, Vol. 1, Part 4 "Fire and Life Safety." Only the 500 mm exit-unit rule was confirmed, from a hosted copy of the code text ([scribd.com/document/357189052](https://www.scribd.com/document/357189052/NBC-PART-4-2016)). Other figures are unverified.
- **Rastogi, R., Thaniarasu, I., Chandra, S. (2011).** "Design Implications of Walking Speed for Pedestrian Facilities." *J. Transportation Engineering* 137(10), 687–696. doi:[10.1061/(ASCE)TE.1943-5436.0000251](https://doi.org/10.1061/(ASCE)TE.1943-5436.0000251). Indian walking speeds; the figures were not accessed, so this is listed for calibration only.
