"""Whether a flat pod's tail boom holds its tail (SI), on the parts as cut (`tail_measure`, `tail_joint`).

**The loads** of a panel are those its spar is sized for: its greatest lift (`tail_boom.tail_panel_load_n`), and the
twist of a control surface at its stop at the highest dynamic pressure the kit is checked at, by thin-aerofoil theory,
plus the lift times what the spar stands off the quarter-chord line. All of a panel's twist is given to the pin and none
to the glue of the spar in the boom.

**The way of the loads.** The boom's two walls hold the spar as two supports 24 mm apart, so each is pushed with several
times the panel's lift; the push runs round the wall, never outwards. Behind the root the film pulls at the panel's
edge strips, and the ribs bring that to the spar.

No other pod cures a tail that is not held, so the kit is not ready to build and the pod search hands the reason on, as
for the boom's own mounts (`boom_end`)."""

import dataclasses
import math
from typing import Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.boom_end import HOLE_FACTOR
from src.tools.fabrication.boom_loads import boom_cases
from src.tools.fabrication.kit import Kit, WebCover
from src.tools.fabrication.kit_mass import kit_mass_entries
from src.tools.fabrication.side_plate_tabs import BENDING_FACTOR, TabCheck
from src.tools.fabrication.slider_mounts import MountReport
from src.tools.fabrication.tail_boom import tail_panel_load_n
from src.tools.fabrication.tail_loads import control_twist_nm, glue_ratio
from src.tools.fabrication.tail_measure import (PanelHold, crossing_m, has_lead_hole, out_m, panel_ribs,
                                                spar_end_out_m, tail_holds)
from src.tools.fabrication.tail_words import fin_on_skin_words, lead_fault, lead_words, tail_note, thin_pin_notes
from src.tools.fabrication.tubes import elliptic_root_moment_nm, tube_ratio
from src.tools.fabrication.tail_parts import has_fin_mount, panel_planform
from src.tools.fabrication.wood_basis import BALSA_CRUSH_PA

FAULT: Final[str] = "Do not build or fly this kit: what holds its tail on the boom is too weak or loose"
CARBON_CROSSWISE_PA: Final[float] = 69e6
CARBON_CROSSWISE_BASIS: Final[str] = (
    "Toray Carbon Fibers America, T700S data sheet CFA-005 (file of 2002, read 2026-12-24 at thyme.ornl.gov/CFCrush/"
    "materials/cmh17/T700SDataSheet.pdf): 90-degree tensile strength 69 MPa, 60 % fibre, 250 F epoxy. Applied to the "
    "boom's wall where a rod presses it round the boom, across the fibres of a tube that has them all along: pressed, "
    "not pulled, such a wall holds more. The maker of the kit's tubes is not known, so this is a stand-in for them")
BENT_HOLE_FACTOR: Final[float] = 3.0  # `boom_end.HOLE_BASIS`: three times a pull, four times a pure shear
ONE_PLACE_BASIS: Final[str] = (
    "on the safe side: the boom counts as if every spar's two holes lay at one station of it. They stand one behind "
    "the other, on g1_vtail 7.2 mm apart along the boom and a quarter turn round it. Counting one spar's holes at a "
    "time gives about 0.8 there where this gives 0.98. Kept because the holes are drilled by hand and the full load "
    "twists the boom right through all of them; a tube chosen by this check has that room")
EDGE_SHARE: Final[float] = 0.75
EDGE_PEAK: Final[float] = 4.0 / math.pi
EDGE_BASIS: Final[str] = (
    "on the safe side: all of the lift on the film goes to the two edge strips and none straight to the ribs. It acts "
    "at a quarter of the chord, so the front strip has three quarters of it; at the root it is 4 / pi times the mean")


def panel_twist_nm(sizing: SizingOutput, at: PanelHold, load_n: float, settings: FabricationSettings) -> float:
    """The most that turns a panel about its spar (module docstring)."""
    plan = panel_planform(at.surface)
    along, _ = crossing_m(at.spar, at.boom)
    line = plan.x_le_root_m + SPAR_CHORD_STATION * plan.root_chord_m
    off_line = abs(at.spar.start_m[0] + along * at.spar.axis[0] - line)
    return control_twist_nm(sizing, at.surface, settings) + load_n * off_line


_Row = tuple[str, float, float]  # what, stress over allowable, load


def _walls_n(moment_nm: float, push_n: float, at: PanelHold) -> float:
    """The push on the boom's nearer wall: the bending over the way between the walls, and the panel's own push."""
    return moment_nm / (at.boom.tube.od_m - _wall_m(at)) + push_n


