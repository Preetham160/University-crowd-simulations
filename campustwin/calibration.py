"""Real REVA measurements that replace assumptions — without code changes.

data/calibration.yaml holds a list of measured values:

    measured:
      - {key: evacuation.exit_width_m, value: 1.5, source: "facilities team, door survey", date: 2027-01-15}
      - {key: gates.3669882341.width_m, value: 7.5, file: campus_overrides, source: "tape measure", date: 2027-01-15}

`key` is a dotted path into config/assumptions.yaml (default) or data/campus_overrides.yaml (file: campus_overrides).
load_assumptions() overlays the assumptions entries automatically; campus entries are applied by
scripts/build_campus.py (re-run it after adding them). Fill the file by hand or from a CSV:
scripts/import_calibration.py. Counts and averages only — never personal data.
"""
import copy
import hashlib
import json
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
FILE = Path(os.environ.get("CAMPUSTWIN_CALIBRATION") or ROOT / "data" / "calibration.yaml")
FILES = ("assumptions", "campus_overrides")
# Sections of assumptions.yaml that are app/search settings or verified facts, not guesses about REVA:
# not counted as "assumed inputs" and not calibratable.
NOT_INPUTS = {"campus", "preview", "runs", "presets", "nlp", "optimizer", "uncertainty", "plain_language"}
# Simulation settings inside the other sections (step sizes, recording, which period to run): not REVA facts.
TECHNICAL_KEYS = {"dt_s", "record_every_s", "ingress_record_every_s", "egress_record_every_s", "max_duration_s",
                  "density_cell_m", "gate_zone_radius_m", "chart_bin_s", "sublane_m", "window_before_s",
                  "window_after_s", "period", "agent_radius_m"}


def entries(path: Path | None = None) -> list[dict]:
    path = path or FILE
    if not path.exists():
        return []
    return (yaml.safe_load(path.read_text()) or {}).get("measured") or []


def _walk(d: dict, key: str, create: bool):
    """(parent dict, leaf name) for a dotted key; parents must exist (YAML int keys are matched as text)."""
    parts = key.split(".")
    for p in parts[:-1]:
        if isinstance(d, list) and p.isdigit() and int(p) < len(d):    # list items by position: assembly_points.0.center
            d = d[int(p)]
            continue
        if not isinstance(d, dict):
            raise KeyError(key)
        match = next((k for k in d if str(k) == p), None)
        if match is None:
            raise KeyError(f"{key}: '{p}' not found")
        d = d[match]
    if not isinstance(d, dict):
        raise KeyError(key)
    leaf = next((k for k in d if str(k) == parts[-1]), parts[-1])
    if leaf not in d and not create:
        raise KeyError(f"{key}: '{parts[-1]}' not found")
    return d, leaf


def check(e: dict, base: dict) -> str | None:
    """Problem with one entry against its file's current content, or None if it can be applied."""
    for f in ("key", "value", "source", "date"):
        if e.get(f) in (None, ""):
            return f"missing {f}"
    if e.get("file", "assumptions") not in FILES:
        return f"file must be one of {FILES}"
    if e.get("file", "assumptions") == "assumptions" and e["key"].split(".")[0] in NOT_INPUTS:
        return f"'{e['key'].split('.')[0]}' holds app settings, not campus inputs"
    try:
        d, leaf = _walk(base, str(e["key"]), create=True)
    except KeyError as err:
        return f"unknown key {err}"
    parts = str(e["key"]).split(".")
    per_item = parts[-2].endswith("_by_building") or (e.get("file") == "campus_overrides" and len(parts) >= 3)
    if leaf not in d and not per_item:
        return f"unknown key '{e['key']}' (only per-building values and campus items may add new names)"
    old, new = d.get(leaf), e["value"]
    if isinstance(old, bool) != isinstance(new, bool) and old is not None:
        return f"expected true/false like the current value {old!r}"
    if isinstance(old, (int, float)) and not isinstance(new, (int, float)):
        return f"expected a number like the current value {old!r}"
    if isinstance(old, list) and (not isinstance(new, list) or len(new) != len(old)):
        return f"expected a list of {len(old)} values like {old!r}"
    if isinstance(new, str) and not isinstance(old, str):
        return f"expected a number, not text ({new!r})"
    if isinstance(old, dict):
        return "this key is a group; give one of its values (e.g. key.subkey)"
    return None


def apply(base: dict, file: str = "assumptions", path: Path | None = None) -> dict:
    """Copy of `base` with this file's measured values; entries that fail check() raise ValueError."""
    out = copy.deepcopy(base)
    for e in entries(path):
        if e.get("file", "assumptions") != file:
            continue
        problem = check(e, out)
        if problem:
            raise ValueError(f"data/calibration.yaml, {e.get('key')}: {problem}")
        d, leaf = _walk(out, str(e["key"]), create=True)
        d[leaf] = e["value"]
    return out


def fingerprint(path: Path | None = None) -> str | None:
    """Short hash of the measured values (None when there are none) — part of the run cache key."""
    es = entries(path)
    return hashlib.sha1(json.dumps(es, sort_keys=True, default=str).encode()).hexdigest()[:10] if es else None


def _leaves(d, prefix=""):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from _leaves(v, f"{prefix}{k}.")
    elif isinstance(d, (int, float, list)) and not isinstance(d, bool):
        yield prefix[:-1]


def status(raw_assumptions: dict, path: Path | None = None) -> dict:
    """How many assumed numbers are replaced by measurements (for the UI notice and the README)."""
    inputs = [k for s, v in raw_assumptions.items() if s not in NOT_INPUTS for k in _leaves(v, f"{s}.")
              if k.split(".")[-1] not in TECHNICAL_KEYS]
    es = entries(path)
    measured_keys = {str(e["key"]) for e in es if e.get("file", "assumptions") == "assumptions"}
    return {"inputs": len(inputs), "measured": len(measured_keys & set(inputs)),
            "campus_measured": sum(e.get("file") == "campus_overrides" for e in es), "entries": len(es)}
