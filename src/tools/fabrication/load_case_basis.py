"""Sourced figures for the Step 2 load cases (kit-fix spec 5.5, plan Task 5; rulings K5, K6, K-25 to K-27).

Each figure has a `<NAME>_BASIS` string: the primary source (standard clause or datasheet, with its URL), the date it
was retrieved, what the cited text says, and how the figure is applied. A figure that could not be sourced is None,
and its basis says "not sourced" and what was searched; a None that is a scope decision says "out of scope". The
load-case checks (Tasks 7, 9 and 10) and the EPP impact rules (`structures.foam_impact`, K-26) read these constants.

Sources read on 2026-12-03:
- 14 CFR Part 23, 1-1-11 edition (govinfo.gov, sections 23.335, 23.341, 23.425, 23.473). This is a historical
  edition: Amendment 23-64 (2017) replaced these prescriptive sections with performance rules and consensus-standard
  means of compliance. It is used as a published engineering basis, not as a current requirement. The plan named
  CS-23; the FAR text with the same paragraph numbers was the one retrieved, and the CS-23 text was not.
- NATO AEP-83 (STANAG 4703) "Light Unmanned Aircraft Systems Airworthiness Requirements", Edition A Version 1,
  Ratification Draft 1, for fixed-wing UA of 150 kg or less (assets.publishing.service.gov.uk). It fits the kits'
  size better than Part 23, but it is a ratification draft, its landing case is a drop height that needs the gear's
  stroke, and its numbers match or are slightly below Part 23's (2.12 vs 2.13 m/s sink). Part 23 is therefore the
  primary source where both give a figure, and AEP-83 the cross-check.
- EASA SC Light-UAS Medium Risk 01, 17 December 2020: objective-based, with no landing, gust or speed figures.
- ANC-18 "Design of Wood Aircraft Structures", June 1951 (everyspec.com scan), sections 2.601, 2.611, 2.9050 and
  table 2-13. ANC-18 was used in place of the USDA Wood Handbook: the Forest Products Laboratory server refused the
  Wood Handbook chapter 8 PDF (HTTP 403), and ANC-18 covers aircraft plywood, which the Wood Handbook's bolt rules
  (written for solid wood) do not.
- SpanSet (UK) technical datasheet "Lashing Strap Cam Buckle 125/25" (spanset.com).
- 14 CFR 23.349, 23.333(d) and 23.561, 1-1-11 edition, and ANC-18 tables 2-6 and 2-12, read on 2026-12-23 for the
  wing saddle.
- DuPont "Properties of ZYTEL nylon resins" (Zytel 101 L), read on 2026-12-04 (Task 7, ruling K-47).
"""

import math
from typing import Final, Optional, Union

from src.schemas.fabrication import PSI_TO_PA
from src.tools.sizing.aero_model import VNE_TO_CRUISE
from src.tools.structures import gust_basis
from src.units import G0

__all__ = [
    "ANC18_BIRCH_FSWX_PSI", "ANC18_BIRCH_FTUW_PSI", "ANC18_BIRCH_FTUX_PSI", "BATTERY_STRAPS_PER_PACK",
    "BATTERY_STRAPS_PER_PACK_BASIS", "BATTERY_STRAP_ALLOW_N", "BATTERY_STRAP_ALLOW_N_BASIS", "DESCENT_ROOT",
    "ENVELOPE_SPEED_BASIS", "FAR_23_473_DESCENT_COEFF", "FAR_23_473_MAX_DESCENT_FPS", "FAR_23_473_MIN_DESCENT_FPS",
    "FT_TO_M", "GEAR_SHOCK_EFFICIENCY", "GEAR_SHOCK_EFFICIENCY_BASIS", "GEAR_STROKE_M", "GEAR_STROKE_M_BASIS",
    "GROUND_FRICTION_COEFFICIENT", "GROUND_FRICTION_COEFFICIENT_BASIS", "GUST_DERIVED_VELOCITY_MS",
    "GUST_DERIVED_VELOCITY_MS_BASIS", "GUST_METHOD", "GUST_METHOD_BASIS", "LANDING_LOAD_FACTOR",
    "LANDING_LOAD_FACTOR_BASIS", "LANDING_LOAD_FACTOR_FLOOR", "LANDING_LOAD_FACTOR_FLOOR_BASIS",
    "LANDING_SINK_RATE_FLOOR_MS", "LANDING_SINK_RATE_FLOOR_MS_BASIS", "LANDING_WING_LIFT_FRACTION",
    "LANDING_WING_LIFT_FRACTION_BASIS", "NYLON_BOLT_SHEAR_ALLOW_PA", "NYLON_BOLT_SHEAR_ALLOW_PA_BASIS", "N_PER_DAN",
    "PA66_COND_YIELD_PA", "PA_PER_PSF", "PIN_EDGE_DISTANCE_RATIO", "PIN_EDGE_DISTANCE_RATIO_BASIS",
    "PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA", "PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA_BASIS",
    "PLY_BENDING_RUPTURE_ALONG_GRAIN_PA", "PLY_BENDING_RUPTURE_ALONG_GRAIN_PA_BASIS", "PLY_COMPRESSION_ALLOW_PA",
    "PLY_COMPRESSION_ALLOW_PA_BASIS", "PLY_FACE_CRUSH_ALLOW_PA", "PLY_FACE_CRUSH_ALLOW_PA_BASIS",
    "PLY_ROLLING_SHEAR_ALLOW_PA", "PLY_ROLLING_SHEAR_ALLOW_PA_BASIS", "PLY_TENSILE_ALLOW_PA",
    "PLY_TENSILE_ALLOW_PA_BASIS", "PLY_TENSILE_ALLOW_PSI", "PSI_TO_PA", "SPANSET_CAM_BUCKLE_LC_DAN",
    "UNSYMMETRICAL_WING_LOAD_FRACTION", "UNSYMMETRICAL_WING_LOAD_FRACTION_BASIS", "figures", "landing_load_factor",
    "landing_sink_rate_ms",
]

