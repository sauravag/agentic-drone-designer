"""The stability section's computed notes from the AVL run: pitch trim travel and the natural motions (inform only).

Neither is a gate (user ruling: minor issues inform, they do not drive the design), except that a pitch trim needing
more travel than a full pitch command gives is a real fault, which `AvlResult.trim_shortfall` names and the kit's
readiness refuses (`kit_readiness`).

* Trim travel: AVL's trims of the lifting surfaces with the app's handbook pod moment added (`avl.run`), at cruise,
  1.1 V_S and CL_max, as degrees and as a share of what a full pitch command moves the surface (a V-tail's through
  ArduPilot's mixer). AVL's surfaces-only figure is given beside it: the pod is the uncertain term.
* Natural motions: the AVL study's level-flight linear model (`avl.modes`; it reproduced AVL's own MODE within
  0-1.5 % on AVL's trim) on the flight model's derivatives, the rate and cross terms AVL's at that point, the static
  ones VSPAERO's with the handbook pod (Cl_beta and Cn_beta turned to body axes at the point's trim alpha), the
  model's reference chord (the MAC), AVL's apparent air mass, and the thrust changing with speed at the cruise
  propulsor's own slope at the trim throttle (`thrust_slope_n_per_ms`); at cruise and at 1.1 V_S in level powered
  flight.
  Each motion is set beside the MIL-F-8785C Class I level it falls in (`MIL_BASIS`).
"""

import math
from dataclasses import dataclass, replace
from typing import Final, Optional

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.avl import AvlPoint, AvlResult
from src.schemas.components import SelectedBOM
from src.schemas.state import AeroStabilityOutput, CADArtifacts, RollSensitivity, SizingOutput
from src.tools.flight_control.roll_step import ROLL_FF_BASIS
from src.tools.aero_cad.stability import cruise_lift_coefficient
from src.tools.avl.modes import (LinearAirframe, Mode, NaturalMotions, body_inertia, natural_motions,
                                 trim_thrust_n)
from src.tools.flight_control.aero_coefficients import (AeroCoefficients, aero_coefficients, body_beta_terms,
                                                        reference_chord_m)
from src.tools.flight_control.flight_model import cruise_propulsor
from src.tools.propulsion.propulsor import Propulsor
from src.tools.sizing.aero_model import air_properties, speed_of_sound_ms
from src.units import G0

MIL_BASIS: Final[str] = (
    "MIL-F-8785C, Flying Qualities of Piloted Airplanes (5 Nov 1980), Class I: 3.2.1.2 phugoid (Level 1 damping at "
    "least 0.04, Level 2 at least 0, Level 3 time to double at least 55 s); Table IV short-period damping "
    "(Categories A and C 0.35-1.30 / 0.25-2.00 / 0.15; B 0.30-2.00 / 0.20-2.00 / 0.15; frequency limits, figures 1-3, not checked); "
    "Table VI Dutch roll (A: damping 0.19, damping x frequency 0.35, frequency 1.0 rad/s; B: 0.08, 0.15, 0.4; C: 0.08, "
    "0.15, 1.0; Level 2: 0.02, 0.05, 0.4; Level 3: 0, -, 0.4); Table VII roll time constant (A and C 1.0 / 1.4 s; B "
    "1.4 / 3.0 s; Level 3 10 s); Table VIII spiral, least time to double (A and C 12 / 8 / 4 s, B 20 / 8 / 4 s). Read "
    "from the specification's text and Table VIII's image by the AVL study (2026-12-28) and again for this task")
PILOTED_NOTE: Final[str] = (
    "MIL-F-8785C is written for piloted aircraft; ArduPilot holds the wings level and the pitch in its stabilised "
    "modes, so these levels describe the bare airframe, not a requirement")
FAST_SPIRAL_S: Final[float] = 4.0  # MIL-F-8785C Table VIII Level 3 least time to double
FAST_SPIRAL_NOTE: Final[str] = (
    "Near stall the bare airframe drops a wing quickly: with ArduPilot's stabilisation on this is easily held, but in "
    "MANUAL, after a stabilisation failure and in the first moments of a hand launch the bank doubles in {t:.1f} s. "
    "Launch and fly slowly only with stabilisation on, and recover a wing drop with the ailerons at once")
