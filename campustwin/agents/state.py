"""Where is everyone at time T? Reads a normal-day replay and returns each agent's situation.

Mirrors the viewer logic in web/js/agents.js so Python and the browser agree.
"""
import math
import random
from dataclasses import dataclass


@dataclass
class AgentState:
    idx: int
    where: str               # "building" | "outdoor" | "offsite"
    place: int | None        # place index (building or open place) if any
    xy: tuple | None         # position for outdoor agents
    speed: float


def _point_on_path(pts: list[float], dist: float) -> tuple[float, float]:
    xs, ys = pts[0::2], pts[1::2]
    for k in range(1, len(xs)):
        seg = math.hypot(xs[k] - xs[k - 1], ys[k] - ys[k - 1])
        if dist <= seg or k == len(xs) - 1:
            f = min(1.0, dist / seg) if seg else 0.0
            return xs[k - 1] + (xs[k] - xs[k - 1]) * f, ys[k - 1] + (ys[k] - ys[k - 1]) * f
        dist -= seg
    return xs[-1], ys[-1]


def states_at(replay: dict, T: int, n: int) -> list[AgentState]:
    ag, trips, places, paths = replay["agents"], replay["trips"], replay["places"], replay["paths"]
    out, rng = [], random.Random(11)
    for i in range(n):
        s, e, v = ag["start"][i], ag["start"][i + 1], ag["speed"][i]
        k = s - 1
        while k + 1 < e and trips[(k + 1) * 4] <= T:
            k += 1
        if k < s:                                          # not yet arrived
            home_in = ag["home"][i] == "hostel"
            out.append(AgentState(i, "building" if home_in else "offsite", ag["origin"][i] if home_in else None, None, v))
            continue
        t0, pid, dest = trips[k * 4], trips[k * 4 + 1], trips[k * 4 + 2]
        d = (T - t0) * v
        gone = ag["gone"][i]
        if d < paths[pid]["len"]:
            out.append(AgentState(i, "outdoor", None, _point_on_path(paths[pid]["pts"], d), v))
        elif gone is not None and T >= gone:
            out.append(AgentState(i, "offsite", None, None, v))
        elif places[dest]["open"]:
            # people standing at a lawn / food point are spread around it (like the viewer)
            p = places[dest]
            r = (p.get("radius", 8) * 0.85 if p["kind"] == "lawn" else 7) * math.sqrt(rng.random())
            ang = rng.random() * 2 * math.pi
            out.append(AgentState(i, "outdoor", dest, (p["xy"][0] + r * math.cos(ang), p["xy"][1] + r * math.sin(ang)), v))
        else:
            out.append(AgentState(i, "building", dest, None, v))
    return out
