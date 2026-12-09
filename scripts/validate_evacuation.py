"""Validation 4: time to empty the alarm building — our simulation vs a simple hand calculation (hydraulic model).

    .venv/bin/python scripts/validate_evacuation.py [run ids ...]   # default: the Main Block fire drills on disk

Hand calculation for the alarm building (same inputs as the simulation):
    time = pre-movement (mean of the assumed range) + walk to the stair + stairs from the average floor
           + queue time = people / (number of doors x door width x specific flow)
Specific flow: the assumed 1.3 people/(m s) (SFPE-style guideline value), the ~1.9 measured in bottleneck experiments
(Seyfried et al. 2009) and the effective value our doors really achieve (scripts/validate_flow.py).
Also counts exit "units" the way India's National Building Code measures exit width (500 mm per unit, a remaining
250 mm counts as half a unit). This is a sanity check, not a compliance check.
"""
import json
import sys

import numpy as np

from campustwin.config import ROOT, RUNS, load_assumptions
from campustwin.validation import save

EV = load_assumptions()["evacuation"]
CAMPUS = {b["id"]: b for b in json.loads((ROOT / "data/campus.json").read_text())["buildings"]}


def nbc_units(width_m: float) -> float:
    whole, rest = divmod(round(width_m * 1000), 500)
    return whole + (0.5 if rest >= 250 else 0)


def check(run_id: str) -> dict:
    r = json.loads((RUNS / run_id / "replay.json").read_text())
    b = next(x for x in r["buildings"] if x.get("trigger"))
    levels = CAMPUS[b["id"]].get("levels", 1)
    n, doors, w = b["occupants"], sum(d["building"] == b["name"] for d in r["doors"]), EV["exit_width_m"]
    pre = float(np.mean(EV["premovement_s"]["trigger"]))
    walk = EV["internal_walk_m"] / load_assumptions()["walking_speed"]["mean"]
    stairs = EV["stair_time_per_storey_s"] * (levels - 1) / 2          # average floor of an evenly filled building
    s = np.array(b["series"], dtype=float)
    eff = (s[:-60] - s[60:]).max() / 60 / (doors * w)                  # busiest minute, per metre of door
    hand = {name: round(pre + walk + stairs + n / (doors * w * f))
            for name, f in (("guideline_1.3", EV["specific_flow_p_per_m_s"]), ("measured_1.9", 1.9),
                            (f"effective_{eff:.2f}", eff))}
    out = {"run": run_id, "building": b["name"], "people": n, "levels": levels, "doors": doors, "door_width_m": w,
           "nbc_units_per_door": nbc_units(w), "sim_clear_s": round(b["cleared_s"]), "hand_s": hand,
           "parts_s": {"premovement": pre, "walk": round(walk), "stairs": round(stairs)}}
    fmt = lambda x: f"{int(x // 60)}:{int(x % 60):02d}"
    print(f"{run_id}: {b['name']}, {n:,} people, {levels} floors, {doors} doors x {w} m "
          f"({nbc_units(w)} NBC exit units each)")
    print(f"   simulation: building empty after {fmt(out['sim_clear_s'])}")
    for k, v in hand.items():
        print(f"   hand calculation with {k.replace('_', ' ')} people/(m s): {fmt(v)}")
    return out


ids = sys.argv[1:] or [r for r in ("evac-main-block-1130-1500", "evac-main-block-1130-5000") if (RUNS / r).exists()]
save("evacuation", {"runs": [check(r) for r in ids]})
