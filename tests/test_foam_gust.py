"""Task 8 (gust-flutter plan): the EPP foam checks under the gust. The foam wing's crush and bond checks run at the
manoeuvre case (n_limit, the R30 flight q) and at each wing gust case (CS-VLA 341 at V_C and V_Cmax, the design's gust
rating when it has one): the elliptic lift of n_gust x W / 2 and the torque at the case's own q (Cm0 and full aileron,
as the manoeuvre case). A tail panel's foam lift is its spar's design load, the larger of R35 and its CS-VLA 425/443
gust load. A failing check names its case. The spec: "the gust load goes to the structure that already carries the
manoeuvre load"."""

import dataclasses
import math
from pathlib import Path

import pytest

from scripts.gust_flutter_margins import kit_layout
from src.tools.aero_cad.layout import (AILERON_CHORD_FRACTION, AILERON_ETA, TAIL_AIRFOIL_NAME,
                                       TAIL_CONTROL_CHORD_FRACTION, TAIL_CONTROL_ETA)
from src.tools.fabrication.wing_stiffness import flap_derivatives
from src.tools.flight_control.control_channels import AILERON_MAX_RAD
from src.tools.sizing.aero_model import air_properties, airfoil_cm0, reynolds_number
from src.agent.wing_levers import hard_mass_limit
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.knobs import GUST_RATING_KEY
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.as_built.closure import size_as_built
from src.tools.as_built.gust_rating import rating_closes
from src.tools.database.matcher import select_bom
from src.tools.fabrication import epp_kit, foam_checks
from src.tools.fabrication.foam_checks import bond_length_check, panel_crush_check, require
from src.tools.fabrication.kit import KitUnavailable
from src.tools.fabrication.tubes import AC_CHORD_FRACTION, design_gust_cases
from src.tools.sizing.epp_mass import tail_panel_inputs
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.structures.gust_loads import wing_gust_basis
from src.tools.structures.spar_tube import flight_q_pa, tail_panel_load_n
from tests.cad_helpers import fitted_layout
from tests.reference_designs import CASES, G1_EPP_HAND, G1_EPP_HAND_GUST_RATING_MS

SETTINGS = DEFAULT_FABRICATION
REL = 1e-9
G1_EPP_HAND_RATING_MS = G1_EPP_HAND_GUST_RATING_MS  # Task 6 decision A: the largest V_C gust it closes at (9.4 -> 9.0)
CASE_NAMES = {"manoeuvre", "V_C gust", "V_Cmax gust"}
SMALL_RATING_MS = 5.0  # a test stand-in rating whose V-tail gust load is below R35 (about 22 N vs 28 N)
TIE_LOAD_N = 30.0  # a test stand-in load for the tie rule
OFFSET = abs(SPAR_CHORD_STATION - AC_CHORD_FRACTION)


@pytest.fixture(scope="module")
def epp(catalog: Path):
    """(sizing, layout, wing spar, tail members) of g1_epp_hand sized at its gust rating, on its fitted pod."""
    req = CASES["g1_epp_hand"]
    sizing = size_aircraft(req, {GUST_RATING_KEY: G1_EPP_HAND_RATING_MS})
    layout = fitted_layout(sizing, select_bom(catalog, component_needs(sizing, req)), with_propeller=True)
    return (sizing, layout, epp_kit.epp_spar_plan(sizing, layout, SETTINGS),
            epp_kit.epp_tail_spars(sizing, SETTINGS))


def _wing(epp):
    sizing, layout, spar, _ = epp
    return foam_checks.wing_panel_loads(sizing, layout, spar, SETTINGS)


def _by_case(panels, case: str):
    return [p for p in panels if p.case == case]


def test_wing_panels_are_checked_for_each_gust_case(epp):
    panels = _wing(epp)
    parts = {p.part for p in panels}
    assert parts and all(p.startswith("EPP wing panel FP-") for p in parts)
    for part in parts:
        assert {p.case for p in panels if p.part == part} == CASE_NAMES, part
    manoeuvre = _by_case(panels, "manoeuvre")
    assert panels[:len(manoeuvre)] == manoeuvre  # the manoeuvre panels first, as before
    for case in ("V_C gust", "V_Cmax gust"):
        assert [p.ends for p in _by_case(panels, case)] == [p.ends for p in manoeuvre]


