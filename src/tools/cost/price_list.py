"""Load and validate `data/prices/*.csv` into a `PriceList`.

A price file is edited in a spreadsheet, so the reader tolerates what a spreadsheet changes without changing the
data (UTF-8 BOM, CRLF, trailing blank rows, column order) and refuses what changes a figure (symbols, thousands
separators, comma decimals, stray quotes, a missing or extra column). Every refusal names `file:line`.

Only the listed CSVs (`PRICE_FILES`) may live in the price directory: all of them must be present, and any other
visible file (README, `*.CSV`, `.xlsx`, a spreadsheet's `~$` lock file) is rejected. Dot files are ignored.
"""

import argparse
import contextlib
import contextvars
import csv
import datetime as dt
import functools
import io
import logging
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Iterator, Optional, Sequence

from pydantic import ValidationError

from src.schemas.price_list import (
    DEFAULT_PRICE_DIR,
    PRICE_FILES,
    PriceRow,
    price_columns,
)

__all__ = ["DEFAULT_PRICE_DIR", "PRICE_FILES", "PriceList", "PriceListError", "bundle_reference_text",
           "catalogue_price_list", "default_price_list", "is_cautioned", "load_price_list", "reference_text"]

CSV_ENCODING: Final[str] = "utf-8-sig"  # strips a spreadsheet's BOM
VALUE_ERROR_PREFIX: Final[str] = "Value error, "
HEADER_LINE: Final[int] = 1
LINE_BREAK: Final[re.Pattern[bytes]] = re.compile(rb"\r\n|\r|\n")
PRICE_CACHE_SIZE: Final[int] = 8  # the repo list plus a few test copies; keyed on each file's mtime and size

logger = logging.getLogger(__name__)


class PriceListError(ValueError):
    """A price file is not valid; the message names `file:line` and the reason."""


@dataclass(frozen=True)
class PriceList:
    rows: tuple[PriceRow, ...]

    def exact(self, item_key: str) -> tuple[PriceRow, ...]:
        return tuple(r for r in self.rows if r.item_key == item_key)

    def comparables(self, category: str) -> tuple[PriceRow, ...]:
        return tuple(r for r in self.rows if r.is_comparable and r.category == category)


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


FileState = tuple[tuple[str, int, int], ...]
MAX_STATE_READS: Final[int] = 3  # tries to read the folder in one state before reading it uncached


# Task 13n: a closure looks at the price folder once (`frozen_file_state`), not on every sizing pass; outside one,
# every look is fresh. A context variable, so concurrent closures (threads) each hold their own.
_FROZEN_STATES: contextvars.ContextVar[Optional[dict[Path, FileState]]] = contextvars.ContextVar(
    "frozen_price_file_states", default=None)


@contextlib.contextmanager
def frozen_file_state() -> Iterator[None]:
    """Within this block `_file_state` reads each folder once (one closure: the folder does not change in a run)."""
    token = _FROZEN_STATES.set({})
    try:
        yield
    finally:
        _FROZEN_STATES.reset(token)


def _file_state(price_dir: Path) -> FileState:
    """(name, mtime_ns, size) of every visible file: an edited, added or removed file changes the cache key. Read
    once per folder inside `frozen_file_state`."""
    frozen = _FROZEN_STATES.get()
    if frozen is None:
        return _read_file_state(price_dir)
    if price_dir not in frozen:
        frozen[price_dir] = _read_file_state(price_dir)
    return frozen[price_dir]


def _read_file_state(price_dir: Path) -> FileState:
    if not price_dir.is_dir():
        return ()
    stats = ((p.name, p.stat()) for p in price_dir.iterdir() if p.is_file() and not p.name.startswith("."))
    return tuple(sorted((name, st.st_mtime_ns, st.st_size) for name, st in stats))


class _StateMoved(Exception):
    """The folder is not in the state a cache key names (it changed): the list read is not cached under that key."""

    def __init__(self, state: FileState) -> None:
        super().__init__("the price folder changed")
        self.state = state


@functools.lru_cache(maxsize=PRICE_CACHE_SIZE)
def _cached_list(price_dir: Path, state: FileState) -> PriceList:
    """The list read while the folder is in `state`, the cache key (fix round 1, M7: a closure's frozen state may be
    older than the folder; what is read then is kept under the state actually read, never under the frozen one). A
    failed load is not cached, so a fixed file is read again."""
    if _read_file_state(price_dir) != state:
        raise _StateMoved(_read_file_state(price_dir))
    loaded = load_price_list(price_dir)
    after = _read_file_state(price_dir)
    if after != state:  # changed while it was read
        raise _StateMoved(after)
    return loaded


def default_price_list() -> PriceList:
    """The repo's researched price list, read once per file state (`DEFAULT_PRICE_DIR` is read at call time so tests
    can monkeypatch it). Raises PriceListError: the estimate turns that into a run warning (R10). Inside a closure the
    folder's state is looked at once (`frozen_file_state`); a list no longer cached for it is read and kept under the
    state actually read, which the rest of the closure then uses."""
    folder = DEFAULT_PRICE_DIR
    state = _file_state(folder)
    for _ in range(MAX_STATE_READS):
        try:
            return _cached_list(folder, state)
        except _StateMoved as moved:
            state = moved.state
            frozen = _FROZEN_STATES.get()
            if frozen is not None:
                frozen[folder] = state
    return load_price_list(folder)  # a folder still changing: read it, uncached


