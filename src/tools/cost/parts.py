"""Price one BOM part: a bundle when the catalogue name is a set of listed parts, else the exact rows for the name,
else the part kind's comparables, else None ("no estimate"). Reported only: nothing here feeds sizing or selection.
"""

import re
from typing import Any, Callable, Final, Optional

from pydantic import BaseModel

from src.schemas.avionics_catalog import TELEMETRY_LINKS
from src.schemas.components import (Cell, CompanionComputer, CruiseMotor, Esc, IceGenerator, Payload, Propeller,
                                    SelectedBOM, TelemetryLink, VtolMotor)
from src.schemas.payload_catalog import EDITED_SUFFIX
from src.schemas.requirements import ARK_JETSON_PAB
from src.tools.cost import comparables as cmp
from src.tools.cost.price_list import PriceList
from src.tools.cost.rules import Priced, bundle_price, comparable_price, exact_price
from src.tools.database.matcher import ARK_STACK_PRICE_KEYS, AVIONICS_REFERENCE

# Sensors whose catalogue mass includes the pitot while their price row is the base price with the pitot not bundled
# (both rows' notes: "the catalogue mass includes the pitot, so add it separately"): priced with the pitot tube set
# option from the SAME 3DR page (data/prices/avionics.csv), so each bundle cites only the row it uses.
PITOT_SET_KEYS: Final[dict[str, str]] = {
    "mRo I2C airspeed sensor MS4525DO with pitot (3DR store)": "3DR pitot tube set (I2C MS4525DO page option)",
    "3DR CAN Airspeed DLVR": "3DR pitot tube set (CAN DLVR page option)",
}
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
    **{name: (name, pitot) for name, pitot in PITOT_SET_KEYS.items()},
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


def pack_peak_current_a(bom: SelectedBOM) -> Optional[float]:
    """The pack's peak continuous discharge current for the pack-assembly key: the sum of the ESCs' continuous
    ratings (cruise ESC + one per lift rotor). Each ESC is matched to carry its motor's continuous current, so this is
    the most the propulsion bus can draw continuously; avionics (a few amps at most) are inside the ESC margin.
    None when the BOM has no ESC (legacy bom.json): the key cannot be checked."""
    if bom.cruise_esc is None or (bom.vtol_motor_count and bom.vtol_esc is None):
        return None
    lift = bom.vtol_motor_count * bom.vtol_esc.continuous_current_a if bom.vtol_esc is not None else 0.0
    return bom.cruise_esc.continuous_current_a + lift


def catalogue_name(part: BaseModel) -> str:
    """The price-list key of a part: its catalogue name (an edited payload is the same product, suffix stripped)."""
    name = str(getattr(part, "name"))
    return name.removesuffix(EDITED_SUFFIX) if isinstance(part, Payload) else name


def _named_price(key: str, prices: PriceList) -> Optional[Priced]:
    """Bundle price when the key is keyed (None if any component has no row), else the key's exact rows."""
    if key in BUNDLES:
        return bundle_price([exact_price(prices.exact(k)) for k in BUNDLES[key]])
    return exact_price(prices.exact(key))


def _comparables(part: BaseModel, prices: PriceList) -> Optional[Priced]:
    matcher = MATCHERS.get(type(part))
    return comparable_price(matcher(part, prices)) if matcher is not None else None


def price_key(key: str, prices: PriceList, part: Optional[BaseModel] = None) -> Optional[Priced]:
    """Exact or bundle price of a named key (ground units, electrical keys). Unpriced, it falls back to the
    comparables of `part`'s kind when given (rulings C-7/C-10: a ground unit is priced like its air unit)."""
    named = _named_price(key, prices)
    if named is not None or part is None:
        return named
    return _comparables(part, prices)


def price_part(part: BaseModel, prices: PriceList) -> Optional[Priced]:
    """Bundle (if keyed) or exact rows for the catalogue name; a quote-only or incomplete item falls back to its
    kind's comparables, flagged comparable-based (ruling C-7); else None."""
    return price_key(catalogue_name(part), prices, part)
