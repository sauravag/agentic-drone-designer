"""Sourced figures and design speeds for the gust loads, flutter estimate and crosswind cases.

Every figure has a `<NAME>_BASIS` string quoting its clause. Sources, verified 2026-12-16
(docs/research/2026-12-16-gust-flutter-sources.md):
- NATO AEP-83 (STANAG 4703) Ed. A v1, Ratification Draft 1 (promulgation letter 4 Sep 2014), the only public text:
  https://assets.publishing.service.gov.uk/media/5a7ec5c940f0b62305b83155/20140916-STANAG-4703_AEP-83_A__1_.pdf.
  Ed. B (2016) and Ed 3 (2023) are not public, so their clause numbers and values may differ. AEP-83 numbers its
  clauses UL.x and has no Pratt formula, no tail-gust clause and no V_D/V_C ratio; CS-VLA is the stated fallback.
- EASA CS-VLA Amdt 1 (Nov 2018, ED Decision 2003/18/RM): https://www.easa.europa.eu/en/downloads/66874/en.
- NACA TN 4197, D.J. Martin, Feb 1958: https://ntrs.nasa.gov/citations/19930085030.
This module imports nothing from `src.tools.fabrication` (sizing imports it); V_D reuses `aero_model.VNE_TO_CRUISE`,
whose basis is `load_case_basis.ENVELOPE_SPEED_BASIS`.
"""

import math
from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.requirements import OperationalRequirements
from src.tools.sizing.aero_model import VNE_TO_CRUISE

__all__ = [
    "AEP83_EDITION", "CROSSWIND_KT", "CROSSWIND_KT_BASIS", "CROSSWIND_MS", "CROSSWIND_MS_BASIS",
    "DesignSpeeds", "FLUTTER_MARGIN_ON_VD", "FLUTTER_MARGIN_ON_VD_BASIS", "GUST_GRADIENT_CHORDS",
    "GUST_GRADIENT_CHORDS_BASIS", "GUST_LIFT_OVERSHOOT", "GUST_LIFT_OVERSHOOT_BASIS", "GUST_UDE_AT_VCMAX_MS",
    "NEGATIVE_CL_MAX", "NEGATIVE_CL_MAX_BASIS",
    "GUST_UDE_AT_VCMAX_MS_BASIS", "GUST_UDE_AT_VC_MS",
    "GUST_UDE_AT_VC_MS_BASIS", "ISA_SEA_LEVEL_PRESSURE_PA", "ISA_SEA_LEVEL_PRESSURE_PA_BASIS",
    "KG_DENOMINATOR_OFFSET", "KG_DENOMINATOR_OFFSET_BASIS", "KG_NUMERATOR", "KG_NUMERATOR_BASIS", "KNOT_MS",
    "KNOT_MS_BASIS", "TN4197_GE_FACTOR", "TN4197_GE_FACTOR_BASIS", "TN4197_PANEL_AR_RANGE",
    "TN4197_PANEL_AR_RANGE_BASIS", "TN4197_THICKNESS_RANGE", "TN4197_THICKNESS_RANGE_BASIS",
    "TN4197_X_COEFF_PSI", "TN4197_X_COEFF_PSI_BASIS", "ULTIMATE_FOS_HAZARDOUS", "ULTIMATE_FOS_HAZARDOUS_BASIS",
    "VCMAX_TO_VD", "VCMAX_TO_VD_BASIS", "default_service_ceiling_m", "design_speeds", "figures", "fos_warning",
]

AEP83_EDITION: Final[str] = "AEP-83 Ed. A v1, Ratification Draft 1 (2014)"

