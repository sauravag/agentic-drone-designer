"""Kit-fix Task 17 (Step 3): the references that built a kit at Step 2 close on their own kit.

For each of them, the host closure (`size_as_built`) labels the sizing as kit-built, and the converged sizing's kit
items equal `kit_ledger` of the default-station kit built from that very state, within `BUILT_LOOP_TOL` of MTOW.

Before the later queue, g1 (and g1_epp_hand on the Raptor) had no self-consistent kit state (rulings K-57, K-64,
K-65) and were labelled `CYCLE_RESOLVED_KIT_SOURCE`. Since Task 7 (K-36) g1 settles on its kit, and since Tasks 12-13
g1_epp_hand does too, so no live reference is cycle-resolved any more; resolve_cycle's rules are pinned on synthetic
states in tests/test_as_built_closure.py.
"""

from pathlib import Path
from typing import Final, Optional

import pytest

pytest.importorskip("build123d")

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.schemas.knobs import ROOT_THICKNESS_SCALE_KEY  # noqa: E402
from src.tools.as_built.closure import (BUILT_LOOP_TOL, KIT_SOURCE, MODEL_KEYS, ClosedDesign,  # noqa: E402
                                        size_as_built)
from src.tools.as_built.ledger import kit_ledger  # noqa: E402
from src.tools.fabrication.closure_kit import flat_closure_kit  # noqa: E402
from tests.reference_designs import CASES  # noqa: E402

# The references whose kit built at the Step 2 re-baseline (notes, "Step 2", the seven references).
# Later-queue Tasks 12-13 (rulings L-13, L-14): g1_epp_hand, on the NightHawk2-UZ and sized first on the kit-structure
# model, settles on its own kit (11 passes); it was cycle-resolved on the Raptor.
# Task 7 (K-36, rulings L-2/L-8): g1 settles on its kit in 4 passes (was cycle-resolved), so it joins the settled cases.
# Gust-flutter Task 17: g1_hand (at its AR 9.07 lever end, notes Task 7/10) and g1_epp_hand (at its 9.0 m/s gust
# rating) close cycle-resolved under the gust cases, so neither is a settled reference any more (their closures are
# pinned by test_tail_gust_cases.test_g1_hand_resolves_its_kit_cycle_to_pass_one and
# test_as_built_closure.test_epp_hand_resolves_to_its_kit_at_its_gust_rating).
# Master merge: g1 on the NextVision Raptor (payload placement Task 11c) closes cycle-resolved at its x1.06 lever end
# (no kit at the default knobs), so it is not a settled reference either (its closure is pinned by
# test_as_built_closure.test_g1_settles_on_its_kit; merge-logs/probe-refs.log).
# Pod and boom plan, Task 13a: on its flat pod g1 settles on its own kit at last. g1_vtail takes turns between two packs of
# two cells in series and closes cycle-resolved (the plan's notes), so it is no settled reference until that is cured.
SETTLED_KIT_CASES: Final[tuple[str, ...]] = ("g1",)
# Gust-flutter Task 17: under the V_C wing gust (Task 6) g1 builds no kit at the default knobs and g1_vtail resolves
# a kit/no-kit cycle; each settles on its own kit at root x1.06, g1's lever end (task6-logs/lever-walk-g1.log).
SETTLED_KNOBS: Final[dict[str, dict[str, float]]] = {
    "g1": {ROOT_THICKNESS_SCALE_KEY: 1.06}, "g1_vtail": {ROOT_THICKNESS_SCALE_KEY: 1.06}}


@pytest.fixture(scope="module")
def db(kit_closure_db: Path) -> Path:
    """The session catalogue (conftest): the pod-density guard closes g1_epp_hand on it too (review M5)."""
    return kit_closure_db


def _closed(case: str, db: Path) -> ClosedDesign:
    knobs: Optional[dict[str, float]] = SETTLED_KNOBS.get(case)
    return size_as_built(CASES[case], knobs, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, db)


def _rebuilt_ledger(closed: ClosedDesign) -> dict[str, float]:
    """`kit_ledger` of the default-station kit built from the closed state, on the closure's frozen pod anchor."""
    sizing = closed.sizing
    kit = flat_closure_kit(sizing, closed.bom, DEFAULT_FABRICATION, sizing.kit_pod_anchor_m).kit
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

