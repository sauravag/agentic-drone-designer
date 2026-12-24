"""Gust and flutter assessment of the built wing and tails (Task 4: report only, no gates); the kit and the CAD record
carry it (Task 10)."""

import numpy as np
import pytest

from src.schemas.fabrication import DEFAULT_CARBON_SHEAR_MODULUS_PA_BASIS, DEFAULT_FABRICATION, TubeStock
from src.schemas.state import CADArtifacts
from src.schemas.structure import FlutterRecord, StructureChecks
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME
from src.tools.fabrication.spar_choice import wing_spar_choice
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.structure_checks import (
    NO_BALANCING_NOTE, TAIL_TORSION_NOTE, SparEndsInboard, flutter_altitude_m, member_at, section_thickness_ratio,
    structure_checks, tail_flutter, tail_gust_records, tail_members_from_tubes, tail_panel_geometry, wing_flutter,
    wing_panel_geometry,
)
from src.tools.fabrication.tail_boom import r35_panel_load_n, tail_panel_count
from src.tools.fabrication.tubes import FIT_EPS_M, SparSegment, spar_member_at, tube_torsional_stiffness_nm2
from src.tools.fabrication.tail_parts import first_rib_without_hole, panel_planform, panel_start_m
from src.tools.fabrication.wing_parts import spar_depth_at
from src.tools.fabrication.tail_spars import tail_spar_tubes
from src.tools.fabrication.yaw_inertia import yaw_gyration
from src.tools.structures.gust_loads import (
    panel_gust_load_n, tail_lift_slope_per_rad, vertical_gust_alleviation, wing_gust_basis, wing_gust_cases,
)
from src.tools.fabrication.wing_stiffness import strip_gj_nm2, torsional_stiffness_nm2_at
from src.tools.structures import flutter as flutter_module
from src.tools.structures.flutter import in_calibrated_range
from src.tools.structures.gust_basis import default_service_ceiling_m
from tests.cad_helpers import fitted_layout, real_components
from tests.reference_designs import saved_kit_design

SETTINGS = DEFAULT_FABRICATION
ALTITUDE_M = default_service_ceiling_m()


@pytest.fixture(scope="module")
def g1():
    """(sizing, layout, wing airfoil, tail airfoil, spar, tail members) of the saved g1 kit design. Master merge: the
    old saved g1 record (g1_custom since payload placement Task 11c) the file was set on: the Raptor record's wing is
    refused at its own root under the gust, and at x1.06 its smaller tail admits no 8x6 tube even at its root rib."""
    _, sizing, bom = saved_kit_design("g1_custom")
    layout = fitted_layout(sizing, bom)
    airfoil, tail_airfoil = load_airfoil(layout.airfoil), load_airfoil(TAIL_AIRFOIL_NAME)
    spar = wing_spar_choice(sizing, layout, airfoil, SETTINGS)
    members = tail_members_from_tubes(layout, tail_spar_tubes(sizing, layout, tail_airfoil, SETTINGS), tail_airfoil,
                                      SETTINGS)
    return sizing, layout, airfoil, tail_airfoil, spar, members


@pytest.fixture(scope="module")
def g2_vtail():
    """(sizing, layout, tail airfoil, tail members) of the saved g2_vtail kit design (V-tail on a root block)."""
    _, sizing, bom = saved_kit_design("g2_vtail")
    layout = fitted_layout(sizing, bom, with_propeller=True)
    tail_airfoil = load_airfoil(TAIL_AIRFOIL_NAME)
    members = tail_members_from_tubes(layout, tail_spar_tubes(sizing, layout, tail_airfoil, SETTINGS), tail_airfoil,
                                      SETTINGS)
    return sizing, layout, tail_airfoil, members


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


def test_spar_member_at_refuses_a_station_off_the_spar_with_a_value_error(g1):
    spar = g1[4]
    assert spar_member_at(spar, spar.joint_y_m) == spar.segments[0].tube
    with pytest.raises(ValueError):
        spar_member_at(spar, spar.segments[-1].y_end_m + 0.01)


def test_carbon_shear_modulus_carries_its_basis():
    assert "Rock West" in DEFAULT_CARBON_SHEAR_MODULUS_PA_BASIS
    assert "800,000 psi" in DEFAULT_CARBON_SHEAR_MODULUS_PA_BASIS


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


