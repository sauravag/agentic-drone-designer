"""Thin-air propeller tables (rebaseline fixes 2, item (s)): the density axis is refined below rho_eq 0.6.
Every original node is kept.

In thin, hot air a propeller's Reynolds numbers sit near the BEMT floor, where CT and CP bend too fast for linear
interpolation in log rho_eq across a 17 % density cell: the 10 x 4.5 in table missed BEMT by 2.29 % at 10 km ISA+40
(the density axis alone carried 1.48 %, tip Mach 1.14 %, J 0.04 %). Splitting each fixed-wing density cell below
rho_eq 0.6 in two (`prop_tables.RHO_REFINE_BELOW`) brings it to 1.31 %. The J axis is still set on the original nodes,
and every original node holds the same values, so a design in denser air (every reference: rho_eq >= 0.85) reads the
same table values as before.
"""

import dataclasses
from typing import Final

import pytest

from src.tools.propulsion import prop_tables as pt
from tests.test_prop_tables import ACCURACY, SCHEMA_CORNER, SMALL_PROP, _sample_envelope

UNREFINED: Final[pt.TableGrid] = dataclasses.replace(pt.FIXED_WING_GRID, refine_below_rho_eq=None) \
    if hasattr(pt.FIXED_WING_GRID, "refine_below_rho_eq") else pt.FIXED_WING_GRID


@pytest.fixture(scope="module")
def small() -> pt.PropellerTable:
    return pt._build_table(*SMALL_PROP)


def test_the_small_table_meets_bemt_at_the_schema_corner(small: pt.PropellerTable) -> None:
    rho, mu, sound = SCHEMA_CORNER
    for rpm, airspeed, point in _sample_envelope(small, SCHEMA_CORNER):
        assert small.thrust_n(rpm, airspeed, rho, mu, sound) == pytest.approx(point.thrust_n, rel=ACCURACY)
        assert small.torque_nm(rpm, airspeed, rho, mu, sound) == pytest.approx(point.torque_nm, rel=ACCURACY)


def test_the_refined_table_keeps_every_original_node_and_its_j_axis(small: pt.PropellerTable) -> None:
    plain = pt._build_table(*SMALL_PROP, grid=UNREFINED)
    assert len(small.rho_eq) > len(plain.rho_eq) and set(plain.rho_eq) <= set(small.rho_eq)
    assert all(x >= pt.RHO_REFINE_BELOW for x, y in zip(small.rho_eq, small.rho_eq[1:]) if (x, y) in
               zip(plain.rho_eq, plain.rho_eq[1:]))  # a cell left whole starts at or above the refinement density
    assert small.j == plain.j and small.tip_mach == plain.tip_mach
    keep = [small.rho_eq.index(x) for x in plain.rho_eq]
    for m in range(len(plain.tip_mach)):
        for k, kk in enumerate(keep):
            assert small.ct[m][kk] == plain.ct[m][k] and small.cp[m][kk] == plain.cp[m][k]
            assert small.j_limit[m][kk] == plain.j_limit[m][k]
