"""Task 13m: AVL's input writer, its keystroke session's checks and the parser of its output, on stored AVL output
(tests/avl_fixtures.py). No AVL binary is needed here; tests/test_avl_docker.py runs the real one."""

import dataclasses
import math
from pathlib import Path

import pytest

from src.tools.avl.model import AILERON_ETA, MESH_BASIS, avl_text, mass_text, write_model
from src.tools.avl.run import body_moment_pair, body_rate_block, point_record, trim_requests
from src.tools.avl.session import (AvlRunError, TrimRequest, check_stdout, check_trim, keystrokes, parse_apparent,
                                   parse_control_values, parse_pairs)
from tests.avl_fixtures import AVL_DATA, fixture_run_inputs, stored_result


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines()]


def test_the_writer_puts_the_wing_ailerons_on_the_apps_hinge_line_between_their_span_ends() -> None:
    # Arrange
    inputs = fixture_run_inputs("g1")
    wing = inputs.model.layout.wing
    # Act
    lines = _lines(avl_text(inputs.model))
    # Assert
    wing_block = lines[lines.index("Wing"):lines.index("Htail")]
    sections = [i for i, line in enumerate(wing_block) if line == "SECTION"]
    ys = [float(wing_block[i + 1].split()[1]) for i in sections]
    expected = [eta * wing.semi_span_m * math.cos(math.radians(wing.dihedral_deg))
                for eta in (0.0, AILERON_ETA[0], AILERON_ETA[1], 1.0)]
    assert ys == pytest.approx(expected, abs=1e-6)
    assert wing_block.count("aileron 1.0 0.7500 0. 0. 0. -1.0") == 2  # hinge 1 - 0.25 chord, antisymmetric
    assert "YDUPLICATE" in wing_block


def test_the_writer_turns_the_lifting_tail_nose_down_by_the_apps_trim_incidence() -> None:
    # Arrange
    tractor, v_tail = fixture_run_inputs("g1"), fixture_run_inputs("g1_epp_hand")
    # Act
    tractor_lines, v_lines = _lines(avl_text(tractor.model)), _lines(avl_text(v_tail.model))
    # Assert
    htail = tractor_lines[tractor_lines.index("Htail"):tractor_lines.index("Fin")]
    incidence = float(htail[htail.index("SECTION") + 1].split()[4])
    assert incidence == pytest.approx(-tractor.model.tail_nose_down_deg, abs=1e-4)
    assert "elevator 1.0 0.6500 0. 0. 0. 1.0" in htail
    vt = v_lines[v_lines.index("Vtail"):]
    plan = next(t.planform for t in v_tail.model.layout.tail_surfaces if t.planform.is_symmetric)
    panel = v_tail.model.tail_nose_down_deg * math.cos(math.radians(plan.dihedral_deg))
    assert float(vt[vt.index("SECTION") + 1].split()[4]) == pytest.approx(-panel, abs=1e-4)
    assert "rv_pitch 1.0 0.6500 0. 0. 0. 1.0" in vt and "rv_yaw 1.0 0.6500 0. 0. 0. -1.0" in vt


def test_the_writer_references_moments_and_mass_at_the_as_built_cg_with_its_height() -> None:
    # Arrange
    inputs = fixture_run_inputs("g1")
    model = dataclasses.replace(inputs.model, mass=dataclasses.replace(inputs.model.mass, z_cg_m=0.031))
    # Act
    lines, mass = _lines(avl_text(model)), _lines(mass_text(model))
    # Assert
    assert lines[lines.index("#Xref Yref Zref") + 1] == f"{model.mass.x_cg_m:.6f} 0.0 0.031000"
    assert mass[-1].split()[:4] == [f"{model.mass.mass_kg:.6f}", f"{model.mass.x_cg_m:.6f}", "0.0", "0.031000"]
    assert float(mass[-1].split()[8]) == pytest.approx(model.mass.ixz, abs=1e-6)


def test_write_model_writes_the_files_avl_reads(tmp_path: Path) -> None:
    # Arrange
    inputs = fixture_run_inputs("g1_epp_hand")
    # Act
    path = write_model(inputs.model, tmp_path)
    # Assert
    assert {p.name for p in tmp_path.iterdir()} >= {"design.avl", "design.mass", "sd7037.dat", "naca0010.dat"}
    assert path.read_text().count("AFILE") == 8 and "12 x 48" in MESH_BASIS


def test_the_keystrokes_set_every_option_the_run_depends_on() -> None:
    # Arrange
    requests = (TrimRequest("cruise", 18.0, 0.6),)
    # Act
    keys = keystrokes(requests, 1.225, 9.80665).splitlines()
    # Assert
    assert keys[:9] == ["plop", "g", "", "mset", "0", "oper", "o", "t", ""]  # graphics off, mass on, legs on
    assert keys[9:21] == ["m", "v 18.000000", "d 1.225000", "g 9.806650", "", "a c 0.600000", "d1 rm 0", "d2 pm 0",
                          "d3 ym 0", "x", "st", "st_cruise.txt"]
    assert keys[-1] == "quit"


def test_the_stored_output_passes_the_session_checks_and_a_changed_one_fails_loudly() -> None:
    # Arrange
    stdout = (AVL_DATA / "g1" / "avl_stdout_head.txt").read_text()
    # Act / Assert
    check_stdout(stdout)
    with pytest.raises(AvlRunError, match="3.52 is pinned"):
        check_stdout(stdout.replace("Version  3.52", "Version  3.51"))
    with pytest.raises(AvlRunError, match="trailing-leg forces are not on"):
        check_stdout(stdout.replace("T rail.leg forces :   T", "T rail.leg forces :   F"))
    with pytest.raises(AvlRunError, match="did not recognise"):
        check_stdout(stdout + "\n * Option not recognized\n")


