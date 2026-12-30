"""Each internal component's room along the pod (SI, aircraft x): its footprint and the half gap round it, less what an
end gives toward a crossbar of the crutch (review-17d, the controller's rulings of 2026-12-31).

The packer stands neighbours COMPONENT_GAP_M apart and each one's crutch opening and tray `P-<name>` keep half of it,
so two neighbours' openings touch, and that hair of wood may be all that ties the crutch's two halves together while
it is handled. Between two openings one behind the other each end gives what it holds free, toward a bar as wide as
a rail (`crutch_rail_min_m`), as `crutch_rails` shortens an inner end within the half gap:
- a battery's ends hold the strips that stop it fore and aft (`slider_mounts.STOP_ENDS`) and give nothing;
- any other end gives up to its half gap: what stands in the room stands inside its footprint.
The opening and the tray shorten together (`crutch`, `fittings`, `fuselage_parts.under_trays` read the same room),
so the tray still goes down through its opening. A bar under a rail is told to the builder (`crutch.crutch_bar_notes`);
one under MIN_WEB_M refuses the kit in words. Only internal components (those on trays) give: a part outside the pod
that crosses the crutch keeps its whole half gap, and the web check still refuses a hair beside it."""

import itertools
from typing import Final, Iterator, Sequence

from src.tools.aero_cad.components import COMPONENT_GAP_M
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.electrical.placement import BATTERY_NAME
from src.tools.fabrication.kit import Box2
from src.tools.fabrication.tubes import MIN_WEB_M, KitUnavailable

BAR_TOL_M: Final[float] = 1e-7  # float tolerance on a crossbar's width (well under a laser's kerf)


def _facing(boxes: Sequence[Box2]) -> Iterator[tuple[int, int]]:
    """Each pair of boxes one behind the other along the pod (fore first), sharing some of their width."""
    order = sorted(range(len(boxes)), key=lambda k: boxes[k][0])
    for i, j in itertools.combinations(order, 2):
        fore, aft = boxes[i], boxes[j]
        if min(fore[3], aft[3]) > max(fore[1], aft[1]) and aft[0] >= fore[2] - BAR_TOL_M:
            yield i, j


def narrow_bars(boxes: Sequence[Box2], bar_m: float) -> list[tuple[float, float]]:
    """(x, width) of each crossbar between two boxes one behind the other that is narrower than `bar_m`."""
    return [(boxes[i][2], boxes[j][0] - boxes[i][2]) for i, j in _facing(boxes)
            if boxes[j][0] - boxes[i][2] < bar_m - BAR_TOL_M]


def parted_openings(boxes: Sequence[Box2], bar_m: float, least_m: float, spares_m: Sequence[float]
                    ) -> tuple[list[Box2], list[tuple[float, float]], list[tuple[int, int, float]]]:
    """The boxes with each facing end shortened by at most its spare (`spares_m`, per box), toward a bar `bar_m`
    wide. Returns the boxes, each bar under `bar_m` as (x, width), and each pair (i, j, width) whose bar would stay
    under `least_m`, left as it was."""
    x0, x1 = [b[0] for b in boxes], [b[2] for b in boxes]
    refused = []
    for i, j in _facing(boxes):
        gap = boxes[j][0] - boxes[i][2]
        if gap >= bar_m - BAR_TOL_M:
            continue
        fore = min(spares_m[i], 0.5 * (bar_m - gap))
        aft = min(spares_m[j], bar_m - gap - fore)
        fore = min(spares_m[i], bar_m - gap - aft)
        if gap + fore + aft < least_m - BAR_TOL_M:
            refused.append((i, j, gap + fore + aft))
            continue
        x1[i], x0[j] = min(x1[i], boxes[i][2] - fore), max(x0[j], boxes[j][0] + aft)
    parted = [(x0[k], b[1], x1[k], b[3]) for k, b in enumerate(boxes)]
    return parted, narrow_bars(parted, bar_m), refused


def _room(c: PlacedComponent) -> Box2:
    """The footprint and the half gap round it (x, y)."""
    half = 0.5 * COMPONENT_GAP_M
    return (c.x_min - half, c.center_m[1] - 0.5 * c.size_m[1] - half,
            c.x_max + half, c.center_m[1] + 0.5 * c.size_m[1] + half)


def rooms_x_m(components: Sequence[PlacedComponent], bar_m: float) -> dict[str, tuple[float, float]]:
    """Each internal component's room along the pod, (x0, x1), parted from its neighbours (module docstring);
    raises `KitUnavailable` naming two whose ends give too little for MIN_WEB_M of wood between them."""
    inside = [c for c in components if c.is_internal]
    spares = [0.0 if c.name.startswith(BATTERY_NAME) else 0.5 * COMPONENT_GAP_M for c in inside]
    parted, _, refused = parted_openings([_room(c) for c in inside], bar_m, MIN_WEB_M, spares)
    for i, j, width in refused:
        raise KitUnavailable(
            f"C-1: the openings for the {inside[i].name} and the {inside[j].name} leave {width * 1e3:.1f} mm of wood "
            f"between them in the crutch, under the {MIN_WEB_M * 1e3:.0f} mm the kit keeps, and neither end has room "
            "to give: no size of pod parts them, as the packer stands them a gap apart")
    return {c.name: (box[0], box[2]) for c, box in zip(inside, parted)}
