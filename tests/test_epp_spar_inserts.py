"""Task 6c: the EPP wing spar falls back to bonded inserts or a bonded sleeve, and reports its insertion.

Decision 2026-12-17 (user, option A): an EPP root that needs more than its plain tube may be a continuous tube from
the centreline through the old step, with the deeper tube bonded over its root as a sleeve. Credit, development and
bond follow the insert rules; the sleeve must end where the foam still admits it; outboard, the continuous tube
carries alone and is checked like any member start. No R18 overlap at the old step.

The wing is g1_epp_hand's (`epp_kit.kit_wing_spar_inputs` of the sized example) at the kit pod's joint the Task 6
report measured under the gust closure: 55 mm from skin to centreline. The overload is set by n_limit, scaled from
the plain 18x16 ratio at n_limit 4 (close to linear here: the flight torque is fixed by the wing inputs). The spec
gives g1_epp_hand x1.425 on 18x16 under the gusts.
"""

import dataclasses
from typing import Callable, Final

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.fabrication.epp_kit import kit_wing_spar_inputs
from src.tools.fabrication.spar_insert_plan import WingCapacityRefusal, sleeved_members
from src.tools.fabrication.spar_inserts import SparInsert, bonded_section, development_length_m
from src.tools.fabrication.tubes import (NOMINAL_PIN, RATIO_EPS, LoadCase, SparPlan, SparSegment, depth_limit_m,
                                         load_cases, tube_ratio)
from src.tools.sizing.errors import SparTubeError
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.structures import spar_tube
from src.tools.structures.spar_tube import (TIGHT_INSERTION_FACTOR, WingSpar, WingSparInputs, epp_wing_spar,
                                            foam_depth_at, wing_spar_mass_kg)
from src.ui.examples import G1_EPP_HAND

SETTINGS: Final[FabricationSettings] = DEFAULT_FABRICATION
KIT_JOINT_M: Final[float] = 0.055  # Task 6 report: g1_epp_hand's kit pod joint under the gust closure
EPP_GUST_NEED: Final[float] = 1.425  # spec addendum, "Why": g1_epp_hand's need on 18x16 under the gusts
BRIEF_OVERLOAD: Final[float] = 1.15  # the plan's Task 6c OVER_EPP
SLEEVE_OVERLOAD: Final[float] = 1.02  # probed (task6c-logs/probe-sleeve.log): the 16 mm sleeve builds here
PAST_EVERY_STACK: Final[float] = 1.5  # the overload over what 18x16 with two flush inserts carries
N_LIMIT_DEFAULT: Final[float] = SETTINGS.n_limit
JUST_INBOARD_M: Final[float] = 1e-3


def T(od_mm: int, id_mm: int) -> TubeStock:  # noqa: N802 (the brief's name)
    return TubeStock(od_m=od_mm / 1e3, id_m=id_mm / 1e3)


@pytest.fixture(scope="module")
def sized() -> SizingOutput:
    return size_aircraft(G1_EPP_HAND)


@pytest.fixture(scope="module")
def wing(sized: SizingOutput) -> WingSparInputs:
    return dataclasses.replace(kit_wing_spar_inputs(sized, SETTINGS), joint_y_m=KIT_JOINT_M)


def _cases(wing: WingSparInputs, settings: FabricationSettings) -> Callable[[float], tuple[LoadCase, ...]]:
    torsion = spar_tube._wing_torsion(wing, settings)
    return lambda y: load_cases(wing.mtow_kg, wing.semi_span_m, y, None, torsion, settings)


def _depth(wing: WingSparInputs) -> Callable[[float], float]:
    return foam_depth_at(wing.spar_thickness_ratio, wing.chord_at, SETTINGS)


def _overload(wing: WingSparInputs, factor: float, tube: TubeStock = T(18, 16)) -> FabricationSettings:
    """Settings whose n_limit takes `tube` to `factor` x its capacity at the joint."""
    ratio = tube_ratio(tube, _cases(wing, SETTINGS)(wing.joint_y_m), SETTINGS)
    return SETTINGS.model_copy(update={"n_limit": N_LIMIT_DEFAULT * factor / ratio})


def _passes(tube: TubeStock, cases: tuple[LoadCase, ...], settings: FabricationSettings) -> bool:
    return tube_ratio(tube, cases, settings) <= 1.0 + RATIO_EPS


def _sleeve(wing: WingSparInputs, root: TubeStock, settings: FabricationSettings) -> tuple[SparSegment, ...]:
    return sleeved_members(root, wing.joint_y_m, wing.semi_span_m, _depth(wing), _cases(wing, settings), settings)


# ------------------------------------------------------------------------------------- unchanged ---
def test_epp_without_overload_is_unchanged(wing: WingSparInputs) -> None:
    spar = epp_wing_spar(wing, SETTINGS, insertion=True)
    assert not any(segment.inserts or segment.sleeved for segment in spar.plan.segments)
    assert spar.insertion_note(SETTINGS) is None and spar.insert_notes(SETTINGS) == ()
    # HEAD's plain selection for this wing (probed before Task 6c): the 14 mm root telescoping to a 6 mm tip
    assert [s.tube for s in spar.plan.segments] == [T(14, 12), T(12, 10), T(10, 8), T(8, 6), T(6, 4)]
    assert spar.plan.socket == T(16, 14)


