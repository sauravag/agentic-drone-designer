"""Whether the motor in a blunt nose stands in its cowl (SI, aircraft frame), as the build sheet builds it
(`nose_checks._motor_words`). The cowl opens where its outline is COWL_FRONT_M from the axis on its smaller side
(`components.cowl_opening_m`), and the motor's front is drawn MOTOR_AHEAD_M ahead of that, where the spinner goes on
with the cowl's outline.

Refused (`CowlFit.faults`), each a fit the builder cannot make:
- behind the opening, the motor across the pod (a round one as a circle, any other as its box), at its own place,
  with RING_M of air and COWL_LIP_M of foam round
  it, outside the cowl's section at any station;
- the motor running into its plate MP-C, its box MB-* or the firewall FW-*;
- every other part placed ahead of the firewall (the speed controller; task 17d, which found it 2 mm out of the cowl
  and nothing looking): ahead of the opening, outside the section with COWL_LIP_M of foam round its box, or running
  into the nose's parts;
- the motor's front, where the spinner's back face stands, behind the cowl's front: the spinner turns against the foam;
- the motor's front ahead of the pod's own front (x = 0): outside the aircraft's nose altogether;
- the motor's back, where MP-C stands, ahead of the opening: its plate and box would stand outside the cowl.
Said, not refused (`CowlFit.note`): the motor's front further ahead of the opening than MOTOR_AHEAD_M, with the figure.
Ahead of the opening the cowl is cut away, so no section of foam bounds the motor there: only the pod's front and that
stated excess apply (the controller's ruling of 2026-12-29). Task 17b, fault (k), and its review (I1, M9)."""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.tools.aero_cad.components import COWL_LIP_M, MOTOR_AHEAD_M, cowl_opening_m
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import CRUISE_MOTOR_NAME, WORDS
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication.kit import KitPart, part_solid
from src.tools.fabrication.nose_extras import RING_M
from src.tools.fabrication.tubes import FIT_EPS_M
from src.tools.sizing.pod_shape import PodSection
from src.units import MM_PER_M

LOOKS: Final[int] = 60  # stations along the motor behind the cowl's opening
NEIGHBOURS: Final[tuple[str, ...]] = ("MP-C", "MB-", "NV-", "FW-")  # what stands behind the motor, by label
OVERLAP_M3: Final[float] = 1e-10  # touching faces are no overlap


def _pod_front_fault(motor: PlacedComponent) -> list[str]:
    """Ahead of the pod's front (x = 0) the motor is outside the aircraft's nose altogether: a fact, not a tolerance."""
    if motor.x_min >= -FIT_EPS_M:
        return []
    return [f"the motor stands {-motor.x_min * MM_PER_M:.1f} mm ahead of the pod's front, outside the nose altogether"]


def _behind_fault(motor: PlacedComponent, opening_m: float) -> list[str]:
    """The spinner's back face stands on the motor's front; behind the cowl's front it turns against the foam."""
    in_m = motor.x_min - opening_m
    if in_m <= FIT_EPS_M:
        return []
    return [f"the motor's front, where the spinner's back face stands, is {in_m * MM_PER_M:.1f} mm behind the cowl's "
            f"front ({opening_m * MM_PER_M:.1f} mm behind the pod's front): the spinner would turn against the foam"]


def ahead_note(motor: PlacedComponent, opening_m: float) -> Optional[str]:
    """How much further ahead of the cowl's opening than MOTOR_AHEAD_M the motor's front stands: a wider gap behind the
    spinner, not a fault (the controller's ruling of 2026-12-29: inform, with the figure)."""
    out_m = opening_m - MOTOR_AHEAD_M - motor.x_min
    if out_m <= FIT_EPS_M:
        return None
    return (f"The motor's front stands {out_m * MM_PER_M:.2f} mm further ahead of the cowl's opening than the "
            f"{MOTOR_AHEAD_M * MM_PER_M:.0f} mm the spinner is drawn for: the gap between the spinner and the cowl is "
            f"that much wider. Nothing to do; to close it, trim the cowl's front back by {out_m * MM_PER_M:.2f} mm")


def _holds(section: PodSection, y: float, z: float, half_y: float, half_z: float) -> bool:
    """A round motor (as wide as high) with its air and lip as a circle; any other as its box (`holds_box`). A circle of
    radius r lies in a rounded section when its centre is r inside the straight sides and, in a corner whose radius is
    at least r, within that radius less r of the corner's centre."""
    if abs(half_y - half_z) > FIT_EPS_M:
        return section.holds_box(y, z, half_y, half_z, FIT_EPS_M)
    r, big = half_y, section.corner_radius_m
    across, up = abs(y) + r - section.half_width_m, abs(z) + r - section.half_height_m
    if across > FIT_EPS_M or up > FIT_EPS_M:
        return False
    if big < r:  # the corner is tighter than the circle: the straight sides bound it
        return True
    past_y, past_z = abs(y) - (section.half_width_m - big), abs(z) - (section.half_height_m - big)
    return past_y <= 0.0 or past_z <= 0.0 or math.hypot(past_y, past_z) + r <= big + FIT_EPS_M


