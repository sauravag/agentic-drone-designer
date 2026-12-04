"""The shared source helper for the researched FPV rows (propulsion, Task 6; electronics, Task 7): one dated page,
the figures it backs and the quoted text that backs them (review M2: the schema matches field names only, so the quote
is the human check)."""

import datetime as dt
from typing import Final

from src.schemas.fpv_components import FpvSource

PROPULSION_RETRIEVED: Final[dt.date] = dt.date(2026, 12, 4)
MILLIOHM_TO_OHM: Final[float] = 1e-3


def quoted_source(url: str, figures: tuple[str, ...], quote: str) -> FpvSource:
    """A source retrieved on PROPULSION_RETRIEVED whose note quotes the page text behind `figures`."""
    return FpvSource(url=url, retrieved=PROPULSION_RETRIEVED, figures=figures, note=quote)