# ---------------------------------------------------------------------------------------- sleeve ---
def test_sleeve_runs_the_next_tube_through_and_credits_it_like_an_insert(wing: WingSparInputs) -> None:
    settings = _overload(wing, SLEEVE_OVERLOAD)
    cases = _cases(wing, settings)
    sleeve, continuous, *_ = _sleeve(wing, T(16, 14), settings)
    (inner,) = sleeve.inserts
    assert (sleeve.tube, sleeve.sleeved, inner.tube, continuous.tube) == (T(16, 14), True, T(14, 12), T(14, 12))
    assert inner.y_start_m == 0.0 and inner.y_end_m == sleeve.y_end_m == continuous.y_start_m
    assert not continuous.inserts and not continuous.sleeved
    # credit: to where the continuous tube carries alone; then one development length to the sleeve's end
    assert _passes(T(14, 12), cases(inner.credited_to_m), settings)
    assert not _passes(T(14, 12), cases(inner.credited_to_m - JUST_INBOARD_M), settings)
    development = development_length_m(*cases(inner.credited_to_m)[0], T(16, 14), (T(14, 12),), settings)
    assert sleeve.y_end_m - inner.credited_to_m >= development - 1e-9
    assert sleeve.y_end_m <= depth_limit_m(_depth(wing), 0.016, wing.joint_y_m, wing.semi_span_m) + 1e-9
    assert _passes(bonded_section(T(16, 14), [T(14, 12)]), cases(wing.joint_y_m), settings)
    # computed (task6c-logs/results.log): credit 288.4 mm, sleeve to 336.4 mm (3 x 16 mm governs the development),
    # the continuous 14x12 from the centreline to its own step at 547.7 mm
    assert (inner.credited_to_m, sleeve.y_end_m) == pytest.approx((0.28837611634701665, 0.33637611634701664))
    assert continuous.y_end_m == pytest.approx(0.5476832995579053)


def test_sleeve_mass_books_the_continuous_tube_in_one_piece_and_no_step_overlap(wing: WingSparInputs) -> None:
    settings = _overload(wing, SLEEVE_OVERLOAD)
    segments = _sleeve(wing, T(16, 14), settings)
    sleeve, continuous, *outer = segments
    real = (sleeve.tube.area_m2 * sleeve.y_end_m  # the sleeve, centreline to its end
            + continuous.tube.area_m2 * continuous.y_end_m  # the continuous tube, centreline to its step
            + sum(s.tube.area_m2 * (s.y_end_m - s.y_start_m + settings.min_insertion_diameters * s.tube.od_m)
                  for s in outer))  # R18 overlaps beyond the continuous tube only
    assert spar_tube.panel_tube_volume_m3(segments, 0.0, settings) == pytest.approx(real, rel=1e-12)
    assert real == pytest.approx(5.8268246049853606e-05, rel=1e-9)  # computed, task6c-logs/results.log


def test_epp_at_a_light_overload_keeps_the_lighter_insert_layout(wing: WingSparInputs) -> None:
    """At x1.02 both 16 mm layouts build; the insert one is lighter (0.197 kg against the sleeve's 0.206 kg): the
    sleeve's continuous 14 mm tube must carry alone, which moves the credit, and the sleeve, further out."""
    settings = _overload(wing, SLEEVE_OVERLOAD)
    spar = epp_wing_spar(wing, settings, insertion=True)
    root = spar.plan.segments[0]
    assert (root.tube, root.sleeved, tuple(i.tube for i in root.inserts)) == (T(16, 14), False, (T(14, 12),))
    assert spar.mass_kg(settings) == pytest.approx(0.19709467934541955, rel=1e-9)


def test_the_18mm_sleeve_at_the_gust_need_reports_its_foam_shortfall(wing: WingSparInputs) -> None:
    with pytest.raises(WingCapacityRefusal) as refused:
        _sleeve(wing, T(18, 16), _overload(wing, EPP_GUST_NEED))
    assert refused.value.cause == "sleeve_reach" and refused.value.multiplier is None
    assert "the foam admits the 18 mm sleeve to y = 154.8 mm" in str(refused.value)


# ------------------------------------------------------------------------------------- selection ---
def test_epp_at_the_brief_overload_takes_the_16mm_root_with_an_insert(wing: WingSparInputs) -> None:
    settings = _overload(wing, BRIEF_OVERLOAD)
    spar = epp_wing_spar(wing, settings, insertion=True)
    root = spar.plan.segments[0]
    assert (root.tube, root.sleeved, tuple(i.tube for i in root.inserts)) == (T(16, 14), False, (T(14, 12),))
    assert spar.insertion_note(settings) == ("spar root 16 mm with a bonded 14x12 mm insert: insertion 55 mm of "
                                             "48 mm needed")
    assert spar.mass_kg(settings) == pytest.approx(0.2034568254981167, rel=1e-9)  # computed (results.log)


