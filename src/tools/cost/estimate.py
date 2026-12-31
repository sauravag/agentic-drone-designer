"""The BOM cost estimate (spec §5): one line per BOM item, then wiring, airframe and the datalink ground kit, with the
totals (R11) and every price-list row the lines cite.

Order: BOM lines (`bom_field` set; lift parts x `vtol_motor_count`; the battery as cells x count plus a pack-assembly
allowance, R7), wiring (the routed connection table when the CAD stage wrote one, else sizing's estimate run set,
flagged), the airframe (kit quantities, or why there is no kit), the ground kit. A line without a figure is kept and
counted in "lines not priced", except the no-kit airframe line, which "excludes airframe" reports (R11). An input
file that cannot be read (the connection table, the kit quantities) gives its "not estimated" line and a warning in
`CostEstimate.warnings` (ruling C-18). Reported only: nothing here feeds sizing or selection.
"""

from pathlib import Path
from typing import Final, Optional, Sequence

from pydantic import BaseModel

from src.schemas.components import Battery, Cell, Esc, SelectedBOM
from src.schemas.cost import BASIS_NOTE, CostEstimate, CostGroup, CostLine, CostTotals, PriceSource
from src.schemas.payload_catalog import custom_envelope_name
from src.schemas.price_list import PriceRow
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import CADArtifacts, SizingOutput
from src.tools.cost import CostEstimateError
from src.tools.cost.comparables import esc_no_row_reason, pack_assembly_matches
from src.tools.cost.kit_pricing import NO_KIT_FLAG, kit_lines, no_kit_line, read_kit_quantities
from src.tools.cost.parts import pack_peak_current_a, price_key, price_part
from src.tools.cost.price_list import PriceList
from src.tools.cost.rules import VAT_UNKNOWN_FLAG, comparable_price, line
from src.tools.cost.wiring_pricing import wiring_lines
from src.tools.cost.wiring_runs import RunRow, estimate_run_rows, read_connection_table
from src.tools.database.seed_data import catalog_rows

# (BOM field, line label[, group]) in listing order; the battery's two lines follow the propulsion.
PROPULSION_PARTS: Final[tuple[tuple[str, str], ...]] = (
    ("cruise_motor", "Cruise motor"), ("cruise_propeller", "Cruise propeller"), ("cruise_esc", "Cruise ESC"))
LIFT_PARTS: Final[tuple[tuple[str, str], ...]] = (
    ("vtol_motor", "Lift motor"), ("vtol_propeller", "Lift propeller"), ("vtol_esc", "Lift ESC"))
OTHER_PARTS: Final[tuple[tuple[str, str, CostGroup], ...]] = (
    ("ice_generator", "Generator", "energy"),
    ("payload", "Payload", "payload"),
    ("flight_controller", "Flight controller", "avionics"),
    ("companion_computer", "Companion computer", "avionics"),
    ("gps", "GPS", "avionics"),
    ("airspeed_sensor", "Airspeed sensor", "avionics"),
    ("power_module", "Power module", "avionics"),
    ("rc_receiver", "RC receiver", "avionics"),
    ("telemetry_link", "Datalink (air unit)", "avionics"),
)
BATTERY_FIELD: Final[str] = "battery"
PAYLOAD_FIELD: Final[str] = "payload"
GROUND_GROUP: Final[CostGroup] = "ground"
WIRING_GROUP: Final[CostGroup] = "wiring"
NO_CAD_REASON: Final[str] = "aero/CAD stage not run"
NO_KIT_FILES_REASON: Final[str] = "the CAD stage wrote no kit files"
LEGACY_KIT_REASON: Final[str] = "kit predates quantities.json: re-run the kit export"  # ledger carry from Task 6
WIRING_NOT_ESTIMATED_FLAG: Final[str] = "wiring not estimated"
NO_RUN_SET_REASON: Final[str] = "no matched propulsion set or named avionics to estimate the runs from"
EMPTY_TABLE_REASON: Final[str] = "{name} lists no runs to price"
UNREADABLE_TABLE_REASON: Final[str] = "connection table unreadable: {error}"
UNREADABLE_QUANTITIES_REASON: Final[str] = "kit quantities unreadable: {error}"
INPUT_WARNING: Final[str] = "Cost estimate incomplete: {reason}"  # ruling C-18: joins the run warnings
NO_CELL_BUILD_FLAG: Final[str] = "fixed pack: no cell build recorded"
PACK_CURRENT_UNKNOWN_FLAG: Final[str] = "pack current unknown (no ESC recorded): BMS rating not checked"
# Review M2: every pack_assembly.csv row is a bare protection board, so the line says what it leaves out.
PACK_BOARD_LABEL: Final[str] = "Pack protection board (BMS)"
PACK_BOARD_ITEM: Final[str] = ("BMS/PCM board ({series}S {chemistry}); pack wiring, nickel strip, balance lead and "
                               "wrap not priced")
