"""How a flat-sided pod's wing joint goes together (SI, aircraft frame), and whether each part can get to its place.

The order (`steps`) is a list of moves. In each, parts that are already joined come in along a straight line to where
the kit has them, past everything that is in place by then. `blocked` follows every move and names what is in the way.
The wings come off by the same moves backwards. Whether the battery comes out of the finished pod, and a hand and a tool
reach the bolts that hold the wings, is `joint_access`'s question.

The sleeve has to be wrapped before the plates go on, because the cloth goes round it between them. So the box is built
on the bench round the sleeve, and is then let down onto the crutch: after the trays, which come from above too, and
before the other upper formers. The battery goes in last: a wing bolt needs its own length inside the pod to go in or
come out, and a battery beside the plates leaves less than that.

Not followed, because the kit's solids only stand for them: the tubes of the two sides, which are cut to one mitre in
the middle of the pod, and the ends of the wrap, which are trimmed parallel to the plates.
"""

from dataclasses import dataclass
from typing import Final, Iterable, Mapping, Sequence

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication import boom_mounts as bm
from src.tools.fabrication.belly_backing import BOARD_PREFIX, CORNER_PREFIX, PANEL_PREFIX
from src.tools.fabrication.cover_doublers import PREFIXES as COVER_PREFIXES
from src.tools.fabrication.flat_box import CLEAT_PREFIXES, FORE_SHEET_LABELS
from src.tools.fabrication.formers import Mount
from src.tools.fabrication.joint_access import SIDE_NAMES, AccessFault
from src.tools.fabrication.joint_scene import CLASH_M3, Scene, common_m3, may_clash, scaled, way_in
from src.tools.fabrication.kit import OVERWRAP_LABEL, KitPart, TubePart, Vec3, WingBolt
from src.tools.fabrication.motor_mount import crutch_gap_m
from src.tools.fabrication.nose_mount import (BOX_DOUBLER_LABELS, BOX_LABELS, CAMERA_PLATE, CHEEK_PREFIX, FIREWALL_LABELS, SHELF,
                                               CAP_LABELS, DOUBLER, STOP_LABELS,
                                               STRIP_PREFIX, nose_label)
from src.tools.fabrication.slider_mounts import RAIL_PREFIX, STOP_ENDS
from src.tools.fabrication.tubes import FIT_EPS_M
from src.tools.fabrication.wing_box_bosses import PIN_BOSS_LABELS
from src.units import MM_PER_M

CLEAR_M: Final[float] = 0.010  # a part starts this far clear of what it slides onto
TRAY_PREFIX: Final[str] = "P-"  # `fittings._tray`
BOOM_MOUNT_PREFIX: Final[str] = "BM-"


@dataclass(frozen=True)
class Move:
    """Parts that come in together from `away_m`, an offset from their place."""

    text: str
    labels: tuple[str, ...]
    away_m: Vec3 = (0.0, 0.0, 0.0)  # all zero: they are there from the start
    is_on_bench: bool = False  # beside the pod, whose parts are not in the way there


def _station(part: KitPart) -> float:
    return part.location.position.X


def _and(labels: Sequence[str]) -> str:
    return " and ".join(filter(None, (", ".join(labels[:-1]), labels[-1])))


def _is_upper(part: KitPart) -> bool:
    box = part.outline.bounding_box()
    return part.family == "former" and box.max.Y > abs(box.min.Y)


