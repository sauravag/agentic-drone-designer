"""Half-formers for the laser-cut kit, and what every fuselage part shares: the frame its parts are built on and the
rules for openings (frame convention: see `kit.py`).

Half-formers `F-nnU` / `F-nnL`: semi-discs of r(x) - cover above and below the crutch, with two tabs that drop
into crutch slots (U and L tabs meet at z = 0), stringer notches and lightening holes. A former lies in the yz
plane and extrudes aft (local X -> y, local Y -> z, local Z -> +x), so its location X is the station and its
outline radius is r(station) - cover. A component cutting a half-former in two gives pieces `F-nnLa`, `F-nnLb`,
each held by its own tab.

Every component whose box crosses a former, the crutch or a plate gets an opening (or a notch where it breaks
through the outline); openings, slots and notches keep a MIN_WEB_M web, and anything that would break a part
raises `KitUnavailable`. Slots are cut at the mating stock's nominal thickness; kerf is applied at
DXF export.
"""

import math
from dataclasses import dataclass
from typing import Final, NamedTuple, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.components import COMPONENT_GAP_M, PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout, fuselage_radius_at
from src.tools.fabrication.kit import KitPart, Vec3
from src.tools.fabrication.rib_outline import (
    Hole,
    circle_face,
    common,
    drill,
    lightening_holes,
    rect_face,
    shape_area,
    single_face,
)
from src.tools.fabrication.tubes import AREA_EPS_M2, MIN_WEB_M, KitUnavailable

STRINGER_COUNT: Final[int] = 8
FULL_TURN_DEG: Final[float] = 360.0
STRINGER_START_DEG: Final[float] = FULL_TURN_DEG / STRINGER_COUNT / 2.0  # none on the crutch plane
FORMER_TAB_WIDTH_M: Final[float] = 0.006
FORMER_TAB_INSET_M: Final[float] = 0.003  # tab outer edge inboard of the former rim / crutch edge
CRUTCH_TAIL_MARGIN_M: Final[float] = 0.010  # crutch runs this far past the last former's aft face
LIGHTENING_POLAR: Final[tuple[tuple[float, float], ...]] = ((0.50, 90.0), (0.62, 35.0), (0.62, 145.0))  # (r/R, deg)
REACH_FACTOR: Final[float] = 2.0  # half-plane cutters extend this many radii
UP: Final[int] = 1
DOWN: Final[int] = -1
WEB_TEXT: Final[str] = f"{MIN_WEB_M * 1e3:.0f} mm"
SLIVER_MAX_RUN_M: Final[float] = MIN_WEB_M  # D15: a sub-web band along the rim may run no further than this

Cut = tuple[str, bd.Face]  # (what passes through, cutter in the part's local XY)


class PlateHoles(NamedTuple):
    """A wing-box plate's holes in its local (x, z): the socket, the anti-rotation pin and the R36 wing bolt."""

    socket: Hole
    pin: Hole
    bolt: Hole


@dataclass(frozen=True)
class Mount:
    """Wing-box side plate (right side; the left is its mirror). x runs from the forward socket former's front face
    to the pin former's aft face: the plate body spans the gap between the two, its tabs fill their slots."""

    x_min_m: float
    x_max_m: float
    body_x_m: tuple[float, float]
    z_m: tuple[float, float]  # plate bottom, top
    tab_z_m: tuple[float, float]
    y_inner_m: float
    y_outer_m: float
    holes: "PlateHoles"  # in (x, z)


