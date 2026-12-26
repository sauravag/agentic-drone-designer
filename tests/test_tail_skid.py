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


def test_the_wire_gives_that_much_and_holds() -> None:
    """A cantilever of music wire: give P L^3 / (3 E I), stress P L (d/2) / I within the strength over 1.5."""
    skid = ts.tail_skid(4.2, 4.2 * 0.04, 0.95)
    second = math.pi * skid.wire_m ** 4 / 64
    assert skid.push_n * skid.long_m ** 3 / (3 * ts.STEEL_E_PA * second) == pytest.approx(skid.give_m, rel=1e-6)
    stress = skid.push_n * skid.long_m * 0.5 * skid.wire_m / second
    assert stress / ts.SKID_WIRE_ALLOW_PA == pytest.approx(skid.ratio) and skid.ratio <= 1.0
    assert skid.long_m <= ts.SKID_MOST_LONG_M and skid.wire_m in ts.SKID_WIRES_M
    thinner = [d for d in ts.SKID_WIRES_M if d < skid.wire_m]
    assert all(ts._bow(skid.energy_j, d)[2] > 1.0 for d in thinner)  # the thinnest that holds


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
    assert {"the tail skid's wire bent", "the tail skid's wire pressed in its block",
            "glue of the tail skid's block to the boom"} <= names
    assert all(r[1] > 0.0 for r in rows)
