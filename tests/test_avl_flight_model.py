"""Task 13m: the flight model takes its rate and cross derivatives from the AVL record, records each derivative's
source, never mixes the AVL and formula sets, and the ArduPilot gains, the JSBSim plant, the stability notes, the kit's
readiness and the roll gain sensitivity follow (stored AVL output, tests/avl_fixtures.py)."""

import math
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from src.schemas.kit_readiness import kit_fault, trim_fault
from src.tools.avl.modes import Mode
from src.tools.flight_control import param_generator as pg
from src.tools.flight_control.aero_coefficients import AVL, AVL_TERMS, FORMULA_SOURCES, VSPAERO, body_adverse_yaw
from src.tools.flight_control.flight_model import build_flight_model
from src.tools.flight_control.jsbsim_exporter import export_jsbsim
from src.tools.flight_control.roll_sensitivity import roll_gain_sensitivity
from src.tools.flight_control.stability_notes import (FAST_SPIRAL_S, dutch_roll_level, natural_motions_note,
                                                      phugoid_level, point_motions, spiral_level, trim_travel_note)
from tests.avl_fixtures import load_design, with_avl


def test_with_avl_the_model_takes_every_rate_and_cross_term_from_avl_at_cruise() -> None:
    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1")
    cruise = cad.avl.point("cruise")
    # Act
    a = build_flight_model(req, sizing, bom, aero, cad).aero
    # Assert
    assert (a.cl_p, a.cl_r, a.cn_p, a.cn_r, a.cy_beta, a.cy_p, a.cy_r, a.cl_q, a.cm_q) == (
        cruise.cl_p, cruise.cl_r, cruise.cn_p, cruise.cn_r, cruise.cy_beta, cruise.cy_p, cruise.cy_r, cruise.cl_q,
        cruise.cm_q)
    assert a.cn_delta_a == body_adverse_yaw(cruise, aero.cl_delta_a_per_rad)  # with the model's Cl_da (fix round 1)
    assert (a.cy_delta_r, a.cl_delta_r) == (cruise.control("rudder").cy, cruise.control("rudder").cl_roll)
    assert all(a.source_of(name) == AVL for name in AVL_TERMS)
    assert a.source_of("cl_delta_a") == VSPAERO and a.cl_delta_a == aero.cl_delta_a_per_rad  # control power kept


def _without_avl(case: str) -> tuple:
    """The saved design with its CAD record's AVL result taken off: the regenerated fixtures carry one (Task 17a), and
    these tests are about a design without it."""
    req, sizing, bom, aero, cad = load_design(case)
    return req, sizing, bom, aero, cad.model_copy(update={"avl": None})


def test_without_avl_every_affected_term_is_marked_formula_assumed_or_absent() -> None:
    # Arrange
    req, sizing, bom, aero, cad = _without_avl("g1")
    # Act
    a = build_flight_model(req, sizing, bom, aero, cad).aero
    # Assert
    assert not a.from_avl
    assert {name: a.source_of(name) for name in AVL_TERMS} == FORMULA_SOURCES
    assert (a.cy_p, a.cy_r, a.cy_delta_r, a.cl_delta_r) == (0.0, 0.0, 0.0, 0.0)


def test_a_v_tail_takes_each_panels_roll_and_side_force_from_avl_and_its_powers_from_vspaero() -> None:
    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1_epp_hand")
    cruise = cad.avl.point("cruise")
    pitch, yaw = cruise.control("rv_pitch"), cruise.control("rv_yaw")
    # Act
    panels = {s.name: s for s in build_flight_model(req, sizing, bom, aero, cad).surfaces}
    # Assert
    right, left = panels["ruddervator_right"], panels["ruddervator_left"]
    assert right.cl_roll_per_rad == pytest.approx(0.5 * (pitch.cl_roll + yaw.cl_roll))
    assert left.cy_per_rad == pytest.approx(0.5 * (pitch.cy - yaw.cy))
    vsp = {s.name: s for s in aero.control_surfaces}
    assert right.cm_per_rad == vsp["ruddervator_right"].cm_per_rad
    assert left.cn_per_rad == vsp["ruddervator_left"].cn_per_rad


def test_the_roll_gains_fall_with_avls_roll_damping() -> None:
    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1")
    old = build_flight_model(req, sizing, bom, aero, _without_avl("g1")[4])
    # Act
    new = build_flight_model(req, sizing, bom, aero, cad)
    # Assert: FF = -L_p / L_da, so it moves with Cl_p alone (Cl_da is VSPAERO's in both)
    # (before the cut for the weak-damping end, Task 13p: `roll_step.ff_factor`)
    ratio = pg.fixed_wing_gains(new, roll_ff=1.0)["RLL_RATE_FF"] / pg.fixed_wing_gains(old, roll_ff=1.0)["RLL_RATE_FF"]
    assert ratio == pytest.approx(new.aero.cl_p / old.aero.cl_p, rel=1e-9)
    assert ratio < 0.8  # strip theory's roll damping was about 30 % too strong (the AVL study)


