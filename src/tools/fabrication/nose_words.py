"""The nose's words on the build sheet (split from `nose_checks`, file size; no behaviour change): the motor, the leg,
the camera, the crush running in nose first, the steering servo's stop and ears, and what is not checked."""

import math
from typing import Final, Optional, Sequence

from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication import nose_mount as nose
from src.tools.fabrication import nose_plate
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.nose_extras import COWL_KG_M3
from src.tools.fabrication.nose_leg_words import leg_words
from src.tools.fabrication.nose_loads import LANDING_DRAG, NOSE_CRUSH_M, TORQUE_NOT_CHECKED, NoseLoads
from src.tools.fabrication.side_plate_tabs import TabCheck
from src.tools.fabrication.steering_room import DRIVER_M, REACH_ROW
from src.units import MM_PER_M

WIDEST_CAMERA_M: Final[float] = 0.100  # by dealers' pages (pod-ends study of 2026-12-24, source 6)
RUN_IN: Final[str] = "running in nose first at 2.1 m/s"
STEERING_CLEAR: Final[str] = (
    " The steering servo with its ears, its horn and its rod over their whole travel stand clear of everything round "
    "them and inside the pod's skin (`steering_room`).")
NOT_CHECKED: Final[tuple[str, ...]] = (
    "whether the air through the cowl's front is enough for the motor and its speed controller",
    "the nose wheel's axle and the solder of the steering pin in the collar",
    nose_plate.NOT_CHECKED,
    "the hole in the belly the leg comes out of",
    "the steering servo's own arm and gears and the rod's clevis, which are bought",
    "the glue of NV-1 on the stop NV-2 across its face (in peel): no flatwise-tension allowable of birch plywood or "
    "its glue is read; the servo's couple on NV-1 is carried in bearing between the stop and the cap NV-3 instead",
    "the spring and the wire when they are used often",
    "the screws of the camera, whose pattern its maker gives",
    "vibration, and a propeller out of balance",
    "running in nose first at flying speed, which breaks this nose",
    "the foam cowl and its hold on the firewall",
    "whether the cowl's foam lip, 3 mm round its air at its front and round the motor's bore (a stand-in), holds its "
    "shape: look at it")


def _leg_words(loads: NoseLoads) -> str:
    if loads.leg is None or loads.spring is None or loads.wire is None:
        return ""
    return leg_words(loads.leg, loads.spring, loads.wire.wire_m, LANDING_DRAG)


def _camera_words(camera: Optional[PlacedComponent], free_m: float) -> str:
    if camera is None:
        return ""
    x0, x1, y = camera.x_min - 0.005, camera.x_max + 0.005, 0.5 * camera.size_m[1] + 0.005
    narrow = ": one so wide does not fit this pod" if free_m < WIDEST_CAMERA_M + 2.0 * MIN_WEB_M else ""
    return (" The camera goes in last, from below. Leave the belly's cover open from "
            f"{x0 * MM_PER_M:.0f} to {x1 * MM_PER_M:.0f} mm behind the front, {2e3 * y:.0f} mm wide. Drill its own "
            f"pattern of holes in {nose.CAMERA_PLATE}, and an 8 mm hole over each in the top cover: the screws go in "
            "through those. Tape them shut. Measure the camera first: "
            f"there are {free_m * MM_PER_M:.0f} mm between the hangers and it was taken as "
            f"{camera.size_m[1] * MM_PER_M:.0f} mm wide, but dealers give up to 100{narrow}.")


def _motor_words(loads: NoseLoads) -> str:
    if loads.motor is None:
        return ""
    return (" The motor: glue MP-C on the front of the box MB-F, drill through its slots and screw the motor on from "
            "behind MB-F with four M3 x 10 hexagon head screws (ISO 4017) and 9 mm washers (ISO 7093-1): they go 3.2 "
            "mm into the motor; check with the motor's own screws that its holes take that much and no more (not "
            "checked). Fit a hollow plastic spinner 40 mm across and at least 40 mm "
            "long: it goes on with the cowl's outline, and it is what is crushed first. Open the cowl's front to 5 "
            "mm all round the spinner and 5 mm round the motor behind it: the cooling air goes in there, past the "
            "motor and its speed controller, which stands on the firewall left of the box, and out through the two "
            "holes in the firewall, 22 mm across, and round the camera. The motor's wires go out through the open "
            "bottom of the box. Screw the motor on before the cowl goes on, and hold the cowl on the firewall's edge "
            "with tape (the sheet's choice: its hold is not checked), so that it comes off. To change the motor: take "
            "the propeller and the spinner off, then the cowl; the screws' heads stand behind MB-F inside the box, "
            "which is open above and below; turn them with a 5.5 mm open-ended spanner, from above for the upper pair "
            "and from below for the lower pair (lift the nose or turn the aircraft over), turning the spanner over at "
            "each bite, if the motor's screws allow it (see the note on its mounting pattern); the nose wheel and its "
            "leg stand behind the firewall, out of its way")


