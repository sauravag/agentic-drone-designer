"""Task 13k fix round 2: the aileron's load case in the wing's torsion, and the tail's control moment at its case.

CS-VLA 455(a)(2): (i) "Sudden maximum displacement of the aileron control at VA"; (iii) "Sufficient deflection at VD
to produce a rate of roll not less than one-third of that obtained in subparagraph (a)(2)(i)". The aileron adds its
pitching-moment increment q c^2 |Cm_delta| delta_max over its span, at the larger of the flight pressure (full throw)
and q_D / 3 (one-third throw at V_D), as the tail's R35 does (`manoeuvre_speed.control_q_pa`). Cm_delta is the foam
check's own (thin-airfoil flap theory on the aileron chord, `wing_stiffness.flap_derivatives`)."""

import math
from types import SimpleNamespace

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.aero_cad.layout import AILERON_CHORD_FRACTION, AILERON_ETA
from src.tools.fabrication import aileron_load
from src.tools.fabrication.manoeuvre_speed import AileronLoad, control_q_pa, dynamic_pressure_pa
from src.tools.fabrication.tubes import aero_torque_nm
from src.tools.fabrication.wing_stiffness import SECTION_LIFT_SLOPE_PER_RAD, flap_derivatives
from src.tools.flight_control.control_channels import AILERON_MAX_RAD

RHO0 = 1.225


def test_the_aileron_coefficient_is_the_foam_checks_own() -> None:
    _, cm_delta = flap_derivatives(AILERON_CHORD_FRACTION, SECTION_LIFT_SLOPE_PER_RAD)
    assert aileron_load.AILERON_MOMENT_COEFFICIENT == pytest.approx(abs(cm_delta) * AILERON_MAX_RAD)
    for words in ("CS-VLA", "455", "at VA", "one-third", "p. 57", "349(b)", "-0.01 delta", "V_D / V_A"):
        assert words in aileron_load.AILERON_LOAD_BASIS, words


def test_the_control_pressure_is_full_throw_at_the_flight_pressure_or_a_third_at_v_d() -> None:
    """g1's speeds: V_S 13.0, loiter 15.0, V_C 18.0 -> the flight pressure at V_A = V_C, 198.4 Pa, above q_D / 3 =
    129.7 Pa. A slow stall (6.0 m/s, V_A 12.0 m/s, 88.2 Pa): q_D / 3 governs."""
    assert control_q_pa(13.0, 15.0, DEFAULT_FABRICATION, 18.0) == pytest.approx(0.5 * RHO0 * 18.0**2, rel=1e-3)
    assert control_q_pa(6.0, 10.0, DEFAULT_FABRICATION, 18.0) == pytest.approx(0.5 * RHO0 * 25.2**2 / 3.0, rel=1e-3)


def test_the_aileron_adds_its_moment_over_its_span_by_hand() -> None:
    """A 0.2 m chord, 1.0 m semi-span wing, the aileron from 0.55 to 0.95 m at 300 Pa: at the root the torque grows by
    300 x 0.2^2 x k x 0.40; outboard of the aileron it does not change."""
    chord = lambda y: 0.2  # noqa: E731
    k = aileron_load.AILERON_MOMENT_COEFFICIENT
    aileron = AileronLoad(q_pa=300.0, start_m=0.55, end_m=0.95, coefficient=k)
    plain = aero_torque_nm(3.0, 1.0, chord, 200.0, 0.0, DEFAULT_FABRICATION)
    with_aileron = aero_torque_nm(3.0, 1.0, chord, 200.0, 0.0, DEFAULT_FABRICATION, aileron=aileron)
    assert with_aileron - plain == pytest.approx(300.0 * 0.04 * k * 0.40, rel=2e-3)
    outboard = aero_torque_nm(3.0, 1.0, chord, 200.0, 0.97, DEFAULT_FABRICATION, aileron=aileron)
    assert outboard == pytest.approx(aero_torque_nm(3.0, 1.0, chord, 200.0, 0.97, DEFAULT_FABRICATION))


def test_the_wing_aileron_load_spans_the_aileron_at_the_control_pressure() -> None:
    load = aileron_load.wing_aileron_load(1.2, 13.0, 15.0, DEFAULT_FABRICATION, 18.0)
    assert (load.start_m, load.end_m) == pytest.approx((AILERON_ETA[0] * 1.2, AILERON_ETA[1] * 1.2))
    assert load.q_pa == pytest.approx(control_q_pa(13.0, 15.0, DEFAULT_FABRICATION, 18.0))
    assert load.coefficient == aileron_load.AILERON_MOMENT_COEFFICIENT