def _wall_m(at: PanelHold) -> float:
    return 0.5 * (at.boom.tube.od_m - at.boom.tube.id_m)


def _spar_rows(at: PanelHold, load_n: float, twist_nm: float, settings: FabricationSettings) -> list[_Row]:
    plan, spar = panel_planform(at.surface), at.spar.tube
    moment = elliptic_root_moment_nm(load_n, plan.semi_span_m, 0.5 * at.boom.tube.od_m) * math.hypot(1.0, at.lean)
    plug = 0.0 if at.plug is None else at.plug.tube.second_moment_m4
    bent = moment * 0.5 * spar.od_m / (spar.second_moment_m4 + plug)
    return [(f"the spar {at.spar.label} bent at the boom's wall", bent / settings.sigma_allow_pa, load_n),
            (f"glue of {at.spar.label} in its root rib and plate",
             glue_ratio(spar.od_m, twist_nm, at.sheet_m, settings), load_n)]


def _wall_rows(at: PanelHold, load_n: float, twist_nm: float) -> list[_Row]:
    """The boom's wall under the panel's spar and pin."""
    plan, push = panel_planform(at.surface), twist_nm / max(at.pin_arm_m, 1e-9)
    moment = elliptic_root_moment_nm(load_n, plan.semi_span_m, 0.5 * at.boom.tube.od_m) * math.hypot(1.0, at.lean)
    bend = push * (at.face_m - 0.5 * at.boom.tube.od_m + 0.5 * at.sheet_m)
    is_shared = not at.pin.label.endswith(f"-{at.name}")  # the other half bends it the same way
    found = []
    for rod, bent_nm, across_n in ((at.spar, moment, load_n), (at.pin, (1.0 + is_shared) * bend, push)):
        pressed = _walls_n(bent_nm, across_n, at) / (rod.tube.od_m * _wall_m(at))
        found += [(f"the boom's wall pressed by {rod.label}", pressed / CARBON_CROSSWISE_PA, across_n)]
    return found


def _pin_rows(at: PanelHold, twist_nm: float, settings: FabricationSettings) -> list[_Row]:
    od, load = at.pin.tube.od_m, twist_nm / max(at.pin_arm_m, 1e-9)
    bend = load * (at.face_m - 0.5 * at.boom.tube.od_m + 0.5 * at.sheet_m)
    return [(f"the pin {at.pin.label} bent", bend * 0.5 * od / at.pin.tube.second_moment_m4 / settings.sigma_allow_pa,
             load),
            (f"plywood round {at.pin.label}", load / (od * at.sheet_m) / settings.ply_bearing_allow_pa, load),
            (shear_row_name(at.pin.label),  # on the web as cut; it covers the pin's thin webs (`pin_covers`)
             load / (2.0 * max(at.web_m, 1e-9) * at.sheet_m) / settings.ply_shear_allow_pa, load)]


def _edge_row(kit: Kit, at: PanelHold, load_n: float, settings: FabricationSettings) -> _Row:
    """The panel's front strip between its ribs and past the last (EDGE_BASIS). A rib without the spar (outboard of
    its end, `tail_joint._outboard`) is none: it holds the section's shape, but brings no load to the spar."""
    plan = panel_planform(at.surface)
    out = sorted(out_m(tuple(p.location.position), at.spar) for p in panel_ribs(kit, at.name))
    held = [s for s in out if s <= spar_end_out_m(at.spar)]
    gap, past = max((b - a for a, b in zip(held, held[1:])), default=0.0), plan.semi_span_m - held[-1]
    pull = EDGE_SHARE * EDGE_PEAK * load_n / (plan.semi_span_m - held[0])
    longer = math.hypot(1.0, math.tan(math.radians(plan.sweep_deg)))  # the slanting strip between two ribs
    bent = pull * longer * max(gap**2 / 8.0, past**2 / 2.0) * BENDING_FACTOR / settings.le_side_m**3
    return f"the edge strips of the tail panel {at.name} between its ribs", bent / BALSA_CRUSH_PA, load_n


def panel_checks(kit: Kit, at: PanelHold, sizing: SizingOutput, layout: AircraftLayout,
                 settings: FabricationSettings) -> list[TabCheck]:
    """One panel's checks, the safety factor in them."""
    load = tail_panel_load_n(sizing, layout, at.surface, settings)
    twist = panel_twist_nm(sizing, at, load, settings)
    rows = [*_spar_rows(at, load, twist, settings), *_pin_rows(at, twist, settings), _edge_row(kit, at, load, settings)]
    case, factor = "the panel's greatest load with its control at the stop", settings.safety_factor
    return [*(TabCheck(name, factor * ratio, case, n) for name, ratio, n in rows),
            *(TabCheck(name, factor * ratio, case, n, "wall") for name, ratio, n in _wall_rows(at, load, twist))]


