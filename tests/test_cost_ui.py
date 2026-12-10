"""Task 9: the parts-list cost column, subtotals, footnote, report/PDF section and the saved design."""

import json
from pathlib import Path

import pytest

pytest.importorskip("reportlab")

from reportlab.platypus import Table  # noqa: E402

from src.agent import report, report_pdf  # noqa: E402
from src.schemas.cost import CostEstimate  # noqa: E402
from src.tools.cost.estimate import estimate_cost  # noqa: E402
from src.tools.cost.price_list import default_price_list  # noqa: E402
from src.ui import cost_presenters as cp  # noqa: E402
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.ui import design_archive, presenters  # noqa: E402
from src.ui.agent_service import AgentRunView, to_view  # noqa: E402
from tests.reference_designs import CASES, G1_ELECTRIC_FW  # noqa: E402


@pytest.fixture(scope="module")
def est(designs) -> CostEstimate:
    return estimate_cost(CASES["g1"], *designs["g1"], None, default_price_list())


@pytest.fixture(scope="module")
def est_g3(designs) -> CostEstimate:
    return estimate_cost(CASES["g3"], *designs["g3"], None, default_price_list())


@pytest.fixture(scope="module")
def bom(designs):
    return designs["g1"][1]


def _inputs(designs, tmp_path: Path, cost: CostEstimate | None) -> report.ReportInputs:
    sizing, bom_ = designs["g1"]
    return report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=sizing, bom=bom_,
                               aero=None, cad=None, fcs=None, converged=True, iterations=1, cost=cost)


def test_cost_column_replaces_ref_price(est, bom):
    rows = presenters.bom_rows(bom, est)
    assert "Ref. price" not in rows[0]
    by_part = {r["Part"]: r for r in rows}
    assert by_part["Cruise motor"]["Cost (USD)"] == cp.cost_cell(est, "cruise_motor")
    assert by_part["GPS"]["Cost (USD)"] == cp.cost_cell(est, "gps")


def test_battery_cell_sums_the_cells_and_pack_assembly_lines(est):
    lines = [ln for ln in est.lines if ln.bom_field == "battery"]
    assert len(lines) == 2
    priced = [ln for ln in lines if ln.is_priced]
    cell = cp.cost_cell(est, "battery")
    low = sum(ln.cost_low_usd for ln in priced)
    high = sum(ln.cost_high_usd for ln in priced)
    assert cell.startswith(cp.cost_text(low, high))
    assert cell.endswith(" + not priced") == (len(priced) < len(lines))


def test_saved_design_without_cost_says_not_priced(bom):
    rows = presenters.bom_rows(bom, None)
    cells = [r["Cost (USD)"] for r in rows if r["Part"] != "Total"]
    assert cells and set(cells) == {cp.NOT_PRICED_TEXT}
    assert cp.NOT_PRICED_TEXT == "not priced — re-run to price"


def test_money_formats():
    assert cp.money(1234.5) == "$1,235"
    assert cp.money(1.234) == "$1.23"
    assert cp.cost_text(1200.0, 1450.0) == "$1,200 – $1,450"
    assert cp.cost_text(None, None) == "no estimate"


def test_summary_has_group_subtotals_totals_and_ground_kit(est):
    rows = cp.cost_summary_rows(est)
    labels = [r["Item"] for r in rows]
    assert labels[0] == "Propulsion"
    air = next(r for r in rows if r["Item"] == cp.AIR_TOTAL_LABEL)
    assert air["Cost (USD)"] == cp.total_text(est)  # ruling F-2: figures, lines not priced, excl. airframe
    assert air["Cost (USD)"].startswith(cp.cost_text(est.totals.air_vehicle_low_usd, est.totals.air_vehicle_high_usd))
    assert ("(excl. airframe)" in air["Cost (USD)"]) == est.totals.excludes_airframe
    ground = next(r for r in rows if r["Item"].startswith("Ground kit"))
    assert ground["Cost (USD)"] == cp.cost_text(est.totals.ground_kit_low_usd, est.totals.ground_kit_high_usd)
    if est.totals.lines_not_priced:
        assert f"{est.totals.lines_not_priced} lines not priced" in air["Cost (USD)"]


def test_unpriced_ground_kit_says_no_estimate_not_zero(est_g3):
    assert est_g3.totals.ground_kit_not_priced > 0
    ground = next(r for r in cp.cost_summary_rows(est_g3) if r["Item"].startswith("Ground kit"))
    assert ground["Cost (USD)"] == "no estimate"


def test_excludes_airframe_is_stated_in_the_total(est):
    flagged = est.model_copy(update={"totals": est.totals.model_copy(update={"excludes_airframe": True})})
    air = next(r for r in cp.cost_summary_rows(flagged) if r["Item"] == cp.AIR_TOTAL_LABEL)
    assert air["Cost (USD)"].endswith("(excl. airframe)")


def test_detail_rows_show_every_line_with_flags(est):
    rows = cp.cost_detail_rows(est)
    assert len(rows) == len(est.lines)
    assert list(rows[0]) == ["Line", "Group", "Qty", "Cost (USD)", "Basis", "Sources", "Flags"]
    flagged = [(ln, r) for ln, r in zip(est.lines, rows) if ln.cost_flags]
    assert flagged and all(ln.cost_flags[0] in r["Flags"] for ln, r in flagged)


