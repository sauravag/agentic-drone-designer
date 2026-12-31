"""Task 13m fix round 1: the reference chord, the thrust's slope with speed in the natural motions, the beta terms and
the adverse yaw in body axes, the roll gain sensitivity, and the smaller review items (stored AVL output,
tests/avl_fixtures.py)."""

import math
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from src.tools.avl.run import body_moment_pair
from src.tools.flight_control import param_generator as pg
from src.tools.flight_control.flight_model import build_flight_model
from src.tools.sizing.layouts import WING_TAPER_RATIO
from tests.avl_fixtures import load_design, with_avl

TAPER_HALF_MAC_OVER_MEAN: float = 4 * (1 + 0.5 + 0.25) / (3 * 1.5**2)  # 1.0370: MAC / (S / b) at taper 0.5, by hand


# ------------------------------------------------------------------ I2: one reference chord, the MAC


def test_the_model_references_its_pitch_terms_to_the_mean_aerodynamic_chord(tmp_path: Path) -> None:
    from src.tools.flight_control.aero_coefficients import REFERENCE_CHORD_BASIS
    from src.tools.flight_control.jsbsim_exporter import export_jsbsim

    # Arrange: g1's wing is a straight trapezoid at taper 0.5
    req, sizing, bom, aero, cad = with_avl("g1")
    assert WING_TAPER_RATIO == 0.5
    mac = sizing.mean_chord_m * TAPER_HALF_MAC_OVER_MEAN
    # Act
    model = build_flight_model(req, sizing, bom, aero, cad)
    xml = export_jsbsim(model, tmp_path / "j")
    # Assert
    assert TAPER_HALF_MAC_OVER_MEAN == pytest.approx(1.037, abs=5e-4)
    assert model.reference_chord_m == pytest.approx(mac, rel=1e-9)
    chord = next(ET.parse(xml.xml_path).iter("chord"))
    assert float(chord.text) == pytest.approx(mac, abs=5e-6)  # JSBSim's cbar (written to 5 decimals)
    assert model.aero.cl_delta_e == pytest.approx(-aero.cm_delta_e_per_rad * mac / sizing.tail_arm_m, rel=1e-12)
    assert "mean aerodynamic chord" in REFERENCE_CHORD_BASIS


def test_the_pitch_gains_use_the_mean_aerodynamic_chord() -> None:
    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1")
    model = build_flight_model(req, sizing, bom, aero, cad)
    a, v, c = model.aero, model.v_cruise_ms, sizing.mean_chord_m * TAPER_HALF_MAC_OVER_MEAN
    qs = model.dynamic_pressure(v) * model.wing_area_m2
    cm_pitch, max_defl = pg.pitch_effector(model)
    # Act
    gains = pg.fixed_wing_gains(model)
    # Assert: the pitch feed-forward by hand, with q c / 2V and the moment on the MAC
    alpha_per_q = model.mass_kg * v / (qs * a.cl_alpha)
    ff = abs((a.cm_alpha * alpha_per_q + a.cm_q * c / (2 * v)) / cm_pitch)
    lo, hi = pg.FF_BOUNDS
    assert gains["PTCH_RATE_FF"] == pytest.approx(min(max(pg._to_ap_units(ff, max_defl), lo), hi), rel=1e-12)


def test_the_natural_motions_use_the_mean_aerodynamic_chord() -> None:
    from src.tools.flight_control.stability_notes import point_airframes

    req, sizing, bom, aero, cad = with_avl("g1_epp_hand")
    airframes = point_airframes(sizing, aero, cad, bom)
    assert {round(a.c, 12) for a in airframes} == {round(sizing.mean_chord_m * TAPER_HALF_MAC_OVER_MEAN, 12)}


# ------------------------------------------------------------------ M1 / M2: body axes for the beta terms and Cn_da


def test_vspaeros_beta_terms_are_turned_to_body_axes_at_the_trim_alpha() -> None:
    from src.tools.flight_control.stability_notes import point_airframes

    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1_epp_hand")
    cruise = cad.avl.point("cruise")
    # Act
    model = build_flight_model(req, sizing, bom, aero, cad)
    airframes = point_airframes(sizing, aero, cad, bom)
    # Assert: at cruise in the model, and at each point in the natural motions
    assert (model.aero.cl_beta, model.aero.cn_beta) == pytest.approx(
        body_moment_pair(aero.cl_beta_per_rad, aero.cn_beta_per_rad, math.radians(cruise.alpha_deg)), rel=1e-12)
    for airframe, point in zip(airframes, (cruise, cad.avl.point("near_stall"))):
        assert (airframe.d["Clb"], airframe.d["Cnb"]) == pytest.approx(
            body_moment_pair(aero.cl_beta_per_rad, aero.cn_beta_per_rad, math.radians(point.alpha_deg)), rel=1e-12)
    # Without AVL there is no trim alpha of its own: VSPAERO's figures as they are
    no_avl = load_design("g1_epp_hand")[4].model_copy(update={"avl": None})  # the regenerated record carries one
    plain = build_flight_model(req, sizing, bom, aero, no_avl).aero
    assert (plain.cl_beta, plain.cn_beta) == (aero.cl_beta_per_rad, aero.cn_beta_per_rad)


