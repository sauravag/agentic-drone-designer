"""One price source: catalogue `reference_price_usd` text comes from `data/prices`, never from a literal, and the
price list changes no sizing, selection or golden output."""

import re
from pathlib import Path
from typing import Final

import pytest

from src.schemas.avionics_catalog import PRICE_NOT_FOUND
from src.schemas.payload_catalog import NOT_PUBLIC, QUOTE_ONLY
from src.schemas.price_list import PRICE_FILES
from src.tools.cost import price_list as price_list_module
from src.tools.cost.price_list import (CAUTION_PHRASES, PRICE_NOTE_MARKER, bundle_reference_text, default_price_list,
                                         reference_text)
from src.tools.database import seed_data
from src.tools.database.seed_data import catalog_rows, seed_database
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.database.matcher import select_bom
from tests.golden import DISPLAY_ONLY_KEYS, strip_display_only
from tests.reference_designs import CASES

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
PRICED_TABLES: Final[tuple[str, ...]] = ("gps_units", "airspeed_sensors", "power_modules", "rc_receivers",
                                         "telemetry_links", "payloads")
CATALOGUE_MODULES: Final[tuple[str, ...]] = ("src/schemas/avionics_catalog.py", "src/schemas/payload_catalog.py")
MARKERS: Final[tuple[str, ...]] = (PRICE_NOT_FOUND, QUOTE_ONLY, NOT_PUBLIC)
FIGURE_TEXT: Final[re.Pattern[str]] = re.compile(
    r"^\$[\d,]+\.\d{2}(–\$[\d,]+\.\d{2})? \(.+, retrieved \d{4}-\d{2}-\d{2}\)( \(see price note\))?$")


def test_catalogue_price_text_comes_from_the_price_list() -> None:
    prices = default_price_list()
    found = 0
    for table in PRICED_TABLES:
        for row in catalog_rows(table):
            text = reference_text(prices, row.name)
            if text is None:
                assert row.reference_price_usd in (None, *MARKERS), (row.name, row.reference_price_usd)
                continue
            found += 1
            assert row.reference_price_usd == text, row.name
            assert FIGURE_TEXT.match(text), text
    assert found >= 10  # the researched named products carry a figure


def test_reference_text_single_and_range() -> None:
    prices = default_price_list()
    assert reference_text(prices, "CubePilot Here4") == "$255.00 (IR-Lock, retrieved 2026-12-02)"
    zt6 = reference_text(prices, "SIYI ZT6")
    assert zt6 is not None and zt6.startswith("$3,031.06–$3,158.25 (2 retailers, retrieved ")
    assert reference_text(prices, "no such product") is None


def test_quote_only_products_keep_their_marker() -> None:
    by_name = {p.name: p.reference_price_usd for p in catalog_rows("payloads")}
    assert by_name["NextVision Raptor"] == QUOTE_ONLY
    assert by_name["SIYI UniPod MT11"].startswith("$5,038.95 (SIYI official store, retrieved ")  # a row exists now
    assert by_name["Micro EO 2-axis gimbal"] is None
    links = {t.name: t.reference_price_usd for t in catalog_rows("telemetry_links")}
    assert links["Doodle Labs Nano2 Mesh Rider"] == QUOTE_ONLY
    assert links["DTC BluSDR-200"] == PRICE_NOT_FOUND


def test_here3_is_found_and_its_note_stays_available() -> None:
    prices = default_price_list()
    here3 = next(g for g in catalog_rows("gps_units") if g.name == "CubePilot Here3")
    assert here3.reference_price_usd == reference_text(prices, "CubePilot Here3")
    assert here3.reference_price_usd.startswith("$1,240.00") and here3.reference_price_usd.endswith(PRICE_NOTE_MARKER)
    assert "not representative" in prices.exact("CubePilot Here3")[0].notes


def test_no_price_literal_left_in_catalogue_sources() -> None:
    for module in CATALOGUE_MODULES:
        source = (ROOT / module).read_text()
        assert "_dated(" not in source and "≈ $" not in source, module