def test_footnote_states_basis_and_oldest_date(est):
    text = cp.cost_footnote(est)
    assert est.basis_note in text
    assert f"oldest price {est.totals.oldest_price.isoformat()}" in text
    assert "retail USD" in text and "shipping" in text and "labour" in text and "ground kit" in text


def test_report_has_cost_section(designs, est, tmp_path):
    inputs = _inputs(designs, tmp_path, est)
    text = report.render(inputs, report.fallback_narrative(inputs, "no LLM"))
    section = text.split("## Cost estimate", 1)[1].split("\n## ", 1)[0]
    assert cp.cost_text(est.totals.air_vehicle_low_usd, est.totals.air_vehicle_high_usd) in section
    assert "Cost (USD)" in section and est.basis_note in section


def test_report_without_cost_says_not_priced(designs, tmp_path):
    inputs = _inputs(designs, tmp_path, None)
    text = report.render(inputs, report.fallback_narrative(inputs, "no LLM"))
    assert cp.NOT_PRICED_TEXT in text.split("## Cost estimate", 1)[1].split("\n## ", 1)[0]


def test_report_lists_cost_warnings(designs, est, tmp_path):
    warned = est.model_copy(update={"warnings": ("Cost estimate incomplete: kit quantities unreadable",)})
    inputs = _inputs(designs, tmp_path, warned)
    section = report.cost_section(inputs)
    assert any("kit quantities unreadable" in part for part in section)


def test_facts_carry_the_cost_totals(designs, est, tmp_path):
    data = json.loads(report.facts(_inputs(designs, tmp_path, est)))
    assert data["cost_air_vehicle"] == cp.total_text(est)
    assert data["cost_ground_kit"] == cp.ground_text(est)


def test_pdf_renders_the_cost_tables(designs, est, tmp_path):
    inputs = _inputs(designs, tmp_path, est)
    markdown = report.render(inputs, report.fallback_narrative(inputs, "no LLM"))
    flowables = report_pdf.markdown_flowables(markdown, {})
    headers = [t._cellvalues[0] for t in flowables if isinstance(t, Table)]
    assert any("Cost (USD)" in "".join(p.text for p in row) for row in headers)


def test_old_design_record_without_cost_loads(tmp_path):
    view = AgentRunView("converged", run_id="r1", out_dir=tmp_path, requirements=G1_ELECTRIC_FW,
                        design_assumptions=DEFAULT_ASSUMPTIONS, cost=None)
    data = json.loads(design_archive.design_record(view).model_dump_json())
    data.pop("cost")
    assert design_archive.DesignRecord.model_validate(data).cost is None


def test_record_round_trips_the_cost(tmp_path, est):
    view = AgentRunView("converged", run_id="r1", out_dir=tmp_path, requirements=G1_ELECTRIC_FW,
                        design_assumptions=DEFAULT_ASSUMPTIONS, cost=est)
    record = design_archive.design_record(view)
    assert design_archive.DesignRecord.model_validate_json(record.model_dump_json()).cost == est


def test_view_carries_the_saved_cost(est):
    state = {"run_id": "r1", "cost_estimate": est, "converged": True}
    assert to_view(state, used_llm=False).cost == est
    assert to_view({"run_id": "r1"}, used_llm=False).cost is None


def test_total_row_shows_the_air_vehicle_range(est, bom):
    total = presenters.bom_rows(bom, est)[-1]
    assert total["Part"] == "Total"
    assert total["Cost (USD)"] == f"{cp.TOTAL_CELL_LABEL}: {cp.total_text(est)}"
    assert presenters.bom_rows(bom, None)[-1]["Cost (USD)"] == ""


def test_cost_detail_table_gets_its_column_weights(designs, est, tmp_path):
    inputs = _inputs(designs, tmp_path, est)
    tables = [f for f in report_pdf.markdown_flowables("\n".join(report.cost_section(inputs)), {})
              if isinstance(f, Table)]
    detail = next(t for t in tables if len(t._cellvalues[0]) == len(cp.DETAIL_COLUMNS))
    widths = detail._colWidths
    assert widths[-1] > widths[1] and sum(widths) == pytest.approx(sum(widths)) and widths[0] == pytest.approx(
        widths[-1] * 0.20 / 0.25)


def test_cost_cell_marker_reads_the_structured_field(est) -> None:
    line = next(ln for ln in est.lines if ln.bom_field == "cruise_motor")
    texty = est.model_copy(update={"lines": [line.model_copy(
        update={"cost_flags": ("price note: x (y)",), "price_caution": False})]})
    assert cp.PRICE_NOTE_MARKER not in cp.cost_cell(texty, "cruise_motor")
    flagged = est.model_copy(update={"lines": [line.model_copy(update={"cost_flags": (), "price_caution": True})]})
    assert cp.cost_cell(flagged, "cruise_motor").endswith(cp.PRICE_NOTE_MARKER)
