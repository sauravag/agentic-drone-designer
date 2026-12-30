"""Whether every cut sheet of a kit keeps MIN_WEB_M of wood round its openings (SI, each part's own x, y): from every
hole or slot to the sheet's edge and to every other one. Thinner wood breaks out when it is cut or handled.

A thinner web is let be only where a strength row of the kit's own checks has it as its subject and passes: the row is
named where it is made, with the web it was computed on (`kit.WebCover`), and that web may be no wider than the one cut,
so a row on a nominal web covers nothing. There is no floor below MIN_WEB_M of its own: that row is the floor. Every
other thin web refuses the kit, naming the part and both features (rb-faults (c), ruling of 2026-12-29).

What the exemption is and is not: the 2 mm rule guards wood that breaks out when it is cut or handled; a strength row
answers the loads in use, not that. A covered thin web is so told to the builder in one line, to handle the part with
care until it is glued (the user's rule for minor issues: keep the calculation, inform), not passed as if 2 mm.

Measured here: closed openings (an outline's inner wires), each to the outline and to the others. Necks of an
outline itself, by which a sheet holds two of its regions together, are found by `outline_neck` (review-17d) and
surveyed, not refused: on g1 the crutch's halves are tied by a hair between two touching component openings, whose
cure (a real bar) is after the merge. The rows looked in (`_rows`) are the reports that can cover a web; a foam
aircraft's belly landing (`kit.landing`) checks no cut sheet's web and is left out."""

import dataclasses
import itertools
import math
import re
from dataclasses import dataclass
from typing import Final, Iterator, Optional, Sequence

import build123d as bd

from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication.kit import Kit, KitPart, WebCover
from src.tools.fabrication.rib_outline import Hole
from src.tools.fabrication.side_plate_tabs import TabCheck, passes
from src.tools.fabrication.tail_lead_notch import opening_face, wood_above_m
from src.tools.fabrication.tubes import KitUnavailable
from src.units import MM_PER_M

TAIL_PART: Final[re.Pattern[str]] = re.compile(r"^(H[RL]|V[RL]?)-")  # a tail panel's rib or plate (`tail_parts`)
EDGE: Final[str] = "the sheet's edge"
EPS_M: Final[float] = 1e-6  # a web this close to the minimum keeps it (the kit's own float round-off)
SAME_HOLE_M: Final[float] = 3e-4  # a cover's hole this close to an opening's middle is it (`tail_measure.OFF_M`)
REACH_M: Final[float] = 1.0  # longer than any part


class WebRefusal(KitUnavailable):
    """A web too thin in a cut sheet: no pod cures it (as `wing_parts.WingRibRefusal`)."""

    grows = None

NECK_TOL_M: Final[float] = 1e-5  # for sheets whose webs are exactly MIN_WEB_M: 27 parts in the survey of review-17d
NECK_AREA_M2: Final[float] = 1e-8  # a shrunk piece smaller than this is a speck, not a region


@dataclass(frozen=True)
class Web:
    """A web under MIN_WEB_M in `part`: between two openings, or one opening and the edge (`between`), and the middles
    of the openings it lies beside (`holes`)."""

    part: str
    between: tuple[str, str]
    web_m: float
    holes: tuple[tuple[float, float], ...]


def _middle(wire: bd.Wire) -> tuple[float, float]:
    centre = wire.bounding_box().center()
    return centre.X, centre.Y


def _name(middle: tuple[float, float]) -> str:
    return f"the opening at ({middle[0] * MM_PER_M:.1f}, {middle[1] * MM_PER_M:.1f}) mm"


