"""Gust loads: CS-VLA 341 load factor (Pratt), CS-VLA 425/443 tail increments, V-tail panel components.

All speeds are EAS (m/s) at sea-level density (the builder-check decision); formulas are CS-VLA Amdt 1 (EASA,
Nov 2018) in SI. Figures come from `gust_basis`, never restated here.
"""

import math
from dataclasses import dataclass
from typing import Final, Literal, Optional

from src.schemas.state import SizingOutput
from src.tools.sizing.aero_model import air_properties
from src.tools.structures.gust_basis import (
    GUST_UDE_AT_VC_MS,
    GUST_UDE_AT_VCMAX_MS,
    KG_DENOMINATOR_OFFSET,
    KG_NUMERATOR,
    design_speeds,
)
from src.units import G0

__all__ = [
    "DOWNWASH_FACTOR", "FIN_END_PLATE_FACTOR", "KGT_UPPER_BOUND", "WingGustBasis", "WingGustCase",
    "gust_alleviation_factor", "gust_load_factor", "gust_mass_ratio", "htail_gust_increment_n", "panel_gust_load_n",
    "pratt_load_factor", "tail_lift_slope_per_rad", "vtail_gust_increment_n", "wing_gust_basis", "wing_gust_cases",
]

RHO0: Final[float] = air_properties(0.0)[0]  # sea-level density, the same as tubes.SEA_LEVEL_DENSITY_KG_M3
FIN_END_PLATE_FACTOR: Final[float] = 1.55  # Raymer end-plate factor on a fin's aspect ratio (as flight_model used)
# FLAGGED ESTIMATE: no downwash model exists; (1 - d eps/d alpha) = 1 is conservative, as
# load_case_basis.GUST_METHOD_BASIS records.
DOWNWASH_FACTOR: Final[float] = 1.0
# FLAGGED ESTIMATE: CS-VLA 443 K_gt = 0.88 mu_gt/(5.3 + mu_gt) tends to its numerator as mu_gt -> infinity. No layout
# inertia estimate exists when the kit is planned (the CAD inertia comes after it), so the conservative bound is used.
KGT_UPPER_BOUND: Final[float] = KG_NUMERATOR
_HELMBOLD_OFFSET: Final[float] = 2.0  # a = 2 pi AR / (2 + sqrt(AR^2 + 4)), Helmbold, low sweep
_HELMBOLD_SQUARE_OFFSET: Final[float] = 4.0
_HALF: Final[float] = 0.5
_MU_NUMERATOR: Final[float] = 2.0  # mu_g = 2 (M/S) / (rho c a)


def _helmbold_slope(aspect_ratio: float) -> float:
    """Finite-wing lift slope per rad (Helmbold, low sweep)."""
    if not (math.isfinite(aspect_ratio) and aspect_ratio > 0.0):
        raise ValueError(f"The aspect ratio must be a finite positive number, got {aspect_ratio!r}.")
    root = math.sqrt(aspect_ratio**2 + _HELMBOLD_SQUARE_OFFSET)
    return 2.0 * math.pi * aspect_ratio / (_HELMBOLD_OFFSET + root)


@dataclass(frozen=True)
class WingGustBasis:
    """What CS-VLA 341 needs of the wing: mass, area, mean chord, aspect ratio and cruise speed (EAS)."""

    mtow_kg: float
    wing_area_m2: float
    mean_chord_m: float
    aspect_ratio: float
    v_cruise_ms: float

    @property
    def lift_slope_per_rad(self) -> float:
        """Wing-only slope (Helmbold): CS-VLA 341 allows it when the tails are treated separately."""
        return _helmbold_slope(self.aspect_ratio)

    @property
    def wing_loading_kg_m2(self) -> float:
        return self.mtow_kg / self.wing_area_m2


def wing_gust_basis(sizing: SizingOutput) -> WingGustBasis:
    if sizing.v_cruise_ms is None:
        raise ValueError("The sizing record carries no cruise speed, so the gust loads cannot be computed.")
    return WingGustBasis(sizing.mtow_kg, sizing.wing_area_m2, sizing.mean_chord_m, sizing.aspect_ratio,
                         sizing.v_cruise_ms)


