"""What holds the battery, the avionics and a camera in a flat-sided pod (SI, aircraft frame), and whether it is strong
enough.

**The parts.** Each part in the pod stands on its tray `P-<name>` (`fittings`), a 3 mm plywood plate glued on the lower
formers, whose openings end right under it (`formers`); every tray gets two formers at least
(`fuselage_parts.under_trays`). On top of a tray, all in the half gap round what stands on it, which every other part
keeps clear of anyway:
- `TR-<name>R`, `TR-<name>L`: two rails on edge along its sides. They stiffen it, and stop the battery sideways. The
  avionics' tray gets them only where it needs them. Their height is the least of RAIL_HEIGHTS_M that is enough.
- `TR-<name>F`, `TR-<name>B`: two strips across the ends of the battery's tray, that stop it fore and aft.
- `BS-1`: a hook-and-loop strap over the battery, down through two slots in its tray, between battery and rails, and
  under the tray. It stands as near the battery's middle as the formers and whatever else is under the tray let it.

- `F-nnL2`, `F-nnL3`: more sheets on a lower former whose strip under a tray is too weak (`tray_floor`). Not on a foam
  aircraft, where the boards behind the belly are let into single formers.

**The loads.** The limit load factor every way, upside down included, with the kit's safety factor. On a foam aircraft
also a belly landing, which pushes everything down: the figures are stand-ins until the landing's own report has them
(`LANDING_G_BASIS`). Tray and rails are one beam along the pod, glued to every former the tray crosses. Which former
gets how much depends on whether the beam or the formers give way more. Nobody knows, so both ends of that are looked
at, a stiff beam on yielding formers and a yielding beam on stiff ones, and the worse counts in every check.

**Not checked** (`NOT_CHECKED`, on the build sheet): what holds each avionics box to its tray, and the mount of a camera
outside the pod, for which the kit has no part (but in a blunt nose: `nose_mount`)."""

import dataclasses
import math
from dataclasses import dataclass
from typing import Callable, Final, Mapping, Optional, Sequence

import build123d as bd
import numpy as np

from src.schemas.fabrication import FabricationSettings
from src.schemas.requirements import EPP_WING
from src.schemas.state import SizingOutput
from src.tools.aero_cad.camera_fit import nose_leg_fault
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PAYLOAD_NAME
from src.tools.electrical.placement import BATTERY_NAME
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication import strap_stock, tray_floor, tray_holes
from src.tools.fabrication.formers import plane_location
from src.tools.fabrication.joint_scene import CLASH_M3, box_solid, common_m3, may_clash
from src.tools.fabrication.kit import Kit, KitPart, Strap, part_solid
from src.tools.fabrication.load_case_basis import PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.rib_outline import common, rect_face, shape_area, single_face
from src.tools.fabrication.side_plate_tabs import BENDING_FACTOR, PEAK_SHEAR, TabCheck
from src.tools.fabrication.tubes import FIT_EPS_M, MIN_WEB_M
from src.tools.fabrication.wood_basis import BIRCH_FLAT_CRUSH_PA, BIRCH_PLY_PLANAR_SHEAR_PA
from src.units import G0, MM_PER_M

LANDING_G: Final[float] = 59.0  # at the battery and the avionics' tray
LANDING_CAMERA_G: Final[float] = 85.0  # at a camera in the nose, or in the pod
LANDING_G_BASIS: Final[str] = (
    "stand-ins, 2026-12-24: re-review of Task 10, top of the range over foam stiffness. The nose comes down after the "
    "runners have crushed, and that is harder than the runners' own peak")

STRAP_WIDTHS_M: Final[tuple[float, ...]] = (0.020, 0.025)  # the stock's, narrowest first: the one that holds is cut
STRAP_WIDTH_M: Final[float] = STRAP_WIDTHS_M[0]
STRAP_THICKNESS_M: Final[float] = 0.00165
STRAP_LAP_M: Final[float] = 0.075
STRAP_KG_M2: Final[float] = 0.55
STRAP_SHEAR_PA: Final[float] = 70e3
STRAP_WORN: Final[float] = 0.5  # of STRAP_SHEAR_PA is left after STRAP_CLOSURES
STRAP_CLOSURES: Final[int] = 100
STRAP_BREAK_N_M: Final[float] = 12e3
STRAP_BASIS: Final[str] = (
    "a 20 mm self-gripping strap, VELCRO brand ONE-WRAP or as strong, or the 25 mm one where the 20 mm does not hold "
    "(the same page sells it 13, 20 and 25 mm wide under one technical sheet, read again 2026-12-28; Task 13p; what is "
    "bought, a ready strap or a length cut from the fastener's roll: `strap_stock.STOCK_BASIS`). "
    "Thickness 1.35 +- 0.30 mm, weight 550 +- 60 "
    "g/m2, closure shear 'Minimum 7.0N/cm2' and 'Life Cycle: 50% loss after 100 cycles', the strength that counts: "
    "fscables.com/products/velcro-brand-one-wrap-straps.html, read 2026-12-24. The maker's own "
    "sheet (General Use ONE-WRAP, revision 5 of 27 August 2019) has 23 psi, 16 N/cm2, as an average and not for "
    "specification, so the distributor's minimum counts. Breaking strength 120 N/cm: a listing of RS Components, read "
    "only as a search result. A stand-in without a source: the 75 mm of overlap")
