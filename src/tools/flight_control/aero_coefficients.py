"""The flight model's aerodynamic coefficients and where each one comes from (`avl`, `vspaero`, `formula`, `assumed`,
or `absent`: not modelled, 0).

* VSPAERO (with the handbook pod terms, `stability`): CL0, CL_alpha, CD0, Cm_alpha (as -CL_alpha x the as-built
  margin), Cl_beta, Cn_beta and the control powers Cl_da, Cm_de, Cn_dr (a V-tail's per-panel lift, pitch and yaw).
  The AVL study found these within 0.4-10 % of AVL on the lifting surfaces, and the margin set by the pod, on which
  AVL is no better authority (`avl.model.AVL_POD_BASIS`).
* AVL, when it ran after the CAD stage (`CADArtifacts.avl`), at the cruise trim, in body axes: Cl_p, Cl_r, Cn_p,
  Cn_r, Cn_da (adverse yaw), CY_beta, CY_p, CY_r, CY_dr, Cl_dr, CL_q, Cm_q, and a V-tail's per-panel cross terms (each
  panel's roll and side force). These replace the strip-theory roll damping, which the study found 29-31 % too strong,
  and the assumed constants Cl_r = CL/4, Cn_p = -CL/8 and Cn_da = -0.2 CL Cl_da, off by 29-55 %.
* Reference chord (fix round 1): every pitch-moment coefficient and the pitch rate q c / 2V are on the wing's mean
  aerodynamic chord (`REFERENCE_CHORD_BASIS`, `reference_chord_m`).
* Body axes (fix round 1): VSPAERO's Cl_beta and Cn_beta (taken at alpha 0) are turned to body axes at the cruise
  trim alpha, as AVL's terms are; the adverse yaw Cn_da is formed with the model's own Cl_da (`CN_DELTA_A_BASIS`).
* Without AVL (outside the Docker image) the formulas below stand, every one of them marked `formula` or `assumed`, the
  terms only AVL gives are `absent`, and the model says so (`FORMULA_ESTIMATE_NOTE`): it never mixes the two sets.
  Task 13r: when the CAD stage ran AeroSandbox's vortex lattice in AVL's place (`CADArtifacts.asb_vlm`), Cl_p, Cm_q,
  Cl_r, Cn_p and Cl_beta are the lattice's, marked `asb_vlm` (`VLM_TERMS`, `VLM_TERMS_BASIS`); the fin's yaw terms and
  every control derivative stay as above, and the model still says it rests on estimates (`estimate_note`).
"""

import math
from dataclasses import dataclass, replace
from typing import Final, Optional

from src.schemas.avl import AvlControl, AvlPoint, AvlResult
from src.schemas.state import (AeroStabilityOutput, CADArtifacts, ControlSurfaceDerivatives, SizingOutput,
                               effective_tail_areas)
from src.tools.aero_cad.asb_vlm import VLM_SOURCE
from src.tools.aero_cad.layout import WING_TAPER_RATIO
from src.tools.avl.run import body_moment_pair
from src.tools.sizing.layouts import trapezoid_mac_m
from src.tools.sizing.aero_model import helmbold_lift_slope, induced_drag_factor
from src.tools.structures.gust_loads import FIN_END_PLATE_FACTOR

HTAIL_ASPECT_RATIO: Final[float] = 4.0  # matches the M3 layout
VTAIL_EFFECTIVE_ASPECT: Final[float] = FIN_END_PLATE_FACTOR * 1.5  # Raymer end-plate factor x fin AR
TAIL_EFFICIENCY: Final[float] = 0.9  # dynamic-pressure ratio at the tail
FUSELAGE_DAMPING_FACTOR: Final[float] = 1.1  # fuselage/wing contribution to Cmq (Nelson)
ROLL_YAW_CL_FACTOR_CLR: Final[float] = 0.25  # Clr ~ CL/4 (strip theory)
ROLL_YAW_CL_FACTOR_CNP: Final[float] = -0.125  # Cnp ~ -CL/8 (strip theory)
ADVERSE_YAW_FACTOR: Final[float] = -0.2  # Cn_delta_a ~ -0.2 CL Cl_delta_a