def test_the_jsbsim_plant_carries_the_side_force_terms_only_avl_gives(tmp_path: Path) -> None:
    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1")
    # Act
    with_terms = export_jsbsim(build_flight_model(req, sizing, bom, aero, cad), tmp_path / "a")
    without = export_jsbsim(build_flight_model(req, sizing, bom, aero, _without_avl("g1")[4]), tmp_path / "b")
    # Assert
    names = {f.get("name") for f in ET.parse(with_terms.xml_path).iter("function")}
    assert {"aero/coefficient/CYp", "aero/coefficient/CYr", "aero/coefficient/CYdr",
            "aero/coefficient/Cldr"} <= names
    assert "aero/coefficient/CYp" not in {f.get("name") for f in ET.parse(without.xml_path).iter("function")}


def test_the_trim_note_gives_degrees_and_shares_of_the_travel_through_the_v_tail_mixer() -> None:
    # Arrange
    avl = with_avl("g1_epp_hand")[4].avl
    # Act
    note = trim_travel_note(avl)
    # Assert
    near = avl.point("near_stall")
    assert avl.pitch_travel_deg == pytest.approx(10.0)  # 0.5 mixer x 20 deg panel throw
    assert f"{near.pitch_trim_with_pod_deg:+.1f} deg ({abs(near.pitch_trim_with_pod_deg) / 10:.0%})" in note
    assert "through ArduPilot's V-tail mixer" in note and "not a gate" in note and "fails" not in note


def test_a_trim_beyond_the_travel_is_a_fault_that_refuses_the_kit() -> None:
    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1")
    stall = cad.avl.point("stall").model_copy(update={"pitch_trim_with_pod_deg": -21.0})
    avl = cad.avl.model_copy(update={"points": (*cad.avl.points[:2], stall)})
    kit = cad.model_copy(update={"avl": avl, "kit_dir": "kit", "side_plates_checked": True})
    trimmable = cad.model_copy(update={"kit_dir": "kit", "side_plates_checked": True})
    # Act
    fault = kit_fault(kit)
    # Assert
    assert fault is not None and "cannot be trimmed in pitch" in fault and "-21.0 deg" in fault
    assert trim_fault(kit) is not None and kit_fault(trimmable) is None
    assert "This aircraft fails here" in trim_travel_note(avl)


def test_the_natural_motions_are_the_five_classic_ones_at_cruise_and_near_stall() -> None:
    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1_epp_hand")
    # Act
    motions = point_motions(sizing, aero, cad, bom)
    note = natural_motions_note(sizing, aero, cad, bom)
    # Assert
    assert [m.point.name for m in motions] == ["cruise", "near_stall"]
    cruise = motions[0].motions
    assert cruise.short_period.wn > cruise.phugoid.wn and cruise.roll.re < cruise.spiral.re
    assert "written for piloted aircraft" in note and "ArduPilot holds the wings level" in note
    near_spiral = motions[1].motions.spiral
    assert (near_spiral.time_to_double_or_halve_s < FAST_SPIRAL_S) == ("MANUAL" in note)


def test_the_levels_follow_mil_f_8785c_class_i() -> None:
    # Arrange: a spiral doubling in 3 s, a Dutch roll at 6 rad/s and damping 0.16, a phugoid at damping 0.02
    spiral, dutch, phugoid = Mode(math.log(2) / 3.0, 0.0), Mode(-0.96, 5.92), Mode(-0.0133, 0.666)
    # Act / Assert
    assert spiral_level(spiral, "B") == "worse than Level 3"
    assert spiral_level(Mode(math.log(2) / 10.0, 0.0), "B") == "Level 2"
    assert dutch_roll_level(dutch, "B") == "Level 1" and dutch_roll_level(dutch, "A") == "Level 2"
    assert phugoid_level(phugoid) == "Level 2"


def test_the_roll_gain_sensitivity_flies_the_written_gains_on_avls_aileron_power_and_a_cl_p_band() -> None:
    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1")
    model = build_flight_model(req, sizing, bom, aero, cad)
    avl_cl_da = cad.avl.point("cruise").control("aileron").cl_roll
    # Act
    check = roll_gain_sensitivity(model, avl_cl_da, 1.0)
    # Assert
    own, avl_aileron, weak, strong = check.plants
    assert avl_aileron.counted and weak.counted and strong.counted and not own.counted
    assert avl_aileron.cl_delta_a == avl_cl_da and avl_aileron.overshoot > own.overshoot  # more power, more overshoot
    assert strong.rise_s > own.rise_s  # stronger damping slows the response
    assert check.passed == all((avl_aileron.passed, weak.passed, strong.passed))


def test_the_roll_gain_sensitivity_needs_avl() -> None:
    # Arrange
    req, sizing, bom, aero, cad = _without_avl("g1")
    # Act / Assert
    assert roll_gain_sensitivity(build_flight_model(req, sizing, bom, aero, cad), 0.3, 1.0) is None
