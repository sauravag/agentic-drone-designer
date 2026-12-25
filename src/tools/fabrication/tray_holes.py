"""Lightening holes in a flat pod's trays (SI, a tray's own plane: x along the pod from the middle of what stands on it,
y across) (pod and boom plan, Task 13d, weight back). The laser cuts them with the tray, at no extra work.

A tray is glued along its long edges to its rails, on the formers' top edges, and at the battery's ends to its
stops; its strap runs under it. The holes keep off all of that by at least MIN_WEB_M: one slot with round ends in each
bay between two of those, as wide as a share (HOLE_SHARES) of the wood between the two rails' bands. What the holes
change is the tray's own section, and `slider_mounts` checks the tray on its section as cut, so it tries the shares and
keeps the lightest tray that passes every check that the whole tray passed, its rails counted. A tray that does not
pass whole keeps no holes."""

from typing import Final, Optional, Sequence

import build123d as bd

from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import MIN_LIGHTENING_DIAMETER_M, rect_face

HOLE_SHARES: Final[tuple[float, ...]] = (0.8, 0.6, 0.4)  # of the width left between the rails' bands
LOOKS: Final[int] = 9  # stations along a bay where the tray's width is measured
REACH_M: Final[float] = 1.0
Span = tuple[float, float]


def bays(seats_m: Sequence[float], former_m: float, ends_m: Span, keep_m: Sequence[Span]) -> list[Span]:
    """The stretches along the tray where holes may go: inside `ends_m`, off the formers' top edges (their middles at
    `seats_m`, `former_m` thick) and off whatever else `keep_m` names, each by MIN_WEB_M."""
    kept = sorted([(at - 0.5 * former_m, at + 0.5 * former_m) for at in seats_m] + list(keep_m))
    lo, hi = ends_m[0] + MIN_WEB_M, ends_m[1] - MIN_WEB_M
    free, start = [], lo
    for a, b in kept:
        if min(a - MIN_WEB_M, hi) > start:
            free.append((start, min(a - MIN_WEB_M, hi)))
        start = max(start, b + MIN_WEB_M)
    if hi > start:
        free.append((start, hi))
    return free


def _across_m(outline: bd.Face, x_m: float) -> Span:
    """(lowest, highest) y of the wood at a station."""
    found = bd.Edge.make_line((x_m, -REACH_M, 0.0), (x_m, REACH_M, 0.0)).intersect(outline)
    pieces = found if isinstance(found, list) else ([] if found is None else [found])
    ys = [v.Y for piece in pieces for edge in piece.edges() for v in (edge.start_point(), edge.end_point())]
    return (min(ys), max(ys)) if ys else (0.0, 0.0)


def _disc(x_m: float, y_m: float, radius_m: float) -> bd.Face:
    return bd.Face(bd.Wire([bd.Edge.make_circle(radius_m)])).moved(bd.Location((x_m, y_m, 0.0)))


def _slot(x0: float, x1: float, y_mid: float, half_m: float) -> bd.Face:
    """From x0 to x1, `half_m` to either side of y_mid, round at both ends; a disc where the bay is too short."""
    if x1 - x0 <= 2.0 * half_m:
        return _disc(0.5 * (x0 + x1), y_mid, 0.5 * (x1 - x0))
    ends = [_disc(x, y_mid, half_m) for x in (x0 + half_m, x1 - half_m)]
    middle = rect_face(x0 + half_m, y_mid - half_m, x1 - half_m, y_mid + half_m)
    return middle.fuse(*ends).clean().faces()[0]


def _hole(outline: bd.Face, bay: Span, band_m: float, share: float) -> Optional[bd.Face]:
    x0, x1 = bay
    spans = [_across_m(outline, x0 + (x1 - x0) * k / (LOOKS - 1)) for k in range(LOOKS)]
    low, high = max(a for a, _ in spans) + band_m, min(b for _, b in spans) - band_m
    half = 0.5 * share * (high - low)
    if 2.0 * half < MIN_LIGHTENING_DIAMETER_M or x1 - x0 < MIN_LIGHTENING_DIAMETER_M:
        return None
    return _slot(x0, x1, 0.5 * (low + high), half)


def lightened(plate: KitPart, bays_m: Sequence[Span], sheet_m: float, share: float) -> KitPart:
    """`plate` with one hole in each bay that has room for one; `plate` itself for a share of none. The rails' band, one
    sheet and MIN_WEB_M, is kept along both long edges."""
    if share <= 0.0:
        return plate
    holes = [h for bay in bays_m if (h := _hole(plate.outline, bay, sheet_m + MIN_WEB_M, share)) is not None]
    if not holes:
        return plate
    result = plate.outline.cut(*holes).faces()
    if len(result) != 1 or len(result[0].inner_wires()) != len(plate.outline.inner_wires()) + len(holes):
        return plate  # a hole that would break out or meet another: none
    return KitPart(plate.label, plate.family, result[0], plate.location, plate.quantity, plate.openings)
