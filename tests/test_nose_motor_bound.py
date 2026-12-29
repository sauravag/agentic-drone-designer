"""The nose's motor load bound (fault (l) of Task 17b, judged not a fault): `nose_loads.motor_loads` knows only the
match's hardest point, so it takes the shaft power at full throttle by the cube law (power over throttle cubed) and the
thrust of an ideal propeller standing still with that power. That must not be under what the real set can pull: the
propeller's table at full throttle on a fully charged pack, with no current limit in the speed controller (hobby
controllers do not limit it; the table's own figure is held at the motor's rated current)."""

import dataclasses

import pytest

from src.tools.aero_cad import components
from src.tools.flight_control.propulsion_plant import charged_cell_voltage_v, pack_series
from src.tools.fabrication.nose_loads import _hardest_point, motor_loads
from src.tools.propulsion.prop_tables import propeller_table
from src.tools.propulsion.propulsor import propulsor_from_parts, shaft_for_thrust
from src.tools.propulsion.torque_bound import torque_bound
from src.tools.structures.gust_basis import design_speeds
from src.tools.sizing.aero_model import air_properties
from tests.cad_helpers import _fitted_layout
from tests.pod_fixtures import closed_design

AIR: tuple[float, float, float] = (1.225, 1.789e-5, 340.3)  # sea level, as the nose's bound
UNLIMITED_A: float = 1e6


def with_its_bound(sizing, bom):
    """The saved g1 (sized before the bound was stored) with the bound its match records today: `torque_bound` on its
    own motor, propeller and full pack, in sea-level air (g1's matched points fly no denser)."""
    motor, prop = bom.cruise_motor, bom.cruise_propeller
    no_load = motor.kv * (charged_cell_voltage_v(bom.battery) * pack_series(bom.battery) - motor.i0_a * motor.rm_ohm)
    found = torque_bound(propeller_table(prop.diameter_m, prop.pitch_m), no_load,
                         design_speeds(sizing.v_cruise_ms).v_d_ms, AIR[0])
    match = sizing.propulsion_match.model_copy(update={"cruise_torque_bound_nm": found.torque_nm,
                                                       "cruise_no_load_rpm": no_load})
    return sizing.model_copy(update={"propulsion_match": match})


@pytest.fixture(scope="module")
def g1_bound() -> tuple:
    sizing, bom = closed_design("g1")
    sizing = with_its_bound(sizing, bom)
    layout = _fitted_layout(sizing, bom)
    return sizing, bom, layout, motor_loads(sizing, layout, (components.cruise_motor(bom, layout),))


def test_the_bound_is_what_an_ideal_propeller_pulls_at_rest_with_the_full_throttle_power(g1_bound: tuple) -> None:
    """Checked through the propulsor's own figure of merit (ideal power over shaft power, an independent piece of code):
    at the bound's thrust and the cube-law shaft power it is 1, an ideal propeller standing still."""
    sizing, bom, _, motor = g1_bound
    power_w, _, throttle = _hardest_point(sizing)
    real = propulsor_from_parts(bom.cruise_motor, bom.cruise_propeller, bom.cruise_esc, bom.battery)
    density, _ = air_properties(0.0)
    assert real._efficiency(motor.thrust_n, 0.0, density, power_w / throttle**3) == pytest.approx(1.0, rel=1e-9)
    assert motor.thrust_n == pytest.approx(46.97, abs=0.01)  # g1 on 2026-12-29: 913.7 W on a 10 in disc


def test_the_bound_is_over_the_real_sets_pull_on_a_full_pack_without_a_current_limit(g1_bound: tuple) -> None:
    """From rest to the dive speed V_D, as the torque's guard (review: 28.4 N was this set's pull at 16 m/s, the
    `packed` fixture's top speed; 25.9 N the most up to 12 m/s; on to V_D it is more)."""
    sizing, bom, _, motor = g1_bound
    real = propulsor_from_parts(bom.cruise_motor, bom.cruise_propeller, bom.cruise_esc, bom.battery)
    free, full_v = _free_set(bom)
    most = max(free.thrust_n(1.0, v, *AIR, bus_voltage_v=full_v) for v in _to_the_dive(sizing))
    table = real.thrust_n(1.0, 0.0, *AIR)
    assert table < most < motor.thrust_n  # g1: 9.3 N at the rated current, 29.7 N without (near 22 m/s), bound 47.0


DIVE_STEPS: int = 18  # speeds from rest to the design's dive speed at which the real set is run


def _to_the_dive(sizing) -> tuple[float, ...]:
    """Rest to V_D (`gust_basis.design_speeds`), the fastest the aircraft is designed to fly."""
    v_d = design_speeds(sizing.v_cruise_ms).v_d_ms
    return tuple(v_d * k / DIVE_STEPS for k in range(DIVE_STEPS + 1))


def _free_set(bom):
    """The real set on a full pack with no current limit, and that pack's voltage."""
    real = propulsor_from_parts(bom.cruise_motor, bom.cruise_propeller, bom.cruise_esc, bom.battery)
    return dataclasses.replace(real, max_current_a=UNLIMITED_A), charged_cell_voltage_v(bom.battery) * pack_series(
        bom.battery)


def test_the_torque_bound_is_over_the_real_sets_turn_from_rest_to_the_dive_speed(g1_bound: tuple) -> None:
    """The builder's guard (d04ec0bb, test_nose_mount) run on to V_D: the shaft torque of the real set at full throttle,
    on a full pack, with no current limit, at each speed from rest to the dive speed, under the torque the nose is
    checked with. g1 (V_D 25.2 m/s): 0.70 N m at rest, 0.85 near V_D; the old bound (the hardest point by the cube law)
    gave 0.745."""
    sizing, bom, _, motor = g1_bound
    free, full_v = _free_set(bom)
    most = max(shaft_for_thrust(free.table, free.thrust_n(1.0, v, *AIR, bus_voltage_v=full_v), v, *AIR)[1]
               for v in _to_the_dive(sizing))
    assert most < motor.torque_nm
