"""A flat-sided pod's wing box measured on the parts as they are cut (SI), for `flat_box_checks`: the sheets that are
really there, the wood round the tabs in each of them, the plates, the glued faces, the cleats and the wing bolt's bay.

A line that measures wood starts at the edge of a slot or a hole where the wing box says it is. Where a part has no wood
there, or is cut at another size, it measures nothing and the check fails."""

import dataclasses
import math
from typing import Final, Mapping, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication import cover_joint
from src.tools.fabrication.flat_box import CLEAT_PREFIXES, FORE_SHEET_LABELS, WingBox
from src.tools.fabrication.flat_box_checks import Cleat, FlatBox, HeldTab, NutSeat
from src.tools.fabrication.formers import Mount
from src.tools.fabrication.fuselage_parts import wing_box_mount
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import common, shape_area
from src.tools.fabrication.side_plate_geometry import (EDGE_STEP_M, PLATE_LABELS, Point, glue_patch, run_m,
                                                       side_plate_of, weaker_plate)
from src.tools.fabrication.side_plate_tabs import FormerWood, SidePlate, TabGeometry
from src.tools.fabrication.tubes import FIT_EPS_M, KitUnavailable, SparPlan
from src.tools.fabrication.wing_retention import NUT_PLATE_LABELS, hex_face

UPWARD: Final[Point] = (0.0, 1.0)
DOWNWARD: Final[Point] = (0.0, -1.0)
ROOT_RIBS: Final[dict[int, str]] = {1: "WR-01", -1: "WL-01"}


def _uppers_at(parts: Sequence[KitPart], station_m: float) -> list[bd.Face]:
    """The upper pieces of the former whose front face is at `station_m`."""
    return [p.outline for p in parts if p.family == "former" and abs(p.location.position.X - station_m) <= FIT_EPS_M
            and p.outline.bounding_box().max.Y > abs(p.outline.bounding_box().min.Y)]


def fore_sheet_faces(parts: Sequence[KitPart], mount: Mount, sheet_m: float) -> list[list[bd.Face]]:
    """The forward socket former's sheets that stand face to face, from the plate forwards."""
    sheets: list[list[bd.Face]] = []
    while True:
        faces = _uppers_at(parts, mount.body_x_m[0] - (len(sheets) + 1) * sheet_m)
        if not faces:
            break
        sheets.append(faces)
    if not sheets:
        raise KitUnavailable(f"the side plates' tabs have no former at x = {mount.body_x_m[0] - sheet_m:.3f} m")
    return sheets


@dataclasses.dataclass(frozen=True)
class _TabWood:
    """The wood of one former sheet round one tab's slot."""

    over_m: float
    under_m: float
    posts_m: float
    to_cover_m: float  # from the slot's outer edge


def _tab_wood(faces: Sequence[bd.Face], mount: Mount, is_fore: bool, side: int) -> _TabWood:
    low, high, inner_m = mount.tab_at(is_fore)
    corners = (side * (inner_m - EDGE_STEP_M), side * (mount.y_outer_m + EDGE_STEP_M))
    levels = (low + EDGE_STEP_M, 0.5 * (low + high), high - EDGE_STEP_M)
    outer = min(run_m(faces, (side * mount.y_outer_m, z), (side, 0.0)) for z in levels)
    inner = min(min(run_m(faces, (side * inner_m, z), (-side, 0.0)) for z in levels), inner_m)  # to the middle
    return _TabWood(sum(run_m(faces, (y, high), UPWARD) for y in corners),
                    sum(run_m(faces, (y, low), DOWNWARD) for y in corners), outer + inner, outer)


def _least(woods: Sequence[_TabWood]) -> _TabWood:
    return _TabWood(*map(min, zip(*(dataclasses.astuple(wood) for wood in woods))))


def _tab_height_m(outline: bd.Face, x_m: float, mount: Mount, is_fore: bool) -> float:
    """The tab's height in its own sheet, `x_m` along it; 0 where the sheet has no tab."""
    low, high, _ = mount.tab_at(is_fore)
    middle = 0.5 * (low + high)
    return run_m([outline], (x_m, middle), UPWARD) + run_m([outline], (x_m, middle), DOWNWARD)


def _crossed_m(faces: Sequence[bd.Face], y_m: float, z_m: tuple[float, float]) -> float:
    """How much of an upright line at `y_m` between two heights has wood behind it."""
    line = bd.Edge.make_line((y_m, z_m[0], 0.0), (y_m, z_m[1], 0.0))
    total = 0.0
    for face in faces:
        found = line.intersect(face)
        pieces = found if isinstance(found, list) else ([] if found is None else [found])
        total += sum(edge.length for piece in pieces for edge in piece.edges())
    return total


