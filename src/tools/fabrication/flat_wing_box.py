"""A flat-sided pod's wing box, chosen and reported (SI): how deep its plates go under the sleeve and how many sheets
its forward former needs (`choose_box`), and what the build sheet says of it (`with_box_report`).

Each choice is made on the parts as cut, with the design's components in them. When no number of sheets carries the
tabs' loads the kit is refused (`side_plate_tabs.TabRefusal`). Any other check that fails leaves a kit that is not ready
to build, with every failing check named."""

import dataclasses
import logging
import re
from dataclasses import dataclass
from typing import Final, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication import joint_assembly
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.flat_box import FORE_SHEET_LABELS, WingBox
from src.tools.fabrication.flat_box_checks import (DOWN, FORMER_OPTIONS, UP, SleevePlaces, flat_checks,
                                                   flat_tab_checks, least_wood_m)
from src.tools.fabrication.flat_box_geometry import flat_geometry
from src.tools.fabrication.formers import Mount
from src.tools.fabrication.fuselage_parts import fuselage_parts, wing_box_mount
from src.tools.fabrication.kit import Kit, KitPart
from src.tools.fabrication.side_plate_tabs import TabGeometry, TabReport
from src.tools.fabrication.tubes import PlateLoads, SparPlan
from src.tools.fabrication.wing_joint_loads import WINGS, JointCase, joint_cases
from src.units import G0, MM_PER_M

logger = logging.getLogger(__name__)
EXTRA_SHEET: Final[re.Pattern[str]] = re.compile(r"^F-\d+U\d")  # `formers.half_formers`: F-nnU2, F-nnU3
# Wood that is just enough puts its check at exactly 1, on one side or the other by the last digit.
WOOD_MARGIN_M: Final[float] = 1e-5
NOT_CHECKED: Final[tuple[str, ...]] = (
    "a built-up wing's ribs where they bear on the spar",
    "the tubes' extra bending fore and aft, about 2 % on top of the lift's",
    "the glue of the sleeves in the side plates",
    "the formers the plates only pass through, which get no load here but may crack first",
    "bending of the formers in their own plane, also of a strip beside an opening",
    "the glue between a former's own sheets",
    "the formers' glue to the pod's cover and to the crutch, and the balsa cover itself",
    "the pod's bending where its two upper side stringers stop at the wing box",
    "the pod's shell round a hatch",
    "fatigue",
    "the aileron case of 14 CFR 23.349(b)",
    "a nose-first crash")


@dataclass(frozen=True)
class ChosenBox:
    """The wing box a flat kit is built with, its measures and its load cases."""

    box: WingBox
    geometry: TabGeometry
    cases: tuple[JointCase, ...]


def least_sleeve_wood_m(cases: Sequence[JointCase], mount: Mount, way: int, settings: FabricationSettings) -> float:
    """The wood over or under the sleeve that the check asks for with one sheet in the forward former. More sheets move
    that former's middle away from the sleeve, which asks for a little less."""
    half_t = 0.5 * settings.sheet_for("former").thickness_m
    front, back = mount.body_x_m[0] - half_t, mount.body_x_m[1] + half_t
    sleeve, pin = mount.holes.socket.x_m, mount.holes.pin.x_m
    return least_wood_m(cases, way, mount.y_inner_m + mount.y_outer_m,
                        SleevePlaces(back - front, sleeve - front, pin - sleeve), settings) + WOOD_MARGIN_M


def wood_over_m(cases: Sequence[JointCase], mount: Mount, settings: FabricationSettings) -> float:
    return least_sleeve_wood_m(cases, mount, UP, settings)


def choose_box(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan, components: Sequence[PlacedComponent],
               settings: FabricationSettings, loads: PlateLoads) -> ChosenBox:
    """The lightest wing box whose tabs carry the design's loads, on the parts as cut round its components."""
    cases = joint_cases(sizing, layout, spar, settings)
    plain = wing_box_mount(layout, spar, settings)
    under = max(WingBox().wood_under_m, least_sleeve_wood_m(cases, plain, DOWN, settings))

    def geometry_of(_tab_sheets: int, former_sheets: int) -> TabGeometry:
        box = WingBox(former_sheets=former_sheets, wood_under_m=under)
        parts = fuselage_parts(layout, spar, components, settings, loads=loads, box=box, box_only=True)
        return flat_geometry(layout, spar, settings, parts, box)
    geometry = tabs.choose_tabs(geometry_of, cases, settings, FORMER_OPTIONS, flat_tab_checks)
    return ChosenBox(WingBox(former_sheets=geometry.former_sheets, wood_under_m=under), geometry, cases)


