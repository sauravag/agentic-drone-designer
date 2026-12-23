"""The laser kit settings form without Streamlit: display units, labels, bounds, validation, and the form's wire shape.

The classic UI's panel (`fabrication_panel`) and the web's kit form share it. Settings are shown in display units (mm
for lengths, MPa for stresses; everything else in the model's own unit). The scalar fields come from the model's
fields (label from the description, bounds from the constraints), so a new field appears in both forms without
editing this file. `KitForm` is what a browser sends: the same values, tables and lists the panel holds.
"""

import math
import re
from typing import Annotated, Any, Callable, Final, Iterable, Mapping, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from src.schemas.fabrication import ALL_FAMILIES, DEFAULT_FABRICATION, FabricationSettings

ERROR_PREFIX: Final[str] = "Laser kit: "
DEFAULT_STEP: Final[float] = 0.1
SIGNIFICANT_DIGITS: Final[int] = 12  # rounds away the float noise of mm <-> m and MPa <-> Pa conversions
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

KIT_CAPTION: Final[str] = ("The laser bed, sheet and tube stock, and structural allowables for the cut kit of "
                           "Group 1-2 designs. Defaults describe a 600 x 400 mm bed and birch ply")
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
    return float(f"{value:.{SIGNIFICANT_DIGITS}g}")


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


def display_values(settings: FabricationSettings) -> dict[str, float]:
    """The scalar settings in display units, keyed by field name."""
    return {name: _to_display(name, getattr(settings, name)) for name in SCALAR_FIELDS}


def sheet_rows(settings: FabricationSettings) -> list[dict[str, Any]]:
    return [{NAME_COLUMN: s.name, THICKNESS_COLUMN: _round(s.thickness_m / MM), DENSITY_COLUMN: s.density_kg_m3,
             FAMILIES_COLUMN: ", ".join(s.families)} for s in settings.sheets]


def tube_rows(settings: FabricationSettings) -> list[dict[str, Any]]:
    return [{OD_COLUMN: _round(t.od_m / MM), ID_COLUMN: _round(t.id_m / MM)} for t in settings.tubes]


def _mm_list_text(values_m: tuple[float, ...]) -> str:
    return ", ".join(f"{_round(v / MM):.{SIGNIFICANT_DIGITS}g}" for v in values_m)


def rods_text(settings: FabricationSettings) -> str:
    return _mm_list_text(settings.rods_m)


def dbox_text(settings: FabricationSettings) -> str:
    return _mm_list_text(settings.dbox_sheet_thickness_m)


# ------------------------------------------------------------- validation ---
class _CellError(ValueError):
    """A table cell that is blank or not a number; the message names the row in user terms."""


def _cell(row: dict[str, Any], column: str, where: str) -> float:
    try:
        number = float(row.get(column))  # type: ignore[arg-type]  # None and text raise below
    except (TypeError, ValueError):
        raise _CellError(f"{where}: {column} must be a number") from None
    if not math.isfinite(number):
        raise _CellError(f"{where}: {column} must be a number")
    return number


def _is_blank(row: dict[str, Any]) -> bool:
    return all(v is None or v == "" or (isinstance(v, float) and math.isnan(v)) for v in row.values())


def _sheet(row: dict[str, Any], where: str) -> dict[str, Any]:
    name = str(row.get(NAME_COLUMN) or "").strip()
    if not name:
        raise _CellError(f"{where}: Name is required")
    if not name.isprintable():  # the name goes into the parts list (CSV)
        raise _CellError(f"{where}: Name must not contain control characters")
    if name.startswith("="):
        raise _CellError(f"{where}: Name must not start with '='")
    families = tuple(f for f in re.split(FAMILY_SEPARATORS, str(row.get(FAMILIES_COLUMN) or "")) if f)
    unknown = [f for f in families if f not in ALL_FAMILIES]
    if unknown:
        raise _CellError(f"{where}: unknown part family {unknown[0]!r} (use {', '.join(ALL_FAMILIES)})")
    return {"name": name, "thickness_m": _round(_cell(row, THICKNESS_COLUMN, where) * MM),
            "density_kg_m3": _cell(row, DENSITY_COLUMN, where), "families": families}


def _tube(row: dict[str, Any], where: str) -> dict[str, float]:
    return {"od_m": _round(_cell(row, OD_COLUMN, where) * MM), "id_m": _round(_cell(row, ID_COLUMN, where) * MM)}


def _mm_list(text: str, what: str) -> list[float]:
    try:
        values = [_round(float(part) * MM) for part in re.split(FAMILY_SEPARATORS, text.strip()) if part]
    except ValueError:
        raise _CellError(f"{what}: use numbers in mm separated by commas") from None
    if not all(math.isfinite(v) for v in values):
        raise _CellError(f"{what}: use numbers in mm separated by commas")
    return values


