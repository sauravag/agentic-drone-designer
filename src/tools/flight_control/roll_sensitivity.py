"""The roll gain sensitivity: the roll-rate gains the app writes, flown on roll plants whose derivatives differ.

What it is: a SENSITIVITY of the roll gains to the two derivatives they rest on, the roll damping Cl_p (AVL's) and the
aileron power Cl_da (VSPAERO's, `aero_coefficients.CL_DELTA_A_BASIS`). The gains (at the shipped gain scale) are flown
on the gains' own plant (reported, not counted) and on three counted plants:
* AVL's own aileron power (17 % above VSPAERO's on the study's designs; the gap is unexplained);
* Cl_p CL_P_BAND (20 %) weaker and 20 % stronger than AVL's, a labelled stand-in (`roll_step.CL_P_BAND_BASIS`).
Each must meet the band: overshoot of the commanded roll rate at most MAX_OVERSHOOT (20 %, the limit the SITL test's
SRS doublet is held to) and 90 % of the commanded rate within ANGLE_TIME_CONSTANT_S (0.35 s). That rise time is a
stand-in: it is RLL2SRV_TCONST, the time constant of the angle loop this rate loop serves, not a sourced requirement.
A failure is a run warning, not a gate.

What it does NOT do: it is not an independent check of the derivatives. The plants share the inertia, the servo lag and
the loop with the gains' own model and differ only in Cl_da or Cl_p, so it cannot catch a wrong Cl_p (or a wrong
Cl_da): it shows only that the written gains still meet the band if either is off by the stated amount. Nor does it
say anything about the other axes or about the surface's limits. The step model is `roll_step`'s; the written
feed-forward is already cut for the weak-damping end (`roll_step.ff_factor`).
"""

import math
from typing import Final, Optional

from src.schemas.state import RollSensitivity, RollSensitivityPlant
from src.tools.flight_control.flight_model import FlightModel
from src.tools.flight_control.param_generator import AP_FULL_SCALE_DEG, ANGLE_TIME_CONSTANT_S, fixed_wing_gains
from src.tools.flight_control.roll_step import (CL_P_BAND, CL_P_BAND_BASIS, STEP_DURATION_S, RollGains,  # noqa: F401
                                                roll_rates, step_response)
from src.tools.flight_control.runtime import MAX_OVERSHOOT

OWN_PLANT: Final[str] = "the gains' own (AVL Cl_p, VSPAERO Cl_da; reference, not counted)"
AVL_AILERON_PLANT: Final[str] = "AVL's aileron power (AVL Cl_p and Cl_da)"
WEAK_DAMPING_PLANT: Final[str] = f"Cl_p {CL_P_BAND * 100:.0f} % weaker"
STRONG_DAMPING_PLANT: Final[str] = f"Cl_p {CL_P_BAND * 100:.0f} % stronger"


def _plant(name: str, model: FlightModel, gains: RollGains, cl_p: float, cl_delta_a: float,
           max_deflection_deg: float, counted: bool) -> RollSensitivityPlant:
    overshoot, rise = step_response(*roll_rates(model, cl_p, cl_delta_a), gains, max_deflection_deg,
                                    AP_FULL_SCALE_DEG)
    return RollSensitivityPlant(plant=name, cl_p=cl_p, cl_delta_a=cl_delta_a, overshoot=overshoot,
                                rise_s=rise if math.isfinite(rise) else STEP_DURATION_S,
                                passed=overshoot <= MAX_OVERSHOOT and rise <= ANGLE_TIME_CONSTANT_S, counted=counted)


def roll_gain_sensitivity(model: FlightModel, avl_cl_delta_a: Optional[float],
                          gain_scale: float) -> Optional[RollSensitivity]:
    """The sensitivity, or None when the model's roll damping is not AVL's (there is then no AVL aileron figure)."""
    if not model.aero.from_avl or avl_cl_delta_a is None:
        return None
    written = fixed_wing_gains(model, gain_scale)
    gains = RollGains(written["RLL_RATE_FF"], written["RLL_RATE_P"], written["RLL_RATE_I"])
    max_deg = math.degrees(next(c.max_deflection_rad for c in model.channels if c.surface == "aileron"))
    a = model.aero
    plants = (_plant(OWN_PLANT, model, gains, a.cl_p, a.cl_delta_a, max_deg, counted=False),
              _plant(AVL_AILERON_PLANT, model, gains, a.cl_p, avl_cl_delta_a, max_deg, counted=True),
              _plant(WEAK_DAMPING_PLANT, model, gains, a.cl_p * (1.0 - CL_P_BAND), a.cl_delta_a, max_deg,
                     counted=True),
              _plant(STRONG_DAMPING_PLANT, model, gains, a.cl_p * (1.0 + CL_P_BAND), a.cl_delta_a, max_deg,
                     counted=True))
    return RollSensitivity(plants=plants, passed=all(p.passed for p in plants if p.counted),
                           overshoot_limit=MAX_OVERSHOOT, rise_limit_s=ANGLE_TIME_CONSTANT_S)
