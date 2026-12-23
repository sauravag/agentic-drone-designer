"""The loads on the saddle that bolts the wing to a flat pod's top, and the checks that size it. No design uses it
before Task 13. Expected values are worked by hand in the comments, not read back from the code."""

import copy
import dataclasses
import math
import pickle
import random
from types import SimpleNamespace
from typing import Final

import pytest

pytest.importorskip("build123d")
from src.schemas.fabrication import DEFAULT_FABRICATION, PSI_TO_PA
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.fabrication import epp_kit
from src.tools.fabrication import load_case_basis as basis
from src.tools.fabrication.bolt_stock import BOLT_SIZES, DEFAULT_BOLT, M3, M4, M5
from src.tools.fabrication.saddle_checks import (DECK_TAB_BASIS, DECK_TAB_WIDTH_M, LEDGE_DEPTH_BASIS, SHEAR_TAB_BASIS,
                                                 WINGTIP_BASIS, SaddleCase, SaddleGeometry, SaddleRefusal,
                                                 bolt_tension_n, bolt_to_former_m, bolts_without_shear_tabs,
                                                 choose_saddle, saddle_cases, saddle_checks, saddle_frames_m)
from src.tools.fabrication.spar_choice import kit_spar_torsion
from src.tools.fabrication.tubes import NOMINAL_PIN, KitUnavailable, SparPlan, plate_loads
from src.tools.fabrication.wing_parts import socket_axis_m
from src.tools.fabrication.tail_boom import tail_panel_load_n
from src.tools.fabrication.yaw_inertia import mass_pieces, wing_shares, yaw_gyration
from src.tools.sizing.pod_record import record_of
from src.tools.sizing.pod_shape import PodShape
from tests.reference_designs import saved_kit_design

SEED: Final[int] = 7
RANDOM_CASES: Final[int] = 300
S = DEFAULT_FABRICATION
G: Final[SaddleGeometry] = SaddleGeometry(frame_gap_m=0.120, bolt_span_m=0.080, frame_layers=1, bolt=M4)
CASE: Final[SaddleCase] = SaddleCase("lift", 200.0, 6.0, 5.0)
CENTRE_MOMENT_NM: Final[float] = 36.0


def _pull(tension_n: float) -> SaddleCase:
    """A case that pulls each bolt with `tension_n`: lift only, shared by four bolts."""
    return SaddleCase("lift", 4.0 * tension_n, 0.0, 0.0)


def _chosen(tension_n: float, settings=S) -> tuple[str, int]:
    saddle = choose_saddle(0.120, 0.080, (_pull(tension_n),), settings)
    return saddle.bolt.name, saddle.frame_layers


def _ratios(geometry: SaddleGeometry, *cases: SaddleCase) -> dict[str, float]:
    return {check.name: check.ratio for check in saddle_checks(geometry, cases, S)}


# --------------------------------------------------------------------------------------- one bolt's load ---
def test_bolt_tension_by_hand() -> None:
    # fore frame 200/2 + 6/0.120 = 150 N, two bolts: 75 N; roll 5/(2 x 0.080) = 31.25 N
    assert bolt_tension_n(SaddleCase("x", 200.0, 6.0, 5.0), G) == pytest.approx(106.25)


@pytest.mark.parametrize(("pitch", "roll"), [(6.0, -5.0), (-6.0, 5.0), (-6.0, -5.0)])
def test_the_moments_direction_does_not_matter(pitch: float, roll: float) -> None:
    """One frame, and one side, always takes the moment's pull."""
    assert bolt_tension_n(SaddleCase("x", 200.0, pitch, roll), G) == pytest.approx(106.25)


def test_a_download_pulls_the_bolts_by_its_moments_only() -> None:
    # the base bears on the deck: 6/0.120/2 = 25 N of pitch and 31.25 N of roll
    assert bolt_tension_n(SaddleCase("download", -200.0, 6.0, 5.0), G) == pytest.approx(56.25)


