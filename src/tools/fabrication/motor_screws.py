"""Whether the builder can put in and turn the four screws that hold the motor in a blunt nose (SI, aircraft frame),
with the cowl off (review of the nose lane, I2, and the controller's rulings of 2026-12-29).

The screws go from behind MB-F, through it and MP-C, into the motor's back. Their heads stand in the pocket between
MB-F's back face and the firewall's front, between the box's two sides, which is open above and below. A hex key does
not fit there: its short arm (HEX_KEY_SHORT_ARM_M) is longer than the pocket is deep. So the screws have hexagon heads,
turned with an open-ended spanner that comes in square to them through the box's open top (the upper pair) or bottom
(the lower pair). The rows:
- the screw goes in along the pod in the pocket, head and all;
- the spanner's jaw sits on the head in the pocket, behind the washer;
- the spanner, as a strip SPANNER_JAW_M wide from the head out of the box, swings SWING_NEEDED_DEG clear of the box's
  sides and of the other heads. An open-ended spanner on a hexagon needs 60 degrees to take a new bite; turned over, a
  spanner whose jaws stand at 15 degrees takes one every 30.
The swing depends on the circle the motor's screws stand on, which its record does not carry: with no pattern known
the swing is worked out for each circle MP-C is slotted for and said in a note, as not checked; with a pattern known it
is a row that passes or fails."""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication.boom_parts import MOTOR_SLOT_ANGLES_DEG
from src.tools.fabrication.kit import BoughtPart
from src.tools.fabrication.nose_leg_strength import STEEL_KG_M3
from src.tools.fabrication.side_plate_tabs import TabCheck
from src.units import MM_PER_M

SCREW_HEAD_M: Final[float] = 0.0020  # ISO 4017 M3, k
SCREW_FLATS_M: Final[float] = 0.0055  # ISO 4017 M3, s
SCREW_CORNERS_M: Final[float] = 0.00601  # ISO 4017 M3, e
SCREW_BASIS: Final[str] = (
    "ISO 4017 M3 hexagon head screw, k 2.0, s 5.5, e 6.01 mm: the BOLTS library's ISO 4017 table "
    "(boltsparts.github.io/en/parts/standards/ISO4017.html), read 2026-12-29")
SCREW_LENGTH_M: Final[float] = 0.010
SCREW_LENGTH_BASIS: Final[str] = (
    "a stock length (ISO 4017 M3 x 10): through MB-F and MP-C (two 3 mm sheets) and the washer it goes 3.2 mm into the "
    "motor; how deep the motor's threads are is not known (not checked: the builder checks with the motor's own "
    "screws)")
WASHER_M: Final[float] = 0.009
WASHER_THICK_M: Final[float] = 0.0008
WASHER_HOLE_M: Final[float] = 0.0032
SCREWS: Final[int] = 4
WASHER_BASIS: Final[str] = (
    "ISO 7093-1 M3 washer, d1 3.2, d2 9, h 0.8 mm: Fabory 51531.030.001 (fabory.com, read 2026-12-29)")
SPANNER_JAW_M: Final[float] = 0.015  # b1, the jaw's width at its 5.5 mm end
SHANK_M: Final[float] = SPANNER_JAW_M
SHANK_BASIS: Final[str] = "taken as wide as the jaw: conservative, the shank's width was not read"
SPANNER_THICK_M: Final[float] = 0.004  # h, the jaw's height
SPANNER_ANGLE_DEG: Final[float] = 15.0
SPANNER_BASIS: Final[str] = (
    "Stahlwille 10 double open-ended spanner 5.5 x 7 mm (40035507; Hoffmann 610100 5,5X7): b1 15 mm, h 4 mm, jaws at "
    "15 degrees, 120 mm long, by the Hoffmann data sheet of 24.01.2025 (cdn.hoffmann-group.com, dsh_en-gb_55607.pdf), "
    "read 2026-12-29")
HEX_KEY_SHORT_ARM_M: Final[float] = 0.0205
HEX_KEY_BASIS: Final[str] = (
    "HOLEX L-key 2.5 mm to DIN 911 / ISO 2936, arms 58.5 x 20.5 mm (Hoffmann 626037 2,5, hoffmann-group.com, read "
    "2026-12-29): the key an M3 socket head takes")
SWING_NEEDED_DEG: Final[float] = 2.0 * SPANNER_ANGLE_DEG  # turned over at each bite
STEP_DEG: Final[float] = 0.5
CASE: Final[str] = "the motor screwed on, the cowl off"


@dataclass(frozen=True)
class Pocket:
    """Where the screws' heads stand: MB-F's back face to the firewall's front (x), between the box's sides' inner
    faces (|y| up to `inner_y_m`) over their height (|z| up to `half_z_m`), open above and below."""

    back_m: float
    front_m: float
    inner_y_m: float
    half_z_m: float

    @property
    def deep_m(self) -> float:
        return self.front_m - self.back_m


@dataclass(frozen=True)
class ScrewAccess:
    checks: tuple[TabCheck, ...]  # rows that pass or fail
    note: Optional[str]  # what is not checked, with the figures worked out


