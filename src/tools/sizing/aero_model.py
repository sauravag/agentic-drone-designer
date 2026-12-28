"""Aerodynamic building blocks for conceptual sizing: ISA atmosphere and NeuralFoil airfoil polars
via AeroSandbox, plus a component drag build-up (Raymer-style). All SI."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final, Optional

import aerosandbox as asb
import numpy as np
from aerosandbox.aerodynamics.aero_3D.aero_buildup_submodels.fuselage_aerodynamics_utilities import (
    fuselage_form_factor)

from src.schemas.requirements import EPP_WING
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.root_blend import blend_span_weight, check_root_scale, scaled_section
from src.tools.sizing.layouts import BoomSet
from src.tools.sizing.pod_shape import NOSE_DRAG, PodShape

RE_LOW_MAX: Final[float] = 3e5  # below: SD7037
RE_MID_MAX: Final[float] = 1e6  # up to (inclusive): MH 32; above: NACA 4415
CL_MAX_3D_FACTOR: Final[float] = 0.90  # finite-wing / 2D CLmax knockdown
ALPHA_SWEEP_DEG: Final[np.ndarray] = np.linspace(-5.0, 20.0, 51)
POLAR_MACH: Final[float] = 0.05

# Design dive speed / cruise: used as V_D for loads (the never-exceed speed is lower, V_NE <= 0.9 V_D). 1.4 is a
# retained margin, not a clause figure (ruling K-27): above the sourced minimum V_D >= 1.25 V_C (14 CFR 23.335(b)(1),
# 1-1-11 edition, historical). 23.335(b)(2)(i)'s 1.40 V_C min is not applied (a manned-aircraft wing-loading
# formula). Full basis: fabrication.load_case_basis.ENVELOPE_SPEED_BASIS.
VNE_TO_CRUISE: Final[float] = 1.4

# Drag area of one stopped (parked) lift rotor per diameter squared: CD0 += n * C * D^2 / S_wing, inside the misc
# factor. It is what remains of the old lump QUADPLANE_DRAG_PENALTY (0.008, booms + stopped rotors, which also sat
# inside the misc factor) once the lift booms have their own wetted-area drag. Calibrated once (2026-11-23) on G2 so
# that lift-boom drag + this term take the lump's place and sum to 0.008 before the misc factor (0.0092 in total CD0):
#     C = (0.008 - lift_boom_term) * S_wing / (4 * D_rotor^2)
# Sizing depends on CD0, so C was iterated to a fixed point (size G2 with C_k, take C_{k+1} from the formula):
# C converged in 6 steps to 0.0048069 at S_wing = 1.1196 m^2, D_rotor = 0.6027 m, lift_boom_term = 1.7626e-3,
# MTOW 19.88 kg. Rounded to 0.00481 (G2 increment 0.0080001 before the factor). Each parked rotor then has a drag
# area of 0.0017 m^2, about a 0.6 m two-blade propeller edge-on.
STOPPED_ROTOR_DRAG_COEFF: Final[float] = 0.00481
MISC_DRAG_FACTOR: Final[float] = 1.15  # gimbal, antennas, cooling, interference
CAMERA_DRAG_COEFFICIENT: Final[float] = 0.30
CAMERA_SHARE_OF_MISC: Final[float] = 0.25
CAMERA_DRAG_BASIS: Final[str] = (
    "stand-in, controller's ruling of 2026-12-24: 0.30 of the area of a camera that stands out of a flat pod's nose or "
    "hangs below its belly, across the stream. MISC_DRAG_FACTOR's 15 % already name a gimbal, beside antennas, cooling "
    "and interference: one of the four is taken to have a quarter of it, and only what goes beyond that is added")
ROUND_CORNER_TO_WIDTH: Final[float] = 0.5  # a round section's corner radius over its width (Goetten's circle)
CORNER_DRAG_BASIS: Final[str] = (
    "form factor of a fuselage with rounded corners over that of a round one at the same fineness: Götten, Havermann, "
    "Braun, Marino and Bil, \"Improved Form Factor for Drag Estimation of Fuselages with Various Cross Sections\", "
    "Journal of Aircraft, 2021, DOI 10.2514/1.C036032, read through aerosandbox 4.2.10 (fuselage_form_factor), not in "
    "the paper itself. Fitted to rounded squares, so a pod with unequal sides is an approximation, and to well-shaped "
    "fuselages, so it is optimistic for a blunt one. The fineness range of the fit is unknown: "
    "the library does not state it. docs/research/2026-12-22-pod-saddle-sources.md")
# Bare EPP foam is rougher than film-covered built-up skin: it multiplies the wing and tail profile drag, on top of
# the hand-launch laminar-fraction assumption, in sizing AND the VSPAERO parasite build-up (so the L/D gate compares
# like with like). An unverified estimate (spec 6.4), listed in the report's assumptions.
EPP_SURFACE_DRAG_FACTOR: Final[float] = 1.15


@dataclass(frozen=True)
class AirfoilPolar:
    name: str
    reynolds: float
    cl_max_2d: float
    cd_min: float

    @property
    def cl_max_3d(self) -> float:
        return CL_MAX_3D_FACTOR * self.cl_max_2d


def select_airfoil(reynolds: float) -> str:
    """Reynolds-matched airfoil per SRS §4.1.2."""
    if reynolds < RE_LOW_MAX:
        return "sd7037"
    if reynolds <= RE_MID_MAX:
        return "mh32"
    return "naca4415"


@lru_cache(maxsize=64)
def airfoil_polar(name: str, reynolds: float) -> AirfoilPolar:
    """NeuralFoil sweep -> 2D CLmax and minimum profile drag at the given Reynolds number."""
    aero: dict = asb.Airfoil(name).get_aero_from_neuralfoil(alpha=ALPHA_SWEEP_DEG, Re=reynolds, mach=POLAR_MACH)
    return AirfoilPolar(name=name, reynolds=reynolds,
                        cl_max_2d=float(np.max(aero["CL"])), cd_min=float(np.min(aero["CD"])))


def _at_zero_lift(name: str, reynolds: float, key: str) -> float:
    """What the NeuralFoil sweep gives for `key` where C_L is zero, interpolated linearly across the first sign change
    of C_L (rising with alpha); a sweep whose C_L never crosses zero is refused."""
    aero: dict = asb.Airfoil(name).get_aero_from_neuralfoil(alpha=ALPHA_SWEEP_DEG, Re=reynolds, mach=POLAR_MACH)
    cl = np.asarray(aero["CL"], dtype=float)
    wanted = np.asarray(ALPHA_SWEEP_DEG if key == "alpha" else aero[key], dtype=float)
    crossing = next((k for k in range(len(cl) - 1) if cl[k] <= 0.0 < cl[k + 1]), None)
    if crossing is None:
        raise ValueError(f"the {name} polar at Re {reynolds:.0f} has no zero-lift crossing in its alpha sweep")
    fraction = -cl[crossing] / (cl[crossing + 1] - cl[crossing])
    return float(wanted[crossing] + fraction * (wanted[crossing + 1] - wanted[crossing]))


@lru_cache(maxsize=64)
def airfoil_cm0(name: str, reynolds: float) -> float:
    """Zero-lift pitching moment about the quarter chord (`_at_zero_lift`)."""
    return _at_zero_lift(name, reynolds, "CM")


@lru_cache(maxsize=64)
def airfoil_zero_lift_deg(name: str, reynolds: float) -> float:
    """The angle of attack without lift (`_at_zero_lift`)."""
    return _at_zero_lift(name, reynolds, "alpha")


def surface_drag_factor(wing_material: str) -> float:
    """Profile-drag multiplier of the wing and tail surface finish: bare foam for EPP_WING, 1.0 otherwise."""
    return EPP_SURFACE_DRAG_FACTOR if wing_material == EPP_WING else 1.0


def with_surface_drag_factor(total_cd0: float, component_cd0: Mapping[str, float], names: Sequence[str],
                             factor: float) -> float:
    """A parasite build-up's total CD0 with the named components' CD0 multiplied by `factor`: the VSPAERO counterpart
    of sizing's bare-foam factor (wing and tail) and of its `corner_drag_factor` (the pod)."""
    named_cd0: float = sum(component_cd0[name] for name in names)
    return total_cd0 + (factor - 1.0) * named_cd0


