"""BOM cost final review (rulings F-1..F-3 and minors M1-M7): a bad price file never fails sizing, selection or
seeding; every total says how much is unpriced; a cautioned price row is not an exact price; a bulk spool is not the
high end; the pack line says what it prices; catalogue text follows the live list; the electrical notes read the
estimate; a row dated "today" in UTC loads; the VAT basis is one footnote."""

import datetime as dt
import json
import shutil
from pathlib import Path
from typing import Iterator, Sequence

import pytest

from src.agent import report
from src.schemas.avionics_catalog import PRICE_NOT_FOUND
from src.schemas.cost import CostEstimate, CostLine, CostTotals, PriceSource
from src.tools.cost import price_list as price_list_module
from src.tools.cost.estimate import estimate_cost
from src.tools.cost.price_list import (DEFAULT_PRICE_DIR, PRICE_NOTE_MARKER, VAT_INCLUDED_MARKER, PriceList,
                                      catalogue_price_list, default_price_list, load_price_list, reference_text)
from src.tools.cost.rules import CAUTION_FALLBACK_FLAG, CAUTION_FLAG, VAT_UNKNOWN_FLAG
from src.tools.cost.snapshot import WARNING_TEXT, price_run
from src.tools.cost.wiring_pricing import BULK_LISTING_FLAG, OVERSIZED_LISTING_FACTOR, wiring_lines
from src.tools.cost.wiring_runs import estimate_run_rows
from src.tools.database import seed_data
from src.tools.database.matcher import load_catalog, select_bom
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.ui import cost_presenters as cp
from src.ui import electrical_presenters as ep
from tests.reference_designs import CASES, G1_ELECTRIC_FW
from tests.test_price_list import row, write_prices

HERE3 = "CubePilot Here3"
HERE4 = "CubePilot Here4"
HERE4_USD = 255.00  # data/prices/avionics.csv: Here4, IR-Lock
WIDENING = 0.25  # one comparable: low x 0.75, high x 1.25 (plan Global Constraints)
CUBE_PRICE_CELLS = "451.01,USD,451.01"  # the Cube Orange+ row's price_usd, currency, price_original
DAMAGED_PRICE = '"$451.01"'  # the same row re-saved from a spreadsheet (Review Focus 1)
WIRE_12 = "wire:silicone:12"


@pytest.fixture(scope="module")
def prices() -> PriceList:
    return default_price_list()


@pytest.fixture(scope="module")
def est(designs, prices) -> CostEstimate:
    return estimate_cost(CASES["g1"], *designs["g1"], None, prices)


@pytest.fixture(scope="module")
def est_g3(designs, prices) -> CostEstimate:
    return estimate_cost(CASES["g3"], *designs["g3"], None, prices)


@pytest.fixture()
def fresh_catalogue() -> Iterator[None]:
    """The seeded catalogue rows are cached per process: rebuild them around a test that swaps the price list."""
    seed_data._cached_catalog.cache_clear()
    yield
    seed_data._cached_catalog.cache_clear()


def _copy_prices(tmp_path: Path) -> Path:
    return Path(shutil.copytree(DEFAULT_PRICE_DIR, tmp_path / "prices"))


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _estimate(lines: Sequence[CostLine], sources: Sequence[PriceSource] = ()) -> CostEstimate:
    low = sum(ln.cost_low_usd or 0.0 for ln in lines)
    high = sum(ln.cost_high_usd or 0.0 for ln in lines)
    return CostEstimate(lines=tuple(lines), sources=tuple(sources), totals=CostTotals(
        air_vehicle_low_usd=low, air_vehicle_high_usd=high, ground_kit_low_usd=0, ground_kit_high_usd=0,
        lines_not_priced=sum(1 for ln in lines if not ln.is_priced), excludes_airframe=False))


def _unpriced(label: str, group: str = "avionics") -> CostLine:
    return CostLine(label=label, item=label, group=group, quantity=1, unit="each", cost_flags=("no estimate",))


# ------------------------------------------------------------------------- F-1 (I1): the guarded loader ---
def test_bad_price_file_never_fails_sizing_selection_or_seeding(tmp_path, monkeypatch, fresh_catalogue):
    price_dir = _copy_prices(tmp_path)
    _replace(price_dir / "avionics.csv", CUBE_PRICE_CELLS, CUBE_PRICE_CELLS.replace("451.01", DAMAGED_PRICE, 1))
    monkeypatch.setattr(price_list_module, "DEFAULT_PRICE_DIR", price_dir)
    assert catalogue_price_list() is None

    sizing = size_aircraft(G1_ELECTRIC_FW)
    db = seed_data.seed_database(tmp_path / "c.db")
    bom = select_bom(db, component_needs(sizing, G1_ELECTRIC_FW))

    assert bom.flight_controller.reference_price_usd == PRICE_NOT_FOUND
    assert all(g.reference_price_usd == PRICE_NOT_FOUND for g in load_catalog(db, "gps_units"))
    est, warning = price_run(tmp_path, G1_ELECTRIC_FW, sizing, bom, None)
    assert est is None and warning is not None
    assert warning.startswith(WARNING_TEXT.split("{", 1)[0]) and "avionics.csv" in warning


