"""Task 11c: a wing root too shallow for the smallest stock wing bolt (WR-01 at small wings).

The G1 references on the NextVision Raptor (user decision 2026-12-17) size to 3.18 kg (G1) and 3.72 kg (G1 V-tail).
Their root doubler is about 17 mm deep at its thickest (SD7037, 187-202 mm root chord), so a hole's centre sits at most
about 8.5-9.2 mm from the outline. The M3 bolt's ISO 273 clearance hole, 3.4 mm (about 3.6 mm across the doubler's
slant), needs 9.0 mm at the sourced e/d 2.5 (ANC-18 2.9050), so the kit was refused at WR-01 although the bolt reacts
only the pin's couple (about 9-10 N). The kit now falls back to smaller stock bolts from the same standards
(`bolt_stock.FALLBACK_BOLT_SIZES`), tried only after every M3-M5 candidate fails, so a root that took an M3-M5 bolt
keeps it. The 2.5 is never loosened.
"""

from pathlib import Path

import pytest

pytest.importorskip("build123d")

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.as_built.closure import size_as_built  # noqa: E402
from src.tools.fabrication.bolt_stock import BOLT_SIZES  # noqa: E402
from src.tools.fabrication.pin_station import bolt_candidates, bolt_stations  # noqa: E402
from tests.reference_designs import CASES  # noqa: E402

RAPTOR_G1_CASES: tuple[str, ...] = ("g1", "g1_vtail")  # refused at WR-01 before the fallback ("model estimate")


@pytest.mark.parametrize("case", RAPTOR_G1_CASES)
def test_the_raptor_g1_references_close_on_their_kit(kit_closure_db: Path, case: str) -> None:
    closed = size_as_built(CASES[case], None, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, kit_closure_db)
    assert closed.sizing.structure_source == "kit", closed.sizing.structure_source


def test_smaller_bolts_are_tried_only_after_every_m3_to_m5_candidate() -> None:
    candidates = bolt_candidates()
    primary = len(BOLT_SIZES) * len(bolt_stations())
    assert {c.size for c in candidates[:primary]} == set(BOLT_SIZES)
    assert [c.size.name for c in candidates[:primary]] == [s.name for s in BOLT_SIZES for _ in bolt_stations()]
    fallback = candidates[primary:]
    assert fallback and all(c.size.diameter_m < BOLT_SIZES[0].diameter_m for c in fallback)


def test_a_refusal_after_the_fallback_pin_rod_says_it_was_tried() -> None:
    """Saved g1 on the Raptor at the tests' fitted pod: no bolt and pin pass, the 2 mm fallback rod included (its kit
    builds only at its balanced station); the refusal says the fallback rod was tried too."""
    from src.tools.fabrication.spar_choice import kit_spar_plan  # noqa: PLC0415
    from src.tools.fabrication.tubes import FALLBACK_PIN_RODS_M, KitUnavailable  # noqa: PLC0415
    from tests.cad_helpers import _fitted_layout  # noqa: PLC0415
    from tests.reference_designs import saved_kit_design  # noqa: PLC0415

    _, sizing, bom = saved_kit_design("g1")
    layout = _fitted_layout(sizing, bom)
    with pytest.raises(KitUnavailable) as caught:
        kit_spar_plan(sizing, layout, load_airfoil(layout.airfoil), DEFAULT_FABRICATION)
    rod_mm = f"{FALLBACK_PIN_RODS_M[0] * 1e3:.0f} mm"
    message = str(caught.value)
    assert message.startswith("WR-01: ") and f"the {rod_mm} fallback pin rod was tried too" in message