AVL: Final[str] = "avl"
VSPAERO: Final[str] = "vspaero"
FORMULA: Final[str] = "formula"
ASSUMED: Final[str] = "assumed"
ABSENT: Final[str] = "absent"
CL_DELTA_A_BASIS: Final[str] = (
    "Cl_da is VSPAERO's, not AVL's, so that every control power (aileron, elevator, rudder) comes from one source. "
    "AVL's is 17 % higher on g1 and g1_epp_hand (the AVL study, 2026-12-28); both are inviscid lattices and the gap is "
    "unexplained, so which is closer to the real aileron is not known. The roll gain sensitivity flies the roll gains "
    "on AVL's figure too and counts it (`roll_sensitivity`). With AVL's figure the roll feed-forward would be 15 % "
    "lower")
CN_DELTA_A_BASIS: Final[str] = (
    "Cn_da (adverse yaw) is AVL's yawing moment per aileron in stability axes, turned to body axes at the cruise trim "
    "alpha together with the model's own Cl_da (VSPAERO's), so the two aileron moments are one pair. AVL's lattice is "
    "inviscid: it has no profile-drag part of the adverse yaw, so the real value is more negative than this")
REFERENCE_CHORD_BASIS: Final[str] = (
    "Every pitch-moment coefficient (Cm0, Cm_alpha, Cm_q, Cm_de) and the pitch rate q c / 2V are referenced to the "
    "wing's mean aerodynamic chord: AVL's Cref is the MAC (CL_q, Cm_q), VSPAERO's moments and the static margin are on "
    "the MAC (Cm_alpha, Cm_de), so the model's chord is the MAC too (the JSBSim plant's cbar, the gains, the natural "
    "motions). With taper 0.5 the MAC is 1.037 x the mean chord S / b, which they used before (fix round 1)")
FORMULA_ESTIMATE_NOTE: Final[str] = (
    "AVL has not run (it is installed only in the Docker image): the flight model's roll and yaw rate and cross "
    "derivatives, CY_beta, CL_q and Cm_q are estimates from formulas (strip theory and assumed constants, which the "
    "AVL study found 29-55 % off), and so are the roll and pitch gains computed from them")
VLM_TERMS: Final[tuple[str, ...]] = ("cl_p", "cm_q", "cl_r", "cn_p", "cl_beta")
VLM_TERMS_BASIS: Final[str] = (
    "the AeroSandbox study (2026-12-28, section 5.4) found its vortex lattice within 0.1-6 % of AVL on Cl_p, Cm_q, "
    "Cl_r, Cn_p and Cl_beta on g1, g1_epp_hand and g2, where the formulas were 29-48 % off; on conventional fins its "
    "Cn_beta, CY_beta, Cn_r and CY_r were 21-38 % above AVL's and its control derivatives were not compared, so those "
    "stay as they were")
VLM_ESTIMATE_NOTE: Final[str] = (
    "AVL has not run (it is installed only in the Docker image): the flight model's Cl_p, Cm_q, Cl_r, Cn_p and Cl_beta "
    "come from AeroSandbox's vortex lattice on the balanced layout (asb_vlm, within 0.1-6 % of AVL in the AeroSandbox "
    "study); its other rate and cross derivatives, CY_beta and CL_q are estimates from formulas (strip theory and "
    "assumed constants), and so are the roll and pitch gains computed from them")
AVL_TERMS: Final[tuple[str, ...]] = ("cl_p", "cl_r", "cn_p", "cn_r", "cn_delta_a", "cy_beta", "cy_p", "cy_r",
                                     "cy_delta_r", "cl_delta_r", "cl_q", "cm_q")
