"""The wing's limit load cases at the pod, about the spar's axis at the centreline. They outlived the bolted saddle they
were written for (dropped 2026-12-23); the side plates' tabs are checked in them. Expected values are worked by hand in
the comments or typed in from the saddle's record, not read back from the code."""

import dataclasses
import math
from types import SimpleNamespace
from typing import Final
from unittest import mock

import pytest

pytest.importorskip("build123d")
from src.schemas.fabrication import DEFAULT_FABRICATION, PSI_TO_PA
from src.schemas.state import SizingOutput
from src.tools.aero_cad import layout as layout_module
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.fabrication import epp_kit
from src.tools.fabrication import load_case_basis as basis
from src.tools.fabrication.bolt_stock import DEFAULT_BOLT
from src.tools.fabrication.spar_choice import kit_spar_torsion
from src.tools.fabrication.tail_boom import tail_panel_load_n
from src.tools.fabrication.tubes import NOMINAL_PIN, SparPlan, plate_loads
from src.tools.fabrication.wing_joint_loads import WINGTIP_BASIS, JointCase, joint_cases
from src.tools.fabrication.wing_parts import socket_axis_m
from src.tools.fabrication.yaw_inertia import mass_pieces, wing_shares, yaw_gyration
from src.tools.sizing.layouts import tail_cone_mount_m
from src.tools.sizing.pod_record import record_of
from src.tools.sizing.pod_shape import PodShape
from tests.reference_designs import saved_kit_design

S = DEFAULT_FABRICATION
CENTRE_MOMENT_NM: Final[float] = 36.0
Design = tuple[SizingOutput, AircraftLayout, SparPlan]


def _spar(layout: AircraftLayout) -> SparPlan:
    """A 14 mm sleeve and a 36 N m centre moment. Only what the load cases read is filled in."""
    socket = next(tube for tube in S.tubes if tube.od_m == pytest.approx(0.014))
    return SparPlan(segments=(), socket=socket, joint_y_m=0.5 * layout.pod.width_m, insertion_m=0.05,
                    centre_moment_nm=CENTRE_MOMENT_NM, pin=NOMINAL_PIN, bolt=DEFAULT_BOLT)


def _design(case: str, pod: PodShape) -> Design:
    """The tail boom starts in the tail cone and the tail's leading edges are straight, as when OLD_CASES was written
    down: where the boom starts and ends is in the yaw inertia (`test_boom_root.py` and `test_upright_tail.py` have how
    it is now)."""
    sizing = saved_kit_design(case)[1].model_copy(update={
        "pod": record_of(pod), "fuselage_diameter_m": pod.equivalent_diameter_m, "fuselage_length_m": pod.length_m})
    with mock.patch.object(layout_module, "tail_boom_root_m", tail_cone_mount_m), \
            mock.patch.object(layout_module, "tail_sweep_deg", return_value=0.0), \
            mock.patch.object(layout_module, "boom_past_tail_m", return_value=0.0):
        layout = layout_from_sizing(sizing, 0.30)
    return sizing, layout, _spar(layout)


@pytest.fixture(scope="module")
def g1() -> Design:
    return _design("g1", PodShape.flat(0.111, 0.106, 0.687))


@pytest.fixture(scope="module")
def g2() -> Design:
    return _design("g2_vtail", PodShape.flat(0.167, 0.219, 1.581))


def _by_name(design: Design) -> dict[str, JointCase]:
    return {case.name: case for case in joint_cases(*design, S)}


def _axis_x_m(layout: AircraftLayout) -> float:
    return socket_axis_m(layout, 0.0)[0]