@functools.lru_cache(maxsize=PRICE_CACHE_SIZE)
def _warn_unreadable(price_dir: Path, state: FileState, error: str) -> None:
    """Log an unreadable price list once per file state (the cache key), not on every catalogue load."""
    logger.warning("[Tool] price list unreadable, catalogue prices shown as markers: %s", error)


def catalogue_price_list() -> Optional[PriceList]:
    """The price list for display text in sizing, selection and seeding (ruling F-1): None when it cannot be read, so
    those fall back to their PRICE_NOT_FOUND / QUOTE_ONLY markers and a bad price file never fails a design run."""
    try:
        return default_price_list()
    except (PriceListError, OSError) as error:
        _warn_unreadable(DEFAULT_PRICE_DIR, _file_state(DEFAULT_PRICE_DIR), str(error))
        return None


RANGE_SEPARATOR: Final[str] = "–"  # en dash, as in the catalogue's earlier price text
# A row whose notes contain one of these phrases (case-insensitive) warns the reader off the figure: its catalogue
# text ends with PRICE_NOTE_MARKER. Extend the list when a researcher words a new caution.
CAUTION_PHRASES: Final[tuple[str, ...]] = ("not representative",)
PRICE_NOTE_MARKER: Final[str] = " (see price note)"
VAT_INCLUDED_MARKER: Final[str] = " (incl. VAT)"  # ruling C-3: a VAT-inclusive figure is flagged, not de-VATted


def is_cautioned(row: PriceRow) -> bool:
    """The row's notes warn the reader off its figure (a CAUTION_PHRASES phrase, case-insensitive)."""
    return any(p in row.notes.casefold() for p in CAUTION_PHRASES)


def _money(value: float) -> str:
    return f"${value:,.2f}"


def _span_text(low: float, high: float, source: str, retrieved: dt.date) -> str:
    """'$267.59 (RobotShop, retrieved 2026-12-02)' or '$450.00–$546.00 (2 retailers, retrieved 2026-12-02)'."""
    figure = _money(low) if low == high else f"{_money(low)}{RANGE_SEPARATOR}{_money(high)}"
    return f"{figure} ({source}, retrieved {retrieved.isoformat()})"


def _caution_marker(rows: list[PriceRow]) -> str:
    """PRICE_NOTE_MARKER when any row's notes carry a caution phrase, VAT_INCLUDED_MARKER when any price includes
    VAT; nothing otherwise."""
    caution = PRICE_NOTE_MARKER if any(is_cautioned(r) for r in rows) else ""
    return caution + (VAT_INCLUDED_MARKER if any(r.vat == "incl" for r in rows) else "")


def reference_text(prices: PriceList, item_key: str) -> Optional[str]:
    """Display text for a named product's exact price row(s); None when the list has no exact row (the caller keeps
    its quote-only / not-found marker: a figure is never invented). Several retailers give their min-max."""
    rows = prices.exact(item_key)
    if not rows:
        return None
    vendors = {r.vendor for r in rows}
    source = next(iter(vendors)) if len(vendors) == 1 else f"{len(vendors)} retailers"
    unit_prices = [r.unit_price_usd for r in rows]
    text = _span_text(min(unit_prices), max(unit_prices), source, min(r.retrieved for r in rows))
    return text + _caution_marker(list(rows))


def bundle_reference_text(prices: PriceList, item_keys: tuple[str, ...]) -> Optional[str]:
    """Display text for a bundle: the components' summed range. None unless every component has an exact row (a
    partial sum would understate the bundle)."""
    parts = [prices.exact(key) for key in item_keys]
    if not parts or not all(parts):
        return None
    low = sum(min(r.unit_price_usd for r in rows) for rows in parts)
    high = sum(max(r.unit_price_usd for r in rows) for rows in parts)
    retrieved = min(r.retrieved for rows in parts for r in rows)
    text = _span_text(low, high, f"{len(item_keys)} listed parts", retrieved)
    return text + _caution_marker([r for rows in parts for r in rows])


LOAD_FAILURE_EXIT: Final[int] = 3  # 2 is argparse's usage-error code


def _non_negative_days(text: str) -> int:
    days = int(text)
    if days < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return days


def main(argv: Optional[Sequence[str]] = None) -> int:
    """`--check [--max-age-days N] [--network]`: print the refresh report. Exit codes: 0 nothing stale or dead,
    1 a row is stale or its URL is dead, 2 bad command line (argparse), 3 the price files do not load.
    Never writes a file."""
    from src.tools.cost import refresh  # imported here: refresh imports this module

    parser = argparse.ArgumentParser(prog="python -m src.tools.cost.price_list", description=__doc__)
    parser.add_argument("--check", action="store_true", required=True, help="list stale, unpriced and dead-URL rows")
    parser.add_argument("--max-age-days", type=_non_negative_days, default=refresh.STALE_AFTER_DAYS, help="age that makes a row stale")
    parser.add_argument("--network", action="store_true", help="also request each source URL (HEAD, else GET)")
    args = parser.parse_args(argv)
    try:
        prices = default_price_list()
    except PriceListError as error:
        print(error, file=sys.stderr)
        return LOAD_FAILURE_EXIT
    report = refresh.check(prices, refresh.today(), args.max_age_days, args.network)
    print(refresh.format_report(report))
    return 1 if report.stale or report.unresolved else 0


if __name__ == "__main__":
    raise SystemExit(main())
