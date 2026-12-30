"""Task 8: the cost estimate (`estimate_cost`), the `cost.json` snapshot (`price_run`, `load_cost`) and the pipeline /
agent hooks. Cost is reported only: sizing and selection are pinned unchanged."""

import io
import json
import shutil
import zipfile
from pathlib import Path
from typing import Optional

import pytest

from src import pipeline
from src.agent import nodes
from src.agent.graph import run_agent
from src.schemas.cost import CostEstimate, CostLine
from src.schemas.kit_files import KIT_SUBDIR
from src.schemas.state import CADArtifacts
from src.tools.cost import snapshot
from src.tools.cost.estimate import PACK_BOARD_LABEL, WIRING_NOT_ESTIMATED_FLAG, estimate_cost
from src.tools.cost.kit_pricing import NO_KIT_FLAG
from src.tools.cost.price_list import DEFAULT_PRICE_DIR, PriceList, default_price_list, load_price_list
from src.tools.cost.rules import CAUTION_FALLBACK_FLAG, NO_ESTIMATE_FLAG, VAT_INCLUDED_FLAG, VAT_UNKNOWN_FLAG
from src.tools.cost.snapshot import COST_FILE, price_run
from src.tools.cost.wiring_pricing import ESTIMATE_RUN_SET_FLAG
from src.tools.cost.wiring_runs import estimate_wire_runs
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.as_built.closure import size_as_built
from src.tools.electrical.wiring import write_connections_csv
from src.ui.agent_service import to_view
from src.ui.design_archive import build_zip
from src.ui.presenters import downloadable_files
from tests.agent_fakes import ScriptedLLM, agent_context, seeded_catalog
from src.tools.database.matcher import select_bom
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import CASES, G1_CUSTOM_PAYLOAD, G1_ELECTRIC_FW, saved_kit_design

KIT_WARNING = "kit refused: the wing panel does not fit the laser bed"
LEGACY_KIT_REASON = "kit predates quantities.json: re-run the kit export"
COST_WARNING_PREFIX = "Cost not estimated: "
INPUT_WARNING_PREFIX = "Cost estimate incomplete: "
G3_LINES_NOT_PRICED = 22  # 11 BOM + 10 wiring (3/0 AWG battery lead: kit-fix K-11) + the ground unit


def load_cost(out_dir: Path) -> Optional[CostEstimate]:
    """The run's saved `cost.json` as written (the app restores cost from the run state; this reads the file)."""
    path = out_dir / COST_FILE
    return CostEstimate.model_validate_json(path.read_text(encoding="utf-8")) if path.is_file() else None


@pytest.fixture(scope="module")
def prices() -> PriceList:
    return default_price_list()


def _cad(**update: Optional[str]) -> CADArtifacts:
    return CADArtifacts(oml_vsp3_path="a.vsp3", oml_step_path="b.step", assembly_step_path="c.step", x_cg_m=0.3,
                        static_margin=0.11, collision_count=0, as_built_mass_kg=10.0, ixx_kgm2=1.0, iyy_kgm2=1.0,
                        izz_kgm2=1.0, ixz_kgm2=0.0, **update)


def _estimate(designs: dict, case: str, prices: PriceList, cad: Optional[CADArtifacts] = None) -> CostEstimate:
    return estimate_cost(CASES[case], *designs[case], cad, prices)


def _group(est: CostEstimate, group: str) -> list[CostLine]:
    return [ln for ln in est.lines if ln.group == group]


def _sum(lines: list[CostLine]) -> tuple[float, float]:
    priced = [ln for ln in lines if ln.is_priced]
    return sum(ln.cost_low_usd or 0.0 for ln in priced), sum(ln.cost_high_usd or 0.0 for ln in priced)