@lru_cache(maxsize=64)
def profile_drag_cd(name: str, reynolds: float, laminar_fraction: Optional[float]) -> float:
    """Minimum 2D profile drag at `reynolds`: free transition (the polar's cd_min) when `laminar_fraction` is None,
    else NeuralFoil with transition forced at that chord fraction on both surfaces (a tripped boundary layer)."""
    if laminar_fraction is None:
        return airfoil_polar(name, reynolds).cd_min
    aero: dict = asb.Airfoil(name).get_aero_from_neuralfoil(alpha=ALPHA_SWEEP_DEG, Re=reynolds, mach=POLAR_MACH,
                                                           xtr_upper=laminar_fraction, xtr_lower=laminar_fraction)
    return float(np.min(aero["CD"]))


def _neuralfoil_cd_min(foil: asb.Airfoil, reynolds: float, laminar_fraction: Optional[float]) -> float:
    """`profile_drag_cd`'s sweep on any airfoil: free transition when `laminar_fraction` is None, else forced at it."""
    tripped: dict[str, float] = ({} if laminar_fraction is None
                                 else {"xtr_upper": laminar_fraction, "xtr_lower": laminar_fraction})
    aero: dict = foil.get_aero_from_neuralfoil(alpha=ALPHA_SWEEP_DEG, Re=reynolds, mach=POLAR_MACH, **tripped)
    return float(np.min(aero["CD"]))