@dataclass(frozen=True)
class Frame:
    """Everything the individual parts need, computed once."""

    layout: AircraftLayout
    settings: FabricationSettings
    components: tuple[PlacedComponent, ...]
    stations: tuple[float, ...]  # firewall first, then the half-formers
    boom_mounts: tuple[float, ...]  # BM-1, BM-2 stations (empty without a tail boom)
    mount: Mount
    crutch_t_m: float
    former_t_m: float
    bulkhead_t_m: float

    def inner_radius(self, x_m: float) -> float:
        return fuselage_radius_at(self.layout, x_m) - self.settings.fuselage_cover_thickness_m

    def former_radius(self, x_m: float) -> float:
        """D12: a half-former's outline radius, at the smaller of its two faces (the aft face on the tail cone), so
        neither face reaches into the covering."""
        return min(self.inner_radius(x_m), self.inner_radius(x_m + self.former_t_m))

    def tab_radius(self, x_m: float) -> float:
        """Radius the tabs and crutch slots of the former at station x are inset from: the smaller of the former's
        front face and a web beyond its aft face, so a slot keeps MIN_WEB_M to the crutch edge on a steep cone."""
        return min(self.inner_radius(x_m), self.inner_radius(x_m + self.former_t_m + MIN_WEB_M))

    @property
    def former_stations(self) -> tuple[float, ...]:
        return self.stations[1:]

    @property
    def crutch_x(self) -> tuple[float, float]:
        end = self.stations[-1] + self.former_t_m + CRUTCH_TAIL_MARGIN_M
        boom = self.layout.tail_boom
        return self.stations[0] + 2.0 * self.bulkhead_t_m, end if boom is None else min(end, boom.x_start_m)


# ------------------------------------------------------------------------------------- geometry ---
def disc_face(radius_m: float, y_m: float = 0.0, z_m: float = 0.0) -> bd.Face:
    return circle_face(Hole(y_m, z_m, 2.0 * radius_m))


def _square_at(side_m: float, radius_m: float, angle_deg: float) -> bd.Face:
    """Square of `side_m` centred at `radius_m` along `angle_deg`, edges aligned with that radius."""
    half, rad = side_m / 2.0, math.radians(angle_deg)
    centre = (radius_m * math.cos(rad), radius_m * math.sin(rad), 0.0)
    return rect_face(-half, -half, half, half).moved(bd.Location(centre, (0.0, 0.0, angle_deg)))


def assert_web(result: bd.Shape, cut: bd.Face, voids: Sequence[bd.Face], region: Optional[bd.Face],
               message: str) -> None:
    """The band of MIN_WEB_M around `cut` (outside every void, inside `region` if given) must be all material."""
    ring = bd.offset(cut, amount=MIN_WEB_M).cut(*voids)
    if region is not None:
        ring = common(ring, region)
    if ring is not None and shape_area(ring.cut(result)) > AREA_EPS_M2:
        raise KitUnavailable(message)


def cut_openings(base: bd.Face, rim: bd.Face, cuts: Sequence[Cut], region: Optional[bd.Face],
                 protected: Sequence[bd.Face], label: str, part: str) -> list[bd.Face]:
    """Cut every opening from `base`; return the resulting pieces.

    An opening inside `rim` is a closed hole and must keep a MIN_WEB_M band of material (within `region`) all
    round. An opening breaking through `rim` is a notch. Every opening must stay MIN_WEB_M clear of each
    `protected` feature (tabs). Openings may merge with each other."""
    if not cuts:
        return [base]
    voids = [face for _, face in cuts]
    result = base.cut(*voids)
    for name, cut in cuts:
        message = f"{label}: the opening for the {name} leaves less than {WEB_TEXT} of the {part}"
        if any(shape_area(common(cut, bd.offset(p, amount=MIN_WEB_M))) > AREA_EPS_M2 for p in protected):
            raise KitUnavailable(message)
        if shape_area(cut.cut(rim)) <= AREA_EPS_M2:  # a closed hole; a notch through the rim needs only the tab check
            assert_web(result, cut, voids, region, message)
    return list(result.faces())


def plane_location(origin: Vec3, x_dir: Vec3, z_dir: Vec3) -> bd.Location:
    return bd.Location(bd.Plane(origin=origin, x_dir=x_dir, z_dir=z_dir))


def station_location(x_m: float) -> bd.Location:
    """yz-plane part at station x: local X -> y, local Y -> z, extruded aft (+x)."""
    return plane_location((x_m, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0))


