"""The nose wheel's leg as it is built (SI, aircraft frame): every piece of it as a solid, at any place on its way and
turned to either side; and whether, as drawn, its spring stands on something and its pin stays in the arm. The kit is
not ready where they do not. The shopping list (`nose_extras`) takes its sizes from the same solids.

From above: the upper block, the clamp with the steering pin, the lower block with the arm in its slot, the upper seat
(a disc screwed under that block), the coil, the lower seat (a loose disc), the collar soldered on the wire, the crank
and the wheel. The coil is far wider than the blocks and the collar: without the two discs it has nothing to stand on.
It stands under the pod, so nothing of the pod has to be cut for it. The crank leads the wire past the tyre and back
under its own line, so that a drag on the wheel does not turn it."""

import math
from typing import Final, Mapping, Sequence

import build123d as bd

from src.tools.aero_cad.nose_gear import (ARM_M, BLOCK_WIDTH_M, DRIVER_M, LOWER_BLOCK_M, LOWER_SEAT_M, SEAT_M,
                                          UPPER_BLOCK_M, UPPER_SEAT_M, NoseLeg)
from src.tools.fabrication.joint_scene import common_m3
from src.tools.fabrication.nose_leg_strength import (COLLAR_M, PIN_AT_M, PIN_M, SPRING_COIL_M, WHEEL_HALF_M,
                                                     LegSpring, bend_radius_m, wheel_beside_m)
from src.tools.gear import NOSE_COLLAR_M, NOSE_CRANK_M, NOSE_LEG_TRAVEL_M, NOSE_WHEEL_DIAMETER_M

STEER_DEG: Final[float] = 20.0
PIN_IN_CLAMP_M: Final[float] = 0.005
PIN_END_M: Final[float] = 0.002  # it still stands out under the arm with the leg all the way in
PIN_LENGTH_M: Final[float] = PIN_IN_CLAMP_M + NOSE_LEG_TRAVEL_M + LOWER_BLOCK_M - ARM_M[0] + PIN_END_M
ROD_AT_M: Final[float] = 0.012  # the rod's hole in the arm, from the wire's middle
ARM_TIP_M: Final[float] = 0.0155
ARM_HALF_M: Final[float] = 0.004
FIT_M: Final[float] = 0.0001  # round what slides
NOTCH_M: Final[tuple[float, float]] = (0.0062, 0.005)  # for the pin: from the wire's middle forward; to either side
SLOT_M: Final[tuple[float, float]] = (0.007, 0.008)  # for the arm: behind the wire's middle; to either side
SEAT_SLOT_M: Final[tuple[float, float]] = (0.0062, 0.0098)  # for the pin in the upper seat, ahead of the wire
CLAMP_M: Final[float] = 0.0065  # its radius
LUG_M: Final[tuple[float, float]] = (0.0096, 0.003)  # the clamp's nose with the pin: how far out, half its width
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
    start, end = tyre + crank_m(wire_m), -(WHEEL_HALF_M + 0.006)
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


def _fixed(leg: NoseLeg, bore_m: float) -> dict[str, bd.Shape]:
    deep, wide, foot = leg.front_m - leg.x_m, 0.5 * BLOCK_WIDTH_M, leg.foot_m
    top = foot + LOWER_BLOCK_M
    lower = _brick((-deep, deep), (-wide, wide), (foot, top)) - _bar(bore_m, foot - 0.01, top + 0.01)
    lower -= _brick((-deep - 0.01, -NOTCH_M[0]), (-NOTCH_M[1], NOTCH_M[1]), (foot - 0.01, top + 0.01))
    lower -= _brick((-deep - 0.01, SLOT_M[0]), (-SLOT_M[1], SLOT_M[1]), (foot + ARM_M[0] - FIT_M, foot + ARM_M[1]
                                                                         + FIT_M))
    upper = _brick((-deep, deep), (-wide, wide), (leg.upper_foot_m, leg.upper_foot_m + UPPER_BLOCK_M))
    seat = _bar(0.5 * SEAT_M, foot - UPPER_SEAT_M, foot) - _bar(bore_m, foot - 0.01, foot + 0.01)
    seat -= _brick((-SEAT_SLOT_M[1], -SEAT_SLOT_M[0]), (-NOTCH_M[1], NOTCH_M[1]), (foot - 0.01, foot + 0.01))
    return {"lower block": lower, "upper block": upper - _bar(bore_m, leg.upper_foot_m - 0.01, leg.top_m),
            "upper seat": seat}


