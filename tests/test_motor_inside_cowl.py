"""A motor in a blunt nose and its cowl (fault (k) of Task 17b, its review I1 / M3 / M9, and the controller's rulings of
2026-12-29). Refused: behind the cowl's opening the motor with its air and foam lip outside the cowl's section in any
direction; the motor running into its plate, box, shelf or the firewall; the spinner's back behind the cowl's front;
the motor ahead of the pod's front. Said with its figure, not refused: the motor's front further ahead of the opening
than the 5 mm the spinner is drawn for. The checks are reached through the module by name, so that on code without
them a test fails on an assertion, not at import."""

import dataclasses
import importlib
from typing import Any, Callable, Sequence

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.tools.aero_cad import components
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication.kit import Kit, KitPart, part_solid
from tests.cad_helpers import _placed

BOX_FRONT: tuple[str, ...] = ("MP-C", "MB-F")
BESIDE: tuple[str, ...] = ("cruise_esc", "nose_servo")
MOTOR: str = "cruise_motor"


def _check(name: str) -> Callable[..., Any]:
    module = importlib.import_module("src.tools.fabrication.cowl_fit")
    assert hasattr(module, name), f"the cowl check has no {name}"
    return getattr(module, name)


def _part(placed: Sequence[PlacedComponent], name: str) -> PlacedComponent:
    return next(c for c in placed if c.name == name)


def _with_motor(placed: Sequence[PlacedComponent], **change: Any) -> list[PlacedComponent]:
    return [dataclasses.replace(c, **change) if c.name == MOTOR else c for c in placed]