def thin_webs(part: KitPart) -> list[Web]:
    """Every web of `part` under MIN_WEB_M: round its holes, and round each notch it records (`_notch_webs`)."""
    outer, inner = part.outline.outer_wire(), sorted(part.outline.inner_wires(), key=_middle)
    found = [Web(part.label, (_name(_middle(w)), EDGE), w.distance_to(outer), (_middle(w),)) for w in inner]
    found += [Web(part.label, (_name(_middle(a)), _name(_middle(b))), a.distance_to(b), (_middle(a), _middle(b)))
              for a, b in itertools.combinations(inner, 2)]
    found += _notch_webs(part, inner)
    return [web for web in found if web.web_m < MIN_WEB_M - EPS_M]


def _beside_m(face: bd.Face, wall_x_m: float, y_m: float, side: float) -> float:
    """The wood beside a notch's wall at the height `y_m`: from the wall at `wall_x_m` outward (`side`) to the first
    edge of the part, the outline's or a hole's."""
    found = bd.Edge.make_line((wall_x_m, y_m, 0.0), (wall_x_m + side * REACH_M, y_m, 0.0)).intersect(face)
    edges = [] if found is None else (found.edges() if hasattr(found, "edges") else [found])
    reach = [max(abs(e.start_point().X - wall_x_m), abs(e.end_point().X - wall_x_m)) for e in edges
             if min(abs(e.start_point().X - wall_x_m), abs(e.end_point().X - wall_x_m)) <= EPS_M]
    return min(reach, default=0.0)


def _notch_webs(part: KitPart, inner: Sequence[bd.Wire]) -> list[Web]:
    """The wood round each notch the part records (`kit.Notch`): to every hole, above its round top to the edge, and
    beside each of its walls at its top's height. None on the edge it opens on, which it opens."""
    found: list[Web] = []
    for notch in part.notches:
        x, y, r, up = notch.top_m[0], notch.top_m[1], 0.5 * notch.width_m, -notch.opens
        name = f"the notch for the {notch.purpose} at ({x * MM_PER_M:.1f}, {y * MM_PER_M:.1f}) mm"
        opening = opening_face(part.outline, notch)
        found += [Web(part.label, (name, _name(_middle(w))), opening.distance_to(w), (notch.top_m, _middle(w)))
                  for w in inner]
        found += [Web(part.label, (name, f"{EDGE} above it"),
                      wood_above_m(part.outline, Hole(x, y, notch.width_m), up), (notch.top_m,))]
        found += [Web(part.label, (name, f"{EDGE} {word} it"), _beside_m(part.outline, x + side * r, y, side),
                      (notch.top_m,)) for side, word in ((-1.0, "ahead of"), (1.0, "behind"))]
    return found


def _rows(kit: Kit) -> Iterator[TabCheck]:
    """The kit's own check table: every report's rows."""
    for report in (kit.tail, kit.nose, kit.controls, kit.mounts, kit.main_legs, kit.boom):
        yield from getattr(report, "checks", ())


def _cover(web: Web, kit: Kit) -> Optional[WebCover]:
    """The cover of a web from an opening to the edge: the same part and opening, a web no wider than the one cut, and
    its row in the kit's checks, passing."""
    if web.between[1] != EDGE:
        return None
    rows = list(_rows(kit))
    for cover in kit.web_covers:
        is_here = cover.part == web.part and math.dist(cover.hole_m, web.holes[0]) <= SAME_HOLE_M
        has_row = any(row.name == cover.check and math.isclose(row.ratio, cover.ratio) and passes((row,))
                      for row in rows)
        if is_here and cover.web_m <= web.web_m + EPS_M and has_row:
            return cover
    return None


def _all(parts: Sequence[KitPart]) -> list[Web]:
    return [web for part in parts for web in thin_webs(part)]


def covered(kit: Kit) -> list[tuple[Web, WebCover]]:
    """The thin webs a passing row covers, with their covers."""
    return [(web, cover) for web in _all(kit.parts) if (cover := _cover(web, kit)) is not None]


def uncovered(kit: Kit) -> list[Web]:
    """The thin webs nothing covers."""
    return [web for web in _all(kit.parts) if _cover(web, kit) is None]


