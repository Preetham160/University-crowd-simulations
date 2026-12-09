"""What-if layer (Stage 8): one place that turns UI controls into changed assumptions / campus, names the
run and registers it (with headline KPIs for the before/after comparison) in output/runs/index.json.

A what-if is a plain dict, e.g.
    {"rain": true, "offsets": {"Main Block": 5}, "counters": {"TFC": 3}, "seats": {"TFC": 80},
     "closed_gates": ["Back Gate"], "exit_delta": {"Main Block": -1}, "extra_shuttles": 4,
     "no_campus_parking": true}
Run scripts accept it as --whatif '<json>' and call apply() on the loaded assumptions. Every changed
number is still an ASSUMPTION; the what-if only changes which assumption is used.
"""
import copy
import hashlib
import json

from campustwin.config import ROOT

RUNS = ROOT / "output/runs"
# what-if keys that change the normal-day plan (so scenarios built on it must re-plan in-process)
PLAN_KEYS = {"rain", "offsets", "closed_gates", "extra_shuttles"}


def parse(s: str | None) -> dict:
    """--whatif argument -> dict without empty entries."""
    wi = json.loads(s) if s else {}
    return {k: v for k, v in wi.items() if v not in (None, False, {}, [], 0)}


def _shift_outdoor(probs: dict, amount: float) -> dict:
    """Rain: move up to `amount` of the 'lawn' probability to the indoor choices, proportionally."""
    if "lawn" not in probs:
        return probs
    move = min(probs["lawn"], amount)
    rest = {k: v for k, v in probs.items() if k != "lawn"}
    tot = sum(rest.values()) or 1
    out = {k: v + move * v / tot for k, v in rest.items()}
    out["lawn"] = probs["lawn"] - move
    return out


def apply(a: dict, wi: dict) -> dict:
    """Return a copy of the assumptions with the what-if applied (a["whatif"] keeps the what-if)."""
    a = copy.deepcopy(a)
    a["whatif"] = wi
    if wi.get("rain"):
        r = a["rain"]
        ws = a["walking_speed"]
        for k in ("mean", "min", "max"):                 # people hurry outdoors
            ws[k] = round(ws[k] * r["speed_factor_outdoor"], 3)
        for block in (a["timetable"], a["exam_season"]["timetable"]):
            for key in ("free_period", "lunch_choice"):
                block[key] = _shift_outdoor(block[key], r["indoor_preference"])
        for block in (a["departure"], a["exam_season"]["departure"]):
            block["linger_choice"] = _shift_outdoor(block["linger_choice"], r["indoor_preference"])
    for name, v in wi.get("offsets", {}).items():
        a["timetable"]["department_offset_min"][name] = float(v)
    for name, v in wi.get("counters", {}).items():
        a["facilities"]["canteen"]["counters"][name] = int(v)
    for name, v in wi.get("seats", {}).items():
        a["facilities"]["canteen"]["seats"][name] = int(v)
    for name in wi.get("closed_gates", []):              # nobody arrives through a closed gate
        a["arrival"]["gate_share"].pop(name, None)
        a["event"]["arrival_share"].pop(name, None)
    a["evacuation"]["exit_delta"] = {**a["evacuation"].get("exit_delta", {}), **wi.get("exit_delta", {})}
    if wi.get("extra_shuttles"):
        a["arrival"]["extra_shuttles"] = a["departure"]["extra_shuttles"] = int(wi["extra_shuttles"])
    if wi.get("no_campus_parking"):
        a["traffic"]["no_campus_parking"] = True
    if wi.get("vph") is not None:
        a["traffic"]["background_vph_per_direction"] = int(wi["vph"])
    if wi.get("gate_check") is not None:
        a["traffic"]["gate_check_s"]["car"] = float(wi["gate_check"])
    if wi.get("footbridge"):
        a["traffic"]["pedestrians_on_road"] = False
    return a


def load_campus(a: dict | None = None) -> dict:
    """data/campus.json with the what-if's closed gates removed (wall stays closed there)."""
    campus = json.loads((ROOT / "data/campus.json").read_text())
    closed = set(((a or {}).get("whatif") or {}).get("closed_gates", []))
    if closed:
        campus["points"] = [p for p in campus["points"] if not (p["kind"] == "gate" and p["name"] in closed)]
    return campus


