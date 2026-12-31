"""The flat-sided kit's solids by label, for following a part or a hand through the pod (SI, aircraft frame).

`Scene.in_the_way` looks at one place of a part, `way_in` gives the places to look at along a straight move, and
`Scene.hits` tells what stands in a solid: a corridor swept by something, for instance."""

import dataclasses
import math
from typing import Any, Callable, Final, Iterable, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.fabrication.kernel_errors import KERNEL_ERRORS
from src.tools.fabrication.kit import (OVERWRAP_LABEL, KitPart, LinearStock, TubePart, Vec3, part_solid, tube_solid)
from src.tools.fabrication.tubes import KitUnavailable

CLASH_M3: Final[float] = 1e-10  # 0.1 mm3: less is rounding
# Looks along a move are this far apart: less than the thinnest sheet of the kit (1.5 mm), so none is stepped over.
LOOK_STEP_M: Final[float] = 0.001
Solid = tuple[bd.Shape, bd.BoundBox]


def scaled(vector: Vec3, factor: float) -> Vec3:
    return vector[0] * factor, vector[1] * factor, vector[2] * factor


def trimmed_wrap(wrap: TubePart) -> bd.Shape:
    """One half of the wrap with its ends upright: on the middle of the pod, and at its lap parallel to the plates."""
    lap, side = wrap.length_m * abs(wrap.axis[1]), math.copysign(1.0, wrap.axis[1])
    size = 4.0 * wrap.tube.od_m
    slab = bd.Pos(wrap.start_m[0], side * 0.5 * lap, wrap.start_m[2]) * bd.Box(size, lap, size)
    longer = dataclasses.replace(wrap, length_m=wrap.length_m + 2.0 * wrap.tube.od_m, start_m=tuple(
        s - wrap.tube.od_m * a for s, a in zip(wrap.start_m, wrap.axis)))
    return bd.Compound([piece for piece in tube_solid(longer).intersect(slab).solids()])


def strip_solid(strip: LinearStock) -> bd.Shape:
    """A square stringer along its line."""
    side = math.sqrt(strip.section_area_m2)
    start, end = bd.Vector(*strip.start_m), bd.Vector(*strip.end_m)
    plane = bd.Plane(origin=start, x_dir=(0.0, 1.0, 0.0), z_dir=end - start)
    return bd.extrude(plane * bd.Rectangle(side, side), amount=(end - start).length)


def box_solid(low: Vec3, high: Vec3) -> bd.Solid:
    size = tuple(b - a for a, b in zip(low, high))
    return bd.Solid.make_box(*size, bd.Plane(origin=low))


def boxes_meet(a: bd.BoundBox, b: bd.BoundBox, by: Vec3 = (0.0, 0.0, 0.0)) -> bool:
    return all(lo_a + d < hi_b and lo_b < hi_a + d
               for lo_a, hi_a, lo_b, hi_b, d in zip(a.min, a.max, b.min, b.max, by))


def overlap_m3(a: bd.BoundBox, b: bd.BoundBox, by: Vec3 = (0.0, 0.0, 0.0)) -> float:
    """The volume two boxes share, `a` moved by `by`."""
    return math.prod(max(0.0, min(hi_a + d, hi_b) - max(lo_a + d, lo_b))
                     for lo_a, hi_a, lo_b, hi_b, d in zip(a.min, a.max, b.min, b.max, by))


def may_clash(a: bd.BoundBox, b: bd.BoundBox, by: Vec3 = (0.0, 0.0, 0.0)) -> bool:
    """Whether the solids in these boxes, `a` moved by `by`, can share more than CLASH_M3 (Task 13e, fix round 1): two
    solids share no more volume than their bounding boxes do, so where the boxes overlap by at most CLASH_M3 the solid
    boolean is skipped, with the same verdict (`tests/test_box_prefilter`)."""
    return overlap_m3(a, b, by) > CLASH_M3


def common_m3(a: bd.Shape, b: bd.Shape) -> float:
    """The volume the two solids share. Pinned to hand values for crossing and parallel cylinders, a cylinder and a box,
    and a swept wire and a box (`tests/test_curved_booleans.py`, host and Docker). OCC returns a wrong common volume for
    two partly overlapping SPHERES, on build123d 0.13 and 0.14 alike (the whole of one sphere, more than the other's
    volume: Task 13e fix round 2); no kit solid is a sphere, and a kit part that is would be misjudged here."""
    found = a.intersect(b)
    pieces = found if isinstance(found, list) else ([] if found is None else [found])
    return sum(piece.volume for piece in pieces)


def way_in(away_m: Vec3) -> list[Vec3]:
    """Offsets along the way, from the part's place outwards."""
    total = math.hypot(*away_m)
    if total == 0.0:
        return []
    count = math.ceil(total / LOOK_STEP_M)
    return [scaled(away_m, k / count) for k in range(1, count + 1)]


def _built(label: str, make: Callable[..., bd.Shape], *args: Any) -> bd.Shape:
    """`make(*args)`; a solid the geometry kernel cannot build is a kit that cannot be checked, named by its part
    (`kernel_errors`); any other error goes up."""
    try:
        return make(*args)
    except KERNEL_ERRORS as exc:
        raise KitUnavailable(f"the shape of part {label} could not be built by the geometry library: {exc}") \
            from exc


class Scene:
    """The kit's solids by label, with their boxes."""

    def __init__(self, parts: Sequence[KitPart], tubes: Sequence[TubePart], wraps: Sequence[TubePart],
                 strips: Sequence[LinearStock], settings: FabricationSettings) -> None:
        solids: dict[str, list[bd.Shape]] = {p.label: [_built(p.label, part_solid, p, settings)] for p in parts}
        solids.update({t.label: [_built(t.label, tube_solid, t)] for t in tubes})
        solids[OVERWRAP_LABEL] = [_built(OVERWRAP_LABEL, trimmed_wrap, t) for t in wraps]
        solids.update({s.label: [_built(s.label, strip_solid, s)] for s in strips if s.kind == "stringer"})
        self.solids: dict[str, list[Solid]] = {
            label: [(s, s.bounding_box()) for s in found] for label, found in solids.items()}

    def in_the_way(self, label: str, by_m: Vec3, others: Iterable[str]) -> Optional[str]:
        """The first of `others` that `label`, moved by `by_m`, would stand in."""
        for solid, box in self.solids[label]:
            moved = None
            for other in others:
                for obstacle, obstacle_box in self.solids[other]:
                    if not may_clash(box, obstacle_box, by_m):
                        continue
                    moved = moved or solid.moved(bd.Location(by_m))
                    if common_m3(moved, obstacle) > CLASH_M3:
                        return other
        return None

    def hits(self, body: bd.Shape, but_not: Sequence[str] = ()) -> tuple[str, ...]:
        """The labels of everything that stands in `body`; labels that start with one of `but_not` are left out."""
        box = body.bounding_box()
        return tuple(label for label, found in self.solids.items() if not label.startswith(tuple(but_not))
                     and any(may_clash(box, b) and common_m3(body, s) > CLASH_M3 for s, b in found))
