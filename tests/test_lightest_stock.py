"""K-35 (kit-fix Task 6 fix round 2): spar and rod pickers take the lightest passing stock (ties: smaller diameter),
so adding a heavier stock option that passes can never make a design heavier."""

import math

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings, TubeStock
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME
from src.tools.fabrication.tubes import lightest_first, smallest_passing
from src.tools.structures.spar_tube import (
    TailPanelInputs, epp_tail_spar, spar_station_thickness_ratio, tail_spar_mass_kg,
)

S = DEFAULT_FABRICATION
WITHOUT_NEW_RODS = S.model_copy(update={"rods_m": (0.003, 0.004, 0.005)})  # the rod stock before Task 6
PANEL_SEMI_SPAN_M = 0.573  # the G1_EPP_HAND tail panel the Task 6 review probed (27.94 N)
PANEL_ROOT_CHORD_M = 0.25
PANEL_TAPER = 0.6
G1_EPP_TAIL_LOAD_N = 27.94
TAIL_LOADS_N = (5.0, 15.0, G1_EPP_TAIL_LOAD_N, 40.0)
ROOT_MOMENTS_NM = (0.5, 2.0, 5.0, 10.0)
TAIL_DEPTH_M = 0.02
HEAVIER_ROD_M = 0.010


def _panel(load_n: float) -> TailPanelInputs:
    return TailPanelInputs(load_n, PANEL_SEMI_SPAN_M, PANEL_ROOT_CHORD_M, PANEL_TAPER,
                           spar_station_thickness_ratio(TAIL_AIRFOIL_NAME))


def _tail_mass_kg(load_n: float, settings: FabricationSettings) -> float:
    return tail_spar_mass_kg(epp_tail_spar(_panel(load_n), settings), settings)


def test_lightest_first_ranks_by_mass_then_diameter():
    rod6, tube8, tube6 = (TubeStock(od_m=0.006, id_m=0.0), TubeStock(od_m=0.008, id_m=0.006),
                          TubeStock(od_m=0.006, id_m=0.004))
    assert lightest_first((rod6, tube8, tube6)) == [tube6, tube8, rod6]  # 15.7, 22.0, 28.3 mm^2


def test_lightest_first_breaks_a_mass_tie_by_the_smaller_diameter():
    small = TubeStock(od_m=0.005, id_m=0.0)
    large = TubeStock(od_m=0.007, id_m=math.sqrt(0.007**2 - 0.005**2))  # the same section area
    assert lightest_first((large, small)) == [small, large]


@pytest.mark.parametrize("load_n", TAIL_LOADS_N)
def test_new_rods_never_make_the_epp_tail_spar_heavier(load_n: float):
    assert _tail_mass_kg(load_n, S) <= _tail_mass_kg(load_n, WITHOUT_NEW_RODS)


def test_the_g1_epp_tail_panel_keeps_the_8x6_tube():
    root = epp_tail_spar(_panel(G1_EPP_TAIL_LOAD_N), S)[0]
    assert (root.tube.od_m, root.tube.id_m) == (0.008, 0.006)


@pytest.mark.parametrize("moment_nm", ROOT_MOMENTS_NM)
def test_a_heavier_passing_rod_never_makes_the_built_up_tail_spar_heavier(moment_nm: float):
    heavier = S.model_copy(update={"rods_m": (*S.rods_m, HEAVIER_ROD_M)})
    before = smallest_passing(((moment_nm, 0.0),), TAIL_DEPTH_M, S)
    after = smallest_passing(((moment_nm, 0.0),), TAIL_DEPTH_M, heavier)
    assert after.area_m2 <= before.area_m2
