"""EPP sizing speed (final review F1) without changing its physics.

The speed-ups (a vectorised torque integral reused across stations, a vectorised pad crush integral, memoised spar and
block selections on frozen inputs) must leave the EPP hand-launch reference design exactly as it was sized before them:
the same tubes and block sizes, the same masses within float noise. The baseline numbers below were recorded on the
branch before the change (a2cc1bf) and re-baselined 2026-12-02 (electrical phase 2: named avionics replace the
avionics allowance and the systems-fraction wiring share; docs/superpowers/plans/
2026-12-01-electrical-rebaseline-notes.md), then again 2026-12-02 for the final-review fixes (2.894 -> 3.015 kg: the
regulated rails of ruling F-1 and the analog power module of ruling F-2; same notes file), then again 2026-12-03 for
kit-fix Step 1 (3.015 -> 3.547 kg: the NextVision Raptor booked at its 0.64 kg datasheet mass instead of the edited
0.5 kg, and the rounded 4S4P pack booked in sizing; docs/superpowers/plans/2026-12-02-kit-fix-rebaseline-notes.md).
Later-queue Task 13 (2026-12-10) swapped the example's payload to the NightHawk2-UZ; these pins stay on the Raptor
mission (`tests.reference_designs.RAPTOR_EPP_HAND`), unchanged.
"""

import time
from typing import Final, Optional

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.sizing import epp_mass
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.sizing.pod_record import sized_pod
from src.tools.structures import foam_impact, spar_tube
from src.ui.examples import G1_HAND_LAUNCH
from tests.reference_designs import RAPTOR_EPP_HAND, RAPTOR_EPP_PUSHER_RATING_MS, rated
from tests.round_pods import size_on_a_round_pod

FLOAT_NOISE_REL: Final[float] = 1e-9
# Step 1 re-baseline (kit-fix spec §5.1): every value below moved with the heavier design (module docstring).
# K-26 sourced belly sink (2026-12-03, Task 5 fix round 1, ruling K-29): the belly sink rose from 1.5 m/s
# (unsourced) to 2.1336 m/s (14 CFR 23.473(d) floor), so the pad steps up 17.5 -> 22.5 mm and the deeper pad line
# lets a 40 mm nose pass (was 45 mm); the heavier foam_blocks (77.2 -> 85.3 g) moves MTOW 3.5467 -> 3.5632 kg and the
# rest below (docs/superpowers/plans/2026-12-02-kit-fix-rebaseline-notes.md, "Step 2 interim").
# Task 6 fix round 2 (ruling K-35): pickers take the lightest passing stock, so the new 6 and 8 mm rods no longer
# displace the 8x6 mm tail tube (round 1 had MTOW 3.5872 kg on a 6 mm rod); every value is back to K-26's.
# Gust-flutter Task 17 re-baseline (notes, Re-baseline record, group (b)): under the full V_C wing gust (Task 6) the
# Raptor EPP pusher does not size; it is sized at its 10.1 m/s gust rating (decision A), and the values below are that
# design's (task17-logs/b-epp-performance-probe.log): the rated V_C gust loads the spar (root torque at the gust q) and
# Task 7's gust-sized tail spars grow the tail (K-35 values before: MTOW 3.5632 kg, root torque 1.389 N·m).
# Re-pinned 2026-12-29 (Task 17b), each move found by sizing this design at the commits between (Mac venv):
# environment (this venv sizes 3.5335 kg already at the commit that pinned 3.6115 kg, 2ce5258f), battery model
# (-> 3.4855 kg, the sourced cells and packs, 7eed09bb..ce70c11a), gust cap (cbee9ada: the spar's gust loads),
# balance estimate (-> 3.4713 kg, 8363855b: the CG
# placed ahead of AeroSandbox's neutral point). Was 3.6115 kg, root 18x16 to 728.7 mm, torque 2.625 N·m.
BASELINE_MTOW_KG: Final[float] = 3.4712704352027783  # rated 10.1 m/s
BASELINE_BREAKDOWN_KG: Final[dict[str, float]] = {  # rated 10.1 m/s
    "wing": 0.6695364860085373, "tail": 0.31887161569469674, "foam_blocks": 0.08411448398760331,
    "fuselage": 0.23505462311871436, "tail_boom": 0.05396908009193825,
}
# (OD, ID, y_start, y_end) of each wing spar member, the socket (OD, ID), and the spar's root torque, mass,
# tip deflection and reversal speed (rated 10.1 m/s)
BASELINE_SEGMENTS: Final[tuple[tuple[float, float, float, float], ...]] = (
    (0.018, 0.016, 0.0515143355045066, 0.6379525867790568),
    (0.016, 0.014, 0.6379525867790568, 0.8344142450027066),
    (0.014, 0.012, 0.8344142450027066, 1.030875903226356),
    (0.012, 0.010, 1.030875903226356, 1.2273375614500057),
    (0.010, 0.008, 1.2273375614500057, 1.40933844741537),
)
BASELINE_SOCKET: Final[tuple[float, float]] = (0.020, 0.018)
BASELINE_ROOT_TORQUE_NM: Final[float] = 2.384258223863778  # rated 10.1 m/s: the gust's q and lift
BASELINE_SPAR_MASS_KG: Final[float] = 0.23178398153480195  # rated 10.1 m/s
BASELINE_TIP_DEFLECTION_M: Final[float] = 0.03058353267976986  # rated 10.1 m/s
BASELINE_REVERSAL_MS: Final[float] = 30.907077026532715  # rated 10.1 m/s
BASELINE_PAD_M: Final[float] = 0.0225  # K-26 sourced belly sink
BASELINE_NOSE_M: Final[float] = 0.040  # K-26 sourced belly sink
# Timing guard: EPP sizing within this multiple of the built-up equivalent, plus a constant for machine jitter.
# 3 -> 6 (coordinator's ruling, rebaseline fixes 2): the bus closure, the one-string-fewer step and the in-loop balance
# re-size both designs, and each EPP evaluation selects a foam-wing spar (about 1.5 ms over 2 200 distinct wings).
# Every exact saving was taken (EPP 8.1 -> 7.1 s CPU against built-up 1.33 s); the rest moves results and waits for the
# after-merge speed task.
EPP_TIME_RATIO_MAX: Final[float] = 6.0
EPP_TIME_SLACK_S: Final[float] = 1.0