def _assert_ends_where_the_kit_spar_fits(layout, surface, tail_airfoil, segment):
    plan, start = panel_planform(surface), panel_start_m(layout, surface, SETTINGS)
    assert segment.y_start_m == start and start < segment.y_end_m <= plan.semi_span_m
    depth = spar_depth_at(plan, tail_airfoil, SETTINGS, root_doubler_m=None)
    assert depth(segment.y_end_m) >= segment.tube.od_m - FIT_EPS_M  # the depth still admits the tube there
    blocked = first_rib_without_hole(plan, start, tail_airfoil, segment.tube, SETTINGS)
    assert blocked is None or segment.y_end_m < blocked  # inboard of the first rib that cannot carry its hole


def test_tail_members_run_from_the_panel_start_to_where_the_spar_fits(g1):
    _, layout, _, tail_airfoil, _, members = g1
    for surface in layout.tail_surfaces:
        (segment,) = members[surface.name]
        _assert_ends_where_the_kit_spar_fits(layout, surface, tail_airfoil, segment)


def test_a_tail_spar_too_thick_for_the_outboard_ribs_gets_no_flutter_credit(g1):
    sizing, layout, airfoil, tail_airfoil, spar, members = g1
    htail = next(t for t in layout.tail_surfaces if t.name == "htail")
    # fits the root ribs, not the thin outboard ones. Master merge: 8x6 -> 7x5 mm (a constructed tube): saved g1_custom's
    # pod now houses its payload and is longer, its htail root sits further out, and 8x6 no longer fits even the root rib
    # there; 7x5 runs 83.4-115.4 mm, inboard of the panel's mid-station at 156.2 mm (merge-logs/rows.md)
    thick = TubeStock(od_m=0.007, id_m=0.005)
    short = tail_members_from_tubes(layout, {**{k: v[0].tube for k, v in members.items()}, "htail": thick},
                                    tail_airfoil, SETTINGS)
    (segment,) = short["htail"]
    _assert_ends_where_the_kit_spar_fits(layout, htail, tail_airfoil, segment)
    panel = tail_panel_geometry(layout, htail, tail_airfoil, SETTINGS)
    mid = panel_start_m(layout, htail, SETTINGS) + 0.5 * panel.length_m
    assert segment.y_end_m < mid
    with pytest.raises(SparEndsInboard):
        tail_flutter(layout, htail, short["htail"], tail_airfoil, SETTINGS, sizing.v_cruise_ms, ALTITUDE_M)
    result = structure_checks(sizing, layout, airfoil, spar, short, SETTINGS, ALTITUDE_M)
    record = next(r for r in result.flutter if r.surface == "htail")
    assert record.gated and not record.passed and record.flutter_speed_ms == 0.0
    assert "inboard of the 50 % station" in record.note and f"{segment.y_end_m:.3f}" in record.note
    assert record in result.flutter_shortfalls


def test_an_advisory_tail_whose_spar_ends_inboard_is_never_a_flutter_shortfall(g1, monkeypatch):
    """Task 10 fix round 1, Minor 2: an unassessed tail (no GJ at its 50 % station) is gated only where its panel is
    inside TN 4197's calibrated range; outside it the record is advisory and never reaches the gate."""
    sizing, layout, airfoil, tail_airfoil, spar, members = g1
    thick = TubeStock(od_m=0.008, id_m=0.006)  # ends inboard of the htail's 50 % station (the test above)
    short = tail_members_from_tubes(layout, {**{k: v[0].tube for k, v in members.items()}, "htail": thick},
                                    tail_airfoil, SETTINGS)
    monkeypatch.setattr(flutter_module, "in_calibrated_range", lambda _panel: False)
    result = structure_checks(sizing, layout, airfoil, spar, short, SETTINGS, ALTITUDE_M)
    record = next(r for r in result.flutter if r.surface == "htail")
    assert not record.gated and not record.passed and "inboard of the 50 % station" in record.note
    assert record not in result.flutter_shortfalls


