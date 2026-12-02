"""Price one BOM part: a bundle when the catalogue name is a set of listed parts, else the exact rows for the name,
else the part kind's comparables, else None ("no estimate"). Reported only: nothing here feeds sizing or selection.
"""

import re
from typing import Any, Callable, Final, Optional

from pydantic import BaseModel

from src.schemas.avionics_catalog import TELEMETRY_LINKS
from src.schemas.components import (Cell, CompanionComputer, CruiseMotor, Esc, IceGenerator, Payload, Propeller,
                                    TelemetryLink, VtolMotor)
from src.schemas.payload_catalog import EDITED_SUFFIX
from src.schemas.requirements import ARK_JETSON_PAB
from src.tools.cost import comparables as cmp
from src.tools.cost.price_list import PriceList
from src.tools.cost.rules import Priced, bundle_price, comparable_price, exact_price
from src.tools.database.matcher import ARK_STACK_PRICE_KEYS, AVIONICS_REFERENCE

# The pitot tube set the 3DR store offers as a +$26.00 option on both 3DR sensor pages (data/prices/avionics.csv).
PITOT_SET_KEY: Final[str] = "3DR pitot tube set (sensor-page option)"
# Sensors whose catalogue mass includes the pitot while their price row is the base price with the pitot not bundled
# (both rows' notes: "the catalogue mass includes the pitot, so add it separately"): priced with the pitot set.
PITOT_PRICED_SEPARATELY: Final[tuple[str, ...]] = (
    "mRo I2C airspeed sensor MS4525DO with pitot (3DR store)", "3DR CAN Airspeed DLVR")
# "<radio> + Boost S-Band (assumed pair)" / "(assumed ground pair)": the radio and the Boost, each its own listing.
ASSUMED_PAIR: Final[re.Pattern[str]] = re.compile(
    r"^(?P<radio>.+) \+ (?P<boost>Boost [A-Z]-Band) \(assumed (ground )?pair\)$")
BOOST_VENDOR: Final[str] = "Doodle Labs"


def _pair_bundles() -> dict[str, tuple[str, ...]]:
    names = [n for link in TELEMETRY_LINKS for n in (link.name, link.ground_unit_name) if n is not None]
    found = {n: ASSUMED_PAIR.match(n) for n in names}
    return {n: (m.group("radio"), f"{BOOST_VENDOR} {m.group('boost')}") for n, m in found.items() if m is not None}


BUNDLES: Final[dict[str, tuple[str, ...]]] = {
    AVIONICS_REFERENCE[ARK_JETSON_PAB]: ARK_STACK_PRICE_KEYS,
    **_pair_bundles(),
    **{name: (name, PITOT_SET_KEY) for name in PITOT_PRICED_SEPARATELY},
}

Matcher = Callable[[Any, PriceList], cmp.Matches]
MATCHERS: Final[dict[type[BaseModel], Matcher]] = {
    CruiseMotor: cmp.motor_matches,
    VtolMotor: cmp.motor_matches,
    Propeller: cmp.propeller_matches,
    Esc: cmp.esc_matches,
    Cell: cmp.cell_matches,
    IceGenerator: cmp.generator_matches,
    Payload: cmp.payload_matches,
    TelemetryLink: cmp.datalink_matches,
    CompanionComputer: lambda _part, prices: cmp.companion_matches(prices),
}


def catalogue_name(part: BaseModel) -> str:
    """The price-list key of a part: its catalogue name (an edited payload is the same product, suffix stripped)."""
    name = str(getattr(part, "name"))
    return name.removesuffix(EDITED_SUFFIX) if isinstance(part, Payload) else name


def price_key(key: str, prices: PriceList) -> Optional[Priced]:
    """Exact or bundle price of a named key (ground units, electrical keys); never comparables."""
    if key in BUNDLES:
        return bundle_price([exact_price(prices.exact(k)) for k in BUNDLES[key]])
    return exact_price(prices.exact(key))


def _comparables(part: BaseModel, prices: PriceList) -> Optional[Priced]:
    matcher = MATCHERS.get(type(part))
    return comparable_price(matcher(part, prices)) if matcher is not None else None


def price_part(part: BaseModel, prices: PriceList) -> Optional[Priced]:
    """Bundle if the name is keyed (None if a component is unpriced), else exact rows, else comparables, else None."""
    name = catalogue_name(part)
    if name in BUNDLES:
        return price_key(name, prices)
    return exact_price(prices.exact(name)) or _comparables(part, prices)
