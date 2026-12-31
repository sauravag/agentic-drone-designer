"""The wing box's parts in a flat-sided pod (SI, plate-local x, z; frame convention: see `kit.py`).

The side plates stand against the pod's flat sides, their tops where the rounded corners begin. They are those of a
round pod (`fuselage_parts`) with these differences:
- Both formers that hold the plates' tabs stand on the pod's constant section, else `WingBoxOffSection`.
- The fore tab is two sheets thick: the plate's own and that of a second sheet on its inner face, `WM-RT` / `WM-LT`.
  That sheet is as deep as the plate from the fore former back to the sleeve, and one piece with the sleeve's boss,
  which goes up to a web under the cover: further in the rounded corner has come down less. The former in front may have
  extra sheets (`WingBox.former_sheets`), and the tab is as long as they are thick.
- The fore tab starts level with the bottom of the sleeve's hole, not 4 mm above the plate's lower edge.
- The wood the sleeve needs below it (`WingBox.wood_under_m`) is shared by plate and boss: a keel under the plate's
  front. Behind it the lower edge is straight, as low as any hole needs, so that a former can slide on from behind.
- Strips `WM-RC1`, `WM-LC1`, ... of plate stock (cleats) are glued in the corner of each plate and each former it meets,
  on the plate's inner face. They let the plate push on the former over its whole depth.
- The two stringers in the pod's upper sides stop at the box: the tubes and the plates are where they would run. Those
  in its lower sides stop at the plywood that leads the fore former's load into the cover (`cover_doublers`).
"""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Iterable, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication.formers import SIDE_STRINGERS, STRINGER_COUNT, Frame, Mount, plane_location
from src.tools.fabrication.kit import KitPart, LinearStock
from src.tools.fabrication.pin_holes import hole_tab_bottom_m
from src.tools.fabrication.rib_outline import Hole, drill, rect_face, single_face
from src.tools.fabrication.spar_insert_plan import CAUSE_RANK
from src.tools.fabrication.tubes import FIT_EPS_M, KitUnavailable, PodSide, SparPlan, StationRefusal, rollup_state
from src.tools.fabrication.wing_box_bosses import SOCKET_BOSS_WIDTH_M
from src.tools.sizing.pod_shape import PodSection, PodShape
from src.units import MM_PER_M

WING_BOX_OFF_SECTION_CAUSE: Final[str] = "wing_box_off_section"
FORE_SHEET_LABELS: Final[dict[int, str]] = {1: "WM-RT", -1: "WM-LT"}
CLEAT_PREFIXES: Final[dict[int, str]] = {1: "WM-RC", -1: "WM-LC"}
FORE_TAB_SHEETS: Final[int] = 2
CLEAT_LENGTH_M: Final[float] = 0.006
CLEAT_MIN_LENGTH_M: Final[float] = 0.003
CLEAT_BASIS: Final[str] = (
    "stand-in, 2026-12-23: strips as thick as the plates, 6 mm along the pod where there is room and no shorter than "
    "their own thickness; the checks measure them as cut (`flat_box_checks`)")
COVER_STRIP_M: Final[float] = CLEAT_LENGTH_M
COVER_STRIP_BASIS: Final[str] = (
    "stand-in, 2026-12-23: the plywood strips beside the two tabbed formers that lead their load into the cover are as "
    "wide as the plates' corner strips; the checks measure them as cut (`cover_doublers`)")
COVER_SHEET_M: Final[float] = 0.030  # the longer doubler ahead of the fore former (`cover_joint.SPOT_BASIS`)
SHORT_STEP_MM: Final[float] = 0.1  # a refusal rounds the height that is missing up to this
CREASE_M: Final[float] = 1e-5  # stringer pieces shorter than this are not cut


@dataclass(frozen=True)
class WingBox:
    """What the strength of a flat pod's wing box sets (`flat_wing_box.choose_box`). The defaults are for the searches
    that place the holes before any load is known."""

    former_sheets: int = 1  # in the forward socket former
    has_cover_sheet: bool = False  # ahead of the forward socket former (`cover_doublers`)
    wood_under_m: float = MIN_WEB_M + SOCKET_BOSS_WIDTH_M  # under the sleeve's hole, the plate's and the boss's added