def _bad_prices(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(snapshot, "default_price_list", lambda: load_price_list(tmp_path / "no-prices"))


def _legacy_kit_dir(tmp_path: Path, quantities: Optional[str] = None) -> Path:
    kit = tmp_path / KIT_SUBDIR
    kit.mkdir()
    if quantities is not None:
        (kit / "quantities.json").write_text(quantities, encoding="utf-8")
    return kit


# ------------------------------------------------------------------------------------------- the estimate ---
def test_g1_sizing_only_estimate(designs, prices):
    est = estimate_cost(CASES["g1"], *designs["g1"], None, prices)
    assert est.totals.excludes_airframe
    assert 0.0 < est.totals.air_vehicle_low_usd <= est.totals.air_vehicle_high_usd
    wiring = _group(est, "wiring")
    assert wiring and all(ESTIMATE_RUN_SET_FLAG in ln.cost_flags for ln in wiring)
    (airframe,) = _group(est, "airframe")
    assert NO_KIT_FLAG in airframe.cost_flags and "aero/CAD stage not run" in airframe.item


def test_lines_come_in_order_bom_wiring_airframe_ground(designs, prices):
    groups = [ln.group for ln in _estimate(designs, "g2", prices).lines]
    bom_end = max(i for i, g in enumerate(groups) if g in ("propulsion", "energy", "avionics", "payload"))
    first_wiring, last_wiring = groups.index("wiring"), len(groups) - 1 - groups[::-1].index("wiring")
    assert bom_end < first_wiring and last_wiring < groups.index("airframe") < groups.index("ground")


def test_bom_lines_carry_their_bom_field(designs, prices):
    est = _estimate(designs, "g2", prices)
    fields = {ln.bom_field for ln in est.lines if ln.group not in ("wiring", "airframe", "ground")}
    assert {"cruise_motor", "cruise_propeller", "cruise_esc", "battery", "payload", "vtol_motor",
            "vtol_propeller", "vtol_esc", "flight_controller", "telemetry_link"} <= fields
    assert None not in fields


def test_lift_parts_are_priced_per_rotor(designs, prices):
    _, bom = designs["g2"]
    est = _estimate(designs, "g2", prices)
    for name in ("vtol_motor", "vtol_propeller", "vtol_esc"):
        (ln,) = [x for x in est.lines if x.bom_field == name]
        assert ln.quantity == bom.vtol_motor_count == 4


@pytest.fixture(scope="module")
def g1_custom(catalog):
    """The G1 mission with a 1.0 kg Custom payload (G1 itself carries the named NextVision Raptor since 2026-12-17)."""
    sizing = size_aircraft(G1_CUSTOM_PAYLOAD)
    return sizing, select_bom(catalog, component_needs(sizing, G1_CUSTOM_PAYLOAD))


LIGHT_CUSTOM_KG = 0.35  # no eo_ir comparable inside 0.35 kg ±40 % (SIYI ZT6 0.197, UniPod MT11 0.5335)
# A Custom payload stated as an EO/IR gimbal: comparables key on its sensor type and booked mass (an untyped Custom
# keeps no sensor type, Task 11c, so it is priced from no class's rows)
EO_IR_CUSTOM = G1_CUSTOM_PAYLOAD.model_copy(update={"payload_sensor_type": "eo_ir"})


def _payload_line(req, sizing, bom, prices):
    (line,) = [ln for ln in estimate_cost(req, sizing, bom, None, prices).lines if ln.bom_field == "payload"]
    return line


def test_custom_payload_is_priced_at_its_booked_mass(catalog, prices):  # kit-fix K-17: the payload as built
    sizing = size_aircraft(EO_IR_CUSTOM)
    bom = select_bom(catalog, component_needs(sizing, EO_IR_CUSTOM))  # 1.0 kg in the EO/IR 30x zoom envelope (1.4 kg)
    assert bom.payload_booked is not None and bom.payload_booked.sensor_type == "eo_ir"
    lighter = bom.payload_booked.model_copy(update={"mass_kg": LIGHT_CUSTOM_KG})
    light = bom.model_copy(update={"payload_booked": lighter})
    assert _payload_line(EO_IR_CUSTOM, sizing, bom, prices).is_priced  # 0.854-0.920 kg eo_ir rows in 1.0 kg ±40 %
    assert not _payload_line(EO_IR_CUSTOM, sizing, light, prices).is_priced  # none in 0.35 kg ±40 %


def test_an_untyped_custom_payload_is_not_priced_from_a_class_s_sensor(g1_custom, prices):
    """Task 11c ruling (Decision 2): an untyped Custom payload keeps no sensor type, so no class's comparables (no
    EO/IR prices) stand in for it: its line has no estimate."""
    sizing, bom = g1_custom
    assert bom.payload_booked.sensor_type is None
    assert not _payload_line(G1_CUSTOM_PAYLOAD, sizing, bom, prices).is_priced


def test_custom_payload_cost_line_is_named_like_its_bom_row(g1_custom, prices):  # review M3: not the class product
    from src.ui.presenters import bom_rows

    sizing, bom = g1_custom
    (payload,) = [ln for ln in estimate_cost(G1_CUSTOM_PAYLOAD, sizing, bom, None, prices).lines
                  if ln.bom_field == "payload"]
    (row,) = [r for r in bom_rows(bom) if r["Part"] == "Payload"]
    assert payload.item == row["Item"] == f"Custom payload ({bom.payload.name} envelope)"


def test_battery_is_cells_times_count_and_a_pack_assembly_line(designs, prices):
    _, bom = designs["g1"]
    cells, assembly = [ln for ln in _estimate(designs, "g1", prices).lines if ln.bom_field == "battery"]
    assert cells.quantity == bom.battery.series * bom.battery.parallel
    assert bom.battery.cell_name in cells.item and cells.label.startswith("Battery cells")
    assert assembly.label == PACK_BOARD_LABEL and assembly.quantity == 1


def test_not_priced_count_excludes_the_no_kit_line(designs, prices):
    est = _estimate(designs, "g3", prices)
    unpriced = [ln for ln in est.lines if not ln.is_priced]
    assert len([ln for ln in unpriced if NO_KIT_FLAG in ln.cost_flags]) == 1
    # task 17d: the servo extension leads to buy are lines of their own, not priced (their reason with them)
    leads = [ln for ln in unpriced if ln.label.startswith("Servo extension lead")]
    assert all((ln.no_estimate_reason or "").startswith("not priced") for ln in leads)
    assert est.totals.lines_not_priced == len(unpriced) - 1 == G3_LINES_NOT_PRICED + len(leads)
    groups = [ln.group for ln in unpriced if NO_KIT_FLAG not in ln.cost_flags and ln not in leads]
    assert (groups.count("wiring"), groups.count("ground")) == (10, 1)


def test_unpriced_ground_unit_is_not_priced_not_zero(designs, prices):
    g3, g1 = _estimate(designs, "g3", prices), _estimate(designs, "g1", prices)
    (ground,) = _group(g3, "ground")
    assert not ground.is_priced and g3.totals.ground_kit_not_priced == 1  # "no estimate", not $0-0
    assert g1.totals.ground_kit_not_priced == 0 and g1.totals.ground_kit_low_usd > 0.0


def test_no_ground_unit_is_distinct_from_an_unpriced_one(designs, prices):
    sizing, bom = designs["g1"]
    est = estimate_cost(CASES["g1"], sizing, bom.model_copy(update={"telemetry_link": None}), None, prices)
    assert not _group(est, "ground") and est.totals.ground_kit_not_priced == 0
    assert est.totals.ground_kit_high_usd == 0.0


def test_ground_kit_is_separate_from_air_vehicle_total(designs, prices):
    _, bom = designs["g1"]
    est = _estimate(designs, "g1", prices)
    (ground,) = _group(est, "ground")
    assert bom.telemetry_link is not None and ground.item == bom.telemetry_link.ground_unit_name
    assert ground.is_priced
    assert (est.totals.ground_kit_low_usd, est.totals.ground_kit_high_usd) == pytest.approx(_sum([ground]))
    air = [ln for ln in est.lines if ln.group != "ground"]
    assert (est.totals.air_vehicle_low_usd, est.totals.air_vehicle_high_usd) == pytest.approx(_sum(air))


def test_sources_are_every_cited_row_with_the_date_range(designs, prices):
    est = _estimate(designs, "g2", prices)
    assert {s.ref for s in est.sources} == {ref for ln in est.lines for ref in ln.cost_sources}
    dates = [s.retrieved for s in est.sources]
    assert (est.totals.oldest_price, est.totals.newest_price) == (min(dates), max(dates))


def test_vat_basis_reaches_the_estimate(designs, prices):
    """A VAT-inclusive price flags its line; an unstated basis is the footnote (review M7), on no line."""
    cube = next(r for r in prices.rows if r.item_key == "CubePilot Cube Orange+ (ADS-B carrier)")
    incl = PriceList(rows=tuple(r.model_copy(update={"vat": "incl"}) if r is cube else r for r in prices.rows))
    est = _estimate(designs, "g1", incl)
    (fc,) = [ln for ln in est.lines if ln.bom_field == "flight_controller"]
    assert VAT_INCLUDED_FLAG in fc.cost_flags
    assert VAT_UNKNOWN_FLAG in est.basis_note and not any(VAT_UNKNOWN_FLAG in ln.cost_flags for ln in est.lines)


def test_not_representative_caution_is_surfaced(designs, prices):
    here3 = next(r for r in prices.rows if "not representative" in r.notes.casefold() and not r.is_comparable)
    sizing, bom = designs["g1"]
    assert bom.gps is not None
    bom = bom.model_copy(update={"gps": bom.gps.model_copy(update={"name": here3.item_key})})
    (gps,) = [ln for ln in estimate_cost(CASES["g1"], sizing, bom, None, prices).lines if ln.bom_field == "gps"]
    assert CAUTION_FALLBACK_FLAG.format(phrase="not representative", product=here3.product) in gps.cost_flags


def test_legacy_bom_is_priced_without_crashing(prices):
    req, sizing, bom = saved_kit_design("g1")  # fixed pack (no cell_name), no ESC, no named GPS/datalink
    est = estimate_cost(req, sizing, bom, None, prices)
    cells = next(ln for ln in est.lines if ln.bom_field == "battery")
    assert not cells.is_priced and NO_ESTIMATE_FLAG in cells.cost_flags
    assert est.totals.lines_not_priced >= 1


def test_empty_wiring_rows_show_wiring_not_estimated(prices):
    req, sizing, bom = saved_kit_design("g1")  # pre-matching record: no propulsion_match / avionics_set
    est = estimate_cost(req, sizing, bom, None, prices)
    (wiring,) = _group(est, "wiring")
    assert not wiring.is_priced and WIRING_NOT_ESTIMATED_FLAG in wiring.cost_flags
    assert est.totals.lines_not_priced >= 1


def test_refused_kit_excludes_airframe_but_uses_routed_table(designs, prices, tmp_path):
    sizing, bom = designs["g1"]
    table = write_connections_csv(estimate_wire_runs(sizing, CASES["g1"], bom.battery),
                                  tmp_path / "electrical" / "conn.csv")
    est = _estimate(designs, "g1", prices, _cad(kit_warning=KIT_WARNING, connections_path=str(table)))
    (airframe,) = _group(est, "airframe")
    assert KIT_WARNING in airframe.item and not airframe.is_priced
    assert est.totals.excludes_airframe
    wiring = _group(est, "wiring")
    assert wiring and all(ln.is_priced or NO_ESTIMATE_FLAG in ln.cost_flags for ln in wiring)
    assert not any(ESTIMATE_RUN_SET_FLAG in ln.cost_flags for ln in wiring)


def test_missing_connection_table_falls_back_to_the_estimate_run_set(designs, prices, tmp_path):
    est = _estimate(designs, "g1", prices, _cad(connections_path=str(tmp_path / "absent.csv")))
    assert all(ESTIMATE_RUN_SET_FLAG in ln.cost_flags for ln in _group(est, "wiring"))


def test_empty_routed_table_shows_wiring_not_estimated(designs, prices, tmp_path):
    table = write_connections_csv((), tmp_path / "electrical" / "conn.csv")
    (wiring,) = _group(_estimate(designs, "g1", prices, _cad(connections_path=str(table))), "wiring")
    assert WIRING_NOT_ESTIMATED_FLAG in wiring.cost_flags and not wiring.is_priced


def test_unreadable_routed_table_shows_wiring_not_estimated(designs, prices, tmp_path):
    table = tmp_path / "conn.csv"
    table.write_text("not,a,connection,table\n", encoding="utf-8")
    est = _estimate(designs, "g1", prices, _cad(connections_path=str(table)))
    (wiring,) = _group(est, "wiring")
    assert WIRING_NOT_ESTIMATED_FLAG in wiring.cost_flags and "conn.csv" in wiring.item
    (warning,) = est.warnings
    assert warning.startswith(INPUT_WARNING_PREFIX) and "conn.csv" in warning


def test_legacy_kit_folder_without_quantities_is_not_priced(designs, prices, tmp_path):
    kit = _legacy_kit_dir(tmp_path)
    (airframe,) = _group(_estimate(designs, "g1", prices, _cad(kit_dir=str(kit))), "airframe")
    assert LEGACY_KIT_REASON in airframe.item and NO_KIT_FLAG in airframe.cost_flags


def test_cad_without_kit_or_warning_still_says_why(designs, prices):
    (airframe,) = _group(_estimate(designs, "g1", prices, _cad()), "airframe")
    assert NO_KIT_FLAG in airframe.cost_flags and "no kit" in airframe.item


def test_unreadable_kit_quantities_is_a_no_kit_line_and_a_warning(designs, prices, tmp_path):  # ruling C-18
    kit = _legacy_kit_dir(tmp_path, "{")
    est = _estimate(designs, "g1", prices, _cad(kit_dir=str(kit)))
    (airframe,) = _group(est, "airframe")
    assert NO_KIT_FLAG in airframe.cost_flags and "kit quantities unreadable" in airframe.item
    assert est.totals.excludes_airframe
    (warning,) = est.warnings
    assert warning.startswith(INPUT_WARNING_PREFIX) and "quantities" in warning


def test_failed_cad_stage_is_named_on_the_airframe_line(designs, prices):
    est = estimate_cost(CASES["g1"], *designs["g1"], None, prices, no_cad_reason="aero/CAD stage failed: boom")
    (airframe,) = _group(est, "airframe")
    assert "aero/CAD stage failed: boom" in airframe.item


@pytest.mark.parametrize("case", list(CASES))
def test_every_reference_design_is_priced(designs, prices, case):
    est = _estimate(designs, case, prices)
    assert CostEstimate.model_validate_json(est.model_dump_json()) == est
    assert est.totals.air_vehicle_low_usd <= est.totals.air_vehicle_high_usd


# ------------------------------------------------------------------------------------------- the snapshot ---
def test_snapshot_round_trips_and_ignores_later_price_edits(designs, tmp_path):
    price_dir = shutil.copytree(DEFAULT_PRICE_DIR, tmp_path / "prices")
    sizing, bom = designs["g1"]
    est, warning = price_run(tmp_path, CASES["g1"], sizing, bom, None, load_price_list(price_dir))
    assert warning is None and est is not None and (tmp_path / COST_FILE).is_file()
    assert load_cost(tmp_path) == est
    motors = price_dir / "motors.csv"
    header, first, *rest = motors.read_text(encoding="utf-8").splitlines()
    cells = first.split(",")
    cells[3] = cells[5] = "9999.0"  # price_usd and price_original of the first row
    motors.write_text("\n".join([header, ",".join(cells), *rest]) + "\n", encoding="utf-8")
    assert load_price_list(price_dir) != load_price_list(DEFAULT_PRICE_DIR)
    assert load_cost(tmp_path) == est  # the snapshot is never recomputed on load


def test_no_bom_is_not_priced(designs, tmp_path):
    assert price_run(tmp_path, CASES["g1"], designs["g1"][0], None, None) == (None, None)
    assert not (tmp_path / COST_FILE).exists()


def test_snapshot_written_before_the_new_fields_loads(designs, prices, tmp_path):
    data = _estimate(designs, "g1", prices).model_dump(mode="json")
    del data["warnings"], data["totals"]["ground_kit_not_priced"]
    (tmp_path / COST_FILE).write_text(json.dumps(data), encoding="utf-8")
    loaded = load_cost(tmp_path)
    assert loaded is not None and loaded.warnings == () and loaded.totals.ground_kit_not_priced == 0


def test_a_cost_file_that_cannot_be_removed_is_a_warning(designs, prices, tmp_path):  # never fails the run
    (tmp_path / COST_FILE).mkdir()
    sizing, bom = designs["g1"]
    est, warning = price_run(tmp_path, CASES["g1"], sizing, bom, None, prices)
    assert est is None and warning is not None and warning.startswith(COST_WARNING_PREFIX)


def test_bad_price_list_becomes_a_warning(designs, tmp_path, monkeypatch):
    _bad_prices(monkeypatch, tmp_path)
    sizing, bom = designs["g1"]
    est, warning = price_run(tmp_path, CASES["g1"], sizing, bom, None)
    assert est is None and warning is not None and warning.startswith(COST_WARNING_PREFIX)
    assert not (tmp_path / COST_FILE).exists()


def test_unreadable_input_is_a_warning_and_still_writes_the_snapshot(designs, prices, tmp_path):  # ruling C-18
    kit = _legacy_kit_dir(tmp_path, "{")
    sizing, bom = designs["g1"]
    est, warning = price_run(tmp_path, CASES["g1"], sizing, bom, _cad(kit_dir=str(kit)), prices)
    assert est is not None and warning is not None and warning.startswith(INPUT_WARNING_PREFIX)
    assert "quantities" in warning and load_cost(tmp_path) == est


# -------------------------------------------------------------------------------------------- the hooks ---
def test_pipeline_writes_cost_json_and_keeps_sizing(tmp_path):
    run = pipeline.run_design(G1_ELECTRIC_FW, outputs_root=tmp_path / "o", db_path=tmp_path / "c.db",
                              with_aero_cad=False)
    assert (run.out_dir / COST_FILE).is_file() and run.cost is not None
    assert load_cost(run.out_dir) == run.cost
    # Task 14: the pipeline sizes through the kit/mass closure, so the unchanged sizing and BOM are the closure's
    closed = size_as_built(G1_ELECTRIC_FW, None, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, tmp_path / "c.db")
    sizing, bom = closed.sizing, closed.bom
    assert json.loads((run.out_dir / "sizing.json").read_text()) == sizing.model_dump(mode="json")
    assert json.loads((run.out_dir / "bom.json").read_text()) == bom.model_dump(mode="json")


def test_pipeline_cost_failure_is_a_run_warning(tmp_path, monkeypatch):
    _bad_prices(monkeypatch, tmp_path)
    run = pipeline.run_design(G1_ELECTRIC_FW, outputs_root=tmp_path / "o", db_path=tmp_path / "c.db",
                              with_aero_cad=False)
    assert run.cost is None and not (run.out_dir / COST_FILE).exists()
    assert any(w.startswith(COST_WARNING_PREFIX) for w in run.warnings)
    summary = json.loads((run.out_dir / "run_summary.json").read_text())
    assert summary["status"] == "ok" and any(w.startswith(COST_WARNING_PREFIX) for w in summary["warnings"])


def _agent_state(tmp_path: Path) -> tuple[dict, object]:
    (tmp_path / "db").mkdir()
    ctx = agent_context(tmp_path, seeded_catalog(tmp_path / "db"), ScriptedLLM())
    return run_agent(ctx, requirements=G1_ELECTRIC_FW), ctx


def test_agent_run_prices_the_design_and_keeps_sizing(tmp_path):
    state, _ = _agent_state(tmp_path)
    out = Path(state["out_dir"])
    assert state["cost_estimate"] is not None and state.get("cost_error") is None
    assert load_cost(out) == state["cost_estimate"]
    # Task 14: run_sizing sizes through the kit/mass closure, so the unchanged sizing and BOM are the closure's
    closed = size_as_built(G1_ELECTRIC_FW, state["sizing_overrides"], DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION,
                           tmp_path / "db" / "catalog.db")
    sizing, bom = closed.sizing, closed.bom
    assert json.loads((out / "sizing.json").read_text()) == sizing.model_dump(mode="json")
    assert json.loads((out / "bom.json").read_text()) == bom.model_dump(mode="json")


def test_cost_json_is_downloadable_and_in_the_zip(tmp_path):
    state, _ = _agent_state(tmp_path)
    out = Path(state["out_dir"])
    assert (out / COST_FILE).resolve() in [p.resolve() for p in downloadable_files(out)]
    names = zipfile.ZipFile(io.BytesIO(build_zip(to_view(state, False)))).namelist()
    assert f"{state['run_id']}/{COST_FILE}" in names


def test_failed_final_cad_stage_is_named_in_the_agent_cost(tmp_path):
    state, ctx = _agent_state(tmp_path)
    failed = {**state, "cad_artifacts": None, "stage_error": {"stage": "aero_cad", "message": "packing failed"}}
    update = nodes.compile_report(failed, ctx)
    (airframe,) = _group(update["cost_estimate"], "airframe")
    assert "aero/CAD stage failed: packing failed" in airframe.item


def test_agent_cost_failure_joins_the_run_warnings(tmp_path, monkeypatch):
    state, ctx = _agent_state(tmp_path)
    out = Path(state["out_dir"])
    (out / COST_FILE).unlink()
    _bad_prices(monkeypatch, tmp_path)
    update = nodes.compile_report(state, ctx)
    assert update["cost_estimate"] is None and not (out / COST_FILE).exists()
    assert update["cost_error"].startswith(COST_WARNING_PREFIX)
    assert update["cost_error"] in nodes.run_warnings({**state, **update})
    assert COST_WARNING_PREFIX in Path(update["final_report_path"]).read_text(encoding="utf-8")
