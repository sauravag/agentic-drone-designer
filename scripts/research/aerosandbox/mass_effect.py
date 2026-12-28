"""What sizing's mass would do with AeroBuildup's drag: an in-memory monkeypatch of the drag polar (research only).

    PYTHONPATH=. <python> scripts/research/aerosandbox/mass_effect.py <ratios.json> <out.json>

`<ratios.json>` (from `compare.py`) gives per design r_cd0 and r_k: AeroBuildup's whole-aircraft polar over sizing's,
as `compare.py` defines them. Here `mission_solver.parasite_drag_coefficient` and `mission_solver.induced_drag_factor`
are wrapped to return the app's own value times that ratio, at every aerodynamic evaluation, and the reference
mission is sized again at default knobs (plain `size_aircraft`, no closure). Nothing is written to the app; the
wrappers are removed after each run. Variants: the baseline, CD0 only, k only, both.
"""

import json
import sys
from pathlib import Path
from typing import Any

from src.tools.sizing import mission_solver as ms
from tests.reference_designs import CASES

FIELDS: tuple[str, ...] = ("mtow_kg", "battery_mass_kg", "battery_energy_j", "cruise_power_w", "wing_area_m2",
                           "cd0", "v_loiter_ms", "assumed_ld_cruise")


def sized(case: str, r_cd0: float, r_k: float) -> dict[str, Any]:
    original_cd0, original_k = ms.parasite_drag_coefficient, ms.induced_drag_factor
    ms.parasite_drag_coefficient = lambda *a, **kw: original_cd0(*a, **kw) * r_cd0
    ms.induced_drag_factor = lambda aspect_ratio: original_k(aspect_ratio) * r_k
    try:
        out = ms.size_aircraft(CASES[case], None)
    except Exception as exc:  # reported, not hidden: a patched polar may not close
        return {"error": f"{type(exc).__name__}: {exc}"}
    finally:
        ms.parasite_drag_coefficient, ms.induced_drag_factor = original_cd0, original_k
    record = {k: getattr(out, k) for k in FIELDS}
    match = out.propulsion_match
    record["pack"] = None if match is None else getattr(match, "set_key", None)
    return record


def main(argv: list[str]) -> None:
    if len(argv) != 2:
        raise SystemExit("usage: mass_effect.py <ratios.json> <out.json>")
    ratios: dict[str, dict[str, float]] = json.loads(Path(argv[0]).read_text())
    results: dict[str, Any] = {}
    for case, r in ratios.items():
        variants = {"baseline": (1.0, 1.0), "cd0_only": (r["r_cd0"], 1.0), "k_only": (1.0, r["r_k"]),
                    "both": (r["r_cd0"], r["r_k"])}
        results[case] = {"ratios": r, **{name: sized(case, *rk) for name, rk in variants.items()}}
        print(f"[Tool] mass_effect: {case} {json.dumps({n: results[case][n].get('mtow_kg') for n in variants})}",
              flush=True)
    Path(argv[1]).write_text(json.dumps(results, indent=1, default=str) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
