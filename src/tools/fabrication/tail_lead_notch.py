"""The notch in a flat tail's root rib for its servo's lead (SI, the rib's own x and y; ruling of 2026-12-29).

The lead comes along the boom's lower flank, passes under the root rib's lower edge, where the boom has curved away
from the rib, and rises into a notch of LEAD_HOLE_M across, cut from that edge up to where the lead's hole used to be
and round at the top (`tail_joint._lead_hole` places it). A hole there could not be reached: the rib's inner face lies
against the boom round it (0.005 to 0.24 mm off it on g1).

The lead is three 26 AWG wires side by side, a flat cable LEAD_WIRES x LEAD_WIRE_OD_M across and LEAD_WIRE_OD_M thick:
it passes the notch's width, and under the rib it needs that thickness between the boom and the rib's outer face
(`room_m`, `check_room`)."""

import math
from typing import Final, Optional

import build123d as bd

from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import Hole, rect_face
from src.tools.fabrication.surface_holes import LEAD_HOLE_M
from src.tools.fabrication.tubes import FIT_EPS_M, MIN_WEB_M, KitUnavailable
from src.units import MM_PER_M

LEAD_WIRE_OD_M: Final[float] = 0.0013  # one wire of the lead, over its insulation (LEAD_WIRE_BASIS)
LEAD_WIRES: Final[int] = 3  # signal, plus and minus
LEAD_WIRE_BASIS: Final[str] = (
    "SDS Hobby, 26 AWG servo extension flat cable (sdshobby.com, product p1773, page (c) 2019, read 2026-12-29): "
    "'Outer Diameter of Cable: 1.3mm', 30 strands of 0.08 mm. The thicker of the two figures found; TE Connectivity's "
    "26 AWG hook-up wire (2816933002) is 0.81 mm")
SIDE_M: Final[float] = 1e-6  # beside the notch's wall, to read the rib's edge there
SAMPLES: Final[int] = 11  # across the notch's top, to read the wood above it
RADIUS_EPS_M: Final[float] = 1e-6  # an arc of the outline this close to the notch's radius is its top


def up_sign(part: KitPart) -> float:
    """+1 where the part's own +y points up in the aircraft, -1 where it points down."""
    way = (part.location * bd.Location((0.0, 1.0, 0.0))).position - part.location.position
    return 1.0 if way.Z > 0.0 else -1.0


def _column(face: bd.Face, x_m: float) -> Optional[bd.BoundBox]:
    """The rib's wood in a hair-thin column at `x_m`: its lowest and highest points."""
    box = face.bounding_box()
    strip = rect_face(x_m - SIDE_M, box.min.Y - 1.0, x_m + SIDE_M, box.max.Y + 1.0)
    common = face.intersect(strip)
    pieces = common if isinstance(common, list) else ([] if common is None else [common])
    return bd.Compound(pieces).bounding_box() if pieces else None


def edge_y(face: bd.Face, x_m: float, up: float) -> Optional[float]:
    """The rib's lower edge at `x_m` (its own y)."""
    box = _column(face, x_m)
    return None if box is None else (box.min.Y if up > 0.0 else box.max.Y)


def wood_above_m(face: bd.Face, top: Hole, up: float) -> float:
    """The least wood between the notch's round top and the rib's upper edge, read across its width."""
    r, least = 0.5 * top.diameter_m, math.inf
    for k in range(SAMPLES):
        x = top.x_m - r + 2.0 * r * k / (SAMPLES - 1)
        box = _column(face, x)
        if box is None:
            return 0.0
        upper = box.max.Y if up > 0.0 else box.min.Y
        arc = top.y_m + up * math.sqrt(max(r**2 - (x - top.x_m) ** 2, 0.0))
        least = min(least, up * (upper - arc))
    return least


def notch_face(top: Hole, up: float, below_m: float) -> bd.Face:
    """The notch: `top`'s circle and a slot of its width from its middle down to `below_m` (the rib's own y, past its
    lower edge)."""
    r = 0.5 * top.diameter_m
    slot = rect_face(top.x_m - r, min(top.y_m, below_m), top.x_m + r, max(top.y_m, below_m))
    circle = bd.Face(bd.Wire.make_circle(r, bd.Plane(origin=(top.x_m, top.y_m, 0.0))))
    return slot.fuse(circle).clean().faces()[0]


def _beyond_m(face: bd.Face, up: float) -> float:
    box = face.bounding_box()
    return (box.min.Y - 0.002) if up > 0.0 else (box.max.Y + 0.002)


