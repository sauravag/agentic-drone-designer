"""Fabrication settings for the laser-cut airframe kit: bed, stock, and structural allowances.

All values are SI (metres, kg/m^3, kg/m^2, Pa). Defaults describe a 600 x 400 mm laser bed,
birch ply sheet, and carbon tube / rod stock. Must not import from `src.tools`.
"""

import math
from typing import Any, Callable, Final, Iterator, Literal, Mapping, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PartFamily = Literal["rib", "former", "crutch", "plate", "doubler", "clamp", "bulkhead"]
ALL_FAMILIES: Final[tuple[str, ...]] = get_args(PartFamily)

MM: Final[float] = 1e-3
BIRCH_DENSITY_KG_M3: Final[float] = 680.0
G_PER_KG: Final[float] = 1000.0
# Ruling K-54 (user decision 2026-12-05: kit-fix Tasks 9-11 skipped): load cases no kit is checked for. The build
# sheet and the design report both name them as "not checked". Tail gust is checked since the gust-flutter plan's
# Task 7 (load_case_basis.GUST_METHOD); the V_D torsion stays unchecked (the gust cases are at V_C and V_Cmax).
UNCHECKED_KIT_LOAD_CASES: Final[tuple[str, ...]] = (
    "cruise-speed torsion", "landing loads (gear attachment, battery retention)")
UNCHECKED_KIT_LOAD_CASES_TEXT: Final[str] = (
    f"not checked: {', '.join(UNCHECKED_KIT_LOAD_CASES[:-1])} and {UNCHECKED_KIT_LOAD_CASES[-1]}")