def _back_ahead_fault(motor: PlacedComponent, opening_m: float) -> list[str]:
    """The motor's back stands on MP-C, in the cowl: ahead of the opening the plate and its box would stand outside."""
    ahead_m = opening_m - motor.x_max
    if ahead_m <= FIT_EPS_M:
        return []
    return [f"the motor's back, where its plate MP-C stands, is {ahead_m * MM_PER_M:.1f} mm ahead of the cowl's "
            "opening: its plate and its box would stand outside the cowl"]


def _outline_fault(motor: PlacedComponent, layout: AircraftLayout, opening_m: float, air_m: float = RING_M,
                   name: str = "motor") -> list[str]:
    """The part's box across the pod, with its air (the motor's, RING_M) and the foam's lip round it, inside the section
    at its own place."""
    start, end = max(opening_m, motor.x_min), min(motor.x_max, layout.pod.nose_length_m)
    if end <= start:
        return []
    (_, y, z), (_, wide, high) = motor.center_m, motor.size_m
    half_y, half_z = 0.5 * wide + air_m + COWL_LIP_M, 0.5 * high + air_m + COWL_LIP_M
    for x in (start + (end - start) * k / LOOKS for k in range(LOOKS + 1)):
        section = layout.pod.section_at(x)
        if _holds(section, y, z, half_y, half_z):
            continue
        out_m = max(abs(y) + half_y - section.half_width_m, abs(z) + half_z - section.half_height_m)
        how = f"by {out_m * MM_PER_M:.1f} mm" if out_m > 0.0 else "in its rounded corner"
        air = f"{air_m * MM_PER_M:.0f} mm of air and " if air_m > 0.0 else ""
        return [f"the {name}, {wide * MM_PER_M:.0f} x {high * MM_PER_M:.0f} mm across at {y * MM_PER_M:.0f} mm "
                f"beside and {z * MM_PER_M:.0f} mm above the pod's axis, with {air}"
                f"{COWL_LIP_M * MM_PER_M:.0f} mm of foam round it, stands outside the cowl's outline {how}, "
                f"{x * MM_PER_M:.0f} mm behind the pod's front"]
    return []


def _parts_fault(motor: PlacedComponent, parts: Sequence[KitPart], settings: FabricationSettings,
                 name: str = "motor") -> list[str]:
    solid, said = motor.solid(), []
    for part in (p for p in parts if p.label.startswith(NEIGHBOURS)):
        common = solid & part_solid(part, settings)
        if common.volume > OVERLAP_M3:
            said += [f"the {name} runs {common.bounding_box().size.X * MM_PER_M:.1f} mm into {part.label}"]
    return said


def _fitting_faults(components: Sequence[PlacedComponent], layout: AircraftLayout, opening_m: float,
                    parts: Sequence[KitPart], settings: FabricationSettings) -> list[str]:
    """Every other part placed in the cowl (task 17d: the speed controller stood out of it, and nothing looked): ahead
    of the firewall, behind the cowl's opening, its box with the foam's lip round it inside the outline, clear of the
    nose's parts."""
    said = []
    for c in components:
        if c.name == CRUISE_MOTOR_NAME or c.x_min >= layout.pod.nose_length_m - FIT_EPS_M:
            continue
        name = WORDS.get(c.name, c.name)
        if c.x_min < opening_m - FIT_EPS_M:
            said += [f"the {name} reaches {(opening_m - c.x_min) * MM_PER_M:.1f} mm ahead of the cowl's opening"]
        said += [*_outline_fault(c, layout, opening_m, 0.0, name), *_parts_fault(c, parts, settings, name)]
    return said


@dataclass(frozen=True)
class CowlFit:
    faults: tuple[str, ...]  # the motor does not fit its cowl or runs into its box: the kit is refused
    note: Optional[str]  # the gap behind the spinner wider than drawn: said, not refused


def cowl_fit(layout: AircraftLayout, components: Sequence[PlacedComponent], parts: Sequence[KitPart] = (),
             settings: FabricationSettings = DEFAULT_FABRICATION) -> CowlFit:
    """Whether the motor, and everything else placed in the cowl, fits it; nothing to say on any other nose. `parts`:
    the kit's, which they must not run into."""
    motor = next((c for c in components if c.name == CRUISE_MOTOR_NAME), None)
    if not layout.pod.has_blunt_nose:
        return CowlFit((), None)
    opening = cowl_opening_m(layout.pod)
    others = _fitting_faults(components, layout, opening, parts, settings)
    if motor is None or layout.propeller.is_pusher:
        return CowlFit(tuple(others), None)
    faults = (*_pod_front_fault(motor), *_back_ahead_fault(motor, opening), *_behind_fault(motor, opening),
              *_outline_fault(motor, layout, opening),
              *_parts_fault(motor, parts, settings), *others)
    return CowlFit(faults, ahead_note(motor, opening))
