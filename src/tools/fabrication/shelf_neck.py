"""Where the steering servo's shelf NV-1 joins its tabs, and what holds the servo (SI, on the parts as cut; rb-faults
reviews I2 and B1).

The shelf stands on the firewall's front, its two tabs through the firewall (`nose_mount._servo_shelf`). The servo's
hole runs back to the firewall, so each tab joins the shelf only beside it: a neck of plywood along the firewall's face,
as wide as the tab overlaps the strip beside the hole. The kit keeps MIN_WEB_M of wood round every opening
(`kit_webs`), and this neck is such wood; `kit_webs` measures closed openings only, so the neck is measured here.

How the servo is held, and so the loads. Its shaft is upright, and it hangs from its ears, screwed to the shelf's two
strips, with its output and its arm below (`nose_gear.nose_fittings`); its back stands against the firewall's face.
- A: its stall torque (`nose_gear.SERVO_TORQUE_NM`, its record) turns it about its shaft: a couple on its ears in the
  shelf's plane, over the shortest arm they can have (the hole's width across the pod), along each neck.
- B: the steering rod at its arm, ROD_N (the project's own steering pin force, `nose_leg_strength.PIN_AT_M`),
  ARM_BELOW_M below the ears (a stand-in). Pushed forward, it tips the servo about its ears until the servo's back above them
  bears on the firewall (BEARING_BASIS): that bearing takes the moment, and the ears carry the rod's force and the
  bearing's along the shelf, to the necks and through the tabs' glue into the firewall. Pulled back, the servo's back
  below its ears bears at once and the ears carry less (not the worst case). Nothing bends the shelf out of its plane.
Each neck is checked in tension along it (`load_case_basis.PLY_TENSILE_ALLOW_PA`), the bearing on the firewall's face
crosswise (`wood_basis.BIRCH_FLAT_CRUSH_PA`), the tabs' glue in the firewall (`side_plate_tabs.ply_glue_pa`), the safety
factor in each.

A neck under MIN_WEB_M is let be only where its row passes, computed on the neck as cut, and the builder is told in one
line (inform, not optimise); otherwise the kit is refused, the pod to grow wider for the outer tab (a wider firewall
lets it out beside the hole) and for none for the inner, which the motor's box places. A shelf whose necks cannot be
read is said to be not checked, with the reason."""

import dataclasses
from dataclasses import dataclass
from typing import Final, Optional, Sequence, Union

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.nose_gear import SERVO_FOOT_M, SERVO_SIZE_M, SERVO_TORQUE_NM
from src.tools.clearances import BLUNT_FIREWALL_SHEETS, MIN_WEB_M
from src.tools.fabrication.kit import Kit, KitPart
from src.tools.fabrication.load_case_basis import PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.nose_leg_strength import PIN_AT_M
from src.tools.fabrication.nose_mount import FIREWALL_LABELS, SHELF, SHELF_UP_M
from src.tools.fabrication.side_plate_tabs import TabCheck, ply_glue_pa
from src.tools.fabrication.slider_mounts import MountReport
from src.tools.fabrication.tubes import KitUnavailable
from src.tools.fabrication.wood_basis import BIRCH_FLAT_CRUSH_PA
from src.units import MM_PER_M

LOOK_M: Final[float] = 1e-4  # how far either side of the firewall's face the outline is read
REACH_M: Final[float] = 1.0  # longer than any part
EPS_M: Final[float] = 1e-6
ROD_N: Final[float] = SERVO_TORQUE_NM / PIN_AT_M  # the steering rod's force: the servo's torque at the steering pin
ARM_BELOW_M: Final[float] = SHELF_UP_M + SERVO_FOOT_M  # the arm's depth below the ears (ARM_BASIS)
ARM_BASIS: Final[str] = (
    "stand-in: the servo's ears stand SHELF_UP_M (16 mm, itself a stand-in) over its foot, and its output "
    "SERVO_FOOT_M (2 mm) over the arm (`nose_gear`); the rod acts at the arm")