def test_the_four_bolts_balance_any_load() -> None:
    """Statics, not the formula: four corner forces in a rigid pattern carry the lift and both moments, and none of
    them exceeds the tension the code gives."""
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        gap, span = rnd.uniform(0.05, 0.4), rnd.uniform(0.04, 0.3)
        lift, pitch, roll = rnd.uniform(0.0, 900.0), rnd.uniform(-60.0, 60.0), rnd.uniform(-60.0, 60.0)
        corners = {(x, y): lift / 4 + pitch * x / gap**2 + roll * y / span**2
                   for x in (-gap / 2, gap / 2) for y in (-span / 2, span / 2)}
        assert sum(corners.values()) == pytest.approx(lift, abs=1e-6)
        assert sum(f * x for (x, _), f in corners.items()) == pytest.approx(pitch, abs=1e-6)
        assert sum(f * y for (_, y), f in corners.items()) == pytest.approx(roll, abs=1e-6)
        tension = bolt_tension_n(SaddleCase("x", lift, pitch, roll), SaddleGeometry(gap, span, 1, M4))
        assert tension == pytest.approx(max(corners.values()), rel=1e-9)


# ---------------------------------------------------------------------------------------------- strength ---
def test_m4_carries_that_load() -> None:
    ratios = _ratios(G, CASE)
    assert ratios["bolt tension"] == pytest.approx(106.25 / 273.8, rel=1e-3)   # 7.750 mm2 x 53 MPa / 1.5
    assert ratios["frame ledge bearing"] == pytest.approx(106.25 / 135.0, rel=1e-3)  # (9 - 4.5) x 3 mm x 15 MPa / 1.5
    assert max(ratios.values()) == ratios["frame ledge bearing"]


def test_the_other_checks_by_hand() -> None:
    ratios = _ratios(G, CASE)
    # two planes 2 x 4 = 8 mm deep in 3 mm ply: 48 mm2 x 7 MPa / 1.5 = 224 N
    assert ratios["frame ledge shear"] == pytest.approx(106.25 / 224.0, rel=1e-6)
    # across the deck's plies: pi x 14 x 3 = 131.95 mm2 x 540 psi (3.7232 MPa) / 1.5 = 327.5 N
    assert ratios["nut-plate punch-through"] == pytest.approx(106.25 / 327.5, rel=1e-3)
    # 6 x 106.25 x 1.7 / (14 x 3^2) = 8.601 MPa against 23.442 / 1.5 = 15.628 MPa; a = 3 / 2 + 0.2 mm
    assert ratios["deck bending"] == pytest.approx(8.601 / 15.628, rel=1e-3)
    # 212.5 N on two 30 x 3 mm tabs = 1.1806 MPa against 3.7232 / 1.5 = 2.4821 MPa
    assert ratios["deck tabs in the formers"] == pytest.approx(1.1806 / 2.4821, rel=1e-3)
    assert ratios["shear-tab bearing"] == ratios["shear-tab shear"] == 0.0 and len(ratios) == 8


# ------------------------------------------------------------------------------ the loads along and across ---
def test_one_frames_shear_tabs_carry_the_whole_fore_and_aft_load() -> None:
    ratios = _ratios(G, SaddleCase("x", 0.0, 0.0, 0.0, fore_aft_n=120.0))
    # broadside: 120 N on two 20 x 3 mm tabs = 1 MPa, of 15 / 1.5 = 10 MPa in bearing and 3.7232 / 1.5 = 2.4821 MPa
    # across the plies
    assert ratios["shear-tab bearing"] == pytest.approx(0.1)
    assert ratios["shear-tab shear"] == pytest.approx(1.0 / 2.4821, rel=1e-4)
    assert ratios["bolt tension"] == 0.0


def test_sideways_load_and_yaw_bear_on_the_shear_tabs_edges() -> None:
    ratios = _ratios(G, SaddleCase("x", 0.0, 0.0, 0.0, side_n=-15.0, yaw_nm=3.6))
    # 15 + 3.6 / 0.120 = 45 N on two 3 x 3 mm edges = 2.5 MPa of 10; in the sheet's plane 45 / 120 mm2 of 7 / 1.5 MPa
    assert ratios["shear-tab bearing"] == pytest.approx(0.25)
    assert ratios["shear-tab shear"] == pytest.approx(0.375 / (7.0 / 1.5))
    doubled = _ratios(dataclasses.replace(G, frame_layers=2), SaddleCase("x", 0.0, 0.0, 0.0, side_n=45.0))
    assert doubled["shear-tab bearing"] == pytest.approx(0.125)