def test_v_tail_panels_take_the_panel_normal_gust_and_their_own_spar(g2_vtail):
    sizing, layout, tail_airfoil, members = g2_vtail
    (surface,) = layout.tail_surfaces
    assert surface.planform.is_symmetric and 0.0 < surface.dihedral_deg < 90.0
    plan = surface.planform
    slope = tail_lift_slope_per_rad(2.0 * plan.semi_span_m, plan.area_m2, is_fin=False)
    panel_area = plan.area_m2 / tail_panel_count(surface)
    kgt = vertical_gust_alleviation(yaw_gyration(sizing, layout, surface), panel_area,
                                    plan.area_m2 / (2.0 * plan.semi_span_m), slope)  # Task 7 I1: K_gt from the yaw
    expected = max(panel_gust_load_n(case, surface.dihedral_deg, panel_area, slope, kgt)
                   for case in wing_gust_cases(wing_gust_basis(sizing)))
    (record,) = tail_gust_records(sizing, layout, SETTINGS)
    assert record.surface == surface.name and record.gust_panel_load_n == pytest.approx(expected)
    assert record.r35_panel_load_n == pytest.approx(r35_panel_load_n(sizing, surface, SETTINGS))
    (segment,) = members[surface.name]
    _assert_ends_where_the_kit_spar_fits(layout, surface, tail_airfoil, segment)
    estimate = tail_flutter(layout, surface, members[surface.name], tail_airfoil, SETTINGS, sizing.v_cruise_ms,
                            ALTITUDE_M)
    assert estimate.gated and estimate.panel.thickness_ratio == 0.10
    assert estimate.panel.length_m == pytest.approx(plan.semi_span_m - panel_start_m(layout, surface, SETTINGS))
    assert estimate.gj_nm2 == tube_torsional_stiffness_nm2(segment.tube, SETTINGS)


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
        assert record.r35_panel_load_n == pytest.approx(r35_panel_load_n(sizing, surface, SETTINGS))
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


# ------------------------------------------------------------------ the kit and CAD record (Task 10) ---
@pytest.fixture(scope="module")
def g1_kit(kit_designs, g1_kit_inputs):
    layout, airfoil = g1_kit_inputs[0], g1_kit_inputs[1]
    placed = (*real_components(kit_designs, "g1", layout), *components.vtol_motors(kit_designs["g1"][1], layout))
    return build_kit(kit_designs["g1"][0], layout, airfoil, placed, SETTINGS)


def test_the_g1_kit_carries_its_structure_checks(kit_designs, g1_kit_inputs, g1_kit):
    sizing, (layout, airfoil) = kit_designs["g1"][0], g1_kit_inputs[:2]
    record = g1_kit.structure
    assert isinstance(record, StructureChecks)
    assert [r.case for r in record.wing_gust] == ["V_C", "V_Cmax"]
    assert [r.surface for r in record.flutter] == ["wing", *(t.name for t in layout.tail_surfaces)]
    assert record.altitude_m == flutter_altitude_m(sizing)
    tail_airfoil = load_airfoil(TAIL_AIRFOIL_NAME)
    members = tail_members_from_tubes(layout, tail_spar_tubes(sizing, layout, tail_airfoil, SETTINGS), tail_airfoil,
                                      SETTINGS)  # the tubes the kit built
    assert record == structure_checks(sizing, layout, airfoil, g1_kit.spar, members, SETTINGS,
                                      flutter_altitude_m(sizing))


def _cad_record() -> dict:
    return dict(oml_step_path="a.step", assembly_step_path="b.step", oml_vsp3_path="a.vsp3", x_cg_m=0.5,
                static_margin=0.1, collision_count=0, as_built_mass_kg=10.0, ixx_kgm2=1.0, iyy_kgm2=1.0,
                izz_kgm2=1.0, ixz_kgm2=0.0)


def test_cad_artifacts_without_structure_checks_still_validate(checks):
    old = CADArtifacts.model_validate(_cad_record())  # a record saved before Task 10
    assert old.structure_checks is None
    assert "structure_checks" not in old.model_dump(mode="json")  # no new key on a design without a kit
    built = CADArtifacts(**_cad_record(), structure_checks=checks)
    assert CADArtifacts.model_validate_json(built.model_dump_json()).structure_checks == checks
