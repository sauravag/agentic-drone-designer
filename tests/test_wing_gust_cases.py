"""Task 6 (gust-flutter plan): the CS-VLA 341 wing gust cases at V_C and V_Cmax (AEP-83 Ed A UL5.3 gust velocities,
`gust_basis`) load the spar members, the socket, the R31 pin and the wing-box plates, for the built-up kit and for
the shared EPP spar selection. The gust cases enter `tubes.load_cases`, so the bonded-insert planning (Tasks 6b/6c)
and the wing-capacity gate (Task 6g) see them with no further change."""

import dataclasses
import math
from pathlib import Path
from typing import Optional

import numpy as np
import pytest

from scripts.gust_flutter_margins import kit_layout
from src.agent import nodes
from src.agent.wing_levers import hard_mass_limit
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.knobs import GUST_RATING_KEY, ROOT_THICKNESS_SCALE_KEY
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.as_built.closure import size_as_built
from src.tools.as_built.gust_rating import GUST_RATING_RESOLUTION_MS, rating_closes
from src.tools.database.seed_data import seed_database
from src.tools.fabrication import spar_choice, tubes
from src.tools.fabrication.epp_kit import kit_wing_spar_inputs
from src.tools.fabrication.spar_choice import kit_spar_torsion, wing_spar_choice
from src.tools.fabrication.spar_insert_plan import capacity_refusal, refusal_capacity, segment_section_at
from src.tools.fabrication.tubes import (
    HALF_WING_FRACTION, RATIO_EPS, KitUnavailable, aero_torque_nm, design_gust_cases, elliptic_moment_nm,
    flight_dynamic_pressure_pa, load_cases, plate_loads, tube_ratio, unavailable_at, wing_design_load_factor,
    wing_shear_n,
)
from src.tools.sizing.errors import SizingDivergenceError, SparTubeError
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.structures.gust_loads import WingGustCase, wing_gust_basis, wing_gust_cases
from src.tools.structures.spar_tube import (
    WingSparInputs, _wing_torsion, epp_wing_spar, spar_insert_notes, wing_spar_mass_kg,
)
from src.ui.presenters import sizing_summary
from src.units import G0
from tests.cad_helpers import fitted_layout
from tests.reference_designs import CASES, G1_EPP_HAND, G1_EPP_HAND_GUST_RATING_MS, saved_kit_design

SETTINGS = DEFAULT_FABRICATION
REL = 1e-9
STATION_STEP_M = 0.002  # the strength sweep along each member (finer than the 0.1 m rib pitch the planner steps)


@pytest.fixture(scope="module")
def g1():
    """(sizing, layout, airfoil) of the saved g1 kit design (no lift booms) on its fitted pod. Master merge: the old
    saved g1 record (g1_custom since payload placement Task 11c): the Raptor record's wing is refused at its own root
    under the gust, and this file's rows were set on the old one."""
    _, sizing, bom = saved_kit_design("g1_custom")
    layout = fitted_layout(sizing, bom)
    return sizing, layout, load_airfoil(layout.airfoil)


@pytest.fixture(scope="module")
def g1_epp_hand():
    return size_aircraft(G1_EPP_HAND)


@pytest.fixture(scope="module")
def db_path(tmp_path_factory) -> Path:
    return seed_database(tmp_path_factory.mktemp("gust-cases") / "cots_catalog.db")


def _at_joint(g1) -> tuple[float, float, float]:
    """(MTOW, semi-span, the kit's joint station) of g1."""
    sizing, layout, airfoil = g1
    joint = spar_choice._spar_inputs(sizing, layout, airfoil, SETTINGS).joint_m
    return sizing.mtow_kg, layout.wing.semi_span_m, joint


