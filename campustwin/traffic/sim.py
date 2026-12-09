"""Scenario 7 — Morning traffic at the campus edge (SUMO via TraCI), coupled with the pedestrians.

Demand comes from the normal-day plan (same synthetic people):
  * bus riders -> one SUMO bus per planned bus, arriving around its slot (bus_times +/- jitter),
    stopping in the lane at the bus bay while riders step off (bus_alight_s_per_person each);
  * "parking" people -> one car or two-wheeler each (mode_split), timed to reach their lot at the
    planned arrival at free-flow speed. Lots inside campus are reached through the vehicle gate
    (security-check stop); a full lot sends new vehicles to the next one (live occupancy);
  * through traffic on Bellahalli Main Road (background_vph_per_direction, background_mix).
Pedestrians are coupled both ways:
  * people stepping off buses and walking from outside lots become SUMO pedestrians walking to the
    main gate, so drivers yield to them at crossings and they wait for gaps;
  * the times SUMO actually delivers people (bus stop, parked) become their arrival times in a
    re-planned normal day (campustwin.scenarios.normal_day.run(arrivals=...)).
Every number is an ASSUMPTION (config/assumptions.yaml `traffic:`) until counts are available.
"""
import math
import os
import random
import time
from pathlib import Path

import numpy as np
import sumo

os.environ.setdefault("SUMO_HOME", sumo.SUMO_HOME)
import sumolib  # noqa: E402
import traci  # noqa: E402
import traci.constants as tcn  # noqa: E402
from shapely.geometry import Point, Polygon  # noqa: E402

from campustwin.agents.population import hm  # noqa: E402
from campustwin.timing import PH, progress as report_pct  # noqa: E402
from campustwin.geo import LocalFrame  # noqa: E402

VTYPES = """<additional>
  <vType id="car" vClass="passenger" length="4.3" width="1.7" maxSpeed="16" color="0.8,0.85,0.95"/>
  <vType id="two_wheeler" vClass="motorcycle" length="2.0" width="0.8" minGap="1.0" maxSpeed="16"
         latAlignment="arbitrary" lcSublane="2" color="1,0.75,0.2"/>
  <vType id="bus" vClass="bus" length="11" width="2.5" maxSpeed="14" color="1,0.45,0.2"/>
  <vType id="truck" vClass="truck" length="8" width="2.4" maxSpeed="12" color="0.6,0.6,0.6"/>
</additional>
"""
VEH_VARS = [tcn.VAR_POSITION, tcn.VAR_SPEED, tcn.VAR_ROAD_ID, tcn.VAR_ROUTE_INDEX]
KIND = {"car": 0, "two_wheeler": 1, "bus": 2, "truck": 3}


class NetGeo:
    """SUMO net coordinates <-> campus local metres."""

    def __init__(self, net, frame: LocalFrame):
        self.net, self.frame, self.proj = net, frame, net.getGeoProj()

    def to_net(self, xy):
        lat, lon = self.frame.to_latlon(*xy)
        return self.net.convertLonLat2XY(lon, lat)

    def to_local(self, pts: np.ndarray) -> np.ndarray:
        ox, oy = self.net.getLocationOffset()            # net xy = projected xy + offset
        lon, lat = self.proj(pts[:, 0] - ox, pts[:, 1] - oy, inverse=True)
        x, y = self.frame.to_xy(np.asarray(lat), np.asarray(lon))
        return np.stack([x, y], axis=1)


def nearest_edge(geo: NetGeo, xy, vclass: str, r: float = 100):
    x, y = geo.to_net(xy)
    for e, _ in sorted(geo.net.getNeighboringEdges(x, y, r), key=lambda t: t[1]):
        if not e.isSpecial() and e.allows(vclass):
            return e
    raise ValueError(f"no {vclass} edge within {r} m of {xy}")


def lane_for(edge, vclass: str) -> int:
    """Index of the first lane a vehicle class may use (lane 0 is often the sidewalk)."""
    return next(k for k, ln in enumerate(edge.getLanes()) if ln.allows(vclass))


def free_tt(edges) -> float:
    return sum(e.getLength() / e.getSpeed() for e in edges)