def describe(wi: dict) -> str:
    """Short human label: 'rain · Main Block +5 min · TFC 3 counters ...'."""
    parts = []
    if wi.get("rain"):
        parts.append("rain")
    parts += [f"{k.split(' (')[0]} +{v:g} min" for k, v in wi.get("offsets", {}).items() if v]
    parts += [f"{k} {v} counters" for k, v in wi.get("counters", {}).items()]
    parts += [f"{k} {v} seats" for k, v in wi.get("seats", {}).items()]
    parts += [f"{g.split(' (')[0]} closed" for g in wi.get("closed_gates", [])]
    for k, v in wi.get("exit_delta", {}).items():
        if v:
            parts.append(f"{k.split(' (')[0]} {'+' if v > 0 else ''}{v} exit{'s' if abs(v) > 1 else ''}")
    if wi.get("extra_shuttles"):
        parts.append(f"+{wi['extra_shuttles']} shuttles")
    if wi.get("no_campus_parking"):
        parts.append("campus road closed to cars")
    if wi.get("vph") is not None:
        parts.append(f"{wi['vph']} veh/h through traffic")
    if wi.get("gate_check") is not None:
        parts.append(f"{wi['gate_check']:g} s gate check")
    if wi.get("footbridge"):
        parts.append("footbridge")
    return " · ".join(parts)


def run_id(base: str, wi: dict) -> str:
    """Baseline id unchanged without a what-if; otherwise base-wi-<hash of the what-if>."""
    if not wi:
        return base
    h = hashlib.sha1(json.dumps(wi, sort_keys=True).encode()).hexdigest()[:6]
    return f"{base}-wi-{h}"


def register(rid: str, scenario: str, label: str, result: dict, args: dict, wi: dict, base: str | None = None):
    """Add / replace the run in output/runs/index.json with its KPIs and main curve (for comparisons)."""
    from campustwin.metrics.compare import curve, kpis
    f = RUNS / "index.json"
    idx = json.loads(f.read_text()) if f.exists() else []
    entry = {"id": rid, "scenario": scenario, "label": label + (f" · what-if: {describe(wi)}" if wi else ""),
             "args": args, "kpis": kpis(scenario, result), "curve": curve(scenario, result)}
    if wi:
        entry["whatif"], entry["base"] = wi, base
    idx = [x for x in idx if x["id"] != rid] + [entry]
    f.write_text(json.dumps(idx, indent=1))
    return entry


# ---------------------------------------------------------------- the what-if panel (served by scripts/serve.py)
# scenario -> (script, base settings the panel can change -> CLI flag, what-if controls, rough run time)
SCENARIOS = {
    "normal_day": ("run_normal_day.py", {"agents": "--agents"}, ["rain", "offsets", "closed_gates"], "~10 s"),
    "evacuation": ("run_evacuation.py", {"trigger": "--trigger", "time": "--time", "agents": "--agents"},
                   ["rain", "exit_delta"], "1–3 min"),
    "event": ("run_event.py", {"venue": "--venue", "attendance": "--attendance", "start": "--start"},
              ["rain", "closed_gates"], "~3 min"),
    "class_change": ("run_class_change.py", {"period": "--period", "agents": "--agents"},
                     ["rain", "offsets", "exit_delta"], "~40 s"),
    "facilities": ("run_facilities.py", {"agents": "--agents", "source": "--source"},
                   ["rain", "offsets", "counters", "seats", "closed_gates"], "~20 s"),
    "traffic": ("run_traffic.py", {"agents": "--agents"},
                ["extra_shuttles", "no_campus_parking", "gate_check", "vph", "footbridge"], "~4 min"),
}


def spec(a: dict) -> dict:
    """Everything the what-if panel needs: per-scenario controls and the options to choose from."""
    import yaml
    campus = json.loads((ROOT / "data/campus.json").read_text())
    venues = yaml.safe_load((ROOT / "data/campus_overrides.yaml").read_text())["event_venues"]
    return {
        "scenarios": {k: {"args": list(v[1]), "controls": v[2], "eta": v[3]} for k, v in SCENARIOS.items()},
        "options": {
            "buildings": [b["name"] for b in campus["buildings"] if b.get("capacity", 1)],
            "blocks": list(a["timetable"]["department_offset_min"]),
            "gates": [p["name"] for p in campus["points"] if p["kind"] == "gate" and not p.get("internal")],
            "venues": [v["name"] for v in venues],
            "periods": a["timetable"]["periods"],
            "canteen": {"seats": a["facilities"]["canteen"]["seats"], "counters": a["facilities"]["canteen"]["counters"]},
            "traffic": {"vph": a["traffic"]["background_vph_per_direction"], "gate_check": a["traffic"]["gate_check_s"]["car"]},
            "population": a["population"], "rain": a["rain"],
        },
    }


def command(scenario: str, args: dict, wi: dict) -> list[str]:
    """CLI for a what-if run (argument list; never passed through a shell)."""
    script, flags, controls, _ = SCENARIOS[scenario]
    cmd = [str(ROOT / "scripts" / script)]
    for k, flag in flags.items():
        if args.get(k) not in (None, ""):
            cmd += [flag, str(args[k])]
    wi = {k: v for k, v in wi.items() if k in controls}
    if wi:
        cmd += ["--whatif", json.dumps(wi)]
    return cmd