def cut_notch(part: KitPart, top: Hole) -> KitPart:
    """`part` (a root rib drilled with `top`, the old lead hole) with the notch cut from its lower edge up to `top`,
    refused in words where the notch would leave less than MIN_WEB_M of wood above it or beside another hole."""
    up, face = up_sign(part), part.outline
    above = wood_above_m(face, top, up)
    notch = notch_face(top, up, _beyond_m(face, up))
    pieces = face.cut(notch).faces()
    rest = [] if len(pieces) != 1 else pieces[0].inner_wires()
    near = min((notch.distance_to(wire) for wire in rest), default=math.inf)
    beside = [bd.Vector(top.x_m + side * (0.5 * top.diameter_m + MIN_WEB_M - FIT_EPS_M), top.y_m, 0.0)
              for side in (-1.0, 1.0)]  # wood ahead of it and behind it, as wide as the kit keeps
    near = near if len(pieces) == 1 and all(pieces[0].is_inside(at) for at in beside) else 0.0
    if len(pieces) != 1 or above < MIN_WEB_M - FIT_EPS_M or near < MIN_WEB_M - FIT_EPS_M:
        raise KitUnavailable(
            f"the root rib {part.label} has no room for the notch for its servo's lead, "
            f"{top.diameter_m * MM_PER_M:.0f} mm wide, {top.x_m * MM_PER_M:.1f} mm behind its leading edge: it would "
            f"leave {min(above, near) * MM_PER_M:.2f} mm of wood above it or beside a hole, less than the "
            f"{MIN_WEB_M * MM_PER_M:.0f} mm the kit keeps")
    return KitPart(part.label, part.family, pieces[0], part.location, part.quantity, part.openings)


def lead_notch(part: KitPart) -> Optional[Hole]:
    """The round top of the part's notch for a servo's lead, read from its outline (`cut_notch`); None without one."""
    for edge in part.outline.outer_wire().edges():
        if edge.geom_type == bd.GeomType.CIRCLE and abs(edge.radius - 0.5 * LEAD_HOLE_M) <= RADIUS_EPS_M:
            centre = edge.arc_center
            return Hole(centre.X, centre.Y, LEAD_HOLE_M)
    return None


def lead_notch_face(part: KitPart) -> Optional[bd.Face]:
    """The opening of the part's notch for a servo's lead, past its lower edge; None without one."""
    top = lead_notch(part)
    if top is None:
        return None
    up = up_sign(part)
    return notch_face(top, up, _beyond_m(part.outline, up))


def room_m(part: KitPart, top: Hole, boom_axis_m: tuple[float, float], boom_od_m: float, face_m: float,
           thickness_m: float) -> float:
    """At the rib's lower edge beside the notch (the rib as placed): across the rib, from the boom's surface to the
    rib's outer face, which is the room the lead has as it rises into the notch. `boom_axis_m`: the boom's axis (y, z);
    `face_m`: the rib's inner face from it."""
    up = up_sign(part)
    low = edge_y(part.outline, top.x_m - 0.5 * top.diameter_m - SIDE_M, up)
    if low is None:
        return 0.0
    at = (part.location * bd.Location((top.x_m, low, 0.0))).position
    radius, dz = 0.5 * boom_od_m, at.Z - boom_axis_m[1]
    surface = math.sqrt(radius**2 - dz**2) if abs(dz) < radius else 0.0
    return face_m + thickness_m - surface


def check_room(name: str, room: float) -> None:
    """Refuses a panel whose lead cannot reach its notch: its flat cable wider than the notch, or thicker than the room
    under the root rib (`room_m`)."""
    width = LEAD_WIRES * LEAD_WIRE_OD_M
    if width > LEAD_HOLE_M + FIT_EPS_M:
        raise KitUnavailable(f"the lead of the servo in {name} cannot pass the notch in {name}-01: its flat cable is "
                             f"{width * MM_PER_M:.1f} mm wide and the notch {LEAD_HOLE_M * MM_PER_M:.0f} mm")
    if room < LEAD_WIRE_OD_M - FIT_EPS_M:
        raise KitUnavailable(
            f"the lead of the servo in {name} cannot reach the notch in {name}-01: under the rib's lower edge there "
            f"is {room * MM_PER_M:.2f} mm between the boom and the rib's outer face, and the lead's flat cable is "
            f"{LEAD_WIRE_OD_M * MM_PER_M:.1f} mm thick. A deeper tail section at the root or a thinner boom would "
            "give it room")
