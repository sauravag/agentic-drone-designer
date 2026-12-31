"""Task 6c: the EPP wing spar falls back to bonded inserts or a bonded sleeve, and reports its insertion.

Decision 2026-12-17 (user, option A): an EPP root that needs more than its plain tube may be a continuous tube from
the centreline through the old step, with the deeper tube bonded over its root as a sleeve. Credit, development and
bond follow the insert rules; the sleeve must end where the foam still admits it; outboard, the continuous tube
carries alone and is checked like any member start. No R18 overlap at the old step.

The wing is g1_epp_hand's (`epp_kit.kit_wing_spar_inputs` of the sized example) at the kit pod's joint the Task 6
report measured under the gust closure: 55 mm from skin to centreline. The overload is set by n_limit, scaled from
the plain 18x16 ratio at n_limit 4 (close to linear here: the flight torque is fixed by the wing inputs). The spec
gives g1_epp_hand x1.425 on 18x16 under the gusts.

Task 17 (gust-flutter re-baseline): the wing is g1_epp_hand at its gust rating, and `_cases` loads the wing's gust
cases as the product's spar choice does; the n_limit stand-in still scales the flight case to the factor (at the
rating the 18x16 gust ratio at the joint, 0.50, is below every factor here). Values marked "Task 17" are measured on
that wing (task17-logs/c/epp6c-probe.log, epp6c-values.log).
"""

import dataclasses
from typing import Callable, Final

import numpy as np
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.fabrication.epp_kit import kit_wing_spar_inputs
from src.tools.fabrication.spar_insert_plan import WingCapacityRefusal, sleeved_members
from src.tools.fabrication.spar_inserts import SparInsert, bonded_section, development_length_m
from src.tools.fabrication.tubes import (NOMINAL_PIN, RATIO_EPS, LoadCase, SparPlan, SparSegment, depth_limit_m,
                                         load_cases, tube_ratio)
from src.tools.sizing.epp_mass import wing_spar_inputs
from src.tools.sizing.errors import SparTubeError
from src.tools.sizing.pod_shape import PodShape
from src.tools.structures import spar_tube
from src.tools.structures.spar_tube import (TIGHT_INSERTION_FACTOR, WingSpar, WingSparInputs, epp_wing_spar,
                                            foam_depth_at, wing_spar_mass_kg)
from src.ui.examples import G1_EPP_HAND
from tests.pod_fixtures import closed_design
from tests.reference_designs import G1_EPP_HAND_GUST_RATING_MS, rated
from tests.round_pods import size_on_a_round_pod

SETTINGS: Final[FabricationSettings] = DEFAULT_FABRICATION
KIT_JOINT_M: Final[float] = 0.055  # Task 6 report: g1_epp_hand's kit pod joint under the gust closure
EPP_GUST_NEED: Final[float] = 1.425  # spec addendum, "Why": g1_epp_hand's need on 18x16 under the gusts
SLEEVE_OVERLOAD: Final[float] = 1.02  # probed (task6c-logs/probe-sleeve.log): the 16 mm sleeve builds here
# The reference wing moved (environment: these rows were red in this venv at their own pinning commit 8b3be18c; then
# battery model, pack choice, gust cap, balance estimate: 2.30 -> 2.21 kg) and its root foam
# is 18.2 mm deep: there no sleeve builds at any overload (16 mm only to y = 267.9 mm, 18 mm to 71.5 mm), its brief
# overload x1.15 is refused, and at x1.02 the plain 18x16 root passes. The sleeve's own rules and the insert-against-
# sleeve choice run on the deeper wing of the pinned g1_epp_hand record (`deep_wing`, tests/data/flat_kit_inputs:
# 3.067 kg, 22.5 mm of foam at the same 55 mm joint); the insert root at x1.05 on the reference wing (probed: at x1.05
# its lightest spar is the 16x14 root with a 14x12 insert, as x1.15 gave before).
INSERT_OVERLOAD: Final[float] = 1.05
DEEP_INSERT_OVERLOAD: Final[float] = 1.05  # probed: the deep wing's lightest spar is an 18x16 root with a 16x14 insert
PAST_EVERY_STACK: Final[float] = 1.5  # the overload over what 18x16 with two flush inserts carries
N_LIMIT_DEFAULT: Final[float] = SETTINGS.n_limit
JUST_INBOARD_M: Final[float] = 1e-3