# The saddle's cases for these two designs at 71c724a0, before the move: lift N, roll N m, along N, side N, yaw N m.
# Task 17b re-pin (gust cap: the wing's gust load is capped by its CL_max, so n = 4 governs the lift and the download;
# the fin's lateral gust moves with it): g1 lift 191.0245 -> 120.0491 N, download -131.0000 -> -120.0491 N,
# unsymmetrical lift 167.1464 -> 105.0429 N, lateral gust side 2.136326 -> 2.124916 N, yaw 2.746359 -> 2.731692 N m;
# g2_vtail lift 1099.1829 -> 845.1507 N, unsymmetrical lift 961.7850 -> 739.5069 N, lateral gust side
# 35.68636 -> 26.61219 N, yaw 61.18666 -> 45.62839 N m (the along-the-spar loads follow the lifts)
OLD_CASES: Final[dict[str, dict[str, tuple[float, ...]]]] = {
    "g1": {"lift": (120.049055, 0.0, 26.377378, 0.0, 0.0), "download": (-120.049055, 0.0, 26.377378, 0.0, 0.0),
           "unsymmetrical lift": (105.042923, 9.0, 23.080206, 0.0, 1.977495),
           "lateral gust": (30.012264, 0.0, 0.0, 2.124916, 2.731692),
           "wingtip touching": (30.01226, 8.592343, 5.002044, 0.0, 4.296171)},
    "g2_vtail": {"lift": (845.150713, 0.0, 175.388027, 0.0, 0.0), "download": (-845.1507, 0.0, 175.3880, 0.0, 0.0),
                 "unsymmetrical lift": (739.506874, 9.0, 153.464523, 0.0, 1.867705),
                 "lateral gust": (211.287678, 0.0, 0.0, 26.612194, 45.62839),  # bolt moved aft (Task 13e, R2)
                 "wingtip touching": (211.2877, 134.2446, 35.21461, 0.0, 67.12230),
                 "hover, one rotor out": (229.7754, 34.82582, 0.0, 0.0, 0.0),
                 "hover, full roll": (153.1836, 69.65164, 0.0, 0.0, 0.0),
                 "hover, full pitch": (153.1836, 0.0, 0.0, 0.0, 0.0)}}


@pytest.mark.parametrize("case", ["g1", "g2_vtail"])
def test_the_saddles_load_cases_are_unchanged_but_for_their_axis(case: str, g1: Design, g2: Design) -> None:
    """Only the moments about the spar's axis differ: the lift's offset is gone, and so is the sideways load's height
    over the deck, which gave the lateral gust its 0.03 and 0.91 N m of roll."""
    cases = _by_name(g1 if case == "g1" else g2)
    assert list(cases) == list(OLD_CASES[case])
    for name, old in OLD_CASES[case].items():
        new = cases[name]
        assert (new.lift_n, new.roll_nm, new.fore_aft_n, new.side_n, new.yaw_nm) == pytest.approx(old, rel=1e-5), name


def test_the_torque_is_both_wings_root_torque_and_nothing_else(g1: Design) -> None:
    sizing, layout, spar = g1
    torsion, joint = kit_spar_torsion(sizing, layout, S), spar.joint_y_m
    torque = 2.0 * max(torsion.flight_torque_at(joint), *(gust.torque_at(joint) for gust in torsion.gusts))
    assert torque > 0.5
    assert [case.torque_nm for case in joint_cases(*g1, S)] == pytest.approx([torque] * 5)


def test_lift_and_download_are_both_wings_at_their_load_factors(g1: Design) -> None:
    loads, cases = plate_loads(g1[0], S), _by_name(g1)
    assert cases["lift"].lift_n == pytest.approx(2.0 * loads.shear_n)
    assert cases["download"].lift_n == pytest.approx(-2.0 * loads.down_n)


def test_unsymmetrical_lift_rolls_the_joint_by_a_quarter_of_the_centre_moment(g1: Design) -> None:
    cases = _by_name(g1)
    assert cases["unsymmetrical lift"].roll_nm == pytest.approx(0.25 * CENTRE_MOMENT_NM) == pytest.approx(9.0)
    # 100 % of one wing's lift and 75 % of the other's
    assert cases["unsymmetrical lift"].lift_n == pytest.approx(1.75 / 2.0 * cases["lift"].lift_n)


def test_at_the_stall_the_lift_leans_forward_and_outweighs_the_drag(g1: Design) -> None:
    sizing = g1[0]
    # Helmbold at AR 12: 2 pi x 12 / (2 + sqrt(148)) = 5.3227 per rad; CL 1.1791 is 0.22153 rad, sine 0.21972
    lean = 0.21972
    cases = _by_name(g1)
    for name in ("lift", "download", "unsymmetrical lift"):
        assert cases[name].fore_aft_n == pytest.approx(abs(cases[name].lift_n) * lean, rel=1e-4)
    assert cases["unsymmetrical lift"].yaw_nm == pytest.approx(9.0 * lean, rel=1e-4)
    drag_over_lift = sizing.cd0 / sizing.cl_max + sizing.cl_max / (math.pi * sizing.oswald_e * sizing.aspect_ratio)
    assert drag_over_lift < 0.5 * lean  # even with the whole aircraft's drag on the wing