def overlaps(c: PlacedComponent, axis: int, lo_m: float, hi_m: float, grow_m: float = 0.0) -> bool:
    """The component's box (grown by `grow_m` each side) overlaps [lo, hi] along aircraft axis 0/1/2."""
    half = c.size_m[axis] / 2.0 + grow_m
    return c.center_m[axis] - half < hi_m and c.center_m[axis] + half > lo_m


def crossing(frame: Frame, x0_m: float, x1_m: float) -> list[PlacedComponent]:
    """Components whose box, plus half the component gap, reaches into the slab x0..x1."""
    return [c for c in frame.components if overlaps(c, 0, x0_m, x1_m, COMPONENT_GAP_M / 2.0)]


def yz_opening(c: PlacedComponent) -> bd.Face:
    """yz bounding box grown by COMPONENT_GAP_M (half each side)."""
    _, ly, lz = c.size_m
    hy, hz = (ly + COMPONENT_GAP_M) / 2.0, (lz + COMPONENT_GAP_M) / 2.0
    return rect_face(c.center_m[1] - hy, c.center_m[2] - hz, c.center_m[1] + hy, c.center_m[2] + hz)


# ---------------------------------------------------------------------------------- half-formers ---
def tab_span(radius_m: float) -> tuple[float, float]:
    """y range (right side) of a former tab and its crutch slot."""
    outer = radius_m - FORMER_TAB_INSET_M
    return outer - FORMER_TAB_WIDTH_M, outer


def _half_plane(radius_m: float, sign: int, half_t_m: float) -> bd.Face:
    reach = REACH_FACTOR * radius_m
    return rect_face(-reach, half_t_m, reach, reach) if sign == UP else rect_face(-reach, -reach, reach, -half_t_m)


def former_tabs(radius_m: float, sign: int, half_t_m: float) -> list[bd.Face]:
    y0, y1 = tab_span(radius_m)
    z0, z1 = sorted((0.0, sign * half_t_m))
    return [rect_face(y0, z0, y1, z1), rect_face(-y1, z0, -y0, z1)]


