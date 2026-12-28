"""Flat rib outlines for the laser-cut kit: airfoil, LE/TE stock notches, holes and lightening holes.

Outlines live in the rib's local XY plane (metres): x aft along the chord from the leading edge,
y in the airfoil thickness direction. Outlines are nominal (no kerf)
and follow the airfoil exactly: the iron-on film covering adds no thickness.
"""

import copy
import logging
import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final, Iterable, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, camber_at
from src.tools.fabrication.tubes import AREA_EPS_M2, FIT_EPS_M, MIN_WEB_M, KitUnavailable

MIN_LIGHTENING_DIAMETER_M: Final[float] = 0.006  # smaller holes save too little to be worth cutting
# An edge threshold, not a bound on displacement: 0.3 mm is about 4x the 75 um kerf, so the kerf offset cannot fold
# a sliver, and far below MIN_WEB_M. A run of several short edges closes up as one move and can shift the outline by
# up to about 0.4 mm (seen at the D-box step of outboard g2 ribs); the spar web is re-checked on the final outline.
MIN_OUTLINE_EDGE_M: Final[float] = 0.0003
CUTTER_REACH_FACTOR: Final[float] = 2.0  # cutting rectangles extend this many chords past the rib
# Task 13n: the outlines are reused by value. A closure asks for about 2,500 airfoil faces and 2,100 notched profiles
# of fewer than 200 distinct ones (closure-profile.md: 25 s of OCC booleans on repeats). The key is everything an
# outline reads: the airfoil (`AirfoilShape`, a frozen dataclass hashed by value: name, coordinates, thickness), the
# chord, the inset and where it ends, and of the settings only `le_side_m` and `te_chord_m`; the rest are this
# module's constants (CUTTER_REACH_FACTOR, MIN_OUTLINE_EDGE_M) and `camber_at`, pure in the airfoil. Every caller gets
# its own deep copy (a new TShape), so nothing a caller does to its face reaches the cache. The key leaves out the
# module's constants and its patchable internals: a test that patches one after a cached build would get a stale face,
# so conftest clears the cache before and after each test.
OUTLINE_CACHE_SIZE: Final[int] = 2048


@dataclass(frozen=True)
class Hole:
    x_m: float
    y_m: float
    diameter_m: float


def rect_face(x0: float, y0: float, x1: float, y1: float) -> bd.Face:
    corners = [(x0, y0, 0.0), (x1, y0, 0.0), (x1, y1, 0.0), (x0, y1, 0.0)]
    return bd.Face(bd.Wire.make_polygon(corners, close=True))


def circle_face(hole: Hole) -> bd.Face:
    circle = bd.Face(bd.Wire([bd.Edge.make_circle(hole.diameter_m / 2.0)]))
    return circle.moved(bd.Location((hole.x_m, hole.y_m, 0.0)))


def largest_face(shape: bd.Shape) -> bd.Face:
    """The biggest face of a boolean result (slivers cut free by a notch are dropped)."""
    faces = shape.faces()
    if not faces:
        raise KitUnavailable("a rib outline was cut away entirely")
    return max(faces, key=lambda f: f.area)


def camber_point(airfoil: AirfoilShape, chord_m: float, x_over_c: float) -> tuple[float, float]:
    """Local (x, y) of the mean line at chordwise fraction `x_over_c`."""
    return x_over_c * chord_m, camber_at(airfoil, x_over_c) * chord_m


def _airfoil_face(airfoil: AirfoilShape, chord_m: float) -> bd.Face:
    pts = [(chord_m * x, chord_m * z, 0.0) for x, z in airfoil.coordinates]
    if pts[0] == pts[-1]:
        pts = pts[:-1]  # make_polygon closes the loop itself
    return bd.Face(bd.Wire.make_polygon(pts, close=True))


_airfoil_face_of = lru_cache(maxsize=OUTLINE_CACHE_SIZE)(_airfoil_face)


def airfoil_face(airfoil: AirfoilShape, chord_m: float) -> bd.Face:
    """The airfoil's outline at `chord_m` (reused by value: OUTLINE_CACHE_SIZE; a copy of its own)."""
    return copy.deepcopy(_airfoil_face_of(airfoil, chord_m))


airfoil_face.__wrapped__ = _airfoil_face  # type: ignore[attr-defined]  # the uncached outline (tests)