def test_epp_spar_mass_counts_the_insert(wing: WingSparInputs) -> None:
    settings = _overload(wing, BRIEF_OVERLOAD)
    spar = epp_wing_spar(wing, settings, insertion=True)
    plain = dataclasses.replace(spar.plan, segments=tuple(dataclasses.replace(s, inserts=())
                                                          for s in spar.plan.segments))
    inserts = sum(i.tube.area_m2 * (i.y_end_m - i.y_start_m) for s in spar.plan.segments for i in s.inserts)
    expected = wing_spar_mass_kg(plain, settings) + 2.0 * inserts * settings.carbon_density_kg_m3
    assert inserts > 0.0
    assert spar.mass_kg(settings) == pytest.approx(expected, rel=1e-12)


def test_epp_at_the_gust_need_refuses_naming_the_sleeve_shortfall(wing: WingSparInputs) -> None:
    """The computed shortfall at x1.425: the 18 mm sleeve would have to reach 356.7 mm before the continuous 16 mm
    tube carries alone, and the foam admits 18 mm only to 154.8 mm. A reach refusal: no multiplier."""
    with pytest.raises(SparTubeError) as refused:
        epp_wing_spar(wing, _overload(wing, EPP_GUST_NEED), insertion=True)
    assert str(refused.value) == (
        "no stock tube carries the wing bending and torsion (R24/R25) within the 19.0 mm foam depth at the wing "
        "root; with bonded inserts: no stock tube fits the wing at y = 0.055 m (the 18 mm sleeve must reach "
        "y = 356.7 mm for the continuous 16 mm tube to carry alone; the foam admits the 18 mm sleeve to "
        "y = 154.8 mm)")
    assert refused.value.bending_multiplier is None


def test_epp_refusal_carries_the_multiplier(wing: WingSparInputs) -> None:
    over_all = _overload(wing, PAST_EVERY_STACK, bonded_section(T(18, 16), [T(16, 14), T(14, 12)]))
    with pytest.raises(SparTubeError) as refused:
        epp_wing_spar(wing, over_all, insertion=True)
    assert refused.value.bending_multiplier == pytest.approx(1.4839901428039728, rel=1e-9)  # computed
    assert str(refused.value).endswith("(the 18 mm tube with 2 bonded inserts needs ×1.48 its bending capacity)")


def test_spar_tube_error_without_a_multiplier_is_unchanged() -> None:
    error = SparTubeError("x")
    assert str(error) == "x" and error.bending_multiplier is None


# ----------------------------------------------------------------------------------------- notes ---
def _spar(segments: tuple[SparSegment, ...], joint_m: float) -> WingSpar:
    return WingSpar(SparPlan(segments, T(20, 18), joint_m, joint_m, 0.0, NOMINAL_PIN), 0.0)


def test_sleeve_note_names_the_continuous_tube_and_a_tight_insertion() -> None:
    joint = 0.055  # 55 mm of the 54 mm an 18 mm root needs: below TIGHT_INSERTION_FACTOR x 54 mm
    sleeve = SparSegment(T(18, 16), joint, 0.15, (SparInsert(T(16, 14), 0.0, 0.15, 0.1),), sleeved=True)
    spar = _spar((sleeve, SparSegment(T(16, 14), 0.15, 0.35), SparSegment(T(14, 12), 0.35, 1.0)), joint)
    assert spar.insertion_note(SETTINGS) == ("spar root: a 16x14 mm tube continuous from the centreline with a "
                                             "bonded 18x16 mm sleeve to y = 150 mm: insertion 55 mm of 54 mm "
                                             "needed (tight)")
    assert TIGHT_INSERTION_FACTOR * 0.054 > joint


def test_insertion_note_is_not_tight_with_room() -> None:
    joint = TIGHT_INSERTION_FACTOR * 3 * 0.018 + 0.001
    root = SparSegment(T(18, 16), joint, 0.15, (SparInsert(T(16, 14), 0.0, 0.12, 0.08),))
    note = _spar((root, SparSegment(T(16, 14), 0.15, 1.0)), joint).insertion_note(SETTINGS)
    assert note is not None and "of 54 mm needed" in note and "tight" not in note


def test_an_outer_member_insert_gets_its_own_note() -> None:
    outer = SparSegment(T(16, 14), 0.15, 0.35, (SparInsert(T(14, 12), 0.102, 0.30, 0.25),))
    spar = _spar((SparSegment(T(18, 16), 0.055, 0.15), outer, SparSegment(T(14, 12), 0.35, 1.0)), 0.055)
    assert spar.insertion_note(SETTINGS) is None
    assert spar.insert_notes(SETTINGS) == ("spar member 2 (16x14 mm, y = 150-350 mm) with a bonded 14x12 mm "
                                           "insert from y = 102 to 300 mm",)
