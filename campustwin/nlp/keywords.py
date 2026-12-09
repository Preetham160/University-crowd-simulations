"""Stage 10: keyword parser — no network. Turns simple phrases into the same RAW dict as the AI parser
(schema.SCHEMA), so both go through the same validation. Handles: gate / building / venue / canteen names,
times ("11:30", "2 pm", "lunch", "noon"), "N people", "rain", "exam", "stagger X by N minutes",
"add an exit to X", "close a stairwell in X", "close/block <gate>", "close the road", "N extra buses",
"N counters", "N seats", and "find the best ... / reduce ... without building anything"."""
import re

from campustwin.nlp.schema import Vocab, aliases, empty_raw

WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10, "an": 1, "a": 1, "another": 1}
SCENARIO_WORDS = [   # first match wins
    ("evacuation", r"evacuat|fire|alarm|drill|emergency"),
    ("event", r"\bfest\b|\bevent|concert|stadium|central lawn|north lawn|attend"),
    ("traffic", r"\bbus|shuttle|parking|traffic|\bcars?\b|\broad\b|vehicle|footbridge"),
    ("facilities", r"canteen|lunch|\bfood|library|\bexam|counter|seats?\b"),
    ("class_change", r"class|period|stagger|corridor|later\b|delay"),
    ("normal_day", r"normal day|whole day|\bgate"),
]
STOP = {"the", "a", "an", "this", "that", "each", "every", "one", "any", "which", "close", "closed", "block", "blocked",
        "shut", "open", "new", "extra", "other", "that's", "same", "and", "or", "to", "in", "on", "at", "of", "by"}