def without_slivers(face: bd.Face) -> bd.Face:
    """`face` with its outline's edges shorter than MIN_OUTLINE_EDGE_M closed up. Only a face whose outline is all
    straight edges and that has no inner wire is cleaned; any other face is returned unchanged."""
    edges = face.outer_wire().edges()
    if any(e.geom_type != bd.GeomType.LINE for e in edges) or face.inner_wires():
        return face
    points = [e.start_point() for e in edges if e.length >= MIN_OUTLINE_EDGE_M]
    return bd.Face(bd.Wire.make_polygon(points, close=True))


# The nose's inward offset: rounded corners (Kind.ARC), as every kit was cut; where the kernel cannot take it, the
# corners meet as the offset lines' intersection instead (Kind.INTERSECTION). An inward offset rounds only the outline's
# reflex corners, so the two differ there by under the inset. Review 13p-b, I3: SD7037 at 113.7 mm with the 1.5 mm
# D-box sheet (g1 re-run at 1.5 h endurance) failed with ARC at every cut tried ("2D offset failed"), not with
# INTERSECTION.
logger = logging.getLogger(__name__)
NOSE_OFFSET_KINDS: Final[tuple[bd.Kind, ...]] = (bd.Kind.ARC, bd.Kind.INTERSECTION)


# Where neither offset kind is taken (g1 at 1.5 h: SD7037 at 154.2 mm, both failed), the nose is eroded instead: the
# common part of the nose moved by the inset in ERODE_DIRECTIONS directions round a circle. That is an inward offset by
# a polygon inscribed in the inset's circle, so the nose stands back by at least cos(pi / n) of the inset everywhere
# (n = 32: 0.995, 7 um short at 1.5 mm) and by at most the inset; every step is a boolean, which the kernel takes.
ERODE_DIRECTIONS: Final[int] = 32


def _eroded(face: bd.Face, inset_m: float) -> bd.Face:
    """`face` eroded by `inset_m` (ERODE_DIRECTIONS)."""
    eroded = face
    for k in range(ERODE_DIRECTIONS):
        angle = 2.0 * math.pi * k / ERODE_DIRECTIONS
        moved = face.moved(bd.Location((inset_m * math.cos(angle), inset_m * math.sin(angle), 0.0)))
        eroded = largest_face(eroded.intersect(moved))
    return eroded


def _inset_nose(full: bd.Face, reach: float, inset_m: float, end_x_m: float) -> bd.Face:
    """The nose cut 2 insets aft of the inset's end, offset inward by `inset_m` (NOSE_OFFSET_KINDS in turn), else
    eroded (ERODE_DIRECTIONS)."""
    nose_cut = without_slivers(largest_face(full.cut(rect_face(end_x_m + 2.0 * inset_m, -reach, reach, reach))))
    for kind in NOSE_OFFSET_KINDS:
        try:
            return largest_face(bd.offset(nose_cut, amount=-inset_m, kind=kind))
        except RuntimeError:  # build123d: "2D offset failed with distance ..."
            continue
    logger.info("nose offset refused by the kernel at both corner kinds; eroded instead")
    return _eroded(nose_cut, inset_m)


def inset_airfoil_face(airfoil: AirfoilShape, chord_m: float, inset_m: float, end_x_m: float) -> bd.Face:
    """Airfoil with its skin inset by `inset_m` ahead of local x = `end_x_m` (the D-box sheet sits on the step).

    (airfoil, x >= end) joined to (nose, x < end); the nose is the airfoil cut at end + 2 inset and offset inward by
    inset. Only the nose is offset: an inward offset of the whole airfoil self-intersects at the sharp trailing edge.
    The cut can land a hair from an airfoil vertex; that sliver edge is closed up before the offset, which the kernel
    cannot take round it (Task 11c: the Raptor G1's sd7037 root, a 0.137 mm edge, "2D offset failed").
    """
    reach = CUTTER_REACH_FACTOR * chord_m
    full = _airfoil_face_of(airfoil, chord_m)  # read only: every boolean below returns a new face
    nose = _inset_nose(full, reach, inset_m, end_x_m)
    inset_nose = largest_face(nose.cut(rect_face(end_x_m, -reach, reach, reach)))
    aft = largest_face(full.cut(rect_face(-reach, -reach, end_x_m, reach)))
    return without_slivers(largest_face(inset_nose.fuse(aft).clean()))


