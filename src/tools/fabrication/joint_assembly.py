"""How a flat-sided pod's wing joint goes together (SI, aircraft frame), and whether each part can get to its place.

The order (`steps`) is a list of moves. In each, parts that are already joined come in along a straight line to where
the kit has them, past everything that is in place by then. `blocked` follows every move and names what is in the way.
The wings come off by the same moves backwards, with the battery and the avionics in the pod.

The sleeve has to be wrapped before the plates go on, because the cloth goes round it between them. So the box is built
on the bench round the sleeve, and is then let down onto the crutch. The battery goes in last: a wing bolt needs its own
length inside the pod to go in or come out, and a battery beside the plates leaves less than that.

Not followed, because the kit's solids only stand for them: the tubes of the two sides, which are cut to one mitre in
the middle of the pod, and the ends of the wrap, which are trimmed parallel to the plates.
"""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Iterable, Mapping, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.electrical.placement import BATTERY_NAME
from src.tools.fabrication.flat_box import CLEAT_PREFIXES, FORE_SHEET_LABELS
from src.tools.fabrication.formers import Mount
from src.tools.fabrication.kit import OVERWRAP_LABEL, KitPart, TubePart, Vec3, WingBolt, part_solid, tube_solid
from src.tools.fabrication.tubes import FIT_EPS_M
from src.tools.fabrication.wing_box_bosses import PIN_BOSS_LABELS
from src.tools.fabrication.wing_retention import BOLT_HEAD_STACK_M

CLASH_M3: Final[float] = 1e-10  # 0.1 mm3: less is rounding
CLEAR_M: Final[float] = 0.010  # a part starts this far clear of what it slides onto
FIRST_STEP_M: Final[float] = 0.0005  # the way in is looked at from here outwards, each step half as long again
STEP_GROWTH: Final[float] = 1.5
SIDE_NAMES: Final[dict[int, str]] = {1: "R", -1: "L"}


@dataclass(frozen=True)
class Move:
    """Parts that come in together from `away_m`, an offset from their place."""

    text: str
    labels: tuple[str, ...]
    away_m: Vec3 = (0.0, 0.0, 0.0)  # all zero: they are there from the start


def _scaled(vector: Vec3, factor: float) -> Vec3:
    return vector[0] * factor, vector[1] * factor, vector[2] * factor


def _station(part: KitPart) -> float:
    return part.location.position.X


def _is_upper(part: KitPart) -> bool:
    box = part.outline.bounding_box()
    return part.family == "former" and box.max.Y > abs(box.min.Y)


def trimmed_wrap(wrap: TubePart) -> bd.Shape:
    """One half of the wrap with its ends upright: on the middle of the pod, and at its lap parallel to the plates."""
    lap, side = wrap.length_m * abs(wrap.axis[1]), math.copysign(1.0, wrap.axis[1])
    size = 4.0 * wrap.tube.od_m
    slab = bd.Pos(wrap.start_m[0], side * 0.5 * lap, wrap.start_m[2]) * bd.Box(size, lap, size)
    longer = dataclasses.replace(wrap, length_m=wrap.length_m + 2.0 * wrap.tube.od_m, start_m=tuple(
        s - wrap.tube.od_m * a for s, a in zip(wrap.start_m, wrap.axis)))
    return bd.Compound([piece for piece in tube_solid(longer).intersect(slab).solids()])


