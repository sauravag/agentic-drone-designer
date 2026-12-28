"""Plywood doublers that lead the wing's lift from a flat pod's formers into its balsa cover (SI).

The side plates' tabs hand the lift to two formers, and these hand it on through their edges, 3 mm a sheet, to 1.5 mm of
balsa whose grain runs along the pod. Glued to that edge alone the balsa would shear off across its grain, and right
beside the fore former it would carry about twice its average shear. So each side gets (`doublers`):
- `CD-R1` / `CD-L1`: a strip of plate stock on the cover's inner face, against the front of the fore former, above the
  crutch;
- `CD-R2` / `CD-L2`: a sheet of rib stock from the back of the fore former to the next former, as high as the pod's side
  is flat, with a hole for the wing's sleeve. It fits in the gap between side plate and cover. It passes the crutch in a
  notch in the crutch's edge and so ties the former's upper and lower halves together. The pod's lower side stringers
  stop at it;
- `CD-R3` / `CD-L3`: a strip like the first, against the back of the former behind the pin;
- `CD-R4` / `CD-L4`, only where the cover needs it (`Mount.has_cover_sheet`): a sheet like the second, COVER_SHEET_M
  long, ahead of the fore former. The first strip then lies on it, and all four side stringers stop at it.

`cover_joint` measures them as cut and checks them.
"""

import dataclasses
from typing import Final

import build123d as bd

from src.schemas.fabrication import FabricationSettings, PartFamily
from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication.flat_box import COVER_SHEET_M, COVER_STRIP_M, on_inner_face
from src.tools.fabrication import nose_mount
from src.tools.fabrication.formers import Frame
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import Hole, drill, rect_face, single_face
from src.tools.fabrication.tubes import FIT_EPS_M
from src.tools.sizing.pod_shape import PodShape

Span = tuple[float, float]
PREFIXES: Final[dict[int, str]] = {1: "CD-R", -1: "CD-L"}
STRIP_FAMILY: Final[PartFamily] = "plate"
SHEET_FAMILY: Final[PartFamily] = "rib"  # 1.5 mm: the gap between side plate and cover is a web, 2 mm


# ------------------------------------------------------------------------------------------------ the parts ---
def inner_face_m(pod: PodShape, settings: FabricationSettings) -> float:
    return pod.full_section.half_width_m - settings.fuselage_cover_thickness_m


def flat_top_m(pod: PodShape) -> float:
    """How high the pod's side is flat."""
    return pod.full_section.half_height_m - pod.full_section.corner_radius_m


def _behind(frame: Frame) -> list[float]:
    return [x for x in frame.former_stations if x > frame.mount.body_x_m[0] - FIT_EPS_M]


def next_former_m(frame: Frame) -> float:
    """The front of the first former behind the fore former."""
    return min(_behind(frame))


def _spans(frame: Frame) -> list[tuple[Span, Span]]:
    """(from where to where, from where to where past the crutch's edge) of each sheet: `CD-R2`, and `CD-R4` when there
    is one. Beside a former a sheet keeps clear of its slot in the crutch by a web and more."""
    m, clear = frame.mount, MIN_WEB_M + 2.0 * frame.settings.fit_clearance_m
    x0, x1 = m.body_x_m[0], next_former_m(frame)
    found = [((x0, x1), (x0 + clear, x1 - clear))]
    if m.has_cover_sheet:
        front = m.x_min_m - COVER_SHEET_M
        found += [((front, m.x_min_m), (front, m.x_min_m - clear))]
    return found


def crutch_notches(frame: Frame) -> list[bd.Face]:
    """The notches in the crutch's edges (aircraft x, y) for the sheets; none on a round pod, or
    where no former stands behind the wing box's first (a crutch drawn without its wing box)."""
    if frame.layout.pod.is_round or not _behind(frame):
        return []
    gap, edge = frame.settings.fit_clearance_m, inner_face_m(frame.layout.pod, frame.settings)
    inner = edge - frame.settings.sheet_for(SHEET_FAMILY).thickness_m - gap
    outer = edge + frame.crutch_t_m  # past the crutch's edge
    return [rect_face(x0 - gap, min(side * inner, side * outer), x1 + gap, max(side * inner, side * outer))
            for _, (x0, x1) in _spans(frame) for side in PREFIXES]


def _sheet(frame: Frame, whole_m: Span, past_crutch_m: Span) -> bd.Face:
    (x0, x1), (a, b), top = whole_m, past_crutch_m, flat_top_m(frame.layout.pod)
    half = 0.5 * frame.crutch_t_m + frame.settings.fit_clearance_m
    beside = [rect_face(lo, -half, hi, half) for lo, hi in ((x0, a), (b, x1)) if hi > lo]
    return single_face(rect_face(x0, -top, x1, top).cut(*beside), PREFIXES[1])


def cheek_takes_strip(frame: Frame) -> bool:
    """A blunt nose's cheeks end at the wing box's fore former, where `CD-R1` / `CD-L1` would lie in their place on the
    cover (Task 13p): the cheeks, plate stock glued to the cover in their whole length and to the former, do the strips'
    work, and `cover_joint` measures them for it. Not where the cover's longer sheet lies there too."""
    if not frame.layout.pod.has_blunt_nose or frame.mount.has_cover_sheet:
        return False
    return abs(nose_mount.nose_places(frame).former_m - frame.mount.x_min_m) <= FIT_EPS_M


def doublers(frame: Frame, sleeve_hole: Hole) -> list[KitPart]:
    """Both sides' doublers, the first left out where a cheek takes its place (`cheek_takes_strip`). `sleeve_hole`: the
    sleeve's in the plane of the sheet, with room to push the sheet straight on over the leaning sleeve."""
    m, face_y = frame.mount, inner_face_m(frame.layout.pod, frame.settings)
    low, top = 0.5 * frame.crutch_t_m, flat_top_m(frame.layout.pod)
    behind, *ahead = [_sheet(frame, *span) for span in _spans(frame)]
    on_sheet_y = face_y - (frame.settings.sheet_for(SHEET_FAMILY).thickness_m if ahead else 0.0)
    rows = [(rect_face(m.x_min_m - COVER_STRIP_M, low, m.x_min_m, top), STRIP_FAMILY, on_sheet_y),
            (drill(behind, (sleeve_hole,), PREFIXES[1]), SHEET_FAMILY, face_y),
            (rect_face(m.x_max_m, low, m.x_max_m + COVER_STRIP_M, top), STRIP_FAMILY, face_y),
            *((outline, SHEET_FAMILY, face_y) for outline in ahead)]
    skipped = {1} if cheek_takes_strip(frame) else set()
    return [dataclasses.replace(on_inner_face(outline, f"{prefix}{n}", side, y,
                                              frame.settings.sheet_for(family).thickness_m), family=family)
            for side, prefix in sorted(PREFIXES.items()) for n, (outline, family, y) in enumerate(rows, start=1)
            if n not in skipped]


def sheet_middle_m(frame: Frame) -> float:
    """How far from the middle of the pod the middle of `CD-R2` stands."""
    return inner_face_m(frame.layout.pod, frame.settings) - 0.5 * frame.settings.sheet_for(SHEET_FAMILY).thickness_m