@lru_cache(maxsize=64)
def _scaled_cd_min(name: str, reynolds: float, laminar_fraction: Optional[float], thickness_scale: float) -> float:
    """Minimum profile drag of the repanelled section `name` with its thickness scaled (`root_blend.scaled_section`;
    the repanelled base itself at 1.0)."""
    return _neuralfoil_cd_min(scaled_section(load_airfoil(name), thickness_scale).to_asb(), reynolds,
                              laminar_fraction)


def section_cd_min(name: str, reynolds: float, laminar_fraction: Optional[float],
                   thickness_scale: float = 1.0) -> float:
    """Minimum 2D profile drag of `name` with its thickness scaled by `thickness_scale` about its camber line: exactly
    `profile_drag_cd` at 1.0, else the same NeuralFoil sweep on `root_blend.scaled_section` of the repanelled section.
    Memoised (both paths)."""
    if thickness_scale == 1.0:
        return profile_drag_cd(name, reynolds, laminar_fraction)
    return _scaled_cd_min(name, reynolds, laminar_fraction, thickness_scale)


def wing_profile_drag_delta(name: str, reynolds: float, laminar_fraction: Optional[float], root_scale: float,
                            taper_ratio: float) -> float:
    """The blended root's addition to the wing's profile drag coefficient (spec addendum, "The blended root section";
    a flagged call: cd is linear in the scale between the two NeuralFoil polars, and the root polar holds over the
    blend's chord-weighted span fraction): (cd_min(s_root) - cd_min(1)) x `blend_span_weight(taper_ratio)`. Both
    polars are taken on the repanelled section, so the difference carries no repanelling offset against the base
    polar (up to 9e-6 on mh32 at Re 1.97e5, probed in Task 6e). 0.0 exactly at a scale of 1."""
    check_root_scale(root_scale)
    if root_scale == 1.0:
        return 0.0
    rise: float = (_scaled_cd_min(name, reynolds, laminar_fraction, root_scale)
                   - _scaled_cd_min(name, reynolds, laminar_fraction, 1.0))
    return rise * blend_span_weight(taper_ratio)


HELMBOLD_DENOMINATOR_OFFSET: Final[float] = 2.0  # a = 2 pi AR / (2 + sqrt(AR^2 + 4))
HELMBOLD_SQUARE_OFFSET: Final[float] = 4.0


def helmbold_lift_slope(aspect_ratio: float) -> float:
    """Finite-wing lift-curve slope per rad (Helmbold, low sweep); the aspect ratio must be finite and positive."""
    if not (math.isfinite(aspect_ratio) and aspect_ratio > 0.0):
        raise ValueError(f"The aspect ratio must be a finite positive number, got {aspect_ratio!r}.")
    root = math.sqrt(aspect_ratio**2 + HELMBOLD_SQUARE_OFFSET)
    return 2.0 * math.pi * aspect_ratio / (HELMBOLD_DENOMINATOR_OFFSET + root)


# Task 13n: the atmosphere is pure in (altitude, ISA offset) and a closure asks it ~50,000 times for ~5 inputs, each
# call building a casadi interpolant (closure-profile.md: 10.7 s of g1's 72.6 s). Results are immutable floats.
ATMOSPHERE_CACHE_SIZE: Final[int] = 256