@dataclasses.dataclass(frozen=True)
class _Joint:
    """One of the two joints of plates and former, both sides: what its parts are and how thick."""

    place: str
    is_fore: bool
    faces: Sequence[bd.Face]  # of the former's sheet next to the plate
    former_t: float  # of all its sheets
    plates: Sequence[Sequence[KitPart]]  # the sheets of the tab, right and left; the cleats lie on the last of each

    @property
    def tab_sheets(self) -> int:
        return len(self.plates[0])


def _cleats_of(by_label: Mapping[str, KitPart], joint: _Joint, mount: Mount) -> list[KitPart]:
    """The right and the left cleat against this former; none unless both are there."""
    x_m = mount.body_x_m[0] if joint.is_fore else mount.body_x_m[1]

    def end(part: KitPart) -> float:
        box = part.outline.bounding_box()
        return box.min.X if joint.is_fore else box.max.X
    found = [next((p for label, p in by_label.items() if label.startswith(CLEAT_PREFIXES[side])
                   and abs(end(p) - x_m) <= FIT_EPS_M), None) for side in PLATE_LABELS]
    return [cleat for cleat in found if cleat is not None] if None not in found else []


def _shoulders(joint: _Joint, mount: Mount, sheet_m: float) -> tuple[float, float]:
    """(height, area) of the plate's edge that meets wood of the former, above and below the tab: the former may be cut
    away there by its rounded corner or an opening. The lowest sheet's height, the weaker side's area."""
    x_m = mount.body_x_m[0] + EDGE_STEP_M if joint.is_fore else mount.body_x_m[1] - EDGE_STEP_M
    middle = 0.5 * sum(mount.tab_z_m)
    heights = [[_crossed_m(joint.faces, side * _middle_y_m(part, side, sheet_m),
                           (middle - run_m([part.outline], (x_m, middle), DOWNWARD),
                            middle + run_m([part.outline], (x_m, middle), UPWARD))) for part in sheets]
               for side, sheets in zip(PLATE_LABELS, joint.plates)]
    return min(min(side) for side in heights), min(sum(side) for side in heights) * sheet_m


def _held(joint: _Joint, tab_m: float, wood: _TabWood, by_label: Mapping[str, KitPart],
          mount: Mount, sheet_m: float) -> tuple[HeldTab, tuple[Cleat, ...]]:
    """What one tab and its former carry along the pod, and the weaker cleat there."""
    shoulder_m, shoulder_m2 = _shoulders(joint, mount, sheet_m)
    cleats = _cleats_of(by_label, joint, mount)
    found: list[Cleat] = []
    for side, cleat, sheets in zip(PLATE_LABELS, cleats, joint.plates):
        box = cleat.outline.bounding_box()
        depth = _crossed_m(joint.faces, side * _middle_y_m(cleat, side, sheet_m), (box.min.Y, box.max.Y))
        glued = shape_area(common(cleat.outline, sheets[-1].outline))
        found += [Cleat(joint.place, glued, box.size.X, depth * sheet_m)]
    tab = HeldTab(height_m=tab_m, under_m=wood.under_m, slot_glue_m2=tab_m * joint.former_t,
                  to_cover_m=wood.to_cover_m + joint.tab_sheets * sheet_m, shoulder_m=shoulder_m,
                  shoulder_m2=shoulder_m2)
    return tab, tuple(sorted(found, key=lambda cleat: cleat.glue_m2)[:1])


def _middle_y_m(part: KitPart, side: int, sheet_m: float) -> float:
    """How far a sheet's middle is from the middle of the pod: both sides' sheets extrude toward -y."""
    return side * (part.location.position.Y - 0.5 * sheet_m)


def _plate(plate: KitPart, sheet: KitPart, mount: Mount, spar: SparPlan, pin_tab_x_m: float) -> SidePlate:
    """`side_plate_of`, with the second sheet's lap as that sheet is cut."""
    measured = side_plate_of(plate, sheet, mount, spar, pin_tab_x_m)
    lap = common(plate.outline, sheet.outline)
    if lap is None:
        raise KitUnavailable(f"{sheet.label} does not lie on {plate.label}")
    return dataclasses.replace(measured, lap=glue_patch(lap.faces(), mount.body_x_m[0]))


def _beside_sleeve_m(plate: KitPart, sheet: KitPart, mount: Mount) -> float:
    """The wood ahead of the sleeve's hole or behind it, plate and boss added."""
    hole = mount.holes.socket
    radius = 0.5 * hole.diameter_m + EDGE_STEP_M
    return min(sum(run_m([part.outline], (hole.x_m + way * radius, hole.y_m), (way, 0.0)) for part in (plate, sheet))
               for way in (1.0, -1.0))


