"""The user's decision for a V-tail (2026-12-26): "On a V tail, the propeller should be a folding propeller, and even if
it breaks on landing, I don't care." A V-tail is a pusher that never takes off from a runway ("No wheels"): a
hand-launched one is belly-landed and folds by the hand launch's rule. Task 13h dropped the runway V-tail's case."""
from src.tools.sizing.propulsion_loop import VTAIL_FOLDING_BASIS, needs_folding_prop


def test_a_belly_landed_v_tail_folds_its_propeller_and_a_runway_tractor_does_not() -> None:
    assert needs_folding_prop(True) and not needs_folding_prop(False)
    assert "I don't care" in VTAIL_FOLDING_BASIS and "catalog_variants" in VTAIL_FOLDING_BASIS
    assert "departs from 23.925(b)" in VTAIL_FOLDING_BASIS and "No wheels" in VTAIL_FOLDING_BASIS
