"""Wall-clock phase timer (profiling): PH.lap("phase") adds the time since the previous lap to that phase.

cProfile cannot see inside JuPedSim / SUMO C++ calls, so the run code marks its phases with laps.
Overhead is ~1 µs per lap. Scripts print PH.table() at the end; runs store PH.totals() in meta.
"""
import time


class Laps:
    def __init__(self):
        self.reset()

    def reset(self):
        self.s, self.n, self.t0 = {}, {}, time.perf_counter()
        self.last = self.t0

    def lap(self, name: str):
        now = time.perf_counter()
        self.s[name] = self.s.get(name, 0.0) + now - self.last
        self.n[name] = self.n.get(name, 0) + 1
        self.last = now

    def totals(self) -> dict:
        return {k: round(v, 2) for k, v in sorted(self.s.items(), key=lambda kv: -kv[1])}

    def table(self) -> str:
        wall = time.perf_counter() - self.t0
        rows = [f"  {k:44s} {v:7.1f} s  {100 * v / wall:5.1f}%" for k, v in self.totals().items()]
        return f"phase timing (wall {wall:.1f} s)\n" + "\n".join(rows)


PH = Laps()


_last = {"p": -1, "phase": None}


def progress(pct: float, phase: str):
    """Machine-readable progress for the run server: '@@progress <0-100> <phase>' (only when it changes)."""
    p = max(0, min(100, int(pct)))
    if p != _last["p"] or phase != _last["phase"]:
        _last.update(p=p, phase=phase)
        print(f"@@progress {p} {phase}", flush=True)