SLOT_WIDTH_M: Final[float] = 0.002  # across the pod, from the battery's side to the rail: the strap at its thickest
SLOT_SPARE_M: Final[float] = 0.0005  # either side of the strap along the pod
END_SPARE_M: Final[float] = 0.0005  # between the battery and the strips at its ends
RAIL_HEIGHTS_M: Final[tuple[float, ...]] = (0.006, 0.010, 0.015, 0.020, 0.030, 0.040)
RAIL_PUSH_M: Final[float] = 0.003  # how high above the tray the battery's side pushes a rail: its lower edge is there
PLACE_STEP_M: Final[float] = 0.001
LEAST_SEATS: Final[int] = 2
LOOKS: Final[int] = 200  # along a tray
SEAT_LOOK_M: Final[float] = 0.0005  # how far under a tray a former's top edge is measured
STRAP_LABEL: Final[str] = "BS-1"
TRAY_PREFIX: Final[str] = "P-"
RAIL_PREFIX: Final[str] = "TR-"
STOP_ENDS: Final[tuple[str, str]] = ("F", "B")  # fore and aft of the battery (`_ends`): glued last, once it balances
LEGS: Final[int] = 2  # of the strap, one on each side
RAILS: Final[int] = 2
FLIGHT: Final[str] = "the limit load factor"
LANDING: Final[str] = "a belly landing"
NOT_CHECKED: Final[tuple[str, ...]] = (
    "what holds each avionics box on its tray (tape or ties, which the kit does not name)",
    "what holds a power module that rides above the battery",
    "the glue of the lower formers under the trays to the crutch and the pod's cover",
    "the strap when it is wet or cold")
Span = tuple[float, float]


@dataclass(frozen=True)
class MountReport:
    """What holds the contents: every check, and each reason why the kit must not be flown."""

    checks: tuple[TabCheck, ...]
    faults: tuple[str, ...] = ()

    @property
    def fault(self) -> Optional[str]:
        return ". ".join(self.faults) or None


@dataclass(frozen=True)
class Tray:
    """A tray as cut, along the pod from its own middle. `seats`: (station, area) of the glue on each former; `rail_m`:
    how high the two rails on it are, 0 without them."""

    label: str
    item: PlacedComponent
    outline: bd.Face
    thickness_m: float
    seats: tuple[tuple[float, float], ...]
    rail_m: float = 0.0

    @property
    def span_m(self) -> Span:
        box = self.outline.bounding_box()
        return box.min.X, box.max.X

    def width_at(self, x_m: float) -> float:
        """The wood across the tray at a station."""
        line = bd.Edge.make_line((x_m, -1.0, 0.0), (x_m, 1.0, 0.0)).intersect(self.outline)
        pieces = line if isinstance(line, list) else ([] if line is None else [line])
        return sum(edge.length for piece in pieces for edge in piece.edges())

    def beam_at(self, x_m: float) -> "Beam":
        t, wide, high = self.thickness_m, self.width_at(x_m), self.rail_m
        plate, rails = wide * t, RAILS * t * high
        middle = (plate * 0.5 * t + rails * (t + 0.5 * high)) / (plate + rails) if plate + rails > 0.0 else 0.0
        second = (wide * t**3 + RAILS * t * high**3) / 12.0 + plate * (middle - 0.5 * t) ** 2 + rails * (
            t + 0.5 * high - middle) ** 2
        return Beam(plate, second, max(middle, t + high - middle), rails * abs(t + 0.5 * high - middle))


@dataclass(frozen=True)
class Beam:
    """A cross-section of tray and rails."""

    plate_m2: float
    second_m4: float
    furthest_m: float
    first_m3: float  # of the rails, about the middle: what their glue carries of the shear


# ------------------------------------------------------------------------------------------------ the parts ---
def is_battery(item: PlacedComponent) -> bool:
    return item.is_internal and item.name.startswith(BATTERY_NAME)


def _strap_boxes(item: PlacedComponent, at_m: float, sheet_m: float,
                 width_m: float = STRAP_WIDTH_M) -> list[bd.Solid]:
    """The room the strap takes, `at_m` behind the battery's middle: under the tray, beside the battery, over it
    (double, where it closes)."""
    (cx, cy, cz), (_, ly, lz), t = item.center_m, item.size_m, STRAP_THICKNESS_M
    x0, x1 = cx + at_m - 0.5 * width_m, cx + at_m + 0.5 * width_m
    out, low, top = 0.5 * ly + t, cz - 0.5 * lz - sheet_m, cz + 0.5 * lz
    sides = [box_solid((x0, cy + min(s * 0.5 * ly, s * out), low - t), (x1, cy + max(s * 0.5 * ly, s * out), top + t))
             for s in (1.0, -1.0)]
    return [box_solid((x0, cy - out, low - t), (x1, cy + out, low)), *sides,
            box_solid((x0, cy - out, top), (x1, cy + out, top + 2.0 * t))]


