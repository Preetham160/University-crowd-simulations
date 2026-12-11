"""What-if layer (Stage 8): one place that turns UI controls into changed assumptions / campus, names the
run and registers it (with headline KPIs for the before/after comparison) in output/runs/index.json.

A what-if is a plain dict, e.g.
    {"rain": true, "offsets": {"Main Block": 5}, "counters": {"TFC": 3}, "seats": {"TFC": 80},
     "closed_gates": ["Back Gate"], "exit_delta": {"Main Block": -1}, "extra_shuttles": 4,
     "no_campus_parking": true}
Run scripts accept it as --whatif '<json>' and call apply() on the loaded assumptions. Every changed
number is still an ASSUMPTION; the what-if only changes which assumption is used.
"""
import contextlib
import copy
import fcntl
import hashlib
import json

from campustwin.config import ROOT, RUNS

# what-if keys that change the normal-day plan (so scenarios built on it must re-plan in-process)
PLAN_KEYS = {"rain", "offsets", "closed_gates", "extra_shuttles"}
# Stage 12 (uncertainty tools only; empty = today's behaviour, same run ids and cache keys):
#   "assume": {"walking_speed.mean": 1.2, ...}  set any assumption by its dotted path (sensitivity analysis)
#   "day": {"seed": 3, "agents": 6500}          re-plan the normal day with this seed / number of people
# assumptions read by the day planner: changing one through "assume" re-plans the normal day too
PLAN_PATHS = ("walking_speed.", "arrival.", "departure.", "timetable.", "population.", "exam_season.")
# each run script's default --seed (a run with this seed keeps the plain baseline id)
DEFAULT_SEEDS = {"normal_day": 7, "evacuation": 3, "class_change": 4, "event": 5, "facilities": 6, "traffic": 8}


def replans(wi: dict) -> bool:
    """Does this what-if change the normal-day plan (so the scenario must re-plan it in-process)?"""
    return bool(wi.keys() & PLAN_KEYS) or "day" in wi or any(k.startswith(PLAN_PATHS) for k in wi.get("assume", {}))


def day_plan(wi: dict, agents: int | None = None, seed: int = 7) -> tuple[int | None, int]:
    """(people, seed) for re-planning the normal day: the what-if "day" entry, else the given defaults."""
    d = wi.get("day") or {}
    return d.get("agents", agents), d.get("seed", seed)


