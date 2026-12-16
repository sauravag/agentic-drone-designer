"""Gust and flutter assessment of the built wing and tails (Task 4: report only, no gates)."""

import numpy as np
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, TubeStock
from src.schemas.structure import FlutterRecord, StructureChecks
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME
from src.tools.fabrication.spar_choice import wing_spar_choice
from src.tools.fabrication.structure_checks import (
    NO_BALANCING_NOTE, TAIL_TORSION_NOTE, member_at, section_thickness_ratio, structure_checks, tail_flutter,
    tail_gust_records, tail_members_from_tubes, tail_panel_geometry, wing_flutter, wing_panel_geometry,
)
from src.tools.fabrication.tubes import SparSegment, tail_panel_load_n, tube_torsional_stiffness_nm2
from src.tools.fabrication.wing_parts import panel_planform, panel_start_m, tail_spar_tubes
from src.tools.fabrication.wing_stiffness import strip_gj_nm2, torsional_stiffness_nm2_at
from src.tools.structures.flutter import in_calibrated_range
from src.tools.structures.gust_basis import default_service_ceiling_m
from tests.cad_helpers import fitted_layout
from tests.reference_designs import saved_kit_design

SETTINGS = DEFAULT_FABRICATION
ALTITUDE_M = default_service_ceiling_m()


@pytest.fixture(scope="module")
def g1():
    """(sizing, layout, wing airfoil, tail airfoil, spar, tail members) of the saved g1 kit design."""
    _, sizing, bom = saved_kit_design("g1")
    layout = fitted_layout(sizing, bom)
    airfoil, tail_airfoil = load_airfoil(layout.airfoil), load_airfoil(TAIL_AIRFOIL_NAME)
    spar = wing_spar_choice(sizing, layout, airfoil, SETTINGS)
    members = tail_members_from_tubes(layout, tail_spar_tubes(sizing, layout, tail_airfoil, SETTINGS), SETTINGS)
    return sizing, layout, airfoil, tail_airfoil, spar, members


@pytest.fixture(scope="module")
def checks(g1) -> StructureChecks:
    sizing, layout, airfoil, _, spar, members = g1
    return structure_checks(sizing, layout, airfoil, spar, members, SETTINGS, ALTITUDE_M)


@pytest.mark.parametrize("dbox_index", [None, 0])
def test_station_gj_matches_the_stiffness_check_strips(g1, dbox_index):
    _, layout, airfoil, _, spar, _ = g1
    dbox = None if dbox_index is None else SETTINGS.dbox_sheet_thickness_m[dbox_index]
    boundary = spar.segments[0].y_end_m  # a step: both paths take the inboard member
    stations = np.array([spar.joint_y_m + 0.01, boundary, 0.5 * (boundary + layout.wing.semi_span_m)])
    strips = strip_gj_nm2(spar, airfoil, dbox, layout.wing.chord_at, stations, SETTINGS)
    for y, gj in zip(stations, strips):
        assert torsional_stiffness_nm2_at(spar, airfoil, dbox, layout.wing.chord_at, float(y), SETTINGS) == \
            pytest.approx(gj, rel=1e-12)
    inboard = tube_torsional_stiffness_nm2(spar.segments[0].tube, SETTINGS)
    assert torsional_stiffness_nm2_at(spar, airfoil, None, layout.wing.chord_at, float(boundary), SETTINGS) == inboard


def test_tube_gj_is_g_times_polar_moment():
    tube = TubeStock(od_m=0.010, id_m=0.008)
    assert tube_torsional_stiffness_nm2(tube, SETTINGS) == pytest.approx(
        SETTINGS.carbon_shear_modulus_pa * tube.polar_moment_m4, rel=1e-15)


def test_member_at_takes_the_inboard_member_and_refuses_a_station_off_the_spar():
    inner, outer = TubeStock(od_m=0.006, id_m=0.004), TubeStock(od_m=0.004, id_m=0.0)
    segments = (SparSegment(inner, 0.05, 0.10), SparSegment(outer, 0.10, 0.20))
    assert member_at(segments, 0.10) == inner and member_at(segments, 0.15) == outer
    with pytest.raises(ValueError):
        member_at(segments, 0.25)


def test_naca_four_digit_sections_take_their_designated_thickness():
    tail = load_airfoil("naca0010")
    assert tail.thickness_ratio > 0.10  # the NACA 4-digit polynomial itself overshoots 10 % by ~3e-5
    assert section_thickness_ratio(tail) == 0.10
    other = load_airfoil("e387")
    assert section_thickness_ratio(other) == other.thickness_ratio


