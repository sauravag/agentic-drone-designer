"""Whether the motor in a blunt nose stands in its cowl (SI, aircraft frame), as the build sheet builds it
(`nose_checks._motor_words`): the cowl opens where its outline is COWL_FRONT_M high each side of the axis
(`components.cowl_opening_m`); the motor's front stands MOTOR_AHEAD_M ahead of that, so that its spinner goes on with
the cowl's outline; behind the opening the motor runs in a bore with RING_M of air round it, cut in the foam, which
has to lie inside the cowl's outline. Task 17b, fault (k): a motor longer than the nose's room ahead of its box stood
further out and no check saw it."""

from typing import Final, Sequence

from src.tools.aero_cad.components import MOTOR_AHEAD_M, PROPELLER_HUB_M, cowl_opening_m
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import CRUISE_MOTOR_NAME
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication.nose_extras import RING_M
from src.tools.fabrication.tubes import FIT_EPS_M
from src.units import MM_PER_M

LOOKS: Final[int] = 60  # stations along the motor behind the cowl's opening


def _ahead_fault(motor: PlacedComponent, opening_m: float) -> list[str]:
    out_m = opening_m - MOTOR_AHEAD_M - motor.x_min
    if out_m <= FIT_EPS_M:
        return []
    return [f"the motor stands {out_m * MM_PER_M:.1f} mm further out of the cowl than the "
            f"{MOTOR_AHEAD_M * MM_PER_M:.0f} mm that let its spinner go on with the cowl's outline: its front is "
            f"{motor.x_min * MM_PER_M:.1f} mm behind the pod's front, the propeller's hub "
            f"{(motor.x_min - PROPELLER_HUB_M) * MM_PER_M:.1f} mm, and the cowl opens at {opening_m * MM_PER_M:.1f} mm"]


def _outline_fault(motor: PlacedComponent, layout: AircraftLayout, opening_m: float) -> list[str]:
    start, need = max(opening_m, motor.x_min), 0.5 * motor.size_m[1] + RING_M
    if motor.x_max <= start:
        return []
    stations = [start + (motor.x_max - start) * k / LOOKS for k in range(LOOKS + 1)]
    short_m, at_m = max((need - min(s.half_width_m, s.half_height_m), x)
                        for x, s in ((x, layout.pod.section_at(x)) for x in stations))
    if short_m <= FIT_EPS_M:
        return []
    return [f"the motor, {motor.size_m[1] * MM_PER_M:.0f} mm across with {RING_M * MM_PER_M:.0f} mm of air round it, "
            f"stands {short_m * MM_PER_M:.1f} mm outside the cowl's outline {at_m * MM_PER_M:.0f} mm behind the "
            "pod's front"]


def cowl_faults(layout: AircraftLayout, components: Sequence[PlacedComponent]) -> tuple[str, ...]:
    """What keeps the motor from standing in its cowl, in words; none without a motor in a blunt nose."""
    motor = next((c for c in components if c.name == CRUISE_MOTOR_NAME), None)
    if motor is None or not layout.pod.has_blunt_nose or layout.propeller.is_pusher:
        return ()
    opening = cowl_opening_m(layout.pod)
    return (*_ahead_fault(motor, opening), *_outline_fault(motor, layout, opening))