@lru_cache(maxsize=ATMOSPHERE_CACHE_SIZE)
def air_properties(altitude_m: float, temperature_offset_c: float = 0.0) -> tuple[float, float]:
    """(density kg/m^3, dynamic viscosity Pa*s) at altitude in an ISA atmosphere shifted by temperature_offset_c
    (an ISA+20 day is 20 degC warmer at every altitude, at the same pressure)."""
    atm = asb.Atmosphere(altitude=altitude_m, temperature_deviation=temperature_offset_c)
    return float(atm.density()), float(atm.dynamic_viscosity())


@lru_cache(maxsize=ATMOSPHERE_CACHE_SIZE)
def speed_of_sound_ms(altitude_m: float, temperature_offset_c: float = 0.0) -> float:
    """Speed of sound (m/s) at altitude in the same ISA-offset atmosphere as `air_properties`."""
    return float(asb.Atmosphere(altitude=altitude_m, temperature_deviation=temperature_offset_c).speed_of_sound())


def reynolds_number(rho: float, speed_ms: float, length_m: float, mu: float) -> float:
    return rho * speed_ms * length_m / mu


def oswald_efficiency(aspect_ratio: float) -> float:
    """Raymer straight-wing estimate."""
    return 1.78 * (1.0 - 0.045 * aspect_ratio**0.68) - 0.64


def induced_drag_factor(aspect_ratio: float) -> float:
    """k in CD = CD0 + k*CL^2."""
    return 1.0 / (math.pi * oswald_efficiency(aspect_ratio) * aspect_ratio)


def turbulent_skin_friction(reynolds: float) -> float:
    return 0.455 / math.log10(reynolds) ** 2.58


def body_form_factor(fineness: float) -> float:
    """Raymer fuselage form factor at length/diameter `fineness` (used for the pod and the boom tubes)."""
    return 1.0 + 60.0 / fineness**3 + fineness / 400.0


def boom_drag_area_ratio(boom: BoomSet, reynolds_per_m: float, wing_area_m2: float) -> float:
    """count x Cf(Re on the boom length) x FF(boom fineness) x wetted area / S_wing (before the misc factor)."""
    wetted: float = math.pi * boom.diameter_m * boom.length_m
    skin: float = turbulent_skin_friction(reynolds_per_m * boom.length_m)
    return boom.count * skin * body_form_factor(boom.length_m / boom.diameter_m) * wetted / wing_area_m2


def _pod_fineness(pod: PodShape) -> float:
    return pod.length_m / pod.equivalent_diameter_m


def corner_drag_factor(pod: PodShape) -> float:
    """What the pod's corners do to its form factor (CORNER_DRAG_BASIS); exactly 1.0 for a round pod."""
    if pod.is_round:
        return 1.0
    fineness: float = _pod_fineness(pod)
    return float(fuselage_form_factor(fineness, pod.corner_radius_m / pod.width_m)
                 / fuselage_form_factor(fineness, ROUND_CORNER_TO_WIDTH))


def nose_drag_area_m2(pod: PodShape) -> float:
    """What a blunt nose adds to the pod's drag area (before the misc factor); 0 for a pointed one."""
    if not pod.has_blunt_nose:
        return 0.0
    slim: float = pod.nose_length_m / (0.5 * pod.equivalent_diameter_m)
    return float(np.interp(slim, *zip(*NOSE_DRAG))) * pod.full_section.area_m2


def camera_drag_area_m2(open_m2: float, others_m2: float) -> float:
    """The drag area of a camera that stands `open_m2` in the air stream, beyond what MISC_DRAG_FACTOR holds of it
    already; `others_m2`: the drag area that factor multiplies. Not to be multiplied by it again."""
    held: float = CAMERA_SHARE_OF_MISC * (MISC_DRAG_FACTOR - 1.0) * others_m2
    return max(0.0, CAMERA_DRAG_COEFFICIENT * open_m2 - held)