def leg_solids(leg: NoseLeg, spring: LegSpring, wire_m: float, up_m: float = 0.0,
               turn_deg: float = 0.0) -> dict[str, bd.Shape]:
    """The leg pushed in by `up_m` and steered by `turn_deg`. The coil is the ring it winds through."""
    bore, foot = 0.5 * wire_m + FIT_M, leg.foot_m
    under = foot - UPPER_SEAT_M  # where the coil's upper end lies
    low = under - spring.free_m
    seat = _bar(0.5 * SEAT_M, low - LOWER_SEAT_M, low) - _bar(bore, low - 0.01, low + 0.01)
    held = low - LOWER_SEAT_M
    wire = _wire(leg, wire_m)
    collar = _bar(COLLAR_M, held - NOSE_COLLAR_M, held) - _bar(0.5 * wire_m, held - 0.02, held + 0.01)
    clamp_z = foot + LOWER_BLOCK_M
    pin = _bar(0.5 * PIN_M, clamp_z + PIN_IN_CLAMP_M - PIN_LENGTH_M, clamp_z + PIN_IN_CLAMP_M, x_m=-PIN_AT_M)
    clamp = _bar(CLAMP_M, clamp_z, clamp_z + DRIVER_M) + _brick((-LUG_M[0], 0.0), (-LUG_M[1], LUG_M[1]),
                                                                (clamp_z, clamp_z + DRIVER_M))
    clamp = clamp - _bar(0.5 * wire_m, clamp_z - 0.01, clamp_z + 0.02) - pin
    wheel = bd.Location((0.0, 0.0, leg.axle_z_m), (90.0, 0.0, 0.0)) * (
        bd.Cylinder(0.5 * NOSE_WHEEL_DIAMETER_M, 2.0 * WHEEL_HALF_M) - bd.Cylinder(bore, 1.0))
    arm_z = (foot + ARM_M[0], foot + ARM_M[1])
    arm = _bar(SLOT_M[0] - 0.001, *arm_z) + _brick((-ARM_TIP_M, 0.0), (-ARM_HALF_M, ARM_HALF_M), arm_z)
    arm = arm - _bar(bore, arm_z[0] - 0.01, arm_z[1] + 0.01) - _bar(
        0.5 * PIN_M + 0.5 * FIT_M, arm_z[0] - 0.01, arm_z[1] + 0.01, x_m=-PIN_AT_M)
    arm -= _bar(0.0008, arm_z[0] - 0.01, arm_z[1] + 0.01, x_m=-ROD_AT_M)
    turn = bd.Rotation(0.0, 0.0, turn_deg)
    moving = {"wire": wire, "collar": collar, "lower seat": seat, "clamp": clamp, "pin": pin, "wheel": wheel}
    placed = {name: bd.Location((leg.x_m, 0.0, up_m)) * turn * solid for name, solid in moving.items()}
    placed["arm"] = bd.Location((leg.x_m, 0.0, 0.0)) * turn * arm
    coil_z = (low + up_m, under)
    coil = _bar(0.5 * (SPRING_COIL_M + spring.wire_m), *coil_z) - _bar(
        0.5 * (SPRING_COIL_M - spring.wire_m), coil_z[0] - 0.01, coil_z[1] + 0.01)
    placed["spring"] = bd.Location((leg.x_m, 0.0, 0.0)) * coil
    return {**placed, **{name: bd.Location((leg.x_m, 0.0, 0.0)) * solid for name, solid in _fixed(leg, bore).items()}}


def _touching(one: bd.Shape, other: bd.Shape) -> bool:
    a, b = one.bounding_box(), other.bounding_box()
    if any(lo > hi for lo, hi in ((a.min.X, b.max.X), (b.min.X, a.max.X), (a.min.Y, b.max.Y), (b.min.Y, a.max.Y),
                                  (a.min.Z, b.max.Z), (b.min.Z, a.max.Z))):
        return False
    return common_m3(one, other) > CLASH_M3


def _rest_faults(parts: Mapping[str, bd.Shape], spring: LegSpring) -> list[str]:
    end_m2, said = math.pi * SPRING_COIL_M * spring.wire_m, []
    for name, step in (("upper seat", STEP_M), ("lower seat", -STEP_M)):
        rests_m2 = common_m3(parts["spring"].moved(bd.Location((0.0, 0.0, step))), parts[name]) / STEP_M
        if rests_m2 < LEAST_REST * end_m2:
            said += [f"the nose leg's spring does not rest on its {name}"]
    return said


def leg_faults(leg: NoseLeg, spring: LegSpring, wire_m: float, around: Sequence[tuple[str, bd.Shape]]) -> list[str]:
    """What is wrong with the leg as drawn, over the whole travel, in words. `around`: what stands near it."""
    said = []
    if leg.foot_m - UPPER_SEAT_M - spring.free_m - LOWER_SEAT_M - NOSE_COLLAR_M - crank_m(wire_m) < (
            leg.ground_z_m + NOSE_WHEEL_DIAMETER_M - 1e-9):
        said += [f"the nose wheel's leg has no room for a crank in {wire_m * 1e3:.0f} mm wire "
                 f"({NOSE_CRANK_M * 1e3:.0f} mm are there)"]
    for share in PLACES:
        for turn in (-STEER_DEG, 0.0, STEER_DEG):
            parts = leg_solids(leg, spring, wire_m, share * leg.travel_m, turn)
            said += _rest_faults(parts, spring) if turn == 0.0 else []
            pin, arm = parts["pin"].bounding_box(), parts["arm"].bounding_box()
            if pin.min.Z > arm.min.Z or pin.max.Z < arm.max.Z:
                said += ["the nose leg's steering pin leaves its arm"]
            near = [*((f"its {name}", solid) for name, solid in parts.items()), *around]
            said += [f"the nose leg's spring touches {name}" for name, solid in near
                     if solid is not parts["spring"] and _touching(parts["spring"], solid)]
            others = [(name, solid) for name, solid in near if solid is not parts["pin"]]
            said += [f"the nose leg's steering pin touches {name}" for name, solid in others
                     if _touching(parts["pin"], solid)]
            said += [f"the nose leg's {own} touches {name}" for own in ("upper seat", "lower seat", "clamp", "arm")
                     for name, solid in around if _touching(parts[own], solid)]
    return list(dict.fromkeys(said))

