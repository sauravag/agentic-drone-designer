"""What moves the control surfaces of a flat pod's aircraft: a servo for each moving half, where it goes, and whether any
half was left without one.

Nothing in a kit joins the two halves of a surface, so each needs a servo of its own. `moving_halves` finds the halves
on the parts (a rib's piece behind the hinge, a foam control surface) and `fault` holds them against the servos on the
kit's shopping list, which come from the same rule as the wiring, the masses and the flight controller's outputs
(`electrical.wiring.servo_stations`, `control_channels.servo_outputs`). The servo that steers the nose wheel belongs to
the nose (`nose_gear`)."""

import dataclasses
import re
from typing import Final, Mapping, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import SERVO_NAME
from src.tools.electrical.wiring import output_numbers, servo_stations
from src.tools.fabrication.epp_kit import is_epp
from src.tools.fabrication.kit import BoughtPart, Kit
from src.tools.fabrication.servo_fit import SERVO_M, least_pin_m
from src.tools.fabrication.slider_mounts import MountReport
from src.tools.fabrication.surface_holes import LEAD_HOLE_M
from src.tools.fabrication.tail_measure import PanelHold, tail_holds
from src.tools.fabrication.tail_parts import tail_panels
from src.tools.fabrication.wing_parts import SERVO_PLATE_LABELS
from src.tools.gear import has_wheels
from src.units import MM_PER_M

LABEL: Final[str] = "servo "
MOVING_RIB: Final[re.Pattern[str]] = re.compile(r"^(W[RL]|H[RL]|V[RL]?)-\d+A$")
MOVING_FOAM: Final[re.Pattern[str]] = re.compile(r"^FC-(W[RL]|H[RL]|V[RL]?)\d*$")
ROUND_M: Final[float] = 1e-6
FAULT: Final[str] = "Do not build or fly this kit"


def moving_halves(kit: Kit) -> set[str]:
    """The panels (`WR`, `HL`, `V`, ...) that have a moving part."""
    found = [MOVING_RIB.match(p.label) for p in kit.parts] + [MOVING_FOAM.match(f.label) for f in kit.foam]
    return {match.group(1) for match in found if match is not None}


def half_of(servo: str, layout: AircraftLayout) -> Optional[str]:
    """The panel a servo moves; None for one that would have to move two."""
    side = {"right": 1.0, "left": -1.0}.get(servo.rsplit("_", 1)[-1])
    if servo.startswith("aileron_"):
        return "WR" if side == 1.0 else "WL"
    surface = next((t for t in layout.tail_surfaces if servo.startswith(f"{t.name}_servo")), None)
    if surface is None:
        return None
    panels = tail_panels(surface)
    if len(panels) == 1:
        return panels[0][1]
    return next((name for way, name in panels if way == side), None)


def _what(half: str, layout: AircraftLayout) -> str:
    if half.startswith("W"):
        return "aileron"
    return next(t.control for t in layout.tail_surfaces if half in [name for _, name in tail_panels(t)])


def room_m(at: PanelHold) -> float:
    """What is left of the way between spar and pin once a servo with both ears stands there (`servo_fit`)."""
    return at.spar_to_pin_m - least_pin_m(at.spar.tube.od_m, at.lean, at.face_m + at.sheet_m, at.pin.tube.od_m)


def room_fault(room: float) -> Optional[str]:
    if room >= -ROUND_M:
        return None
    return (f"the way between a tail panel's spar and its pin is {-room * MM_PER_M:.1f} mm short for its servo, "
            f"{SERVO_M[0] * MM_PER_M:.0f} mm long with an ear at each end")


def expected_halves(layout: AircraftLayout) -> set[str]:
    """Every aircraft has an aileron in each wing and a control surface in each panel of its tail."""
    return {"WR", "WL", *(name for surface in layout.tail_surfaces for _, name in tail_panels(surface))}


def fault(kit: Kit, layout: AircraftLayout, settings: FabricationSettings, without_foam: bool = False) -> Optional[str]:
    """Why not every half can be moved, in words for the build sheet; None when each can. `without_foam`: a foam
    aircraft's kit before its foam, whose moving parts are not there yet."""
    there = {extra.label.removeprefix(LABEL) for extra in kit.extras if extra.label.startswith(LABEL)}
    moving, wanted = moving_halves(kit), expected_halves(layout)
    said = [f"nothing moves the {_what(half, layout)} half {half}: it has no servo, and no part joins it to another half"
            for half in sorted(wanted - there)]
    said += [] if without_foam else [f"the {_what(half, layout)} half {half}: the kit has no moving part for it"
                                     for half in sorted(wanted - moving)]
    holds, _ = tail_holds(kit, layout, settings)
    said += [short for short in {room_fault(room_m(at)) for at in holds} if short is not None]
    return f"{FAULT}: {'; '.join(said)}" if said else None


