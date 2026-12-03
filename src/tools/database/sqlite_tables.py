"""The one SQLite table build both catalogue seeders use (fixed-wing `seed_data`, FPV `fpv_seed`): column types from
a model's annotations, CREATE with an autoincrement `id`, and the bulk INSERT. A leaf: pydantic and stdlib only."""

import sqlite3
import types
import typing
from typing import Any, Callable, Collection, Final, Iterable

from pydantic import BaseModel

ID_COLUMN: Final[str] = "id"
RowEncoder = Callable[[BaseModel], tuple[Any, ...]]


def is_optional(annotation: object) -> bool:
    return typing.get_origin(annotation) in (typing.Union, types.UnionType) and type(None) in typing.get_args(annotation)


def unwrap_optional(annotation: Any) -> Any:
    """`Optional[X]` -> `X` (the first non-None member); any other annotation unchanged."""
    if is_optional(annotation):
        return next(a for a in typing.get_args(annotation) if a is not type(None))
    return annotation


def sql_type(annotation: object) -> str:
    """float -> REAL, int -> INTEGER, everything else (str, Literal, bool, JSON text) -> TEXT."""
    base = unwrap_optional(annotation)
    if base is float:
        return "REAL"
    if base is int:
        return "INTEGER"
    return "TEXT"


def table_columns(model: type[BaseModel]) -> list[str]:
    """The model's stored columns in field order: every field except the autoincrement `id`."""
    return [name for name in model.model_fields if name != ID_COLUMN]


def create_table_sql(table: str, model: type[BaseModel], unique: Collection[str] = ()) -> str:
    columns: list[str] = [f"{ID_COLUMN} INTEGER PRIMARY KEY AUTOINCREMENT"]
    for name in table_columns(model):
        annotation = model.model_fields[name].annotation
        nullable: str = "" if is_optional(annotation) else " NOT NULL"
        columns.append(f"{name} {sql_type(annotation)}{nullable}{' UNIQUE' if name in unique else ''}")
    return f"CREATE TABLE {table} ({', '.join(columns)})"


def plain_values(row: BaseModel) -> tuple[Any, ...]:
    """The row's column values as they are (the fixed-wing encoder)."""
    return tuple(getattr(row, name) for name in table_columns(type(row)))


def rebuild_table(conn: sqlite3.Connection, table: str, model: type[BaseModel], rows: Iterable[BaseModel],
                  encode: RowEncoder = plain_values, unique: Collection[str] = ()) -> None:
    """Drop, create and fill `table` on `conn` (the caller owns the transaction; `table` must be a whitelisted name)."""
    columns: list[str] = table_columns(model)
    conn.execute(f"DROP TABLE IF EXISTS {table}")
    conn.execute(create_table_sql(table, model, unique))
    placeholders: str = ", ".join("?" for _ in columns)
    conn.executemany(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
                     [encode(row) for row in rows])