def _strap_place(item: PlacedComponent, tray: KitPart, kit: Kit, settings: FabricationSettings,
                width_m: float = STRAP_WIDTH_M) -> Optional[float]:
    """Nearest the battery's middle where the strap meets nothing, and if there is one leaves room beside it for two
    more sheets on a former (`tray_floor`); None when there is no such place."""
    sheet_m = settings.sheet_for(tray.family).thickness_m
    others = [part_solid(p, settings) for p in kit.parts if p.label != tray.label]
    boxed = [(solid, solid.bounding_box()) for solid in others]
    reach = 0.5 * (item.size_m[0] - width_m)
    steps = range(int(reach / PLACE_STEP_M) + 1)
    places = sorted((s * k * PLACE_STEP_M for k in steps for s in (1.0, -1.0)), key=lambda v: (abs(v), v))

    def is_free(at_m: float) -> bool:
        return not any(may_clash(body.bounding_box(), box) and common_m3(body, solid) > CLASH_M3
                       for body in _strap_boxes(item, at_m, sheet_m, width_m) for solid, box in boxed)
    room_m = (tray_floor.MOST_SHEETS - 1) * settings.sheet_for("former").thickness_m
    formers = [p.location.position.X for p in kit.parts if p.family == "former"]

    def has_room(at_m: float) -> bool:
        x0, x1 = (item.center_m[0] + at_m + way * 0.5 * width_m for way in (-1.0, 1.0))
        former_t = settings.sheet_for("former").thickness_m
        return all(x + former_t + room_m <= x0 or x - room_m >= x1 for x in formers)
    free = [at_m for at_m in places if is_free(at_m)]
    return next((at_m for at_m in free if has_room(at_m)), free[0] if free else None)


def _slots(item: PlacedComponent, at_m: float, width_m: float = STRAP_WIDTH_M) -> list[bd.Face]:
    half_x, y0 = 0.5 * width_m + SLOT_SPARE_M, 0.5 * item.size_m[1]
    return [rect_face(at_m - half_x, min(s * y0, s * (y0 + SLOT_WIDTH_M)), at_m + half_x,
                      max(s * y0, s * (y0 + SLOT_WIDTH_M))) for s in (1.0, -1.0)]


def _rails(item: PlacedComponent, tray: KitPart, high_m: float, sheet_m: float) -> list[KitPart]:
    """Flush with the tray's long edges, in the tray's whole length."""
    box, top = tray.outline.bounding_box(), tray.location.position.Z + sheet_m
    (cx, cy, _), name = item.center_m, f"{RAIL_PREFIX}{item.name}"
    return [KitPart(f"{name}{letter}", tray.family, rect_face(cx + box.min.X, top, cx + box.max.X, top + high_m),
                    plane_location((0.0, cy + (outer if side > 0 else -outer + sheet_m), 0.0), (1.0, 0.0, 0.0),
                                   (0.0, -1.0, 0.0)))
            for side, letter, outer in ((1, "R", box.max.Y), (-1, "L", -box.min.Y))]


def _ends(item: PlacedComponent, tray: KitPart, sheet_m: float) -> list[KitPart]:
    """Across both ends of the battery, between the rails."""
    box, (long, wide, _) = tray.outline.bounding_box(), item.size_m
    half_y, x0 = 0.5 * wide + SLOT_WIDTH_M, 0.5 * long + END_SPARE_M
    on_tray, name = bd.Location((0.0, 0.0, sheet_m)) * tray.location, f"{RAIL_PREFIX}{item.name}"
    return [KitPart(f"{name}F", tray.family, rect_face(box.min.X, -half_y, -x0, half_y), on_tray),
            KitPart(f"{name}B", tray.family, rect_face(x0, -half_y, box.max.X, half_y), on_tray)]


def _strap(item: PlacedComponent, at_m: float, sheet_m: float, width_m: float = STRAP_WIDTH_M) -> Strap:
    (_, ly, lz), (cx, cy, cz) = item.size_m, item.center_m
    round_m = 2.0 * (ly + lz + sheet_m) + 8.0 * STRAP_THICKNESS_M
    return Strap(STRAP_LABEL, width_m, STRAP_THICKNESS_M, round_m + STRAP_LAP_M, STRAP_KG_M2,
                 (cx + at_m, cy, cz - 0.5 * lz - sheet_m), (ly, lz + sheet_m))


# ----------------------------------------------------------------------------------------------- the checks ---
def _seats(part: KitPart, item: PlacedComponent, kit: Kit,
           settings: FabricationSettings) -> tuple[tuple[float, float], ...]:
    """Where the tray stands on a former's top edge: (station from the tray's middle, glued area)."""
    box, (cx, cy, _) = part.outline.bounding_box(), item.center_m
    low = part.location.position.Z
    t = settings.sheet_for("former").thickness_m
    strip = rect_face(cy + box.min.Y, low - SEAT_LOOK_M, cy + box.max.Y, low - FIT_EPS_M)
    found: dict[float, float] = {}
    for former in (p for p in kit.parts if p.family == "former"):
        at = former.location.position.X + 0.5 * t - cx
        if box.min.X <= at <= box.max.X and former.outline.bounding_box().min.Y < low:
            wide = shape_area(common(former.outline, strip)) / (SEAT_LOOK_M - FIT_EPS_M)
            found[at] = found.get(at, 0.0) + wide * t
    return tuple((at, area) for at, area in sorted(found.items()) if area > 0.0)


