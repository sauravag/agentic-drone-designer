"""How to make and fit the nose wheel's leg, step by step, for the build sheet. Every size is the one that the leg is
drawn and checked with (`nose_leg_parts`, `nose_leg_strength`)."""

import math

from src.tools.aero_cad.nose_gear import (ARM_M, BLOCK_WIDTH_M, LOWER_BLOCK_M, LOWER_SEAT_M, ROD_LONG_M,
                                          UPPER_SEAT_M, NoseLeg)
from src.tools.fabrication import nose_leg_parts as parts
from src.tools.fabrication import nose_leg_strength as strength
from src.tools.fabrication.nose_leg_strength import LegSpring
from src.tools.fabrication.nose_plate import LABELS as PLATE
from src.tools.gear import NOSE_COLLAR_M
from src.units import MM_PER_M


def _mm(length_m: float, digits: int = 0) -> str:
    return f"{length_m * MM_PER_M:.{digits}f}"


def _wire(leg: NoseLeg, wire_m: float) -> str:
    bend, beside = strength.bend_radius_m(wire_m), strength.wheel_beside_m(wire_m)
    turned = math.degrees(math.acos(1.0 - beside / (2.0 * bend)))
    return (f"(1) Bend it from {_mm(wire_m)} mm music wire (ASTM A228), cold, in a bender, never heated: by "
            f"hand it cannot be bent so tight. Every bend goes round an inside radius of "
            f"{_mm(bend - 0.5 * wire_m, 1)} mm: straight for {_mm(leg.top_m - leg.travel_m - leg.foot_m)} mm and "
            f"more above the belly, then under it the crank, two bends of {turned:.0f} degrees that lead it "
            f"{_mm(beside)} mm aside on a height of {_mm(parts.crank_m(wire_m))} mm, down beside the wheel, and "
            f"square back through it as its axle, which ends {_mm(parts.AXLE_END_M, 1)} mm past the wheel's middle. "
            f"The axle stands {_mm(leg.top_m - leg.travel_m - leg.axle_z_m)} mm below the wire's upper end. The "
            "middle of the wheel has to run within 1 mm of the wire's own line, or a landing turns it: put a 1 mm "
            "washer between the wheel and the bend and a collar on its other side")


def _block(leg: NoseLeg, wire_m: float) -> str:
    back, aft = leg.block_x_m
    bushing = strength.BUSHINGS[wire_m]
    cut = ("" if not parts.is_flange_cut(wire_m) else
           " Cut both bushings' flanges off flush with the notch, or the steering pin runs into them.")
    return (f"(2) Cut a nylon block {_mm(BLOCK_WIDTH_M)} mm wide, {_mm(aft - back)} mm deep and {_mm(LOWER_BLOCK_M)} mm "
            f"high. Drill it right through {_mm(2.0 * parts.CLEAR_M)} mm wider than the wire: it must touch nothing "
            f"but its two bushings, igus {bushing.name} of iglidur G. Drill and ream its foot and its top to "
            f"{_mm(bushing.across_m)} mm (H7), {_mm(bushing.long_m)} mm deep, with a recess for the flange, about "
            f"{_mm(bushing.flange_m)} mm across and {_mm(strength.FLANGE_M)} mm deep (measure it), and press the "
            f"bushings in flush. Its wire hole stands {_mm(leg.x_m - back)} mm from its front face. Give it a slot "
            f"for the arm from behind, {_mm(2.0 * parts.SLOT_M[1])} mm wide, {_mm(ARM_M[0])} to {_mm(ARM_M[1])} mm "
            f"above its foot, and in its front a notch {_mm(2.0 * parts.NOTCH_M[1])} mm wide, cut to "
            f"{_mm(parts.NOTCH_M[0], 1)} mm ahead of the wire's middle and no nearer, for the pin over its "
            f"whole height.{cut} Drill a hole of {_mm(strength.BELLY_HOLE_M)} mm through the belly under the wire, "
            "for the wire and the swinging pin. Screw the block on the firewall's back face, standing on the belly, "
            "with two M3 screws and 12 mm washers on the firewall's front, "
            f"{_mm(parts.LEG_SCREW_Z_M, 1)} mm above its foot and {_mm(parts.LEG_SCREW_Y_M, 1)} mm either side of its "
            f"middle, {_mm(parts.LEG_SCREW_INTO_M)} mm into it, under the arm's pocket. At the arm's height cut the "
            "block away "
            f"ahead of the wire, from {_mm(-parts.POCKET_M[0][1])} to {_mm(-parts.POCKET_M[0][0])} mm ahead of it and "
            f"{_mm(-parts.POCKET_M[1][0])} mm to its left, and right through its right side, "
            f"{_mm(parts.POCKET_M[2][0])} to {_mm(parts.POCKET_M[2][1])} mm above its foot: the arm swings there and "
            "the steering rod comes in from the right")