def T(od_mm: int, id_mm: int) -> TubeStock:  # noqa: N802 (the brief's name)
    return TubeStock(od_m=od_mm / 1e3, id_m=id_mm / 1e3)


@pytest.fixture(scope="module")
def sized() -> SizingOutput:
    """g1_epp_hand at its 9.1 m/s gust rating (Task 17): there the 18x16 root's gust cases at the joint stay below
    every stand-in factor here (ratio 0.503, task17-logs/c/epp_cases_probe.log), so the n_limit-scaled flight case
    governs at the factor; at the full gust they alone take it to 0.81 and stacked on top of the stand-in."""
    return size_on_a_round_pod(G1_EPP_HAND, rated(G1_EPP_HAND_GUST_RATING_MS))  # as pinned (`size_on_a_round_pod`)


@pytest.fixture(scope="module")
def wing(sized: SizingOutput) -> WingSparInputs:
    return dataclasses.replace(kit_wing_spar_inputs(sized, SETTINGS), joint_y_m=KIT_JOINT_M)


@pytest.fixture(scope="module")
def deep_wing() -> WingSparInputs:
    """The pinned g1_epp_hand record's wing (tests/data/flat_kit_inputs, 3.067 kg) at the same joint: deep enough for a
    sleeve (module constants)."""
    return dataclasses.replace(kit_wing_spar_inputs(closed_design("g1_epp_hand")[0], SETTINGS), joint_y_m=KIT_JOINT_M)


def _cases(wing: WingSparInputs, settings: FabricationSettings,
           gusts: bool = True) -> Callable[[float], tuple[LoadCase, ...]]:
    """The cases the spar choice loads at y: flight and (Task 17) the wing's gust cases; `gusts` False: flight only."""
    torsion = spar_tube._wing_torsion(wing, settings)
    return lambda y: load_cases(wing.mtow_kg, wing.semi_span_m, y, None, torsion, settings,
                                gusts=torsion.gusts if gusts else ())


def _depth(wing: WingSparInputs) -> Callable[[float], float]:
    return foam_depth_at(wing.spar_thickness_ratio, wing.chord_at, SETTINGS)


def _overload(wing: WingSparInputs, factor: float, tube: TubeStock = T(18, 16)) -> FabricationSettings:
    """Settings whose n_limit takes `tube` to `factor` x its capacity at the joint."""
    ratio = tube_ratio(tube, _cases(wing, SETTINGS, gusts=False)(wing.joint_y_m), SETTINGS)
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
def test_sleeve_runs_the_next_tube_through_and_credits_it_like_an_insert(deep_wing: WingSparInputs) -> None:
    wing = deep_wing  # rewritten: no sleeve builds on the reference wing (module constants)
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
    # the continuous 14x12 from the centreline to its own step at 547.7 mm. Task 17: credit 294.5 mm,
    # sleeve to 342.5 mm, step at 604.7 mm. On the deep wing (measured): credit 321.4 mm, sleeve to 369.4 mm, step at
    # 894.8 mm
    assert (inner.credited_to_m, sleeve.y_end_m) == pytest.approx((0.3213578500661869, 0.3693578500661869))
    assert continuous.y_end_m == pytest.approx(0.8948128629757319)


def test_sleeve_mass_books_the_continuous_tube_in_one_piece_and_no_step_overlap(deep_wing: WingSparInputs) -> None:
    wing = deep_wing  # rewritten: no sleeve builds on the reference wing (module constants)
    settings = _overload(wing, SLEEVE_OVERLOAD)
    segments = _sleeve(wing, T(16, 14), settings)
    sleeve, continuous, *outer = segments
    real = (sleeve.tube.area_m2 * sleeve.y_end_m  # the sleeve, centreline to its end
            + continuous.tube.area_m2 * continuous.y_end_m  # the continuous tube, centreline to its step
            + sum(s.tube.area_m2 * (s.y_end_m - s.y_start_m + settings.min_insertion_diameters * s.tube.od_m)
                  for s in outer))  # R18 overlaps beyond the continuous tube only
    assert spar_tube.panel_tube_volume_m3(segments, 0.0, settings) == pytest.approx(real, rel=1e-12)
    assert real == pytest.approx(7.009258693378169e-05, rel=1e-9)  # computed on the deep wing (was 6.0436e-05)


