"""The nose wheel's leg as it is built (SI, aircraft frame): every piece of it as a solid, at any place on its way and
turned to either side; and whether, as drawn, its spring stands on something and its pin stays in the arm. The kit is
not ready where they do not. The shopping list (`nose_extras`) takes its sizes from the same solids.

From above, inside the pod (Task 13f, Fix 1): the plate between the cheeks, the upper seat (a disc screwed under it, a
ring under that), the coil, the lower seat (a loose disc, a ring on it), the collar soldered on the wire's top with the
steering pin hanging from its nose, and the block on the belly with a bushing at its foot and one at its top and the
arm in its slot between them. With the leg out the collar rests on the block. Pushed in, the collar rises inside the
coil. Under the pod: the wire, the crank and the wheel. The crank leads the wire past the tyre and back under its own
line, so that a drag on the wheel does not turn it."""

import math
from typing import Final, Mapping, Optional, Sequence

import build123d as bd
from OCP.Standard import Standard_Failure

from src.tools.aero_cad.nose_gear import ARM_M, BLOCK_WIDTH_M, LOWER_BLOCK_M, LOWER_SEAT_M, UPPER_SEAT_M, NoseLeg
from src.tools.fabrication.joint_scene import common_m3
from src.tools.fabrication.nose_leg_strength import (AXLE_END_M, BUSHINGS, COLLAR_M, FLANGE_M, PIN_AT_M, PIN_END_M,
                                                     PIN_IN_CLAMP_M, PIN_M, PRELOAD_M, ROD_AT_M, WHEEL_HALF_M,
                                                     LegSpring,
                                                     bend_radius_m, ring_slack_m, seat_shift_m, wheel_beside_m)
from src.tools.gear import NOSE_COLLAR_M, NOSE_CRANK_M, NOSE_LEG_TRAVEL_M, NOSE_WHEEL_DIAMETER_M

Aside = tuple[float, float]
WAYS: Final[tuple[Aside, ...]] = ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0))
STEER_DEG: Final[float] = 20.0
PIN_LENGTH_M: Final[float] = PIN_IN_CLAMP_M + NOSE_LEG_TRAVEL_M + LOWER_BLOCK_M - ARM_M[0] + PIN_END_M  # in the collar
ARM_TIP_M: Final[float] = 0.0155
ARM_HALF_M: Final[float] = 0.004
FIT_M: Final[float] = 0.0001  # round what slides
# for the pin: from the wire's middle forward; to either side. 5.75 since review-17d C1: the 2.5 mm pin at full turn
# comes 8 cos 20 - 1.25 = 6.27 mm from the wire's middle; the block is cut by hand, so it keeps 0.52 mm, five times the
# wire's play (0.1). The bushings' flanges are then cut flush with it (`is_flange_cut`)
NOTCH_M: Final[tuple[float, float]] = (0.00575, 0.005)
SLOT_M: Final[tuple[float, float]] = (0.007, 0.008)  # for the arm: behind the wire's middle; to either side
SEAT_SLOT_M: Final[tuple[float, float]] = (0.0062, 0.0098)  # for the pin in the upper seat, ahead of the wire
CLEVIS_M: Final[float] = 0.0015  # stand-in: a clevis's fork reaches this far above and below the arm it holds
POCKET_M: Final[Optional[tuple[Aside, Aside, Aside]]] = (  # in the block, from the wire's middle and the block's foot
    (-(ARM_TIP_M + 0.001), -NOTCH_M[0]), (-0.0101, 0.5 * BLOCK_WIDTH_M + 0.001),
    (ARM_M[0] - CLEVIS_M, ARM_M[1] + CLEVIS_M))
POCKET_BASIS: Final[str] = (
    "task 17d: at the arm's height the block is cut away ahead of the wire, so that the arm turned STEER_DEG to either "
    "side (its corner then 9.1 mm aside, where the pin's notch is 5) and its clevis clear it, and open through the "
    "block's right wall, so that the rod runs straight across to the servo; CLEVIS_M above and below the arm")
