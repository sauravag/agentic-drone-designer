"""Bonded nested inserts in the built-up spar plan, and the refusal with its bending multiplier (Task 6b).

Saved g1 with its fitted pod. `OVER` raises n_limit to 6.3, standing in for the V_C gust's n 6.227 (rounded up), so
these tests need no gust code: at 6.3 the deepest plain tube that fits g1's joint (14x12) no longer carries it.
"""

import math
from dataclasses import replace
from typing import Callable

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, STOCK_DECIMALS, TubeStock
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.fabrication import spar_choice, spar_insert_plan, tubes
from src.tools.fabrication.spar_choice import _spar_inputs, kit_spar_plan
from src.tools.fabrication.spar_insert_plan import (
    WingCapacityRefusal,
    bending_multiplier_needed,
    capacity_refusal,
    insert_roots,
    segment_section_at,
)
from src.tools.fabrication.spar_inserts import MAX_INSERTS_PER_MEMBER
from src.tools.fabrication.tubes import (
    RATIO_EPS,
    KitUnavailable,
    LoadCase,
    SparPlan,
    SparSegment,
    _stations,
    all_refused,
    interaction_ratio,
    load_cases,
    spar_gusts,
    root_candidates,
    tube_ratio,
)
from src.tools.structures.spar_tube import PANELS, wing_spar_mass_kg
from tests.cad_helpers import _fitted_layout
from tests.reference_designs import saved_kit_design, SAVED_G1_PLAIN_ROOT_SCALE, saved_g1_at_root_scale

S = DEFAULT_FABRICATION
OVER = S.model_copy(update={"n_limit": 6.3})
FAR_OVER = S.model_copy(update={"n_limit": 20.0})


def T(od_mm: float, id_mm: float) -> TubeStock:
    """A tube from whole-mm sizes, rounded the way the stock catalogue is."""
    return TubeStock(od_m=round(od_mm * 1e-3, STOCK_DECIMALS), id_m=round(id_mm * 1e-3, STOCK_DECIMALS))


def _moment_for_ratio(tube: TubeStock, ratio: float) -> float:
    """The pure-bending moment at which `tube`'s interaction ratio is `ratio` (the ratio is linear in M)."""
    return ratio / tube_ratio(tube, ((1.0, 0.0),), S)


@pytest.fixture(scope="module")
def g1():
    # master merge: the old saved g1 record (g1_custom since payload placement Task 11c), which this family was
    # calibrated on; saved g1 carries the Raptor, whose wing the V_C gust refuses at its own root
    _, sizing, bom = saved_kit_design("g1_custom")
    layout = _fitted_layout(sizing, bom)
    return sizing, layout, load_airfoil(layout.airfoil)


@pytest.fixture(scope="module")
def over_plan(g1) -> SparPlan:
    return kit_spar_plan(*g1, OVER)


def _cases_at(g1, settings) -> Callable[[float], tuple[LoadCase, ...]]:
    sizing, layout, airfoil = g1
    inputs = _spar_inputs(sizing, layout, airfoil, settings)
    # Task 17: the gust cases too, as the spar choice loads them (`tubes.spar_gusts`)
    return lambda y: load_cases(sizing.mtow_kg, layout.wing.semi_span_m, y, inputs.boom_y_m, inputs.torsion, settings,
                                gusts=spar_gusts(inputs.torsion))


def _segment_at(plan: SparPlan, y_m: float) -> SparSegment:
    return next(s for s in plan.segments if s.y_start_m - 1e-9 <= y_m <= s.y_end_m + 1e-9)


# --------------------------------------------------------------------------- fallback only ---
@pytest.fixture(scope="module")
def g1_plain():
    """Task 17 group (d): under the V_C gust saved g1 needs inserts (its 12x10 root and 10x8 step), so the "passes
    plain" premise moved to g1 at its capacity levers' end (root x1.06: a plain 16x14 root,
    task17-logs/d/kit-records-probe.log). Master merge: on the Raptor g1 at x1.06 takes inserts, so it is saved g1 at
    root x1.09 (`SAVED_G1_PLAIN_ROOT_SCALE`: a plain 12x10 root, merge-logs/saved-kits-probe.log)."""
    sizing, bom = saved_g1_at_root_scale(SAVED_G1_PLAIN_ROOT_SCALE)[1:]
    layout = _fitted_layout(sizing, bom)
    return sizing, layout, load_airfoil(layout.airfoil)


@pytest.fixture(scope="module")
def g1_flat():
    """g1 as the closure closed it, on its built flat pod (Task 16: the round g1's kit spar plan is refused at its
    root doubler's pin station on the round pod the kit no longer searches)."""
    from tests.pod_fixtures import closed_design  # noqa: PLC0415

    sizing, bom = closed_design("g1")
    layout = _fitted_layout(sizing, bom)
    return sizing, layout, load_airfoil(layout.airfoil)


def test_a_design_that_passes_gets_no_inserts(g1_flat):
    plan = kit_spar_plan(*g1_flat, S)
    assert all(segment.inserts == () for segment in plan.segments)


