"""The strip of a lower former that a flat pod's tray stands on (SI): what is left between the tray and the belly, 7 mm
of one 3 mm sheet and only 4 where a stringer is let in. It carries the tray's load across the pod to the two posts
beside the opening, which hand it to the crutch and to the pod's sides.

**The model** is a frame: the strip, evenly loaded, on two posts whose upper ends are taken as hinged at the crutch.
How far the posts hold the strip's ends against turning follows from the two stiffnesses, 3 I / h of a post against
2 I / L of the strip. The narrowest post and the deepest strip count there, so the ends really turn a little less; the
clamped strip is looked at too, and the worse of the two counts. Not counted, all on the safe side: the tray and the
belly's cover, which are glued along the strip's two edges, the stringers in their notches, and the cover beside the
posts. A strip that a belly window cuts through is two brackets, each sticking out from its post.

Where one sheet is too weak, `doubled` glues more of the same half-former on it, without its tabs (`F-nnL2`,
`F-nnL3`)."""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.fabrication.joint_scene import CLASH_M3, boxes_meet, common_m3
from src.tools.fabrication.kit import KitPart, part_solid
from src.tools.fabrication.load_case_basis import PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.rib_outline import common, largest_face, rect_face
from src.tools.fabrication.side_plate_tabs import BENDING_FACTOR, PEAK_SHEAR, TabCheck

LOOK_M: Final[float] = 0.0005  # across the strip and up the posts
JUST_INSIDE_M: Final[float] = 1e-5
LEAST_WOOD_M: Final[float] = 1e-4  # less is a gap
MOST_SHEETS: Final[int] = 3
FAR_M: Final[float] = 1.0
SIDES: Final[tuple[float, float]] = (1.0, -1.0)
Cut = tuple[float, float]  # (where, how much wood)


@dataclass(frozen=True)
class Floor:
    """A lower former under a tray, one sheet as cut, in one piece or cut in two by a window. `strip`: (y, depth) across
    the opening; `posts`: (height over the tray's underside, width) up to the crutch, the narrower of the two sides."""

    label: str
    strip: tuple[Cut, ...]
    posts: tuple[Cut, ...]
    span_m: float
    height_m: float
    sheet_m: float

    @property
    def is_whole(self) -> bool:
        return min(depth for _, depth in self.strip) > LEAST_WOOD_M

    @property
    def fixity(self) -> float:
        """How much of a clamped end's moment the posts hold."""
        post = 3.0 * min(width for _, width in self.posts) ** 3 / self.height_m
        strip = 2.0 * max(depth for _, depth in self.strip) ** 3 / self.span_m
        return post / (post + strip)


def _wood_from(outline: bd.Face, start: tuple[float, float], end: tuple[float, float]) -> float:
    """How far the wood goes on without a gap from `start` towards `end`."""
    found = bd.Edge.make_line((*start, 0.0), (*end, 0.0)).intersect(outline)
    pieces = found if isinstance(found, list) else ([] if found is None else [found])
    at = bd.Vector(*start, 0.0)
    for edge in (e for piece in pieces for e in piece.edges()):
        if min((v.center() - at).length for v in edge.vertices()) <= JUST_INSIDE_M:
            return float(edge.length)
    return 0.0


def floor_of(pieces: Sequence[KitPart], half_open_m: float, tray_foot_m: float, crutch_foot_m: float,
             settings: FabricationSettings) -> Floor:
    """`pieces`: the lower former's, all at one station; `half_open_m`: half the opening's width; `tray_foot_m`,
    `crutch_foot_m`: the undersides of tray and crutch."""
    count = max(2, math.ceil(half_open_m / LOOK_M))
    ys = [k / count * (half_open_m - JUST_INSIDE_M) for k in range(-count, count + 1)]
    top = tray_foot_m - JUST_INSIDE_M / 2.0

    def wood(start: tuple[float, float], end: tuple[float, float]) -> float:
        return max(_wood_from(piece.outline, start, end) for piece in pieces)
    strip = tuple((y, wood((y, top), (y, top - FAR_M))) for y in ys)
    height, edge = crutch_foot_m - tray_foot_m, half_open_m + JUST_INSIDE_M / 2.0
    steps = max(2, math.ceil(height / LOOK_M))
    zs = [tray_foot_m + (k + 0.5) / steps * height for k in range(steps)]
    posts = tuple((z - tray_foot_m, min(wood((side * edge, z), (side * FAR_M, z)) for side in SIDES)) for z in zs)
    label = " and ".join(piece.label for piece in pieces)
    return Floor(label, strip, posts, 2.0 * half_open_m, height, settings.sheet_for("former").thickness_m)


