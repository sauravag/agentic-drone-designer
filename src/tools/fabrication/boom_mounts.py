"""The two mounts that hold a flat pod's tail boom (SI; frame convention: see `kit.py`). A round pod's are
`fuselage_parts`'.

- `BM-2`: a bulkhead of the pod's full section, at that section's end. It is the pod's last former: one sheet, with the
  stringers' notches and lightening holes of one. The crutch runs through it on two fingers, in two notches open to the
  sides, so it goes on from behind and is glued to the crutch and all round to the cover.
- `BM-C1` to `BM-C4`: four rings glued on its front face, a 12 mm collar round the boom. The boom is glued in the collar
  and in `BM-2`, and nowhere else: this mount alone takes its twist and a motor's pull.
- `BM-1`: a bulkhead in the tail cone, where the cone first holds the boom. The boom slides through it unglued, so it
  takes only the push across.
- `BM-S1` to `BM-S4`: strips against its front face, flat on the inside of the cover on its four sides: more of the
  cover to glue to.

The crutch has a slot for the collar, open to the back. It starts WIRE_ROOM_M ahead of the boom's open end, so that the
wires that run through the boom can turn up or down out of it.

`boom_end` measures all of this as cut and checks it; `sizing.layouts.tail_boom_root_m` says where the boom starts."""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication.formers import (CRUTCH_TAIL_MARGIN_M, DOWN, UP, Frame, inner_section, lightening_centres,
                                           plane_location, station_location, stringer_notches)
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import Hole, circle_face, drill, lightening_holes, rect_face, single_face
from src.tools.fabrication.skin import section_face
from src.tools.fabrication.tubes import KitUnavailable, tail_boom_tube
from src.tools.sizing.layouts import BOOM_ROOT_AHEAD_M, tail_boom_root_m, tail_cone_mount_m
from src.units import MM_PER_M

CONE_MOUNT: Final[str] = "BM-1"
FULL_MOUNT: Final[str] = "BM-2"
RING_PREFIX: Final[str] = "BM-C"
STRIP_PREFIX: Final[str] = "BM-S"
FAMILY: Final[str] = "bulkhead"
RINGS: Final[int] = 4
RING_WIDTH_M: Final[float] = 0.006
STRIP_WIDTH_M: Final[float] = 0.008
WIRE_ROOM_M: Final[float] = 0.015
WIRE_HOLE_M: Final[float] = 0.006  # the widest hole for wires in the boom: the leads of two servos
SIZES_BASIS: Final[str] = (
    "design choices, 2026-12-24, held by the checks of `boom_end`: the 12 mm collar and the 8 mm strips are those of "
    "the "
    "study of the pod's ends (section 3), the rings 6 mm wide where a wider one would only weigh more; 15 mm ahead of "
    "the boom for its wires")
Span = tuple[float, float]


@dataclass(frozen=True)
class BoomPlaces:
    """Where a flat pod's mounts stand along it, front and back faces, and the hole they have for the boom."""

    root_m: float
    collar_m: Span
    full_m: Span
    cone_m: Span
    bore: Hole

    @property
    def collar_od_m(self) -> float:
        return self.bore.diameter_m + 2.0 * RING_WIDTH_M

    @property
    def crutch_end_m(self) -> float:
        return self.full_m[1] + CRUTCH_TAIL_MARGIN_M


def boom_places(layout: AircraftLayout, settings: FabricationSettings) -> Optional[BoomPlaces]:
    """None on a round pod or without a tail boom."""
    boom = layout.tail_boom
    if boom is None or layout.pod.is_round:
        return None
    t, root, cone = settings.sheet_for(FAMILY).thickness_m, tail_boom_root_m(layout.pod), tail_cone_mount_m(layout.pod)
    collar = root + BOOM_ROOT_AHEAD_M, root + BOOM_ROOT_AHEAD_M + RINGS * t
    od_m = tail_boom_tube(boom, settings).od_m
    return BoomPlaces(root, collar, (collar[1], collar[1] + t), (cone + t, cone + 2.0 * t),
                      Hole(boom.y_m, boom.z_m, od_m + settings.fit_clearance_m))


def _slot_half_m(at: BoomPlaces, settings: FabricationSettings) -> float:
    """Half the width of the crutch's slot: the collar drops into it."""
    return 0.5 * at.collar_od_m + settings.fit_clearance_m


def crutch_slot(frame: Frame) -> list[bd.Face]:
    """The crutch's slot for the boom, open to the back (aircraft x, y); none without these mounts."""
    at = boom_places(frame.layout, frame.settings)
    if at is None:
        return []
    half, rail = _slot_half_m(at, frame.settings), frame.settings.crutch_rail_min_m
    left_m = frame.inner_section(at.crutch_end_m).half_width_m - half
    if left_m < rail:
        raise KitUnavailable(f"C-1: beside the tail boom's collar the crutch is only {left_m * MM_PER_M:.1f} mm wide",
                             grows="width")
    return [rect_face(at.root_m - WIRE_ROOM_M, at.bore.x_m - half, at.crutch_end_m + rail, at.bore.x_m + half)]