FT_TO_M: Final[float] = 0.3048  # international foot
PA_PER_PSF: Final[float] = 47.880259  # pascals per pound-force per square foot
N_PER_DAN: Final[float] = 10.0

FigureValue = Optional[Union[float, int, str]]

# ------------------------------------------------------------------------------------------------ landing ---
FAR_23_473_DESCENT_COEFF: Final[float] = 4.4  # V = 4.4 (W/S)^1/4 ft/s, W/S in lb/ft^2
FAR_23_473_MIN_DESCENT_FPS: Final[float] = 7.0
FAR_23_473_MAX_DESCENT_FPS: Final[float] = 10.0
DESCENT_ROOT: Final[float] = 0.25
LANDING_SINK_RATE_FLOOR_MS: Final[float] = FAR_23_473_MIN_DESCENT_FPS * FT_TO_M  # 2.1336 m/s
LANDING_SINK_RATE_FLOOR_MS_BASIS: Final[str] = (
    "14 CFR 23.473(d), 1-1-11 edition (historical; superseded by Amdt 23-64), retrieved 2026-12-03 from "
    "https://www.govinfo.gov/content/pkg/CFR-2011-title14-vol1/pdf/CFR-2011-title14-vol1-sec23-471.pdf: the limit "
    "vertical inertia load factor 'may not be less than that which would be obtained when landing with a descent "
    "velocity (V), in feet per second, equal to 4.4 (W/S)^1/4, except that this velocity need not be more than 10 "
    "feet per second and may not be less than seven feet per second'. This constant is the 7 ft/s floor, 2.1336 m/s; "
    "`landing_sink_rate_ms(W/S)` applies the whole clause. The floor governs while W/S < 6.4 lb/ft^2 (306.7 N/m^2); "
    "G2 is about 3.7 lb/ft^2. Cross-check: NATO AEP-83 (STANAG 4703, fixed-wing UA up to 150 kg, Ed. A v1 "
    "ratification draft) Annex B UL.GL.1 sets the drop height h = 3.6 sqrt(W/S) in, 'but h larger than 9 in', and "
    "9 in falls at sqrt(2 g h) = 2.12 m/s. Applied: the sink speed of the EPP belly landing (ruling K-26: it "
    "replaces the unsourced 1.5 m/s). Recorded for the gear-attachment and battery-retention landing cases, which "
    "were skipped (ruling K-54): no check uses it for them, and the build sheet and report list them as not checked."
)

LANDING_WING_LIFT_FRACTION: Final[float] = 2.0 / 3.0
LANDING_WING_LIFT_FRACTION_BASIS: Final[str] = (
    "14 CFR 23.473(e), 1-1-11 edition (historical; superseded by Amdt 23-64), retrieved 2026-12-03 (govinfo.gov, "
    "same PDF as LANDING_SINK_RATE_FLOOR_MS_BASIS): 'Wing lift not exceeding two-thirds of the weight of the airplane "
    "may be assumed to exist throughout the landing impact and to act through the center of gravity. The ground "
    "reaction load factor may be equal to the inertia load factor minus the ratio of the above assumed wing lift to "
    "the airplane weight.' AEP-83 Annex B 1.2 uses the same 0.67 (n = n_j + 0.67). Applied in landing_load_factor: "
    "inertia factor = ground reaction factor n_j + 2/3."
)

GROUND_FRICTION_COEFFICIENT: Final[float] = 0.5
GROUND_FRICTION_COEFFICIENT_BASIS: Final[str] = (
    "14 CFR 23.561(c)(3)(ii), 1-1-11 edition (historical; superseded by Amdt 23-64), read 2026-12-23 from "
    "https://www.govinfo.gov/content/pkg/CFR-2011-title14-vol1/pdf/CFR-2011-title14-vol1-sec23-561.pdf: a wheels-up "
    "landing is designed 'Assuming, in the absence of a more rational analysis— (i) A downward ultimate inertia force "
    "of 3 g; and (ii) A coefficient of friction of 0.5 at the ground.' Only the friction is used: for the wing "
    "saddle's belly landing (EPP designs, the pad's own mean deceleration) and for a wingtip that touches first, a "
    "stand-in (saddle_checks.WINGTIP_BASIS)."
)

