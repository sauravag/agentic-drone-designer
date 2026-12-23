"""Hatches in the flat top of a flat-sided kit pod (SI, aircraft frame): the battery's way out, and a hand's way to the
wing bolts. A round pod has none.

- **Over the battery:** an opening as large as its box and HATCH_CLEARANCE_M more on each side, so that it lifts
  straight out. The formers it stands in are cut open to the top. Each becomes two pieces, and each piece has its own
  tab in the crutch (`formers.cut_openings`). The former ahead of the wing's sleeve, which holds the side plates' fore
  tabs, is never cut: a battery that stands in it, or under the wing's tubes, is refused.
- **Over the wing bolts,** when the battery's opening is not over them: from the former behind the sleeve aft, long
  enough for a hand (`joint_access.HAND_M`). It ends ahead of the next former where there is room for that, and
  otherwise cuts that one too. The two openings become one where their nut strips would meet.
- **The lid** `LID-n`, 1.5 mm plywood, lies on the cover. It laps over the opening's two ends, where four nylon bolts
  hold it. Their nuts are glued under two strips, `HN-na` ahead and `HN-nb` behind, on the inner face of the cover. A
  strip stands right at the opening, or behind the former that is in its place there. Along its sides the lid has only
  as much cover to lie on as is flat, so its long edges are taped.
- The top stringers and the cover end at the strips and at the opening (`belly_window`'s rules).

Labels: not `HL-`, which is a rib of the left tail half.
"""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import COMPONENT_GAP_M, PlacedComponent
from src.tools.electrical.placement import BATTERY_NAME
from src.tools.fabrication.belly_window import BellyWindow
from src.tools.fabrication.bolt_stock import M3
from src.tools.fabrication.flat_box_checks import FORMER_OPTIONS
from src.tools.fabrication.formers import Mount, plane_location
from src.tools.fabrication.fuselage_parts import former_stations, wing_box_mount
from src.tools.fabrication.joint_access import HAND_M
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import Hole, drill, rect_face
from src.tools.fabrication.tubes import FIT_EPS_M, KitUnavailable, SparPlan
from src.tools.fabrication.wing_retention import BOLT_HEAD_STACK_M
from src.tools.sizing.pod_shape import PodSection, PodShape
from src.units import MM_PER_M

HATCH_CLEARANCE_M: Final[float] = 0.002
HATCH_LAP_M: Final[float] = 0.010
LEAST_LAP_M: Final[float] = 0.0085  # an M3 clearance hole with 2.5 mm of plywood on either side
BOLT_HATCH_SIDE_LAP_M: Final[float] = 0.005
HATCH_BASIS: Final[str] = (
    "stand-ins, 2026-12-23: 2 mm round the battery, a lap of 10 mm at the ends (8.5 mm where a former leaves no more), "
    "5 mm at the sides of the wing bolts' hatch. No source was found; other makers' hatches are known by size only")
LID_BOLT: Final = M3
LID_BOLT_LENGTH_M: Final[float] = 0.010
LID_BOLTS: Final[int] = 4
LID_PREFIX: Final[str] = "LID-"
STRIP_PREFIX: Final[str] = "HN-"
LID_FAMILY: Final = "rib"  # 1.5 mm plywood
# Sheets of the fore former: the kit chooses them later, on the parts as cut round these openings.
MOST_SHEETS: Final[int] = max(sheets for _, sheets in FORMER_OPTIONS)
COLUMN_NAME: Final[str] = "hatch_column"
ABOVE_POD_M: Final[float] = 0.010
SLOPE_GAP_M: Final[float] = 0.0003  # a lid further off the cover than this at its end is packed
BATTERY: Final[str] = "battery"
WING_BOLTS: Final[str] = "wing bolts"
Span = tuple[float, float]


@dataclass(frozen=True)
class Hatch:
    """One opening and its lid. `strips_m`: where the nut strips lie along the pod, ahead of it and behind it."""

    label: str
    x0_m: float
    x1_m: float
    half_width_m: float
    over: tuple[str, ...]
    strips_m: tuple[Span, Span]
    lid_half_width_m: float

    @property
    def lid_m(self) -> Span:
        return self.strips_m[0][0], self.strips_m[1][1]


