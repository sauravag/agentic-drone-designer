"""EPP sizing time (rebaseline fixes 2, item (e)): one wing's spar selection works each span station out once.

Sizing selects the EPP wing spar (`spar_tube.epp_wing_spar`) for every distinct MTOW it evaluates (about 2 200 per
sizing of the Raptor EPP pusher), and each selection builds every root candidate (about four). The candidates walk the
same span stations and the stiffness check reads the chord at the same strips, so both are memoised per wing:
exact (the same function of the station on fixed inputs), so the selection is unchanged.
"""

from collections import Counter
from typing import Final

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.structures import spar_tube

# A wing g1_epp_hand's sizing selects a spar for (captured from its plain sizing at its 9.0 m/s gust rating)
WING: Final[spar_tube.WingSparInputs] = spar_tube.WingSparInputs(
    mtow_kg=2.0669078187378176, semi_span_m=1.0888237746867753, joint_y_m=0.043338344904352746,
    root_chord_m=0.24196083881928343, aspect_ratio=12.0, v_cruise_ms=18.0, spar_thickness_ratio=0.09162093083582243,
    flight_q_pa=170.1387716510712, airfoil_name="sd7037", cl_max=1.205881260732153, taper_ratio=0.5,
    root_thickness_scale=1.0, gust_rating_ms=9.0, altitude_m=500.0, pod_width_m=0.10008562038704362)


def _select(wing: spar_tube.WingSparInputs) -> spar_tube.WingSpar:
    spar_tube.clear_wing_spar_caches()
    return spar_tube.epp_wing_spar(wing, DEFAULT_FABRICATION)


def test_each_station_load_is_worked_out_once_per_wing(monkeypatch: pytest.MonkeyPatch) -> None:
    stations: Counter[float] = Counter()
    real = spar_tube.load_cases

    def counted(*args: object, **kwargs: object) -> tuple:
        stations[args[2]] += 1  # (mtow, semi-span, y, ...)
        return real(*args, **kwargs)
    monkeypatch.setattr(spar_tube, "load_cases", counted)
    spar = _select(WING)
    assert len(spar.plan.segments) > 1  # the roots step down through the foam: several stations are queried
    assert stations and max(stations.values()) == 1, stations.most_common(3)


def test_the_selection_is_repeatable_and_its_mass_is_its_plan() -> None:
    spar = _select(WING)
    assert repr(_select(WING)) == repr(spar)
    assert spar.mass_kg(DEFAULT_FABRICATION) == spar_tube.wing_spar_mass_kg(spar.plan, DEFAULT_FABRICATION)


def test_the_stiffness_check_reads_a_wing_s_strip_chords_once() -> None:
    from src.schemas.fabrication import DEFAULT_FABRICATION as settings
    from src.tools.fabrication import wing_stiffness as stiffness
    plan = _select(WING).plan
    reads: list[float] = []

    def chord_at(y_m: float) -> float:  # a function of its own, so no other test's memo holds it
        reads.append(y_m)
        return WING.chord_at(y_m)
    first, again = (stiffness.wing_stiffness(plan, None, None, WING.mtow_kg, WING.semi_span_m, chord_at,
                                             WING.aspect_ratio, WING.v_cruise_ms, settings) for _ in range(2))
    assert len(reads) == stiffness.STIFFNESS_INTEGRATION_STEPS  # the second root reads the first one's chords
    assert repr(again) == repr(first)


def test_the_cache_helper_empties_every_memo_the_selection_reads() -> None:
    """Review round 2 N7: `clear_wing_spar_caches` leaves no memo of the selection warm, the strip moments among them."""
    from src.tools.fabrication import wing_stiffness as stiffness
    _select(WING)
    spar_tube.clear_wing_spar_caches()
    for memo in (spar_tube.epp_wing_spar, spar_tube._wing_basis, spar_tube.wing_flutter_panel,
                 stiffness.strip_moments_nm, stiffness._memoised_strip_chords):
        assert memo.cache_info().currsize == 0, memo
