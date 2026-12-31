"""On a blunt nose the crutch starts behind the nose leg's room and the steering servo, as it does behind a chin camera
(task 17d, the controller's ruling of 2026-12-30): drawn from the firewall, it ran through the leg's spring, a clash no
check saw, and it met the steering servo's top. The leg's and the servo's checks now hold the crutch too."""

import dataclasses

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.tools.aero_cad.components import COMPONENT_GAP_M  # noqa: E402
from src.tools.aero_cad.nose_gear import SEAT_M  # noqa: E402
from src.tools.aero_cad.placed import PlacedComponent  # noqa: E402
from src.tools.fabrication import nose_checks  # noqa: E402
from src.tools.fabrication.kit import KitPart  # noqa: E402
from src.tools.fabrication.rib_outline import rect_face  # noqa: E402
from tests.pod_fixtures import S  # noqa: E402

G1_LEG_X_M: float = 0.099
FIREWALL_BACK_M: float = 0.069


def _crutch_from_the_firewall() -> KitPart:
    """C-1 drawn from the firewall's back face to the first former, through the leg's room: 3 mm, on z = 0."""
    return KitPart("C-1", "crutch", rect_face(FIREWALL_BACK_M, -0.05, 0.26, 0.05), bd.Location((0.0, 0.0, -0.0015)))


def test_the_crutch_starts_behind_the_legs_room_without_a_chin_camera(g1_kit_inputs):
    """Half a gap behind the spring's room (25 mm behind the wire), as behind a chin camera; a chin camera further
    back still sets it."""
    from src.tools.fabrication.formers import nose_crutch_start_m  # noqa: PLC0415

    pod = g1_kit_inputs[0].pod
    assert nose_crutch_start_m(pod, (), FIREWALL_BACK_M) == pytest.approx(
        G1_LEG_X_M + 0.5 * SEAT_M + 0.5 * COMPONENT_GAP_M, abs=1e-9)
    camera = PlacedComponent("payload", "box", 0.64, (0.085, 0.085, 0.129), (0.1715, 0.0, -0.017), False)
    assert nose_crutch_start_m(pod, (camera,), FIREWALL_BACK_M) == pytest.approx(0.214 + 0.005, abs=1e-9)


def test_the_legs_checks_hold_the_crutch_and_name_it_when_it_runs_through_the_spring(g1_kit, g1_kit_inputs):
    from src.tools.fabrication.nose_leg_parts import leg_faults  # noqa: PLC0415
    from tests.test_nose_mount import _loads  # noqa: PLC0415

    layout = g1_kit_inputs[0]
    through = dataclasses.replace(g1_kit, parts=(*g1_kit.parts, _crutch_from_the_firewall()))
    around = nose_checks._around(through, layout, (), S)
    assert "C-1" in [name for name, _ in around]
    loads = _loads("g1")
    assert "the nose leg's spring touches C-1" in leg_faults(loads.leg, loads.spring, loads.wire.wire_m, 0.5, around)


def test_the_steering_servos_check_names_a_crutch_in_its_room(g1_kit, g1_kit_inputs):
    from src.tools.fabrication.steering_room import steering_faults  # noqa: PLC0415
    from tests.test_nose_mount import _loads  # noqa: PLC0415

    loads = _loads("g1")
    through = dataclasses.replace(g1_kit, parts=(_crutch_from_the_firewall(),))
    said = steering_faults(through, g1_kit_inputs[0], loads.leg, loads.spring, loads.wire.wire_m, S)
    assert any("into C-1" in s for s in said)


def test_the_cheeks_free_length_without_a_camera_is_said_beside_the_legs_room(g1_kit, g1_kit_inputs):
    """Ahead of the crutch the cheeks stand free again: their buckling row applies, named for what is beside them."""
    at = nose_checks.geometry_of(g1_kit.parts, g1_kit_inputs[0], S)
    bare = dataclasses.replace(at, parts={k: v for k, v in at.parts.items() if not k.startswith("CM-")})
    push = nose_checks._Push(nose_checks.RUN_IN, along_n=600.0)
    names = [name for name, *_ in nose_checks._cheek_rows(bare, push, S)]
    assert "the cheeks buckled beside the leg's room" in names and "the cheeks buckled beside the camera" not in names
    with_camera = [name for name, *_ in nose_checks._cheek_rows(at, push, S)]
    assert "the cheeks buckled beside the camera" in with_camera