# ------------------------------------------------------------------------------------------------- gust speeds ---
GUST_UDE_AT_VC_MS: Final[float] = 15.2
GUST_UDE_AT_VC_MS_BASIS: Final[str] = (
    "AEP-83 Ed. A v1, Ratification Draft 1 (2014), UL5.3 (gust): symmetrical vertical and lateral gusts in level "
    "flight; default values apply 'in absence of an alternative compelling rationale'. At V_C: +/-15.2 m/s (50 fps) "
    "from sea level to 6096 m; 'the same values should be used for lateral gust'. These are Ed A's values (Ed B 2016 "
    "and Ed 3 2023 are not public). UL5.3 allows a linear reduction above 6096 m (to 7.6 m/s at 15,240 m); it is "
    "not applied here (conservative). CS-VLA 333(c) gives 15.24 m/s at V_C; AEP-83 is used as the primary source."
)
GUST_UDE_AT_VCMAX_MS: Final[float] = 7.6
GUST_UDE_AT_VCMAX_MS_BASIS: Final[str] = (
    "AEP-83 Ed. A v1, Ratification Draft 1 (2014), UL5.3 (gust): at V_Cmax (not V_D) +/-7.6 m/s (25 fps) from sea "
    "level to 6096 m; 'the same values should be used for lateral gust'. Ed A's value (later editions are not "
    "public). The optional linear reduction above 6096 m (to 3.8 m/s at 15,240 m) is not applied (conservative). "
    "CS-VLA 333(c) gives 7.62 m/s at V_D instead."
)

# The up-gust's cap by the wing's lift (Task 13k, the user's decision of 2026-12-28: "I agree to adopt the gust load
# cap"). A deliberate change of design basis, not a fix: the Pratt formula is linear and has no maximum lift.
GUST_LIFT_OVERSHOOT: Final[float] = 1.25
GUST_LIFT_OVERSHOOT_BASIS: Final[str] = (
    "EASA CS-22 Amendment 3 (Annex to ED Decision 2021/013/R, 15 September 2021), CS 22.341(b) (gust load factors): "
    "'The value of n calculated from the expression given above need not exceed: n = 1.25 (V/V_S1)^2' [Amdt No: "
    "22/3] (p. 39). Backed by NACA Report 997 (P. Donely, 1950), 'Maximum lift coefficient': for a model 'traversing "
    "a sharp-edge gust at its steady-flow maximum lift coefficient, the maximum lift coefficient during the action of "
    "the gust was not limited to the steady-flow value'; Farren's tests gave '30 to 50 percent above the steady-flow "
    "value', and 'a conservative estimate for incompressible-flow conditions is an increase of about 25 percent over "
    "the steady-flow value' (PDF p. 31). Both read from the gust investigation's downloads on 2026-12-28. AEP-83 Ed. A "
    "UL5.3 allows 'an alternative compelling rationale' for its default gusts. CS-22 is written for sailplanes; the "
    "1930s-50s data are at full-scale Reynolds numbers: no small-UAS or low-Reynolds data were found. V_S1 is taken "
    "as the clean wing's stall speed at the mass the case is evaluated at (the sizing's CL_max)."
)
# The down gust's cap (Task 13k fix round 1, review of 13k): stall bounds the TOTAL lift, so the down gust is
# n_down = max(2 - n_Pratt, GUST_LIFT_OVERSHOOT x NEGATIVE_CL_MAX x q / (W/S)) (`gust_loads._case`).
NEGATIVE_CL_MAX: Final[float] = -0.8
NEGATIVE_CL_MAX_BASIS: Final[str] = (
    "EASA CS-22 Amendment 3 (Annex to ED Decision 2021/013/R, 15 September 2021), CS 22.331(d)(1) (symmetrical "
    "flight conditions): 'In the absence of better information, the maximum negative lift coefficient in the normal "
    "configuration may be taken as -0.8' [Amdt No: 22/3] (p. 35), the document whose 22.341(b) caps the up gust "
    "(GUST_LIFT_OVERSHOOT_BASIS); read from the gust investigation's download on 2026-12-28. Applied to the down gust "
    "with the same 1.25 overshoot: stall bounds the total lift, so the capped down gust is the Pratt figure 2 - n or "
    "1.25 x (-0.8) q / (W/S), whichever is nearer zero (not 1 - 1.25 |CL_min| q S / W, which counts the 1 g twice). "
    "The airfoil model's negative sweep is not used: NeuralFoil has not converged at -25 degrees (analysis "
    "confidence 0.02 to 0.16, review of 13k). CS-22 is written for sailplanes; no small-UAS figure was found. The "
    "down manoeuvre keeps n_limit as its magnitude (more conservative than CS-VLA 337(b)'s -1.5)."
)

