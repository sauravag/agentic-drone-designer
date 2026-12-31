"""One landing-gear description shared by sizing (mass), the fabrication kit (residual mass) and the JSBSim model
(contact points). Depends on the pod's shape only."""
from __future__ import annotations

import dataclasses
import functools
import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal, Mapping, Optional

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.clearances import BLUNT_FIREWALL_SHEETS
from src.tools.main_leaf import LINEAR_SHARE, MainLeaf, main_leaf, mains_kg, wheel_m
from src.tools.sizing.pod_shape import PodShape
from src.units import G0

GEAR_CLEARANCE_FRACTION: Final[float] = 0.25  # extra ground clearance, fraction of the larger radius
NOSE_GEAR_STATION: Final[float] = 0.12  # fraction of fuselage length
# A blunt nose (`PodShape.nose_length_m`): the leg stands behind the firewall, inside the pod (Task 13f, Fix 1). It
# slides and turns in two bushings of a block on the belly, screwed to the firewall's back face; the wire ends in a
# collar on that block, the spring stands on the collar and pushes up on a plate between the cheeks; the leg's stroke
# runs inside the coil. Under the pod stand only the wire and the wheel (`aero_cad.nose_gear`).
NOSE_SEAT_HALF_M: Final[float] = 0.025  # half the widest seat a coil stands on (`LegSpring.seat_m`): the room kept
NOSE_COIL_CLEAR_M: Final[float] = 0.005  # from the seats and coil to the firewall (past a pitot's hose end) and camera
NOSE_LEG_BEHIND_M: Final[float] = NOSE_SEAT_HALF_M + NOSE_COIL_CLEAR_M  # its axis, behind the firewall's back face
NOSE_WHEEL_DIAMETER_M: Final[float] = 0.040
NOSE_WHEEL_GAP_M: Final[float] = 0.005  # from the wheel to the propeller, the camera and anything else
NOSE_LEG_TRAVEL_M: Final[float] = 0.035  # how far the spring lets the leg slide up
NOSE_SPRING_ROOM_M: Final[float] = 0.062  # the longest spring that fits between its two seats
NOSE_SEATS_M: Final[tuple[float, float]] = (0.002, 0.003)  # the discs over and under the spring
NOSE_UNDER_POD_M: Final[float] = 0.0005  # from the pod's belly down to the upper one
NOSE_COLLAR_M: Final[float] = 0.006  # the collar at the wire's top, under the lower seat, soldered on; it holds the pin
NOSE_CRANK_M: Final[float] = 0.024  # under the pod, where the wire is led past the tyre (6 mm wire bent at 12 mm)
NOSE_LOWER_BLOCK_M: Final[float] = 0.030  # the block with both bushings, on the belly
NOSE_TOP_PLATE_M: Final[float] = 2.0 * DEFAULT_FABRICATION.sheet_for("plate").thickness_m  # two sheets glued
NOSE_INSIDE_M: Final[float] = (NOSE_LOWER_BLOCK_M + NOSE_COLLAR_M + sum(NOSE_SEATS_M) + NOSE_SPRING_ROOM_M
                               + NOSE_TOP_PLATE_M)  # inside the pod, from the belly's cover to the top's
NOSE_BELOW_M: Final[float] = NOSE_LEG_TRAVEL_M + NOSE_WHEEL_GAP_M + NOSE_CRANK_M + NOSE_WHEEL_DIAMETER_M  # under it
NOSE_CAMERA_BEHIND_M: Final[float] = NOSE_LEG_BEHIND_M + NOSE_SEAT_HALF_M + NOSE_COIL_CLEAR_M  # from the firewall
NOSE_LEG_BAY_M: Final[float] = NOSE_CAMERA_BEHIND_M - 0.014  # so much further back than with the spring under the pod
NOSE_TIP_GROUND_M: Final[float] = 0.010  # from the propeller's tip to the ground with the nose leg all the way in
NOSE_WHEEL_BASIS: Final[str] = (
    "stand-ins, 2026-12-24: a bought 40 mm wheel, 5 mm clear of everything, on a leg whose axis stands 28 mm behind "
    "the firewall (Task 13f: 5 mm between the widest seat and it); 35 mm of travel, 10 mm left under the propeller's "
    "tip at the end of it. No rule for the wheel of an "
    "aircraft of 3 to 4 kg was found; a larger one needs a taller gear")
