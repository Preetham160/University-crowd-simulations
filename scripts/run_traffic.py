"""Bus + parking + gate traffic with pedestrian coupling: .venv/bin/python scripts/run_traffic.py

1. Morning (traffic.window): SUMO (TraCI) runs buses, cars, two-wheelers and through traffic; riders
   and drivers walk as SUMO pedestrians (crossings) — see campustwin/traffic/sim.py.
2. The times SUMO delivers people become their arrival times; the normal day is re-planned
   (same random draws) -> output/runs/normal_day_traffic/replay.json.
3. Evening (traffic.window_pm) on the re-planned day: riders walk to the bay, buses leave when loaded,
   vehicles leave their lots. Actual departure times replace the plan's "gone" times.
4. Writes output/runs/traffic-<n>/replay.json (both periods: tracks + metrics) and lists the run.
Needs data/sumo/campus.net.xml (scripts/build_campus.py) and output/runs/normal_day (run_normal_day.py).
"""
import argparse
import json

from campustwin.agents.population import ARRIVE, hm
from campustwin.config import ROOT, load_assumptions
from campustwin.scenarios.normal_day import run as run_normal_day, write
from campustwin.traffic.sim import run_traffic
from campustwin import whatif
from campustwin.timing import PH

a = load_assumptions()
ap = argparse.ArgumentParser()
ap.add_argument("--agents", type=int, default=a["population"]["max"])
ap.add_argument("--vph", type=int, default=None, help="what-if: through traffic per direction (veh/h)")
ap.add_argument("--gate-check", type=float, default=None, help="what-if: car check seconds at the gate")
ap.add_argument("--extra-shuttles", type=int, default=None, help="what-if: extra buses (morning fleet and per evening slot)")
ap.add_argument("--no-walkers", action="store_true", help="what-if: people cross by footbridge (not on the road)")
ap.add_argument("--seed", type=int, default=8)
whatif.add_run_args(ap)
args = ap.parse_args()
args.mode = "full"   # Fast Preview gains nothing here (see whatif.PREVIEW)
wi = whatif.parse(args.whatif)          # the flags above are shorthands for what-if keys
for key, v in (("vph", args.vph), ("gate_check", args.gate_check), ("extra_shuttles", args.extra_shuttles),
               ("footbridge", args.no_walkers or None)):
    if v is not None:
        wi[key] = v
a = whatif.apply(a, wi)
a = whatif.apply_mode(a, args.mode)

campus = whatif.load_campus(a)
# the plan: re-planned in-process when the what-if changes it (bus fleet, rain, timings)
plan = (run_normal_day(a=a) if wi.keys() & whatif.PLAN_KEYS
        else json.loads((ROOT / "output/runs/normal_day/replay.json").read_text()))
net = ROOT / "data/sumo/campus.net.xml"
print(f"Morning {a['traffic']['window'][0]}–{a['traffic']['window'][1]}, {args.agents} agents")
PH.lap("load inputs / re-plan normal day")
r = run_traffic(campus, plan, a, net, args.agents, args.seed)
PH.lap("metrics + result assembly")

# ----- couple back: re-plan the day with SUMO's arrival times -----
day = run_normal_day(plan["meta"]["agents"], plan["meta"]["seed"], a=a, arrivals=r.pop("arrivals"))
PH.lap("re-plan day with SUMO arrivals")
r.pop("departures")
print(f"Evening {a['traffic']['window_pm'][0]}–{a['traffic']['window_pm'][1]}")
pm = run_traffic(campus, day, a, net, args.agents, args.seed, period="pm")
PH.lap("metrics + result assembly")
pm.pop("arrivals")
for i, t in pm.pop("departures").items():      # actual departures (bus left / drove off)
    day["agents"]["gone"][i] = int(t)
day["meta"]["note"] += " Arrival and departure times of bus riders and drivers come from the SUMO traffic run."
base_id = f"traffic-{args.agents}"
run_id = whatif.run_id(base_id, wi, args.mode, args.seed, 8)
src = "normal_day_traffic" + run_id[len(base_id):]   # the re-planned day for this run
write(day, ROOT / "output/runs" / src)