# ------------------------------------------------------------------------------------------------ design speeds ---
VCMAX_TO_VD: Final[float] = 0.9
VCMAX_TO_VD_BASIS: Final[str] = (
    "AEP-83 Ed. A v1, Ratification Draft 1 (2014), UL2.1 (dive speed): 'the maximum operating speed [V_Cmax] should "
    "be no more than 0.9 the maximum design speed [V_D]'; 0.9 is that upper bound, so V_Cmax = 0.9 V_D. AEP-83 gives "
    "no V_D/V_C ratio. V_D = aero_model.VNE_TO_CRUISE x V_C (1.4; basis load_case_basis.ENVELOPE_SPEED_BASIS), which "
    "satisfies CS-VLA 335 'V_D >= 1.25 V_C'."
)
FLUTTER_MARGIN_ON_VD: Final[float] = 1.22
FLUTTER_MARGIN_ON_VD_BASIS: Final[str] = (
    "AEP-83 Ed. A v1, Ratification Draft 1 (2014), UL.8 (aeroservoelasticity): freedom from flutter, control reversal "
    "and divergence 'in all configurations. A margin >=1.22 V_D should be applied'; footnote 2: flight flutter tests "
    "with excitation could reduce it to 1.15 (not used here); 'simplified analytical or computational conservative "
    "methods may be used'. CS-VLA 629 asks for 1.2 V_D by rational analysis; 1.22 is the stricter."
)
ULTIMATE_FOS_HAZARDOUS: Final[float] = 1.5
ULTIMATE_FOS_HAZARDOUS_BASIS: Final[str] = (
    "AEP-83 Ed. A v1, Ratification Draft 1 (2014), UL2.2/UL2.3 (factors of safety): limit FoS >=1.0; ultimate FoS "
    ">=1.5 for Hazardous or worse failure effect, >=1.25 for other structure (and >=1.25 for control-system hinge "
    "moments). 1.5 is applied as the warning threshold."
)

# ------------------------------------------------------------------------------------- CS-VLA gust load factor ---
KG_NUMERATOR: Final[float] = 0.88
KG_NUMERATOR_BASIS: Final[str] = (
    "CS-VLA Amdt 1 (EASA, Nov 2018) 341 (gust loads, Pratt): n = 1 + (0.5 rho0 V a Kg Ude)/(Mg/S); Kg = "
    "0.88 mu_g/(5.3 + mu_g); mu_g = 2(M/S)/(rho c a); V is EAS (m/s). 0.88 is the numerator."
)
KG_DENOMINATOR_OFFSET: Final[float] = 5.3
KG_DENOMINATOR_OFFSET_BASIS: Final[str] = (
    "CS-VLA Amdt 1 (EASA, Nov 2018) 341 (gust loads, Pratt): Kg = 0.88 mu_g/(5.3 + mu_g). 5.3 is the offset added to "
    "mu_g in the denominator. CS-VLA 425 (horizontal tail) uses Kg; only 443 (vertical tail) "
    "uses Kgt = 0.88 mu_gt/(5.3 + mu_gt), the same form."
)
GUST_GRADIENT_CHORDS: Final[float] = 12.5
GUST_GRADIENT_CHORDS_BASIS: Final[str] = (
    "CS-VLA Amdt 1 (EASA, Nov 2018) 333(c)(2): U = (Ude/2)(1 - cos(2 pi S/(25 c))), S the penetration distance (m), "
    "c the mean chord: a fixed gradient distance of 12.5 c (half the 25 c wavelength)."
)