@pytest.fixture(scope="module")
def epp_sized() -> SizingOutput:
    # Gust-flutter Task 17: the Raptor EPP pusher sizes at its gust rating only (Task 6 decision A; reference_designs).
    # On the round pod it had when these were pinned: since 2026-12-31 a hand-launched EPP pusher is flat (Task 1 of the
    # hand-launched flat pod plan; flat, it sizes to 2.727 kg), and these pins hold the speed-ups' physics, not the pod
    return size_on_a_round_pod(RAPTOR_EPP_HAND, rated(RAPTOR_EPP_PUSHER_RATING_MS))


def _wing_spar(s: SizingOutput) -> spar_tube.WingSpar:
    wing = epp_mass.wing_spar_inputs(s.mtow_kg, s.wing_area_m2, s.wingspan_m, s.aspect_ratio, sized_pod(s),
                                     s.v_cruise_ms, s.airfoil, v_stall_ms=s.v_stall_ms, v_loiter_ms=s.v_loiter_ms,
                                     gust_rating_ms=s.gust_rating_ms)  # Task 17: the rated design's spar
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
    pad = foam_impact.sizing_pad_thickness_m(s.mtow_kg, sized_pod(s), pad_end,
                                             epp_mass.BELLY_PAD_MIN_THICKNESS_M, epp_mass.BLOCK_CRUSH_ALLOW_PA)
    assert pad == pytest.approx(BASELINE_PAD_M)
    nose = foam_impact.sizing_nose_length_m(s.mtow_kg, s.v_stall_takeoff_ms or s.v_stall_ms, sized_pod(s),
                                            pad, True, epp_mass.NOSE_BLOCK_MIN_LENGTH_M,
                                            epp_mass.BLOCK_CRUSH_ALLOW_PA)
    assert nose == pytest.approx(BASELINE_NOSE_M)


def _clear_epp_caches() -> None:
    spar_tube.clear_wing_spar_caches()  # the selections and every memo they read (fixes 2, review M8, N7)
    foam_impact.sizing_pad_thickness_m.cache_clear()


def _timed_sizing(req: OperationalRequirements, knobs: Optional[dict[str, float]] = None) -> float:
    """CPU seconds, not wall-clock: a loaded host stretches wall time unevenly between the two runs."""
    start = time.process_time()
    size_aircraft(req, knobs)
    return time.process_time() - start


def test_epp_sizing_is_within_a_small_multiple_of_built_up_sizing() -> None:
    size_aircraft(G1_HAND_LAUNCH)  # warm the shared tables and airfoil caches first
    built_up_s = _timed_sizing(G1_HAND_LAUNCH)
    _clear_epp_caches()  # time the EPP selections cold, not from a previous test's memo
    epp_s = _timed_sizing(RAPTOR_EPP_HAND, rated(RAPTOR_EPP_PUSHER_RATING_MS))
    assert epp_s < EPP_TIME_RATIO_MAX * built_up_s + EPP_TIME_SLACK_S, (epp_s, built_up_s)
