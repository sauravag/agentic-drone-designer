"""A motor in a blunt nose stands in its cowl (fault (k) of Task 17b): its front MOTOR_AHEAD_M ahead of where the cowl
opens (COWL_FRONT_M high), so that the spinner goes on with the cowl's outline as the build sheet says, and its body
behind that opening inside the cowl's outline with the build sheet's 5 mm of air round it. Its box's front plates
stay clear of what stands on the firewall's front beside them."""

import dataclasses

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.tools.aero_cad.components import COWL_FRONT_M, MOTOR_AHEAD_M, PROPELLER_HUB_M
from src.tools.fabrication.cowl_fit import cowl_faults
from src.tools.fabrication.kit import part_solid
from tests.cad_helpers import _placed

BOX_FRONT: tuple[str, ...] = ("MP-C", "MB-F")
BESIDE: tuple[str, ...] = ("cruise_esc", "nose_servo")


def _part(placed, name: str):
    return next(c for c in placed if c.name == name)


@pytest.fixture(scope="module")
def g1_placed(kit_designs, g1_kit_inputs):
    return _placed(kit_designs, "g1", g1_kit_inputs[0])


def test_g1s_motor_front_stands_where_its_spinner_goes_on_with_the_cowl(g1_placed, g1_kit_inputs) -> None:
    layout = g1_kit_inputs[0]
    motor = _part(g1_placed, "cruise_motor")
    opening = layout.pod.section_at(motor.x_min + MOTOR_AHEAD_M).half_height_m
    assert opening == pytest.approx(COWL_FRONT_M, abs=2e-4)  # was 16.1 mm: the motor 5.4 mm too far out
    assert layout.propeller.x_m == pytest.approx(motor.x_min - PROPELLER_HUB_M, abs=1e-9)


def test_g1s_kit_is_ready_with_its_motor_inside_its_cowl(g1_kit, g1_placed, g1_kit_inputs) -> None:
    pod, motor = g1_kit_inputs[0].pod, _part(g1_placed, "cruise_motor")
    assert pod.section_at(motor.x_min + MOTOR_AHEAD_M).half_height_m >= COWL_FRONT_M - 2e-4
    assert g1_kit.side_plates is not None and g1_kit.side_plates.is_ready, g1_kit.side_plates.fault


def test_g1s_motor_box_front_stays_clear_of_what_stands_beside_it(g1_kit, g1_placed) -> None:
    fronts = [part_solid(p, S) for p in g1_kit.parts if p.label in BOX_FRONT]
    shelf = [part_solid(p, S) for p in g1_kit.parts if p.label == "NV-1"]
    beside = [c.solid() for c in g1_placed if c.name in BESIDE]
    assert len(fronts) == 2 and len(shelf) == 1 and len(beside) == 2
    for front in fronts:
        for other in (*shelf, *beside):
            assert (front & other).volume < 1e-12


def _with_motor(placed, **change):
    return [dataclasses.replace(c, **change) if c.name == "cruise_motor" else c for c in placed]


def test_g1s_own_motor_stands_in_its_cowl(g1_placed, g1_kit_inputs) -> None:
    assert cowl_faults(g1_kit_inputs[0], g1_placed) == ()


def test_a_motor_further_out_than_its_spinner_lets_it_is_refused_by_name(g1_placed, g1_kit_inputs) -> None:
    motor = _part(g1_placed, "cruise_motor")
    x, y, z = motor.center_m
    said = cowl_faults(g1_kit_inputs[0], _with_motor(g1_placed, center_m=(x - 0.004, y, z)))
    assert len(said) == 1 and said[0].startswith("the motor stands 4.0 mm further out of the cowl")


def test_a_motor_too_fat_for_the_cowl_is_refused_with_its_overlap(g1_placed, g1_kit_inputs) -> None:
    motor = _part(g1_placed, "cruise_motor")
    long = motor.size_m[0]
    said = cowl_faults(g1_kit_inputs[0], _with_motor(g1_placed, size_m=(long, 0.060, 0.060)))
    assert len(said) == 1 and "the motor, 60 mm across with 5 mm of air round it, stands 7.5 mm outside" in said[0]  # 35 against 27.5 half-width


def test_g1s_sheet_says_how_the_motor_is_reached_now_the_leg_is_behind_the_firewall(g1_kit) -> None:
    """Since ccec07b3 the leg stands behind the firewall: the motor's screws are reached in its open box, the leg stays."""
    note = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    assert "upper block" not in note and "take the leg out" not in note
    assert ("their heads and washers sit behind MB-F inside the box, which is open above and below: to change the "
            "motor take the foam cowl off the firewall and reach them between the box's sides; the leg stays in") in note
