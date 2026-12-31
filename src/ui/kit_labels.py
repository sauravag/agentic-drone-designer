"""The words and units of the laser kit form: labels, help, table columns, input limits, and SI <-> display units.

Settings are shown in display units (mm for lengths, MPa for stresses; everything else in the model's own unit). A
setting's label comes from the model's description, so a new field needs no entry here. Kept free of Streamlit.
"""
import re
from typing import Final

from src.schemas.fabrication import ALL_FAMILIES, FabricationSettings
from src.ui.number_text import SIGNIFICANT_DIGITS, exact_text  # noqa: F401 (the digits are re-exported)

ERROR_PREFIX: Final[str] = "Laser kit: "
NAME_COLUMN: Final[str] = "Name"
THICKNESS_COLUMN: Final[str] = "Thickness (mm)"
DENSITY_COLUMN: Final[str] = "Density (kg/m3)"
FAMILIES_COLUMN: Final[str] = "Families"
OD_COLUMN: Final[str] = "OD (mm)"
ID_COLUMN: Final[str] = "ID (mm)"
SHEET_COLUMNS: Final[tuple[tuple[str, str], ...]] = ((NAME_COLUMN, "text"), (THICKNESS_COLUMN, "number"),
                                                     (DENSITY_COLUMN, "number"), (FAMILIES_COLUMN, "text"))
TUBE_COLUMNS: Final[tuple[tuple[str, str], ...]] = ((OD_COLUMN, "number"), (ID_COLUMN, "number"))
MAX_TABLE_ROWS: Final[int] = 100
MAX_LIST_CHARS: Final[int] = 500
MAX_CELL_CHARS: Final[int] = 200

# Task 16 (the user's decision of 2026-12-29): only a flat-sided pod can get a kit (`pod_pass.round_pod_reason_for`)
KIT_CAPTION: Final[str] = ("The laser bed, sheet and tube stock, and structural allowables for the cut kit. Only a "
                           "Group 1 design with its payload outside can get a kit, on its flat-sided pod: a tractor that "
                           "takes off from a runway, or a hand-launched V-tail pusher with an EPP wing; every other "
                           "design is sized, checked and flown without one, because its pod is round. Defaults "
                           "describe a 600 x 400 mm bed and birch ply")
ADVANCED_TITLE: Final[str] = "Structural allowables (advanced)"
ADVANCED_CAPTION: Final[str] = ("Stock sizes, material properties and structural allowables the kit sizing uses. "
                                "Defaults are typical values; change them to match your material test data.")
SHEETS_TITLE: Final[str] = "Sheet stock"
TUBES_TITLE: Final[str] = "Carbon tube stock"
RODS_LABEL: Final[str] = "Carbon rod diameters (mm)"
DBOX_LABEL: Final[str] = "D-box balsa sheet thicknesses (mm)"

TABLE_FIELDS: Final[tuple[str, ...]] = ("sheets", "tubes", "rods_m", "dbox_sheet_thickness_m")
SCALAR_FIELDS: Final[tuple[str, ...]] = tuple(n for n in FabricationSettings.model_fields if n not in TABLE_FIELDS)
TABLE_NOUNS: Final[dict[str, str]] = {"sheets": "Sheet", "tubes": "Tube", "rods_m": "Rod",
                                       "dbox_sheet_thickness_m": "D-box sheet"}
# What the errors call a list that could not be read at all
LIST_NAMES: Final[dict[str, str]] = {"rods": "Rod diameters", "dbox": "D-box sheets"}
CORE_LABELS: Final[dict[str, str]] = {
    "bed_width_m": "Bed width (mm)",
    "bed_height_m": "Bed height (mm)",
    "margin_m": "Margin (mm)",
    "kerf_m": "Kerf (mm)",
}
# (suffix, display unit, factor from the model's unit): lengths show in mm, stresses in MPa.
_UNITS: Final[tuple[tuple[str, str, float], ...]] = (("_m", "mm", 1e3), ("_pa", "MPa", 1e-6))
_UNIT_TOKENS: Final[dict[str, str]] = {"(m)": "(mm)", "(Pa)": "(MPa)"}
MM: Final[float] = 1e-3

SHEET_HELP: Final[str] = ("One row per sheet stock; Families lists the part families cut from it, comma separated "
                          f"({', '.join(ALL_FAMILIES)}). Each family goes on exactly one sheet.")
TUBE_HELP: Final[str] = "Carbon tube stock the sizing picks from (outer and inner diameter)."
RODS_HELP: Final[str] = "Solid carbon rod diameters (mm), comma separated."
DBOX_HELP: Final[str] = ("Balsa sheet thicknesses (mm) for the leading-edge D-box, comma separated; the wing "
                         "stiffness check fits the thinnest that passes.")
FAMILY_SEPARATORS: Final[str] = r"[,\s]+"


# ------------------------------------------------------------ conversions ---
def _unit(name: str) -> tuple[str, float]:
    return next(((unit, factor) for suffix, unit, factor in _UNITS if name.endswith(suffix)), ("", 1.0))


def _round(value: float) -> float:
    return float(exact_text(value))


def is_whole(name: str) -> bool:
    return FabricationSettings.model_fields[name].annotation is int


def _to_display(name: str, value: float) -> float:
    return int(value) if is_whole(name) else _round(value * _unit(name)[1])


def _to_model(name: str, value: float) -> float:
    return int(value) if is_whole(name) else _round(value / _unit(name)[1])


def field_help(name: str) -> str:
    """The model's description of a setting, in the unit the form shows it in."""
    text = FabricationSettings.model_fields[name].description or ""
    if _unit(name)[0]:
        for token, shown in _UNIT_TOKENS.items():
            text = text.replace(token, shown, 1)
    return text


def _label(name: str) -> str:
    return CORE_LABELS.get(name) or field_help(name).rstrip(".") or name


def field_label(name: str) -> str:
    """How the panel names a setting: its input's label, or the table it is edited in."""
    if name in TABLE_FIELDS:
        return f"{TABLE_NOUNS[name]}s"
    return _label(name)


def _words(name: str) -> str:
    """A field name as plain words (unit suffix dropped), for the cross-field messages the model words itself."""
    return re.sub(r"_(pa|m|kg_m2|kg_m3|g_m2)$", "", name).replace("_", " ")