@dataclass(frozen=True)
class _Opening:
    x_m: Span
    half_width_m: float
    low_m: float  # how far down the formers are cut
    over: tuple[str, ...]


def _mm(value_m: float) -> str:
    return f"{value_m * MM_PER_M:.1f} mm"


def _flat_half_width_m(section: PodSection) -> float:
    return section.half_width_m - section.corner_radius_m


def _least_flat_m(pod: PodShape, x_m: Span) -> float:
    """Half the width of the flat top where it is narrowest between two stations."""
    return _flat_half_width_m(pod.min_section(*x_m))


def _battery(components: Sequence[PlacedComponent]) -> Optional[PlacedComponent]:
    return next((c for c in components if c.is_internal and c.name.startswith(BATTERY_NAME)), None)


# ------------------------------------------------------------------------------------------- the openings ---
def battery_limits_m(mount: Mount, spar: SparPlan, former_t_m: float) -> Span:
    """Ahead of the first station, or behind the second, the battery's opening cuts no sheet of the fore former and does
    not lie under the wing's tubes."""
    return mount.body_x_m[0] - MOST_SHEETS * former_t_m, mount.holes.socket.x_m + 0.5 * spar.socket.od_m


def _over_the_battery(battery: PlacedComponent, mount: Mount, spar: SparPlan, fore_label: str,
                      former_t_m: float) -> _Opening:
    """The battery's opening; refused where it would cut the fore former, with as many sheets as that may have, or lie
    under the wing's tubes."""
    gap = 0.5 * COMPONENT_GAP_M  # as the formers' openings round a component
    front, sleeve = battery_limits_m(mount, spar, former_t_m)
    if battery.x_min - gap < sleeve - FIT_EPS_M and battery.x_max + gap > front + FIT_EPS_M:
        what = (f"stands across {fore_label}, which holds the wing's fore tabs and must stay whole"
                if battery.x_min - gap < mount.body_x_m[0] else "stands under the wing's tubes")
        forward, back = battery.x_max + gap - front, sleeve + gap - battery.x_min
        raise KitUnavailable(f"hatch: the battery {what}: it has to go {_mm(forward)} forward or {_mm(back)} back",
                             grows="length")
    return _Opening((battery.x_min - HATCH_CLEARANCE_M, battery.x_max + HATCH_CLEARANCE_M),
                    0.5 * battery.size_m[1] + abs(battery.center_m[1]) + HATCH_CLEARANCE_M,
                    battery.center_m[2] + 0.5 * battery.size_m[2], (BATTERY,))


def _over_the_bolts(layout: AircraftLayout, mount: Mount, spar: SparPlan, stations: Sequence[float],
                    former_t_m: float) -> _Opening:
    """The wing bolts' opening: from the former behind the sleeve, at least as long as a hand is wide."""
    ahead = max(x for x in stations if x < mount.holes.bolt.x_m) + former_t_m
    behind = min(x for x in stations if x > mount.holes.bolt.x_m)
    x0, bay_end = ahead + LEAST_LAP_M, behind - LEAST_LAP_M
    long = HAND_M[0] + 2.0 * HATCH_CLEARANCE_M
    x1 = bay_end if bay_end - x0 >= long else x0 + long
    flat = _least_flat_m(layout.pod, (x0, x1)) - BOLT_HATCH_SIDE_LAP_M
    # the formers' cut is half a component gap wider and keeps that off the bolts' heads
    half = min(flat, mount.y_inner_m - BOLT_HEAD_STACK_M - COMPONENT_GAP_M)
    washer = 0.5 * spar.bolt.size.washer_diameter_m
    return _Opening((x0, x1), half, mount.holes.bolt.y_m - washer, (WING_BOLTS,))


def _joined(a: _Opening, b: _Opening) -> _Opening:
    return _Opening((min(a.x_m[0], b.x_m[0]), max(a.x_m[1], b.x_m[1])), max(a.half_width_m, b.half_width_m),
                    min(a.low_m, b.low_m), (*a.over, *b.over))


