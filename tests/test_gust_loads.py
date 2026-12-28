"""CS-VLA 341 / 425 / 443 gust loads.

Hand-worked case: M = 4 kg, S = 0.4 m^2 (M/S = 10 kg/m^2), c = 0.2 m, a = 5 /rad, V = 20 m/s, U = 15.2 m/s,
rho0 = 1.225: mu_g = 2*10/(1.225*0.2*5) = 16.3265, Kg = 0.88*mu/(5.3+mu) = 0.66434,
n = 1 + 0.5*1.225*20*5*0.66434*15.2/(10*9.80665) = 7.3069.
"""

import math

import pytest

from src.tools.flight_control.flight_model import VTAIL_EFFECTIVE_ASPECT
from src.tools.sizing.aero_model import air_properties, helmbold_lift_slope
from src.tools.structures.gust_basis import GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS, KG_NUMERATOR
from src.units import G0
from src.tools.structures.gust_loads import (
    DOWNWASH_FACTOR,
    FIN_END_PLATE_FACTOR,
    KGT_UPPER_BOUND,
    WingGustBasis,
    WingGustCase,
    gust_alleviation_factor,
    gust_load_factor,
    gust_mass_ratio,
    htail_gust_increment_n,
    panel_gust_load_n,
    pratt_load_factor,
    tail_lift_slope_per_rad,
    vtail_gust_increment_n,
    wing_gust_basis,
    wing_gust_cases,
)

from src.schemas.state import SizingOutput

RHO0 = air_properties(0.0)[0]
KG = 0.664339


@pytest.fixture
def sizing_output() -> SizingOutput:
    return SizingOutput(
        mtow_kg=10.0, empty_mass_kg=5.0, payload_mass_kg=1.0, fuel_mass_kg=0.0, battery_mass_kg=4.0,
        avionics_mass_kg=0.4, avionics_power_w=14.0, wing_area_m2=0.8, wingspan_m=3.0, mean_chord_m=0.27,
        aspect_ratio=11.25, fuselage_length_m=1.5, fuselage_diameter_m=0.2, cruise_power_w=300.0,
        hover_power_w=0.0, v_stall_ms=14.0, v_loiter_ms=18.0, assumed_ld_cruise=15.0, dod_group=2,
        propulsion_type="electric", airframe_topology="fixed_wing", airfoil="sd7037", cl_max=1.2, cd0=0.03,
        oswald_e=0.8, horizontal_tail_area_m2=0.12, vertical_tail_area_m2=0.06, tail_arm_m=0.8,
        battery_energy_j=2.9e6, battery_peak_power_w=900.0, generator_power_w=0.0, cruise_motor_power_w=600.0,
        vtol_thrust_per_motor_n=0.0, rotor_diameter_m=0.0, energy_reserve_fraction=0.2, phases=(),
        v_cruise_ms=25.0)
BASIS = WingGustBasis(4.0, 0.4, 0.2, 10.0, 20.0, cl_max=1.2)  # V_S 11.6 m/s: the cap 1.25 (V/V_S)^2 applies


def test_pratt_mass_ratio_and_alleviation_match_the_hand_worked_case():
    mu = gust_mass_ratio(10.0, 0.2, 5.0)
    assert mu == pytest.approx(16.32653, rel=1e-4)
    assert gust_alleviation_factor(mu) == pytest.approx(KG, rel=1e-4)


def test_pratt_load_factor_matches_the_hand_worked_case():
    assert pratt_load_factor(10.0, 0.2, 5.0, 20.0, 15.2) == pytest.approx(7.3069, rel=1e-3)


def test_gust_load_factor_delegates_to_the_pratt_form():
    assert BASIS.wing_loading_kg_m2 == pytest.approx(10.0)
    n = gust_load_factor(BASIS, 20.0, 15.2)
    assert n == pytest.approx(pratt_load_factor(10.0, 0.2, BASIS.lift_slope_per_rad, 20.0, 15.2))


def test_wing_gust_cases_use_ul5_3_speeds_at_vc_and_vcmax():
    vc, vcmax = wing_gust_cases(BASIS)
    assert (vc.speed_ms, vc.gust_ms, vcmax.speed_ms, vcmax.gust_ms) == pytest.approx((20.0, 15.2, 25.2, 7.6))
    assert (vc.label, vcmax.label) == ("V_C", "V_Cmax")
    assert vc.q_pa == pytest.approx(0.5 * RHO0 * 400.0)
    # fix round 1 of 13k: the down gust is capped by the negative lift, 1.25 x CL_min q / (W/S)
    down_line = 1.25 * -0.8 * vc.q_pa / (BASIS.wing_loading_kg_m2 * G0)
    assert vc.negative_load_factor == pytest.approx(max(2.0 - vc.pratt_load_factor, down_line))


