"""The aileron's load case on the wing's torsion (Task 13k fix round 2).

CS-VLA Amdt 1 455(a)(2) asks for the aileron's loads at a sudden full throw at V_A and at the throw that rolls a third
as fast at V_D (AILERON_LOAD_BASIS). The aileron adds its hinge-line pitching moment, q c^2 |Cm_delta| delta_max per
unit span over the aileron, to the wing's flight torque (R30), at the larger of the flight pressure (the full throw)
and q_D / 3 (a third of the throw at V_D, a third of the roll rate on the linear flap theory): the tail's rule
(`manoeuvre_speed.control_q_pa`). Cm_delta is the one the EPP foam check already took (`foam_checks`): thin-airfoil
flap theory on the aileron chord (`wing_stiffness.flap_derivatives`) at the flight model's surface limit."""

from typing import Final, Optional

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AILERON_CHORD_FRACTION, AILERON_ETA
from src.tools.fabrication.manoeuvre_speed import AileronLoad, control_q_from_flight, control_q_pa
from src.tools.fabrication.wing_stiffness import SECTION_LIFT_SLOPE_PER_RAD, flap_derivatives
from src.tools.flight_control.control_channels import AILERON_MAX_RAD

AILERON_CM_DELTA: Final[float] = flap_derivatives(AILERON_CHORD_FRACTION, SECTION_LIFT_SLOPE_PER_RAD)[1]
AILERON_MOMENT_COEFFICIENT: Final[float] = abs(AILERON_CM_DELTA) * AILERON_MAX_RAD
AILERON_LOAD_BASIS: Final[str] = (
    "EASA CS-VLA Amdt 1 (Nov 2018) 455 (ailerons), read from the gust investigation's download on 2026-12-28 (p. 57): "
    "'(a) The ailerons must be designed for the loads to which they are subjected ... (2) By the following deflections "
    "(except as limited by pilot effort), during unsymmetrical flight conditions; and (i) Sudden maximum displacement "
    "of the aileron control at VA. ... (iii) Sufficient deflection at VD to produce a rate of roll not less than "
    "one-third of that obtained in subparagraph (a)(2)(i) of this paragraph.' (ii), at V_C, is moot while V_A = V_C. "
    "Applied as the aileron's hinge-line pitching moment q c^2 |Cm_delta| delta_max over its span (AILERON_ETA) in the "
    "wing's flight torque: thin-airfoil Cm_delta on the aileron chord (the EPP foam check's own), the flight model's "
    "20-degree limit; at the larger of the flight pressure (the full throw at V_A, or the faster loiter, never above "
    "V_D) and q_D / 3 (one-third of the roll rate at V_D, a third of the throw on the linear flap theory: an estimate, "
    "as the tail's V_D case). The rolling lift itself is not added to the bending (the symmetric cases bound it).")


def wing_aileron_load_from_q(semi_span_m: float, flight_q_pa: float, v_cruise_ms: Optional[float]) -> AileronLoad:
    """The aileron's load on a wing whose flight pressure is known (`control_q_from_flight`)."""
    return AileronLoad(control_q_from_flight(flight_q_pa, v_cruise_ms), AILERON_ETA[0] * semi_span_m,
                       AILERON_ETA[1] * semi_span_m, AILERON_MOMENT_COEFFICIENT)


def wing_aileron_load(semi_span_m: float, v_stall_ms: float, v_loiter_ms: float, settings: FabricationSettings,
                      v_cruise_ms: Optional[float]) -> AileronLoad:
    """The aileron's load on a wing from the design's speeds (`control_q_pa`)."""
    return AileronLoad(control_q_pa(v_stall_ms, v_loiter_ms, settings, v_cruise_ms), AILERON_ETA[0] * semi_span_m,
                       AILERON_ETA[1] * semi_span_m, AILERON_MOMENT_COEFFICIENT)