def test_a_wider_shear_tab_carries_more_fore_and_aft() -> None:
    case = SaddleCase("x", 0.0, 0.0, 0.0, fore_aft_n=90.0)
    wide = _ratios(dataclasses.replace(G, shear_tab_width_m=0.040), case)
    assert wide["shear-tab shear"] == pytest.approx(0.5 * _ratios(G, case)["shear-tab shear"])


def test_the_bolts_alone_by_hand() -> None:
    case = SaddleCase("x", 200.0, 6.0, 5.0, fore_aft_n=60.0, side_n=80.0, yaw_nm=3.0)
    # each bolt: hypot(60, 80) / 4 = 25 N, and yaw at half the bolts' diagonal, 72.11 mm: 3 / (4 x 0.07211) = 10.40 N
    shear = 35.40
    # M4 root 7.750 mm2: 106.25 N is 13.71 of 53 MPa, the shear 4.568 of 30.60 MPa; 1.5 x hypot = 0.4481
    lost = bolts_without_shear_tabs(G, (case,), S)
    assert lost.ratio == pytest.approx(1.5 * math.hypot(13.710 / 53.0, shear / 7.750 / 30.60), rel=1e-3)
    assert lost.name == "bolts without shear tabs" and lost.case == "x"
    # with no tension the shank's bearing in the 3 mm deck governs: 22.5 N of 4 x 3 mm2 x 10 MPa = 120 N, against
    # 22.5 N of the root's 7.750 mm2 x 30.60 / 1.5 MPa = 158 N
    alone = bolts_without_shear_tabs(G, (SaddleCase("y", 0.0, 0.0, 0.0, fore_aft_n=90.0),), S)
    assert alone.ratio == pytest.approx(22.5 / 120.0, rel=1e-6)


def test_losing_the_shear_tabs_refuses_nothing() -> None:
    """It is a reported margin: the choice looks at the intact saddle only."""
    case = SaddleCase("x", 4.0 * 100.0, 0.0, 0.0, fore_aft_n=240.0, yaw_nm=8.0)
    saddle = choose_saddle(0.120, 0.080, (case,), S)
    assert saddle.bolt == M3 and bolts_without_shear_tabs(saddle, (case,), S).ratio > 1.0


def test_a_shear_load_no_tab_carries_is_refused_by_name() -> None:
    with pytest.raises(SaddleRefusal, match=r"shear-tab bearing \(sideways, 0 N a bolt\)"):
        choose_saddle(0.120, 0.080, (SaddleCase("sideways", 0.0, 0.0, 0.0, side_n=400.0), _pull(10.0)), S)


def test_a_second_frame_layer_halves_the_ledges_stress_and_moves_the_bolt_inboard() -> None:
    one, two = _ratios(G, CASE), _ratios(dataclasses.replace(G, frame_layers=2), CASE)
    for name in ("frame ledge bearing", "frame ledge shear"):
        assert two[name] == pytest.approx(one[name] / 2)
    assert two["deck bending"] == pytest.approx(one["deck bending"] * 3.2 / 1.7)  # 6 / 2 + 0.2 against 3 / 2 + 0.2 mm
    assert two["bolt tension"] == one["bolt tension"]


def test_the_worst_case_governs_every_check() -> None:
    light, heavy = SaddleCase("light", 50.0, 1.0, 1.0), SaddleCase("heavy", 200.0, 6.0, 5.0)
    assert _ratios(G, light, heavy) == _ratios(G, heavy, light) == _ratios(G, heavy)
    shoved = SaddleCase("shoved", 0.0, 0.0, 0.0, fore_aft_n=50.0)  # each check has its own worst case
    named = {check.name: check.case for check in saddle_checks(G, (heavy, shoved), S)}
    assert named["deck bending"] == "heavy" and named["shear-tab shear"] == "shoved"


