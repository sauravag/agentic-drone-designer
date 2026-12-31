"""Crutch side rails along the whole of each component opening (R28, ruling K-51; SI, the crutch's local XY: x aft,
y right, the outline symmetric about y = 0).

The crutch outline is a polygon (half-width piecewise linear in x) and every component opening is a rectangle, so
each rail's width is linear between the x of consecutive outline / opening vertices: its exact minimum lies at those
x (`narrowest_rail_m`), not only at the opening's ends. Before the openings are cut, `plan_rails` settles each end of
each rail that is under the minimum:
- a free tip (the rail ends at the crutch's edge, e.g. beside a chin opening wider than the nose) is trimmed back to
  where the rail reaches the minimum; the component's opening only grows, so it still fits;
- an end inside the crutch (the rail runs on past it) is met by shortening the opening, at most by the half
  component gap, so the component itself still fits through it;
- otherwise (or when the rail never reaches the minimum) the kit refuses, naming the component and the rail width.
  A flat pod's crutch may start behind an opening at its front end instead (`may_start_behind`): beside a camera in the
  nose the rails widen to the minimum only over their last millimetres, so a pod widened for them carries no more load.
"""

from dataclasses import dataclass
from typing import Final, Optional, Sequence

import build123d as bd

from src.tools.fabrication.kit import Box2
from src.tools.fabrication.limit_text import limit_texts
from src.tools.fabrication.rib_outline import common, shape_area
from src.tools.fabrication.tubes import KitUnavailable

SPAN_REACH_M: Final[float] = 10.0  # probe lines (and rail trims) run this far either side of any part
SLOT_FILL_TOL_M2: Final[float] = 1e-10  # a tab covering its slot to this area fills it (the kit's area epsilon)
RAIL_TOL_M: Final[float] = 1e-7  # float tolerance on rail widths and trim lengths (well under a laser's kerf)
Outline = Sequence[tuple[float, float]]  # (x, half-width) vertices of the crutch's upper edge, fore to aft


@dataclass(frozen=True)
class RailPlan:
    opening: Box2  # the component's opening, shortened at an inner end within the gap allowance
    trims: tuple[Box2, ...]  # rail tips cut away to the minimum rail (each reaches out past the crutch edge)


def material_spans(face: bd.Face, x_m: float) -> list[tuple[float, float]]:
    """Every stretch of material on the line local x = x_m, in y order."""
    hit = face.intersect(bd.Edge.make_line((x_m, -SPAN_REACH_M, 0.0), (x_m, SPAN_REACH_M, 0.0)))
    pieces = hit if isinstance(hit, list) else ([] if hit is None else [hit])
    ends = [(e.start_point().Y, e.end_point().Y) for piece in pieces for e in piece.edges()]
    return sorted((min(a, b), max(a, b)) for a, b in ends)


def rail_refusal(name: str, width_m: float, least_m: float) -> KitUnavailable:
    """The R28 refusal, the rail printed so it never reads as the minimum (ruling K-52)."""
    shown, limit = limit_texts(max(width_m, 0.0) * 1e3, least_m * 1e3, 1, 0)
    return KitUnavailable(f"C-1: a side rail beside the {name} is {shown} mm wide, under the {limit} mm crutch rail "
                          "minimum")


def _half_width(outline: Outline, x_m: float) -> float:
    """The crutch's half-width at x (linear between vertices); 0 outside the crutch."""
    if not outline[0][0] <= x_m <= outline[-1][0]:
        return 0.0
    for (xa, ya), (xb, yb) in zip(outline, outline[1:]):
        if xa <= x_m <= xb:
            return ya if xb == xa else ya + (yb - ya) * (x_m - xa) / (xb - xa)
    return outline[-1][1]


def _rail_points(outline: Outline, x0_m: float, x1_m: float, edge_m: float) -> list[tuple[float, float]]:
    """(x, rail width) at the rail's vertices over the opening's stretch of crutch, fore to aft (width <= 0 where
    the opening reaches past the crutch edge)."""
    lo, hi = max(x0_m, outline[0][0]), min(x1_m, outline[-1][0])
    if lo >= hi:
        return []
    xs = sorted({lo, hi, *(x for x, _ in outline if lo < x < hi)})
    return [(x, _half_width(outline, x) - edge_m) for x in xs]


def _reach(points: Sequence[tuple[float, float]], least_m: float) -> float:
    """The first x (walking `points` in order) where the rail is `least_m` wide; the rail is linear between points."""
    for (xa, wa), (xb, wb) in zip(points, points[1:]):
        if wb >= least_m - RAIL_TOL_M:
            return xb if wb == wa else xa + (xb - xa) * (least_m - wa) / (wb - wa)
    return points[-1][0]


def _trim(side: int, edge_m: float, xa_m: float, xb_m: float) -> Box2:
    """The rail beside the opening's +y (side 1) or -y (side -1) edge between xa and xb, out past the crutch."""
    return (xa_m, edge_m, xb_m, SPAN_REACH_M) if side > 0 else (xa_m, -SPAN_REACH_M, xb_m, -edge_m)