def _crush_words(found: Sequence[TabCheck], loads: NoseLoads) -> str:
    """How much has to be crushed for the parts to hold when the nose runs into something: their push goes with one over
    it."""
    worst = max((c.ratio for c in found if c.case == RUN_IN), default=0.0)
    if not math.isfinite(worst):  # a part the check counts on is missing: said as a fault already
        return (f" Running in nose first: a part the check counts on is missing, so no crush is enough "
                f"({next(c.name for c in found if c.case == RUN_IN and not math.isfinite(c.ratio))}).")
    return (f" Running in nose first counts on {NOSE_CRUSH_M * MM_PER_M:.0f} mm of the "
            f"{'spinner' if loads.motor else 'cowl'} being crushed, which nobody has tested: under "
            f"{math.ceil(NOSE_CRUSH_M * MM_PER_M * worst)} mm something behind it breaks.")


def note(found: Sequence[TabCheck], layout: AircraftLayout, loads: NoseLoads, camera: Optional[PlacedComponent],
         free_m: float, unchecked: Sequence[str] = (), steering_clear: bool = False) -> str:
    worst, long_mm = max(found, key=lambda c: c.ratio), layout.pod.nose_length_m * MM_PER_M
    thrust = "full thrust, " if loads.motor else ""
    result = "every check passes" if tabs.passes(found) else "not every check passes"
    said = [_motor_words(loads), _leg_words(loads)]
    return (f"The nose: ahead of the firewall it is a cowl of soft foam, about {COWL_KG_M3:.0f} kg/m³, {long_mm:.0f} "
            "mm long, its outline an ellipse seen from the side and from above: at 2, 11, 26, 46 and 71 % of its "
            "length it is 21, 45, 67, 84 and 96 % as wide and high as the pod. A blunter one with an edge costs up "
            "to a fifth of the flight time. Lay the grain of the outer plies of the firewall and of CM-1 across the "
            f"pod and that of the cheeks and the box along it.{'.'.join(words for words in said if words)}."
            f"{_camera_words(camera, free_m)}{STEERING_CLEAR if steering_clear else ''} Checked at {thrust}the "
            "limit load factor, the nose wheel's loads, the "
            "nose slapping down and running in nose first, both at 2.1 m/s: "
            f"{result}, the worst at {worst.ratio:.2f} of its limit ({worst.name}, "
            f"{worst.case}).{_crush_words(found, loads)} "
            f"Not checked: {'; '.join(_not_checked(loads, unchecked))}")


def _packing_words(packing_m: float) -> str:
    """The stop's packing to the steering servo's body, where the pod is wider than the stop (review-17d I3)."""
    if packing_m <= nose.TRAY_SPARE_M:
        return ""
    return (f" The steering servo's stop: glue a packing strip {packing_m * 1e3:.1f} mm thick (veneer or card) on "
            f"{nose.STOP_LABELS[-1]}'s inner face, so that the servo's body bears on the stop.")


def _reach_words(found: Sequence[TabCheck]) -> str:
    """How the aft ear screw is reached, and by how much (review-17d I2, the controller's ruling (a)): a scallop in
    the nut strip cannot keep its web from the nuts, so the builder is told the figure and the driver it assumes."""
    aft = next((c for c in found if c.name == REACH_ROW.format("aft")), None)
    if aft is None:
        return ""
    return (" The steering servo's ears: the aft ear screw is reached through the hatch's aft end with a driver no "
            f"thicker than {DRIVER_M * 1e3:.0f} mm (what the kit assumes), aimed forward: it clears the nut strip by "
            f"{aft.load_n:.1f} mm.")


def _not_checked(loads: NoseLoads, unchecked: Sequence[str] = ()) -> tuple[str, ...]:
    """NOT_CHECKED, and first, where the motor's moments are not known, they and the rows they load (`unchecked`)."""
    if loads.motor is None or loads.motor.has_torque:
        return NOT_CHECKED
    rows = f": {', '.join(unchecked)}" if unchecked else ""
    return (f"{TORQUE_NOT_CHECKED}{rows}",) + NOT_CHECKED
