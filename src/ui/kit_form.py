"""The laser kit settings form without Streamlit: bounds, validation, and the form's wire shape. Its words and units are
in `kit_labels`, its error messages in `kit_errors`; other modules may take the names of `kit_labels` from here.

The classic UI's panel (`fabrication_panel`) and the web's kit form share it. Settings are shown in display units (mm
for lengths, MPa for stresses; everything else in the model's own unit). The scalar fields come from the model's
fields (label from the description, bounds from the constraints), so a new field appears in both forms without
editing this file. `KitForm` is what a browser sends: the same values, tables and lists the panel holds.
"""

import math
import re
from dataclasses import dataclass
from typing import Annotated, Any, Callable, Final, Iterable, Mapping, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from src.schemas.fabrication import (ALL_FAMILIES, DEFAULT_FABRICATION, FabricationSettings, SheetStock,
                                     broken_settings_rules)
from src.ui.kit_errors import describe_error, is_blank_row
from src.ui.kit_labels import (ADVANCED_CAPTION, ADVANCED_TITLE, CORE_LABELS, DBOX_HELP, DBOX_LABEL, DENSITY_COLUMN,
                               ERROR_PREFIX, FAMILIES_COLUMN, FAMILY_SEPARATORS, ID_COLUMN, KIT_CAPTION, LIST_NAMES,
                               MAX_CELL_CHARS, MAX_LIST_CHARS, MAX_TABLE_ROWS, MM, NAME_COLUMN, OD_COLUMN, RODS_HELP,
                               RODS_LABEL, SCALAR_FIELDS, SHEET_COLUMNS, SHEET_HELP, SHEETS_TITLE,
                               TABLE_FIELDS, TABLE_NOUNS, THICKNESS_COLUMN, TUBE_COLUMNS, TUBE_HELP, TUBES_TITLE,
                               _label, _round, _to_display, _to_model, field_help, field_label, is_whole)
from src.ui.number_text import exact_text

DEFAULT_STEP: Final[float] = 0.1


def display_values(settings: FabricationSettings) -> dict[str, float]:
    """The scalar settings in display units, keyed by field name."""
    return {name: _to_display(name, getattr(settings, name)) for name in SCALAR_FIELDS}


def sheet_rows(settings: FabricationSettings) -> list[dict[str, Any]]:
    return [{NAME_COLUMN: s.name, THICKNESS_COLUMN: _round(s.thickness_m / MM), DENSITY_COLUMN: s.density_kg_m3,
             FAMILIES_COLUMN: ", ".join(s.families)} for s in settings.sheets]


def tube_rows(settings: FabricationSettings) -> list[dict[str, Any]]:
    return [{OD_COLUMN: _round(t.od_m / MM), ID_COLUMN: _round(t.id_m / MM)} for t in settings.tubes]


def _mm_list_text(values_m: tuple[float, ...]) -> str:
    return ", ".join(exact_text(v / MM) for v in values_m)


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
        raise _CellError(f"{where}: {FAMILIES_COLUMN}: {unknown[0]!r} is not a part family (use "
                         f"{', '.join(ALL_FAMILIES)})")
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


@dataclass(frozen=True)
class _Tables:
    """The stock tables and lists as far as they can be read. `data` holds the good rows and leaves out a list that
    cannot be read; `rows` says which row of the form each good row is."""
    data: dict[str, Any]
    rows: dict[str, list[int]]
    unreadable: frozenset[str]
    errors: list[str]