def test_a_lateral_gust_puts_the_wings_inertia_on_the_joint(g1: Design) -> None:
    sizing, layout, _ = g1
    case, (fin,) = _by_name(g1)["lateral gust"], [t for t in layout.tail_surfaces if t.is_vertical]
    fin_n = tail_panel_load_n(sizing, layout, fin, S)
    wing_kg = sizing.empty_mass_breakdown["wing"]
    assert case.side_n == pytest.approx(fin_n * wing_kg / sizing.mtow_kg)
    assert case.lift_n == pytest.approx(sizing.mtow_kg * 9.80665)
    # by hand: the wing is a strip, m b^2 / 12, and the yaw's lever and inertia are the gust rule's own estimate
    gyration = yaw_gyration(sizing, layout, fin)
    span = 2.0 * layout.wing.semi_span_m * math.cos(math.radians(3.0))
    pieces = mass_pieces(sizing, layout)
    x_cg = sum(p.mass_kg * p.x_m for p in pieces) / sizing.mtow_kg
    wing_izz = wing_kg * (span**2 / 12.0 + (layout.wing.x_ac_m - x_cg) ** 2)
    expected = fin_n * gyration.arm_m * wing_izz / (sizing.mtow_kg * gyration.radius_m**2)
    assert case.yaw_nm == pytest.approx(expected, rel=1e-6)


def test_a_record_without_masses_gives_the_wing_the_whole_gust(g1: Design) -> None:
    sizing, layout, spar = g1
    bare = sizing.model_copy(update={"empty_mass_breakdown": {}})
    case = next(c for c in joint_cases(bare, layout, spar, S) if c.name == "lateral gust")
    known = _by_name(g1)["lateral gust"]
    assert case.side_n > known.side_n and case.yaw_nm > known.yaw_nm


def test_lift_booms_count_as_the_wings(g2: Design) -> None:
    sizing, layout, _ = g2
    mass_share, yaw_share = wing_shares(sizing, layout)
    masses = sizing.empty_mass_breakdown
    assert mass_share == pytest.approx((masses["wing"] + masses["vtol_system"]) / sizing.mtow_kg)
    assert mass_share < yaw_share < 1.0


def test_a_wingtip_that_touches_first(g1: Design) -> None:
    sizing, layout, _ = g1
    weight, half_span = sizing.mtow_kg * 9.80665, layout.wing.semi_span_m
    case = _by_name(g1)["wingtip touching"]
    # a third of the weight on the tip, dragging at 0.5
    assert (case.lift_n, case.fore_aft_n) == pytest.approx((weight, weight / 6.0))
    assert (case.roll_nm, case.yaw_nm) == pytest.approx((weight / 3.0 * half_span, weight / 6.0 * half_span))
    assert "stand-in" in WINGTIP_BASIS


def test_an_epp_belly_landing_shoves_the_wing_forward(g1: Design, monkeypatch: pytest.MonkeyPatch) -> None:
    """On a round pod, at the mean over the pad's stroke. (A flat pod's is in `test_belly_backing`.)"""
    sizing, layout, spar = g1
    layout = dataclasses.replace(layout, pod=PodShape.round_pod(0.16, layout.pod.length_m))
    assert "belly landing" not in _by_name(g1)  # a runway design's gear has no sourced stroke (ruling K-54)
    monkeypatch.setattr(epp_kit, "is_epp", lambda _s: True)
    monkeypatch.setattr(epp_kit, "booked_block_sizes", lambda _s: SimpleNamespace(pad_thickness_m=0.0225))
    case = next(c for c in joint_cases(sizing, layout, spar, S) if c.name == "belly landing")
    # 2.1336 m/s stopped over half of 22.5 mm: 202.32 m/s2, and 9.81 of gravity
    down = sizing.empty_mass_breakdown["wing"] * (202.32 + 9.807)
    assert case.lift_n == pytest.approx(-down, rel=1e-4) and case.fore_aft_n == pytest.approx(0.5 * down, rel=1e-4)
    assert (case.torque_nm, case.roll_nm) == (0.0, 0.0)  # it acts through the spar's axis


