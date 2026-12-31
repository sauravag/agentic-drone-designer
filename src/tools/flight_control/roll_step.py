"""The roll axis's rate step and the feed-forward it allows (Task 13p; the step was `roll_sensitivity`'s).

The model is the roll axis alone, linear: p' = L_p p + L_da d, the servo a first-order lag (SERVO_TIME_CONSTANT_S),
ArduPilot's rate controller as FF, P and I (its D, at most 0.005, and its filters and 50 Hz loop are left out), at the
cruise speed (speed scaler 1).

The feed-forward (`ff_factor`): the gain scale of the SITL retries moves P and I, never FF, and with less real roll
damping than the model's the FF (-L_p / L_da) over-drives the roll rate. So FF is the model's cut by the smallest of
the steps ROLL_FF_STEP down to ROLL_FF_FLOOR for which the plant with Cl_p CL_P_BAND weaker overshoots a rate step at
most MAX_OVERSHOOT (ruling of 2026-12-28, Task 13p). When no step down to the floor holds, the floor is written and the
roll gain sensitivity warns (`roll_sensitivity`). What is traded: a slower roll response on the model's own plant.
"""

import math
from dataclasses import dataclass
from typing import Final

from src.tools.flight_control.flight_model import SERVO_TIME_CONSTANT_S, FlightModel
from src.tools.flight_control.runtime import MAX_OVERSHOOT

STEP_DT_S: Final[float] = 1e-3
STEP_DURATION_S: Final[float] = 2.0
RISE_FRACTION: Final[float] = 0.9
COMMAND_DEG_S: Final[float] = 1.0  # the loop is linear: the response scales with the command
CL_P_BAND: Final[float] = 0.20
CL_P_BAND_BASIS: Final[str] = (
    "stand-in (ruling of 2026-12-28, Task 13p), +-20 % on AVL's Cl_p: AVL is inviscid; the section lift slope the app's "
    "airfoil model gives for the SD7037 spans about 0.97 to 1.2 x 2 pi between Reynolds 2.4e5 and 1.2e5; the wing's "
    "twist under load is not modelled; no source was found that sizes these. (The 30 % before it was the old "
    "strip-theory formula's error, which AVL replaced.)")
ROLL_FF_STEP: Final[float] = 0.05
ROLL_FF_FLOOR: Final[float] = 0.80
ROLL_FF_BASIS: Final[str] = (
    "ruling of 2026-12-28 (Task 13p): RLL_RATE_FF is the model's -L_p / L_da cut by the smallest step of 5 % (not "
    "below 0.80 of it) for which the roll plant with Cl_p 20 % weaker overshoots a rate step at most 20 %; P and I as "
    "the formula and the gain scale give them")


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


def aileron_throw_deg(model: FlightModel) -> float:
    return math.degrees(next(c.max_deflection_rad for c in model.channels if c.surface == "aileron"))


def step_response(l_p: float, l_da: float, gains: RollGains, max_deflection_deg: float,
                  full_scale_deg: float) -> tuple[float, float]:
    """(overshoot as a fraction of the command, time to 90 % of it in s) of a roll-rate step; `full_scale_deg`:
    ArduPilot's output for the full throw."""
    scale = max_deflection_deg / full_scale_deg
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


def weak_damping_overshoot(model: FlightModel, gains: RollGains, full_scale_deg: float) -> float:
    """The overshoot of a rate step on the plant with Cl_p CL_P_BAND weaker than the model's."""
    a = model.aero
    return step_response(*roll_rates(model, a.cl_p * (1.0 - CL_P_BAND), a.cl_delta_a), gains,
                         aileron_throw_deg(model), full_scale_deg)[0]


def ff_factors() -> list[float]:
    """1, then down by ROLL_FF_STEP to ROLL_FF_FLOOR."""
    steps = round((1.0 - ROLL_FF_FLOOR) / ROLL_FF_STEP)
    return [round(1.0 - k * ROLL_FF_STEP, 6) for k in range(steps + 1)]


def ff_factor(model: FlightModel, gains: RollGains, full_scale_deg: float) -> float:
    """The largest of `ff_factors` whose cut FF keeps the weak-damping plant's overshoot within MAX_OVERSHOOT; the
    floor when none does. 1 when the model's roll damping is not AVL's (the band is AVL's)."""
    if not model.aero.from_avl:
        return 1.0
    factors = ff_factors()
    for factor in factors:
        cut = RollGains(gains.ff * factor, gains.p, gains.i)
        if weak_damping_overshoot(model, cut, full_scale_deg) <= MAX_OVERSHOOT:
            return factor
    return factors[-1]