def test_loads_across_the_deck_never_take_more_than_the_plies_glue_lines() -> None:
    """The settings' 7 MPa is panel shear in the sheet's own plane. A weaker setting still counts."""
    strong, weak = (S.model_copy(update={"ply_shear_allow_pa": value}) for value in (20e6, 1e6))
    by_name = [{c.name: c.ratio for c in saddle_checks(G, (CASE,), s)} for s in (S, strong, weak)]
    for name in ("nut-plate punch-through", "deck tabs in the formers"):
        assert by_name[1][name] == by_name[0][name] < by_name[2][name]
    assert by_name[1]["frame ledge shear"] < by_name[0]["frame ledge shear"]


# ------------------------------------------------------------------------------------------- the choice ---
def test_the_smallest_bolt_that_passes_is_chosen_then_a_second_frame_layer() -> None:
    assert _chosen(100.0) == ("M3", 1)  # bearing (7 - 3.4) x 3 x 10 = 108 N
    assert _chosen(109.0) == ("M4", 1)  # bearing (9 - 4.5) x 3 x 10 = 135 N
    # a ledge half as strong bears 54 N under an M3 and 67.5 N under an M4 or M5, and twice that doubled. The doubled
    # frame's deck takes 15.628 x b x 9 / (6 x 3.2) N: 91.6 for the M3 (b 12.5), 102.6 for the M4, 109.9 for the M5
    soft = S.model_copy(update={"ply_bearing_allow_pa": 7.5e6})
    assert [_chosen(t, soft) for t in (67.0, 68.0, 100.0, 105.0)] == [("M4", 1), ("M3", 2), ("M4", 2), ("M5", 2)]


def test_an_m5_is_chosen_where_only_its_nut_plate_is_wide_enough() -> None:
    # stronger ledges, and the bolt 1.5 + 0.9 = 2.4 mm off the former: the deck takes 15.628 x b x 9 / (6 x 2.4) N,
    # 122.1 for the M3, 136.7 for the M4 and 146.5 for the M5
    settings = S.model_copy(update={"fit_clearance_m": 0.0009, "ply_bearing_allow_pa": 30e6})
    assert [_chosen(t, settings) for t in (120.0, 136.0, 140.0)] == [("M3", 1), ("M4", 1), ("M5", 1)]


def test_nothing_passing_is_a_readable_refusal() -> None:
    cases = (_pull(50.0), SaddleCase("unsymmetrical lift", 4.0 * 200.0, 0.0, 0.0))
    with pytest.raises(SaddleRefusal) as caught:
        choose_saddle(0.120, 0.080, cases, S)
    text = str(caught.value)
    assert isinstance(caught.value, KitUnavailable) and caught.value.cause == "saddle"
    # the nearest to passing is a single frame: bearing 200 / 135 = 1.48 on an M4 or M5; doubled, the deck is at 1.82
    for words in ("wing saddle", "M5", "frame ledge bearing", "1.48", "unsymmetrical lift", "200 N"):
        assert words in text, words
    for twin in (copy.copy(caught.value), pickle.loads(pickle.dumps(caught.value))):
        assert str(twin) == text and twin.cause == "saddle"


def test_a_load_exactly_at_the_limit_passes() -> None:
    assert _chosen(135.0) == ("M4", 1)
    with pytest.raises(SaddleRefusal):
        _chosen(135.1)


