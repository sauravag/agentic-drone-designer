"""Sourced figures for the Step 2 load cases (kit-fix spec 5.5, plan Task 5; rulings K5 and K6).

Each figure has a `<NAME>_BASIS` string: the primary source (standard clause or datasheet, with its URL), the date it
was retrieved, what the cited text says, and how the figure is applied. A figure that could not be sourced is None,
and its basis says "not sourced" and what was searched. Nothing here changes sizing: the load-case checks (Tasks 7, 9
and 10) read these constants, and K6 decides what follows from a None.

Sources read on 2026-12-03:
- 14 CFR Part 23, 1-1-11 edition (govinfo.gov, sections 23.335, 23.341, 23.425, 23.473). The plan named CS-23; the
  FAR text with the same paragraph numbers was the one retrieved, and the CS-23 text was not.
- NATO AEP-83 (STANAG 4703) "Light Unmanned Aircraft Systems Airworthiness Requirements", Edition A Version 1,
  Ratification Draft 1, for fixed-wing UA of 150 kg or less (assets.publishing.service.gov.uk).
- EASA SC Light-UAS Medium Risk 01, 17 December 2020: objective-based, with no landing, gust or speed figures.
- ANC-18 "Design of Wood Aircraft Structures", June 1951 (everyspec.com scan), sections 2.601, 2.611, 2.9050 and
  table 2-13. ANC-18 was used in place of the USDA Wood Handbook: the Forest Products Laboratory server refused the
  Wood Handbook chapter 8 PDF (HTTP 403), and ANC-18 covers aircraft plywood, which the Wood Handbook's bolt rules
  (written for solid wood) do not.
"""

from typing import Final, Optional, Union

from src.tools.sizing.aero_model import VNE_TO_CRUISE

__all__ = [
    "BATTERY_STRAPS_PER_PACK", "BATTERY_STRAPS_PER_PACK_BASIS", "BATTERY_STRAP_ALLOW_N", "BATTERY_STRAP_ALLOW_N_BASIS",
    "ENVELOPE_SPEED_BASIS", "FT_TO_M", "GUST_METHOD", "GUST_METHOD_BASIS", "LANDING_LOAD_FACTOR",
    "LANDING_LOAD_FACTOR_BASIS", "LANDING_LOAD_FACTOR_FLOOR", "LANDING_LOAD_FACTOR_FLOOR_BASIS",
    "LANDING_SINK_RATE_MS", "LANDING_SINK_RATE_MS_BASIS", "PIN_EDGE_DISTANCE_RATIO", "PIN_EDGE_DISTANCE_RATIO_BASIS",
    "PLY_TENSILE_ALLOW_PA", "PLY_TENSILE_ALLOW_PA_BASIS", "figures",
]

FT_TO_M: Final[float] = 0.3048  # international foot
PSI_TO_PA: Final[float] = 6894.757

FigureValue = Optional[Union[float, int, str]]

# ------------------------------------------------------------------------------------------------ landing ---
FAR_23_473_MIN_DESCENT_FPS: Final[float] = 7.0
LANDING_SINK_RATE_MS: Final[float] = FAR_23_473_MIN_DESCENT_FPS * FT_TO_M  # 2.1336 m/s
LANDING_SINK_RATE_MS_BASIS: Final[str] = (
    "14 CFR 23.473(d), 1-1-11 edition, retrieved 2026-12-03 from https://www.govinfo.gov/content/pkg/"
    "CFR-2011-title14-vol1/pdf/CFR-2011-title14-vol1-sec23-471.pdf: the limit vertical inertia load factor 'may not "
    "be less than that which would be obtained when landing with a descent velocity (V), in feet per second, equal to "
    "4.4 (W/S)^1/4, except that this velocity need not be more than 10 feet per second and may not be less than seven "
    "feet per second'. 4.4 (W/S)^1/4 stays below 7 ft/s while W/S < 6.4 lb/ft^2 (306 N/m^2); G2 is about 3.7 lb/ft^2, "
    "so the 7 ft/s floor applies: 2.1336 m/s (a kit with W/S above 6.4 lb/ft^2 would need the formula instead). "
    "Cross-check: NATO AEP-83 (STANAG 4703, fixed-wing UA up to 150 kg, Ed. A v1 ratification draft) Annex B UL.GL.1 "
    "sets the drop height h = 3.6 sqrt(W/S) in, 'but h larger than 9 in', and 9 in falls at sqrt(2 g h) = 2.12 m/s. "
    "23.473(e) lets wing lift of up to 2/3 of the weight act through the landing. Applied as the sink speed at MTOW "
    "for the gear-attachment and battery-retention landing cases (Task 10). Turning it into a load factor needs the "
    "gear's stroke and shock efficiency (AEP-83 Annex B: n_j = (h + d/3) / (e_f d), e_f d = 0.5 d for tyre, rubber "
    "or spring gear), which the kit does not model (see LANDING_LOAD_FACTOR_BASIS)."
)

