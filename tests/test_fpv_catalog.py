"""FPV catalogue: separate `fpv_*` tables seeded beside the fixed-wing ones, priced from `data/prices`, loaded by name.

Catalogue checks run against FIXTURE rows (ruling PF-7): the real registries stay empty until the research tasks.
"""

import dataclasses
import datetime as dt
import hashlib
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import Final, Iterator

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
from tests import fpv_fixtures as fx

# The version before the fpv_* tables existed (ruling PF-5): 13, kit-fix's last number. The kit-fix merge set
# CATALOG_VERSION to 19, above every number either branch seeded (ruling FR-35); later-queue Task 10 bumped it to 20.
PRE_FPV_CATALOG_VERSION: Final[int] = 13
FIXTURE_PRICE_USD: Final[float] = 10.0  # FIXTURE: a test input, not a researched price
# sha256 of the fixed-wing tables' CREATE statements (sqlite_master, CATALOG_TABLES order) before the shared table
# build: the FPV work must leave them byte-identical (bool columns stay TEXT). Moved at the kit-fix merge only by
# kit-fix's power_modules.min_voltage_v column (ruling K-21); the DDL diff against master 9512142 is that column alone.
# Payload placement Phase A Task 1 (634b294): `payloads` gains `mount TEXT` (Payload.mount); that column is the whole
# DDL diff against master d1f3c9a, and every fpv_* table is unchanged. Task 11c: `payloads.sensor_type` loses its NOT
# NULL (Payload.sensor_type is None on a saved part whose sensor type left the catalogue: the LiDAR, 2026-12-17).
# re-pinned 2026-12-29 (Task 17a): the cell and battery tables gained the datasheet and pack-arrangement fields on this
# branch (4e2de202, 237c4de5, 69a62dd9); the FPV work does not change them
FIXED_WING_DDL_SHA256: Final[str] = "ab500ba91bc2798cbf9efe456c407b972ea020d77c510304fad3570578ad3446"
REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
# The research docs whose "## Unpriced parts" bullets declare the parts allowed to show PRICE_NOT_FOUND (PF-7).
RESEARCH_DOCS: Final[tuple[Path, ...]] = tuple(REPO_ROOT / "docs/research" / name for name in (
    "2026-12-03-fpv-propulsion.md", "2026-12-03-fpv-electronics.md"))
UNPRICED_HEADING: Final[str] = "## Unpriced parts"
BULLET: Final[str] = "- "


@pytest.fixture(autouse=True)
def _fresh_fpv_catalog() -> Iterator[None]:
    fpv_seed.fpv_catalog.cache_clear()
    yield
    fpv_seed.fpv_catalog.cache_clear()


def _run_python(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False, cwd=REPO_ROOT)


def _table_sql(db: Path, table: str) -> str:
    with closing(sqlite3.connect(db)) as conn:
        return conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]


