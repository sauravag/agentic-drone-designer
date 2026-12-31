"""The nose wheel's steering servo, its horn and its rod over the leg's whole turn, against everything round them and the
pod's skin (SI, aircraft frame; task 17d), with `servo_room`.

The servo is built from its record with its ears (`servo_room.servo_solids`, hanging). Its horn, a bar from the shaft
to the rod's hole, and the hub that carries it, are swept over the turn; so is the rod, from the horn's hole to the
leg's arm's, Z-bent through the arm and with a clevis at the horn (CLEVIS_BASIS; review-17d I1: a clevis at the arm
could be neither clipped on nor off where it sits). The clevis opened off the horn and the pliers' reach to it from the
belly hatch are swept too. They are held against every cut part of the nose round them and the leg's own parts (its
block, bushings, seats, rings, spring, collar, wire and steering pin, the leg out; M4), and the pod's skin. The leg's
arm is left out for the rod, which runs through its hole."""

import math
from typing import TYPE_CHECKING, Final

import build123d as bd

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import HORN_UNDER_M, NoseLeg, steering, steering_servo
from src.tools.aero_cad.servo_record import SG92R
from src.tools.fabrication.formers import inner_section
from src.tools.fabrication.hatch import nut_solids
from src.tools.fabrication.kit import Kit, part_solid
from src.tools.fabrication.side_plate_tabs import TabCheck
from src.units import MM_PER_M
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
OPEN_CLEVIS: Final[str] = "clevis opened at the horn"
PLIERS: Final[str] = "pliers' reach to the clevis"
GRIP_M: Final[float] = 0.004  # the clevis's pin end the pliers take, along the rod
JAW_M: Final[float] = 0.002  # stand-in: each long-nose plier jaw beside the clevis
SKIN_INSIDE_M: Final[float] = 0.0001  # the pliers' column stops just inside the skin, in the hatch
ARM_THICK_M: Final[float] = 0.004  # the leg's arm's thickness (`nose_leg_strength.ARM_M`'s span)
CLEVIS_LONG_M: Final[float] = 0.010
CLEVIS_WIDE_M: Final[float] = 0.004
CLEVIS_BASIS: Final[str] = (
    "stand-in, 2026-12-30: a clevis for a 1.5 mm rod, 10 mm along it, 4 mm wide, reaching CLEVIS_M above and below the "
    "arm it holds; the horn a single arm 6 mm wide and 2 mm thick, its hub 7 mm across")
LEG_PARTS: Final[tuple[str, ...]] = ("block", "lower bushing", "upper bushing", "upper seat", "upper ring",
                                     "lower seat", "lower ring", "collar", "spring", "wire", "pin")  # M4: the pin


def _bar(start: tuple[float, float], end: tuple[float, float], z_m: float, wide_m: float,
         high_m: float) -> bd.Shape:
    """A flat bar from `start` to `end` (x, y) at height `z_m`, `wide_m` across and `high_m` high."""
    length = math.dist(start, end)
    turn = math.degrees(math.atan2(end[1] - start[1], end[0] - start[0]))
    middle = (0.5 * (start[0] + end[0]), 0.5 * (start[1] + end[1]), z_m)
    return bd.Location(middle, (0.0, 0.0, turn)) * bd.Box(length, wide_m, high_m)


def _swept(pieces: list[bd.Shape]) -> bd.Shape:
    return bd.Compound(pieces).fuse() if len(pieces) > 1 else pieces[0]


def steering_solids(layout: AircraftLayout, settings: FabricationSettings = DEFAULT_FABRICATION
                    ) -> dict[str, bd.Shape]:
    """The servo (body and ears), its horn and hub, and the rod with its clevises, over the turn (TURNS_DEG)."""
    at, servo = steering(layout.pod), steering_servo(layout.pod)
    (sx, sy), z = at.shaft_m, at.horn_z_m
    wire = (sx, 0.0)  # the leg's wire stands at the shaft's station
    horns, rods, opened, reach = [], [], [], []
    for deg in TURNS_DEG:
        t = math.radians(deg)
        tip = (sx - at.arm_m * math.cos(t), sy - at.arm_m * math.sin(t))
        hole = (wire[0] - at.arm_m * math.cos(t), wire[1] - at.arm_m * math.sin(t))
        horns += [_bar((sx, sy), tip, z, HORN_WIDE_M, HORN_THICK_M)]
        clevis_high = 2.0 * CLEVIS_M + HORN_THICK_M
        along = (hole[0] - tip[0], hole[1] - tip[1])
        unit = (along[0] / at.rod_m, along[1] / at.rod_m)
        clevis_end = (tip[0] + CLEVIS_LONG_M * unit[0], tip[1] + CLEVIS_LONG_M * unit[1])
        grip_end = (tip[0] + GRIP_M * unit[0], tip[1] + GRIP_M * unit[1])
        rods += [_bar(tip, hole, z, ROD_M, ROD_M),
                 _bar(tip, clevis_end, z, CLEVIS_WIDE_M, clevis_high),
                 # review-17d I1: Z-bent through the leg's arm, not a clevis: the wire through the arm's thickness
                 _bar(hole, (hole[0] - ROD_M * unit[0], hole[1] - ROD_M * unit[1]), z, ROD_M,
                      ARM_THICK_M + 2.0 * ROD_M)]
        opened += [_bar(tip, clevis_end, z - 0.5 * clevis_high, CLEVIS_WIDE_M, 2.0 * clevis_high)]  # sprung and off
        low = z - 1.5 * clevis_high
        floor = SKIN_INSIDE_M - min(inner_section(layout, settings, x).half_height_m
                                    for x in (tip[0] - GRIP_M, tip[0] + GRIP_M))  # the cover's inner face, in the hatch
        reach += [_bar(tip, grip_end, 0.5 * (low + floor), CLEVIS_WIDE_M + 2.0 * JAW_M, low - floor)]
    hub = bd.Location((sx, sy, z + 0.5 * HORN_UNDER_M)) * bd.Cylinder(HUB_M, HORN_UNDER_M)
    return {**servo_solids(servo, SG92R, hanging=True), "horn": _swept([*horns, hub]), "rod": _swept(rods),
            OPEN_CLEVIS: _swept(opened), PLIERS: _swept(reach)}


