"""The FPV catalogue (spec section 10.1): its own `fpv_*` tables beside the fixed-wing ones, never mixed into them.

Rows come from the researched registries in `src.schemas.fpv_catalog`, take their display price text through the
catalogue's one price path (`catalog_prices.priced_rows`: the price list, else PRICE_NOT_FOUND, never an invented
figure) and are seeded by `seed_data.seed_database` with the shared table build (`sqlite_tables`). Every
collection-valued field (sources, prop_sizes_in, power_levels_mw, ...) is stored as JSON text by one shared encoder,
and loading validates each row again (`model_validate`), so a row edited on disk must still pass the source check.

Table keys: every seeded table has an autoincrement `id` and a UNIQUE `name`. Builds, thrust-table rows and practice
defaults are reference data held in code only (not seeded); their keys are the composite fields in
CATALOG_KEY_FIELDS.

Imports only schemas and leaf modules (no matcher, packs or seed_data), so seed_data imports it at module top.
"""

import dataclasses
import enum
import functools
import json
import sqlite3
import typing
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Optional, Union

from pydantic import BaseModel

from src.schemas.fpv_catalog.electronics import (FPV_ANTENNAS, FPV_CAMERAS, FPV_FLIGHT_CONTROLLERS, FPV_GOGGLES,
                                                 FPV_GPS_UNITS, FPV_RECEIVERS, FPV_VTXS)
from src.schemas.fpv_catalog.escs import FPV_ESCS
from src.schemas.fpv_catalog.motors import FPV_MOTORS
from src.schemas.fpv_catalog.packs import FPV_PACKS
from src.schemas.fpv_catalog.propellers import FPV_PROPELLERS
from src.schemas.fpv_catalog.references import COMMERCIAL_BUILDS, COMMERCIAL_FRAMES, PRACTICE_DEFAULTS
from src.schemas.fpv_catalog.thrust_tables import FPV_THRUST_TABLES
from src.schemas.fpv_components import (FpvAntenna, FpvCamera, FpvEsc, FpvFlightController, FpvGoggles, FpvGps,
                                        FpvMotor, FpvPack, FpvPropeller, FpvReceiver, FpvVtx)
from src.schemas.fpv_references import CommercialBuild, CommercialFrame, PracticeDefault, ThrustTableRow
from src.tools.cost.price_list import PriceList, catalogue_price_list
from src.tools.database.catalog_prices import priced_rows
from src.tools.database.errors import ComponentNotFoundError
from src.tools.database.sqlite_tables import rebuild_table, table_columns, unwrap_optional

__all__ = ["CATALOG_KEY_FIELDS", "FPV_CATALOG_TABLES", "LIVE_PRICES", "PRICED_FPV_TABLES", "FpvCatalog", "PriceSource",
           "build_fpv_catalog", "encode_row", "fpv_catalog", "fpv_rows", "load_fpv_part", "load_fpv_parts",
           "price_fpv_catalog", "registered_fpv_catalog", "seed_fpv_tables"]

FPV_TABLE_PREFIX: Final[str] = "fpv_"
FRAME_TABLE: Final[str] = "fpv_frames"
FPV_CATALOG_TABLES: Final[dict[str, type[BaseModel]]] = {
    "fpv_motors": FpvMotor,
    "fpv_propellers": FpvPropeller,
    "fpv_escs": FpvEsc,
    "fpv_packs": FpvPack,
    "fpv_flight_controllers": FpvFlightController,
    "fpv_gps_units": FpvGps,
    "fpv_receivers": FpvReceiver,
    "fpv_cameras": FpvCamera,
    "fpv_vtxs": FpvVtx,
    "fpv_antennas": FpvAntenna,
    "fpv_goggles": FpvGoggles,
    FRAME_TABLE: CommercialFrame,
}
# The commercial frame is a phase-1 mass stand-in, not a part on the parts list: it carries no price.
PRICED_FPV_TABLES: Final[tuple[str, ...]] = tuple(t for t in FPV_CATALOG_TABLES if t != FRAME_TABLE)
NAME_KEY: Final[tuple[str, ...]] = ("name",)