def _on_the_bench(parts: Sequence[KitPart], mount: Mount, sleeve: Mapping[int, TubePart]) -> list[Move]:
    """The box round its sleeve."""
    uppers = sorted((p for p in parts if _is_upper(p)), key=_station)
    fore = tuple(p.label for p in uppers if mount.x_min_m - FIT_EPS_M <= _station(p) < mount.body_x_m[0] - FIT_EPS_M)
    through = [p for p in uppers if mount.body_x_m[0] - FIT_EPS_M <= _station(p) < mount.body_x_m[1] - FIT_EPS_M]
    pin = tuple(p.label for p in uppers if abs(_station(p) - mount.body_x_m[1]) <= FIT_EPS_M)
    moves = [Move("glue the mitre of the sleeves SK-R and SK-L on a straight jig and wrap the cloth round it, its "
                  "edges parallel to the plates; let it cure",
                  ("SK-R", "SK-L", OVERWRAP_LABEL))]
    for side, name in SIDE_NAMES.items():
        tube = sleeve[side]
        moves += [Move(f"glue {FORE_SHEET_LABELS[side]} on WM-{name}, then slide WM-{name} onto the end of SK-{name} "
                       "until it stands at the wrap; glue it to the sleeve", (f"WM-{name}", FORE_SHEET_LABELS[side]),
                       _scaled(tube.axis, tube.length_m + CLEAR_M))]
    for station in sorted({_station(p) for p in through}):
        labels = tuple(p.label for p in through if _station(p) == station)
        moves += [Move(f"slide {' and '.join(labels)} onto both plates from behind", labels,
                       (mount.x_max_m - station + CLEAR_M, 0.0, 0.0))]
    moves += [Move(f"push {', '.join(fore)}, glued together, onto the fore tabs", fore,
                   (-(mount.body_x_m[0] - mount.x_min_m) - CLEAR_M, 0.0, 0.0)),
              Move(f"push {' and '.join(pin)} onto the aft tabs", pin,
                   (mount.x_max_m - mount.body_x_m[1] + CLEAR_M, 0.0, 0.0))]
    small = [label for pair in (*CLEAT_PREFIXES.values(), *PIN_BOSS_LABELS) for label in
             (p.label for p in parts if p.label.startswith(pair))]
    for side, name in SIDE_NAMES.items():
        labels = tuple(label for label in small if label.startswith(f"WM-{name}"))
        if labels:
            moves += [Move(f"glue {', '.join(labels)} in their corners on the inner face of WM-{name}", labels,
                           (0.0, -side * 2.0 * CLEAR_M, 0.0))]
    return moves


def _in_the_pod(parts: Sequence[KitPart], pod_height_m: float, bench: Iterable[Move]) -> list[Move]:
    joined = tuple(label for move in bench for label in move.labels)
    below = tuple(p.label for p in parts if p.family in ("crutch", "bulkhead") or
                  (p.family == "former" and not _is_upper(p)))
    return [Move("glue the lower formers under the crutch and the bulkheads to its ends", below),
            Move("let the box down onto the crutch, its formers' tabs into their slots, and glue it", joined,
                 (0.0, 0.0, pod_height_m))]


def steps(parts: Sequence[KitPart], tubes: Sequence[TubePart], mount: Mount, bolt: WingBolt,
          pod_height_m: float) -> tuple[Move, ...]:
    """The order of assembly. The stringers and the cover, which no move here has to pass, go on between the box and
    the wings."""
    sleeve = {side: next(t for t in tubes if t.label == f"SK-{name}") for side, name in SIDE_NAMES.items()}
    bench = _on_the_bench(parts, mount, sleeve)
    moves = [*bench, *_in_the_pod(parts, pod_height_m, bench)]
    for side, name in SIDE_NAMES.items():
        own = tuple(t.label for t in tubes if t.label.startswith((f"SP-{name}", f"PN-{name}")))
        reach = sleeve[side].length_m + CLEAR_M
        moves += [Move(f"once the stringers and the cover are on, with holes for the sleeve, the pin and the bolt, "
                       f"slide the {'right' if side > 0 else 'left'} wing on: its spar into SK-{name}, its pin "
                       f"PN-{name} into WM-{name}. Do not glue them in the pod", own,
                       _scaled(sleeve[side].axis, reach))]
    return (*moves, Move(f"from inside the pod put the {bolt.size_name} wing bolts with their washers through WM-R and "
                         "WM-L into the wings", ()),
            Move("put the battery in last. To take the wings off, take the battery out, undo the two bolts and "
                 "pull", ()))


def order_note(moves: Sequence[Move]) -> str:
    return "Order of assembly of the wing joint: " + "; ".join(f"({n}) {move.text}" for n, move in enumerate(moves, 1))


# --------------------------------------------------------------------------------------------- the check ---
def _boxes_meet(a: bd.BoundBox, b: bd.BoundBox, by: Vec3) -> bool:
    return all(lo_a + d < hi_b and lo_b < hi_a + d
               for lo_a, hi_a, lo_b, hi_b, d in zip(a.min, a.max, b.min, b.max, by))


def _common_m3(a: bd.Shape, b: bd.Shape) -> float:
    found = a.intersect(b)
    pieces = found if isinstance(found, list) else ([] if found is None else [found])
    return sum(piece.volume for piece in pieces)


def _way_in(away_m: Vec3) -> list[Vec3]:
    """Offsets along the way, from the part's place outwards."""
    total = math.hypot(*away_m)
    if total == 0.0:
        return []
    distances, at = [], FIRST_STEP_M
    while at < total:
        distances, at = [*distances, at], at * STEP_GROWTH
    return [_scaled(away_m, d / total) for d in (*distances, total)]


