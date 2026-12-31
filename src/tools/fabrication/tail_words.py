"""What a flat kit's build sheet says of the tail's hold on the boom: the holes, the glueing, the tail's angle, the load
test and what is not checked (`tail_joint`, `tail_hold`)."""

import math
from typing import Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.tail_trim import tail_trim
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.boom_mounts import CONE_MOUNT, FULL_MOUNT, WIRE_HOLE_M
from src.tools.fabrication.kit import Kit, TubePart, WebCover
from src.tools.fabrication.side_plate_tabs import TabCheck
from src.tools.fabrication.tail_boom import tail_panel_load_n
from src.tools.fabrication.tail_clash import end_proud_m
from src.tools.fabrication.tail_measure import (ROOT_PLATE, ROOT_RIB, PanelHold, crossing_m, is_notched, out_m,
                                                panel_ribs, spar_end_out_m)
from src.tools.fabrication.tail_parts import panel_planform
from src.tools.fabrication.tail_rib_rule import PAST_M
from src.tools.fabrication.surface_holes import LEAD_HOLE_M
from src.tools.clearances import MIN_WEB_M
from src.units import G0, MM_PER_M

ANGLE_DEG: Final[float] = 0.5
ANGLE_BASIS: Final[str] = (
    "stand-in, 2026-12-24: half a degree, about a millimetre over a tail's root, what a ruler shows; the trim it costs "
    "is far inside the control's way")
LEAD_CLEAR_M: Final[float] = 0.030
LEAD_BASIS: Final[str] = (
    "more than a boom's diameter: what one hole does to the stress in a tube has died away by then (Saint-Venant)")
POD_CLEAR_M: Final[float] = 0.005
FLUSH_M: Final[float] = 1e-6  # a rod's end this close to where it ends is there
WEB_EPS_M: Final[float] = 1e-6  # a web this close to the minimum keeps it (`kit_webs.EPS_M`)
NOT_CHECKED: Final[tuple[str, ...]] = (
    "the tail's hinges, horns and pushrods, and the glue of its servos",
    "the film and its hold on the ribs",
    "a tail that is dropped or knocked",
    "a boom whose fibres run round it badly or hardly at all")
NOTCH_NOT_CHECKED: Final[str] = (  # only where a notch is cut (review A-M2)
    "a tailplane root rib where the notch for the lead opens its lower edge: the wood ahead of the notch holds on by "
    "what stands above it, which no check counts, so handle that rib with care until it is glued")


def _round_mm(rod: TubePart, boom: TubePart, way: float) -> tuple[float, float]:
    """(from the boom's rear end, round its outside from the top, clockwise as seen from behind) where the rod's axis
    leaves it: on the panel's side (`way` 1) or on the other (-1)."""
    along, _ = crossing_m(rod, boom)
    _, ay, az = rod.axis
    radius = 0.5 * boom.tube.od_m
    x = rod.start_m[0] + (along + way * radius / math.hypot(ay, az)) * rod.axis[0]
    turn = math.atan2(way * ay, way * az) % math.tau
    return (boom.start_m[0] + boom.length_m - x) * MM_PER_M, turn * radius * MM_PER_M


def hole_table(holds: Sequence[PanelHold]) -> str:
    said = []
    rods = {rod.label: (rod, at.boom) for at in holds for rod in (at.spar, at.pin)}  # a shared pin once
    for rod, boom in rods.values():
        (x0, r0), (x1, r1) = (_round_mm(rod, boom, way) for way in (1.0, -1.0))
        said += [f"{rod.label} ({rod.tube.od_m * MM_PER_M:g} mm) {x0:.1f} and {r0:.1f}, on the far side {x1:.1f} and "
                 f"{r1:.1f}"]
    return "; ".join(said)


def quarter_mm(holds: Sequence[PanelHold]) -> float:
    """The thickest wire that passes in a quarter of the boom's bore where the tail's spars cross: a circle that touches
    the wall and two rods at right angles."""
    bore, rod = 0.5 * holds[0].boom.tube.id_m, 0.5 * max(at.spar.tube.od_m for at in holds)
    return 2.0 * (bore - math.sqrt(2.0) * rod) / (1.0 + math.sqrt(2.0)) * MM_PER_M


