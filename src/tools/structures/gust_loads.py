"""Gust loads: CS-VLA 341 load factor (Pratt), CS-VLA 425/443 tail increments, V-tail panel components.

All speeds are EAS (m/s) at sea-level density (the builder-check decision); formulas are CS-VLA Amdt 1 (EASA,
Nov 2018) in SI. Figures come from `gust_basis`, never restated here.
"""

import math
from dataclasses import dataclass
from typing import Final, Iterable, Literal, Optional

from src.schemas.state import SizingOutput
from src.tools.sizing.aero_model import air_properties, helmbold_lift_slope
from src.tools.structures.gust_basis import (
    GUST_UDE_AT_VC_MS,
    GUST_UDE_AT_VCMAX_MS,
    KG_DENOMINATOR_OFFSET,
    KG_NUMERATOR,
    design_speeds,
)
from src.units import G0

__all__ = [
    "DOWNWASH_FACTOR", "FIN_END_PLATE_FACTOR", "GUST_RATING_CAVEAT", "KGT_UPPER_BOUND", "WingGustBasis", "WingGustCase",
    "YawGyration",
    "gust_alleviation_factor", "gust_load_factor", "gust_mass_ratio", "gust_velocities_ms", "htail_gust_increment_n",
    "panel_count", "panel_gust_load_n", "pratt_load_factor", "rating_warning", "tail_lift_slope_per_rad",
    "tail_surface_panel_gust_n", "vertical_gust_alleviation", "vtail_gust_increment_n", "wing_gust_basis",
    "wing_gust_cases",
]

# Task 17, user ruling 2026-12-20 ("keep the fast bisection, and say so"): `as_built.gust_rating.search_gust_rating`
# bisects a 0.1 m/s grid, and building is not monotone in the gust (a pack or root step can open a second feasible
# band), so the rating it returns is one at which the kit builds, not necessarily the highest. Every place that shows
# a gust rating says so with this sentence.
GUST_RATING_CAVEAT: Final[str] = ("a gust rating at which the kit builds; the search does not guarantee it is the "
                                  "highest that builds")

RHO0: Final[float] = air_properties(0.0)[0]  # sea-level density, the same as tubes.SEA_LEVEL_DENSITY_KG_M3
FIN_END_PLATE_FACTOR: Final[float] = 1.55  # Raymer end-plate factor on a fin's aspect ratio (as flight_model used)
# FLAGGED ESTIMATE: no downwash model exists; (1 - d eps/d alpha) = 1 is conservative, as
# load_case_basis.GUST_METHOD_BASIS records.
DOWNWASH_FACTOR: Final[float] = 1.0
# CS-VLA 443 K_gt = 0.88 mu_gt/(5.3 + mu_gt) tends to its numerator as mu_gt -> infinity: the conservative fallback
# when no yaw radius of gyration can be estimated (no booked mass breakdown: `vertical_gust_alleviation`).
KGT_UPPER_BOUND: Final[float] = KG_NUMERATOR
_HALF: Final[float] = 0.5
MIRRORED_PANELS: Final[int] = 2  # a mirrored tail surface's panels (`panel_count`)
_MU_NUMERATOR: Final[float] = 2.0  # mu_g = 2 (M/S) / (rho c a)


@dataclass(frozen=True)
class WingGustBasis:
    """What CS-VLA 341 needs of the wing: mass, area, mean chord, aspect ratio and cruise speed (EAS)."""

    mtow_kg: float
    wing_area_m2: float
    mean_chord_m: float
    aspect_ratio: float
    v_cruise_ms: float
    gust_rating_ms: Optional[float] = None  # the design's V_C gust rating (Task 6 decision A); None: the standard's

    @property
    def lift_slope_per_rad(self) -> float:
        """Wing-only slope (Helmbold): CS-VLA 341 allows it when the tails are treated separately."""
        return helmbold_lift_slope(self.aspect_ratio)

    @property
    def wing_loading_kg_m2(self) -> float:
        return self.mtow_kg / self.wing_area_m2


def wing_gust_basis(sizing: SizingOutput) -> WingGustBasis:
    if sizing.v_cruise_ms is None:
        raise ValueError("The sizing record carries no cruise speed, so the gust loads cannot be computed.")
    return WingGustBasis(sizing.mtow_kg, sizing.wing_area_m2, sizing.mean_chord_m, sizing.aspect_ratio,
                         sizing.v_cruise_ms, sizing.gust_rating_ms)


def gust_mass_ratio(wing_loading_kg_m2: float, mean_chord_m: float, lift_slope_per_rad: float) -> float:
    """mu_g = 2 (M/S) / (rho0 c a) (CS-VLA 341)."""
    return _MU_NUMERATOR * wing_loading_kg_m2 / (RHO0 * mean_chord_m * lift_slope_per_rad)


