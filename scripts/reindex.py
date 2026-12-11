"""Rebuild output/runs/index.json KPIs/curves from the replays on disk (no re-simulation):
.venv/bin/python scripts/reindex.py

Use after changing campustwin/metrics/compare.py, or for runs made before Stage 8. Runs whose
folder is gone are dropped; the plain normal day is always listed.
"""
import json

from campustwin import plain, runner
from campustwin.config import OUTPUT, load_assumptions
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


A = load_assumptions()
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
    if not e.get("hidden"):                               # Stage 12 addendum: everyday-words summary
        e["plain"] = plain.run_plain(e["scenario"], r, e.get("args") or args_from_meta(e["scenario"], r["meta"]), A)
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

# Stage 12: refresh the plain-language part of saved ensembles / sensitivity results (same numbers, new wording)
for kind, fn in (("ensembles", plain.ensemble_plain), ("sensitivity", plain.sensitivity_plain)):
    for sf in sorted((OUTPUT / kind).glob("*/summary.json")):
        s = json.loads(sf.read_text())
        s["plain"] = fn(s, A)
        sf.write_text(json.dumps(s, indent=1))
        print(f"plain {kind}/{sf.parent.name}")