class _Scene:
    """The kit's solids by label, with their boxes."""

    def __init__(self, parts: Sequence[KitPart], tubes: Sequence[TubePart], wraps: Sequence[TubePart],
                 settings: FabricationSettings) -> None:
        solids: dict[str, list[bd.Shape]] = {p.label: [part_solid(p, settings)] for p in parts}
        solids.update({t.label: [tube_solid(t)] for t in tubes})
        solids[OVERWRAP_LABEL] = [trimmed_wrap(t) for t in wraps]
        self.solids: dict[str, list[tuple[bd.Shape, bd.BoundBox]]] = {
            label: [(s, s.bounding_box()) for s in found] for label, found in solids.items()}

    def in_the_way(self, label: str, by_m: Vec3, others: Iterable[str]) -> Optional[str]:
        for solid, box in self.solids[label]:
            moved = None
            for other in others:
                for obstacle, obstacle_box in self.solids[other]:
                    if not _boxes_meet(box, obstacle_box, by_m):
                        continue
                    moved = moved or solid.moved(bd.Location(by_m))
                    if _common_m3(moved, obstacle) > CLASH_M3:
                        return other
        return None


def _bolt_paths(tubes: Sequence[TubePart], mount: Mount, washer_m: float, length_m: float) -> dict[str, bd.Solid]:
    """The room each wing bolt needs inside the pod to go in: its washer's circle, as long as the bolt and its head."""
    hole = mount.holes.bolt
    paths = {}
    for side, name in SIDE_NAMES.items():
        axis = next(t for t in tubes if t.label == f"PN-{name}").axis  # the pin runs along the wing as the bolt does
        start = (hole.x_m, side * mount.y_inner_m, hole.y_m - 0.5 * mount.sheet_m * abs(axis[2]))
        inward = _scaled(axis, -1.0)
        plane = bd.Plane(origin=bd.Vector(*start) + bd.Vector(*inward) * FIRST_STEP_M, z_dir=inward)
        paths[name] = bd.Solid.make_cylinder(0.5 * washer_m, length_m + BOLT_HEAD_STACK_M, plane)
    return paths


def blocked(moves: Sequence[Move], parts: Sequence[KitPart], tubes: Sequence[TubePart], wraps: Sequence[TubePart],
            components: Sequence[PlacedComponent], mount: Mount, bolt: WingBolt, washer_m: float,
            settings: FabricationSettings) -> tuple[str, ...]:
    """A sentence for each part that cannot get to its place in this order; none when all can."""
    scene = _Scene(parts, tubes, wraps, settings)
    inside = [(c.name, c.solid()) for c in components if c.is_internal]
    there: list[str] = []
    faults: list[str] = []
    mitred = {side: tuple(t.label for t in tubes if t.label.startswith((f"SP-{name}", f"SK-{name}")))
              for side, name in SIDE_NAMES.items()}
    for move in moves:
        for by in _way_in(move.away_m):
            other_side = {label for side, labels in mitred.items() for label in labels
                          if set(move.labels) & set(mitred[-side])}
            others = [label for label in there if label not in move.labels and label not in other_side]
            hits = ((label, scene.in_the_way(label, by, others)) for label in move.labels)
            found = next(((label, other) for label, other in hits if other is not None), None)
            if found is not None:
                faults.append(f"{found[0]} cannot get to its place: {found[1]} is in the way")
                break
        there += [label for label in move.labels if label not in there]
    wing = tuple(t.label for t in tubes if t.label.startswith(("SP-", "PN-")))
    for label in wing:
        for solid, _ in scene.solids[label]:
            faults += [f"{label} runs into the {name}" for name, item in inside if _common_m3(solid, item) > CLASH_M3]
    fixed = [(name, item) for name, item in inside if not name.startswith(BATTERY_NAME)]
    for name, path in _bolt_paths(tubes, mount, washer_m, bolt.length_m).items():
        box = path.bounding_box()
        near = [(label, s) for label in there for s, b in scene.solids[label] if _boxes_meet(box, b, (0.0, 0.0, 0.0))]
        faults += [f"the wing bolt of WM-{name} cannot be put in from inside: {label} is in the way"
                   for label, solid in (*near, *fixed) if _common_m3(path, solid) > CLASH_M3]
    return tuple(faults)
