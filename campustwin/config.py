"""Load config/assumptions.yaml. Every number in there is an ASSUMPTION until calibrated."""
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
ASSUMPTIONS_FILE = ROOT / "config" / "assumptions.yaml"


def load_assumptions(path: Path = ASSUMPTIONS_FILE) -> dict:
    """Return the assumptions file as a plain dict."""
    with open(path) as f:
        return yaml.safe_load(f)
