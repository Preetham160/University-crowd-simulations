"""Synthetic campus population and their timetable-driven day plans.

No real people: every agent is generated from the distributions in config/assumptions.yaml.
An agent's day is a list of trips (depart_time, from_place, to_place, purpose).
"""
import random
from dataclasses import dataclass, field

# Trip purposes (also used by the viewer for colours)
ARRIVE, CLASS, FOOD, LIBRARY, LAWN, LEAVE, WORK = range(7)
PURPOSES = ["arrive", "class", "food", "library", "lawn", "leave", "work"]


def hm(s: str) -> int:
    """'13:05' -> seconds since midnight."""
    h, m = s.split(":")
    return int(h) * 3600 + int(m) * 60


@dataclass
class Agent:
    role: str                    # student / faculty / staff
    home: str                    # hostel / bus / gate_walk_in / parking
    speed: float                 # free walking speed m/s
    origin: int                  # place index where the day starts
    trips: list = field(default_factory=list)   # [depart_s, from_idx, to_idx, purpose]
    gone_at: int | None = None   # time the agent leaves the model (bus departs, car leaves...)
    bus: int | None = None       # bus number (bus riders)
    override: int | None = None  # arrival time imposed by a coupled simulation (Stage 7: SUMO)
    arrive_t: int = 0            # time the agent appears at its origin (bus bay, parking, gate, hostel)