MAIN_GEAR_AFT_OF_CG_CHORDS: Final[float] = 0.15
TIP_BACK_ANGLE_DEG: Final[float] = 15.0  # main gear aft of the CG by at least h_cg * tan(15 deg)
MAIN_GEAR_TRACK_FRACTION: Final[float] = 0.15  # of wingspan, each side (every launch but a runway's)
MIN_TRACK_FRACTION: Final[float] = 0.10  # the narrowest a runway aircraft's track may go, a side (the user, 13f)
OVERTURN_CG_HEIGHTS: Final[float] = 0.54  # the main wheels' line from the CG, in CG heights (Torenbeek, via Chai)
OVERTURN_DEG: Final[float] = math.degrees(math.atan(1.0 / OVERTURN_CG_HEIGHTS))  # 61.6
OVERTURN_BASIS: Final[str] = (
    "coordinator's ruling R3, 2026-12-26, on what was read: Chai, S. T. & Mason, W. H., 'Landing Gear Integration in "
    "Aircraft Conceptual Design', NASA CR-205551 (March 1997), ch. 3, section 3.3.2, pp. 18-20 (archive.aoe.vt.edu/"
    "mason/Mason_f/M96SC03.pdf, read 2026-12-26): the main wheels' line at least 0.54 times the CG's height from the "
    "CG at its foremost position (citing Torenbeek 1982), i.e. at most atan(1/0.54) = 61.6 deg, and a 63 deg maximum "
    "(citing Currey 1988, p. 38); the more critical governs, here 61.6. Torenbeek and Currey themselves were not read, "
    "and no read source gives a rough-field figure. psi = atan(h / d), d the CG's distance in plan from the line "
    "through the nose and a main wheel, h its height above the ground")
TAXI_TURN_SHARE: Final[float] = 0.3
TAXI_TURN_BASIS: Final[str] = (
    "stand-in, coordinator's ruling R3, 2026-12-26: at overturn angle psi the aircraft tips at cot(psi) g of side "
    "load; autonomous taxi turns are capped at 0.3 of it, an operating limit for the kit's notes, not a sourced figure")


def tipping_side_g(angle_deg: float) -> float:
    """The side load, in g, at which a gear of overturn angle `angle_deg` tips (TAXI_TURN_BASIS)."""
    return 1.0 / math.tan(math.radians(angle_deg))


def taxi_turn_g(angle_deg: float) -> float:
    """The side load, in g, autonomous taxi turns are held to (TAXI_TURN_BASIS)."""
    return TAXI_TURN_SHARE * tipping_side_g(angle_deg)


CG_ABOVE_AXIS_SHARE: Final[float] = 0.25
CG_HEIGHT_BASIS: Final[str] = (
    "the packed centre of gravity's height where the packing is known (`GearInputs.z_cg_m`, Task 13f fix round 1); "
    "else a stand-in, a quarter of the pod's height above its axis: the packed test designs put it 6 to 8 mm below "
    "the axis without the wing, which sits on top and raises it by about 10 mm, so on the safe side")
TRACK_CAP_BASIS: Final[str] = (
    "design choice, 2026-12-25 (Task 13f): the track is narrowed from today's 0.15 of the span a side, never widened "
    "past it. Where OVERTURN_DEG needs more, the gear keeps 0.15 and its overturn angle is reported as a fault; near "
    "the CG's limit the rule would ask for tracks of metres, which no leg can reach")
ROLL_CLEAR_DEG: Final[float] = 5.0
ROLL_CLEAR_BASIS: Final[str] = (
    "the same slides, 'Tip-over criteria - 2', item 16: the gear 'must also be long enough that the aircraft can roll "
    "a reasonable amount (approx. 5 deg) without striking any part of the aircraft on the ground'. The wing tip is "
    "taken on the pod's top, with no dihedral, rolled about the aircraft's middle line (on the safe side)")