class SheetStock(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(description="Sheet stock label shown in the kit manifest.")
    thickness_m: float = Field(gt=0.0, description="Sheet thickness (m).")
    density_kg_m3: float = Field(gt=0.0, description="Sheet material density (kg/m^3).")
    families: tuple[PartFamily, ...] = Field(description="Part families cut from this sheet.")


class TubeStock(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    od_m: float = Field(gt=0.0, description="Outer diameter (m).")
    id_m: float = Field(ge=0.0, description="Inner diameter (m); 0 means a solid rod.")

    @model_validator(mode="after")
    def _id_below_od(self) -> "TubeStock":
        if self.id_m >= self.od_m:
            raise ValueError(f"id_m ({self.id_m}) must be below od_m ({self.od_m})")
        return self

    @property
    def area_m2(self) -> float:
        """Cross-section area of the material (m^2)."""
        return math.pi / 4.0 * (self.od_m**2 - self.id_m**2)

    @property
    def second_moment_m4(self) -> float:
        """Second moment of area about a diameter (m^4)."""
        return math.pi / 64.0 * (self.od_m**4 - self.id_m**4)

    @property
    def polar_moment_m4(self) -> float:
        """Polar second moment of area J = pi (OD^4 - ID^4) / 32 (m^4)."""
        return math.pi / 32.0 * (self.od_m**4 - self.id_m**4)


STOCK_DECIMALS: Final[int] = 9  # catalogue sizes are whole mm: round away the float dust of mm * 1e-3 (1e-9 m)


def _tubes_from_mm(pairs: tuple[tuple[float, float], ...]) -> tuple[TubeStock, ...]:
    return tuple(TubeStock(od_m=round(od * MM, STOCK_DECIMALS), id_m=round(idm * MM, STOCK_DECIMALS))
                 for od, idm in pairs)


_THIN_WALL_MM: Final[tuple[tuple[float, float], ...]] = (
    (6, 4), (8, 6), (10, 8), (12, 10), (14, 12), (16, 14), (18, 16), (20, 18), (22, 20), (25, 23),
)
_THICK_WALL_MM: Final[tuple[tuple[float, float], ...]] = (
    (20, 16), (24, 20), (28, 24), (32, 28), (36, 32), (40, 36),
)

DEFAULT_SHEETS: Final[tuple[SheetStock, ...]] = (
    SheetStock(
        name="Birch ply 3 mm",
        thickness_m=3.0 * MM,
        density_kg_m3=BIRCH_DENSITY_KG_M3,
        families=("former", "crutch", "plate", "doubler", "clamp", "bulkhead"),
    ),
    SheetStock(
        name="Birch ply 1.5 mm",
        thickness_m=1.5 * MM,
        density_kg_m3=BIRCH_DENSITY_KG_M3,
        families=("rib",),
    ),
)


# --------------------------------------------------------------------- defaults (D1: named, not literals) ---
DEFAULT_BED_WIDTH_M: Final[float] = 0.600
DEFAULT_BED_HEIGHT_M: Final[float] = 0.400
DEFAULT_MARGIN_M: Final[float] = 0.005
DEFAULT_KERF_M: Final[float] = 0.00015
DEFAULT_TUBES: Final[tuple[TubeStock, ...]] = _tubes_from_mm(tuple(sorted(_THIN_WALL_MM + _THICK_WALL_MM)))
DEFAULT_RODS_M: Final[tuple[float, ...]] = (0.003, 0.004, 0.005, 0.006, 0.008)
DEFAULT_STRINGER_SIDE_M: Final[float] = 0.003
DEFAULT_STRINGER_DENSITY_KG_M3: Final[float] = 160.0  # balsa
DEFAULT_LE_SIDE_M: Final[float] = 0.006
DEFAULT_TE_HEIGHT_M: Final[float] = 0.005
DEFAULT_TE_CHORD_M: Final[float] = 0.015
DEFAULT_FILM_KG_M2: Final[float] = 0.09
DEFAULT_FUSELAGE_COVER_KG_M2: Final[float] = 0.24  # 1.5 mm balsa sheet
DEFAULT_FUSELAGE_COVER_THICKNESS_M: Final[float] = 0.0015
DEFAULT_GLUE_FRACTION: Final[float] = 0.10
# What `glue_fraction` books (the kit's `glue_hardware`, kit-fix K9): adhesive only, so it never overlaps sizing's
# `systems` basis (servos, fasteners, mounts, connectors: `mass_model.SYSTEMS_FRACTION_BASIS`).
FABRICATION_GLUE_DESCRIPTION: Final[str] = "Adhesive mass as a fraction of structure mass."
DEFAULT_CARBON_DENSITY_KG_M3: Final[float] = 1600.0
DEFAULT_CARBON_MODULUS_PA: Final[float] = 70e9
DEFAULT_CARBON_SHEAR_MODULUS_PA: Final[float] = 5e9
DEFAULT_CARBON_SHEAR_MODULUS_PA_BASIS: Final[str] = (
    "Conservative round-down of Rock West's classical-lamination estimate GXY = 800,000 psi (about 5.52 GPa) for a "
    "pultruded unidirectional carbon tube: a vendor estimate, not tested; no tested hobby-tube G was found "
    "(docs/research/2026-12-16-carbon-tube-shear-modulus-sources.md).")
DEFAULT_BALSA_SHEAR_MODULUS_PA: Final[float] = 0.13e9
# The D-box sheet ladder (R45): the stiffness check tries each, thinnest first, and fits the first that passes.
DEFAULT_DBOX_SHEET_THICKNESSES_M: Final[tuple[float, ...]] = (0.0015, 0.002, 0.0025, 0.003)
DEFAULT_SIGMA_ALLOW_PA: Final[float] = 500e6
DEFAULT_SAFETY_FACTOR: Final[float] = 1.5
DEFAULT_N_LIMIT: Final[float] = 4.0
DEFAULT_MIN_INSERTION_DIAMETERS: Final[float] = 3.0
DEFAULT_FIT_CLEARANCE_M: Final[float] = 0.0002
DEFAULT_CARBON_SHEAR_ALLOW_PA: Final[float] = 60e6
DEFAULT_PLY_BEARING_ALLOW_PA: Final[float] = 15e6
DEFAULT_PLY_SHEAR_ALLOW_PA: Final[float] = 7e6
DEFAULT_OVERWRAP_LAYER_THICKNESS_M: Final[float] = 0.25e-3
DEFAULT_OVERWRAP_CLOTH_G_M2: Final[float] = 200.0
DEFAULT_OVERWRAP_ALLOW_PA: Final[float] = 250e6
DEFAULT_OVERWRAP_DENSITY_KG_M3: Final[float] = 1500.0
DEFAULT_OVERWRAP_MAX_LAYERS: Final[int] = 12
# A sanity limit on input (the layer search is a loop over this count), not an engineering figure.
OVERWRAP_MAX_LAYERS_LIMIT: Final[int] = 1000
# Pascals per pound-force per square inch (defined here so the schema stays free of the tools package;
# `load_case_basis` re-exports it).
PSI_TO_PA: Final[float] = 6894.757

# One bond allowable for every carbon-to-carbon epoxy joint: the overwrap joiner lap, and the spar insert and sleeve
# bonds (`spar_inserts`). It is the composite row of the DP460 sheet, not the aluminium row (user decision 2026-12-17).
DEFAULT_EPOXY_LAP_SHEAR_PSI: Final[float] = 1000.0
DEFAULT_EPOXY_LAP_SHEAR_PA: Final[float] = DEFAULT_EPOXY_LAP_SHEAR_PSI * PSI_TO_PA  # 6.89 MPa
EPOXY_LAP_SHEAR_SOURCED: Final[bool] = True
EPOXY_LAP_SHEAR_BASIS: Final[str] = (
    "3M Scotch-Weld DP460 Off-White Technical Data Sheet, English-US, last revision June 2024 (read 2026-12-17; "
    "docs/research/2026-12-16-epoxy-lap-shear-sources.md), 'Overlap Shear Strength', ASTM D1002 / ISO 4587, "
    "7 d dwell at 22 °C, row 'Fiber-Reinforced Plastic, IPA Wipe/Abrade/IPA Wipe: 1000 lb/in² (SF)': 6.89 MPa, "
    "substrate failure. The overwrap, insert and sleeve bonds join carbon to carbon, so the composite row governs, "
    "not the 3,500 lb/in² aluminium row (24.1 MPa; its 15 MPa round-down was used until user decision 2026-12-17): "
    "the value is substrate-limited (the laminate failed before the epoxy). It is the June 2024 sheet's only FRP "
    "row, and lower than the March 2004 sheet's DP460 NS FRP value (1379 lb/in²). A typical value at 22 °C, not a "
    "specification minimum; no temperature knock-down is applied because none is sourced.")
DEFAULT_CRUTCH_RAIL_MIN_M: Final[float] = 0.008
# EPP foam wing (research estimates, flagged: spec 6.3; the foam densities live in DesignAssumptions, ruling P1)
DEFAULT_EPP_MAX_PANEL_LENGTH_M: Final[float] = 1.0
DEFAULT_EPP_BELLY_PAD_THICKNESS_M: Final[float] = 0.015
DEFAULT_EPP_NOSE_BLOCK_LENGTH_M: Final[float] = 0.040
DEFAULT_EPP_PANEL_CRUSH_ALLOW_PA: Final[float] = 0.21e6
DEFAULT_EPP_BLOCK_CRUSH_ALLOW_PA: Final[float] = 0.30e6
DEFAULT_EPP_BOND_SHEAR_ALLOW_PA: Final[float] = 0.30e6
MARGIN_SIDES: Final[float] = 2.0  # the margin is kept on both edges of each bed side


def _uncovered_families(v: Mapping[str, Any]) -> list[str]:
    """Every part family is cut from exactly one sheet."""
    listed = [family for sheet in v["sheets"] for family in sheet.families]
    return [f"part family '{family}' must be on exactly one sheet, found {listed.count(family)}"
            for family in ALL_FAMILIES if listed.count(family) != 1]


def _cloth_too_heavy(v: Mapping[str, Any]) -> list[str]:
    """The dry cloth must weigh less than the cured layer it makes (fibre mass fraction below 1)."""
    cured_g_m2 = v["overwrap_layer_thickness_m"] * v["overwrap_density_kg_m3"] * G_PER_KG
    if v["overwrap_cloth_g_m2"] < cured_g_m2:
        return []
    return [f"overwrap_cloth_g_m2 ({v['overwrap_cloth_g_m2']:g}) must be below the cured layer's areal mass "
            f"({cured_g_m2:g} g/m^2 from overwrap_layer_thickness_m x overwrap_density_kg_m3)"]


def _no_usable_bed(v: Mapping[str, Any]) -> list[str]:
    """D4: 2 x margin_m must stay below the bed's smaller side, or no part fits anywhere."""
    smaller = min(v["bed_width_m"], v["bed_height_m"])
    if MARGIN_SIDES * v["margin_m"] < smaller:
        return []
    return [f"margin_m ({v['margin_m']:g}) leaves no usable bed: twice it must be below the bed's smaller side "
            f"({smaller:g})"]


# (the settings a rule reads, the messages of what breaks it), in the order the model checks them.
_SETTINGS_RULES: Final[tuple[tuple[tuple[str, ...], Callable[[Mapping[str, Any]], list[str]]], ...]] = (
    (("sheets",), _uncovered_families),
    (("overwrap_cloth_g_m2", "overwrap_layer_thickness_m", "overwrap_density_kg_m3"), _cloth_too_heavy),
    (("margin_m", "bed_width_m", "bed_height_m"), _no_usable_bed),
)


def broken_settings_rules(values: Mapping[str, Any]) -> Iterator[str]:
    """The message of every rule across settings that `values` break, in order. A rule waits for all the settings it
    reads: leave out one that cannot be read."""
    for reads, broken in _SETTINGS_RULES:
        if all(name in values for name in reads):
            yield from broken(values)


class FabricationSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bed_width_m: float = Field(DEFAULT_BED_WIDTH_M, gt=0.0, description="Laser bed width (m).")
    bed_height_m: float = Field(DEFAULT_BED_HEIGHT_M, gt=0.0, description="Laser bed height (m).")
    margin_m: float = Field(
        DEFAULT_MARGIN_M, ge=0.0,
        description="Clear margin kept around the bed edge and between parts (m).",
    )
    kerf_m: float = Field(DEFAULT_KERF_M, ge=0.0, description="Laser kerf width (m).")
    sheets: tuple[SheetStock, ...] = Field(
        DEFAULT_SHEETS,
        description="Sheet stock; each part family on exactly one sheet.",
    )
    tubes: tuple[TubeStock, ...] = Field(
        DEFAULT_TUBES, min_length=1,
        description="Available carbon tube stock (sorted by OD)."
    )
    rods_m: tuple[float, ...] = Field(
        DEFAULT_RODS_M, min_length=1,
        description="Available solid carbon rod diameters (m).",
    )
    stringer_side_m: float = Field(DEFAULT_STRINGER_SIDE_M, gt=0.0, description="Square balsa stringer side (m).")
    stringer_density_kg_m3: float = Field(
        DEFAULT_STRINGER_DENSITY_KG_M3, gt=0.0,
        description="Stringer wood density (kg/m^3).",
    )
    le_side_m: float = Field(DEFAULT_LE_SIDE_M, gt=0.0, description="Leading-edge square stock side (m).")
    te_height_m: float = Field(DEFAULT_TE_HEIGHT_M, gt=0.0, description="Trailing-edge stock height (m).")
    te_chord_m: float = Field(DEFAULT_TE_CHORD_M, gt=0.0, description="Trailing-edge stock chordwise width (m).")
    film_kg_m2: float = Field(DEFAULT_FILM_KG_M2, gt=0.0, description="Covering film areal density (kg/m^2).")
    fuselage_cover_kg_m2: float = Field(
        DEFAULT_FUSELAGE_COVER_KG_M2, gt=0.0,
        description="Fuselage skin areal density (kg/m^2).",
    )
    fuselage_cover_thickness_m: float = Field(
        DEFAULT_FUSELAGE_COVER_THICKNESS_M, gt=0.0,
        description="Fuselage skin thickness (m).",
    )
    glue_fraction: float = Field(
        DEFAULT_GLUE_FRACTION, ge=0.0, le=1.0,
        description=FABRICATION_GLUE_DESCRIPTION,
    )
    carbon_density_kg_m3: float = Field(
        DEFAULT_CARBON_DENSITY_KG_M3, gt=0.0,
        description="Carbon tube / rod density (kg/m^3).",
    )
    carbon_modulus_pa: float = Field(
        DEFAULT_CARBON_MODULUS_PA, gt=0.0,
        description="Carbon tube / rod bending (Young's) modulus (Pa), for boom stiffness."
    )
    # The next three fields: ruling R43 (carbon shear modulus, for spar torsion) and ruling R45 (balsa shear modulus and
    # sheet thicknesses, for the D-box). Their descriptions are shown as labels, so the rulings are named only here.
    carbon_shear_modulus_pa: float = Field(
        DEFAULT_CARBON_SHEAR_MODULUS_PA, gt=0.0,
        description="Carbon tube / rod shear modulus (Pa), for spar torsional stiffness.",
    )
    balsa_shear_modulus_pa: float = Field(
        DEFAULT_BALSA_SHEAR_MODULUS_PA, gt=0.0,
        description="Balsa sheet in-plane shear modulus (Pa), for the leading-edge D-box torsion.",
    )
    dbox_sheet_thickness_m: tuple[float, ...] = Field(
        DEFAULT_DBOX_SHEET_THICKNESSES_M, min_length=1,
        description="Leading-edge D-box balsa sheet thicknesses (m) the stiffness check tries, thinnest first; the "
                    "sheet's mass uses the stringer (balsa) density.",
    )
    sigma_allow_pa: float = Field(DEFAULT_SIGMA_ALLOW_PA, gt=0.0, description="Allowable carbon stress (Pa).")
    safety_factor: float = Field(DEFAULT_SAFETY_FACTOR, ge=1.0, description="Ultimate-load safety factor.")
    n_limit: float = Field(DEFAULT_N_LIMIT, gt=0.0, description="Limit load factor (g).")
    min_insertion_diameters: float = Field(
        DEFAULT_MIN_INSERTION_DIAMETERS, gt=0.0,
        description="Minimum spar insertion into the fuselage socket (skin to centreline), in root-tube diameters.",
    )
    fit_clearance_m: float = Field(
        DEFAULT_FIT_CLEARANCE_M, ge=0.0,
        description="Slot / hole clearance for press fits (m).",
    )
    carbon_shear_allow_pa: float = Field(
        DEFAULT_CARBON_SHEAR_ALLOW_PA, gt=0.0,
        description="Allowable in-plane shear of roll-wrapped carbon tube (Pa), for spar torsion."
    )
    ply_bearing_allow_pa: float = Field(
        DEFAULT_PLY_BEARING_ALLOW_PA, gt=0.0,
        description="Allowable birch-ply edge bearing stress (Pa).",
    )
    ply_shear_allow_pa: float = Field(
        DEFAULT_PLY_SHEAR_ALLOW_PA, gt=0.0,
        description="Allowable birch aviation-ply panel shear stress (Pa), for shear-out checks."
    )
    overwrap_layer_thickness_m: float = Field(
        DEFAULT_OVERWRAP_LAYER_THICKNESS_M, gt=0.0,
        description="Cured thickness of one wet-laid carbon cloth layer (m)."
    )
    overwrap_cloth_g_m2: float = Field(
        DEFAULT_OVERWRAP_CLOTH_G_M2, gt=0.0,
        description="Areal weight of the dry carbon cloth one overwrap layer is laid from (g/m^2)."
    )
    overwrap_allow_pa: float = Field(
        DEFAULT_OVERWRAP_ALLOW_PA, gt=0.0,
        description="Allowable stress of hand-laid 0/90 cloth (Pa).",
    )
    overwrap_density_kg_m3: float = Field(
        DEFAULT_OVERWRAP_DENSITY_KG_M3, gt=0.0,
        description="Cured overwrap density (kg/m^3).",
    )
    overwrap_max_layers: int = Field(
        DEFAULT_OVERWRAP_MAX_LAYERS, ge=1, le=OVERWRAP_MAX_LAYERS_LIMIT,
        description="Most cloth layers a centreline overwrap may have.",
    )
    epoxy_lap_shear_pa: float = Field(
        DEFAULT_EPOXY_LAP_SHEAR_PA, gt=0.0,
        description="Epoxy lap-shear strength (Pa); sizes the overwrap lap (the insert and sleeve bonds keep the default).",
    )
    crutch_rail_min_m: float = Field(
        DEFAULT_CRUTCH_RAIL_MIN_M, gt=0.0, description="Minimum crutch side-rail width beside a component opening (m)."
    )
    epp_max_panel_length_m: float = Field(
        DEFAULT_EPP_MAX_PANEL_LENGTH_M, gt=0.0,
        description="Longest EPP foam panel segment; each wing or tail half is split into equal segments (m).",
    )
    epp_belly_pad_thickness_m: float = Field(
        DEFAULT_EPP_BELLY_PAD_THICKNESS_M, gt=0.0, description="EPP belly pad thickness under the pod (m).",
    )
    epp_nose_block_length_m: float = Field(
        DEFAULT_EPP_NOSE_BLOCK_LENGTH_M, gt=0.0, description="EPP nose block length ahead of the gimbal bay (m).",
    )
    epp_panel_crush_allow_pa: float = Field(
        DEFAULT_EPP_PANEL_CRUSH_ALLOW_PA, gt=0.0, description="Allowable crush stress of the EPP panel foam (Pa).",
    )
    epp_block_crush_allow_pa: float = Field(
        DEFAULT_EPP_BLOCK_CRUSH_ALLOW_PA, gt=0.0, description="Allowable crush stress of the EPP block foam (Pa).",
    )
    epp_bond_shear_allow_pa: float = Field(
        DEFAULT_EPP_BOND_SHEAR_ALLOW_PA, gt=0.0, description="Allowable shear of the EPP foam-to-spar bond (Pa).",
    )

    @model_validator(mode="after")
    def _rules_across_settings(self) -> "FabricationSettings":
        """Raises the first of the rules across settings that is broken."""
        for message in broken_settings_rules(dict(self)):
            raise ValueError(message)
        return self

    @field_validator("tubes", mode="after")
    @classmethod
    def _sort_tubes(cls, v: tuple[TubeStock, ...]) -> tuple[TubeStock, ...]:
        """Sorted by OD (then ID); D5: no tube listed twice."""
        ordered = tuple(sorted(v, key=lambda t: (t.od_m, t.id_m)))
        for a, b in zip(ordered, ordered[1:]):
            if a == b:
                raise ValueError(f"duplicate tube {a.od_m / MM:g} x {a.id_m / MM:g} mm")
        return ordered

    @field_validator("rods_m", mode="after")
    @classmethod
    def _rods_positive_and_unique(cls, v: tuple[float, ...]) -> tuple[float, ...]:
        """D3: every rod diameter finite and positive; no rod listed twice."""
        if not all(math.isfinite(r) for r in v):
            raise ValueError("rod diameters must be finite numbers")
        if any(r <= 0.0 for r in v):
            raise ValueError("rod diameters must be positive")
        seen: set[float] = set()
        for r in v:
            if r in seen:
                raise ValueError(f"duplicate rod diameter {r / MM:g} mm")
            seen.add(r)
        return v

    @field_validator("dbox_sheet_thickness_m", mode="before")
    @classmethod
    def _dbox_number_is_a_one_sheet_ladder(cls, v: object) -> object:
        """Settings saved before the ladder hold one thickness: load it as a one-sheet ladder."""
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return (v,)
        return v

    @field_validator("dbox_sheet_thickness_m", mode="after")
    @classmethod
    def _dbox_ladder_positive_unique_sorted(cls, v: tuple[float, ...]) -> tuple[float, ...]:
        """Every D-box sheet thickness finite, positive and listed once; the ladder is tried thinnest first."""
        if not all(math.isfinite(t) for t in v):
            raise ValueError("D-box sheet thicknesses must be finite numbers")
        if any(t <= 0.0 for t in v):
            raise ValueError("D-box sheet thicknesses must be positive")
        if len(set(v)) != len(v):
            raise ValueError("a D-box sheet thickness is listed twice")
        return tuple(sorted(v))

    def sheet_for(self, family: PartFamily) -> SheetStock:
        """Return the single sheet that part family is cut from."""
        return next(sheet for sheet in self.sheets if family in sheet.families)

    @property
    def usable_bed_m(self) -> tuple[float, float]:
        """(width, height) of the bed inside `margin_m` on every edge: where nested parts may go."""
        return self.bed_width_m - 2.0 * self.margin_m, self.bed_height_m - 2.0 * self.margin_m


DEFAULT_FABRICATION: Final[FabricationSettings] = FabricationSettings()


def changed_fields(before: FabricationSettings, after: FabricationSettings) -> tuple[str, ...]:
    """Names of the settings that differ between `before` and `after`, in field order."""
    return tuple(name for name in FabricationSettings.model_fields if getattr(before, name) != getattr(after, name))