def test_price_list_is_read_once_per_file_state(tmp_path, monkeypatch):
    write_prices(tmp_path, [row()])
    monkeypatch.setattr(price_list_module, "DEFAULT_PRICE_DIR", tmp_path)
    first = default_price_list()
    assert default_price_list() is first  # cached: a sizing pass no longer re-reads ten CSVs
    write_prices(tmp_path, [row(), row(vendor="Other shop")])
    assert len(default_price_list().rows) == 2  # an edited file is read again


# ---------------------------------------------------------------------------- F-2 (I2): one total text ---
def _air_not_priced(cost: CostEstimate) -> int:
    return cost.totals.lines_not_priced - cost.totals.ground_kit_not_priced


def test_total_text_counts_the_unpriced_lines(est_g3):
    figures = cp.cost_text(est_g3.totals.air_vehicle_low_usd, est_g3.totals.air_vehicle_high_usd)
    assert _air_not_priced(est_g3) > 1
    assert cp.total_text(est_g3) == f"{figures} + {_air_not_priced(est_g3)} lines not priced (excl. airframe)"


def test_one_unpriced_line_is_singular():
    priced = CostLine(label="GPS", item="GPS", group="avionics", quantity=1, unit="each", cost_low_usd=10.0,
                      cost_high_usd=20.0, cost_basis="exact", cost_sources=("a.csv:2",))
    source = PriceSource(ref="a.csv:2", vendor="v", product="p", price_usd=10.0, unit_qty=1,
                         source_url="https://example.com", retrieved=dt.date(2026, 12, 1))
    assert cp.total_text(_estimate([priced, _unpriced("RC receiver")], [source])).endswith("+ 1 line not priced")


def test_nothing_priced_never_reads_zero_dollars():
    cost = _estimate([_unpriced("GPS"), _unpriced("Airspeed sensor")])
    assert cp.total_text(cost) == "not priced (2 lines)"
    assert "$0" not in cp.cost_total_cell(cost)


def test_every_total_uses_the_shared_text(designs, est_g3, tmp_path):
    text = cp.total_text(est_g3)
    assert cp.cost_total_cell(est_g3) == f"{cp.TOTAL_CELL_LABEL}: {text}" and "wiring" in cp.TOTAL_CELL_LABEL
    summary = {r[cp.SUMMARY_ITEM]: r[cp.COST_COLUMN] for r in cp.cost_summary_rows(est_g3)}
    assert summary[cp.AIR_TOTAL_LABEL] == text
    sizing, bom = designs["g3"]
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=CASES["g3"], sizing=sizing, bom=bom,
                                 aero=None, cad=None, fcs=None, converged=True, iterations=1, cost=est_g3)
    assert text in "".join(report.cost_section(inputs))  # the PDF renders this same markdown
    facts = json.loads(report.facts(inputs))
    assert facts["cost_air_vehicle"] == text
    assert facts["cost_lines_not_priced"] == _air_not_priced(est_g3)
    assert facts["cost_excludes_airframe"] is True
    assert "cost_air_vehicle_usd" not in facts  # never a bare range for the narrative


# ---------------------------------------------------------------------- F-3 (I3): cautioned price rows ---
def test_cautioned_row_falls_back_to_class_comparables(est, prices):
    (gps,) = [ln for ln in est.lines if ln.bom_field == "gps"]
    (here3,) = prices.exact(HERE3)
    assert gps.item == HERE3
    assert gps.cost_basis == "comparables" and here3.ref not in gps.cost_sources
    assert gps.cost_low_usd == pytest.approx(HERE4_USD * (1 - WIDENING))
    assert gps.cost_high_usd == pytest.approx(HERE4_USD * (1 + WIDENING))
    assert CAUTION_FALLBACK_FLAG.format(product=here3.product, phrase="not representative") in gps.cost_flags


def test_cautioned_row_without_class_peers_is_shown_with_its_caution(designs, prices):
    alone = PriceList(rows=tuple(r for r in prices.rows if r.item_key != HERE4))
    cost = estimate_cost(CASES["g1"], *designs["g1"], None, alone)
    (gps,) = [ln for ln in cost.lines if ln.bom_field == "gps"]
    (here3,) = prices.exact(HERE3)
    assert gps.cost_basis == "exact" and gps.cost_sources == (here3.ref,)
    assert CAUTION_FLAG.format(phrase="not representative", product=here3.product) in gps.cost_flags
    assert cp.cost_cell(cost, "gps") == cp.cost_text(here3.price_usd, here3.price_usd) + PRICE_NOTE_MARKER