PACK_BOARD_NO_ROW_REASON: Final[str] = "no sourced BMS for a {series}S {chemistry} pack at {current:.0f} A"
PACK_BOARD_NO_CURRENT_REASON: Final[str] = "the pack's peak current is not known (no ESC recorded), so no BMS rating fits"
# Review M7: the VAT basis is said once, in the footnote, instead of on most lines.
VAT_FOOTNOTE: Final[str] = " " + VAT_UNKNOWN_FLAG + " for {count} of the {total} cited price rows."


# --------------------------------------------------------------------------------------------- BOM lines ---
def _bom_part(bom: SelectedBOM, field: str) -> Optional[BaseModel]:
    """The BOM part priced for `field`; the payload is the one the aircraft is built with (kit-fix K-17)."""
    return bom.built_payload if field == PAYLOAD_FIELD else getattr(bom, field)


def _item_name(bom: SelectedBOM, field: str, part: BaseModel) -> str:
    """The line's item text: a Custom payload reads as its BOM row does (review M3), not as the class product."""
    if field == PAYLOAD_FIELD and bom.payload_booked is not None:
        return custom_envelope_name(bom.payload.name)
    return str(getattr(part, "name"))


def _part_line(bom: SelectedBOM, field: str, label: str, group: CostGroup, prices: PriceList,
               quantity: int = 1) -> Optional[CostLine]:
    part: Optional[BaseModel] = _bom_part(bom, field)
    if part is None or quantity < 1:
        return None
    priced = price_part(part, prices)
    reason = esc_no_row_reason(part) if priced is None and isinstance(part, Esc) else None
    return line(label, _item_name(bom, field, part), group, quantity, "each", priced, bom_field=field,
                no_estimate_reason=reason)


def _catalogue_cell(name: Optional[str]) -> Optional[Cell]:
    return next((c for c in catalog_rows("cells") if c.name == name), None) if name else None


def _battery_lines(bom: SelectedBOM, prices: PriceList) -> list[CostLine]:
    """R7: "Battery cells" (series x parallel of the catalogue cell) and the pack-assembly allowance (comparables
    keyed on chemistry, series and the pack's peak current). A pack with no cell build is one "no estimate" line."""
    pack: Battery = bom.battery
    cell = _catalogue_cell(pack.cell_name)
    if cell is None or pack.series is None or pack.parallel is None:
        return [line("Battery cells", f"{pack.name} (no cell build to price)", "energy", 1, "pack", None,
                     bom_field=BATTERY_FIELD, flags=(NO_CELL_BUILD_FLAG,))]
    count = pack.series * pack.parallel
    cells = line(f"Battery cells ({pack.series}S{pack.parallel}P)", f"{count} x {cell.name}", "energy", count, "cell",
                 price_part(cell, prices), bom_field=BATTERY_FIELD)
    current = pack_peak_current_a(bom)
    assembly = comparable_price(pack_assembly_matches(pack.chemistry, pack.series, current, prices))
    flags = (PACK_CURRENT_UNKNOWN_FLAG,) if current is None else ()
    item = PACK_BOARD_ITEM.format(series=pack.series, chemistry=pack.chemistry)
    reason = None if assembly is not None else (
        PACK_BOARD_NO_CURRENT_REASON if current is None
        else PACK_BOARD_NO_ROW_REASON.format(series=pack.series, chemistry=pack.chemistry, current=current))
    return [cells, line(PACK_BOARD_LABEL, item, "energy", 1, "pack", assembly, bom_field=BATTERY_FIELD, flags=flags,
                        no_estimate_reason=reason)]