ROTATION_ANGLE_DEG: Final[float] = 12.0  # runway take-off rotation the propeller must clear the ground at
PROP_TIP_CLEARANCE_FRACTION: Final[float] = 0.25  # propeller tip to ground, fraction of propeller radius
LEG_GIVE_M: Final[float] = 0.030
LEG_GIVE_BASIS: Final[str] = (
    "stand-in, 2026-12-24: how far the main wheels' legs, which the kit does not know, bend up in a firm landing. A "
    "runway aircraft whose mass is given has leaves (`main_leaf`, Task 13f): its gear's height is set at their "
    "standing sag (14 CFR 23.481(a)(2): the tail-down landing attitude is the lesser of the stall and the clearance; "
    "a tail-first touch past it is told to the user, `tail_contact.tail_touch_note`); their give limits the landing "
    "attitude only")
HEIGHT_STEP_M: Final[float] = 0.002  # the leaved gear's height is searched up in these steps, then halved
SETTLED_M: Final[float] = 1e-4
HIGHEST_M: Final[float] = 1.0
# `_leafed` is memoised on its exact inputs (Task 13i): the agent's explorer, sizing a 20 kg runway option over and over,
# called it 1126 times in 300 s with 560 distinct inputs (captured 2026-12-27); a mass spiral repeats a sizing's last ones.
# The key does not cover the module constants it reads (here, in `main_leaf`, `nose_leg_strength` and
# DEFAULT_FABRICATION): a test that patches one clears it (tests/conftest.py `_fresh_spar_choice_cache`).
LEAFED_CACHE_SIZE: Final[int] = 4096
GEAR_FRACTION: Final[Mapping[str, float]] = MappingProxyType(
    {"fixed_wing": 0.04, "quadplane_vtol": 0.015})  # of MTOW, by topology
NOSE_LEG_SHARE: Final[float] = 1.0 / 3.0
NOSE_LEG_SHARE_BASIS: Final[str] = (
    "stand-in, 2026-12-25: GEAR_FRACTION is one figure for three legs of one height, and no split by leg was found, so "
    "each takes a third. A kit with a blunt nose cuts its own nose leg and books its parts (`nose_extras`). Where the "
    "main legs are leaves (`main_leaf`), every leg is booked as what it is: the leaves, wheels and cross-beam, and "
    "the nose leg's own parts (`_nose_kg`)")
NOSE_MOVING_SHARE: Final[float] = 0.40
NOSE_STATIC_SHARE: Final[float] = 0.18
NOSE_SPRING_BASIS: Final[str] = (
    "stand-in, 2026-12-25: before the kit is packed, the nose leg's spring is the kit's rule at the shares of g1's "
    "closure of Task 13d (1.472 of 3.650 kg moving with the nose, 6.49 N of its weight on the nose wheel); the kit "
    "chooses its own on the packed aircraft")


@dataclass(frozen=True)
class GearContact:
    name: str
    x_m: float
    y_m: float
    z_m: float
    steerable: bool


@dataclass(frozen=True)
class GearGeometry:
    """`leg_height_m` is the contact depth below the fuselage axis (0 for none); `base_leg_height_m` the height the
    pre-clearance rule gave, so the mass scales with the leg relative to it."""
    kind: Literal["none", "tricycle"]
    contacts: tuple[GearContact, ...]
    leg_height_m: float
    base_leg_height_m: float = 0.0
    main_leaf: Optional[MainLeaf] = None  # a runway aircraft's main legs (`main_leaf`); None: LEG_GIVE_M's stand-in
    faults: tuple[str, ...] = ()  # what the leaved gear could not hold (`_leafed`), in words
    main_kg: Optional[float] = None  # the leaves, wheels and cross-beam (`main_leaf.mains_kg`)
    nose_kg: Optional[float] = None  # the nose leg's own parts (`_nose_kg`)

    @property
    def main_give_m(self) -> float:
        """How far the main wheels go up in the landing."""
        return LEG_GIVE_M if self.main_leaf is None else self.main_leaf.give_m