def _openings(layout: AircraftLayout, spar: SparPlan, components: Sequence[PlacedComponent],
              settings: FabricationSettings) -> list[_Opening]:
    """Fore to aft. The formers' places do not depend on the sheets of the fore former, which is never cut."""
    mount, t = wing_box_mount(layout, spar, settings), settings.sheet_for("former").thickness_m
    stations = former_stations(layout, spar, settings, components)[1:]
    fore = next(n for n, x in enumerate(stations, start=1) if abs(x + t - mount.body_x_m[0]) <= FIT_EPS_M)
    battery, found = _battery(components), []
    if battery is not None:
        found += [_over_the_battery(battery, mount, spar, f"F-{fore:02d}", t)]
    washer = 0.5 * spar.bolt.size.washer_diameter_m
    bolt = mount.holes.bolt.x_m - washer, mount.holes.bolt.x_m + washer
    if found and found[0].x_m[0] <= bolt[0] and bolt[1] <= found[0].x_m[1]:
        return [dataclasses.replace(found[0], over=(BATTERY, WING_BOLTS))]
    own = _over_the_bolts(layout, mount, spar, stations, t)
    if not found:
        return [own]
    first, last = sorted((found[0], own), key=lambda opening: opening.x_m)
    if last.x_m[0] - first.x_m[1] < 2.0 * HATCH_LAP_M:
        return [_joined(found[0], own)]
    return [first, last]


def _is_cut(opening: _Opening, station_m: float, former_t_m: float) -> bool:
    """The formers' own rule for a component as long as the opening less its clearance (`formers.crossing`)."""
    grown = 0.5 * COMPONENT_GAP_M - HATCH_CLEARANCE_M
    return station_m < opening.x_m[1] + grown and station_m + former_t_m > opening.x_m[0] - grown


def _strip_place(edge_m: float, way: int, whole: Sequence[Span]) -> Span:
    """Where a nut strip goes, from the opening's edge forwards (-1) or aft (1): the first room between the formers that
    stay whole which is wide enough for its bolts."""
    start = edge_m
    for span in sorted(whole, key=lambda s: way * s[0]):
        near, far = (span if way > 0 else span[::-1])
        if way * (far - start) <= 0.0:
            continue
        if way * (near - start) >= LEAST_LAP_M - FIT_EPS_M:
            lap = min(HATCH_LAP_M, way * (near - start))
            break
        start, lap = far, HATCH_LAP_M
    else:
        lap = HATCH_LAP_M
    ends = sorted((start, start + way * lap))
    return ends[0], ends[1]


def hatches(layout: AircraftLayout, spar: SparPlan, components: Sequence[PlacedComponent],
            settings: FabricationSettings) -> tuple[Hatch, ...]:
    """The pod's hatches, fore to aft; none on a round pod."""
    if layout.pod.is_round:
        return ()
    mount, t = wing_box_mount(layout, spar, settings), settings.sheet_for("former").thickness_m
    fore = mount.body_x_m[0] - MOST_SHEETS * t, mount.body_x_m[0]
    others = [x for x in former_stations(layout, spar, settings, components)[1:] if not fore[0] <= x < fore[1]]
    found = []
    for n, opening in enumerate(_openings(layout, spar, components, settings), start=1):
        whole = [fore, *((x, x + t) for x in others if not _is_cut(opening, x, t))]
        strips = _strip_place(opening.x_m[0], -1, whole), _strip_place(opening.x_m[1], 1, whole)
        lid = _least_flat_m(layout.pod, (strips[0][0], strips[1][1]))
        if opening.half_width_m > lid + FIT_EPS_M:
            raise KitUnavailable(f"hatch: the opening over the {_listed(opening.over)} has to be "
                                 f"{_mm(2.0 * opening.half_width_m)} wide, and the pod's top is flat over only "
                                 f"{_mm(2.0 * lid)}")
        found += [Hatch(f"{LID_PREFIX}{n}", *opening.x_m, opening.half_width_m, opening.over, strips, lid)]
    if any(a.lid_m[1] > b.lid_m[0] + FIT_EPS_M for a, b in zip(found, found[1:])):
        raise KitUnavailable("hatch: two lids would overlap: the battery stands too close behind the wing bolts",
                             grows="length")
    return tuple(found)