def test_the_parser_reads_the_trim_and_the_derivatives_of_a_stored_st_file() -> None:
    # Arrange
    text = (AVL_DATA / "g1" / "st_cruise.txt").read_text()
    # Act
    st, controls = parse_pairs(text), parse_control_values(text)
    # Assert
    assert list(controls) == ["aileron", "elevator", "rudder"]
    # g1's regenerated st file (Task 17a; the AVL study's old g1: -1.59)
    assert controls["elevator"] == pytest.approx(0.0511, abs=0.01)
    # regenerated g1 (Task 17a): Cmq -13.83 (the study's old g1: -12.2)
    assert st["Clp"] == pytest.approx(-0.57, abs=0.01) and st["Cmq"] == pytest.approx(-13.83, abs=0.05)


def test_an_untrimmed_or_incomplete_st_file_is_refused() -> None:
    # Arrange
    text = (AVL_DATA / "g1" / "st_cruise.txt").read_text()
    st = parse_pairs(text)
    # Act / Assert
    with pytest.raises(AvlRunError, match="did not trim cruise: CL"):
        check_trim("cruise", st, st["CLtot"] + 0.01, ("aileron", "elevator", "rudder"), text)
    with pytest.raises(AvlRunError, match="does not list the controls"):
        check_trim("cruise", st, st["CLtot"], ("aileron", "rv_pitch", "rv_yaw"), text)
    with pytest.raises(AvlRunError, match="moments left"):
        check_trim("cruise", {**st, "Cmtot": 0.01}, st["CLtot"], ("aileron", "elevator", "rudder"), text)


def test_the_apparent_mass_is_read_with_the_products_sign() -> None:
    # Arrange / Act
    apparent = parse_apparent((AVL_DATA / "g1" / "avl_stdout_head.txt").read_text())
    # Assert: AVL lists -Ixz; the app keeps +sum m x z
    assert apparent["ixz"] > 0 and apparent["mzz"] > apparent["myy"] > 0


def test_at_zero_alpha_the_body_axes_are_the_stability_axes() -> None:
    # Arrange
    st = {"Clp": -0.5, "Clr": 0.15, "Cnp": -0.05, "Cnr": -0.06}
    # Act
    block = body_rate_block(st, 0.0)
    # Assert
    assert block == {"cl_p": -0.5, "cl_r": 0.15, "cn_p": -0.05, "cn_r": -0.06}
    assert body_moment_pair(0.3, -0.02, 0.0) == (0.3, -0.02)


def test_the_rate_block_rotates_as_r_transpose_d_r() -> None:
    # Arrange: a rotation keeps the block's trace and determinant
    st, alpha = {"Clp": -0.57, "Clr": 0.16, "Cnp": -0.055, "Cnr": -0.058}, math.radians(8.0)
    # Act
    b = body_rate_block(st, alpha)
    # Assert
    assert b["cl_p"] + b["cn_r"] == pytest.approx(st["Clp"] + st["Cnr"])
    assert b["cl_p"] * b["cn_r"] - b["cl_r"] * b["cn_p"] == pytest.approx(st["Clp"] * st["Cnr"] - st["Clr"] * st["Cnp"])
    assert b["cn_p"] == pytest.approx(st["Cnp"] + math.sin(alpha) * (st["Clp"] - st["Cnr"]), abs=0.005)


def test_control_derivatives_are_per_radian_in_the_apps_signs() -> None:
    # Arrange
    result = stored_result("g1")
    # Act
    cruise = result.point("cruise")
    aileron, elevator, rudder = (cruise.control(n) for n in ("aileron", "elevator", "rudder"))
    # Assert: aileron right roll positive, elevator trailing edge down nose down, rudder trailing edge left nose left
    assert aileron.cl_roll == pytest.approx(0.315, abs=0.005)  # the study's 0.3145 (VSPAERO 0.268)
    assert elevator.cm == pytest.approx(-1.164, abs=0.005)  # regenerated g1 (was -1.181)
    assert rudder.cn == pytest.approx(-0.0658, abs=0.001) and rudder.cy > 0  # regenerated g1 (was -0.0637)


def test_the_pod_moment_moves_the_trim_by_minus_cm_pod_alpha_over_cm_delta() -> None:
    # Arrange
    result = stored_result("g1")
    # Act
    near = result.point("near_stall")
    # Assert
    shift = -math.degrees(result.pod_cm_alpha_per_rad * math.radians(near.alpha_deg) / near.control("elevator").cm)
    assert near.pitch_trim_with_pod_deg - near.pitch_trim_deg == pytest.approx(shift)
    assert near.pitch_trim_deg == pytest.approx(-3.33, abs=0.05)  # regenerated g1's near-stall trim (the study's: -6.5)


def test_the_three_points_are_cruise_1_1_vs_and_cl_max() -> None:
    # Arrange
    inputs = fixture_run_inputs("g1")
    # Act
    cruise, near, stall = trim_requests(inputs)
    # Assert
    assert cruise.speed_ms == inputs.cruise_speed_ms
    assert near.speed_ms == pytest.approx(1.1 * stall.speed_ms) and stall.cl == inputs.cl_max


def test_a_session_with_its_controls_in_another_order_is_refused() -> None:
    # Arrange
    text = (AVL_DATA / "g1" / "st_cruise.txt").read_text()
    # Act / Assert
    with pytest.raises(AvlRunError, match="controls are"):
        point_record(TrimRequest("cruise", 18.0, 0.6), text, ("aileron", "rudder", "elevator"), 0.4)
