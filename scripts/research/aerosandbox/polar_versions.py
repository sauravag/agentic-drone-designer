"""NeuralFoil polars as the app's sizing asks for them, for comparing AeroSandbox / NeuralFoil versions (research only).

    <python with aerosandbox> scripts/research/aerosandbox/polar_versions.py <out.json>

The app's call (`src/tools/sizing/aero_model.airfoil_polar`): `asb.Airfoil(name).get_aero_from_neuralfoil(alpha=
linspace(-5, 20, 51), Re=Re, mach=0.05)` with the library's default model size, then CL_max = max(CL) and
cd_min = min(CD). Also with model_size="large" given, as the default changed between versions (4.2.10: "large";
4.6.1: "medium", read in each version's `Airfoil.get_aero_from_neuralfoil`). Plus the zero-lift angle (the app's
`airfoil_zero_lift_deg`: linear interpolation at the first sign change of CL).
"""

import json
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any, Optional

import aerosandbox as asb
import numpy as np

AIRFOILS: tuple[str, ...] = ("sd7037", "mh32", "naca0010")
REYNOLDS: tuple[float, ...] = (1e5, 1.5e5, 2e5, 3e5)
ALPHAS: np.ndarray = np.linspace(-5.0, 20.0, 51)
MACH: float = 0.05


def zero_lift(cl: np.ndarray) -> Optional[float]:
    for k in range(len(cl) - 1):
        if cl[k] <= 0.0 < cl[k + 1]:
            return float(ALPHAS[k] + (-cl[k] / (cl[k + 1] - cl[k])) * (ALPHAS[k + 1] - ALPHAS[k]))
    return None


def polar(name: str, reynolds: float, model_size: Optional[str]) -> dict[str, Any]:
    kw = {} if model_size is None else {"model_size": model_size}
    aero = asb.Airfoil(name).get_aero_from_neuralfoil(alpha=ALPHAS, Re=reynolds, mach=MACH, **kw)
    cl, cd = np.asarray(aero["CL"], float), np.asarray(aero["CD"], float)
    return {"cl_max": float(cl.max()), "cd_min": float(cd.min()), "alpha_zero_lift_deg": zero_lift(cl)}


def main(argv: list[str]) -> None:
    if len(argv) != 1:
        raise SystemExit("usage: polar_versions.py <out.json>")
    rows = [{"airfoil": a, "reynolds": re, "model_size": size or "default", **polar(a, re, size)}
            for a in AIRFOILS for re in REYNOLDS for size in (None, "large")]
    out = {"aerosandbox": version("aerosandbox"), "neuralfoil": version("neuralfoil"), "rows": rows}
    Path(argv[0]).write_text(json.dumps(out, indent=1) + "\n")
    print(f"[Tool] polar_versions: wrote {argv[0]}")


if __name__ == "__main__":
    main(sys.argv[1:])
