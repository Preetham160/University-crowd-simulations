"""Load config/assumptions.yaml. Every number in there is an ASSUMPTION until calibrated."""
import os
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
ASSUMPTIONS_FILE = ROOT / "config" / "assumptions.yaml"
# All run outputs. CAMPUSTWIN_OUTPUT moves them elsewhere (scripts/smoke_test.py uses a temporary folder,
# so a smoke run never touches real runs).
OUTPUT = Path(os.environ.get("CAMPUSTWIN_OUTPUT") or ROOT / "output")
RUNS = OUTPUT / "runs"


def load_assumptions(path: Path = ASSUMPTIONS_FILE) -> dict:
    """Return the assumptions file as a plain dict."""
    with open(path) as f:
        return yaml.safe_load(f)