def _bolt_bay_m(parts: Sequence[KitPart], mount: Mount, former_t: float) -> tuple[float, float]:
    """From the wing bolt to the nearest formers the plate meets, ahead and behind. A sheet doubled under a tray ends
    under the crutch (`tray_floor`) and does not reach the plate."""
    x = mount.holes.bolt.x_m
    fronts = [p.location.position.X for p in parts if p.family == "former"
              and mount.x_min_m - FIT_EPS_M <= p.location.position.X <= mount.x_max_m
              and p.outline.bounding_box().max.Y > 0.0]
    return x - max(f + former_t for f in fronts if f < x), min(f for f in fronts if f > x) - x


def _nut_seat(by_label: Mapping[str, KitPart], spar: SparPlan, settings: FabricationSettings) -> Optional[NutSeat]:
    """Where a wing bolt's nut, captive in `NP-R` or `NP-L`, is pulled onto the root rib. None without the wing's
    parts."""
    seats = []
    for side, nut_label in NUT_PLATE_LABELS.items():
        rib, plate = by_label.get(ROOT_RIBS[side]), by_label.get(nut_label)
        if rib is None or plate is None:
            return None
        middle, flats = plate.outline.inner_wires()[0].bounding_box().center(), spar.bolt.size.nut_across_flats_m
        nut = hex_face(middle.X, middle.Y, flats)
        seats += [NutSeat(shape_area(common(nut, rib.outline)),
                          2.0 * math.sqrt(3.0) * flats * settings.sheet_for(rib.family).thickness_m)]
    return min(seats, key=lambda seat: seat.area_m2)


def flat_geometry(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings, parts: Sequence[KitPart],
                  box: WingBox) -> TabGeometry:
    """The side plates, their two formers and what is glued on them, as cut. The weaker side's figures count."""
    mount = wing_box_mount(layout, spar, settings, box)
    former_t, plate_t = (settings.sheet_for(family).thickness_m for family in ("former", "plate"))
    by_label: Mapping[str, KitPart] = {part.label: part for part in parts}
    sheets, pin_faces = fore_sheet_faces(parts, mount, former_t), _uppers_at(parts, mount.body_x_m[1])
    if not pin_faces:
        raise KitUnavailable(f"the side plates' tabs have no former at x = {mount.body_x_m[1]:.3f} m")
    stack_t = len(sheets) * former_t
    front_x, pin_x = mount.body_x_m[0] - 0.5 * stack_t, mount.body_x_m[1] + 0.5 * former_t
    pairs = [(by_label[label], by_label[FORE_SHEET_LABELS[side]]) for side, label in PLATE_LABELS.items()]
    # a tab counts where it goes through every sheet of the former
    tip_x = mount.body_x_m[0] - stack_t + EDGE_STEP_M
    fore_tab = min(_tab_height_m(part.outline, tip_x, mount, True) for pair in pairs for part in pair)
    pin_tab = min(_tab_height_m(plate.outline, mount.x_max_m - EDGE_STEP_M, mount, False) for plate, _ in pairs)
    if min(fore_tab, pin_tab) <= 0.0:
        raise KitUnavailable("a side plate's tab does not go through its former")
    fore = _least([_tab_wood(faces, mount, True, side) for faces in sheets for side in PLATE_LABELS])
    pin = _least([_tab_wood(pin_faces, mount, False, side) for side in PLATE_LABELS])
    fore_joint = _Joint("fore", True, sheets[0], stack_t, pairs)
    pin_joint = _Joint("pin", False, pin_faces, former_t, [(plate,) for plate, _ in pairs])
    held_fore, fore_cleat = _held(fore_joint, fore_tab, fore, by_label, mount, plate_t)
    held_pin, pin_cleat = _held(pin_joint, pin_tab, pin, by_label, mount, plate_t)
    plate = weaker_plate(*(_plate(plate, sheet, mount, spar, pin_x) for plate, sheet in pairs))
    fore_labels = sorted({p.label for p in parts if p.family == "former" and p.outline in sheets[0]})
    flat = FlatBox(fore=held_fore, pin=held_pin, cleats=(*fore_cleat, *pin_cleat),
                   beside_sleeve_m=min(_beside_sleeve_m(plate, sheet, mount) for plate, sheet in pairs),
                   bolt_bay_m=_bolt_bay_m(parts, mount, former_t), bolt=spar.bolt.size, pin_load_n=spar.pin.load_n,
                   lift_lean=math.sin(math.radians(abs(layout.wing.dihedral_deg))),
                   nut=_nut_seat(by_label, spar, settings),
                   cover=cover_joint.joint(layout.pod, by_label, sheets, pin_faces, _crossed_m, settings))
    return TabGeometry(
        tab_sheets=2, former_sheets=len(sheets), tab_height_m=fore_tab, wood_over_m=fore.over_m, posts_m=fore.posts_m,
        gap_m=pin_x - front_x, socket_m=mount.holes.socket.x_m - front_x,
        plate_span_m=mount.y_inner_m + mount.y_outer_m, pin_former=FormerWood(pin.over_m, pin.posts_m), plate=plate,
        fore_former=" and ".join(fore_labels), flat=flat)