def _read_tables(sheets: list[dict[str, Any]], tubes: list[dict[str, Any]], rods: str, dbox: str) -> _Tables:
    data: dict[str, Any] = {}
    good_rows: dict[str, list[int]] = {}
    unreadable: set[str] = set()
    errors: list[str] = []
    for key, rows, parse, noun in (("sheets", sheets, _sheet, "Sheet"), ("tubes", tubes, _tube, "Tube")):
        parsed: dict[int, Any] = {}
        for number, row in enumerate((r for r in rows if not is_blank_row(r)), start=1):
            try:
                parsed[number] = parse(row, f"{noun} row {number}")
            except _CellError as exc:
                unreadable.add(key)
                errors.append(f"{ERROR_PREFIX}{exc}")
        data[key], good_rows[key] = list(parsed.values()), list(parsed)
    for key, text, what in (("rods_m", rods, LIST_NAMES["rods"]), ("dbox_sheet_thickness_m", dbox, LIST_NAMES["dbox"])):
        try:
            data[key] = _mm_list(text, what)
        except _CellError as exc:
            unreadable.add(key)
            errors.append(f"{ERROR_PREFIX}{exc}")
    return _Tables(data, good_rows, frozenset(unreadable), errors)


def as_shown(settings: FabricationSettings) -> tuple[Any, ...]:
    """Everything the panel shows of `settings`; two settings that look alike in the panel compare equal."""
    return (display_values(settings), sheet_rows(settings), tube_rows(settings), rods_text(settings),
            dbox_text(settings))


def build_settings(values: Mapping[str, Optional[float]], sheets: list[dict[str, Any]], tubes: list[dict[str, Any]],
                   rods: str, dbox: str) -> tuple[Optional[FabricationSettings], list[str]]:
    """Validated settings from display-unit panel values, or (None, every problem at once in user terms)."""
    tables = _read_tables(sheets, tubes, rods, dbox)
    scalars = {name: _to_model(name, values[name]) for name in SCALAR_FIELDS if values.get(name) is not None}
    readable = {name: value for name, value in scalars.items() if math.isfinite(value)}
    unread = [*(f"{ERROR_PREFIX}{_label(n)}: enter a number" for n in SCALAR_FIELDS if n not in scalars),
              *tables.errors,
              # a finite MPa figure can overflow in Pa
              *(f"{ERROR_PREFIX}{_label(n)}: number is too large" for n in scalars if n not in readable)]
    try:  # what could not be read takes its default here, so that the rest is still checked
        settings = FabricationSettings.model_validate(readable | tables.data)
    except ValidationError as exc:
        return None, [*unread, *_model_errors(exc, tables), *_rule_errors(readable, tables, _refused_alone(exc))]
    return (None, [*unread, *_rule_errors(readable, tables)]) if unread else (settings, [])


def _model_errors(exc: ValidationError, tables: _Tables) -> list[str]:
    """The model's errors about one setting, row or list, the rows numbered as in the form. Its rules across settings
    (no place) are left to `_rule_errors`: the model raises only the first, and may have read a default."""
    def on_the_form(error: Any) -> Any:
        key, *inner = error["loc"]
        if key not in tables.rows or not inner:
            return error
        return {**error, "loc": (key, tables.rows[key][inner[0]] - 1, *inner[1:])}

    return [describe_error(on_the_form(error)) for error in exc.errors() if error["loc"]
            and not (error["type"] == "too_short" and error["loc"][0] in tables.unreadable)]


def _refused_alone(exc: ValidationError) -> frozenset[str]:
    """The settings the model refuses on their own. The sheet list counts only when its families are wrong, which is
    all that the rule on sheets reads: a sheet with a wrong thickness still says which families it holds."""
    places = (error["loc"] for error in exc.errors() if error["loc"])
    return frozenset(str(loc[0]) for loc in places if loc[0] != "sheets" or "families" in loc)


def _rule_errors(scalars: Mapping[str, Any], tables: _Tables, refused: frozenset[str] = frozenset()) -> list[str]:
    """Every broken rule across settings, among those whose settings could all be read and are valid on their own."""
    known: dict[str, Any] = {name: value for name, value in scalars.items() if name not in refused}
    if "sheets" not in tables.unreadable | refused:
        known["sheets"] = [SheetStock.model_construct(**sheet) for sheet in tables.data["sheets"]]
    return [describe_error({"type": "value_error", "loc": (), "msg": message, "input": known})
            for message in broken_settings_rules(known)]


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