def _table_data(sheets: list[dict[str, Any]], tubes: list[dict[str, Any]],
                rods: str, dbox: str) -> tuple[dict[str, Any], list[str]]:
    data: dict[str, Any] = {}
    errors: list[str] = []
    for key, rows, parse, noun in (("sheets", sheets, _sheet, "Sheet"), ("tubes", tubes, _tube, "Tube")):
        parsed: list[Any] = []
        for number, row in enumerate((r for r in rows if not _is_blank(r)), start=1):
            try:
                parsed.append(parse(row, f"{noun} row {number}"))
            except _CellError as exc:
                errors.append(f"{ERROR_PREFIX}{exc}")
        data[key] = parsed
    for key, text, what in (("rods_m", rods, "Rod diameters"), ("dbox_sheet_thickness_m", dbox, "D-box sheets")):
        try:
            data[key] = _mm_list(text, what)
        except _CellError as exc:
            errors.append(f"{ERROR_PREFIX}{exc}")
    return data, errors


def _describe(error: Any) -> str:
    """One pydantic error in user terms: the field's label for field errors, raw field names replaced otherwise."""
    loc, msg = error["loc"], error["msg"].removeprefix("Value error, ")
    if "id_m" in msg and "od_m" in msg:  # the tube rule, worded by the model in metres
        msg = "inner diameter must be below outer diameter"
    if error["type"] == "too_short" and len(loc) == 1 and loc[0] in TABLE_FIELDS:
        return f"{ERROR_PREFIX}{TABLE_NOUNS[str(loc[0])]} stock needs at least one entry"
    if loc and loc[0] in SCALAR_FIELDS:
        return f"{ERROR_PREFIX}{_label(str(loc[0]))}: {msg}"
    if loc and loc[0] in TABLE_FIELDS:
        where = TABLE_NOUNS[str(loc[0])]
        row = f" row {int(loc[1]) + 1}" if len(loc) > 1 and isinstance(loc[1], int) else ""
        return f"{ERROR_PREFIX}{where}{row}: {msg}"
    for name in SCALAR_FIELDS:
        msg = re.sub(rf"\b{name}\b", _words(name), msg)
    return f"{ERROR_PREFIX}{msg}"


def as_shown(settings: FabricationSettings) -> tuple[Any, ...]:
    """Everything the panel shows of `settings`; two settings that look alike in the panel compare equal."""
    return (display_values(settings), sheet_rows(settings), tube_rows(settings), rods_text(settings),
            dbox_text(settings))


def build_settings(values: Mapping[str, Optional[float]], sheets: list[dict[str, Any]], tubes: list[dict[str, Any]],
                   rods: str, dbox: str) -> tuple[Optional[FabricationSettings], list[str]]:
    """Validated settings from display-unit panel values, or (None, messages in user terms)."""
    tables, errors = _table_data(sheets, tubes, rods, dbox)
    errors = [*(f"{ERROR_PREFIX}{_label(n)}: enter a number" for n in SCALAR_FIELDS if values.get(n) is None),
              *errors]
    if errors:
        return None, errors
    scalars = {name: _to_model(name, values[name]) for name in SCALAR_FIELDS}
    too_large = [f"{ERROR_PREFIX}{_label(n)}: number is too large" for n, v in scalars.items()
                 if not math.isfinite(v)]  # a finite MPa figure can overflow in Pa
    if too_large:
        return None, too_large
    data = scalars | tables
    try:
        return FabricationSettings.model_validate(data), []
    except ValidationError as exc:
        return None, [_describe(e) for e in exc.errors()]


def step(name: str) -> float:
    default = _to_display(name, getattr(DEFAULT_FABRICATION, name))
    if is_whole(name):
        return 1
    return 10.0 ** (math.floor(math.log10(default)) - 1) if default > 0 else DEFAULT_STEP


def _marks(name: str) -> dict[str, Any]:
    return {type(m).__name__: m for m in FabricationSettings.model_fields[name].metadata}


def has_strict_minimum(name: str) -> bool:
    """True when the model refuses the lower bound itself (> 0, not >= 0)."""
    return "Gt" in _marks(name)


def bounds(name: str) -> tuple[Optional[float], Optional[float]]:
    """(min, max) in display units. A strict lower bound (> 0) is offered as inclusive, so a zero can be typed
    and is then reported by the model's own check instead of being silently refused by the box."""
    marks = _marks(name)
    low = next((getattr(marks[k], k.lower()) for k in ("Ge", "Gt") if k in marks), None)
    high = marks["Le"].le if "Le" in marks else None
    return (None if low is None else _to_display(name, low)), (None if high is None else _to_display(name, high))


# ---------------------------------------------------------------------------------------------- the wire form ---
# A real JSON number (an integer is fine, `true` and "500" are not); None is a blank cell, worded by `build_settings`
Number = Optional[Annotated[float, Field(strict=True, allow_inf_nan=False)]]
Text = Optional[str]