@dataclass(frozen=True)
class PropellerDisc:
    """The cruise propeller in structural axes: hub position and diameter."""
    x_m: float
    z_m: float
    diameter_m: float


@dataclass(frozen=True)
class GearInputs:
    launch: Literal["runway", "hand", "vertical"]
    pod: PodShape
    mean_chord_m: float
    wingspan_m: float
    x_cg_m: float
    propeller: PropellerDisc
    tail_point: Optional[tuple[float, float]] = None  # (x, z) of the tail's ground point (`tail_contact`); None: none
    mtow_kg: Optional[float] = None  # a runway aircraft's: its main legs become leaves (`main_leaf`); None: stand-ins
    z_cg_m: Optional[float] = None  # the packed centre of gravity's height; None: CG_HEIGHT_BASIS's stand-in


def blunt_firewall_back_m(pod: PodShape) -> float:
    """The back face of a blunt nose's firewall: BLUNT_FIREWALL_SHEETS sheets of the default bulkhead stock behind the
    nose's length (`nose_mount`)."""
    return pod.nose_length_m + BLUNT_FIREWALL_SHEETS * DEFAULT_FABRICATION.sheet_for("bulkhead").thickness_m


def nose_leg_x_m(pod: PodShape) -> float:
    """Where the nose wheel's leg stands."""
    if not pod.has_blunt_nose:
        return NOSE_GEAR_STATION * pod.length_m
    return blunt_firewall_back_m(pod) + NOSE_LEG_BEHIND_M


def _sprung_leg_height_m(inputs: GearInputs, x_main_m: float) -> float:
    """The leg that a blunt nose needs: long enough under the pod for its travel, its crank and its wheel (the spring is
    inside: NOSE_BELOW_M), and for the tip of a propeller in the nose to stay NOSE_TIP_GROUND_M off the ground with
    the nose leg all the way in and the
    main wheels, at `x_main_m`, standing; 0 for any other design."""
    pod, prop = inputs.pod, inputs.propeller
    if not pod.has_blunt_nose:
        return 0.0
    height: float = 0.5 * pod.height_m + NOSE_BELOW_M
    if prop.x_m > pod.nose_length_m:
        return height
    lever: float = (x_main_m - prop.x_m) / (x_main_m - nose_leg_x_m(pod))
    return max(height, 0.5 * prop.diameter_m - prop.z_m + NOSE_TIP_GROUND_M + NOSE_LEG_TRAVEL_M * lever)


def _rotation_leg_height_m(inputs: GearInputs, x_main_min_m: float) -> float:
    """Smallest leg height whose propeller tip clears the ground by PROP_TIP_CLEARANCE_FRACTION x radius with the
    aircraft rotated ROTATION_ANGLE_DEG about the main-gear contact."""
    radius: float = inputs.propeller.diameter_m / 2
    return _clearing_height_m(inputs, x_main_min_m, (inputs.propeller.x_m, inputs.propeller.z_m - radius),
                              PROP_TIP_CLEARANCE_FRACTION * radius)


def _tail_leg_height_m(inputs: GearInputs, x_main_min_m: float, give_m: float = LEG_GIVE_M) -> float:
    """Smallest leg height at which the tail's ground point (`tail_contact`: a runway aircraft's wear strip) does not
    touch ROTATION_ANGLE_DEG nose-up while the main legs bend by `give_m`. To just clear is enough: no rule for more
    was found. 0 without a tail point. (A pusher's propeller behind the boom's end was a point too, until Task 13g: a
    V-tail pusher has no wheels.)"""
    if inputs.tail_point is None:
        return 0.0
    x, z = inputs.tail_point
    return _clearing_height_m(inputs, x_main_min_m, (x, z - give_m), 0.0)