# ---------------------------------------------------------------------------------------------------- crosswind ---
KNOT_MS: Final[float] = 1852.0 / 3600.0
KNOT_MS_BASIS: Final[str] = "Definition of the knot: 1 kt = 1 nautical mile (1852 m) per hour = 1852/3600 m/s."
CROSSWIND_KT: Final[float] = 10.0
CROSSWIND_KT_BASIS: Final[str] = (
    "CS-VLA 233(a) (Amdt 1, EASA, Nov 2018): no uncontrollable ground looping in 90 degree crosswinds up to "
    "18.5 km/h (10 kt); borrowed: no small-UAS flight-test value was found (ASTM F38 and STANAG 4671 not checked); "
    "AEP-83 asks only for a declared maximum allowable crosswind component, with no number. "
    "MIL-F-8785C Table XI (20 or 30 kt, take-off and landing) is a manned-aircraft figure and is not used."
)
CROSSWIND_MS: Final[float] = CROSSWIND_KT * KNOT_MS
CROSSWIND_MS_BASIS: Final[str] = (
    "CROSSWIND_KT x KNOT_MS (our unit conversion, 10 kt = 5.144 m/s). Source of the 10 kt: CS-VLA Amdt 1 233(a); "
    "borrowed, see CROSSWIND_KT_BASIS. Knot defined as 1852/3600 m/s."
)

# --------------------------------------------------------------------------------------------------- NACA TN 4197 ---
TN4197_X_COEFF_PSI: Final[float] = 39.3
TN4197_X_COEFF_PSI_BASIS: Final[str] = (
    "NACA TN 4197 (D.J. Martin, Feb 1958) Eq. 19 (p. 15): X = 39.3 A^3/((t/c)^3 (A + 2)), in psi (Fig. 4), A the panel "
    "aspect ratio of one exposed panel. Eq. 18: (Vf/a)^2 = G_E/[X ((lambda + 1)/2)(p/p0)]. A 'crude' criterion for "
    "bending-torsion flutter (Theodorsen-Garrick); 39.3 psi is about 2.71e5 Pa (our unit conversion, not in the TN)."
)
TN4197_GE_FACTOR: Final[float] = 6.0
TN4197_GE_FACTOR_BASIS: Final[str] = (
    "NACA TN 4197 (D.J. Martin, Feb 1958) Eq. 12: effective shear modulus G_E = 6 (JG)measured/(c t^3) (psi), with "
    "(JG) measured. 6 is the factor."
)
TN4197_PANEL_AR_RANGE: Final[tuple[float, float]] = (0.5, 3.0)
TN4197_PANEL_AR_RANGE_BASIS: Final[str] = (
    "NACA TN 4197 Fig. 4 covers panel aspect ratio 0.5 to 3.0; the estimate is gated at both ends inclusive. "
    "Applying it to low-AR, swept or tapered panels is 'admittedly stretching the basic formula' (p. 5)."
)
TN4197_THICKNESS_RANGE: Final[tuple[float, float]] = (0.01, 0.10)
TN4197_THICKNESS_RANGE_BASIS: Final[str] = (
    "NACA TN 4197 Fig. 4 covers thickness ratio t/c 1 % to 10 % (0.01 to 0.10); the estimate is gated at both ends "
    "inclusive. The TN's chart is not a guarantee: stall flutter and pitch-bending flutter need different criteria."
)

# ------------------------------------------------------------------------------------------------------- ISA ---
ISA_SEA_LEVEL_PRESSURE_PA: Final[float] = 101325.0
ISA_SEA_LEVEL_PRESSURE_PA_BASIS: Final[str] = (
    "ISA standard sea-level pressure, 101325 Pa (ICAO standard atmosphere; not stated in TN 4197). Used as the p0 of "
    "NACA TN 4197 Eq. 18, where p/p0 is dimensionless."
)


@dataclass(frozen=True)
class DesignSpeeds:
    """Design speeds (m/s, EAS): cruise V_C, dive V_D and maximum operating V_Cmax."""

    v_c_ms: float
    v_d_ms: float
    v_cmax_ms: float


def design_speeds(v_cruise_ms: float) -> DesignSpeeds:
    """V_C = the sized cruise speed, V_D = VNE_TO_CRUISE x V_C, V_Cmax = VCMAX_TO_VD x V_D (AEP-83 UL2.1)."""
    if not (math.isfinite(v_cruise_ms) and v_cruise_ms > 0.0):
        raise ValueError(f"The design cruise speed must be a finite positive number, got {v_cruise_ms!r} m/s.")
    v_d_ms = VNE_TO_CRUISE * v_cruise_ms
    return DesignSpeeds(v_c_ms=v_cruise_ms, v_d_ms=v_d_ms, v_cmax_ms=VCMAX_TO_VD * v_d_ms)


