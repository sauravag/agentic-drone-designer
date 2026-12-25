"""The nose wheel's leg of a flat pod with a blunt nose (SI, aircraft frame): where it stands, what moves with it, and
what it must keep clear of.

Inside the pod, behind the firewall (Task 13f, Fix 1: the spring out of the stream). A steel wire slides up and turns
in two bushings of one nylon block that stands on the belly, screwed to the firewall's back face. The wire ends above
that block in a collar soldered on it; the collar carries the lower seat and the steering pin, and with the leg out it
rests on the block. The spring stands on the lower seat and pushes up on a disc under a plywood plate between the
cheeks (`fabrication.nose_mount`), which carries the push into them. Pushed in, the collar rises inside the coil: the
stroke needs no room above the plate. Under the pod stand only the wire and the wheel. The camera stands behind the
coil (`gear.NOSE_CAMERA_BEHIND_M`). `fabrication.nose_leg_parts` draws it all.

**Steering.** A servo beside the leg turns it, as the flight model has it (`jsbsim_exporter.NOSE_STEER_MAX_DEG`). Its
rod must not move up with the wire. So the steering arm sits in a slot of the block and only turns; a pin that hangs
from the collar slides through a hole in it and turns the wire with it, wherever the wire is. The servo stays in the
cowl; its rod goes through a hole in the firewall. A trailing
wheel left free to turn was the other way: it needs no servo, but at walking speed the rudder of an aircraft with its
propeller behind the tail has no stream to steer with.

Below the collar the wire is cranked past the tyre and back, so that the wheel runs under the wire's own line and the
drag of a landing does not turn it. The wheel can be steered all the way round, with the leg out or in, without touching
the camera or the propeller."""

from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PAYLOAD_NAME, PlacedComponent
from src.tools.fabrication.nose_leg_strength import ARM_M  # the arm's slot, from the lower block's foot
from src.schemas.fabrication import DEFAULT_FABRICATION as _FAB
from src.tools.gear import (NOSE_COLLAR_M, NOSE_CRANK_M, NOSE_LEG_TRAVEL_M, NOSE_LOWER_BLOCK_M, NOSE_SEATS_M,
                            NOSE_SPRING_ROOM_M, NOSE_TOP_PLATE_M, NOSE_WHEEL_DIAMETER_M, NOSE_WHEEL_GAP_M,
                            GearGeometry, nose_leg_x_m)
from src.tools.sizing.pod_shape import PodShape
from src.units import MM_PER_M

Point = tuple[float, float, float]
Box = tuple[Point, Point]
CRUISE_MOTOR_NAME: Final[str] = "cruise_motor"
CRUISE_ESC_NAME: Final[str] = "cruise_esc"
HOSE_END_M: Final[float] = 0.004  # behind the firewall, for the elbow of a pitot's hose
SERVO_NAME: Final[str] = "nose_servo"
PITOT_NAME: Final[str] = "pitot"
BLOCK_WIDTH_M: Final[float] = 0.030
LOWER_BLOCK_M: Final[float] = NOSE_LOWER_BLOCK_M  # a bushing at its foot, the arm's slot, a bushing at its top
BLOCK_AFT_M: Final[float] = 0.010  # the block reaches so far behind the wire's middle; forward, to the firewall
TOP_PLATE_M: Final[float] = NOSE_TOP_PLATE_M  # the plywood plate the spring pushes up on
BUSHING_MIDDLE_M: Final[float] = 0.00275  # half of 5 and 6 mm (`nose_leg_strength.BUSHINGS`)
BLOCK_BASIS: Final[str] = (
    "design choices, 2026-12-24 (Task 13f: one block, 30 mm high, from the firewall's back face to 10 mm behind the "
    "wire): a nylon block made for this leg, 30 mm wide, drilled for the wire. No bought part is behind it")
SEAT_M: Final[float] = 0.050  # across the widest discs a coil stands between (`LegSpring.seat_m`): the room kept
UPPER_SEAT_M, LOWER_SEAT_M = NOSE_SEATS_M
CRANK_REACH_M: Final[float] = 0.026  # from the wire's line to the outside of the thickest wire beside the tyre
WIRE_MOST_M: Final[float] = 0.007  # the thickest wire a leg can get (`nose_leg_strength`)
PROPELLER_HALF_DEPTH_M: Final[float] = 0.005  # stand-in: how far the blades reach ahead of and behind the hub's middle
SERVO_SIZE_M: Final[Point] = (0.0122, 0.0230, 0.0270)  # along the pod, across it, up
SERVO_KG: Final[float] = 0.009
SERVO_TORQUE_NM: Final[float] = 0.157
SERVO_BASIS: Final[str] = (
    "Tower Pro SG92R or one like it: 23 x 12.2 x 27 mm, 9 g, by a dealer's page (abra-electronics.com, a search "
    "excerpt of 2026-12-24; the maker's own page could not be read). Dealers give 2.5 kg cm at 4.8 V, one article "
    "1.6: the lower one counts. Its mass is booked on top of the 3 % for servos and small parts "
    "(`mass_model.SYSTEMS_FRACTION`), which was made for four to six servos")