def test_gust_panel_lift_scales_with_the_gust_load_factor(epp):
    sizing = epp[0]
    panels = _wing(epp)
    manoeuvre = _by_case(panels, "manoeuvre")[-1]
    cases = design_gust_cases(sizing)
    assert [c.gust_ms for c in cases] == pytest.approx([9.0, 4.5])  # the rated gusts (Task 17: 9.4 -> 9.0 m/s)
    for case in cases:
        gust = _by_case(panels, f"{case.label} gust")[-1]
        assert gust.lift_per_span(0.0) / manoeuvre.lift_per_span(0.0) == pytest.approx(
            case.load_factor / SETTINGS.n_limit, rel=REL)


def _cm0(airfoil: str, speed_ms: float, chord_m: float) -> float:
    rho, mu = air_properties(0.0)
    return airfoil_cm0(airfoil, reynolds_number(rho, speed_ms, chord_m, mu))


def _moment(q_pa, chord_at, s_m, cm0, flap_fraction, deflection_rad, control_m) -> float:
    """q c^2 (|Cm0| + |Cm_delta| x deflection inside the control span), thin-airfoil flap theory (2 pi slope)."""
    _, cm_delta = flap_derivatives(flap_fraction, 2.0 * math.pi)
    flap = abs(cm_delta) * deflection_rad if control_m[0] <= s_m <= control_m[1] else 0.0
    return q_pa * chord_at(s_m) ** 2 * (abs(cm0) + flap)


def _pitching(panel, chord_at, s_m) -> float:
    """A panel's torque less the lift's offset from the spar: its pitching moment."""
    return panel.torque_per_span(s_m) - panel.lift_per_span(s_m) * OFFSET * chord_at(s_m)


def test_wing_torque_takes_each_cases_q_and_cm0_at_its_speed(epp):
    """Review minors 1-2: a gust case's pitching moment is at its own q, with Cm0 at its own speed's Reynolds number;
    the manoeuvre case keeps the R30 flight q and the cruise Cm0."""
    sizing, layout, _, _ = epp
    wing, panels = layout.wing, _wing(epp)
    aileron = (AILERON_ETA[0] * wing.semi_span_m, AILERON_ETA[1] * wing.semi_span_m)
    q30 = flight_q_pa(sizing.v_stall_ms, sizing.v_loiter_ms, SETTINGS)
    conditions = [("manoeuvre", q30, sizing.v_cruise_ms),
                  *((f"{c.label} gust", c.q_pa, c.speed_ms) for c in design_gust_cases(sizing))]
    assert _cm0(sizing.airfoil, conditions[2][2], wing.mac_m) != pytest.approx(
        _cm0(sizing.airfoil, sizing.v_cruise_ms, wing.mac_m), rel=1e-3)  # V_Cmax's Re moves Cm0
    for name, q, speed in conditions:
        outer = _by_case(panels, name)[-1]  # holds the aileron
        cm0 = _cm0(sizing.airfoil, speed, wing.mac_m)
        for s in (outer.ends[0], 0.5 * sum(outer.ends)):
            expected = _moment(q, wing.chord_at, s, cm0, AILERON_CHORD_FRACTION, AILERON_MAX_RAD, aileron)
            assert _pitching(outer, wing.chord_at, s) == pytest.approx(expected, rel=REL), (name, s)


def _tail_moment_expected(sizing, placed, case_q_speed, s_m) -> float:
    plan = placed.planform
    q, speed = case_q_speed
    cm0 = _cm0(TAIL_AIRFOIL_NAME, speed, (plan.root_chord_m + plan.tip_chord_m) / 2.0)
    control = (TAIL_CONTROL_ETA[0] * plan.semi_span_m, TAIL_CONTROL_ETA[1] * plan.semi_span_m)
    return _moment(q, plan.chord_at, s_m, cm0, TAIL_CONTROL_CHORD_FRACTION,
                   foam_checks.TAIL_MAX_DEFLECTION_RAD[placed.control], control)


def _tail_checked(sizing, layout, tail_members, condition) -> list:
    panels = foam_checks.tail_panel_loads(sizing, layout, tail_members, SETTINGS)
    (placed,) = layout.tail_surfaces  # g1_epp_hand: one V-tail pair
    for panel in panels:
        for s in (panel.ends[0], 0.5 * sum(panel.ends)):
            assert _pitching(panel, placed.planform.chord_at, s) == pytest.approx(
                _tail_moment_expected(sizing, placed, condition, s), rel=REL), (panel.case, s)
    return panels


