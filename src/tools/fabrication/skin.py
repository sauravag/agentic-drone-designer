"""The pod's skin as geometry for the kit's parts (SI, x aft from the nose): the outline of a section of it, the
whole pod as a solid, and its skin alone. The sizes come from `PodShape`; a round pod keeps the circles and the revolved
shapes it always had, so its kit files do not change.
"""

from typing import Final, Sequence

import build123d as bd

from src.tools.fabrication.rib_outline import Hole, circle_face, rect_face
from src.tools.sizing.pod_shape import PodSection, PodShape

FULL_TURN_DEG: Final[float] = 360.0
QUARTER_TURN_DEG: Final[float] = 90.0
MIN_EDGE_M: Final[float] = 1e-9  # a straight side this short is no side (corners that meet)


def _corner_arc(section: PodSection, side_y: int, side_z: int, start_deg: float) -> bd.Edge:
    """The quarter circle in one corner (`side_y`, `side_z` = +-1), counter-clockwise from `start_deg`."""
    centre = (side_y * (section.half_width_m - section.corner_radius_m),
              side_z * (section.half_height_m - section.corner_radius_m), 0.0)
    return bd.Edge.make_circle(section.corner_radius_m, bd.Plane(centre), start_deg, start_deg + QUARTER_TURN_DEG)


def section_face(section: PodSection) -> bd.Face:
    """The section as a face, local X = aircraft y and local Y = z: a true circle for a round one, else a rectangle
    whose corners are true quarter circles."""
    if section.is_round:
        return circle_face(Hole(0.0, 0.0, 2.0 * section.half_width_m))
    if section.corner_radius_m <= MIN_EDGE_M:
        return rect_face(-section.half_width_m, -section.half_height_m, section.half_width_m, section.half_height_m)
    corners = ((1, 1), (-1, 1), (-1, -1), (1, -1))  # counter-clockwise from the +y side
    arcs = [_corner_arc(section, y, z, k * QUARTER_TURN_DEG) for k, (y, z) in enumerate(corners)]
    joins = [(a.end_point(), b.start_point()) for a, b in zip(arcs, [*arcs[1:], arcs[0]])]
    sides = [bd.Edge.make_line(p, q) for p, q in joins if (q - p).length > MIN_EDGE_M]
    return bd.Face(bd.Wire([*arcs, *sides]))


def revolved(points: Sequence[tuple[float, float]]) -> bd.Solid:
    """The closed (x, r) polygon, drawn in the XZ plane, revolved a full turn about the x axis."""
    face = bd.Face(bd.Wire.make_polygon([(x, 0.0, r) for x, r in points], close=True))
    return bd.Solid.revolve(face, FULL_TURN_DEG, bd.Axis.X)


def ruled_loft(sections: Sequence[bd.Vertex | bd.Wire]) -> bd.Solid:
    """The ruled solid through `sections` (wires; a point may close either end): `Solid.loft` (build123d 0.14, where
    `Solid.make_loft` is deprecated and delegates to it), or `Solid.make_loft` where `loft` does not exist yet (0.13);
    the same OCC loft either way."""
    loft = getattr(bd.Solid, "loft", None)
    if loft is None:
        return bd.Solid.make_loft(sections, ruled=True)
    return loft(sections, ruled=True)


def _wire_at(pod: PodShape, x_m: float) -> bd.Wire:
    """The pod's outline standing across the pod at station x."""
    across = bd.Plane(origin=(x_m, 0.0, 0.0), x_dir=(0.0, 1.0, 0.0), z_dir=(1.0, 0.0, 0.0))
    return section_face(pod.section_at(x_m)).moved(bd.Location(across)).outer_wire()


def _radii(pod: PodShape) -> list[tuple[float, float]]:
    """(x, radius) of a round pod at its profile stations, 0 at the nose and tail points."""
    return [(x, pod.section_at(x).half_width_m) for x in pod.stations(0.0, pod.length_m)]


def pod_solid(pod: PodShape) -> bd.Solid:
    """The pod: straight between the stations of its profile, closed to a point at the nose and at the tail."""
    if pod.is_round:
        return revolved(_radii(pod))
    nose, *breaks, tail = pod.stations(0.0, pod.length_m)
    wires = [_wire_at(pod, x) for x in breaks]
    return ruled_loft([bd.Vertex(nose, 0.0, 0.0), *wires, bd.Vertex(tail, 0.0, 0.0)])


def section_bar(section: PodSection, x0_m: float, x1_m: float) -> bd.Solid:
    """A bar along the pod with this section all the way from x0 to x1."""
    across = bd.Plane(origin=(x0_m, 0.0, 0.0), x_dir=(0.0, 1.0, 0.0), z_dir=(1.0, 0.0, 0.0))
    return bd.Solid.extrude(section_face(section).moved(bd.Location(across)), bd.Vector(x1_m - x0_m, 0.0, 0.0))


def pod_skin(pod: PodShape) -> bd.Shell:
    """The pod's skin: the round profile revolved about the x axis, or a flat pod's solid without its inside."""
    if not pod.is_round:
        return pod_solid(pod).shell()
    profile = bd.Wire.make_polygon([(x, 0.0, r) for x, r in _radii(pod)], close=False)
    return bd.Shell.revolve(profile, FULL_TURN_DEG, bd.Axis.X)
