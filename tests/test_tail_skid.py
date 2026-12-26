"""R4 (coordinator, 2026-12-26): the tail skid's load by energy, stopped by a skid with its own give."""
import math

import pytest

from src.tools.fabrication import tail_skid as ts


def test_the_tails_effective_mass_is_the_pitch_inertias_share() -> None:
    """m k^2 / (k^2 + l^2): a 4.2 kg aircraft with k = 0.2 m, 0.95 m from the skid, about 0.18 kg."""
    m, k, arm = 4.2, 0.20, 0.95
    assert ts.tail_kg(m, m * k * k, arm) == pytest.approx(m * k * k / (k * k + arm * arm))


def test_the_push_is_twice_the_energy_over_the_give() -> None:
    skid = ts.tail_skid(4.2, 4.2 * 0.04, 0.95)
    energy = 0.5 * ts.tail_kg(4.2, 4.2 * 0.04, 0.95) * ts.SKID_SINK_MS ** 2
    assert skid.energy_j == pytest.approx(energy)
    assert skid.give_m == pytest.approx(ts.SKID_GIVE_M)
    assert skid.push_n == pytest.approx(2.0 * energy / ts.SKID_GIVE_M)
    assert skid.give_m >= 0.026  # the reviewer's sum for BM-2


def test_the_strip_gives_that_much_holds_and_is_the_lightest() -> None:
    """A cantilever of one carbon strip of the leaves' stock: give P L^3 / (3 E I), stress P L (t/2) / I within the
    leaves' allowable; the lightest that holds, fits and keeps its block within its crush."""
    from src.tools import main_leaf as ml
    skid = ts.tail_skid(4.2, 4.2 * 0.04, 0.95)
    second = skid.wide_m * skid.thick_m ** 3 / 12
    assert skid.push_n * skid.long_m ** 3 / (3 * ml.LEAF_E_PA * second) == pytest.approx(skid.give_m, rel=1e-6)
    stress = skid.push_n * skid.long_m * 0.5 * skid.thick_m / second
    assert stress / ml.LEAF_ALLOW_PA == pytest.approx(skid.ratio) and skid.ratio <= 1.0
    assert skid.long_m <= ts.SKID_MOST_LONG_M
    assert skid.mass_kg == pytest.approx(ml.LEAF_KG_M3 * skid.thick_m * skid.wide_m * (skid.long_m + ts.SKID_GROOVE_M))
    lighter = [b for b in ts._bows(skid.energy_j) if b.mass_kg < skid.mass_kg - 1e-12]
    assert all(not ts.holds(b) for b in lighter)
    assert skid.mass_kg < 0.010  # a steel wire bow was 17 g


def test_the_drag_along_is_friction_not_45_degrees() -> None:
    skid = ts.tail_skid(4.2, 4.2 * 0.04, 0.95)
    assert skid.along_n == pytest.approx(ts.SKID_FRICTION * skid.push_n)
    assert "stand-in" in ts.SKID_FRICTION_BASIS
    for words in ("23.481(a)(2)", "23.497(c)", "23.925(b)", "not a tail-wheel"):
        assert words in ts.SKID_LOAD_BASIS


def test_the_skids_mount_is_checked() -> None:
    skid = ts.tail_skid(4.2, 4.2 * 0.04, 0.95)
    rows = ts.skid_rows(skid, 0.028)
    names = {r[0] for r in rows}
    assert {"the tail skid bent", "the tail skid pressed in its block",
            "glue of the tail skid's block to the boom"} <= names
    assert all(r[1] > 0.0 for r in rows)


def test_a_larger_give_pushes_less_on_a_longer_strip() -> None:
    """Round 3, item 1: the give is a variable of the skid."""
    soft = ts.tail_skid(4.2, 4.2 * 0.04, 0.95, give_m=0.040)
    assert soft.give_m == 0.040 and soft.push_n == pytest.approx(2.0 * soft.energy_j / 0.040)
    assert soft.push_n < ts.tail_skid(4.2, 4.2 * 0.04, 0.95).push_n


def test_the_least_give_that_clears_the_boom_is_taken() -> None:
    """The skid case's checks go as its push, so as 1 / give: the least give is SKID_GIVE_M times the worst ratio, when
    the strip still fits at it; None when it does not."""
    assert ts.searched_give_m(0.9, lambda give: True) == ts.SKID_GIVE_M
    assert ts.searched_give_m(1.25, lambda give: True) == pytest.approx(1.25 * ts.SKID_GIVE_M)
    assert ts.searched_give_m(1.25, lambda give: give < 0.035) is None


def test_a_skid_touch_nothing_holds_is_a_note_to_the_user() -> None:
    words = ts.skid_note(11.4, 42.6, [("BM-2 bent by the boom's slope in it", 1.21)])
    for said in ("11 degrees nose-up", "43 N", "BM-2 bent by the boom's slope in it, 1.21 times", "23.481(a)(2)",
                 "may be damaged"):
        assert said in words
