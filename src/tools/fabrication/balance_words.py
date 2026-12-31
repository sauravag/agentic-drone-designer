"""What a flat kit's build sheet says of the aircraft's balance point: where it is, how far it may be off, and how to
check it before the battery's place is fixed."""

import dataclasses
from typing import TYPE_CHECKING, Final

from src.tools.fabrication.slider_mounts import RAIL_PREFIX, STOP_ENDS
from src.units import MM_PER_M

if TYPE_CHECKING:  # the packer imports this module
    from src.tools.aero_cad.cad_packer import PackingResult

BALANCE_TITLE: Final[str] = "Balance:"
BATTERY: Final[str] = "battery"
STEP_M: Final[float] = 0.010


def balance_note(result: "PackingResult", root_x_m: float, chord_m: float) -> str:
    """`root_x_m`: the front edge of the wing at the pod's middle; `chord_m`: the mean chord the margins are parts "
    "of."""
    x, margin, band = result.mass.cg_m[0], result.static_margin, result.band
    neutral = x + margin * chord_m
    fore, aft = neutral - band.maximum * chord_m, neutral - band.minimum * chord_m
    battery = next(c for c in result.components if c.name == BATTERY)
    stops = [p.label for p in result.kit.parts if p.label.startswith(RAIL_PREFIX) and p.label.endswith(STOP_ENDS)]
    moved = STEP_M * battery.mass_kg / result.mass.mass_kg

    has_spinner = result.pod is not None and result.pod.has_blunt_nose and not result.propeller.is_pusher
    cowl = " (the front of the foam cowl, not the spinner's tip)" if has_spinner else ""

    def mm(value: float) -> str:
        return f"{value * MM_PER_M:.0f}"
    return (f"{BALANCE_TITLE} ready to fly, with its battery and its payload in, the aircraft of "
            f"{result.mass.mass_kg:.2f} kg must balance {mm(x)} mm behind the pod's front{cowl}, which is "
            f"{mm(x - root_x_m)} mm behind the front edge of the wing at the pod's middle line. It may lie between "
            f"{mm(fore)} and {mm(aft)} mm; further back it cannot be flown. Check it before you glue the battery's "
            f"stops ({' and '.join(stops)}): put everything in, propeller, tail, film "
            "and wires too, mark the place under both wing roots, and lift the aircraft there on two fingertips or on "
            "two round rods. It has to hang level or a little nose-heavy. If it does not, slide the battery on its "
            f"tray: {mm(STEP_M)} mm of battery moves the balance point by {moved * MM_PER_M:.1f} mm, "
            f"{moved / chord_m:.3f} of the mean chord. Glue the stops where it balances, and never fly it nose-up on "
            "your fingers")


def with_balance_note(result: "PackingResult", root_x_m: float, chord_m: float) -> "PackingResult":
    """The packing with the note on its kit's sheet, on a flat pod."""
    if result.kit is None or result.pod is None or result.pod.is_round:
        return result
    note = balance_note(result, root_x_m, chord_m)
    return dataclasses.replace(result, kit=dataclasses.replace(result.kit, notes=(note, *result.kit.notes)))