CLEAR_M: Final[float] = 0.0005  # of the wire in the blocks and the upper seat, to either side
CAMERA_CLEAR_M: Final[float] = 0.003  # from spring and seats to the camera, at their worst
CLAMP_M: Final[float] = 0.0065  # its radius
LEG_SCREW_M: Final[float] = 0.003  # the block's screws from the firewall, M3 (review-17d M9)
LEG_SCREW_Z_M: Final[float] = 0.0085  # above the block's foot: halfway to the rod's pocket, 17.5 mm up
LEG_SCREW_Y_M: Final[float] = 0.0085  # either side of its middle: 2 mm of nylon beside the pin's notch
LEG_SCREW_INTO_M: Final[float] = 0.012  # into the block, design choice
SCREW_OUT_M3: Final[float] = 1e-10  # a screw's volume outside the block's nylon that counts
LUG_WALL_M: Final[float] = 0.002  # the steel the collar's nose keeps round the pin, as a cut sheet's MIN_WEB_M
LUG_M: Final[tuple[float, float]] = (PIN_AT_M + 0.5 * PIN_M + LUG_WALL_M,  # the collar's nose: how far out,
                                     0.5 * PIN_M + LUG_WALL_M)  # half its width
STEP_M: Final[float] = 1e-5  # the coil is pressed so far into a seat to measure what it rests on
LEAST_REST: Final[float] = 0.95  # of the coil's end
CLASH_M3: Final[float] = 1e-12
PLACES: Final[tuple[float, ...]] = (0.0, 0.5, 1.0)  # of the travel


def crank_m(wire_m: float) -> float:
    """How high the crank is: two arcs that lead the wire sideways, past the tyre."""
    beside, radius = wheel_beside_m(wire_m), bend_radius_m(wire_m)
    return math.sqrt(beside * (4.0 * radius - beside))


def _bar(radius_m: float, z0_m: float, z1_m: float, y_m: float = 0.0, x_m: float = 0.0) -> bd.Shape:
    return bd.Location((x_m, y_m, 0.5 * (z0_m + z1_m))) * bd.Cylinder(radius_m, z1_m - z0_m)


def _brick(x: tuple[float, float], y: tuple[float, float], z: tuple[float, float]) -> bd.Shape:
    middle = tuple(0.5 * (a + b) for a, b in (x, y, z))
    return bd.Location(middle) * bd.Box(x[1] - x[0], y[1] - y[0], z[1] - z[0])


def _wire(leg: NoseLeg, wire_m: float) -> bd.Shape:
    """Straight down through the blocks, out past the tyre, down beside it and through the wheel."""
    beside, radius = wheel_beside_m(wire_m), bend_radius_m(wire_m)
    tyre = leg.ground_z_m + NOSE_WHEEL_DIAMETER_M
    start, end = tyre + crank_m(wire_m), -AXLE_END_M
    middle = bd.Vector(0.0, 0.5 * beside, 0.5 * (tyre + start))
    path = bd.Line((0.0, 0.0, leg.top_m - leg.travel_m), (0.0, 0.0, start))
    path += bd.TangentArc((0.0, 0.0, start), middle, tangent=(0.0, 0.0, -1.0))
    turned = math.acos(1.0 - beside / (2.0 * radius))
    path += bd.TangentArc(middle, (0.0, beside, tyre), tangent=(0.0, math.sin(turned), -math.cos(turned)))
    path += bd.Line((0.0, beside, tyre), (0.0, beside, leg.axle_z_m + radius))
    path += bd.TangentArc((0.0, beside, leg.axle_z_m + radius), (0.0, beside - radius, leg.axle_z_m),
                          tangent=(0.0, 0.0, -1.0))
    path += bd.Line((0.0, beside - radius, leg.axle_z_m), (0.0, end, leg.axle_z_m))
    return bd.sweep(bd.Plane((0.0, 0.0, leg.top_m - leg.travel_m), z_dir=(0.0, 0.0, -1.0)) * bd.Circle(0.5 * wire_m),
                    path=path)


def seat_m(spring: LegSpring) -> float:
    """Across the two discs the coil stands between."""
    return spring.seat_m


def _ring(spring: LegSpring, z0_m: float) -> bd.Shape:
    across, bore, high = spring.ring_m
    return _bar(0.5 * across, z0_m, z0_m + high) - _bar(0.5 * bore, z0_m - 0.01, z0_m + high + 0.01)


def is_flange_cut(wire_m: float) -> bool:
    return 0.5 * BUSHINGS[wire_m].flange_m > NOTCH_M[0]