def _too_weak(failing: Sequence[tabs.TabCheck], settings: FabricationSettings) -> str:
    """Every failing check, the worst first."""
    lines = [f"{check.name}, {check.ratio:.2f} times its limit in {check.case}"
             for check in sorted(failing, key=lambda check: -check.ratio)]
    return ("Do not build or fly this kit: the wing box that carries the wing is too weak (safety factor "
            f"{settings.safety_factor:g} included): {'; '.join(lines)}")


def _sheets_note(geometry: TabGeometry, parts: Sequence[KitPart], settings: FabricationSettings) -> str:
    """Which sheets to glue together."""
    plate_mm = settings.sheet_for("plate").thickness_m * MM_PER_M
    text = (f"Sheets of the wing box: glue {FORE_SHEET_LABELS[1]} on the inner face of WM-R and "
            f"{FORE_SHEET_LABELS[-1]} on that of WM-L, the sleeve's holes in line: each fore tab is then "
            f"{geometry.tab_sheets * plate_mm:g} mm thick")
    extra = sorted(p.label for p in parts if EXTRA_SHEET.match(p.label))
    if extra:
        text += f". Glue {' and '.join(extra)} to the front face of {geometry.fore_former}, the slots in line"
    return (f"{text}. The strips WM-RC and WM-LC go in the corners between the plates and the formers, on the plates' "
            "inner side")


def _result_note(report: TabReport) -> str:
    result = report.fault
    if result is None and report.worst is not None:
        result = (f"The wing box carries the wing: every check passes, the tightest at {report.worst.ratio:.2f} of its "
                  f"limit ({report.worst.name}, {report.worst.case})")
    return f"{result}. Not checked where the wing joins the pod: {'; '.join(NOT_CHECKED)}"


def _load_test_note(loads: PlateLoads) -> str:
    limit_kg = WINGS * loads.shear_n / G0
    return ("The makers of comparable aircraft use two tubes; this wing has one tube and a pin, and the pod's side of "
            "it is unproven. Load the wings with sandbags to the limit load given here before the first flight: "
            f"{limit_kg:.1f} kg on both wings together, spread along them, the aircraft held upside down by its pod")


def _checked(kit: Kit, layout: AircraftLayout, chosen: ChosenBox, components: Sequence[PlacedComponent],
             settings: FabricationSettings) -> tuple[TabReport, TabGeometry, str]:
    """Every check once more, on the kit's own parts, and whether they can be put together: (report, measures, the note
    with the order of assembly)."""
    geometry = flat_geometry(layout, kit.spar, settings, kit.parts, chosen.box)
    checks = flat_checks(geometry, chosen.cases, settings)
    failing = [check for check in checks if not tabs.passes((check,))]
    mount = wing_box_mount(layout, kit.spar, settings, chosen.box)
    moves = joint_assembly.steps(kit.parts, kit.tubes, mount, kit.wing_bolt, layout.pod.height_m)
    stuck = joint_assembly.blocked(moves, kit.parts, kit.tubes, kit.overwrap_halves(), components, mount, kit.wing_bolt,
                                   kit.spar.bolt.size.washer_diameter_m, settings)
    faults = [*([_too_weak(failing, settings)] if failing else []),
              *([f"Do not build this kit as drawn: {'; '.join(stuck)}"] if stuck else [])]
    report = TabReport(tabs.worst_check(checks), ". ".join(faults) or None)
    return report, geometry, joint_assembly.order_note(moves)


def with_box_report(kit: Kit, layout: AircraftLayout, chosen: ChosenBox, components: Sequence[PlacedComponent],
                    loads: PlateLoads, settings: FabricationSettings) -> Kit:
    """The flat `kit` with the report on its wing box, its measures and the build sheet's notes on it, ahead of the
    others. A check that cannot run leaves a kit that does not read as ready to build (as `check_side_plates`)."""
    try:
        report, geometry, order = _checked(kit, layout, chosen, components, settings)
    except Exception as exc:  # noqa: BLE001 - reported on the build sheet and logged with its traceback
        logger.exception("the wing box could not be checked")
        reason = " ".join(str(exc).split()) or type(exc).__name__
        report = TabReport(None, "Do not build this kit as drawn: the wing box, which carries the wing, could not be "
                                 f"checked. The check stopped with: {reason}")
        return dataclasses.replace(kit, side_plates=report, notes=(_result_note(report), *kit.notes))
    notes = (_result_note(report), _sheets_note(geometry, kit.parts, settings), order, _load_test_note(loads))
    return dataclasses.replace(kit, side_plates=report, tabs=geometry, notes=(*notes, *kit.notes))
