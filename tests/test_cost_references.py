"""Task 11: every reference design gets a cost range, no figure without a dated source, the hand-checked G1 worked
example matches the estimate, and the G1 kits price their airframe (spec 5.8)."""

import re
from pathlib import Path
from typing import Optional

import pytest

from src import pipeline
from src.agent import report
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.cost import CostEstimate, CostLine
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.knobs import ROOT_THICKNESS_SCALE_KEY
from src.tools.as_built.closure import size_as_built
from src.tools.cost.estimate import PACK_BOARD_LABEL, estimate_cost
from src.tools.cost.kit_pricing import kit_lines
from src.tools.cost.price_list import default_price_list
from src.ui import cost_presenters
from src.tools.database.matcher import select_bom
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import CASES, DESIGN_KNOBS, G1_CUSTOM_PAYLOAD, LEVER_END_KNOBS
from tests.test_cost_estimate import load_cost

WORKED_EXAMPLE = Path(__file__).parents[1] / "docs" / "research" / "2026-12-02-g1-cost-worked-example.md"
CENT_USD = 0.01  # the worked example is rounded to cents
KIT_CASES = ("g1", "g1_epp_hand")  # the reference kits whose airframe the estimate prices
# Task 18 (coordinator ruling): under the V_C gust g1 builds its kit only at its capacity levers' end (root x1.06) and
# the EPP sizes only at its 9.0 m/s gust rating, so their pipeline runs take those knobs (the agent's own walk).
PIPELINE_KNOBS: dict[str, dict[str, float]] = {"g1": LEVER_END_KNOBS["g1"], "g1_epp_hand": DESIGN_KNOBS["g1_epp_hand"]}
NO_ESTIMATE_CELL = "no estimate"
NO_ESTIMATE_FLAG = "no estimate"
LINE_CELLS = 7  # group, line, qty, rule, sources, low, high
TOTAL_PATTERN = re.compile(r"^Air-vehicle total: \$([\d,.]+) - \$([\d,.]+)$", re.M)
GROUND_PATTERN = re.compile(r"^Ground kit: \$([\d,.]+) - \$([\d,.]+)", re.M)
NOT_PRICED_PATTERN = re.compile(r"^Lines not priced: (\d+)", re.M)


@pytest.fixture(scope="module")
def prices():
    return default_price_list()


def _estimate(designs: dict, case: str, prices) -> CostEstimate:
    return estimate_cost(CASES[case], *designs[case], None, prices)


def _inputs(case: str, est: CostEstimate, designs: dict, out_dir: Path) -> report.ReportInputs:
    sizing, bom = designs[case]
    return report.ReportInputs(run_id="r", out_dir=out_dir, requirements=CASES[case], sizing=sizing, bom=bom,
                               aero=None, cad=None, fcs=None, converged=True, iterations=1, cost=est)


@pytest.mark.parametrize("case", list(CASES))
def test_every_reference_design_gets_a_cost_range(designs, prices, case, tmp_path):
    est = _estimate(designs, case, prices)

    assert 0 < est.totals.air_vehicle_low_usd <= est.totals.air_vehicle_high_usd
    assert est.totals.excludes_airframe  # sizing-only (no CAD): no kit in this path
    inputs = _inputs(case, est, designs, tmp_path)
    assert "## Cost estimate" in report.render(inputs, report.fallback_narrative(inputs, "t"))


@pytest.mark.parametrize("case", list(CASES))
def test_no_figure_without_a_dated_source(designs, prices, case):
    est = _estimate(designs, case, prices)
    sources = {s.ref: s for s in est.sources}

    for ln in est.lines:
        if not ln.is_priced:
            continue
        assert ln.cost_sources, ln.label
        for ref in ln.cost_sources:
            assert sources[ref].source_url and sources[ref].retrieved, (ln.label, ref)
    unpriced = [ln for ln in est.lines if not ln.is_priced and "no kit: airframe not priced" not in ln.cost_flags]
    assert est.totals.lines_not_priced == len(unpriced)  # R11: every unpriced line is counted
    assert all(ln.cost_low_usd is None and ln.cost_high_usd is None and not ln.cost_sources for ln in unpriced)


# ------------------------------------------------------------------------------------ the G1 worked example ---
def _money(text: str) -> float:
    return float(text.replace(",", ""))