def hatch_columns(layout: AircraftLayout, spar: SparPlan, components: Sequence[PlacedComponent],
                  settings: FabricationSettings) -> tuple[PlacedComponent, ...]:
    """A box without mass over each opening, from the battery's top or the wing bolts to above the pod: the formers give
    way to it as they do to a component, half a component gap wider."""
    if layout.pod.is_round:
        return ()
    top = 0.5 * layout.pod.height_m + ABOVE_POD_M
    columns = []
    for n, o in enumerate(_openings(layout, spar, components, settings), start=1):
        x0, x1 = o.x_m[0] + HATCH_CLEARANCE_M, o.x_m[1] - HATCH_CLEARANCE_M
        columns += [PlacedComponent(f"{COLUMN_NAME}_{n}", "box", 0.0,
                                    (x1 - x0, 2.0 * (o.half_width_m - HATCH_CLEARANCE_M), top - o.low_m),
                                    (0.5 * (x0 + x1), 0.0, 0.5 * (top + o.low_m)), is_internal=False)]
    return tuple(columns)


# ---------------------------------------------------------------------------------------------- the parts ---
def _bolt_places(hatch: Hatch) -> list[tuple[float, float]]:
    """(x, y) of the lid's four bolts: in the middle of the strips, as far from the strips' ends as from their sides."""
    return [(0.5 * sum(strip), side * (hatch.half_width_m - 0.5 * HATCH_LAP_M)) for strip in hatch.strips_m
            for side in (1.0, -1.0)]


def _strip(label: str, strip: Span, hatch: Hatch, pod: PodShape, settings: FabricationSettings) -> KitPart:
    """On the inner face of the cover, along its slope where the pod tapers."""
    x0, x1 = strip
    z0, z1 = (pod.section_at(x).inset(settings.fuselage_cover_thickness_m).half_height_m for x in strip)
    t, slope = settings.sheet_for(LID_FAMILY).thickness_m, math.atan2(z1 - z0, x1 - x0)
    along = math.cos(slope), 0.0, math.sin(slope)
    up = -along[2], 0.0, along[0]
    origin = tuple(c - t * u for c, u in zip((x0, 0.0, z0), up))
    length = math.hypot(x1 - x0, z1 - z0)
    holes = [Hole(0.5 * length, y, LID_BOLT.clearance_hole_m) for x, y in _bolt_places(hatch) if x0 < x < x1]
    face = rect_face(0.0, -hatch.half_width_m, length, hatch.half_width_m)
    return KitPart(label, LID_FAMILY, drill(face, holes, label), plane_location(origin, along, up))


def hatch_parts(found: Sequence[Hatch], pod: PodShape, settings: FabricationSettings) -> list[KitPart]:
    """Each hatch's lid, flat on the cover's highest part, and its two nut strips."""
    parts = []
    for n, hatch in enumerate(found, start=1):
        x0, x1 = hatch.lid_m
        holes = [Hole(x, y, LID_BOLT.clearance_hole_m) for x, y in _bolt_places(hatch)]
        lid = rect_face(x0, -hatch.lid_half_width_m, x1, hatch.lid_half_width_m)
        parts += [KitPart(hatch.label, LID_FAMILY, drill(lid, holes, hatch.label),
                          bd.Location((0.0, 0.0, pod.max_section(x0, x1).half_height_m))),
                  *(_strip(f"{STRIP_PREFIX}{n}{end}", strip, hatch, pod, settings)
                    for end, strip in zip("ab", hatch.strips_m))]
    return parts


def stringer_cuts(found: Sequence[Hatch]) -> tuple[BellyWindow, ...]:
    """What the top stringers lose: the lids' whole length."""
    return tuple(BellyWindow(h.label, h.label, *h.lid_m, h.half_width_m) for h in found)


def cover_cuts(found: Sequence[Hatch]) -> tuple[BellyWindow, ...]:
    return tuple(BellyWindow(h.label, h.label, h.x0_m, h.x1_m, h.half_width_m) for h in found)


