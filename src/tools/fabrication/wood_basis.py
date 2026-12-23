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

BALSA_SHEAR_PA: Final[float] = 2.1e6
BALSA_SHEAR_PA_BASIS: Final[str] = (
    f"{_HANDBOOK}, table 5-5a, balsa (Ochroma pyramidale), specific gravity 0.16, 12 % moisture: shear parallel to "
    "grain 2,100 kPa. An average of tests; the handbook doubts that its table 5-5 represents a species. The kit's "
    "balsa is booked at the same density, 160 kg/m3 (`stringer_density_kg_m3`); a lighter sheet is weaker")

BALSA_ROLLING_SHEAR_PA: Final[float] = 0.18 * BALSA_SHEAR_PA  # 0.38 MPa
BALSA_ROLLING_SHEAR_PA_BASIS: Final[str] = (
    f"{_HANDBOOK}, 'Rolling shear strength': 'In limited tests, rolling shear strength averaged 18% to 28% of "
    "parallel-to-grain shear values.' The lower end, on balsa's own value. Applied to what is glued to the inner face "
    "of the pod's cover and pulls it up or down, across its grain. No test of balsa itself was found")