# ------------------------------------------------------------------------------------------------- the parts ---
def _full_mount(frame: Frame, at: BoomPlaces) -> KitPart:
    section, half_t = frame.inner_section(at.full_m[0]), 0.5 * frame.crutch_t_m
    past, half = section.half_width_m + frame.crutch_t_m, _slot_half_m(at, frame.settings)
    cuts = [rect_face(min(s * half, s * past), -half_t, max(s * half, s * past), half_t) for s in (UP, DOWN)]
    cuts += [notch for s in (UP, DOWN) for notch in stringer_notches(section, s, frame.settings.stringer_side_m)]
    face = single_face(section_face(section).cut(*cuts), FULL_MOUNT)
    collar = Hole(at.bore.x_m, at.bore.y_m, at.collar_od_m)
    centres = [centre for s in (UP, DOWN) for centre in lightening_centres(section, s, half_t)]
    holes = lightening_holes(face, (collar,), centres)
    return KitPart(FULL_MOUNT, FAMILY, drill(face, (at.bore, *holes), FULL_MOUNT), station_location(at.full_m[0]))


def _rings(at: BoomPlaces, sheet_m: float) -> list[KitPart]:
    ring = drill(circle_face(Hole(at.bore.x_m, at.bore.y_m, at.collar_od_m)), (at.bore,), RING_PREFIX)
    return [KitPart(f"{RING_PREFIX}{k + 1}", FAMILY, ring, station_location(at.collar_m[0] + k * sheet_m))
            for k in range(RINGS)]


def cone_rim_m(layout: AircraftLayout, at: BoomPlaces, settings: FabricationSettings) -> float:
    """The wood that a hole for the boom leaves of the cone's mount at its thinnest; under MIN_WEB_M the boom is too
    fat."""
    section = inner_section(layout, settings, at.cone_m[1])
    middle_m = min(section.half_width_m - abs(at.bore.x_m), section.half_height_m - abs(at.bore.y_m))
    return middle_m - 0.5 * at.bore.diameter_m


def _cone_mount(layout: AircraftLayout, at: BoomPlaces, settings: FabricationSettings) -> KitPart:
    """The cone narrows aft, so the plate is as large as the section at its aft face."""
    section = inner_section(layout, settings, at.cone_m[1])
    if cone_rim_m(layout, at, settings) < MIN_WEB_M:
        lower = "height" if layout.pod.height_m <= layout.pod.width_m else "width"
        raise KitUnavailable(f"{CONE_MOUNT}: the tail cone is too thin for the {at.bore.diameter_m * MM_PER_M:.0f} mm "
                             "boom hole", grows=lower)
    return KitPart(CONE_MOUNT, FAMILY, drill(section_face(section), (at.bore,), CONE_MOUNT),
                   station_location(at.cone_m[0]))


def _strips(layout: AircraftLayout, at: BoomPlaces, settings: FabricationSettings) -> list[KitPart]:
    """Each lies on the cover along its slope, its back end against `BM-1`, as wide as the cover is flat there."""
    x1, t = at.cone_m[0], settings.sheet_for(FAMILY).thickness_m
    x0 = x1 - STRIP_WIDTH_M
    fore, aft = inner_section(layout, settings, x0), inner_section(layout, settings, x1)
    parts = []
    for n, (up, z0, z1, flat_m) in enumerate((
            ((0.0, 0.0, 1.0), fore.half_height_m, aft.half_height_m, aft.half_width_m - aft.corner_radius_m),
            ((0.0, 0.0, -1.0), fore.half_height_m, aft.half_height_m, aft.half_width_m - aft.corner_radius_m),
            ((0.0, 1.0, 0.0), fore.half_width_m, aft.half_width_m, aft.half_height_m - aft.corner_radius_m),
            ((0.0, -1.0, 0.0), fore.half_width_m, aft.half_width_m, aft.half_height_m - aft.corner_radius_m)), start=1):
        slope = math.atan2(z1 - z0, x1 - x0)
        along = math.cos(slope), math.sin(slope) * up[1], math.sin(slope) * up[2]
        out = -math.sin(slope), math.cos(slope) * up[1], math.cos(slope) * up[2]
        origin = x0 - t * out[0], z0 * up[1] - t * out[1], z0 * up[2] - t * out[2]
        outline = rect_face(0.0, -flat_m, math.hypot(x1 - x0, z1 - z0), flat_m)
        parts += [KitPart(f"{STRIP_PREFIX}{n}", FAMILY, outline, plane_location(origin, along, out))]
    return parts


def boom_mount_parts(frame: Frame) -> list[KitPart]:
    """Both mounts of a flat pod, with what is glued on them; nothing without a tail boom."""
    at = boom_places(frame.layout, frame.settings)
    if at is None:
        return []
    return [_cone_mount(frame.layout, at, frame.settings), *_strips(frame.layout, at, frame.settings),
            _full_mount(frame, at), *_rings(at, frame.bulkhead_t_m)]


def labelled(parts: Sequence[KitPart], prefix: str) -> list[KitPart]:
    """The parts whose label starts with `prefix`, in the order of their labels."""
    return sorted((p for p in parts if p.label.startswith(prefix)), key=lambda p: p.label)