def _sqlite_table_names(db: Path) -> set[str]:
    with closing(sqlite3.connect(db)) as conn:
        return {name for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _rows(catalog: FpvCatalog) -> Iterator[tuple[str, BaseModel]]:
    for field in dataclasses.fields(catalog):
        for row in getattr(catalog, field.name):
            yield field.name, row


def _unpriced(catalog: FpvCatalog) -> list[str]:
    priced = {table.removeprefix("fpv_") for table in PRICED_FPV_TABLES}
    return [getattr(row, "name") for kind, row in _rows(catalog)
            if kind in priced and not getattr(row, "reference_price_usd")]


def _declared_unpriced() -> set[str]:
    """Part names listed as bullets under a research doc's 'Unpriced parts' heading."""
    names: set[str] = set()
    for doc in RESEARCH_DOCS:
        section = doc.read_text(encoding="utf-8").split(UNPRICED_HEADING, 1)[1].split("\n## ", 1)[0]
        names |= {line.removeprefix(BULLET).strip() for line in section.splitlines() if line.startswith(BULLET)}
    return names


def _undeclared_price_not_found(catalog: FpvCatalog) -> list[str]:
    """Priced-table rows showing PRICE_NOT_FOUND that no research doc declares unpriced."""
    priced = {table.removeprefix("fpv_") for table in PRICED_FPV_TABLES}
    declared = _declared_unpriced()
    return [getattr(row, "name") for kind, row in _rows(catalog)
            if kind in priced and getattr(row, "reference_price_usd") == PRICE_NOT_FOUND
            and getattr(row, "name") not in declared]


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
    monkeypatch.setattr(fpv_seed, "catalogue_price_list", lambda: None)  # load-time price text: PRICE_NOT_FOUND
    # Act
    db = seed_database(tmp_path / "c.db")
    # Assert: every seeded table gives its row back, tuples and dated sources included
    for table in FPV_CATALOG_TABLES:
        (row,) = getattr(catalog, table.removeprefix("fpv_"))
        loaded = load_fpv_part(db, table, row.name)
        assert isinstance(loaded.id, int)
        assert loaded.model_copy(update={"id": None}) == row


def test_loading_refreshes_price_text_from_the_live_price_list(tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: seeded with no price list, so the stored text is PRICE_NOT_FOUND
    catalog = price_fpv_catalog(fx.fixture_catalog(), None)
    monkeypatch.setattr(fpv_seed, "build_fpv_catalog", lambda _prices: catalog)
    db = seed_database(tmp_path / "c.db")
    name = catalog.motors[0].name
    prices = _fixture_price_list(name)
    monkeypatch.setattr(fpv_seed, "catalogue_price_list", lambda: prices)
    # Act + Assert: an edited price shows without a reseed; the unpriced frame stays unpriced
    assert load_fpv_part(db, "fpv_motors", name).reference_price_usd == reference_text(prices, name)
    assert load_fpv_part(db, "fpv_escs", catalog.escs[0].name).reference_price_usd == PRICE_NOT_FOUND
    assert load_fpv_part(db, "fpv_frames", catalog.frames[0].name) == catalog.frames[0].model_copy(update={"id": 1})


def test_fixed_wing_table_sql_is_unchanged_and_shared(tmp_path: Path) -> None:
    db = seed_database(tmp_path / "c.db")
    ddl = "\n".join(_table_sql(db, table) for table in CATALOG_TABLES)
    assert hashlib.sha256(ddl.encode()).hexdigest() == FIXED_WING_DDL_SHA256
    # The FPV tables use the same type map: a bool column is TEXT there too; names are unique
    fc_sql = _table_sql(db, "fpv_flight_controllers")
    assert "has_analog_osd TEXT NOT NULL" in fc_sql and "name TEXT NOT NULL UNIQUE" in fc_sql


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


def test_fixed_wing_sizing_never_reads_fpv_rows() -> None:
    # seed_data imports fpv_seed at module top (ruling FR-3), so sizing may load the module: what it must never do is
    # build the FPV catalogue, cached (fpv_catalog) or direct (build_fpv_catalog, as seed_database calls it). A fresh
    # interpreter, so no other test has touched the cache; the counter wraps the module attribute both paths look up.
    code = ("from src.tools.database import fpv_seed\n"
            "from src.tools.sizing.mission_solver import size_aircraft\n"
            "from tests.reference_designs import CASES\n"
            "builds = []\n"
            "original = fpv_seed.build_fpv_catalog\n"
            "fpv_seed.build_fpv_catalog = lambda prices: builds.append(prices) or original(prices)\n"
            "assert size_aircraft(CASES['g1']).mtow_kg > 0\n"
            "assert not builds, f'sizing built the FPV catalogue {len(builds)} time(s)'\n"
            "assert fpv_seed.fpv_catalog.cache_info().misses == 0, 'sizing read the cached FPV catalogue'")
    result = _run_python(code)
    assert result.returncode == 0, result.stderr


def test_fpv_fixtures_do_not_load_the_matcher_stack() -> None:
    code = ("import sys, tests.fpv_fixtures\n"
            "for name in ('src.tools.database.matcher', 'src.tools.database.packs', 'src.tools.database.seed_data'):\n"
            "    assert name not in sys.modules, name")
    result = _run_python(code)
    assert result.returncode == 0, result.stderr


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


def test_real_catalogue_tables_are_full_priced_sourced_and_unique() -> None:  # ruling PF-7, added in Task 7
    catalog = fpv_seed.fpv_catalog()  # the registered rows priced from the live price list
    assert [field.name for field in dataclasses.fields(catalog) if not getattr(catalog, field.name)] == []
    assert _unpriced(catalog) == []
    assert _undeclared_price_not_found(catalog) == []  # review I1: 'price not found' is truthy, so check the text
    # Two-way: every declared-unpriced name is a real catalogue part that still shows PRICE_NOT_FOUND, so a part that
    # gains a price row, or is renamed, fails here until its research doc is updated.
    unpriced_now = {getattr(row, "name") for _, row in _rows(catalog)
                    if getattr(row, "reference_price_usd", None) == PRICE_NOT_FOUND}
    assert sorted(_declared_unpriced() - unpriced_now) == []
    assert _rows_citing(catalog, fx.FIXTURE_SOURCE_HOST) == []
    assert _duplicate_keys(catalog) == []


def test_price_clause_bites_on_an_unpriced_catalogue() -> None:  # review I1: the PF-7 price clause can fail
    assert _declared_unpriced()
    assert _undeclared_price_not_found(build_fpv_catalog(None))  # no price list: every row is PRICE_NOT_FOUND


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
    with pytest.raises(ValidationError, match="chemistry"):
        row.model_validate({**row.model_dump(), "chemistry": "nimh"})


def test_fpv_catalogue_schemas_do_not_import_the_database() -> None:
    code = ("import importlib, pkgutil, sys, src.schemas.fpv_catalog as package\n"
            "for module in pkgutil.iter_modules(package.__path__):\n"
            "    importlib.import_module(f'{package.__name__}.{module.name}')\n"
            "for name in ('src.tools.database.packs', 'src.tools.database.seed_data',"
            " 'src.tools.database.fpv_seed'):\n"
            "    assert name not in sys.modules, name")
    result = _run_python(code)
    assert result.returncode == 0, result.stderr