def heads(circle_m: float) -> list[tuple[float, float]]:
    """(y, z) of the four screws on a bolt circle `circle_m` across."""
    r = 0.5 * circle_m
    return [(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in MOTOR_SLOT_ANGLES_DEG]


def jaw_overlap_m(pocket: Pocket, circle_m: float) -> float:
    """How far the spanner's jaw on a head of `circle_m` reaches past the box's side; 0 or less when it does not."""
    return max(abs(y) for y, _ in heads(circle_m)) + 0.5 * SPANNER_JAW_M - pocket.inner_y_m


def _clear(pocket: Pocket, head: tuple[float, float], others: Sequence[tuple[float, float]], theta: float) -> bool:
    """The spanner on `head` at `theta` from straight out of the box (up for an upper head, down for a lower one, both
    taken as up): its jaw and its strip clear of the box's sides and of the other heads."""
    y, z, jaw, shank = head[0], abs(head[1]), 0.5 * SPANNER_JAW_M, 0.5 * SHANK_M
    out, corner = (math.sin(theta), math.cos(theta)), 0.5 * SCREW_CORNERS_M
    if out[1] <= 0.0 or abs(y) + jaw > pocket.inner_y_m:  # the jaw, round the head
        return False
    reach = (pocket.half_z_m - z) / out[1]  # along the shank to the box's top edge, past which nothing stands
    if abs(y + reach * out[0]) + shank / out[1] > pocket.inner_y_m:
        return False
    for oy, oz in others:
        dy, dz = oy - y, (oz if head[1] >= 0.0 else -oz) - z
        if math.hypot(dy, dz) < jaw + corner:
            return False
        along = min(max(dy * out[0] + dz * out[1], 0.0), reach)
        if math.hypot(dy - along * out[0], dz - along * out[1]) < shank + corner:
            return False
    return True


def swing_deg(pocket: Pocket, circle_m: float) -> float:
    """The widest arc, in degrees, the spanner swings on the worst of the four screws on a circle `circle_m` across."""
    four, arcs = heads(circle_m), []
    for k, head in enumerate(four):
        others = [h for j, h in enumerate(four) if j != k]
        best, run = 0.0, -STEP_DEG
        for n in range(int(180.0 / STEP_DEG) + 1):
            run = run + STEP_DEG if _clear(pocket, head, others, math.radians(-90.0 + n * STEP_DEG)) else -STEP_DEG
            best = max(best, run)
        arcs += [best]
    return min(arcs)


def _swing_words(pocket: Pocket, circle_m: float) -> str:
    arc, mm = swing_deg(pocket, circle_m), circle_m * MM_PER_M
    if arc >= SWING_NEEDED_DEG:
        return f"on a {mm:.0f} mm circle it swings {arc:.0f} degrees"
    over = jaw_overlap_m(pocket, circle_m) * MM_PER_M
    if over > 0.0:
        return f"on a {mm:.0f} mm circle it cannot turn them (its jaw meets the box's side by {over:.1f} mm)"
    return (f"on a {mm:.0f} mm circle it may not turn them (it swings {arc:.0f} of the {SWING_NEEDED_DEG:.0f} degrees "
            f"a bite needs with its handle {SHANK_BASIS})")


def screw_access(pocket: Pocket, slotted_m: Sequence[float], pattern_m: Optional[Sequence[float]]) -> ScrewAccess:
    """The rows; a ratio over 1 is a screw the builder cannot put in or turn. `pattern_m`: the circles the motor's
    screws stand on, None when its record does not say."""
    rows = [TabCheck("the motor's screws go in behind MB-F, head and all",
                     (SCREW_LENGTH_M + SCREW_HEAD_M) / pocket.deep_m, CASE, 0.0),
            TabCheck("the spanner's jaw on the motor's screw heads behind MB-F",
                     (WASHER_THICK_M + SPANNER_THICK_M) / pocket.deep_m, CASE, 0.0)]
    if pattern_m is not None:
        for circle in pattern_m:
            arc = swing_deg(pocket, circle)
            rows += [TabCheck(f"the spanner turns the motor's screws on their {circle * MM_PER_M:.0f} mm circle "
                              f"({arc:.0f} degrees of {SWING_NEEDED_DEG:.0f})",
                              SWING_NEEDED_DEG / arc if arc > 0.0 else math.inf, CASE, 0.0)]
        return ScrewAccess(tuple(rows), None)
    said = "; ".join(_swing_words(pocket, c) for c in slotted_m)
    stuck = any(swing_deg(pocket, c) < SWING_NEEDED_DEG for c in slotted_m)
    bench = (". A motor whose screws stand where the spanner may not turn them can still be screwed on MB-F on the "
             "bench, from behind, before the box goes into the firewall, but not changed afterwards without cutting "
             "the box" if stuck else "")
    # no full stop at the end: the build sheet puts one after every note (`kit_export`)
    note = ("The motor's mounting pattern is not in its record: measure it before building (not checked). A 5.5 mm "
            f"open-ended spanner with the cowl off reaches the screws' heads behind MB-F: {said}{bench}")
    return ScrewAccess(tuple(rows), note)


def motor_screws_part(motor: PlacedComponent, back_m: float) -> BoughtPart:
    """The four screws and washers, steel, on MB-F's back face at `back_m`; their mass from their sizes."""
    screw_m3 = 0.25 * math.pi * 0.003**2 * SCREW_LENGTH_M + 0.5 * math.sqrt(3.0) * SCREW_FLATS_M**2 * SCREW_HEAD_M
    washer_m3 = 0.25 * math.pi * (WASHER_M**2 - WASHER_HOLE_M**2) * WASHER_THICK_M
    deep = WASHER_THICK_M + SCREW_HEAD_M
    return BoughtPart("motor screws", SCREWS * STEEL_KG_M3 * (screw_m3 + washer_m3),
                      (back_m + 0.5 * deep, motor.center_m[1], motor.center_m[2]), (deep, WASHER_M, WASHER_M),
                      f"{SCREWS} M3 x {SCREW_LENGTH_M * MM_PER_M:.0f} hexagon head screws, ISO 4017, and {SCREWS} "
                      f"washers {WASHER_M * MM_PER_M:.0f} mm across, ISO 7093-1, for the motor; a 5.5 mm open-ended "
                      "spanner to turn them")
