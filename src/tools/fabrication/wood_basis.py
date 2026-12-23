"""Sourced strengths of solid wood for the flat-sided kit's checks (Pa). Each has a `<NAME>_BASIS` with its source."""

from typing import Final

_HANDBOOK: Final[str] = (
    "Wood Handbook, USDA Forest Products Laboratory, FPL-GTR-190 (2010), chapter 5, read 2026-12-23 in a copy at "
    "precisebits.com (the laboratory's own server refused the request)")

BIRCH_FLAT_CRUSH_PA: Final[float] = 4.1e6
BIRCH_FLAT_CRUSH_PA_BASIS: Final[str] = (
    f"{_HANDBOOK}, table 5-3a, compression perpendicular to grain at 12 % moisture: paper birch 4,100 kPa, the lowest "
    "of the three birches (yellow 6,700, sweet 7,400). Applied to a nut pulled flat onto birch plywood, whose plies "
    "all lie across the load")