def fuselage_drag_area_m2(pod: PodShape, reynolds: float) -> float:
    """Skin-friction drag area of the pod (before the misc factor): Cf(Re on its length) x Raymer's FF at the fineness
    of its equivalent diameter x the corner factor x its wetted area, and a blunt nose's own drag."""
    form_factor: float = body_form_factor(_pod_fineness(pod)) * corner_drag_factor(pod)
    return turbulent_skin_friction(reynolds) * form_factor * pod.wetted_area_m2 + nose_drag_area_m2(pod)


def fuselage_drag_ratio(pod: PodShape, reynolds: float, wing_area_m2: float) -> float:
    """The pod's drag area (`fuselage_drag_area_m2`) over the wing area, before the misc factor."""
    return fuselage_drag_area_m2(pod, reynolds) / wing_area_m2


@dataclass(frozen=True)
class ParasiteDrag:
    """Sizing's CD0 by term, referenced to the wing area (`parasite_drag_terms`): the lifting surfaces' profile drag,
    the pod's (its skin friction and its blunt nose's, `fuselage_drag_ratio`, of which `nose` is the nose's), the boom
    tubes', the stopped lift rotors' (all four inside MISC_DRAG_FACTOR), and the camera's and the gear's outside it."""
    lifting: float
    fuselage: float
    nose: float
    booms: float
    rotors: float
    camera: float
    gear: float
    lift_booms: float = 0.0  # the lift booms' share of `booms` (no AeroBuildup counterpart: `aero_cross_check`)
    root_delta: float = 0.0  # the blended root's share of `lifting` (`wing_profile_delta`; none in AeroBuildup)

    @property
    def clean(self) -> float:
        return self.lifting + self.fuselage + self.booms + self.rotors

    @property
    def cd0(self) -> float:
        return MISC_DRAG_FACTOR * self.clean + self.camera + self.gear


def parasite_drag_terms(
    wing_area_m2: float,
    tail_area_m2: float,
    profile_cd: float,
    pod: PodShape,
    fuselage_reynolds: float,
    booms: Sequence[BoomSet],
    rotor_count: int,
    rotor_diameter_m: float,
    wing_profile_delta: float = 0.0,
    camera_open_m2: float = 0.0,
    gear_drag_m2: float = 0.0,
) -> ParasiteDrag:
    """CD0 referenced to wing area by term: lifting surfaces + fuselage + boom tubes + stopped lift rotors, times misc
    factor. The booms see the fuselage's Reynolds number per metre, applied to their own length.
    `wing_profile_delta` is the blended root's addition to the wing's profile drag (`wing_profile_drag_delta`,
    referenced to the wing area; the tails keep the base polar). `camera_open_m2`: how much of a camera stands out of a
    flat pod (`camera_fit.camera_open_m2`), outside that factor (`camera_drag_area_m2`). `gear_drag_m2`: the landing
    gear's drag area in the open (`gear_drag.sizing_gear_drag_m2`), outside that factor too, which names no gear."""
    lifting: float = profile_cd * (wing_area_m2 + tail_area_m2) / wing_area_m2 + wing_profile_delta
    fuselage: float = fuselage_drag_ratio(pod, fuselage_reynolds, wing_area_m2)
    reynolds_per_m: float = fuselage_reynolds / pod.length_m
    boom_drag: float = sum(boom_drag_area_ratio(b, reynolds_per_m, wing_area_m2) for b in booms)
    lift_booms: float = sum(boom_drag_area_ratio(b, reynolds_per_m, wing_area_m2)
                            for b in booms if b.name == "lift_booms")
    rotors: float = rotor_count * STOPPED_ROTOR_DRAG_COEFF * rotor_diameter_m**2 / wing_area_m2
    clean: float = lifting + fuselage + boom_drag + rotors
    camera: float = (0.0 if camera_open_m2 <= 0.0
                     else camera_drag_area_m2(camera_open_m2, clean * wing_area_m2) / wing_area_m2)
    return ParasiteDrag(lifting, fuselage, nose_drag_area_m2(pod) / wing_area_m2, boom_drag, rotors, camera,
                        gear_drag_m2 / wing_area_m2, lift_booms, wing_profile_delta)


def parasite_drag_coefficient(*args: Any, **kwargs: Any) -> float:
    """CD0 referenced to wing area (`parasite_drag_terms`, the same arguments)."""
    return parasite_drag_terms(*args, **kwargs).cd0


def lift_to_drag(cl: float, cd0: float, k: float) -> float:
    return cl / (cd0 + k * cl**2)
