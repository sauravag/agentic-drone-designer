"""Task 5 margins script: the spar interaction under a gust case and the stiffness factor a surface needs."""

import math

import pytest

from scripts.gust_flutter_margins import gj_factor_to_pass, spar_interaction
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.fabrication.spar_choice import kit_spar_torsion, wing_spar_choice
from src.tools.fabrication.structure_checks import wing_flutter
from src.tools.fabrication.tubes import (
    SEA_LEVEL_DENSITY_KG_M3, flight_dynamic_pressure_pa, gust_load_case, load_cases, tube_ratio, wing_gust_torques,
)
from src.tools.structures.flutter import estimate_flutter, required_flutter_speed_ms
from src.tools.structures.gust_basis import default_service_ceiling_m
from src.tools.structures.gust_loads import WingGustCase, wing_gust_basis, wing_gust_cases
from tests.cad_helpers import fitted_layout
from tests.reference_designs import saved_g1_at_its_lever_end

SETTINGS = DEFAULT_FABRICATION
ALTITUDE_M = default_service_ceiling_m()


@pytest.fixture(scope="module")
def g1():
    """(sizing, layout, airfoil, spar) of the saved g1 kit design (no lift booms)."""
    _, sizing, bom = saved_g1_at_its_lever_end()
    layout = fitted_layout(sizing, bom)
    airfoil = load_airfoil(layout.airfoil)
    return sizing, layout, airfoil, wing_spar_choice(sizing, layout, airfoil, SETTINGS)


def test_a_gust_case_at_n_limit_and_the_flight_q_is_the_flight_case(g1):
    sizing, layout, _, spar = g1
    q = flight_dynamic_pressure_pa(sizing, SETTINGS)
    case = WingGustCase("V_C", math.sqrt(2.0 * q / SEA_LEVEL_DENSITY_KG_M3), 15.2, SETTINGS.n_limit, 0.7)
    torsion = kit_spar_torsion(sizing, layout, SETTINGS)
    y, semi_span = spar.joint_y_m, layout.wing.semi_span_m
    flight = load_cases(sizing.mtow_kg, semi_span, y, None, torsion, SETTINGS)[0]
    (gust,) = wing_gust_torques((case,), sizing.mtow_kg, semi_span, layout.wing.chord_at, SETTINGS)
    moment, torque = gust_load_case(sizing.mtow_kg, semi_span, y, gust)
    # the same bending; the flight case's torque also carries the aileron's pitching-moment increment (13k fix round 2),
    # which the gust case (symmetric flight) does not
    from src.tools.fabrication.aileron_load import wing_aileron_load
    from src.tools.fabrication.tubes import aero_torque_nm
    aileron = wing_aileron_load(semi_span, sizing.v_stall_ms, sizing.v_loiter_ms, SETTINGS, sizing.v_cruise_ms)
    chord_at = layout.wing.chord_at
    hinge = (aero_torque_nm(sizing.mtow_kg, semi_span, chord_at, q, y, SETTINGS, aileron=aileron)
             - aero_torque_nm(sizing.mtow_kg, semi_span, chord_at, q, y, SETTINGS))
    assert moment == pytest.approx(flight[0], rel=1e-6)
    assert torque + hinge == pytest.approx(flight[1], rel=1e-6) and hinge > 0.0


def test_existing_ratio_is_the_spar_checks_own_and_passes(g1):
    sizing, layout, _, spar = g1
    torsion = kit_spar_torsion(sizing, layout, SETTINGS)
    expected = max(tube_ratio(s.tube, load_cases(sizing.mtow_kg, layout.wing.semi_span_m, s.y_start_m, None, torsion,
                                                 SETTINGS), SETTINGS) for s in spar.segments)
    interaction = spar_interaction(sizing, layout, spar, SETTINGS)
    assert interaction.existing == pytest.approx(expected, rel=1e-12)
    assert interaction.existing <= 1.0 + 1e-9


def test_gust_ratios_are_listed_per_case_and_grow_with_the_load_factor(g1):
    sizing, layout, _, spar = g1
    interaction = spar_interaction(sizing, layout, spar, SETTINGS)
    cases = wing_gust_cases(wing_gust_basis(sizing))
    assert tuple(interaction.gusts) == tuple(c.label for c in cases)
    heavier = sizing.model_copy(update={"mtow_kg": 1.5 * sizing.mtow_kg})
    assert all(v > 0.0 for v in interaction.gusts.values())
    assert spar_interaction(heavier, layout, spar, SETTINGS).gusts["V_C"] > interaction.gusts["V_C"]


def test_gj_factor_brings_the_flutter_speed_to_the_requirement(g1):
    sizing, layout, airfoil, spar = g1
    estimate = wing_flutter(spar, layout, airfoil, SETTINGS, sizing.v_cruise_ms, ALTITUDE_M)
    factor = gj_factor_to_pass(estimate)
    scaled = estimate_flutter("wing", estimate.gj_nm2 * factor, estimate.panel, sizing.v_cruise_ms, ALTITUDE_M)
    assert scaled.flutter_speed_ms == pytest.approx(required_flutter_speed_ms(sizing.v_cruise_ms, ALTITUDE_M),
                                                    rel=1e-9)


def test_a_case_that_does_not_size_is_reported_not_raised(monkeypatch, tmp_path):
    """Task 6: under the gust cases g1_epp_hand no longer sizes at the default knobs; the report says so and goes on."""
    import scripts.gust_flutter_margins as margins
    from src.tools.sizing.errors import NeitherPowertrainError

    def refuse(*args, **kwargs):
        raise NeitherPowertrainError("Neither powertrain closes the mission: no stock spar works")

    monkeypatch.setattr(margins, "size_as_built", refuse)
    report = margins.case_report("g1_epp_hand", tmp_path / "unused.db")
    assert report.startswith("### g1_epp_hand (not sized)")
    assert "Not sized at the default knobs: Neither powertrain closes the mission: no stock spar works" in report