def test_g1_wing_panel_is_outside_tn4197_and_advisory(g1):
    sizing, layout, airfoil, _, spar, _ = g1
    panel = wing_panel_geometry(layout, airfoil, spar.joint_y_m)
    mid = spar.joint_y_m + 0.5 * panel.length_m
    assert panel.length_m == pytest.approx(layout.wing.semi_span_m - spar.joint_y_m)
    assert panel.mid_chord_m == pytest.approx(layout.wing.chord_at(mid))
    assert panel.taper_ratio == pytest.approx(layout.wing.tip_chord_m / layout.wing.chord_at(spar.joint_y_m))
    assert panel.aspect_ratio > 3.0 and not in_calibrated_range(panel)
    estimate = wing_flutter(spar, layout, airfoil, SETTINGS, sizing.v_cruise_ms, ALTITUDE_M)
    assert not estimate.gated and estimate.surface == "wing"
    assert estimate.gj_nm2 == pytest.approx(torsional_stiffness_nm2_at(
        spar, airfoil, spar.dbox_thickness_m, layout.wing.chord_at, mid, SETTINGS), rel=1e-12)


def test_g1_tails_are_inside_the_range_and_gated(g1):
    sizing, layout, _, tail_airfoil, _, members = g1
    for surface in layout.tail_surfaces:
        panel = tail_panel_geometry(layout, surface, tail_airfoil, SETTINGS)
        start = panel_start_m(layout, surface, SETTINGS)
        assert panel.length_m == pytest.approx(panel_planform(surface).semi_span_m - start)
        assert in_calibrated_range(panel), surface.name
        estimate = tail_flutter(layout, surface, members[surface.name], tail_airfoil, SETTINGS, sizing.v_cruise_ms,
                                ALTITUDE_M)
        assert estimate.gated and estimate.surface == surface.name
        # the carbon member only: ribs, film and foam add no torsional stiffness
        tube = member_at(members[surface.name], start + 0.5 * panel.length_m)
        assert estimate.gj_nm2 == tube_torsional_stiffness_nm2(tube, SETTINGS)


def test_tail_members_run_from_the_panel_start_to_the_tip(g1):
    _, layout, _, _, _, members = g1
    for surface in layout.tail_surfaces:
        (segment,) = members[surface.name]
        assert segment.y_start_m == panel_start_m(layout, surface, SETTINGS)
        assert segment.y_end_m == panel_planform(surface).semi_span_m


def test_structure_checks_lists_both_wing_gust_cases_and_every_tail(g1, checks):
    layout = g1[1]
    names = [t.name for t in layout.tail_surfaces]
    assert [r.case for r in checks.wing_gust] == ["V_C", "V_Cmax"]
    assert all(r.load_factor > 1.0 and 0.0 < r.alleviation < 1.0 for r in checks.wing_gust)
    assert [r.surface for r in checks.tail_gust] == names
    assert [r.surface for r in checks.flutter] == ["wing", *names]
    assert checks.altitude_m == ALTITUDE_M
    assert TAIL_TORSION_NOTE in checks.notes


def test_tail_gust_record_says_the_balancing_load_is_not_included(g1, checks):
    sizing, layout = g1[0], g1[1]
    assert checks.tail_gust == tail_gust_records(sizing, layout, SETTINGS)
    for record, surface in zip(checks.tail_gust, layout.tail_surfaces):
        assert not record.balancing_load_included
        assert record.r35_panel_load_n == pytest.approx(tail_panel_load_n(sizing, surface, SETTINGS))
        larger = "gust" if record.gust_panel_load_n > record.r35_panel_load_n else "r35"
        assert record.governing == larger and record.gust_panel_load_n > 0.0
    assert NO_BALANCING_NOTE in checks.notes


def test_flutter_shortfalls_are_the_gated_records_that_fail(checks):
    def record(gated: bool, passed: bool) -> FlutterRecord:
        return FlutterRecord(surface="x", flutter_speed_ms=1.0, required_ms=2.0, gated=gated, panel_aspect_ratio=1.0,
                             thickness_ratio=0.1, passed=passed)

    shortfall = record(True, False)
    mixed = checks.model_copy(update={"flutter": (record(False, False), record(True, True), shortfall)})
    assert mixed.flutter_shortfalls == (shortfall,)


def test_checks_round_trip_through_json(checks):
    assert StructureChecks.model_validate_json(checks.model_dump_json()) == checks
    with pytest.raises(ValueError):
        StructureChecks.model_validate({**checks.model_dump(), "unexpected": 1})