class WingBoxOffSection(StationRefusal):
    """The wing box does not stand on the pod's constant section: its aft former ends at `aft_m`, the section at
    `section_end_m`. `cause` is WING_BOX_OFF_SECTION_CAUSE. A root tube refused for it alone would carry the wing in a
    longer pod, so it leads the refusals of tubes that are too weak (`tubes.refusal_rank`)."""

    cause: Final[str] = WING_BOX_OFF_SECTION_CAUSE
    grows: PodSide = "length"
    rank: Final[int] = max(CAUSE_RANK.values()) + 1

    def __init__(self, message: str, *, aft_m: float, section_end_m: float) -> None:
        super().__init__(message)
        self.aft_m, self.section_end_m = aft_m, section_end_m

    def with_message(self, message: str) -> "WingBoxOffSection":
        """The same refusal with a longer text (`tubes.all_refused`)."""
        return WingBoxOffSection(message, aft_m=self.aft_m, section_end_m=self.section_end_m)

    def __reduce__(self) -> tuple:  # copy and pickle: the keyword-only attributes are not in `args`
        return _rebuilt_off_section, (str(self), self.aft_m, self.section_end_m), rollup_state(self)


def _rebuilt_off_section(message: str, aft_m: float, section_end_m: float) -> WingBoxOffSection:
    return WingBoxOffSection(message, aft_m=aft_m, section_end_m=section_end_m)


def check_on_section(pod: PodShape, fore_m: float, aft_m: float) -> None:
    """Refuses a flat pod's wing box from `fore_m` to `aft_m`, with its cover strips, that reaches onto a taper."""
    start_m, end_m = pod.constant_section_m
    fore_m, aft_m = fore_m - COVER_STRIP_M, aft_m + COVER_STRIP_M
    if fore_m >= start_m - FIT_EPS_M and aft_m <= end_m + FIT_EPS_M:
        return
    raise WingBoxOffSection(
        f"the wing box with its cover strips, x = {fore_m * MM_PER_M:.0f} to {aft_m * MM_PER_M:.0f} mm, does not stand "
        f"on the pod's full section, x = {start_m * MM_PER_M:.0f} to {end_m * MM_PER_M:.0f} mm: its formers would be "
        "on a taper", aft_m=aft_m, section_end_m=end_m)


def _room(pod: PodShape, settings: FabricationSettings) -> PodSection:
    """What the wood of the box may fill: inside the cover and a web."""
    return pod.full_section.inset(settings.fuselage_cover_thickness_m + MIN_WEB_M)


def _hole_bottom_m(hole: Hole) -> float:
    return hole.y_m - 0.5 * hole.diameter_m


def _check_above_crutch(lowest_m: float, least_m: float, pod: PodShape, what: str,
                        refusal: type[KitUnavailable]) -> None:
    """The box's lowest edge must stay above `least_m`. A taller pod carries the tubes higher by half of its gain."""
    if lowest_m < least_m - FIT_EPS_M:
        short_mm = math.ceil(2.0 * (least_m - lowest_m) * MM_PER_M / SHORT_STEP_MM) * SHORT_STEP_MM
        raise refusal(f"{what} would reach down to the crutch: the pod is {pod.height_m * MM_PER_M:.1f} mm high and "
                      f"would have to be at least {short_mm:.1f} mm higher", grows="height")


def flat_mount(mount: Mount, boss_hole: Hole, box: WingBox, pod: PodShape, settings: FabricationSettings) -> Mount:
    """A round pod's `mount` as a flat pod builds it (module docstring). `boss_hole`: the sleeve's hole in the plane of
    the boss."""
    t_former, t_plate = settings.sheet_for("former").thickness_m, settings.sheet_for("plate").thickness_m
    crutch_top_m = 0.5 * settings.sheet_for("crutch").thickness_m
    x_min = mount.x_min_m - (box.former_sheets - 1) * t_former
    check_on_section(pod, x_min, mount.x_max_m)
    socket, pin, bolt = mount.holes
    bottom = hole_tab_bottom_m(pin, bolt, mount.z_m[0], t_plate)
    # the formers' own tabs stand in the crutch right under the plates and keep a web to the plates' openings
    _check_above_crutch(bottom, crutch_top_m + MIN_WEB_M, pod, "the wing-box plates", StationRefusal)
    # as deep as gives plate and boss together the wood asked for
    keel = min(bottom, 0.5 * (_hole_bottom_m(socket) + _hole_bottom_m(boss_hole) - box.wood_under_m))
    _check_above_crutch(keel, crutch_top_m + settings.fit_clearance_m, pod,
                        f"the {box.wood_under_m * MM_PER_M:.1f} mm of wood the wing-box plates and their bosses need "
                        "under the wing's sleeve", KitUnavailable)
    inset = mount.z_m[1] - mount.tab_z_m[1]
    return dataclasses.replace(
        mount, x_min_m=x_min, z_m=(bottom, mount.z_m[1]), tab_z_m=(bottom + inset, mount.tab_z_m[1]),
        fore_tab_z_m=(_hole_bottom_m(socket), mount.tab_z_m[1]), tab_sheets=FORE_TAB_SHEETS,
        former_sheets=box.former_sheets, has_cover_sheet=box.has_cover_sheet,
        keel_m=(socket.x_m + 0.5 * socket.diameter_m + SOCKET_BOSS_WIDTH_M, keel) if keel < bottom else None)