FORMULA_SOURCES: Final[dict[str, str]] = {
    "cl_p": FORMULA, "cl_r": ASSUMED, "cn_p": ASSUMED, "cn_r": FORMULA, "cn_delta_a": ASSUMED, "cy_beta": FORMULA,
    "cy_p": ABSENT, "cy_r": ABSENT, "cy_delta_r": ABSENT, "cl_delta_r": ABSENT, "cl_q": FORMULA, "cm_q": FORMULA}
COMMON_SOURCES: Final[dict[str, str]] = {
    "cl0": VSPAERO, "cl_alpha": VSPAERO, "cl_max": FORMULA, "cd0": VSPAERO, "k_induced": FORMULA,
    "cl_delta_e": FORMULA, "cm0": ASSUMED, "cm_alpha": VSPAERO, "cm_delta_e": VSPAERO, "cl_beta": VSPAERO,
    "cl_delta_a": VSPAERO, "cn_beta": VSPAERO, "cn_delta_r": VSPAERO}


@dataclass(frozen=True)
class AeroCoefficients:
    """Body-axis non-dimensional derivatives about the as-built CG (per rad), with each one's source."""

    cl0: float
    cl_alpha: float
    cl_max: float
    cl_q: float
    cd0: float
    k_induced: float
    cl_delta_e: float
    cm0: float
    cm_alpha: float
    cm_q: float
    cm_delta_e: float
    cy_beta: float
    cl_beta: float
    cl_p: float
    cl_r: float
    cl_delta_a: float
    cn_beta: float
    cn_p: float
    cn_r: float
    cn_delta_r: float
    cn_delta_a: float
    cy_p: float = 0.0
    cy_r: float = 0.0
    cy_delta_r: float = 0.0  # side force per rad of rudder (a V-tail's: left trailing edge down, right up)
    cl_delta_r: float = 0.0  # roll per rad of rudder (likewise)
    sources: tuple[tuple[str, str], ...] = ()  # (derivative, source); empty for a hand-built record

    def source_of(self, name: str) -> Optional[str]:
        return dict(self.sources).get(name)

    @property
    def from_avl(self) -> bool:
        return self.source_of("cl_p") == AVL


def tail_areas_m2(sizing: SizingOutput) -> tuple[float, float]:
    """(horizontal, vertical) projected tail areas from the tail surfaces; a record that predates them carries the
    same effective areas in its legacy fields."""
    if sizing.tail_surfaces:
        return effective_tail_areas(sizing.tail_surfaces)
    return sizing.horizontal_tail_area_m2, sizing.vertical_tail_area_m2


def reference_chord_m(sizing: SizingOutput) -> float:
    """The model's reference chord: the mean aerodynamic chord of the sized trapezoid wing (`REFERENCE_CHORD_BASIS`;
    its root chord from S / b and the taper)."""
    return trapezoid_mac_m(2.0 * sizing.mean_chord_m / (1.0 + WING_TAPER_RATIO), WING_TAPER_RATIO)


def body_beta_terms(aero: AeroStabilityOutput, alpha_rad: float) -> tuple[float, float]:
    """VSPAERO's (Cl_beta, Cn_beta), taken at alpha 0, in body axes at `alpha_rad` (`avl.run.body_moment_pair`)."""
    return body_moment_pair(aero.cl_beta_per_rad, aero.cn_beta_per_rad, alpha_rad)


def body_adverse_yaw(point: AvlPoint, cl_delta_a: float) -> float:
    """Body-axis Cn_da from AVL's aileron at `point` with the model's Cl_da (`CN_DELTA_A_BASIS`): AVL's body-axis
    pair turned back to stability axes, then its yaw turned to body axes beside `cl_delta_a`."""
    alpha = math.radians(point.alpha_deg)
    aileron = _control(point, "aileron")
    yaw_stability = -math.sin(alpha) * aileron.cl_roll + math.cos(alpha) * aileron.cn
    return math.sin(alpha) * cl_delta_a + math.cos(alpha) * yaw_stability