def run_traffic(campus: dict, replay: dict, a: dict, net_file: Path, n_agents: int,
                seed: int = 8, progress=print, period: str = "am") -> dict:
    """period "am": arrivals (buses drop riders, vehicles park). "pm": departures (riders walk to the bay
    and board, buses leave when loaded, vehicles leave their lots). Returns metrics, series, tracks and
    the coupling: "arrivals" (am) or "departures" (pm) = {agent: time}."""
    tc, rng = a["traffic"], random.Random(seed + (0 if period == "am" else 1))
    # the same person drives the same vehicle from the same side every day: per-agent draws
    mode_of = lambda i: random.Random(seed * 100003 + i).choices(list(tc["mode_split"]), weights=list(tc["mode_split"].values()))[0]
    dir_of = lambda i: "north" if random.Random(seed * 100019 + i).random() < tc["from_north_share"] else "south"
    frame = LocalFrame(a["campus"]["center_lat"], a["campus"]["center_lon"])
    net = sumolib.net.readNet(str(net_file), withPedestrianConnections=True)
    geo = NetGeo(net, frame)
    places = replay["places"]
    place_idx = {p["name"]: i for i, p in enumerate(places)}
    w0, w1 = (hm(x) for x in tc["window" if period == "am" else "window_pm"])
    boundary = Polygon(campus["boundary"])

    # ----- fixed points on the network -----
    gate = next(p for p in campus["points"] if p["name"] == tc["vehicle_gate"])
    gate_edge = nearest_edge(geo, gate["xy"], "passenger")
    gate_ped = nearest_edge(geo, gate["xy"], "pedestrian")
    gx, gy = geo.to_net(gate["xy"])

    def gate_on(route):
        """The edge of this route that passes the vehicle gate (within 30 m), or None."""
        best = min(route, key=lambda e: e.getClosestLanePosDist((gx, gy))[2] if hasattr(e, "getClosestLanePosDist")
                   else min(ln.getClosestLanePosAndDist((gx, gy))[1] for ln in e.getLanes()))
        d = min(ln.getClosestLanePosAndDist((gx, gy))[1] for ln in best.getLanes())
        return best if d < 30 else None
    bb = Polygon(campus["zones"]["bus_bay"]["polygon"]).centroid
    bay_xy = (bb.x, bb.y)
    bx, by = geo.to_net(bay_xy)
    # bay length from campus_overrides (size [length, width]); one SUMO busStop of that length per
    # direction, on the nearest long-enough edge, so several buses can stand in the bay at once
    bay_len = float(max(campus["zones"]["bus_bay"].get("size", [60, 10])))
    near_bay = [e for e, d in sorted(net.getNeighboringEdges(bx, by, 80), key=lambda t: t[1])
                if not e.isSpecial() and e.allows("bus")]
    road = near_bay[0].getName()             # the bay is on this road (both carriageways)
    heading = lambda e: np.subtract(e.getShape()[-1], e.getShape()[0])
    h0 = heading(near_bay[0])
    bay_edges, stops_xml = [], []
    for same_dir in (True, False):           # longest edge of this road near the bay, per direction
        cand = [e for e in near_bay if e.getName() == road and (np.dot(heading(e), h0) > 0) == same_dir]
        if not cand:
            continue
        e = max(cand, key=lambda e: e.getLength())
        lane = lane_for(e, "bus")
        pos = e.getLanes()[lane].getClosestLanePosAndDist((bx, by))[0]
        L = min(bay_len, e.getLength() - 0.5)
        a0 = max(0.0, min(pos - L / 2, e.getLength() - L - 0.5))
        stops_xml.append(f'  <busStop id="bay_{e.getID()}" lane="{e.getID()}_{lane}" startPos="{a0:.1f}" '
                         f'endPos="{a0 + L:.1f}"/>')
        bay_edges.append(e)
    bay_ped = nearest_edge(geo, bay_xy, "pedestrian")
    # road ends: sources (nothing comes in) and sinks (nothing goes out), split north / south
    car_edges = [e for e in net.getEdges() if not e.isSpecial() and e.allows("passenger")]
    y_of = lambda e: geo.to_local(np.array([e.getShape()[len(e.getShape()) // 2]]))[0, 1]
    sources = [e for e in car_edges if not [i for i in e.getFromNode().getIncoming() if i.allows("passenger")]]
    sinks = [e for e in car_edges if not [o for o in e.getToNode().getOutgoing() if o.allows("passenger")]]
    src = {"north": max(sources, key=y_of), "south": min(sources, key=y_of)}
    snk = {"north": max(sinks, key=y_of), "south": min(sinks, key=y_of)}

    # ----- parking lots (spaces in car units) -----
    pk = tc["parking"]
    def access_edges(xy, r=60):
        """Drivable edges (both directions) near a lot: each vehicle ends on the one it reaches fastest."""
        x, y = geo.to_net(xy)
        es = [e for e, _ in net.getNeighboringEdges(x, y, r) if not e.isSpecial() and e.allows("passenger")]
        return es or [nearest_edge(geo, xy, "passenger", r=150)]

    def best_route(frm, targets, vclass):
        routes = [net.getShortestPath(frm, t, vClass=vclass)[0] for t in targets]
        routes = [r for r in routes if r]
        return min(routes, key=free_tt) if routes else None

    lots = []
    for k, ar in enumerate(x for x in campus["areas"] if x["kind"] == "parking"):
        poly = Polygon(ar["polygon"])
        name = ar["name"] or f"Parking {k + 1}"
        c = (poly.centroid.x, poly.centroid.y)
        lots.append({"name": name, "xy": [round(c[0], 1), round(c[1], 1)], "place": place_idx.get(name),
                     "spaces": int(pk["spaces"].get(name) or poly.area / pk["m2_per_car_space"]),
                     "edges": access_edges(c), "ped": nearest_edge(geo, c, "pedestrian"),
                     "inside": boundary.contains(Point(c)), "used": 0.0, "enroute": 0.0, "full_s": 0,
                     "series": []})
    if tc.get("no_campus_parking"):           # what-if: campus road closed to cars -> inside lots unusable
        for l in lots:
            if l["inside"]:
                l["spaces"] = 0
    lots.sort(key=lambda l: (not l["inside"], l["spaces"]))      # small inside lots first, then outside
    space = lambda kind: pk["two_wheeler_space"] if kind == "two_wheeler" else 1.0

    # ----- demand from the plan -----
    ag, tr, paths = replay["agents"], replay["trips"], replay["paths"]
    N = min(n_agents, replay["meta"]["agents"])
    jobs = []                                    # (depart_s, kind, payload)
    buses: dict[int, dict] = {}
    drivers = {}

    def bay_route(d):
        """Route from the road end d through the bus bay on that side, out the other end."""
        other = "south" if d == "north" else "north"
        for be in bay_edges:
            r1 = net.getShortestPath(src[d], be, vClass="bus")[0]
            r2 = net.getShortestPath(be, snk[other], vClass="bus")[0]
            if r1 and r2:
                return r1, r2, be
        return None, None, None

    if period == "am":
        for i in range(N):
            if ag["home"][i] == "bus" and ag["bus"][i] is not None:
                b = buses.setdefault(ag["bus"][i], {"riders": [], "slot": ag["arrive"][i]})
                b["riders"].append(i)
                b["slot"] = min(b["slot"], ag["arrive"][i])
        for bid, b in buses.items():
            r1, r2, be = bay_route("north" if rng.random() < tc["from_north_share"] else "south")
            if r1 is None:
                continue
            b["target"] = b["slot"] + rng.uniform(-1, 1) * tc["bus_jitter_min"] * 60
            b["route"], b["bay"] = [e.getID() for e in r1 + r2[1:]], be
            jobs.append((max(w0, b["target"] - free_tt(r1)), "bus", bid))
        for i in range(N):
            if ag["home"][i] != "parking":
                continue
            # depart so that free-flow arrival at the biggest lot equals the planned arrival
            r = best_route(src[dir_of(i)], lots[-1]["edges"], "passenger")
            drivers[i] = {"kind": mode_of(i), "dir": dir_of(i), "planned": ag["arrive"][i]}
            jobs.append((max(w0, ag["arrive"][i] - free_tt(r)), "drive", i))
    else:
        cap, pm = a["arrival"]["bus_capacity"], tc["pm"]
        lot_of_place = {l["place"]: l for l in lots}
        slots: dict[int, list] = {}
        for i in range(N):
            if ag["home"][i] not in ("bus", "parking") or ag["gone"][i] is None or not w0 <= ag["gone"][i] <= w1:
                continue                                          # leaves outside the evening window
            k = ag["start"][i + 1] - 1                           # the LEAVE trip
            d0, pid = tr[k * 4], tr[k * 4 + 1]
            at = d0 + paths[pid]["len"] / ag["speed"][i]         # reaches the bus bay / the lot
            if ag["home"][i] == "bus":
                slots.setdefault(ag["gone"][i], []).append((at, i))
            else:
                lot = lot_of_place.get(ag["origin"][i], lots[-1])
                lot["used"] += space(mode_of(i))                  # parked since the morning
                drivers[i] = {"kind": mode_of(i), "dir": dir_of(i), "lot": lot, "planned": at}
                jobs.append((at + pm["walk_to_vehicle_s"], "leave", i))
        # riders whose time is not a timetabled bus missed the last one: the plan gives each an "extra
        # shuttle (assumed)" 10 min after reaching the bay. Pool them: a late shuttle takes up to `cap`
        # riders and leaves 10 min after its first rider arrives.
        timetabled = {hm(x) for x in a["departure"]["bus_times"]}
        late = sorted((at, i) for t, rs in slots.items() if t not in timetabled for at, i in rs)
        slots = {t: rs for t, rs in slots.items() if t in timetabled}
        while late:
            first = late[0][0]
            group = [x for x in late if x[0] <= first + 600][:cap]
            slots.setdefault(int(first + 600), []).extend(group)
            late = late[len(group):]
        bid = 0
        for slot, riders in sorted(slots.items()):
            riders.sort()                                         # first at the bay -> first bus
            nb = -(-len(riders) // cap) + a["departure"].get("extra_shuttles", 0)
            for j in range(nb):
                group = [i for _, i in riders[j * len(riders) // nb:(j + 1) * len(riders) // nb]]
                if not group:
                    continue
                r1, r2, be = bay_route("north" if rng.random() < tc["from_north_share"] else "south")
                if r1 is None:
                    continue
                buses[bid] = {"id": bid, "riders": group, "slot": slot, "route": [e.getID() for e in r1 + r2[1:]],
                              "bay": be, "at_bay": {}}
                jobs.append((max(w0, slot - pm["bus_arrive_before_min"] * 60 - free_tt(r1)), "bus", bid))
                bid += 1
        for b in buses.values():                                  # riders walk from the gate to the bay
            for at, i in riders_at(b, ag, tr, paths):
                jobs.append((at - pm["gate_to_bay_walk_s"], "rider", (i, b)))

    mix = tc["background_mix"]
    for d, other in (("north", "south"), ("south", "north")):
        t = w0
        while True:
            t += rng.expovariate(tc["background_vph_per_direction"] / 3600)
            if t > w1:
                break
            jobs.append((t, "through", (rng.choices(list(mix), weights=list(mix.values()))[0], d, other)))
    jobs.sort(key=lambda j: j[0])
    exits = {"north": snk["north"], "south": snk["south"]}

    # ----- SUMO -----
    add_file = net_file.parent / "vtypes.add.xml"
    add_file.write_text(VTYPES.replace("</additional>", "\n".join(stops_xml) + "\n</additional>"))
    traci.start([sumolib.checkBinary("sumo"), "-n", str(net_file), "-a", str(add_file),
                 "--begin", str(w0), "--step-length", "1",
                 *(["--lateral-resolution", str(tc["sublane_m"])] if tc.get("sublane_m") else []),
                 "--pedestrian.model", "striping", "--time-to-teleport", "300",
                 # gridlock guards: queued vehicles standing across a junction/crossing are passed after
                 # 20 s; pedestrians jammed for 60 s squeeze through (SUMO defaults: never / 300 s)
                 "--ignore-junction-blocker", "20", "--pedestrian.striping.jamtime", "60",
                 "--no-step-log", "--no-warnings", "--seed", str(seed)])
    wall0 = time.time()
    rec = tc["record_every_s"]
    tracks: dict[str, dict] = {}                 # vid -> {k, t0, pts}
    veh = {}                                     # vid -> info
    persons = {}                                 # pid -> {"t0", "wait"}
    spawn_q = []                                 # (time, person id, from edge, to edge, agent or None)
    arrivals = {}                                # am: agent -> (time on site, origin place)
    departures = {}                              # pm: agent -> time they leave campus (bus / vehicle)
    series = {"t": [], "vehicles": [], "gate_queue": [], "bus_queue": [], "road_speed": [], "walkers": []}
    road_edges = {e.getID() for e in car_edges if e.getName() == "Bellahalli Main Road"}
    edge_wait: dict[str, float] = {}             # vehicle-seconds spent nearly stopped, per edge
    seen_persons = set()
    missed = moved = 0                           # pm: riders who missed their bus (moved to the next / none left)
    jn, T = 0, w0
    route_n = 0

    def add_route(edges):
        nonlocal route_n
        rid = f"r{route_n}"
        route_n += 1
        traci.route.add(rid, edges)
        return rid

    def walk(pid, frm, to, t, agent):
        stages = traci.simulation.findIntermodalRoute(frm.getID(), to.getID())
        edges = [e for st in stages for e in st.edges]
        if not edges:
            return False
        traci.person.add(pid, edges[0], 0, depart=-3)            # -3 = now
        traci.person.subscribe(pid, [tcn.VAR_SPEED])
        traci.person.appendWalkingStage(pid, edges, arrivalPos=to.getLength() / 2)
        persons[pid] = {"t0": t, "wait": 0, "agent": agent}
        return True

    unrouted = 0
    PH.lap(f"SUMO setup + demand ({period})")
    while True:
        # vehicles due now
        while jn < len(jobs) and jobs[jn][0] <= T:
            _, what, data = jobs[jn]
            jn += 1
            if what == "bus":
                b = buses[data]
                vid = f"bus{data}"
                traci.vehicle.add(vid, add_route(b["route"]), typeID="bus", depart="now")
                traci.vehicle.subscribe(vid, VEH_VARS)
                # am: riders step off (dwell); pm: wait until loaded, released with resume() below
                dwell = (max(tc["bus_min_dwell_s"], len(b["riders"]) * tc["bus_alight_s_per_person"])
                         if period == "am" else 4 * 3600)
                # flags 1 = "parking": the bus pulls into the lay-by and frees the lane
                traci.vehicle.setBusStop(vid, f"bay_{b['bay'].getID()}", duration=dwell,
                                         flags=1 if tc["bus_bay_layby"] else 0)
                veh[vid] = {"kind": "bus", "bus": data, "t_in": T, "stopped": None, "left": None}
            elif what == "rider":
                i, b = data
                spawn_q.append((T, f"p{i}", gate_ped, bay_ped, i))
            elif what == "leave":
                dr = drivers[data]
                vc = "motorcycle" if dr["kind"] == "two_wheeler" else "passenger"
                routes = [net.getShortestPath(e, exits[dr["dir"]], vClass=vc)[0] for e in dr["lot"]["edges"]]
                routes = [r for r in routes if r]
                if not routes:
                    unrouted += 1
                    continue
                r = min(routes, key=free_tt)
                vid = f"v{data}"
                traci.vehicle.add(vid, add_route([e.getID() for e in r]), typeID=dr["kind"], depart="now")
                traci.vehicle.subscribe(vid, VEH_VARS)
                ge = gate_on(r) if dr["lot"]["inside"] else None
                dr["lot"]["used"] -= space(dr["kind"])
                departures[data] = T
                veh[vid] = {"kind": dr["kind"], "agent": data, "t_in": T, "free": free_tt(r), "out": True,
                            "gate": ge is not None, "gate_idx": r.index(ge) if ge is not None else -1}
            elif what == "drive":
                dr = drivers[data]
                sp = space(dr["kind"])
                lot = next((l for l in lots if l["used"] + l["enroute"] + sp <= l["spaces"]), lots[-1])
                vc = "motorcycle" if dr["kind"] == "two_wheeler" else "passenger"
                r = best_route(src[dr["dir"]], lot["edges"], vc)
                if not r:
                    unrouted += 1
                    continue
                vid = f"v{data}"
                traci.vehicle.add(vid, add_route([e.getID() for e in r]), typeID=dr["kind"], depart="now")
                traci.vehicle.subscribe(vid, VEH_VARS)
                ge = gate_on(r) if lot["inside"] else None
                if ge is not None:
                    traci.vehicle.setStop(vid, ge.getID(), pos=ge.getLength() / 2,
                                          laneIndex=lane_for(ge, vc), duration=tc["gate_check_s"][dr["kind"]])
                lot["enroute"] += sp
                veh[vid] = {"kind": dr["kind"], "agent": data, "lot": lot, "t_in": T, "free": free_tt(r),
                            "gate": ge is not None, "gate_idx": r.index(ge) if ge is not None else -1}
            else:
                kind, d, other = data
                vc = {"car": "passenger", "two_wheeler": "motorcycle"}.get(kind, kind)
                r = net.getShortestPath(src[d], snk[other], vClass=vc)[0]
                vid = f"t{jn}"
                traci.vehicle.add(vid, add_route([e.getID() for e in r]), typeID=kind, depart="now")
                traci.vehicle.subscribe(vid, VEH_VARS)
                veh[vid] = {"kind": kind, "t_in": T, "free": free_tt(r), "through": True}
        # pedestrians due now
        spawn_q.sort(key=lambda s: s[0])
        while spawn_q and spawn_q[0][0] <= T:
            t, pid, frm, to, agent = spawn_q.pop(0)
            ok = tc.get("pedestrians_on_road", True) and walk(pid, frm, to, max(t, T), agent)
            if not ok and period == "pm":                # footbridge / no walking route: straight to the bay
                for b in buses.values():
                    if agent in b["riders"]:
                        b["at_bay"][agent] = T

        PH.lap(f"add vehicles/people + Python routing ({period})")
        traci.simulationStep(T + 1)
        PH.lap(f"SUMO step ({period})")
        T += 1

        for vid in traci.simulation.getArrivedIDList():
            v = veh.get(vid)
            if not v:
                continue
            v["t_out"] = T
            if "lot" in v and period == "am":
                lot, sp = v["lot"], space(v["kind"])
                lot["enroute"] -= sp
                lot["used"] += sp
                arrivals[v["agent"]] = (T, lot["place"])
                if not lot["inside"]:          # walk from the outside lot to the gate across the road
                    spawn_q.append((T + 20, f"p{v['agent']}", lot["ped"], gate_ped, v["agent"]))
        # pm: riders who reached the bay (their SUMO person finished walking)
        if period == "pm":
            alive = set(traci.person.getIDList())
            for pid, p_ in persons.items():
                if "done" not in p_ and pid in seen_persons and pid not in alive:
                    p_["done"] = T
                    for b in buses.values():
                        if p_["agent"] in b["riders"]:
                            b["at_bay"][p_["agent"]] = T
            seen_persons.update(alive)
        # buses at the bay. am: riders step off one by one. pm: leave once everyone has boarded
        for vid, v in veh.items():
            if "bus" not in v or "t_out" in v or vid not in tracks:   # campus buses on the road only
                continue
            b = buses[v["bus"]]
            if v["stopped"] is None and traci.vehicle.isStopped(vid):
                v["stopped"] = T
                if period == "am":
                    for j, i in enumerate(b["riders"]):
                        ts = T + j * tc["bus_alight_s_per_person"]
                        arrivals[i] = (int(ts), None)
                        spawn_q.append((ts, f"p{i}", bay_ped, gate_ped, i))
            if period == "pm" and v["stopped"] is not None and v["left"] is None:
                board = tc["pm"]["board_s_per_person"]
                everyone = len(b["at_bay"]) == len(b["riders"])
                ready = (max(b["slot"], max(b["at_bay"].values(), default=0) + board * len(b["riders"]),
                             v["stopped"] + board * len(b["riders"])) if everyone else math.inf)
                give_up = b["slot"] + tc["pm"]["bus_max_wait_min"] * 60     # buses do not wait forever
                if T >= min(ready, give_up):
                    traci.vehicle.resume(vid)
                    v["left"] = T
                    late_riders = [i for i in b["riders"] if i not in b["at_bay"]]
                    for i in b["riders"]:
                        if i in b["at_bay"]:
                            departures[i] = T
                    # riders still on their way take the next bus that has not left yet
                    nxt = min((x for x in buses.values() if x["slot"] > b["slot"] and not veh.get(f"bus{x['id']}", {}).get("left")),
                              key=lambda x: x["slot"], default=None)
                    if nxt is not None and late_riders:
                        nxt["riders"].extend(late_riders)
                    b["riders"] = [i for i in b["riders"] if i in b["at_bay"]]
                    missed += len(late_riders) if nxt is None else 0
                    moved += len(late_riders)

        PH.lap(f"arrivals, bus stops, boarding ({period})")
        if (T - w0) % rec == 0:
            # subscriptions: every vehicle's position/speed/road/route index in ONE TraCI call (the per-vehicle
            # getX() calls took ~80% of the run time); same values, so results are unchanged
            # (vehicles still waiting to be inserted report an empty road: not on the network yet -> skip,
            # exactly like getIDList() did)
            vres = {k: v for k, v in traci.vehicle.getAllSubscriptionResults().items() if v and v[tcn.VAR_ROAD_ID]}
            ids = list(vres)
            gq = bq = 0
            speeds = []
            for vid, val in vres.items():
                x, y = val[tcn.VAR_POSITION]
                s = val[tcn.VAR_SPEED]
                road = val[tcn.VAR_ROAD_ID]
                v = veh[vid]
                tr = tracks.setdefault(vid, {"k": KIND[v["kind"]], "t0": T, "pts": []})
                tr["pts"].append((x, y))
                if s < 1.0:
                    edge_wait[road] = edge_wait.get(road, 0) + rec
                    if v.get("gate") and val[tcn.VAR_ROUTE_INDEX] <= v["gate_idx"]:
                        gq += 1
                        v["gate_wait"] = v.get("gate_wait", 0) + rec
                    elif "bus" in v and v["stopped"] is None:
                        bq += 1
                if road in road_edges:
                    speeds.append(s)
            for pid, val in traci.person.getAllSubscriptionResults().items():
                if pid in persons and val[tcn.VAR_SPEED] < 0.1:
                    persons[pid]["wait"] += rec
            for lot in lots:
                if lot["spaces"] and lot["used"] >= lot["spaces"] - 0.5:
                    lot["full_s"] += rec
            series["t"].append(T)
            report_pct((0 if period == "am" else 50) + 50 * min(1, (T - w0) / (w1 - w0)),
                f"SUMO {'morning arrivals' if period == 'am' else 'evening departures'}")
            series["vehicles"].append(len(ids))
            series["gate_queue"].append(gq)
            series["bus_queue"].append(bq)
            series["road_speed"].append(round(3.6 * sum(speeds) / len(speeds), 1) if speeds else None)
            series["walkers"].append(traci.person.getIDCount())
            if (T - w0) % 60 == 0:
                for lot in lots:
                    lot["series"].append(round(lot["used"], 1))
            if (T - w0) % 900 == 0:
                progress(f"  {T // 3600:02d}:{T % 3600 // 60:02d}  vehicles {len(ids):4d}  gate queue {gq:3d}  "
                         f"bus queue {bq:2d}  walkers {series['walkers'][-1]:4d}  ({time.time() - wall0:.0f}s wall)")
        PH.lap(f"TraCI recording (positions, queues) ({period})")
        if (jn >= len(jobs) and not spawn_q and traci.simulation.getMinExpectedNumber() == 0) or T > w1 + 3600:
            break
    traci.close()

    # ----- metrics -----
    def delay(kinds, through=False):
        d = [v["t_out"] - v["t_in"] - v["free"] for v in veh.values()
             if v["kind"] in kinds and "t_out" in v and "free" in v and v.get("through", False) == through]
        return round(sum(d) / len(d), 1) if d else 0.0, round(max(d), 1) if d else 0.0

    bus_rows = []
    for bid, b in sorted(buses.items()):
        v = veh.get(f"bus{bid}")
        if not v:
            continue
        when = v["stopped"] if period == "am" else v["left"]        # am: reaches the bay; pm: leaves it
        bus_rows.append({"bus": bid, "riders": len(b["riders"]), "scheduled": b["slot"], "stopped": v["stopped"],
                         "left": v["left"], "late_s": None if when is None else when - b["slot"]})
    late = [r["late_s"] for r in bus_rows if r["late_s"] is not None]
    bay_wait = [departures[i] - t for b in buses.values() for i, t in b.get("at_bay", {}).items() if i in departures]
    gate_w = [v.get("gate_wait", 0) for v in veh.values() if v.get("gate")]
    p_wait = [p["wait"] for p in persons.values()]
    if period == "am":
        shift = [arrivals[i][0] - drivers[i]["planned"] for i in drivers if i in arrivals]
        shift += [arrivals[i][0] - ag["arrive"][i] for b in buses.values() for i in b["riders"] if i in arrivals]
    else:   # leaving later than planned (bus departs late / waiting at the bay)
        shift = [departures[i] - ag["gone"][i] for b in buses.values() for i in b["riders"] if i in departures]
    car_d, car_max = delay({"car", "two_wheeler"})
    thr_d, _ = delay({"car", "two_wheeler", "truck", "bus"}, through=True)
    rs = [x for x in series["road_speed"] if x is not None]
    metrics = {
        "vehicles": len(veh), "campus_vehicles": len(drivers) + len(buses),
        "by_kind": {k: sum(1 for v in veh.values() if v["kind"] == k) for k in KIND},
        "period": period,
        "gate_queue_max": max(series["gate_queue"], default=0),
        "gate_wait_mean_s": round(sum(gate_w) / len(gate_w), 1) if gate_w else 0,
        "gate_wait_max_s": max(gate_w, default=0),
        "bay_wait_mean_s": round(sum(bay_wait) / len(bay_wait), 1) if bay_wait else 0,
        "bay_wait_max_s": round(max(bay_wait, default=0), 1),
        "gate_queue_max_at": series["t"][int(np.argmax(series["gate_queue"]))] if series["t"] else None,
        "bus_queue_max": max(series["bus_queue"], default=0),
        "campus_vehicle_delay_mean_s": car_d, "campus_vehicle_delay_max_s": car_max,
        "through_delay_mean_s": thr_d,
        "road_speed_min_kmh": min(rs) if rs else None,
        "buses": len(bus_rows), "bus_late_mean_s": round(sum(late) / len(late), 1) if late else 0,
        "bus_late_max_s": max(late) if late else 0,
        "walkers": len(persons), "walker_wait_mean_s": round(sum(p_wait) / len(p_wait), 1) if p_wait else 0,
        "walker_wait_max_s": max(p_wait) if p_wait else 0,
        "arrival_shift_mean_s": round(sum(shift) / len(shift), 1) if shift else 0,
        "arrival_shift_over_5min": sum(1 for s in shift if s > 300),
        "not_delivered": (sum(1 for i in drivers if i not in arrivals) if period == "am"
                          else sum(1 for b in buses.values() for i in b["riders"] if i not in departures)),
        "unrouted": unrouted, "riders_missed_bus": moved, "riders_no_bus_left": missed,
        "sim_wall_s": round(time.time() - wall0, 1),
    }
    # tracks -> local metres
    out_tracks = []
    for vid, tr in tracks.items():
        loc = geo.to_local(np.array(tr["pts"]))
        out_tracks.append({"k": tr["k"], "t0": tr["t0"], "p": [round(float(v), 1) for v in loc.ravel()]})
    def mid(e):
        sh = e.getShape()
        return geo.to_local(np.array([sh[len(sh) // 2]]))[0]
    jams = []
    for eid, w in sorted(edge_wait.items(), key=lambda kv: -kv[1]):
        if eid.startswith(":"):                  # inside a junction: report the junction
            node = net.getNode(eid[1:].rsplit("_", 1)[0]) if net.hasNode(eid[1:].rsplit("_", 1)[0]) else None
            if node is None:
                continue
            xy, name = geo.to_local(np.array([node.getCoord()]))[0], "junction"
        else:
            e = net.getEdge(eid)
            xy, name = mid(e), e.getName() or "campus road"
        if all(math.dist(xy, j["xy"]) > 40 for j in jams):
            jams.append({"xy": [round(float(xy[0]), 1), round(float(xy[1]), 1)], "road": name,
                         "veh_min": round(w / 60)})
        if len(jams) == 6:
            break
    metrics["jams"] = jams
    gate_xy = geo.to_local(np.array([gate_edge.getShape()[len(gate_edge.getShape()) // 2]]))[0]
    return {
        "metrics": metrics, "series": series, "arrivals": arrivals, "departures": departures, "buses": bus_rows,
        "lots": [{"name": l["name"], "xy": l["xy"], "spaces": l["spaces"], "inside": l["inside"],
                  "peak": round(max(l["series"], default=0), 1), "full_min": round(l["full_s"] / 60),
                  "series": l["series"]} for l in lots],
        "tracks": out_tracks, "record_s": rec,
        "points": {"gate": [round(float(v), 1) for v in gate_xy], "bus_bay": [round(v, 1) for v in bay_xy]},
        "time": {"w0": w0, "w1": w1, "end": T},
    }


def riders_at(b: dict, ag: dict, tr: list, paths: list):
    """(time reaching the bus bay, agent) for a pm bus's riders, from their LEAVE trip in the plan."""
    out = []
    for i in b["riders"]:
        k = ag["start"][i + 1] - 1
        out.append((tr[k * 4] + paths[tr[k * 4 + 1]]["len"] / ag["speed"][i], i))
    return out