def test_the_choice_is_the_first_that_passes_on_random_loads() -> None:
    rnd = random.Random(SEED)
    ladder = [(layers, bolt) for layers in (1, 2) for bolt in BOLT_SIZES]
    refused = 0
    for _ in range(RANDOM_CASES):
        gap, span = rnd.uniform(0.07, 0.2), rnd.uniform(0.06, 0.12)
        cases = tuple(SaddleCase(str(k), rnd.uniform(-200.0, 300.0), rnd.uniform(0.0, 12.0), rnd.uniform(0.0, 12.0),
                                 rnd.uniform(0.0, 120.0), rnd.uniform(0.0, 40.0), rnd.uniform(0.0, 4.0))
                      for k in range(3))
        passing = [SaddleGeometry(gap, span, layers, bolt) for layers, bolt in ladder
                   if max(c.ratio for c in saddle_checks(SaddleGeometry(gap, span, layers, bolt), cases, S)) <= 1.0]
        if passing:
            assert choose_saddle(gap, span, cases, S) == passing[0]
        else:
            refused += 1
            with pytest.raises(SaddleRefusal):
                choose_saddle(gap, span, cases, S)
    assert 60 < refused < 240  # the sample holds both outcomes


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_non_physical_spans_are_refused(bad: float) -> None:
    for gap, span in ((bad, 0.080), (0.120, bad)):
        with pytest.raises(ValueError, match="saddle"):
            SaddleGeometry(gap, span, 1, M4)
        with pytest.raises(ValueError, match="saddle"):
            choose_saddle(gap, span, (CASE,), S)


def test_a_case_that_is_no_number_and_a_saddle_without_cases_or_layers_are_refused() -> None:
    for place in range(6):
        for bad in (math.nan, math.inf):
            with pytest.raises(ValueError, match="lift"):
                SaddleCase("lift", *(bad if k == place else 0.0 for k in range(6)))
    for check in (saddle_checks, bolts_without_shear_tabs):
        with pytest.raises(ValueError, match="no load case"):
            check(G, (), S)
    for geometry in ((0.1, 0.1, 0, M4), (0.1, 0.1, 1, M4, 0.0), (0.1, 0.1, 1, M4, math.nan)):
        with pytest.raises(ValueError, match="saddle"):
            SaddleGeometry(*geometry)


# -------------------------------------------------------------------------------------- a design's loads ---
def _on_flat_pod(case: str, pod: PodShape) -> tuple[SizingOutput, AircraftLayout]:
    sizing = saved_kit_design(case)[1].model_copy(update={
        "pod": record_of(pod), "fuselage_diameter_m": pod.equivalent_diameter_m, "fuselage_length_m": pod.length_m})
    return sizing, layout_from_sizing(sizing, 0.30)


def _spar(layout: AircraftLayout) -> SparPlan:
    """A 14 mm socket, the pin at 70 % and the bolt at 47.5 % of the chord. Only what the saddle reads is filled in."""
    socket = next(tube for tube in S.tubes if tube.od_m == pytest.approx(0.014))
    return SparPlan(segments=(), socket=socket, joint_y_m=0.5 * layout.pod.width_m, insertion_m=0.05,
                    centre_moment_nm=CENTRE_MOMENT_NM, pin=NOMINAL_PIN, bolt=DEFAULT_BOLT)


@pytest.fixture(scope="module")
def g1() -> tuple[SizingOutput, AircraftLayout, SparPlan]:
    sizing, layout = _on_flat_pod("g1", PodShape.flat(0.111, 0.106, 0.687))
    return sizing, layout, _spar(layout)


@pytest.fixture(scope="module")
def g2() -> tuple[SizingOutput, AircraftLayout, SparPlan]:
    sizing, layout = _on_flat_pod("g2_vtail", PodShape.flat(0.167, 0.219, 1.581))
    return sizing, layout, _spar(layout)


def _by_name(design: tuple[SizingOutput, AircraftLayout, SparPlan]) -> dict[str, SaddleCase]:
    return {case.name: case for case in saddle_cases(*design, S)}


def _spar_x_m(layout: AircraftLayout) -> float:
    return socket_axis_m(layout, 0.0)[0]


def _height_m(layout: AircraftLayout) -> float:
    """The spar's axis above the pod's top."""
    return socket_axis_m(layout, 0.0)[1] - 0.5 * layout.pod.height_m


def test_the_cases_are_lift_download_unsymmetrical_and_hover(g1: tuple, g2: tuple) -> None:
    common = ["lift", "download", "unsymmetrical lift", "lateral gust", "wingtip touching"]
    assert list(_by_name(g1)) == common  # no lift rotors, no hover
    assert list(_by_name(g2)) == [*common, "hover, one rotor out", "hover, full roll", "hover, full pitch"]


