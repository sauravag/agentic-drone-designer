"""Fill the catalogue's `reference_price_usd` display text from the price list (`data/prices`): one price source.

A named product with an exact price row gets its figure text; one without keeps its marker (`QUOTE_ONLY`
or `PRICE_NOT_FOUND`), never an invented figure. Generic payload classes carry no price text.
"""

from typing import Final, Optional

from pydantic import BaseModel

from src.schemas.avionics_catalog import PRICE_NOT_FOUND, QUOTE_ONLY_VENDORS
from src.schemas.payload_catalog import QUOTE_ONLY
from src.tools.cost.price_list import PriceList, reference_text

__all__ = ["PRICED_TABLES", "fill_reference_prices", "fallback_marker"]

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


def fill_reference_prices(catalog: dict[str, list[BaseModel]], prices: PriceList) -> dict[str, list[BaseModel]]:
    """`catalog` with every priced table's rows copied with `reference_price_usd` set; other tables are shared."""
    filled = dict(catalog)
    for table in PRICED_TABLES:
        filled[table] = [
            row.model_copy(update={"reference_price_usd": _text(table, row, prices)}) for row in catalog[table]
        ]
    return filled


def _text(table: str, row: BaseModel, prices: PriceList) -> Optional[str]:
    found = reference_text(prices, getattr(row, "name"))
    return found if found is not None else fallback_marker(table, row)
