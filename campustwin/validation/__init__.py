"""Stage 11 C: helpers shared by scripts/validate_*.py (compare the model with published figures, docs/validation.md)."""
import json

from campustwin.config import OUTPUT

OUT = OUTPUT / "validation"


def weidmann_speed(rho, v0: float = 1.34, gamma: float = 1.913, rho_max: float = 5.4):
    """Weidmann (1993) speed-density relation (Kladek form), parameters as quoted by Seyfried et al. (2005):
    v = v0 * (1 - exp(-gamma * (1/rho - 1/rho_max))), 0 at rho_max and above."""
    import numpy as np
    rho = np.asarray(rho, dtype=float)
    with np.errstate(divide="ignore"):
        v = v0 * (1 - np.exp(-gamma * (1 / np.maximum(rho, 1e-9) - 1 / rho_max)))
    return np.clip(v, 0, v0)


def save(name: str, data: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(data, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    print(f"wrote {OUT / name}.json")
