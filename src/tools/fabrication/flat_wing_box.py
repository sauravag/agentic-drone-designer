"""A flat-sided pod's wing box, chosen and reported (SI): how deep its plates go under the sleeve and how many sheets
its forward former needs (`choose_box`), and what the build sheet says of it (`with_box_report`).

Each choice is made on the parts as cut, with the design's components in them. When no number of sheets carries the
tabs' loads the kit is refused (`side_plate_tabs.TabRefusal`). Any other check that fails leaves a kit that is not ready
to build, with every failing check named."""

import dataclasses
import logging
import re
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import CRUISE_MOTOR_NAME
from src.tools.fabrication import joint_assembly
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.cover_doublers import PREFIXES as COVER_PREFIXES
from src.tools.fabrication.cover_joint import FORE_SPOT
from src.tools.fabrication.flat_box import CLEAT_PREFIXES, COVER_SHEET_M, FORE_SHEET_LABELS, WingBox
from src.tools.fabrication.flat_box_checks import (DOWN, FORMER_OPTIONS, UP, SleevePlaces, flat_checks,
                                                   flat_tab_checks, least_wood_m)
from src.tools.fabrication.flat_box_geometry import flat_geometry
from src.tools.fabrication.formers import Mount
from src.tools.fabrication.fuselage_parts import former_stations, fuselage_parts, wing_box_mount
from src.tools.fabrication.hatch import nut_solids, LID_PREFIX
from src.tools.fabrication.joint_access import access_faults
from src.tools.fabrication.joint_scene import Scene
from src.tools.fabrication.kit import Kit, KitPart
from src.tools.fabrication.motor_mount import mount_fault
from src.tools.fabrication.side_plate_tabs import TabGeometry, TabReport
from src.tools.fabrication.tubes import FIT_EPS_M, KitUnavailable, PlateLoads, SparPlan
from src.tools.fabrication.wing_joint_loads import JointCase, joint_cases
from src.tools.fabrication.wing_load_test import (NO_TEST_TITLE, NO_TEST_WARNING, NoBlock, load_test, load_test_notes,
                                                  no_load_test_note, stand)
from src.units import G0, MM_PER_M

logger = logging.getLogger(__name__)
EXTRA_SHEET: Final[re.Pattern[str]] = re.compile(r"^F-\d+U\d")  # `formers.half_formers`: F-nnU2, F-nnU3
WING_KEY: Final[str] = "wing"  # sizing's breakdown (`built_mass.BUILT_KEYS`)
COVER_DOUBLERS: Final[int] = 3  # on each side; a fourth is the longer sheet ahead of the fore former
# Wood that is just enough puts its check at exactly 1, on one side or the other by the last digit.
WOOD_MARGIN_M: Final[float] = 1e-5
NOT_CHECKED: Final[tuple[str, ...]] = (
    "a built-up wing's ribs where they bear on the spar",
    "the tubes' extra bending fore and aft, about 2 % on top of the lift's",
    "the glue of the sleeves in the side plates",
    "a wing's own hold on its root rib, which its bolt pulls at",
    "a wing pushed inwards: its spar's end on the other wing's, and its root rib on the pod's side",
    "the formers the plates only pass through, which get no load here but may crack first",
    "bending of the formers in their own plane, but for the pin former beside an opening",
    "the glue between a former's own sheets",
    "the formers' glue to the crutch, and to the pod's cover where they do not hold the side plates' tabs",
    "the balsa cover away from the formers that hold the side plates' tabs",
    "the pod's bending where its two upper side stringers stop at the wing box",
    "the pod's balsa sides folding beside an open hatch, and the lid's bolts",
    "fatigue",
    "the aileron case of 14 CFR 23.349(b)",
    "a nose-first crash")

UNSEEN_BOOM: Final[str] = "Do not build or fly this kit: nothing has checked what holds its tail boom"
UNSEEN_TAIL: Final[str] = "Do not build or fly this kit: nothing has checked what holds its tail on the boom"
UNSEEN_CONTROLS: Final[str] = "Do not build or fly this kit: nothing has checked what moves its control surfaces"


@dataclass(frozen=True)
class ChosenBox:
    """The wing box a flat kit is built with, its measures and its load cases."""

    box: WingBox
    geometry: TabGeometry
    cases: tuple[JointCase, ...]
    weight_n: float  # the aircraft's
    wings_kg: float  # both wings, the spars in them