def formula_terms(sizing: SizingOutput, aero: AeroStabilityOutput, cl_cruise: float) -> dict[str, float]:
    """Strip-theory and tail-volume damping derivatives (Nelson / DATCOM approximations) and the assumed constants."""
    s, b, c, arm = sizing.wing_area_m2, sizing.wingspan_m, reference_chord_m(sizing), sizing.tail_arm_m
    a_h: float = helmbold_lift_slope(HTAIL_ASPECT_RATIO)
    a_v: float = helmbold_lift_slope(VTAIL_EFFECTIVE_ASPECT)
    s_h, s_v = tail_areas_m2(sizing)
    v_h: float = s_h * arm / (s * c)
    v_v: float = s_v * arm / (s * b)
    taper: float = WING_TAPER_RATIO
    return {
        "cl_q": 2 * TAIL_EFFICIENCY * a_h * v_h,
        "cm_q": -2 * TAIL_EFFICIENCY * a_h * v_h * (arm / c) * FUSELAGE_DAMPING_FACTOR,
        "cl_p": -(aero.cl_alpha_per_rad / 12) * (1 + 3 * taper) / (1 + taper),
        "cn_r": -2 * TAIL_EFFICIENCY * a_v * v_v * (arm / b) - aero.cd0 / 4,
        "cy_beta": -TAIL_EFFICIENCY * a_v * s_v / s,
        "cl_r": ROLL_YAW_CL_FACTOR_CLR * cl_cruise,
        "cn_p": ROLL_YAW_CL_FACTOR_CNP * cl_cruise,
        "cn_delta_a": ADVERSE_YAW_FACTOR * cl_cruise * aero.cl_delta_a_per_rad,
        "cy_p": 0.0, "cy_r": 0.0, "cy_delta_r": 0.0, "cl_delta_r": 0.0,
    }


def _control(point: AvlPoint, name: str) -> AvlControl:
    found = point.control(name)  # type: ignore[arg-type]
    if found is None:
        raise ValueError(f"the AVL record's {point.name} point has no {name!r} control")
    return found


def rudder_terms(point: AvlPoint) -> tuple[float, float]:
    """(CY_dr, Cl_dr) in the rudder convention: the fin's trailing edge left, or a V-tail's left panel down and right
    panel up (the opposite of AVL's rv_yaw)."""
    rudder = point.control("rudder")
    if rudder is not None:
        return rudder.cy, rudder.cl_roll
    yaw = _control(point, "rv_yaw")
    return -yaw.cy, -yaw.cl_roll


def avl_terms(point: AvlPoint, cl_delta_a: float) -> dict[str, float]:
    """The derivatives the flight model takes from AVL, at one AVL point (Cn_da with the model's `cl_delta_a`)."""
    cy_dr, cl_dr = rudder_terms(point)
    return {"cl_p": point.cl_p, "cl_r": point.cl_r, "cn_p": point.cn_p, "cn_r": point.cn_r,
            "cn_delta_a": body_adverse_yaw(point, cl_delta_a), "cy_beta": point.cy_beta, "cy_p": point.cy_p,
            "cy_r": point.cy_r, "cy_delta_r": cy_dr, "cl_delta_r": cl_dr, "cl_q": point.cl_q, "cm_q": point.cm_q}