def _bushing(wire_m: float, end_m: float, way: float) -> bd.Shape:
    """Pressed in from `end_m`, up (`way` 1) or down (-1), its flange flush with the block there. A flange that reaches
    into the notch for the pin is cut off flush with it (`is_flange_cut`): the pin passes both (Task 13f)."""
    bushing = BUSHINGS[wire_m]
    body = _bar(0.5 * bushing.across_m, *sorted((end_m, end_m + way * bushing.long_m)))
    flange = _bar(0.5 * bushing.flange_m, *sorted((end_m, end_m + way * FLANGE_M)))
    if is_flange_cut(wire_m):
        flange -= _brick((-bushing.flange_m, -NOTCH_M[0]), (-NOTCH_M[1], NOTCH_M[1]), (end_m - 0.01, end_m + 0.01))
    return body + flange - _bar(0.5 * wire_m + 0.5 * FIT_M, end_m - 0.02, end_m + 0.02)


def _fixed(leg: NoseLeg, spring: LegSpring, wire_m: float) -> dict[str, bd.Shape]:
    """The block with its two bushings, and the upper seat and its ring under the plate; in the leg's own frame."""
    bore_m = 0.5 * wire_m + CLEAR_M  # the wire touches the bushings only
    back, aft = (x - leg.x_m for x in leg.block_x_m)
    wide, foot, top = 0.5 * BLOCK_WIDTH_M, leg.foot_m, leg.collar_m
    block = _brick((back, aft), (-wide, wide), (foot, top)) - _bar(bore_m, foot - 0.01, top + 0.01)
    block -= _brick((back - 0.01, -NOTCH_M[0]), (-NOTCH_M[1], NOTCH_M[1]), (foot - 0.01, top + 0.01))
    block -= _brick((-0.01, aft + 0.01), (-SLOT_M[1], SLOT_M[1]), (foot + ARM_M[0] - FIT_M, foot + ARM_M[1] + FIT_M))
    if POCKET_M is not None:
        (x0, x1), (y0, y1), (z0, z1) = POCKET_M
        block -= _brick((x0, x1), (y0, y1), (foot + z0, foot + z1))
    low, high = _bushing(wire_m, foot, 1.0), _bushing(wire_m, top, -1.0)
    plate = leg.plate_m(spring.free_m, PRELOAD_M)
    seat = _bar(0.5 * seat_m(spring), plate - UPPER_SEAT_M, plate) - _bar(bore_m, plate - 0.01, plate + 0.01)
    return {"block": block - low - high, "lower bushing": low, "upper bushing": high, "upper seat": seat,
            "upper ring": _ring(spring, plate - UPPER_SEAT_M - spring.ring_m[2])}