def test_near_stall_the_spiral_doubles_later_with_the_beta_terms_in_body_axes() -> None:
    """The review: 2.45 s unrotated, 2.84 s rotated, on the Docker-run g1_epp_hand; the stored fixture's own design
    gave 2.55 s and 2.98 s; regenerated with the motor ratings (Task 17a) it gives 2.35 s and 2.72 s (ratio 1.16)."""
    from dataclasses import replace

    from src.tools.avl.modes import natural_motions
    from src.tools.flight_control.stability_notes import point_airframes, point_motions

    req, sizing, bom, aero, cad = with_avl("g1_epp_hand")
    near_airframe = point_airframes(sizing, aero, cad, bom)[1]
    unrotated = replace(near_airframe, d={**near_airframe.d, "Clb": aero.cl_beta_per_rad,
                                          "Cnb": aero.cn_beta_per_rad})
    near = point_motions(sizing, aero, cad, bom)[1].motions.spiral
    assert natural_motions(unrotated).spiral.time_to_double_or_halve_s == pytest.approx(2.345, abs=0.005)
    assert near.re > 0 and near.time_to_double_or_halve_s == pytest.approx(2.720, abs=0.005)


def test_the_adverse_yaw_is_formed_with_the_models_own_aileron_power() -> None:
    from src.tools.flight_control.aero_coefficients import CN_DELTA_A_BASIS

    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1")
    cruise = cad.avl.point("cruise")
    a = math.radians(cruise.alpha_deg)
    avl_aileron = cruise.control("aileron")
    n_stability = -math.sin(a) * avl_aileron.cl_roll + math.cos(a) * avl_aileron.cn  # AVL's own, back to stability
    # Act
    model = build_flight_model(req, sizing, bom, aero, cad)
    # Assert
    assert model.aero.cn_delta_a == pytest.approx(math.sin(a) * aero.cl_delta_a_per_rad + math.cos(a) * n_stability,
                                                  rel=1e-12)
    assert model.aero.cl_delta_a == aero.cl_delta_a_per_rad
    assert "inviscid" in CN_DELTA_A_BASIS and "more negative" in CN_DELTA_A_BASIS


def test_the_aileron_basis_says_what_is_known() -> None:
    from src.tools.flight_control.aero_coefficients import CL_DELTA_A_BASIS

    assert "nearer" not in CL_DELTA_A_BASIS
    assert "one source" in CL_DELTA_A_BASIS and "unexplained" in CL_DELTA_A_BASIS
    assert "sensitivity" in CL_DELTA_A_BASIS  # the roll gain sensitivity's band covers it


# ------------------------------------------------------------------ I3: the thrust's slope with speed


def test_the_phugoid_damps_more_when_the_thrust_falls_with_speed() -> None:
    from dataclasses import replace

    from src.tools.avl.modes import natural_motions
    from src.tools.flight_control.stability_notes import point_airframes

    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1_epp_hand")
    for airframe in point_airframes(sizing, aero, cad, bom):
        assert airframe.thrust_slope_n_per_ms < 0.0  # the propulsor's own, at the trim throttle
        # Act
        held = natural_motions(replace(airframe, thrust_slope_n_per_ms=0.0)).phugoid
        falling = natural_motions(airframe).phugoid
        # Assert
        assert falling.zeta > held.zeta


