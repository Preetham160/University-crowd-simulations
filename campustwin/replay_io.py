"""Read run outputs back in Python (tests, validation scripts): replay.json + traj.bin.

traj.bin = Int16 [frame][agent][x*10, y*10] (decimetres, local metres frame), -32768 = not on the outdoor map.
Frame times: evacuation frame k at alarm + (k+1)*frame_dt; event / class change from replay["segments"]
[{t0, dt, f0, n}] (frame f0+i at t0 + i*dt). Clock times are seconds after midnight.
"""
import json

import numpy as np

from campustwin.config import RUNS

SENTINEL = -32768


def read_replay(run_id: str) -> dict:
    return json.loads((RUNS / run_id / "replay.json").read_text())


def frame_times(replay: dict) -> np.ndarray:
    """Clock time (s after midnight) of every frame in traj.bin."""
    if "segments" in replay:
        return np.concatenate([s["t0"] + s["dt"] * np.arange(s["n"]) for s in replay["segments"]])
    h, m = map(int, replay["meta"]["alarm_time"].split(":"))
    dt = replay["meta"]["frame_dt"]
    return h * 3600 + m * 60 + dt * (1 + np.arange(replay["meta"]["frames"]))


def read_traj(run_id: str, replay: dict | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(times [F], positions [F, N, 2] in metres with NaN where a person is not on the outdoor map)."""
    replay = replay or read_replay(run_id)
    n = replay["meta"]["agents"]
    raw = np.fromfile(RUNS / run_id / "traj.bin", dtype=np.int16)
    if raw.size % (2 * n):
        raise ValueError(f"traj.bin size {raw.size} is not a multiple of 2 x {n} agents")
    xy = raw.reshape(-1, n, 2).astype(np.float32)
    xy[raw.reshape(-1, n, 2) == SENTINEL] = np.nan
    xy /= 10
    t = frame_times(replay)
    if len(t) != len(xy):
        raise ValueError(f"{len(xy)} frames in traj.bin but {len(t)} frame times in replay.json")
    return t, xy