def _moved(placed: Sequence[PlacedComponent], dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> list[PlacedComponent]:
    x, y, z = _part(placed, MOTOR).center_m
    return _with_motor(placed, center_m=(x + dx, y + dy, z + dz))


def _fit(layout: AircraftLayout, placed: Sequence[PlacedComponent], parts: Sequence[KitPart] = ()) -> Any:
    return _check("cowl_fit")(layout, placed, parts, S)


@pytest.fixture(scope="module")
def g1_placed(kit_designs: dict, g1_kit_inputs: tuple) -> list[PlacedComponent]:
    return list(_placed(kit_designs, "g1", g1_kit_inputs[0]))


def test_g1s_cowl_opens_where_its_smaller_side_is_28_mm_from_the_axis(g1_kit_inputs: tuple) -> None:
    pod = g1_kit_inputs[0].pod
    section = pod.section_at(components.cowl_opening_m(pod))
    assert min(section.half_width_m, section.half_height_m) == pytest.approx(0.028, abs=1e-6)
    assert section.half_width_m < section.half_height_m  # g1: 110 mm wide, 112 high: the width sets it (8.81 mm)


def test_g1s_motor_stands_at_its_cap_and_its_excess_is_said_not_refused(g1_placed: list, g1_kit_inputs: tuple,
                                                                        g1_kit: Kit) -> None:
    layout, motor = g1_kit_inputs[0], _part(g1_placed, MOTOR)
    assert motor.x_max == pytest.approx(components.nose_motor_most_back_m(layout.pod), abs=1e-9)  # 39.60 mm
    assert layout.propeller.x_m == pytest.approx(motor.x_min - components.PROPELLER_HUB_M, abs=1e-9)
    fit = _fit(layout, g1_placed, g1_kit.parts)
    assert fit.faults == ()
    assert fit.note is not None and fit.note.startswith("The motor's front stands 0.21 mm further ahead")
    assert fit.note in g1_kit.notes
    assert g1_kit.side_plates is not None and g1_kit.side_plates.is_ready, g1_kit.side_plates.fault


def test_the_original_placement_ahead_of_the_pods_front_is_refused(g1_placed: list, g1_kit_inputs: tuple) -> None:
    """The fault as found: the motor at -2 to 34 mm, 2 mm ahead of the pod's front."""
    back = 0.034
    motor = _part(g1_placed, MOTOR)
    placed = _moved(g1_placed, dx=back - motor.x_max)
    fit = _fit(g1_kit_inputs[0], placed)
    assert fit.faults == ("the motor stands 2.0 mm ahead of the pod's front, outside the nose altogether",)


def test_a_motor_a_millimetre_behind_the_pods_front_gets_only_the_note(g1_placed: list, g1_kit_inputs: tuple) -> None:
    layout, motor = g1_kit_inputs[0], _part(g1_placed, MOTOR)
    fit = _fit(layout, _moved(g1_placed, dx=0.001 - motor.x_min))
    excess = components.cowl_opening_m(layout.pod) - components.MOTOR_AHEAD_M - 0.001
    assert fit.faults == () and f"stands {excess * 1e3:.2f} mm further ahead" in fit.note


@pytest.mark.parametrize("where, move", [("above", (0.0, 0.0, 0.020)), ("below", (0.0, 0.0, -0.020)),
                                         ("beside", (0.0, 0.030, 0.0))])
def test_a_motor_off_the_axis_out_of_its_cowl_is_refused_by_name(g1_placed: list, g1_kit_inputs: tuple, where: str,
                                                                  move: tuple[float, float, float]) -> None:
    fit = _fit(g1_kit_inputs[0], _moved(g1_placed, *move))
    assert len(fit.faults) == 1 and fit.faults[0].startswith("the motor, 35 x 35 mm across")
    assert "stands outside the cowl's outline by" in fit.faults[0]


def test_a_motor_too_tall_for_its_cowl_is_refused_by_name(g1_placed: list, g1_kit_inputs: tuple) -> None:
    motor = _part(g1_placed, MOTOR)
    fit = _fit(g1_kit_inputs[0], _with_motor(g1_placed, size_m=(motor.size_m[0], motor.size_m[1], 0.090)))
    assert len(fit.faults) == 1 and fit.faults[0].startswith("the motor, 35 x 90 mm across")


def test_a_motor_too_long_runs_into_its_plate_and_box_by_name(g1_placed: list, g1_kit_inputs: tuple,
                                                              g1_kit: Kit) -> None:
    motor = _part(g1_placed, MOTOR)
    x, y, z = motor.center_m
    longer = _with_motor(g1_placed, size_m=(motor.size_m[0] + 0.040, *motor.size_m[1:]), center_m=(x + 0.020, y, z))
    said = " ".join(_fit(g1_kit_inputs[0], longer, g1_kit.parts).faults)
    for label in ("MP-C", "MB-F", "FW-1a"):
        assert f"the motor runs" in said and f"into {label}" in said


def test_a_motor_whose_spinner_would_turn_in_the_foam_is_refused(g1_placed: list, g1_kit_inputs: tuple) -> None:
    layout, motor = g1_kit_inputs[0], _part(g1_placed, MOTOR)
    behind = components.cowl_opening_m(layout.pod) + 0.002 - motor.x_min
    fit = _fit(layout, _moved(g1_placed, dx=behind))
    assert any(f.startswith("the motor's front, where the spinner's back face stands, is 2.0 mm behind the cowl's front")
               for f in fit.faults)


def test_g1s_motor_box_front_stays_clear_of_what_stands_beside_it(g1_kit: Kit, g1_placed: list) -> None:
    """A guard: it passed before this round too."""
    fronts = [part_solid(p, S) for p in g1_kit.parts if p.label in BOX_FRONT]
    shelf = [part_solid(p, S) for p in g1_kit.parts if p.label == "NV-1"]
    beside = [c.solid() for c in g1_placed if c.name in BESIDE]
    assert len(fronts) == 2 and len(shelf) == 1 and len(beside) == 2
    for front in fronts:
        for other in (*shelf, *beside):
            assert (front & other).volume < 1e-12


def test_g1s_sheet_says_how_the_motor_is_reached_now_the_leg_is_behind_the_firewall(g1_kit: Kit) -> None:
    """Since ccec07b3 the leg stands behind the firewall: the motor's screws are reached in its open box, the leg stays
    (the words themselves: `test_motor_screws`)."""
    note = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    assert "upper block" not in note and "take the leg out" not in note
    assert "the nose wheel and its leg stand behind the firewall, out of its way" in note


@pytest.mark.parametrize("across_mm, out_mm", [(38.0, None), (42.0, 1.0)])
def test_the_foam_lip_round_the_bore_counts(g1_placed: list, g1_kit_inputs: tuple, across_mm: float,
                                            out_mm: Any) -> None:
    """At the opening g1's half-width is 28 mm: a 42 mm motor has its 5 mm of air (26) but not the 3 mm lip (29);
    a 38 mm one has both (27)."""
    motor = _part(g1_placed, MOTOR)
    fat = _with_motor(g1_placed, size_m=(motor.size_m[0], across_mm / 1e3, across_mm / 1e3))
    fit = _fit(g1_kit_inputs[0], fat)
    if out_mm is None:
        assert fit.faults == ()
    else:
        assert len(fit.faults) == 1 and f"stands outside the cowl's outline by {out_mm:.1f} mm" in fit.faults[0]


def test_a_motor_caught_only_by_the_cowls_rounded_corner_says_so(g1_placed: list, g1_kit_inputs: tuple) -> None:
    """10 x 12 mm, 14 mm out on both axes: inside the opening's straight sides (27 of 28, 28 of 28.5), not its corner
    (7 mm there). A round motor is taken as round; this one is not."""
    small = _with_motor(g1_placed, size_m=(_part(g1_placed, MOTOR).size_m[0], 0.010, 0.012))
    fit = _fit(g1_kit_inputs[0], _moved(small, dy=0.014, dz=0.014))
    assert len(fit.faults) == 1 and "stands outside the cowl's outline in its rounded corner" in fit.faults[0]


def test_a_motor_wholly_ahead_of_the_opening_is_refused(g1_placed: list, g1_kit_inputs: tuple) -> None:
    """A 4 mm motor at 2..6 mm: its back, where MP-C stands, is ahead of the cowl's opening (8.81 mm)."""
    motor = _part(g1_placed, MOTOR)
    short = _with_motor(g1_placed, size_m=(0.004, *motor.size_m[1:]), center_m=(0.004, 0.0, 0.0))
    fit = _fit(g1_kit_inputs[0], short)
    assert any(f.startswith("the motor's back, where its plate MP-C stands, is 2.8 mm ahead of the cowl's opening")
               for f in fit.faults), fit.faults


# ---------------------------------------------------------------- task 17d step 5: everything in the cowl ---
@pytest.fixture(scope="module")
def g1_cowl():
    from src.tools.aero_cad import nose_gear  # noqa: PLC0415
    from tests.cad_helpers import _fitted_layout  # noqa: PLC0415
    from tests.pod_fixtures import closed_design  # noqa: PLC0415

    sizing, bom = closed_design("g1")
    layout = _fitted_layout(sizing, bom)
    esc = next(c for c in nose_gear.nose_fittings(bom, layout) if c.name == nose_gear.CRUISE_ESC_NAME)
    return layout, bom, esc


def test_the_cowl_check_sees_a_speed_controller_standing_out_of_it(g1_cowl):
    """Not the motor alone: everything placed in the cowl. g1's speed controller as it was placed, 15.9 mm along the
    pod, 31.8 across from 25 mm left of the middle, 47.7 high, stood out of the outline (some 55 mm from the middle
    there, less the 3 mm of foam's lip)."""
    from src.tools.aero_cad.placed import PlacedComponent  # noqa: PLC0415
    from src.tools.fabrication.cowl_fit import cowl_fit  # noqa: PLC0415

    layout, _, _ = g1_cowl
    old = PlacedComponent("cruise_esc", "box", 0.029, (0.0159, 0.0318, 0.0477), (0.05205, -0.0409, -0.008), False)
    said = cowl_fit(layout, (old,)).faults
    assert any(f.startswith("the speed controller") and "outside the cowl's outline" in f for f in said), said


def test_g1s_speed_controller_now_fits_its_cowl(g1_cowl, g1_kit):
    """Turned, its 31.8 mm side along the pod ahead of the firewall, 15.9 across from 25 mm off the middle, 47.7 high:
    inside the cowl with the foam's lip round it, clear of the motor's box."""
    from src.tools.fabrication.cowl_fit import cowl_fit  # noqa: PLC0415

    layout, bom, esc = g1_cowl
    assert esc.size_m == pytest.approx((bom.cruise_esc.width_m, bom.cruise_esc.height_m, bom.cruise_esc.length_m))
    assert esc.x_max == pytest.approx(layout.pod.nose_length_m)
    assert esc.center_m[1] + 0.5 * esc.size_m[1] == pytest.approx(-0.025)
    assert not [f for f in cowl_fit(layout, (esc,), g1_kit.parts, S).faults if "speed controller" in f]
    assert not [f for f in g1_kit.nose.faults if "speed controller" in f or "cowl" in f]
    assert g1_kit.side_plates is not None and g1_kit.side_plates.is_ready