# --------------------------------------------------------------------------------------------- the parts ---
def plate_body(mount: Mount) -> bd.Face:
    """The side plate between its two tabs, its keel included."""
    body = rect_face(mount.body_x_m[0], mount.z_m[0], mount.body_x_m[1], mount.z_m[1])
    if mount.keel_m is None:
        return body
    x_end, z = mount.keel_m
    return single_face(body.fuse(rect_face(mount.body_x_m[0], z, x_end, mount.z_m[1])).clean(), "WM-R")


def boss_top_m(mount: Mount, pod: PodShape, settings: FabricationSettings) -> float:
    """The top of a sheet on the plate's inner face: a web under the cover where that sheet stands furthest out."""
    return _room(pod, settings).half_height_at(mount.y_inner_m)


def fore_sheet_outline(mount: Mount, boss_hole: Hole, pod: PodShape, settings: FabricationSettings) -> bd.Face:
    """`WM-RT` before drilling: the fore tab's second sheet and the sleeve's boss in one piece."""
    x0, half = mount.body_x_m[0], 0.5 * boss_hole.diameter_m + SOCKET_BOSS_WIDTH_M
    low, (tab_low, tab_high, _) = mount.lowest_z_m, mount.tab_at(is_fore=True)
    boss = rect_face(max(x0, boss_hole.x_m - half), low, boss_hole.x_m + half, boss_top_m(mount, pod, settings))
    sheet = rect_face(x0, low, boss_hole.x_m, mount.z_m[1])
    tab = rect_face(mount.x_min_m, tab_low, x0, tab_high)
    return single_face(boss.fuse(sheet, tab).clean(), FORE_SHEET_LABELS[1])


def on_inner_face(outline: bd.Face, label: str, side: int, face_y_m: float, sheet_m: float) -> KitPart:
    """A sheet glued on the right (1) or left (-1) plate, its outer face `face_y_m` from the middle of the pod."""
    origin_y = face_y_m if side > 0 else sheet_m - face_y_m  # both extrude toward -y
    return KitPart(label, "plate", outline, plane_location((0.0, origin_y, 0.0), (1.0, 0.0, 0.0), (0.0, -1.0, 0.0)))


def fore_sheets(frame: Frame, boss_hole: Hole) -> list[KitPart]:
    """`WM-LT` and `WM-RT`, drilled for the sleeve."""
    m = frame.mount
    outline = fore_sheet_outline(m, boss_hole, frame.layout.pod, frame.settings)
    return [on_inner_face(drill(outline, (boss_hole,), label), label, side, m.y_inner_m, m.sheet_m)
            for side, label in sorted(FORE_SHEET_LABELS.items())]


@dataclass(frozen=True)
class CleatPlace:
    """One cleat: its span along the pod, its span in height, and how far from the middle of the pod its outer face
    is."""

    x_m: tuple[float, float]
    z_m: tuple[float, float]
    face_y_m: float


def _cleat_at(room_m: tuple[float, float], against_start: bool, z_m: tuple[float, float],
              face_y_m: float) -> Optional[CleatPlace]:
    """A cleat against the former at one end of the free length `room_m`; None where that is too short."""
    length = min(CLEAT_LENGTH_M, room_m[1] - room_m[0])
    if length < CLEAT_MIN_LENGTH_M - FIT_EPS_M:
        return None
    span = (room_m[0], room_m[0] + length) if against_start else (room_m[1] - length, room_m[1])
    return CleatPlace(span, z_m, face_y_m)