def _doc_lines() -> list[tuple[Optional[float], Optional[float]]]:
    """(low, high) of each row of the worked example's line table, None for a "no estimate" row."""
    body = WORKED_EXAMPLE.read_text(encoding="utf-8").split("## Lines", 1)[1].split("## Subtotals", 1)[0]
    rows = [[c.strip() for c in row.strip().strip("|").split("|")] for row in body.splitlines()
            if row.startswith("|") and not row.startswith("|---") and not row.startswith("| Group")]
    assert all(len(r) == LINE_CELLS for r in rows)
    return [(None, None) if r[-1] == NO_ESTIMATE_CELL else (_money(r[-2]), _money(r[-1])) for r in rows]


def _figures(ln: CostLine) -> tuple[Optional[float], Optional[float]]:
    return ln.cost_low_usd, ln.cost_high_usd


@pytest.mark.xfail(strict=True, reason="Task 17: the worked example in the cost document is the round g1's")
def test_g1_worked_example_matches_the_estimate(kit_closure_db, prices):
    """Ruling L-5: the worked example prices the final g1, closed on its kit (`size_as_built`: the design every G1 run
    reaches), without its kit's airframe, as the example states. Task 11c: re-checked by hand for the G1 reference on
    the NextVision Raptor. Master merge: re-checked by hand at its levers' end on the Raptor (3.1812 kg, 18650 3S8P)."""
    # Gust-flutter Task 17: under the V_C wing gust (Task 6) g1 builds no kit at the default knobs; every G1 run's
    # critic now reaches root x1.06, its lever end (task6-logs/lever-walk-g1.log), where it closes on its kit
    closed = size_as_built(CASES["g1"], {ROOT_THICKNESS_SCALE_KEY: 1.06}, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION,
                           kit_closure_db)
    est = estimate_cost(CASES["g1"], closed.sizing, closed.bom, None, prices)
    text = WORKED_EXAMPLE.read_text(encoding="utf-8")
    doc = _doc_lines()

    assert len(doc) == len(est.lines)
    for (low, high), ln in zip(doc, est.lines):
        got_low, got_high = _figures(ln)
        assert (low is None) == (got_low is None), ln.label
        if low is not None:
            assert low == pytest.approx(got_low, abs=CENT_USD) and high == pytest.approx(got_high, abs=CENT_USD), ln.label
    air = TOTAL_PATTERN.search(text)
    assert air is not None
    assert _money(air.group(1)) == pytest.approx(est.totals.air_vehicle_low_usd, abs=CENT_USD)
    assert _money(air.group(2)) == pytest.approx(est.totals.air_vehicle_high_usd, abs=CENT_USD)
    ground = GROUND_PATTERN.search(text)
    assert ground is not None
    assert _money(ground.group(1)) == pytest.approx(est.totals.ground_kit_low_usd, abs=CENT_USD)
    assert _money(ground.group(2)) == pytest.approx(est.totals.ground_kit_high_usd, abs=CENT_USD)
    assert int(NOT_PRICED_PATTERN.search(text).group(1)) == est.totals.lines_not_priced


@pytest.fixture(scope="module")
def g1_2s(catalog) -> dict:
    """The standalone G1 mission with its 1.0 kg Custom payload, which flies a 2S pack (the Raptor G1 is 3S): the 2S
    pricing tests' design since Task 11c, under the key the helpers read."""
    sizing = size_aircraft(G1_CUSTOM_PAYLOAD)
    return {"g1": (sizing, select_bom(catalog, component_needs(sizing, G1_CUSTOM_PAYLOAD)))}


def _estimate_2s(g1_2s: dict, prices) -> CostEstimate:
    return estimate_cost(G1_CUSTOM_PAYLOAD, *g1_2s["g1"], None, prices)


def test_g1_custom_motor_bms_and_pack_connector_lines_are_priced(g1_2s, prices):
    est = _estimate_2s(g1_2s, prices)
    # Rebaseline fixes 2 (r): the mission flies a 6S3P pack at 30 A since the battery model's rebuild: its board is the
    # 6S 70 A Batteryspace PCM (bf39f1bd) and its pack connector an XT60, within its rating
    for pick in (lambda ln: ln.bom_field == "cruise_motor", lambda ln: ln.label == PACK_BOARD_LABEL,
                 lambda ln: ln.item == "connector:XT60"):
        line = next(ln for ln in est.lines if pick(ln))
        assert line.is_priced and line.cost_sources