GEAR_SHOCK_EFFICIENCY: Final[float] = 0.5
GEAR_SHOCK_EFFICIENCY_BASIS: Final[str] = (
    "NATO AEP-83 (STANAG 4703) Ed. A v1 ratification draft, Annex B UL.GL.1 1.1, retrieved 2026-12-03 from "
    "https://assets.publishing.service.gov.uk/media/5a7ec5c940f0b62305b83155/20140916-STANAG-4703_AEP-83_A__1_.pdf: "
    "'ef = shock efficiency, and ef x d = 0.5 x d for tire and rubber or spring shocs, or = 0.5 x dtire + 0.65 x "
    "dshock for hydraulic shock absorbers.' The kit's gear is unsprung legs and tyres (no hydraulic strut), so "
    "e_f = 0.5. Applied in landing_load_factor."
)

GEAR_STROKE_M: Final[Optional[float]] = None
GEAR_STROKE_M_BASIS: Final[str] = (
    "Value not sourced (searched 2026-12-03, K-25 research pass): no datasheet for a small fixed-wing UA main gear "
    "(spring-steel, aluminium or composite legs) giving a deflection or stroke at a stated landing weight was found; "
    "UAV gear patents give no figures, and the one published deflection found (UAVOS prepreg main gear spring, 160 mm "
    "at an 1,800 kg test overload, dronelife.com 2025-02-06) is for a far heavier aircraft. AEP-83 Annex B and "
    "23.473 both leave d to the gear's design, and the kit's GearGeometry has no stroke. Without d, "
    "landing_load_factor cannot be evaluated; the gear-attachment case is not checked (skipped, ruling K-54)."
)

LANDING_LOAD_FACTOR: Final[Optional[float]] = None
LANDING_LOAD_FACTOR_BASIS: Final[str] = (
    "Value not sourced as a single figure (searched 2026-12-03): 14 CFR 23.473 (1-1-11 edition, historical), NATO "
    "AEP-83 / STANAG 4703 Ed. A v1 (UL.6.2 and Annex B), EASA SC Light-UAS Medium Risk 01 (17 Dec 2020; "
    "Light-UAS.2305 only says 'The UA must be designed to absorb the kinetic energy of the landing performance'), and "
    "a search for JARUS CS-LUAS, whose text was not found. Every source defines the factor through the gear: AEP-83 "
    "Annex B gives n_j = (h + d/3) / (e_f d), d the gear's total shock travel; `landing_load_factor` implements it "
    "(with h = v^2 / 2g and inertia n = n_j + 2/3) and needs GEAR_STROKE_M, which is not sourced. AEP-83 Annex B "
    "1.2: if n_j exceeds n_max - 0.67, 'all concentrated masses (engine, fuel tanks, ballast, payload, etc.) must be "
    "substantiated for a limit landing load factor of n = n_j + 0.67', which is the battery-retention case."
)

LANDING_LOAD_FACTOR_FLOOR: Final[float] = 2.67
LANDING_LOAD_FACTOR_FLOOR_BASIS: Final[str] = (
    "14 CFR 23.473(g), 1-1-11 edition (historical; superseded by Amdt 23-64), retrieved 2026-12-03 (govinfo.gov, "
    "same PDF as LANDING_SINK_RATE_FLOOR_MS_BASIS): 'No inertia load factor used for design purposes may be less than "
    "2.67, nor may the limit ground reaction load factor be less than 2.0 at design maximum weight, unless these "
    "lower values will not be exceeded in taxiing at speeds up to takeoff speed over terrain as rough as that "
    "expected in service.' A lower bound, not a design value: landing_load_factor returns max(derived, 2.67)."
)


def landing_sink_rate_ms(wing_loading_pa: float) -> float:
    """14 CFR 23.473(d): V = 4.4 (W/S)^1/4 ft/s (W/S in lb/ft^2), no less than 7 and no more than 10 ft/s; in m/s."""
    if wing_loading_pa <= 0.0:
        raise ValueError(f"wing loading must be positive, got {wing_loading_pa} Pa")
    fps = FAR_23_473_DESCENT_COEFF * (wing_loading_pa / PA_PER_PSF) ** DESCENT_ROOT
    return min(max(fps, FAR_23_473_MIN_DESCENT_FPS), FAR_23_473_MAX_DESCENT_FPS) * FT_TO_M


