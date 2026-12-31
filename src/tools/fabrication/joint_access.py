"""Whether the battery comes out of a finished flat-sided pod, and whether a hand and a tool reach the wing bolts (SI,
aircraft frame). The wings are held on from inside, so they come off, and go on, only through an opening in the pod's
top: first the battery straight up, then through the same opening or another a hand and a key to each wing bolt.

Each move is followed through the kit's own solids, stringers and the other components included, as the space it
sweeps:
- the battery's box, from its place up until all of it is above the pod, from where it goes sideways. It goes back in
  the same way down;
- each lid, up by the thickness of the hand that lifts it: the GPS stands on a mast between them;
- each wing bolt with its washer: along its own line until its tip is clear of the side plate, on inwards until it is
  under the opening, and up;
- a flat hand (HAND_M), through the opening down to the bolt's height;
- the key's long arm (KEY_ARMS_M), its short arm in the bolt's head: a hexagon has to turn by a sixth to be gripped
  again, so the arm needs KEY_TURN_DEG in one go with its end outside the pod.
The pod's cover stops everything outside its openings.
"""

import math
from typing import Final, Mapping, Optional, Protocol, Sequence

import build123d as bd

from src.tools.aero_cad.placed import PlacedComponent
from src.tools.electrical.placement import BATTERY_NAME, EXTERNAL_NAMES
from src.tools.fabrication.bolt_stock import BoltSize
from src.tools.fabrication.formers import Mount
from src.tools.fabrication.joint_scene import CLASH_M3, Scene, box_solid, common_m3, may_clash, scaled
from src.tools.fabrication.kit import TubePart, Vec3, WingBolt
from src.tools.fabrication.refusals import PodSide
from src.tools.fabrication.wing_retention import BOLT_HEAD_STACK_M
from src.units import MM_PER_M

SIDE_NAMES: Final[dict[int, str]] = {1: "R", -1: "L"}
HAND_M: Final[tuple[float, float]] = (0.100, 0.055)  # (width, thickness)
HAND_BASIS: Final[str] = (
    "MIL-STD-1472H (15 September 2020), read 2026-12-23, figure 57 'Arm and hand access dimensions', 'Minimal one-hand "
    "access opening without visual access', 'Empty hand, to wrist': 'Bare hand, flat 55 mm (2 in) [height] 100 mm "
    "(4 in) [width]'")
KEY_ARMS_M: Final[Mapping[str, tuple[float, float, float]]] = {  # bolt: (long arm, short arm, across corners)
    "M2.5": (0.052, 0.018, 0.00225), "M3": (0.0585, 0.0205, 0.00282), "M4": (0.066, 0.023, 0.00339),
    "M5": (0.074, 0.029, 0.00453)}
KEY_BASIS: Final[str] = (
    "ISO 2936:2014, table 1 (the publisher's sample pages, read 2026-12-23): standard long arm l1 and short arm l2 of "
    "the 2, 2.5, 3 and 4 mm keys, and their greatest width across corners. Stand-in: that the nylon wing bolts have a "
    "hexagon socket of the size ISO 4762 screws have")
KEY_TURN_DEG: Final[float] = 60.0  # a hexagon's sixth
KEY_LOOK_DEG: Final[float] = 3.0
KEY_LEAN_DEG: Final[float] = 75.0  # further from upright the arm stays inside the pod
ABOVE_POD_M: Final[float] = 0.010
CLEAR_M: Final[float] = 0.0005  # what slides past an edge keeps this far off it
CLOSED_TOP: Final[str] = "the pod's top is closed"


class AccessFault(str):
    """A sentence on something that cannot get in or out, with the side of the pod that may cure it (`grows`; None:
    no pod does, e.g. no opening over a wing bolt). A `str`, so the build sheet joins it as before."""

    grows: Optional[PodSide]

    def __new__(cls, text: str, grows: Optional[PodSide] = "width") -> "AccessFault":
        made = super().__new__(cls, text)
        made.grows = grows
        return made
Span = tuple[float, float]


class Opening(Protocol):
    """An opening in the pod's flat top, `half_width_m` either side of the middle, and the lid over it."""

    label: str
    x0_m: float
    x1_m: float
    half_width_m: float
    lid_half_width_m: float

    @property
    def lid_m(self) -> Span: ...


def _within(opening: Opening, x_m: Span, y_m: Span) -> bool:
    return (opening.x0_m <= x_m[0] and x_m[1] <= opening.x1_m
            and max(abs(y_m[0]), abs(y_m[1])) <= opening.half_width_m)


def _items(components: Sequence[PlacedComponent]) -> list[tuple[str, bd.Shape, bd.BoundBox]]:
    """The components that stay in the pod or on it when the battery is out, with their boxes. Without a mass of its own
    only the GPS mast is a real one: the others are spaces to keep free."""
    solids = [(c.name, c.solid()) for c in components
              if not c.name.startswith(BATTERY_NAME) and (c.mass_kg > 0.0 or c.name in EXTERNAL_NAMES)]
    return [(name, solid, solid.bounding_box()) for name, solid in solids]


