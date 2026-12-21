"""NACA TN 4197 (Martin, 1958) flutter estimate checked against AEP-83 UL.8 (1.22 V_D).

Eq. 12 gives the effective shear modulus G_E of a panel from its measured GJ, Eq. 19 the flutter parameter X, and
Eq. 18 the flutter speed: (Vf/a)^2 = G_E / [X (lambda + 1)/2 (p/p0)]. The figures live in gust_basis.
"""

import functools
import math
import re
from dataclasses import dataclass
from typing import Final

import aerosandbox as asb

from src.tools.aero_cad.airfoil_geometry import AirfoilShape
from src.tools.fabrication.load_case_basis import PSI_TO_PA
from src.tools.sizing.aero_model import air_properties, speed_of_sound_ms
from src.tools.structures.gust_basis import (
    FLUTTER_MARGIN_ON_VD,
    ISA_SEA_LEVEL_PRESSURE_PA,
    TN4197_GE_FACTOR,
    TN4197_PANEL_AR_RANGE,
    TN4197_THICKNESS_RANGE,
    TN4197_X_COEFF_PSI,
    design_speeds,
)

__all__ = [
    "MID_SPAN", "NACA_FOUR_DIGIT_BASIS", "WING_SURFACE", "FlutterEstimate", "PanelGeometry", "comparison_text",
    "effective_shear_modulus_pa", "estimate_flutter", "flutter_parameter_pa", "flutter_speed_ms", "flutter_text",
    "in_calibrated_range", "pressure_ratio", "required_flutter_speed_ms", "section_thickness_ratio",
]

X_AR_OFFSET: float = 2.0  # Eq. 19: X = 39.3 A^3 / ((t/c)^3 (A + 2))
MID_SPAN: Final[float] = 0.5  # TN 4197: chord and GJ at the panel's 50 % station
WING_SURFACE: Final[str] = "wing"
NACA_FOUR_DIGIT_BASIS: Final[str] = (
    "NACA Report 460 (Jacobs, Ward & Pinkerton, 1933): a NACA four-digit section's last two digits are its maximum "
    "thickness in percent of chord. The defining thickness polynomial itself peaks about 0.03 % of t above it, so the "
    "measured coordinates read e.g. 10.003 % for a NACA 0010; TN 4197's range is checked on the designated value.")
PERCENT: Final[float] = 100.0
_NACA_FOUR_DIGIT = re.compile(r"naca\s*(\d)(\d)(\d{2})", re.IGNORECASE)


def section_thickness_ratio(airfoil: AirfoilShape) -> float:
    """t/c for TN 4197: a NACA four-digit section's designated thickness (NACA_FOUR_DIGIT_BASIS), else the measured
    maximum thickness of the coordinates."""
    match = _NACA_FOUR_DIGIT.fullmatch(airfoil.name.strip())
    return int(match.group(3)) / PERCENT if match else airfoil.thickness_ratio


def _require_positive(name: str, value: float) -> None:
    if not (math.isfinite(value) and value > 0.0):
        raise ValueError(f"{name} must be a finite positive number, got {value!r}.")


@dataclass(frozen=True)
class PanelGeometry:
    """One exposed panel: span `length_m`, chord at mid-span `mid_chord_m`, thickness ratio and taper ratio."""

    length_m: float
    mid_chord_m: float
    thickness_ratio: float
    taper_ratio: float

    def __post_init__(self) -> None:
        for name in ("length_m", "mid_chord_m", "thickness_ratio", "taper_ratio"):
            _require_positive(name, getattr(self, name))

    @property
    def aspect_ratio(self) -> float:
        """TN 4197's panel aspect ratio A = L / c(0.50)."""
        return self.length_m / self.mid_chord_m


def effective_shear_modulus_pa(gj_nm2: float, chord_m: float, thickness_m: float) -> float:
    """Eq. 12: G_E = 6 GJ / (c t^3), in Pa."""
    for name, value in (("gj_nm2", gj_nm2), ("chord_m", chord_m), ("thickness_m", thickness_m)):
        _require_positive(name, value)
    return TN4197_GE_FACTOR * gj_nm2 / (chord_m * thickness_m**3)


def flutter_parameter_pa(aspect_ratio: float, thickness_ratio: float) -> float:
    """Eq. 19: X = 39.3 A^3 / ((t/c)^3 (A + 2)), converted from psi to Pa."""
    _require_positive("aspect_ratio", aspect_ratio)
    _require_positive("thickness_ratio", thickness_ratio)
    x_psi = TN4197_X_COEFF_PSI * aspect_ratio**3 / (thickness_ratio**3 * (aspect_ratio + X_AR_OFFSET))
    return x_psi * PSI_TO_PA


# The ISA lookups below are pure in the altitude and memoised: the spar choice estimates flutter for every candidate
# tube at the same altitude, and rebuilding the atmosphere four times per estimate made the EPP sizing ~2.4x slower
# per solver evaluation than before the flutter check (gust-flutter diagnosis 2026-12-21, epp-guard-evals-2.log).
@functools.lru_cache(maxsize=None)
def pressure_ratio(altitude_m: float) -> float:
    """ISA p/p0 at the altitude."""
    return float(asb.Atmosphere(altitude=altitude_m).pressure()) / ISA_SEA_LEVEL_PRESSURE_PA