def landing_load_factor(sink_rate_ms: float, stroke_m: float, shock_efficiency: float = GEAR_SHOCK_EFFICIENCY) -> float:
    """The limit inertia load factor at landing (AEP-83 Annex B UL.GL.1, 23.473(e) and (g)): ground reaction
    n_j = (h + d/3) / (e_f d) with the drop height h = v^2 / 2g, plus the 2/3 wing lift, and at least 2.67."""
    if sink_rate_ms <= 0.0 or stroke_m <= 0.0 or shock_efficiency <= 0.0:
        raise ValueError(f"sink rate, stroke and efficiency must be positive, got {sink_rate_ms}, {stroke_m}, "
                         f"{shock_efficiency}")
    drop_height_m = sink_rate_ms**2 / (2.0 * G0)
    ground_reaction = (drop_height_m + stroke_m / 3.0) / (shock_efficiency * stroke_m)
    return max(ground_reaction + LANDING_WING_LIFT_FRACTION, LANDING_LOAD_FACTOR_FLOOR)


# ---------------------------------------------------------------------------------------- envelope speed ---
ENVELOPE_SPEED_BASIS: Final[str] = (
    "aero_model.VNE_TO_CRUISE = 1.4 is NOT a clause figure; it is a retained margin above the sourced minimum (ruling "
    "K-27). The sourced relation is 14 CFR 23.335(b)(1), 1-1-11 edition (historical; superseded by Amdt 23-64), "
    "retrieved 2026-12-03 from https://www.govinfo.gov/content/pkg/CFR-2011-title14-vol1/pdf/"
    "CFR-2011-title14-vol1-sec23-335.pdf: 'VD/MD may not be less than 1.25 VC/MC'. 1.4 V_cruise exceeds it. "
    "23.335(b)(2)(i), 'VD (in knots) may not be less than— (i) 1.40 Vc min', is not applied: it ties V_D to V_C min = "
    "33 sqrt(W/S) kt (23.335(a)), a manned-aircraft wing-loading formula (about 89 kt V_D for G2), not to the design "
    "cruise speed. NATO AEP-83 (STANAG 4703) UL2.1 for UA: 'the maximum operating speed should be no more than 0.9 "
    "the maximum design speed' (V_D >= 1.11 V_C,max), which 1.4 V_cruise meets while V_C,max <= 1.26 V_cruise. "
    "Despite its name, the constant gives the design dive speed V_D for loads (V_D = 1.4 V_cruise); the never-exceed "
    "speed is lower, V_NE <= 0.9 V_D (23.1505(a), cited by the Task 5 review, not retrieved here). Recorded for a "
    "later cruise-torsion case (q at V_D = VNE_TO_CRUISE x V_cruise as the envelope speed); that case was skipped "
    "(ruling K-54), so no check uses it now, and the build sheet and report list it as not checked."
)

# ------------------------------------------------------------------------------------------------- gusts ---
GUST_DERIVED_VELOCITY_MS: Final[float] = gust_basis.GUST_UDE_AT_VC_MS  # 15.2 m/s, AEP-83 Ed A
GUST_DERIVED_VELOCITY_MS_BASIS: Final[str] = (
    "gust_basis.GUST_UDE_AT_VC_MS (sources verified 2026-12-16, docs/research/2026-12-16-gust-flutter-sources.md): "
    "NATO AEP-83 (STANAG 4703) Ed A v1, Ratification Draft 1 (2014), UL5.3: gusts of 15.2 m/s (50 fps) at V_C, "
    "vertical and lateral, from sea level to 6096 m. These are Ed A's values (Ed B 2016 and Ed 3 2023 are not "
    "public). 14 CFR 23.333(c)(1)(i), 1-1-11 edition (historical), retrieved 2026-12-03 from "
    "https://www.govinfo.gov/content/pkg/CFR-2011-title14-vol1/pdf/CFR-2011-title14-vol1-sec23-333.pdf, gives "
    "'50 f.p.s. at VC' (15.24 m/s) and CS-VLA 333(c) 15.24 m/s; AEP-83's 15.2 m/s is used. The wing and tail gust "
    "cases read it through gust_basis; a gust-rated design uses its rating instead (gust_loads.gust_velocities_ms)."
)

GUST_METHOD: Final[str] = "CS-VLA 341 (Pratt), 425, 443"
GUST_METHOD_BASIS: Final[str] = (
    "Checked since 2026-12-18 (gust-flutter plan, Tasks 6 and 7). "
    "AEP-83 Ed A UL5.3 gives the gust speeds but no load formula (loads are found 'in a rational or conservative "
    "manner') and lists CS-VLA among its source documents, so the loads follow EASA CS-VLA Amdt 1 (Nov 2018; "
    "sources verified 2026-12-16, docs/research/2026-12-16-gust-flutter-sources.md). "
    "The wing spar, socket, pin and wing-box plates take the CS-VLA 341 (Pratt) gust load factor at V_C and V_Cmax. "
    "Each tail panel takes the larger of its R35 load and its gust increment at V_C and V_Cmax: CS-VLA 425 on "
    "the vertical gust with the wing's K_g and a downwash factor of 1 (conservative), CS-VLA 443 on the lateral gust "
    "with K_gt = 0.88 mu_gt/(5.3 + mu_gt), mu_gt = 2M/(rho c_t a_vt S_vt)(K/l_t)^2, a V-tail panel on the "
    "panel-normal components of both (|cos G| and |sin G|), whichever is larger. "
    "The yaw radius of gyration K is an estimate from the masses sizing booked, placed on the layout (wing and tails "
    "as uniform strips across their spans, booms as uniform rods, the propulsion at the propeller and everything "
    "else along the fuselage), because the CAD inertia exists only after the kit is planned; with no booked mass "
    "breakdown, and for the EPP tail spars that sizing books before its breakdown exists, K_gt takes its upper bound "
    "0.88 (conservative). "
    "The tail boom and the tail spars, built-up and EPP, carry that panel load. "
    "CS-VLA 425 adds the increment to the balancing tail load; no trim balancing load is available when the kit is "
    "planned, so the balancing load is not included and the gust increment stands alone. "
    "A gust-rated design uses its rated gust for the wing and the tails alike. "
    "Not checked: CS-VLA 425's flap-extended gust at V_F and wing loads from a lateral gust (sideslip)."
)