def _strip_moments(floor: Floor, load_n: float, fixity: float) -> tuple[list[tuple[float, float, float]], float]:
    """((bending moment, shear, depth) across the strip, the moment at its ends)."""
    half = 0.5 * floor.span_m
    if floor.is_whole:
        even = load_n / floor.span_m
        end_nm = fixity * even * floor.span_m**2 / 12.0
        return [(abs(0.5 * even * (half**2 - y**2) - end_nm), even * abs(y), depth) for y, depth in floor.strip], end_nm
    left = [(abs(y), depth) for y, depth in floor.strip if depth > LEAST_WOOD_M]
    if not left:
        return [(math.inf, math.inf, LEAST_WOOD_M)], math.inf
    inner = min(y for y, _ in left)
    even = 0.5 * load_n / max(half - inner, LEAST_WOOD_M)
    return ([(0.5 * even * (y - inner) ** 2, even * (y - inner), depth) for y, depth in left],
            0.5 * even * (half - inner) ** 2)


def _frame_ratio(floor: Floor, load_n: float, fixity: float, thick_m: float, settings: FabricationSettings) -> float:
    across, end_nm = _strip_moments(floor, load_n, fixity)
    rows = []
    for moment, shear, depth in across:
        rows += [BENDING_FACTOR * moment / (thick_m * depth**2) / PLY_TENSILE_ALLOW_PA,
                 PEAK_SHEAR * shear / (thick_m * depth) / settings.ply_shear_allow_pa]
    for up, width in floor.posts:
        if width <= LEAST_WOOD_M:
            return math.inf
        bent = BENDING_FACTOR * end_nm * (1.0 - up / floor.height_m) / (thick_m * width**2)
        rows += [(bent + 0.5 * load_n / (thick_m * width)) / PLY_TENSILE_ALLOW_PA]
    return max(rows)


def ratio(floor: Floor, load_n: float, sheets: int, settings: FabricationSettings) -> float:
    """The worst of strip and posts, bent and sheared, over its limit, the safety factor included."""
    ends = (floor.fixity, 1.0) if floor.is_whole else (1.0,)
    return settings.safety_factor * max(_frame_ratio(floor, abs(load_n), end, sheets * floor.sheet_m, settings)
                                        for end in ends)


def _doublers(pieces: Sequence[KitPart], count: int, way: int, crutch_foot_m: float, sheet_m: float) -> list[KitPart]:
    """`count` more sheets on the former's front (-1) or back (1), cut off under the crutch, so without tabs."""
    under = rect_face(-FAR_M, -FAR_M, FAR_M, crutch_foot_m)
    return [KitPart(f"{piece.label}{k + 1}", piece.family, largest_face(common(piece.outline, under)),
                    bd.Location((way * k * sheet_m, 0.0, 0.0)) * piece.location)
            for piece in pieces for k in range(1, count + 1)]


def _placed(pieces: Sequence[KitPart], count: int, crutch_foot_m: float, sheet_m: float,
            boxed: Sequence[tuple[bd.Shape, bd.BoundBox]], settings: FabricationSettings
            ) -> Optional[tuple[list[KitPart], int]]:
    for way in (-1, 1):
        parts = _doublers(pieces, count, way, crutch_foot_m, sheet_m)
        solids = [part_solid(p, settings) for p in parts]
        if not any(boxes_meet(s.bounding_box(), box) and common_m3(s, other) > CLASH_M3
                   for s in solids for other, box in boxed):
            return parts, way
    return None


def doubled(pieces: Sequence[KitPart], floor: Floor, load_n: float, crutch_foot_m: float, others: Sequence[KitPart],
            keep_off: Sequence[bd.Shape], settings: FabricationSettings) -> tuple[list[KitPart], int]:
    """The fewest sheets to glue on, up to MOST_SHEETS in all, with which the floor carries `load_n`, on the side where
    nothing of the kit's `others` nor `keep_off` is in the way: (them, the side). If no number does, as many as fit."""
    boxed = [(solid, solid.bounding_box()) for solid in (*(part_solid(p, settings) for p in others), *keep_off)]
    best: tuple[list[KitPart], int] = [], 0
    for count in range(1, MOST_SHEETS):
        if ratio(floor, load_n, count, settings) <= 1.0:
            break
        placed = _placed(pieces, count, crutch_foot_m, floor.sheet_m, boxed, settings)
        if placed is None:
            break
        best = placed
    return best


def check(floor: Floor, tray: str, load_n: float, sheets: int, case: str, settings: FabricationSettings) -> TabCheck:
    return TabCheck(f"floor of {floor.label} under {tray}", ratio(floor, load_n, sheets, settings), case, abs(load_n))