def test_no_gusts_leaves_load_cases_unchanged(g1):
    m, b, y = _at_joint(g1)
    torsion = kit_spar_torsion(g1[0], g1[1], SETTINGS)
    expected = ((elliptic_moment_nm(m, SETTINGS.n_limit, b, y), torsion.flight_torque_at(y)),)
    assert load_cases(m, b, y, None, torsion, SETTINGS) == expected
    assert load_cases(m, b, y, None, torsion, SETTINGS, gusts=()) == expected


def test_each_gust_adds_its_moment_and_torque(g1):
    m, b, y = _at_joint(g1)
    torsion = kit_spar_torsion(g1[0], g1[1], SETTINGS)
    cases = load_cases(m, b, y, None, torsion, SETTINGS, gusts=torsion.gusts)
    assert len(torsion.gusts) == 2 and len(cases) == 1 + len(torsion.gusts)
    vc = torsion.gusts[0]
    # each gust bends on the larger of its capped up and uncapped down load factor (Task 13k)
    assert cases[1] == (elliptic_moment_nm(m, vc.case.bending_load_factor, b, y), vc.torque_at(y))
    for k, gust in enumerate(torsion.gusts, start=1):
        assert cases[k] == (elliptic_moment_nm(m, gust.case.bending_load_factor, b, y), gust.torque_at(y))


def test_hover_cases_come_before_the_gusts():
    """A quadplane's cases: flight, hover, then the gusts (the hover moment unchanged by them)."""
    torsion = tubes.SparTorsion(lambda y: 1.0, hover_torque_nm=2.0, hover_thrust_n=30.0,
                                gusts=(tubes.GustTorque(WingGustCase("V_C", 20.0, 15.2, 5.0, 0.7), lambda y: 3.0),))
    plain = load_cases(4.0, 1.0, 0.05, 0.4, torsion, SETTINGS)
    cases = load_cases(4.0, 1.0, 0.05, 0.4, torsion, SETTINGS, gusts=torsion.gusts)
    assert cases[:2] == plain and cases[2] == (elliptic_moment_nm(4.0, 5.0, 1.0, 0.05), 3.0)


def test_kit_torsion_carries_the_vc_and_vcmax_gusts(g1):
    sizing, layout, _ = g1
    m, b, y = _at_joint(g1)
    torsion = kit_spar_torsion(sizing, layout, SETTINGS)
    assert tuple(g.case for g in torsion.gusts) == wing_gust_cases(wing_gust_basis(sizing))
    assert tuple(g.case.label for g in torsion.gusts) == ("V_C", "V_Cmax")
    for gust in torsion.gusts:
        assert gust.torque_at(y) == aero_torque_nm(m, b, layout.wing.chord_at, gust.case.q_pa, y, SETTINGS,
                                                   load_factor=gust.case.load_factor)
    # load_factor None keeps the settings' n_limit: the flight torque is unchanged (with the aileron's pitching-moment
    # increment, 13k fix round 2, which the gust cases, symmetric flight, do not carry)
    q = flight_dynamic_pressure_pa(sizing, SETTINGS)
    from src.tools.fabrication.aileron_load import wing_aileron_load
    aileron = wing_aileron_load(b, sizing.v_stall_ms, sizing.v_loiter_ms, SETTINGS, sizing.v_cruise_ms)
    assert aero_torque_nm(m, b, layout.wing.chord_at, q, y, SETTINGS, aileron=aileron) == torsion.flight_torque_at(y)
    assert aero_torque_nm(m, b, layout.wing.chord_at, q, y, SETTINGS, load_factor=SETTINGS.n_limit,
                          aileron=aileron) == torsion.flight_torque_at(y)


def test_a_record_without_a_cruise_speed_has_no_gust_cases(g1):
    legacy = g1[0].model_copy(update={"v_cruise_ms": None})
    assert kit_spar_torsion(legacy, g1[1], SETTINGS).gusts == ()