def test_g1_epp_hands_thrust_slopes_and_phugoid_damping() -> None:
    from dataclasses import replace

    from src.tools.avl.modes import natural_motions
    from src.tools.flight_control.stability_notes import point_airframes

    req, sizing, bom, aero, cad = with_avl("g1_epp_hand")
    cruise, near = point_airframes(sizing, aero, cad, bom)
    # The propeller tables are built by each environment's AeroSandbox: the development venv gives -0.3646 / -0.2405,
    # the image -0.3542 / -0.2458 N per m/s (2026-12-28), so the slope-dependent figures carry that spread.
    # Task 17a: the fixture regenerated on the regenerated motor ratings (2212-961KV) and the pinned tables
    assert (cruise.thrust_slope_n_per_ms, near.thrust_slope_n_per_ms) == pytest.approx((-0.2575, -0.1332), abs=0.011)
    # The review's figures, on the mean chord the model used before (I2): held 0.063 / -0.045, falling 0.181 / -0.003
    on_mean = [replace(a, c=sizing.mean_chord_m) for a in (cruise, near)]
    held = [natural_motions(replace(a, thrust_slope_n_per_ms=0.0)).phugoid.zeta for a in on_mean]
    falling = [natural_motions(a).phugoid.zeta for a in on_mean]
    assert held == pytest.approx([0.0761, -0.0344], abs=0.0005)  # Task 17a (was 0.063 / -0.045)
    assert falling == pytest.approx([0.178, -0.008], abs=0.004)  # Task 17a (was 0.181 / -0.003)
    # On the MAC (this round's model)
    assert [natural_motions(a).phugoid.zeta for a in (cruise, near)] == pytest.approx([0.182, -0.000], abs=0.004)


def test_the_natural_motions_note_says_the_thrust_falls_with_speed() -> None:
    from src.tools.flight_control.stability_notes import natural_motions_note

    req, sizing, bom, aero, cad = with_avl("g1_epp_hand")
    note = natural_motions_note(sizing, aero, cad, bom)
    assert "held constant" not in note and "thrust falls with speed" in note


# ------------------------------------------------------------------ I4: the roll gain sensitivity


def test_the_roll_gain_sensitivity_counts_a_20_percent_cl_p_band_and_avls_aileron_power() -> None:
    """Task 13p ruling: the band is +-20 %, a labelled stand-in (AVL is inviscid; the airfoil model's section lift slope
    for the SD7037 spans about 0.97 to 1.2 x 2 pi between Re 2.4e5 and 1.2e5; the wing's twist under load is not
    modelled; no source sizes them). The 30 % was the old strip-theory formula's error, which AVL replaced."""
    from src.tools.flight_control.roll_sensitivity import CL_P_BAND, CL_P_BAND_BASIS, roll_gain_sensitivity

    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1")
    model = build_flight_model(req, sizing, bom, aero, cad)
    avl_cl_da = cad.avl.point("cruise").control("aileron").cl_roll
    # Act
    check = roll_gain_sensitivity(model, avl_cl_da, 1.0)
    # Assert
    assert CL_P_BAND == 0.20 and "stand-in" in CL_P_BAND_BASIS and "SD7037" in CL_P_BAND_BASIS
    by_cl_p = {round(p.cl_p / model.aero.cl_p, 6): p for p in check.plants if p.counted}
    assert set(by_cl_p) == {1.0, 0.8, 1.2}
    assert by_cl_p[1.0].cl_delta_a == avl_cl_da
    assert by_cl_p[0.8].overshoot > by_cl_p[1.2].overshoot  # weaker damping, more overshoot
    assert check.passed == all(p.passed for p in check.plants if p.counted)


@pytest.mark.parametrize("case", ["g1", "g1_epp_hand"])
def test_the_roll_feed_forward_is_cut_by_the_least_step_that_holds_the_weak_damping_end(case: str) -> None:
    """Task 13p ruling: the gain scale moves P and I, never the feed-forward, and with less real roll damping the
    feed-forward (-L_p / L_da) over-drives the roll rate. So FF is the model's, cut by the smallest of the steps
    ROLL_FF_STEP down to ROLL_FF_FLOOR for which the Cl_p 20 % weaker plant overshoots at most MAX_OVERSHOOT; P and I
    stay as the formula and the scale give them."""
    from src.tools.flight_control import roll_step
    from src.tools.flight_control.runtime import MAX_OVERSHOOT

    req, sizing, bom, aero, cad = with_avl(case)
    model = build_flight_model(req, sizing, bom, aero, cad)
    factor = pg.roll_ff_factor(model, 1.0)
    full = pg.fixed_wing_gains(model, 1.0, roll_ff=1.0)
    written = pg.fixed_wing_gains(model, 1.0)
    assert written["RLL_RATE_FF"] == pytest.approx(factor * full["RLL_RATE_FF"], rel=1e-12)
    assert (written["RLL_RATE_P"], written["RLL_RATE_I"]) == (full["RLL_RATE_P"], full["RLL_RATE_I"])
    steps = roll_step.ff_factors()
    assert steps[0] == 1.0 and steps[-1] == pytest.approx(roll_step.ROLL_FF_FLOOR) and factor in steps

    def weak(f: float) -> float:
        gains = pg.fixed_wing_gains(model, 1.0, roll_ff=f)
        return roll_step.weak_damping_overshoot(model, roll_step.RollGains(
            gains["RLL_RATE_FF"], gains["RLL_RATE_P"], gains["RLL_RATE_I"]), pg.AP_FULL_SCALE_DEG)
    k = steps.index(factor)
    assert weak(factor) <= MAX_OVERSHOOT or factor == steps[-1]
    assert all(weak(f) > MAX_OVERSHOOT for f in steps[:k])