def test_the_frames_stand_either_side_of_the_socket_and_the_pin(g1: tuple) -> None:
    _, layout, spar = g1
    fore, aft = saddle_frames_m(layout, spar, S)
    # fore: 7 mm of socket and 10 mm clear of its axis, where the wing's sweep brings that foremost; aft: 10 mm behind
    # the pin; both to the middle of the 3 mm ply
    chord = layout.wing.root_chord_m
    foremost = min(socket_axis_m(layout, y)[0] for y in (0.0, spar.joint_y_m))
    assert fore == pytest.approx(foremost - 0.017 + 0.0015, abs=1e-9)
    assert aft == pytest.approx(layout.wing.x_le_root_m + 0.70 * chord + 0.010 + 0.0015, abs=1e-6)


def test_lift_and_download_are_both_wings_at_their_load_factors(g1: tuple) -> None:
    sizing, layout, spar = g1
    loads, cases = plate_loads(sizing, S), _by_name(g1)
    assert cases["lift"].lift_n == pytest.approx(2.0 * loads.shear_n)
    assert cases["download"].lift_n == pytest.approx(-2.0 * loads.down_n)
    assert cases["lift"].roll_nm == cases["download"].roll_nm == 0.0
    middle = 0.5 * sum(saddle_frames_m(layout, spar, S))
    torsion, joint = kit_spar_torsion(sizing, layout, S), spar.joint_y_m
    torque = max(torsion.flight_torque_at(joint), *(gust.torque_at(joint) for gust in torsion.gusts))
    offset = middle - _spar_x_m(layout)
    assert offset > 0.02  # the lift acts well ahead of the saddle's middle
    assert cases["lift"].pitch_nm == pytest.approx(2.0 * torque + 2.0 * loads.shear_n * offset)
    assert cases["download"].pitch_nm == pytest.approx(2.0 * torque + 2.0 * loads.down_n * offset)


def test_unsymmetrical_lift_rolls_the_saddle_by_a_quarter_of_the_centre_moment(g1: tuple) -> None:
    cases = _by_name(g1)
    assert cases["unsymmetrical lift"].roll_nm == pytest.approx(0.25 * CENTRE_MOMENT_NM) == pytest.approx(9.0)
    # 100 % of one wing's lift and 75 % of the other's
    assert cases["unsymmetrical lift"].lift_n == pytest.approx(1.75 / 2.0 * cases["lift"].lift_n)
    assert cases["unsymmetrical lift"].pitch_nm < cases["lift"].pitch_nm


def test_at_the_stall_the_lift_leans_forward_and_outweighs_the_drag(g1: tuple) -> None:
    sizing = g1[0]
    # Helmbold at AR 12: 2 pi x 12 / (2 + sqrt(148)) = 5.3227 per rad; CL 1.1791 is 0.22153 rad, sine 0.21972
    lean = 0.21972
    cases = _by_name(g1)
    for name in ("lift", "download", "unsymmetrical lift"):
        assert cases[name].fore_aft_n == pytest.approx(abs(cases[name].lift_n) * lean, rel=1e-4)
    assert cases["unsymmetrical lift"].yaw_nm == pytest.approx(9.0 * lean, rel=1e-4)
    drag_over_lift = sizing.cd0 / sizing.cl_max + sizing.cl_max / (math.pi * sizing.oswald_e * sizing.aspect_ratio)
    assert drag_over_lift < 0.5 * lean  # even with the whole aircraft's drag on the wing


def test_the_lean_never_adds_to_a_flight_cases_pitch(g1: tuple, g2: tuple) -> None:
    """It tips the nose down and the lift's offset tips it up, so leaving it out is safe while its moment is smaller."""
    for design in (g1, g2):
        _, layout, spar = design
        lift = _by_name(design)["lift"]
        offset = 0.5 * sum(saddle_frames_m(layout, spar, S)) - _spar_x_m(layout)
        assert 0.0 < lift.fore_aft_n * _height_m(layout) < lift.lift_n * offset