def test_the_hover_cases_are_the_rotors_own_statics(g2: Design) -> None:
    sizing, layout, _ = g2
    cases, thrust, axis = _by_name(g2), sizing.vtol_thrust_per_motor_n, _axis_x_m(layout)
    xs, y = sorted({x for x, _, _ in layout.rotor_positions}), abs(layout.rotor_positions[0][1])
    fore, aft = axis - xs[0], xs[1] - axis
    one_out, roll, pitch = (cases[f"hover, {name}"] for name in ("one rotor out", "full roll", "full pitch"))
    assert (one_out.lift_n, roll.lift_n, pitch.lift_n) == pytest.approx((3 * thrust, 2 * thrust, 2 * thrust))
    assert (one_out.roll_nm, roll.roll_nm, pitch.roll_nm) == pytest.approx((thrust * y, 2 * thrust * y, 0.0))
    # the worse rotor to lose; the two of one side; the two of the longer arm
    assert one_out.torque_nm == pytest.approx(thrust * max(abs(2 * aft - fore), abs(2 * fore - aft)))
    assert roll.torque_nm == pytest.approx(thrust * abs(aft - fore))
    assert pitch.torque_nm == pytest.approx(2 * thrust * max(fore, aft))


def test_a_flight_case_leaves_the_hover_torque_out(g2: Design) -> None:
    """The rotors' torque belongs to the hover cases, not on top of a gust."""
    sizing, layout, _ = g2
    cases = _by_name(g2)
    assert kit_spar_torsion(sizing, layout, S).hover_torque_nm > 0.25 * cases["lift"].torque_nm
    without = dataclasses.replace(layout, vtol_booms=())
    assert joint_cases(sizing, without, _spar(layout), S)[:1] == (cases["lift"],)


def test_a_load_that_is_not_a_number_is_refused() -> None:
    with pytest.raises(ValueError, match="finite"):
        JointCase("lift", math.nan, 0.0, 0.0)


# --------------------------------------------------------------------------------------------- the sources ---
def test_the_basis_says_the_gust_combination_is_deliberate() -> None:
    text = basis.UNSYMMETRICAL_WING_LOAD_FRACTION_BASIS
    for words in ("deliberately conservative", "side plates", "does not ask for that"):
        assert words in text, words


def test_every_load_figure_has_its_source() -> None:
    figures = {name: (value, text) for name, value, text in basis.figures()}
    value, text = figures["UNSYMMETRICAL_WING_LOAD_FRACTION"]
    assert value == basis.UNSYMMETRICAL_WING_LOAD_FRACTION == 0.75
    for words in ("23.349(a)(2)", "1-1-11 edition", "75 percent of this load acts on the other side", "govinfo.gov",
                  "Condition A", "CS-VLA 349"):
        assert words in text, words
    assert figures["GROUND_FRICTION_COEFFICIENT"][0] == 0.5
    assert "23.561(c)(3)(ii)" in figures["GROUND_FRICTION_COEFFICIENT"][1]


def test_glued_plywood_gives_way_in_its_plies_at_anc_18s_figure() -> None:
    value, text = {name: (value, text) for name, value, text in basis.figures()}["PLY_ROLLING_SHEAR_ALLOW_PA"]
    # ANC-18: birch's 1,630 psi of shear parallel to the grain, a third of it, rounded down
    assert value == basis.PLY_ROLLING_SHEAR_ALLOW_PA == 540.0 * PSI_TO_PA < S.epoxy_lap_shear_pa
    assert 540.0 <= 1630.0 / 3.0 < 550.0
    for words in ("Table 2-12", "Table 2-6", "1,630", "One-third", "glued face to face",
                  "not acceptable for final design when the results obtained differ considerably"):
        assert words in text, words


def test_nothing_of_the_saddle_is_left_in_the_basis() -> None:
    assert not [name for name, _, text in basis.figures() if "wing saddle" in text or "deck" in text]