def test_epp_at_a_light_overload_keeps_the_lighter_insert_layout(deep_wing: WingSparInputs) -> None:
    """Where both layouts build, the insert one is lighter: the sleeve's continuous tube must carry alone, which moves
    the credit, and the sleeve, further out. Rewritten (the reference wing builds no sleeve, module constants): on the
    deep wing at x1.05 the 18 mm sleeve builds (to 253.9 mm) and the 18x16 root with a bonded 16x14 insert is the
    lightest, 0.2344 kg (measured)."""
    settings = _overload(deep_wing, DEEP_INSERT_OVERLOAD)
    assert _sleeve(deep_wing, T(18, 16), settings)[0].sleeved  # the sleeve builds too
    spar = epp_wing_spar(deep_wing, settings, insertion=True)
    root = spar.plan.segments[0]
    assert (root.tube, root.sleeved, tuple(i.tube for i in root.inserts)) == (T(18, 16), False, (T(16, 14),))
    assert spar.mass_kg(settings) == pytest.approx(0.23444823822667288, rel=1e-9)


def test_the_18mm_sleeve_at_the_gust_need_reports_its_foam_shortfall(wing: WingSparInputs) -> None:
    with pytest.raises(WingCapacityRefusal) as refused:
        _sleeve(wing, T(18, 16), _overload(wing, EPP_GUST_NEED))
    assert refused.value.cause == "sleeve_reach" and refused.value.multiplier is None
    # Task 17: 356.7 / 154.8 mm -> 363.1 / 211.8 mm; re-pinned (the reference wing moved, module constants):
    # 363.1 / 211.8 -> 341.8 / 71.5 mm
    assert str(refused.value) == ("the 18 mm sleeve has to reach y = 341.8 mm for the continuous 16 mm tube to carry "
                                  "alone; the foam admits 18 mm only to y = 71.5 mm")


def test_the_sleeves_bond_refusal_names_the_sleeve(wing: WingSparInputs) -> None:
    with pytest.raises(WingCapacityRefusal) as refused:
        _sleeve(wing, T(16, 14), _overload(wing, EPP_GUST_NEED))
    assert refused.value.cause == "bond_length"
    # Task 17: 73.3 -> 73.4 mm; re-pinned (the reference wing moved, module constants): 73.4 -> 72.2 mm
    assert str(refused.value) == ("the bonded 16 mm sleeve needs 72.2 mm of bond over the continuous 14 mm tube; "
                                  "the joint gives 55.0 mm (skin to centreline)")


# ------------------------------------------------------------- synthetic wing (the sleeve's rules) ---
# Foam depth in steps and a moment profile in multiples of the plain 18x16 capacity: 18 mm fits to 200 mm, 16 mm
# to 500 mm, 14 mm to `end_14`, 12 mm to the 1 m tip. The joint is 100 mm out. The profile makes the 14x12 member
# fail plain at its start (0.65 of 18x16 > its 0.58) while the continuous 16x14 carries alone from 119 mm.
SYNTH_JOINT_M: Final[float] = 0.10
SYNTH_TIP_M: Final[float] = 1.0
SYNTH_PROFILE: Final[tuple[tuple[float, float], ...]] = (
    (0.0, 1.2), (0.08, 1.2), (0.12, 0.76), (0.5, 0.65), (0.53, 0.45), (1.0, 0.05))


def _steps(*steps: tuple[float, float]) -> Callable[[float], float]:
    def depth(y: float) -> float:
        return next((d for y_end, d in steps if y < y_end), steps[-1][1])
    return depth


def _profile(points: tuple[tuple[float, float], ...]) -> Callable[[float], tuple[LoadCase, ...]]:
    capacity = 1.0 / tube_ratio(T(18, 16), ((1.0, 0.0),), SETTINGS)
    ys, multiples = zip(*points)
    return lambda y: ((float(np.interp(y, ys, multiples)) * capacity, 0.0),)