def fitting_form(settings: FabricationSettings) -> Optional[KitForm]:
    """`kit_form`, or None for settings the form cannot hold: more stock than MAX_TABLE_ROWS, a name or list over its
    limit, or a figure that is not finite in the form's units. A run made another way can have them."""
    try:
        return kit_form(settings)
    except ValidationError:
        return None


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


def _exact(base_values: Iterable[float]) -> Callable[[float], float]:
    """Maps a length to the base entry that the panel shows the same, if any: the panel shows 12 digits, a base value
    may have more, and an entry the user did not touch must keep them."""
    by_shown: dict[str, float] = {}
    for value in base_values:
        by_shown.setdefault(exact_text(value / MM), value)
    return lambda value_m: by_shown.get(exact_text(value_m / MM), value_m)


def _stock_as_base_shows(built: FabricationSettings, base: FabricationSettings) -> dict[str, Any]:
    """The built stock lengths, each swapped for the base entry it looks the same as (whatever else was edited)."""
    thickness = _exact(s.thickness_m for s in base.sheets)
    outer, inner = _exact(t.od_m for t in base.tubes), _exact(t.id_m for t in base.tubes)
    rods, ladder = _exact(base.rods_m), _exact(base.dbox_sheet_thickness_m)
    return {"sheets": tuple(s.model_copy(update={"thickness_m": thickness(s.thickness_m)}) for s in built.sheets),
            "tubes": tuple(t.model_copy(update={"od_m": outer(t.od_m), "id_m": inner(t.id_m)}) for t in built.tubes),
            "rods_m": tuple(rods(v) for v in built.rods_m),
            "dbox_sheet_thickness_m": tuple(ladder(v) for v in built.dbox_sheet_thickness_m)}


def _entries(text: Text) -> list[str]:
    return [part for part in re.split(FAMILY_SEPARATORS, text or "") if part]


def _list_as_read(text: str) -> list[str]:
    try:
        return [exact_text(float(part)) for part in _entries(text)]
    except ValueError:
        return _entries(text)


def _cell_as_read(column: str, cell: Any) -> Any:
    if column == FAMILIES_COLUMN:
        return _entries(cell)
    return exact_text(cell) if isinstance(cell, (int, float)) else (cell or "").strip()


def _as_read(form: KitForm) -> tuple[Any, ...]:
    """What the form says, however it is typed: without the blank rows, the spaces around a text, what separates a
    list's entries and the digits beyond the panel's. The page compares kits the same way (`isKitChanged` in
    web/src/sheet/kitModel.ts)."""
    def rows(table: list[Any]) -> list[dict[str, Any]]:
        return [{column: _cell_as_read(column, cell) for column, cell in row.items()}
                for row in _row_dicts(table) if not is_blank_row(row)]

    values = {name: None if form.values.get(name) is None else exact_text(form.values[name])  # type: ignore[arg-type]
              for name in SCALAR_FIELDS}
    return values, rows(form.sheets), rows(form.tubes), _list_as_read(form.rods), _list_as_read(form.dbox)


def _is_untouched(form: KitForm, base: FabricationSettings) -> bool:
    shown = fitting_form(base)
    return shown is not None and _as_read(form) == _as_read(shown)


def settings_from_form(form: KitForm, base: FabricationSettings) -> tuple[Optional[FabricationSettings], list[str]]:
    """Validated settings from the form, or (None, messages in the panel's words). An untouched form gives back `base`
    itself, unchecked: an old kit may hold what the form now refuses, such as a stock name that starts with "=". In an
    edited one, what looks the same as `base` in the panel keeps `base`'s exact value."""
    if _is_untouched(form, base):
        return base, []
    built, errors = build_settings(form.values, _row_dicts(form.sheets), _row_dicts(form.tubes), form.rods, form.dbox)
    errors = [*_fractions(form.values), *errors]
    if built is None or errors:
        return None, errors
    return built.model_copy(update={**_scalars_as_base_shows(form, base), **_stock_as_base_shows(built, base)}), []