# ---------------------------------------------------------------------------------- unsymmetrical wing load ---
UNSYMMETRICAL_WING_LOAD_FRACTION: Final[float] = 0.75
UNSYMMETRICAL_WING_LOAD_FRACTION_BASIS: Final[str] = (
    "14 CFR 23.349(a)(2), 1-1-11 edition (historical; superseded by Amdt 23-64), read 2026-12-23 from "
    "https://www.govinfo.gov/content/pkg/CFR-2011-title14-vol1/pdf/CFR-2011-title14-vol1-sec23-349.pdf: 'For normal, "
    "utility, and commuter categories, in Condition A, assume that 100 percent of the semispan wing airload acts on "
    "one side of the airplane and 75 percent of this load acts on the other side.' (Acrobatic category: 60 percent, "
    "23.349(a)(1).) Condition A in the diagram of 23.333(d) is the positive manoeuvre at V_A, not the gust point. "
    "Applied to the wing saddle: 25 percent of the wing's centre moment rolls it, the gust's moment included. The rule"
    " does not ask for that. It is deliberately conservative (coordinator's ruling, 2026-12-23), because a bolted "
    "saddle has no known example on a comparable aircraft. US rule text; the CS-VLA 349 text could not be retrieved. "
    "Not applied: 23.349(b), the aileron case at two thirds of the manoeuvring load factor."
)

# --------------------------------------------------------------------------------------- pin and plate holes ---
PIN_EDGE_DISTANCE_RATIO: Final[float] = 2.5
PIN_EDGE_DISTANCE_RATIO_BASIS: Final[str] = (
    "ANC-18 'Design of Wood Aircraft Structures' (June 1951), section 2.9050 'Bearing in plywood' (plywood to "
    "AN-P-69a, single species, approximately balanced), page 122-123, retrieved 2026-12-03 from "
    "https://everyspec.com/DoD/DoD-PUBLICATIONS/ANC-18_JUN-1951_50480/: 'The minimum distance from the edge of a "
    "bolt to the edge of a member in a single-bolt connection loaded parallel to the face grain is one diameter for "
    "either tensile or compressive loading. When the face grain is at 45° or 90° to the direction of loading, the "
    "edge distance must not be less than one and one-half diameters.' and 'The minimum distance from the edge of the "
    "bolt to the end of the member is two diameters under tensile loading for any grain orientation.' A laser-cut "
    "part's face grain is not fixed relative to the pin load, and the root torque reverses, so the largest clear "
    "distance, 2 d, governs; measured from the hole centre it is 2 d + d/2, so e/d = 2.5 (hole centre to the "
    "nearest edge, over the hole diameter). Applied to the anti-rotation pin hole in the wing-box plate and root "
    "doubler (Task 7), with the boss doubler scaled with the rod."
)