def test_gust_torque_uses_q_at_its_own_speed(g1, monkeypatch):
    sizing, layout, _ = g1
    _, _, y = _at_joint(g1)
    equal_n = (WingGustCase("V_C", 18.0, 15.2, 5.0, 0.7), WingGustCase("V_Cmax", 22.68, 7.6, 5.0, 0.7))
    monkeypatch.setattr(tubes, "wing_gust_cases", lambda basis: equal_n)
    vc, vcmax = kit_spar_torsion(sizing, layout, SETTINGS).gusts
    assert vcmax.torque_at(y) > vc.torque_at(y) > 0.0


def test_epp_inputs_and_the_kit_see_the_same_gust_basis(g1_epp_hand):
    wing = kit_wing_spar_inputs(g1_epp_hand, SETTINGS)
    got, want = wing.gust_basis(), wing_gust_basis(g1_epp_hand)
    for field in ("mtow_kg", "wing_area_m2", "mean_chord_m", "aspect_ratio", "v_cruise_ms"):
        assert getattr(got, field) == pytest.approx(getattr(want, field), rel=REL), field
    torsion = _wing_torsion(wing, SETTINGS)
    assert tuple(g.case for g in torsion.gusts) == wing_gust_cases(got)
    for gust in torsion.gusts:
        assert gust.torque_at(wing.joint_y_m) == pytest.approx(
            aero_torque_nm(wing.mtow_kg, wing.semi_span_m, wing.chord_at, gust.case.q_pa, wing.joint_y_m, SETTINGS,
                           load_factor=gust.case.load_factor), rel=REL)


# Gusts above the limit load factor: up and down (n 7, down 2 - 7 = -5), and up only (n 4.5); n_limit is 4. Task 17b: since the gust
# is capped by the wing's CL_max (Task 13k), g1's own V_C gust no longer exceeds n_limit, so the rules that need a
# governing gust take this stand-in case.
STRONG_GUST = WingGustCase("V_C", 18.0, 15.2, 7.0, 0.7)
GOVERNING_GUST = WingGustCase("V_C", 18.0, 15.2, 4.5, 0.7)  # up only: n 4.5 > n_limit, a spar g1's wing still finds


def test_gust_governed_spar_is_no_lighter_than_without_gusts(g1, monkeypatch):
    sizing, layout, airfoil = g1
    monkeypatch.setattr(tubes, "wing_gust_cases", lambda basis: (GOVERNING_GUST,))
    with_gusts = wing_spar_choice(sizing, layout, airfoil, SETTINGS)
    spar_choice.clear_spar_choice_cache()
    monkeypatch.setattr(tubes, "wing_gust_cases", lambda basis: ())
    baseline = wing_spar_choice(sizing, layout, airfoil, SETTINGS)
    assert wing_spar_mass_kg(with_gusts, SETTINGS) >= wing_spar_mass_kg(baseline, SETTINGS)
    assert with_gusts.centre_moment_nm > baseline.centre_moment_nm  # the socket sees the gust (n 4.5 > n_limit)
    assert with_gusts.pin.load_n >= baseline.pin.load_n  # and so does the R31 pin


def test_plate_loads_take_the_larger_of_n_limit_and_the_gust(g1, monkeypatch):
    sizing = g1[0]
    monkeypatch.setattr(tubes, "wing_gust_cases", lambda basis: (STRONG_GUST,))
    cases = (STRONG_GUST,)
    half_weight = sizing.mtow_kg * G0 * HALF_WING_FRACTION
    up = max(SETTINGS.n_limit, *(c.load_factor for c in cases))
    down = max(SETTINGS.n_limit, *(abs(c.negative_load_factor) for c in cases))
    assert up > SETTINGS.n_limit and down > SETTINGS.n_limit  # the stand-in gust governs both
    assert wing_design_load_factor(sizing, SETTINGS) == pytest.approx(up, rel=REL)
    hover = 2.0 * sizing.vtol_thrust_per_motor_n
    assert wing_shear_n(sizing, SETTINGS) == pytest.approx(max(up * half_weight, hover), rel=REL)
    loads = plate_loads(sizing, SETTINGS)
    assert loads.shear_n == pytest.approx(wing_shear_n(sizing, SETTINGS), rel=REL)
    assert loads.down_n == pytest.approx(down * half_weight, rel=REL)
    legacy = sizing.model_copy(update={"v_cruise_ms": None})  # no cruise speed: n_limit, as before
    assert wing_design_load_factor(legacy, SETTINGS) == SETTINGS.n_limit
    assert plate_loads(legacy, SETTINGS).down_n == pytest.approx(SETTINGS.n_limit * half_weight, rel=REL)


