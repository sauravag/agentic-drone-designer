"""Wiring lines of the cost estimate (spec §5.2 rule 3, §5.3, §5.4): wire by the metre per gauge, one connector pair
per run per connector class, and the builder-supplied items (`builder_supplied`), all from the run rows.

Rows come from the routed connection table, or - without one - from sizing's estimate run set, and then every line is
flagged "estimate run set". A gauge with no wire to buy (zero-length runs) and the power-module cable (supplied with
the module) add no line; a part with no price row is a counted "no estimate" line, never dropped.
"""

import math
from typing import Final, Optional, Sequence

from src.schemas.cost import CostLine
from src.tools.cost.builder_supplied import BUILDER_SUPPLIED_FLAG, builder_supplied_lines, is_builder_supplied_connector
from src.schemas.price_list import PriceRow
from src.tools.cost.price_list import PriceList
from src.tools.cost.rules import Priced, line
from src.tools.cost.wiring_runs import RunRow, metres_by_gauge
from src.tools.electrical.ampacity import awg_text
from src.tools.electrical.run_set import JST_GH, PM_CABLE, SERVO_PLUG

__all__ = ["BUILDER_SUPPLIED_FLAG", "ESTIMATE_RUN_SET_FLAG", "wiring_lines"]

ESTIMATE_RUN_SET_FLAG: Final[str] = "estimate run set"  # spec §5.3: wiring priced without a routed table
CONNECTOR_PAIRS_PER_RUN: Final[int] = 1  # one mated pair joins each end-to-end run
CONNECTOR_KEYS: Final[dict[str, str]] = {JST_GH: "JST-GH", SERVO_PLUG: "servo-plug"}  # table text -> price-list name
GROUP: Final = "wiring"
BOUGHT_FLAG: Final[str] = "bought {bought:g} {unit} ({units} x {size:g}); need {need:.4g}"  # ruling C-17


def _whole_unit_price(rows: Sequence[PriceRow], need: float) -> Optional[Priced]:
    """Wire and connectors are bought in whole listings (a spool, reel or pack): per row ceil(need / unit_qty) units at
    the listing's price; the range spans the rows' totals. Returned per unit of `need` so `line()` scales it back to
    the totals; a row that sells more than the need is flagged with what is bought."""
    if not rows or need <= 0.0:
        return None
    units = [math.ceil(need / r.unit_qty - 1e-9) for r in rows]
    totals = [n * r.price_usd for n, r in zip(units, rows)]
    flags = tuple(dict.fromkeys(BOUGHT_FLAG.format(bought=n * r.unit_qty, unit=r.unit, units=n, size=r.unit_qty,
                                                   need=need)
                                for n, r in zip(units, rows) if n * r.unit_qty > need + 1e-9))
    return Priced(low_usd=min(totals) / need, high_usd=max(totals) / need, basis="exact", sources=tuple(rows),
                  flags=flags)


def _wire_lines(runs: Sequence[RunRow], prices: PriceList, flags: Sequence[str]) -> list[CostLine]:
    """One line per gauge with wire to buy, heaviest first (2/0 sorts first)."""
    lines: list[CostLine] = []
    for awg, metres in sorted(metres_by_gauge(runs, PM_CABLE).items()):
        if metres > 0.0:
            key = f"wire:silicone:{awg_text(awg)}"
            lines.append(line(f"Wire {awg_text(awg)} AWG silicone", key, GROUP, metres, "m", _whole_unit_price(prices.exact(key), metres),
                              flags=flags))
    return lines


def _connector_counts(runs: Sequence[RunRow]) -> dict[str, int]:
    """Pairs per connector name, in first-use order; builder-supplied connectors and the module cable are not here."""
    counts: dict[str, int] = {}
    for run in runs:
        if run.connector != PM_CABLE and not is_builder_supplied_connector(run.connector):
            name = CONNECTOR_KEYS.get(run.connector, run.connector)
            counts[name] = counts.get(name, 0) + CONNECTOR_PAIRS_PER_RUN
    return counts


def _connector_lines(runs: Sequence[RunRow], prices: PriceList, flags: Sequence[str]) -> list[CostLine]:
    return [line(f"Connector {name}", f"connector:{name}", GROUP, pairs, "pair", _whole_unit_price(prices.exact(f"connector:{name}"), pairs), flags=flags) for name, pairs in _connector_counts(runs).items()]


def wiring_lines(runs: Sequence[RunRow], prices: PriceList, routed: bool) -> tuple[CostLine, ...]:
    """Wire, connector and builder-supplied lines (group "wiring") of `runs`; `routed` False flags each line
    "estimate run set"."""
    flags: tuple[str, ...] = () if routed else (ESTIMATE_RUN_SET_FLAG,)
    return (*_wire_lines(runs, prices, flags), *_connector_lines(runs, prices, flags),
            *builder_supplied_lines(runs, prices, flags))