def cleat_places(frame: Frame, spar: SparPlan, wrap_od_m: float, inner_holes: Sequence[Hole],
                 pin_boss_m: float) -> list[CleatPlace]:
    """The cleats of one plate, fore to aft: behind the fore former (on the second sheet, clear of the carbon wrap round
    the sleeve), behind each former the plate passes through, or ahead of it, and ahead of the pin former. Each keeps a
    web to what stands on the plate there. `inner_holes`: the sleeve, the pin and the bolt in the plane of the inner
    sheets; `pin_boss_m`: the width of the boss round the pin (0 without one)."""
    m, t = frame.mount, frame.former_t_m
    sleeve, pin, bolt = inner_holes
    half_boss = 0.5 * sleeve.diameter_m + SOCKET_BOSS_WIDTH_M
    taken = [(sleeve.x_m - half_boss, sleeve.x_m + half_boss),
             *((h.x_m - r, h.x_m + r) for h, r in ((pin, 0.5 * pin.diameter_m + pin_boss_m),
                                                   (bolt, 0.5 * spar.bolt.size.washer_diameter_m)))]
    crossing = [x for x in frame.former_stations if m.body_x_m[0] < x < m.body_x_m[1] - FIT_EPS_M]
    taken += [(x, x + t) for x in crossing]

    def behind(x: float) -> tuple[float, float]:
        return x, min([m.body_x_m[1], *(lo - MIN_WEB_M for lo, _ in taken if lo > x)])

    def ahead(x: float) -> tuple[float, float]:
        return max([m.body_x_m[0], *(hi + MIN_WEB_M for _, hi in taken if hi < x)]), x
    wrap_edge = sleeve.x_m - 0.5 * wrap_od_m - MIN_WEB_M
    places = [_cleat_at((m.body_x_m[0], wrap_edge), True, (m.lowest_z_m, m.z_m[1]), m.y_inner_m - m.sheet_m)]
    for x in crossing:
        places += [_cleat_at(behind(x + t), True, m.z_m, m.y_inner_m) or _cleat_at(ahead(x), False, m.z_m, m.y_inner_m)]
    places += [_cleat_at(ahead(m.body_x_m[1]), False, m.z_m, m.y_inner_m)]
    return [place for place in places if place is not None]


def cleats(frame: Frame, places: Iterable[CleatPlace]) -> list[KitPart]:
    """`WM-RC1`... and `WM-LC1`..., numbered fore to aft."""
    return [on_inner_face(rect_face(p.x_m[0], p.z_m[0], p.x_m[1], p.z_m[1]), f"{prefix}{n}", side, p.face_y_m,
                          frame.mount.sheet_m)
            for side, prefix in sorted(CLEAT_PREFIXES.items()) for n, p in enumerate(places, start=1)]


# ----------------------------------------------------------------------------------------- the stringers ---
def _tilt_m(strip: LinearStock) -> float:
    """How far the corner of a strip's square-cut end stands beyond the end of its axis, along the pod."""
    lean = math.dist(strip.start_m[1:], strip.end_m[1:]) / (strip.end_m[0] - strip.start_m[0])
    return 0.5 * math.sqrt(strip.section_area_m2) * lean


def _between(strip: LinearStock, x0_m: float, x1_m: float, label: str) -> Optional[LinearStock]:
    """The piece of a straight strip between two stations; None where hardly anything is left."""
    (xa, *_), (xb, *_) = strip.start_m, strip.end_m
    lo, hi = max(x0_m, xa), min(x1_m, xb)
    if hi - lo <= CREASE_M:
        return None

    def at(x: float) -> tuple[float, float, float]:
        share = (x - xa) / (xb - xa)
        y, z = (a + share * (b - a) for a, b in zip(strip.start_m[1:], strip.end_m[1:]))
        return x, y, z
    start, end = at(lo), at(hi)
    return dataclasses.replace(strip, label=label, start_m=start, end_m=end, length_m=math.dist(start, end))


def stopped_at_the_box(strips: Sequence[LinearStock], mount: Mount, next_former_m: float) -> list[LinearStock]:
    """The stringers with those in the pod's sides cut out where the wing box is, `<label>f` ahead of it and `<label>r`
    behind it: the upper two between the outer faces of the box and its cover strips, the lower two from the back of the
    fore former to the front of the next former, `next_former_m`; all four from the front of the cover's sheet ahead of
    the fore former, where there is one."""
    ahead = mount.x_min_m - (COVER_SHEET_M if mount.has_cover_sheet else COVER_STRIP_M)
    upper = (ahead, mount.x_max_m + COVER_STRIP_M)
    lower = (ahead if mount.has_cover_sheet else mount.body_x_m[0], next_former_m)
    gaps = {**{f"ST-{k + 1}": upper for k in SIDE_STRINGERS},
            **{f"ST-{k + 1 + STRINGER_COUNT // 2}": lower for k in SIDE_STRINGERS}}
    out: list[LinearStock] = []
    for strip in strips:
        gap = gaps.get(strip.label.split(".")[0])
        front, back = (0.0, 0.0) if gap is None else (gap[0] - _tilt_m(strip), gap[1] + _tilt_m(strip))  # corners too
        if gap is None or strip.start_m[0] >= back or strip.end_m[0] <= front:
            out.append(strip)
            continue
        pieces = (_between(strip, -math.inf, front, f"{strip.label}f"),
                  _between(strip, back, math.inf, f"{strip.label}r"))
        out += [piece for piece in pieces if piece is not None]
    return out