def boom_check(holds: Sequence[PanelHold], kit: Kit, sizing: SizingOutput, layout: AircraftLayout,
               components: Sequence[PlacedComponent], settings: FabricationSettings) -> TabCheck:
    """The boom where the holes are, under all that lies behind the first of them (`boom_loads`): the edge of a hole
    (`boom_end.HOLE_BASIS`) in a wall that has lost the width of every spar's holes at one station (ONE_PLACE_BASIS)."""
    rods = [rod for at in holds for rod in (at.spar, at.pin)]
    tube, first = holds[0].boom.tube, min(r.start_m[0] + crossing_m(r, holds[0].boom)[0] * r.axis[0] for r in rods)
    lost = 2.0 * sum(at.spar.tube.od_m for at in holds) / (math.pi * (tube.od_m - _wall_m(holds[0])))
    masses = [*(e.item for e in kit_mass_entries(kit, settings)), *(c.mass_item() for c in components)]
    left = max(1.0 - lost, 1e-9)
    found = []
    for case in boom_cases(sizing, layout, components, masses, first, settings):
        load = BENT_HOLE_FACTOR * abs(case.moment_nm) / left, HOLE_FACTOR * case.torque_nm / left
        found += [TabCheck("the tail boom at the holes for its tail", tube_ratio(tube, (load,), settings), case.name,
                           abs(case.push_n), "stress")]
    return max(found, key=lambda check: check.ratio)


def fault(found: Sequence[TabCheck], loose: Sequence[str] = ()) -> Optional[str]:
    """Why the boom does not hold the tail, in words for the build sheet; None when it does."""
    failing = sorted((check for check in found if not tabs.passes((check,))), key=lambda check: -check.ratio)
    said = [*loose, *(f"{check.name}, {check.ratio:.2f} times its limit in {check.case}" if math.isfinite(check.ratio)
                      else f"{check.name}: there is none" for check in failing)]
    return f"{FAULT}: {'; '.join(said)}" if said else None


def with_tail(kit: Kit, sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
              settings: FabricationSettings) -> Kit:
    """A flat pod's `kit` with the report on its tail's hold and the note on it; any other kit as it is."""
    if layout.tail_boom is None:
        return kit
    holds, loose = tail_holds(kit, layout, settings)
    loose = (*loose, *(f"the spar {at.spar.label} is hollow where the boom's walls press it" for at in holds
                       if not at.has_rod), *(lead_words(at) for at in holds if not has_lead_hole(kit, at, settings)))
    closed = lead_fault(holds, layout, settings) if holds else None
    loose = loose if closed is None else (*loose, closed)
    if loose or not holds:
        return dataclasses.replace(kit, tail=MountReport((), (fault((), loose or ("the kit has no tail",)) or "",)))
    rows = [panel_checks(kit, at, sizing, layout, settings) for at in holds]
    found = [check for checks in rows for check in checks]
    found += [boom_check(holds, kit, sizing, layout, components, settings)]
    said = fault(found)
    covers = tuple(cover for at, checks in zip(holds, rows) for cover in pin_covers(at, checks))
    on_cover = tuple(fin_on_skin_words(at) for at in holds
                     if not at.surface.planform.is_symmetric and not has_fin_mount(layout))
    notes = (tail_note(holds, found, sizing, layout, settings, kit), *on_cover, *thin_pin_notes(holds, covers))
    return dataclasses.replace(kit, tail=MountReport(tuple(found), (said,) if said else ()),
                               notes=(*notes, *kit.notes), web_covers=(*kit.web_covers, *covers))


def pin_covers(at: PanelHold, checks: Sequence[TabCheck]) -> list[WebCover]:
    """The webs round the pin's holes that the panel's shear-out row has as its subject (`kit_webs`): the row is
    computed on the least web of the root rib and its plate as cut (`PanelHold.web_m`), so it covers both holes."""
    name = shear_row_name(at.pin.label)
    row = next(check for check in checks if check.name == name)
    return [WebCover(part, middle, at.web_m, row.name, row.ratio) for part, middle, _ in at.pin_holes]


def shear_row_name(pin: str) -> str:
    return f"plywood beside {pin} sheared out"
