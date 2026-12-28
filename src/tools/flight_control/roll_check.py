"""The roll cross-check: the tuned roll-rate loop flown on a plant whose aileron power comes from the OTHER source.

Why: the SITL flight flies the very derivatives the gains were computed from, so it cannot catch a wrong one. The roll
gains rest on two derivatives, the roll damping Cl_p (AVL's) and the aileron power Cl_da (VSPAERO's, `aero_coefficients.
CL_DELTA_A_BASIS`). Cl_da has an independent second figure, AVL's own (17 % higher on the study's designs), so the
check flies the gains the app writes (at the shipped gain scale) against the all-AVL roll plant (AVL's Cl_p and Cl_da)
and asks for the band the rate loop must meet:
* overshoot of the commanded roll rate at most MAX_OVERSHOOT (20 %, the SITL doublet's own limit);
* 90 % of the commanded rate within ANGLE_TIME_CONSTANT_S (0.35 s, RLL2SRV_TCONST): the rate loop must be faster than
  the angle loop it serves.
A failure is a run warning, not a gate. The strip-theory Cl_p plant (the app's old roll damping, 29-31 % too strong by
the AVL study) is flown too and reported as a sensitivity only: it is the figure AVL replaced, so it is not counted.

What it proves: that the roll loop stays in the band if the true aileron power is AVL's rather than VSPAERO's. What it
does not prove: that either figure is right (the real airframe is neither), anything about Cl_p beyond the reported
sensitivity, the other axes, or behaviour at the surface's limits. The model is the roll axis alone, linear: p' = L_p p
+ L_da d, the servo a first-order lag (SERVO_TIME_CONSTANT_S), ArduPilot's rate controller as FF, P and I (its D, at
most 0.005, and its filters and 50 Hz loop are left out), at the cruise speed (speed scaler 1).
"""

import math
from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.state import AeroStabilityOutput, RollCrossCheck, RollCrossPlant, SizingOutput
from src.tools.flight_control.aero_coefficients import formula_terms
from src.tools.flight_control.flight_model import SERVO_TIME_CONSTANT_S, FlightModel
from src.tools.flight_control.param_generator import AP_FULL_SCALE_DEG, ANGLE_TIME_CONSTANT_S, fixed_wing_gains
from src.tools.flight_control.runtime import MAX_OVERSHOOT

STEP_DT_S: Final[float] = 1e-3
STEP_DURATION_S: Final[float] = 2.0
RISE_FRACTION: Final[float] = 0.9
COMMAND_DEG_S: Final[float] = 1.0  # the loop is linear: the response scales with the command
OWN_PLANT: Final[str] = "the gains' own (AVL Cl_p, VSPAERO Cl_da)"
AVL_PLANT: Final[str] = "all AVL (AVL Cl_p and Cl_da)"
STRIP_PLANT: Final[str] = "strip-theory Cl_p (sensitivity, not counted)"


@dataclass(frozen=True)
class RollGains:
    ff: float
    p: float
    i: float


def roll_rates(model: FlightModel, cl_p: float, cl_delta_a: float) -> tuple[float, float]:
    """(L_p 1/s, L_da 1/s^2 per rad) at the cruise speed, as `param_generator.fixed_wing_gains` forms them."""
    v = model.v_cruise_ms
    qs = model.dynamic_pressure(v) * model.wing_area_m2
    b = model.wingspan_m
    return qs * b**2 * cl_p / (2 * v * model.ixx_kgm2), qs * b * cl_delta_a / model.ixx_kgm2


def step_response(l_p: float, l_da: float, gains: RollGains, max_deflection_deg: float) -> tuple[float, float]:
    """(overshoot as a fraction of the command, time to 90 % of it in s) of a roll-rate step."""
    scale = max_deflection_deg / AP_FULL_SCALE_DEG  # ArduPilot's +-45 output is the full throw
    p = deflection = integral = 0.0
    peak, rise = 0.0, math.inf
    for n in range(round(STEP_DURATION_S / STEP_DT_S)):
        error = COMMAND_DEG_S - p
        integral += error * STEP_DT_S
        demand = math.radians(scale * (gains.ff * COMMAND_DEG_S + gains.p * error + gains.i * integral))
        deflection += (demand - deflection) * STEP_DT_S / SERVO_TIME_CONSTANT_S
        p += (l_p * p + l_da * math.degrees(deflection)) * STEP_DT_S
        peak = max(peak, p)
        if rise == math.inf and p >= RISE_FRACTION * COMMAND_DEG_S:
            rise = (n + 1) * STEP_DT_S
    return max(peak / COMMAND_DEG_S - 1.0, 0.0), rise


def _plant(name: str, model: FlightModel, gains: RollGains, cl_p: float, cl_delta_a: float,
           max_deflection_deg: float, counted: bool) -> RollCrossPlant:
    overshoot, rise = step_response(*roll_rates(model, cl_p, cl_delta_a), gains, max_deflection_deg)
    return RollCrossPlant(plant=name, cl_p=cl_p, cl_delta_a=cl_delta_a, overshoot=overshoot,
                          rise_s=rise if math.isfinite(rise) else STEP_DURATION_S,
                          passed=overshoot <= MAX_OVERSHOOT and rise <= ANGLE_TIME_CONSTANT_S, counted=counted)


def roll_cross_check(model: FlightModel, sizing: SizingOutput, aero: AeroStabilityOutput,
                     avl_cl_delta_a: Optional[float], gain_scale: float) -> Optional[RollCrossCheck]:
    """The check, or None when the model's roll damping is not AVL's (there is then no independent figure)."""
    if not model.aero.from_avl or avl_cl_delta_a is None:
        return None
    written = fixed_wing_gains(model, gain_scale)
    gains = RollGains(written["RLL_RATE_FF"], written["RLL_RATE_P"], written["RLL_RATE_I"])
    max_deg = math.degrees(next(c.max_deflection_rad for c in model.channels if c.surface == "aileron"))
    a = model.aero
    strip = formula_terms(sizing, aero, model.cruise_lift_coefficient(model.v_cruise_ms))["cl_p"]
    plants = (_plant(OWN_PLANT, model, gains, a.cl_p, a.cl_delta_a, max_deg, counted=False),
              _plant(AVL_PLANT, model, gains, a.cl_p, avl_cl_delta_a, max_deg, counted=True),
              _plant(STRIP_PLANT, model, gains, strip, a.cl_delta_a, max_deg, counted=False))
    return RollCrossCheck(plants=plants, passed=all(p.passed for p in plants if p.counted),
                          overshoot_limit=MAX_OVERSHOOT, rise_limit_s=ANGLE_TIME_CONSTANT_S)