@contextlib.contextmanager
def locked(name: str = "index"):
    """Exclusive lock for read-modify-write of output/runs/*.json: parallel runs (separate processes) would
    otherwise overwrite each other's entries."""
    RUNS.mkdir(parents=True, exist_ok=True)
    with open(RUNS / f".{name}.lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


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
    from campustwin.calibration import _walk
    for path, v in wi.get("assume", {}).items():         # Stage 12: one assumption set by its dotted path
        parent, leaf = _walk(a, path, create=False)
        parent[leaf] = v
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
    a["evacuation"]["exit_width_by_building"] = {**a["evacuation"].get("exit_width_by_building", {}),
                                                 **wi.get("exit_width", {})}
    for frm, to, frac in wi.get("gate_shift", []):       # send a share of one gate's crowd to another gate
        for share in (a["event"]["arrival_share"], a["arrival"]["gate_share"]):
            if frm in share and to in share:
                moved = share[frm] * float(frac)
                share[frm] -= moved
                share[to] += moved
    if wi.get("library_gates"):
        a["facilities"]["library"]["entry_gates"] = int(wi["library_gates"])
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
    wi = (a or {}).get("whatif") or {}
    closed = set(wi.get("closed_gates", []))
    if closed:
        campus["points"] = [p for p in campus["points"] if not (p["kind"] == "gate" and p["name"] in closed)]
    for p in campus["points"]:                         # wider gate openings (event)
        if p["kind"] == "gate" and p["name"] in wi.get("gate_width", {}):
            p["width_m"] = float(wi["gate_width"][p["name"]])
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
    parts += [f"{k.split(' (')[0]} doors {v:g} m wide" for k, v in wi.get("exit_width", {}).items()]
    parts += [f"{k.split(' (')[0]} gate {v:g} m wide" for k, v in wi.get("gate_width", {}).items()]
    parts += [f"{int(100 * f)}% of {a.split(' (')[0]} users sent to {b.split(' (')[0]}" for a, b, f in wi.get("gate_shift", [])]
    if wi.get("library_gates"):
        parts.append(f"library {wi['library_gates']} entry gates")
    if wi.get("extra_shuttles"):
        parts.append(f"+{wi['extra_shuttles']} extra buses")
    if wi.get("no_campus_parking"):
        parts.append("campus road closed to cars")
    if wi.get("vph") is not None:
        parts.append(f"{wi['vph']} passing vehicles/hour")
    if wi.get("gate_check") is not None:
        parts.append(f"{wi['gate_check']:g} s security check per car")
    if wi.get("footbridge"):
        parts.append("footbridge over the road")
    parts += [f"{k} = {v}" for k, v in wi.get("assume", {}).items()]
    if wi.get("day"):
        parts.append("day plan " + ", ".join(f"{k} {v}" for k, v in wi["day"].items()))
    return " · ".join(parts)


def run_id(base: str, wi: dict, mode: str = "full", seed: int | None = None, default_seed: int | None = None) -> str:
    """Baseline id unchanged without a what-if; otherwise base-wi-<hash of the what-if>.
    Fast Preview runs end in -preview, runs with a non-default seed in -s<seed>."""
    rid = base
    if wi:
        rid += "-wi-" + hashlib.sha1(json.dumps(wi, sort_keys=True).encode()).hexdigest()[:6]
    if seed is not None and seed != default_seed:
        rid += f"-s{seed}"
    return rid + ("-preview" if mode == "preview" else "")


def add_run_args(ap):
    """Arguments every run script shares (Stage 8): what-if, Fast Preview mode, metrics-only output."""
    ap.add_argument("--whatif", default=None, help="what-if JSON (campustwin/whatif.py)")
    ap.add_argument("--mode", choices=["full", "preview"], default="full",
                    help="preview = Fast Preview (coarser time step/recording, approximate); full = default")
    ap.add_argument("--no-frames", action="store_true", help="metrics only: no traj.bin, hidden from the picker")


def apply_mode(a: dict, mode: str) -> dict:
    """Fast Preview: coarser JuPedSim time step and recording, same population (see assumptions `preview`)."""
    if mode != "preview":
        return a
    a = copy.deepcopy(a)
    p = a["preview"]
    a["evacuation"]["dt_s"] = p["jupedsim_dt_s"]
    a["evacuation"]["record_every_s"] = a["class_change"]["record_every_s"] = p["record_every_s"]
    a["event"]["egress_record_every_s"] = p["record_every_s"]
    a["event"]["ingress_record_every_s"] = p["ingress_record_every_s"]
    a["traffic"]["record_every_s"] = p["traffic_record_every_s"]
    a["mode"] = "preview"
    return a


def register(rid: str, scenario: str, label: str, result: dict, args: dict, wi: dict, base: str | None = None,
             mode: str = "full", seed: int | None = None, hidden: bool = False):
    """Add / replace the run in output/runs/index.json with its KPIs and main curve (for comparisons).
    hidden = metrics-only run (optimizer screening): kept for comparisons, not shown in the picker."""
    from campustwin.metrics.compare import curves, kpis
    f = RUNS / "index.json"
    label += f" · what-if: {describe(wi)}" if wi else ""
    label += f" · seed {seed}" if seed is not None and rid.find(f"-s{seed}") >= 0 else ""
    label += " · preview – approximate" if mode == "preview" else ""
    entry = {"id": rid, "scenario": scenario, "label": label, "mode": mode, "seed": seed,
             "args": args, "kpis": kpis(scenario, result), "curves": curves(scenario, result)}
    if not hidden:                                       # Stage 12 addendum: everyday-words summary + map callouts
        entry["plain"] = plain_for(scenario, result, args)
    if hidden:
        entry["hidden"] = True
    if wi:
        entry["whatif"], entry["base"] = wi, base
    with locked("index"):
        idx = json.loads(f.read_text()) if f.exists() else []
        old = next((x for x in idx if x["id"] == rid), None)
        if hidden and old and not old.get("hidden"):     # a metrics-only re-run of a visible run (same id, same
            entry.pop("hidden", None)                    # numbers) must not hide it from the picker
            entry["plain"] = old.get("plain") or plain_for(scenario, result, args)
        idx = [x for x in idx if x["id"] != rid] + [entry]
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(idx, indent=1))
        tmp.replace(f)                                   # atomic: readers never see a half-written file
    # cache: the same request (from the viewer, the CLI or the optimizer) is answered from disk next time
    from campustwin import runner
    seed_key = seed if seed is not None and f"-s{seed}" in rid else None
    runner.remember(runner.request(scenario, args, wi, mode, seed_key, frames=not hidden), rid)
    return entry