def test_htail_increment_matches_the_cs_vla_425_dan_form():
    vc, _ = wing_gust_cases(BASIS)
    dan = vc.alleviation * 15.2 * 20.0 * 4.0 * 0.06 / 16.3 * 10.0
    assert DOWNWASH_FACTOR == 1.0
    assert htail_gust_increment_n(vc, 4.0, 0.06) == pytest.approx(dan, rel=3e-3)


def test_fin_increment_uses_the_conservative_kgt_bound():
    vc, _ = wing_gust_cases(BASIS)
    assert KGT_UPPER_BOUND == KG_NUMERATOR
    expected = 0.5 * RHO0 * 0.88 * 15.2 * 20.0 * 3.0 * 0.04
    assert vtail_gust_increment_n(vc, 3.0, 0.04) == pytest.approx(expected)
    assert expected == pytest.approx(19.66, rel=1e-3)


def test_gust_ms_override_replaces_the_case_gust():
    vc, _ = wing_gust_cases(BASIS)
    assert htail_gust_increment_n(vc, 4.0, 0.06, gust_ms=7.6) == pytest.approx(
        htail_gust_increment_n(vc, 4.0, 0.06) * 7.6 / GUST_UDE_AT_VC_MS)


def test_vtail_panel_takes_the_larger_of_the_normal_components():
    vc, _ = wing_gust_cases(BASIS)
    a, s = 4.0, 0.05
    h = htail_gust_increment_n(vc, a, s)
    f = vtail_gust_increment_n(vc, a, s)
    assert panel_gust_load_n(vc, 0.0, s, a) == pytest.approx(h)
    assert panel_gust_load_n(vc, 90.0, s, a) == pytest.approx(f)
    cg = math.cos(math.radians(45.0))
    mid = max(htail_gust_increment_n(vc, a, s, gust_ms=15.2 * cg), vtail_gust_increment_n(vc, a, s, gust_ms=15.2 * cg))
    assert panel_gust_load_n(vc, 45.0, s, a) == pytest.approx(mid)


def test_tail_lift_slope_is_helmbold_with_the_end_plate_factor_on_a_fin():
    # span 0.4, area 0.1 -> AR 1.6
    flat = tail_lift_slope_per_rad(0.4, 0.1, is_fin=False)
    assert flat == pytest.approx(2 * math.pi * 1.6 / (2 + math.sqrt(1.6**2 + 4)))
    fin = tail_lift_slope_per_rad(0.4, 0.1, is_fin=True)
    ar = FIN_END_PLATE_FACTOR * 1.6
    assert fin == pytest.approx(2 * math.pi * ar / (2 + math.sqrt(ar**2 + 4)))


def test_wing_gust_basis_reads_the_sizing_record(sizing_output):
    basis = wing_gust_basis(sizing_output)
    assert basis.mtow_kg == sizing_output.mtow_kg and basis.v_cruise_ms == sizing_output.v_cruise_ms


def test_wing_gust_basis_refuses_a_record_without_cruise_speed(sizing_output):
    with pytest.raises(ValueError, match="cruise"):
        wing_gust_basis(sizing_output.model_copy(update={"v_cruise_ms": None}))


def test_fin_end_plate_factor_keeps_the_flight_model_value():
    assert FIN_END_PLATE_FACTOR == 1.55
    assert VTAIL_EFFECTIVE_ASPECT == pytest.approx(2.325)
    assert GUST_UDE_AT_VCMAX_MS == 7.6


def test_tail_increments_are_signed_and_the_panel_load_is_a_magnitude():
    vc, _ = wing_gust_cases(BASIS)
    assert htail_gust_increment_n(vc, 4.0, 0.06, gust_ms=-15.2) == pytest.approx(-htail_gust_increment_n(vc, 4.0, 0.06))
    assert vtail_gust_increment_n(vc, 4.0, 0.06, gust_ms=-15.2) == pytest.approx(-vtail_gust_increment_n(vc, 4.0, 0.06))
    down = WingGustCase("V_C", vc.speed_ms, -vc.gust_ms, vc.load_factor, vc.alleviation)
    assert panel_gust_load_n(down, 30.0, 0.05, 4.0) == pytest.approx(panel_gust_load_n(vc, 30.0, 0.05, 4.0))
    assert panel_gust_load_n(down, 30.0, 0.05, 4.0) > 0.0


def test_helmbold_lift_slope_is_validated():
    for bad in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            helmbold_lift_slope(bad)
