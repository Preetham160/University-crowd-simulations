"""Stage 8 run manager: cache keys, cache hits, Fast Preview settings, queue with real (fast) runs."""
import json
import shutil

from campustwin import runner, whatif
from campustwin.config import load_assumptions


def test_request_normalises_and_keys():
    a = runner.request("class_change", {"period": 3, "agents": 400, "junk": 1}, {"rain": True, "counters": {"TFC": 2}, "offsets": {}})
    b = runner.request("class_change", {"agents": 400, "period": 3}, {"rain": True})
    assert a == b and runner.key(a) == runner.key(b)                       # irrelevant / empty keys dropped
    assert runner.key(a) != runner.key(runner.request("class_change", {"period": 3, "agents": 400}, {"rain": True}, "preview"))
    assert runner.request("traffic", {"agents": 5000}, mode="preview")["mode"] == "full"   # no preview for SUMO


def test_preview_mode_changes_only_steps_and_recording():
    a = load_assumptions()
    p = whatif.apply_mode(a, "preview")
    assert p["evacuation"]["dt_s"] == a["preview"]["jupedsim_dt_s"] > a["evacuation"]["dt_s"]
    assert p["population"] == a["population"] and whatif.apply_mode(a, "full") is a
    assert whatif.run_id("evac-x", {}, "preview").endswith("-preview")
    assert whatif.run_id("evac-x", {}, "full", 9, 3) == "evac-x-s9" and whatif.run_id("evac-x", {}, "full", 3, 3) == "evac-x"


def test_queue_runs_then_answers_from_cache():
    req = runner.request("facilities", {"agents": 300, "source": "normal_day"}, {"counters": {"TFC": 4}}, frames=False)
    q = runner.Queue(2)
    first = q.submit(req)
    q.wait([first], poll=0.2)
    try:
        assert first.state == "done" and first.run_id and runner.cached(req) == first.run_id
        again = q.submit(req)                                                  # identical request -> instant
        assert again.state == "cached" and again.run_id == first.run_id and again.proc is None
        entry = runner.index_entry(first.run_id)
        assert entry["hidden"] and entry["kpis"]
    finally:                                                                   # leave outputs as they were
        shutil.rmtree(whatif.RUNS / first.run_id, ignore_errors=True)
        f = whatif.RUNS / "index.json"
        f.write_text(json.dumps([e for e in json.loads(f.read_text()) if e["id"] != first.run_id], indent=1))


def test_cancel_stops_a_queued_job():
    q = runner.Queue(1)
    q.parallel = 0                                       # nothing starts: the job stays queued
    j = q.submit(runner.request("class_change", {"period": 3, "agents": 200}, {"rain": True}, seed=99))
    assert j.state == "queued" and q.cancel(j.id) and j.state == "cancelled"