class _Pod:
    """The finished pod without its battery: its solids, its other components, its openings."""

    def __init__(self, scene: Scene, components: Sequence[PlacedComponent], openings: Sequence[Opening],
                 pod_height_m: float, lids: Sequence[str]) -> None:
        self.scene, self.items, self.openings = scene, _items(components), openings
        self.top_m, self.lids = 0.5 * pod_height_m, lids

    def in_the_way(self, body: bd.Shape, but_not: Sequence[str] = ()) -> list[str]:
        box = body.bounding_box()
        return [*self.scene.hits(body, (*self.lids, *but_not)),
                *(name for name, solid, own in self.items
                  if may_clash(box, own) and common_m3(body, solid) > CLASH_M3)]

    def over(self, x_m: float) -> Optional[Opening]:
        return next((o for o in self.openings if o.x0_m <= x_m <= o.x1_m), None)


def _battery_fault(pod: _Pod, battery: PlacedComponent) -> Optional[str]:
    low, high = (tuple(c + way * 0.5 * s for c, s in zip(battery.center_m, battery.size_m)) for way in (-1.0, 1.0))
    said = "the battery cannot be taken out or put in"
    if not any(_within(o, (low[0], high[0]), (low[1], high[1])) for o in pod.openings):
        where = CLOSED_TOP if not pod.openings else "no opening in the pod's top is over all of it"
        return f"{said}: {where}"
    out_m = pod.top_m + ABOVE_POD_M + battery.size_m[2]
    found = pod.in_the_way(box_solid(low, (*high[:2], out_m)))
    return f"{said}: {', '.join(found)} {'are' if len(found) > 1 else 'is'} in the way" if found else None


def _lid_fault(pod: _Pod, opening: Opening) -> Optional[str]:
    (x0, x1), half = opening.lid_m, opening.lid_half_width_m
    lid = box_solid((x0, -half, pod.top_m), (x1, half, pod.top_m + HAND_M[1]))
    found = [name for name, solid, own in pod.items
             if may_clash(lid.bounding_box(), own) and common_m3(lid, solid) > CLASH_M3]
    return (f"the lid {opening.label} cannot be taken off: {', '.join(found)} {'are' if len(found) > 1 else 'is'} "
            "in the way") if found else None


def _bolt_out(start: Vec3, axis: Vec3, bolt: WingBolt, washer_m: float) -> bd.Solid:
    """What a wing bolt with its washer sweeps along its own line until its tip is clear of the side plate. `start`:
    where that line leaves the plate's inner face; `axis`: along it, outwards."""
    inward = scaled(axis, -1.0)
    plane = bd.Plane(origin=bd.Vector(*start) + bd.Vector(*inward) * CLEAR_M, z_dir=inward)
    return bd.Solid.make_cylinder(0.5 * washer_m, bolt.length_m + BOLT_HEAD_STACK_M, plane)


def _bolt_up(pod: _Pod, opening: Opening, out: bd.Solid, start: Vec3, side: int, washer_m: float) -> list[bd.Solid]:
    """And from there: sideways until all of it is under the opening, when it is not, and up to above the pod."""
    box, half = out.bounding_box(), 0.5 * washer_m
    length = box.max.Y - box.min.Y
    outer = min(max(abs(box.min.Y), abs(box.max.Y)), opening.half_width_m - CLEAR_M)
    y = sorted((side * outer, side * (outer - length)))
    x = min(max(start[0], opening.x0_m + half + CLEAR_M), opening.x1_m - half - CLEAR_M)
    across = box_solid((min(box.min.X, x - half), min(y[0], box.min.Y), box.min.Z),
                       (max(box.max.X, x + half), max(y[1], box.max.Y), box.max.Z))
    up = box_solid((x - half, y[0], box.min.Z), (x + half, y[1], pod.top_m + ABOVE_POD_M))
    is_under = opening.half_width_m >= max(abs(box.min.Y), abs(box.max.Y)) and x == start[0]
    return [up] if is_under else [across, up]


def _hand_fault(pod: _Pod, opening: Opening, at: Vec3, side: int, washer_m: float) -> Optional[str]:
    """A flat hand down through the opening beside the bolt, either way round."""
    long, wide = opening.x1_m - opening.x0_m, 2.0 * opening.half_width_m
    ways = [(along, across) for along, across in (HAND_M, HAND_M[::-1]) if along <= long and across <= wide]
    if not ways:
        return (f"the opening {opening.label}, {long * MM_PER_M:.0f} x {wide * MM_PER_M:.0f} mm, is too small for a "
                f"hand ({HAND_M[0] * MM_PER_M:.0f} x {HAND_M[1] * MM_PER_M:.0f} mm)")
    met: list[str] = []
    for along, across in ways:
        x0 = min(max(at[0] - 0.5 * along, opening.x0_m), opening.x1_m - along)
        y = sorted((side * opening.half_width_m, side * (opening.half_width_m - across)))
        met = pod.in_the_way(box_solid((x0, y[0], at[2] + 0.5 * washer_m), (x0 + along, y[1], pod.top_m)))
        if not met:
            return None
    return f"{', '.join(met)} in a hand's way"