SERVO_Y_M: Final[tuple[float, float]] = (0.0235, 0.0465)
SERVO_FOOT_M: Final[float] = 0.002  # its output stands this far above the arm
ESC_Y_M: Final[float] = 0.022  # its inner edge, left of the motor's box
ESC_Z_M: Final[float] = -0.008  # its middle


@dataclass(frozen=True)
class NoseLeg:
    """`foot_m`: the underside of the block, on the belly's cover; `front_m`: the firewall's back face; heights from the
    pod's axis, with the leg out."""

    x_m: float
    foot_m: float
    ground_z_m: float
    front_m: float
    travel_m: float = NOSE_LEG_TRAVEL_M

    @property
    def axle_z_m(self) -> float:
        return self.ground_z_m + 0.5 * NOSE_WHEEL_DIAMETER_M

    @property
    def collar_m(self) -> float:
        """The collar's underside with the leg out: on the block's top."""
        return self.foot_m + LOWER_BLOCK_M

    @property
    def bearings_z_m(self) -> tuple[float, float]:
        """The middles of the two bushings, in the foot and the top of the block."""
        return self.foot_m + BUSHING_MIDDLE_M, self.collar_m - BUSHING_MIDDLE_M

    @property
    def bearing_m(self) -> float:
        return self.bearings_z_m[1] - self.bearings_z_m[0]

    @property
    def top_m(self) -> float:
        """The top of the wire, the collar's, with the leg all the way in."""
        return self.collar_m + NOSE_COLLAR_M + self.travel_m

    @property
    def block_x_m(self) -> tuple[float, float]:
        """The block, along the pod: from the firewall's back face to BLOCK_AFT_M behind the wire."""
        return self.front_m, self.x_m + BLOCK_AFT_M

    def plate_m(self, free_m: float, preload_m: float) -> float:
        """The underside of the plate the spring pushes up on, for a spring `free_m` long fitted `preload_m` short."""
        return self.collar_m + NOSE_COLLAR_M + LOWER_SEAT_M + free_m - preload_m + UPPER_SEAT_M

    @property
    def most_plate_m(self) -> float:
        """The same for the longest spring the gear has room for."""
        return self.collar_m + NOSE_COLLAR_M + sum(NOSE_SEATS_M) + NOSE_SPRING_ROOM_M

    @property
    def wheel(self) -> Box:
        """The room the wheel takes, steered all the way round, from the leg's lowest place to its highest."""
        r = 0.5 * NOSE_WHEEL_DIAMETER_M
        return (self.x_m - r, -r, self.ground_z_m), (self.x_m + r, r, self.ground_z_m + 2.0 * r + self.travel_m)

    @property
    def upper(self) -> tuple[Box, ...]:
        """The wire's whole way, the longest spring with its seats, the plate it pushes on, the crank and the block."""
        half, wide, coil, aside = 0.5 * WIRE_MOST_M, 0.5 * BLOCK_WIDTH_M, 0.5 * SEAT_M, CRANK_REACH_M
        crank = ((self.x_m - aside, -aside, self.axle_z_m), (
            self.x_m + aside, aside, self.ground_z_m + NOSE_WHEEL_DIAMETER_M + NOSE_CRANK_M + self.travel_m))
        spring = ((self.x_m - coil, -coil, self.collar_m), (self.x_m + coil, coil, self.most_plate_m))
        back, aft = self.block_x_m
        return (((self.x_m - half, -half, self.axle_z_m), (self.x_m + half, half, self.top_m)), spring, crank,
                ((back, -wide, self.foot_m), (aft, wide, self.collar_m)))


def _block_foot_m(pod: PodShape) -> float:
    """The underside of the block: on the belly's cover, inside the pod."""
    return -pod.full_section.half_height_m + _FAB.fuselage_cover_thickness_m


def nose_leg(layout: AircraftLayout, gear: GearGeometry) -> Optional[NoseLeg]:
    """None without a blunt nose or without wheels."""
    pod = layout.pod
    if not pod.has_blunt_nose or gear.kind == "none":
        return None
    back = pod.nose_length_m + 2.0 * _FAB.sheet_for("bulkhead").thickness_m
    return NoseLeg(nose_leg_x_m(pod), _block_foot_m(pod), -gear.leg_height_m, back)


