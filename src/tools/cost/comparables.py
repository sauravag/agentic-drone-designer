"""Comparable matching keys (spec §5.2 rule 2): which `cmp:` rows stand in for a generic catalogue part.

Each matcher returns `(row, distance)` for every row inside the part's key; the distance is the sum of each key's
relative deviation (0 = identical), used by `rules.comparable_price` to keep the closest. A row outside its key is
not matchable (ruling C-4). Blank attributes are tolerated, never filled in (ruling C-6): a blank attribute the key
does not use is ignored (a motor's rated power when it has a stator code), and a row whose blank attribute the key
needs cannot be shown to be inside the key, so it does not match (e.g. a payload class row with no stated mass: a
28 kg turret must not be priced from a gimbal of unknown mass).
"""

import re
from typing import Callable, Final, Optional, Union

from src.schemas.components import Cell, CruiseMotor, Esc, IceGenerator, Payload, Propeller, TelemetryLink, VtolMotor
from src.schemas.price_list import PayloadPriceRow, PriceRow
from src.tools.cost.price_list import PriceList
from src.tools.database.catalog_variants import kv_from_name

Match = tuple[PriceRow, float]
Matches = tuple[Match, ...]

STATOR_DIAMETER_TOLERANCE_MM: Final[float] = 3.0  # ±1 stator size (hobby sizes step ~3 mm: 22, 25, 28 mm)
STATOR_HEIGHT_TOLERANCE_MM: Final[float] = 4.0  # ±1 stator height step (12, 14, 16 mm ...)
KV_BAND: Final[float] = 0.25  # ±25 % KV: same winding class (spec: "a KV band")
MOTOR_POWER_BAND: Final[float] = 0.30  # parts with no stator code (axial-flux): rated power ±30 %
PROP_DP_TOLERANCE: Final[float] = 0.10  # spec §5.2: "prop D×P within ±10 %"
LI_ION_FULL_CELL_V: Final[float] = 4.2  # a full Li-ion cell: an ESC's max voltage over this is its series count
ESC_NO_ROW_REASON: Final[str] = "no sourced {low:g}–{high:g} A aircraft ESC runs on a {cells}S pack"
ESC_CURRENT_BAND: Final[tuple[float, float]] = (1.0, 1.5)  # continuous A from the part's rating up to +50 %
ESC_VOLTAGE_HEADROOM: Final[float] = 2.0  # max voltage from the part's up to 2x (one cell-count class above)
CELL_CAPACITY_BAND: Final[float] = 0.15  # Ah ±15 % within one chemistry and format
# A board rated S..S+4 cells is comparable for PRICE only (a board of like size and current); the board bought is for
# the pack's exact cell count. So a board rated for 6S is a price comparable for 2S to 6S packs (bf39f1bd's 6S board
# joins the 4S packs' comparables).
PACK_SERIES_BAND: Final[int] = 4
GENERATOR_POWER_BAND: Final[float] = 0.30  # continuous power ±30 %, same fuel
PAYLOAD_MASS_BAND: Final[float] = 0.40  # catalogue mass ±40 %, same sensor type (a size class)
DATALINK_RANGE_BAND: Final[float] = 0.50  # rated range ±50 % (a range class)
STATOR_CODE: Final[re.Pattern[str]] = re.compile(r"(\d{2,3})(\d{2})-\d+KV$")  # "2212-966KV" -> 22 mm x 12 mm
CELL_FORMAT: Final[re.Pattern[str]] = re.compile(r"18650|21700|4680|pouch")
INCH_M: Final[float] = 0.0254
BAND_EPSILON: Final[float] = 1e-9  # a value exactly at a band edge (after unit conversion) is inside
FOLDING_TEXT: Final[dict[bool, str]] = {True: "yes", False: "no"}


def _attr(row: PriceRow, name: str) -> Optional[float]:
    value = getattr(row, name, None)
    return None if value is None else float(value)


def _text(row: PriceRow, name: str) -> Optional[str]:
    value = getattr(row, name, None)
    return None if value is None else str(value)


