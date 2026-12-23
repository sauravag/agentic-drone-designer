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
from src.schemas.fabrication import DEFAULT_FABRICATION, PSI_TO_PA, FabricationSettings, SheetStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.fabrication import epp_kit
from src.tools.fabrication import load_case_basis as basis
from src.tools.fabrication import saddle_checks as saddle_checks_module
from src.tools.fabrication.bolt_stock import DEFAULT_BOLT, LARGE_WASHERS, LARGE_WASHERS_BASIS, M4, M5
from src.tools.fabrication.saddle_checks import (FRAME_DEPTH_BASIS, FRAME_SLITS_BASIS, NOT_CHECKED, RATIO_LIMIT,
                                                 RATIO_LIMIT_BASIS, SADDLE_BOLTS_BASIS, SHEAR_TAB_BASIS, WINGTIP_BASIS,
                                                 SaddleCase, SaddleGeometry, SaddleRefusal, SaddleSeat, _candidates,
                                                 _plate_pull_n, bolt_tension_n, bolt_to_former_m,
                                                 bolts_without_shear_tabs, choose_saddle, design_saddle, saddle_band_m,
                                                 saddle_cases, saddle_checks, saddle_frames_m)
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
# a 111 mm pod's saddle: plates 108 mm apart, a 6 mm deck, 15 mm of frame under the washers
G: Final[SaddleGeometry] = SaddleGeometry(
    frame_gap_m=0.120, bolt_span_m=0.080, bolt=M4, plate_span_m=0.108, frame_depth_m=0.015, deck_thickness_m=0.006,
    deck_tab_width_m=0.024, former_head_m=0.009, former_post_m=0.003)
CASE: Final[SaddleCase] = SaddleCase("lift", 200.0, 6.0, 5.0)
CENTRE_MOMENT_NM: Final[float] = 36.0
# g1's pod, 111 x 106 mm with 13.25 mm corners, and room for deep frames
SEAT: Final[SaddleSeat] = SaddleSeat(PodShape.flat(0.111, 0.106, 0.687).full_section, 0.030)


def _pull(tension_n: float) -> SaddleCase:
    """A case that pulls each bolt with `tension_n`: lift only, shared by four bolts."""
    return SaddleCase("lift", 4.0 * tension_n, 0.0, 0.0)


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
        saddle = dataclasses.replace(G, frame_gap_m=gap, bolt_span_m=span)
        tension = bolt_tension_n(SaddleCase("x", lift, pitch, roll), saddle)
        assert tension == pytest.approx(max(corners.values()), rel=1e-9)


# ---------------------------------------------------------------------------------------------- strength ---
def test_m4_carries_that_load() -> None:
    ratios = _ratios(G, CASE)
    assert ratios["bolt tension"] == pytest.approx(106.25 / 273.8, rel=1e-3)   # 7.750 mm2 x 53 MPa / 1.5
    # the least large M4 washer, 11.57 mm, on two 3 mm sheets 4.5 mm apart: 50.92 mm2 x 15 MPa / 1.5
    assert ratios["frame bearing under the washer"] == pytest.approx(106.25 / 509.2, rel=1e-3)
    assert max(ratios.values()) < 0.85


def test_the_decks_checks_by_hand() -> None:
    ratios = _ratios(G, CASE)
    # nut's washer on wood: pi / 4 x (11.57^2 - 4.5^2) = 89.23 mm2; 1.191 MPa of 9.515 / 1.5
    assert ratios["deck crushing under the nut's washer"] == pytest.approx(1.1907 * 1.5 / 9.5148, rel=1e-3)
    # peak shear on the washer's rim: 1.5 x 106.25 / (pi x 11.57 x 6) = 0.7308 MPa of 3.7232 / 1.5
    assert ratios["nut-washer punch-through"] == pytest.approx(0.7308 * 1.5 / 3.7232, rel=1e-3)
    # arm: 2.25 of slit, 3 of frame, 0.2 of fit, 1.5 to the former's middle = 6.95 mm. The 24 mm tab holds all over,
    # less the 4.5 mm hole: 6 x 106.25 x 6.95 / (19.5 x 36) = 6.311 MPa of 40.13 at the limit load
    assert ratios["deck bending"] == pytest.approx(6.311 / 40.127, rel=1e-3)
    # 1.5 x 106.25 / (24 x 6) = 1.1068 MPa of 3.7232 / 1.5
    assert ratios["deck tabs in the formers"] == pytest.approx(1.1068 * 1.5 / 3.7232, rel=1e-3)


