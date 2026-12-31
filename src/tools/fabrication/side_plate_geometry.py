"""The side plates and their holes, measured on the kit's parts as they are cut (SI), for the flat wing box's checks
(`flat_box_geometry`, `side_plate_tabs`). The round kit's own check (`round_geometry`, `check_side_plates`) went with
the round kit (Task 16)."""

import dataclasses
import logging
import math
from typing import Final, Optional, Sequence

import build123d as bd
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps

from src.tools.fabrication.formers import Mount
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import Hole, common, rect_face, shape_area
from src.tools.fabrication.side_plate_tabs import BOLT_HOLE_NAME, GluePatch, PlateHole, SidePlate
from src.tools.fabrication.tubes import FIT_EPS_M, SparPlan

logger = logging.getLogger(__name__)
PLATE_LABELS: Final[dict[int, str]] = {1: "WM-R", -1: "WM-L"}
EDGE_STEP_M: Final[float] = 1e-6  # a line that measures wood starts this far off the edge it starts at
REACH_M: Final[float] = 2.0  # longer than any former or plate
Point = tuple[float, float]


def run_m(faces: Sequence[bd.Face], start: Point, direction: Point) -> float:
    """How far the wood goes on unbroken from `start` (an edge, in a part's local plane) along `direction`: 0 where it
    does not begin there."""
    end = (start[0] + REACH_M * direction[0], start[1] + REACH_M * direction[1])
    line = bd.Edge.make_line((*start, 0.0), (*end, 0.0))
    runs = [0.0]
    for face in faces:
        found = line.intersect(face)
        pieces = found if isinstance(found, list) else ([] if found is None else [found])
        for edge in (e for piece in pieces for e in piece.edges()):
            near, far = sorted(math.dist(start, (p.X, p.Y)) for p in (edge @ 0.0, edge @ 1.0))
            runs += [far] if near <= FIT_EPS_M else []
    return max(runs)


def above_and_below(outline: bd.Face, hole: Hole) -> tuple[float, float]:
    radius = 0.5 * hole.diameter_m + EDGE_STEP_M
    return (run_m([outline], (hole.x_m, hole.y_m + radius), (0.0, 1.0)),
            run_m([outline], (hole.x_m, hole.y_m - radius), (0.0, -1.0)))


def glue_patch(faces: Sequence[bd.Face], load_line_m: float) -> GluePatch:
    """The patch that `faces` (which do not overlap) make in a plate's local plane, its load along local Y at x =
    `load_line_m`."""
    whole = GProp_GProps()
    for face in faces:
        part = GProp_GProps()
        BRepGProp.SurfaceProperties_s(face.wrapped, part)
        whole.Add(part)
    middle = whole.CentreOfMass()
    corners = [(edge @ share) for face in faces for edge in face.edges() for share in (0.0, 0.5, 1.0)]
    reach = max((math.dist((p.X, p.Y), (middle.X(), middle.Y())) for p in corners), default=0.0)
    return GluePatch(whole.Mass(), whole.MatrixOfInertia().Value(3, 3), reach, middle.X() - load_line_m)


def _lap(plate: bd.Face, boss: Optional[KitPart], front_m: float, hole_edge_m: float) -> GluePatch:
    """All of the plate that a second tab sheet covers: its full depth from the fore former back to the sleeve's hole,
    and under the boss it is one piece with."""
    ahead = common(plate, rect_face(front_m, -REACH_M, max(hole_edge_m, front_m + EDGE_STEP_M), REACH_M))
    under = None if boss is None else common(plate, boss.outline)
    covered = [shape for shape in (ahead, under) if shape is not None]
    if not covered:
        return GluePatch(0.0, 0.0, 0.0, 0.0)
    joined = covered[0] if len(covered) == 1 else covered[0].fuse(covered[1]).clean()
    return glue_patch(joined.faces(), front_m)


def side_plate_of(plate: KitPart, boss: Optional[KitPart], mount: Mount, spar: SparPlan,
                  pin_tab_x_m: float) -> SidePlate:
    """One side plate as cut (local X -> x, local Y -> z), with the sleeve's boss."""
    outline, sleeve = plate.outline, mount.holes.socket
    hole_edge_m, tab_middle_m = sleeve.x_m - 0.5 * sleeve.diameter_m, 0.5 * sum(mount.tab_z_m)
    middle = (0.5 * (mount.body_x_m[0] + hole_edge_m), tab_middle_m)
    depth = run_m([outline], middle, (0.0, 1.0)) + run_m([outline], middle, (0.0, -1.0))
    over, under = above_and_below(outline, sleeve)
    boss_over, boss_under = (0.0, 0.0) if boss is None else above_and_below(boss.outline, _boss_hole(boss))

    def small(name: str, hole: Hole) -> PlateHole:
        above, below = above_and_below(outline, hole)
        return PlateHole(name, pin_tab_x_m - hole.x_m, hole.diameter_m, above, below)
    return SidePlate(
        depth_m=depth, hole_m=sleeve.diameter_m, sleeve_od_m=spar.socket.od_m, over_m=over, under_m=under,
        boss_over_m=boss_over, boss_under_m=boss_under,
        boss_glue_m2=0.0 if boss is None else shape_area(common(boss.outline, outline)),
        lap=_lap(outline, boss, mount.body_x_m[0], hole_edge_m),
        pin_from_pin_tab_m=pin_tab_x_m - mount.holes.pin.x_m, bolt_from_pin_tab_m=pin_tab_x_m - mount.holes.bolt.x_m,
        holes=(small("the pin's hole", mount.holes.pin), small(BOLT_HOLE_NAME, mount.holes.bolt)))


def _boss_hole(boss: KitPart) -> Hole:
    """The sleeve's hole as the boss has it: its only round cut."""
    box = boss.outline.inner_wires()[0].bounding_box()
    return Hole(0.5 * (box.min.X + box.max.X), 0.5 * (box.min.Y + box.max.Y), box.max.Y - box.min.Y)


def weaker_plate(a: SidePlate, b: SidePlate) -> SidePlate:
    """The smaller figure of the two sides wherever an opening may have cut one of them."""
    holes = tuple(dataclasses.replace(p, over_m=min(p.over_m, q.over_m), under_m=min(p.under_m, q.under_m))
                  for p, q in zip(a.holes, b.holes))
    least = {name: min(getattr(a, name), getattr(b, name))
             for name in ("depth_m", "over_m", "under_m", "boss_over_m", "boss_under_m", "boss_glue_m2")}
    lap = min(a.lap, b.lap, key=lambda patch: patch.area_m2)
    return dataclasses.replace(a, **least, holes=holes, lap=lap)