class _Row(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SheetRow(_Row):
    name: Text = Field(default=None, alias=NAME_COLUMN, max_length=MAX_CELL_CHARS)
    thickness: Number = Field(default=None, alias=THICKNESS_COLUMN)
    density: Number = Field(default=None, alias=DENSITY_COLUMN)
    families: Text = Field(default=None, alias=FAMILIES_COLUMN, max_length=MAX_CELL_CHARS)


class TubeRow(_Row):
    od: Number = Field(default=None, alias=OD_COLUMN)
    id: Number = Field(default=None, alias=ID_COLUMN)


class KitForm(BaseModel):
    """What the panel holds, in display units; a browser sends and receives it by alias (`by_alias=True`)."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    values: dict[str, Number]
    sheets: list[SheetRow] = Field(max_length=MAX_TABLE_ROWS)
    tubes: list[TubeRow] = Field(max_length=MAX_TABLE_ROWS)
    rods: str = Field(max_length=MAX_LIST_CHARS)
    dbox: str = Field(max_length=MAX_LIST_CHARS)

    @field_validator("values")
    @classmethod
    def _known_settings(cls, values: dict[str, Number]) -> dict[str, Number]:
        unknown = sorted(set(values) - set(SCALAR_FIELDS))
        if unknown:
            raise ValueError(f"unknown setting {unknown[0]!r}")
        return values


def kit_form(settings: FabricationSettings) -> KitForm:
    return KitForm(values=display_values(settings), sheets=[SheetRow.model_validate(r) for r in sheet_rows(settings)],
                   tubes=[TubeRow.model_validate(r) for r in tube_rows(settings)], rods=rods_text(settings),
                   dbox=dbox_text(settings))


def _row_dicts(rows: list[Any]) -> list[dict[str, Any]]:
    return [row.model_dump(by_alias=True) for row in rows]


def _fractions(values: Mapping[str, Number]) -> list[str]:
    """A fraction in a whole-number field: `build_settings` alone would cut 12.5 to 12."""
    return [f"{ERROR_PREFIX}{_label(name)}: enter a whole number" for name in SCALAR_FIELDS
            if is_whole(name) and values.get(name) is not None and values[name] != int(values[name])]  # type: ignore


def _scalars_as_base_shows(form: KitForm, base: FabricationSettings) -> dict[str, Any]:
    """`base`'s own value of every scalar the form shows exactly as the panel shows `base`'s."""
    shown = display_values(base)
    return {name: getattr(base, name) for name in SCALAR_FIELDS if form.values.get(name) == shown[name]}


def _shown_mm(value_m: float) -> str:
    return f"{_round(value_m / MM):.{SIGNIFICANT_DIGITS}g}"


def _exact(base_values: Iterable[float]) -> Callable[[float], float]:
    """Maps a length to the base entry that the panel shows the same, if any: the panel shows 12 digits, a base value
    may have more, and an entry the user did not touch must keep them."""
    by_shown: dict[str, float] = {}
    for value in base_values:
        by_shown.setdefault(_shown_mm(value), value)
    return lambda value_m: by_shown.get(_shown_mm(value_m), value_m)


def _stock_as_base_shows(built: FabricationSettings, base: FabricationSettings) -> dict[str, Any]:
    """The built stock lengths, each swapped for the base entry it looks the same as (whatever else was edited)."""
    thickness = _exact(s.thickness_m for s in base.sheets)
    outer, inner = _exact(t.od_m for t in base.tubes), _exact(t.id_m for t in base.tubes)
    rods, ladder = _exact(base.rods_m), _exact(base.dbox_sheet_thickness_m)
    return {"sheets": tuple(s.model_copy(update={"thickness_m": thickness(s.thickness_m)}) for s in built.sheets),
            "tubes": tuple(t.model_copy(update={"od_m": outer(t.od_m), "id_m": inner(t.id_m)}) for t in built.tubes),
            "rods_m": tuple(rods(v) for v in built.rods_m),
            "dbox_sheet_thickness_m": tuple(ladder(v) for v in built.dbox_sheet_thickness_m)}


def settings_from_form(form: KitForm, base: FabricationSettings) -> tuple[Optional[FabricationSettings], list[str]]:
    """Validated settings from the form, or (None, messages in the panel's words). What looks the same as `base` in
    the panel keeps `base`'s exact value, so an untouched form gives back `base` itself."""
    built, errors = build_settings(form.values, _row_dicts(form.sheets), _row_dicts(form.tubes), form.rods, form.dbox)
    errors = [*_fractions(form.values), *errors]
    if built is None or errors:
        return None, errors
    return built.model_copy(update={**_scalars_as_base_shows(form, base), **_stock_as_base_shows(built, base)}), []
