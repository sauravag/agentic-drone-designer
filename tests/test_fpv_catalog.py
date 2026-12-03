"""FPV catalogue: separate `fpv_*` tables seeded beside the fixed-wing ones, priced from `data/prices`, loaded by name.

Catalogue checks run against FIXTURE rows (ruling PF-7): the real registries stay empty until the research tasks.
"""

import dataclasses
import datetime as dt
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import Any, Final, Iterator

import pytest
from pydantic import BaseModel, ValidationError

from src.schemas.avionics_catalog import PRICE_NOT_FOUND
from src.schemas.price_list import DEFAULT_PRICE_DIR, PRICE_FILES, MotorPriceRow, PackPriceRow
from src.tools.cost.price_list import PriceList, load_price_list, reference_text
from src.tools.database import fpv_seed
from src.tools.database.fpv_seed import (CATALOG_KEY_FIELDS, FPV_CATALOG_TABLES, PRICED_FPV_TABLES, FpvCatalog,
                                         build_fpv_catalog, fpv_rows, load_fpv_part, price_fpv_catalog,
                                         seed_fpv_tables)
from src.tools.database.matcher import ComponentNotFoundError
from src.tools.database.seed_data import (CATALOG_TABLES, CATALOG_VERSION, catalog_rows, catalog_version,
                                          seed_database)
from src.tools.sizing.mission_solver import size_aircraft
from tests import fpv_fixtures as fx
from tests.reference_designs import CASES

PRE_FPV_CATALOG_VERSION: Final[int] = 11  # the version before the fpv_* tables existed (ruling PF-5)
FIXTURE_PRICE_USD: Final[float] = 10.0  # FIXTURE: a test input, not a researched price
CACHED_FPV_CATALOG: Final = fpv_seed.fpv_catalog  # held here: a test may patch the module attribute


@pytest.fixture(autouse=True)
def _fresh_fpv_catalog() -> Iterator[None]:
    CACHED_FPV_CATALOG.cache_clear()
    yield
    CACHED_FPV_CATALOG.cache_clear()


def _sqlite_table_names(db: Path) -> set[str]:
    with closing(sqlite3.connect(db)) as conn:
        return {name for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _explode(*_args: Any, **_kwargs: Any) -> None:
    raise AssertionError("fixed-wing code read the FPV catalogue")


def _rows(catalog: FpvCatalog) -> Iterator[tuple[str, BaseModel]]:
    for field in dataclasses.fields(catalog):
        for row in getattr(catalog, field.name):
            yield field.name, row


def _unpriced(catalog: FpvCatalog) -> list[str]:
    priced = {table.removeprefix("fpv_") for table in PRICED_FPV_TABLES}
    return [getattr(row, "name") for kind, row in _rows(catalog)
            if kind in priced and not getattr(row, "reference_price_usd")]


def _rows_citing(catalog: FpvCatalog, host: str) -> list[str]:
    return [kind for kind, row in _rows(catalog) if any(host in s.url for s in getattr(row, "sources"))]


def _duplicate_keys(catalog: FpvCatalog) -> list[tuple[str, tuple]]:
    seen: set[tuple[str, tuple]] = set()
    duplicates: list[tuple[str, tuple]] = []
    for kind, row in _rows(catalog):
        key = (kind, tuple(getattr(row, f) for f in CATALOG_KEY_FIELDS[kind]))
        if key in seen:
            duplicates.append(key)
        seen.add(key)
    return duplicates


def _fixture_price_list(item_key: str) -> PriceList:
    row = MotorPriceRow(item_key=item_key, vendor="FIXTURE vendor", product="FIXTURE product",
                        price_usd=FIXTURE_PRICE_USD, currency_original="USD", price_original=FIXTURE_PRICE_USD,
                        source_url=f"https://{fx.FIXTURE_SOURCE_HOST}/price", retrieved=fx.FIXTURE_RETRIEVED,
                        unit="each", unit_qty=1.0, vat="unknown")
    return PriceList(rows=(row,))


def test_fpv_tables_are_seeded_beside_the_fixed_wing_tables(tmp_path: Path) -> None:
    db = seed_database(tmp_path / "c.db")
    assert set(CATALOG_TABLES) | set(FPV_CATALOG_TABLES) <= _sqlite_table_names(db)
    assert catalog_version(db) == CATALOG_VERSION and CATALOG_VERSION > PRE_FPV_CATALOG_VERSION


def test_fpv_registry_is_separate_and_frames_are_unpriced() -> None:
    assert not set(FPV_CATALOG_TABLES) & set(CATALOG_TABLES)
    assert set(PRICED_FPV_TABLES) == set(FPV_CATALOG_TABLES) - {"fpv_frames"}
    assert {f.name for f in dataclasses.fields(FpvCatalog)} == set(CATALOG_KEY_FIELDS)


def test_fpv_part_round_trips_through_the_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: the fixture catalogue stands in for the registries
    catalog = price_fpv_catalog(fx.fixture_catalog(), None)
    monkeypatch.setattr(fpv_seed, "build_fpv_catalog", lambda _prices: catalog)
    # Act
    db = seed_database(tmp_path / "c.db")
    # Assert: every seeded table gives its row back, tuples and dated sources included
    for table in FPV_CATALOG_TABLES:
        (row,) = getattr(catalog, table.removeprefix("fpv_"))
        loaded = load_fpv_part(db, table, row.name)
        assert isinstance(loaded.id, int)
        assert loaded.model_copy(update={"id": None}) == row


def test_loading_re_runs_the_source_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    catalog = fx.fixture_catalog()
    monkeypatch.setattr(fpv_seed, "build_fpv_catalog", lambda _prices: catalog)
    db = seed_database(tmp_path / "c.db")
    unsourced = '[{"url": "https://fixture.invalid/x", "retrieved": "2026-01-01", "figures": ["mass_kg"]}]'
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE fpv_motors SET sources = ?", (unsourced,))
    with pytest.raises(ValidationError, match="kv has no source"):
        load_fpv_part(db, "fpv_motors", catalog.motors[0].name)


def test_load_fpv_part_names_what_is_missing(tmp_path: Path) -> None:
    db = seed_database(tmp_path / "c.db")
    with pytest.raises(ComponentNotFoundError, match="fpv_motors.*no such motor"):
        load_fpv_part(db, "fpv_motors", "no such motor")
    with pytest.raises(ValueError, match="propellers"):
        load_fpv_part(db, "propellers", "Carbon vtol prop 12x4in")
    with pytest.raises(FileNotFoundError):
        load_fpv_part(tmp_path / "absent.db", "fpv_motors", "x")


def test_seeding_refuses_two_parts_with_one_name() -> None:
    motor = fx.fixture_motor()
    with closing(sqlite3.connect(":memory:")) as conn, pytest.raises(sqlite3.IntegrityError):
        seed_fpv_tables(conn, fx.fixture_catalog(motors=(motor, motor)))


def test_fpv_rows_refuses_fixed_wing_tables() -> None:
    with pytest.raises(ValueError, match="fpv_motors"):
        fpv_rows("propellers")


def test_catalog_rows_refuses_fpv_tables() -> None:
    with pytest.raises(ValueError, match="fpv_motors"):
        catalog_rows("fpv_motors")


def test_fixed_wing_sizing_never_reads_fpv_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fpv_seed, "fpv_catalog", _explode)
    monkeypatch.setattr(fpv_seed, "fpv_rows", _explode)
    assert size_aircraft(CASES["g1"]).mtow_kg > 0