def test_the_formers_wood_round_the_decks_tabs_by_hand() -> None:
    ratios = _ratios(G, CASE)
    # a 24 mm beam, 9 mm deep and 3 thick, evenly loaded: 6 x (106.25 x 24 / 8) / (3 x 81) = 7.870 MPa of 19.719 / 1.5
    assert ratios["former over the deck's tabs"] == pytest.approx(7.870 * 1.5 / 19.719, rel=1e-3)
    # half of it in each 3 x 3 mm post: 5.903 MPa of 23.442 / 1.5
    assert ratios["former beside the deck's tabs"] == pytest.approx(5.903 * 1.5 / 23.442, rel=1e-3)


def test_the_end_frames_bending_by_hand() -> None:
    ratios = _ratios(G, CASE)
    # the plate, 54 mm out, against the bolt, 40 mm out: 75 + 31.25 x 40 / 54 = 98.15 N, 14 mm away: 1,374 N mm on two
    # 3 mm sheets 15 mm deep: 6 x 1374 / (6 x 225) = 6.107 MPa of 19.719 / 1.5
    assert ratios["frame bending"] == pytest.approx(6.107 * 1.5 / 19.719, rel=1e-3)
    assert ratios["frame shear"] == pytest.approx(1.5 * 98.15 / 90.0 * 1.5 / 7.0, rel=1e-3)
    assert ratios["shear-tab bearing"] == ratios["shear-tab shear"] == 0.0 and len(ratios) == 12


def test_a_frame_and_its_bolts_balance_any_load() -> None:
    """Statics: two plates pull up on a frame and two bolts hold it down; the forces and their moments cancel."""
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        gap, span, plates = rnd.uniform(0.05, 0.4), rnd.uniform(0.04, 0.09), rnd.uniform(0.09, 0.12)
        case = SaddleCase("x", rnd.uniform(0.0, 900.0), rnd.uniform(0.0, 40.0), rnd.uniform(0.0, 40.0))
        even, roll = 0.5 * (case.lift_n / 2 + case.pitch_nm / gap), 0.5 * case.roll_nm
        pull = _plate_pull_n(case, gap, span, plates)
        bolts = (even + roll / span, even - roll / span)
        ends = (pull, 2 * even - pull)
        assert sum(bolts) == pytest.approx(sum(ends))
        assert (bolts[0] - bolts[1]) * span / 2 == pytest.approx(roll)
        assert (ends[0] - ends[1]) * plates / 2 == pytest.approx(roll)


# ------------------------------------------------------------------------------ the loads along and across ---
def test_one_shear_tab_carries_the_whole_fore_and_aft_load() -> None:
    ratios = _ratios(G, SaddleCase("x", 0.0, 0.0, 0.0, fore_aft_n=90.0))
    # broadside, 30 mm wide: in the 6 mm deck 0.5 MPa of 15 / 1.5; across its own 3 mm, 1.5 x 1 MPa of 3.7232 / 1.5
    assert ratios["shear-tab bearing"] == pytest.approx(0.05)
    assert ratios["shear-tab shear"] == pytest.approx(1.5 * 1.5 / 3.7232, rel=1e-4)
    assert ratios["bolt tension"] == ratios["frame bending"] == 0.0


def test_sideways_load_and_yaw_bear_on_the_edges_of_one_frames_tabs() -> None:
    ratios = _ratios(G, SaddleCase("x", 0.0, 0.0, 0.0, side_n=-15.0, yaw_nm=3.6))
    # 15 + 3.6 / 0.120 = 45 N on two 3 x 6 mm edges = 1.25 MPa of 10; in the plane of the sheets 1.5 x 45 / 180 MPa of 7
    assert ratios["shear-tab bearing"] == pytest.approx(0.125)
    assert ratios["shear-tab shear"] == pytest.approx(0.375 * 1.5 / 7.0)


def test_a_wider_shear_tab_carries_more_fore_and_aft() -> None:
    case = SaddleCase("x", 0.0, 0.0, 0.0, fore_aft_n=90.0)
    wide = _ratios(dataclasses.replace(G, shear_tab_width_m=0.060), case)
    assert wide["shear-tab shear"] == pytest.approx(0.5 * _ratios(G, case)["shear-tab shear"])