def test_the_roll_gain_sensitivity_says_what_it_cannot_catch() -> None:
    from src.tools.flight_control import roll_sensitivity

    doc = roll_sensitivity.__doc__ or ""
    assert "sensitivity" in doc and "cannot catch a wrong Cl_p" in doc
    assert "RLL2SRV_TCONST" in doc and "stand-in" in doc and "doublet" in doc
    assert "independence" not in doc.lower()


# ------------------------------------------------------------------ M4 / M5


def test_inside_docker_a_missing_cruise_speed_is_an_avl_run_error(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from src.tools.avl import stage
    from src.tools.avl.session import AvlRunError

    req, sizing, bom, aero, cad = load_design("g1")
    monkeypatch.setattr(stage, "avl_available", lambda: True)
    with pytest.raises(AvlRunError, match="cruise speed"):
        stage.avl_after_cad(sizing.model_copy(update={"v_cruise_ms": None}), None, aero, None, tmp_path)  # type: ignore[arg-type]


def test_the_report_puts_the_cg_height_above_the_pod_axis() -> None:
    from src.agent.report_stability import stability_section

    req, sizing, bom, aero, cad = with_avl("g1")
    text = "".join(stability_section(sizing, aero, cad, None, req.cruise_speed_ms, bom))
    assert "mm above the pod axis" in text and "mm on the pod axis" not in text


# ------------------------------------------------------------------ Task 13p: the two minors of the round's review


def test_a_report_without_a_parts_list_says_why_it_has_no_natural_motions() -> None:
    from src.agent.report_stability import NO_MOTIONS_WITHOUT_BOM, stability_section

    req, sizing, bom, aero, cad = with_avl("g1_epp_hand")
    text = "".join(stability_section(sizing, aero, cad, None, req.cruise_speed_ms, None))
    assert f"### Natural motions\n{NO_MOTIONS_WITHOUT_BOM}" in text and "propeller" in NO_MOTIONS_WITHOUT_BOM


def test_the_natural_motions_take_the_run_s_pusher_installation_factor() -> None:
    from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
    from src.tools.flight_control.stability_notes import point_airframes

    req, sizing, bom, aero, cad = with_avl("g1_epp_hand")  # a pusher: the factor applies
    plain = point_airframes(sizing, aero, cad, bom, DEFAULT_ASSUMPTIONS)
    lower = DEFAULT_ASSUMPTIONS.model_copy(
        update={"pusher_efficiency_factor": 0.8 * DEFAULT_ASSUMPTIONS.pusher_efficiency_factor})
    changed = point_airframes(sizing, aero, cad, bom, lower)
    assert plain[0].thrust_slope_n_per_ms != changed[0].thrust_slope_n_per_ms


def test_the_parameter_file_and_the_report_say_what_feed_forward_cut_was_taken() -> None:
    from src.agent.report_stability import stability_section
    from src.schemas.state import FCSArtifacts
    from src.tools.flight_control.roll_step import ROLL_FF_BASIS
    from src.tools.flight_control.stability_notes import roll_ff_note

    note = roll_ff_note(0.95)
    assert "RLL_RATE_FF" in note and "0.95" in note and ROLL_FF_BASIS in note
    assert roll_ff_note(1.0) is None
    req, sizing, bom, aero, cad = with_avl("g1")
    fcs = FCSArtifacts(param_path="p", sitl_report_path="r", rc_loss_script_path="s", passed=True, roll_overshoot=0.1,
                       pitch_overshoot=0.1, roll_settling_s=1.0, pitch_settling_s=1.0, roll_steady_state_error=0.0,
                       pitch_steady_state_error=0.0, max_transition_altitude_loss_m=0.0, gain_scale=1.0, attempts=1,
                       roll_ff_factor=0.95)
    assert note in "".join(stability_section(sizing, aero, cad, fcs, req.cruise_speed_ms, bom))