def test_a_gust_no_stock_tube_carries_refuses_with_the_existing_message(g1):
    """The smallest stock tube only: no tube carries the gust and none nests in it, so the refusal is the existing
    text (6b appends the multiplier the tube still needs)."""
    sizing, layout, airfoil = g1
    smallest = SETTINGS.model_copy(update={"tubes": (SETTINGS.tubes[0],)})
    joint = spar_choice._spar_inputs(sizing, layout, airfoil, smallest).joint_m
    with pytest.raises(KitUnavailable) as refused:
        wing_spar_choice(sizing, layout, airfoil, smallest)
    assert str(refused.value).startswith(str(unavailable_at(joint)))


# The real lever paths under these gust cases (task6-logs/lever-walk-*.log, the critic's own decision code):
# g1 is refused at the default knobs and builds at root x1.06 (two root steps).
G1_ROOT_AT_THE_LEVERS_END = 1.06


def _closed_kit(case: str, db_path: Path, overrides: Optional[dict[str, float]] = None):
    """The design as the closure closes it at `overrides` (None: the default knobs), on the layout its kit gate built
    (the margins script's `kit_layout`), and the spar the kit chooses there."""
    closed = size_as_built(CASES[case], overrides, DEFAULT_ASSUMPTIONS, SETTINGS, db_path)
    layout = kit_layout(closed, SETTINGS)
    return closed, layout, wing_spar_choice(closed.sizing, layout, load_airfoil(layout.airfoil), SETTINGS)


def test_g1_at_the_default_knobs_builds_its_wing_without_a_root_step(db_path):
    """Task 17b (rewritten): since the wing's gust is capped by its CL_max (n = 4 governs), g1's wing builds at the
    default knobs: its closure settles on its kit at root x1.00 and steps no root, and the first pass's spar is
    chosen on sizing's own pod. (Before the cap the first pass's kit was refused as a wing capacity failure and the
    closure stepped the root to x1.03; the root step itself: test_root_step.)"""
    from src.tools.fabrication.kit_gate import default_station_layout
    from src.tools.sizing.pod_record import sized_pod

    closed = size_as_built(CASES["g1"], None, DEFAULT_ASSUMPTIONS, SETTINGS, db_path)
    assert closed.built is not None and closed.sizing.root_thickness_scale == 1.0
    assert not any(note.startswith("wing root: thickened from") for note in closed.notes)
    first = size_aircraft(CASES["g1"])
    layout = default_station_layout(first, closed.bom, sized_pod(first), SETTINGS)
    assert wing_spar_choice(first, layout, load_airfoil(first.airfoil), SETTINGS).segments


def _mm(tube) -> tuple[int, int]:
    return round(tube.od_m * 1e3), round(tube.id_m * 1e3)


# The computed kits (task6-logs/final-kits.log). g1 at x1.06: the thicker root admitted a plain 16x14 root tube (spec
# addendum, lever 2 probe), so no member needed an insert. Master merge: on the NextVision Raptor (payload placement
# Task 11c, lighter) g1 at x1.06 closes cycle-resolved on a 12x10 root with a 10x8 insert and a 10x8 member with an
# 8x6 insert (merge-logs/expected-kits-probe.log). Task 13g: the wheeled g1_vtail's row went with it.
EXPECTED_KITS = {
    "g1": ([((12, 10), ((10, 8),)), ((10, 8), ((8, 6),)), ((8, 6), ()), ((6, 4), ()), ((4, 0), ())], (14, 12),
           ("spar root 12 mm with a bonded 10x8 mm insert: insertion ",
            "spar member 2 (10x8 mm, y = 202-348 mm) with a bonded 8x6 mm insert from y = ")),
}