def _bought(layout: AircraftLayout, outputs: Mapping[str, int]) -> tuple[BoughtPart, ...]:
    """The servos for the shopping list. Their mass is booked with the wiring's stations (`servo_masses`)."""
    found = []
    for name, at in servo_stations(layout).items():
        half = half_of(name, layout)
        if half is not None:
            found += [BoughtPart(f"{LABEL}{half}", 0.0, at, SERVO_M, f"1 micro servo, 9 g, about "
                                 f"{SERVO_M[0] * MM_PER_M:.0f} x {SERVO_M[1] * MM_PER_M:.1f} x "
                                 f"{SERVO_M[2] * MM_PER_M:.0f} mm, with a horn and 15 cm of 1.5 mm wire for the "
                                 f"{_what(half, layout)} half {half}, on the controller's output {outputs[name]}")]
    return tuple(found)


def _yaw_words(halves: Mapping[str, int], steers_a_wheel: bool) -> str:
    """Right rudder turns the nose to the right, so the air has to push the tail to the left. A fin does that with its
    trailing edge to the right. A V's right panel leans out to the right, and more lift on it pushes up and to the left:
    its edge goes down, the left one's up. Leads swapped between the two panels pitch as they should and yaw the wrong
    way."""
    wheel = ", and the nose wheel turns right" if steers_a_wheel else ""
    if "VR" in halves:
        return (f"the right panel's trailing edge goes down and the left one's up{wheel}. If they do it the other way "
                f"round though both rose before, the leads of the two are swapped between outputs {halves['VL']} and "
                f"{halves['VR']}")
    return f"the fin's trailing edge goes right{wheel}"


def _thin_ribs(kit: Kit) -> list[str]:
    """The wing's ribs whose hole for the aileron servo's lead has no room for its plug (`wing_parts`)."""
    return sorted(part.label for part in kit.parts if part.label.startswith(("WR-", "WL-")) and part.family == "rib"
                  and any(abs(wire.bounding_box().size.X - LEAD_HOLE_M) < 1e-6 for wire in part.outline.inner_wires()))


def thin_rib_words(thin: Sequence[str]) -> str:
    """The sheet's words for the aileron leads through ribs too thin for their plugs (`wing_parts._lead_hole`)."""
    return "" if not thin else (
        f" The aileron servos' leads go through a {LEAD_HOLE_M * MM_PER_M:.0f} mm hole in {', '.join(thin)}, too thin "
        "there for a plug: take the pins out of its plug first, push the wires through and put them back.")


def _note(kit: Kit, layout: AircraftLayout, outputs: Mapping[str, int], has_plates: bool) -> str:
    halves = {half: outputs[name] for name in servo_stations(layout) if (half := half_of(name, layout)) is not None}
    tail = [half for half in halves if not half.startswith("W")]
    listed = ", ".join(f"{half} (output {output})" for half, output in halves.items())
    wings = sorted(p.label for p in kit.parts if p.label in SERVO_PLATE_LABELS)
    where = "" if not wings else f" Those of the ailerons go on {' and '.join(wings)}."
    thin = _thin_ribs(kit)
    where += thin_rib_words(thin)
    where += ("" if not has_plates else (
        f" Those of the tail ({', '.join(tail)}) go on the outer face of each root plate, between the spar and the "
        "pin: the servo's end wrapped in tape and glued on with epoxy, its long side along the chord, its shaft "
        "pointing outwards, nearer to the pin. Its arm then swings fore and aft in line with the horn on the moving "
        "part; join them with 1.5 mm wire. Where the servo stands proud of the ribs, cut the film round it. Its lead "
        "goes forward past the spar and out through the 4 mm hole in the root rib: take the pins out of its plug "
        "first."))
    return (f"Servos: every moving half has its own, for nothing joins two halves: {listed}. Each has its own output "
            f"on the flight controller, as the parameter file sets them.{where} Before the first flight, with the "
            "propeller off, in FBWA: tilt the aircraft's nose down by hand, and both trailing edges rise at the tail; "
            f"bank it to the right, and the right aileron goes down and the left one up. Then push the right rudder "
            f"stick: {_yaw_words(halves, SERVO_NAME in outputs)}. Where one half goes the wrong "
            f"way, reverse its own output (for WL that is SERVO{halves['WL']}_REVERSED) and try again: two halves "
            "that work against each other roll the aircraft instead of pitching it")


def controller_servos(layout: AircraftLayout, launch: str) -> tuple[str, ...]:
    """The servos the flight controller drives on this aircraft: one for each moving half, and the one that steers the
    nose wheel wherever there are wheels (`gear.has_wheels`), never on a belly lander."""
    return (*servo_stations(layout), *([SERVO_NAME] if has_wheels(launch) else []))


def with_servos(kit: Kit, sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> Kit:
    """A flat pod's `kit` with its servos on the shopping list, the report on them and their note; any other kit as it
    is."""
    outputs = output_numbers(layout, controller_servos(layout, sizing.launch_method), bool(layout.rotor_positions),
                             has_wheels(sizing.launch_method))
    fitted = dataclasses.replace(kit, extras=(*kit.extras, *_bought(layout, outputs)))
    said = fault(fitted, layout, settings, is_epp(sizing) and not kit.foam)
    return dataclasses.replace(fitted, controls=MountReport((), (said,) if said else ()),
                               notes=(_note(kit, layout, outputs, bool(tail_holds(kit, layout, settings)[0])), *kit.notes))