def test_a_lateral_gust_puts_the_wings_inertia_on_the_saddle(g1: tuple) -> None:
    sizing, layout, _ = g1
    case, (fin,) = _by_name(g1)["lateral gust"], [t for t in layout.tail_surfaces if t.is_vertical]
    fin_n = tail_panel_load_n(sizing, layout, fin, S)
    wing_kg = sizing.empty_mass_breakdown["wing"]
    assert case.side_n == pytest.approx(fin_n * wing_kg / sizing.mtow_kg)
    assert case.lift_n == pytest.approx(sizing.mtow_kg * 9.80665)
    assert case.roll_nm == pytest.approx(case.side_n * _height_m(layout))
    # by hand: the wing is a strip, m b^2 / 12, and the yaw's lever and inertia are the gust rule's own estimate
    gyration = yaw_gyration(sizing, layout, fin)
    span = 2.0 * layout.wing.semi_span_m * math.cos(math.radians(3.0))
    pieces = mass_pieces(sizing, layout)
    x_cg = sum(p.mass_kg * p.x_m for p in pieces) / sizing.mtow_kg
    wing_izz = wing_kg * (span**2 / 12.0 + (layout.wing.x_ac_m - x_cg) ** 2)
    expected = fin_n * gyration.arm_m * wing_izz / (sizing.mtow_kg * gyration.radius_m**2)
    assert case.yaw_nm == pytest.approx(expected, rel=1e-6)


def test_a_record_without_masses_gives_the_wing_the_whole_gust(g1: tuple) -> None:
    sizing, layout, spar = g1
    bare = sizing.model_copy(update={"empty_mass_breakdown": {}})
    case = next(c for c in saddle_cases(bare, layout, spar, S) if c.name == "lateral gust")
    known = _by_name(g1)["lateral gust"]
    assert case.side_n > known.side_n and case.yaw_nm > known.yaw_nm


def test_lift_booms_count_as_the_wings(g2: tuple) -> None:
    sizing, layout, _ = g2
    mass_share, yaw_share = wing_shares(sizing, layout)
    masses = sizing.empty_mass_breakdown
    assert mass_share == pytest.approx((masses["wing"] + masses["vtol_system"]) / sizing.mtow_kg)
    assert mass_share < yaw_share < 1.0


def test_a_wingtip_that_touches_first(g1: tuple) -> None:
    sizing, layout, _ = g1
    weight, half_span = sizing.mtow_kg * 9.80665, layout.wing.semi_span_m
    case = _by_name(g1)["wingtip touching"]
    # a third of the weight on the tip, dragging at 0.5
    assert (case.lift_n, case.fore_aft_n) == pytest.approx((weight, weight / 6.0))
    assert (case.roll_nm, case.yaw_nm) == pytest.approx((weight / 3.0 * half_span, weight / 6.0 * half_span))
    # the drag acts at the spar's height over the deck, on top of the lift's own pitch at 1 g
    level_nm = _by_name(g1)["lateral gust"].pitch_nm
    assert case.pitch_nm - level_nm == pytest.approx(weight / 6.0 * _height_m(layout))


