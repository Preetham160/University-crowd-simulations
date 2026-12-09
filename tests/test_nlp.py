"""Stage 10 natural-language control, with a mocked Anthropic API (no network, no key needed)."""
import json
from types import SimpleNamespace

import pytest

from campustwin import nlp
from campustwin.config import load_assumptions
from campustwin.nlp import ai
from campustwin.nlp.schema import empty_raw

A = load_assumptions()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Own cache/usage files, no real .env, no real key."""
    monkeypatch.setattr(ai, "STORE", tmp_path)
    monkeypatch.setattr(ai, "ENV_FILE", tmp_path / "missing.env")
    monkeypatch.delenv(ai.KEY_VAR, raising=False)


def fake_api(monkeypatch, answer, calls):
    """Replace the Anthropic client: messages.create returns `answer` (dict -> JSON text)."""
    def create(**kw):
        calls.append(kw)
        text = json.dumps(answer) if isinstance(answer, dict) else answer
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])
    monkeypatch.setenv(ai.KEY_VAR, "test-key")
    monkeypatch.setattr(ai, "_client", lambda a: SimpleNamespace(messages=SimpleNamespace(create=create)))


def test_valid_ai_parse(monkeypatch):
    calls = []
    raw = {**empty_raw(), "scenario": "evacuation", "trigger_building": "Main Block", "time": "11:30", "agents": 3000}
    fake_api(monkeypatch, raw, calls)
    p = nlp.parse("evacuate Main Block at 11:30 with 3000 people", A)
    assert p["parser"] == "ai" and p["route"] == "run"
    assert p["args"] == {"trigger": "Main Block", "time": "11:30", "agents": 3000}
    assert calls[0]["output_config"]["format"]["type"] == "json_schema"        # structured output, schema-bound
    assert calls[0]["max_tokens"] <= A["nlp"]["max_tokens"]
    nlp.parse("evacuate Main Block at 11:30 with 3000 people", A)              # same text -> cache, no new call
    assert len(calls) == 1


def test_invalid_building_is_asked_not_guessed(monkeypatch):
    raw = {**empty_raw(), "scenario": "evacuation", "trigger_building": "Hogwarts Block"}
    fake_api(monkeypatch, raw, [])
    p = nlp.parse("evacuate Hogwarts Block", A)
    assert p["route"] == "ask" and "Hogwarts Block" in p["questions"][0]["text"] and p["questions"][0]["options"]
    monkeypatch.delenv(ai.KEY_VAR)
    k = nlp.parse("evacuate Foo Block at 2 pm", A)                             # keyword parser too
    assert k["parser"] == "keyword" and k["route"] == "ask" and "Foo Block" in k["questions"][0]["text"] and k["questions"][0]["options"]


def test_missing_key_falls_back_to_keyword_parser():
    p = nlp.parse("stagger SV Block by 10 minutes and make it rain", A)
    assert p["parser"] == "keyword" and p["parser_note"] == "No AI key — using keyword parser"
    assert p["scenario"] == "class_change" and p["whatif"] == {"rain": True, "offsets": {"Swami Vivekananda Block": 10}}


def test_ambiguous_input_asks_for_clarification():
    p = nlp.parse("make it better", A)
    assert p["route"] == "ask" and p["questions"] and not p["summary"]


def test_schema_invalid_ai_answer_is_rejected(monkeypatch):
    bad = {**empty_raw(), "scenario": "evacuation", "agents": "lots", "run_shell": "rm -rf /"}
    fake_api(monkeypatch, bad, [])
    p = nlp.parse("evacuate Main Block at 11:30 with 3000 people", A)
    assert p["parser"] == "keyword" and "rejected" in p["parser_note"]       # model output never used
    assert p["args"]["agents"] == 3000


def test_out_of_range_and_daily_cap(monkeypatch):
    p = nlp.parse("evacuate Main Block with 90000 people", A)
    assert p["route"] == "ask" and "between" in p["questions"][0]["text"]
    calls = []
    fake_api(monkeypatch, {**empty_raw(), "scenario": "traffic", "extra_shuttles": 5}, calls)
    monkeypatch.setitem(A["nlp"], "daily_call_cap", 2)
    for i in range(4):
        nlp.parse(f"{i + 1} extra buses", A)
    assert len(calls) == 2                                                    # cap respected, then keyword parser


def test_optimise_route():
    p = nlp.parse("find the best way to cut canteen queues without building anything", A)
    assert p["route"] == "optimise" and p["optimise"]["metric"] == "canteen_queue_time"
    assert p["optimise"]["filter"] == "no_construction" and p["whatif"] == {}


def test_explanation_never_invents_numbers(monkeypatch):
    run = {"id": "r", "kpis": [{"k": "t_total", "label": "Time until everyone is safe", "v": 553, "unit": "s", "better": "lower"}]}
    base = {"id": "b", "kpis": [{"k": "t_total", "label": "Time until everyone is safe", "v": 586, "unit": "s", "better": "lower"}]}
    assert nlp.explain(run, base, A)["by"] == "template"                      # no key
    fake_api(monkeypatch, "Everyone is safe 45% faster, at 2:00.", [])
    e = nlp.explain(run, base, A)
    assert e["by"] == "template" and "9:46" in e["text"] and "9:13" in e["text"]