def _outline(airfoil: AirfoilShape, chord_m: float, le_side_m: float, te_chord_m: float, inset_m: float,
             inset_end_x_m: float) -> bd.Face:
    """`notched_profile` on exactly the inputs it reads (its cache key)."""
    reach = CUTTER_REACH_FACTOR * chord_m
    le = le_side_m
    le_y = camber_at(airfoil, 0.0) * chord_m
    le_notch = rect_face(-reach, le_y - le / 2.0, le, le_y + le / 2.0)
    te_cut = rect_face(chord_m - te_chord_m, -reach, chord_m + reach, reach)
    if chord_m - te_chord_m <= le:
        raise KitUnavailable(f"a {chord_m * 1e3:.0f} mm rib is too short for its LE and TE stock")
    outline = inset_airfoil_face(airfoil, chord_m, inset_m, inset_end_x_m) if inset_m > 0.0 \
        else _airfoil_face_of(airfoil, chord_m)
    cut = largest_face(outline.cut(le_notch, te_cut))
    # K-32 / K-34: the notch can meet the airfoil (or an inset nose) a hair from its corner and leave an outline edge
    # shorter than MIN_OUTLINE_EDGE_M (0.3 mm, about 4x the 75 um kerf offset), so every outline, plain or inset, is
    # cleaned after the cuts.
    return without_slivers(cut)


_outline_of = lru_cache(maxsize=OUTLINE_CACHE_SIZE)(_outline)


def _notched_profile(airfoil: AirfoilShape, chord_m: float, settings: FabricationSettings,
                     inset_m: float = 0.0, inset_end_x_m: float = 0.0) -> bd.Face:
    return _outline(airfoil, chord_m, settings.le_side_m, settings.te_chord_m, inset_m, inset_end_x_m)


def notched_profile(airfoil: AirfoilShape, chord_m: float, settings: FabricationSettings,
                    inset_m: float = 0.0, inset_end_x_m: float = 0.0) -> bd.Face:
    """Airfoil with a square LE-stock notch at the nose and cut back to the TE stock; with `inset_m` > 0 the skin
    ahead of `inset_end_x_m` is inset by `inset_m` (D-box). Reused by value (OUTLINE_CACHE_SIZE); a copy of its own."""
    return copy.deepcopy(_outline_of(airfoil, chord_m, settings.le_side_m, settings.te_chord_m, inset_m,
                                     inset_end_x_m))


notched_profile.__wrapped__ = _notched_profile  # type: ignore[attr-defined]  # the uncached outline (tests)


def clear_outline_cache() -> None:
    """Empty the outline caches (conftest, between tests)."""
    _airfoil_face_of.cache_clear()
    _outline_of.cache_clear()


def outline_cache_info() -> dict[str, Any]:
    return {"airfoil_face": _airfoil_face_of.cache_info(), "notched_profile": _outline_of.cache_info()}


def split_at(face: bd.Face, x_m: float) -> tuple[bd.Face, bd.Face]:
    """(fore, aft) pieces of `face` either side of the line local x = `x_m` (a control-surface hinge)."""
    box = face.bounding_box()
    if not box.min.X < x_m < box.max.X:
        raise KitUnavailable(f"hinge at x = {x_m * 1e3:.1f} mm misses the rib")
    reach = CUTTER_REACH_FACTOR * (box.max.X - box.min.X)
    fore = largest_face(face.cut(rect_face(x_m, -reach, box.max.X + reach, reach)))
    aft = largest_face(face.cut(rect_face(box.min.X - reach, -reach, x_m, reach)))
    return fore, aft


def contains(face: bd.Face, hole: Hole) -> bool:
    return face.is_inside(bd.Vector(hole.x_m, hole.y_m, 0.0))


def clearance_m(face: bd.Face, x_m: float, y_m: float, holes: Sequence[Hole]) -> float:
    """Distance from a point inside `face` to its outline, its existing openings and the edge of every hole
    in `holes` (negative inside one)."""
    point, vertex = bd.Vector(x_m, y_m, 0.0), bd.Vertex(x_m, y_m, 0.0)
    gaps = [vertex.distance_to(wire) for wire in (face.outer_wire(), *face.inner_wires())]
    gaps += [(point - bd.Vector(h.x_m, h.y_m, 0.0)).length - h.diameter_m / 2.0 for h in holes]
    return min(gaps)