# 0.125 in three-ply birch-birch (faces 0.034 in, core 0.060 in), ANC-18 table 2-13 columns (18), (19), (20).
ANC18_BIRCH_FTUW_PSI: Final[float] = 8020.0  # ultimate tension, face grain parallel to load
ANC18_BIRCH_FTUX_PSI: Final[float] = 7000.0  # perpendicular: printed '7,0?0', third digit illegible; lower bound
ANC18_BIRCH_FSWX_PSI: Final[float] = 1800.0  # ultimate shear, face grain parallel/perpendicular to the shear
PLY_TENSILE_ALLOW_PSI: Final[float] = 3400.0  # eq. 2:53 minimum over grain angle (3,406.6 psi at 45.5°), rounded down
PLY_TENSILE_ALLOW_PA: Final[float] = PLY_TENSILE_ALLOW_PSI * PSI_TO_PA  # 23.44 MPa
PLY_TENSILE_ALLOW_PA_BASIS: Final[str] = (
    "ANC-18 (June 1951, everyspec.com scan), retrieved 2026-12-03. Table 2-13 'Strength and elastic properties of "
    "plywood at 15 percent moisture content', three-ply, nominal 0.125 in (3.2 mm) birch-birch: ultimate tension "
    "F_tuw = 8,020 psi (face grain parallel to the load), F_tux = 7,0?0 psi (perpendicular; third digit illegible in "
    "the scan, taken as 7,000), ultimate shear F_swx = 1,800 psi. Section 2.611, eq. 2:53, gives the ultimate tensile "
    "strength of narrow elements at any grain angle: F_tu(theta) = 1 / sqrt((cos^2/F_tuw)^2 + (sin^2/F_tux)^2 + "
    "(sin cos/F_swx)^2). A laser-cut part's grain angle to the load is not controlled, so the minimum over theta "
    "applies: 3,406.6 psi at 45.5° (3,409 psi with F_tux = 7,090, so the illegible digit does not matter), rounded "
    "down to 3,400 psi = 23.44 MPa. An ultimate stress, used like ply_bearing_allow_pa: net-section stress F / ((w - "
    "d) t) <= PLY_TENSILE_ALLOW_PA / FS at the pin and plate holes (Task 7). The existing ply_bearing_allow_pa (15 "
    "MPa) and ply_shear_allow_pa (7 MPa) do not cover net-section tension, so this is a separate check; with e/d = 2.5 "
    "net tension governs over bearing only where (w - d) < 0.64 d. The kit's 3 mm birch aviation ply is not the "
    "1951 AN-P-69a three-ply construction; the table is the nearest primary source found."
)

PLY_BENDING_RUPTURE_ALONG_GRAIN_PA: Final[float] = 11570.0 * PSI_TO_PA  # 79.8 MPa
PLY_BENDING_RUPTURE_ALONG_GRAIN_PA_BASIS: Final[str] = (
    "ANC-18 (June 1951, everyspec.com scan), read 2026-12-23. Table 2-13, page 49, three-ply birch-birch, nominal "
    "0.125 in, 15 percent moisture, static bending, 'Moment for modulus of rupture', column (10), face grain parallel "
    "to the span: 30.14 in-lb per inch of width (perpendicular: 11.015). On the full thickness 6 M / t^2 = 11,574 psi,"
    " rounded down to 11,570 = 79.8 MPa. Applied to the wing saddle's deck, whose face grain runs along the pod. The "
    "kit's 3 mm birch ply is not the 1951 construction; the table is the nearest primary source found."
)
PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA: Final[float] = 5820.0 * PSI_TO_PA  # 40.1 MPa
PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA_BASIS: Final[str] = (
    "ANC-18 (June 1951, everyspec.com scan), read 2026-12-23. Table 2-13, page 49, the same row, 'Moment for fiber "
    "stress at proportional limit', column (8), face grain parallel to the span: 15.17 in-lb per inch of width; 6 M / "
    "t^2 = 5,825 psi, rounded down to 5,820 = 40.1 MPa. Applied at the limit load without a factor, since 14 CFR "
    "23.305(a) (1-1-11 edition, historical) wants no 'detrimental, permanent deformation' there. It governs while the "
    "safety factor is under 1.99."
)
PLY_COMPRESSION_ALLOW_PA: Final[float] = 2860.0 * PSI_TO_PA  # 19.7 MPa, eq. 2:51's lowest over grain angle
PLY_COMPRESSION_ALLOW_PA_BASIS: Final[str] = (
    "ANC-18 (June 1951, everyspec.com scan), read 2026-12-23. Table 2-13, page 49, 0.125 in birch-birch, 'Maximum "
    "crushing strength': 3,590 psi along the face grain, 3,200 across it; F_swx 1,800 psi. Section 2.610, eq. 2:51, "
    "for narrow elements at any angle: 1 / sqrt((cos^2/F_cuw)^2 + (sin^2/F_cux)^2 + (sin cos/F_swx)^2), lowest 2,866 "
    "psi at 49.3°, rounded down to 2,860 = 19.7 MPa. Applied to the wing saddle's end frames and to the formers over "
    "the deck's tabs, which bend in their own plane with the grain at any angle: their compressed edge gives way "
    "before the stretched one (PLY_TENSILE_ALLOW_PA)."
)
PLY_FACE_CRUSH_ALLOW_PA: Final[float] = 1380.0 * PSI_TO_PA  # 9.51 MPa
PLY_FACE_CRUSH_ALLOW_PA_BASIS: Final[str] = (
    "ANC-18 (June 1951, everyspec.com scan), read 2026-12-23. Table 2-12, page 46, 'Bearing at right angles to plane "
    "of plywood': loaded area, 'Compression perpendicular to grain'. Table 2-6, page 21, birch (Betula spp.), column "
    "(13): 1,380 psi = 9.51 MPa. Section 2.1000, page 20: the stress at the proportional limit, lowered for "
    "variability, 'was increased by 50 percent to get design values comparable to those for bending, compression "
    "parallel to grain, and shear', so it is used over the safety factor like them. Applied to the wing saddle's deck "
    "under the nuts' steel washers."
)
PLY_ROLLING_SHEAR_ALLOW_PA: Final[float] = 540.0 * PSI_TO_PA  # 3.72 MPa, a third of 1,630 psi rounded down
PLY_ROLLING_SHEAR_ALLOW_PA_BASIS: Final[str] = (
    "ANC-18 (June 1951, everyspec.com scan), read 2026-12-23. Table 2-12, page 46, 'Shear in plane of plies', any "
    "grain direction: 'One-third the shearing strength parallel to grain for the weakest species'. Table 2-6, page 21,"
    " birch (Betula spp.), column (14), shearing strength parallel to grain: 1,630 psi at 15 percent moisture. 1,630 /"
    " 3 = 543 psi, rounded down to 540 psi = 3.72 MPa, an ultimate stress. The table's footnote: 'These simplified "
    "strength calculations are to be used only as a rough guide in preliminary design work, and are not acceptable for"
    " final design when the results obtained differ considerably from those obtained by the more accurate methods "
    "given in this bulletin.' The parts of ANC-18 read here (chapter 2's plywood sections and 2.9) give no more "
    "accurate figure for shear in the plane of the plies, so there is nothing to compare it with, and the condition "
    "can be neither met nor ruled out. The wing saddle therefore puts the peak stress against it, not the average, "
    "keeps 15 percent in hand and needs a load test. Applied to the wing saddle's deck, which is loaded across its "
    "plies (nut-plate punch-through, the deck's tabs). There ply_shear_allow_pa (7 MPa) does not hold: it is panel "
    "shear in the sheet's own plane, for which table 2-13 gives 1,800 psi (12.4 MPa)."
)