def _glue_pa(settings: FabricationSettings) -> float:
    """Plywood on plywood: the face plies give way before the epoxy."""
    return min(tabs.ply_glue_pa(settings), BIRCH_PLY_PLANAR_SHEAR_PA)


def _reactions(seats: Sequence[tuple[float, float]], pushes: Sequence[tuple[float, float]]) -> list[float]:
    """What each of two or more seats of a stiff tray bears of the `pushes` (station, force)."""
    middle = sum(x for x, _ in seats) / len(seats)
    spread = sum((x - middle) ** 2 for x, _ in seats)
    force, moment = sum(n for _, n in pushes), sum(n * (x - middle) for x, n in pushes)
    return [force / len(seats) + moment * (x - middle) / spread for x, _ in seats]


def _reactions_on_stiff(seats: Sequence[tuple[float, float]], pushes: Sequence[tuple[float, float]]) -> list[float]:
    """The same for a tray that bends on seats that do not give way: its deflection is a + b x plus the cubes of the
    distances past every push and seat (a beam of one stiffness throughout), and 0 at each seat."""
    at = [x for x, _ in seats]
    count = len(at)

    def cubed(x: float, start: float) -> float:
        return max(x - start, 0.0) ** 3
    rows = [[*(-cubed(x, seat) for seat in at), 1.0, x] for x in at]
    known = [-sum(n * cubed(x, start) for start, n in pushes) for x in at]
    rows += [[1.0] * count + [0.0, 0.0], [*at, 0.0, 0.0]]
    known += [sum(n for _, n in pushes), sum(n * x for x, n in pushes)]
    return [float(n) for n in np.linalg.solve(np.array(rows), np.array(known))[:count]]


def _bent(tray: Tray, pushes: Sequence[tuple[float, float]], held: Sequence[float]) -> tuple[float, float, float]:
    """The greatest (bending stress, shear stress in the tray, shear stress in the rails' glue) along the pod."""
    x0, x1 = tray.span_m
    forces = [*pushes, *((x, -n) for (x, _), n in zip(tray.seats, held))]
    worst = [0.0, 0.0, 0.0]
    for k in range(1, LOOKS):
        at = x0 + (x1 - x0) * k / LOOKS
        ahead, beam = [(x, n) for x, n in forces if x < at], tray.beam_at(at)
        if beam.plate_m2 <= 0.0:
            return math.inf, math.inf, math.inf
        moment, shear = abs(sum(n * (at - x) for x, n in ahead)), abs(sum(n for _, n in ahead))
        glued = shear * beam.first_m3 / beam.second_m4 / (RAILS * tray.thickness_m)
        worst = [max(a, b) for a, b in zip(worst, (moment * beam.furthest_m / beam.second_m4,
                                                    PEAK_SHEAR * shear / beam.plate_m2, glued))]
    return worst[0], worst[1], worst[2]


def _spread(item: PlacedComponent, force_n: float) -> list[tuple[float, float]]:
    """A force spread evenly over the length of what stands on the tray."""
    long = item.size_m[0]
    return [((k + 0.5) / LOOKS * long - 0.5 * long, force_n / LOOKS) for k in range(LOOKS)]


def _tipping(item: PlacedComponent, at_m: Optional[float], weight_n: float) -> list[list[tuple[float, float]]]:
    """What the tray feels when the item is pushed forward or back and tips: its end presses down, and what holds it, a
    strap `at_m` or else its other end, pulls up as much."""
    long, _, high = item.size_m
    cases = []
    for end_m in (-0.5 * long, 0.5 * long):
        hold_m = -end_m if at_m is None else at_m
        pull = weight_n * 0.5 * high / abs(end_m - hold_m)
        cases += [[(hold_m, pull), (end_m, -pull)]]
    return cases


@dataclass(frozen=True)
class _Case:
    """One load on a tray: the pushes along the pod, up positive, and the push along the pod with them."""

    pushes: tuple[tuple[float, float], ...]
    along_n: float
    name: str
    load_n: float


def _cases(item: PlacedComponent, strap_at_m: Optional[float], weight_n: float, down_n: float,
           down_case: str) -> list[_Case]:
    """`weight_n`, the item's at the limit load factor, up and along the pod, and `down_n` down in `down_case`."""
    up = _spread(item, weight_n) if strap_at_m is None else _strap_pull(item, strap_at_m, weight_n)
    down = [(x, -n) for x, n in _spread(item, down_n)]
    return [_Case(tuple(up), 0.0, FLIGHT, weight_n), _Case(tuple(down), 0.0, down_case, down_n),
            *(_Case(tuple(pushes), weight_n, FLIGHT, weight_n) for pushes in _tipping(item, strap_at_m, weight_n))]