def _deferred(web: Web, kit: Kit) -> bool:
    """A thin web in the tail whose own report already says the kit is not to be built (a part missing or loose,
    `tail_hold.with_tail`): that fault is the one to read first, and its rows, which cover the tail's thin webs, could
    not be made (rb-faults review I1)."""
    return kit.tail is not None and bool(kit.tail.faults) and TAIL_PART.match(web.part) is not None


POD_SIZED: Final[frozenset[str]] = frozenset({"bulkhead", "former", "crutch"})  # families the pod's width sizes


def with_deferred(kit: Kit) -> Kit:
    """`kit` whose tail report also names each thin web left to its fault (`_deferred`), to be cured with it
    (review N4)."""
    deferred = [web for web in uncovered(kit) if _deferred(web, kit)]
    if not deferred or kit.tail is None:
        return kit
    also = "; ".join(f"{web.part}: {web.between[0]} and {web.between[1]} leave {web.web_m * MM_PER_M:.2f} mm"
                     for web in deferred)
    said = f"also, once that is cured, wood under {MIN_WEB_M * MM_PER_M:.0f} mm: {also}"
    return dataclasses.replace(kit, tail=dataclasses.replace(kit.tail, faults=(*kit.tail.faults, said)))


def check_webs(kit: Kit) -> None:
    """Refuses a kit with a thin web nothing covers, naming the part and both features; but for one in a tail whose
    report already has a fault (`_deferred`). Necks of an outline itself (`outline_neck`) are surveyed, not refused:
    the crutch's touching component openings, the one known, have no cure in yet (the controller's ruling of
    2026-12-31, after-merge)."""
    found = [web for web in uncovered(kit) if not _deferred(web, kit)]
    if found:
        said = "; ".join(f"{web.part}: {web.between[0]} and {web.between[1]} leave {web.web_m * MM_PER_M:.2f} mm of "
                         f"wood, less than the {MIN_WEB_M * MM_PER_M:.0f} mm the kit keeps round every hole and slot"
                         for web in sorted(found, key=lambda web: web.web_m))
        families = {p.label: p.family for p in kit.parts}
        if any(families.get(web.part) in POD_SIZED for web in found):  # a wider pod gives these parts more wood
            raise KitUnavailable(said, grows="width")
        raise WebRefusal(said)


def outline_neck(part: KitPart) -> Optional[str]:
    """In words, a neck narrower than MIN_WEB_M by which a sheet's own outline holds two of its regions together, or
    None (review-17d, the controller's ruling of 2026-12-31: on g1 the crutch's two halves were tied by 0.01 mm
    between two openings open to its rim, which no hole-to-edge web measures). The outline is shrunk by half of
    MIN_WEB_M less NECK_TOL_M: a neck then parts it into more than one face, while a tab or a tip thinner than
    MIN_WEB_M only vanishes, so topology tells a bridge from a tab. A shrink the geometry library cannot make is told
    as a neck: the sheet cannot be offset there."""
    try:
        shrunk = bd.offset(part.outline, amount=-(0.5 * MIN_WEB_M - NECK_TOL_M))
    except (RuntimeError, ValueError):
        return (f"{part.label}: the sheet cannot be offset {0.5 * MIN_WEB_M * MM_PER_M:.0f} mm inward: somewhere it "
                f"is thinner than {MIN_WEB_M * MM_PER_M:.0f} mm")
    pieces = [f for f in shrunk.faces() if f.area > NECK_AREA_M2]
    if len(pieces) <= 1:
        return None
    _, near, _ = pieces[0].distance_to_with_closest_points(pieces[1])
    return (f"{part.label}: its outline narrows to under {MIN_WEB_M * MM_PER_M:.0f} mm, holding {len(pieces)} pieces "
            f"of it together by a neck near ({near.X * MM_PER_M:.1f}, {near.Y * MM_PER_M:.1f}) mm")