def test_the_epp_spar_torsion_carries_the_aileron() -> None:
    from src.tools.structures.spar_tube import WingSparInputs, _wing_torsion

    flight_q = dynamic_pressure_pa(18.0)
    wing = WingSparInputs(mtow_kg=2.3, semi_span_m=0.9, joint_y_m=0.05, root_chord_m=0.22, aspect_ratio=8.0,
                          v_cruise_ms=18.0, spar_thickness_ratio=0.1, flight_q_pa=flight_q, airfoil_name="sd7037",
                          cl_max=1.2)
    torque = _wing_torsion(wing, DEFAULT_FABRICATION).flight_torque_at(0.05)
    plain = aero_torque_nm(wing.mtow_kg, wing.semi_span_m, wing.chord_at, flight_q, 0.05, DEFAULT_FABRICATION)
    added = aileron_load.wing_aileron_load_from_q(wing.semi_span_m, flight_q, wing.v_cruise_ms)
    by_hand = sum(added.q_pa * wing.chord_at(s) ** 2 * added.coefficient * 1e-4
                  for s in (added.start_m + (i + 0.5) * 1e-4 for i in range(round((added.end_m - added.start_m) / 1e-4))))
    assert torque - plain == pytest.approx(by_hand, rel=5e-3)


def test_the_tail_moment_follows_the_governing_case() -> None:
    """When one third of the deflection at V_D governs the tail's manoeuvre load, its control moment is taken at q_D
    with one third of the throw; otherwise at the flight pressure with the full throw."""
    from src.tools.fabrication.foam_checks import tail_moment_case

    slow = SimpleNamespace(v_stall_ms=6.0, v_loiter_ms=10.0, v_cruise_ms=18.0)
    q, fraction = tail_moment_case(slow, DEFAULT_FABRICATION)  # type: ignore[arg-type]
    assert q == pytest.approx(dynamic_pressure_pa(25.2)) and fraction == pytest.approx(1.0 / 3.0)
    g1_like = SimpleNamespace(v_stall_ms=13.0, v_loiter_ms=15.0, v_cruise_ms=18.0)
    q, fraction = tail_moment_case(g1_like, DEFAULT_FABRICATION)  # type: ignore[arg-type]
    assert q == pytest.approx(dynamic_pressure_pa(18.0)) and fraction == 1.0
    assert math.isclose(dynamic_pressure_pa(25.2) / 3.0 / dynamic_pressure_pa(12.0), 1.47, rel_tol=0.01)


def test_the_built_up_spar_torsion_carries_the_aileron_on_g1() -> None:
    from src.tools.aero_cad.layout import layout_from_sizing
    from src.tools.fabrication.spar_choice import kit_spar_torsion
    from src.tools.fabrication.tubes import flight_dynamic_pressure_pa
    from src.tools.sizing.mission_solver import size_aircraft
    from tests.reference_designs import CASES

    sizing = size_aircraft(CASES["g1"], {})
    wing = layout_from_sizing(sizing).wing
    torsion = kit_spar_torsion(sizing, layout_from_sizing(sizing), DEFAULT_FABRICATION)
    q = flight_dynamic_pressure_pa(sizing, DEFAULT_FABRICATION)
    plain = aero_torque_nm(sizing.mtow_kg, wing.semi_span_m, wing.chord_at, q, 0.0, DEFAULT_FABRICATION)
    added = aileron_load.wing_aileron_load(wing.semi_span_m, sizing.v_stall_ms, sizing.v_loiter_ms, DEFAULT_FABRICATION,
                                           sizing.v_cruise_ms)
    step = 1e-4
    n = round((added.end_m - added.start_m) / step)
    by_hand = sum(added.q_pa * wing.chord_at(added.start_m + (i + 0.5) * step) ** 2 * added.coefficient * step
                  for i in range(n))
    assert torsion.flight_torque_at(0.0) - plain == pytest.approx(by_hand, rel=5e-3)
    assert by_hand > 0.1 * plain  # g1's aileron moment is not negligible against Cm0 and the lift offset
