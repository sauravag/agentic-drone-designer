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
- `CD-R3` / `CD-L3`: a strip like the first, against the back of the former behind the pin.

`cover_joint` measures them as cut and checks them.
"""

import dataclasses
from typing import Final

import build123d as bd

from src.schemas.fabrication import FabricationSettings, PartFamily
from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication.flat_box import COVER_STRIP_M, on_inner_face
from src.tools.fabrication.formers import Frame
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import Hole, drill, rect_face, single_face
from src.tools.fabrication.tubes import FIT_EPS_M
from src.tools.sizing.pod_shape import PodShape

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


def _crutch_gap_m(frame: Frame) -> tuple[float, float]:
    """Where the sheet passes the crutch's edge: clear of the slots of the formers at its two ends by a web and more."""
    clear = MIN_WEB_M + 2.0 * frame.settings.fit_clearance_m
    return frame.mount.body_x_m[0] + clear, next_former_m(frame) - clear


def crutch_notches(frame: Frame) -> list[bd.Face]:
    """The notches in the crutch's edges (aircraft x, y) for the two sheets; none on a round pod, or
    where no former stands behind the wing box's first (a crutch drawn without its wing box)."""
    if frame.layout.pod.is_round or not _behind(frame):
        return []
    x0, x1 = _crutch_gap_m(frame)
    gap, edge = frame.settings.fit_clearance_m, inner_face_m(frame.layout.pod, frame.settings)
    inner = edge - frame.settings.sheet_for(SHEET_FAMILY).thickness_m - gap
    outer = edge + frame.crutch_t_m  # past the crutch's edge
    return [rect_face(x0 - gap, min(side * inner, side * outer), x1 + gap, max(side * inner, side * outer))
            for side in PREFIXES]


def _sheet(frame: Frame, hole: Hole) -> bd.Face:
    x0, x1, top = frame.mount.body_x_m[0], next_former_m(frame), flat_top_m(frame.layout.pod)
    half = 0.5 * frame.crutch_t_m + frame.settings.fit_clearance_m
    a, b = _crutch_gap_m(frame)
    whole = rect_face(x0, -top, x1, top).cut(rect_face(x0, -half, a, half), rect_face(b, -half, x1, half))
    return drill(single_face(whole, PREFIXES[1]), (hole,), PREFIXES[1])


def doublers(frame: Frame, sleeve_hole: Hole) -> list[KitPart]:
    """Both sides' doublers. `sleeve_hole`: the sleeve's in the plane of the sheet, with room to push the
    sheet straight on over the leaning sleeve."""
    m, face_y = frame.mount, inner_face_m(frame.layout.pod, frame.settings)
    low, top = 0.5 * frame.crutch_t_m, flat_top_m(frame.layout.pod)
    outlines = ((rect_face(m.x_min_m - COVER_STRIP_M, low, m.x_min_m, top), STRIP_FAMILY),
                (_sheet(frame, sleeve_hole), SHEET_FAMILY),
                (rect_face(m.x_max_m, low, m.x_max_m + COVER_STRIP_M, top), STRIP_FAMILY))
    return [dataclasses.replace(on_inner_face(outline, f"{prefix}{n}", side, face_y,
                                              frame.settings.sheet_for(family).thickness_m), family=family)
            for side, prefix in sorted(PREFIXES.items()) for n, (outline, family) in enumerate(outlines, start=1)]


def sheet_middle_m(frame: Frame) -> float:
    """How far from the middle of the pod the middle of `CD-R2` stands."""
    return inner_face_m(frame.layout.pod, frame.settings) - 0.5 * frame.settings.sheet_for(SHEET_FAMILY).thickness_m
