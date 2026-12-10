"""Kit-fix Task 17 (Step 3): the references that built a kit at Step 2 close on their own kit.

For each of them, the host closure (`size_as_built`) labels the sizing as kit-built, and the converged sizing's kit
items equal `kit_ledger` of the default-station kit built from that very state, within `BUILT_LOOP_TOL` of MTOW.

g1 (and g1_epp_hand on the Raptor, before later-queue Task 13) have no self-consistent kit state (rulings K-57, K-64, K-65): their sizing is the model's and is
labelled `CYCLE_RESOLVED_KIT_SOURCE`. For them the test checks the label, that the reported ledger is the kit built at
the resolved state, and that the gap is stated in the cycle note; their sizing breakdown is not the kit's, by design.
"""

from pathlib import Path
from typing import Final

import pytest

pytest.importorskip("build123d")

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.tools.as_built.closure import (BUILT_LOOP_TOL, CYCLE_RESOLVED_KIT_SOURCE, KIT_SOURCE,  # noqa: E402
                                        MODEL_KEYS, ClosedDesign, size_as_built)
from src.tools.as_built.ledger import kit_ledger  # noqa: E402
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.fabrication.kit_gate import default_station_kit  # noqa: E402
from src.tools.fabrication.kit_pod import kit_fuselage_diameter_m  # noqa: E402
from tests.reference_designs import CASES  # noqa: E402

# The references whose kit built at the Step 2 re-baseline (notes, "Step 2", the seven references).
# Later-queue Tasks 12-13 (rulings L-13, L-14): g1_epp_hand, on the NightHawk2-UZ and sized first on the kit-structure
# model, settles on its own kit (11 passes); it was cycle-resolved on the Raptor.
SETTLED_KIT_CASES: Final[tuple[str, ...]] = ("g1_vtail", "g1_hand", "g1_epp_hand")
CYCLE_RESOLVED_CASES: Final[tuple[str, ...]] = ("g1",)
CYCLE_NOTE_MARK: Final[str] = "cycle resolved to the kit"


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seed_database(tmp_path_factory.mktemp("db") / "catalog.db")


def _closed(case: str, db: Path) -> ClosedDesign:
    return size_as_built(CASES[case], None, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, db)


def _rebuilt_ledger(closed: ClosedDesign) -> dict[str, float]:
    """`kit_ledger` of the default-station kit built from the closed state, on the closure's frozen pod anchor."""
    sizing = closed.sizing
    diameter = kit_fuselage_diameter_m(sizing, closed.bom, DEFAULT_FABRICATION, anchor_m=sizing.kit_pod_anchor_m)
    kit = default_station_kit(sizing, closed.bom, diameter, DEFAULT_FABRICATION)
    ledger = kit_ledger(kit, sizing.empty_mass_breakdown["landing_gear"], sizing.estimated_wiring_kg,
                        DEFAULT_FABRICATION)
    return {key: mass for key, mass in ledger.items() if key not in MODEL_KEYS}


def _assert_kit_keys_match(booked: dict[str, float], rebuilt: dict[str, float], mtow_kg: float) -> None:
    tolerance = BUILT_LOOP_TOL * mtow_kg
    assert set(rebuilt) <= set(booked)
    for key, mass in rebuilt.items():
        assert booked[key] == pytest.approx(mass, abs=tolerance), key


@pytest.mark.parametrize("case", SETTLED_KIT_CASES)
def test_a_settled_reference_is_sized_on_its_own_kit(case: str, db: Path) -> None:
    closed = _closed(case, db)

    rebuilt = _rebuilt_ledger(closed)

    assert closed.sizing.structure_source == KIT_SOURCE
    _assert_kit_keys_match(dict(closed.sizing.empty_mass_breakdown), rebuilt, closed.sizing.mtow_kg)


@pytest.mark.parametrize("case", CYCLE_RESOLVED_CASES)
def test_a_cycle_resolved_reference_reports_the_kit_of_its_resolved_state(case: str, db: Path) -> None:
    closed = _closed(case, db)

    rebuilt = _rebuilt_ledger(closed)

    assert closed.sizing.structure_source == CYCLE_RESOLVED_KIT_SOURCE
    assert closed.built is not None
    _assert_kit_keys_match(dict(closed.built.items), rebuilt, closed.sizing.mtow_kg)
    assert any(CYCLE_NOTE_MARK in note for note in closed.warning_notes)
