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
from src.tools.propulsion.propulsor import propulsor_from_parts
from src.tools.sizing.aero_model import air_properties
from tests.cad_helpers import _fitted_layout
from tests.pod_fixtures import closed_design

AIR: tuple[float, float, float] = (1.225, 1.789e-5, 340.3)  # sea level, as the nose's bound
SPEEDS_MS: tuple[float, ...] = (0.0, 4.0, 8.0, 12.0, 16.0)  # the take-off run and the climb
UNLIMITED_A: float = 1e6


@pytest.fixture(scope="module")
def g1_bound() -> tuple:
    sizing, bom = closed_design("g1")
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
    _, bom, _, motor = g1_bound
    real = propulsor_from_parts(bom.cruise_motor, bom.cruise_propeller, bom.cruise_esc, bom.battery)
    free = dataclasses.replace(real, max_current_a=UNLIMITED_A)
    full_v = charged_cell_voltage_v(bom.battery) * pack_series(bom.battery)
    most = max(free.thrust_n(1.0, v, *AIR, bus_voltage_v=full_v) for v in SPEEDS_MS)
    table = real.thrust_n(1.0, 0.0, *AIR)
    assert table < most < motor.thrust_n  # g1: 9.3 N held at the rated current, 25.9 N without, bound 47.0 N