def _angle_words(holds: Sequence[PanelHold], sizing: SizingOutput, layout: AircraftLayout) -> str:
    trim = tail_trim(sizing, layout)
    at = next((hold for hold in holds if hold.surface.planform.is_symmetric), None)
    if trim is None or at is None:
        return ""
    plan = panel_planform(at.surface)
    chord, turn = plan.chord_at(at.face_m), trim.panel_deg(at.surface.planform.dihedral_deg)
    drop, off = (chord * math.sin(math.radians(v)) * MM_PER_M for v in (turn, ANGLE_DEG))
    own = "" if math.isclose(turn, trim.nose_down_deg) else (
        f" for the whole tail, {turn:.1f} degrees for each panel about its own spar")
    square = ", measured square to the panel" if own else ""
    return (f" The tail's angle: {trim.nose_down_deg:.1f} degrees leading edge down against the boom{own}. It lets the "
            f"aircraft cruise at {sizing.v_cruise_ms:g} m/s with its elevator straight, the wing then "
            f"{trim.wing_deg:.1f} degrees nose-up. It is cut into the root ribs, whose hole for the pin lies off the "
            f"middle line: put each rib on the right way up, the pin's hole low. Check it before the glue: at the "
            f"root the leading edge lies {drop:.1f} mm lower than the trailing edge against the boom{square}, "
            f"{off:.0f} mm more or less at most. If it does not, open the pin's holes in the boom a little and fill "
            "them with thick epoxy.")


def lead_holes_mm(holds: Sequence[PanelHold], layout: AircraftLayout) -> tuple[float, float]:
    """(nearest, farthest) from the boom's rear end for the middle of a hole for the servos' leads: LEAD_CLEAR_M of whole
    wall ahead of the tail's foremost hole, and clear of the pod."""
    boom = holds[0].boom
    front = max(_round_mm(at.spar, boom, way)[0] + 0.5 * at.spar.tube.od_m * MM_PER_M
                for at in holds for way in (1.0, -1.0))
    nearest = front + (LEAD_CLEAR_M + 0.5 * WIRE_HOLE_M) * MM_PER_M
    end = boom.start_m[0] + boom.length_m
    return nearest, (end - layout.pod.length_m - POD_CLEAR_M - 0.5 * WIRE_HOLE_M) * MM_PER_M


def rear_holes_mm(holds: Sequence[PanelHold], settings: FabricationSettings) -> tuple[float, float]:
    """The same behind the tail of a pusher, whose motor's plate closes the boom's end: clear of the plate's clamp, and
    LEAD_CLEAR_M of whole wall behind the tail's rearmost hole."""
    rear = min(_round_mm(rod, at.boom, way)[0] - 0.5 * rod.tube.od_m * MM_PER_M
               for at in holds for rod in (at.spar, at.pin) for way in (1.0, -1.0))
    clamp_m = settings.sheet_for("clamp").thickness_m
    return (clamp_m + POD_CLEAR_M + 0.5 * WIRE_HOLE_M) * MM_PER_M, rear - (LEAD_CLEAR_M + 0.5 * WIRE_HOLE_M) * MM_PER_M


def lead_fault(holds: Sequence[PanelHold], layout: AircraftLayout, settings: FabricationSettings) -> Optional[str]:
    """Why the leads of a pusher's tail servos can't leave the boom: no room for a hole ahead of the tail or behind it,
    and the motor's plate closes the boom's end. None where they can."""
    (near, far), (first, last) = lead_holes_mm(holds, layout), rear_holes_mm(holds, settings)
    if far >= near or last >= first or not layout.propeller.is_pusher:
        return None
    return ("there is no place on the boom for the holes of the leads of the tail's servos, which lack "
            f"{near - far:.0f} mm ahead of the tail and {first - last:.0f} mm behind it, and the motor's plate "
            "closes the boom's rear end")


def _to_servos(holds: Sequence[PanelHold]) -> str:
    """The way of each lead into its panel: up into the notch in a flat tailplane's root rib, whose inner face lies
    against the boom (`tail_lead_notch`), or through the hole in a fin's, which stands clear of it."""
    flat = [at.name for at in holds if is_notched(at.surface)]
    rest = [at.name for at in holds if at.name not in flat]
    said = ([f" The leads of {_and(flat)} run along the boom's lower flank, under the root rib's lower edge and up "
             "into the notch in it, to their servos. Keep the covering film off the notch's mouth under each "
             "root rib: the lead comes up there."] if flat else [])
    said += [f" The lead of {name} goes through the 4 mm hole in its root rib to its servo." for name in rest]
    return "".join(said)