def _synthetic(end_14: float, profile: tuple[tuple[float, float], ...] = SYNTH_PROFILE) -> tuple[SparSegment, ...]:
    depth = _steps((0.20, 0.0185), (0.50, 0.0165), (end_14, 0.0145), (9.0, 0.0125))
    return sleeved_members(T(18, 16), SYNTH_JOINT_M, SYNTH_TIP_M, depth, _profile(profile), SETTINGS)


def test_a_member_outboard_of_the_sleeve_takes_its_own_insert() -> None:
    sleeve, continuous, member, tip = _synthetic(end_14=0.60)
    assert (sleeve.sleeved, continuous.tube, continuous.inserts) == (True, T(16, 14), ())
    assert (member.tube, tuple(i.tube for i in member.inserts)) == (T(14, 12), (T(12, 10),))
    (insert,) = member.inserts
    # R18 overlap start (500 - 3 x 14 mm), credited to where 14x12 alone carries, one development past it
    assert (insert.y_start_m, insert.credited_to_m, insert.y_end_m) == pytest.approx((0.458, 0.511, 0.553), abs=5e-4)
    assert tip.tube == T(12, 10) and not tip.inserts


def test_a_member_outboard_of_the_sleeve_is_refused_when_its_insert_cannot_fit() -> None:
    with pytest.raises(WingCapacityRefusal) as refused:
        _synthetic(end_14=0.56)  # the 12 mm member's overlap starts at 524 mm, before the insert can end
    assert refused.value.cause == "overlap_reach" and refused.value.y_m == pytest.approx(0.50)


def test_the_sleeve_reach_quotes_the_member_end_when_it_binds() -> None:
    """18 and 16 mm both stop at the 200 mm step: the continuous tube's own end binds before the foam's 18 mm."""
    depth = _steps((0.20, 0.0185), (9.0, 0.0125))
    late = ((0.0, 1.2), (0.2, 1.2), (0.3, 0.76), (1.0, 0.05))
    with pytest.raises(WingCapacityRefusal) as refused:
        sleeved_members(T(18, 16), SYNTH_JOINT_M, SYNTH_TIP_M, depth, _profile(late), SETTINGS)
    assert refused.value.cause == "sleeve_reach"
    assert str(refused.value).endswith("to carry alone; the continuous 16 mm tube ends at y = 200.0 mm")


# ------------------------------------------------------------------------------------- selection ---
def test_epp_at_the_brief_overload_takes_the_16mm_root_with_an_insert(wing: WingSparInputs) -> None:
    """Rewritten: at the brief's x1.15 the moved reference wing is refused (module constants); at x1.05 it takes the
    16 mm root with an insert, as x1.15 did."""
    settings = _overload(wing, INSERT_OVERLOAD)
    spar = epp_wing_spar(wing, settings, insertion=True)
    root = spar.plan.segments[0]
    assert (root.tube, root.sleeved, tuple(i.tube for i in root.inserts)) == (T(16, 14), False, (T(14, 12),))
    assert spar.insertion_note(settings) == ("spar root 16 mm with a bonded 14x12 mm insert: insertion 55 mm of "
                                             "48 mm needed")
    # computed (results.log) 0.2034568; Task 17 0.2112; at x1.05 on the moved wing (measured)
    assert spar.mass_kg(settings) == pytest.approx(0.19786159463980987, rel=1e-9)


def test_epp_spar_mass_counts_the_insert(wing: WingSparInputs) -> None:
    settings = _overload(wing, INSERT_OVERLOAD)  # rewritten: x1.15 is refused on the moved wing
    spar = epp_wing_spar(wing, settings, insertion=True)
    plain = dataclasses.replace(spar.plan, segments=tuple(dataclasses.replace(s, inserts=())
                                                          for s in spar.plan.segments))
    inserts = sum(i.tube.area_m2 * (i.y_end_m - i.y_start_m) for s in spar.plan.segments for i in s.inserts)
    expected = wing_spar_mass_kg(plain, settings) + 2.0 * inserts * settings.carbon_density_kg_m3
    assert inserts > 0.0
    assert spar.mass_kg(settings) == pytest.approx(expected, rel=1e-12)