def first_class(rep, i):
    """(arrival time, place) of agent i's trip onto campus into an academic block, or None."""
    s, pl, paths = rep["agents"]["start"][i], rep["places"], rep["paths"]
    t0, pid, dest, purpose = rep["trips"][s * 4: s * 4 + 4]
    if purpose != ARRIVE or pl[dest]["kind"] != "academic":
        return None
    return t0 + paths[pid]["len"] / rep["agents"]["speed"][i], dest


offs = a["timetable"].get("department_offset_min") or {}
starts = [hm(p[0]) for p in a["timetable"]["periods"]]
late_plan = late_now = 0
for i in range(args.agents):
    if plan["agents"]["home"][i] not in ("bus", "parking"):
        continue
    p, c = first_class(plan, i), first_class(day, i)
    if not p or not c or p[1] != c[1]:
        continue
    off = offs.get(plan["places"][p[1]]["name"], 0) * 60
    start = min((s + off for s in starts if s + off >= p[0]), default=None)   # the class they planned to make
    if start is None:
        continue
    late_plan += p[0] > start
    late_now += c[0] > start
r["metrics"]["late_first_class_due_to_traffic"] = late_now - late_plan

out = ROOT / "output/runs" / run_id
out.mkdir(parents=True, exist_ok=True)
meta = {"scenario": "traffic", "run_id": run_id, "source": src, "agents": args.agents,
        "window": a["traffic"]["window"], "window_pm": a["traffic"]["window_pm"], "traffic_cfg": a["traffic"],
        "extra_shuttles": a["arrival"].get("extra_shuttles", 0), "periods": a["timetable"]["periods"],
        "lunch": a["timetable"]["lunch"], "thresholds": a["density_thresholds"], "whatif": wi,
        "note": "Synthetic vehicles from the normal-day plan. Road speeds, through traffic, mode split, gate "
                "check, bus timings and parking spaces are ASSUMPTIONS (no traffic counts yet)."}
(out / "replay.json").write_text(json.dumps({"meta": meta, "am": r, "pm": pm}, separators=(",", ":")))
whatif.register(run_id, "traffic", f"Traffic · buses & parking · {args.agents}", {"meta": meta, "am": r, "pm": pm},
                {"agents": args.agents}, wi, base_id,
                mode=args.mode, seed=args.seed, hidden=args.no_frames)

hhmm = lambda s: f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}"
mmss = lambda s: f"{int(s // 60)}:{int(s % 60):02d}"
for name, res in (("MORNING", r), ("EVENING", pm)):
    m = res["metrics"]
    print(f"{name}: vehicles {m['vehicles']} {m['by_kind']}  unrouted {m['unrouted']}  not delivered {m['not_delivered']}")
    print(f"  gate queue max {m['gate_queue_max']}  gate queue time mean {mmss(m['gate_wait_mean_s'])} max {mmss(m['gate_wait_max_s'])}"
          f"   bus queue max {m['bus_queue_max']}   road speed min {m['road_speed_min_kmh']} km/h")
    print(f"  campus vehicle delay mean {mmss(m['campus_vehicle_delay_mean_s'])}  through delay mean {mmss(m['through_delay_mean_s'])}"
          f"   buses {m['buses']} late mean {mmss(m['bus_late_mean_s'])} max {mmss(m['bus_late_max_s'])}")
    print(f"  walkers {m['walkers']} crossing wait mean {m['walker_wait_mean_s']} s   bay wait mean {mmss(m['bay_wait_mean_s'])}"
          f"   people shifted >5 min {m['arrival_shift_over_5min']}  jams {[(j['road'], j['veh_min']) for j in m['jams'][:2]]}")
print(f"late for first class because of traffic: {r['metrics']['late_first_class_due_to_traffic']}")
for l in r["lots"]:
    print(f"  {l['name'][:24]:24s} {'inside ' if l['inside'] else 'outside'} spaces {l['spaces']:4d}  peak {l['peak']}  full {l['full_min']} min")
print(f"wrote {out}  (sim {r['metrics']['sim_wall_s'] + pm['metrics']['sim_wall_s']:.0f}s)")
PH.lap("export (json, traj.bin, index)")
print(PH.table())