def _has_room_for_the_sheet(layout: AircraftLayout, spar: SparPlan, components: Sequence[PlacedComponent],
                            settings: FabricationSettings, box: WingBox) -> bool:
    """The cover's longer doubler fits between the fore former and the former ahead of it, on the full section."""
    front, t = wing_box_mount(layout, spar, settings, box).x_min_m, settings.sheet_for("former").thickness_m
    ahead = [x + t for x in former_stations(layout, spar, settings, components, box) if x < front - FIT_EPS_M]
    return front - COVER_SHEET_M >= max(layout.pod.constant_section_m[0], *ahead) - FIT_EPS_M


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
    box = WingBox(former_sheets=geometry.former_sheets, wood_under_m=under)
    spot = next(check for check in flat_checks(geometry, cases, settings) if check.name == FORE_SPOT)
    if not tabs.passes((spot,)) and _has_room_for_the_sheet(layout, spar, components, settings, box):
        box = dataclasses.replace(box, has_cover_sheet=True)
        parts = fuselage_parts(layout, spar, components, settings, loads=loads, box=box, box_only=True)
        geometry = flat_geometry(layout, spar, settings, parts, box)
    return ChosenBox(box, geometry, cases, sizing.mtow_kg * G0, sizing.empty_mass_breakdown.get(WING_KEY, 0.0))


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
    own = sorted(int(p.label[len(COVER_PREFIXES[1]):]) for p in parts if p.label.startswith(COVER_PREFIXES[1]))
    first, last = own[0], own[-1]
    on_sheet = "glue CD-R1 on CD-R4 and CD-L1 on CD-L4 at their aft ends, " if last > COVER_DOUBLERS else ""
    cheeks = ("" if first == 1 else " The nose's cheeks NC-R and NC-L end at the fore former and take the place of "
              "CD-R1 and CD-L1: glue them to the cover and to the former's face.")
    corners = " and ".join(sorted(p.label for p in parts if p.label.startswith(tuple(CLEAT_PREFIXES.values()))))
    return (f"{text}. The strips {corners} go in the corners between the plates and the formers, on the plates' "
            f"inner side. CD-R{first} to CD-R{last} and CD-L{first} to CD-L{last} lead the wing's lift from the "
            f"formers into the balsa cover: {on_sheet}glue them to the formers' faces, flush with the formers' edges, "
            f"and glue the cover to all of them.{cheeks} Lay the cover's grain along the pod and use balsa of at least "
            "160 kg/m3")


def _result_note(report: TabReport, has_test: bool = True) -> str:
    said = [report.fault] if report.fault else []
    if report.fault == report.mount_fault and report.worst is not None:  # nothing is wrong with the box itself
        said += [f"Wing box: every check made here passes, the tightest at {report.worst.ratio:.2f} of its limit "
                 f"({report.worst.name}, {report.worst.case})"]
    result = ". ".join(said)
    if not has_test:
        result = f"{result}. {NO_TEST_WARNING}"
    return f"{result}. Not checked where the wing joins the pod: {'; '.join(NOT_CHECKED)}"


def _load_test_notes(kit: Kit, layout: AircraftLayout, chosen: ChosenBox, geometry: TabGeometry, mount: Mount,
                     loads: PlateLoads, settings: FabricationSettings,
                     components: Sequence[PlacedComponent] = ()) -> tuple[str, ...]:
    try:
        held = stand(kit.parts, top_hatches(kit), kit.spar, layout, mount, loads.shear_n, chosen.weight_n, settings,
                     components)
    except NoBlock as exc:
        return (no_load_test_note(exc),)
    blocks = sorted(part.label for part in kit.foam if part.kind in ("nose_block", "belly_pad"))
    return load_test_notes(load_test(loads, kit.spar, layout, geometry, chosen.cases, held, chosen.wings_kg), blocks)


def cured_by(stuck: Sequence[str], mount_reason: Optional[str]) -> Optional[str]:
    """The side of the pod that may cure what is stuck (`TabReport.cured_by`): "width" when every stuck part may get
    room in a wider pod; None when one of them cannot (an arrangement fault: `AccessFault.grows` None) or a mount is
    wrong, e.g. the nose leg's clamp against the firewall: no pod gives a part the mount it lacks (`kit_gate.not_ready`),
    so searching wider pods for it only builds the same refused kit again (Task 13e fix round 2)."""
    if mount_reason or any(getattr(fault, "grows", "width") is None for fault in stuck):
        return None
    return "width"


CHEEK_COVER_ROW: Final[str] = ("glue of a cheek to the cover where it stands in for CD-R1 / CD-L1: the nose's load and "
                                "the fore former's together")
NOSE_GLUE_ROW: Final[str] = "glue of the cheeks to the pod's cover"  # `nose_checks`
FORE_GLUE_ROW: Final[str] = "fore former's glue to the cover"  # `cover_joint`


def cheek_cover_row(cheek_ahead: bool, nose: Sequence[tabs.TabCheck],
                    box: Sequence[tabs.TabCheck]) -> Optional[tabs.TabCheck]:
    """Where a cheek stands in for the strip, one glue line takes the nose's load and the fore former's. Their worst
    ratios are added (the same allowable, balsa's rolling shear) whatever load case each worst comes from, which may
    differ (the row names both): the sum is conservative where the two worst cases do not arise together. None where
    no cheek stands in."""
    if not cheek_ahead:
        return None
    worst = [max((c for c in rows if c.name == name), key=lambda c: c.ratio, default=None)
             for rows, name in ((nose, NOSE_GLUE_ROW), (box, FORE_GLUE_ROW))]
    if None in worst:
        return None
    nose_row, box_row = worst
    return tabs.TabCheck(CHEEK_COVER_ROW, nose_row.ratio + box_row.ratio, f"{nose_row.case} and {box_row.case}",
                    nose_row.load_n + box_row.load_n)


