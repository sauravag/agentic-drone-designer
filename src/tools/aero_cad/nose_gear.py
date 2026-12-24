"""The nose wheel's leg of a flat pod with a blunt nose (SI, aircraft frame): where it stands, and what it must keep
clear of.

The leg is bought, like the rest of the landing gear: a steel wire that turns in one or two nylon blocks screwed on the
firewall's front face, inside the foam cowl, and a small wheel. So it stands ahead of the camera and carries its load
into the firewall and the plywood behind it (`fabrication.nose_mount`). Behind the camera the only wood is a former
that the avionics cut open. Under a motor in the nose there is room for one block. Without one the wire runs up past
the pod's axis into a second block, which holds a long leg much better.

The wheel can be steered all the way round without touching the camera or the propeller: the landing gear is tall enough
for the propeller's tip to clear the top of the wheel (`gear.landing_gear`), and the camera hangs above it."""

from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.schemas.fabrication import DEFAULT_FUSELAGE_COVER_THICKNESS_M
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PAYLOAD_NAME, PlacedComponent
from src.tools.clearances import MIN_WEB_M
from src.tools.gear import (NOSE_WHEEL_DIAMETER_M, NOSE_WHEEL_GAP_M, NOSE_WIRE_DIAMETER_M, GearGeometry,
                            nose_leg_x_m)
from src.units import MM_PER_M

Box = tuple[tuple[float, float, float], tuple[float, float, float]]
CRUISE_MOTOR_NAME: Final[str] = "cruise_motor"
BLOCK_HEIGHT_M: Final[float] = 0.030
BLOCK_WIDTH_M: Final[float] = 0.030
BLOCK_BASIS: Final[str] = (
    "stand-in, 2026-12-24: room for a bought nylon nose gear block for a 4 mm wire, 30 mm wide and high and as deep as "
    "the wire's axis stands ahead of the firewall, plus half the wire and 4 mm. No maker's drawing is behind it")
PROPELLER_HALF_DEPTH_M: Final[float] = 0.005  # stand-in: how far the blades reach ahead of and behind the hub's middle


@dataclass(frozen=True)
class NoseLeg:
    """`blocks_z_m`: the middles of the blocks, the lowest first; `axle_z_m` and `ground_z_m` below the pod's axis."""

    x_m: float
    blocks_z_m: tuple[float, ...]
    ground_z_m: float
    front_m: float  # the firewall's front face

    @property
    def axle_z_m(self) -> float:
        return self.ground_z_m + 0.5 * NOSE_WHEEL_DIAMETER_M

    @property
    def bearing_m(self) -> float:
        """Between the two lines that hold the wire: the middles of the two blocks, else the ends of the one, less a
        tenth of it each."""
        if len(self.blocks_z_m) > 1:
            return self.blocks_z_m[-1] - self.blocks_z_m[0]
        return 0.8 * BLOCK_HEIGHT_M

    @property
    def wheel(self) -> Box:
        """The room the wheel sweeps when it is steered all the way round."""
        r = 0.5 * NOSE_WHEEL_DIAMETER_M
        return (self.x_m - r, -r, self.ground_z_m), (self.x_m + r, r, self.ground_z_m + 2.0 * r)

    @property
    def upper(self) -> tuple[Box, ...]:
        """The wire down to the axle and the blocks."""
        half, low, high = 0.5 * NOSE_WIRE_DIAMETER_M, self.axle_z_m, max(self.blocks_z_m) + 0.5 * BLOCK_HEIGHT_M
        ahead = 2.0 * self.x_m - self.front_m
        return (((self.x_m - half, -half, low), (self.x_m + half, half, high)),
                *(((ahead, -0.5 * BLOCK_WIDTH_M, z - 0.5 * BLOCK_HEIGHT_M),
                   (self.front_m, 0.5 * BLOCK_WIDTH_M, z + 0.5 * BLOCK_HEIGHT_M)) for z in self.blocks_z_m))


def nose_leg(layout: AircraftLayout, gear: GearGeometry) -> Optional[NoseLeg]:
    """None without a blunt nose or without wheels."""
    pod = layout.pod
    if not pod.has_blunt_nose or gear.kind == "none":
        return None
    foot = -pod.full_section.half_height_m + DEFAULT_FUSELAGE_COVER_THICKNESS_M + MIN_WEB_M + 0.5 * BLOCK_HEIGHT_M
    has_motor = not layout.propeller.is_pusher
    return NoseLeg(nose_leg_x_m(pod), (foot,) if has_motor else (foot, -foot), -gear.leg_height_m,
                   pod.nose_radius_m)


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


def leg_clashes(leg: NoseLeg, layout: AircraftLayout, components: Sequence[PlacedComponent]) -> tuple[str, ...]:
    """What the leg or its wheel comes too near to, in words; none when all is clear. The wheel keeps
    `gear.NOSE_WHEEL_GAP_M`; the wire and its blocks only must not touch anything."""
    others = [(name, _box(c)) for c in components for name in
              ({PAYLOAD_NAME: "camera", CRUISE_MOTOR_NAME: "motor"}.get(c.name, c.name),)]
    others += [("propeller", _disc(layout))] if not layout.propeller.is_pusher else []
    said = [f"the nose wheel comes within {max(_gap_m(leg.wheel, box), 0.0) * MM_PER_M:.0f} mm of the {name}"
            for name, box in others if _gap_m(leg.wheel, box) < NOSE_WHEEL_GAP_M - 1e-9]
    said += [f"the nose wheel's leg or its block stands in the {name}" for name, box in others
             if any(_gap_m(part, box) < -1e-9 for part in leg.upper)]
    return tuple(said)
