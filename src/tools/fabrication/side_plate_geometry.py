"""The side plates and the formers round their tabs, measured on the kit's parts as they are cut (SI), for
`side_plate_tabs`; and the check that the kit reports (`check_side_plates`), which never stops a kit."""

import dataclasses
import logging
import math
from typing import Final, Mapping, Optional, Sequence

import build123d as bd
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication.formers import Mount
from src.tools.fabrication.fuselage_parts import wing_box_mount
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import Hole, common, rect_face, shape_area
from src.tools.fabrication.side_plate_tabs import (BOLT_HOLE_NAME, FormerWood, GluePatch, PlateHole, SidePlate,
                                                   TabGeometry, TabReport, tab_report)
from src.tools.fabrication.tubes import FIT_EPS_M, KitUnavailable, SparPlan
from src.tools.fabrication.wing_box_bosses import BOSS_LABELS
from src.tools.fabrication.wing_joint_loads import joint_cases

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


def _former_wood(formers: Sequence[bd.Face], mount: Mount, side: int, wider_m: float = 0.0) -> FormerWood:
    """The wood round one plate's slot in a former (local X -> y, local Y -> z), on the right (1) or the left (-1); with
    `wider_m`, what would be left if the slot were that much wider inboard."""
    low, high = mount.tab_z_m
    inner_m = mount.y_inner_m - wider_m
    inner, outer = side * (inner_m - EDGE_STEP_M), side * (mount.y_outer_m + EDGE_STEP_M)
    over = sum(run_m(formers, (y, high), (0.0, 1.0)) for y in (inner, outer))
    under = sum(run_m(formers, (y, low), (0.0, -1.0)) for y in (inner, outer))
    levels = (low + EDGE_STEP_M, 0.5 * (low + high), high - EDGE_STEP_M)
    posts = min(run_m(formers, (side * mount.y_outer_m, z), (side, 0.0))
                + min(run_m(formers, (side * inner_m, z), (-side, 0.0)), inner_m)  # to the middle
                for z in levels)
    return FormerWood(min(over, under), posts)


def weaker_wood(woods: Sequence[FormerWood]) -> FormerWood:
    return FormerWood(min(w.wood_over_m for w in woods), min(w.posts_m for w in woods))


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


def round_geometry(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings,
                   parts: Sequence[KitPart]) -> TabGeometry:
    """The side plates and their two formers as the kit cuts them today: one sheet each. `parts` are the kit's fuselage
    parts with every opening cut; the smaller figure of the left and the right side counts."""
    mount = wing_box_mount(layout, spar, settings)
    half_t = 0.5 * settings.sheet_for("former").thickness_m
    fore_x, pin_x = mount.x_min_m + half_t, mount.x_max_m - half_t  # the middles of the two formers
    by_label: Mapping[str, KitPart] = {part.label: part for part in parts}

    def uppers(station_m: float) -> list[KitPart]:
        found = [p for p in parts if p.family == "former" and abs(p.location.position.X - station_m) <= FIT_EPS_M
                 and p.label.rstrip("abcdefgh").endswith("U")]
        if not found:
            raise KitUnavailable(f"the side plates' tabs have no former at x = {station_m:.3f} m")
        return found

    def wood(formers: Sequence[KitPart], wider_m: float = 0.0) -> FormerWood:
        faces = [p.outline for p in formers]
        return weaker_wood([_former_wood(faces, mount, side, wider_m) for side in PLATE_LABELS])
    fore, pin = uppers(mount.x_min_m), uppers(mount.x_max_m - 2.0 * half_t)
    plates = [side_plate_of(by_label[label], by_label.get(BOSS_LABELS[side]), mount, spar, pin_x)
              for side, label in PLATE_LABELS.items()]
    held, round_two = wood(fore), wood(fore, settings.sheet_for("plate").thickness_m)
    # a round pod has more wood over the wider slot's inner corner; that gain is not counted, a loss is
    wide = FormerWood(min(held.wood_over_m, round_two.wood_over_m), round_two.posts_m)
    return TabGeometry(tab_sheets=1, former_sheets=1, tab_height_m=mount.tab_z_m[1] - mount.tab_z_m[0],
                       wood_over_m=held.wood_over_m, posts_m=held.posts_m, gap_m=pin_x - fore_x,
                       socket_m=mount.holes.socket.x_m - fore_x, plate_span_m=mount.y_inner_m + mount.y_outer_m,
                       pin_former=wood(pin), plate=weaker_plate(*plates),
                       fore_former=" and ".join(p.label for p in fore), fore_wood=(held, wide))


def check_side_plates(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings,
                      parts: Sequence[KitPart]) -> TabReport:
    """The kit's report on its side plates. It only reports, so nothing that goes wrong in it may stop a kit: the kit
    then says that its tabs could not be checked, and does not read as ready to build."""
    try:
        return tab_report(round_geometry(layout, spar, settings, parts), joint_cases(sizing, layout, spar, settings),
                          settings)
    except Exception as exc:  # noqa: BLE001 - reported on the build sheet and logged with its traceback
        logger.exception("the side plates' tabs could not be checked")
        reason = " ".join(str(exc).split()) or type(exc).__name__
        return TabReport(None, "Do not build this kit as drawn: the tabs of the side plates WM-L and WM-R, which carry "
                               f"the wing, could not be checked. The check stopped with: {reason}")
