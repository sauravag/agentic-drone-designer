"""Load and validate `data/prices/*.csv` into a `PriceList`.

A price file is edited in a spreadsheet, so the reader tolerates what a spreadsheet changes without changing the
data (UTF-8 BOM, CRLF, trailing blank rows, column order) and refuses what changes a figure (symbols, thousands
separators, comma decimals, stray quotes, a missing or extra column). Every refusal names `file:line`.

Only the listed CSVs (`PRICE_FILES`) may live in the price directory: all of them must be present, and any other
visible file (README, `*.CSV`, `.xlsx`, a spreadsheet's `~$` lock file) is rejected. Dot files are ignored.
"""

import csv
import datetime as dt
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Optional

from pydantic import ValidationError

from src.schemas.price_list import (
    COMPARABLE_PREFIX,
    DEFAULT_PRICE_DIR,
    PRICE_FILES,
    PriceRow,
    price_columns,
)

__all__ = ["DEFAULT_PRICE_DIR", "PRICE_FILES", "PriceList", "PriceListError", "default_price_list", "load_price_list"]

CSV_ENCODING: Final[str] = "utf-8-sig"  # strips a spreadsheet's BOM
VALUE_ERROR_PREFIX: Final[str] = "Value error, "
HEADER_LINE: Final[int] = 1
LINE_BREAK: Final[re.Pattern[bytes]] = re.compile(rb"\r\n|\r|\n")


class PriceListError(ValueError):
    """A price file is not valid; the message names `file:line` and the reason."""


@dataclass(frozen=True)
class PriceList:
    rows: tuple[PriceRow, ...]

    def exact(self, item_key: str) -> tuple[PriceRow, ...]:
        return tuple(r for r in self.rows if r.item_key == item_key)

    def comparables(self, category: str) -> tuple[PriceRow, ...]:
        return tuple(r for r in self.rows if r.is_comparable and r.category == category)

    def oldest(self) -> Optional[dt.date]:
        return min((r.retrieved for r in self.rows), default=None)

    def newest(self) -> Optional[dt.date]:
        return max((r.retrieved for r in self.rows), default=None)


def _reason(error: ValidationError) -> str:
    """One line per failed field: 'field: message'."""
    parts = []
    for item in error.errors():
        field = ".".join(str(p) for p in item["loc"])
        message = item["msg"].removeprefix(VALUE_ERROR_PREFIX)
        parts.append(f"{field}: {message}" if field else message)
    return "; ".join(parts)


def _check_header(name: str, header: list[str], expected: tuple[str, ...]) -> None:
    missing = [c for c in expected if c not in header]
    extra = [c for c in header if c not in expected]
    repeated = sorted({c for c in header if header.count(c) > 1})
    if missing or extra or repeated:
        raise PriceListError(
            f"{name}:{HEADER_LINE}: bad header (missing: {missing or 'none'}; unknown: {extra or 'none'}; "
            f"repeated: {repeated or 'none'})"
        )


def _row_values(name: str, line: int, header: list[str], cells: list[str]) -> dict[str, str]:
    """Header-keyed, stripped values; a blank cell is dropped so the model's default (or 'required') applies."""
    if len(cells) != len(header):
        raise PriceListError(f"{name}:{line}: {len(cells)} cells but the header has {len(header)}")
    values = {k: v.strip() for k, v in zip(header, cells)}
    return {k: v for k, v in values.items() if v or k == "notes"}


def _parse_rows(name: str, text: str, model: type[PriceRow]) -> list[PriceRow]:
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    rows: list[PriceRow] = []
    try:
        header = [h.strip() for h in next(reader, [])]
        _check_header(name, header, price_columns(model))
        while True:
            start = reader.line_num + 1  # first line of the next record (blank lines come back as [])
            cells = next(reader, None)
            if cells is None:
                return rows
            if any(c.strip() for c in cells):
                rows.append(_build_row(name, start, header, cells, model))
    except csv.Error as error:
        raise PriceListError(f"{name}:{reader.line_num}: unreadable CSV ({error})") from error


def _build_row(name: str, line: int, header: list[str], cells: list[str], model: type[PriceRow]) -> PriceRow:
    values = _row_values(name, line, header, cells)
    try:
        return model(**values, source_file=name, line=line)
    except ValidationError as error:
        raise PriceListError(f"{name}:{line}: {_reason(error)}") from error


def _read_file(path: Path, model: type[PriceRow]) -> list[PriceRow]:
    raw = path.read_bytes()
    try:
        text = raw.decode(CSV_ENCODING)
    except UnicodeDecodeError as error:
        line = len(LINE_BREAK.findall(raw[: error.start])) + 1  # CR, LF and CRLF each end one line
        raise PriceListError(f"{path.name}:{line}: not valid UTF-8 (byte {error.start}); re-save as CSV UTF-8") from error
    return _parse_rows(path.name, text, model)


def _check_unique(rows: list[PriceRow]) -> None:
    seen: dict[tuple[str, str, str], PriceRow] = {}
    for row in rows:
        key = (row.item_key.casefold(), row.vendor.casefold(), row.product.casefold())
        if key in seen:
            raise PriceListError(f"{row.ref}: duplicate (item_key, vendor, product), first at {seen[key].ref}")
        seen[key] = row


def _check_files(price_dir: Path) -> None:
    """Exactly the known files: an unexpected file (other name, case, extension) or a missing one is an error."""
    if not price_dir.is_dir():
        raise PriceListError(f"{price_dir}: price directory not found")
    present = {p.name for p in price_dir.iterdir() if p.is_file() and not p.name.startswith(".")}
    unexpected = sorted(present - set(PRICE_FILES))
    if unexpected:
        raise PriceListError(f"{', '.join(unexpected)}: not a price file (known: {', '.join(PRICE_FILES)})")
    missing = [n for n in PRICE_FILES if n not in present]
    if missing:
        raise PriceListError(f"{', '.join(missing)}: price file missing from {price_dir}")


def load_price_list(price_dir: Path) -> PriceList:
    """Read every price file in `price_dir`; an unexpected or missing file, bad header or bad row raises."""
    _check_files(price_dir)
    rows: list[PriceRow] = []
    for name, model in PRICE_FILES.items():
        rows.extend(_read_file(price_dir / name, model))
    _check_unique(rows)
    return PriceList(rows=tuple(rows))


def default_price_list() -> PriceList:
    """The repo's researched price list; `DEFAULT_PRICE_DIR` is read at call time so tests can monkeypatch it."""
    return load_price_list(DEFAULT_PRICE_DIR)