def _lead_words(holds: Sequence[PanelHold], layout: AircraftLayout, settings: FabricationSettings) -> str:
    near, far = lead_holes_mm(holds, layout)
    closed = lead_fault(holds, layout, settings)
    if closed is not None:
        return f" Do not build this tail: {closed}."
    if far < near and layout.propeller.is_pusher:
        first, last = rear_holes_mm(holds, settings)
        return (" The leads of the tail's servos leave the boom behind the tail, for ahead of it there is no room: one "
                f"hole of {WIRE_HOLE_M * MM_PER_M:.0f} mm at most on each side, its middle {first:.0f} to {last:.0f} "
                "mm from the boom's rear end, clear of the motor's clamp and at least "
                f"{LEAD_CLEAR_M * MM_PER_M:.0f} mm of whole wall behind the tail's own holes. Each lead runs forward "
                f"along the boom's underside, taped down.{_to_servos(holds)}")
    if far < near:
        return (" The leads of the tail's servos leave the boom at its rear end and run forward along its underside to the "
                "root ribs: between the pod and the tail there is no room for a hole that is "
                f"{LEAD_CLEAR_M * MM_PER_M:.0f} mm clear of the tail's own.{_to_servos(holds)}")
    return (f" The leads of the tail's servos leave the boom ahead of the tail: one hole of "
            f"{WIRE_HOLE_M * MM_PER_M:.0f} mm at most on each side, its middle {near:.0f} to {far:.0f} mm from the "
            f"boom's rear end, so that at least {LEAD_CLEAR_M * MM_PER_M:.0f} mm of whole wall stay between it and "
            f"the tail's own holes.{_to_servos(holds)}")


def _test_words(holds: Sequence[PanelHold], sizing: SizingOutput, layout: AircraftLayout,
                settings: FabricationSettings) -> str:
    said, load_kg = [], {}
    for at in holds:
        load_kg[at.name] = tail_panel_load_n(sizing, layout, at.surface, settings) / G0
        out = panel_planform(at.surface).y_mac_m
        said += [f"{load_kg[at.name]:.2f} kg on {at.name}, {out * MM_PER_M:.0f} mm out from the boom's middle"]
    first = holds[0].name
    if first.startswith("V") and len(holds) == 2:  # working against each other they turn the boom the same way
        both = (f"one helper holds the pod, not the boom. Lay {load_kg[first]:.2f} kg on one panel, on its spar at "
                f"the same place, and at the same time pull the other up there with a spring balance until it shows "
                f"{load_kg[first]:.2f} kg. Then change over")
    else:
        fin = holds[-1].name
        both = (f"one helper holds the pod, not the boom, right side up. Lay {load_kg[first]:.2f} kg on "
                f"{holds[0].name} and on {holds[1].name} at once, each at its place, and at the same time pull the "
                f"fin sideways with a spring balance at its place until it shows {load_kg[fin]:.2f} kg. Then pull it "
                "to the other side")
    return (" Test every joint before the first flight, with the glue hard, before the film goes on, but only once the "
            f"cover of the tail cone is on and dry: until then nothing holds {CONE_MOUNT}, and the load would break "
            "the boom's glue in its collar. First each panel: hold the boom right ahead of the tail, turn it until the "
            f"panel lies level, and lay a bag of sand on its spar: {'; '.join(said)}. That is the greatest load the "
            "kit is made for. Hold it for a minute, "
            f"then turn the boom half round and do it again. Then all of it at once, which twists the boom most where "
            f"the holes are and tests its mounts too: {both}, a minute each. Wear gloves and eye protection "
            "for this: carbon that breaks throws splinters. Nothing may crack, and the panels have to come back to "
            "where they were.")


REPAIR: Final[str] = (
    " To repair a broken tail: the spars and pins are glued through the boom, and the boom does not come out of the "
    "pod, so a panel cannot be taken off whole. Cut its spar and pin flush with the boom outside, pull the wires "
    "clear, and drill the stubs out from both sides, 2 mm first, then in steps to the rod's own size; do not heat "
    "them out, for the heat that softens the glue softens the boom. Glue the new panel in as the first. If a hole has "
    f"torn, or its rod rattles in it by more than half a millimetre, the boom is finished. It is glued into "
    f"{FULL_MOUNT} and its collar, which hold the cover and the crutch, so in practice the pod's tail end has to be "
    "built new.")


