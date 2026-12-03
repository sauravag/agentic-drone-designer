"""The FPV catalogue (spec section 10.1): its own `fpv_*` tables beside the fixed-wing ones, never mixed into them.

Rows come from the researched registries in `src.schemas.fpv_catalog`, take their display price text from
`data/prices` (or PRICE_NOT_FOUND, never an invented figure) and are seeded by `seed_data.seed_database`. Every
collection-valued field (sources, prop_sizes_in, power_levels_mw, ...) is stored as JSON text by one shared encoder,
and loading validates each row again (`model_validate`), so a row edited on disk must still pass the source check.

Table keys: every seeded table has an autoincrement `id` and a UNIQUE `name`. Builds, thrust-table rows and practice
defaults are reference data held in code only (not seeded); their keys are the composite fields in
CATALOG_KEY_FIELDS.
"""

import dataclasses
import functools
import json
import sqlite3
import types
import typing
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Optional

from pydantic import BaseModel

from src.schemas.avionics_catalog import PRICE_NOT_FOUND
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
from src.tools.cost.price_list import PriceList, catalogue_price_list, reference_text
from src.tools.database.matcher import ComponentNotFoundError

__all__ = ["CATALOG_KEY_FIELDS", "FPV_CATALOG_TABLES", "PRICED_FPV_TABLES", "FpvCatalog", "build_fpv_catalog",
           "encode_row", "fpv_catalog", "fpv_rows", "load_fpv_part", "price_fpv_catalog", "registered_fpv_catalog",
           "seed_fpv_tables"]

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


def _price_text(name: str, prices: Optional[PriceList]) -> str:
    found = reference_text(prices, name) if prices is not None else None
    return found if found is not None else PRICE_NOT_FOUND


def price_fpv_catalog(catalog: FpvCatalog, prices: Optional[PriceList]) -> FpvCatalog:
    """`catalog` with every priced row's `reference_price_usd` taken from `prices` (PRICE_NOT_FOUND without one)."""
    priced = {attr: tuple(row.model_copy(update={"reference_price_usd": _price_text(row.name, prices)})
                          for row in getattr(catalog, attr))
              for attr in map(_attribute, PRICED_FPV_TABLES)}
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


def _unwrap_optional(annotation: Any) -> Any:
    """`Optional[X]` -> `X`; any other annotation unchanged."""
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        return args[0] if len(args) == 1 else annotation
    return annotation


def _json_fields(model: type[BaseModel]) -> frozenset[str]:
    """The model's collection-valued fields, stored as JSON text."""
    return frozenset(name for name, info in model.model_fields.items()
                     if typing.get_origin(_unwrap_optional(info.annotation)) in JSON_ORIGINS)


def _sql_type(annotation: Any) -> str:
    base = _unwrap_optional(annotation)
    if base is float:
        return "REAL"
    if base in (int, bool):
        return "INTEGER"
    return "TEXT"  # str, Literal and the JSON-encoded collections


def _columns(model: type[BaseModel]) -> list[str]:
    return [name for name in model.model_fields if name != "id"]


def _create_table_sql(table: str, model: type[BaseModel]) -> str:
    columns = ["id INTEGER PRIMARY KEY AUTOINCREMENT"]
    for name in _columns(model):
        annotation = model.model_fields[name].annotation
        nullable = _unwrap_optional(annotation) is not annotation
        constraint = ("" if nullable else " NOT NULL") + (" UNIQUE" if name in NAME_KEY else "")
        columns.append(f"{name} {_sql_type(annotation)}{constraint}")
    return f"CREATE TABLE {table} ({', '.join(columns)})"


def encode_row(row: BaseModel) -> tuple[Any, ...]:
    """The shared encoder: the row's column values in table order, every collection-valued field as JSON text."""
    json_fields = _json_fields(type(row))
    dumped = row.model_dump(mode="json", include=set(json_fields))
    return tuple(json.dumps(dumped[name]) if name in json_fields else getattr(row, name)
                 for name in _columns(type(row)))


def _decode_record(model: type[BaseModel], record: dict[str, Any]) -> dict[str, Any]:
    json_fields = _json_fields(model)
    return {name: json.loads(value) if name in json_fields and value is not None else value
            for name, value in record.items()}


def seed_fpv_tables(conn: sqlite3.Connection, catalog: FpvCatalog) -> None:
    """(Re)create every `fpv_*` table on `conn` and insert `catalog`'s rows (the caller owns the transaction)."""
    for table, model in FPV_CATALOG_TABLES.items():
        columns = _columns(model)
        conn.execute(f"DROP TABLE IF EXISTS {table}")  # table names come from FPV_CATALOG_TABLES only
        conn.execute(_create_table_sql(table, model))
        conn.executemany(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
                         [encode_row(row) for row in getattr(catalog, _attribute(table))])


def load_fpv_part(db_path: Path, table: str, name: str) -> BaseModel:
    """The part called `name` in an `fpv_*` table, validated again; ComponentNotFoundError when it is absent."""
    _attribute(table)  # refuses a table that is not an FPV table before it reaches the SQL
    model = FPV_CATALOG_TABLES[table]
    if not db_path.is_file():
        raise FileNotFoundError(f"COTS catalog not found at {db_path}; run `python -m src.tools.database.seed_data`")
    # mode=ro stops sqlite from creating an empty database on a bad path.
    with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        record = conn.execute(f"SELECT * FROM {table} WHERE name = ?", (name,)).fetchone()
    if record is None:
        raise ComponentNotFoundError(f"No part in {table} named {name!r}")
    return model.model_validate(_decode_record(model, dict(record)))