LANDING_LOAD_FACTOR: Final[Optional[float]] = None
LANDING_LOAD_FACTOR_BASIS: Final[str] = (
    "Value not sourced as a single figure (searched 2026-12-03): 14 CFR 23.473 (1-1-11 edition), NATO AEP-83 / "
    "STANAG 4703 "
    "Ed. A v1 (UL.6.2 and Annex B), EASA SC Light-UAS Medium Risk 01 (17 Dec 2020; Light-UAS.2305 only says 'The UA "
    "must be designed to absorb the kinetic energy of the landing performance'), and a search for JARUS CS-LUAS, "
    "whose text was not found. None of them gives a landing load factor that holds without the gear's design: "
    "23.473(d) defines it through the descent velocity, and AEP-83 Annex B through n_j = (h + d/3) / (e_f d), with d "
    "the gear's total shock travel. The kit's GearGeometry has no stroke, and no gear product with a datasheet "
    "stroke is in the build sheet, so no factor follows without a further sourced figure. 23.473(g)'s 2.67 is a "
    "floor, kept separately as LANDING_LOAD_FACTOR_FLOOR. AEP-83 Annex B 1.2 also says that if n_j exceeds n_max - "
    "0.67, 'all concentrated masses (engine, fuel tanks, ballast, payload, etc.) must be substantiated for a limit "
    "landing load factor of n = n_j + 0.67', which is the battery-retention case once n_j is known."
)

LANDING_LOAD_FACTOR_FLOOR: Final[float] = 2.67
LANDING_LOAD_FACTOR_FLOOR_BASIS: Final[str] = (
    "14 CFR 23.473(g), 1-1-11 edition, retrieved 2026-12-03 (govinfo.gov, same PDF as LANDING_SINK_RATE_MS_BASIS): "
    "'No inertia load factor used for design purposes may be less than 2.67, nor may the limit ground reaction load "
    "factor be less than 2.0 at design maximum weight, unless these lower values will not be exceeded in taxiing at "
    "speeds up to takeoff speed over terrain as rough as that expected in service.' A lower bound, not a design "
    "value: a landing factor derived from the sink rate is used only where it is at least this (max(derived, 2.67)), "
    "and this figure alone does not size the landing cases."
)

# ---------------------------------------------------------------------------------------- envelope speed ---
ENVELOPE_SPEED_BASIS: Final[str] = (
    "aero_model.VNE_TO_CRUISE = 1.4 has a citable clause: 14 CFR 23.335(b), 1-1-11 edition, retrieved 2026-12-03 "
    "from https://www.govinfo.gov/content/pkg/CFR-2011-title14-vol1/pdf/CFR-2011-title14-vol1-sec23-335.pdf: '(1) "
    "VD/MD may not be less than 1.25 VC/MC; and (2) With VC min, the required minimum design cruising speed, VD (in "
    "knots) may not be less than— (i) 1.40 Vc min (for normal and commuter category airplanes)'. The clause ties 1.40 "
    "to V_C min (33 sqrt(W/S) kt, 23.335(a)), a manned-aircraft floor that small UA cruise below; applied to the "
    "design cruise speed, 1.4 V_cruise meets 23.335(b)(1)'s 1.25 V_C. For UA, NATO AEP-83 (STANAG 4703) UL2.1 asks "
    "that 'the maximum operating speed should be no more than 0.9 the maximum design speed', i.e. V_D >= 1.11 "
    "V_C,max, which 1.4 V_cruise meets while V_C,max <= 1.26 V_cruise. Applied: the cruise-torsion case (Task 9) may "
    "use q at V_NE = VNE_TO_CRUISE x V_cruise as the sourced envelope speed."
)