CATEGORY: Final[dict[str, str]] = {"cruise": "B", "near_stall": "C"}  # cruise; launch and approach
POINT_TITLE: Final[dict[str, str]] = {"cruise": "cruise", "near_stall": "1.1 V_S", "stall": "CL_max"}
SHORT_PERIOD: Final[dict[str, tuple[tuple[float, float], ...]]] = {
    "A": ((0.35, 1.30), (0.25, 2.00), (0.15, math.inf)), "B": ((0.30, 2.00), (0.20, 2.00), (0.15, math.inf)),
    "C": ((0.35, 1.30), (0.25, 2.00), (0.15, math.inf))}
DUTCH_ROLL: Final[dict[str, tuple[tuple[float, float, float], ...]]] = {  # (damping, damping x wn, wn) per level
    "A": ((0.19, 0.35, 1.0), (0.02, 0.05, 0.4), (0.0, 0.0, 0.4)),
    "B": ((0.08, 0.15, 0.4), (0.02, 0.05, 0.4), (0.0, 0.0, 0.4)),
    "C": ((0.08, 0.15, 1.0), (0.02, 0.05, 0.4), (0.0, 0.0, 0.4))}
ROLL_TAU_S: Final[dict[str, tuple[float, float, float]]] = {"A": (1.0, 1.4, 10.0), "B": (1.4, 3.0, 10.0),
                                                           "C": (1.0, 1.4, 10.0)}
SPIRAL_T2_S: Final[dict[str, tuple[float, float, float]]] = {"A": (12.0, 8.0, 4.0), "B": (20.0, 8.0, 4.0),
                                                            "C": (12.0, 8.0, 4.0)}
PHUGOID_DAMPING: Final[tuple[float, float]] = (0.04, 0.0)
PHUGOID_LEVEL3_T2_S: Final[float] = 55.0
FLIGHT_MODEL_ALTITUDE_M: Final[float] = 0.0  # the flight model's air (`flight_model.SITL_ALTITUDE_M`)
THRUST_SLOPE_STEP_MS: Final[float] = 0.5  # the airspeed step of the thrust's central difference
THROTTLE_BISECTIONS: Final[int] = 60  # the trim throttle to well below a micro-newton of thrust
WORSE: Final[str] = "worse than Level 3"


@dataclass(frozen=True)
class PointMotions:
    point: AvlPoint
    category: str
    motions: NaturalMotions


def _level(passes: tuple[bool, ...]) -> str:
    return next((f"Level {i}" for i, ok in enumerate(passes, start=1) if ok), WORSE)


def short_period_level(mode: Mode, category: str) -> str:
    return _level(tuple(lo <= mode.zeta <= hi for lo, hi in SHORT_PERIOD[category]))


def dutch_roll_level(mode: Mode, category: str) -> str:
    """The governing damping is the larger of the damping and (damping x wn) / wn minimums (Table VI's note)."""
    return _level(tuple(mode.zeta >= max(z, zw / mode.wn) and mode.wn >= w for z, zw, w in DUTCH_ROLL[category]))


def roll_level(mode: Mode, category: str) -> str:
    tau = -1.0 / mode.re if mode.re < 0 else math.inf
    return _level(tuple(tau <= limit for limit in ROLL_TAU_S[category]))


def spiral_level(mode: Mode, category: str) -> str:
    if mode.re <= 0:
        return "Level 1"
    return _level(tuple(mode.time_to_double_or_halve_s >= t for t in SPIRAL_T2_S[category]))


def phugoid_level(mode: Mode) -> str:
    level1, level2 = PHUGOID_DAMPING
    if mode.zeta >= level1:
        return "Level 1"
    if mode.zeta >= level2:
        return "Level 2"
    return "Level 3" if mode.time_to_double_or_halve_s >= PHUGOID_LEVEL3_T2_S else WORSE


