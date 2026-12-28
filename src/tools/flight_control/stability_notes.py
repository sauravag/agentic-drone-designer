"""The stability section's computed notes from the AVL run: pitch trim travel and the natural motions (inform only).

Neither is a gate (user ruling: minor issues inform, they do not drive the design), except that a pitch trim needing
more travel than a full pitch command gives is a real fault, which `AvlResult.trim_shortfall` names and the kit's
readiness refuses (`kit_readiness`).

* Trim travel: AVL's trims of the lifting surfaces with the app's handbook pod moment added (`avl.run`), at cruise,
  1.1 V_S and CL_max, as degrees and as a share of what a full pitch command moves the surface (a V-tail's through
  ArduPilot's mixer). AVL's surfaces-only figure is given beside it: the pod is the uncertain term.
* Natural motions: the AVL study's level-flight linear model (`avl.modes`; it reproduced AVL's own MODE within
  0-1.5 % on AVL's trim) on the flight model's derivatives, the rate and cross terms AVL's at that point, the static
  ones VSPAERO's with the handbook pod, and AVL's apparent air mass; at cruise and at 1.1 V_S in level powered flight.
  Each motion is set beside the MIL-F-8785C Class I level it falls in (`MIL_BASIS`).
"""

import math
from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.avl import AvlPoint, AvlResult
from src.schemas.state import AeroStabilityOutput, CADArtifacts, RollCrossCheck, SizingOutput
from src.tools.aero_cad.stability import cruise_lift_coefficient
from src.tools.avl.modes import LinearAirframe, Mode, NaturalMotions, body_inertia, natural_motions
from src.tools.flight_control.aero_coefficients import AeroCoefficients, aero_coefficients
from src.tools.sizing.aero_model import air_properties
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
                    sizing: SizingOutput, rho: float) -> LinearAirframe:
    apparent = avl.apparent_mass
    d = {"CLa": coefficients.cl_alpha, "CLq": point.cl_q, "CD0": coefficients.cd0, "CYb": point.cy_beta,
         "CYp": point.cy_p, "CYr": point.cy_r, "Clb": coefficients.cl_beta, "Clp": point.cl_p, "Clr": point.cl_r,
         "Cma": coefficients.cm_alpha, "Cmq": point.cm_q, "Cnb": coefficients.cn_beta, "Cnp": point.cn_p,
         "Cnr": point.cn_r}
    inertia = body_inertia(cad.ixx_kgm2 + apparent.ixx, cad.iyy_kgm2 + apparent.iyy, cad.izz_kgm2 + apparent.izz,
                           cad.ixz_kgm2 + apparent.ixz)
    return LinearAirframe(mass_kg=cad.as_built_mass_kg, inertia=inertia, rho=rho, s=sizing.wing_area_m2,
                          b=sizing.wingspan_m, c=sizing.mean_chord_m, g=G0, speed=point.speed_ms,
                          alpha0=math.radians(point.alpha_deg), d=d, k_induced=coefficients.k_induced,
                          added_mass=(apparent.mxx, apparent.myy, apparent.mzz))


def point_motions(sizing: SizingOutput, aero: AeroStabilityOutput, cad: CADArtifacts) -> tuple[PointMotions, ...]:
    """The natural motions at cruise and at 1.1 V_S; empty without AVL."""
    if cad.avl is None:
        return ()
    rho, _ = air_properties(0.0)  # the flight model's air (`flight_model.SITL_ALTITUDE_M`)
    cruise = cad.avl.point("cruise")
    cl = cruise_lift_coefficient(cad.as_built_mass_kg, rho, cruise.speed_ms, sizing.wing_area_m2)
    coefficients = aero_coefficients(sizing, aero, cad, cl)
    return tuple(PointMotions(p, CATEGORY[p.name],
                              natural_motions(linear_airframe(cad, cad.avl, coefficients, p, sizing, rho)))
                 for p in (cruise, cad.avl.point("near_stall")))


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


def natural_motions_note(sizing: SizingOutput, aero: AeroStabilityOutput, cad: CADArtifacts) -> Optional[str]:
    """The natural-motions note, or None without AVL."""
    motions = point_motions(sizing, aero, cad)
    if not motions:
        return None
    head = ("Natural motions in level powered flight (the AVL study's linear model on the flight model's derivatives, "
            "AVL's rate terms at each speed, the thrust held constant with speed, which a real propeller's falling "
            "thrust would damp a little more in the phugoid; MIL-F-8785C Class I levels): ")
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


def roll_cross_check_lines(check: RollCrossCheck) -> list[str]:
    """One line per plant of the roll cross-check (`roll_check`)."""
    return [f"{p.plant}: Cl_p {p.cl_p:.3f}, Cl_da {p.cl_delta_a:.3f}, overshoot {p.overshoot:.0%}, 90 % in "
            f"{p.rise_s:.2f} s ({'within' if p.passed else 'outside'} the band)" for p in check.plants]


def roll_cross_check_warning(check: RollCrossCheck) -> str:
    worst = next(p for p in check.plants if p.counted and not p.passed)
    return (f"Roll cross-check: the roll gains written, flown on the {worst.plant} plant, overshoot "
            f"{worst.overshoot:.0%} and reach 90 % of the rate in {worst.rise_s:.2f} s (band: at most "
            f"{check.overshoot_limit:.0%}, {check.rise_limit_s:g} s). The aileron power is uncertain by the gap "
            "between VSPAERO and AVL: check the roll response in the first flight with stabilisation on.")