def test_the_bolts_alone_by_hand() -> None:
    case = SaddleCase("x", 200.0, 6.0, 5.0, fore_aft_n=60.0, side_n=80.0, yaw_nm=3.0)
    # each bolt: hypot(60, 80) / 4 = 25 N, and yaw at half the bolts' diagonal, 72.11 mm: 3 / (4 x 0.07211) = 10.40 N
    shear = 35.40
    # M4 root 7.750 mm2: 106.25 N is 13.71 of 53 MPa, the shear 4.568 of 30.60 MPa; 1.5 x hypot = 0.4481
    lost = bolts_without_shear_tabs(G, (case,), S)
    assert lost.ratio == pytest.approx(1.5 * math.hypot(13.710 / 53.0, shear / 7.750 / 30.60), rel=1e-3)
    assert lost.name == "bolts without shear tabs" and lost.case == "x"
    # with no tension the shank's bearing governs in a 3 mm deck: 22.5 N of 4 x 3 mm2 x 10 MPa = 120 N, against
    # 22.5 N of the root's 7.750 mm2 x 30.60 / 1.5 MPa = 158 N
    thin = dataclasses.replace(G, deck_thickness_m=0.003)
    alone = bolts_without_shear_tabs(thin, (SaddleCase("y", 0.0, 0.0, 0.0, fore_aft_n=90.0),), S)
    assert alone.ratio == pytest.approx(22.5 / 120.0, rel=1e-6)


def test_losing_the_shear_tabs_refuses_nothing() -> None:
    """It is a reported margin: the choice looks at the intact saddle only."""
    case = SaddleCase("x", 4.0 * 200.0, 0.0, 0.0, fore_aft_n=120.0, yaw_nm=1.0)
    saddle = choose_saddle(0.120, SEAT, (case,), S)
    lost = bolts_without_shear_tabs(saddle, (case,), S)
    assert lost.name not in _ratios(saddle, case) and lost.ratio > _ratios(saddle, case)["bolt tension"]
    # the same saddle still stands when its bolts alone would be past the limit
    slack = dataclasses.replace(case, fore_aft_n=120.0, side_n=600.0, yaw_nm=0.0)
    assert bolts_without_shear_tabs(saddle, (slack,), S).ratio > RATIO_LIMIT


def test_the_worst_case_governs_every_check() -> None:
    light, heavy = SaddleCase("light", 50.0, 1.0, 1.0), SaddleCase("heavy", 200.0, 6.0, 5.0)
    assert _ratios(G, light, heavy) == _ratios(G, heavy, light) == _ratios(G, heavy)
    shoved = SaddleCase("shoved", 0.0, 0.0, 0.0, fore_aft_n=50.0)  # each check has its own worst case
    named = {check.name: check.case for check in saddle_checks(G, (heavy, shoved), S)}
    assert named["deck bending"] == named["frame bending"] == "heavy" and named["shear-tab shear"] == "shoved"


def test_loads_across_the_deck_never_take_more_than_the_plies_glue_lines() -> None:
    """The settings' 7 MPa is panel shear in the sheet's own plane. A weaker setting still counts."""
    strong, weak = (S.model_copy(update={"ply_shear_allow_pa": value}) for value in (20e6, 1e6))
    by_name = [{c.name: c.ratio for c in saddle_checks(G, (CASE,), s)} for s in (S, strong, weak)]
    for name in ("nut-washer punch-through", "deck tabs in the formers"):
        assert by_name[1][name] == by_name[0][name] < by_name[2][name]
    assert by_name[1]["frame shear"] < by_name[0]["frame shear"]


def test_a_deck_with_its_grain_any_way_has_the_generic_strength() -> None:
    assert G.deck_grain == "along the pod"
    loose = _ratios(dataclasses.replace(G, deck_grain="any"), CASE)["deck bending"]
    assert loose == pytest.approx(6.311 / 15.628, rel=1e-3)  # 23.442 / 1.5 MPa


def test_a_big_safety_factor_brings_the_decks_rupture_forward() -> None:
    careful = S.model_copy(update={"safety_factor": 3.0})
    ratio = {c.name: c.ratio for c in saddle_checks(G, (CASE,), careful)}["deck bending"]
    assert ratio == pytest.approx(3.0 * 6.311 / 79.77, rel=1e-3)


def test_a_thicker_deck_helps_every_check_of_the_deck_and_no_other() -> None:
    thin, thick = _ratios(G, CASE), _ratios(dataclasses.replace(G, deck_thickness_m=0.012), CASE)
    assert thick["deck bending"] == pytest.approx(thin["deck bending"] / 4.0)
    for name in ("nut-washer punch-through", "deck tabs in the formers"):
        assert thick[name] == pytest.approx(thin[name] / 2.0)
    for name in ("bolt tension", "frame bearing under the washer", "deck crushing under the nut's washer",
                 "frame bending", "former over the deck's tabs"):
        assert thick[name] == thin[name]