def _clearing_height_m(inputs: GearInputs, x_main_min_m: float, point: tuple[float, float], gap_m: float) -> float:
    """Smallest leg height that keeps `point` (x, z) `gap_m` off the ground at ROTATION_ANGLE_DEG. The main gear sits at
    max(x_main_min, x_cg + h tan(tip-back)); the clearance rises with h, so the answer is the smaller of the
    heights that satisfy each branch of that max."""
    x, z = point
    theta: float = math.radians(ROTATION_ANGLE_DEG)
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    tan_back: float = math.tan(math.radians(TIP_BACK_ANGLE_DEG))
    # clearance = (z + h) cos - (x - x_main) sin >= gap
    required: float = gap_m - z * cos_t
    fixed_main: float = (required + (x - x_main_min_m) * sin_t) / cos_t
    swung_main: float = (required + (x - inputs.x_cg_m) * sin_t) / (cos_t + tan_back * sin_t)
    return min(fixed_main, swung_main)


def overturn_deg(contacts: tuple[GearContact, ...], x_cg_m: float, height_m: float) -> float:
    """The lateral overturn angle (OVERTURN_BASIS) of a centre of gravity `height_m` above the ground."""
    nose = next(c for c in contacts if c.steerable)
    main = next(c for c in contacts if not c.steerable)
    along, aside = main.x_m - nose.x_m, abs(main.y_m)
    distance = (x_cg_m - nose.x_m) * aside / math.hypot(along, aside)
    return 90.0 if distance <= 0.0 else math.degrees(math.atan(height_m / distance))


def _overturn_track_m(x_nose_m: float, x_main_m: float, x_cg_m: float, height_m: float) -> Optional[float]:
    """The narrowest track a side whose overturn angle is OVERTURN_DEG; None when no track gets there."""
    least = height_m / math.tan(math.radians(OVERTURN_DEG))
    ahead = x_cg_m - x_nose_m
    if ahead <= least:
        return None
    return least * (x_main_m - x_nose_m) / math.sqrt(ahead**2 - least**2)


def _overturn_need_m(inputs: GearInputs, x_main_m: float, height_m: float) -> Optional[float]:
    """The narrowest track a side within OVERTURN_DEG; None when none as narrow as today's is (TRACK_CAP_BASIS)."""
    needed = _overturn_track_m(nose_leg_x_m(inputs.pod), x_main_m, inputs.x_cg_m, _cg_height_m(inputs, height_m))
    return None if needed is None or needed > MAIN_GEAR_TRACK_FRACTION * inputs.wingspan_m else needed


def _cg_height_m(inputs: GearInputs, height_m: float) -> float:
    """The centre of gravity above the ground (CG_HEIGHT_BASIS)."""
    above = CG_ABOVE_AXIS_SHARE * inputs.pod.height_m if inputs.z_cg_m is None else inputs.z_cg_m
    return height_m + above


def _track_m(inputs: GearInputs, x_main_m: float, height_m: float) -> float:
    """MAIN_GEAR_TRACK_FRACTION of the span a side; on a runway aircraft the narrowest within OVERTURN_DEG, not under
    MIN_TRACK_FRACTION, and today's where none as narrow is (TRACK_CAP_BASIS: the gear then says it overturns)."""
    if inputs.launch != "runway":
        return MAIN_GEAR_TRACK_FRACTION * inputs.wingspan_m
    needed = _overturn_need_m(inputs, x_main_m, height_m)
    if needed is None:
        return MAIN_GEAR_TRACK_FRACTION * inputs.wingspan_m
    return max(MIN_TRACK_FRACTION * inputs.wingspan_m, needed)


def tip_roll_deg(gear: GearGeometry, pod: PodShape, wingspan_m: float) -> float:
    """How far the aircraft rolls standing before a wing tip touches (ROLL_CLEAR_BASIS)."""
    return math.degrees(math.atan((gear.leg_height_m + 0.5 * pod.height_m) / (0.5 * wingspan_m)))


def has_wheels(launch: str) -> bool:
    """A hand-launched aircraft has none; every other has a nose wheel, which the controller steers."""
    return launch != "hand"