def test_tail_torque_takes_the_governing_cases_q(epp):
    """Review minor 1: the V_C gust governs the V-tail at 9.4 m/s, so its pitching moment is at V_C's q (and Cm0 at
    V_C's speed), q_VC / q_R30 times the moment at the flight q."""
    sizing, layout, _, tail_members = epp
    vc = design_gust_cases(sizing)[0]
    q30 = flight_q_pa(sizing.v_stall_ms, sizing.v_loiter_ms, SETTINGS)
    assert vc.q_pa > q30
    panels = _tail_checked(sizing, layout, tail_members, (vc.q_pa, vc.speed_ms))
    assert {p.case for p in panels} == {"V_C gust"}


def test_r35_governs_the_tail_at_a_small_rated_gust(epp):
    """Review minor 3: at a 5 m/s rating (a test stand-in) the V-tail's gust load falls below its R35 load, so the
    foam lift is R35 (as the spar's), the case is the manoeuvre case and the moment is at the R30 flight q."""
    sizing, layout, _, tail_members = epp
    small = sizing.model_copy(update={"gust_rating_ms": SMALL_RATING_MS})
    (surface,) = small.tail_surfaces
    r35 = tail_panel_load_n(surface.area_m2 / 2, small.v_stall_ms, small.v_loiter_ms, SETTINGS)
    spar = tail_panel_inputs(surface, epp_kit.kit_epp_foam(small), wing_gust_basis(small), SETTINGS).load_n
    assert spar == pytest.approx(r35, rel=REL)
    q30 = flight_q_pa(small.v_stall_ms, small.v_loiter_ms, SETTINGS)
    panels = _tail_checked(small, layout, tail_members, (q30, small.v_cruise_ms))
    (placed,) = layout.tail_surfaces
    expected = foam_checks.elliptic_lift(r35, placed.planform.semi_span_m)(0.0)
    assert {p.case for p in panels} == {"manoeuvre"}
    assert all(p.lift_per_span(0.0) == pytest.approx(expected, rel=REL) for p in panels)


def test_a_tail_tie_goes_to_the_manoeuvre_case(epp, monkeypatch):
    """Review minor 3: equal R35 and gust loads name the manoeuvre case, whatever order the loads come in."""
    sizing = epp[0]
    vc = design_gust_cases(sizing)[0]
    monkeypatch.setattr(foam_checks, "tail_panel_case_loads",
                        lambda *_, **__: ((vc, TIE_LOAD_N), (None, TIE_LOAD_N)))
    assert foam_checks.tail_design_load_n(sizing, sizing.tail_surfaces[0].name, SETTINGS) == (TIE_LOAD_N, None)


def test_tail_foam_panel_lift_matches_its_spar_load(epp):
    sizing, layout, _, tail_members = epp
    panels = foam_checks.tail_panel_loads(sizing, layout, tail_members, SETTINGS)
    foam = epp_kit.kit_epp_foam(sizing)
    assert panels
    for placed in layout.tail_surfaces:
        surface = next(s for s in sizing.tail_surfaces if s.name == placed.name)
        spar_load = tail_panel_inputs(surface, foam, wing_gust_basis(sizing), SETTINGS).load_n
        r35 = tail_panel_load_n(surface.area_m2 / (2 if surface.is_symmetric else 1), sizing.v_stall_ms,
                                sizing.v_loiter_ms, SETTINGS)
        assert spar_load > r35  # the rated V_C gust governs g1_epp_hand's V-tail (Task 7 notes: 41.07 N, gust)
        expected = foam_checks.elliptic_lift(spar_load, placed.planform.semi_span_m)(0.0)
        assert all(p.lift_per_span(0.0) == pytest.approx(expected, rel=REL) for p in panels)
        assert {p.case for p in panels} == {"V_C gust"}  # one load per panel, named by the case that governs it


