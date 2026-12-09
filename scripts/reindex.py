"""Rebuild output/runs/index.json KPIs/curves from the replays on disk (no re-simulation):
.venv/bin/python scripts/reindex.py

Use after changing campustwin/metrics/compare.py, or for runs made before Stage 8. Runs whose
folder is gone are dropped; the plain normal day is always listed.
"""
import json

from campustwin import runner
from campustwin.metrics.compare import curves, kpis
from campustwin.whatif import RUNS


def args_from_meta(scenario: str, m: dict) -> dict:
    """The run script's settings, recovered from the replay meta (what the what-if panel starts from)."""
    return {"evacuation": lambda: {"trigger": m["trigger"], "time": m["alarm_time"], "agents": m["agents"]},
            "event": lambda: {"venue": m["venue"], "attendance": m["attendance"], "start": m["start"]},
            "class_change": lambda: {"period": m["period"], "agents": m["population"]},
            "facilities": lambda: {"agents": m["agents"], "source": m["source"]},
            "traffic": lambda: {"agents": m["agents"]},
            "normal_day": lambda: {"agents": m["agents"]}}[scenario]()


f = RUNS / "index.json"
idx = json.loads(f.read_text()) if f.exists() else []
if not any(x["id"] == "normal_day" for x in idx):
    idx.insert(0, {"id": "normal_day", "scenario": "normal_day", "label": "Normal day"})
out = []
for e in idx:
    rp = RUNS / e["id"] / "replay.json"
    if not rp.exists():
        print(f"drop  {e['id']} (no replay)")
        continue
    r = json.loads(rp.read_text())
    e["kpis"], e["curves"] = kpis(e["scenario"], r), curves(e["scenario"], r)
    e.pop("curve", None)                                  # pre-Stage-8B single curve
    e.setdefault("args", args_from_meta(e["scenario"], r["meta"]))
    wi = r["meta"].get("whatif")
    if wi and "whatif" not in e:
        e["whatif"] = wi
    # cache key for this run (so the viewer / optimizer reuse it instead of re-simulating)
    seed = e.get("seed")
    runner.remember(runner.request(e["scenario"], e["args"], e.get("whatif"), e.get("mode", "full"),
                                   seed if seed is not None and f"-s{seed}" in e["id"] else None,
                                   frames=not e.get("hidden")), e["id"])
    out.append(e)
    print(f"ok    {e['id']:40s} {len(e['kpis'])} KPIs")
f.write_text(json.dumps(out, indent=1))
