"""The web marks the server's "Laser kit: ..." errors on the kit's fields, tables and lists by the words they start
with (web/src/app/serverKitErrors.ts). Pinned here against the errors the form really gives."""
import re
from pathlib import Path
from typing import Any, Final

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.ui.kit_form import (ERROR_PREFIX, TABLE_NOUNS, build_settings, dbox_text, display_values, field_label,
                             rods_text, sheet_rows, tube_rows)

WEB_SRC: Final[Path] = Path(__file__).resolve().parent.parent / "web" / "src"
SERVER_KIT_ERRORS: Final[str] = (WEB_SRC / "app" / "serverKitErrors.ts").read_text(encoding="utf-8")
KIT_MODEL: Final[str] = (WEB_SRC / "sheet" / "kitModel.ts").read_text(encoding="utf-8")


def _web_words(source: str, name: str) -> dict[str, str]:
    """The entries of `name = {...}`: part -> words."""
    match = re.search(rf"{name}[^=]*= \{{(.*?)\}}", source, re.DOTALL)
    assert match, f"the web must declare {name}"
    return dict(re.findall(r'(\w+): "([^"]+)"', match.group(1)))


def _error(**edits: Any) -> str:
    d = DEFAULT_FABRICATION
    args = {"values": display_values(d), "sheets": sheet_rows(d), "tubes": tube_rows(d), "rods": rods_text(d),
            "dbox": dbox_text(d)} | edits
    return build_settings(**args)[1][0]


def test_the_prefix_and_the_nouns_are_the_forms() -> None:
    assert f'KIT_ERROR_PREFIX = "{ERROR_PREFIX}"' in SERVER_KIT_ERRORS
    nouns = _web_words(KIT_MODEL, "KIT_NOUNS")
    assert nouns == {"sheets": TABLE_NOUNS["sheets"], "tubes": TABLE_NOUNS["tubes"], "rods": TABLE_NOUNS["rods_m"],
                     "dbox": TABLE_NOUNS["dbox_sheet_thickness_m"]}


@pytest.mark.parametrize("part, bad", [("sheets", [{"Name": "x"}]), ("tubes", [{"OD (mm)": 3}])])
def test_a_bad_row_starts_with_the_noun_and_its_number(part: str, bad: list[dict[str, Any]]) -> None:
    assert _error(**{part: bad}).startswith(f"{ERROR_PREFIX}{_web_words(KIT_MODEL, 'KIT_NOUNS')[part]} row 1: ")


def test_a_table_without_rows_is_named() -> None:
    assert _error(tubes=[]).startswith(f"{ERROR_PREFIX}{_web_words(KIT_MODEL, 'KIT_NOUNS')['tubes']} stock needs")
    words = re.search(r'SHEET_RULE = "([^"]+)"', SERVER_KIT_ERRORS)
    assert words and _error(sheets=[]).startswith(f"{ERROR_PREFIX}{words.group(1)}")


@pytest.mark.parametrize("part", ["rods", "dbox"])
def test_a_bad_list_starts_with_the_lists_name(part: str) -> None:
    assert _error(**{part: "x"}).startswith(f"{ERROR_PREFIX}{_web_words(SERVER_KIT_ERRORS, 'LIST_NAMES')[part]}: ")
    assert _error(**{part: ""}).startswith(f"{ERROR_PREFIX}{_web_words(KIT_MODEL, 'KIT_NOUNS')[part]} stock needs")


def test_the_rules_across_settings_start_with_a_settings_label_and_name_the_others_by_theirs() -> None:
    values = display_values(DEFAULT_FABRICATION)
    margin = _error(values={**values, "margin_m": 500})
    cloth = _error(values={**values, "overwrap_cloth_g_m2": 500})
    assert margin.startswith(f"{ERROR_PREFIX}{field_label('margin_m')}: ") and field_label("bed_height_m") in margin
    assert cloth.startswith(f"{ERROR_PREFIX}{field_label('overwrap_cloth_g_m2')}: ")
    assert all(field_label(n) in cloth for n in ("overwrap_layer_thickness_m", "overwrap_density_kg_m3"))