def _shares(tray: Tray, case: _Case) -> tuple[list[float], list[float]]:
    """What each seat bears, for a stiff tray on yielding formers and for a yielding tray on stiff ones."""
    return _reactions(tray.seats, case.pushes), _reactions_on_stiff(tray.seats, case.pushes)


def _tray_checks(tray: Tray, cases: Sequence[_Case], weight_n: float, settings: FabricationSettings) -> list[TabCheck]:
    """The tray on its seats in every case, and pushed across the pod by `weight_n`, which also turns it sideways."""
    factor, glue_pa, item = settings.safety_factor, _glue_pa(settings), tray.item
    glued_m2, box = sum(area for _, area in tray.seats), tray.outline.bounding_box()
    turned = BENDING_FACTOR * weight_n * 0.5 * item.size_m[2] / (glued_m2 * box.size.Y)
    glue = f"glue of {tray.label} on the formers"
    rows = [(glue, math.hypot(weight_n / glued_m2, turned) / glue_pa, FLIGHT, weight_n)]
    for case, held in ((case, held) for case in cases for held in _shares(tray, case)):
        lifted = max(max(n, 0.0) / area for n, (_, area) in zip(held, tray.seats))
        pressed = max(max(-n, 0.0) / area for n, (_, area) in zip(held, tray.seats))
        bent_pa, sheared_pa, railed_pa = _bent(tray, case.pushes, held)
        of, load = case.name, case.load_n
        rows += [(glue, math.hypot(lifted, case.along_n / glued_m2) / glue_pa, of, load),
                 (f"{tray.label} crushed on the formers", pressed / BIRCH_FLAT_CRUSH_PA, of, load),
                 (f"{tray.label} bent along the pod", bent_pa / PLY_TENSILE_ALLOW_PA, of, load),
                 (f"{tray.label} sheared", sheared_pa / settings.ply_shear_allow_pa, of, load)]
        rows += [(f"glue of the rails on {tray.label}", railed_pa / glue_pa, of, load)] if tray.rail_m > 0.0 else []
    names = dict.fromkeys(name for name, *_ in rows)
    worst = [max((row for row in rows if row[0] == name), key=lambda row: row[1]) for name in names]
    return [TabCheck(name, factor * ratio, of, load) for name, ratio, of, load in worst]