def bom_lines(bom: SelectedBOM, prices: PriceList) -> tuple[CostLine, ...]:
    """Propulsion, lift parts x rotor count, the battery's lines, then generator, payload and avionics."""
    lines = [_part_line(bom, f, label, "propulsion", prices) for f, label in PROPULSION_PARTS]
    lines += [_part_line(bom, f, label, "propulsion", prices, bom.vtol_motor_count) for f, label in LIFT_PARTS]
    lines += _battery_lines(bom, prices)
    lines += [_part_line(bom, f, label, group, prices) for f, label, group in OTHER_PARTS]
    return tuple(ln for ln in lines if ln is not None)


# ------------------------------------------------------------------------------------ wiring and airframe ---
Section = tuple[tuple[CostLine, ...], Optional[str]]  # a section's lines and the warning of an unreadable input


def _run_rows(req: OperationalRequirements, sizing: SizingOutput, cad: Optional[CADArtifacts],
              battery: Battery) -> tuple[tuple[RunRow, ...], bool, str, Optional[str]]:
    """(rows, routed, why the rows may be empty, warning): the routed table when it exists (routed only once it was
    read), else sizing's estimate run set. An unreadable table gives no rows, says why and warns (ruling C-18)."""
    table = Path(cad.connections_path) if cad is not None and cad.connections_path else None
    if table is not None and table.is_file():
        try:
            return read_connection_table(table), True, EMPTY_TABLE_REASON.format(name=table.name), None
        except CostEstimateError as error:
            reason = UNREADABLE_TABLE_REASON.format(error=error)
            return (), False, reason, INPUT_WARNING.format(reason=f"wiring not estimated, {reason}")
    return estimate_run_rows(sizing, req, battery), False, NO_RUN_SET_REASON, None


def wiring_cost_lines(req: OperationalRequirements, sizing: SizingOutput, cad: Optional[CADArtifacts],
                      prices: PriceList, battery: Battery) -> Section:
    """The wiring lines; with no runs to price, one visible "wiring not estimated" line (never a silent $0).
    `battery` is the BOM's booked pack (the estimate run set's node position)."""
    rows, routed, reason, warning = _run_rows(req, sizing, cad, battery)
    lines = wiring_lines(rows, prices, routed) if rows else ()
    if lines:
        return lines, warning
    return (line("Wiring", f"wiring not estimated ({reason})", WIRING_GROUP, 1, "set", None,
                 flags=(WIRING_NOT_ESTIMATED_FLAG,)),), warning


def airframe_lines(cad: Optional[CADArtifacts], prices: PriceList, no_cad_reason: str = NO_CAD_REASON) -> Section:
    """Kit lines from `kit/quantities.json`, else the no-kit line naming why (spec §5.3); `no_cad_reason` says why
    there is no CAD record. An unreadable quantities file is a no-kit line naming the error, and a warning (C-18)."""
    if cad is None:
        return (no_kit_line(no_cad_reason),), None
    if cad.kit_dir is None:
        return (no_kit_line(cad.kit_warning or NO_KIT_FILES_REASON),), None
    try:
        quantities = read_kit_quantities(Path(cad.kit_dir))
    except CostEstimateError as error:
        reason = UNREADABLE_QUANTITIES_REASON.format(error=error)
        return (no_kit_line(reason),), INPUT_WARNING.format(reason=f"airframe not priced, {reason}")
    if quantities is None:
        return (no_kit_line(LEGACY_KIT_REASON),), None
    return kit_lines(quantities, prices), None