def gust_alleviation_factor(mass_ratio: float) -> float:
    """K_g = 0.88 mu_g / (5.3 + mu_g) (CS-VLA 341)."""
    return KG_NUMERATOR * mass_ratio / (KG_DENOMINATOR_OFFSET + mass_ratio)


def _pratt_n(kg: float, wing_loading_kg_m2: float, lift_slope_per_rad: float, speed_ms: float,
             gust_ms: float) -> float:
    return 1.0 + _HALF * RHO0 * speed_ms * lift_slope_per_rad * kg * gust_ms / (wing_loading_kg_m2 * G0)


def pratt_load_factor(wing_loading_kg_m2: float, mean_chord_m: float, lift_slope_per_rad: float, speed_ms: float,
                      gust_ms: float) -> float:
    """n = 1 + 0.5 rho0 V a K_g U / (M g / S) (CS-VLA 341), V taken as EAS."""
    kg = gust_alleviation_factor(gust_mass_ratio(wing_loading_kg_m2, mean_chord_m, lift_slope_per_rad))
    return _pratt_n(kg, wing_loading_kg_m2, lift_slope_per_rad, speed_ms, gust_ms)


def gust_load_factor(basis: WingGustBasis, speed_ms: float, gust_ms: float) -> float:
    return pratt_load_factor(basis.wing_loading_kg_m2, basis.mean_chord_m, basis.lift_slope_per_rad, speed_ms,
                             gust_ms)


@dataclass(frozen=True)
class WingGustCase:
    """One gust condition: speed (EAS), gust velocity, up-gust load factor and the wing's K_g."""

    label: Literal["V_C", "V_Cmax"]
    speed_ms: float
    gust_ms: float
    load_factor: float
    alleviation: float

    @property
    def q_pa(self) -> float:
        return _HALF * RHO0 * self.speed_ms**2

    @property
    def negative_load_factor(self) -> float:
        """The down gust: 2 - n."""
        return 2.0 - self.load_factor


def _case(basis: WingGustBasis, label: Literal["V_C", "V_Cmax"], speed_ms: float, gust_ms: float) -> WingGustCase:
    kg = gust_alleviation_factor(
        gust_mass_ratio(basis.wing_loading_kg_m2, basis.mean_chord_m, basis.lift_slope_per_rad))
    n = _pratt_n(kg, basis.wing_loading_kg_m2, basis.lift_slope_per_rad, speed_ms, gust_ms)
    return WingGustCase(label, speed_ms, gust_ms, n, kg)


def gust_velocities_ms(rating_ms: Optional[float]) -> tuple[float, float]:
    """(U at V_C, U at V_Cmax): AEP-83 UL5.3's 15.2 / 7.6 m/s, or a rating's V_C gust with V_Cmax's scaled in the
    same proportion (Task 6 decision A: the spec gives V_Cmax's gust no basis of its own; Ed A's 7.6 m/s is half the
    V_C value). A rating must lie in (0, 15.2] m/s."""
    if rating_ms is None:
        return GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS
    if not 0.0 < rating_ms <= GUST_UDE_AT_VC_MS:
        raise ValueError(f"a gust rating must lie in (0, {GUST_UDE_AT_VC_MS}] m/s, got {rating_ms}")
    return rating_ms, GUST_UDE_AT_VCMAX_MS * rating_ms / GUST_UDE_AT_VC_MS


def rating_warning(rating_ms: float) -> str:
    """A gust-rated design's warning (Task 6 decision A): the gate's, the report's and the run warnings' wording, with
    the search's caveat (Task 17 ruling: the rating builds, it is not guaranteed the highest that does)."""
    return f"rated to {rating_ms:.1f} m/s gust, below STANAG 4703's {GUST_UDE_AT_VC_MS:g} m/s ({GUST_RATING_CAVEAT})"


def wing_gust_cases(basis: WingGustBasis) -> tuple[WingGustCase, WingGustCase]:
    """V_C with the V_C gust and V_Cmax with the V_Cmax gust (AEP-83 UL5.3 values, see gust_basis; or the basis's gust
    rating, `gust_velocities_ms`)."""
    speeds = design_speeds(basis.v_cruise_ms)
    at_vc, at_vcmax = gust_velocities_ms(basis.gust_rating_ms)
    return (_case(basis, "V_C", speeds.v_c_ms, at_vc), _case(basis, "V_Cmax", speeds.v_cmax_ms, at_vcmax))


def _tail_increment_n(kg: float, case: WingGustCase, lift_slope_per_rad: float, area_m2: float,
                      gust_ms: Optional[float]) -> float:
    gust = case.gust_ms if gust_ms is None else gust_ms
    return _HALF * RHO0 * kg * gust * case.speed_ms * lift_slope_per_rad * area_m2