def _band(value: Optional[float], target: float, band: float) -> Optional[float]:
    """The relative deviation when `value` is within ±band of `target`; None when outside or blank."""
    if value is None:
        return None
    deviation = abs(value - target) / target
    return deviation if deviation <= band + BAND_EPSILON else None


def _span(value: Optional[float], low: float, high: float, target: float) -> Optional[float]:
    """The relative deviation when `value` lies in [low, high]; None when outside or blank."""
    if value is None or not low - BAND_EPSILON <= value <= high + BAND_EPSILON:
        return None
    return abs(value - target) / target


def _total(*deviations: Optional[float]) -> Optional[float]:
    return None if any(d is None for d in deviations) else sum(d for d in deviations if d is not None)


def _matched(rows: tuple[PriceRow, ...], distance: Callable[[PriceRow], Optional[float]]) -> Matches:
    return tuple((r, d) for r in rows if (d := distance(r)) is not None)


def stator_mm(name: str) -> Optional[tuple[float, float]]:
    """(diameter, height) in mm from a catalogue name's stator code, or None (e.g. an axial-flux motor)."""
    found = STATOR_CODE.search(name)
    return (float(found.group(1)), float(found.group(2))) if found else None


def _motor_power_w(part: Union[CruiseMotor, VtolMotor]) -> float:
    return part.continuous_power_w if isinstance(part, CruiseMotor) else part.max_power_w


def part_kv(part: Union[CruiseMotor, VtolMotor]) -> Optional[float]:
    """The part's KV: its field, else the catalogue name's "-<KV>KV" suffix, else None (the part cannot match)."""
    if part.kv is not None:
        return part.kv
    try:
        return kv_from_name(part.name)
    except ValueError:
        return None


def motor_matches(part: Union[CruiseMotor, VtolMotor], prices: PriceList) -> Matches:
    """Stator class (diameter ±3 mm, height ±4 mm) and KV ±25 %; without a stator code, rated power ±30 % and KV.
    The KV key is never dropped: a part whose KV is neither recorded nor in its name matches nothing."""
    stator = stator_mm(part.name)
    kv = part_kv(part)
    if kv is None:
        return ()

    def size(row: PriceRow) -> Optional[float]:
        if stator is None:
            return _band(_attr(row, "rated_power_w"), _motor_power_w(part), MOTOR_POWER_BAND)
        d_dev = _span(_attr(row, "stator_diameter_mm"), stator[0] - STATOR_DIAMETER_TOLERANCE_MM,
                      stator[0] + STATOR_DIAMETER_TOLERANCE_MM, stator[0])
        h_dev = _span(_attr(row, "stator_height_mm"), stator[1] - STATOR_HEIGHT_TOLERANCE_MM,
                      stator[1] + STATOR_HEIGHT_TOLERANCE_MM, stator[1])
        return _total(d_dev, h_dev)

    def distance(row: PriceRow) -> Optional[float]:
        return _total(size(row), _band(_attr(row, "kv"), kv, KV_BAND))

    return _matched(prices.comparables("motor"), distance)


def propeller_matches(part: Propeller, prices: PriceList) -> Matches:
    """Diameter and pitch each within ±10 %, folding equal."""
    d_in, p_in = part.diameter_m / INCH_M, part.pitch_m / INCH_M

    def distance(row: PriceRow) -> Optional[float]:
        if _text(row, "folding") != FOLDING_TEXT[part.is_folding]:
            return None
        return _total(_band(_attr(row, "diameter_in"), d_in, PROP_DP_TOLERANCE),
                      _band(_attr(row, "pitch_in"), p_in, PROP_DP_TOLERANCE))

    return _matched(prices.comparables("propeller"), distance)


def esc_no_row_reason(part: Esc) -> str:
    """Why an ESC with no matching row has no estimate: the current band and pack size its key looks for."""
    low, high = part.continuous_current_a * ESC_CURRENT_BAND[0], part.continuous_current_a * ESC_CURRENT_BAND[1]
    cells = round(part.max_voltage_v / LI_ION_FULL_CELL_V)
    return ESC_NO_ROW_REASON.format(low=low, high=high, cells=cells)