def keyword_parse(text: str, v: Vocab) -> dict:
    t = " " + text.lower().replace("’", "'") + " "
    raw, assumed = empty_raw(), []

    # which situation, and is it a "find the best" request?
    raw["scenario"] = next((sc for sc, rx in SCENARIO_WORDS if re.search(rx, t)), None)
    if re.search(r"(find|what'?s|what is|show me) the best|best way|optimi[sz]|\b(reduce|cut|lower|minimi[sz]e|shorten)\b", t):
        raw["intent"] = "optimise"
        cons = ("no_construction" if re.search(r"without (any )?(building|construction)|no (building|construction)", t)
                else "free_only" if re.search(r"\bfree\b|without spending|no cost|timetable only|only (the )?timetable", t)
                else "all")
        raw["optimise"] = {"metric": metric_for(raw["scenario"], t), "constraint": cons}

    # names
    gates = v.mentions(t, v.gates)
    blds = [b for b in v.mentions(t, v.buildings)]
    blocks = [b for b in blds if b in v.blocks]
    venues = v.mentions(t, v.venues)
    canteens = v.mentions(t, v.canteens)
    unknown = unknown_names(t, v)
    if unknown and raw["scenario"] == "evacuation" and not blds:
        raw["trigger_building"] = unknown[0].title()        # validate() asks "which one did you mean?" with choices
    elif unknown:
        raw["unclear"] = (f"I don't know “{unknown[0].title()}”. Known buildings: " + ", ".join(
            sorted({b.split(' (')[0] for b in v.buildings})) + "; gates: " + ", ".join(g.split(" (")[0] for g in v.gates) + ".")
    # clauses; a clause is also cut at a fire word, so "close X during a fire in Y" keeps X and Y apart
    FIRE = r"evacuat\w*|fire|alarm|drill|emergency"
    clauses = [" " + c + " " for c in re.split(r"\band\b|,|;|\.|\bwith\b|\bwhile\b|\bthen\b|\bduring\b|(?=\b(?:" + FIRE + r")\b)", t)
               if c.strip()]
    if raw["scenario"] == "evacuation" and blds:       # the building named in the clause with the fire / alarm word
        fire = [b for c in clauses if re.search(FIRE, c) for b in v.mentions(c, v.buildings)]
        raw["trigger_building"] = (fire or blds)[0]
    if venues:
        raw["venue"] = venues[0]

    # time
    m = re.search(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm)?\b", t) or re.search(r"\b(\d{1,2})\s*(am|pm)\b", t)
    if m:
        h, mi = int(m[1]), int(m[2]) if m.re.groups == 3 and m[2] else 0
        ap = m[m.re.groups]
        h += 12 if ap == "pm" and h < 12 else 0
        h = 0 if ap == "am" and h == 12 else h
        raw["time"] = f"{h:02d}:{mi:02d}"
    elif "noon" in t:
        raw["time"] = "12:00"
    elif "lunch" in t:
        raw["time"] = v.lunch
        assumed.append(f"“lunch” → {v.lunch}")
    m = re.search(r"\bperiod\s*(\d)\b|\b(\d)(?:st|nd|rd|th) period\b", t)
    if m:
        raw["period"] = int(m[1] or m[2])

    # number of people
    m = re.search(r"\b(\d[\d,]*)(k)?\s*(people|persons|students|agents|attendees|visitors|pax|participants)\b", t) \
        or re.search(r"\bwith (\d[\d,]*)(k)?\b(?!\s*(min|extra|more|new|bus|shuttle|counter|seat|exit|gate))", t)
    if m:
        raw["agents"] = int(m[1].replace(",", "")) * (1000 if m[2] else 1)

    # stagger / later starts
    if re.search(r"stagger|later|delay|shift|postpone|offset|start\w* .* after", t):
        m = re.search(r"\b(\d+)\s*(min|mins|minutes)\b", t)
        mins = int(m[1]) if m else 5
        if not m:
            assumed.append("5 minutes later (no number given)")
        if blocks:                                          # per clause: "SV by 10 and Science by 5"
            for c in clauses:
                cm = re.search(r"\b(\d+)\s*(min|mins|minutes)\b", c)
                for b in v.mentions(c, v.blocks):
                    raw["offsets"].append({"building": b, "minutes": int(cm[1]) if cm else mins})
        elif raw["scenario"] in ("class_change", "facilities", "normal_day"):
            raw["unclear"] = raw["unclear"] or "Which academic blocks should start later?"

    # exits / stairwells
    for c in clauses:                                       # per clause, so "add ... X and close ... Y" stay apart
        here = v.mentions(c, v.buildings) or ([raw["trigger_building"]] if raw["trigger_building"] else [])
        m = re.search(r"\b(add|extra|new|more|another|open)\b(\s+(\w+))?\s+(?:new\s+|extra\s+|more\s+)?exits?\b", c)
        if m:
            n = WORDS.get(m[3], int(m[3]) if m[3] and m[3].isdigit() else 1)
            raw["exits"] += [{"building": b, "change": n} for b in here]
            if not here:
                raw["unclear"] = raw["unclear"] or "Which building should get the new exit?"
        elif re.search(r"\b(close|closed|block|blocked|shut|lock|locked)\b.*\b(stair\w*|exit)\b", c):
            raw["exits"] += [{"building": b, "change": -1} for b in here]
            if not here:
                raw["unclear"] = raw["unclear"] or "In which building should the exit or staircase be closed?"

    # gates, road
    if gates and re.search(r"\b(close|closed|closing|block|blocked|shut|lock|locked|jammed)\b", t):
        raw["closed_gates"] = gates
    if re.search(r"(close|closed|block|blocked|shut)\w*\s+(the\s+)?(campus\s+)?road|no (campus )?parking|parking (is )?closed", t):
        raw["close_campus_road"] = True

    # canteen size
    for what in ("counters", "seats"):
        m = re.search(r"\b(\d+)\s+(more\s+|extra\s+)?(food\s+|serving\s+)?" + what[:-1] + r"s?\b", t)
        if m:
            targets = canteens or [v.canteens[0]]
            if not canteens:
                assumed.append(f"{what} for {v.canteens[0]} (no canteen named)")
            base = v.a["facilities"]["canteen"][what]
            for c in targets:
                val = base[c] + int(m[1]) if m[2] else int(m[1])
                row = next((r for r in raw["canteens"] if r["canteen"] == c), None)
                if not row:
                    row = {"canteen": c, "counters": None, "seats": None}
                    raw["canteens"].append(row)
                row[what] = val

    # buses, weather, exams
    m = re.search(r"\b(\d+)\s+(extra\s+|more\s+|additional\s+)?(shuttle|bus)", t)
    if m:
        raw["extra_shuttles"] = int(m[1])
    elif re.search(r"(extra|more|additional) (shuttle|bus)", t):
        raw["extra_shuttles"] = 5
        assumed.append("5 extra buses (no number given)")
    raw["rain"] = bool(re.search(r"\b(rain|raining|rainy|monsoon|wet)\b", t))
    raw["exam_season"] = bool(re.search(r"\bexams?\b", t))
    raw["assumptions"] = assumed
    return raw


def metric_for(sc: str | None, t: str) -> str | None:
    """Which optimizer goal the words point to (None = the scenario's first goal, shown as assumed)."""
    rules = {"evacuation": [("door_wait", r"door|wait|queue")],
             "event": [("clear_time", r"clear|leave|empty|egress|exit time")],
             "class_change": [("queue_time", r"queue|wait|door"), ("corridor_density", r"corridor")],
             "facilities": [("library_queue_time", r"library"), ("canteen_queue_time", r"canteen|food|lunch|queue")],
             "traffic": [("gate_queue", r"line|longest|length"), ("gate_wait", r"wait|delay|queue|jam")]}
    m = next((m for m, rx in rules.get(sc, []) if re.search(rx, t)), None)
    return f"{sc}:{m}" if m else None


def unknown_names(t: str, v: Vocab) -> list[str]:
    """'<word> block' / '<word> gate' phrases that are not a known building or gate (ask, don't guess)."""
    known = {al for n in v.buildings + v.gates for al in aliases(n)}
    out = []
    for m in re.finditer(r"\b([a-z][\w-]*)\s+(block|gate|hall)\b", t):
        if m[1] in STOP:
            continue
        phrase = f"{m[1]} {m[2]}"
        if not any(al == phrase or al.endswith(" " + phrase) for al in known):
            out.append(phrase)
    return out