@pytest.mark.parametrize("case, overrides", [
    pytest.param(case, knobs, marks=pytest.mark.xfail(strict=True, reason=(
        "Task 17: EXPECTED_KITS are the round aircraft's spar tubes; on flat pods the wings hold with others")))
    for case, knobs in (("g1", {ROOT_THICKNESS_SCALE_KEY: G1_ROOT_AT_THE_LEVERS_END}),)])
def test_reference_wings_build_under_the_gust_cases(case, overrides, db_path):
    closed, layout, spar = _closed_kit(case, db_path, overrides)
    assert closed.built is not None, closed.notes
    sizing = closed.sizing
    members, socket, notes = EXPECTED_KITS[case]
    assert [(_mm(s.tube), tuple(_mm(i.tube) for i in s.inserts)) for s in spar.segments] == members
    assert _mm(spar.socket) == socket
    got = spar_insert_notes(spar, SETTINGS)
    assert len(got) == len(notes) and all(g.startswith(n) for g, n in zip(got, notes)), got
    torsion = kit_spar_torsion(sizing, layout, SETTINGS)
    boom_y = max((abs(b.y_m) for b in layout.vtol_booms), default=None)
    for segment in spar.segments:
        for y in np.arange(segment.y_start_m, segment.y_end_m, STATION_STEP_M):
            cases = load_cases(sizing.mtow_kg, layout.wing.semi_span_m, float(y), boom_y, torsion, SETTINGS,
                               gusts=torsion.gusts)
            assert tube_ratio(segment_section_at(segment, float(y)), cases, SETTINGS) <= 1.0 + RATIO_EPS, (case, y)


def test_g1_epp_hand_at_the_default_knobs_sizes_with_no_kit(db_path):
    """Task 17b (rewritten): with the gust capped, g1_epp_hand sizes at the default knobs (it was a wing capacity
    sizing failure). Since 2026-12-31 its pod is flat (Task 1 of the hand-launched flat pod plan) and its kit is refused,
    so it closes on the model estimate with no kit; the refusal is the boom-end motor's strike, which that plan's Task 2
    cures (Task 16 before: its pod was round)."""
    closed = size_as_built(CASES["g1_epp_hand"], None, DEFAULT_ASSUMPTIONS, SETTINGS, db_path)
    assert closed.built is None and closed.sizing.structure_source == "model estimate"
    assert closed.notes[0].startswith("structure: model estimate (no kit: EPP belly landing: cruise_motor strikes before the belly pad")


# User decision A (2026-12-18): g1_epp_hand's levers stop past its 9.07 kg hand-launch limit, so it is built for the
# largest V_C gust that closes within it (`as_built.gust_rating`; task6-logs/fix1-rating-g1_epp_hand.log: 15.2 no,
# 7.6 yes, 11.4 no, 9.5 no, then 8.5, 9.0, 9.2, 9.3 and 9.4 yes on the 0.1 m/s grid).
# Task 10: 9.4 -> 9.1 (stiffer V-tail spars); Task 17: 9.1 -> 9.0 (kit pod density at its fixed point, 1.54 kg/m2).
G1_EPP_HAND_RATING_MS = G1_EPP_HAND_GUST_RATING_MS