def plain_for(scenario: str, result: dict, args: dict) -> dict | None:
    """Plain-language summary of a run (campustwin/plain.py); never lets a wording problem break a run."""
    from campustwin import plain
    from campustwin.config import load_assumptions
    try:
        return plain.run_plain(scenario, result, args, load_assumptions())
    except Exception as e:                               # noqa: BLE001 - wording is optional, the run is not
        print(f"note: plain-language summary skipped ({e})")
        return None


# ---------------------------------------------------------------- the what-if panel (served by scripts/serve.py)
# scenario -> (script, base settings the panel can change -> CLI flag, what-if controls, rough run time)
SCENARIOS = {
    "normal_day": ("run_normal_day.py", {"agents": "--agents"}, ["rain", "offsets", "closed_gates"], "~10 s"),
    "evacuation": ("run_evacuation.py", {"trigger": "--trigger", "time": "--time", "agents": "--agents"},
                   ["rain", "exit_delta", "exit_width", "assume", "day"], "~25 s"),
    "event": ("run_event.py", {"venue": "--venue", "attendance": "--attendance", "start": "--start"},
              ["rain", "closed_gates", "gate_width", "gate_shift", "assume"], "~3 min"),
    "class_change": ("run_class_change.py", {"period": "--period", "agents": "--agents"},
                     ["rain", "offsets", "exit_delta", "exit_width", "assume", "day"], "~30 s"),
    "facilities": ("run_facilities.py", {"agents": "--agents", "source": "--source"},
                   ["rain", "offsets", "counters", "seats", "closed_gates", "library_gates", "assume", "day"], "~2 s"),
    "traffic": ("run_traffic.py", {"agents": "--agents"},
                ["extra_shuttles", "no_campus_parking", "gate_check", "vph", "footbridge"], "~1.5 min"),
}


# scenarios where Fast Preview saves time (JuPedSim). Traffic (SUMO), canteen/library (queue model) and the
# normal day are already fast or gain nothing (measured: traffic preview 79 s vs full 84 s) -> always full.
PREVIEW = {"evacuation", "event", "class_change"}


def spec(a: dict) -> dict:
    """Everything the what-if panel needs: per-scenario controls and the options to choose from."""
    import yaml
    campus = json.loads((ROOT / "data/campus.json").read_text())
    venues = yaml.safe_load((ROOT / "data/campus_overrides.yaml").read_text())["event_venues"]
    return {
        "scenarios": {k: {"args": list(v[1]), "controls": v[2], "eta": v[3], "preview": k in PREVIEW}
                      for k, v in SCENARIOS.items()},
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
        "presets": [{**pr, **preset_runs(pr)} for pr in a.get("presets", [])],
        "optimizer": optimizer_spec(a),
    }


def preset_requests(pr: dict) -> tuple[dict, dict]:
    """(preset request, baseline request) of a preset, both Full Accuracy."""
    from campustwin import runner
    return (runner.request(pr["scenario"], pr["args"], pr.get("whatif")),
            runner.request(pr["scenario"], pr.get("baseline_args", pr["args"]), {}))


def preset_runs(pr: dict) -> dict:
    """Run ids of a preset and its baseline if they are already simulated (cache), else None."""
    from campustwin import runner
    run, base = preset_requests(pr)
    return {"run_id": runner.cached(run), "base_id": runner.cached(base)}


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


def optimizer_spec(a: dict) -> dict:
    """Metric choices per scenario + defaults for the optimizer sheet."""
    from campustwin import optimize as opt
    oc = a["optimizer"]
    return {"metrics": {sc: [[m, v[1]] for m, v in ms.items()] for sc, ms in opt.METRICS.items()},
            "budget": oc["budget"], "seeds": oc["seeds"], "defaults": oc["defaults"],
            "filters": [["all", "Any change"], ["no_construction", "No building work"],
                        ["free_only", "Free changes only"]]}