def test_a_load_spreads_no_further_than_45_degrees_on_its_way_to_the_former() -> None:
    """Past 11.57 + 2 x 6.95 = 25.47 mm a wider tab holds no more, and bends the former over it more."""
    at, beyond = (_ratios(dataclasses.replace(G, deck_tab_width_m=w), CASE) for w in (0.02547, 0.040))
    for name in ("deck bending", "deck tabs in the formers"):
        assert beyond[name] == pytest.approx(at[name], rel=1e-9)
    assert beyond["former over the deck's tabs"] > at["former over the deck's tabs"]


# ------------------------------------------------------------------------------------------- the choice ---
def test_a_refusal_names_the_check_the_case_and_its_own_load() -> None:
    cases = (_pull(50.0), SaddleCase("unsymmetrical lift", 4.0 * 900.0, 0.0, 0.0))
    with pytest.raises(SaddleRefusal) as caught:
        choose_saddle(0.120, SEAT, cases, S)
    text = str(caught.value)
    assert isinstance(caught.value, KitUnavailable) and caught.value.cause == "saddle"
    for words in ("wing saddle", "111 mm wide pod", "M5 bolts", "0.85 allowed", "unsymmetrical lift", "900 N on a bolt",
                  "nor does a pod up to 191 mm wide"):
        assert words in text, words
    for twin in (copy.copy(caught.value), pickle.loads(pickle.dumps(caught.value))):
        assert str(twin) == text and twin.cause == "saddle"


@pytest.mark.parametrize(("load", "words"), [
    ({"side_n": 900.0}, r"shear-tab .* \(shoved, 900 N on one frame's shear tabs\)"),
    ({"fore_aft_n": 400.0}, r"shear-tab shear.*\(shoved, 400 N on one shear tab\)")])
def test_a_shear_refusal_names_the_shear_tabs_load_not_a_bolts(load: dict[str, float], words: str) -> None:
    with pytest.raises(SaddleRefusal, match=words):
        choose_saddle(0.120, SEAT, (SaddleCase("shoved", 0.0, 0.0, 0.0, **load), _pull(10.0)), S)


def test_the_choice_is_the_first_group_with_a_layout_that_passes_on_random_loads() -> None:
    """Thinnest deck, then smallest bolt; in the group no other spacing has more to spare."""
    rnd = random.Random(SEED)
    refused = 0
    for _ in range(60):  # each looks at some 300 layouts
        gap = rnd.uniform(0.07, 0.2)
        cases = tuple(SaddleCase(str(k), rnd.uniform(-200.0, 600.0), rnd.uniform(0.0, 30.0), rnd.uniform(0.0, 30.0),
                                 rnd.uniform(0.0, 120.0), rnd.uniform(0.0, 40.0), rnd.uniform(0.0, 4.0))
                      for k in range(3))

        def worst(saddle: SaddleGeometry) -> float:
            return max(check.ratio for check in saddle_checks(saddle, cases, S))
        groups = [[g for g in group if max(g.frame_depth_m, g.former_head_m) <= SEAT.headroom_m]
                  for group in _candidates(gap, SEAT.section, cases, S)]
        best = [min(group, key=worst) for group in groups if group]
        passing = [g for g in best if worst(g) <= RATIO_LIMIT]
        if passing:
            assert choose_saddle(gap, SEAT, cases, S) == passing[0]
        else:
            refused += 1
            with pytest.raises(SaddleRefusal):
                choose_saddle(gap, SEAT, cases, S)
    assert 10 < refused < 50  # the sample holds both outcomes


def test_a_thicker_sheet_from_stock_is_tried_among_the_glued_decks() -> None:
    def decks(settings: FabricationSettings) -> list[float]:
        groups = _candidates(0.120, SEAT.section, (_pull(20.0),), settings)
        return sorted({round(g.deck_thickness_m, 6) for group in groups for g in group})
    eight = SheetStock(name="Birch ply 8 mm", thickness_m=0.008, density_kg_m3=680.0, families=("rib",))
    assert decks(S) == [0.003, 0.006, 0.009]
    assert decks(S.model_copy(update={"sheets": (*S.sheets[:-1], eight)})) == [0.003, 0.006, 0.008, 0.009]


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_non_physical_distances_are_refused(bad: float) -> None:
    for field in ("frame_gap_m", "bolt_span_m", "plate_span_m", "frame_depth_m", "deck_thickness_m", "deck_tab_width_m",
                  "former_head_m", "former_post_m", "shear_tab_width_m"):
        with pytest.raises(ValueError, match="saddle"):
            dataclasses.replace(G, **{field: bad})
    for gap, seat in ((bad, SEAT), (0.120, dataclasses.replace(SEAT, headroom_m=bad))):
        with pytest.raises(ValueError, match="saddle"):
            choose_saddle(gap, seat, (CASE,), S)
    with pytest.raises(ValueError, match="holes"):
        dataclasses.replace(G, deck_tab_width_m=0.0045)  # all hole