def test_lightest_root_uses_inserts_only_when_no_plain_root_passes(g1_plain, monkeypatch):
    g1 = g1_plain
    def refuse(*_args, **_kwargs):
        raise AssertionError("insert_roots called although a plain root passes")

    monkeypatch.setattr(spar_insert_plan, "insert_roots", refuse)
    monkeypatch.setattr(spar_insert_plan, "insert_root_groups", refuse)
    monkeypatch.setattr(spar_choice, "insert_root_groups", refuse)
    sizing, layout, airfoil = g1
    spar = spar_choice._lightest_root(sizing, layout, airfoil, S, strict=True)
    inputs = _spar_inputs(sizing, layout, airfoil, S)
    roots = root_candidates(inputs.depth_at(inputs.joint_m), _cases_at(g1, S)(inputs.joint_m), S)
    assert roots and spar.segments[0].tube in roots
    assert all(segment.inserts == () for segment in spar.segments)


# --------------------------------------------------------------------------- the overloaded g1 ---
def test_the_overloaded_root_takes_one_flush_insert_through_the_socket(over_plan):
    root = over_plan.segments[0]
    assert (root.tube, root.inserts[0].tube) == (T(14, 12), T(12, 10)) and len(root.inserts) == 1
    assert root.inserts[0].y_start_m == 0.0 and root.inserts[0].credited_to_m >= over_plan.joint_y_m
    assert root.inserts[0].y_end_m - root.inserts[0].credited_to_m >= 3 * 0.014 - 1e-9


def test_every_station_passes_with_its_credited_section(g1, over_plan):
    cases = _cases_at(g1, OVER)
    semi = g1[1].wing.semi_span_m
    for y in _stations(over_plan.joint_y_m, semi):
        section = segment_section_at(_segment_at(over_plan, y), y)
        assert tube_ratio(section, cases(y), OVER) <= 1.0 + RATIO_EPS, y


def test_an_outboard_member_that_fails_gets_its_own_insert_from_its_overlap(g1, over_plan):
    cases = _cases_at(g1, OVER)
    failing = [seg for k, seg in enumerate(over_plan.segments)
               if k >= 1 and tube_ratio(seg.tube, cases(seg.y_start_m), OVER) > 1.0 + RATIO_EPS]
    assert failing, "the overloaded g1 should have an outboard member that fails plain"
    for seg in failing:
        assert seg.inserts
        assert seg.inserts[0].y_start_m == pytest.approx(seg.y_start_m - 3 * seg.tube.od_m)


def test_no_insert_reaches_into_the_next_members_overlap(over_plan):
    segments = over_plan.segments
    for k, seg in enumerate(segments):
        limit = seg.y_end_m if k + 1 == len(segments) else seg.y_end_m - 3 * segments[k + 1].tube.od_m
        for insert in seg.inserts:
            assert insert.y_end_m <= limit + 1e-9


def test_spar_mass_counts_the_inserts(over_plan):
    stripped = replace(over_plan, segments=tuple(replace(s, inserts=()) for s in over_plan.segments))
    inserts = [i for s in over_plan.segments for i in s.inserts]
    expected = PANELS * sum(i.tube.area_m2 * (i.y_end_m - i.y_start_m) for i in inserts) * OVER.carbon_density_kg_m3
    assert inserts
    assert wing_spar_mass_kg(over_plan, OVER) - wing_spar_mass_kg(stripped, OVER) == pytest.approx(expected)


def test_the_g1_insert_extents_and_mass_are_pinned(over_plan):
    # Code output at 6b (fitted pod, joint 0.0718 m): the root insert is credited to 0.115 m and runs 42 mm (3 x the
    # 14 mm OD) beyond it; both panels' inserts weigh 26.8 g (the spec's estimate was ~25 g). Re-pinned (gust cap,
    # cbee9ada: the capped up-gust loads the root less): it ends at 153.9 mm (was 157 mm), 26.2 g (was 26.8 g).
    root_insert = over_plan.segments[0].inserts[0]
    assert root_insert.y_end_m == pytest.approx(0.1539, abs=5e-4)
    assert root_insert.y_end_m - root_insert.credited_to_m == pytest.approx(0.042, abs=1e-6)
    stripped = replace(over_plan, segments=tuple(replace(s, inserts=()) for s in over_plan.segments))
    insert_mass_g = (wing_spar_mass_kg(over_plan, OVER) - wing_spar_mass_kg(stripped, OVER)) * 1e3
    assert insert_mass_g == pytest.approx(26.2, abs=0.1)


def test_the_credit_ends_where_the_plain_tube_starts_to_pass(g1, over_plan):
    cases = _cases_at(g1, OVER)
    semi = g1[1].wing.semi_span_m
    for seg in over_plan.segments:
        for insert in seg.inserts:
            credit = insert.credited_to_m
            past = next(y for y in _stations(over_plan.joint_y_m, semi) if y > credit)
            assert tube_ratio(seg.tube, cases(credit), OVER) <= 1.0 + RATIO_EPS  # not short of the failing span
            assert tube_ratio(seg.tube, cases(past), OVER) <= 1.0 + RATIO_EPS
            assert tube_ratio(seg.tube, cases(credit - 1e-3), OVER) > 1.0  # and not run on past it