def ground_lines(bom: SelectedBOM, prices: PriceList) -> tuple[CostLine, ...]:
    """The datalink's ground unit (its own subtotal, spec §3); unpriced, it falls back to the air unit's kind's
    comparables (rulings C-7/C-10)."""
    link = bom.telemetry_link
    if link is None or link.ground_unit_name is None:
        return ()
    priced = price_key(link.ground_unit_name, prices, part=link)
    return (line("Datalink ground unit", link.ground_unit_name, GROUND_GROUP, 1, "each", priced),)


# ------------------------------------------------------------------------------------------------ totals ---
def _source(row: PriceRow) -> PriceSource:
    return PriceSource(ref=row.ref, vendor=row.vendor, product=row.product, price_usd=row.price_usd,
                       unit_qty=row.unit_qty, source_url=row.source_url, retrieved=row.retrieved)


def cited_sources(lines: Sequence[CostLine], prices: PriceList) -> tuple[PriceSource, ...]:
    """Every price-list row any line cites, in first-cited order."""
    by_ref = {row.ref: row for row in prices.rows}
    refs = dict.fromkeys(ref for ln in lines for ref in ln.cost_sources)
    return tuple(_source(by_ref[ref]) for ref in refs)


def _span(lines: Sequence[CostLine]) -> tuple[float, float]:
    return (sum(ln.cost_low_usd for ln in lines if ln.cost_low_usd is not None),
            sum(ln.cost_high_usd for ln in lines if ln.cost_high_usd is not None))


def _is_no_kit(ln: CostLine) -> bool:
    return NO_KIT_FLAG in ln.cost_flags


def totals(lines: Sequence[CostLine], sources: Sequence[PriceSource]) -> CostTotals:
    """R11: air vehicle and ground kit sums, lines not priced (the no-kit line excepted), the price date range."""
    air_low, air_high = _span([ln for ln in lines if ln.group != GROUND_GROUP])
    ground = [ln for ln in lines if ln.group == GROUND_GROUP]
    ground_low, ground_high = _span(ground)
    dates = [s.retrieved for s in sources]
    return CostTotals(air_vehicle_low_usd=air_low, air_vehicle_high_usd=air_high, ground_kit_low_usd=ground_low,
                      ground_kit_high_usd=ground_high,
                      ground_kit_not_priced=sum(1 for ln in ground if not ln.is_priced),
                      lines_not_priced=sum(1 for ln in lines if not ln.is_priced and not _is_no_kit(ln)),
                      excludes_airframe=any(_is_no_kit(ln) for ln in lines), oldest_price=min(dates, default=None),
                      newest_price=max(dates, default=None))


def basis_note(sources: Sequence[PriceSource], prices: PriceList) -> str:
    """BASIS_NOTE, plus how many cited rows do not state their VAT basis (one footnote, review M7)."""
    cited = {s.ref for s in sources}
    unknown = sum(1 for r in prices.rows if r.ref in cited and r.vat == "unknown")
    return BASIS_NOTE + (VAT_FOOTNOTE.format(count=unknown, total=len(cited)) if unknown else "")


def estimate_cost(req: OperationalRequirements, sizing: SizingOutput, bom: SelectedBOM, cad: Optional[CADArtifacts],
                  prices: PriceList, no_cad_reason: str = NO_CAD_REASON) -> CostEstimate:
    """The run's cost estimate. An unreadable input file is a "not estimated" line plus a warning (C-18);
    `no_cad_reason` is the airframe line's reason when `cad` is None (the stage did not run, or failed)."""
    wiring, wiring_warning = wiring_cost_lines(req, sizing, cad, prices, bom.battery)
    airframe, airframe_warning = airframe_lines(cad, prices, no_cad_reason)
    lines = (*bom_lines(bom, prices), *wiring, *airframe, *ground_lines(bom, prices))
    sources = cited_sources(lines, prices)
    warnings = tuple(w for w in (wiring_warning, airframe_warning) if w is not None)
    return CostEstimate(lines=lines, totals=totals(lines, sources), sources=sources, warnings=warnings,
                        basis_note=basis_note(sources, prices))
