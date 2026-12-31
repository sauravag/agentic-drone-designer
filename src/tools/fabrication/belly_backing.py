"""What stands behind the belly pad of a flat-sided foam aircraft (SI, aircraft frame): plywood that leads the push of
the pad's two runners into the pod. The balsa belly alone would break long before the foam crushes.

From the ground up, at the back end of the pod's full section:
- `BP-<n>a`, `BP-<n>b`: a panel of two 3 mm sheets on the inner face of the belly, right over the runners, from side to
  side. A former in the way divides it. It lies in the few millimetres under the trays and is bent across the pod, so
  the grain of its face plies has to run across the pod too.
- `BC-<side><n>`: blocks of two sheets in the corners between the panel's ends and the boards.
- `BK-R`, `BK-L`: boards on edge, flat against the inner face of the pod's sides, from under the crutch down to the
  panel. They reach forward to the former behind the wing's sleeve and hand the push to the sides through a long glue
  line. The lower formers are notched for them, and the lower stringers end at them and at the panel.

Nothing here comes between the boards, so the battery, the avionics and their trays stay where they are.
"""

import dataclasses
import re
from dataclasses import dataclass
from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication.belly_window import BellyWindow, split_stringers
from src.tools.fabrication.cover_doublers import inner_face_m
from src.tools.fabrication.flat_box import on_inner_face
from src.tools.fabrication.formers import Mount
from src.tools.fabrication.joint_scene import CLASH_M3, boxes_meet, common_m3
from src.tools.fabrication.kit import KitPart, KitUnavailable, LinearStock, part_solid
from src.tools.fabrication.rib_outline import rect_face, single_face
from src.tools.fabrication.tubes import FIT_EPS_M

LOWER_FORMER: Final[re.Pattern[str]] = re.compile(r"^(F-\d+L[a-z]?|BM-2)$")  # the boom's mount is the last one
BOARD_PREFIX: Final[str] = "BK-"
PANEL_PREFIX: Final[str] = "BP-"
CORNER_PREFIX: Final[str] = "BC-"
SIDES: Final[tuple[tuple[int, str], ...]] = ((1, "R"), (-1, "L"))
PANEL_SHEETS: Final[int] = 2
CORNER_SHEETS: Final[int] = 2
CORNER_HEIGHT_M: Final[float] = 0.012
GLUE_LINE_M: Final[float] = 0.0002  # between the belly's cover and the panel
STRINGER_GAP_M: Final[float] = 0.001  # a stringer that leans towards the tail stops short of the panel
LEAST_BAY_M: Final[float] = 0.003  # a shorter piece of panel between a former and the runners' end is left out
LEAST_AHEAD_M: Final[float] = 0.030  # how far the boards reach ahead of the runners, at least
BACKING_BASIS: Final[str] = "stand-ins, 2026-12-24: the corner blocks' height, the glue line and the boards' least reach"
Span = tuple[float, float]


class NoBacking(KitUnavailable):
    """The pad's backing has no room in this kit. No other pod is asked for: what is in the way has to move."""

    grows = None


@dataclass(frozen=True)
class Backing:
    """The backing as cut. Heights are of the aircraft frame, y of the right side."""

    parts: tuple[KitPart, ...]
    boards_x_m: Span
    runners_x_m: Span
    bays_m: tuple[Span, ...]  # the panel's pieces, fore to aft
    panel_z_m: Span
    board_z_m: Span
    board_y_m: Span
    corner_bearing_m: float  # how wide the blocks sit on the panel's upper sheet


def _mm(value_m: float) -> str:
    return f"{value_m * 1e3:.0f} mm"


def _bays(runners_m: Span, formers_m: Sequence[float], former_t_m: float) -> tuple[Span, ...]:
    """The runners' length less the lower formers that stand in it."""
    x0, x1 = runners_m
    walls = [(x, x + former_t_m) for x in sorted(formers_m) if x < x1 and x + former_t_m > x0]
    starts, ends = [x0, *(b for _, b in walls)], [*(a for a, _ in walls), x1]
    return tuple((a, b) for a, b in zip(starts, ends) if b - a >= LEAST_BAY_M)


def _former_stations(parts: Sequence[KitPart]) -> list[float]:
    return sorted({p.location.position.X for p in parts if LOWER_FORMER.match(p.label)})


