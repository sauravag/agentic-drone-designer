"""Half-formers for the laser-cut kit, and what every fuselage part shares: the frame its parts are built on and the
rules for openings (frame convention: see `kit.py`).

Half-formers `F-nnU` / `F-nnL`: the halves of the pod's section inside its cover, above and below the crutch, with two
tabs that drop into crutch slots (U and L tabs meet at z = 0), stringer notches and lightening holes. A former lies in
the yz plane and extrudes aft (local X -> y, local Y -> z, local Z -> +x), so its location X is the station and its
outline is the section there less the cover. A component cutting a half-former in two gives pieces `F-nnLa`, `F-nnLb`,
each held by its own tab.

In a flat-sided pod (`flat_box`) the former ahead of the wing's sleeve may have extra sheets glued to its front face,
`F-nnU2` and `F-nnU3`: its upper half again without the tabs, so the crutch keeps its slots. From there to the former
behind the pin the side plates stand where the pod's upper side stringers would run, so those formers have no notch for
them and the stringers stop at the wing box.

Every component whose box crosses a former, the crutch or a plate gets an opening (or a notch where it breaks
through the outline); openings, slots and notches keep a MIN_WEB_M web, and anything that would break a part
raises `KitUnavailable`. Slots are cut at the mating stock's nominal thickness; kerf is applied at
DXF export.
"""

import math
from dataclasses import dataclass
from typing import Callable, Final, NamedTuple, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.components import COMPONENT_GAP_M, PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import SEAT_M, steering_servo
from src.tools.aero_cad.servo_record import SG92R
from src.tools.aero_cad.placed import PAYLOAD_NAME
from src.tools.clearances import FORMER_TAB_INSET_M, FORMER_TAB_WIDTH_M, TAB_ROOM_M  # noqa: F401  (re-exported)
from src.tools.clearances import BLUNT_FIREWALL_SHEETS, PLAIN_FIREWALL_SHEETS
from src.tools.fabrication.kit import KitPart, Vec3
from src.tools.fabrication.rib_outline import (
    Hole,
    common,
    drill,
    lightening_holes,
    rect_face,
    shape_area,
    single_face,
)
from src.tools.fabrication.skin import FULL_TURN_DEG, section_face
from src.tools.fabrication.tubes import AREA_EPS_M2, FIT_EPS_M, MIN_WEB_M, KitUnavailable
from src.tools.gear import nose_leg_x_m
from src.tools.sizing.pod_shape import PodSection, PodShape