def linear_airframe(cad: CADArtifacts, avl: AvlResult, coefficients: AeroCoefficients, point: AvlPoint,
                    sizing: SizingOutput, aero: AeroStabilityOutput, rho: float) -> LinearAirframe:
    """The airframe at `point`, its thrust held constant (`with_thrust_slope` adds the propulsor's slope)."""
    apparent = avl.apparent_mass
    cl_beta, cn_beta = body_beta_terms(aero, math.radians(point.alpha_deg))
    d = {"CLa": coefficients.cl_alpha, "CLq": point.cl_q, "CD0": coefficients.cd0, "CYb": point.cy_beta,
         "CYp": point.cy_p, "CYr": point.cy_r, "Clb": cl_beta, "Clp": point.cl_p, "Clr": point.cl_r,
         "Cma": coefficients.cm_alpha, "Cmq": point.cm_q, "Cnb": cn_beta, "Cnp": point.cn_p, "Cnr": point.cn_r}
    inertia = body_inertia(cad.ixx_kgm2 + apparent.ixx, cad.iyy_kgm2 + apparent.iyy, cad.izz_kgm2 + apparent.izz,
                           cad.ixz_kgm2 + apparent.ixz)
    return LinearAirframe(mass_kg=cad.as_built_mass_kg, inertia=inertia, rho=rho, s=sizing.wing_area_m2,
                          b=sizing.wingspan_m, c=reference_chord_m(sizing), g=G0, speed=point.speed_ms,
                          alpha0=math.radians(point.alpha_deg), d=d, k_induced=coefficients.k_induced,
                          added_mass=(apparent.mxx, apparent.myy, apparent.mzz))


def thrust_slope_n_per_ms(propulsor: Propulsor, thrust_n: float, speed_ms: float) -> float:
    """dT/dV (N per m/s) of `propulsor` at the throttle that gives `thrust_n` at `speed_ms` (full throttle when it
    cannot), by a central difference of THRUST_SLOPE_STEP_MS, in the flight model's air."""
    rho, mu = air_properties(FLIGHT_MODEL_ALTITUDE_M)
    sound = speed_of_sound_ms(FLIGHT_MODEL_ALTITUDE_M)

    def thrust(throttle: float, speed: float) -> float:
        return propulsor.thrust_n(throttle, speed, rho, mu, sound)

    lo, hi = 0.0, 1.0
    for _ in range(THROTTLE_BISECTIONS):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if thrust(mid, speed_ms) < thrust_n else (lo, mid)
    step = THRUST_SLOPE_STEP_MS
    return (thrust(hi, speed_ms + step) - thrust(hi, speed_ms - step)) / (2.0 * step)


def with_thrust_slope(airframe: LinearAirframe, propulsor: Propulsor) -> LinearAirframe:
    return replace(airframe, thrust_slope_n_per_ms=thrust_slope_n_per_ms(propulsor, trim_thrust_n(airframe),
                                                                         airframe.speed))


def point_airframes(sizing: SizingOutput, aero: AeroStabilityOutput, cad: CADArtifacts, bom: SelectedBOM,
                    assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS) -> tuple[LinearAirframe, ...]:
    """The linear airframes at cruise and at 1.1 V_S, with the cruise propulsor's thrust slope (the run's pusher
    installation factor, `assumptions`); empty without AVL."""
    if cad.avl is None:
        return ()
    rho, _ = air_properties(FLIGHT_MODEL_ALTITUDE_M)
    cruise = cad.avl.point("cruise")
    cl = cruise_lift_coefficient(cad.as_built_mass_kg, rho, cruise.speed_ms, sizing.wing_area_m2)
    coefficients = aero_coefficients(sizing, aero, cad, cl)
    propulsor = cruise_propulsor(sizing, bom, assumptions.pusher_efficiency_factor)
    return tuple(with_thrust_slope(linear_airframe(cad, cad.avl, coefficients, p, sizing, aero, rho), propulsor)
                 for p in (cruise, cad.avl.point("near_stall")))


def point_motions(sizing: SizingOutput, aero: AeroStabilityOutput, cad: CADArtifacts, bom: SelectedBOM,
                  assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS) -> tuple[PointMotions, ...]:
    """The natural motions at cruise and at 1.1 V_S; empty without AVL."""
    if cad.avl is None:
        return ()
    points = (cad.avl.point("cruise"), cad.avl.point("near_stall"))
    return tuple(PointMotions(p, CATEGORY[p.name], natural_motions(a))
                 for p, a in zip(points, point_airframes(sizing, aero, cad, bom, assumptions)))


def _oscillation(name: str, mode: Mode, level: str) -> str:
    return f"{name} {mode.wn:.2f} rad/s, damping {mode.zeta:.2f} ({level})"


def _real(name: str, mode: Mode, level: str) -> str:
    verb = "doubles" if mode.re > 0 else "halves"
    return f"{name} {verb} in {mode.time_to_double_or_halve_s:.2f} s ({level})"


