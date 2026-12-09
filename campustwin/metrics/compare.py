"""Headline KPIs + one main curve per run, stored in output/runs/index.json for the before/after view.

kpis(): [{k, label, v, unit, better}]  better = "lower" | "higher" (which direction is an improvement)
curve(): {label, unit, t: [s], v: [...]}  downsampled to <= 400 points
Units: "s" values are shown as m:ss, "p/m2" as densities, "" as counts.
"""


def _k(k, label, v, unit="", better="lower"):
    return {"k": k, "label": label, "v": None if v is None else round(float(v), 2), "unit": unit, "better": better}


def _thin(t, v, n=400):
    step = max(1, len(t) // n)
    return [int(x) for x in t[::step]], [None if y is None else round(float(y), 2) for y in v[::step]]


def kpis(scenario: str, r: dict) -> list[dict]:
    if scenario == "evacuation":
        m = r["metrics"]
        return [_k("t_total", "Time until everyone is safe", m["t_total_s"], "s"),
                _k("t90", "Time until 90% are safe", m["t90_s"], "s"),
                _k("t_out", "Time until everyone is out of the buildings", m["t_all_out_of_buildings_s"], "s"),
                _k("door_wait", "Longest wait at a door", m["worst_door"]["max_wait_s"], "s"),
                _k("door_queue", "Biggest crowd at one door", m["worst_door"]["max_queue"]),
                _k("peak", "Most crowded spot outside", m["peak_density"], "p/m2"),
                _k("not_arrived", "Did not reach a safe meeting point", m["not_arrived"])]
    if scenario == "event":
        m = r["metrics"]
        gate_peak = max((g["peak_density"] for g in r["gates"]), default=0)
        return [_k("worst_density", "Most crowded gate or path", max(gate_peak, m["path_peak_density"]), "p/m2"),
                _k("venue_peak", "Most crowded spot at the venue", m["venue_peak_density"], "p/m2"),
                _k("path_peak", "Most crowded path", m["path_peak_density"], "p/m2"),
                _k("gate_peak", "Most crowded gate", max((g["peak_density"] for g in r["gates"]), default=0), "p/m2"),
                _k("gate_queue", "Longest line at a gate (coming in)", max((g["max_ingress_queue"] for g in r["gates"]), default=0)),
                _k("egress_90", "Time until 90% have left", m["egress_90_s"], "s"),
                _k("egress_all", "Time until everyone has left", m["egress_total_s"], "s"),
                _k("turned_away", "Turned away (venue full)", m["turned_away"])]
    if scenario == "class_change":
        m = r["metrics"]
        return [_k("late", "Late for class", m["late"]),
                _k("late_crowd", "Late because of crowding", m["late_due_to_crowding"]),
                _k("delay", "Average delay from crowds", m["crowding_delay_mean_s"], "s"),
                _k("door_wait", "Longest wait at a door", m["door_wait_max_s"], "s"),
                _k("door_wait_mean", "Average wait at a door", m["door_wait_mean_s"], "s"),
                _k("peak_walking", "Most people walking at once", m["peak_walking"]),
                _k("path_peak", "Most crowded path", m["path_peak_density"], "p/m2"),
                _k("corridor", "Corridor crowding (rough estimate, info only)", m["corridor_peak_est"], "p/m2", better="none")]
    if scenario == "facilities":
        food = [f for f in r["facilities"] if f["kind"] == "food"]
        lib = [f for f in r["facilities"] if f["kind"] != "food"]
        return [_k("canteen_wait", "Average wait in the canteen line", r["meta"]["canteen_avg_wait_s"], "s"),
                _k("canteen_queue", "Longest canteen line", max((f["metrics"]["peak_queue"] for f in food), default=0)),
                _k("gave_up", "Gave up on lunch", sum(f["metrics"].get("gave_up", 0) for f in food)),
                _k("seats", "Seats taken at the busiest canteen", max((f["metrics"]["seat_use_peak_pct"] for f in food), default=0), "%"),
                _k("lib_peak", "Most people in the library", sum(f["metrics"]["peak_inside"] for f in lib)),
                _k("lib_queue", "Longest line to enter the library", sum(f["metrics"]["peak_queue"] for f in lib)),
                _k("lib_wait", "Average wait to enter the library", max((f["metrics"]["wait_mean_s"] for f in lib), default=0), "s")]
    if scenario == "traffic":
        am, pm = r["am"]["metrics"], r["pm"]["metrics"]
        return [_k("late_class", "Late for 1st class because of traffic", am["late_first_class_due_to_traffic"]),
                _k("gate_am", "Average wait at the gate (morning)", am["gate_wait_mean_s"], "s"),
                _k("gate_queue_max", "Longest line of vehicles at the gate (morning)", am["gate_queue_max"]),
                _k("bus_late", "How late buses arrive (average, morning)", am["bus_late_mean_s"], "s"),
                _k("car_delay", "Extra time cars lose on campus (morning)", am["campus_vehicle_delay_mean_s"], "s"),
                _k("bay_wait", "Average wait for the bus (evening)", pm["bay_wait_mean_s"], "s"),
                _k("gate_pm", "Average wait at the gate (evening)", pm["gate_wait_mean_s"], "s"),
                _k("not_delivered", "Riders left without a bus (evening)", pm["not_delivered"])]
    if scenario == "normal_day":
        walk = _walking(r)
        tr = r["trips"]
        purposes = r["meta"]["purposes"]
        food = sum(1 for p in tr[3::4] if purposes[p] == "food")
        lib = sum(1 for p in tr[3::4] if purposes[p] == "library")
        return [_k("peak_walking", "Most people walking at once", max(walk[1], default=0)),
                _k("walk_time", "Average walk time", walk[2], "s"),
                _k("food", "Food trips", food, better="none"),
                _k("library", "Library trips", lib, better="none"),
                _k("trips", "Trips", len(tr) // 4, better="none")]
    return []


def _walking(r: dict, step: int = 60):
    """Normal day: (t, people walking per minute, mean walk time) from the flat trips."""
    ag, tr, paths = r["agents"], r["trips"], r["paths"]
    delta, durs = {}, []
    for i in range(len(ag["speed"])):
        for k in range(ag["start"][i], ag["start"][i + 1]):
            d0 = tr[k * 4]
            dur = paths[tr[k * 4 + 1]]["len"] / ag["speed"][i]
            durs.append(dur)
            delta[d0 // step] = delta.get(d0 // step, 0) + 1
            delta[int(d0 + dur) // step + 1] = delta.get(int(d0 + dur) // step + 1, 0) - 1
    if not delta:
        return [], [], None
    t, v, cur = [], [], 0
    for b in range(min(delta), max(delta) + 1):
        cur += delta.get(b, 0)
        t.append(b * step)
        v.append(cur)
    return t, v, sum(durs) / len(durs)


def curve(scenario: str, r: dict) -> dict | None:
    if scenario == "evacuation":
        s = r["series"]
        t, v = _thin(s["t"], s["arrived"])
        return {"label": "People safe at assembly points", "unit": "", "t": t, "v": v}
    if scenario == "event":
        s = r["series"]
        t, v = _thin(s["t"], s["path_max_density"])
        return {"label": "Most crowded path", "unit": "p/m2", "t": t, "v": v}
    if scenario == "class_change":
        s = r["series"]
        t, v = _thin(s["t"], s["walking"])
        return {"label": "People walking", "unit": "", "t": t, "v": v}
    if scenario == "facilities":
        food = [f for f in r["facilities"] if f["kind"] == "food"]
        n = len(food[0]["series"]["queue"]) if food else 0
        t = [r["d0"] + k * r["bin"] for k in range(n)]
        t, v = _thin(t, [sum(f["series"]["queue"][k] for f in food) for k in range(n)])
        return {"label": "People queuing at canteens", "unit": "", "t": t, "v": v}
    if scenario == "traffic":
        t = r["am"]["series"]["t"] + r["pm"]["series"]["t"]
        v = r["am"]["series"]["gate_queue"] + r["pm"]["series"]["gate_queue"]
        t, v = _thin(t, v)
        return {"label": "Vehicles queuing at the gate", "unit": "", "t": t, "v": v}
    if scenario == "normal_day":
        t, v, _ = _walking(r)
        return {"label": "People walking", "unit": "", "t": t, "v": v}
    return None


def curves(scenario: str, r: dict) -> list[dict]:
    """Charts over time for the before/after view: the main curve plus a second one where useful."""
    out = [curve(scenario, r)]
    s = r.get("series", {})
    if scenario == "evacuation":
        t, v = _thin(s["t"], s["max_density"])
        out.append({"label": "Most crowded spot outside", "unit": "p/m2", "t": t, "v": v})
    elif scenario == "event":
        t, v = _thin(s["t"], s["moving"])
        out.append({"label": "People walking (arriving / leaving)", "unit": "", "t": t, "v": v})
    elif scenario == "class_change":
        t, v = _thin(s["t"], s["path_max_density"])
        out.append({"label": "Most crowded path", "unit": "p/m2", "t": t, "v": v})
    elif scenario == "facilities":
        lib = [f for f in r["facilities"] if f["kind"] != "food"]
        if lib:
            n = len(lib[0]["series"]["present"])
            t, v = _thin([r["d0"] + k * r["bin"] for k in range(n)], [sum(f["series"]["present"][k] for f in lib) for k in range(n)])
            out.append({"label": "People in the library", "unit": "", "t": t, "v": v})
    elif scenario == "traffic":
        t, v = _thin(r["am"]["series"]["t"] + r["pm"]["series"]["t"], r["am"]["series"]["walkers"] + r["pm"]["series"]["walkers"])
        out.append({"label": "People walking on the road (riders, drivers)", "unit": "", "t": t, "v": v})
    return [c for c in out if c]
