"""Derive `kit_structure.KIT_POD_AREAL_DENSITY_KG_M2` from the kit's own parts (later-queue Task 12, item A).

For each kit-built EPP (foam) reference the host kit/mass closure is run and, at its closed state, the ledger's
`fuselage` item (3 mm birch formers, crutch, plates and bulkheads at BIRCH_DENSITY_KG_M3, the balsa stringers and the
1.5 mm balsa sheet cover, as the kit builds them) is divided by the wetted area sizing books for that pod:
pi x D x L x FUSELAGE_WETTED_FACTOR at the built pod's diameter and length. The mean over the references is the
constant. Prints each reference's value and the mean.

Ruling L-16 (Tasks 12-13 review M1): the kit-structure model books EPP designs only (ruling L-13), so the constant is
derived from the EPP kit pod(s) it applies to: g1_epp_hand, the one EPP reference. (It was the mean over g1, g1_vtail,
g1_hand and g1_epp_hand, three of them built-up pods the model no longer books.) The constant feeds g1_epp_hand's
first closure pass, so it is re-derived until the rounded value reproduces itself.

Gust-flutter Task 17: under the full V_C wing gust (Task 6) g1_epp_hand does not size at the default knobs; it is
built at its gust rating (decision A; `tests.reference_designs.G1_EPP_HAND_GUST_RATING_MS`), its closed state here.

    .venv/bin/python scripts/derive_kit_pod_density.py
"""

import math
import statistics
import sys
import tempfile
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.tools.as_built.closure import ClosedDesign, size_as_built  # noqa: E402
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.sizing.aero_model import FUSELAGE_WETTED_FACTOR  # noqa: E402
from tests.reference_designs import CASES, G1_EPP_HAND_GUST_RATING_MS, rated  # noqa: E402

KIT_REFERENCES: Final[tuple[str, ...]] = ("g1_epp_hand",)  # the EPP kit references (ruling L-16)
# the knobs each reference closes at (Task 17: g1_epp_hand at its gust rating)
REFERENCE_KNOBS: Final[dict[str, dict[str, float]]] = {"g1_epp_hand": rated(G1_EPP_HAND_GUST_RATING_MS)}
SIGNIFICANT_FIGURES: Final[int] = 3


def pod_areal_density_kg_m2(closed: ClosedDesign) -> float:
    """The closed design's ledger `fuselage` over sizing's wetted area at its built pod."""
    if closed.built is None:
        raise ValueError(f"no kit at the closed state: {closed.notes[0]}")
    wetted = math.pi * closed.built.pod_diameter_m * closed.built.pod_length_m * FUSELAGE_WETTED_FACTOR
    return closed.built.items["fuselage"] / wetted


def kit_pod_densities(db_path: Path) -> dict[str, float]:
    """Each kit reference's pod areal density [kg/m^2] at its closed state (default assumptions and settings)."""
    return {case: pod_areal_density_kg_m2(size_as_built(CASES[case], REFERENCE_KNOBS.get(case), DEFAULT_ASSUMPTIONS,
                                                        DEFAULT_FABRICATION, db_path))
            for case in KIT_REFERENCES}


def rounded(value: float) -> float:
    """`value` to SIGNIFICANT_FIGURES significant figures (the constant's precision)."""
    return float(f"{value:.{SIGNIFICANT_FIGURES}g}")


def main() -> None:
    db_path = seed_database(Path(tempfile.mkdtemp()) / "catalog.db")
    densities = kit_pod_densities(db_path)
    for case, density in densities.items():
        print(f"[density] {case}: {density:.4f} kg/m2")
    mean = statistics.fmean(densities.values())
    print(f"[density] mean: {mean:.4f} kg/m2 ({rounded(mean)} to {SIGNIFICANT_FIGURES} s.f.)")


if __name__ == "__main__":
    main()