def plan(layout: AircraftLayout, parts: Sequence[KitPart], mount: Mount, runners_m: Span,
         settings: FabricationSettings) -> Backing:
    """The backing over runners at `runners_m`, between the kit's `parts`."""
    pod, t = layout.pod, settings.sheet_for("plate").thickness_m
    former_t, crutch_t = (settings.sheet_for(family).thickness_m for family in ("former", "crutch"))
    stations = _former_stations(parts)
    start = min(x for x in stations if x > mount.body_x_m[0] - FIT_EPS_M) + former_t
    if start > runners_m[0] - LEAST_AHEAD_M:
        raise NoBacking(f"the boards behind it can only start at x = {_mm(start)}, right over the runners: the wing "
                        "stands too far back")
    inner = pod.full_section.inset(settings.fuselage_cover_thickness_m)
    low = -inner.half_height_m + GLUE_LINE_M
    top = low + PANEL_SHEETS * t
    face = inner_face_m(pod, settings)
    board_z = top, -0.5 * crutch_t
    halves = [inner.half_width_at(low + n * t) for n in range(PANEL_SHEETS)]
    bays = _bays(runners_m, stations, former_t)
    found = [on_inner_face(rect_face(start, board_z[0], runners_m[1], board_z[1]), f"{BOARD_PREFIX}{name}", side, face, t)
             for side, name in SIDES]
    for n, (x0, x1) in enumerate(bays, start=1):
        found += [KitPart(f"{PANEL_PREFIX}{n}{'ab'[k]}", "plate", rect_face(x0, -half, x1, half),
                          bd.Location((0.0, 0.0, low + k * t))) for k, half in enumerate(halves)]
        found += [on_inner_face(rect_face(x0, top, x1, top + CORNER_HEIGHT_M), f"{CORNER_PREFIX}{name}{n}{'ab'[k]}", side,
                                face - (k + 1) * t, t) for side, name in SIDES for k in range(CORNER_SHEETS)]
    bearing = halves[-1] - (face - (1 + CORNER_SHEETS) * t)
    return Backing(tuple(found), (start, runners_m[1]), runners_m, bays, (low, top), board_z, (face - t, face), bearing)


def with_notches(parts: Sequence[KitPart], backing: Backing, settings: FabricationSettings) -> tuple[KitPart, ...]:
    """`parts` with their lower formers notched for the boards, as deep as a board is thick."""
    (x0, x1), (y0, y1), (z0, z1) = backing.boards_x_m, backing.board_y_m, backing.board_z_m
    far = y1 + settings.sheet_for("former").thickness_m
    notches = [rect_face(min(side * y0, side * far), z0, max(side * y0, side * far), z1) for side, _ in SIDES]

    def is_passed(part: KitPart) -> bool:
        return bool(LOWER_FORMER.match(part.label)) and x0 - FIT_EPS_M <= part.location.position.X < x1
    return tuple(dataclasses.replace(part, outline=single_face(part.outline.cut(*notches), part.label))
                 if is_passed(part) else part for part in parts)


def stringers_round(stringers: Sequence[LinearStock], backing: Backing,
                    settings: FabricationSettings) -> list[LinearStock]:
    """The stringers with the pieces left out that the boards and the panel stand in for."""
    (x0, x1), (y0, y1) = backing.boards_x_m, backing.board_y_m
    middle, half = 0.5 * (y0 + y1), 0.5 * (y1 - y0)
    gaps = [BellyWindow(name, BOARD_PREFIX, x0, x1, half, side * middle) for side, name in SIDES]
    panel = backing.runners_x_m[0] - STRINGER_GAP_M, backing.runners_x_m[1] + STRINGER_GAP_M
    gaps += [BellyWindow(PANEL_PREFIX, PANEL_PREFIX, *panel, y0 - settings.stringer_side_m)]
    return split_stringers(stringers, gaps, settings.stringer_side_m)


def in_the_way(backing: Backing, parts: Sequence[KitPart], components: Sequence[PlacedComponent],
               settings: FabricationSettings) -> tuple[str, ...]:
    """What stands where the backing goes: a tray, the battery, a camera or what it looks through."""
    own_labels = {p.label for p in backing.parts}
    others = [(p.label, part_solid(p, settings)) for p in parts if p.label not in own_labels]
    others += [(c.name, c.solid()) for c in components]
    found = []
    for own in backing.parts:
        solid = part_solid(own, settings)
        box = solid.bounding_box()
        found += [label for label, other in others if boxes_meet(box, other.bounding_box())
                  and common_m3(solid, other) > CLASH_M3]
    return tuple(dict.fromkeys(found))


@dataclass(frozen=True)
class Backed:
    """A kit's parts and stock with the backing in; `backing` None and `reason` when there is no room for it."""

    parts: tuple[KitPart, ...]
    linear: tuple[LinearStock, ...]
    backing: Optional[Backing] = None
    blocked: tuple[str, ...] = ()
    reason: str = ""


def backed(layout: AircraftLayout, parts: Sequence[KitPart], linear: Sequence[LinearStock], mount: Mount,
           components: Sequence[PlacedComponent], runners_m: Span, settings: FabricationSettings) -> Backed:
    try:
        backing = plan(layout, parts, mount, runners_m, settings)
    except NoBacking as exc:
        return Backed(tuple(parts), tuple(linear), reason=str(exc))
    notched = with_notches(parts, backing, settings)
    return Backed((*notched, *backing.parts), tuple(stringers_round(linear, backing, settings)), backing,
                  in_the_way(backing, notched, components, settings))
