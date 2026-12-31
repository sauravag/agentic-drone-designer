"""Task 17d step 2: the nose wheel's steering servo stands behind the firewall beside the leg, its horn forward and
parallel to the leg's arm, the rod straight across between them; NV-1 is its tray, glued to the cheek, with a stop for
the rod's push; the shelf, its slots and the firewall's rod hole are gone; the leg's block lets the rod and the arm by."""

import math

import pytest

pytest.importorskip("build123d")

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.tools.aero_cad.servo_record import SG92R  # noqa: E402

G1_LEG_X_M: float = 0.099  # firewall's back face 69 mm, the spring's room 25 mm and 5 mm clear
TRAY_LABELS: tuple[str, ...] = ("NV-1", "NV-2a", "NV-2b", "NV-2c")


@pytest.fixture(scope="module")
def g1_nose():
    from src.tools.aero_cad import nose_gear  # noqa: PLC0415
    from tests.cad_helpers import _fitted_layout  # noqa: PLC0415
    from tests.pod_fixtures import closed_design  # noqa: PLC0415

    sizing, bom = closed_design("g1")
    layout = _fitted_layout(sizing, bom)
    servo = next(c for c in nose_gear.nose_fittings(bom, layout) if c.name == nose_gear.SERVO_NAME)
    return layout, servo, nose_gear.steering(layout.pod)


def test_the_servo_stands_behind_the_firewall_beside_the_leg(g1_nose):
    """Its long side along the pod, its shaft at the leg's own station (5.9 mm behind the body's front end), its inner
    side 1 mm off the spring's room (25 mm either side of the wire), hanging, its horn at the leg's arm's height."""
    _, servo, steer = g1_nose
    lo = [c - 0.5 * s for c, s in zip(servo.center_m, servo.size_m)]
    assert servo.size_m == pytest.approx((SG92R.long_m, SG92R.thick_m, SG92R.high_m))
    assert lo[0] == pytest.approx(G1_LEG_X_M - SG92R.shaft_from_end_m, abs=1e-9)
    assert lo[1] == pytest.approx(0.026, abs=1e-9)
    assert steer.shaft_m == pytest.approx((G1_LEG_X_M, 0.026 + 0.5 * SG92R.thick_m), abs=1e-9)
    assert steer.horn_z_m == pytest.approx(steer.arm_z_m, abs=1e-9)


def test_the_linkage_is_a_parallelogram_at_one_to_one(g1_nose):
    """Horn and arm both 12 mm and both pointing forward, the rod as long as the shaft is off the wire: the leg turns
    as the servo does over the whole +/-20 degrees."""
    _, _, steer = g1_nose
    shaft, wire = steer.shaft_m, (G1_LEG_X_M, 0.0)
    for deg in (-20.0, -10.0, 0.0, 10.0, 20.0):
        t = math.radians(deg)
        horn = (shaft[0] - steer.arm_m * math.cos(t), shaft[1] - steer.arm_m * math.sin(t))
        arm = (wire[0] - steer.arm_m * math.cos(t), wire[1] - steer.arm_m * math.sin(t))
        assert math.dist(horn, arm) == pytest.approx(steer.rod_m, abs=1e-12)
    assert steer.rod_m == pytest.approx(shaft[1], abs=1e-12)


def test_g1s_servo_its_horn_and_its_rod_clear_everything_over_their_travel(g1_kit):
    """`servo_room` on the kit as cut: the servo with its ears, its horn and the rod swept over +/-20 degrees, against
    every part round them, the leg's block, seats and rings, and the pod's skin; the sheet says it was checked."""
    assert not [f for f in g1_kit.nose.faults if "steering servo" in f or "rod" in f]
    note = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    assert "The steering servo with its ears, its horn and its rod over their whole travel stand clear" in note


def test_the_shelf_its_slots_and_the_firewalls_rod_hole_are_gone_and_the_tray_is_cut(g1_kit):
    parts = {p.label: p for p in g1_kit.parts}
    assert all(label in parts for label in TRAY_LABELS)
    from src.tools.fabrication.kit import part_solid  # noqa: PLC0415

    tray = part_solid(parts["NV-1"], S).bounding_box()
    assert tray.min.X == pytest.approx(0.069, abs=1e-9)  # on the firewall's back face, its forward arm glued there
    assert tray.max.Y == pytest.approx(0.0475, abs=1e-6)  # on the right cheek's inner face
    assert not any("4 mm hole through the firewall" in n for n in g1_kit.notes)


def test_the_arm_is_checked_against_its_own_block(monkeypatch):
    """The pre-existing foul: the arm turned 20 degrees reaches 9.1 mm aside, in the block's 5 mm notch. With the
    block's pocket for the arm and the rod it is clear; without it, `leg_faults` says so."""
    from src.tools.fabrication import nose_leg_parts as parts  # noqa: PLC0415
    from tests.test_nose_mount import _loads  # noqa: PLC0415

    loads = _loads("g1")
    leg, spring, wire_m = loads.leg, loads.spring, loads.wire.wire_m
    assert not [f for f in parts.leg_faults(leg, spring, wire_m, 0.5, ()) if "its block" in f]
    monkeypatch.setattr(parts, "POCKET_M", None)
    assert "the nose leg's arm touches its block" in parts.leg_faults(leg, spring, wire_m, 0.5, ())


