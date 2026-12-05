"""Fill the catalogue's `reference_price_usd` display text from the price list (`data/prices`): one price source.

A named product with an exact price row gets its figure text; one without keeps its marker (`QUOTE_ONLY`
or `PRICE_NOT_FOUND`), never an invented figure. Generic payload classes carry no price text. With no readable price
list (None, ruling F-1) every row shows its marker: a bad price file never stops seeding or selection.
"""

from typing import Collection, Final, Optional, Sequence

from pydantic import BaseModel

from src.schemas.avionics_catalog import PRICE_NOT_FOUND, QUOTE_ONLY_VENDORS
from src.schemas.payload_catalog import QUOTE_ONLY
from src.tools.cost.price_list import PriceList, reference_text

__all__ = ["PRICED_TABLES", "fill_reference_prices", "fallback_marker", "priced_rows"]

PRICED_TABLES: Final[tuple[str, ...]] = ("payloads", "gps_units", "airspeed_sensors", "power_modules",
                                         "rc_receivers", "telemetry_links")


def fallback_marker(table: str, row: BaseModel) -> Optional[str]:
    """The text a row shows when the price list has no exact row for it."""
    if table == "payloads":
        if getattr(row, "vendor", None) is None:
            return None  # a generic sensor class: priced by comparables in the estimate, no catalogue text
        return QUOTE_ONLY
    if table == "telemetry_links" and getattr(row, "vendor", None) in QUOTE_ONLY_VENDORS:
        return QUOTE_ONLY
    return PRICE_NOT_FOUND


def priced_rows(table: str, rows: Sequence[BaseModel], prices: Optional[PriceList],
                priced_tables: Collection[str] = PRICED_TABLES) -> list[BaseModel]:
    """`rows` copied with `reference_price_usd` from `prices` (a table in `priced_tables`), else unchanged. The FPV
    catalogue passes its own priced tables, so both catalogues share this one price-text path."""
    if table not in priced_tables:
        return list(rows)
    return [row.model_copy(update={"reference_price_usd": _text(table, row, prices)}) for row in rows]


def fill_reference_prices(catalog: dict[str, list[BaseModel]],
                          prices: Optional[PriceList]) -> dict[str, list[BaseModel]]:
    """`catalog` with every priced table's rows copied with `reference_price_usd` set; other tables are shared."""
    return {table: priced_rows(table, rows, prices) for table, rows in catalog.items()}


def _text(table: str, row: BaseModel, prices: Optional[PriceList]) -> Optional[str]:
    found = reference_text(prices, getattr(row, "name")) if prices is not None else None
    return found if found is not None else fallback_marker(table, row)