class DayPlanner:
    """Builds each agent's trips. Travel times come from the walking-path lengths."""

    def __init__(self, a: dict, places: list[dict], path_len, seed: int = 7):
        self.a, self.places, self.path_len = a, places, path_len
        self.rng = random.Random(seed)
        idx = lambda kinds: [i for i, p in enumerate(places) if p["kind"] in kinds]
        self.academic = idx({"academic"})
        self.library = idx({"library"})
        self.food = idx({"food", "canteen"})
        self.lawns = idx({"lawn"})
        self.hostels = idx({"hostel"})
        self.work = idx({"admin", "library", "canteen", "academic"})
        self.gates = idx({"gate"})
        self.bus_bay = idx({"bus_bay"})[0]
        self.parking = max(idx({"parking"}), key=lambda i: places[i].get("area", 0))
        self.cap = lambda i: max(1, places[i].get("capacity") or 50)
        tt = a["timetable"]
        self.periods = [(hm(s), hm(e)) for s, e in tt["periods"]]
        self.lunch = (hm(tt["lunch"][0]), hm(tt["lunch"][1]))
        offs = tt.get("department_offset_min") or {}
        self.offset_s = [int(offs.get(p["name"], 0) * 60) for p in places]   # per place (0 if not listed)

    def slot(self, k: int, room: int) -> tuple[int, int]:
        """Start/end of period k in this room's block (department timing offset applied)."""
        start, end = self.periods[k]
        return start + self.offset_s[room], end + self.offset_s[room]

    # ---------- helpers ----------
    def pick(self, choices: list[int], weight=None) -> int:
        w = [weight(i) for i in choices] if weight else None
        return self.rng.choices(choices, weights=w)[0]

    def choose(self, probs: dict) -> str:
        return self.rng.choices(list(probs), weights=list(probs.values()))[0]

    def window(self, w) -> int:
        return self.rng.randint(hm(w[0]), hm(w[1]))

    def speed(self) -> float:
        ws = self.a["walking_speed"]
        while True:
            v = self.rng.gauss(ws["mean"], ws["sd"])
            if ws["min"] <= v <= ws["max"]:
                return round(v, 2)

    def go(self, ag: Agent, here: int, dest: int, depart: int, purpose: int) -> tuple[int, int]:
        """Add a trip; return (new place, arrival time)."""
        if dest == here:
            return here, depart
        ag.trips.append([int(depart), here, dest, purpose])
        return dest, int(depart + self.path_len(here, dest) / ag.speed)

    def leave_to(self, ag: Agent) -> tuple[int, int]:
        """Exit place and (for bus) the departure time decided later."""
        # drivers return to the lot they parked in (origin; set by the traffic coupling)
        return {"bus": self.bus_bay, "parking": ag.origin, "hostel": ag.origin}.get(ag.home, ag.origin), 0

    # ---------- population ----------
    def make_agents(self, n: int, arrivals: dict | None = None) -> list[Agent]:
        """arrivals (optional, from the traffic coupling): {agent index: (arrival_s, origin place or None)}.
        Random draws are unchanged, so everything except those arrivals stays the same."""
        a = self.a
        roles = a["population"]["share"]
        homes = a["population"]["home_zone_share"]
        gate_share = a["arrival"]["gate_share"]
        gate_by_name = {self.places[i]["name"]: i for i in self.gates}
        agents = []
        for _ in range(n):
            role = self.choose(roles)
            home = self.choose(homes) if role == "student" else self.choose({"parking": 0.6, "bus": 0.2, "gate_walk_in": 0.2})
            if home == "hostel":
                origin = self.pick(self.hostels, self.cap)
            elif home == "bus":
                origin = self.bus_bay
            elif home == "parking":
                origin = self.parking
            else:
                name = self.choose({k: v for k, v in gate_share.items() if k in gate_by_name})
                origin = gate_by_name[name]
            agents.append(Agent(role, home, self.speed(), origin))
        self._plan_buses(agents)
        for i, (t, origin) in (arrivals or {}).items():
            agents[i].override = int(t)
            if origin is not None:
                agents[i].origin = origin
        for ag in agents:
            (self.plan_student if ag.role == "student" else self.plan_worker)(ag)
        return agents

    def _plan_buses(self, agents: list[Agent]):
        """Bus riders: fill buses at each arrival slot; extra buses added if needed (shuttle count)."""
        riders = [ag for ag in agents if ag.home == "bus"]
        times = [hm(t) for t in self.a["arrival"]["bus_times"]]
        cap = self.a["arrival"]["bus_capacity"]
        extra = self.a["arrival"].get("extra_shuttles", 0)
        self.buses_needed = -(-len(riders) // cap) + extra
        for k, ag in enumerate(riders):
            # bus number: fill buses in order; with extra shuttles, spread riders evenly over all buses
            bus = k // cap if not extra else k * self.buses_needed // len(riders)
            slot = times[bus % len(times)]
            ag.arrive_at = slot + (k % cap) * 2              # ~2 s per person stepping off
            ag.bus = bus

    # ---------- day plans ----------
    def plan_student(self, ag: Agent):
        a, r = self.a, self.rng
        if ag.home == "bus":
            t = ag.arrive_at
        else:
            t = self.window(a["arrival"]["hostel" if ag.home == "hostel" else
                              "parking" if ag.home == "parking" else "walk_in"])
        t = ag.arrive_t = t if ag.override is None else ag.override
        home_block = self.pick(self.academic, self.cap)
        here, free_at = ag.origin, t
        first = True
        if ag.home == "bus":
            # buses arrive early: riders head straight to their block, the library, a lawn or food
            dest = r.choice([home_block, home_block, self.pick(self.library), self.pick(self.lawns), self.pick(self.food, self.cap)])
            here, free_at = self.go(ag, here, dest, t, ARRIVE)
            first = False
        for k, (start, end) in enumerate(self.periods):
            if k == 4 and not first:                          # lunch before period 5 (once on campus)
                here, free_at = self.activity(ag, here, free_at, self.choose(a["timetable"]["lunch_choice"]), self.lunch[1])
            has_class = r.random() < a["timetable"]["class_prob"]
            if has_class:
                room = home_block if r.random() < a["timetable"]["home_block_prob"] else self.pick(self.academic, self.cap)
                start, end = self.slot(k, room)
                travel = self.path_len(here, room) / ag.speed if room != here else 0
                depart = max(free_at, start - travel - r.randint(60, 420))  # aim to arrive 1–7 min early
                here, _ = self.go(ag, here, room, depart, ARRIVE if first else CLASS)
                free_at = end + r.randint(0, 120)
                first = False
            elif not first:
                here, free_at = self.activity(ag, here, free_at, self.choose(a["timetable"]["free_period"]), end)
        if first:  # no classes at all today: spend the morning in the library
            here, free_at = self.go(ag, here, self.pick(self.library), t, ARRIVE)
            free_at = hm("12:00")
        # after classes: maybe linger, then go home
        if r.random() < a["departure"]["linger_prob"]:
            until = self.window(a["departure"]["linger_until"])
            here, free_at = self.activity(ag, here, free_at, self.choose(a["departure"]["linger_choice"]), until)
        self.go_home(ag, here, free_at)

    def plan_worker(self, ag: Agent):
        a, r = self.a, self.rng
        t = ag.arrive_at if ag.home == "bus" else self.window(a["arrival"]["faculty_staff"])
        t = ag.arrive_t = t if ag.override is None else ag.override
        base = self.pick(self.work, self.cap)
        here, free_at = self.go(ag, ag.origin, base, t, ARRIVE)
        if ag.role == "faculty":                              # teach ~3 periods, possibly elsewhere
            for k in sorted(r.sample(range(len(self.periods)), 3)):
                room = base if r.random() < 0.6 else self.pick(self.academic, self.cap)
                start, end = self.slot(k, room)
                depart = max(free_at, start - self.path_len(here, room) / ag.speed - 180)
                here, _ = self.go(ag, here, room, depart, WORK)
                free_at = end + 60
                here, free_at = self.go(ag, here, base, free_at, WORK)
        if r.random() < 0.5:                                  # lunch
            lunch_t = max(free_at, self.lunch[0] + r.randint(0, 900))
            here, _ = self.go(ag, here, self.pick(self.food, self.cap), lunch_t, FOOD)
            here, free_at = self.go(ag, here, base, lunch_t + r.randint(900, 1800), WORK)
        leave = max(free_at, self.window(a["departure"]["faculty_leave"]))
        self.go_home(ag, here, leave)

    def activity(self, ag: Agent, here: int, free_at: int, what: str, until: int) -> tuple[int, int]:
        """Go somewhere for a free slot. 'stay' keeps the agent where it is."""
        if what == "stay" or free_at >= until - 300:
            return here, max(free_at, until)
        dest = {"library": lambda: self.pick(self.library),
                "food": lambda: self.pick(self.food, self.cap),
                "lawn": lambda: self.pick(self.lawns)}[what]()
        here, _ = self.go(ag, here, dest, free_at, {"library": LIBRARY, "food": FOOD, "lawn": LAWN}[what])
        return here, until

    def go_home(self, ag: Agent, here: int, t: int):
        dest, _ = self.leave_to(ag)
        _, arrive = self.go(ag, here, dest, t, LEAVE)
        if ag.home == "bus":
            later = [hm(x) for x in self.a["departure"]["bus_times"] if hm(x) >= arrive + 60]
            ag.gone_at = later[0] if later else arrive + 600   # last bus missed -> extra shuttle (assumed)
        elif ag.home != "hostel":
            ag.gone_at = arrive                                # left through gate / drove off