def _and(words: Sequence[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _stands_out_m(at: PanelHold) -> float:
    """How far the spar's far end stands out of the boom's far wall, at its middle."""
    far = math.hypot(at.spar.start_m[1] - at.boom.start_m[1], at.spar.start_m[2] - at.boom.start_m[2])
    return far - 0.5 * at.boom.tube.od_m


def _is_short(at: PanelHold) -> bool:
    """The spar ends on the other half's root rib, short of standing PAST_M out (`tail_joint.far_end_m`)."""
    return _stands_out_m(at) < PAST_M - FLUSH_M


def _proud_m(at: PanelHold, holds: Sequence[PanelHold], kit: Kit) -> float:
    """How far the spar's slanting far end stands proud on one side: R sin(angle) to the face of the other half's root
    rib as it is built, turned with its panel (`tail_clash.end_proud_m`), the one source of that figure."""
    other = next((f"{o.name}{ROOT_RIB}" for o in holds if o.surface is at.surface and o.name != at.name), None)
    rib = next((p for p in kit.parts if p.label == other), None)
    if rib is None:
        raise ValueError(f"{at.spar.label} ends on the other half's root rib {other}, which is not in the kit")
    return end_proud_m(at.spar, rib)


def _push_words(holds: Sequence[PanelHold], kit: Kit) -> str:
    """How far each rod goes through the boom: a tailplane's spars to the other half's root rib, the rest PAST_M out.
    The tailplane spar's square-cut end slants to the far wall and stands proud of it on one side by R sin(angle)
    (`_proud_m`), which the builder files flush: the other half's root rib sits there (`tail_clash` lets that wedge
    be, as it is filed). An end that stands out less than the sheet's 0.1 mm is flush with the wall."""
    short = [at for at in holds if _is_short(at)]
    if not short:
        return (" Then push spar and pin through the boom until they stand out a millimetre on the far side, with slow "
                "epoxy in both walls, in the ribs and in the gap between rib and boom, and leave a fillet round each.")
    spars = _and([at.spar.label for at in short])
    others = [at.spar.label for at in holds if not _is_short(at)] + list(dict.fromkeys(at.pin.label for at in holds))
    proud = max(_proud_m(at, holds, kit) for at in short) * MM_PER_M
    stubs = [f"{at.spar.label} {_stands_out_m(at) * MM_PER_M:.1f} mm" for at in short
             if round(_stands_out_m(at) * MM_PER_M, 1) > 0.0]
    reach = ("until each end is flush with its far wall" if not stubs else
             f"until each end stands out of its far wall as far as the other half's root rib ({_and(stubs)})")
    return (f" Then push the spars {spars} through the boom {reach}, where the other half's root rib will sit against "
            f"it: each end slants and stands up to {proud:.2f} mm proud on one side, so file it flush. Push "
            f"{_and(others)} until they stand out a millimetre on the far side. Glue them all with slow epoxy in "
            "both walls, in the ribs and in the gap between rib and boom, and leave a fillet round each where it "
            "stands out.")


def _bare_ribs_words(holds: Sequence[PanelHold], kit: Optional[Kit]) -> str:
    """The ribs outboard of the spars' ends (`tail_joint._outboard`)."""
    if kit is None:
        return ""
    bare = [p.label for at in holds for p in panel_ribs(kit, at.name)
            if out_m(tuple(p.location.position), at.spar) > spar_end_out_m(at.spar) + FLUSH_M]
    if not bare:
        return ""
    return (f" {_and(bare)} lie outboard of the spars' ends and carry no spar: glue each to the edge strips square "
            "to them at its place on the plan, the last at the tip, before the film goes on; they hold the section's "
            "shape to the tip.")


def _not_checked(holds: Sequence[PanelHold]) -> tuple[str, ...]:
    """What the tail's checks leave out; the notch's wood only where a root rib has the notch (a flat tailplane)."""
    return (*NOT_CHECKED, *((NOTCH_NOT_CHECKED,) if any(is_notched(at.surface) for at in holds) else ()))


def fin_on_skin_words(at: PanelHold) -> str:
    """A fin whose root stands on the pod's covering, not on the boom (review A-M3): its lead's hole faces the cover,
    so the lead goes into the pod through a hole in the cover under it, which the builder drills."""
    return (f"{at.name}{ROOT_RIB} stands on the pod's cover, not on the boom: drill a {LEAD_HOLE_M * MM_PER_M:.0f} mm "
            f"hole through the cover under its hole for the servo's lead, and take the lead into the pod there.")


def lead_words(at: PanelHold) -> str:
    """Why a panel's servo has no way out for its lead (`tail_measure.has_lead_hole`): a flat tailplane's root rib has
    no notch for it (`tail_lead_notch`), any other's no hole."""
    if is_notched(at.surface):
        return (f"{at.name}{ROOT_RIB} has no notch for the lead of the servo in {at.name}: the lead rises from under "
                "the rib's lower edge into it, and the root rib closes the panel at the boom, so the lead has no other "
                "way out")
    return (f"{at.name}{ROOT_RIB} has no hole for the lead of the servo in {at.name}: ahead of the root plate the rib "
            f"is too thin for a {LEAD_HOLE_M * MM_PER_M:.0f} mm hole with its web, and the root rib closes the panel "
            "at the boom, so the lead has no other way out")


def thin_pin_notes(holds: Sequence[PanelHold], covers: Sequence[WebCover]) -> tuple[str, ...]:
    """One line for each pin whose holes leave less wood than the kit keeps round its holes, which its shear-out row
    covers (`tail_hold.pin_covers`): where, how thin as cut, and how far the row is from its limit."""
    found = []
    for pin in dict.fromkeys(at.pin.label for at in holds):
        thin = [f"{part} {web * MM_PER_M:.2f} mm" for at in holds if at.pin.label == pin
                for part, _, web in at.pin_holes if web < MIN_WEB_M - WEB_EPS_M]
        ratios = [c.ratio for c in covers if c.check.endswith(f" {pin} sheared out")]
        if thin and ratios:
            found += [f"Thin wood beside the hole for the pin {pin}, under the {MIN_WEB_M * MM_PER_M:.0f} mm the kit "
                      f"keeps round its holes: {_and(thin)}. The pin's pull-out through it is checked, at "
                      f"{max(ratios):.2f} of its limit. Handle these parts with care until they are glued."]
    return tuple(found)


def tail_note(holds: Sequence[PanelHold], found: Sequence[TabCheck], sizing: SizingOutput, layout: AircraftLayout,
              settings: FabricationSettings, kit: Kit) -> str:
    worst = max(found, key=lambda check: check.ratio)
    plugs = [f"{at.plug.label} into {at.spar.label}" for at in holds if at.plug is not None]
    plugged = f" Glue the short rods in first, flush at the inner end: {', '.join(plugs)}." if plugs else ""
    pins = [at.pin.label for at in holds]
    shared = "".join(f" {label} is one pin for both halves: push it through the first half and the boom, then slide the "
                     "other half on." for label in dict.fromkeys(pins) if pins.count(label) > 1)
    return ("The tail on the boom: each panel's spar goes right through the boom and is glued in both walls, and so "
            "is a pin behind it. Drill the holes before the boom goes into the pod: wrap a strip of paper round it, "
            "mark the places on the strip, start with 2 mm, drill from both sides and never through, and open each "
            "hole with sandpaper round a rod until its own rod slides in without play. Two figures for each hole, in "
            "millimetres: from the boom's rear end to the hole's middle, and round the boom from its top line, "
            f"clockwise as seen from behind. {hole_table(holds)}.{plugged} Glue each plate "
            f"({', '.join(f'{at.name}{ROOT_PLATE}' for at in holds)}) on the outer face of its root rib "
            f"({', '.join(f'{at.name}{ROOT_RIB}' for at in holds)}) with the rods through both."
            f"{_push_words(holds, kit)}{shared}{_bare_ribs_words(holds, kit)} Pull the wires "
            f"past the spars afterwards: each quarter of the bore lets {quarter_mm(holds):.1f} mm "
            f"through.{_angle_words(holds, sizing, layout)}{_lead_words(holds, layout, settings)}"
            f"{_test_words(holds, sizing, layout, settings)}{REPAIR} Checked "
            f"with each panel's greatest load and its control at the stop: "
            f"{'every check passes' if tabs.passes(found) else 'not every check passes'}, the worst at "
            f"{worst.ratio:.2f} of its limit ({worst.name}). Not checked: {'; '.join(_not_checked(holds))}")