def fos_warning(safety_factor: float) -> Optional[str]:
    """A warning when the ultimate factor of safety is below AEP-83 UL2.3's 1.5, else None."""
    if safety_factor >= ULTIMATE_FOS_HAZARDOUS:
        return None
    return (f"Ultimate factor of safety {safety_factor:g} is below {ULTIMATE_FOS_HAZARDOUS:g}, the AEP-83 UL2.3 "
            f"minimum for structure whose failure is Hazardous or worse ({AEP83_EDITION}).")


def default_service_ceiling_m() -> float:
    """The requirement's default service ceiling (m): the flutter altitude when a record carries none."""
    return float(OperationalRequirements.model_fields["service_ceiling_m"].default)


def figures() -> tuple[tuple[str, float, str], ...]:
    """Every figure here as (name, value, basis); the two (min, max) ranges are listed as _MIN and _MAX."""
    return (
        ("GUST_UDE_AT_VC_MS", GUST_UDE_AT_VC_MS, GUST_UDE_AT_VC_MS_BASIS),
        ("GUST_UDE_AT_VCMAX_MS", GUST_UDE_AT_VCMAX_MS, GUST_UDE_AT_VCMAX_MS_BASIS),
        ("VCMAX_TO_VD", VCMAX_TO_VD, VCMAX_TO_VD_BASIS),
        ("FLUTTER_MARGIN_ON_VD", FLUTTER_MARGIN_ON_VD, FLUTTER_MARGIN_ON_VD_BASIS),
        ("ULTIMATE_FOS_HAZARDOUS", ULTIMATE_FOS_HAZARDOUS, ULTIMATE_FOS_HAZARDOUS_BASIS),
        ("KG_NUMERATOR", KG_NUMERATOR, KG_NUMERATOR_BASIS),
        ("KG_DENOMINATOR_OFFSET", KG_DENOMINATOR_OFFSET, KG_DENOMINATOR_OFFSET_BASIS),
        ("GUST_GRADIENT_CHORDS", GUST_GRADIENT_CHORDS, GUST_GRADIENT_CHORDS_BASIS),
        ("GUST_LIFT_OVERSHOOT", GUST_LIFT_OVERSHOOT, GUST_LIFT_OVERSHOOT_BASIS),
        ("NEGATIVE_CL_MAX", NEGATIVE_CL_MAX, NEGATIVE_CL_MAX_BASIS),
        ("KNOT_MS", KNOT_MS, KNOT_MS_BASIS),
        ("CROSSWIND_KT", CROSSWIND_KT, CROSSWIND_KT_BASIS),
        ("CROSSWIND_MS", CROSSWIND_MS, CROSSWIND_MS_BASIS),
        ("TN4197_X_COEFF_PSI", TN4197_X_COEFF_PSI, TN4197_X_COEFF_PSI_BASIS),
        ("TN4197_GE_FACTOR", TN4197_GE_FACTOR, TN4197_GE_FACTOR_BASIS),
        ("TN4197_PANEL_AR_RANGE_MIN", TN4197_PANEL_AR_RANGE[0], TN4197_PANEL_AR_RANGE_BASIS),
        ("TN4197_PANEL_AR_RANGE_MAX", TN4197_PANEL_AR_RANGE[1], TN4197_PANEL_AR_RANGE_BASIS),
        ("TN4197_THICKNESS_RANGE_MIN", TN4197_THICKNESS_RANGE[0], TN4197_THICKNESS_RANGE_BASIS),
        ("TN4197_THICKNESS_RANGE_MAX", TN4197_THICKNESS_RANGE[1], TN4197_THICKNESS_RANGE_BASIS),
        ("ISA_SEA_LEVEL_PRESSURE_PA", ISA_SEA_LEVEL_PRESSURE_PA, ISA_SEA_LEVEL_PRESSURE_PA_BASIS),
    )