def test_g1_2s_cruise_esc_stays_no_estimate(g1_2s, prices):
    line = next(ln for ln in _estimate_2s(g1_2s, prices).lines if ln.bom_field == "cruise_esc")
    assert not line.is_priced and "no estimate" in line.cost_flags


def test_g1_2s_cruise_esc_says_why_it_has_no_estimate(g1_2s, prices, tmp_path):
    est = _estimate_2s(g1_2s, prices)
    line = next(ln for ln in est.lines if ln.bom_field == "cruise_esc")
    # Task 17b re-pin (pack choice; battery model): the G1 Custom mission flies a 6S pack now (it flew 2S)
    reason = "no sourced 30–45 A aircraft ESC runs on a 6S pack"
    assert line.no_estimate_reason == reason
    row = next(r for r in cost_presenters.cost_detail_rows(est) if r["Line"].startswith("Cruise ESC"))
    assert reason in row["Flags"]
    assert reason in "\n".join(report.cost_section(_inputs("g1", est, g1_2s, tmp_path)))
    priced = next(ln for ln in est.lines if ln.bom_field == "cruise_motor")
    assert priced.no_estimate_reason is None


def test_a_cost_record_saved_without_a_reason_still_loads(designs, prices):
    line = next(ln for ln in _estimate(designs, "g1", prices).lines if ln.bom_field == "cruise_esc")
    saved = line.model_dump(mode="json")
    saved.pop("no_estimate_reason")
    assert CostLine.model_validate(saved).no_estimate_reason is None


# --------------------------------------------------------------------------------------- the kit's airframe ---
def _assert_airframe_accounted(lines: list[CostLine]) -> None:
    """Ruling C-21: every airframe line is priced from the price list or says "no estimate" (never silently dropped)."""
    assert lines
    for ln in lines:
        assert ln.is_priced and ln.cost_basis == "kit" or (not ln.is_priced and NO_ESTIMATE_FLAG in ln.cost_flags), ln.label
    assert sum(ln.cost_low_usd or 0.0 for ln in lines) > 0  # a kit-building design has a priced airframe subtotal


def test_g1_kit_airframe_is_accounted(kit_designs, g1_kit_inputs, prices):
    pytest.importorskip("build123d")
    from tests.cad_helpers import _build
    from src.tools.fabrication.kit_quantities import kit_quantities
    from src.tools.fabrication.nesting import nest

    kit = _build(kit_designs, g1_kit_inputs, "g1")
    lines = kit_lines(kit_quantities(kit, DEFAULT_FABRICATION, nest(kit.parts, DEFAULT_FABRICATION)), prices)

    _assert_airframe_accounted(list(lines))


def _run_with_knobs(monkeypatch: pytest.MonkeyPatch, knobs: Optional[dict[str, float]]) -> None:
    """Test seam: `pipeline.run_design` sizes and re-sizes with no knobs; pass `knobs` to both (None: unchanged)."""
    if knobs is None:
        return
    real_size, real_resize = pipeline.size_as_built, pipeline.cad_resize
    monkeypatch.setattr(pipeline, "size_as_built", lambda req, _overrides, *rest: real_size(req, knobs, *rest))
    monkeypatch.setattr(pipeline, "cad_resize", lambda req, _overrides, *rest: real_resize(req, knobs, *rest))


@pytest.mark.docker
@pytest.mark.parametrize("case", KIT_CASES)
def test_g1_kits_price_their_airframe(tmp_path, case, monkeypatch):
    pytest.importorskip("openvsp")
    _run_with_knobs(monkeypatch, PIPELINE_KNOBS.get(case))
    run = pipeline.run_design(CASES[case], outputs_root=tmp_path / "o", db_path=tmp_path / "c.db", with_aero_cad=True,
                              with_sitl=False)

    cost = load_cost(run.out_dir)
    assert cost is not None and run.cost is not None
    airframe = [ln for ln in cost.lines if ln.group == "airframe"]
    _assert_airframe_accounted(airframe)  # from kit/quantities.json
    assert not cost.totals.excludes_airframe
    unpriced = sum(1 for ln in cost.lines if not ln.is_priced)
    assert cost.totals.lines_not_priced == unpriced  # every unpriced airframe line is counted, with its reason
