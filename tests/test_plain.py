"""Stage 12 addendum: plain-language summaries use only numbers from the runs, format times / chances in everyday
units, and pick the right risk level at the thresholds. Plus the readability checker."""
import json
import re
import sys

import pytest

from campustwin import plain
from campustwin.config import ROOT, load_assumptions

A = load_assumptions()


# ------------------------------------------------------------------ formatting
@pytest.mark.parametrize("s, text", [(0, "0 s"), (45, "45 s"), (44.6, "45 s"), (60, "1 min"), (585, "9 min 45 s"),
                                     (600, "10 min"), (3600, "1 h"), (3900, "1 h 5 min")])
def test_fmt_time(s, text):
    assert plain.fmt_time(s) == text


@pytest.mark.parametrize("k, n, text", [(0, 20, "none of the 20 runs"), (20, 20, "all 20 runs"),
                                        (2, 20, "about 1 run in 10 (2 of 20)"), (1, 3, "about 1 run in 3 (1 of 3)"),
                                        (7, 20, "roughly 35% of runs (7 of 20)"), (0, 0, "no runs")])
def test_fmt_chance(k, n, text):
    assert plain.fmt_chance(k, n) == text


def test_other_formats():
    assert plain.fmt_density(3.14) == "3.1 people per m²"
    assert plain.fmt_clock(72506) == "20:08"
    assert plain.fmt_count(1499.6) == "1,500"
    assert (plain.fmt_factor(0.7), plain.fmt_factor(1.3), plain.fmt_factor(0.5), plain.fmt_factor(2)) == \
        ("30% less", "30% more", "half", "double")


# ------------------------------------------------------------------ risk levels at the thresholds
def test_crowd_verdict_at_thresholds():
    watch = plain._num(A, A["plain_language"]["risk_crowd"]["watch_from"])
    high = plain._num(A, A["plain_language"]["risk_crowd"]["high_from"])
    assert (watch, high) == (2.0, A["density_thresholds"]["warn"])
    lv = lambda d, danger=False: plain.verdict_crowd(d, A, danger)["level"]
    assert lv(watch - 0.01) == "low" and lv(watch) == "watch"
    assert lv(high - 0.01) == "watch" and lv(high) == "high"
    assert lv(0.5, danger=True) == "high"                       # any run over the danger level
    v = plain.verdict_crowd(2.5, A)
    assert v["word"] == "Watch" and v["icon"] == "!" and v["source"]   # word + icon, never colour alone


def test_wait_verdict_and_levels():
    r = A["plain_language"]["risk_wait"]["canteen"]
    lv = lambda s: plain.verdict_wait("canteen", s, A)["level"]
    assert (lv(r["watch"] - 1), lv(r["watch"]), lv(r["high"] - 1), lv(r["high"])) == ("low", "watch", "watch", "high")
    names = [plain.level_of(d, A)["name"] for d in (0, 1.99, 2.0, 4.0, 5.0, 9)]
    assert names == ["Room to move", "Room to move", "Crowded", "Very crowded", "Dangerous", "Dangerous"]
    assert all(lv["source"] for lv in plain.density_levels(A))


# ------------------------------------------------------------------ only numbers from the data
def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,:]\d+)*", text))


def _allowed(*data) -> set[str]:
    """Every number token the formatters can make from any number in the data (and the config it uses)."""
    vals, out = [], set()

    def walk(d):
        if isinstance(d, dict):
            for v in d.values():
                walk(v)
        elif isinstance(d, list):
            for v in d:
                walk(v)
        elif isinstance(d, bool):
            return
        elif isinstance(d, (int, float)):
            vals.append(d)
        elif isinstance(d, str):
            out.update(_numbers(d))
    for d in data:
        walk(d)
    for v in vals:
        for f in (plain.fmt_time, plain.fmt_density, plain.fmt_count, plain.fmt_clock, plain.fmt_factor,
                  lambda x: f"{x:g}", lambda x: f"{round(x)}%"):
            out.update(_numbers(f(v)))
    ints = [int(v) for v in vals if float(v).is_integer()]
    for k in ints:
        for n in ints:
            if 0 <= k <= n:
                out.update(_numbers(plain.fmt_chance(k, n)))
    return out


def _text(d) -> str:
    return " ".join(t for _, t in __import__("check_readability").plain_texts(d, "x"))


sys.path.insert(0, str(ROOT / "scripts"))