def leg_solids(leg: NoseLeg, spring: LegSpring, wire_m: float, up_m: float = 0.0,
               turn_deg: float = 0.0, coil_m: Aside = (0.0, 0.0), low_m: Aside = (0.0, 0.0)) -> dict[str, bd.Shape]:
    """The leg pushed in by `up_m` and steered by `turn_deg`, the coil (the ring it winds through) `coil_m` aside, the
    lower seat with its ring and the collar `low_m` aside."""
    bore = 0.5 * wire_m + FIT_M
    collar_z = leg.collar_m
    low = collar_z + NOSE_COLLAR_M + LOWER_SEAT_M  # where the coil's lower end lies, the leg out
    under = leg.plate_m(spring.free_m, PRELOAD_M) - UPPER_SEAT_M  # where its upper end lies
    seat = _bar(0.5 * seat_m(spring), low - LOWER_SEAT_M, low) - _bar(bore, low - 0.01, low + 0.01)
    wire = _wire(leg, wire_m)
    collar = _bar(COLLAR_M, collar_z, collar_z + NOSE_COLLAR_M) + _brick(
        (-LUG_M[0], 0.0), (-LUG_M[1], LUG_M[1]), (collar_z, collar_z + NOSE_COLLAR_M))
    pin = _bar(0.5 * PIN_M, collar_z + PIN_IN_CLAMP_M - PIN_LENGTH_M, collar_z + PIN_IN_CLAMP_M, x_m=-PIN_AT_M)
    collar = collar - _bar(0.5 * wire_m, collar_z - 0.01, collar_z + 0.02) - pin
    wheel = bd.Location((0.0, 0.0, leg.axle_z_m), (90.0, 0.0, 0.0)) * (
        bd.Cylinder(0.5 * NOSE_WHEEL_DIAMETER_M, 2.0 * WHEEL_HALF_M) - bd.Cylinder(bore, 1.0))
    foot = leg.foot_m
    arm_z = (foot + ARM_M[0], foot + ARM_M[1])
    arm = _bar(SLOT_M[0] - 0.001, *arm_z) + _brick((-ARM_TIP_M, 0.0), (-ARM_HALF_M, ARM_HALF_M), arm_z)
    arm = arm - _bar(bore, arm_z[0] - 0.01, arm_z[1] + 0.01) - _bar(
        0.5 * PIN_M + 0.5 * FIT_M, arm_z[0] - 0.01, arm_z[1] + 0.01, x_m=-PIN_AT_M)
    arm -= _bar(0.0008, arm_z[0] - 0.01, arm_z[1] + 0.01, x_m=-ROD_AT_M)
    turn = bd.Rotation(0.0, 0.0, turn_deg)
    moving = {"wire": wire, "collar": collar, "pin": pin, "wheel": wheel}
    placed = {name: bd.Location((leg.x_m, 0.0, up_m)) * turn * solid for name, solid in moving.items()}
    placed["collar"] = bd.Location((low_m[0], low_m[1], 0.0)) * placed["collar"]
    for name, solid in (("lower seat", seat), ("lower ring", _ring(spring, low))):
        placed[name] = bd.Location((leg.x_m + low_m[0], low_m[1], up_m)) * solid
    placed["arm"] = bd.Location((leg.x_m, 0.0, 0.0)) * turn * arm
    coil_z = (low + up_m, under)
    coil = _bar(0.5 * (spring.coil_m + spring.wire_m), *coil_z) - _bar(
        0.5 * (spring.coil_m - spring.wire_m), coil_z[0] - 0.01, coil_z[1] + 0.01)
    placed["spring"] = bd.Location((leg.x_m + coil_m[0], coil_m[1], 0.0)) * coil
    fixed = _fixed(leg, spring, wire_m)
    return {**placed, **{name: bd.Location((leg.x_m, 0.0, 0.0)) * solid for name, solid in fixed.items()}}


def _touching(one: bd.Shape, other: bd.Shape) -> bool:
    a, b = one.bounding_box(), other.bounding_box()
    if any(lo > hi for lo, hi in ((a.min.X, b.max.X), (b.min.X, a.max.X), (a.min.Y, b.max.Y), (b.min.Y, a.max.Y),
                                  (a.min.Z, b.max.Z), (b.min.Z, a.max.Z))):
        return False
    return common_m3(one, other) > CLASH_M3


def _distance_m(one: bd.Shape, other: bd.Shape) -> float:
    """Between two solids; where the kernel finds no solution (it can, for some pairs), the gap between their boxes,
    which is never more than the true distance, so a fault is said sooner, never later."""
    try:
        return one.distance_to(other)
    except Standard_Failure:  # BRepExtrema found no solution; the boxes' gap is on the safe side
        a, b = one.bounding_box(), other.bounding_box()
        gaps = (max(lo - hi, 0.0) for lo, hi in ((a.min.X, b.max.X), (b.min.X, a.max.X), (a.min.Y, b.max.Y),
                                                  (b.min.Y, a.max.Y), (a.min.Z, b.max.Z), (b.min.Z, a.max.Z)))
        return math.sqrt(sum(g * g for g in gaps))


def _rest_faults(parts: Mapping[str, bd.Shape], spring: LegSpring) -> list[str]:
    end_m2, said = math.pi * spring.coil_m * spring.wire_m, []
    for name, step in (("upper seat", STEP_M), ("lower seat", -STEP_M)):
        rests_m2 = common_m3(parts["spring"].moved(bd.Location((0.0, 0.0, step))), parts[name]) / STEP_M
        if rests_m2 < LEAST_REST * end_m2:
            said += [f"the nose leg's spring does not rest on its {name}"]
    return said


