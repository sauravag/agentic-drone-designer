"""Task 13r: sizing's balance estimate. The CG sizing places the gear and the battery at is the target margin ahead of
the neutral point of AeroSandbox's lattice plus the handbook pod term, not ahead of the wing's aerodynamic centre."""

import dataclasses
import math

import pytest

from src.tools.aero_cad.stability import pod_cm_alpha_per_rad
from src.tools.sizing import mass_model
from src.tools.sizing.balance import BALANCE_REFRESH_TOL_MAC, is_same_balance, sizing_balance, sizing_vlm_model
from src.tools.sizing.layouts import layout_spec, trapezoid_mac_m
from src.tools.sizing.mass_model import WING_TAPER_RATIO, Geometry, sizing_cg_x_m, sizing_gear
from src.tools.sizing.pod_shape import PodShape

TRACTOR = layout_spec("pod_boom_tractor")
NP_SHIFT_MAC = 0.25  # about the study's 0.2 MAC


def _geometry() -> Geometry:
    span = math.sqrt(3.6)
    return Geometry(
        wing_area_m2=0.36, aspect_ratio=10.0, wingspan_m=span, mean_chord_m=0.36 / span,
        pod=PodShape.round_pod(0.11, 0.8), horizontal_tail_area_m2=0.06, vertical_tail_area_m2=0.03, tail_arm_m=0.65,
        tail_surfaces=mass_model._tail_surfaces(TRACTOR, 0.06, 0.03, 0.65), prop_reference_m=0.11)


def _mac(geom: Geometry) -> float:
    root = 2.0 * geom.wing_area_m2 / (geom.wingspan_m * (1.0 + WING_TAPER_RATIO))
    return trapezoid_mac_m(root, WING_TAPER_RATIO)


def test_the_cg_sits_the_target_margin_ahead_of_the_neutral_point():
    # Arrange
    at_ac = _geometry()
    aft = dataclasses.replace(at_ac, np_aft_of_wing_ac_mac=NP_SHIFT_MAC)
    # Act
    shift = sizing_cg_x_m(aft, TRACTOR) - sizing_cg_x_m(at_ac, TRACTOR)
    # Assert
    assert shift == pytest.approx(NP_SHIFT_MAC * _mac(at_ac), rel=1e-12)


def test_the_cg_moves_the_gear():
    # Arrange
    at_ac = _geometry()
    aft = dataclasses.replace(at_ac, np_aft_of_wing_ac_mac=NP_SHIFT_MAC)
    # Act
    mains = [max(c.x_m for c in sizing_gear(g, TRACTOR, "runway", 0.25, 4.0).contacts) for g in (at_ac, aft)]
    # Assert: the main wheels follow the CG aft
    assert mains[1] - mains[0] > 0.5 * NP_SHIFT_MAC * _mac(at_ac)


def test_the_neutral_point_is_the_lattice_s_less_the_pod_term():
    # Arrange
    geom = _geometry()
    model = sizing_vlm_model(geom, "sd7037", 1.0, None)
    # Act
    found = sizing_balance(geom, "sd7037", 1.0, None, speed_ms=18.0, altitude_m=500.0, cl=0.6)
    # Assert: the pod's destabilising term (Nelson) moves the lattice's neutral point forward by Cm_pod / CL_alpha
    pod = pod_cm_alpha_per_rad(geom.pod, model.wing, geom.wing_area_m2, model.cref_m)
    assert found.pod_cm_alpha_per_rad == pytest.approx(pod)
    assert found.np_aft_of_wing_ac_mac == pytest.approx(
        found.surfaces_np_aft_of_wing_ac_mac - pod / found.cl_alpha_per_rad, rel=1e-9)
    assert 0.0 < found.np_aft_of_wing_ac_mac < found.surfaces_np_aft_of_wing_ac_mac


def test_a_neutral_point_within_the_tolerance_is_the_same_balance():
    assert is_same_balance(0.20, 0.20 + 0.9 * BALANCE_REFRESH_TOL_MAC)
    assert not is_same_balance(0.20, 0.20 + 1.1 * BALANCE_REFRESH_TOL_MAC)


# ------------------------------------------------------------------ review of Task 13r, I2: the pod and station built


def test_the_balance_takes_the_built_pod_for_its_pod_term_and_wing_seat():
    # Arrange: the kit's pod is wider than the sized one (g1_hand's 125 -> 177 mm)
    geom = _geometry()
    built = PodShape.round_pod(0.16, 0.8)
    # Act
    sized = sizing_balance(geom, "sd7037", 1.0, None, speed_ms=18.0, altitude_m=500.0, cl=0.6)
    on_built = sizing_balance(geom, "sd7037", 1.0, None, speed_ms=18.0, altitude_m=500.0, cl=0.6, pod=built)
    # Assert: the pod's term is the built pod's, and a wider pod moves the neutral point forward
    model = sizing_vlm_model(geom, "sd7037", 1.0, None, pod=built)
    assert on_built.pod_cm_alpha_per_rad == pytest.approx(
        pod_cm_alpha_per_rad(built, model.wing, geom.wing_area_m2, model.cref_m))
    assert on_built.np_aft_of_wing_ac_mac < sized.np_aft_of_wing_ac_mac


def test_the_balance_takes_the_wing_station_it_is_given():
    geom = _geometry()
    default, aft = sizing_vlm_model(geom, "sd7037", 1.0, None), sizing_vlm_model(geom, "sd7037", 1.0, None,
                                                                                 station=0.45)
    assert aft.wing.x_ac_m > default.wing.x_ac_m


def test_the_record_names_the_pod_the_station_and_the_lattice_s_stated_bias():
    from src.tools.sizing.balance import LATTICE_BIAS_MAC, balance_record
    geom = _geometry()
    found = sizing_balance(geom, "sd7037", 1.0, None, speed_ms=18.0, altitude_m=500.0, cl=0.6)
    record = balance_record(found, found.np_aft_of_wing_ac_mac, 0.11, pod_width_m=0.16, wing_station=0.45)
    assert (record.pod_width_m, record.wing_station) == (0.16, 0.45)
    assert record.lattice_bias_mac == LATTICE_BIAS_MAC


def test_sizing_on_a_built_pod_and_a_cad_station_balances_there():
    """Review of Task 13r, I2: the pass's balance sees the pod the drag sees (the built one) and, on a CAD re-run, the
    CAD's wing station."""
    from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
    from src.tools.sizing.built_mass import BuiltMass
    from src.tools.sizing.mission_solver import size_aircraft
    from tests.reference_designs import CASES
    # Arrange: g1_hand's sized pod, and a built one 40 mm wider at the CAD's station 0.35
    plain = size_aircraft(CASES["g1_hand"], {}, DEFAULT_ASSUMPTIONS)
    wider = PodShape.round_pod(plain.fuselage_diameter_m + 0.04, plain.fuselage_length_m)
    built = BuiltMass({}, wider, plain.fuselage_diameter_m, wing_station=0.35)
    # Act
    on_built = size_aircraft(CASES["g1_hand"], {}, DEFAULT_ASSUMPTIONS, built)
    # Assert
    assert plain.balance.pod_width_m == pytest.approx(plain.fuselage_diameter_m)
    assert on_built.balance.pod_width_m == pytest.approx(wider.width_m)
    assert on_built.balance.wing_station == pytest.approx(0.35)