# ------------------------------------------------------------------------------------------ nylon wing bolt ---
PA66_COND_YIELD_PA: Final[float] = 53e6  # Zytel 101 L, ISO 527, 23 °C, conditioned at 50 % RH
NYLON_BOLT_SHEAR_ALLOW_PA: Final[float] = PA66_COND_YIELD_PA / math.sqrt(3.0)  # 30.6 MPa, distortion-energy shear
NYLON_BOLT_SHEAR_ALLOW_PA_BASIS: Final[str] = (
    "DuPont 'Properties of ZYTEL® nylon resins' table, PA66 Zytel 101 L, as published in Rapid Electronics datasheet "
    "523661 (https://static.rapidonline.com/pdf/523661_da_en_01.pdf, a paper-capture PDF created 2008-08-20), "
    "retrieved and read 2026-12-04. Its text layer (OCR, quoted as read): 'Property Test conditions Standard ISO Units "
    "DAM 5O0/0 RH Yield stress 50 mm/min, 23°C 527-11-2 M Pa 83 53', i.e. ISO 527-1/-2 tensile yield stress 83 MPa "
    "dry as moulded and 53 MPa conditioned at 50 % RH (the wet state; equilibrium water 2.7 %, saturation 8.5 % "
    "is not covered). Cross-check not read first-hand: a search excerpt of the Celanese Materials Database sheet for "
    "Zytel 101L NC010 (revised 2023-04-04) gives 82 / 55 MPa; the lower 53 MPa is used. No maker shear strength for "
    "conditioned PA66 was found: a 66 MPa ASTM D732 figure in a secondary copy of the Zytel 101L sheet had no readable "
    "conditioning column and is not used. The shear allowable is the distortion-energy (von Mises) shear yield, "
    "53 MPa / sqrt(3) = 30.6 MPa: a method, not a datasheet figure. Applied (Task 7, K-47): the nylon wing bolt in "
    "single shear at the plate/doubler interface on its thread root area (ISO 724 d3), F / A_root <= "
    "NYLON_BOLT_SHEAR_ALLOW_PA / FS, F the pin's couple load. The kit's nylon bolts are taken to be PA66; the "
    "bending of the shank across the fuselage cover gap is not checked (the build sheet says so)."
)

# ------------------------------------------------------------------------------------------ battery straps ---
SPANSET_CAM_BUCKLE_LC_DAN: Final[float] = 250.0
BATTERY_STRAP_ALLOW_N: Final[float] = SPANSET_CAM_BUCKLE_LC_DAN * N_PER_DAN  # 2,500 N
BATTERY_STRAP_ALLOW_N_BASIS: Final[str] = (
    "SpanSet (UK) Ltd technical datasheet 'Lashing Strap Cam Buckle 125/25' (rev. 03), retrieved 2026-12-03 from "
    "https://www.spanset.com/uploads/default/PIMTree/cambuckle12525-tds-12322-en-uk-4.pdf: 'Main Material Polyester, "
    "Webbing Width B 25 mm, Lashing Capacity 250 daN', one-piece straps 0.5 m to 8 m (item CB01155 / CB1155 LC250/25, "
    "e.g. 0.5 m: global item 2025367). 250 daN = 2,500 N per strap in straight tension. The lashing capacity is the "
    "datasheet's rated load; the EN 12195-2 definition behind it was not read. Recorded for a later "
    "battery-retention landing case (the battery's landing load <= BATTERY_STRAP_ALLOW_N x BATTERY_STRAPS_PER_PACK / "
    "FS, the FS on top of a rated working load being conservative); that case was skipped (ruling K-54), so no check "
    "uses it now. The datasheet's 'Weight Net 0.2 kg' is not tied to a length, so the strap's mass is not "
    "taken from it. Searched first, without a newton rating: Lumenier, STRIX, RDQ and Rotor Riot Kevlar lipo straps "
    "(size and weight only) and Velcro ONE-WRAP #29 (per width and per area, 'not a nominal specification')."
)

