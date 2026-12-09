"""Stage 10: optional AI backend (Anthropic API) for parsing requests and explaining results.

Key: env var CAMPUSTWIN_ANTHROPIC_KEY (or the same line in the repo's .env file; never ANTHROPIC_API_KEY).
Model: env var CAMPUSTWIN_MODEL, else assumptions `nlp.default_model`. The key is never printed or logged:
errors are reported by type only. Cost controls: small max_tokens, low effort, a cache by input text and a
daily call cap (assumptions `nlp`). Every AI answer is DATA: checked against schema.SCHEMA, never executed.
"""
import datetime
import hashlib
import json
import os

from campustwin.config import ROOT, OUTPUT
from campustwin.nlp.schema import SCHEMA, check_raw, short

ENV_FILE = ROOT / ".env"
STORE = OUTPUT / "nlp"           # cache.json (answers by input text), usage.json (calls per day)
KEY_VAR, MODEL_VAR = "CAMPUSTWIN_ANTHROPIC_KEY", "CAMPUSTWIN_MODEL"


class AIUnavailable(Exception):
    """No key, daily cap reached, API error or an answer that fails the schema -> use the keyword parser."""


def _env(name: str) -> str | None:
    """Environment first, then a KEY=value line in .env (only CAMPUSTWIN_* names are read)."""
    if os.environ.get(name):
        return os.environ[name]
    if name.startswith("CAMPUSTWIN_") and ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            k, _, val = line.partition("=")
            if k.strip() == name and val.strip():
                return val.strip().strip('"').strip("'")
    return None


def model(a: dict) -> str:
    return _env(MODEL_VAR) or a["nlp"]["default_model"]


def available() -> bool:
    return bool(_env(KEY_VAR))


def _client(a: dict):
    """The Anthropic client (tests replace this function with a fake)."""
    import anthropic
    return anthropic.Anthropic(api_key=_env(KEY_VAR), max_retries=1, timeout=a["nlp"]["timeout_s"])


def _load(name: str) -> dict:
    f = STORE / name
    return json.loads(f.read_text()) if f.exists() else {}


def _save(name: str, d: dict):
    STORE.mkdir(parents=True, exist_ok=True)
    (STORE / name).write_text(json.dumps(d, indent=1))


def _count_call(a: dict):
    """Daily cap: raise before the call if today's quota is used up."""
    today = datetime.date.today().isoformat()
    u = _load("usage.json")
    n = u.get(today, 0)
    if n >= a["nlp"]["daily_call_cap"]:
        raise AIUnavailable(f"daily AI limit reached ({n} calls)")
    _save("usage.json", {today: n + 1})


def _call(a: dict, system: str, user: str, max_tokens: int, schema: dict | None = None) -> str:
    if not available():
        raise AIUnavailable("no AI key")
    _count_call(a)
    oc = {"effort": "low"}
    if schema:
        oc["format"] = {"type": "json_schema", "schema": schema}
    try:
        r = _client(a).messages.create(model=model(a), max_tokens=max_tokens, system=system,
                                       messages=[{"role": "user", "content": user}], output_config=oc)
    except Exception as e:                       # report the error type only (never the key / request)
        raise AIUnavailable(f"AI call failed ({type(e).__name__})") from None
    if r.stop_reason in ("refusal", "max_tokens"):
        raise AIUnavailable(f"AI answer unusable ({r.stop_reason})")
    return next((b.text for b in r.content if b.type == "text"), "")


def _cache_key(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ parse
def parse_system(v) -> str:
    """Instructions + the allowed campus names (so the model maps 'SV' etc. to real names)."""
    from campustwin import optimize
    names = lambda xs: ", ".join(short(x) for x in xs)
    goals = "; ".join(f"{sc}:{m} = {d[1]}" for sc, ms in optimize.METRICS.items() for m, d in ms.items())
    return f"""You convert a request about a crowd simulation of a university campus into JSON (the given schema). Output only data.
Scenarios: normal_day (whole day), evacuation (fire alarm in one building at a time), event (crowd at a venue),
class_change (people moving between classes in one period), facilities (canteen lunch queues + library over a day),
traffic (buses, cars, parking, gates in the morning/evening).
Campus names (use exactly these; if the user names something that is not here, copy their words so the app can ask):
buildings: {names(v.buildings)}. academic blocks (for start-time offsets): {names(v.blocks)}. gates: {names(v.gates)}.
venues: {names(v.venues)}. canteens: {names(v.canteens)}.
Class periods start at: {", ".join(p[0] for p in v.periods)}; lunch {v.a["timetable"]["lunch"][0]}-{v.a["timetable"]["lunch"][1]}.
Times are 24 h "HH:MM". exits: change +1 = add an exit, -1 = close an exit or staircase. offsets: minutes a block's classes start later.
canteens: absolute counters/seats (current counters: {v.a["facilities"]["canteen"]["counters"]}); null = unchanged.
"find the best / reduce / cut ... " -> intent optimise with a metric from: {goals}; constraint no_construction for
"without building/construction", free_only for "free / timetable only", else all.
List anything you had to assume (e.g. "lunch -> 13:05") in assumptions. If the scenario or a name is unclear, set
unclear to a short question for the user. Never invent values the user did not imply."""


def ai_parse(text: str, v) -> tuple[dict, bool]:
    """RAW dict from the model (schema-checked), and whether it came from the cache."""
    a = v.a
    k = _cache_key(text.strip().lower(), model(a))
    cache = _load("cache.json")
    if k in cache:
        return cache[k], True
    out = _call(a, parse_system(v), text, a["nlp"]["max_tokens"], SCHEMA)
    try:
        raw = json.loads(out)
    except ValueError:
        raise AIUnavailable("AI answer was not valid JSON") from None
    errs = check_raw(raw)
    if errs:                                       # reject anything outside the schema
        raise AIUnavailable(f"AI answer rejected ({len(errs)} schema errors)")
    cache[k] = raw
    _save("cache.json", cache)
    return raw, False


# ------------------------------------------------------------------ explain
EXPLAIN_SYSTEM = """You explain a crowd-simulation result to a non-expert in 2-3 short, plain sentences.
Use ONLY the numbers in the facts, written exactly as given; do not compute or add any other number.
Say what got better and what got worse. Do not give advice beyond the facts. Plain text, no lists."""


def ai_explain(a: dict, facts: list[str], cache_id: str) -> str:
    k = _cache_key("explain", cache_id, model(a))
    cache = _load("cache.json")
    if k in cache:
        return cache[k]
    text = _call(a, EXPLAIN_SYSTEM, "Facts:\n" + "\n".join(facts), a["nlp"]["explain_max_tokens"]).strip()
    cache[k] = text
    _save("cache.json", cache)
    return text
