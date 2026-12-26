"""The user's decision for a V-tail on wheels (2026-12-26): "On a V tail, the propeller should be a folding propeller,
and even if it breaks on landing, I don't care." A landing strike breaks a spare; a take-off strike is a failed
take-off, so the running disc still clears the ground standing and through the rotation."""
import pytest

from src.tools.sizing.layouts import layout_spec
from src.tools.sizing.propulsion_loop import VTAIL_FOLDING_BASIS, needs_folding_prop


def test_a_runway_v_tail_folds_its_propeller() -> None:
    vtail, plain = layout_spec("single_boom_vtail_pusher"), layout_spec("pod_boom_tractor")
    assert needs_folding_prop(vtail, "runway", False) and not needs_folding_prop(plain, "runway", False)
    assert needs_folding_prop(plain, "hand", True) and not needs_folding_prop(vtail, "vertical", False)
    assert "I don't care" in VTAIL_FOLDING_BASIS and "catalog_variants" in VTAIL_FOLDING_BASIS
    assert "departs from 23.925(b)" in VTAIL_FOLDING_BASIS and "take-off" in VTAIL_FOLDING_BASIS


def test_the_landing_on_a_v_tail_does_not_keep_the_propeller_off_the_ground() -> None:
    """The landing attitude counts the boom's end; take-off still counts the propeller."""
    pytest.importorskip("build123d")
    from tests.test_nose_mount import packed
    p = packed("g1_vtail")
    strike = p.kit.boom.strike
    assert strike.what == "the propeller"  # standing, the take-off rotation's figure
    boom = p.layout.tail_boom
    gear = p.result.gear
    main = next(c for c in gear.contacts if not c.steerable)
    import math
    by_hand = math.degrees(math.atan2(boom.z_m - 0.5 * boom.diameter_m - main.z_m - strike.give_m,
                                      boom.x_end_m - main.x_m))
    assert strike.bent_deg == pytest.approx(by_hand, abs=0.3)
    said = " ".join(p.kit.notes)
    assert "the propeller is a consumable" in said
    assert any(e.label == "spare propellers" for e in p.kit.extras)