def test_an_epp_belly_landing_shoves_the_wing_forward(g1: tuple, monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, layout, spar = g1
    assert "belly landing" not in _by_name(g1)  # a runway design's gear has no sourced stroke (ruling K-54)
    monkeypatch.setattr(epp_kit, "is_epp", lambda _s: True)
    monkeypatch.setattr(epp_kit, "booked_block_sizes", lambda _s: SimpleNamespace(pad_thickness_m=0.0225))
    case = next(c for c in saddle_cases(sizing, layout, spar, S) if c.name == "belly landing")
    # 2.1336 m/s stopped over half of 22.5 mm: 202.32 m/s2, and 9.81 of gravity
    down = sizing.empty_mass_breakdown["wing"] * (202.32 + 9.807)
    assert case.lift_n == pytest.approx(-down, rel=1e-4) and case.fore_aft_n == pytest.approx(0.5 * down, rel=1e-4)
    offset = 0.5 * sum(saddle_frames_m(layout, spar, S)) - _spar_x_m(layout)
    assert case.pitch_nm == pytest.approx(down * (offset + 0.5 * _height_m(layout)), rel=1e-4)


def test_the_hover_cases_are_the_rotors_own_statics(g2: tuple) -> None:
    sizing, layout, spar = g2
    cases, thrust = _by_name(g2), sizing.vtol_thrust_per_motor_n
    middle = 0.5 * sum(saddle_frames_m(layout, spar, S))
    xs, y = sorted({x for x, _, _ in layout.rotor_positions}), abs(layout.rotor_positions[0][1])
    fore, aft = middle - xs[0], xs[1] - middle
    one_out, roll, pitch = (cases[f"hover, {name}"] for name in ("one rotor out", "full roll", "full pitch"))
    assert (one_out.lift_n, roll.lift_n, pitch.lift_n) == pytest.approx((3 * thrust, 2 * thrust, 2 * thrust))
    assert (one_out.roll_nm, roll.roll_nm, pitch.roll_nm) == pytest.approx((thrust * y, 2 * thrust * y, 0.0))
    # the worse rotor to lose; the two of one side; the two of the longer arm
    assert one_out.pitch_nm == pytest.approx(thrust * max(abs(2 * aft - fore), abs(2 * fore - aft)))
    assert roll.pitch_nm == pytest.approx(thrust * abs(aft - fore))
    assert pitch.pitch_nm == pytest.approx(2 * thrust * max(fore, aft))


def test_a_flight_case_leaves_the_hover_torque_out(g2: tuple) -> None:
    """The rotors' torque belongs to the hover cases, not on top of a gust."""
    sizing, layout, _ = g2
    cases = _by_name(g2)
    assert kit_spar_torsion(sizing, layout, S).hover_torque_nm > 0.25 * cases["lift"].pitch_nm
    without = dataclasses.replace(layout, vtol_booms=())
    assert saddle_cases(sizing, without, _spar(layout), S)[:1] == (cases["lift"],)


# --------------------------------------------------------------------------------------------- the sources ---
def test_every_saddle_figure_has_its_source_or_says_stand_in() -> None:
    figures = {name: (value, text) for name, value, text in basis.figures()}
    value, text = figures["UNSYMMETRICAL_WING_LOAD_FRACTION"]
    assert value == basis.UNSYMMETRICAL_WING_LOAD_FRACTION == 0.75
    for words in ("23.349(a)(2)", "1-1-11 edition", "75 percent of this load acts on the other side", "govinfo.gov",
                  "Condition A", "CS-VLA 349"):
        assert words in text, words
    value, text = figures["PLY_ROLLING_SHEAR_ALLOW_PA"]
    # ANC-18: birch's 1,630 psi of shear parallel to the grain, a third of it, rounded down
    assert value == basis.PLY_ROLLING_SHEAR_ALLOW_PA == 540.0 * PSI_TO_PA
    assert 540.0 <= 1630.0 / 3.0 < 550.0
    for words in ("Table 2-12", "Table 2-6", "1,630", "One-third"):
        assert words in text, words
    assert figures["GROUND_FRICTION_COEFFICIENT"][0] == 0.5
    assert "23.561(c)(3)(ii)" in figures["GROUND_FRICTION_COEFFICIENT"][1]
    assert all("stand-in" in text for text in (DECK_TAB_BASIS, LEDGE_DEPTH_BASIS, SHEAR_TAB_BASIS, WINGTIP_BASIS))
    assert (DECK_TAB_WIDTH_M, G.shear_tab_width_m) == (0.030, 0.020)


def test_the_bolt_stands_half_the_frame_and_the_fit_clearance_off_the_former() -> None:
    assert bolt_to_former_m(1, S) == pytest.approx(0.0017) and bolt_to_former_m(2, S) == pytest.approx(0.0032)


def test_the_bolts_thread_roots_are_the_ones_the_checks_assume() -> None:
    # d3 = d - 1.226869 P: 2.3866, 3.1412 and 4.0185 mm
    areas = [bolt.thread_root_area_m2 * 1e6 for bolt in (M3, M4, M5)]
    assert areas == pytest.approx([4.473, 7.750, 12.683], rel=1e-3)