def _ensemble():
    m = lambda k, lab, u, med, p5, p95: {"key": k, "label": lab, "unit": u, "n": 20, "mean": med, "median": med,
                                          "p5": p5, "p95": p95, "sd": 1.0, "ci_lo": med - 1, "ci_hi": med + 1}
    return {"name": "evacuation", "n": 20, "args": {"trigger": "Main Block", "time": "11:30", "agents": 1500},
            "metrics": [m("t_total", "Time until everyone is safe", "s", 517, 495, 539),
                        m("t90", "Time until 90% are safe", "s", 424, 415, 438),
                        m("door_wait", "Longest wait at a door", "s", 114, 97, 137),
                        m("peak", "Most crowded spot outside", "p/m2", 2.6, 1.9, 4.3)],
            "risk": {"metric": "peak", "danger": {"threshold": 5.0, "over": 3, "n": 20}, "warn": {"threshold": 4.0, "over": 4, "n": 20}}}


def test_ensemble_summary_uses_only_numbers_from_the_runs():
    s = _ensemble()
    p = plain.ensemble_plain(s, A)
    text = _text(p)
    assert "8 min 37 s" in text and "best case 8 min 15 s" in text and "worst case 8 min 59 s" in text
    assert "about 1 run in 7 (3 of 20)" in text                 # danger chance, in words
    assert p["verdict"]["word"] == "High risk"                  # worst case 4.3 >= warn, and runs over danger
    extra = _numbers(text) - _allowed(s, A["density_thresholds"], A["plain_language"])
    assert not extra, f"numbers not from the data: {extra}"
    s["metrics"][0]["median"] = 600                             # the text follows the data
    assert "10 min" in _text(plain.ensemble_plain(s, A))


def test_run_summary_and_callouts_use_only_numbers_from_the_run():
    result = {"metrics": {"t_total_s": 530.4, "t90_s": 448.2, "t_all_out_of_buildings_s": 400, "peak_density": 3.31,
                          "not_arrived": 0, "worst_door": {"building": "Main Block", "max_wait_s": 142.9, "max_queue": 97,
                                                          "xy": [1, 2]}},
              "hotspots": [{"xy": [5, 6], "peak": 3.31, "t": 412.0, "near": "Main Gate (assumed)"}]}
    args = {"trigger": "Main Block", "time": "11:30", "agents": 1500}
    p = plain.run_plain("evacuation", result, args, A)
    text = _text(p)
    assert "8 min 50 s" in text and "2 min 23 s" in text and "Main Gate: crowded at 6 min 52 s after the alarm" in text
    assert p["verdict"]["level"] == "watch" and len(p["callouts"]) == 2
    assert all(len(c["detail"]) == 2 for c in p["callouts"])
    extra = _numbers(text) - _allowed(result, args, A["density_thresholds"], A["plain_language"])
    assert not extra, f"numbers not from the data: {extra}"


def test_suggestions_only_when_the_runs_show_they_help():
    row = lambda k, eff, clear=True: {"input": k, "label": k, "clear": clear, "effect": eff, "rank": 1}
    s = {"args": {"trigger": "Main Block"}, "inputs": {k: A["uncertainty"]["inputs"][k] for k in ("exits", "premovement", "door_width")},
         "metrics": [{"key": "t_total", "label": "Time until everyone is safe", "unit": "s",
                      "inputs": [row("premovement", 158.0), row("exits", 56.0), row("door_width", -25.0, clear=False)]}]}
    p = plain.sensitivity_plain(s, A)
    texts = [x["text"] for x in p["actions"]]
    assert texts == ["Practise fire drills so people start moving sooner after the alarm"]   # more exits made it WORSE here
    assert p["actions"][0]["cost"] == "Free" and "2 min 38 s" in p["actions"][0]["why"]
    assert p["matters"][0].startswith("How long people take to start moving matters most")


# ------------------------------------------------------------------ readability checker
def test_readability_checker_flags_jargon(monkeypatch):
    import check_readability as c
    monkeypatch.setattr(c, "sources", lambda: iter([("fake", "The median wait for agents is 3 p/m²."),
                                                    ("fake2", "Fast Preview is quick.")]))
    found = c.check()
    assert any("'median'" in f for f in found) and any("'agents'" in f for f in found) and any("'p/m²'" in f for f in found)
    assert not any("Fast Preview" in f for f in found)            # explained in web/glossary.json
    assert "fast preview" in {k.lower() for k in json.loads((ROOT / "web/glossary.json").read_text())}