class _Live(enum.Enum):
    PRICES = "live"


# `prices` default of the loaders: read the live price list (an explicit None means "no price list": every marker).
LIVE_PRICES: Final = _Live.PRICES
PriceSource = Union[PriceList, None, _Live]
JSON_ORIGINS: Final[frozenset[type]] = frozenset({tuple, list, dict, set, frozenset})


@dataclass(frozen=True)
class FpvCatalog:
    """Every FPV row: one tuple per `fpv_*` table (attribute = table name without the prefix), plus the reference
    data that lives in code only (builds, thrust_tables, practice)."""

    motors: tuple[FpvMotor, ...]
    propellers: tuple[FpvPropeller, ...]
    escs: tuple[FpvEsc, ...]
    packs: tuple[FpvPack, ...]
    flight_controllers: tuple[FpvFlightController, ...]
    gps_units: tuple[FpvGps, ...]
    receivers: tuple[FpvReceiver, ...]
    cameras: tuple[FpvCamera, ...]
    vtxs: tuple[FpvVtx, ...]
    antennas: tuple[FpvAntenna, ...]
    goggles: tuple[FpvGoggles, ...]
    frames: tuple[CommercialFrame, ...]
    builds: tuple[CommercialBuild, ...]
    thrust_tables: tuple[ThrustTableRow, ...]
    practice: tuple[PracticeDefault, ...]


# The fields that identify one row of each FpvCatalog attribute: no two rows may share them.
CATALOG_KEY_FIELDS: Final[dict[str, tuple[str, ...]]] = {
    **{table.removeprefix(FPV_TABLE_PREFIX): NAME_KEY for table in FPV_CATALOG_TABLES},
    "builds": NAME_KEY,
    "thrust_tables": ("motor_name", "propeller_name", "voltage_v", "throttle"),
    "practice": ("profile", "field"),
}


def _attribute(table: str) -> str:
    """The FpvCatalog attribute holding `table`'s rows; ValueError for a table that is not an FPV table."""
    if table not in FPV_CATALOG_TABLES:
        raise ValueError(f"Unknown FPV catalog table {table!r}; expected one of {sorted(FPV_CATALOG_TABLES)}")
    return table.removeprefix(FPV_TABLE_PREFIX)


def registered_fpv_catalog() -> FpvCatalog:
    """The researched rows as written in the registries (no price text filled)."""
    return FpvCatalog(
        motors=FPV_MOTORS, propellers=FPV_PROPELLERS, escs=FPV_ESCS, packs=FPV_PACKS,
        flight_controllers=FPV_FLIGHT_CONTROLLERS, gps_units=FPV_GPS_UNITS, receivers=FPV_RECEIVERS,
        cameras=FPV_CAMERAS, vtxs=FPV_VTXS, antennas=FPV_ANTENNAS, goggles=FPV_GOGGLES, frames=COMMERCIAL_FRAMES,
        builds=COMMERCIAL_BUILDS, thrust_tables=FPV_THRUST_TABLES, practice=PRACTICE_DEFAULTS)


def price_fpv_catalog(catalog: FpvCatalog, prices: Optional[PriceList]) -> FpvCatalog:
    """`catalog` with every priced row's `reference_price_usd` taken from `prices` (PRICE_NOT_FOUND without one)."""
    priced = {_attribute(table): tuple(priced_rows(table, getattr(catalog, _attribute(table)), prices,
                                                   PRICED_FPV_TABLES))
              for table in PRICED_FPV_TABLES}
    return dataclasses.replace(catalog, **priced)


def build_fpv_catalog(prices: Optional[PriceList]) -> FpvCatalog:
    """The registered rows priced from `prices`."""
    return price_fpv_catalog(registered_fpv_catalog(), prices)