def _key_turn_deg(pod: _Pod, opening: Opening, at: Vec3, side: int, size: BoltSize) -> float:
    """The widest turn of the key's long arm in one go, its end outside the pod."""
    long_m, short_m, corners_m = KEY_ARMS_M[size.name]
    y = at[1] - side * (BOLT_HEAD_STACK_M + short_m)
    if abs(y) + 0.5 * corners_m > opening.half_width_m:
        return 0.0
    up_m, best, run = pod.top_m - at[2], 0.0, None
    for k in range(-int(KEY_LEAN_DEG / KEY_LOOK_DEG), int(KEY_LEAN_DEG / KEY_LOOK_DEG) + 1):
        lean = math.radians(k * KEY_LOOK_DEG)
        cross_x, edge = at[0] + up_m * math.tan(lean), 0.5 * corners_m / math.cos(lean)
        arm = bd.Solid.make_cylinder(0.5 * corners_m, long_m,
                                     bd.Plane(origin=(at[0], y, at[2]), z_dir=(math.sin(lean), 0.0, math.cos(lean))))
        is_free = (long_m * math.cos(lean) > up_m and opening.x0_m <= cross_x - edge and cross_x + edge <= opening.x1_m
                   and not pod.in_the_way(arm))
        run = (k if run is None else run) if is_free else None
        best = best if run is None else max(best, (k - run) * KEY_LOOK_DEG)
    return best


def _bolt_fault(pod: _Pod, side: int, tubes: Sequence[TubePart], mount: Mount, bolt: WingBolt,
                size: BoltSize) -> Optional[str]:
    name, hole = SIDE_NAMES[side], mount.holes.bolt
    said = f"the wing bolt of WM-{name} cannot be reached from outside"
    axis = next(t for t in tubes if t.label == f"PN-{name}").axis  # the pin runs along the wing as the bolt does
    start = (hole.x_m, side * mount.y_inner_m, hole.y_m - 0.5 * mount.sheet_m * abs(axis[2]))
    out, opening = _bolt_out(start, axis, bolt, size.washer_diameter_m), pod.over(start[0])
    met = pod.in_the_way(out)
    if opening is not None:
        met += [label for body in _bolt_up(pod, opening, out, start, side, size.washer_diameter_m)
                for label in pod.in_the_way(body)]
    if met:  # a part of the kit stands in the bolt's way: the arrangement, no pod
        return AccessFault(f"{said}: {', '.join(dict.fromkeys(met))} in its way out", None)
    if opening is None:  # no opening over the bolt: the hatches' rule, no pod
        return AccessFault(f"{said}: {CLOSED_TOP if not pod.openings else 'no opening in the pod is over it'}", None)
    hand = _hand_fault(pod, opening, start, side, size.washer_diameter_m)
    if hand is not None:
        return AccessFault(f"{said}: {hand}")
    turn = _key_turn_deg(pod, opening, start, side, size)
    if turn < KEY_TURN_DEG:
        return AccessFault(f"{said}: an L-shaped key can turn by {turn:.0f} degrees only, and a hexagon needs "
                           f"{KEY_TURN_DEG:.0f}")
    return None


def access_faults(scene: Scene, components: Sequence[PlacedComponent], openings: Sequence[Opening],
                  tubes: Sequence[TubePart], mount: Mount, bolt: WingBolt, size: BoltSize, pod_height_m: float,
                  lids: Sequence[str] = (), extra: Sequence[tuple[str, bd.Shape]] = ()) -> tuple[str, ...]:
    """A sentence for each thing that cannot get in or out of the finished pod; none when all can. `lids`: what is taken
    off first; `extra`: more that stays in the pod (the lids' nuts, review-17d)."""
    pod = _Pod(scene, components, openings, pod_height_m, lids)
    pod.items = [*pod.items, *((name, solid, solid.bounding_box()) for name, solid in extra)]
    batteries = [c for c in components if c.is_internal and c.name.startswith(BATTERY_NAME)]
    faults = [*(_lid_fault(pod, opening) for opening in openings),
              *(_battery_fault(pod, battery) for battery in batteries),
              *(_bolt_fault(pod, side, tubes, mount, bolt, size) for side in SIDE_NAMES)]
    return tuple(fault for fault in faults if fault is not None)