def plan_rails(name: str, opening: Box2, outline: Outline, least_m: float, allowance_m: float, *,
               may_start_behind: bool = False) -> RailPlan:
    """How the opening for `name` meets R28 along the whole of both its rails (module docstring); raises
    KitUnavailable naming the component and its rail when it cannot."""
    x0, y0, x1, y1 = opening
    ends, trims = [x0, x1], []
    for side, edge in ((1, y1), (-1, -y0)):
        points = _rail_points(outline, x0, x1, edge)
        widest = max((w for _, w in points), default=0.0)
        if widest <= RAIL_TOL_M:
            continue  # the opening spans the crutch on this side all along: no rail
        if widest < least_m - RAIL_TOL_M:
            if may_start_behind and points[0][1] <= RAIL_TOL_M:  # nothing of the crutch is left ahead of the opening
                trims.append(_trim(side, edge, x0, x1))
                continue
            raise rail_refusal(name, widest, least_m)
        for end, walk in ((0, points), (1, points[::-1])):
            tip_x, tip_w = walk[0]
            if tip_w >= least_m - RAIL_TOL_M:
                continue
            full = _reach(walk, least_m)
            free = tip_w <= RAIL_TOL_M or tip_x != opening[2 * end]  # the rail stops at the crutch's edge
            if free:
                trims.append(_trim(side, edge, *sorted((opening[2 * end], full))))
            elif abs(full - opening[2 * end]) <= allowance_m + RAIL_TOL_M:
                ends[end] = max(ends[end], full) if end == 0 else min(ends[end], full)
            else:
                raise rail_refusal(name, tip_w, least_m)
    return RailPlan((ends[0], y0, ends[1], y1), tuple(trims))


def _joined_widths(face: bd.Face, x_m: float, filled: Sequence[bd.Face]) -> list[float]:
    """Widths of the stretches of material on the line x = x_m, the `filled` slots counted as material: stretches
    that touch across a filled slot's edge count as one."""
    spans = sorted([*material_spans(face, x_m), *(s for slot in filled for s in material_spans(slot, x_m))])
    joined: list[list[float]] = []
    for lo, hi in spans:
        if joined and lo - joined[-1][1] <= RAIL_TOL_M:
            joined[-1][1] = max(joined[-1][1], hi)
        else:
            joined.append([lo, hi])
    return [hi - lo for lo, hi in joined]


def _segment_minimum(face: bd.Face, xa_m: float, xb_m: float, filled: Sequence[bd.Face]) -> Optional[float]:
    """The narrowest span over [xa, xb], where every span's width is linear: extrapolated to both ends from samples
    at the thirds (the plain samples when the spans there do not pair up)."""
    p, q = xa_m + (xb_m - xa_m) / 3.0, xa_m + 2.0 * (xb_m - xa_m) / 3.0
    at_p, at_q = _joined_widths(face, p, filled), _joined_widths(face, q, filled)
    if not at_p or len(at_p) != len(at_q):
        return min(at_p + at_q, default=None)
    return min(min(wp - (wq - wp), wq + (wq - wp)) for wp, wq in zip(at_p, at_q))


def narrowest_rail_m(face: bd.Face, opening: Box2, filled: Sequence[bd.Face] = ()) -> Optional[float]:
    """The exact narrowest stretch of material beside the opening over its x range, `filled` slots counted as
    material (None when there is none)."""
    x0, _, x1, _ = opening
    xs = sorted({x0, x1, *(v.X for v in face.vertices() if x0 < v.X < x1)})
    widths = [w for xa, xb in zip(xs, xs[1:]) if xb - xa > RAIL_TOL_M
              for w in (_segment_minimum(face, xa, xb, filled),) if w is not None]
    return min(widths, default=None)


def check_rails(face: bd.Face, openings: Sequence[tuple[str, Box2]], least_m: float,
                filled: Sequence[bd.Face] = ()) -> None:
    """R28 on the finished crutch: every stretch beside each opening is at least `least_m` wide along its whole
    length. A slot in `filled` is closed by the former tab glued into it, which restores the section (ruling K-53), so
    it does not count; an open slot does. Each filled slot counts only inside the crutch's outline."""
    outline = bd.Face(face.outer_wire())
    filled = [piece for slot in filled for piece in slot.intersect(outline).faces()] if filled else []
    for name, box in openings:
        narrowest = narrowest_rail_m(face, box, filled)
        if narrowest is not None and narrowest < least_m - RAIL_TOL_M:
            raise rail_refusal(name, narrowest, least_m)


def tab_filled(slots: Sequence[bd.Face], tabs: Sequence[bd.Face]) -> list[bd.Face]:
    """K-53: the slots a former tab really fills (it covers the whole slot, to SLOT_FILL_TOL_M2): the glued tab
    restores the crutch's section there; a slot no tab fills stays an open gap."""
    return [slot for slot in slots
            if any(shape_area(common(slot, tab)) >= slot.area - SLOT_FILL_TOL_M2 for tab in tabs)]