def keeps_web(face: bd.Face, hole: Hole, others: Sequence[Hole]) -> bool:
    """True when `hole` sits inside `face` with MIN_WEB_M to the outline and to every other hole (to FIT_EPS_M: an
    exact fit passes despite float round-off, D9)."""
    if not contains(face, hole):
        return False
    return clearance_m(face, hole.x_m, hole.y_m, others) - hole.diameter_m / 2.0 >= MIN_WEB_M - FIT_EPS_M


def lightening_holes(
    face: bd.Face, fixed: Sequence[Hole], centres: Iterable[tuple[float, float]]
) -> tuple[Hole, ...]:
    """Largest circle at each candidate centre that keeps MIN_WEB_M to the outline and every hole.

    Candidates outside the face, inside another hole, or with room only for a hole smaller than
    MIN_LIGHTENING_DIAMETER_M are skipped (small tip ribs simply get none).
    """
    placed: list[Hole] = []
    for x, y in centres:
        if not face.is_inside(bd.Vector(x, y, 0.0)):
            continue
        diameter = 2.0 * (clearance_m(face, x, y, (*fixed, *placed)) - MIN_WEB_M)
        if diameter >= MIN_LIGHTENING_DIAMETER_M:
            placed.append(Hole(x, y, diameter))
    return tuple(placed)


def drill(face: bd.Face, holes: Sequence[Hole], label: str) -> bd.Face:
    """Cut `holes` from `face`; each must stay a closed hole inside the outline."""
    if not holes:
        return face
    result = face.cut(*(circle_face(h) for h in holes)).faces()
    if len(result) != 1 or len(result[0].inner_wires()) != len(face.inner_wires()) + len(holes):
        raise KitUnavailable(f"a hole breaks out of rib {label}")
    return result[0]


def oblique_diameter_m(od_m: float, thickness_m: float, lean: float) -> float:
    """Round hole (before fit clearance) that clears a rod of `od_m` crossing a slab of `thickness_m` along a line
    leaning `lean` (off-normal travel per unit along the normal): the section is an ellipse od / cos long that also
    walks t tan across the thickness (R19)."""
    return od_m * math.hypot(1.0, lean) + thickness_m * lean


# ------------------------------------------------------------------------- face booleans ---
def shape_area(shape: Optional[bd.Shape]) -> float:
    return 0.0 if shape is None else sum(f.area for f in shape.faces())


def common(a: bd.Shape, b: bd.Shape) -> Optional[bd.Shape]:
    """Boolean intersection as one shape (Build123d may return a list of pieces), or None when empty."""
    result = a.intersect(b)
    pieces = result if isinstance(result, list) else ([] if result is None else [result])
    faces = [f for piece in pieces for f in piece.faces()]
    return bd.Compound(faces) if faces else None


def single_face(shape: bd.Shape, label: str) -> bd.Face:
    faces = shape.faces()
    if len(faces) != 1:
        raise KitUnavailable(f"part {label} falls apart into {len(faces)} pieces")
    return faces[0]


def through_rim(cut: bd.Face, rim: bd.Face) -> bd.Face:
    """`cut`, extended through `rim` on each side that comes within MIN_WEB_M of it: no web fits between the opening
    and the rim there, so it is a notch (a payload opening flush with the crutch end is one, not a hole with a 2 mm
    web). Only a rectangular opening is extended, and only straight out of its own sides."""
    if shape_area(cut.cut(rim)) > AREA_EPS_M2:  # already a notch
        return cut
    box = cut.bounding_box()
    if abs(cut.area - box.size.X * box.size.Y) > AREA_EPS_M2:
        return cut
    x0, y0, x1, y1, w = box.min.X, box.min.Y, box.max.X, box.max.Y, MIN_WEB_M
    strips = (rect_face(x1, y0, x1 + w, y1), rect_face(x0 - w, y0, x0, y1),
              rect_face(x0, y1, x1, y1 + w), rect_face(x0, y0 - w, x1, y0))
    reaching = [strip for strip in strips if shape_area(strip.cut(rim)) > AREA_EPS_M2]  # a gap under MIN_WEB_M
    return single_face(cut.fuse(*reaching).clean(), "opening") if reaching else cut
