"""EPP sizing speed (final review F1) without changing its physics.

The speed-ups (a vectorised torque integral reused across stations, a vectorised pad crush integral, memoised spar and
block selections on frozen inputs) must leave the G1_EPP_HAND reference design exactly as it was sized before them:
the same tubes and block sizes, the same masses within float noise. The baseline numbers below were recorded on the
branch before the change (a2cc1bf) and re-baselined 2026-12-02 (electrical phase 2: named avionics replace the
avionics allowance and the systems-fraction wiring share; docs/superpowers/plans/
2026-12-01-electrical-rebaseline-notes.md), then again 2026-12-02 for the final-review fixes (2.894 -> 3.015 kg: the
regulated rails of ruling F-1 and the analog power module of ruling F-2; same notes file).
"""

import time
from typing import Final

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.fabrication import wing_stiffness
from src.tools.sizing import epp_mass
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.structures import foam_impact, spar_tube
from src.ui.examples import G1_EPP_HAND, G1_HAND_LAUNCH

FLOAT_NOISE_REL: Final[float] = 1e-9
BASELINE_MTOW_KG: Final[float] = 3.015414125070738
BASELINE_BREAKDOWN_KG: Final[dict[str, float]] = {
    "wing": 0.5617935688014363, "tail": 0.239149423708639, "foam_blocks": 0.07148061836593232,
    "fuselage": 0.21380330178555051, "tail_boom": 0.04859568597360052,
}
# (OD, ID, y_start, y_end) of each wing spar member, the socket (OD, ID), and the spar's root torque, mass,
# tip deflection and reversal speed
BASELINE_SEGMENTS: Final[tuple[tuple[float, float, float, float], ...]] = (
    (0.016, 0.014, 0.04915272583586336, 0.6756852653775878),
    (0.014, 0.012, 0.6756852653775878, 0.8721469236012377),
    (0.012, 0.010, 0.8721469236012377, 1.0686085818248872),
    (0.010, 0.008, 1.0686085818248872, 1.2650702400485372),
    (0.008, 0.006, 1.2650702400485372, 1.329973957602811),
)
BASELINE_SOCKET: Final[tuple[float, float]] = (0.018, 0.016)
BASELINE_ROOT_TORQUE_NM: Final[float] = 1.0812798252996902
BASELINE_SPAR_MASS_KG: Final[float] = 0.19390850892262182
BASELINE_TIP_DEFLECTION_M: Final[float] = 0.03179368182832763
BASELINE_REVERSAL_MS: Final[float] = 29.583791955646063
BASELINE_PAD_M: Final[float] = 0.020
BASELINE_NOSE_M: Final[float] = 0.040
# Timing guard: EPP sizing within this multiple of the built-up equivalent, plus a constant for machine jitter
EPP_TIME_RATIO_MAX: Final[float] = 3.0
EPP_TIME_SLACK_S: Final[float] = 1.0


@pytest.fixture(scope="module")
def epp_sized() -> SizingOutput:
    return size_aircraft(G1_EPP_HAND)


def _wing_spar(s: SizingOutput) -> spar_tube.WingSpar:
    wing = epp_mass.wing_spar_inputs(s.mtow_kg, s.wing_area_m2, s.wingspan_m, s.aspect_ratio, s.fuselage_diameter_m,
                                     s.v_cruise_ms, s.airfoil, v_stall_ms=s.v_stall_ms, v_loiter_ms=s.v_loiter_ms)
    return spar_tube.epp_wing_spar(wing, DEFAULT_FABRICATION)


def test_g1_epp_hand_mtow_and_structure_masses_are_unchanged(epp_sized: SizingOutput) -> None:
    assert epp_sized.mtow_kg == pytest.approx(BASELINE_MTOW_KG, rel=FLOAT_NOISE_REL)
    for item, mass in BASELINE_BREAKDOWN_KG.items():
        assert epp_sized.empty_mass_breakdown[item] == pytest.approx(mass, rel=FLOAT_NOISE_REL), item


def test_g1_epp_hand_wing_spar_tubes_are_unchanged(epp_sized: SizingOutput) -> None:
    spar = _wing_spar(epp_sized)
    got = tuple((g.tube.od_m, g.tube.id_m, g.y_start_m, g.y_end_m) for g in spar.plan.segments)
    assert [(od, i) for od, i, _, _ in got] == [(od, i) for od, i, _, _ in BASELINE_SEGMENTS]
    assert [y for *_, y in got] == pytest.approx([y for *_, y in BASELINE_SEGMENTS], rel=FLOAT_NOISE_REL)
    assert (spar.plan.socket.od_m, spar.plan.socket.id_m) == BASELINE_SOCKET
    assert spar.root_torque_nm == pytest.approx(BASELINE_ROOT_TORQUE_NM, rel=FLOAT_NOISE_REL)
    assert spar.mass_kg(DEFAULT_FABRICATION) == pytest.approx(BASELINE_SPAR_MASS_KG, rel=FLOAT_NOISE_REL)
    assert spar.stiffness.tip_deflection_m == pytest.approx(BASELINE_TIP_DEFLECTION_M, rel=FLOAT_NOISE_REL)
    assert spar.stiffness.reversal_speed_ms == pytest.approx(BASELINE_REVERSAL_MS, rel=FLOAT_NOISE_REL)


def test_g1_epp_hand_block_sizes_are_unchanged(epp_sized: SizingOutput) -> None:
    s = epp_sized
    pad_end = epp_mass.sizing_pad_end_m(s.fuselage_length_m, s.wing_area_m2, s.wingspan_m)
    pad = foam_impact.sizing_pad_thickness_m(s.mtow_kg, s.fuselage_length_m, s.fuselage_diameter_m, pad_end,
                                             epp_mass.BELLY_PAD_MIN_THICKNESS_M, epp_mass.BLOCK_CRUSH_ALLOW_PA)
    assert pad == pytest.approx(BASELINE_PAD_M)
    nose = foam_impact.sizing_nose_length_m(s.mtow_kg, s.v_stall_takeoff_ms or s.v_stall_ms, s.fuselage_diameter_m,
                                            pad, True, epp_mass.NOSE_BLOCK_MIN_LENGTH_M,
                                            epp_mass.BLOCK_CRUSH_ALLOW_PA)
    assert nose == pytest.approx(BASELINE_NOSE_M)


def _clear_epp_caches() -> None:
    spar_tube.epp_wing_spar.cache_clear()
    foam_impact.sizing_pad_thickness_m.cache_clear()
    wing_stiffness.strip_moments_nm.cache_clear()


def _timed_sizing(req: OperationalRequirements) -> float:
    start = time.perf_counter()
    size_aircraft(req)
    return time.perf_counter() - start


def test_epp_sizing_is_within_a_small_multiple_of_built_up_sizing() -> None:
    size_aircraft(G1_HAND_LAUNCH)  # warm the shared tables and airfoil caches first
    built_up_s = _timed_sizing(G1_HAND_LAUNCH)
    _clear_epp_caches()  # time the EPP selections cold, not from a previous test's memo
    epp_s = _timed_sizing(G1_EPP_HAND)
    assert epp_s < EPP_TIME_RATIO_MAX * built_up_s + EPP_TIME_SLACK_S, (epp_s, built_up_s)