def _on_the_bench(parts: Sequence[KitPart], mount: Mount, sleeve: Mapping[int, TubePart]) -> list[Move]:
    """The box round its sleeve."""
    uppers = sorted((p for p in parts if _is_upper(p)), key=_station)
    fore = tuple(p.label for p in uppers if mount.x_min_m - FIT_EPS_M <= _station(p) < mount.body_x_m[0] - FIT_EPS_M)
    through = [p for p in uppers if mount.body_x_m[0] - FIT_EPS_M <= _station(p) < mount.body_x_m[1] - FIT_EPS_M]
    pin = tuple(p.label for p in uppers if abs(_station(p) - mount.body_x_m[1]) <= FIT_EPS_M)
    moves = [Move("glue the mitre of the sleeves SK-R and SK-L on a straight jig and wrap the cloth round it, its "
                  "edges parallel to the plates; let it cure",
                  ("SK-R", "SK-L", OVERWRAP_LABEL), is_on_bench=True)]
    for side, name in SIDE_NAMES.items():
        tube = sleeve[side]
        moves += [Move(f"glue {FORE_SHEET_LABELS[side]} on WM-{name}, then slide WM-{name} onto the end of SK-{name} "
                       "until it stands at the wrap; glue it to the sleeve", (f"WM-{name}", FORE_SHEET_LABELS[side]),
                       scaled(tube.axis, tube.length_m + CLEAR_M), is_on_bench=True)]
    for station in sorted({_station(p) for p in through}):
        labels = tuple(p.label for p in through if _station(p) == station)
        moves += [Move(f"slide {' and '.join(labels)} onto both plates from behind", labels,
                       (mount.x_max_m - station + CLEAR_M, 0.0, 0.0), is_on_bench=True)]
    moves += [Move(f"push {', '.join(fore)}{', glued together,' if len(fore) > 1 else ''} onto the fore tabs", fore,
                   (-(mount.body_x_m[0] - mount.x_min_m) - CLEAR_M, 0.0, 0.0), is_on_bench=True),
              Move(f"push {' and '.join(pin)} onto the aft tabs", pin,
                   (mount.x_max_m - mount.body_x_m[1] + CLEAR_M, 0.0, 0.0), is_on_bench=True)]
    small = [label for pair in (*CLEAT_PREFIXES.values(), *PIN_BOSS_LABELS) for label in
             (p.label for p in parts if p.label.startswith(pair))]
    for side, name in SIDE_NAMES.items():
        labels = tuple(label for label in small if label.startswith(f"WM-{name}"))
        if labels:
            moves += [Move(f"glue {', '.join(labels)} in their corners on the inner face of WM-{name}", labels,
                           (0.0, -side * 2.0 * CLEAR_M, 0.0), is_on_bench=True)]
    return moves


def _has_nose(parts: Sequence[KitPart]) -> bool:
    return any(p.label.startswith(CHEEK_PREFIX) for p in parts)


def _nose(parts: Sequence[KitPart]) -> list[Move]:
    """A blunt nose (`nose_mount`), on the crutch and the lower formers: the cheeks from the sides with their hangers,
    the strips behind them, the firewall from ahead, the camera's plate from above."""
    if not _has_nose(parts):
        return []
    there, moves = {p.label for p in parts}, []

    def of(*labels: str) -> tuple[str, ...]:
        return tuple(label for label in labels if label in there)
    for side, name in SIDE_NAMES.items():
        cheek, hangers = f"{CHEEK_PREFIX}{name}", of(f"CM-{name}1", f"CM-{name}2")
        sheets = (cheek, *of(f"{cheek}b"))
        inner = sheets[-1]
        glued = f"glue {_and(sheets)} face to face, square; " if len(sheets) > 1 else ""
        first = f"glue {_and(hangers)} on the inner face of {inner}, right above its middle; " if hangers else ""
        moves += [Move(f"{glued}{first}glue {cheek} into the notch in the crutch's edge, its end against the first "
                       "former", (*sheets, *hangers), (0.0, side * 2.0 * CLEAR_M, 0.0))]
        strips = [of(*(f"{STRIP_PREFIX}{name}{n}" for n in numbers))
                  for numbers in (("5",), ("6",), ("3", "3b", "3c", "4", "4b", "4c"))]
        ways = ((0.0, 0.0, 2.0 * CLEAR_M), (0.0, 0.0, -2.0 * CLEAR_M), (0.0, -side * 2.0 * CLEAR_M, 0.0))
        words = ("on the crutch", "under it", "against the former")
        moves += [Move(f"glue {_and(labels)} in the corner of {cheek} {where}", labels, way)
                  for labels, way, where in zip(strips, ways, words)]
    behind = ("1", "1b", "1c", "2", "2b", "2c")
    corners = of(*(f"{STRIP_PREFIX}{name}{n}" for name in SIDE_NAMES.values() for n in behind))
    moves += [Move(f"glue {_and(FIREWALL_LABELS)} together and from ahead onto the tabs of both cheeks",
                   FIREWALL_LABELS, (-2.0 * CLEAR_M, 0.0, 0.0))]
    moves += [Move(f"glue {_and([c for c in corners if c.startswith(STRIP_PREFIX + name)])} in the corners behind the "
                   "firewall", tuple(c for c in corners if c.startswith(STRIP_PREFIX + name)),
                   (0.0, -side * 2.0 * CLEAR_M, 0.0)) for side, name in SIDE_NAMES.items()]
    tray, stop = of(SHELF, DOUBLER), of(*STOP_LABELS)
    if tray:  # task 17d: the steering servo's tray behind the firewall, before the cover closes the nose
        moves += [Move(f"glue {DOUBLER} on {SHELF}, then from below glue them on edge to the right cheek, {SHELF}'s "
                       "arm to the corner strips' inner face and the firewall's back face", tray,
                       (0.0, 0.0, -2.0 * CLEAR_M))]
    if stop:
        moves += [Move(f"glue {_and(stop)} face to face, and from the pod's middle onto the right cheek under "
                       f"{SHELF}", stop, (0.0, -2.0 * CLEAR_M, 0.0))]
    cap = of(*CAP_LABELS)
    if cap:  # review-17d I4: the tray held between the stop and the cap
        moves += [Move(f"glue {_and(cap)} face to face, and from the pod's middle onto the right cheek on {DOUBLER}, "
                       f"right over {_and(stop)}", cap, (0.0, -2.0 * CLEAR_M, 0.0))]
    box = of(*BOX_LABELS, *BOX_DOUBLER_LABELS)
    if box:
        moves += [Move(f"glue {_and(box[1:])} into {box[0]} on the bench, square, and from ahead push them through the "
                       "firewall and glue them", box, (-2.0 * CLEAR_M, 0.0, 0.0))]
    plate = of(CAMERA_PLATE)
    if plate:
        moves += [Move(f"glue {CAMERA_PLATE} from above onto the hangers' tabs", plate, (0.0, 0.0, 2.0 * CLEAR_M))]
    if box:  # last of the nose, where it is done: before the cowl, as the build sheet's nose words say
        # (`nose_checks._motor_words`); its screws are turned through the box's open top and bottom
        moves += [Move(f"screw the motor on {box[0]} from behind with its hexagon head screws, before the cowl goes "
                       "on", ())]
    return moves