def test_a_case_that_is_no_number_and_a_saddle_without_cases_or_layers_are_refused() -> None:
    for place in range(6):
        for bad in (math.nan, math.inf):
            with pytest.raises(ValueError, match="lift"):
                SaddleCase("lift", *(bad if k == place else 0.0 for k in range(6)))
    for check in (saddle_checks, bolts_without_shear_tabs):
        with pytest.raises(ValueError, match="no load case"):
            check(G, (), S)
    with pytest.raises(ValueError, match="no load case"):
        choose_saddle(0.120, SEAT, (), S)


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
    # half a pair is 3 mm of the widest slit and a 3 mm sheet. The fore pair's aft face stands 7 mm of the socket's
    # radius and 10 - 3 mm clear ahead of the socket's axis, where the wing's sweep brings that foremost; the aft pair
    # starts 10 mm behind the pin
    chord = layout.wing.root_chord_m
    foremost = min(socket_axis_m(layout, y)[0] for y in (0.0, spar.joint_y_m))
    assert fore == pytest.approx(foremost - 0.007 - 0.007 - 0.006, abs=1e-9)
    assert aft == pytest.approx(layout.wing.x_le_root_m + 0.70 * chord + 0.010 + 0.006, abs=1e-6)
    # with the formers, 0.2 mm clear of them and 3 mm thick
    assert saddle_band_m((fore, aft), S) == pytest.approx((fore - 0.0092, aft + 0.0092))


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


def test_a_group_1_design_gets_its_saddle(g1: tuple) -> None:
    sizing, layout, spar = g1
    assert sizing.dod_group == 1
    saddle, frames = design_saddle(*g1, S), saddle_frames_m(layout, spar, S)
    assert saddle.frame_gap_m == pytest.approx(frames[1] - frames[0])
    seat = SaddleSeat(layout.pod.full_section, _height_m(layout))
    assert saddle == choose_saddle(frames[1] - frames[0], seat, saddle_cases(*g1, S), S)
    assert all(check.ratio <= RATIO_LIMIT for check in saddle_checks(saddle, saddle_cases(*g1, S), S))
    assert saddle.frame_depth_m <= _height_m(layout) and saddle.bolt == M4


def test_a_saddle_off_the_full_section_is_refused_by_its_place(g1: tuple) -> None:
    sizing, layout, _ = g1
    for station in (0.10, 0.70):
        moved = layout_from_sizing(sizing, station)
        words = r"\d+-\d+ mm from the nose it does not stand on the pod's full section, which runs from 172 to 550 mm"
        with pytest.raises(SaddleRefusal, match=words):
            design_saddle(sizing, moved, _spar(moved), S)


def test_the_frames_get_only_the_height_up_to_the_spars_axis(g1: tuple, monkeypatch: pytest.MonkeyPatch) -> None:
    seats: list[SaddleSeat] = []
    monkeypatch.setattr(saddle_checks_module, "choose_saddle", lambda gap, seat, cases, settings: seats.append(seat))
    design_saddle(*g1, S)
    # the seat's own height: 3 mm of base, 2 of web, half of the root's thickness and the 4 mm socket step
    assert seats[0].section == g1[1].pod.full_section and seats[0].headroom_m == pytest.approx(_height_m(g1[1]))
    assert 0.014 < seats[0].headroom_m < 0.017


def test_what_hangs_under_the_deck() -> None:
    # a 6 mm deck, a 1 mm washer, a 3.2 mm nut and 2 mm of thread
    assert G.depth_below_top_m == pytest.approx(0.0122)