def htail_gust_increment_n(case: WingGustCase, lift_slope_per_rad: float, area_m2: float,
                           gust_ms: Optional[float] = None) -> float:
    """CS-VLA 425 in SI: 0.5 rho0 K_g U V a_ht S_ht (1 - d eps/d alpha), K_g the wing's.

    Signed: a negative `gust_ms` (a down gust) gives a negative increment."""
    return _tail_increment_n(case.alleviation, case, lift_slope_per_rad, area_m2, gust_ms) * DOWNWASH_FACTOR


@dataclass(frozen=True)
class YawGyration:
    """CS-VLA 443's mass terms: the aircraft mass M (kg), its yaw radius of gyration K (m) and the distance l_t (m) from
    its CG to the vertical surface's lift centre."""

    mass_kg: float
    radius_m: float
    arm_m: float


def vertical_gust_alleviation(yaw: Optional[YawGyration], area_m2: float, mean_chord_m: float,
                              lift_slope_per_rad: float) -> float:
    """CS-VLA 443: K_gt = 0.88 mu_gt/(5.3 + mu_gt), mu_gt = 2M/(rho0 c_t a_vt S_vt) (K/l_t)^2, for a vertical surface
    of `area_m2`, `mean_chord_m` and `lift_slope_per_rad`; KGT_UPPER_BOUND when `yaw` is None."""
    if yaw is None:
        return KGT_UPPER_BOUND
    if not (yaw.arm_m > 0.0 and yaw.radius_m > 0.0 and yaw.mass_kg > 0.0):
        raise ValueError(f"CS-VLA 443 needs a positive mass, radius of gyration and tail arm, got {yaw}")
    mass_ratio = (_MU_NUMERATOR * yaw.mass_kg / (RHO0 * mean_chord_m * lift_slope_per_rad * area_m2)
                  * (yaw.radius_m / yaw.arm_m) ** 2)
    return gust_alleviation_factor(mass_ratio)


def vtail_gust_increment_n(case: WingGustCase, lift_slope_per_rad: float, area_m2: float,
                           gust_ms: Optional[float] = None, kgt: float = KGT_UPPER_BOUND) -> float:
    """CS-VLA 443 in SI: 0.5 rho0 K_gt U V a_vt S_vt (`vertical_gust_alleviation`; the upper bound by default). Signed
    like `htail_gust_increment_n`."""
    return _tail_increment_n(kgt, case, lift_slope_per_rad, area_m2, gust_ms)


def panel_count(is_symmetric: bool) -> int:
    """Panels of a tail surface: two for a mirrored one (H-tail, V-tail), one for a fin. The one rule the kit, EPP
    sizing and the gust maths share."""
    return MIRRORED_PANELS if is_symmetric else 1


def tail_lift_slope_per_rad(span_m: float, area_m2: float, is_fin: bool) -> float:
    """Helmbold on span^2/area; a fin's aspect ratio is multiplied by FIN_END_PLATE_FACTOR."""
    aspect = span_m**2 / area_m2
    return helmbold_lift_slope(FIN_END_PLATE_FACTOR * aspect if is_fin else aspect)


def panel_gust_load_n(case: WingGustCase, dihedral_deg: float, panel_area_m2: float,
                      lift_slope_per_rad: float, kgt: float = KGT_UPPER_BOUND) -> float:
    """Panel-normal gust load magnitude: max(425 on U |cos G|, 443 on U |sin G| with `kgt`); a flat panel is pure
    425, a fin pure 443. The sign of the case gust is ignored (always >= 0)."""
    gamma = math.radians(dihedral_deg)
    gust = abs(case.gust_ms)
    horizontal = htail_gust_increment_n(case, lift_slope_per_rad, panel_area_m2, abs(math.cos(gamma)) * gust)
    vertical = vtail_gust_increment_n(case, lift_slope_per_rad, panel_area_m2, abs(math.sin(gamma)) * gust, kgt)
    return max(horizontal, vertical)


def tail_surface_panel_gust_n(cases: Iterable[WingGustCase], dihedral_deg: float, area_m2: float, span_m: float,
                              is_symmetric: bool, yaw: Optional[YawGyration] = None) -> float:
    """One panel's gust load (N, normal to it) of a tail surface, the larger over `cases` (`panel_gust_load_n`): the
    surface's whole area and span (tip to tip when mirrored, the fin's height otherwise), half of each on a mirrored
    panel; 0.0 with no case. K_gt is the panel's own (its area, mean chord area / span and slope) on `yaw`, or the
    upper bound without one. The trim balancing load is not added (none is available: `load_case_basis`)."""
    panels = panel_count(is_symmetric)
    slope = tail_lift_slope_per_rad(span_m, area_m2, is_fin=not is_symmetric)
    kgt = vertical_gust_alleviation(yaw, area_m2 / panels, area_m2 / span_m, slope)
    return max((panel_gust_load_n(case, dihedral_deg, area_m2 / panels, slope, kgt) for case in cases), default=0.0)