def _plate(leg: NoseLeg, spring: LegSpring, wire_m: float) -> str:
    under = leg.plate_m(spring.free_m, strength.PRELOAD_M)
    return (f"(3) Glue {PLATE[0]} and {PLATE[1]} face to face, then glue them on edge to the firewall's back face and "
            f"to both sides of the pod, level, their underside {_mm(under - leg.foot_m)} mm above the block's foot. "
            f"Screw the upper seat under them, a disc {_mm(spring.seat_m, 1)} mm across and {_mm(UPPER_SEAT_M)} mm "
            f"thick with a hole of {_mm(wire_m + 2.0 * parts.CLEAR_M, 1)} mm for the wire, its middle over the wire, "
            "with two M3 x 8 countersunk screws, and glue the plywood ring "
            f"{strength.RING_PREFIX}1 under it")


def _spring(leg: NoseLeg, spring: LegSpring, wire_m: float) -> str:
    ring, bore, high = spring.ring_m
    return (f"(4) From below push the wire up through the belly's hole and the block, with the arm in its slot; slide "
            f"the block down to the crank, solder the steel collar flush on the wire's top (tin solder with 3.5 % "
            f"silver only, no silver brazing, whose heat takes the wire's temper; keep the heat off the nylon), and the "
            f"steering pin, {parts.PIN_M * 1e3:g} mm music wire "
            f"{_mm(parts.PIN_LENGTH_M, 1)} mm long, {_mm(parts.PIN_IN_CLAMP_M, 1)} mm of it in "
            f"the collar's nose, {_mm(strength.PIN_AT_M)} mm ahead of the wire's middle, hanging down. Put on the lower "
            f"seat, a disc {_mm(spring.seat_m, 1)} mm across and {_mm(LOWER_SEAT_M)} mm thick with a hole of "
            f"{_mm(wire_m + 2.0 * parts.FIT_M, 1)} mm, its ring {strength.RING_PREFIX}2 glued up ({_mm(ring, 1)} mm "
            f"across, {_mm(bore, 1)} inside, {_mm(high)} high); then the spring, its ends ground flat, wire "
            f"{_mm(spring.wire_m, 1)} mm, coil {_mm(spring.coil_m, 1)} mm from wire middle to wire middle, "
            f"{spring.turns:.1f} turns that give, {_mm(spring.free_m)} mm long, {spring.rate_n_m / 1e3:.1f} N/mm, "
            f"{_mm(leg.travel_m)} mm of travel, {spring.peak_n:.0f} N at the end of it: the two rings keep the coil in the "
            f"middle of its seats. Press it "
            f"{_mm(strength.PRELOAD_M)} mm, push the block up onto the belly and screw it on: the collar now rests "
            "on the block, the pin through the notch and the arm. Push the leg all the way in, "
            f"{_mm(leg.travel_m)} mm: the pin must still stand {_mm(parts.PIN_END_M)} mm under the arm")


def _steering() -> str:
    return ("(5) Look at the collar's solder and at the two centring rings before each flight. "
            "The steering servo hangs under NV-1 beside the leg, its output down, its shaft level with the wire: "
            "drill the two pilot holes up into NV-1 and NV-1b through the ears' holes, the servo held in NV-1's notch, "
            "before the belly's cover goes on; screw the ears up into NV-1 before the horn goes on (to change the "
            "servo, take the horn off first: its screw is on the shaft, from below), through the hatch in the belly "
            "under it, which the servo goes in and comes out by (the connection table says whether its own lead "
            "reaches the flight controller). Fit "
            "its arm pointing forward like the leg's, the rod's hole "
            f"{_mm(parts.ROD_AT_M)} mm from the middle of its shaft, and join the two holes with a 1.5 mm rod, "
            f"{_mm(ROD_LONG_M)} mm from the bend to the clevis's pin, straight across the pod: hook the rod's Z-bend "
            "into the arm's outer hole before the wire goes up into the block, and clip its clevis on the horn: the "
            "leg then turns as the servo does; to change the servo, unclip the rod's clevis from its horn through the "
            f"hatch (review-17d I1). Set the servo to {parts.STEER_DEG:.0f} degrees each way. How the spring is "
            "changed in the finished pod is not worked out: the kit has no hatch over the leg")


def leg_words(leg: NoseLeg, spring: LegSpring, wire_m: float, drag_share: float) -> str:
    risen, locks = strength.friction_rise(leg, drag_share)
    steps = (_wire(leg, wire_m), _block(leg, wire_m), _plate(leg, spring, wire_m), _spring(leg, spring, wire_m), _steering())
    return (f" The nose wheel's leg, inside the pod, {_mm(leg.x_m)} mm behind the front of the cowl. "
            f"{'. '.join(steps)}. Polish the wire where it slides with fine emery cloth, and grease it lightly. The "
            f"bushings' maker gives a friction of up to {strength.FRICTION}, and with that it is checked: it raises "
            f"the leg's peak push by {100.0 * (risen - 1.0):.0f} %. At {locks:.1f} the leg would lock: keep dirt out "
            "and change a worn bushing. Another spring, a stiffer, softer, shorter or loose one, breaks the camera's "
            "mount")