def _bulkheads_text(parts: Sequence[KitPart], settings: FabricationSettings) -> str:
    """Where the firewall goes: on the crutch's front end only where it touches it."""
    gap_m, texts = crutch_gap_m(parts, settings), []
    if _has_nose(parts):
        texts += ["the firewall comes with the nose, next"]
    elif gap_m > 0.0:
        texts += [f"FW-1a and FW-1b, glued face to face, stand {gap_m * MM_PER_M:.0f} mm ahead of the crutch, so they "
                  "can only be glued into the nose of the cover when that goes on"]
    else:
        texts += ["glue FW-1a and FW-1b together and onto the crutch's front end"]
    if any(p.label.startswith(BOOM_MOUNT_PREFIX) for p in parts):
        texts += ["The tail boom's come after the upper formers"]
    return ". ".join(texts)


def _boom(parts: Sequence[KitPart], tubes: Sequence[TubePart], pod_height_m: float) -> list[Move]:
    """The tail boom with its two mounts (`boom_mounts`), on the crutch and the formers, before the cover."""
    boom, by_label = next((t for t in tubes if t.role == "tail_boom"), None), {p.label: p for p in parts}
    full, cone = bm.FULL_MOUNT, bm.CONE_MOUNT
    if boom is None or full not in by_label or cone not in by_label:
        return []
    rings, strips = ([p.label for p in bm.labelled(parts, prefix)] for prefix in (bm.RING_PREFIX, bm.STRIP_PREFIX))
    out_m = _station(by_label[full]) - boom.start_m[0] + 2.0 * CLEAR_M
    return [Move(f"from behind push {full} onto the two fingers of the crutch and glue it, square to it", (full,),
                 (2.0 * CLEAR_M, 0.0, 0.0)),
            Move(f"glue {_and(rings)} together, let them down into the crutch's slot and glue them on the front of {full}; "
                 "until the glue is hard keep the boom through all of them, its end wrapped in thin film", tuple(rings),
                 (0.0, 0.0, pod_height_m)),
            Move(f"glue {_and(strips)} on the front of {cone}, thread it on the front end of {boom.label}, the tail on "
                 f"the other end, and push the boom from behind through {full} and the collar until 2 mm of it stand "
                 "out; glue it there and set the tail square, as the note on the tail boom says",
                 (boom.label, cone, *strips), (out_m, 0.0, 0.0))]


