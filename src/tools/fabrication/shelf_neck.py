"""Where the steering servo's shelf NV-1 joins its tabs (SI, measured on the parts as cut; rb-faults review I2).

The shelf stands on the firewall's front, its two tabs through the firewall (`nose_mount._servo_shelf`). The servo's
hole runs back to the firewall, so each tab joins the shelf only beside it: a neck of plywood along the firewall's face,
as wide as the tab overlaps the strip beside the hole. The kit keeps MIN_WEB_M of wood round every opening
(`kit_webs`), and this neck is such wood; `kit_webs` measures closed openings only, so the neck is measured here.

A neck under MIN_WEB_M is let be only where its row passes, computed on the neck as cut: the servo's stall torque
(`nose_gear.SERVO_TORQUE_NM`, from its record) as a couple on its ears, over the shortest arm they can have (the hole's
width across the pod), carried out of the shelf's plane through the neck to the firewall's face, from the servo's
middle; bent as a rectangle (BENDING_FACTOR) against birch plywood's lower figure (`wood_basis.BIRCH_PLY_BENDING_PA`)
and sheared (PEAK_SHEAR) against the settings' allowable, the safety factor in both. The builder is told such a neck in
one line (inform, not optimise). Any other neck under MIN_WEB_M refuses the kit, the pod to grow wider: a wider
firewall lets the outer tab out beside the hole."""

import dataclasses
from dataclasses import dataclass
from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.nose_gear import SERVO_SIZE_M, SERVO_TORQUE_NM
from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication.kit import Kit, KitPart
from src.tools.fabrication.nose_mount import FIREWALL_LABELS, SHELF, SHELF_SPARE_M
from src.tools.fabrication.side_plate_tabs import BENDING_FACTOR, PEAK_SHEAR, TabCheck
from src.tools.fabrication.slider_mounts import MountReport
from src.tools.fabrication.tubes import KitUnavailable
from src.tools.fabrication.wood_basis import BIRCH_PLY_BENDING_PA
from src.units import MM_PER_M

LOOK_M: Final[float] = 1e-4  # how far either side of the firewall's face the outline is read
REACH_M: Final[float] = 1.0  # longer than any part
EPS_M: Final[float] = 1e-6
CASE: Final[str] = "the steering servo pushing with all it has"


@dataclass(frozen=True)
class Neck:
    """One tab's join to the shelf: which tab (`inner` beside the motor's box, `outer` by the pod's side), its width as
    cut, and its row (None where it could not be made)."""

    side: str
    neck_m: float
    row: Optional[TabCheck]


def _spans(face: bd.Face, x_m: float) -> list[tuple[float, float]]:
    """The stretches across the pod (y) where `face` has wood along the line x = `x_m`, from the right."""
    found = bd.Edge.make_line((x_m, -REACH_M, 0.0), (x_m, REACH_M, 0.0)).intersect(face)
    edges = [] if found is None else (found.edges() if hasattr(found, "edges") else [found])
    spans = [(min(e.start_point().Y, e.end_point().Y), max(e.start_point().Y, e.end_point().Y)) for e in edges]
    return sorted(span for span in spans if span[1] - span[0] > EPS_M)


def _overlap(a: tuple[float, float], b: tuple[float, float]) -> float:
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


def _row(side: str, neck_m: float, force_n: float, lever_m: float, settings: FabricationSettings) -> TabCheck:
    sheet = settings.sheet_for("plate").thickness_m
    if neck_m <= 0.0:
        return TabCheck(f"the {side} tab of {SHELF} where it joins the shelf", float("inf"), CASE, force_n)
    bent = BENDING_FACTOR * force_n * lever_m / (neck_m * sheet**2) / BIRCH_PLY_BENDING_PA
    sheared = PEAK_SHEAR * force_n / (neck_m * sheet) / settings.ply_shear_allow_pa
    return TabCheck(f"the {side} tab of {SHELF} where it joins the shelf", settings.safety_factor * max(bent, sheared),
                    CASE, force_n)


def shelf_necks(kit: Kit, settings: FabricationSettings) -> tuple[Neck, ...]:
    """Both tabs' necks on the kit as cut, with their rows; none without a shelf or a firewall."""
    parts = {p.label: p for p in kit.parts}
    shelf: Optional[KitPart] = parts.get(SHELF)
    firewall = parts.get(FIREWALL_LABELS[0])
    if shelf is None or firewall is None:
        return ()
    wall = firewall.location.position.X - shelf.location.position.X  # the shelf's own x is the aircraft's
    tabs, body = _spans(shelf.outline, wall + LOOK_M), _spans(shelf.outline, wall - LOOK_M)
    if len(body) < 2 or len(tabs) < 2:
        return ()
    hole = (body[0][1], body[1][0])  # the servo's hole between the two strips beside it
    middle = 0.5 * (hole[0] + hole[1])
    ahead = bd.Edge.make_line((wall - REACH_M, middle, 0.0), (wall, middle, 0.0)).intersect(shelf.outline)
    front = max((v.X for v in ahead.vertices()), default=wall - SERVO_SIZE_M[0]) if ahead is not None else wall
    force = SERVO_TORQUE_NM / (hole[1] - hole[0])
    lever = wall - (front + SHELF_SPARE_M + 0.5 * SERVO_SIZE_M[0])
    necks = []
    for side, tab in zip(("inner", "outer"), (tabs[0], tabs[-1])):
        neck = sum(_overlap(tab, strip) for strip in body)
        necks += [Neck(side, neck, _row(side, neck, force, lever, settings))]
    return tuple(necks)


def check_necks(necks: Sequence[Neck]) -> tuple[str, ...]:
    """Refuses a neck under MIN_WEB_M that no passing row covers; the line for the builder for each one a row covers."""
    told = []
    for neck in necks:
        if neck.neck_m >= MIN_WEB_M - EPS_M:
            continue
        if neck.row is None or neck.row.ratio > 1.0:
            raise KitUnavailable(f"{SHELF}: its {neck.side} tab joins the shelf through "
                                 f"{neck.neck_m * MM_PER_M:.1f} mm of plywood beside the servo's hole, less than the "
                                 f"{MIN_WEB_M * MM_PER_M:.0f} mm the kit keeps round its openings", grows="width")
        told += [f"Thin wood where the {neck.side} tab of the steering servo's shelf {SHELF} joins it: "
                 f"{neck.neck_m * MM_PER_M:.1f} mm, under the {MIN_WEB_M * MM_PER_M:.0f} mm the kit keeps round its "
                 f"openings; the servo pushing with all it has bends it to {neck.row.ratio:.2f} of its limit. Handle "
                 f"{SHELF} with care until it is glued."]
    return tuple(told)


def with_shelf_neck(kit: Kit, settings: FabricationSettings) -> Kit:
    """`kit` with its shelf's neck rows in the nose's report and the lines for the builder; as it is without a shelf."""
    necks = shelf_necks(kit, settings)
    if not necks or kit.nose is None:
        return kit
    told = check_necks(necks)
    rows = tuple(n.row for n in necks if n.row is not None)
    failing = [f"{row.name}, {row.ratio:.2f} times its limit in {row.case}" for row in rows if row.ratio > 1.0]
    nose = MountReport((*kit.nose.checks, *rows), (*kit.nose.faults, *failing))
    return dataclasses.replace(kit, nose=nose, notes=(*kit.notes, *told))