def steering_faults(kit: Kit, layout: AircraftLayout, leg: NoseLeg, spring: LegSpring, wire_m: float,
                    settings: FabricationSettings) -> list[str]:
    """What the steering servo, its horn or its rod runs into, or where they leave the pod's skin, in words."""
    moving = steering_solids(layout, settings)
    reach = bd.Compound(list(moving.values())).bounding_box()
    near = [(p.label, part_solid(p, settings)) for p in kit.parts]
    near = [(label, solid) for label, solid in near if _overlap_boxes(solid.bounding_box(), reach)]
    own = leg_solids(leg, spring, wire_m)
    near += [(f"the nose leg's {name}", own[name]) for name in LEG_PARTS if name in own]
    near += nut_solids(kit.hatches, kit.parts, settings)  # the lids' nuts and bolt ends (review-17d)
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


DRIVER_M: Final[float] = 0.003  # stand-in: a small screwdriver's shank across
HEAD_M: Final[float] = 0.0015  # stand-in: the ear screw's head under the ear
REACH_SPARE_M: Final[float] = 0.0005  # the shank inside the opening's edge
REACH_STEP_M: Final[float] = 0.001  # where in the opening the driver is aimed, tried this far apart
REACH_ROW: Final[str] = "a 3 mm driver's reach to the {} ear screw through the hatch"
REACH_CASE: Final[str] = "the servo screwed in or changed, its horn off"


def reach_rows(kit: Kit, layout: AircraftLayout, settings: FabricationSettings) -> list[TabCheck]:
    """Each ear screw's driver (review-17d I2): a shank DRIVER_M across, straight from the screw's head to the nearest
    point inside the belly hatch's opening, against the servo's body and every cut part near it (the horn is off: the
    sheet says so). Its row is the shank's radius over the radius and its least clearance: 1 where it touches."""
    hatch = next((h for h in kit.hatches if h.side < 0), None)
    if hatch is None:
        return []
    servo, r = steering_servo(layout.pod), 0.5 * DRIVER_M
    mid, y = servo.x_min + 0.5 * SG92R.long_m, servo.center_m[1]
    top = servo.center_m[2] + 0.5 * SG92R.high_m  # its foot, as it hangs
    z_head = top - SG92R.ears_up_m - SG92R.ear_thick_m - HEAD_M
    body = _box_of(bd.Vector(servo.x_min, y - 0.5 * SG92R.thick_m, top - SG92R.high_m),
                   bd.Vector(servo.x_min + SG92R.long_m, y + 0.5 * SG92R.thick_m, top))
    rows = []
    near = [*(part_solid(p, settings) for p in kit.parts if p.label != hatch.label),  # its lid is off: its bolts out
            *(solid for _, solid in nut_solids(kit.hatches, kit.parts, settings))]  # the nuts stay, on their strips
    x_lo, x_hi = hatch.x0_m + r + REACH_SPARE_M, hatch.x1_m - r - REACH_SPARE_M
    ty = min(max(y, hatch.y_m - hatch.half_width_m + r + REACH_SPARE_M),
             hatch.y_m + hatch.half_width_m - r - REACH_SPARE_M)
    for end, x in (("front", mid - 0.5 * SG92R.holes_apart_m), ("aft", mid + 0.5 * SG92R.holes_apart_m)):
        def clear_m(tx: float) -> float:
            line = bd.Edge.make_line((x, y, z_head), (tx, ty, -layout.pod.section_at(tx).half_height_m))
            span = line.bounding_box()
            close = [solid for solid in near if _overlap_boxes(solid.bounding_box(), span)]
            return min(solid.distance_to(line) for solid in (body, *close)) - r
        aims = [x_lo + k * REACH_STEP_M for k in range(int((x_hi - x_lo) / REACH_STEP_M) + 1)]
        clear = max(clear_m(tx) for tx in aims)  # the driver aimed where it clears most
        rows.append(TabCheck(REACH_ROW.format(end), r / max(r + clear, 1e-9), REACH_CASE, clear * MM_PER_M))
    return rows
