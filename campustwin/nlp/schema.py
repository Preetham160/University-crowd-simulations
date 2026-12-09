"""Stage 10: the request schema (single source of truth) + validation into a ParsedRequest.

Both parsers (AI and keyword) produce the same RAW dict shaped by SCHEMA. SCHEMA is also the AI's
structured-output format, and check_raw() enforces it on whatever comes back. validate() then checks every
value against the campus (names from data/campus.json, campus_overrides.yaml) and the ranges in
config/assumptions.yaml `nlp`, and turns it into a run request for the Stage 8 run server or the Stage 9
optimizer. Unknown names become questions to the user — never guesses. The result is only DATA.
"""
import re

from campustwin import optimize, whatif

SCENARIOS = {"normal_day": "Normal day", "evacuation": "Fire drill (evacuation)", "event": "Event",
             "class_change": "Class change", "facilities": "Canteen & library", "traffic": "Buses & parking"}
FILTER_WORDS = {"all": "any change", "no_construction": "no building work", "free_only": "free changes only"}

_s = {"type": "string"}
_i = {"type": "integer"}
_null = {"type": "null"}
nullable = lambda t: {"anyOf": [t, _null]}
obj = lambda props: {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
METRIC_IDS = [f"{sc}:{m}" for sc, ms in optimize.METRICS.items() for m in ms]

SCHEMA = obj({
    "scenario": nullable({"enum": list(SCENARIOS)}),
    "intent": {"enum": ["run", "optimise"]},
    "trigger_building": nullable(_s),          # building where the fire alarm goes off
    "venue": nullable(_s),
    "time": nullable(_s),                      # "HH:MM", 24 h
    "period": nullable(_i),
    "agents": nullable(_i),                    # people on campus / attending
    "closed_gates": {"type": "array", "items": _s},
    "close_campus_road": {"type": "boolean"},
    "exits": {"type": "array", "items": obj({"building": _s, "change": _i})},     # +1 new exit, -1 closed stairwell
    "offsets": {"type": "array", "items": obj({"building": _s, "minutes": _i})},
    "canteens": {"type": "array", "items": obj({"canteen": _s, "counters": nullable(_i), "seats": nullable(_i)})},
    "rain": {"type": "boolean"},
    "exam_season": {"type": "boolean"},
    "extra_shuttles": nullable(_i),
    "optimise": nullable(obj({"metric": nullable({"enum": METRIC_IDS}),
                              "constraint": {"enum": ["all", "no_construction", "free_only"]}})),
    "assumptions": {"type": "array", "items": _s},   # what the parser had to assume (shown to the user)
    "unclear": nullable(_s),                         # a question back to the user if the request is ambiguous
})


def check_raw(x, s=SCHEMA, path="$") -> list[str]:
    """Minimal JSON-schema check (the subset SCHEMA uses). Returns error strings; empty = valid."""
    if "anyOf" in s:
        return [] if any(not check_raw(x, o, path) for o in s["anyOf"]) else [f"{path}: wrong type"]
    if "enum" in s:
        return [] if x in s["enum"] else [f"{path}: not allowed"]
    t = s["type"]
    ok = {"null": x is None, "string": isinstance(x, str), "boolean": isinstance(x, bool),
          "integer": isinstance(x, int) and not isinstance(x, bool), "array": isinstance(x, list),
          "object": isinstance(x, dict)}[t]
    if not ok:
        return [f"{path}: expected {t}"]
    if t == "array":
        return [e for i, v in enumerate(x) for e in check_raw(v, s["items"], f"{path}[{i}]")]
    if t == "object":
        errs = [f"{path}: unexpected keys {sorted(set(x) - set(s['properties']))}"] if set(x) - set(s["properties"]) else []
        errs += [f"{path}.{k}: missing" for k in s["required"] if k not in x]
        return errs + [e for k, v in x.items() if k in s["properties"] for e in check_raw(v, s["properties"][k], f"{path}.{k}")]
    return []


def empty_raw() -> dict:
    return {"scenario": None, "intent": "run", "trigger_building": None, "venue": None, "time": None, "period": None,
            "agents": None, "closed_gates": [], "close_campus_road": False, "exits": [], "offsets": [], "canteens": [],
            "rain": False, "exam_season": False, "extra_shuttles": None, "optimise": None, "assumptions": [],
            "unclear": None}


# ------------------------------------------------------------------ campus vocabulary + name matching
def short(name: str) -> str:
    return re.sub(r" \((assumed|unnamed in OSM)\)", "", name)


def aliases(name: str) -> set[str]:
    """Ways people write a name: 'Swami Vivekananda Block' -> {'swami vivekananda block', 'sv block', ...}."""
    s = short(name).lower()
    out, w = {s}, s.split()
    if len(w) > 2 and w[-1] in ("block", "gate", "canteen"):
        out.add("".join(x[0] for x in w[:-1]) + " " + w[-1])          # sv block
    if "library" in s:
        out.add("library")
    return out


class Vocab:
    """Allowed names, from the campus model and assumptions (what the what-if panel offers)."""
    def __init__(self, a: dict):
        o = whatif.spec(a)["options"]
        self.a = a
        self.buildings, self.blocks, self.gates, self.venues = o["buildings"], o["blocks"], o["gates"], o["venues"]
        self.canteens = list(a["facilities"]["canteen"]["seats"])
        self.periods = a["timetable"]["periods"]
        self.lunch = a["timetable"]["lunch"][0]

    def resolve(self, text: str | None, names: list[str]) -> str | None:
        """Exact or alias match, else a unique partial match; None = unknown (ask the user)."""
        if not text:
            return None
        t = re.sub(r"\s+", " ", text.lower().strip().removeprefix("the "))
        exact = [n for n in names if t == n.lower() or t in aliases(n)]
        if exact:
            return exact[0]
        part = [n for n in names if any(t in al or al in t for al in aliases(n))]
        return part[0] if len(part) == 1 else None

    def mentions(self, text: str, names: list[str]) -> list[str]:
        """Names mentioned in free text, in order of appearance (longest alias wins, no overlaps)."""
        t, hits, taken = text.lower(), [], set()
        for al, n in sorted(((al, n) for n in names for al in aliases(n)), key=lambda x: -len(x[0])):
            for m in re.finditer(r"\b" + re.escape(al) + r"\b", t):
                span = set(range(*m.span()))
                if not span & taken:
                    taken |= span
                    hits.append((m.start(), n))
        seen = []
        for _, n in sorted(hits):
            if n not in seen:
                seen.append(n)
        return seen


# ------------------------------------------------------------------ validation -> ParsedRequest
def hhmm(t: str | None) -> int | None:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", t or "")
    return int(m[1]) * 60 + int(m[2]) if m and int(m[1]) < 24 and int(m[2]) < 60 else None


def validate(raw: dict, v: Vocab, parser: str, note: str | None = None) -> dict:
    """RAW (schema-valid) -> ParsedRequest: {parser, parser_note, route: run|optimise|ask, scenario, args, whatif,
    optimise, summary[], assumed[], questions[], notes[]}. Anything wrong becomes a question, nothing is guessed."""
    R = v.a["nlp"]["ranges"]
    q, assumed, notes = [], list(raw["assumptions"]), []
    if raw["unclear"]:
        q.append({"text": raw["unclear"], "options": []})
    sc = raw["scenario"]
    if not sc:
        q.append({"text": "Which situation do you mean?", "options": list(SCENARIOS.values())})
    controls = set(whatif.SCENARIOS[sc][2]) if sc else set()
    args = dict(v.a["optimizer"]["defaults"].get(sc, {})) if sc else {}
    wi = {}

    def name(text, names, what):
        r = v.resolve(text, names)
        if r is None:
            q.append({"text": f"I don't know the {what} “{text}”. Which one did you mean?", "options": [short(n) for n in names]})
        return r

    def in_range(val, key, what):
        lo, hi = R[key]
        if not lo <= val <= hi:
            q.append({"text": f"{what} must be between {lo:,} and {hi:,} (you asked for {val:,}).", "options": []})
            return False
        return True

    def unsupported(what):
        notes.append(f"“{what}” can't be changed in {SCENARIOS.get(sc, 'this situation').lower()}, so it was left out.")

    # settings of the run itself
    t = hhmm(raw["time"]) if raw["time"] else None
    if raw["time"] and t is None:
        q.append({"text": f"I couldn't read the time “{raw['time']}”. Please write it like 11:30.", "options": []})
    elif t is not None and not in_range(t, "time_min", "The time (in minutes after midnight)"):
        t = None
    if sc == "evacuation":
        if raw["trigger_building"]:
            args["trigger"] = name(raw["trigger_building"], v.buildings, "building")
        else:
            assumed.append(f"fire alarm in {short(args['trigger'])} (no building given)")
        if t is not None:
            args["time"] = f"{t // 60:02d}:{t % 60:02d}"
    if sc == "event":
        if raw["venue"]:
            args["venue"] = name(raw["venue"], v.venues, "venue")
        if t is not None:
            args["start"] = f"{t // 60:02d}:{t % 60:02d}"
    if sc == "class_change":
        p = raw["period"]
        if p is None and t is not None:                      # nearest class start to the given time
            p = 1 + min(range(len(v.periods)), key=lambda i: abs(hhmm(v.periods[i][0]) - t))
            assumed.append(f"{raw['time']} → class period {p} (starts {v.periods[p - 1][0]})")
        if p is not None:
            if 1 <= p <= len(v.periods):
                args["period"] = p
            else:
                q.append({"text": f"There are {len(v.periods)} class periods; period {p} doesn't exist.", "options": []})
    elif raw["period"] is not None:
        unsupported("class period")
    if sc in ("normal_day", "traffic") and t is not None:
        notes.append(f"{SCENARIOS[sc]} covers the whole day, so the time {raw['time']} only matters when you watch the replay.")
    if raw["agents"] is not None:
        key = "attendance" if sc == "event" else "agents"
        if in_range(raw["agents"], key, "The number of people"):
            args[key] = raw["agents"]
    if raw["exam_season"]:
        if sc == "facilities":
            args["source"] = "normal_day_exam"
        else:
            unsupported("exam season")

    # the what-if changes
    if raw["rain"]:
        wi["rain"] = True if "rain" in controls else unsupported("rain")
    gates = [g for g in (name(x, v.gates, "gate") for x in raw["closed_gates"]) if g]
    if gates:
        if "closed_gates" in controls:
            wi["closed_gates"] = gates
            if sc == "facilities":
                notes.append("A closed gate stays closed all day. In this model nobody leaves campus at lunch, so expect "
                             "little change at lunch — the ready-made “Gate blocked” event example shows a real effect.")
        else:
            unsupported("closing a gate")
    if raw["close_campus_road"]:
        wi["no_campus_parking"] = True if "no_campus_parking" in controls else unsupported("closing the road")
    ex = {}
    for e in raw["exits"]:
        b = name(e["building"], v.buildings, "building")
        if b and e["change"] and in_range(e["change"], "exit_change", "An exit change"):
            ex[b] = e["change"]
    if ex:
        wi["exit_delta"] = ex if "exit_delta" in controls else unsupported("building exits")
    off = {}
    for o in raw["offsets"]:
        b = name(o["building"], v.blocks, "academic block")
        if b and in_range(o["minutes"], "offset_min", "A class start delay (minutes)"):
            off[b] = o["minutes"]
    if off:
        wi["offsets"] = off if "offsets" in controls else unsupported("class start times")
    cnt, seats = {}, {}
    for c in raw["canteens"]:
        n = name(c["canteen"], v.canteens, "canteen")
        if n and c["counters"] is not None and in_range(c["counters"], "counters", "Food counters"):
            cnt[n] = c["counters"]
        if n and c["seats"] is not None and in_range(c["seats"], "seats", "Seats"):
            seats[n] = c["seats"]
    if cnt or seats:
        if "counters" in controls:
            wi.update({k: d for k, d in (("counters", cnt), ("seats", seats)) if d})
        else:
            unsupported("canteen size")
    if raw["extra_shuttles"]:
        if in_range(raw["extra_shuttles"], "extra_shuttles", "Extra buses"):
            wi["extra_shuttles"] = raw["extra_shuttles"] if "extra_shuttles" in controls else unsupported("extra buses")
    wi = {k: x for k, x in wi.items() if x is not None}

    # optimise request
    opt = None
    if raw["intent"] == "optimise" or raw["optimise"]:
        o = raw["optimise"] or {"metric": None, "constraint": "all"}
        metric = o["metric"].split(":")[1] if o["metric"] and o["metric"].startswith(f"{sc}:") else None
        if sc and sc not in optimize.METRICS:
            q.append({"text": "The optimizer works on fire drills, events, class changes, canteen & library and buses. "
                              "Which of these should it improve?", "options": [SCENARIOS[s] for s in optimize.METRICS]})
        elif sc:
            if metric is None:
                metric = next(iter(optimize.METRICS[sc]))
                assumed.append(f"goal: lower {optimize.METRICS[sc][metric][1]}")
            opt = {"metric": metric, "filter": o["constraint"], "label": optimize.METRICS[sc][metric][1]}
            if wi:
                notes.append("The optimizer starts from today's setup, so the other changes you mentioned were left out.")
                wi = {}

    route = "ask" if q else ("optimise" if opt else "run")
    res = {"parser": parser, "parser_note": note, "route": route, "scenario": sc, "args": args, "whatif": wi,
           "optimise": opt, "assumed": assumed, "questions": q, "notes": notes}
    res["summary"] = summary(res)
    return res


def summary(p: dict) -> list[str]:
    """Readable lines for the confirm card."""
    if not p["scenario"]:
        return []
    a, out = p["args"], [SCENARIOS[p["scenario"]]]
    bits = []
    if a.get("trigger"):
        bits.append(f"fire alarm in {short(a['trigger'])}" + (f" at {a['time']}" if a.get("time") else ""))
    if a.get("venue"):
        bits.append(f"at {a['venue']}" + (f", starts {a['start']}" if a.get("start") else ""))
    if a.get("period"):
        bits.append(f"class period {a['period']}")
    if a.get("agents") or a.get("attendance"):
        bits.append(f"{a.get('agents') or a.get('attendance'):,} people")
    if a.get("source"):
        bits.append("exam season" if a["source"] == "normal_day_exam" else "normal day")
    if bits:
        out.append(" · ".join(bits))
    if p["whatif"]:
        out.append("Change: " + whatif.describe(p["whatif"]))
    if p["optimise"]:
        out.append(f"Find the best change to lower the {p['optimise']['label']} ({FILTER_WORDS[p['optimise']['filter']]})")
    return out