# ------------------------------------------------------------------------------------------------ minors ---
def test_bulk_spool_is_not_the_high_end_when_a_closer_listing_covers(round_designs, prices):
    # a 12 AWG run: the round g1_epp_hand's (Task 13g: for the retired g1_vtail's)
    vtail = estimate_cost(CASES["g1_epp_hand"], *round_designs["g1_epp_hand"], None, prices)
    (wire,) = [ln for ln in vtail.lines if ln.label == "Wire 12 AWG silicone"]
    bulk = [r for r in prices.exact(WIRE_12) if r.unit_qty > OVERSIZED_LISTING_FACTOR * wire.quantity]
    assert bulk and not {r.ref for r in bulk} & set(wire.cost_sources)
    assert not any(f.startswith(BULK_LISTING_FLAG.split("{", 1)[0]) for f in wire.cost_flags)


def test_only_bulk_listings_are_priced_and_flagged(round_designs, prices):
    vtail = round_designs["g1_epp_hand"]  # a 12 AWG run: the round g1_epp_hand's (Task 13g: for g1_vtail's)
    runs = estimate_run_rows(vtail[0], CASES["g1_epp_hand"], vtail[1].battery)
    keep = {r.ref for r in prices.exact(WIRE_12) if r.unit_qty > OVERSIZED_LISTING_FACTOR}
    only_bulk = PriceList(rows=tuple(r for r in prices.rows if r.item_key != WIRE_12 or r.ref in keep))
    (wire,) = [ln for ln in wiring_lines(runs, only_bulk, routed=False) if ln.label == "Wire 12 AWG silicone"]
    assert keep and wire.is_priced
    assert any(f.startswith(BULK_LISTING_FLAG.split("{", 1)[0]) for f in wire.cost_flags)


def test_pack_line_says_it_prices_the_protection_board_only(est):
    _, assembly = [ln for ln in est.lines if ln.bom_field == "battery"]
    assert "protection board (BMS)" in assembly.label
    assert "not priced" in assembly.item


def test_reference_text_marks_vat_inclusive_rows(tmp_path):
    write_prices(tmp_path, [row(vat="incl")])
    text = reference_text(load_price_list(tmp_path), HERE4)
    assert text is not None and text.endswith(VAT_INCLUDED_MARKER)


def test_catalogue_text_follows_the_live_price_list(tmp_path, monkeypatch, fresh_catalogue):
    db = seed_data.seed_database(tmp_path / "c.db")
    price_dir = _copy_prices(tmp_path)
    _replace(price_dir / "avionics.csv", "255.00,USD,255.00", "300.00,USD,300.00")
    monkeypatch.setattr(price_list_module, "DEFAULT_PRICE_DIR", price_dir)
    (here4,) = [g for g in load_catalog(db, "gps_units") if g.name == HERE4]
    assert here4.reference_price_usd is not None and here4.reference_price_usd.startswith("$300.00")


def test_electrical_notes_read_the_price_from_the_estimate():
    priced = CostLine(label=ep.DC_DC_LABEL, item="DC-DC", group="wiring", quantity=1, unit="each",
                      cost_low_usd=40.0, cost_high_usd=60.0, cost_basis="comparables", cost_sources=("x.csv:2",))
    source = PriceSource(ref="x.csv:2", vendor="v", product="p", price_usd=50.0, unit_qty=1,
                         source_url="https://example.com", retrieved=dt.date(2026, 12, 1))
    unpriced = _estimate([_unpriced(ep.CURRENT_SENSOR_LABEL, "wiring")])
    assert cp.NOT_PRICED_TEXT in ep.dc_dc_line(None)
    assert cp.cost_text(40.0, 60.0) in ep.dc_dc_line(_estimate([priced], [source]))
    assert cp.NO_ESTIMATE_TEXT in ep.current_sensor_line(unpriced)
    assert "price not found" not in ep.current_sensor_line(unpriced) + ep.dc_dc_line(None)


def test_row_dated_today_in_utc_loads_on_any_local_clock(tmp_path):
    utc_today = dt.datetime.now(dt.timezone.utc).date()
    write_prices(tmp_path, [row(retrieved=(utc_today + dt.timedelta(days=1)).isoformat())])
    assert len(load_price_list(tmp_path).rows) == 1


def test_vat_basis_unknown_is_one_footnote_not_a_line_flag(est):
    assert not any(VAT_UNKNOWN_FLAG in ln.cost_flags for ln in est.lines)
    assert cp.cost_footnote(est).count(VAT_UNKNOWN_FLAG) == 1


def test_damaged_price_list_warns_once_per_file_state(tmp_path, monkeypatch, caplog):
    price_dir = _copy_prices(tmp_path)
    _replace(price_dir / "avionics.csv", CUBE_PRICE_CELLS, CUBE_PRICE_CELLS.replace("451.01", DAMAGED_PRICE, 1))
    monkeypatch.setattr(price_list_module, "DEFAULT_PRICE_DIR", price_dir)
    with caplog.at_level("WARNING", logger=price_list_module.__name__):
        assert all(catalogue_price_list() is None for _ in range(3))
    assert len([r for r in caplog.records if r.name == price_list_module.__name__]) == 1
