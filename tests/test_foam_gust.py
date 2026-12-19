"""Task 8 (gust-flutter plan): the EPP foam checks under the gust. The foam wing's crush and bond checks run at the
manoeuvre case (n_limit, the R30 flight q) and at each wing gust case (CS-VLA 341 at V_C and V_Cmax, the design's gust
rating when it has one): the elliptic lift of n_gust x W / 2 and the torque at the case's own q (Cm0 and full aileron,
as the manoeuvre case). A tail panel's foam lift is its spar's design load, the larger of R35 and its CS-VLA 425/443
gust load. A failing check names its case. The spec: "the gust load goes to the structure that already carries the
manoeuvre load"."""

import dataclasses
from pathlib import Path

import pytest

from scripts.gust_flutter_margins import kit_layout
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
from tests.reference_designs import CASES, G1_EPP_HAND

SETTINGS = DEFAULT_FABRICATION
REL = 1e-9
G1_EPP_HAND_RATING_MS = 9.4  # Task 6 decision A: the largest V_C gust g1_epp_hand closes at (test_wing_gust_cases)
CASE_NAMES = {"manoeuvre", "V_C gust", "V_Cmax gust"}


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
    sizing, layout, _, _ = epp
    panels = _wing(epp)
    manoeuvre = _by_case(panels, "manoeuvre")[-1]  # the outer panel: it holds the aileron
    q_manoeuvre = flight_q_pa(sizing.v_stall_ms, sizing.v_loiter_ms, SETTINGS)
    offset = abs(SPAR_CHORD_STATION - AC_CHORD_FRACTION)
    chord = layout.wing.chord_at
    cases = design_gust_cases(sizing)
    assert [c.gust_ms for c in cases] == pytest.approx([9.4, 4.7])  # the rated gusts
    for case in cases:
        gust = _by_case(panels, f"{case.label} gust")[-1]
        assert gust.lift_per_span(0.0) / manoeuvre.lift_per_span(0.0) == pytest.approx(
            case.load_factor / SETTINGS.n_limit, rel=REL)
        # the pitching moment (Cm0 and full aileron) at the case's q, plus the gust lift's offset from the spar
        for s in (manoeuvre.ends[0], 0.5 * sum(manoeuvre.ends)):
            moment = manoeuvre.torque_per_span(s) - manoeuvre.lift_per_span(s) * offset * chord(s)
            expected = moment * case.q_pa / q_manoeuvre + gust.lift_per_span(s) * offset * chord(s)
            assert gust.torque_per_span(s) == pytest.approx(expected, rel=REL)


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