def gust_mass_ratio(wing_loading_kg_m2: float, mean_chord_m: float, lift_slope_per_rad: float) -> float:
    """mu_g = 2 (M/S) / (rho0 c a) (CS-VLA 341)."""
    return _MU_NUMERATOR * wing_loading_kg_m2 / (RHO0 * mean_chord_m * lift_slope_per_rad)


def gust_alleviation_factor(mass_ratio: float) -> float:
    """K_g = 0.88 mu_g / (5.3 + mu_g) (CS-VLA 341)."""
    return KG_NUMERATOR * mass_ratio / (KG_DENOMINATOR_OFFSET + mass_ratio)


def pratt_load_factor(wing_loading_kg_m2: float, mean_chord_m: float, lift_slope_per_rad: float, speed_ms: float,
                      gust_ms: float) -> float:
    """n = 1 + 0.5 rho0 V a K_g U / (M g / S) (CS-VLA 341), V taken as EAS."""
    kg = gust_alleviation_factor(gust_mass_ratio(wing_loading_kg_m2, mean_chord_m, lift_slope_per_rad))
    return 1.0 + _HALF * RHO0 * speed_ms * lift_slope_per_rad * kg * gust_ms / (wing_loading_kg_m2 * G0)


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
    return WingGustCase(label, speed_ms, gust_ms, gust_load_factor(basis, speed_ms, gust_ms), kg)


def wing_gust_cases(basis: WingGustBasis) -> tuple[WingGustCase, WingGustCase]:
    """V_C with the V_C gust and V_Cmax with the V_Cmax gust (AEP-83 UL5.3 values, see gust_basis)."""
    speeds = design_speeds(basis.v_cruise_ms)
    return (_case(basis, "V_C", speeds.v_c_ms, GUST_UDE_AT_VC_MS),
            _case(basis, "V_Cmax", speeds.v_cmax_ms, GUST_UDE_AT_VCMAX_MS))


def _tail_increment_n(kg: float, case: WingGustCase, lift_slope_per_rad: float, area_m2: float,
                      gust_ms: Optional[float]) -> float:
    gust = case.gust_ms if gust_ms is None else gust_ms
    return _HALF * RHO0 * kg * gust * case.speed_ms * lift_slope_per_rad * area_m2


def htail_gust_increment_n(case: WingGustCase, lift_slope_per_rad: float, area_m2: float,
                           gust_ms: Optional[float] = None) -> float:
    """CS-VLA 425 in SI: 0.5 rho0 K_g U V a_ht S_ht (1 - d eps/d alpha), K_g the wing's."""
    return _tail_increment_n(case.alleviation, case, lift_slope_per_rad, area_m2, gust_ms) * DOWNWASH_FACTOR


def vtail_gust_increment_n(case: WingGustCase, lift_slope_per_rad: float, area_m2: float,
                           gust_ms: Optional[float] = None) -> float:
    """CS-VLA 443 with K_gt = KGT_UPPER_BOUND."""
    return _tail_increment_n(KGT_UPPER_BOUND, case, lift_slope_per_rad, area_m2, gust_ms)


def tail_lift_slope_per_rad(span_m: float, area_m2: float, is_fin: bool) -> float:
    """Helmbold on span^2/area; a fin's aspect ratio is multiplied by FIN_END_PLATE_FACTOR."""
    aspect = span_m**2 / area_m2
    return _helmbold_slope(FIN_END_PLATE_FACTOR * aspect if is_fin else aspect)


def panel_gust_load_n(case: WingGustCase, dihedral_deg: float, panel_area_m2: float,
                      lift_slope_per_rad: float) -> float:
    """Panel-normal gust load: max(425 on U |cos G|, 443 on U |sin G|); a flat panel is pure 425, a fin pure 443."""
    gamma = math.radians(dihedral_deg)
    horizontal = htail_gust_increment_n(case, lift_slope_per_rad, panel_area_m2, abs(math.cos(gamma)) * case.gust_ms)
    vertical = vtail_gust_increment_n(case, lift_slope_per_rad, panel_area_m2, abs(math.sin(gamma)) * case.gust_ms)
    return max(horizontal, vertical)