def _stops(parts: Sequence[KitPart]) -> tuple[str, ...]:
    """What keeps the battery from sliding fore and aft: its place is known only when the aircraft balances."""
    return tuple(p.label for p in parts if p.label.startswith(RAIL_PREFIX) and p.label.endswith(STOP_ENDS))


def _in_the_pod(parts: Sequence[KitPart], pod_height_m: float, bench: Iterable[Move],
                settings: FabricationSettings) -> list[Move]:
    joined = tuple(label for move in bench for label in move.labels)
    later = nose_label if _has_nose(parts) else (lambda _: False)
    below = tuple(p.label for p in parts if not later(p.label) and not p.label.startswith(BOOM_MOUNT_PREFIX)
                  and (p.family in ("crutch", "bulkhead") or (p.family == "former" and not _is_upper(p))))
    trays = tuple(p.label for p in parts if p.label.startswith(TRAY_PREFIX))
    on_trays = tuple(p.label for p in parts if p.label.startswith(RAIL_PREFIX) and p.label not in _stops(parts))
    first = f"glue {_and(on_trays)} on their trays; " if on_trays else ""
    others = tuple(p.label for p in sorted(parts, key=_station) if _is_upper(p) and p.label not in joined)
    down = (0.0, 0.0, pod_height_m)
    return [Move(f"glue the lower formers under the crutch. The bulkheads: {_bulkheads_text(parts, settings)}", below),
            *_nose(parts),
            *([Move(f"{first}let {_and(trays)} down through the crutch's openings and glue them on the lower formers",
                    (*trays, *on_trays), down)] if trays else []),
            Move("let the box down onto the crutch, its formers' tabs into their slots, and glue it", joined, down),
            *([Move(f"glue the other upper formers, {_and(others)}, onto the crutch, their tabs in their slots", others,
                    down)] if others else [])]


def _at_the_cover(parts: Sequence[KitPart]) -> list[Move]:
    """The cover's doublers go on from outside, over the ends of the sleeve."""
    found = {side: tuple(p.label for p in parts if p.label.startswith(prefix)) for side, prefix in
             COVER_PREFIXES.items()}
    return [Move(f"glue {_and(labels)} against the formers from outside, {_sleeve_sheet(labels, COVER_PREFIXES[side])} "
                 "over the end of the sleeve; the sheets go into the notches in the crutch's edge", labels,
                 (0.0, side * 2.0 * CLEAR_M, 0.0))
            for side, labels in found.items() if len(labels) > 1]


def _sleeve_sheet(labels: Sequence[str], prefix: str) -> str:
    """The doubler with the sleeve's hole (`cover_doublers`' second), whether or not a cheek took the first's place. One
    the kit does not have is said so here, and the cover's own check names what its absence costs (rb-faults (g): this
    stopped the whole wing box report on a StopIteration)."""
    found = next((label for label in labels if label.endswith("2")), None)
    if found is not None:
        return found
    return f"the doubler with the sleeve's hole ({prefix}2, which the kit does not have)"


def _belly_backing(parts: Sequence[KitPart]) -> list[Move]:
    """The plywood behind a foam aircraft's belly pad, before the cover goes on: the boards from the sides, the rest from
    below."""
    moves = [Move(f"glue {label} into the notches of the lower formers and under the crutch, flush with the formers' "
                  "edges", (label,), (0.0, side * 2.0 * CLEAR_M, 0.0))
             for side, name in SIDE_NAMES.items() for label in (f"{BOARD_PREFIX}{name}",)
             if any(p.label == label for p in parts)]
    for prefix, what in ((CORNER_PREFIX, "against the boards' lower edges"), (PANEL_PREFIX, "between the formers")):
        labels = tuple(p.label for p in parts if p.label.startswith(prefix))
        if labels:
            moves += [Move(f"from below glue {_and(labels)} {what}", labels, (0.0, 0.0, -2.0 * CLEAR_M))]
    return moves