def nose_fittings(bom: SelectedBOM, layout: AircraftLayout) -> tuple[PlacedComponent, ...]:
    """What else stands in the cowl of a blunt nose, screwed to the firewall's front: the steering servo, and beside a
    motor in the nose its speed controller, in the air that passes the motor. None on any other pod."""
    pod = layout.pod
    if not pod.has_blunt_nose:
        return ()
    front, foot = pod.nose_length_m, _block_foot_m(pod)
    deep, wide, high = SERVO_SIZE_M
    up = foot + ARM_M[1] + SERVO_FOOT_M + 0.5 * high
    servo = PlacedComponent(SERVO_NAME, "box", SERVO_KG, SERVO_SIZE_M,
                            (front - 0.5 * deep, 0.5 * sum(SERVO_Y_M), up), False)
    esc = bom.cruise_esc
    if layout.propeller.is_pusher or esc is None:
        return (servo,)
    size = (esc.height_m, esc.width_m, esc.length_m)
    centre = (front - 0.5 * size[0], -ESC_Y_M - 0.5 * size[1], ESC_Z_M)
    return servo, PlacedComponent(CRUISE_ESC_NAME, "box", esc.mass_kg, size, centre, False)


def pitot_tube(components: Sequence[PlacedComponent], layout: AircraftLayout) -> Optional[Box]:
    """The tube that carries a pitot ahead of a blunt nose: from its probe through the cowl and a hole in the firewall.
    None where the pitot stands on the wing."""
    probe = next((c for c in components if c.name == PITOT_NAME), None)
    if probe is None or not layout.pod.has_blunt_nose or not layout.propeller.is_pusher:
        return None
    (_, y, z), half = probe.center_m, 0.5 * probe.size_m[1]
    back = layout.pod.nose_length_m + 2.0 * DEFAULT_FABRICATION.sheet_for("bulkhead").thickness_m + HOSE_END_M
    return (probe.x_min, y - half, z - half), (back, y + half, z + half)


def _gap_m(a: Box, b: Box) -> float:
    """The largest gap between two boxes along any axis; negative when they overlap."""
    return max(max(lo_b - hi_a, lo_a - hi_b) for lo_a, hi_a, lo_b, hi_b in zip(a[0], a[1], b[0], b[1]))


def _box(item: PlacedComponent) -> Box:
    x, y, z = ((c - 0.5 * s, c + 0.5 * s) for c, s in zip(item.center_m, item.size_m))
    return (x[0], y[0], z[0]), (x[1], y[1], z[1])


def _disc(layout: AircraftLayout) -> Box:
    prop, r = layout.propeller, 0.5 * layout.propeller.diameter_m
    return ((prop.x_m - PROPELLER_HALF_DEPTH_M, prop.y_m - r, prop.z_m - r),
            (prop.x_m + PROPELLER_HALF_DEPTH_M, prop.y_m + r, prop.z_m + r))


WORDS: Final[dict[str, str]] = {PAYLOAD_NAME: "camera", CRUISE_MOTOR_NAME: "motor", CRUISE_ESC_NAME: "speed controller",
                                SERVO_NAME: "steering servo", PITOT_NAME: "pitot tube"}


def leg_clashes(leg: NoseLeg, layout: AircraftLayout, components: Sequence[PlacedComponent]) -> tuple[str, ...]:
    """What the leg or its wheel comes too near to anywhere on its way, in words; none when all is clear. The wheel
    keeps `gear.NOSE_WHEEL_GAP_M`; the wire and its blocks only must not touch anything."""
    tube = pitot_tube(components, layout)
    others = [(WORDS.get(c.name, c.name), tube if c.name == PITOT_NAME and tube is not None else _box(c))
              for c in components]
    others += [("propeller", _disc(layout))] if not layout.propeller.is_pusher else []
    said = [f"the nose wheel comes within {max(_gap_m(leg.wheel, box), 0.0) * MM_PER_M:.0f} mm of the {name}"
            for name, box in others if _gap_m(leg.wheel, box) < NOSE_WHEEL_GAP_M - 1e-9]
    said += [f"the nose wheel's leg or its block stands in the {name}" for name, box in others
             if any(_gap_m(part, box) < -1e-9 for part in leg.upper)]
    return tuple(said)


def tip_ground_m(layout: AircraftLayout, gear: GearGeometry, leg: NoseLeg) -> tuple[float, float]:
    """From the tip of a propeller in the nose to the ground, standing: with the leg out, and all the way in, the main
    wheels as they are."""
    prop = layout.propeller
    out = gear.leg_height_m + prop.z_m - 0.5 * prop.diameter_m
    return out, out - _dip_m(prop.x_m, gear, leg)


def _dip_m(x_m: float, gear: GearGeometry, leg: NoseLeg) -> float:
    main = next(c.x_m for c in gear.contacts if not c.steerable)
    return leg.travel_m * (main - x_m) / (main - leg.x_m)


def camera_ground_m(camera: PlacedComponent, gear: GearGeometry, leg: NoseLeg) -> tuple[float, float]:
    """The same for the camera's underside, at its front."""
    out = gear.leg_height_m + camera.center_m[2] - 0.5 * camera.size_m[2]
    return out, out - _dip_m(camera.x_min, gear, leg)