ABOVE_M: Final[float] = SERVO_SIZE_M[2] - SHELF_UP_M  # the servo's back above its ears, against the firewall
BEARING_SHARE: Final[float] = 2.0 / 3.0
BEARING_BASIS: Final[str] = (
    "a rigid servo tipping about its ears presses the firewall in a triangle, nothing at its ears and most at its top: "
    "the bearing's resultant 2/3 of the way up its back above the ears, its peak twice the mean")
CASE_A: Final[str] = "the steering servo's stall torque"
CASE_B: Final[str] = "the steering rod pushing at the servo's arm"


@dataclass(frozen=True)
class Neck:
    """One tab's join to the shelf: which tab (`inner` beside the motor's box, `outer` by the pod's side), its width as
    cut, its worse row in the shelf's plane, and its tab's width and glue row in the firewall."""

    side: str
    neck_m: float
    row: Optional[TabCheck]
    glue: Optional[TabCheck] = None


def _spans(face: bd.Face, x_m: float) -> list[tuple[float, float]]:
    """The stretches across the pod (y) where `face` has wood along the line x = `x_m`, from the right."""
    found = bd.Edge.make_line((x_m, -REACH_M, 0.0), (x_m, REACH_M, 0.0)).intersect(face)
    edges = [] if found is None else (found.edges() if hasattr(found, "edges") else [found])
    spans = [(min(e.start_point().Y, e.end_point().Y), max(e.start_point().Y, e.end_point().Y)) for e in edges]
    return sorted(span for span in spans if span[1] - span[0] > EPS_M)


def _overlap(a: tuple[float, float], b: tuple[float, float]) -> float:
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


def case_loads_n(hole_m: float) -> dict[str, float]:
    """The force along each neck in each case (module docstring), and the bearing on the firewall in case B."""
    bearing = ROD_N * ARM_BELOW_M / (BEARING_SHARE * ABOVE_M)
    return {CASE_A: SERVO_TORQUE_NM / hole_m, CASE_B: 0.5 * (ROD_N + bearing), "bearing": bearing}


def _neck_row(side: str, neck_m: float, loads: dict[str, float], settings: FabricationSettings) -> TabCheck:
    sheet = settings.sheet_for("plate").thickness_m
    name = f"the {side} tab of {SHELF} where it joins the shelf, in the shelf's plane"
    case = max((CASE_A, CASE_B), key=lambda c: loads[c])
    ratio = float("inf") if neck_m <= 0.0 else (
        settings.safety_factor * loads[case] / (neck_m * sheet) / PLY_TENSILE_ALLOW_PA)
    return TabCheck(name, ratio, case, loads[case])


def _glue_row(side: str, tab_m: float, load_n: float, settings: FabricationSettings) -> TabCheck:
    """The tab glued in its slot through the firewall's sheets, all round."""
    sheet = settings.sheet_for("plate").thickness_m
    deep = BLUNT_FIREWALL_SHEETS * settings.sheet_for("bulkhead").thickness_m
    area = 2.0 * (tab_m + sheet) * deep
    return TabCheck(f"the glue of {SHELF}'s {side} tab in the firewall", settings.safety_factor * load_n / area
                    / ply_glue_pa(settings), CASE_B, load_n)


def _read(kit: Kit) -> Union[str, tuple[float, list[tuple[float, float]], list[tuple[float, float]]]]:
    """(the firewall's face in the shelf's x, the tabs' spans, the shelf's spans beside the hole); a reason why they
    cannot be read."""
    parts = {p.label: p for p in kit.parts}
    shelf: Optional[KitPart] = parts.get(SHELF)
    firewall = parts.get(FIREWALL_LABELS[0])
    if shelf is None:
        return "the kit has no shelf"
    if firewall is None:
        return f"the kit has no firewall {FIREWALL_LABELS[0]} to find its face by"
    wall = firewall.location.position.X - shelf.location.position.X  # the shelf's own x is the aircraft's
    tabs, body = _spans(shelf.outline, wall + LOOK_M), _spans(shelf.outline, wall - LOOK_M)
    if len(body) < 2 or len(tabs) < 2:
        return f"{SHELF}'s outline does not show two tabs and the servo's hole at the firewall's face"
    return wall, tabs, body


