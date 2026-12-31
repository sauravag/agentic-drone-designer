"""Wiring lines of the cost estimate (spec §5.2 rule 3, §5.3, §5.4): wire by the metre per gauge, one connector pair
per run per connector class, and the builder-supplied items (`builder_supplied`), all from the run rows.

Rows come from the routed connection table, or - without one - from sizing's estimate run set, and then every line is
flagged "estimate run set". A gauge with no wire to buy (zero-length runs) and the power-module cable (supplied with
the module) add no line; a part with no price row is a counted "no estimate" line, never dropped.
"""

import math
from typing import Final, Optional, Sequence

from src.schemas.cost import CostLine
from src.schemas.price_list import PriceRow
from src.tools.cost.builder_supplied import BUILDER_SUPPLIED_FLAG, builder_supplied_lines, is_builder_supplied_connector
from src.tools.cost.price_list import PriceList
from src.tools.cost.rules import Priced, line
from src.tools.cost.wiring_runs import RunRow, metres_by_gauge
from src.tools.electrical.ampacity import awg_text
from src.tools.electrical.run_set import JST_GH, PM_CABLE, SERVO_PLUG
from src.tools.electrical.wiring import EXTENSION_NOT_PRICED, extensions_for
from src.units import MM_PER_M

__all__ = ["BUILDER_SUPPLIED_FLAG", "BULK_LISTING_FLAG", "ESTIMATE_RUN_SET_FLAG", "OVERSIZED_LISTING_FACTOR",
           "wiring_lines"]

ESTIMATE_RUN_SET_FLAG: Final[str] = "estimate run set"  # spec §5.3: wiring priced without a routed table
CONNECTOR_PAIRS_PER_RUN: Final[int] = 1  # one mated pair joins each end-to-end run
CONNECTOR_KEYS: Final[dict[str, str]] = {JST_GH: "JST-GH", SERVO_PLUG: "servo-plug"}  # table text -> price-list name
GROUP: Final = "wiring"
BOUGHT_FLAG: Final[str] = "bought {bought:g} {unit} ({units} x {size:g}); need {need:.4g}"  # ruling C-17
# Review M1: a listing that buys more than 10x the need (a 30 m spool for under 1 m of wire) is stock for a workshop,
# not one aircraft's purchase; it is left out while a closer listing covers the need, else used and flagged.
OVERSIZED_LISTING_FACTOR: Final[float] = 10.0
BULK_LISTING_FLAG: Final[str] = "bulk listing only: buys {ratio:.0f}x the need"
WHOLE_UNIT_EPSILON: Final[float] = 1e-9  # a need that is an exact multiple of the listing size buys no extra unit
SERVO_WORD: Final[str] = "servo"  # a run's far end that is a servo (`wiring.servo_stations`, the nose's steering one)


def _purchases(rows: Sequence[PriceRow], need: float) -> tuple[list[tuple[PriceRow, int]], tuple[str, ...]]:
    """(row, whole units to buy) per listing, without the oversized ones while a closer listing covers the need; the
    bulk flag when only oversized listings exist."""
    bought = [(r, math.ceil(need / r.unit_qty - WHOLE_UNIT_EPSILON)) for r in rows]
    fitting = [(r, n) for r, n in bought if n * r.unit_qty <= OVERSIZED_LISTING_FACTOR * need + WHOLE_UNIT_EPSILON]
    if fitting:
        return fitting, ()
    return bought, (BULK_LISTING_FLAG.format(ratio=min(n * r.unit_qty for r, n in bought) / need),)


def _whole_unit_price(rows: Sequence[PriceRow], need: float) -> Optional[Priced]:
    """Wire and connectors are bought in whole listings (a spool, reel or pack): per row ceil(need / unit_qty) units at
    the listing's price; the range spans the rows' totals. Returned per unit of `need` so `line()` scales it back to
    the totals; a row that sells more than the need is flagged with what is bought."""
    if not rows or need <= 0.0:
        return None
    used, bulk = _purchases(rows, need)
    totals = [n * r.price_usd for r, n in used]
    flags = tuple(dict.fromkeys(BOUGHT_FLAG.format(bought=n * r.unit_qty, unit=r.unit, units=n, size=r.unit_qty,
                                                   need=need)
                                for r, n in used if n * r.unit_qty > need + WHOLE_UNIT_EPSILON))
    return Priced(low_usd=min(totals) / need, high_usd=max(totals) / need, basis="exact",
                  sources=tuple(r for r, _ in used), flags=(*bulk, *flags))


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


def _is_servo_run(run: RunRow) -> bool:
    """A run to a servo's own plug: its wire is the servo's lead and any extension, not bought by the metre."""
    return run.connector == SERVO_PLUG and SERVO_WORD in run.to_part


def _extended(run: RunRow) -> tuple[float, ...]:
    """A servo's run longer than its own lead, or the steering servo's: the sold extension leads bought for it
    (`wiring.extensions_for`)."""
    return extensions_for(run.to_part, run.length_m) if _is_servo_run(run) else ()


def _extension_lines(runs: Sequence[RunRow], prices: PriceList, flags: Sequence[str]) -> list[CostLine]:
    """Task 17d: one line per sold length, counted; its run's wire and plugs are the lead's (not bought again)."""
    counts: dict[int, int] = {}
    for run in runs:
        for sold in _extended(run):
            counts[round(sold * MM_PER_M)] = counts.get(round(sold * MM_PER_M), 0) + 1
    out = []
    for mm, count in sorted(counts.items()):
        key = f"servo-extension:{mm}mm"
        out.append(line(f"Servo extension lead {mm} mm", key, GROUP, count, "each",
                        _whole_unit_price(prices.exact(key), count), flags=flags,
                        no_estimate_reason=EXTENSION_NOT_PRICED))
    return out


def wiring_lines(runs: Sequence[RunRow], prices: PriceList, routed: bool) -> tuple[CostLine, ...]:
    """Wire, connector, extension and builder-supplied lines (group "wiring") of `runs`; `routed` False flags each line
    "estimate run set"."""
    flags: tuple[str, ...] = () if routed else (ESTIMATE_RUN_SET_FLAG,)
    own = [run for run in runs if not _is_servo_run(run)]  # a servo's run: its lead and any extension (M10)
    return (*_wire_lines(own, prices, flags), *_connector_lines(own, prices, flags),
            *_extension_lines(runs, prices, flags), *builder_supplied_lines(runs, prices, flags))
