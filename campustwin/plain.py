"""Stage 12 addendum: results in everyday words, for students, parents and college staff.

Template sentences filled ONLY with numbers taken from the runs (or from config/assumptions.yaml thresholds);
nothing is estimated or invented here. Three producers, all returning plain dicts the viewer shows as they are:
  run_plain(scenario, result, args, a)   one run          -> stored in output/runs/index.json entries ("plain")
  ensemble_plain(summary, a)              many seeds       -> output/ensembles/<id>/summary.json ("plain")
  sensitivity_plain(summary, a)           which input      -> output/sensitivity/<id>/summary.json ("plain")
Risk verdict = Low risk / Watch / High risk (word + icon, never colour alone), from assumptions `plain_language`.
"""
import json
from functools import lru_cache

from campustwin.config import ROOT

VERDICT = {"low": ("Low risk", "✓"), "watch": ("Watch", "!"), "high": ("High risk", "▲")}
LIMITS = ("Based on {n} simulated run{s} using assumed inputs. These are estimates, not predictions, until "
          "calibrated with real campus data.")


# ------------------------------------------------------------------ formatting (everyday units)
def fmt_time(s) -> str:
    """Seconds -> '9 min 45 s', '45 s', '1 h 5 min'."""
    s = int(round(float(s)))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        m, r = divmod(s, 60)
        return f"{m} min {r} s" if r else f"{m} min"
    h, m = divmod(s // 60, 60)
    return f"{h} h {m} min" if m else f"{h} h"


def fmt_clock(sec_of_day) -> str:
    s = int(round(float(sec_of_day)))
    return f"{s // 3600 % 24:02d}:{s % 3600 // 60:02d}"


def fmt_density(d) -> str:
    return f"{float(d):.1f} people per m²"


def fmt_count(v) -> str:
    return f"{int(round(float(v))):,}"


def fmt_chance(k: int, n: int) -> str:
    """Count of runs -> 'none of the 20 runs', 'about 1 run in 10', 'roughly 35% of runs', 'all 20 runs'."""
    if n == 0:
        return "no runs"
    if k == 0:
        return f"none of the {n} runs"
    if k == n:
        return f"all {n} runs"
    p = k / n
    if p <= 1 / 3:
        return f"about 1 run in {round(1 / p)} ({k} of {n})"
    return f"roughly {round(100 * p)}% of runs ({k} of {n})"


def fmt_factor(v: float) -> str:
    """Multiplier -> 'half', 'double', '30% less', '30% more', 'as assumed'."""
    if v == 1:
        return "as assumed"
    if v == 0.5:
        return "half"
    if v == 2:
        return "double"
    return f"{round(100 * (1 - v))}% less" if v < 1 else f"{round(100 * (v - 1))}% more"


def fmt(v, unit: str) -> str:
    """Value -> everyday text by unit ('s' time, 'p/m2' density, '' count, '%')."""
    if v is None:
        return "unknown"
    return {"s": fmt_time, "p/m2": fmt_density, "%": lambda x: f"{round(float(x))}%"}.get(unit, fmt_count)(v)


def short(name: str) -> str:
    return name.split(" (")[0]


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ------------------------------------------------------------------ levels and verdicts
def density_levels(a: dict) -> list[dict]:
    """assumptions plain_language.density_levels with `from` resolved to numbers (lowest first)."""
    th = a["density_thresholds"]
    out = [{**lv, "from": float(th[lv["from"]] if isinstance(lv["from"], str) else lv["from"])}
           for lv in a["plain_language"]["density_levels"]]
    return sorted(out, key=lambda lv: lv["from"])


def level_of(d: float, a: dict) -> dict:
    return [lv for lv in density_levels(a) if d >= lv["from"]][-1]


def _num(a: dict, v):
    return float(a["density_thresholds"][v]) if isinstance(v, str) else float(v)


def verdict_crowd(worst: float, a: dict, any_danger: bool = False) -> dict:
    """Low risk below 'Crowded', Watch up to 'Very crowded', High risk from there (or if any run hit danger)."""
    r = a["plain_language"]["risk_crowd"]
    watch, high = _num(a, r["watch_from"]), _num(a, r["high_from"])
    lvl = "high" if worst >= high or any_danger else "watch" if worst >= watch else "low"
    word, icon = VERDICT[lvl]
    why = (f"The busiest spot reaches {fmt_density(worst)} at worst. Watch starts at {fmt_density(watch)}, "
           f"High risk at {fmt_density(high)}." + (" At least one run went over the danger level." if any_danger else ""))
    src = f"{level_of(watch, a)['source']} {level_of(high, a)['source']}"
    return {"level": lvl, "word": word, "icon": icon, "why": why, "source": src}


def verdict_wait(kind: str, worst: float, a: dict) -> dict:
    r = a["plain_language"]["risk_wait"][kind]
    lvl = "high" if worst >= r["high"] else "watch" if worst >= r["watch"] else "low"
    word, icon = VERDICT[lvl]
    what = {"canteen": "the average wait in the canteen line", "library": "the average wait to get into the library",
            "traffic": "the average wait for cars at the gate"}[kind]
    why = f"At worst, {what} is {fmt_time(worst)}. Watch starts at {fmt_time(r['watch'])}, High risk at {fmt_time(r['high'])}."
    return {"level": lvl, "word": word, "icon": icon, "why": why, "source": r["source"]}


def worse(*vs: dict) -> dict:
    order = ["low", "watch", "high"]
    return max((v for v in vs if v), key=lambda v: order.index(v["level"]))


# ------------------------------------------------------------------ scenario sentences
def _sentences(name: str, args: dict, R, V, a: dict, extra: dict) -> tuple[list[str], list[str], dict | None]:
    """(summary sentences, 'what does this mean' sentences, verdict). R(key) -> value text (with range for
    ensembles), V(key) -> worst-case number (None if missing)."""
    S, M, verdict = [], [], None
    who = fmt_count(args["agents"]) if "agents" in args else None
    if name == "evacuation":
        S.append(f"If {who} people are on campus when the fire alarm goes off in {short(args['trigger'])} at {args['time']}, "
                 f"everyone reaches a safe meeting point after {R('t_total')}.")
        S.append(f"Nine in ten people are safe after {R('t90')}.")
        S.append(f"The longest wait at a building door is {R('door_wait')}"
                 + (f", at {short(extra['worst_door'])}." if extra.get("worst_door") else "."))
    elif name == "event":
        S.append(f"{fmt_count(args['attendance'])} people come to an event at {short(args['venue'])} that starts at {args['start']}.")
        S.append(f"The busiest gate or path reaches {R('worst_density')}.")
        S.append(f"After the event ends, everyone has left after {R('egress_all')}.")
    elif name == "class_change":
        S.append(f"{who} people move between buildings before class period {args['period']}.")
        S.append(f"The busiest path reaches {R('path_peak')}.")
        S.append(f"People late for class: {R('late')}.")
        S.append(f"The longest wait at a building door is {R('door_wait')}.")
    if name in ("canteen", "facilities"):
        S.append(f"At lunch, people wait {R('canteen_wait')} on average in the canteen line.")
        S.append(f"The longest canteen line has {R('canteen_queue')} people.")
        verdict = verdict_wait("canteen", V("canteen_wait"), a) if V("canteen_wait") is not None else None
    if name in ("library", "facilities"):
        S.append(f"People wait {R('lib_wait')} on average to get into the library.")
        S.append(f"The longest line at the library door has {R('lib_queue')} people.")
        if V("lib_wait") is not None:
            verdict = worse(verdict, verdict_wait("library", V("lib_wait"), a))
    if name == "traffic":
        S.append(f"In the morning, cars wait {R('gate_am')} on average at the gate.")
        S.append(f"The longest line at the gate has {R('gate_queue_max')} vehicles.")
        S.append(f"Buses arrive {R('bus_late')} late on average, and {R('late_class')} people are late for their "
                 "first class because of traffic.")
        verdict = verdict_wait("traffic", V("gate_am"), a) if V("gate_am") is not None else None
    if name == "normal_day":
        S.append(f"At the busiest moment, {R('peak_walking')} people are walking on campus at the same time.")
        S.append(f"An average walk between places takes {R('walk_time')}.")
    # crowding: level of the busiest spot (worst case) -> verdict + meaning
    dkey = {"evacuation": "peak", "event": "worst_density", "class_change": "path_peak"}.get(name)
    if dkey and V(dkey) is not None:
        lv = level_of(V(dkey), a)
        verdict = verdict_crowd(V(dkey), a, extra.get("any_danger", False))
        S.append(f"At worst, the busiest spot outside is “{lv['name'].lower()}”: {lv['meaning'][0].lower() + lv['meaning'][1:]}")
        nxt = [x for x in density_levels(a) if x["from"] > lv["from"]]
        band = f"{fmt_density(lv['from'])} or more" if lv["from"] > 0 else f"below {fmt_density(nxt[0]['from'])}"
        M.append(f"{lv['name']} ({band}): {lv['meaning']}")
    if verdict and not dkey:                          # waiting-time limits: say why the limit is where it is
        M.append(f"{verdict['word']}. {verdict['source']}")
    if not M:
        M.append("This view shows ordinary daily movement. There is no risk limit for it.")
    return S, M, verdict                          # (the verdict's own explanation is shown with its badge)


# ------------------------------------------------------------------ one run
@lru_cache(maxsize=1)
def _campus() -> dict:
    return json.loads((ROOT / "data/campus.json").read_text())


def _kpi(kpis: list, k: str):
    return next((x["v"] for x in kpis if x["k"] == k), None)


def callouts(scenario: str, result: dict, a: dict, limit: int = 3) -> list[dict]:
    """Trouble spots for the 3D map: {xy, level, title, detail: [two lines]} (only numbers from the run)."""
    out = []
    since_alarm = scenario == "evacuation"
    for h in (result.get("hotspots") or [])[:limit]:
        lv = level_of(h["peak"], a)
        when = f"{fmt_time(h['t'])} after the alarm" if since_alarm else fmt_clock(h["t"])
        out.append({"xy": h["xy"], "level": lv["name"],
                    "title": f"{short(h.get('near', 'Here'))}: {lv['name'].lower()} at {when} ({fmt_density(h['peak'])})",
                    "detail": [f"{lv['name']}: {lv['meaning']}",
                               f"This is one of the busiest spots in this run (highest at {when})."]})
    m = result.get("metrics") or {}
    wd = m.get("worst_door") if scenario == "evacuation" else None
    if wd and wd.get("max_wait_s"):
        out.append({"xy": wd["xy"], "level": "Door queue",
                    "title": f"{short(wd['building'])} door: people wait up to {fmt_time(wd['max_wait_s'])}",
                    "detail": [f"Up to {fmt_count(wd['max_queue'])} people queue at this door at the same time.",
                               "More exits or wider doors here would shorten the wait."]})
    if scenario == "facilities":
        names = {b["name"]: b["center"] for b in _campus()["buildings"]}
        food = [f for f in result.get("facilities", []) if f["kind"] == "food" and f["name"] in names]
        for f in sorted(food, key=lambda f: -f["metrics"]["peak_queue"])[:limit]:
            fm = f["metrics"]
            out.append({"xy": names[f["name"]], "level": "Queue",
                        "title": f"{short(f['name'])}: lines of up to {fmt_count(fm['peak_queue'])} people",
                        "detail": [f"People wait {fmt_time(fm['wait_mean_s'])} on average for food here.",
                                   "More serving counters or staggered lunch times would shorten the line."]})
    if scenario == "traffic":
        gate = next((p for p in _campus()["points"] if p["kind"] == "gate" and p.get("main")), None)
        am = result.get("am", {}).get("metrics", {})
        if gate and am.get("gate_wait_mean_s") is not None:
            out.append({"xy": gate["xy"], "level": "Queue",
                        "title": f"{short(gate['name'])}: cars wait {fmt_time(am['gate_wait_mean_s'])} on average in the morning",
                        "detail": [f"The line of vehicles reaches {fmt_count(am['gate_queue_max'])} at worst.",
                                   "Faster security checks or more buses would shorten it."]})
    return out


def run_plain(scenario: str, result: dict, args: dict, a: dict) -> dict:
    """Plain-language summary of ONE run (from its KPIs + replay)."""
    from campustwin.metrics.compare import kpis
    ks = kpis(scenario, result)
    units = {x["k"]: x["unit"] for x in ks}
    R = lambda k: fmt(_kpi(ks, k), units.get(k, ""))
    V = lambda k: _kpi(ks, k)
    m = result.get("metrics") or {}
    extra = {"worst_door": (m.get("worst_door") or {}).get("building") if scenario == "evacuation" else None,
             "any_danger": False}
    S, M, verdict = _sentences(scenario, args, R, V, a, extra)
    return {"summary": S, "meaning": M, "verdict": verdict, "callouts": callouts(scenario, result, a),
            "levels": levels_for(scenario, a), "limits": LIMITS.format(n=1, s="")}


def levels_for(name: str, a: dict) -> list | None:
    """Crowding levels for the legend (crowd scenarios only)."""
    return density_levels(a) if name in ("evacuation", "event", "class_change") else None


# ------------------------------------------------------------------ many runs (ensemble)
def ensemble_plain(s: dict, a: dict) -> dict:
    """Plain-language summary of an ensemble: typical value with best case / worst case (5th / 95th percentile)."""
    by = {m["key"]: m for m in s["metrics"] if m.get("n")}

    def R(k):
        m = by.get(k)
        if not m:
            return "unknown"
        u = m["unit"]
        return f"about {fmt(m['median'], u)} (best case {fmt(m['p5'], u)}, worst case {fmt(m['p95'], u)})"
    V = lambda k: by[k]["p95"] if k in by else None
    risk = s.get("risk") or {}
    extra = {"any_danger": bool(risk.get("danger", {}).get("over"))}
    S, M, verdict = _sentences(s["name"], s["args"], R, V, a, extra)
    if risk:
        d = risk["danger"]
        M.append(f"The crowd went over the danger level ({fmt_density(d['threshold'])}) in {fmt_chance(d['over'], d['n'])}."
                 + (" That is too few runs to be sure about rare events." if d.get("warning") else ""))
    ranges = [{"key": m["key"], "label": m["label"], "unit": m["unit"], "best": m["p5"], "typical": m["median"],
               "worst": m["p95"], "text": f"best case {fmt(m['p5'], m['unit'])} — typical {fmt(m['median'], m['unit'])} — "
                                         f"worst case {fmt(m['p95'], m['unit'])}"} for m in by.values()]
    return {"summary": S, "meaning": M, "verdict": verdict, "ranges": ranges, "levels": levels_for(s["name"], a),
            "limits": LIMITS.format(n=s["n"], s="s" if s["n"] != 1 else "")}


# ------------------------------------------------------------------ which input matters (sensitivity)
def _range_text(inp: dict) -> str:
    """'from one fewer to one more exit per building' / 'from 1.2 to 2.4' / 'from 30% less to 30% more than assumed'."""
    if inp["kind"] == "exit_delta":
        return "from one fewer to one more exit per building"
    if inp["kind"] in ("people", "scale"):
        return f"from {fmt_factor(inp['low'])} to {fmt_factor(inp['high'])} than assumed".replace("half than", "half of what is") \
            .replace("double than assumed", "double what is assumed")
    return f"from {inp['low']:g} to {inp['high']:g}"


def sensitivity_plain(s: dict, a: dict) -> dict:
    """'X matters most' sentence per result, and up to 3 suggestions for the headline result (clear effects only,
    and only when moving the input in the direction people can act on makes the result better)."""
    labels = {k: a["uncertainty"]["inputs"].get(k, {}).get("label", v["label"]) for k, v in s["inputs"].items()}
    matters = []
    for m in s["metrics"]:
        clear = [r for r in m["inputs"] if r["clear"]]
        if not clear:
            matters.append(f"For {m['label'].lower()}, none of the tested assumptions made a clear difference.")
            continue
        t = f"{labels[clear[0]['input']]} matters most for {m['label'].lower()}"
        if len(clear) > 1:
            t += ", then " + ", then ".join(labels[r["input"]].lower() for r in clear[1:3])
        matters.append(t + ".")
    head = s["metrics"][0]
    acts, costs = a["plain_language"]["actions"], a["optimizer"]["costs"]
    building = short(s["args"].get("trigger", "the busiest buildings"))
    actions = []
    for r in head["inputs"]:
        act = acts.get(r["input"])
        if not (r["clear"] and act and r["effect"]):
            continue
        helps = (r["effect"] < 0) if act["helps"] == "higher" else (r["effect"] > 0)   # lower result = better
        if not helps:
            continue
        c = costs[act["cost"]]
        mark = {"free": "Free", "low": "Low cost", "medium": "Costs money", "construction": "Needs construction"}[c["category"]]
        inp = s["inputs"][r["input"]]
        actions.append({"text": act["text"].format(building=building), "cost": mark, "category": c["category"],
                        "why": f"In our runs, changing {labels[r['input']].lower()} {_range_text(inp)} changed "
                               f"{head['label'].lower()} by {fmt(abs(r['effect']), head['unit'])}."})
        if len(actions) == 3:
            break
    return {"labels": labels, "matters": matters, "headline": head["label"], "actions": actions,
            "no_actions": None if actions else "None of the tested changes made a clear improvement in these runs."}