def shelf_necks(kit: Kit, settings: FabricationSettings) -> tuple[Neck, ...]:
    """Both tabs' necks on the kit as cut, with their rows; none where they cannot be read (`not_checked`)."""
    read = _read(kit)
    if isinstance(read, str):
        return ()
    _, tabs, body = read
    hole = body[1][0] - body[0][1]  # the servo's hole between the two strips beside it
    if hole <= 0.0 or ABOVE_M <= 0.0:
        raise KitUnavailable(f"{SHELF}: the servo's hole or its back above its ears has no width to hold it by",
                             grows=None)
    loads = case_loads_n(hole)
    necks = []
    for side, tab in zip(("inner", "outer"), (tabs[0], tabs[-1])):
        neck = sum(_overlap(tab, strip) for strip in body)
        necks += [Neck(side, neck, _neck_row(side, neck, loads, settings),
                       _glue_row(side, tab[1] - tab[0], loads[CASE_B], settings))]
    return tuple(necks)


def bearing_row(settings: FabricationSettings) -> TabCheck:
    """The servo's back where it bears on the firewall in case B (BEARING_BASIS)."""
    bearing = case_loads_n(1.0)["bearing"]
    peak = 2.0 * bearing / (SERVO_SIZE_M[1] * ABOVE_M)
    return TabCheck(f"the steering servo's back where it bears on the firewall {FIREWALL_LABELS[0]}",
                    settings.safety_factor * peak / BIRCH_FLAT_CRUSH_PA, CASE_B, bearing)


def check_necks(necks: Sequence[Neck]) -> tuple[str, ...]:
    """Refuses a neck under MIN_WEB_M that no passing row covers; the line for the builder for each one a row covers."""
    told = []
    for neck in necks:
        if neck.neck_m >= MIN_WEB_M - EPS_M:
            continue
        if neck.row is None or neck.row.ratio > 1.0:
            raise KitUnavailable(f"{SHELF}: its {neck.side} tab joins the shelf through "
                                 f"{neck.neck_m * MM_PER_M:.1f} mm of plywood beside the servo's hole, less than the "
                                 f"{MIN_WEB_M * MM_PER_M:.0f} mm the kit keeps round its openings",
                                 grows="width" if neck.side == "outer" else None)
        told += [f"Thin wood where the {neck.side} tab of the steering servo's shelf {SHELF} joins it: "
                 f"{neck.neck_m * MM_PER_M:.1f} mm, under the {MIN_WEB_M * MM_PER_M:.0f} mm the kit keeps round its "
                 f"openings; {neck.row.case} loads it to {neck.row.ratio:.2f} of its limit. Handle {SHELF} with care "
                 "until it is glued."]
    return tuple(told)


def with_shelf_neck(kit: Kit, settings: FabricationSettings) -> Kit:
    """`kit` with its shelf's rows in the nose's report and the lines for the builder; as it is without a shelf or a
    nose's report; told as not checked, with the reason, where the necks cannot be read."""
    if kit.nose is None or not any(p.label == SHELF for p in kit.parts):
        return kit
    read = _read(kit)
    if isinstance(read, str):
        said = f"The steering servo's shelf {SHELF} where its tabs join it: not checked, as {read}."
        return dataclasses.replace(kit, notes=(*kit.notes, said))
    necks = shelf_necks(kit, settings)
    told = check_necks(necks)
    rows = (*(r for n in necks for r in (n.row, n.glue) if r is not None), bearing_row(settings))
    failing = [f"{row.name}, {row.ratio:.2f} times its limit in {row.case}" for row in rows if row.ratio > 1.0]
    nose = MountReport((*kit.nose.checks, *rows), (*kit.nose.faults, *failing))
    return dataclasses.replace(kit, nose=nose, notes=(*kit.notes, *told))