def test_nylon_bolts_are_for_group_1_only(g2: tuple) -> None:
    assert g2[0].dod_group == 2
    with pytest.raises(SaddleRefusal) as caught:
        design_saddle(*g2, S)
    # an M5's thread root holds 12.683 mm2 x 53 MPa / 1.5 = 448 N
    for words in ("nylon bolts", "Group 1", "Group 2", "21.5 kg", "448 N", "M5", "metal"):
        assert words in str(caught.value), words
    light = g2[0].model_copy(update={"dod_group": 2, "mtow_kg": 3.0})
    with pytest.raises(SaddleRefusal, match="Group 1"):  # the group decides, not the load
        design_saddle(light, g2[1], g2[2], S)


# --------------------------------------------------------------------------------------------- the sources ---
def test_the_large_washers_are_iso_7093_1s() -> None:
    sizes = {name: (w.diameter_m, w.least_diameter_m, w.hole_m, w.thickness_m) for name, w in LARGE_WASHERS.items()}
    assert sizes == {"M3": (0.009, 0.00864, 0.0032, 0.0008), "M4": (0.012, 0.01157, 0.0043, 0.001),
                     "M5": (0.015, 0.01457, 0.0053, 0.001)}
    for words in ("ISO 7093-1:2000", "Table 1", "12,00 11,57", "read 2026-12-23", "steel"):
        assert words in LARGE_WASHERS_BASIS, words


def test_the_decks_bending_strength_is_anc_18s_along_the_grain() -> None:
    figures = {name: (value, text) for name, value, text in basis.figures()}
    # moment per inch of width over a 0.125 in sheet's section: 6 x 30.14 / 0.125^2 = 11,574 and 6 x 15.17 / 0.125^2
    for name, psi, moment in (("PLY_BENDING_RUPTURE_ALONG_GRAIN_PA", 11570.0, 30.14),
                              ("PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA", 5820.0, 15.17)):
        value, text = figures[name]
        assert value == psi * PSI_TO_PA and 0.0 <= 6.0 * moment / 0.125**2 - psi < 10.0
        assert "table 2-13" in text.lower() and str(moment) in text


def test_the_basis_says_the_gust_combination_is_deliberate() -> None:
    text = basis.UNSYMMETRICAL_WING_LOAD_FRACTION_BASIS
    for words in ("deliberately conservative", "no known example"):
        assert words in text, words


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
    assert all("stand-in" in text for text in (FRAME_SLITS_BASIS, FRAME_DEPTH_BASIS, SHEAR_TAB_BASIS, WINGTIP_BASIS))
    assert "ruling" in RATIO_LIMIT_BASIS and "ruling" in SADDLE_BOLTS_BASIS


def test_the_woods_new_strengths_are_anc_18s() -> None:
    figures = {name: (value, text) for name, value, text in basis.figures()}
    value, text = figures["PLY_FACE_CRUSH_ALLOW_PA"]
    assert value == 1380.0 * PSI_TO_PA and "column (13)" in text and "increased by 50 percent" in text
    value, text = figures["PLY_COMPRESSION_ALLOW_PA"]
    angles = [math.radians(0.1 * k) for k in range(901)]
    lowest = min(1.0 / math.sqrt((math.cos(a)**2 / 3590.0)**2 + (math.sin(a)**2 / 3200.0)**2
                                 + (math.sin(a) * math.cos(a) / 1800.0)**2) for a in angles)
    assert value == 2860.0 * PSI_TO_PA and 0.0 <= lowest - 2860.0 < 10.0 and "2:51" in text


def test_the_rolling_shears_basis_quotes_its_own_warning() -> None:
    for words in ("not acceptable for final design when the results obtained differ considerably", "load test", "peak"):
        assert words in basis.PLY_ROLLING_SHEAR_ALLOW_PA_BASIS, words


def test_what_is_not_checked_is_listed_for_the_build_sheet() -> None:
    text = "; ".join(NOT_CHECKED)
    for words in ("nylon hotter than", "glue lines", "laminated deck", "side plates' tabs", "formers' joint", "preload",
                  "fatigue", "nose-first"):
        assert words in text, words


def test_the_former_stands_clear_of_the_bolts_hole() -> None:
    # half the slit, a 3 mm sheet and 0.2 mm: 5.45 and 6.2 mm, against holes of 2.25 and 2.75 mm radius
    assert bolt_to_former_m(M4, S) == pytest.approx(0.00545) and bolt_to_former_m(M5, S) == pytest.approx(0.0062)


def test_the_bolts_thread_roots_are_the_ones_the_checks_assume() -> None:
    # d3 = d - 1.226869 P: 3.1412 and 4.0185 mm
    areas = [bolt.thread_root_area_m2 * 1e6 for bolt in (M4, M5)]
    assert areas == pytest.approx([7.750, 12.683], rel=1e-3)