def test_a_failing_gust_crush_names_the_case(epp):
    panels = _wing(epp)
    worst = {case: max(panel_crush_check(p, SETTINGS).value_pa for p in _by_case(panels, case))
             for case in CASE_NAMES}
    others = max(worst["manoeuvre"], worst["V_Cmax gust"])
    assert worst["V_C gust"] > others  # n 6.32 at V_C against 4 (n_limit) and 4.35 at V_Cmax
    cut = SETTINGS.model_copy(update={"epp_panel_crush_allow_pa": 0.5 * (worst["V_C gust"] + others)})
    checks = [panel_crush_check(p, cut) for p in panels]
    failing = {p.case for c, p in zip(checks, panels) if not c.passes}
    assert failing == {"V_C gust"}
    with pytest.raises(KitUnavailable, match=r"foam crush at the spar channel exceeds .* at the V_C gust\)$"):
        require(checks)
    assert "gust" not in panel_crush_check(_by_case(panels, "manoeuvre")[0], cut).message  # reads as before


def test_the_rating_closure_counts_a_foam_check_refusal_at_the_gust(kit_closure_db: Path):
    """The gust-rating search closes a rating only when its kit builds (`gust_rating.rating_closes`), and the kit runs
    the foam checks (`epp_kit.epp_foam`): so a rating whose gust case the foam cannot carry does not close. Shown on
    g1_epp_hand at 9.4 m/s with a crush allowable (a test stand-in, not a material figure) above every crush the
    checks saw before the gust (the wing at the manoeuvre case, the V-tail at its R35 load) and below the V-tail's
    crush at its gust load, the largest of all: the settings differ from the closing ones in that allowable alone.
    (The closure's note quotes the kit refusal of the last pod its pod search tried, so it need not name the foam.)"""
    req, rated = CASES["g1_epp_hand"], {GUST_RATING_KEY: G1_EPP_HAND_RATING_MS}
    closed = size_as_built(req, rated, DEFAULT_ASSUMPTIONS, SETTINGS, kit_closure_db)
    assert closed.built is not None, closed.notes
    sizing, layout = closed.sizing, kit_layout(closed, SETTINGS)
    wing = foam_checks.wing_panel_loads(sizing, layout, epp_kit.epp_spar_plan(sizing, layout, SETTINGS), SETTINGS)
    tail = foam_checks.tail_panel_loads(sizing, layout, epp_kit.epp_tail_spars(sizing, SETTINGS), SETTINGS)
    assert {p.case for p in tail} == {"V_C gust"}
    r35 = [dataclasses.replace(p, lift_per_span=foam_checks.elliptic_lift(_r35_n(sizing), _semi_m(layout)),
                               case="manoeuvre") for p in tail]
    before = max(panel_crush_check(p, SETTINGS).value_pa for p in (*_by_case(wing, "manoeuvre"), *r35))
    gust = max(panel_crush_check(p, SETTINGS).value_pa for p in (*wing, *tail))
    assert gust > before
    cut = SETTINGS.model_copy(update={"epp_panel_crush_allow_pa": 0.5 * (gust + before)})
    closes = rating_closes(req, {}, DEFAULT_ASSUMPTIONS, cut, kit_closure_db, hard_mass_limit(G1_EPP_HAND).kg)
    assert not closes(G1_EPP_HAND_RATING_MS)
    with pytest.raises(KitUnavailable, match=r"^EPP tail panel FP-.* at the V_C gust\)$"):
        require(panel_crush_check(p, cut) for p in (*wing, *tail))  # the closed design's own kit, at the V_C gust


def _semi_m(layout) -> float:
    (surface,) = layout.tail_surfaces  # g1_epp_hand: one V-tail pair
    return surface.planform.semi_span_m


def _r35_n(sizing) -> float:
    """A tail panel's R35 load, the foam lift the checks used before the gust (Task 8)."""
    (surface,) = sizing.tail_surfaces
    return tail_panel_load_n(surface.area_m2 / (2 if surface.is_symmetric else 1), sizing.v_stall_ms,
                             sizing.v_loiter_ms, SETTINGS)


def test_a_failing_gust_bond_names_the_case(epp):
    gust = _by_case(_wing(epp), "V_Cmax gust")[-1]
    weak = SETTINGS.model_copy(update={"epp_bond_shear_allow_pa": 1.0})
    message = bond_length_check(gust, weak).message
    assert message.startswith(f"{gust.part}: bond shear over the bonded length (lift and pitching moment) exceeds")
    assert message.endswith("of channel at the V_Cmax gust)")