def steps(parts: Sequence[KitPart], tubes: Sequence[TubePart], mount: Mount, bolt: WingBolt, pod_height_m: float,
          settings: FabricationSettings, lids: Sequence[str] = (), straps: Sequence[str] = ()) -> tuple[Move, ...]:
    """The order of assembly. The stringers and the cover, which no move here has to pass, go on between the box and
    the wings. `lids`: the hatches'; `straps`: the battery's."""
    sleeve = {side: next(t for t in tubes if t.label == f"SK-{name}") for side, name in SIDE_NAMES.items()}
    bench = _on_the_bench(parts, mount, sleeve)
    moves = [*bench, *_in_the_pod(parts, pod_height_m, bench, settings), *_boom(parts, tubes, pod_height_m),
             *_at_the_cover(parts),
             *_belly_backing(parts)]
    for side, name in SIDE_NAMES.items():
        own = tuple(t.label for t in tubes if t.label.startswith((f"SP-{name}", f"PN-{name}")))
        reach = sleeve[side].length_m + CLEAR_M
        moves += [Move(f"once the stringers and the cover are on, with holes for the sleeve, the pin and the bolt, "
                       f"slide the {'right' if side > 0 else 'left'} wing on: its spar into SK-{name}, its pin "
                       f"PN-{name} into WM-{name}. Do not glue them in the pod", own,
                       scaled(sleeve[side].axis, reach))]
    close, clear = (f", and bolt {_and(lids)} on", f"take off {', '.join(lids)}, take the battery out") if lids else (
        "", "take the battery out")
    stops = _stops(parts)
    last = [Move(f"balance the aircraft with everything in it, as the note on balance says; then mark the battery's ends on "
                 f"its tray, take {_and(lids) if lids else 'the lid'} off and the battery out, glue {_and(stops)} on "
                 "the tray at the marks from above, put the battery back, and close the pod", stops,
                 (0.0, 0.0, pod_height_m))] if stops else []
    tied = f", pull {_and(straps)} tight over it" if straps else ""
    return (*moves, Move(f"from inside the pod put the {bolt.size_name} wing bolts with their washers through WM-R and "
                         "WM-L into the wings", ()),
            Move(f"put the battery in last{tied}{close}. To take the wings off, {clear}, undo the two bolts and "
                 "pull", ()), *last)


def order_note(moves: Sequence[Move]) -> str:
    return "Order of assembly of the wing joint: " + "; ".join(f"({n}) {move.text}" for n, move in enumerate(moves, 1))


# --------------------------------------------------------------------------------------------- the check ---
PLACE: Final[Vec3] = (0.0, 0.0, 0.0)


def blocked(moves: Sequence[Move], scene: Scene, tubes: Sequence[TubePart],
            components: Sequence[PlacedComponent]) -> tuple[str, ...]:
    """A sentence for each part that cannot get to its place in this order, or whose place is taken; none when all
    can. Each is an arrangement fault (`AccessFault` cured by no pod): a wider pod leaves the parts where they are."""
    bench: list[str] = []
    in_pod: list[str] = []
    faults: list[str] = []
    mitred = {side: tuple(t.label for t in tubes if t.label.startswith((f"SP-{name}", f"SK-{name}")))
              for side, name in SIDE_NAMES.items()}
    for move in moves:
        there = bench if move.is_on_bench else in_pod
        other_side = {label for side, labels in mitred.items() for label in labels
                      if set(move.labels) & set(mitred[-side])}
        others = [label for label in there if label not in move.labels and label not in other_side]
        for by in (PLACE, *way_in(move.away_m)):  # its own place first: a part 1 mm in another is in no step's way
            hits = ((label, scene.in_the_way(label, by, others)) for label in move.labels)
            found = next(((label, other) for label, other in hits if other is not None), None)
            if found is not None:
                faults.append(AccessFault(f"{found[0]} cannot get to its place: {found[1]} is in the way", None))
                break
        there += [label for label in move.labels if label not in there]
    wing = tuple(t.label for t in tubes if t.label.startswith(("SP-", "PN-")))
    inside = [(c.name, c.solid()) for c in components if c.is_internal]
    inside = [(name, item, item.bounding_box()) for name, item in inside]
    return (*faults, *(AccessFault(f"{label} runs into the {name}", None) for label in wing for solid, box in scene.solids[label]
                       for name, item, item_box in inside
                       if may_clash(box, item_box) and common_m3(solid, item) > CLASH_M3))
