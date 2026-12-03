"""Builder-supplied wiring items (spec §5.4): the regulated-rail regulators, the HV DC-DC converter, the current
sensor and the HV / over-current connector pairs that phase 2 puts in the connection table with "price not found".

Each is priced by comparables when the price list holds a row inside its key, else it is a counted "no estimate" line,
flagged "builder-supplied". A comparable is inside the key when it carries the requirement (its power or current
rating at least the need, its input or voltage rating at least the run's) and is no more than a class larger than the
need (`REGULATOR_POWER_HEADROOM`, `CURRENT_HEADROOM`): a 300 W converter is not a comparable of an 8 W BEC. A blank
attribute the key needs means the row cannot be shown to be inside, so it does not match (ruling C-6).
"""

from dataclasses import replace
from typing import Callable, Final, Optional, Sequence

from src.schemas.cost import CostLine
from src.schemas.price_list import PriceRow
from src.tools.cost.comparables import Matches
from src.tools.cost.price_list import PriceList
from src.tools.cost.rules import Priced, comparable_price, line, scaled
from src.tools.cost.wiring_runs import RunRow
from src.tools.electrical.ampacity import HV_CONNECTOR, OVER_CURRENT_CONNECTOR
from src.tools.electrical.run_set import CURRENT_SENSOR, DC_DC
from src.tools.electrical.supply_rails import REGULATOR_SUFFIX, is_regulator

BUILDER_SUPPLIED_FLAG: Final[str] = "builder-supplied"
DC_DC_LABEL: Final[str] = "Builder-supplied DC-DC converter"  # read by the electrical notes (review M5)
CURRENT_SENSOR_LABEL: Final[str] = "Builder-supplied current sensor"
REGULATOR_POWER_HEADROOM: Final[float] = 4.0  # a regulator up to 4x the rail's power is the same class of part
CURRENT_HEADROOM: Final[float] = 4.0  # likewise a connector or sensor rated up to 4x the run's current
EACH_PER_PAIR: Final[int] = 2  # a mated pair is two housings: a row sold "each" is doubled
PAIR_FLAG: Final[str] = "comparable sold each: a mated pair is 2 housings"
RATING_EPSILON: Final[float] = 1e-9  # a rating exactly at the need or at the class edge is inside
GROUP: Final = "wiring"
HV_PREFIX: Final[str] = HV_CONNECTOR.split("{", 1)[0]  # the fixed head of the connector text, before its rating
OVER_PREFIX: Final[str] = OVER_CURRENT_CONNECTOR.split("{", 1)[0]

Distance = Callable[[PriceRow], Optional[float]]


def is_builder_supplied_connector(text: str) -> bool:
    """The connection table's builder-supplied connector texts (`ampacity.connector_for`)."""
    return text.startswith((HV_PREFIX, OVER_PREFIX))


def _attr(row: PriceRow, name: str) -> Optional[float]:
    value = getattr(row, name, None)
    return None if value is None else float(value)


def _matches(prices: PriceList, category: str, distance: Distance) -> Matches:
    found = ((row, distance(row)) for row in prices.comparables(category))
    return tuple((row, d) for row, d in found if d is not None)


def _power_distance(need_w: float, input_v: float) -> Distance:
    """Regulator / DC-DC key: rated power in [need, need x headroom], input rating at least the run's."""
    def distance(row: PriceRow) -> Optional[float]:
        rated, max_input = _attr(row, "rated_w"), _attr(row, "max_input_v")
        if rated is None or max_input is None or need_w <= 0.0:
            return None
        ratio = rated / need_w
        inside = 1.0 - RATING_EPSILON <= ratio <= REGULATOR_POWER_HEADROOM + RATING_EPSILON
        return max(ratio - 1.0, 0.0) if inside and max_input >= input_v - RATING_EPSILON else None
    return distance


def _rating_distance(current_a: float, voltage_v: float) -> Distance:
    """Connector / sensor key: rated current in [current, current x headroom], rated voltage at least the run's."""
    def distance(row: PriceRow) -> Optional[float]:
        rated_a, rated_v = _attr(row, "rated_a"), _attr(row, "rated_v")
        if rated_a is None or rated_v is None or current_a <= 0.0 or voltage_v <= 0.0:
            return None
        ratio = rated_a / current_a
        inside = 1.0 - RATING_EPSILON <= ratio <= CURRENT_HEADROOM + RATING_EPSILON
        if not inside or rated_v < voltage_v - RATING_EPSILON:
            return None
        return max(ratio - 1.0, 0.0) + (rated_v / voltage_v - 1.0)
    return distance


def _per_pair(priced: Optional[Priced]) -> Optional[Priced]:
    """The price of a mated pair: a "pair" row as it is, an "each" row doubled; mixed units cannot share a basis."""
    if priced is None:
        return None
    units = {row.unit for row in priced.sources}
    if units == {"pair"}:
        return priced
    if units == {"each"}:
        return replace(scaled(priced, EACH_PER_PAIR), flags=(*priced.flags, PAIR_FLAG))
    return None


