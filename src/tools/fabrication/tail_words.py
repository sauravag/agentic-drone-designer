"""What a flat kit's build sheet says of the tail's hold on the boom: the holes, the glueing, the tail's angle, the load
test and what is not checked (`tail_joint`, `tail_hold`)."""

import math
from typing import Final, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.tail_trim import tail_trim
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.kit import TubePart
from src.tools.fabrication.side_plate_tabs import TabCheck
from src.tools.fabrication.tail_boom import tail_panel_load_n
from src.tools.fabrication.tail_measure import ROOT_PLATE, ROOT_RIB, PanelHold, crossing_m
from src.tools.fabrication.tail_parts import panel_planform
from src.units import G0, MM_PER_M

ANGLE_DEG: Final[float] = 0.5
ANGLE_BASIS: Final[str] = (
    "stand-in, 2026-12-24: half a degree, about a millimetre over a tail's root, what a ruler shows; the trim it costs "
    "is far inside the control's way")
NOT_CHECKED: Final[tuple[str, ...]] = (
    "the tail's hinges, horns and pushrods, and how its servos are fastened: the kit cuts no place for them",
    "the film and its hold on the ribs",
    "a tail that is dropped or knocked",
    "a boom whose fibres run round it badly or hardly at all")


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
    for rod, boom in ((r, at.boom) for at in holds for r in (at.spar, at.pin)):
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


def _test_words(holds: Sequence[PanelHold], sizing: SizingOutput, layout: AircraftLayout,
                settings: FabricationSettings) -> str:
    said = []
    for at in holds:
        load = tail_panel_load_n(sizing, layout, at.surface, settings)
        out = panel_planform(at.surface).y_mac_m
        said += [f"{load / G0:.2f} kg on {at.name}, {out * MM_PER_M:.0f} mm out from the boom's middle"]
    return (" Test every joint before the first flight, with the glue hard and before the film goes on: hold the boom "
            "right ahead of the tail, turn it until the panel lies level, and lay a bag of sand on its spar: "
            f"{'; '.join(said)}. That is the greatest load the kit is made for, on one panel at a time. Hold it for a "
            "minute, then turn the boom half round and do it again. Nothing may crack, and the panel has to come back "
            "to where it was.")


def tail_note(holds: Sequence[PanelHold], found: Sequence[TabCheck], sizing: SizingOutput, layout: AircraftLayout,
              settings: FabricationSettings) -> str:
    worst = max(found, key=lambda check: check.ratio)
    plugs = [f"{at.plug.label} into {at.spar.label}" for at in holds if at.plug is not None]
    plugged = f" Glue the short rods in first, flush at the inner end: {', '.join(plugs)}." if plugs else ""
    return ("The tail on the boom: each panel's spar goes right through the boom and is glued in both walls, and so "
            "is a pin behind it. Drill the holes before the boom goes into the pod: wrap a strip of paper round it, "
            "mark the places on the strip, start with 2 mm, drill from both sides and never through, and open each "
            "hole with sandpaper round a rod until its own rod slides in without play. Two figures for each hole, in "
            "millimetres: from the boom's rear end to the hole's middle, and round the boom from its top line, "
            f"clockwise as seen from behind. {hole_table(holds)}.{plugged} Glue each plate "
            f"({', '.join(f'{at.name}{ROOT_PLATE}' for at in holds)}) on the outer face of its root rib "
            f"({', '.join(f'{at.name}{ROOT_RIB}' for at in holds)}) with the rods through both. Then push spar and "
            "pin through the boom until they stand out a millimetre on the far side, with slow epoxy in both walls, "
            f"in the ribs and in the gap between rib and boom, and leave a fillet round each. Pull the wires past the "
            f"spars afterwards: each quarter of the bore lets {quarter_mm(holds):.1f} mm "
            f"through.{_angle_words(holds, sizing, layout)}{_test_words(holds, sizing, layout, settings)} Checked "
            f"with each panel's greatest load and its control at the stop: "
            f"{'every check passes' if tabs.passes(found) else 'not every check passes'}, the worst at "
            f"{worst.ratio:.2f} of its limit ({worst.name}). Not checked: {'; '.join(NOT_CHECKED)}")