@functools.lru_cache(maxsize=1)
def fpv_catalog() -> FpvCatalog:
    """The FPV catalogue priced from the live price list (built once; rows are frozen)."""
    return build_fpv_catalog(catalogue_price_list())


def fpv_rows(table: str) -> list:
    """The priced rows of an `fpv_*` table; ValueError for any other table."""
    return list(getattr(fpv_catalog(), _attribute(table)))


def _json_fields(model: type[BaseModel]) -> frozenset[str]:
    """The model's collection-valued fields, stored as JSON text."""
    return frozenset(name for name, info in model.model_fields.items()
                     if typing.get_origin(unwrap_optional(info.annotation)) in JSON_ORIGINS)


def encode_row(row: BaseModel) -> tuple[Any, ...]:
    """The shared encoder: the row's column values in table order, every collection-valued field as JSON text."""
    json_fields = _json_fields(type(row))
    dumped = row.model_dump(mode="json", include=set(json_fields))
    return tuple(json.dumps(dumped[name]) if name in json_fields else getattr(row, name)
                 for name in table_columns(type(row)))


def _decode_record(model: type[BaseModel], record: dict[str, Any]) -> dict[str, Any]:
    json_fields = _json_fields(model)
    return {name: json.loads(value) if name in json_fields and value is not None else value
            for name, value in record.items()}


def seed_fpv_tables(conn: sqlite3.Connection, catalog: FpvCatalog) -> None:
    """(Re)create every `fpv_*` table on `conn` and insert `catalog`'s rows (the caller owns the transaction)."""
    for table, model in FPV_CATALOG_TABLES.items():
        rebuild_table(conn, table, model, getattr(catalog, _attribute(table)), encode=encode_row, unique=NAME_KEY)


def _records(db_path: Path, table: str, name: Optional[str]) -> list[dict[str, Any]]:
    """The raw rows of an `fpv_*` table (only the one called `name`, when given), read-only."""
    _attribute(table)  # refuses a table that is not an FPV table before it reaches the SQL
    if not db_path.is_file():
        raise FileNotFoundError(f"COTS catalog not found at {db_path}; run `python -m src.tools.database.seed_data`")
    where, params = ("", ()) if name is None else (" WHERE name = ?", (name,))
    # mode=ro stops sqlite from creating an empty database on a bad path.
    with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(f"SELECT * FROM {table}{where} ORDER BY name", params).fetchall()]


def _validated(table: str, records: list[dict[str, Any]], prices: PriceSource) -> list[BaseModel]:
    """`records` validated again (never model_construct), their price text refreshed from `prices` (the live price
    list by default) as `matcher.load_catalog` does."""
    model = FPV_CATALOG_TABLES[table]
    parts = [model.model_validate(_decode_record(model, record)) for record in records]
    price_list = catalogue_price_list() if prices is LIVE_PRICES else prices
    return priced_rows(table, parts, price_list, PRICED_FPV_TABLES)


def load_fpv_part(db_path: Path, table: str, name: str, prices: PriceSource = LIVE_PRICES) -> BaseModel:
    """The part called `name` in an `fpv_*` table, validated again, its price text refreshed from the live price list
    (or `prices`, read once by a caller loading many parts) as `matcher.load_catalog` does; ComponentNotFoundError
    when it is absent."""
    records = _records(db_path, table, name)
    if not records:
        raise ComponentNotFoundError(f"No part in {table} named {name!r}")
    (priced,) = _validated(table, records, prices)
    return priced


def load_fpv_parts(db_path: Path, table: str, prices: PriceSource = LIVE_PRICES) -> list[BaseModel]:
    """Every part in an `fpv_*` table, by name, loaded as `load_fpv_part` loads one (an empty table gives [])."""
    return _validated(table, _records(db_path, table, None), prices)
