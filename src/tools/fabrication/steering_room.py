"""The nose wheel's steering servo, its horn and its rod over the leg's whole turn, against everything round them and the
pod's skin (SI, aircraft frame; task 17d), with `servo_room`.

The servo is built from its record with its ears (`servo_room.servo_solids`, hanging). Its horn, a bar from the shaft
to the rod's hole, and the hub that carries it, are swept over the turn; so is the rod, from the horn's hole to the
leg's arm's, with a clevis at each end (CLEVIS_BASIS). They are held against every cut part of the nose round them and
the leg's own parts (its block, bushings, seats, rings, spring, collar and wire, the leg out), and the pod's skin. The
leg's arm and pin are left out for the rod, whose clevis holds the arm."""

import math
from typing import TYPE_CHECKING, Final

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import HORN_UNDER_M, NoseLeg, steering, steering_servo
from src.tools.aero_cad.servo_record import SG92R
from src.tools.fabrication.kit import Kit, part_solid
from src.tools.fabrication.nose_leg_parts import CLEVIS_M, STEER_DEG, leg_solids
from src.tools.fabrication.nose_leg_strength import LegSpring
from src.tools.fabrication.servo_room import faults, servo_solids

if TYPE_CHECKING:
    from src.tools.fabrication.hatch import Hatch

TURNS_DEG: Final[tuple[float, ...]] = (-STEER_DEG, -0.5 * STEER_DEG, 0.0, 0.5 * STEER_DEG, STEER_DEG)
HORN_WIDE_M: Final[float] = 0.006  # stand-in: a 9 g servo's single arm
HORN_THICK_M: Final[float] = 0.002
HUB_M: Final[float] = 0.0035  # its hub's radius on the shaft
ROD_M: Final[float] = 0.0015  # the 1.5 mm steering rod (`nose_extras`)
CLEVIS_LONG_M: Final[float] = 0.010
CLEVIS_WIDE_M: Final[float] = 0.004
CLEVIS_BASIS: Final[str] = (
    "stand-in, 2026-12-30: a clevis for a 1.5 mm rod, 10 mm along it, 4 mm wide, reaching CLEVIS_M above and below the "
    "arm it holds; the horn a single arm 6 mm wide and 2 mm thick, its hub 7 mm across")
LEG_PARTS: Final[tuple[str, ...]] = ("block", "lower bushing", "upper bushing", "upper seat", "upper ring",
                                     "lower seat", "lower ring", "collar", "spring", "wire")


def _bar(start: tuple[float, float], end: tuple[float, float], z_m: float, wide_m: float,
         high_m: float) -> bd.Shape:
    """A flat bar from `start` to `end` (x, y) at height `z_m`, `wide_m` across and `high_m` high."""
    length = math.dist(start, end)
    turn = math.degrees(math.atan2(end[1] - start[1], end[0] - start[0]))
    middle = (0.5 * (start[0] + end[0]), 0.5 * (start[1] + end[1]), z_m)
    return bd.Location(middle, (0.0, 0.0, turn)) * bd.Box(length, wide_m, high_m)


def _swept(pieces: list[bd.Shape]) -> bd.Shape:
    return bd.Compound(pieces).fuse() if len(pieces) > 1 else pieces[0]


def steering_solids(layout: AircraftLayout) -> dict[str, bd.Shape]:
    """The servo (body and ears), its horn and hub, and the rod with its clevises, over the turn (TURNS_DEG)."""
    at, servo = steering(layout.pod), steering_servo(layout.pod)
    (sx, sy), z = at.shaft_m, at.horn_z_m
    wire = (sx, 0.0)  # the leg's wire stands at the shaft's station
    horns, rods = [], []
    for deg in TURNS_DEG:
        t = math.radians(deg)
        tip = (sx - at.arm_m * math.cos(t), sy - at.arm_m * math.sin(t))
        hole = (wire[0] - at.arm_m * math.cos(t), wire[1] - at.arm_m * math.sin(t))
        horns += [_bar((sx, sy), tip, z, HORN_WIDE_M, HORN_THICK_M)]
        clevis_high = 2.0 * CLEVIS_M + HORN_THICK_M
        along = (hole[0] - tip[0], hole[1] - tip[1])
        unit = (along[0] / at.rod_m, along[1] / at.rod_m)
        rods += [_bar(tip, hole, z, ROD_M, ROD_M),
                 _bar(tip, (tip[0] + CLEVIS_LONG_M * unit[0], tip[1] + CLEVIS_LONG_M * unit[1]), z, CLEVIS_WIDE_M,
                      clevis_high),
                 _bar(hole, (hole[0] - CLEVIS_LONG_M * unit[0], hole[1] - CLEVIS_LONG_M * unit[1]), z, CLEVIS_WIDE_M,
                      clevis_high)]
    hub = bd.Location((sx, sy, z + 0.5 * HORN_UNDER_M)) * bd.Cylinder(HUB_M, HORN_UNDER_M)
    return {**servo_solids(servo, SG92R, hanging=True), "horn": _swept([*horns, hub]), "rod": _swept(rods)}