@functools.lru_cache(maxsize=None)
def _density_kg_m3(altitude_m: float) -> float:
    """ISA density at the altitude (`air_properties`, no temperature offset)."""
    return air_properties(altitude_m)[0]


_speed_of_sound_ms = functools.lru_cache(maxsize=None)(speed_of_sound_ms)


def flutter_speed_ms(g_e_pa: float, panel: PanelGeometry, altitude_m: float) -> float:
    """Eq. 18 flutter speed (true airspeed, m/s) at the altitude, from the ISA speed of sound and p/p0."""
    _require_positive("g_e_pa", g_e_pa)
    x_pa = flutter_parameter_pa(panel.aspect_ratio, panel.thickness_ratio)
    taper_term = (panel.taper_ratio + 1.0) / 2.0
    mach_squared = g_e_pa / (x_pa * taper_term * pressure_ratio(altitude_m))
    return _speed_of_sound_ms(altitude_m) * math.sqrt(mach_squared)


def in_calibrated_range(panel: PanelGeometry) -> bool:
    """True when the panel AR and t/c lie inside TN 4197's Fig. 4 ranges (inclusive at both ends).

    The comparison is exact on purpose: a tolerance would silently widen the TN's calibrated range, and an edge panel
    whose AR is exactly representable (e.g. 0.75 m / 0.25 m = 3.0) lands on the edge.
    """
    ar_min, ar_max = TN4197_PANEL_AR_RANGE
    t_min, t_max = TN4197_THICKNESS_RANGE
    return ar_min <= panel.aspect_ratio <= ar_max and t_min <= panel.thickness_ratio <= t_max


def required_flutter_speed_ms(v_cruise_ms: float, altitude_m: float) -> float:
    """1.22 V_D (V_D as EAS) converted to true airspeed at the altitude by sqrt(rho0 / rho)."""
    v_d_eas = design_speeds(v_cruise_ms).v_d_ms
    return FLUTTER_MARGIN_ON_VD * v_d_eas * math.sqrt(_density_kg_m3(0.0) / _density_kg_m3(altitude_m))


@dataclass(frozen=True)
class FlutterEstimate:
    """One surface's flutter speed against its requirement; `gated` is True inside the TN's calibrated range."""

    surface: str
    flutter_speed_ms: float
    required_ms: float
    gated: bool
    panel: PanelGeometry
    gj_nm2: float
    altitude_m: float

    @property
    def margin(self) -> float:
        return self.flutter_speed_ms / self.required_ms

    @property
    def passes(self) -> bool:
        return self.flutter_speed_ms >= self.required_ms

    @property
    def shortfall_ms(self) -> float:
        return max(0.0, self.required_ms - self.flutter_speed_ms)


def flutter_text(estimate: FlutterEstimate) -> str:
    """One estimate against its requirement, e.g. "flutter 41.2 m/s < 1.22 V_D 45.0 m/s (TAS at 3000 m), short by
    3.8 m/s (NACA TN 4197 Eq. 18, estimate)"."""
    return comparison_text(estimate.flutter_speed_ms, estimate.required_ms, estimate.altitude_m)


def comparison_text(flutter_speed_ms: float, required_ms: float, altitude_m: float) -> str:
    """`flutter_text` from the figures alone (the critic's flutter gate reads them off a saved record)."""
    passes = flutter_speed_ms >= required_ms
    relation = ">=" if passes else "<"
    short = "" if passes else f", short by {required_ms - flutter_speed_ms:.1f} m/s"
    return (f"flutter {flutter_speed_ms:.1f} m/s {relation} {FLUTTER_MARGIN_ON_VD:g} V_D {required_ms:.1f} m/s "
            f"(TAS at {altitude_m:.0f} m){short} (NACA TN 4197 Eq. 18, estimate)")


def estimate_flutter(surface: str, gj_nm2: float, panel: PanelGeometry, v_cruise_ms: float,
                     altitude_m: float) -> FlutterEstimate:
    """G_E from GJ at the panel's mid chord and thickness, then Eq. 18 against 1.22 V_D (TAS at the altitude)."""
    if not math.isfinite(altitude_m):
        raise ValueError(f"The altitude must be a finite number, got {altitude_m!r} m.")
    g_e = effective_shear_modulus_pa(gj_nm2, panel.mid_chord_m, panel.thickness_ratio * panel.mid_chord_m)
    return FlutterEstimate(
        surface=surface,
        flutter_speed_ms=flutter_speed_ms(g_e, panel, altitude_m),
        required_ms=required_flutter_speed_ms(v_cruise_ms, altitude_m),
        gated=in_calibrated_range(panel),
        panel=panel,
        gj_nm2=gj_nm2,
        altitude_m=altitude_m,
    )
