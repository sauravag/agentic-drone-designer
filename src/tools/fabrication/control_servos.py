"""What moves the control surfaces of a flat pod's aircraft: a servo for each moving half, where it goes, and whether any
half was left without one.

Nothing in a kit joins the two halves of a surface, so each needs a servo of its own. `moving_halves` finds the halves
on the parts (a rib's piece behind the hinge, a foam control surface) and `fault` holds them against the servos on the
kit's shopping list, which come from the same rule as the wiring, the masses and the flight controller's outputs
(`electrical.wiring.servo_stations`, `control_channels.servo_outputs`). The servo that steers the nose wheel belongs to
the nose (`nose_gear`)."""

import dataclasses
import re
from typing import Final, Mapping, Optional

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import SERVO_NAME
from src.tools.electrical.wiring import output_numbers, servo_stations
from src.tools.fabrication.kit import BoughtPart, Kit
from src.tools.fabrication.slider_mounts import MountReport
from src.tools.fabrication.tail_measure import tail_holds
from src.tools.fabrication.tail_parts import tail_panels
from src.tools.fabrication.wing_parts import SERVO_PLATE_LABELS
from src.units import MM_PER_M

LABEL: Final[str] = "servo "
SERVO_M: Final[tuple[float, float, float]] = (0.023, 0.0125, 0.024)
SERVO_BASIS: Final[str] = (
    "a 9 g micro servo, as the one of the nose wheel (`nose_gear.SERVO_SIZE_M`): 23 mm long and 12.5 mm thick without "
    "its ears, 24 mm deep")
ROOM_M: Final[float] = 0.0005  # between the servo and the rods beside it, together
MOVING_RIB: Final[re.Pattern[str]] = re.compile(r"^(W[RL]|H[RL]|V[RL]?)-\d+A$")
MOVING_FOAM: Final[re.Pattern[str]] = re.compile(r"^FC-(W[RL]|H[RL]|V[RL]?)\d*$")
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


def room_fault(room_m: float) -> Optional[str]:
    """`room_m`: between the spar and the pin behind it, on the root plate."""
    if room_m >= SERVO_M[0] + ROOM_M:
        return None
    return (f"only {room_m * MM_PER_M:.1f} mm between a tail panel's spar and its pin, where a servo of "
            f"{SERVO_M[0] * MM_PER_M:.0f} mm has to go")


def fault(kit: Kit, layout: AircraftLayout, settings: FabricationSettings) -> Optional[str]:
    """Why not every half can be moved, in words for the build sheet; None when each can."""
    there = {extra.label.removeprefix(LABEL) for extra in kit.extras if extra.label.startswith(LABEL)}
    said = [f"nothing moves the {_what(half, layout)} half {half}: it has no servo, and no part joins it to another half"
            for half in sorted(moving_halves(kit) - there)]
    holds, _ = tail_holds(kit, layout, settings)
    rooms = [abs(at.spar_to_pin_m) - 0.5 * (at.spar.tube.od_m + at.pin.tube.od_m) for at in holds]
    said += [room_fault(min(rooms))] if rooms and room_fault(min(rooms)) is not None else []
    return f"{FAULT}: {'; '.join(filter(None, said))}" if said else None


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


def _note(kit: Kit, layout: AircraftLayout, outputs: Mapping[str, int], has_plates: bool) -> str:
    halves = {half: outputs[name] for name in servo_stations(layout) if (half := half_of(name, layout)) is not None}
    tail = [half for half in halves if not half.startswith("W")]
    listed = ", ".join(f"{half} (output {output})" for half, output in halves.items())
    wings = sorted(p.label for p in kit.parts if p.label in SERVO_PLATE_LABELS)
    where = "" if not wings else f" Those of the ailerons go on {' and '.join(wings)}."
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
            "bank it to the right, and the right aileron goes down and the left one up. Where one half goes the wrong "
            f"way, reverse its own output (for WL that is SERVO{halves['WL']}_REVERSED) and try again: two halves "
            "that work against each other roll the aircraft instead of pitching it")


def with_servos(kit: Kit, layout: AircraftLayout, settings: FabricationSettings) -> Kit:
    """A flat pod's `kit` with its servos on the shopping list, the report on them and their note; any other kit as it
    is."""
    if layout.pod.is_round:
        return kit
    names = tuple(servo_stations(layout))
    outputs = output_numbers(layout, (*names, *([SERVO_NAME] if layout.pod.has_blunt_nose else [])),
                             bool(layout.rotor_positions))
    fitted = dataclasses.replace(kit, extras=(*kit.extras, *_bought(layout, outputs)))
    said = fault(fitted, layout, settings)
    return dataclasses.replace(fitted, controls=MountReport((), (said,) if said else ()),
                               notes=(_note(kit, layout, outputs, bool(tail_holds(kit, layout, settings)[0])), *kit.notes))