BATTERY_STRAPS_PER_PACK: Final[int] = 2
BATTERY_STRAPS_PER_PACK_BASIS: Final[str] = (
    "The controller's call, ruling K-25 (recorded 2026-12-03): 2 straps per pack, for the battery-retention case "
    "with BATTERY_STRAP_ALLOW_N; that case was skipped (ruling K-54), so neither a check nor the build sheet uses it "
    "now. Not a sourced figure: no standard or datasheet giving a strap count rule was found "
    "in the same research pass."
)


def figures() -> tuple[tuple[str, FigureValue, str], ...]:
    """Every figure the Step 2 load cases and the gust cases use (`gust_basis.figures()` last): (name, value or None,
    basis)."""
    return (
        ("LANDING_SINK_RATE_FLOOR_MS", LANDING_SINK_RATE_FLOOR_MS, LANDING_SINK_RATE_FLOOR_MS_BASIS),
        ("LANDING_WING_LIFT_FRACTION", LANDING_WING_LIFT_FRACTION, LANDING_WING_LIFT_FRACTION_BASIS),
        ("GROUND_FRICTION_COEFFICIENT", GROUND_FRICTION_COEFFICIENT, GROUND_FRICTION_COEFFICIENT_BASIS),
        ("GEAR_SHOCK_EFFICIENCY", GEAR_SHOCK_EFFICIENCY, GEAR_SHOCK_EFFICIENCY_BASIS),
        ("GEAR_STROKE_M", GEAR_STROKE_M, GEAR_STROKE_M_BASIS),
        ("LANDING_LOAD_FACTOR", LANDING_LOAD_FACTOR, LANDING_LOAD_FACTOR_BASIS),
        ("LANDING_LOAD_FACTOR_FLOOR", LANDING_LOAD_FACTOR_FLOOR, LANDING_LOAD_FACTOR_FLOOR_BASIS),
        ("VNE_TO_CRUISE", VNE_TO_CRUISE, ENVELOPE_SPEED_BASIS),
        ("GUST_DERIVED_VELOCITY_MS", GUST_DERIVED_VELOCITY_MS, GUST_DERIVED_VELOCITY_MS_BASIS),
        ("GUST_METHOD", GUST_METHOD, GUST_METHOD_BASIS),
        ("PIN_EDGE_DISTANCE_RATIO", PIN_EDGE_DISTANCE_RATIO, PIN_EDGE_DISTANCE_RATIO_BASIS),
        ("PLY_TENSILE_ALLOW_PA", PLY_TENSILE_ALLOW_PA, PLY_TENSILE_ALLOW_PA_BASIS),
        ("PLY_BENDING_RUPTURE_ALONG_GRAIN_PA", PLY_BENDING_RUPTURE_ALONG_GRAIN_PA,
         PLY_BENDING_RUPTURE_ALONG_GRAIN_PA_BASIS),
        ("PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA", PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA,
         PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA_BASIS),
        ("PLY_COMPRESSION_ALLOW_PA", PLY_COMPRESSION_ALLOW_PA, PLY_COMPRESSION_ALLOW_PA_BASIS),
        ("PLY_FACE_CRUSH_ALLOW_PA", PLY_FACE_CRUSH_ALLOW_PA, PLY_FACE_CRUSH_ALLOW_PA_BASIS),
        ("PLY_ROLLING_SHEAR_ALLOW_PA", PLY_ROLLING_SHEAR_ALLOW_PA, PLY_ROLLING_SHEAR_ALLOW_PA_BASIS),
        ("UNSYMMETRICAL_WING_LOAD_FRACTION", UNSYMMETRICAL_WING_LOAD_FRACTION, UNSYMMETRICAL_WING_LOAD_FRACTION_BASIS),
        ("NYLON_BOLT_SHEAR_ALLOW_PA", NYLON_BOLT_SHEAR_ALLOW_PA, NYLON_BOLT_SHEAR_ALLOW_PA_BASIS),
        ("BATTERY_STRAP_ALLOW_N", BATTERY_STRAP_ALLOW_N, BATTERY_STRAP_ALLOW_N_BASIS),
        ("BATTERY_STRAPS_PER_PACK", BATTERY_STRAPS_PER_PACK, BATTERY_STRAPS_PER_PACK_BASIS),
        *gust_basis.figures(),
    )