def _stringer_notches(radius_m: float, sign: int, side_m: float) -> list[bd.Face]:
    pitch = FULL_TURN_DEG / STRINGER_COUNT
    angles = [STRINGER_START_DEG + k * pitch for k in range(STRINGER_COUNT // 2)]
    return [_square_at(side_m, radius_m - side_m / 2.0, sign * a) for a in angles]


def _former_cuts(frame: Frame, x_m: float, sign: int) -> list[Cut]:
    """(what, cutter) for every component and wing-box plate passing this half-former."""
    cuts = [(c.name, yz_opening(c)) for c in crossing(frame, x_m, x_m + frame.former_t_m)]
    return cuts + _plate_cuts(frame, x_m, sign)


def _plate_cuts(frame: Frame, x_m: float, sign: int) -> list[Cut]:
    """Wing-box plate section where the plate passes this upper former, or its tab slot where it ends in it."""
    m, x1 = frame.mount, x_m + frame.former_t_m
    if sign != UP or not (m.x_min_m < x1 and m.x_max_m > x_m):
        return []
    passes = m.body_x_m[0] < x1 and m.body_x_m[1] > x_m
    z0, z1 = m.z_m if passes else m.tab_z_m
    sides = ((m.y_inner_m, m.y_outer_m), (-m.y_outer_m, -m.y_inner_m))
    return [("wing-box plate", rect_face(y0, z0, y1, z1)) for y0, y1 in sides]


def _lightening_centres(radius_m: float, sign: int, half_t_m: float) -> list[tuple[float, float]]:
    return [(f * radius_m * math.cos(math.radians(a)), sign * (half_t_m + f * radius_m * math.sin(math.radians(a))))
            for f, a in LIGHTENING_POLAR]


def _held_by_a_tab(piece: bd.Face, tabs: Sequence[bd.Face]) -> bool:
    return any(abs(shape_area(common(piece, tab)) - tab.area) <= AREA_EPS_M2 for tab in tabs)


def _thin_run_m(offset_m: float, lo_m: float, hi_m: float, radius_m: float) -> float:
    """Along an opening's side at `offset_m` from the axis (material beyond it, away from the opening) spanning
    [lo, hi]: how far the material between the side and a rim of `radius_m` is present but under MIN_WEB_M wide."""
    wide = offset_m + MIN_WEB_M
    if offset_m >= radius_m or wide <= 0.0:
        return 0.0  # no material beyond the side, or at least a web of it everywhere
    present = radius_m if offset_m <= 0.0 else math.sqrt(radius_m**2 - offset_m**2)
    thin_from = 0.0 if wide >= radius_m else math.sqrt(radius_m**2 - wide**2)
    runs = ((thin_from, present), (-present, -thin_from))
    return sum(max(0.0, min(hi_m, b) - max(lo_m, a)) for a, b in runs)


def notch_sliver_m(radius_m: float, box: tuple[float, float, float, float]) -> float:
    """D15: the longest run along a side of the rectangular opening `box` (x0, y0, x1, y1, local) over which the
    former between that side and its rim of `radius_m` is thinner than MIN_WEB_M (sides mirrored onto +offset)."""
    x0, y0, x1, y1 = box
    sides = ((x1, y0, y1), (-x0, y0, y1), (y1, x0, x1), (-y0, x0, x1))
    return max(_thin_run_m(offset, lo, hi, radius_m) for offset, lo, hi in sides)


def _check_slivers(radius_m: float, rim: bd.Face, cuts: Sequence[Cut], label: str) -> None:
    """A notch (an opening through the rim) must not leave a sliver thinner than MIN_WEB_M along the rim for more
    than SLIVER_MAX_RUN_M; closed holes keep their web by `cut_openings`."""
    for name, cut in cuts:
        if shape_area(cut.cut(rim)) <= AREA_EPS_M2:
            continue
        b = cut.bounding_box()
        if notch_sliver_m(radius_m, (b.min.X, b.min.Y, b.max.X, b.max.Y)) > SLIVER_MAX_RUN_M:
            raise KitUnavailable(f"{label}: the opening for the {name} leaves a sliver of former thinner than "
                                 f"{WEB_TEXT} along the rim")


def _half_former(frame: Frame, index: int, x_m: float, sign: int) -> list[KitPart]:
    label = f"F-{index:02d}{'U' if sign == UP else 'L'}"
    radius, half_t = frame.former_radius(x_m), frame.crutch_t_m / 2.0
    half_plane, tabs = _half_plane(radius, sign, half_t), former_tabs(frame.tab_radius(x_m), sign, half_t)
    rim = disc_face(radius)
    base = single_face(single_face(common(rim, half_plane), label).fuse(*tabs).clean(), label)
    base = single_face(base.cut(*_stringer_notches(radius, sign, frame.settings.stringer_side_m)), label)
    cuts = _former_cuts(frame, x_m, sign)
    _check_slivers(radius, rim, cuts, label)
    pieces = cut_openings(base, rim, cuts, half_plane.fuse(*tabs), tabs, label, "former")
    if not all(_held_by_a_tab(p, tabs) for p in pieces):
        names = ", ".join(sorted({name for name, _ in cuts}))
        raise KitUnavailable(f"{label}: the opening for the {names} cuts off a piece of the former with no tab")
    pieces.sort(key=lambda p: p.center().X)
    names = [label] if len(pieces) == 1 else [f"{label}{chr(ord('a') + i)}" for i in range(len(pieces))]
    centres = _lightening_centres(radius, sign, half_t)
    return [KitPart(name, "former", drill(piece, lightening_holes(piece, (), centres), name), station_location(x_m))
            for name, piece in zip(names, pieces)]


def half_formers(frame: Frame) -> list[KitPart]:
    return [part for i, x in enumerate(frame.former_stations, start=1) for sign in (UP, DOWN)
            for part in _half_former(frame, i, x, sign)]