def test_the_motor_keeps_its_place_now_the_box_sets_it(g1_nose):
    """With the shelf gone, what kept the motor's back 20.4 mm ahead of the firewall is its box (MB-F and the plate
    MP-C ahead of the box's sides, BOX_ROOM_M); the motor does not move in this change."""
    from src.tools.aero_cad.components import BOX_ROOM_BASIS, nose_motor_most_back_m  # noqa: PLC0415

    layout, _, _ = g1_nose
    assert nose_motor_most_back_m(layout.pod) == pytest.approx(0.0396, abs=1e-9)
    assert "the steering servo's shelf" in BOX_ROOM_BASIS and "slack" in BOX_ROOM_BASIS


def test_g1_is_ready_with_the_firewalls_webs_kept(g1_kit):
    assert g1_kit.side_plates is not None and g1_kit.side_plates.is_ready


def test_the_sheet_says_how_the_servo_goes_in_and_what_of_it_is_not_checked(g1_kit):
    """Task 17d step 6: fitted (and changed) through the belly's hatch; not checked: the servo's own arm and gears and
    the clevises, bought parts. The rod in compression is a row (`steering_rows`), not on the list."""
    note = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    assert "through the hatch in the belly under it" in note
    unchecked = note.split("Not checked:")[1]
    assert "the steering servo's own arm and gears and the rod's clevis, which are bought" in unchecked
    assert "the steering rod in compression" not in unchecked


def test_the_rod_is_z_bent_at_the_arm_and_its_clevis_at_the_horn_can_be_opened_from_the_hatch(g1_kit_inputs):
    """review-17d I1: a clevis at the leg's arm could be neither clipped on nor off where it sits. The rod's end is
    Z-bent through the arm's hole, hooked in before the wire goes up into the block, and never undone; the servo is
    changed by unclipping the clevis at the horn, whose fork opened and the pliers reaching it from the belly hatch
    are in the sweep."""
    from src.tools.fabrication.steering_room import OPEN_CLEVIS, PLIERS, steering_solids  # noqa: PLC0415

    layout = g1_kit_inputs[0]
    solids = steering_solids(layout)
    assert {"rod", OPEN_CLEVIS, PLIERS} <= set(solids)
    reach = solids[PLIERS].bounding_box()
    assert reach.min.Z <= -0.5 * layout.pod.height_m + 0.0025  # down to the cover's inner face, in the hatch
    assert 0.079 <= reach.min.X and reach.max.X <= 0.1155 and 0.0238 <= reach.min.Y and reach.max.Y <= 0.0404


def test_the_sweeps_fire(g1_kit_inputs, monkeypatch):
    """review-17d M5: each sweep is proven by a case that makes it fire. A block in the pliers' way is named; the leg's
    block without its pocket stops the rod; the steering pin is among what the rod is held against (M4)."""
    import build123d as bd  # noqa: PLC0415

    from src.tools.fabrication import nose_leg_parts, steering_room  # noqa: PLC0415
    from src.tools.fabrication.servo_room import faults  # noqa: PLC0415

    layout = g1_kit_inputs[0]
    moving = steering_room.steering_solids(layout)
    reach = moving[steering_room.PLIERS].bounding_box()
    block = bd.Location(tuple(reach.center())) * bd.Box(0.004, 0.004, 0.004)
    said = faults({steering_room.PLIERS: moving[steering_room.PLIERS]}, [("a test block", block)], layout, S)
    assert said and "a test block" in said[0]
    assert "pin" in steering_room.LEG_PARTS
    from tests.test_nose_mount import _loads  # noqa: PLC0415

    loads = _loads("g1")
    monkeypatch.setattr(nose_leg_parts, "POCKET_M", ((-0.0001, 0.0), (-0.0001, 0.0), (0.0, 0.0001)))
    own = nose_leg_parts.leg_solids(loads.leg, loads.spring, loads.wire.wire_m)
    hit = faults({"rod": moving["rod"]}, [("the nose leg's block", own["block"])], layout, S)
    assert hit and "the nose leg's block" in hit[0]


def test_the_list_and_the_sheet_say_how_the_rod_is_joined(g1_kit):
    steering = next(b for b in g1_kit.extras if b.label == "nose steering")
    assert "Z-bent at one end for the leg's arm, a clevis at the other for the servo's horn" in steering.words
    sheet = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    assert "hook the rod's Z-bend into the arm's outer hole before the wire goes up into the block" in sheet
    assert "to change the servo, unclip the rod's clevis from its horn through the hatch" in sheet