def _unit(label: str, item: str, priced: Optional[Priced], flags: Sequence[str]) -> CostLine:
    return line(label, item, GROUP, 1, "each", priced, flags=(BUILDER_SUPPLIED_FLAG, *flags))


def _feeding(runs: Sequence[RunRow], regulator: str) -> Optional[RunRow]:
    return next((r for r in runs if r.from_part == regulator), None)


def _regulator_lines(runs: Sequence[RunRow], prices: PriceList, flags: Sequence[str]) -> list[CostLine]:
    """One line per regulated rail: need W = current x voltage of the regulator -> part run, input = the voltage of
    the run into the regulator."""
    lines: list[CostLine] = []
    for feed in (r for r in runs if is_regulator(r.to_part)):
        out = _feeding(runs, feed.to_part)
        need_w: float = out.current_a * out.voltage_v if out is not None and out.current_a is not None else 0.0
        part: str = out.to_part if out is not None else feed.to_part.removesuffix(REGULATOR_SUFFIX)
        priced = comparable_price(_matches(prices, "regulator", _power_distance(need_w, feed.voltage_v)))
        lines.append(_unit(f"Builder-supplied regulator ({part})",
                           f"regulator for {part}: >= {need_w:.1f} W out, >= {feed.voltage_v:.1f} V in", priced, flags))
    return lines


def _converter_line(runs: Sequence[RunRow], prices: PriceList, flags: Sequence[str]) -> list[CostLine]:
    """The HV DC-DC converter: need W = current x voltage of the run into it, input = that voltage."""
    feed = next((r for r in runs if r.to_part == DC_DC), None)
    if feed is None:
        return []
    need_w: float = (feed.current_a or 0.0) * feed.voltage_v
    priced = comparable_price(_matches(prices, "dc_dc", _power_distance(need_w, feed.voltage_v)))
    return [_unit(DC_DC_LABEL,
                  f"DC-DC converter: >= {need_w:.0f} W, >= {feed.voltage_v:.0f} V in", priced, flags)]


def _sensor_line(runs: Sequence[RunRow], prices: PriceList, flags: Sequence[str]) -> list[CostLine]:
    """The builder-supplied current sensor on the battery lead (ruling T5-12)."""
    feed = next((r for r in runs if r.to_part == CURRENT_SENSOR), None)
    if feed is None:
        return []
    amps: float = feed.current_a or 0.0
    priced = comparable_price(_matches(prices, "current_sensor", _rating_distance(amps, feed.voltage_v)))
    return [_unit(CURRENT_SENSOR_LABEL, f"current sensor >= {amps:.0f} A, {feed.voltage_v:.0f} V bus",
                  priced, flags)]


def _connector_groups(runs: Sequence[RunRow]) -> dict[str, list[RunRow]]:
    """The builder-supplied connector runs grouped by their identical rating text."""
    groups: dict[str, list[RunRow]] = {}
    for run in runs:
        if is_builder_supplied_connector(run.connector):
            groups[run.connector] = [*groups.get(run.connector, []), run]
    return groups


def _connector_lines(runs: Sequence[RunRow], prices: PriceList, flags: Sequence[str]) -> list[CostLine]:
    """One line per identical rating: the HV or over-current connector pairs, one pair per run. The rating text is
    `ampacity.connector_for`'s, formatted from the run's own current, peak and voltage, so identical text means the
    same rating to the printed precision: the group's max amps and volts are the group's rating, not a pick among
    different ones."""
    lines: list[CostLine] = []
    for text, group in _connector_groups(runs).items():
        is_hv: bool = text.startswith(HV_PREFIX)
        amps = max(r.current_a or 0.0 for r in group)
        volts = max(r.voltage_v for r in group)
        category, kind = (("hv_connector", "HV connector") if is_hv
                          else ("high_current_connector", "over-current connector"))
        item = (f"HV connector pair >= {volts:.0f} V DC / {amps:.0f} A continuous" if is_hv
                else f"connector pair >= {amps:.0f} A continuous (above every catalogue class)")
        priced = _per_pair(comparable_price(_matches(prices, category, _rating_distance(amps, volts))))
        lines.append(line(f"Builder-supplied {kind} ({amps:.0f} A)", item, GROUP, len(group), "pair", priced,
                          flags=(BUILDER_SUPPLIED_FLAG, *flags)))
    return lines


def builder_supplied_lines(runs: Sequence[RunRow], prices: PriceList,
                           flags: Sequence[str] = ()) -> tuple[CostLine, ...]:
    """Regulators, the DC-DC converter, the current sensor and the HV / over-current connector pairs of the runs;
    `flags` are added to every line (e.g. "estimate run set")."""
    return (*_regulator_lines(runs, prices, flags), *_converter_line(runs, prices, flags),
            *_sensor_line(runs, prices, flags), *_connector_lines(runs, prices, flags))