STRINGER_COUNT: Final[int] = 8
STRINGER_START_DEG: Final[float] = FULL_TURN_DEG / STRINGER_COUNT / 2.0  # none on the crutch plane
CRUTCH_TAIL_MARGIN_M: Final[float] = 0.010  # crutch runs this far past the last former's aft face
# (r/R, deg); on a flat pod the share of the half width and height
LIGHTENING_POLAR: Final[tuple[tuple[float, float], ...]] = ((0.50, 90.0), (0.62, 35.0), (0.62, 145.0))
REACH_FACTOR: Final[float] = 2.0  # half-plane cutters extend this many half sides
SIDE_STRINGERS: Final[tuple[int, int]] = (0, STRINGER_COUNT // 2 - 1)  # a flat pod's two on its sides, above the crutch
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
    """Wing-box side plate (right side; the left is its mirror). x runs from the forward socket former's front face (its
    foremost sheet's) to the pin former's aft face: the plate body spans the gap between the two, its tabs fill their
    slots. The last five fields are a flat pod's (`flat_box`); a round pod's plate keeps their defaults."""

    x_min_m: float
    x_max_m: float
    body_x_m: tuple[float, float]
    z_m: tuple[float, float]  # plate bottom, top
    tab_z_m: tuple[float, float]
    y_inner_m: float
    y_outer_m: float
    holes: "PlateHoles"  # in (x, z)
    fore_tab_z_m: Optional[tuple[float, float]] = None  # None: as `tab_z_m`
    tab_sheets: int = 1  # in the fore tab, the second on the plate's inner face
    former_sheets: int = 1  # in the forward socket former, the extra ones on its front face
    has_cover_sheet: bool = False  # a doubler of the cover ahead of the fore former (`cover_doublers`)
    keel_m: Optional[tuple[float, float]] = None  # (x, z): back to x the plate's lower edge is at z, below `z_m`'s

    @property
    def sheet_m(self) -> float:
        return self.y_outer_m - self.y_inner_m

    @property
    def lowest_z_m(self) -> float:
        return self.z_m[0] if self.keel_m is None else self.keel_m[1]

    def tab_at(self, is_fore: bool) -> tuple[float, float, float]:
        """(z0, z1, inner y) of the plate's fore or aft tab."""
        if not is_fore:
            return *self.tab_z_m, self.y_inner_m
        return *(self.fore_tab_z_m or self.tab_z_m), self.y_inner_m - (self.tab_sheets - 1) * self.sheet_m


def inner_section(layout: AircraftLayout, settings: FabricationSettings, x_m: float) -> PodSection:
    """The pod's section inside its covering."""
    return layout.pod.section_at(x_m).inset(settings.fuselage_cover_thickness_m)


def seating_faces(layout: AircraftLayout, settings: FabricationSettings,
                  x_m: float) -> tuple[tuple[float, PodSection], ...]:
    """D12: (station, section) of the faces that set the outline of the half-former at `x_m`: the smaller of its two
    (the front one on the nose taper, the aft one on the tail cone), so neither face reaches into the covering; both
    where the section does not change."""
    faces = [(x, inner_section(layout, settings, x)) for x in (x_m, x_m + settings.sheet_for("former").thickness_m)]
    least = min(section.half_width_m for _, section in faces)
    return tuple(face for face in faces if face[1].half_width_m == least)


@dataclass(frozen=True)
class Frame:
    """Everything the individual parts need, computed once."""

    layout: AircraftLayout
    settings: FabricationSettings
    components: tuple[PlacedComponent, ...]
    stations: tuple[float, ...]  # firewall first, then the half-formers
    mount: Mount
    crutch_t_m: float
    former_t_m: float
    bulkhead_t_m: float
    boom_crutch_end_m: Optional[float] = None  # where the crutch ends past a flat pod's boom mount (`boom_mounts`)

    def inner_section(self, x_m: float) -> PodSection:
        return inner_section(self.layout, self.settings, x_m)

    def former_section(self, x_m: float) -> PodSection:
        """A half-former's outline (`seating_faces`)."""
        return seating_faces(self.layout, self.settings, x_m)[0][1]

    def tab_half_width(self, x_m: float) -> float:
        """Half-width the tabs and crutch slots of the former at station x are inset from: the smaller of the former's
        front face and a web beyond its aft face, so a slot keeps MIN_WEB_M to the crutch edge on a steep cone."""
        return min(self.inner_section(x).half_width_m for x in (x_m, x_m + self.former_t_m + MIN_WEB_M))

    @property
    def former_stations(self) -> tuple[float, ...]:
        return self.stations[1:]

    @property
    def crutch_x(self) -> tuple[float, float]:
        end = self.stations[-1] + self.former_t_m + CRUTCH_TAIL_MARGIN_M
        sheets = BLUNT_FIREWALL_SHEETS if self.layout.pod.has_blunt_nose else PLAIN_FIREWALL_SHEETS
        boom, start = self.layout.tail_boom, self.stations[0] + sheets * self.bulkhead_t_m
        if self.layout.pod.has_blunt_nose:  # the cheeks lead past the camera (`nose_mount`)
            start = nose_crutch_start_m(self.layout.pod, self.components, start)
        if self.boom_crutch_end_m is not None:
            return start, self.boom_crutch_end_m
        return start, end if boom is None else min(end, boom.x_start_m)


def nose_crutch_start_m(pod: PodShape, components: Sequence[PlacedComponent], start_m: float) -> float:
    """Where the crutch starts on a blunt nose: half a gap behind a chin camera, and behind the nose leg's room (the
    spring's, SEAT_M across the wire) and the steering servo with its ears (task 17d, the controller's ruling of
    2026-12-30): drawn from the firewall it ran through the leg's spring, which no check saw."""
    servo = steering_servo(pod)
    room = max(nose_leg_x_m(pod) + 0.5 * SEAT_M, servo.x_max + SG92R.ear_m)
    return max([start_m, room + 0.5 * COMPONENT_GAP_M, *(c.x_max + 0.5 * COMPONENT_GAP_M for c in components
                                                          if c.name == PAYLOAD_NAME and not c.is_internal)])


# ------------------------------------------------------------------------------------- geometry ---
def _square_at(side_m: float, y_m: float, z_m: float, angle_deg: float) -> bd.Face:
    """Square of `side_m` centred at (`y_m`, `z_m`), turned by `angle_deg`."""
    half = side_m / 2.0
    return rect_face(-half, -half, half, half).moved(bd.Location((y_m, z_m, 0.0), (0.0, 0.0, angle_deg)))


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
def tab_span(half_width_m: float) -> tuple[float, float]:
    """y range (right side) of a former tab and its crutch slot."""
    outer = half_width_m - FORMER_TAB_INSET_M
    return outer - FORMER_TAB_WIDTH_M, outer


def _half_plane(section: PodSection, sign: int, half_t_m: float) -> bd.Face:
    reach = REACH_FACTOR * max(section.half_width_m, section.half_height_m)
    return rect_face(-reach, half_t_m, reach, reach) if sign == UP else rect_face(-reach, -reach, reach, -half_t_m)


def former_tabs(half_width_m: float, sign: int, half_t_m: float) -> list[bd.Face]:
    y0, y1 = tab_span(half_width_m)
    z0, z1 = sorted((0.0, sign * half_t_m))
    return [rect_face(y0, z0, y1, z1), rect_face(-y1, z0, -y0, z1)]


def stringer_points(section: PodSection, side_m: float) -> tuple[tuple[float, float, float], ...]:
    """(y, z, angle) of the eight stringers of `side_m` inside `section`, their outer faces on it: the four above the
    crutch from the +y side round to the -y side, then the four below it on round. Evenly round a circle; two on each
    side of a flat section, a quarter of its width or height either side of the middle."""
    if section.is_round:
        radius, pitch = section.half_width_m - side_m / 2.0, FULL_TURN_DEG / STRINGER_COUNT
        angles = [STRINGER_START_DEG + k * pitch for k in range(STRINGER_COUNT)]
        return tuple((radius * math.cos(math.radians(a)), radius * math.sin(math.radians(a)), a) for a in angles)
    side_y, top_z = section.half_width_m - side_m / 2.0, section.half_height_m - side_m / 2.0
    top_y, side_z = section.half_width_m / 2.0, section.half_height_m / 2.0
    above = ((side_y, side_z, 0.0), (top_y, top_z, 90.0), (-top_y, top_z, 90.0), (-side_y, side_z, 0.0))
    return (*above, *((-y, -z, angle) for y, z, angle in above))


def stringer_notches(section: PodSection, sign: int, side_m: float, has_side_ones: bool = True) -> list[bd.Face]:
    """The upper half's notches, mirrored for the lower half; `has_side_ones` False: only those in the top."""
    above = stringer_points(section, side_m)[:STRINGER_COUNT // 2]
    if not has_side_ones:
        above = tuple(point for k, point in enumerate(above) if k not in SIDE_STRINGERS)
    return [_square_at(side_m, y, sign * z, sign * angle) for y, z, angle in above]


def _former_opening(frame: Frame, c: PlacedComponent, sign: int) -> bd.Face:
    """A component's opening in a half-former. Under a part in a flat pod it ends right below the part's tray, which
    stands on the lower former and is glued to it (`slider_mounts`)."""
    opening = yz_opening(c)
    if sign == UP or not c.is_internal:
        return opening
    box, tray_m = opening.bounding_box(), frame.settings.sheet_for("plate").thickness_m
    foot = c.center_m[2] - 0.5 * c.size_m[2] - tray_m
    return rect_face(box.min.X, foot, box.max.X, box.max.Y)


def _former_cuts(frame: Frame, x_m: float, sign: int) -> list[Cut]:
    """(what, cutter) for every component and wing-box plate passing this half-former."""
    cuts = [(c.name, _former_opening(frame, c, sign)) for c in crossing(frame, x_m, x_m + frame.former_t_m)]
    return cuts + _plate_cuts(frame, x_m, sign)


def _plate_cuts(frame: Frame, x_m: float, sign: int) -> list[Cut]:
    """Wing-box plate section where the plate passes this upper former, or its tab slot where it ends in it."""
    m, x1 = frame.mount, x_m + frame.former_t_m
    if sign != UP or not (m.x_min_m < x1 and m.x_max_m > x_m):
        return []
    passes = m.body_x_m[0] < x1 and m.body_x_m[1] > x_m
    z0, z1, inner = (*m.z_m, m.y_inner_m) if passes else m.tab_at(is_fore=x1 <= m.body_x_m[0] + FIT_EPS_M)
    sides = ((inner, m.y_outer_m), (-m.y_outer_m, -inner))
    return [("wing-box plate", rect_face(y0, z0, y1, z1)) for y0, y1 in sides]


def lightening_centres(section: PodSection, sign: int, half_t_m: float) -> list[tuple[float, float]]:
    return [(f * section.half_width_m * math.cos(math.radians(a)),
             sign * (half_t_m + f * section.half_height_m * math.sin(math.radians(a)))) for f, a in LIGHTENING_POLAR]


def _held_by_a_tab(piece: bd.Face, tabs: Sequence[bd.Face]) -> bool:
    return any(abs(shape_area(common(piece, tab)) - tab.area) <= AREA_EPS_M2 for tab in tabs)


def _thin_run_m(offset_m: float, lo_m: float, hi_m: float, reach_m: float,
                extent_at: Callable[[float], float]) -> float:
    """Along an opening's side at `offset_m` from the axis (material beyond it, away from the opening) spanning
    [lo, hi]: how far the material between the side and the section's rim is present but under MIN_WEB_M wide. The
    section reaches `reach_m` on that side, and `extent_at(offset)` either way along it."""
    wide = offset_m + MIN_WEB_M
    if offset_m >= reach_m or wide <= 0.0:
        return 0.0  # no material beyond the side, or at least a web of it everywhere
    present, thin_from = extent_at(max(offset_m, 0.0)), extent_at(wide)  # 0 where the section does not reach
    runs = ((thin_from, present), (-present, -thin_from))
    return sum(max(0.0, min(hi_m, b) - max(lo_m, a)) for a, b in runs)


def notch_sliver_m(section: PodSection, box: tuple[float, float, float, float]) -> float:
    """D15: the longest run along a side of the rectangular opening `box` (x0, y0, x1, y1, local) over which the
    former between that side and its rim (`section`) is thinner than MIN_WEB_M (sides mirrored onto +offset)."""
    x0, y0, x1, y1 = box
    width, height = section.half_width_m, section.half_height_m
    return max(_thin_run_m(x1, y0, y1, width, section.half_height_at),
               _thin_run_m(-x0, y0, y1, width, section.half_height_at),
               _thin_run_m(y1, x0, x1, height, section.half_width_at),
               _thin_run_m(-y0, x0, x1, height, section.half_width_at))


def _check_slivers(section: PodSection, rim: bd.Face, cuts: Sequence[Cut], label: str) -> None:
    """A notch (an opening through the rim) must not leave a sliver thinner than MIN_WEB_M along the rim for more
    than SLIVER_MAX_RUN_M; closed holes keep their web by `cut_openings`."""
    for name, cut in cuts:
        if shape_area(cut.cut(rim)) <= AREA_EPS_M2:
            continue
        b = cut.bounding_box()
        if notch_sliver_m(section, (b.min.X, b.min.Y, b.max.X, b.max.Y)) > SLIVER_MAX_RUN_M:
            raise KitUnavailable(f"{label}: the opening for the {name} leaves a sliver of former thinner than "
                                 f"{WEB_TEXT} along the rim")


def _in_a_flat_wing_box(frame: Frame, x_m: float) -> bool:
    """The former at `x_m` stands where a flat pod's side plates take the upper side stringers' place."""
    m = frame.mount
    return m.x_min_m - FIT_EPS_M <= x_m < m.x_max_m


def _half_former(frame: Frame, index: int, x_m: float, sign: int, sheet: int = 1) -> list[KitPart]:
    """One half of former `index`, or with `sheet` over 1 one of its extra sheets, without tabs, at `x_m`."""
    label = f"F-{index:02d}{'U' if sign == UP else 'L'}{sheet if sheet > 1 else ''}"
    section, half_t = frame.former_section(x_m), frame.crutch_t_m / 2.0
    half_plane = _half_plane(section, sign, half_t)
    tabs = former_tabs(frame.tab_half_width(x_m), sign, half_t) if sheet == 1 else []
    rim = section_face(section)
    base = single_face(common(rim, half_plane), label)
    region = half_plane
    if tabs:
        base, region = single_face(base.fuse(*tabs).clean(), label), half_plane.fuse(*tabs)
    notches = stringer_notches(section, sign, frame.settings.stringer_side_m,
                                has_side_ones=sign != UP or not _in_a_flat_wing_box(frame, x_m))
    base = single_face(base.cut(*notches), label)
    cuts = _former_cuts(frame, x_m, sign)
    _check_slivers(section, rim, cuts, label)
    pieces = cut_openings(base, rim, cuts, region, tabs, label, "former")
    if tabs and not all(_held_by_a_tab(p, tabs) for p in pieces):
        names = ", ".join(sorted({name for name, _ in cuts}))
        raise KitUnavailable(f"{label}: the opening for the {names} cuts off a piece of the former with no tab")
    pieces.sort(key=lambda p: p.center().X)
    names = [label] if len(pieces) == 1 else [f"{label}{chr(ord('a') + i)}" for i in range(len(pieces))]
    centres = lightening_centres(section, sign, half_t)
    return [KitPart(name, "former", drill(piece, lightening_holes(piece, (), centres), name), station_location(x_m))
            for name, piece in zip(names, pieces)]


def half_formers(frame: Frame, only_at: Optional[Sequence[float]] = None) -> list[KitPart]:
    """Every half-former, or with `only_at` the upper halves of the formers at those stations alone; the forward socket
    former's extra sheets with it."""
    parts: list[KitPart] = []
    fore_x = frame.mount.body_x_m[0] - frame.former_t_m
    for i, x in enumerate(frame.former_stations, start=1):
        if only_at is not None and all(abs(x - station) > FIT_EPS_M for station in only_at):
            continue
        extra = range(2, frame.mount.former_sheets + 1) if abs(x - fore_x) <= FIT_EPS_M else ()
        parts += [part for k in extra for part in _half_former(frame, i, x - (k - 1) * frame.former_t_m, UP, k)]
        signs = (UP, DOWN) if only_at is None else (UP,)
        parts += [part for sign in signs for part in _half_former(frame, i, x, sign)]
    return parts