def motions_line(pm: PointMotions) -> str:
    m, cat = pm.motions, pm.category
    parts = [_oscillation("short period", m.short_period, short_period_level(m.short_period, cat)),
             _oscillation("phugoid", m.phugoid, phugoid_level(m.phugoid)),
             _oscillation("Dutch roll", m.dutch_roll, dutch_roll_level(m.dutch_roll, cat)),
             f"roll time constant {-1.0 / m.roll.re:.3f} s ({roll_level(m.roll, cat)})",
             _real("spiral", m.spiral, spiral_level(m.spiral, cat))]
    return f"At {POINT_TITLE[pm.point.name]} ({pm.point.speed_ms:.1f} m/s, Category {cat}): " + "; ".join(parts) + "."


def natural_motions_note(sizing: SizingOutput, aero: AeroStabilityOutput, cad: CADArtifacts, bom: SelectedBOM,
                         assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS) -> Optional[str]:
    """The natural-motions note, or None without AVL."""
    motions = point_motions(sizing, aero, cad, bom, assumptions)
    if not motions:
        return None
    head = ("Natural motions in level powered flight (the AVL study's linear model on the flight model's derivatives, "
            "AVL's rate terms at each speed; the thrust falls with speed at the cruise propeller's own slope at the "
            "trim throttle, which damps the phugoid; MIL-F-8785C Class I levels): ")
    text = head + " ".join(motions_line(pm) for pm in motions) + f" {PILOTED_NOTE}."
    near = next(pm for pm in motions if pm.point.name == "near_stall").motions.spiral
    if near.re > 0 and near.time_to_double_or_halve_s < FAST_SPIRAL_S:
        text += " " + FAST_SPIRAL_NOTE.format(t=near.time_to_double_or_halve_s) + "."
    return text


def trim_travel_note(avl: AvlResult) -> str:
    """Pitch trim at cruise, 1.1 V_S and CL_max, in degrees and as a share of a full pitch command's travel."""
    if avl.tail == "v":
        surface = (f"each ruddervator (a full pitch command moves each panel {avl.pitch_travel_deg:.0f} deg through "
                   "ArduPilot's V-tail mixer)")
    else:
        surface = f"the elevator (+-{avl.pitch_travel_deg:.0f} deg)"
    parts = [f"{POINT_TITLE[p.name]} {p.speed_ms:.1f} m/s {p.pitch_trim_with_pod_deg:+.1f} deg "
             f"({abs(p.pitch_trim_with_pod_deg) / avl.pitch_travel_deg:.0%})" for p in avl.points]
    alone = ", ".join(f"{p.pitch_trim_deg:+.1f}" for p in avl.points)
    text = (f"Pitch trim, + trailing edge down, of {surface}: " + "; ".join(parts) + ". From AVL's lifting surfaces "
            f"with the app's handbook pod moment; AVL's surfaces alone need {alone} deg (the pod is the uncertain "
            "term). A computed note, not a gate: AVL cannot see the propeller's slipstream, a flare or a gust.")
    shortfall = avl.trim_shortfall()
    return text if shortfall is None else f"{text} This aircraft fails here: {shortfall}."


def roll_sensitivity_lines(check: RollSensitivity) -> list[str]:
    """One line per plant of the roll gain sensitivity (`roll_sensitivity`)."""
    return [f"{p.plant}: Cl_p {p.cl_p:.3f}, Cl_da {p.cl_delta_a:.3f}, overshoot {p.overshoot:.0%}, 90 % in "
            f"{p.rise_s:.2f} s ({'within' if p.passed else 'outside'} the band)" for p in check.plants]


def roll_ff_note(factor: Optional[float]) -> Optional[str]:
    """What the written roll feed-forward was cut to and why; None when it was not cut."""
    if factor is None or factor >= 1.0:
        return None
    return (f"RLL_RATE_FF is {factor:.2f} of the model's -L_p / L_da: {ROLL_FF_BASIS}. Traded: a slower roll "
            "response on the model's own plant")


def roll_sensitivity_warning(check: RollSensitivity) -> str:
    worst = next(p for p in check.plants if p.counted and not p.passed)
    return (f"Roll gain sensitivity: the roll gains written, flown on the plant with {worst.plant}, overshoot "
            f"{worst.overshoot:.0%} and reach 90 % of the rate in {worst.rise_s:.2f} s (band: at most "
            f"{check.overshoot_limit:.0%}, {check.rise_limit_s:g} s). The roll damping and the aileron power are "
            "uncertain by that much: check the roll response in the first flight with stabilisation on.")