def nose_camera_on_wheels(launch: str, camera_outside: bool) -> bool:
    """Whether a flat pod's nose is blunt (`PodShape.nose_length_m`): its camera hangs outside under the nose, ahead of
    the nose leg and its steering servo, which only an aircraft on wheels has. A belly lander's flat pod is pointed (the
    owner's decision of 2026-12-31: a blunt nose, a nose leg and a steering servo belong to wheels only)."""
    return camera_outside and has_wheels(launch)


def landing_gear(inputs: GearInputs) -> GearGeometry:
    """The one landing-gear rule, in structural axes (x aft of nose, y right, z up; fuselage axis at z = 0).
    hand launch: no gear. Otherwise a tricycle whose leg is the tallest of: the ground clearance of the larger of
    the pod's height and the propeller (`base`), the level propeller clearance (vertical), or the clearance at
    the rotation angle (runway), of the propeller and of the tail; under a blunt nose also tall enough for the nose
    leg's spring and its travel."""
    if not has_wheels(inputs.launch):
        return GearGeometry("none", (), 0.0)
    radius: float = max(inputs.pod.height_m, inputs.propeller.diameter_m) / 2
    base: float = radius * (1 + GEAR_CLEARANCE_FRACTION)
    x_main_min: float = inputs.x_cg_m + MAIN_GEAR_AFT_OF_CG_CHORDS * inputs.mean_chord_m
    if inputs.launch == "runway" and inputs.mtow_kg is not None:
        return _leafed(inputs, base, x_main_min)
    return _tricycle(inputs, _needed_m(inputs, base, x_main_min, LEG_GIVE_M), x_main_min)


def _needed_m(inputs: GearInputs, base: float, x_main_min: float, give_m: float, sag_m: float = 0.0) -> float:
    """The least leg height with the main legs `give_m` down at the tail's check and `sag_m` at the rotation's. The
    leaved gear passes its standing sag for both (LEG_GIVE_BASIS); the stand-in gear LEG_GIVE_M at the tail."""
    prop = inputs.propeller
    if inputs.launch == "vertical":
        needed: float = (1 + PROP_TIP_CLEARANCE_FRACTION) * prop.diameter_m / 2 - prop.z_m
    else:
        needed = max(_rotation_leg_height_m(inputs, x_main_min) + sag_m,
                     _tail_leg_height_m(inputs, x_main_min, give_m))
    return max(base, needed, _sprung_leg_height_m(inputs, x_main_min))


def _tricycle(inputs: GearInputs, height: float, x_main_min: float) -> GearGeometry:
    """The tricycle with its legs `height` tall."""
    radius: float = max(inputs.pod.height_m, inputs.propeller.diameter_m) / 2
    aft: float = max(MAIN_GEAR_AFT_OF_CG_CHORDS * inputs.mean_chord_m,
                     height * math.tan(math.radians(TIP_BACK_ANGLE_DEG)))
    x_main: float = inputs.x_cg_m + aft
    track: float = _track_m(inputs, x_main, height)
    z: float = -height
    gear = GearGeometry("tricycle", (GearContact("NOSE", nose_leg_x_m(inputs.pod), 0.0, z, True),
                                     GearContact("LEFT_MAIN", x_main, -track, z, False),
                                     GearContact("RIGHT_MAIN", x_main, track, z, False)), height,
                        radius * (1 + GEAR_CLEARANCE_FRACTION))
    if inputs.launch != "runway" or _overturn_need_m(inputs, x_main, height) is not None:
        return gear
    angle = overturn_deg(gear.contacts, inputs.x_cg_m, _cg_height_m(inputs, height))
    return dataclasses.replace(gear, faults=(
        f"the gear overturns sideways: {angle:.1f} degrees at its {track * 1e3:.0f} mm track a side, over the "
        f"{OVERTURN_DEG:.0f} the rule allows (OVERTURN_BASIS)",))