# ----------------------------------------------------------------------------------------------- tail gust ---
GUST_METHOD: Final[Optional[str]] = None
GUST_METHOD_BASIS: Final[str] = (
    "Value not sourced as a method that fits the R35 tail load (searched 2026-12-03). Found: 14 CFR 23.425(d), 1-1-11 "
    "edition (https://www.govinfo.gov/content/pkg/CFR-2011-title14-vol1/pdf/CFR-2011-title14-vol1-sec23-425.pdf): "
    "'the incremental load due to the gust must be computed as follows only on airplane configurations with "
    "aft-mounted, horizontal surfaces, unless its use elsewhere is shown to be conservative: dL_ht = K_g U_de V a_ht "
    "S_ht (1 - de/da) / 498', with K_g = 0.88 mu_g / (5.3 + mu_g) from 23.341(c), U_de = 50 ft/s at V_C from "
    "23.333(c) (AEP-83 UL5.3 gives the same 15.2 m/s at V_C for UA), and 23.425(c): 'The incremental load resulting "
    "from the gusts must be added to the initial balancing load'. It does not fit R35, q_max S CL_max: R35 is a "
    "stall-limited ceiling on the whole tail lift at V_A, while 23.425 is an increment on top of a trim balancing "
    "load at V_C and V_D that needs the tail lift-curve slope, the downwash gradient de/da and the wing mass ratio "
    "mu_g, none of which the tail-load model carries; and 23.425(d) is for aft horizontal surfaces only, so V-tails "
    "and fins (23.443, not retrieved) would need their own case. Per K6, tail gust is stated out of scope."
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

# ------------------------------------------------------------------------------------------ battery straps ---
BATTERY_STRAP_ALLOW_N: Final[Optional[float]] = None
BATTERY_STRAP_ALLOW_N_BASIS: Final[str] = (
    "Value not sourced (searched 2026-12-03): the build sheet names no battery strap product (no 'strap' anywhere in "
    "src), "
    "and no strap datasheet found gives a rating in newtons. Lumenier, STRIX, RDQ and Rotor Riot Kevlar lipo straps "
    "list only size, weight and material. Velcro Europe's ONE-WRAP #29 technical sheet (FTP 601 v2, 17 Oct 2011, "
    "https://static.mercateo.com/94/6996b3ad28464d939bc17e037ed63c99/pdf/Velcro_OneWrap_eng_spa_tds.pdf) gives "
    "'Shear Strength* Minimum 7.0 N/cm²' and 'Breaking Strength * Minimum 120 N/cm', but per area and per width (a "
    "strap rating needs a chosen width and closure overlap), to an internal VESA norm, and it says 'Average value as "
    "a reference only, not a nominal specification'. Per K6, battery retention (Task 10) and the 30 kg cap (Task 11) "
    "are not enabled until a strap with a datasheet rating is chosen."
)

BATTERY_STRAPS_PER_PACK: Final[Optional[int]] = None
BATTERY_STRAPS_PER_PACK_BASIS: Final[str] = (
    "Value not sourced (searched 2026-12-03): the build sheet does not specify battery straps or their number "
    "(searched "
    "src for 'strap', no match). The count follows once a strap product is chosen (BATTERY_STRAP_ALLOW_N_BASIS)."
)


def figures() -> tuple[tuple[str, FigureValue, str], ...]:
    """Every figure the Step 2 load cases use: (name, value or None, basis)."""
    return (
        ("LANDING_SINK_RATE_MS", LANDING_SINK_RATE_MS, LANDING_SINK_RATE_MS_BASIS),
        ("LANDING_LOAD_FACTOR", LANDING_LOAD_FACTOR, LANDING_LOAD_FACTOR_BASIS),
        ("LANDING_LOAD_FACTOR_FLOOR", LANDING_LOAD_FACTOR_FLOOR, LANDING_LOAD_FACTOR_FLOOR_BASIS),
        ("VNE_TO_CRUISE", VNE_TO_CRUISE, ENVELOPE_SPEED_BASIS),
        ("GUST_METHOD", GUST_METHOD, GUST_METHOD_BASIS),
        ("PIN_EDGE_DISTANCE_RATIO", PIN_EDGE_DISTANCE_RATIO, PIN_EDGE_DISTANCE_RATIO_BASIS),
        ("PLY_TENSILE_ALLOW_PA", PLY_TENSILE_ALLOW_PA, PLY_TENSILE_ALLOW_PA_BASIS),
        ("BATTERY_STRAP_ALLOW_N", BATTERY_STRAP_ALLOW_N, BATTERY_STRAP_ALLOW_N_BASIS),
        ("BATTERY_STRAPS_PER_PACK", BATTERY_STRAPS_PER_PACK, BATTERY_STRAPS_PER_PACK_BASIS),
    )