def test_every_fpv_part_carries_price_text(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: unpriced FIXTURE rows stand in for the registries; the check bites on them
    raw = fx.fixture_catalog()
    assert _unpriced(raw)
    monkeypatch.setattr(fpv_seed, "registered_fpv_catalog", lambda: raw)
    # Act + Assert: the cached catalogue gives every priced row its text
    for table in PRICED_FPV_TABLES:
        assert all(r.reference_price_usd for r in fpv_rows(table)), table
    assert not _unpriced(fpv_seed.fpv_catalog())


def test_price_text_comes_from_the_price_list() -> None:
    raw = fx.fixture_catalog()
    prices = _fixture_price_list(raw.motors[0].name)
    priced = price_fpv_catalog(raw, prices)
    assert priced.motors[0].reference_price_usd == reference_text(prices, raw.motors[0].name)
    assert priced.escs[0].reference_price_usd == PRICE_NOT_FOUND
    assert price_fpv_catalog(raw, None).motors[0].reference_price_usd == PRICE_NOT_FOUND
    assert priced.frames == raw.frames  # the frame stand-in is not priced


def test_no_fixture_source_in_catalogue() -> None:
    assert _rows_citing(fx.fixture_catalog(), fx.FIXTURE_SOURCE_HOST)  # the check bites on FIXTURE rows
    assert not _rows_citing(build_fpv_catalog(None), fx.FIXTURE_SOURCE_HOST)


def test_catalogue_names_unique_per_table() -> None:
    motor, row = fx.fixture_motor(), fx.fixture_thrust_row()
    assert not _duplicate_keys(fx.fixture_catalog())
    assert _duplicate_keys(fx.fixture_catalog(motors=(motor, motor), thrust_tables=(row, row))) == [
        ("motors", (motor.name,)), ("thrust_tables", (row.motor_name, row.propeller_name, row.voltage_v, 1.0))]
    assert not _duplicate_keys(build_fpv_catalog(None))


def test_pack_price_file_loads() -> None:
    assert PRICE_FILES["packs.csv"] is PackPriceRow
    rows = [r for r in load_price_list(DEFAULT_PRICE_DIR).rows if r.source_file == "packs.csv"]
    assert all(isinstance(r, PackPriceRow) for r in rows)


def test_pack_price_row_takes_pack_attributes() -> None:
    row = PackPriceRow(item_key="FIXTURE 6S pack", vendor="FIXTURE vendor", product="FIXTURE product",
                       price_usd=FIXTURE_PRICE_USD, currency_original="USD", price_original=FIXTURE_PRICE_USD,
                       source_url="https://fixture.invalid/p", retrieved=dt.date(2026, 1, 1), unit="each",
                       unit_qty=1.0, vat="unknown", chemistry="lipo", series="6", capacity_mah="1300")
    assert (row.series, row.capacity_mah) == (6, 1300.0)


def test_fpv_catalogue_schemas_do_not_import_the_database() -> None:
    code = ("import importlib, pkgutil, sys, src.schemas.fpv_catalog as package\n"
            "for module in pkgutil.iter_modules(package.__path__):\n"
            "    importlib.import_module(f'{package.__name__}.{module.name}')\n"
            "for name in ('src.tools.database.packs', 'src.tools.database.seed_data',"
            " 'src.tools.database.fpv_seed'):\n"
            "    assert name not in sys.modules, name")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False,
                            cwd=Path(__file__).resolve().parents[1])
    assert result.returncode == 0, result.stderr