def test_the_socket_and_insertion_size_on_the_host(over_plan):
    assert over_plan.insertion_m == over_plan.joint_y_m
    assert over_plan.socket.id_m >= over_plan.segments[0].tube.od_m - 1e-9


# --------------------------------------------------------------------------- the refusal ---
def test_a_wing_no_insert_saves_refuses_with_its_multiplier(g1):
    with pytest.raises(WingCapacityRefusal) as info:
        kit_spar_plan(*g1, FAR_OVER)
    assert str(info.value).startswith("no stock tube fits the wing at y = ")
    assert "bonded inserts needs ×" in str(info.value) and info.value.multiplier > 1.0


def test_capacity_refusal_names_the_deepest_tube_with_two_inserts():
    cases = ((_moment_for_ratio(T(14, 8), 1.3), 0.0),)
    refusal = capacity_refusal(0.059, 0.0153, cases, S)
    assert isinstance(refusal, KitUnavailable)
    assert refusal.od_m == pytest.approx(0.014) and refusal.y_m == 0.059
    assert refusal.multiplier == pytest.approx(1.3)
    assert str(refusal) == (f"no stock tube fits the wing at y = 0.059 m (the 14 mm tube with "
                            f"{MAX_INSERTS_PER_MEMBER} bonded inserts needs ×1.30 its bending capacity)")


@pytest.mark.parametrize("ratio", [1.0, 1.004])
def test_a_multiplier_that_prints_as_one_is_never_quoted_and_keeps_a_capacity_cause(ratio):
    """Task 6 fix round 2: a multiplier rounding to ≤ 1.00 at the printed precision is "no multiplier" (never
    "×1.00"), and with no `binding` the refusal still carries a capacity cause, so the critic reads it as one."""
    cases = ((_moment_for_ratio(T(14, 8), ratio), 0.0),)
    refusal = capacity_refusal(0.059, 0.0153, cases, S)
    assert "×" not in str(refusal) and getattr(refusal, "multiplier", None) is None
    assert isinstance(refusal, WingCapacityRefusal) and refusal.cause == "strength"
    assert refusal.od_m == pytest.approx(0.014) and refusal.y_m == 0.059
    record = spar_insert_plan.refusal_capacity(refusal)
    assert record is not None and record.multiplier is None


def test_a_multiplier_just_above_the_printed_one_is_quoted():
    cases = ((_moment_for_ratio(T(14, 8), 1.006), 0.0),)
    assert "needs ×1.01 its bending capacity" in str(capacity_refusal(0.059, 0.0153, cases, S))


def test_multiplier_equals_the_ratio_in_pure_bending():
    cases = ((25.0, 0.0), (10.0, 0.0))
    assert bending_multiplier_needed(T(14, 12), cases, S) == pytest.approx(tube_ratio(T(14, 12), cases, S))


def test_multiplier_solves_the_interaction_for_the_bending_term():
    tube, case = T(14, 12), (25.0, 4.0)
    k = bending_multiplier_needed(tube, (case,), S)
    sigma, tau = tubes.bending_stress_pa(tube, case[0]), tubes.torsion_stress_pa(tube, case[1])
    assert interaction_ratio(sigma / k, tau, S) == pytest.approx(1.0)


def test_multiplier_is_infinite_when_torsion_alone_fails():
    assert math.isinf(bending_multiplier_needed(T(6, 4), ((1.0, 1e3),), S))


def test_all_refused_keeps_the_capacity_refusal_and_its_multiplier():
    # 120 / 200 N·m: x1.50 / x2.49 on the 14 mm tube with 2 inserts (60 / 70 N·m it carries: ruling B2 quotes no
    # multiplier of 1 or less, Task 6 fix round 1)
    first = capacity_refusal(0.059, 0.0153, ((120.0, 0.0),), S)
    other = capacity_refusal(0.059, 0.0153, ((200.0, 0.0),), S)
    joined = all_refused([(T(14, 12), first), (T(12, 10), other)])
    assert isinstance(joined, WingCapacityRefusal)
    assert (joined.y_m, joined.od_m, joined.multiplier) == (first.y_m, first.od_m, first.multiplier)
    assert str(joined).startswith(str(first))


def test_insert_roots_are_the_tubes_that_pass_only_with_inserts():
    cases = ((_moment_for_ratio(T(14, 12), 1.2), 0.0),)  # 14x10 is x1.607 stronger: one insert carries it
    assert root_candidates(0.0153, cases, S) == ()
    roots = insert_roots(0.0153, cases, S)
    assert T(14, 12) in roots and list(roots) == sorted(roots, key=lambda t: t.od_m)
    assert all(t.od_m <= 0.0153 for t in roots)
