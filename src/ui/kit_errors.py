"""The laser kit form's errors in user terms: the model's own (`describe_error`), and what the wire form refuses before
the model sees it (`shape_error`). A message starts with the label, row and column, table or list it is about, and the
web page puts it there by those words (web/src/app/serverKitErrors.ts). Kept free of Streamlit.
"""
import math
import re
from typing import Any, Final, Mapping, Sequence

from src.agent.parsing import issue_message
from src.ui.kit_labels import (DENSITY_COLUMN, ERROR_PREFIX, FAMILIES_COLUMN, ID_COLUMN, LIST_NAMES, NAME_COLUMN,
                               OD_COLUMN, SCALAR_FIELDS, TABLE_FIELDS, TABLE_NOUNS, THICKNESS_COLUMN, _label,
                               _to_display, _words)
from src.ui.number_text import exact_text

# A stock row's field in the model -> its column
_COLUMNS: Final[dict[str, str]] = {"name": NAME_COLUMN, "thickness_m": THICKNESS_COLUMN,
                                   "density_kg_m3": DENSITY_COLUMN, "families": FAMILIES_COLUMN, "od_m": OD_COLUMN,
                                   "id_m": ID_COLUMN}
_CURED_MASS: Final[re.Pattern[str]] = re.compile(r"areal mass \(([^ ]+) g/m\^2")
_NUMBER_ERRORS: Final[frozenset[str]] = frozenset({"float_type", "float_parsing", "finite_number", "int_type"})


def is_blank_row(row: Mapping[str, Any]) -> bool:
    """A row with nothing in it is skipped, and not counted when an error names a row."""
    return all(v is None or v == "" or (isinstance(v, float) and math.isnan(v)) for v in row.values())


def _named(name: str, values: Mapping[str, Any]) -> str:
    """A setting by its label and the value the form shows: "Bed height (mm) 400"."""
    return f"{_label(name)} {_shown(name, values)}"


def _shown(name: str, values: Mapping[str, Any]) -> str:
    return exact_text(_to_display(name, values[name]))


def _rule_across_settings(msg: str, values: Any) -> str | None:
    """The model's rules about several settings speak SI and field names; here they are said on the setting to change,
    in the form's labels and units. None for any other message."""
    if msg.startswith("margin_m ("):
        smaller = min(("bed_width_m", "bed_height_m"), key=lambda name: values[name])
        return (f"{_label('margin_m')}: {_shown('margin_m', values)} leaves no usable bed: twice the margin must be "
                f"below the bed's smaller side, {_named(smaller, values)}")
    cured = _CURED_MASS.search(msg)
    if msg.startswith("overwrap_cloth_g_m2 (") and cured:
        return (f"{_label('overwrap_cloth_g_m2')}: {_shown('overwrap_cloth_g_m2', values)} must be below the cured "
                f"layer's areal mass, {cured.group(1)} g/m^2 ({_named('overwrap_layer_thickness_m', values)} x "
                f"{_named('overwrap_density_kg_m3', values)})")
    return None


def describe_error(error: Any) -> str:
    """One pydantic error of the model in user terms: the field's label for field errors, raw field names replaced
    otherwise."""
    loc, msg = error["loc"], issue_message(error["msg"])
    if "id_m" in msg and "od_m" in msg:  # the tube rule, worded by the model in metres
        msg = "inner diameter must be below outer diameter"
    if error["type"] == "too_short" and len(loc) == 1 and loc[0] in TABLE_FIELDS:
        return f"{ERROR_PREFIX}{TABLE_NOUNS[str(loc[0])]} stock needs at least one entry"
    if loc and loc[0] in SCALAR_FIELDS:
        return f"{ERROR_PREFIX}{_label(str(loc[0]))}: {msg}"
    if loc and loc[0] in TABLE_FIELDS:
        where = TABLE_NOUNS[str(loc[0])]
        row = f" row {int(loc[1]) + 1}" if len(loc) > 1 and isinstance(loc[1], int) else ""
        column = f" {_COLUMNS[loc[2]]}:" if len(loc) > 2 and loc[2] in _COLUMNS else ""
        return f"{ERROR_PREFIX}{where}{row}:{column} {msg}"
    rule = _rule_across_settings(msg, error.get("input"))
    if rule is not None:
        return f"{ERROR_PREFIX}{rule}"
    for name in SCALAR_FIELDS:
        msg = re.sub(rf"\b{name}\b", _words(name), msg)
    return f"{ERROR_PREFIX}{msg}"


def _shape_words(error: Any) -> str:
    if error["type"] == "string_too_long":
        return f"Use at most {error['ctx']['max_length']} characters"
    if error["type"] in _NUMBER_ERRORS:
        return "Enter a number"
    return issue_message(error["msg"])


def _shape_place(loc: Sequence[Any], kit: Any) -> str:
    """The start of the message for the part of the kit at `loc`; empty for the kit as a whole."""
    if not loc or loc == ("values",):
        return ""
    part, inner = loc[0], loc[1:]
    if part == "values" and inner[0] in SCALAR_FIELDS:
        return f"{_label(inner[0])}: "
    if part in LIST_NAMES:
        return f"{LIST_NAMES[part]}: "
    if part not in ("sheets", "tubes"):
        return f"{loc[-1]}: "
    if not inner:
        return f"{TABLE_NOUNS[part]}: "
    number = sum(not (isinstance(row, dict) and is_blank_row(row)) for row in kit[part][:inner[0] + 1])
    return f"{TABLE_NOUNS[part]} row {number}: " + (f"{inner[1]}: " if len(inner) > 1 else "")


def shape_error(error: Any, loc: Sequence[Any], kit: Any) -> str:
    """One pydantic error of the wire form (`KitForm`) in user terms. `loc` is the place inside `kit`, the kit as it
    was sent."""
    if error["type"] == "too_long" and len(loc) == 1 and loc[0] in TABLE_NOUNS:
        return f"{ERROR_PREFIX}{TABLE_NOUNS[loc[0]]} stock takes at most {error['ctx']['max_length']} rows"
    return f"{ERROR_PREFIX}{_shape_place(tuple(loc), kit)}{_shape_words(error)}"
