"""Pricing rules (spec §5.2 rules 1-2, §5.4): exact, bundle and comparable prices, and the cost line they make.

A `Priced` is the price of ONE unit of a line's unit (per-unit prices: `PriceRow.unit_price_usd` applies the row's
`unit_qty`, so a pack, pair, set or spool is divided down); `line()` multiplies by the quantity. Never a figure
without a source: no rows -> None -> a "no estimate" line.
"""

from dataclasses import dataclass
from typing import Final, Iterable, Optional, Sequence

from src.schemas.cost import CAUTION_FLAG_PREFIX, CostBasis, CostGroup, CostLine
from src.schemas.price_list import PriceRow
from src.tools.cost.price_list import CAUTION_PHRASES

MAX_COMPARABLES: Final[int] = 4  # spec §5.2: "2-4 real comparable products"
MIN_UNWIDENED_COMPARABLES: Final[int] = 3  # fewer than this widens the range (user, 2026-11-27: "widened if few")
FEW_COMPARABLES_WIDENING: Final[float] = 0.25  # plan Global Constraints: low x 0.75, high x 1.25
COMPARABLE_FLAG: Final[str] = "comparable-based"
NO_ESTIMATE_FLAG: Final[str] = "no estimate"
VAT_INCLUDED_FLAG: Final[str] = "price includes VAT"  # R12 / ruling C-3: flagged, not de-VATted (no rate recorded)
# Most retail rows are vat=unknown, so per line it lost its signal (review M7): one footnote says it instead.
VAT_UNKNOWN_FLAG: Final[str] = "VAT basis not stated"
CAUTION_FLAG: Final[str] = CAUTION_FLAG_PREFIX + "{phrase} ({product})"
# Ruling F-3: a cautioned row is not an exact price; the line is priced from its class's comparables instead.
CAUTION_FALLBACK_FLAG: Final[str] = "{product} price not used ({phrase}): priced from class comparables"


def row_is_cautioned(row: PriceRow) -> bool:
    """The row's notes hold a CAUTION_PHRASES phrase (case-insensitive): its figure is not to be taken as it stands."""
    return any(p in row.notes.casefold() for p in CAUTION_PHRASES)


@dataclass(frozen=True)
class Priced:
    low_usd: float
    high_usd: float
    basis: CostBasis
    sources: tuple[PriceRow, ...]
    flags: tuple[str, ...]


def _unique(items: Iterable[str]) -> tuple[str, ...]:
    """Order-preserving de-duplication."""
    return tuple(dict.fromkeys(items))


def exact_price(rows: Sequence[PriceRow]) -> Optional[Priced]:
    """Rule 1: a named product's own rows; several retailers (or listings) give their min-max unit price."""
    if not rows:
        return None
    unit_prices = [r.unit_price_usd for r in rows]
    return Priced(low_usd=min(unit_prices), high_usd=max(unit_prices), basis="exact", sources=tuple(rows), flags=())


def bundle_price(parts: Sequence[Optional[Priced]]) -> Optional[Priced]:
    """A product sold as listed parts: the sum of the parts; None (no estimate) if any part is unpriced."""
    if not parts or any(p is None for p in parts):
        return None
    priced = [p for p in parts if p is not None]
    basis: CostBasis = "exact" if all(p.basis == "exact" for p in priced) else "comparables"
    return Priced(low_usd=sum(p.low_usd for p in priced), high_usd=sum(p.high_usd for p in priced), basis=basis,
                  sources=tuple(r for p in priced for r in p.sources),
                  flags=_unique(f for p in priced for f in p.flags))


def comparable_price(matches: Sequence[tuple[PriceRow, float]]) -> Optional[Priced]:
    """Rule 2: the MAX_COMPARABLES closest matches; min-max of their unit prices, widened by FEW_COMPARABLES_WIDENING
    when fewer than MIN_UNWIDENED_COMPARABLES remain. Ties on distance break by item_key then vendor, never by price
    (ruling C-11: a price tie-break would bias the range low)."""
    chosen = sorted(matches, key=lambda m: (m[1], m[0].item_key, m[0].vendor))[:MAX_COMPARABLES]
    if not chosen:
        return None
    rows = tuple(r for r, _ in chosen)
    low, high = min(r.unit_price_usd for r in rows), max(r.unit_price_usd for r in rows)
    flags: tuple[str, ...] = (COMPARABLE_FLAG,)
    if len(rows) < MIN_UNWIDENED_COMPARABLES:
        low, high = low * (1.0 - FEW_COMPARABLES_WIDENING), high * (1.0 + FEW_COMPARABLES_WIDENING)
        flags += (f"few comparables ({len(rows)}): range widened ±{FEW_COMPARABLES_WIDENING:.0%}",)
    return Priced(low_usd=low, high_usd=high, basis="comparables", sources=rows, flags=flags)


def caution_fallback_flags(rows: Sequence[PriceRow]) -> tuple[str, ...]:
    """CAUTION_FALLBACK_FLAG for each cautioned row a line was not priced from."""
    return _unique(CAUTION_FALLBACK_FLAG.format(product=r.product, phrase=p)
                   for r in rows for p in CAUTION_PHRASES if p in r.notes.casefold())


def scaled(p: Priced, quantity: float) -> Priced:
    """The same price for `quantity` units."""
    return Priced(low_usd=p.low_usd * quantity, high_usd=p.high_usd * quantity, basis=p.basis, sources=p.sources,
                  flags=p.flags)


def source_flags(rows: Sequence[PriceRow]) -> tuple[str, ...]:
    """What a reader must know about the rows behind a figure: a VAT-inclusive price (ruling C-3) and caution notes.
    An unstated VAT basis is the estimate's footnote, not a line flag (review M7)."""
    flags: list[str] = []
    if any(r.vat == "incl" for r in rows):
        flags.append(VAT_INCLUDED_FLAG)
    for row in filter(row_is_cautioned, rows):
        flags.extend(CAUTION_FLAG.format(phrase=p, product=row.product)
                     for p in CAUTION_PHRASES if p in row.notes.casefold())
    return _unique(flags)


def line(label: str, item: str, group: CostGroup, quantity: float, unit: str, priced: Optional[Priced],
         bom_field: Optional[str] = None, flags: Sequence[str] = (),
         no_estimate_reason: Optional[str] = None) -> CostLine:
    """A cost line for `quantity` units at the per-unit `priced` (None -> a "no estimate" line, no figures)."""
    if priced is None:
        return CostLine(label=label, item=item, group=group, quantity=quantity, unit=unit,
                        cost_flags=_unique((*flags, NO_ESTIMATE_FLAG)), bom_field=bom_field, price_caution=False,
                        no_estimate_reason=no_estimate_reason)
    total = scaled(priced, quantity)
    return CostLine(label=label, item=item, group=group, quantity=quantity, unit=unit, cost_low_usd=total.low_usd,
                    cost_high_usd=total.high_usd, cost_basis=total.basis,
                    cost_sources=_unique(r.ref for r in total.sources),
                    price_caution=any(row_is_cautioned(r) for r in total.sources),
                    cost_flags=_unique((*flags, *total.flags, *source_flags(total.sources))), bom_field=bom_field)