@functools.lru_cache(maxsize=LEAFED_CACHE_SIZE)
def _leafed(inputs: GearInputs, base: float, x_main_min: float) -> GearGeometry:
    """The lowest gear whose own leaves (`main_leaf`) let every clearance hold: the leaves' standing sag sets the
    height it needs (LEG_GIVE_BASIS), their give must stay off the ground, and the height sets the leaves. Searched
    up from the least height in HEIGHT_STEP_M to HIGHEST_M, then
    halved to SETTLED_M. Where none holds, the one that comes nearest is given, with a fault. An overturning gear says
    so on its own (`_tricycle`). The nose leg, which no step of the search reads, is weighed on the gear given."""
    def tried(height: float) -> tuple[GearGeometry, float]:
        gear = _tricycle(inputs, height, x_main_min)
        leaf = _leaf(inputs, gear)
        if leaf is None:
            return gear, math.inf
        short = _needed_m(inputs, base, x_main_min, leaf.clear_sag_m, leaf.clear_sag_m) - height
        over = leaf.give_m - min(height - 0.5 * inputs.pod.height_m, LINEAR_SHARE * leaf.long_m)
        weighed = dataclasses.replace(gear, main_leaf=leaf, main_kg=mains_kg(leaf, inputs.mtow_kg, inputs.pod.width_m))
        return weighed, max(short, over)  # its own faults too
    low = _needed_m(inputs, base, x_main_min, 0.0, 0.0)
    nearest, height = tried(low), low
    if nearest[1] <= 0.0:
        return _with_nose(inputs, nearest[0])
    while height < HIGHEST_M:
        height += HEIGHT_STEP_M
        found = tried(height)
        if found[1] == math.inf:  # no leaf holds any more
            break
        if found[1] <= 0.0:
            below = height - HEIGHT_STEP_M
            while height - below > SETTLED_M:
                middle = 0.5 * (below + height)
                below, height = (middle, height) if tried(middle)[1] > 0.0 else (below, middle)
            return _with_nose(inputs, tried(height)[0])
        nearest = min(nearest, found, key=lambda one: one[1])
    gear, short = nearest
    if gear.main_leaf is None:
        return dataclasses.replace(gear, faults=(*gear.faults, "no leaf of the stock list holds the landing"))
    gear, leaf = _with_nose(inputs, gear), gear.main_leaf
    tail = _tail_leg_height_m(inputs, x_main_min, leaf.clear_sag_m)
    rotation = _rotation_leg_height_m(inputs, x_main_min) + leaf.clear_sag_m
    what = ("the tail, 12 degrees nose-up with the leaves sagging" if tail >= rotation
            else "the propeller at rotation with the leaves sagging")
    return dataclasses.replace(gear, faults=(*gear.faults,
        f"no main legs hold: the nearest gear, {gear.leg_height_m * 1e3:.0f} mm tall, is {short * 1e3:.0f} mm short "
        f"for {what} (give {leaf.give_m * 1e3:.0f} mm) at any height to {HIGHEST_M * 1e3:.0f} mm",))


def _with_nose(inputs: GearInputs, gear: GearGeometry) -> GearGeometry:
    """`gear` with its nose leg weighed (`_nose_kg`) where it has leaves; as it is where it has none."""
    return gear if gear.main_leaf is None else dataclasses.replace(gear, nose_kg=_nose_kg(inputs, gear))


def _leaf(inputs: GearInputs, gear: GearGeometry) -> Optional[MainLeaf]:
    """One side's leaf on `gear`: from the pod's lower corner to its axle, the wheel's static share on it, its give
    kept off the ground under the belly."""
    assert inputs.mtow_kg is not None
    pod, mass = inputs.pod, inputs.mtow_kg
    main = next(c for c in gear.contacts if not c.steerable)
    static = main_static_n(gear, mass, inputs.x_cg_m)
    below = gear.leg_height_m - 0.5 * pod.height_m
    return main_leaf(abs(main.y_m) - 0.5 * pod.width_m, below - 0.5 * wheel_m(mass)[0], mass, static, below,
                     pod.width_m)


def main_static_n(gear: GearGeometry, mtow_kg: float, x_cg_m: float) -> float:
    """What one main wheel carries standing."""
    nose = next(c for c in gear.contacts if c.steerable)
    main = next(c for c in gear.contacts if not c.steerable)
    return 0.5 * mtow_kg * G0 * (x_cg_m - nose.x_m) / (main.x_m - nose.x_m)