def _floors(tray: Tray, plate: KitPart, kit: Kit, cases: Sequence[_Case], keep_off: Sequence[bd.Shape],
            may_double: bool, settings: FabricationSettings) -> tuple[list[KitPart], list[TabCheck], list[str]]:
    """The lower formers' strips under the tray at the most each seat bears: (the sheets glued on, the checks, in words
    where they go)."""
    parts, checks, words = [], [], []
    half_m, foot_m = 0.5 * plate.outline.bounding_box().size.Y, plate.location.position.Z
    crutch_foot_m = -0.5 * settings.sheet_for("crutch").thickness_m
    others = [p for p in kit.parts if p.label != plate.label]
    for k, (at, _) in enumerate(tray.seats):
        load, case = max(((abs(held[k]), case.name) for case in cases for held in _shares(tray, case)),
                         key=lambda one: one[0])
        x = tray.item.center_m[0] + at - 0.5 * settings.sheet_for("former").thickness_m
        pieces = [p for p in others if p.family == "former" and abs(p.location.position.X - x) <= FIT_EPS_M
                  and p.outline.bounding_box().min.Y < foot_m]
        floor = tray_floor.floor_of(pieces, half_m, foot_m, crutch_foot_m, settings)
        more, way = (tray_floor.doubled(pieces, floor, load, crutch_foot_m, [*others, *parts], keep_off, settings)
                     if may_double else ([], 0))
        parts += more
        checks += [tray_floor.check(floor, tray.label, load, 1 + len(more) // len(pieces), case, settings)]
        words += [f"{' and '.join(p.label for p in more)} on the {'front' if way < 0 else 'back'} of {floor.label}"
                  ] if more else []
    return parts, checks, words


def leg_pull_n(item: PlacedComponent, at_m: float, weight_n: float) -> float:
    """What one leg of the strap holds at most when the battery's `weight_n` acts up, along the pod or across it. Up:
    the battery hangs in the strap and rests with its far end on the tray. Along or across: it tips about its own lower
    edge, over a strip or a rail whose height is not counted."""
    long, wide, high = item.size_m
    to_end = 0.5 * long - abs(at_m)
    return weight_n * max(0.5 * long / to_end / LEGS, 0.5 * high / to_end / LEGS, 0.5 * high / wide)


def _strap_pull(item: PlacedComponent, at_m: float, weight_n: float) -> list[tuple[float, float]]:
    """What the tray feels upside down: the strap pulls it, and the battery's end on the strap's side presses on it."""
    end_m = math.copysign(0.5 * item.size_m[0], at_m)
    pull = weight_n * abs(end_m) / abs(end_m - at_m)
    return [(at_m, pull), (end_m, weight_n - pull)]


def _strap_checks(item: PlacedComponent, tray: Tray, ends: Sequence[KitPart], at_m: float, weight_n: float,
                  settings: FabricationSettings, width_m: float = STRAP_WIDTH_M) -> list[TabCheck]:
    """The strap, the slots it runs through, and what stops the battery along and across the pod."""
    factor, pull = settings.safety_factor, leg_pull_n(item, at_m, weight_n)
    glue_pa, box, t = _glue_pa(settings), tray.outline.bounding_box(), tray.thickness_m
    beside = box.max.Y - 0.5 * item.size_m[1] - SLOT_WIDTH_M
    rail_m2 = (box.max.X - box.min.X - width_m - 2.0 * SLOT_SPARE_M) * t
    rail_pa = weight_n / rail_m2 * math.hypot(1.0, BENDING_FACTOR * RAIL_PUSH_M / t)

    def row(name: str, stress: float, allowable: float, load: float) -> TabCheck:
        return TabCheck(name, factor * stress / allowable, FLIGHT, load)
    checks = [row(f"strap {STRAP_LABEL} where it closes, worn", pull / (width_m * STRAP_LAP_M),
                  STRAP_WORN * STRAP_SHEAR_PA, pull),
              row(f"strap {STRAP_LABEL} torn", pull / width_m, STRAP_BREAK_N_M, pull),
              row(f"slots of {tray.label} crushed by the strap", pull / (width_m * t),
                  settings.ply_bearing_allow_pa, pull),
              row(f"glue of the strips at the ends of {tray.label}", weight_n / min(p.outline.area for p in ends),
                  glue_pa, weight_n),
              row(f"glue of a rail on {tray.label}, pushed sideways", rail_pa, glue_pa, weight_n)]
    if beside < max(MIN_WEB_M, t) - FIT_EPS_M:  # a thicker sheet's rail would stand in the slot
        checks += [TabCheck(f"wood beside the slots of {tray.label}", math.inf, FLIGHT, pull)]
    return checks


# ----------------------------------------------------------------------------------------------- the report ---
def _down_g(item: PlacedComponent, is_belly_lander: bool, settings: FabricationSettings) -> tuple[float, str]:
    landing = (LANDING_CAMERA_G if item.name == PAYLOAD_NAME else LANDING_G) if is_belly_lander else 0.0
    return (landing, LANDING) if landing > settings.n_limit else (settings.n_limit, FLIGHT)


def _fault(failing: Sequence[TabCheck], missing: Sequence[str]) -> Optional[str]:
    said = [*missing, *(f"{c.name}, " + (f"{c.ratio:.2f} times its limit" if math.isfinite(c.ratio) else "none left")
                        + f" in {c.case}" for c in sorted(failing, key=lambda c: -c.ratio))]
    if not said:
        return None
    return f"Do not build or fly this kit: what holds the battery and the avionics is too weak: {'; '.join(said)}"


def _camera_line(items: Sequence[PlacedComponent], is_belly_lander: bool, has_nose_mount: bool,
                 settings: FabricationSettings) -> list[str]:
    camera = next((c for c in items if c.name == PAYLOAD_NAME and not c.is_internal and c.mass_kg > 0.0), None)
    if camera is None or has_nose_mount:
        return []
    down_g, case = _down_g(camera, is_belly_lander, settings)
    more = f", and {camera.mass_kg * down_g * G0:.0f} N down in {LANDING}" if case == LANDING else ""
    return [f"the camera's mount, for which the kit has no part: it has to hold {camera.mass_kg * 1e3:.0f} g, which is "
            f"{camera.mass_kg * settings.n_limit * G0:.0f} N in every direction{more}, before the safety factor"]


def _note(checks: Sequence[TabCheck], straps: Sequence[Strap], rails: Sequence[str], sheets: Sequence[str],
          unchecked: Sequence[str], is_belly_lander: bool, settings: FabricationSettings,
          holed: Sequence[str] = ()) -> str:
    worst = max(checks, key=lambda c: c.ratio, default=None)
    result = "" if worst is None else (f" {'Every check passes' if tabs.passes(checks) else 'Not every check passes'}, "
                                       f"the worst at {worst.ratio:.2f} of its limit ({worst.name}, {worst.case}).")
    stops = [label for label in rails if label.endswith(STOP_ENDS)]
    sides = [label for label in rails if label not in stops]
    glued = "" if not sides else f" Glue {', '.join(sides)} on the trays before that, flush with their edges."
    glued += "" if not stops else (f" Leave {' and '.join(stops)}, which stop the battery fore and aft, until the aircraft "
                                   "is balanced: the battery's place is found first, and then they are glued against it.")
    glued += "" if not holed else (f" {' and '.join(holed)} have lightening holes, cut with them: they keep off the "
                                   "formers' edges, the rails, the strap and the battery's stops; keep the glue out "
                                   "of them.")
    doubled = "" if not sheets else f" Before the lower formers go in, glue {', '.join(sheets)}, their edges in line."
    held = "".join(
        f" Thread the strap {s.label}, {s.length_m * MM_PER_M:.0f} x {s.width_m * MM_PER_M:.0f} mm and self-gripping, "
        "through the two slots of the battery's tray before the tray goes in. Pull it tight over the battery with at "
        f"least {STRAP_LAP_M * MM_PER_M:.0f} mm of overlap, and check it before every flight. It loses half its grip "
        f"in {STRAP_CLOSURES} openings and is checked at that: fit a new one after {STRAP_CLOSURES}." for s in straps)
    landing = f", and {LANDING_G:.0f} g down in {LANDING} (a provisional figure)" if is_belly_lander else ""
    return ("Battery and avionics: each tray stands on the lower formers and is glued to every one it crosses, the "
            f"grain of its outer plies along the pod.{glued}{doubled}{held} Checked at {settings.n_limit:g} g in every "
            f"direction, upside down too{landing}.{result} Not checked: {'; '.join(unchecked)}")


@dataclass(frozen=True)
class _Mounted:
    """One tray with what stands on it for its item."""

    parts: tuple[KitPart, ...]
    checks: tuple[TabCheck, ...]
    strap: Optional[Strap] = None
    sheets: tuple[str, ...] = ()  # which sheet goes on which former, in words
    holed: bool = False  # its tray has lightening holes (`tray_holes`)


def _with_rails(tray: Tray, plate: KitPart, tries: Sequence[float], checks_at: Callable[[Tray], list[TabCheck]],
                ) -> tuple[list[KitPart], list[TabCheck]]:
    """The lowest of the rails to try with which every check passes, else those with the best worst check."""
    found = []
    for high in tries:
        checks = checks_at(dataclasses.replace(tray, rail_m=high))
        found += [(max(c.ratio for c in checks), high, checks)]
        if tabs.passes(checks):
            break
    _, high, checks = found[-1] if tabs.passes(found[-1][2]) else min(found, key=lambda one: one[0])
    return (_rails(tray.item, plate, high, tray.thickness_m) if high > 0.0 else []), checks


def _wood_m2(plate: KitPart, rails: Sequence[KitPart]) -> float:
    return plate.outline.area + sum(rail.outline.area for rail in rails)


def _lightest(plate: KitPart, tray: Tray, tries: Sequence[float], keep_m: Sequence[Span],
              checks_at: Callable[[Tray], list[TabCheck]], settings: FabricationSettings
              ) -> tuple[KitPart, Tray, list[KitPart], list[TabCheck], bool]:
    """The tray with the lightening holes (`tray_holes`) that leave it lightest, its rails counted, of those with which
    every check passes; the whole tray where it does not pass whole, or has a window. (plate, tray, rails, checks,
    whether it has holes)."""
    rails, checks = _with_rails(tray, plate, tries, checks_at)
    if not tabs.passes(checks) or tray.item.has_window:
        return plate, tray, rails, checks, False
    long = tray.item.size_m[0] if is_battery(tray.item) else tray.span_m[1] - tray.span_m[0]
    bays = tray_holes.bays([at for at, _ in tray.seats], settings.sheet_for("former").thickness_m,
                           (-0.5 * long, 0.5 * long) if is_battery(tray.item) else tray.span_m, keep_m)
    best = (_wood_m2(plate, rails), plate, tray, rails, checks, False)
    for share in tray_holes.HOLE_SHARES:
        cut = tray_holes.lightened(plate, bays, tray.thickness_m, share)
        holed = dataclasses.replace(tray, outline=cut.outline)
        railed, found = _with_rails(holed, cut, tries, checks_at)
        if cut is not plate and tabs.passes(found) and _wood_m2(cut, railed) < best[0]:
            best = (_wood_m2(cut, railed), cut, holed, railed, found, True)
    return best[1:]


STRAP_ROWS: Final[tuple[str, ...]] = (f"strap {STRAP_LABEL} ", "slots of ")  # the checks a wider strap eases


def _held_by(ratios: Mapping[str, float]) -> bool:
    """Whether the strap holds: every check that its width sets (STRAP_ROWS) within its limit."""
    return all(ratio <= 1.0 for name, ratio in ratios.items() if name.startswith(STRAP_ROWS))


def _mounted(item: PlacedComponent, plate: KitPart, kit: Kit, inside: Sequence[bd.Shape], is_belly_lander: bool,
             settings: FabricationSettings) -> tuple[Optional[_Mounted], list[str]]:
    """The item's tray as it has to be, and what is missing in words: for a battery, with the narrowest strap of the
    stock (STRAP_WIDTHS_M) that holds it, else the widest. `inside`: everything packed in the pod."""
    found: tuple[Optional[_Mounted], list[str]] = (None, [])
    for width_m in STRAP_WIDTHS_M if is_battery(item) else STRAP_WIDTHS_M[:1]:
        found = _mounted_with(item, plate, kit, inside, is_belly_lander, settings, width_m)
        if found[0] is None or _held_by({check.name: check.ratio for check in found[0].checks}):
            return found
    return found


def _mounted_with(item: PlacedComponent, plate: KitPart, kit: Kit, inside: Sequence[bd.Shape],
                  is_belly_lander: bool, settings: FabricationSettings,
                  width_m: float) -> tuple[Optional[_Mounted], list[str]]:
    sheet_m, weight_n = settings.sheet_for(plate.family).thickness_m, item.mass_kg * settings.n_limit * G0
    down_g, down_case = _down_g(item, is_belly_lander, settings)
    at_m, ends, strap = 0.0, [], None
    if is_battery(item):
        place = _strap_place(item, plate, kit, settings, width_m)
        if place is None:
            return None, ["the strap over the battery has no place clear of what is under it"]
        at_m, ends, strap = place, _ends(item, plate, sheet_m), _strap(item, place, sheet_m, width_m)
        if strap_stock.cut(strap.width_m, strap.length_m) is None:
            return None, [f"the battery's strap ({strap.width_m * MM_PER_M:.0f} x {strap.length_m * MM_PER_M:.0f} mm) "
                          "is in no stock the kit knows (`strap_stock`)"]
        plate = dataclasses.replace(plate, outline=single_face(plate.outline.cut(*_slots(item, at_m, width_m)),
                                                               plate.label))
    tray = Tray(plate.label, item, plate.outline, sheet_m, _seats(plate, item, kit, settings))
    if len(tray.seats) < LEAST_SEATS:
        return None, [f"{tray.label} stands on {'no former' if not tray.seats else 'one former only'}, so nothing "
                      "keeps it level"]
    cases = _cases(item, None if strap is None else at_m, weight_n, item.mass_kg * down_g * G0, down_case)
    heights = [h for h in RAIL_HEIGHTS_M if h <= item.size_m[2]]
    tries = heights if is_battery(item) else [0.0, *heights]
    strap_m = 0.5 * width_m + SLOT_SPARE_M
    keep = [] if strap is None else [(at_m - strap_m, at_m + strap_m)]
    plate, tray, rails, checks, holed = _lightest(plate, tray, tries, keep, lambda t: _tray_checks(t, cases, weight_n,
                                                                                                 settings), settings)
    held = _strap_checks(item, tray, ends, at_m, weight_n, settings, width_m) if strap is not None else []
    keep_off = [*inside, *(_strap_boxes(item, at_m, sheet_m, width_m) if strap is not None else [])]
    sheets, floors, words = _floors(tray, plate, kit, cases, keep_off, not is_belly_lander, settings)
    return _Mounted((plate, *rails, *ends, *sheets), (*held, *checks, *floors), strap, tuple(words), holed), []


def with_mounts(kit: Kit, sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                settings: FabricationSettings) -> Kit:
    """A flat pod's `kit` with what holds its contents on their trays, and the report on it and on a camera that stands
    where the nose wheel's leg goes. A kit without any of them stays as it is."""
    is_belly_lander = sizing.wing_material == EPP_WING
    parts = {p.label: p for p in kit.parts}
    items = [c for c in components if c.is_internal and c.mass_kg > 0.0 and f"{TRAY_PREFIX}{c.name}" in parts]
    leg = nose_leg_fault(components, layout, sizing.launch_method)
    if not items:
        return kit if leg is None else dataclasses.replace(kit, mounts=MountReport((), (leg,)))
    found, missing, inside = [], [], [c.solid() for c in components if c.is_internal]
    for item in items:
        so_far = dataclasses.replace(kit, parts=tuple(parts.values()))
        mounted, said = _mounted(item, parts[f"{TRAY_PREFIX}{item.name}"], so_far, inside, is_belly_lander, settings)
        if mounted is not None:
            found += [mounted]
            parts.update({part.label: part for part in mounted.parts})
        missing += said
    checks = tuple(check for mounted in found for check in mounted.checks)
    straps = tuple(mounted.strap for mounted in found if mounted.strap is not None)
    rails = [label for label in parts if label.startswith(RAIL_PREFIX)]
    unchecked = [*_camera_line(components, is_belly_lander, layout.pod.has_blunt_nose, settings), *NOT_CHECKED]
    sheets = [words for mounted in found for words in mounted.sheets]
    holed = [mounted.parts[0].label for mounted in found if mounted.holed]
    note = _note(checks, straps, rails, sheets, unchecked, is_belly_lander, settings, holed)
    held = _fault([c for c in checks if not tabs.passes((c,))], missing)
    report = MountReport(checks, tuple(fault for fault in (held, leg) if fault is not None))
    return dataclasses.replace(kit, parts=tuple(parts.values()), straps=straps, mounts=report,
                               notes=(note, *kit.notes))


def strap_hardware(straps: Sequence[Strap]) -> tuple[str, ...]:
    """What to buy for the battery's strap (`strap_stock.cut`); nothing without one."""
    return tuple(f"1 self-gripping strap {s.width_m * MM_PER_M:.0f} × {s.length_m * MM_PER_M:.0f} mm for {s.label}, "
                 f"{strap_stock.cut(s.width_m, s.length_m)}, "
                 f"closure shear at least {STRAP_SHEAR_PA / 1e4:.0f} N/cm² when new; a spare for every "
                 f"{STRAP_CLOSURES} openings"
                 for s in straps)