def steering_faults(kit: Kit, layout: AircraftLayout, leg: NoseLeg, spring: LegSpring, wire_m: float,
                    settings: FabricationSettings) -> list[str]:
    """What the steering servo, its horn or its rod runs into, or where they leave the pod's skin, in words."""
    moving = steering_solids(layout)
    reach = bd.Compound(list(moving.values())).bounding_box()
    near = [(p.label, part_solid(p, settings)) for p in kit.parts]
    near = [(label, solid) for label, solid in near if _overlap_boxes(solid.bounding_box(), reach)]
    own = leg_solids(leg, spring, wire_m)
    near += [(f"the nose leg's {name}", own[name]) for name in LEG_PARTS if name in own]
    return faults(moving, near, layout, settings)


def _overlap_boxes(a: bd.BoundBox, b: bd.BoundBox) -> bool:
    return not (a.max.X < b.min.X or b.max.X < a.min.X or a.max.Y < b.min.Y or b.max.Y < a.min.Y
                or a.max.Z < b.min.Z or b.max.Z < a.min.Z)


DROP_CLEAR_M: Final[float] = 0.0005  # the servo's foot this far under the tray before it slides


def _box_of(lo: bd.Vector, hi: bd.Vector) -> bd.Shape:
    return bd.Box(*(hi - lo), align=(bd.Align.MIN, bd.Align.MIN, bd.Align.MIN)).moved(bd.Location(lo))


def _swept_box(box: bd.BoundBox, moves: list[tuple[float, float, float]]) -> list[bd.Shape]:
    """A box moved along straight steps: each step's sweep, the box round both its ends."""
    out, at = [], (0.0, 0.0, 0.0)
    for step in moves:
        to = tuple(a + d for a, d in zip(at, step))
        lo = bd.Vector(*(min(c + a, c + b) for c, a, b in zip(box.min, at, to)))
        hi = bd.Vector(*(max(c + a, c + b) for c, a, b in zip(box.max, at, to)))
        out += [_box_of(lo, hi)]
        at = to
    return out


def way_out_faults(kit: Kit, layout: AircraftLayout, hatch: "Hatch", settings: FabricationSettings) -> list[str]:
    """The steering servo taken out, its rod out first and the lid off: dropped below its tray, slid forward by the
    hatch's `slide_m`, and down through the opening: what it runs into, in words; and whether the opening passes it."""
    servo, at = steering_servo(layout.pod), steering(layout.pod)
    solids = servo_solids(servo, SG92R, hanging=True)
    horn = _bar(at.shaft_m, (at.shaft_m[0] - at.arm_m, at.shaft_m[1]), at.horn_z_m, HORN_WIDE_M, HORN_THICK_M)
    drop = SG92R.ears_up_m + DROP_CLEAR_M
    below = -layout.pod.full_section.half_height_m - 0.01 - (servo.center_m[2] - drop)  # past the pod's underside
    moves = [(0.0, 0.0, -drop), (-hatch.slide_m, 0.0, 0.0), (0.0, 0.0, below - SG92R.high_m)]
    pieces = [piece for solid in (*solids.values(), horn) for piece in _swept_box(solid.bounding_box(), moves)]
    lid = {hatch.label, *(f"{hatch.label.replace('LID-', 'HN-')}{end}" for end in "ab")}
    near = [(p.label, part_solid(p, settings)) for p in kit.parts if p.label not in lid]
    reach = bd.Compound(pieces).bounding_box()
    near = [(label, solid) for label, solid in near if _overlap_boxes(solid.bounding_box(), reach)]
    said = faults({"way out": bd.Compound(pieces).fuse()}, near, who="the steering servo's")
    out = bd.Compound([s.moved(bd.Location((-hatch.slide_m, 0.0, 0.0))) for s in (*solids.values(), horn)])
    box = out.bounding_box()
    if (box.min.X < hatch.x0_m - 1e-9 or box.max.X > hatch.x1_m + 1e-9 or box.min.Y < hatch.y_m - hatch.half_width_m
            - 1e-9 or box.max.Y > hatch.y_m + hatch.half_width_m + 1e-9):
        said += [f"the steering servo does not pass through {hatch.label}'s opening"]
    return said