def test_epp_at_the_gust_need_refuses_naming_the_sleeve_shortfall(wing: WingSparInputs) -> None:
    """The computed shortfall at x1.425: the 18 mm sleeve would have to reach 363.1 mm before the continuous 16 mm
    tube carries alone, and the foam admits 18 mm only to 211.8 mm. A reach refusal: no multiplier. (Task 17: was
    356.7 / 154.8 mm in a 19.0 mm root depth; re-pinned, the reference wing moved: 341.8 / 71.5 mm in 18.2 mm.)"""
    with pytest.raises(SparTubeError) as refused:
        epp_wing_spar(wing, _overload(wing, EPP_GUST_NEED), insertion=True)
    assert str(refused.value) == (
        "no stock tube carries the wing bending and torsion (R24/R25) within the 18.2 mm foam depth at the wing "
        "root; with bonded inserts: the 18 mm sleeve has to reach y = 341.8 mm for the continuous 16 mm tube to "
        "carry alone; the foam admits 18 mm only to y = 71.5 mm")
    assert refused.value.bending_multiplier is None


def test_the_refusal_names_the_deepest_fitting_root() -> None:
    """Ruling (fix round 1): the final refusal, and its multiplier, come from the deepest root that fits the joint
    (spec, lever 4), not from whichever root ranked highest first. On the g1-class wing at x1.02 every root fails
    its bond at equal rank; the 32 mm root is tried first, the 36 mm one is the deepest. (Rewritten, gust cap: at
    x1.02 the 36 mm root now builds; at x1.1 every root fails its bond again.)"""
    wing = wing_spar_inputs(7.1, 1.5, 4.25, 4.25 * 4.25 / 1.5, PodShape.round_pod(0.114, 0.8), 18.0, "sd7037",
                            v_stall_ms=8.3, v_loiter_ms=12.0)
    with pytest.raises(SparTubeError) as refused:
        epp_wing_spar(wing, _overload(wing, 1.1, T(36, 32)))
    assert str(refused.value).endswith("; with bonded inserts: the bonded 36 mm sleeve needs 67.8 mm of bond over the "
                                       "continuous 32 mm tube; the joint gives 49.4 mm (skin to centreline)")
    assert refused.value.bending_multiplier is None


def test_the_sleeve_wins_when_it_is_the_lighter_build(deep_wing: WingSparInputs,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """No catalogue wing was found where the sleeve is lighter (task6c-logs/probe-fix1.log): the insert layout is
    made heavier here by bonding its root insert three times. The sleeve is the real 16 mm one at x1.02.
    Task 17: twice is no longer enough, the 18 mm root with its insert doubled (0.2118 kg) stays under the 16 mm
    sleeve (0.2133 kg); three times takes it past (epp6c-values.log). Rewritten (no sleeve builds on the moved
    reference wing): on the deep wing at x1.05 the 18 mm sleeve wins over the tripled inserts, 0.2420 kg (measured)."""
    real = spar_tube._members

    def heavier_inserts(search: object, root: TubeStock, layout: str) -> tuple[SparSegment, ...]:
        segments = real(search, root, layout)
        if layout != "inserts" or not segments[0].inserts:
            return segments
        return (dataclasses.replace(segments[0], inserts=segments[0].inserts * 3), *segments[1:])

    monkeypatch.setattr(spar_tube, "_members", heavier_inserts)
    epp_wing_spar.cache_clear()
    try:
        settings = _overload(deep_wing, DEEP_INSERT_OVERLOAD)
        spar = epp_wing_spar(deep_wing, settings, insertion=True)
    finally:
        epp_wing_spar.cache_clear()
    assert spar.plan.segments[0].sleeved and spar.plan.segments[0].tube == T(18, 16)
    assert spar.mass_kg(settings) == pytest.approx(0.24203094309307038, rel=1e-9)  # measured on the deep wing


def test_epp_refusal_carries_the_multiplier(wing: WingSparInputs) -> None:
    over_all = _overload(wing, PAST_EVERY_STACK, bonded_section(T(18, 16), [T(16, 14), T(14, 12)]))
    with pytest.raises(SparTubeError) as refused:
        epp_wing_spar(wing, over_all, insertion=True)
    # computed; Task 17 1.4841; re-pinned (the reference wing moved, module constants) 1.4586
    assert refused.value.bending_multiplier == pytest.approx(1.4585929719249182, rel=1e-9)
    assert str(refused.value).endswith("(the 18 mm tube with 2 bonded inserts needs ×1.46 its bending capacity)")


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