def _worst_faults(parts: Mapping[str, bd.Shape], spring: LegSpring, shift_m: float,
                  around: Sequence[tuple[str, bd.Shape]]) -> list[str]:
    """The coil as far aside on its seats as its rings let it; and with the lower seat as far aside as the drag and the
    play take it, `shift_m`. `parts`: the leg with all of them in the middle."""
    said, slack = [], ring_slack_m(spring) - 1e-6
    if slack < 0.0:
        return ["the nose leg's spring does not go over its rings"]
    for x, y in WAYS:
        coil = {**parts, "spring": parts["spring"].moved(bd.Location((x * slack, y * slack, 0.0)))}
        said += _rest_faults(coil, spring)
        said += [f"the nose leg's spring touches its {name}" for name, solid in coil.items()
                 if name != "spring" and _touching(coil["spring"], solid)]
        for own, far in (("spring", shift_m + slack), ("lower seat", shift_m), ("collar", shift_m),
                         ("upper seat", 0.0)):
            aside = parts[own].moved(bd.Location((x * far, y * far, 0.0)))
            said += [f"the nose leg's {own} touches {name}" for name, solid in around if _touching(aside, solid)]
            said += [f"the nose leg's {own} comes within {CAMERA_CLEAR_M * 1e3:.0f} mm of the camera"
                     for name, solid in around if name == "the camera"
                     and _distance_m(aside, solid) < CAMERA_CLEAR_M - 1e-9]
    return said


def block_screws(leg: NoseLeg) -> list[bd.Shape]:
    """The block's two M3 screws from the firewall (review-17d M9), in the leg's own frame: LEG_SCREW_INTO_M into the
    block's front face, LEG_SCREW_Z_M above its foot, LEG_SCREW_Y_M either side of its middle."""
    back = leg.block_x_m[0] - leg.x_m
    z = leg.foot_m + LEG_SCREW_Z_M
    return [bd.Location((back + 0.5 * LEG_SCREW_INTO_M, side * LEG_SCREW_Y_M, z), (0.0, 90.0, 0.0))
            * bd.Cylinder(0.5 * LEG_SCREW_M, LEG_SCREW_INTO_M) for side in (1.0, -1.0)]


def _screw_faults(leg: NoseLeg, spring: LegSpring, wire_m: float) -> list[str]:
    """Each block screw that leaves the block's nylon: its notch, the rod's pocket, a bushing or the block's edge."""
    block = _fixed(leg, spring, wire_m)["block"]
    return [f"the nose leg's block's screw {k} runs out of the block's nylon (into its notch, its pocket or a bushing)"
            for k, screw in enumerate(block_screws(leg), start=1) if screw.cut(block).volume > SCREW_OUT_M3]


def leg_faults(leg: NoseLeg, spring: LegSpring, wire_m: float, drag_share: float,
               around: Sequence[tuple[str, bd.Shape]]) -> list[str]:
    """What is wrong with the leg as drawn, over the whole travel, in words. `around`: what stands near it."""
    said = _screw_faults(leg, spring, wire_m)
    below = leg.foot_m - leg.travel_m - (leg.ground_z_m + NOSE_WHEEL_DIAMETER_M + crank_m(wire_m))
    if below < -1e-9:
        said += [f"the nose wheel's leg has no room under the pod for a crank in {wire_m * 1e3:.0f} mm wire and its "
                 f"travel ({NOSE_CRANK_M * 1e3:.0f} mm of crank are there)"]
    for share in PLACES:
        for turn in (-STEER_DEG, 0.0, STEER_DEG):
            up_m = share * leg.travel_m
            parts = leg_solids(leg, spring, wire_m, up_m, turn)
            if turn == 0.0:
                said += _worst_faults(parts, spring, seat_shift_m(leg, spring, wire_m, up_m, drag_share), around)
            if _touching(parts["arm"], parts["block"]):  # task 17d: the arm turned against its own block
                said += ["the nose leg's arm touches its block"]
            pin, arm = parts["pin"].bounding_box(), parts["arm"].bounding_box()
            if pin.min.Z > arm.min.Z or pin.max.Z < arm.max.Z:
                said += ["the nose leg's steering pin leaves its arm"]
            near = [*((f"its {name}", solid) for name, solid in parts.items()), *around]
            others = [(name, solid) for name, solid in near if solid is not parts["pin"]]
            said += [f"the nose leg's steering pin touches {name}" for name, solid in others
                     if _touching(parts["pin"], solid)]
            said += [f"the nose leg's {own} touches {name}" for own in ("upper seat", "collar", "arm", "block")
                     for name, solid in around if _touching(parts[own], solid)]
    return list(dict.fromkeys(said))