def _nose_kg(inputs: GearInputs, gear: GearGeometry) -> float:
    """The nose leg as it is: under a flat blunt nose the kit's parts (NOSE_SPRING_BASIS for its spring, its wire from
    the axle to the collar, its wheel, block, collar, plate and steering, `nose_leg_strength.nose_leg_kg`); under any
    other nose a plain music wire by the static rule of `gear_drag`, and its wheel."""
    from src.tools.fabrication import nose_leg_strength as strength  # it reads this module: imported here
    assert inputs.mtow_kg is not None
    mass, pod = inputs.mtow_kg, inputs.pod
    below = gear.leg_height_m - 0.5 * pod.height_m
    if cuts_nose_leg(pod):
        return strength.nose_leg_kg(NOSE_MOVING_SHARE * mass, NOSE_STATIC_SHARE * mass * G0, below, pod.width_m)
    from src.tools import gear_drag
    wire = gear_drag.nose_wire_m(mass * G0, below)
    return strength.STEEL_KG_M3 * math.pi / 4.0 * wire**2 * below + strength.NOSE_WHEEL_KG


def cuts_nose_leg(pod: PodShape) -> bool:
    """A flat pod's blunt nose: its kit cuts the nose leg and books it by its parts."""
    return not pod.is_round and pod.has_blunt_nose


NOSE_LEG_KEY: Final[str] = "nose_leg"


def gear_items(gear: GearGeometry, airframe_topology: str, mtow_kg: float, kit_cuts_nose: bool) -> dict[str, float]:
    """Sizing's gear items: under a nose whose kit cuts its leg, the main legs and the nose leg apart (NOSE_LEG_KEY),
    so that the kit's own nose leg can take its place (`kit_gear`); else one item."""
    if kit_cuts_nose and gear.main_kg is not None and gear.nose_kg is not None:
        return {"landing_gear": gear.main_kg, NOSE_LEG_KEY: gear.nose_kg}
    return {"landing_gear": gear_mass_kg(gear, airframe_topology, mtow_kg)}


def kit_gear(breakdown: dict[str, float]) -> dict[str, float]:
    """`breakdown` with its nose leg left to the kit that cuts it: its own item dropped, or, booked as one gear item,
    the main legs' share (NOSE_LEG_SHARE_BASIS)."""
    if NOSE_LEG_KEY in breakdown:
        return {key: mass for key, mass in breakdown.items() if key != NOSE_LEG_KEY}
    return {**breakdown, "landing_gear": (1.0 - NOSE_LEG_SHARE) * breakdown["landing_gear"]}


def gear_mass_kg(gear: GearGeometry, airframe_topology: str, mtow_kg: float, *, nose_leg_cut: bool = False) -> float:
    """Landing-gear mass: GEAR_FRACTION of MTOW for the airframe topology, scaled by the leg height over its base
    height (so a tractor's mass is unchanged and a taller leg weighs proportionally more); 0 without gear. The legs
    stand on one ground, so each is as tall as the gear. `nose_leg_cut`: the two main legs alone (NOSE_LEG_SHARE)."""
    if airframe_topology not in GEAR_FRACTION:
        raise ValueError(f"unknown airframe topology {airframe_topology!r}; expected one of {sorted(GEAR_FRACTION)}")
    if gear.kind == "none":
        return 0.0
    if gear.base_leg_height_m <= 0:
        raise ValueError(f"a {gear.kind!r} gear needs a positive base_leg_height_m, got {gear.base_leg_height_m}")
    share: float = 1.0 - NOSE_LEG_SHARE if nose_leg_cut else 1.0
    if gear.main_kg is not None:  # every leg as what it is (NOSE_LEG_SHARE_BASIS)
        return gear.main_kg + (0.0 if nose_leg_cut else (gear.nose_kg or 0.0))
    return share * GEAR_FRACTION[airframe_topology] * mtow_kg * gear.leg_height_m / gear.base_leg_height_m
