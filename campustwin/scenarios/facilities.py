"""Scenario 6b — Canteen and library load over a normal day (queue model, no JuPedSim needed).

Reads the normal-day plan: every visit to a food place or the library has an arrival time
(trip departure + walking time) and a leave time (the person's next trip). Then:

  Canteen / food court: one FIFO queue in front of `counters` serving counters
    (service time uniform in service_s). A served person keeps a seat for eat_min minutes
    (or until they must leave); with no seat free they eat standing. People skip the queue
    when they would not get their food give_up_margin_s before they must leave.
  Library: FIFO entry through `entry_gates` turnstiles (entry_s_per_person each), then people
    stay until their next trip. Anyone above the seat count has no seat.

The queue does not feed back into the normal-day plan (people still leave at their planned time).
All counts, times and seat numbers are ASSUMPTIONS (config/assumptions.yaml `facilities:`).
"""
import heapq
import random

import numpy as np


def visits_by_place(replay: dict, n_agents: int) -> dict[int, list[tuple[float, float]]]:
    """place index -> [(arrive_s, leave_s)] for the first n_agents agents."""
    ag, tr, paths = replay["agents"], replay["trips"], replay["paths"]
    day_end = replay["meta"]["day"][1]
    out: dict[int, list] = {}
    for i in range(min(n_agents, replay["meta"]["agents"])):
        s, e, v = ag["start"][i], ag["start"][i + 1], ag["speed"][i]
        for k in range(s, e):
            depart, pid, dest = tr[k * 4], tr[k * 4 + 1], tr[k * 4 + 2]
            arrive = depart + paths[pid]["len"] / v
            leave = tr[(k + 1) * 4] if k + 1 < e else (ag["gone"][i] or day_end)
            if leave > arrive:
                out.setdefault(dest, []).append((arrive, leave))
    return out


class Timeline:
    """Per-second counts over the day, from [start, end) intervals; summarised per chart bin."""

    def __init__(self, d0: int, d1: int):
        self.d0, self.n = d0, d1 - d0 + 1
        self.diff = np.zeros(self.n + 1, dtype=np.int32)

    def add(self, a: float, b: float):
        ia, ib = int(np.clip(a - self.d0, 0, self.n)), int(np.clip(b - self.d0, 0, self.n))
        if ib > ia:
            self.diff[ia] += 1
            self.diff[ib] -= 1

    def counts(self) -> np.ndarray:
        return np.cumsum(self.diff)[: self.n]


def binned(x: np.ndarray, b: int, how=np.max) -> list[int]:
    m = len(x) // b
    return [int(v) for v in how(x[: m * b].reshape(m, b), axis=1)]


def run_canteen(visits, seats: int, counters: int, cfg: dict, d0: int, d1: int, rng: random.Random) -> dict:
    visits = sorted(visits)
    free = [0.0] * counters                      # when each counter is next free
    queue, seated, standing, present = (Timeline(d0, d1) for _ in range(4))
    served, waits, wait_at = [], [], []          # served: (served_t, leave_t)
    gave_up = 0
    for arr, leave in visits:
        present.add(arr, leave)
        s = rng.uniform(*cfg["service_s"])
        start = max(arr, free[0])
        if start + s > leave - cfg["give_up_margin_s"]:
            gave_up += 1                         # queue too long for the time they have
            continue
        heapq.heapreplace(free, start + s)
        queue.add(arr, start)
        waits.append(start - arr)
        wait_at.append((arr, start - arr))
        served.append((start + s, leave))
    # seats: first come (served) first seated; seat freed after eating or when they leave
    busy = []                                    # heap of seat release times
    seat_full_s = 0
    for t, leave in sorted(served):
        while busy and busy[0] <= t:
            heapq.heappop(busy)
        end = min(leave, t + rng.uniform(*cfg["eat_min"]) * 60)
        if len(busy) < seats:
            heapq.heappush(busy, end)
            seated.add(t, end)
        else:
            standing.add(t, end)
    q, st, sd, pr = queue.counts(), seated.counts(), standing.counts(), present.counts()
    seat_full_s = int((st >= seats).sum())
    w = np.array(waits) if waits else np.zeros(1)
    return {"q": q, "seated": st, "standing": sd, "present": pr, "wait_at": wait_at,
            "metrics": {"visits": len(visits), "served": len(served), "gave_up": gave_up,
                        "wait_mean_s": round(float(w.mean()), 1), "wait_p90_s": round(float(np.percentile(w, 90)), 1),
                        "wait_max_s": round(float(w.max()), 1),
                        "peak_queue": int(q.max()), "peak_queue_at": d0 + int(q.argmax()),
                        "peak_seated": int(st.max()), "seat_use_peak_pct": round(100 * float(st.max()) / seats),
                        "peak_standing": int(sd.max()), "seats_full_min": round(seat_full_s / 60)}}