def esc_matches(part: Esc, prices: PriceList) -> Matches:
    """Continuous current 1.0-1.5x the part's and max voltage 1-2x the part's."""
    amps, volts = part.continuous_current_a, part.max_voltage_v

    def distance(row: PriceRow) -> Optional[float]:
        return _total(_span(_attr(row, "continuous_a"), amps * ESC_CURRENT_BAND[0], amps * ESC_CURRENT_BAND[1], amps),
                      _span(_attr(row, "max_voltage_v"), volts, volts * ESC_VOLTAGE_HEADROOM, volts))

    return _matched(prices.comparables("esc"), distance)


def cell_matches(part: Cell, prices: PriceList) -> Matches:
    """Same chemistry and format (from the catalogue name), Ah = Wh / nominal V within ±15 %."""
    found = CELL_FORMAT.search(part.name)
    if found is None:
        return ()
    amp_hours = part.capacity_wh / part.nominal_voltage_v

    def distance(row: PriceRow) -> Optional[float]:
        if _text(row, "chemistry") != part.chemistry or _text(row, "cell_format") != found.group(0):
            return None
        return _band(_attr(row, "capacity_ah"), amp_hours, CELL_CAPACITY_BAND)

    return _matched(prices.comparables("cell"), distance)


def pack_assembly_matches(chemistry: str, series: int, current_a: Optional[float], prices: PriceList) -> Matches:
    """Price comparables (not the board bought, which is for the pack's exact cell count): same chemistry, rated
    max_series in [S, S + PACK_SERIES_BAND], and a rated continuous current at least the
    pack's peak continuous discharge `current_a` (a smaller BMS would under-price the pack); None (not known) matches
    nothing. The current is a floor only, so it adds no distance."""
    if current_a is None:
        return ()

    def distance(row: PriceRow) -> Optional[float]:
        if _text(row, "chemistry") != chemistry:
            return None
        rated = _attr(row, "continuous_a")
        if rated is None or rated < current_a - BAND_EPSILON:
            return None
        return _span(_attr(row, "max_series"), series, series + PACK_SERIES_BAND, series)

    return _matched(prices.comparables("pack_assembly"), distance)


def generator_matches(part: IceGenerator, prices: PriceList) -> Matches:
    """Same fuel, continuous power ±30 %."""

    def distance(row: PriceRow) -> Optional[float]:
        if _text(row, "fuel_type") != part.fuel_type:
            return None
        return _band(_attr(row, "continuous_power_w"), part.continuous_power_w, GENERATOR_POWER_BAND)

    return _matched(prices.comparables("generator"), distance)


def _payload_rows(prices: PriceList) -> tuple[PriceRow, ...]:
    """`cmp:payload:` rows plus named payload products: a named gimbal with a sourced price and recorded sensor type
    and mass is a real product of its class (rows without them cannot pass the key)."""
    named = tuple(r for r in prices.rows if isinstance(r, PayloadPriceRow) and not r.is_comparable)
    return prices.comparables("payload") + named


def payload_matches(part: Payload, prices: PriceList) -> Matches:
    """Same sensor type, catalogue mass ±40 % (a row without a stated mass does not match)."""

    def distance(row: PriceRow) -> Optional[float]:
        if _text(row, "sensor_type") != part.sensor_type:
            return None
        return _band(_attr(row, "mass_kg"), part.mass_kg, PAYLOAD_MASS_BAND)

    return _matched(_payload_rows(prices), distance)


def datalink_matches(part: TelemetryLink, prices: PriceList) -> Matches:
    """Rated range ±50 % — the whole key: `avionics.csv` records no mass, power or band for datalink rows (one row
    today), so no second band is supported by the data. Add one when such columns and rows land."""
    return _matched(prices.comparables("datalink"),
                    lambda row: _band(_attr(row, "rated_range_km"), part.rated_range_km, DATALINK_RANGE_BAND))


def companion_matches(prices: PriceList) -> Matches:
    """Every companion-computer comparable (one class), distance 0."""
    return tuple((r, 0.0) for r in prices.comparables("companion"))