def aero_coefficients(sizing: SizingOutput, aero: AeroStabilityOutput, cad: CADArtifacts,
                      cl_cruise: float) -> AeroCoefficients:
    """The model's coefficients: AVL's rate and cross terms at cruise when AVL ran, else the formulas."""
    cm_alpha: float = -aero.cl_alpha_per_rad * cad.static_margin
    alpha_trim: float = (cl_cruise - aero.cl0) / aero.cl_alpha_per_rad
    cl_beta, cn_beta = aero.cl_beta_per_rad, aero.cn_beta_per_rad  # without AVL: no trim alpha of its own
    if cad.avl is None:
        terms, sources = formula_terms(sizing, aero, cl_cruise), FORMULA_SOURCES
        if cad.asb_vlm is not None:  # Task 13r: the lattice's five terms in the formulas' place
            v = cad.asb_vlm
            terms = {**terms, "cl_p": v.cl_p, "cm_q": v.cm_q, "cl_r": v.cl_r, "cn_p": v.cn_p}
            sources, cl_beta = {**sources, **{name: VLM_SOURCE for name in VLM_TERMS}}, v.cl_beta
    else:
        cruise = cad.avl.point("cruise")
        terms, sources = avl_terms(cruise, aero.cl_delta_a_per_rad), {name: AVL for name in AVL_TERMS}
        cl_beta, cn_beta = body_beta_terms(aero, math.radians(cruise.alpha_deg))
    return AeroCoefficients(
        cl0=aero.cl0, cl_alpha=aero.cl_alpha_per_rad, cl_max=sizing.cl_max, cd0=aero.cd0,
        k_induced=induced_drag_factor(sizing.aspect_ratio),
        cm0=-cm_alpha * alpha_trim,  # tail incidence set so the cruise point trims with zero elevator
        cm_alpha=cm_alpha, cm_delta_e=aero.cm_delta_e_per_rad,
        cl_delta_e=-aero.cm_delta_e_per_rad * reference_chord_m(sizing) / sizing.tail_arm_m,  # tail lift behind Cm_de
        cl_beta=cl_beta, cl_delta_a=aero.cl_delta_a_per_rad,
        cn_beta=cn_beta, cn_delta_r=aero.cn_delta_r_per_rad,
        sources=tuple(sorted({**COMMON_SOURCES, **sources}.items())), **terms,
    )


def estimate_note(coefficients: AeroCoefficients) -> Optional[str]:
    """What the model says about its estimates: nothing with AVL's terms, the lattice's note with AeroSandbox's, else
    the formulas' (`FORMULA_ESTIMATE_NOTE`)."""
    if coefficients.from_avl:
        return None
    return VLM_ESTIMATE_NOTE if coefficients.source_of("cl_p") == VLM_SOURCE else FORMULA_ESTIMATE_NOTE


def avl_panel_terms(surfaces: tuple[ControlSurfaceDerivatives, ...],
                    avl: Optional[AvlResult]) -> tuple[ControlSurfaceDerivatives, ...]:
    """A V-tail's panel records with AVL's cross terms at cruise (each panel's roll and side force: one panel alone is
    half the sum (right) or difference (left) of AVL's rv_pitch and rv_yaw); lift, pitch and yaw stay VSPAERO's.
    Unchanged without AVL or without ruddervators."""
    if avl is None:
        return surfaces
    point = avl.point("cruise")
    pitch, yaw = point.control("rv_pitch"), point.control("rv_yaw")
    if pitch is None or yaw is None:
        return surfaces
    sign = {"ruddervator_right": 1.0, "ruddervator_left": -1.0}
    return tuple(
        r.model_copy(update={"cl_roll_per_rad": 0.5 * (pitch.cl_roll + sign[r.name] * yaw.cl_roll),
                             "cy_per_rad": 0.5 * (pitch.cy + sign[r.name] * yaw.cy)})
        if r.name in sign else r for r in surfaces)


def with_formula_terms(coefficients: AeroCoefficients, sizing: SizingOutput, aero: AeroStabilityOutput,
                       cl_cruise: float) -> AeroCoefficients:
    """The same coefficients with the formula set in place of AVL's (the plant AVL was absent from)."""
    sources = {**dict(coefficients.sources), **FORMULA_SOURCES}
    return replace(coefficients, sources=tuple(sorted(sources.items())),
                   **formula_terms(sizing, aero, cl_cruise))
