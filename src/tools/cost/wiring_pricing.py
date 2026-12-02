"""Wiring lines of the cost estimate (spec §5.2 rule 3, §5.3, §5.4): wire by the metre per gauge, one connector pair
per run per connector class, and the builder-supplied items (`builder_supplied`), all from the run rows.

Rows come from the routed connection table, or - without one - from sizing's estimate run set, and then every line is
flagged "estimate run set". A gauge with no wire to buy (zero-length runs) and the power-module cable (supplied with
the module) add no line; a part with no price row is a counted "no estimate" line, never dropped.
"""

from typing import Final, Sequence

from src.schemas.cost import CostLine
from src.tools.cost.builder_supplied import BUILDER_SUPPLIED_FLAG, builder_supplied_lines, is_builder_supplied_connector
from src.tools.cost.parts import price_key
from src.tools.cost.price_list import PriceList
from src.tools.cost.rules import line
from src.tools.cost.wiring_runs import RunRow, metres_by_gauge
from src.tools.electrical.ampacity import awg_text
from src.tools.electrical.run_set import JST_GH, PM_CABLE, SERVO_PLUG

__all__ = ["BUILDER_SUPPLIED_FLAG", "ESTIMATE_RUN_SET_FLAG", "wiring_lines"]

ESTIMATE_RUN_SET_FLAG: Final[str] = "estimate run set"  # spec §5.3: wiring priced without a routed table
CONNECTOR_PAIRS_PER_RUN: Final[int] = 1  # one mated pair joins each end-to-end run
CONNECTOR_KEYS: Final[dict[str, str]] = {JST_GH: "JST-GH", SERVO_PLUG: "servo-plug"}  # table text -> price-list name
GROUP: Final = "wiring"


def _wire_lines(runs: Sequence[RunRow], prices: PriceList, flags: Sequence[str]) -> list[CostLine]:
    """One line per gauge with wire to buy, heaviest first (2/0 sorts first)."""
    lines: list[CostLine] = []
    for awg, metres in sorted(metres_by_gauge(runs, PM_CABLE).items()):
        if metres > 0.0:
            key = f"wire:silicone:{awg_text(awg)}"
            lines.append(line(f"Wire {awg_text(awg)} AWG silicone", key, GROUP, metres, "m", price_key(key, prices),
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
    return [line(f"Connector {name}", f"connector:{name}", GROUP, pairs, "pair", price_key(f"connector:{name}", prices),
                 flags=flags) for name, pairs in _connector_counts(runs).items()]


def wiring_lines(runs: Sequence[RunRow], prices: PriceList, routed: bool) -> tuple[CostLine, ...]:
    """Wire, connector and builder-supplied lines (group "wiring") of `runs`; `routed` False flags each line
    "estimate run set"."""
    flags: tuple[str, ...] = () if routed else (ESTIMATE_RUN_SET_FLAG,)
    return (*_wire_lines(runs, prices, flags), *_connector_lines(runs, prices, flags),
            *builder_supplied_lines(runs, prices, flags))