def _checked(kit: Kit, layout: AircraftLayout, chosen: ChosenBox, components: Sequence[PlacedComponent],
             loads: PlateLoads, settings: FabricationSettings) -> tuple[TabReport, TabGeometry, tuple[str, ...]]:
    """Every check once more, on the kit's own parts, whether they can be put together, whether the finished pod
    lets the battery out and a hand in, and whether the nose holds its motor and the tail cone its boom: (report,
    measures, the notes on the order of assembly and the load test)."""
    geometry = flat_geometry(layout, kit.spar, settings, kit.parts, chosen.box)
    if geometry.flat is None or geometry.flat.nut is None:
        raise KitUnavailable("the kit has no root rib and nut plate for the wing bolts")
    checks = flat_checks(geometry, chosen.cases, settings)
    both = cheek_cover_row(geometry.flat.cover.cheek_ahead, () if kit.nose is None else kit.nose.checks, checks)
    checks = (*checks, *((both,) if both else ()))
    failing = [check for check in checks if not tabs.passes((check,))]
    mount = wing_box_mount(layout, kit.spar, settings, chosen.box)
    moves = joint_assembly.steps(kit.parts, kit.tubes, mount, kit.wing_bolt, layout.pod.height_m, settings,
                                 [hatch.label for hatch in top_hatches(kit)], [strap.label for strap in kit.straps])
    scene = Scene(kit.parts, kit.tubes, kit.overwrap_halves(), kit.linear, settings)
    stuck = (*joint_assembly.blocked(moves, scene, kit.tubes, components),
             *access_faults(scene, components, top_hatches(kit), kit.tubes, mount, kit.wing_bolt, kit.spar.bolt.size,
                            layout.pod.height_m, (LID_PREFIX,), nut_solids(kit.hatches, kit.parts, settings)))
    faults = [*([_too_weak(failing, settings)] if failing else []),
              *([f"Do not build this kit as drawn: {'; '.join(stuck)}"] if stuck else [])]
    mounts = [mount_fault(kit.parts, settings, next((c for c in components if c.name == CRUISE_MOTOR_NAME), None)),
              kit.nose.fault if kit.nose is not None else None,
              kit.boom.fault if kit.boom is not None else UNSEEN_BOOM if layout.tail_boom is not None else None,
              kit.tail.fault if kit.tail is not None else UNSEEN_TAIL if layout.tail_boom is not None else None,
              kit.controls.fault if kit.controls is not None else UNSEEN_CONTROLS,
              kit.mounts.fault if kit.mounts is not None else None,
              kit.main_legs.fault if kit.main_legs is not None else None,
              *(kit.landing.faults if kit.landing is not None else ())]
    mount_reason = ". ".join(reason for reason in mounts if reason) or None
    faults += [mount_reason] if mount_reason else []
    report = TabReport(tabs.worst_check(checks), ". ".join(faults) or None, mount_reason, cured_by(stuck, mount_reason))
    return report, geometry, (joint_assembly.order_note(moves),
                              *_load_test_notes(kit, layout, chosen, geometry, mount, loads, settings, components))


def with_box_report(kit: Kit, layout: AircraftLayout, chosen: ChosenBox, components: Sequence[PlacedComponent],
                    loads: PlateLoads, settings: FabricationSettings) -> Kit:
    """The flat `kit` with the report on its wing box, its measures and the build sheet's notes on it, ahead of the
    others. A check that cannot run leaves a kit that does not read as ready to build (as `check_side_plates`)."""
    try:
        report, geometry, how_to = _checked(kit, layout, chosen, components, loads, settings)
    except KitUnavailable as exc:  # a kit the checks cannot measure, said on the build sheet; any other error is a
        # fault of the code and goes up (rb-faults (g): a catch-all hid a StopIteration and a duplicate field)
        logger.exception("the wing box could not be checked")
        reason = " ".join(str(exc).split()) or type(exc).__name__
        report = TabReport(None, "Do not build this kit as drawn: the wing box, which carries the wing, could not be "
                                 f"checked. The check stopped with: {reason}")
        return dataclasses.replace(kit, side_plates=report, notes=(_result_note(report), *kit.notes))
    missing = tuple(note for note in how_to if note.startswith(NO_TEST_TITLE))
    result = _result_note(report, not missing)
    first = (*missing, result) if report.is_ready else (result, *missing)  # what forbids building it comes first
    notes = (*first, _sheets_note(geometry, kit.parts, settings),
             *(note for note in how_to if note not in missing))
    return dataclasses.replace(kit, side_plates=report, tabs=geometry, notes=(*notes, *kit.notes))


def top_hatches(kit: Kit) -> tuple:
    """The hatches in the pod's flat top, the wing bolts' and the battery's (a belly hatch has nothing to do here)."""
    return tuple(h for h in kit.hatches if h.side > 0)