def test_g1_epp_hand_is_sized_at_its_gust_rating_with_no_kit(db_path):
    """Task 16: at its gust rating g1_epp_hand is sized once on the model estimate and gets no kit; the rating and its
    row stand. (Its rated kit's spar, a plain 18x16 root on a 178 mm kit pod, went with the round kit.) Since
    2026-12-31 its pod is flat, and the kit is refused at the boom-end motor's strike (the plan's Task 2), not for a
    round pod."""
    closed = size_as_built(CASES["g1_epp_hand"], {GUST_RATING_KEY: G1_EPP_HAND_RATING_MS}, DEFAULT_ASSUMPTIONS,
                           SETTINGS, db_path)
    sizing = closed.sizing
    assert closed.built is None and closed.passes == 1 and sizing.gust_rating_ms == G1_EPP_HAND_RATING_MS
    assert closed.notes[0].startswith("structure: model estimate (no kit: EPP belly landing: cruise_motor strikes before the belly pad")
    assert sizing.mtow_kg <= hard_mass_limit(G1_EPP_HAND).kg
    assert [c.gust_ms for c in design_gust_cases(sizing)] == pytest.approx([9.0, 4.5])
    assert ("Gust rating", "rated to 9.0 m/s gust, below STANAG 4703's 15.2 m/s (a gust rating at which the kit "
            "builds; the search does not guarantee it is the highest that builds)") in sizing_summary(sizing)


def test_g1_epp_hand_does_not_close_one_grid_step_above_its_rating(db_path):
    closes = rating_closes(CASES["g1_epp_hand"], {}, DEFAULT_ASSUMPTIONS, SETTINGS, db_path,
                           hard_mass_limit(G1_EPP_HAND).kg)
    assert not closes(round(G1_EPP_HAND_RATING_MS + GUST_RATING_RESOLUTION_MS, 1))


# ---------------------------------------------------------------- Task 6 fix round 1, ruling B2 ---
# A hybrid-sized g1_epp_hand wing (4.3 kg, the 56 mm kit joint; the planform scaled from the 2.32 kg sizing by
# sqrt(MTOW)): before the ruling its refusal quoted "the 25 mm tube needs ×0.84 its bending capacity".
EPP_AT_4_3_KG = dataclasses.replace(
    WingSparInputs(mtow_kg=2.3237523426311046, semi_span_m=1.1677421455811448, joint_y_m=0.056,
                   root_chord_m=0.2594982545735877, aspect_ratio=12.0, v_cruise_ms=18.0,
                   spar_thickness_ratio=0.09162093083582243, flight_q_pa=170.13877148864333,
                   airfoil_name="sd7037",  # g1_epp_hand's wing section (required since Task 9 fix round 1)
                   cl_max=1.1791235672552),  # closed_designs/g1_epp_hand's CL_max (the gust cap, Task 13k)
    mtow_kg=4.3, semi_span_m=1.1677421455811448 * math.sqrt(4.3 / 2.3237523426311046),
    root_chord_m=0.2594982545735877 * math.sqrt(4.3 / 2.3237523426311046))


def test_a_capacity_refusal_never_quotes_a_multiplier_of_one_or_less():
    """Ruling B2: a tube whose flush chain carries the bending is not refused for strength: no multiplier, and the
    binding cause the caller names is the refusal."""
    light = ((1.0, 0.0),)
    plain = capacity_refusal(0.05, 0.02, light, SETTINGS)
    assert getattr(plain, "multiplier", None) is None and "×" not in str(plain)
    binding = KitUnavailable("the deepest root's own refusal")
    assert capacity_refusal(0.05, 0.02, light, SETTINGS, binding=lambda tube: binding) is binding


def test_the_epp_refusal_names_the_binding_cause_not_a_multiplier_below_one():
    with pytest.raises(SparTubeError) as refused:
        epp_wing_spar(EPP_AT_4_3_KG, SETTINGS, insertion=True)
    assert refused.value.bending_multiplier is None
    assert "×0." not in str(refused.value)
    # the 25 mm root carries the joint plainly; what refuses it is its own step-down outboard
    assert "no stock tube fits the wing at y = 0.456 m (the 25x" in str(refused.value)
    assert "root, which carries the bending at the joint)" in str(refused.value)
