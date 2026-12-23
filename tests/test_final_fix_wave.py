"""The final whole-branch review's fix wave (UI improvements): plain change labels on every UI surface, the review
panel's depth and kit sentence, and the minors and walk-through observations."""
from dataclasses import replace
from pathlib import Path

import pytest

from src.agent.report import inline
from src.schemas.changes import FIELD_LABELS as REPORT_LABELS
from src.schemas.changes import ChangeSet
from src.ui import design_loop, edit_panel, option_text, plain_labels, presenters
from src.ui.agent_service import AgentRunView
from src.ui.change_format import change_text
from src.ui.results_summary import verdict
from tests.reference_designs import REQ_FAILED


def _change(**req: object) -> ChangeSet:
    return ChangeSet.model_validate({"label": "x", "requirements": req, "assumptions": {}, "knobs": {}})


@pytest.fixture()
def view(tmp_path: Path) -> AgentRunView:
    return AgentRunView("converged", run_id="r1", out_dir=tmp_path, requirements=REQ_FAILED)


# ------------------------------------------------------------------- I3 / O2: plain change labels ---
@pytest.mark.parametrize("field, value", [
    ("combat_radius_km", 120.0), ("isa_temperature_offset_c", 15.0), ("group_constraint", 2)])
def test_change_text_uses_the_forms_renamed_labels(view: AgentRunView, field: str, value: object) -> None:
    text = change_text(_change(**{field: value}), view, plain=True)
    assert text.startswith(presenters.FIELD_LABELS[field]) and REPORT_LABELS[field] not in text


def test_change_text_words_choice_values_plainly(view: AgentRunView) -> None:
    assert change_text(_change(propulsion_type="series_hybrid"), view, plain=True) == "Propulsion electric → series hybrid"
    assert change_text(_change(group_constraint=2), view, plain=True).endswith("auto → Group 2")


def test_the_report_keeps_describes_own_labels(view: AgentRunView) -> None:
    rows = _change(combat_radius_km=120.0, propulsion_type="series_hybrid").describe(REQ_FAILED,
                                                                                     view.design_assumptions)
    assert ("Combat radius (km)", "100", "120") in rows and ("Propulsion", "electric", "series_hybrid") in rows


def test_one_ui_map_holds_the_form_label_for_every_change_field() -> None:
    for field in REPORT_LABELS:
        assert plain_labels.CHANGE_LABELS[field] == presenters.FIELD_LABELS.get(field, REPORT_LABELS[field])


def test_the_edit_panel_finds_the_old_value_under_the_plain_label(view: AgentRunView) -> None:
    assert edit_panel._old_text(view, "combat_radius_km", 120.0) == "100"


def test_option_cards_word_what_was_tried_with_plain_labels(view: AgentRunView) -> None:
    text = option_text.tried_text(_change(combat_radius_km=50.0, propulsion_type="series_hybrid"), view, inline)
    assert "Range: radius from base (km): tried down to 50" in text and "series hybrid" in text
    assert "series_hybrid" not in text


def test_closest_fixes_use_plain_labels_and_values() -> None:
    gate = {"name": "pipeline", "passed": False, "status": "fail", "detail": "x", "failure_kind": "mass_spiral"}
    option = {"closes": True, "change": _change(propulsion_type="series_hybrid", combat_radius_km=50.0).model_dump()}
    refused = AgentRunView("not_converged", run_id="r1", requirements=REQ_FAILED, gates=(gate,), options=(option,))
    (fix,) = verdict(refused).fixes
    assert "series_hybrid" not in fix and "series hybrid" in fix and "Range: radius from base (km)" in fix