# ---------------------------------------------------------------------------------------- the build sheet ---
def _slope_text(hatch: Hatch, pod: PodShape) -> str:
    x0, x1 = hatch.lid_m
    top = pod.max_section(x0, x1).half_height_m
    drops = [(top - pod.section_at(x).half_height_m, place) for x, place in ((x0, "front"), (x1, "back"))]
    packed = [f"its {place} end by {_mm(drop)}" for drop, place in drops if drop > SLOPE_GAP_M]
    return f" The cover falls away under it: pack {' and '.join(packed)} with balsa." if packed else ""


def hatch_note(n: int, hatch: Hatch, cut: Sequence[str], pod: PodShape) -> str:
    """One hatch's line; `cut`: the labels of the formers it opens."""
    rest = _mm(hatch.lid_half_width_m - hatch.half_width_m)
    formers = f" {_listed(cut)} {'is' if len(cut) == 1 else 'are'} open to the top there." if cut else ""
    strips = f"{STRIP_PREFIX}{n}a and {STRIP_PREFIX}{n}b"
    return (f"Hatch {hatch.label} over the {_listed(hatch.over)}: cut {_mm(hatch.x1_m - hatch.x0_m)} x "
            f"{_mm(2.0 * hatch.half_width_m)} in the cover, x = {hatch.x0_m * MM_PER_M:.0f} to "
            f"{hatch.x1_m * MM_PER_M:.0f} mm.{formers} Glue {strips} to the inner face of the cover at its two ends, "
            f"an {LID_BOLT.name} nut under each hole. {hatch.label} lies on the cover, held by {LID_BOLTS} nylon bolts "
            f"{LID_BOLT.name} x {LID_BOLT_LENGTH_M * MM_PER_M:.0f} mm. Fly only with it on.{_slope_text(hatch, pod)} "
            f"Its long edges rest on only {rest} of cover: tape them down")


def _listed(words: Sequence[str]) -> str:
    return " and ".join(filter(None, (", ".join(words[:-1]), words[-1])))


def lid_hardware(found: Sequence[Hatch]) -> tuple[str, ...]:
    """What to buy for the lids; nothing without a hatch."""
    if not found:
        return ()
    count, size = LID_BOLTS * len(found), LID_BOLT.name
    return (f"{count} nylon bolts {size} × {LID_BOLT_LENGTH_M * MM_PER_M:.0f} mm and {count} {size} nuts for "
            f"{_listed([h.label for h in found])}",)


def hatch_notes(found: Sequence[Hatch], parts: Sequence[KitPart], pod: PodShape, settings: FabricationSettings,
                is_pusher: bool = False) -> tuple[str, ...]:
    """Every hatch, what a lost lid does, what is not checked about them, what a hard landing breaks and how the cover
    goes on."""
    if not found:
        return ()
    t = settings.sheet_for("former").thickness_m

    def cut(hatch: Hatch) -> list[str]:
        halves = {p.label[:-1] for p in parts if p.family == "former" and p.label.endswith(("Ua", "Ub"))
                  and hatch.x0_m - COMPONENT_GAP_M < p.location.position.X < hatch.x1_m + COMPONENT_GAP_M - t}
        return sorted(halves)
    to_bolts, lids = next(h for h in found if WING_BOLTS in h.over), [h.label for h in found]
    corner = pod.corner_radius_m * MM_PER_M
    return (
        *(hatch_note(n, h, cut(h), pod) for n, h in enumerate(found, start=1)),
        f"Before every flight check the {LID_BOLTS} bolts and the tape of {_listed(lids)}. A lid that comes off in "
        f"flight can hit the tail{' or the propeller behind it' if is_pusher else ''}, and the aircraft may then be "
        "lost",
        f"Reach the wing bolts with an L-shaped key through {to_bolts.label}"
        f"{', the battery out' if BATTERY in to_bolts.over else ''}. The lids' bolts, and "
        "the pod's stiffness with its top open, are not checked. The lid does not hold the battery down",
        f"After a hard landing take off {', '.join(lids)} and the wings. The nylon wing bolts may have snapped: "
        "replace them. Look for cracks in WM-L and WM-R round the sleeve and the pin, in the fore former's tab slots, "
        "at the wrap's ends and in the formers' glue to the cover. Nothing in this joint is made to break first",
        "Wet the 1.5 mm balsa cover to bend it round the pod's corners "
        f"({corner:.0f} mm radius, 6 mm near the ends), or build them from strips")