def _empty_price_dir(target: Path) -> Path:
    target.mkdir()
    for name in PRICE_FILES:
        header = (price_list_module.DEFAULT_PRICE_DIR / name).read_text(encoding="utf-8-sig").splitlines()[0]
        (target / name).write_text(header + "\n")
    return target


def _sized_and_selected(case: str, tmp_path: Path) -> tuple[dict, dict]:
    seed_data._cached_catalog.cache_clear()
    req = CASES[case]
    sizing = size_aircraft(req)
    bom = select_bom(seed_database(tmp_path / f"{case}.db"), component_needs(sizing, req))
    return (strip_display_only(sizing.model_dump(mode="json")), strip_display_only(bom.model_dump(mode="json")))


@pytest.mark.parametrize("case", ["g1", "g3"])
def test_price_list_never_changes_sizing_or_selection(case: str, tmp_path: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    real = _sized_and_selected(case, tmp_path / "real")
    monkeypatch.setattr(price_list_module, "DEFAULT_PRICE_DIR", _empty_price_dir(tmp_path / "empty"))
    empty = _sized_and_selected(case, tmp_path / "empty_db")
    seed_data._cached_catalog.cache_clear()
    assert real == empty


def test_empty_price_list_marks_every_figure_not_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(price_list_module, "DEFAULT_PRICE_DIR", _empty_price_dir(tmp_path / "empty"))
    seed_data._cached_catalog.cache_clear()
    try:
        texts = {r.reference_price_usd for t in PRICED_TABLES for r in catalog_rows(t)}
    finally:
        seed_data._cached_catalog.cache_clear()
    assert texts <= {None, *MARKERS}


def test_golden_harness_ignores_display_only_price_text() -> None:
    assert DISPLAY_ONLY_KEYS == frozenset({"reference_price_usd"})
    a = {"x": 1, "avionics_set": {"fc": {"name": "c", "reference_price_usd": "$1.00 (A, retrieved 2026-12-02)"}},
         "rows": [{"reference_price_usd": "p", "y": 2}]}
    b = {"x": 1, "avionics_set": {"fc": {"name": "c", "reference_price_usd": "price not found"}},
         "rows": [{"reference_price_usd": "q", "y": 2}]}
    assert strip_display_only(a) == strip_display_only(b) == {
        "x": 1, "avionics_set": {"fc": {"name": "c"}}, "rows": [{"y": 2}]}
    assert strip_display_only({"x": 1}) == {"x": 1}


def test_caution_marker_only_on_rows_with_a_caution_note() -> None:
    prices = default_price_list()
    flagged = {r.item_key for r in prices.rows if any(p in r.notes.casefold() for p in CAUTION_PHRASES)}
    assert "CubePilot Here3" in flagged
    for key in {r.item_key for r in prices.rows if not r.is_comparable}:
        text = reference_text(prices, key)
        assert text.endswith(PRICE_NOTE_MARKER) == (key in flagged), key


def test_every_stack_price_key_resolves_to_price_rows() -> None:
    from src.schemas.requirements import ARK_JETSON_PAB, CUBE_ORANGE_PLUS
    from src.tools.database.matcher import AVIONICS_PRICE_KEYS, AVIONICS_REFERENCE

    prices = default_price_list()
    assert AVIONICS_PRICE_KEYS[CUBE_ORANGE_PLUS] == (AVIONICS_REFERENCE[CUBE_ORANGE_PLUS],)
    for stack in (CUBE_ORANGE_PLUS, ARK_JETSON_PAB):
        keys = AVIONICS_PRICE_KEYS[stack]
        assert all(prices.exact(k) for k in keys), (stack, keys)
        assert FIGURE_TEXT.match(bundle_reference_text(prices, keys))
    assert len(AVIONICS_PRICE_KEYS[ARK_JETSON_PAB]) == 3