def test_the_edit_boxes_carry_the_plain_labels(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.test_ui import _show

    gate = {"name": "pipeline", "passed": False, "status": "fail", "detail": "x", "failure_kind": "mass_spiral"}
    option = {"closes": True, "change": _change(combat_radius_km=50.0, isa_temperature_offset_c=10.0).model_dump(),
              "result": {"closes": True, "mtow_kg": 9.0, "dod_group": 2, "reason": ""}}
    refused = AgentRunView("not_converged", run_id="r1", out_dir=tmp_path, requirements=REQ_FAILED, gates=(gate,),
                           options=(option,), explorer_mode="closure")
    at = _show(tmp_path, monkeypatch, refused)
    at.button(key="select_option_0").click()
    at.run()
    assert not at.exception
    labels = {w.label for w in at.number_input if (w.key or "").startswith("review_")}
    assert labels == {"Range: radius from base (km)", "Day temperature vs standard (°C)"}


# ------------------------------------------------------------- I2: the review panel's inheritance ---
def test_the_review_panel_says_the_rerun_keeps_the_parents_depth_and_kit(tmp_path: Path,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.test_ui import _rerun_seen

    _, _, captions = _rerun_seen(tmp_path, monkeypatch, {"aero_cad": False, "sitl": False}, (True, True))
    assert any("at its depth (Quick)" in c and "with its kit settings" in c for c in captions)


# ------------------------------------------------------------------------------ M3: module sizes ---
UI_MODULE_MAX_LINES: int = 400


def test_every_ui_module_is_under_the_ui_line_limit() -> None:
    sizes = {path.name: len(path.read_text().splitlines()) for path in Path("src/ui").glob("*.py")}
    assert {name: n for name, n in sizes.items() if n >= UI_MODULE_MAX_LINES} == {}


# ------------------------------------------------------------- M1 / M2: unreachable code removed ---
def test_open_reads_a_runs_depth_from_the_view_only_never_from_disk() -> None:
    from src.ui import agent_service

    assert not hasattr(agent_service, "with_saved_stages")  # re-added when a saved-design loader exists


def test_the_ui_has_no_note_for_edited_kit_settings_it_never_sends() -> None:
    assert not hasattr(design_loop, "render_kit_settings_note")  # a UI re-run always keeps its parent's kit


# ------------------------------------------------------------------------------------ M4: tooltips ---
def test_the_propulsion_tooltip_names_both_reasons_auto_leaves_electric() -> None:
    from src.tools.sizing.topology import ELECTRIC_MAX_ENDURANCE_H, ELECTRIC_MAX_MTOW_KG
    from src.ui.field_help import FIELD_HELP

    text = FIELD_HELP["propulsion_type"]
    assert "cannot close" in text and "electric envelope" in text
    assert f"{ELECTRIC_MAX_MTOW_KG:g} kg" in text and f"{ELECTRIC_MAX_ENDURANCE_H:g} h" in text


def test_the_endurance_tooltip_takes_the_electric_range_from_its_constant() -> None:
    from src.tools.sizing.topology import ELECTRIC_MAX_ENDURANCE_H
    from src.ui.field_help import FIELD_HELP

    assert f"up to {ELECTRIC_MAX_ENDURANCE_H:g} h electric" in FIELD_HELP["endurance_hours"]


# --------------------------------------------------------------------------- M6: the Closest fixes ---
def test_closest_fixes_are_a_list_so_a_multi_field_fix_reads_as_one() -> None:
    from src.ui.results_panel import closest_fixes_text

    text = closest_fixes_text(("Endurance (h) 6 → 3; Cruise speed (m/s) 20 → 18", "Propulsion electric → series hybrid"))
    assert text == ("Closest fixes:\n- Endurance (h) 6 → 3; Cruise speed (m/s) 20 → 18\n"
                    "- Propulsion electric → series hybrid")


# ------------------------------------------------------------------ M7: legacy gates in the detail ---
def test_technical_detail_lists_a_legacy_failed_gate_without_a_status() -> None:
    from src.ui.results_panel import technical_lines

    legacy = {"name": "reserve", "passed": False, "detail": "energy reserve 12% (min 20%)"}
    passed = {"name": "static_margin", "passed": True, "detail": "SM 0.1"}
    lines = technical_lines(AgentRunView("not_converged", run_id="r1", gates=(legacy, passed)))
    assert lines == ["energy reserve 12% (min 20%)"]


# ------------------------------------------------------------------ O1: "as built" only with a kit ---
def test_weight_says_as_built_only_when_a_kit_was_built() -> None:
    from src.tools.sizing.mission_solver import size_aircraft
    from src.ui.results_summary import asked_got_rows
    from tests.gate_fixtures import cad_artifacts
    from tests.reference_designs import G1_ELECTRIC_FW

    sized = AgentRunView("converged", run_id="r1", requirements=G1_ELECTRIC_FW, sizing=size_aircraft(G1_ELECTRIC_FW))

    def weight(view: AgentRunView) -> str:
        return {r["Row"]: r for r in asked_got_rows(view)}["Weight / span"]["Got"]

    assert "as built" not in weight(replace(sized, cad=cad_artifacts(as_built_mass_kg=5.0)))
    assert weight(replace(sized, cad=cad_artifacts(as_built_mass_kg=5.0, kit_mass_kg=1.2))).endswith(
        "· 5.00 kg as built")


# ------------------------------------------------------------------ O3: the finish line's marker ---
@pytest.mark.parametrize("status, mark", [
    ("converged", "✓"), ("not_converged", "✗"), ("converged_sitl_failed", "⚠"), ("error", "✗")])
def test_the_finish_marker_matches_the_verdict(status: str, mark: str) -> None:
    from src.ui.finish_line import finish_mark

    assert finish_mark(AgentRunView(status, run_id="r1")) == mark


# ------------------------------------------------------------- O4: a long form-run Change cell ---
def test_a_form_run_change_cell_lists_three_changes_then_the_rest_as_a_count() -> None:
    from src.ui.history import RunOrigin, history_rows
    from tests.test_results_summary import QUICK_STAGES

    edited = REQ_FAILED.model_copy(update={"endurance_hours": 5.0, "cruise_speed_ms": 21.0, "payload_power_w": 20.0,
                                           "service_ceiling_m": 600.0, "design_wind_ms": 3.0})
    first = AgentRunView("converged", run_id="r1", requirements=REQ_FAILED, run_stages=QUICK_STAGES)
    second = AgentRunView("converged", run_id="r2", requirements=edited, run_stages=QUICK_STAGES)
    cell = history_rows([first, second], {"r2": RunOrigin("form", "r1")})[1]["Change (from run)"]
    assert cell.count("→") == 3 and cell.endswith(" and 2 more (from #1)")


def test_a_form_run_with_three_changes_lists_them_all() -> None:
    from src.ui.history import RunOrigin, history_rows
    from tests.test_results_summary import QUICK_STAGES

    edited = REQ_FAILED.model_copy(update={"endurance_hours": 5.0, "cruise_speed_ms": 21.0, "payload_power_w": 20.0})
    first = AgentRunView("converged", run_id="r1", requirements=REQ_FAILED, run_stages=QUICK_STAGES)
    second = AgentRunView("converged", run_id="r2", requirements=edited, run_stages=QUICK_STAGES)
    cell = history_rows([first, second], {"r2": RunOrigin("form", "r1")})[1]["Change (from run)"]
    assert cell.count("→") == 3 and "more" not in cell


# --------------------------------------------------------------- M10: no raw status in the label ---
def test_a_status_label_without_a_run_id_uses_the_verdict_words() -> None:
    from src.ui.progress import status_label

    assert status_label(AgentRunView("not_converged")) == "Run finished: does not close"
    assert status_label(AgentRunView("clarification")) == "Needs more information"
    assert status_label(AgentRunView("error")) == "Design failed"


# ------------------------------------------------------ M9: the example picker after Open or a run ---
def test_the_example_picker_names_the_run_whose_inputs_the_form_shows(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui.examples import EXAMPLE_MISSIONS
    from tests.test_ui import _form_app_with

    at = _form_app_with(tmp_path, monkeypatch, REQ_FAILED)
    picker = at.selectbox(key="preset")
    assert picker.options[0] == "(inputs of run #1)" and picker.index == 0
    example = list(EXAMPLE_MISSIONS)[1]
    picker.set_value(example).run()
    assert not at.exception
    assert at.selectbox(key="preset").value == example
    assert "(inputs of run #1)" not in at.selectbox(key="preset").options