def run_library(visits, seats: int, cfg: dict, d0: int, d1: int) -> dict:
    visits = sorted(visits)
    free = [0.0] * cfg["entry_gates"]
    queue, inside = Timeline(d0, d1), Timeline(d0, d1)
    waits, wait_at = [], []
    for arr, leave in visits:
        start = max(arr, free[0])
        heapq.heapreplace(free, start + cfg["entry_s_per_person"])
        queue.add(arr, start)
        inside.add(start + cfg["entry_s_per_person"], leave)
        waits.append(start - arr)
        wait_at.append((arr, start - arr))
    q, ins = queue.counts(), inside.counts()
    w = np.array(waits) if waits else np.zeros(1)
    return {"q": q, "seated": np.minimum(ins, seats), "standing": np.maximum(0, ins - seats), "present": ins,
            "wait_at": wait_at,
            "metrics": {"visits": len(visits), "wait_mean_s": round(float(w.mean()), 1),
                        "wait_p90_s": round(float(np.percentile(w, 90)), 1), "wait_max_s": round(float(w.max()), 1),
                        "peak_queue": int(q.max()), "peak_queue_at": d0 + int(q.argmax()),
                        "peak_inside": int(ins.max()), "peak_inside_at": d0 + int(ins.argmax()),
                        "seat_use_peak_pct": round(100 * float(ins.max()) / seats),
                        "over_capacity_min": round(int((ins > seats).sum()) / 60)}}


def wait_now(wsum, wn, queue) -> list[int]:
    """Mean wait of people who joined the queue in each bin; carried forward while a queue remains."""
    out, last = [], 0
    for k in range(len(queue)):
        if wn[k]:
            last = wsum[k] / wn[k]
        elif not queue[k]:
            last = 0
        out.append(round(float(last)))
    return out


def run_facilities(replay: dict, a: dict, n_agents: int, seed: int = 6) -> dict:
    cfg, rng = a["facilities"], random.Random(seed)
    d0, d1 = replay["meta"]["day"]
    b = cfg["chart_bin_s"]
    visits = visits_by_place(replay, n_agents)
    out = []
    for pi, p in enumerate(replay["places"]):
        if p["kind"] in ("food", "canteen"):
            c = cfg["canteen"]
            seats = int(c["seats"].get(p["name"]) or p.get("capacity") or 50)
            counters = int(c["counters"].get(p["name"]) or max(1, round(seats * c["counters_per_100_seats"] / 100)))
            r = run_canteen(visits.get(pi, []), seats, counters, c, d0, d1, rng)
            extra = {"counters": counters}
        elif p["kind"] == "library":
            c = cfg["library"]
            seats = int(c["seats"].get(p["name"]) or p.get("capacity") or 100)
            r = run_library(visits.get(pi, []), seats, c, d0, d1)
            extra = {"gates": c["entry_gates"]}
        else:
            continue
        # mean wait of the people who joined the queue in each bin (for "wait now" in the viewer)
        nb = (d1 - d0 + 1) // b
        wsum, wn = np.zeros(nb), np.zeros(nb)
        for t, w in r["wait_at"]:
            k = int((t - d0) // b)
            if 0 <= k < nb:
                wsum[k] += w
                wn[k] += 1
        out.append({
            "name": p["name"], "kind": "library" if p["kind"] == "library" else "food", "place": pi, "xy": p["xy"],
            "seats": seats, **extra, "metrics": r["metrics"],
            "series": {"queue": binned(r["q"], b), "seated": binned(r["seated"], b, np.mean),
                       "standing": binned(r["standing"], b), "present": binned(r["present"], b, np.mean),
                       "wait": wait_now(wsum, wn, binned(r["q"], b))},
        })
    return {"facilities": out, "bin": b, "d0": d0, "d1": d1}
