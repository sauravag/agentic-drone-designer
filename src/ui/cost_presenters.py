"""Display text for the BOM cost estimate (spec §5.5): the parts-list cost cell, the subtotal table, the line detail
table and the basis footnote. Pure functions over `CostEstimate`, shared by the Streamlit page and the report."""

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal
from typing import Final, Optional, Sequence

from src.schemas.cost import CostEstimate, CostGroup, CostLine

COST_COLUMN: Final[str] = "Cost (USD)"
NOT_PRICED_TEXT: Final[str] = "not priced — re-run to price"  # a design saved before cost estimates
NO_ESTIMATE_TEXT: Final[str] = "no estimate"
NOT_PRICED_SUFFIX: Final[str] = " + not priced"
RANGE_SEPARATOR: Final[str] = " – "
CENTS_BELOW_USD: Final[float] = 10.0  # below this a price keeps its cents; above it whole dollars read better
NONE_TEXT: Final[str] = "none"
UNKNOWN_BASIS: Final[str] = "—"
FLAG_SEPARATOR: Final[str] = "; "
AIR_TOTAL_LABEL: Final[str] = "Air-vehicle total"
EXCLUDES_AIRFRAME_TEXT: Final[str] = " (excludes airframe)"
EXCL_AIRFRAME_SHORT: Final[str] = " (excl. airframe)"  # the parts-list Total cell is narrow
DETAIL_COLUMNS: Final[tuple[str, ...]] = ("Line", "Group", "Qty", COST_COLUMN, "Basis", "Sources", "Flags")
LINES_NOT_PRICED_TEXT: Final[str] = "{count} lines not priced"
GROUND_KIT_LABEL: Final[str] = "Ground kit (datalink ground unit, separate)"
OLDEST_PRICE_TEXT: Final[str] = " (oldest price {date})"
# CostGroup order of the subtotals; the ground kit is never part of the air-vehicle groups.
GROUP_LABELS: Final[dict[CostGroup, str]] = {
    "propulsion": "Propulsion", "energy": "Energy", "avionics": "Avionics", "payload": "Payload",
    "airframe": "Airframe", "wiring": "Wiring"}
SUMMARY_ITEM: Final[str] = "Item"


def money(usd: float) -> str:
    """Two decimals below `CENTS_BELOW_USD`, else whole dollars with thousands separators."""
    exact = Decimal(str(usd))  # half-up, not the float formatter's half-to-even: $1,234.50 reads $1,235
    if usd < CENTS_BELOW_USD:
        return f"${exact.quantize(Decimal('0.01'), ROUND_HALF_UP):,}"
    return f"${exact.quantize(Decimal('1'), ROUND_HALF_UP):,}"


def cost_text(low: Optional[float], high: Optional[float]) -> str:
    """"$1,200 – $1,450"; one figure when both round alike; "no estimate" without figures."""
    if low is None or high is None:
        return NO_ESTIMATE_TEXT
    low_text, high_text = money(low), money(high)
    return low_text if low_text == high_text else f"{low_text}{RANGE_SEPARATOR}{high_text}"


def _range_text(lines: Sequence[CostLine]) -> str:
    """The summed range of `lines`: "no estimate" when none is priced, "<range> + not priced" when some are not."""
    priced = [ln for ln in lines if ln.is_priced]
    if not priced:
        return NO_ESTIMATE_TEXT
    text = cost_text(sum(ln.cost_low_usd or 0.0 for ln in priced), sum(ln.cost_high_usd or 0.0 for ln in priced))
    return text if len(priced) == len(lines) else text + NOT_PRICED_SUFFIX


def cost_cell(cost: Optional[CostEstimate], bom_field: str) -> str:
    """The parts-list cost of one BOM field: its lines summed (the battery has two: cells and pack assembly)."""
    if cost is None:
        return NOT_PRICED_TEXT
    return _range_text([ln for ln in cost.lines if ln.bom_field == bom_field])


def cost_total_cell(cost: Optional[CostEstimate]) -> str:
    """The parts list's Total row: the air-vehicle total range; blank for a design without a snapshot."""
    if cost is None:
        return ""
    totals = cost.totals
    return (cost_text(totals.air_vehicle_low_usd, totals.air_vehicle_high_usd)
            + (EXCL_AIRFRAME_SHORT if totals.excludes_airframe else ""))


def _ground_text(cost: CostEstimate) -> str:
    totals = cost.totals
    if not any(ln.group == "ground" for ln in cost.lines):
        return NONE_TEXT
    if totals.ground_kit_not_priced == 0:
        return cost_text(totals.ground_kit_low_usd, totals.ground_kit_high_usd)
    if totals.ground_kit_high_usd == 0.0:
        return NO_ESTIMATE_TEXT  # an unpriced ground unit is never $0
    return cost_text(totals.ground_kit_low_usd, totals.ground_kit_high_usd) + NOT_PRICED_SUFFIX


def cost_summary_rows(cost: CostEstimate) -> list[dict[str, str]]:
    """Group subtotals, the air-vehicle total (and what it leaves out), then the separate ground kit."""
    rows = [{SUMMARY_ITEM: label, COST_COLUMN: _range_text([ln for ln in cost.lines if ln.group == group])}
            for group, label in GROUP_LABELS.items() if any(ln.group == group for ln in cost.lines)]
    totals = cost.totals
    total_label = AIR_TOTAL_LABEL + (EXCLUDES_AIRFRAME_TEXT if totals.excludes_airframe else "")
    rows.append({SUMMARY_ITEM: total_label,
                 COST_COLUMN: cost_text(totals.air_vehicle_low_usd, totals.air_vehicle_high_usd)})
    if totals.lines_not_priced:
        rows.append({SUMMARY_ITEM: LINES_NOT_PRICED_TEXT.format(count=totals.lines_not_priced), COST_COLUMN: ""})
    rows.append({SUMMARY_ITEM: GROUND_KIT_LABEL, COST_COLUMN: _ground_text(cost)})
    return rows


def cost_detail_rows(cost: CostEstimate) -> list[dict[str, str]]:
    """One row per cost line: figures, how they were derived, the price-list rows cited and every flag."""
    return [{"Line": f"{ln.label}: {ln.item}", "Group": ln.group, "Qty": f"{ln.quantity:g} {ln.unit}",
             COST_COLUMN: cost_text(ln.cost_low_usd, ln.cost_high_usd), "Basis": ln.cost_basis or UNKNOWN_BASIS,
             "Sources": ", ".join(ln.cost_sources), "Flags": FLAG_SEPARATOR.join(ln.cost_flags)}
            for ln in cost.lines]


def cost_footnote(cost: CostEstimate) -> str:
    """The basis note (one aircraft, retail USD, what is excluded) and the oldest price date behind the figures."""
    oldest: Optional[dt.date] = cost.totals.oldest_price
    return cost.basis_note + (OLDEST_PRICE_TEXT.format(date=oldest.isoformat()) if oldest else "")
