"""Stage cards: each stage file's display strings, built only from the presenters and source constants."""
import json
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Any, Final, Iterator, Optional

import pytest

from src.api.stage_cards import (AERO_CARD_SYMBOLS, RESULT_STAGE_FILES, SIZING_CARD_LABELS, StageCard, critic_pass_cards,
                                 results_stage_cards, sitl_attempt_lines, stage_card)
from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.fabrication import FabricationSettings
from src.schemas.state import AeroStabilityOutput, CADArtifacts, SizingOutput
from src.tools.flight_control.sitl_validator import AttemptResult
from src.tools.flight_control.step_metrics import StepResponse
from src.ui.cost_presenters import AIR_TOTAL_LABEL, COST_COLUMN, SUMMARY_ITEM, cost_summary_rows
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.presenters import aero_rows, bom_rows, cad_rows, form_defaults, sizing_summary
from tests.api_helpers import api_client, api_settings, job_events

THRESHOLDS: Final[dict[str, float]] = {"max_overshoot": 0.2, "max_settling_s": 3.0, "max_steady_state_error": 0.1,
                                       "max_transition_alt_loss_m": 15.0}


@pytest.fixture(scope="module")
def quick_folder(tmp_path_factory: pytest.TempPathFactory, catalog: Path) -> Iterator[Path]:
    """One quick G1 run through the API; yields its run folder."""
    root = tmp_path_factory.mktemp("cards")
    with api_client(api_settings(root, catalog)) as client:
        job_id = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW),
                                                "depth": "quick"}).json()["job_id"]
        kind, done = job_events(client, job_id)[-1]
        assert kind == "done"
        yield root / "outputs" / done["run_id"]


def _step(overshoot: float = 0.05, settling_s: float = 1.0, steady: float = 0.01) -> StepResponse:
    return StepResponse(step_deg=15.0, target_deg=15.0, peak_deg=15.0, overshoot=overshoot, settling_s=settling_s,
                        final_deg=15.0, steady_state_error=steady)


def _attempt(gain: float, *, roll_overshoot: float = 0.05, pitch_settling_s: float = 1.0, loss: float = 5.0,
             error: Optional[str] = None, passed: Optional[bool] = None) -> dict[str, Any]:
    roll = _step(overshoot=roll_overshoot)
    pitch = _step(settling_s=pitch_settling_s)
    ok = roll_overshoot < 0.2 and pitch_settling_s < 3.0 and loss < 15.0 and error is None
    result = AttemptResult(gain_scale=gain, passed=ok if passed is None else passed,
                           roll=None if error else roll, pitch=None if error else pitch,
                           transition_alt_loss_m=loss, error=error)
    return asdict(result)


def _write(folder: Path, name: str, data: Any) -> None:
    (folder / name).write_text(json.dumps(data))


def test_sizing_card_shows_the_presenters_strings(quick_folder):
    card = stage_card(quick_folder, "sizing.json")
    summary = dict(sizing_summary(SizingOutput.model_validate_json((quick_folder / "sizing.json").read_text())))
    assert (card.stage, card.title, card.tone) == ("size", "Sizing", "info")
    assert card.headline == f"MTOW {summary['MTOW']}, wingspan {summary['Wingspan']}"
    assert [label for label, _ in card.lines] == [l for l in SIZING_CARD_LABELS if l in summary]
    assert all(dict(card.lines)[l] == summary[l] for l, _ in card.lines)


def test_parts_card_lists_items_and_hardware_mass(quick_folder):
    card = stage_card(quick_folder, "bom.json")
    assert card.lines[-1][0] == "Hardware mass" and card.lines[-1][1].endswith(" kg")
    assert card.headline.startswith(f"{len(card.lines) - 1} parts, ")
    assert card.headline.endswith(" kg of hardware")
    assert "Total" not in [label for label, _ in card.lines]  # F10: the presenter's Total row is not a part
    rows = bom_rows(SelectedBOM.model_validate_json((quick_folder / "bom.json").read_text()))
    assert card.lines[:-1] == tuple((r["Part"], r["Item"]) for r in rows if r["Part"] != "Total")


def test_cost_card_reads_the_air_vehicle_total(quick_folder):
    if not (quick_folder / "cost.json").exists():
        pytest.skip("quick run wrote no cost.json")
    card = stage_card(quick_folder, "cost.json")
    rows = cost_summary_rows(CostEstimate.model_validate_json((quick_folder / "cost.json").read_text()))
    total = next(r[COST_COLUMN] for r in rows if r[SUMMARY_ITEM] == AIR_TOTAL_LABEL)
    assert (card.stage, card.title, card.tone) == ("report", "Parts cost", "info")
    assert card.headline == f"{AIR_TOTAL_LABEL}: {total}"
    assert card.lines == tuple((r[SUMMARY_ITEM], r[COST_COLUMN]) for r in rows)


def test_aero_card_picks_the_stated_symbols(tmp_path):
    aero = AeroStabilityOutput(cl0=0.2, cl_alpha_per_rad=5.0, cd0=0.03, ld_cruise=12.34, cm_alpha_per_rad=-1.2,
                               cn_beta_per_rad=0.1, cl_beta_per_rad=-0.1, cl_delta_a_per_rad=0.2,
                               cm_delta_e_per_rad=-1.0, cn_delta_r_per_rad=-0.05, x_np_m=0.4)
    (tmp_path / "aero.json").write_text(aero.model_dump_json())
    rows = {r["Symbol"]: r for r in aero_rows(aero)}
    card = stage_card(tmp_path, "aero.json")
    assert (card.stage, card.title, card.tone) == ("aero_cad", "Aerodynamics (VSPAERO)", "info")
    assert card.headline == f"Cruise L/D {rows['L/D']['Value']}"
    assert [v for v, _ in card.lines] == [f"{rows[s]['Quantity']} ({s})" for s in AERO_CARD_SYMBOLS]
    assert card.lines[-1][1] == f"{rows['X_np']['Value']} m aft of nose"


def test_cad_card_shows_the_presenters_rows(tmp_path):
    cad = CADArtifacts(oml_vsp3_path="a.vsp3", oml_step_path="a.step", assembly_step_path="b.step", x_cg_m=0.4,
                       static_margin=0.123, collision_count=0, as_built_mass_kg=2.5, ixx_kgm2=0.1, iyy_kgm2=0.2,
                       izz_kgm2=0.3, ixz_kgm2=0.0)
    (tmp_path / "cad.json").write_text(cad.model_dump_json())
    summary = dict(cad_rows(cad))
    card = stage_card(tmp_path, "cad.json")
    assert (card.stage, card.title, card.tone) == ("aero_cad", "3D model and kit", "info")
    assert card.headline == f"Static margin {summary['Static margin']}, as-built mass {summary['As-built mass']}"
    assert card.lines == tuple(cad_rows(cad))


def test_cad_card_with_a_kit_shows_the_kit_lines_named_by_fabrication_settings(tmp_path):
    sheets = tmp_path / "kit" / "sheets"
    sheets.mkdir(parents=True)
    for name in ("birch-ply-3-mm-1.dxf", "birch-ply-3-mm-2.dxf"):
        (sheets / name).write_text("")
    cad = CADArtifacts(oml_vsp3_path="a.vsp3", oml_step_path="a.step", assembly_step_path="b.step", x_cg_m=0.4,
                       static_margin=0.123, collision_count=0, as_built_mass_kg=2.5, ixx_kgm2=0.1, iyy_kgm2=0.2,
                       izz_kgm2=0.3, ixz_kgm2=0.0, kit_dir="kit", kit_mass_kg=1.5)
    settings = FabricationSettings()
    (tmp_path / "cad.json").write_text(cad.model_dump_json())
    (tmp_path / "fabrication.json").write_text(settings.model_dump_json())
    expected = cad_rows(CADArtifacts.model_validate({**cad.model_dump(), "kit_dir": str(tmp_path / "kit")}), settings)
    card = stage_card(tmp_path, "cad.json")
    assert card.lines == tuple(expected)
    kit_line = dict(card.lines)["Laser kit"]
    assert "2 sheets" in kit_line and "2 × Birch ply 3 mm" in kit_line  # the stock name came from fabrication.json


def test_a_failed_design_check_is_an_honest_failure_card(tmp_path):
    _write(tmp_path, "critic_log.json", [{"iteration": 0, "failed": ["Endurance"],
        "gates": [{"name": "Endurance", "passed": False, "status": "fail", "detail": "4.1 h < 6.0 h"},
                  {"name": "Stall", "passed": True, "status": "pass", "detail": ""}],
        "changes": ["wing_loading 80 -> 72 (rule: endurance short)"], "summary": "raise span"}])
    card = stage_card(tmp_path, "critic_log.json")
    assert (card.title, card.tone, card.headline) == ("Design check 1", "fail", "1 of 2 checks failed: Endurance")
    assert card.stage == "check"
    assert card.lines == (("Endurance", "fail: 4.1 h < 6.0 h"), ("Stall", "pass"))
    assert card.notes == ("wing_loading 80 -> 72 (rule: endurance short)", "raise span")


def test_a_check_with_failures_but_no_gate_list_never_says_1_of_0(tmp_path):
    _write(tmp_path, "critic_log.json", [{"iteration": 0, "failed": ["Endurance", "Stall"], "changes": [],
                                          "summary": ""}])
    card = stage_card(tmp_path, "critic_log.json")
    assert card.headline == "2 checks failed: Endurance, Stall"
    assert card.lines == ()


def test_a_single_failure_without_a_gate_list_reads_check_singular(tmp_path):
    _write(tmp_path, "critic_log.json", [{"iteration": 0, "failed": ["Endurance"], "gates": [], "changes": [],
                                          "summary": ""}])
    assert stage_card(tmp_path, "critic_log.json").headline == "1 check failed: Endurance"


def test_a_clean_design_check_is_an_ok_card_using_the_last_entry(tmp_path):
    gate = {"name": "Stall", "passed": True, "status": "pass", "detail": ""}
    _write(tmp_path, "critic_log.json", [
        {"iteration": 0, "failed": ["Stall"], "gates": [{**gate, "passed": False, "status": "fail"}],
         "changes": [], "summary": ""},
        {"iteration": 1, "failed": [], "gates": [gate], "changes": [], "summary": ""}])
    card = stage_card(tmp_path, "critic_log.json")
    assert (card.title, card.tone, card.headline) == ("Design check 2", "ok", "Every check passed")
    assert card.notes == ()


def test_a_flight_test_that_missed_every_attempt_is_a_failed_card_with_each_miss(tmp_path):
    report = {"passed": False, "thresholds": THRESHOLDS,
              "attempts": [_attempt(1.0, roll_overshoot=0.32), _attempt(0.7, pitch_settling_s=3.4),
                           _attempt(0.5, error="nominal: crashed on take-off")]}
    _write(tmp_path, "sitl_report.json", report)
    card = stage_card(tmp_path, "sitl_report.json")
    assert (card.stage, card.tone, card.headline) == ("flight", "fail", "Missed the limits on all 3 attempts")
    assert card.lines == (("Attempt 1", "rate gains ×1.000: missed roll overshoot 32% (limit < 20%)"),
                          ("Attempt 2", "rate gains ×0.700: missed pitch settling time 3.40 s (limit < 3.00 s)"),
                          ("Attempt 3", "rate gains ×0.500: did not fly (nominal: crashed on take-off)"))


def test_a_flight_test_that_passed_on_a_retune_says_which_attempt(tmp_path):
    report = {"passed": True, "thresholds": THRESHOLDS,
              "attempts": [_attempt(1.0, roll_overshoot=0.32), _attempt(0.7)]}
    _write(tmp_path, "sitl_report.json", report)
    card = stage_card(tmp_path, "sitl_report.json")
    assert (card.tone, card.headline) == ("ok", "Passed on attempt 2 of 2")
    assert card.lines[1] == ("Attempt 2", "rate gains ×0.700: passed")


def test_a_report_marked_passed_with_no_passing_attempt_says_so(tmp_path):
    _write(tmp_path, "sitl_report.json", {"passed": True, "thresholds": THRESHOLDS,
                                          "attempts": [_attempt(1.0, roll_overshoot=0.32)]})
    card = stage_card(tmp_path, "sitl_report.json")
    assert card.headline == "Report says passed, but no attempt passed"
    assert card.tone == "fail"


def test_a_single_missed_attempt_reads_its_only_attempt(tmp_path):
    _write(tmp_path, "sitl_report.json", {"passed": False, "thresholds": THRESHOLDS,
                                          "attempts": [_attempt(1.0, roll_overshoot=0.32)]})
    assert stage_card(tmp_path, "sitl_report.json").headline == "Missed the limits on its only attempt"


def test_a_flight_test_with_no_attempts_says_so(tmp_path):
    _write(tmp_path, "sitl_report.json", {"passed": False, "attempts": []})
    card = stage_card(tmp_path, "sitl_report.json")
    assert (card.tone, card.headline, card.lines) == ("fail", "No flight attempts were recorded", ())


def test_a_failed_attempt_with_nothing_over_a_limit_reads_missed_the_limits():
    report = {"thresholds": THRESHOLDS, "attempts": [_attempt(1.0, passed=False)]}
    assert sitl_attempt_lines(report) == [("Attempt 1", "rate gains ×1.000: missed the limits")]


def test_a_missing_axis_is_skipped_and_limits_fall_back_to_the_runtime_constants():
    attempt = _attempt(1.0, loss=16.5)
    attempt["roll"] = None
    assert sitl_attempt_lines({"attempts": [attempt]}) == [
        ("Attempt 1", "rate gains ×1.000: missed transition altitude loss 16.50 m (limit < 15.00 m)")]


def test_several_misses_join_in_the_stated_order():
    attempt = _attempt(1.0, roll_overshoot=0.3, pitch_settling_s=4.0, loss=20.0)
    (_, text), = sitl_attempt_lines({"thresholds": THRESHOLDS, "attempts": [attempt]})
    assert text == ("rate gains ×1.000: missed roll overshoot 30% (limit < 20%); "
                    "pitch settling time 4.00 s (limit < 3.00 s); transition altitude loss 20.00 m (limit < 15.00 m)")


def test_files_without_a_card_and_broken_files_give_none(tmp_path, caplog):
    for name in ("requirements.json", "viewer.html", "run_summary.json"):
        assert stage_card(tmp_path, name) is None
    (tmp_path / "sizing.json").write_text("{")
    with caplog.at_level(logging.WARNING):
        assert stage_card(tmp_path, "sizing.json") is None
    assert caplog.records


def test_a_missing_stage_file_gives_none(tmp_path):
    assert stage_card(tmp_path, "bom.json") is None


def test_hostile_text_in_a_gate_detail_comes_back_verbatim(tmp_path):
    hostile = "<img src=x onerror=1>"
    _write(tmp_path, "critic_log.json", [{"iteration": 0, "failed": ["X"], "changes": [], "summary": "",
        "gates": [{"name": "X", "passed": False, "status": "fail", "detail": hostile}]}])
    assert stage_card(tmp_path, "critic_log.json").lines == (("X", f"fail: {hostile}"),)


def test_to_json_has_the_documented_keys():
    card = StageCard(stage="size", title="Sizing", tone="info", headline="h", lines=(("a", "b"),), notes=("n",))
    assert card.to_json() == {"stage": "size", "title": "Sizing", "tone": "info", "headline": "h",
                              "lines": [{"label": "a", "value": "b"}], "notes": ["n"]}


def _entry(iteration: int, failed: list[str]) -> dict[str, Any]:
    gate = {"name": "Endurance", "passed": not failed, "status": "fail" if failed else "pass",
            "detail": "4.1 h < 6.0 h" if failed else ""}
    return {"iteration": iteration, "failed": failed, "gates": [gate], "changes": [], "summary": ""}


def test_every_critic_pass_gets_its_own_card(tmp_path):
    _write(tmp_path, "critic_log.json", [_entry(0, ["Endurance"]), _entry(1, [])])
    cards = critic_pass_cards(tmp_path)
    assert [c.title for c in cards] == ["Design check 1", "Design check 2"]
    assert [c.tone for c in cards] == ["fail", "ok"]
    assert stage_card(tmp_path, "critic_log.json") == cards[-1]


def test_critic_pass_cards_are_numbered_by_position_not_iteration(tmp_path):
    _write(tmp_path, "critic_log.json", [_entry(2, ["Endurance"]), _entry(2, [])])  # a repeated iteration number
    assert [c.title for c in critic_pass_cards(tmp_path)] == ["Design check 1", "Design check 2"]


def test_results_stage_cards_follow_the_pipeline_order(quick_run):
    _, _, run_dir = quick_run
    log = json.loads((run_dir / "critic_log.json").read_text())
    titles = [c.title for c in results_stage_cards(run_dir)]
    assert RESULT_STAGE_FILES == ("sizing.json", "bom.json", "aero.json", "cad.json")
    assert titles == ["Sizing", "Parts", *(f"Design check {i + 1}" for i in range(len(log))), "Parts cost"]


def test_results_stage_cards_put_the_flight_card_between_the_checks_and_the_cost(tmp_path):
    _write(tmp_path, "critic_log.json", [_entry(0, [])])
    _write(tmp_path, "sitl_report.json", {"passed": True, "attempts": [_attempt(1.0)]})
    assert [c.title for c in results_stage_cards(tmp_path)] == ["Design check 1", "Simulated flight test"]


def test_results_stage_cards_never_raise_on_an_empty_folder(tmp_path):
    assert results_stage_cards(tmp_path / "missing") == []


def test_a_non_object_critic_entry_is_skipped_with_a_warning(tmp_path, caplog):
    _write(tmp_path, "critic_log.json", [_entry(0, ["Endurance"]), "junk", _entry(1, [])])
    with caplog.at_level(logging.WARNING):
        cards = critic_pass_cards(tmp_path)
    assert [c.title for c in cards] == ["Design check 1", "Design check 3"]  # numbered by log position
    assert any("critic_log.json" in r.getMessage() for r in caplog.records)


def test_the_live_critic_card_still_shows_nothing_when_the_last_entry_is_bad(tmp_path):
    """L16: Phase 3's live card is None for a bad last entry; it must not fall back to the previous pass."""
    _write(tmp_path, "critic_log.json", [_entry(0, ["Endurance"]), "junk"])
    assert stage_card(tmp_path, "critic_log.json") is None
    assert len(critic_pass_cards(tmp_path)) == 1


def test_critic_pass_cards_of_a_missing_or_malformed_log_are_empty(tmp_path):
    assert critic_pass_cards(tmp_path) == []
    _write(tmp_path, "critic_log.json", {"not": "a list"})
    assert critic_pass_cards(tmp_path) == []


def test_a_malformed_critic_entry_drops_only_its_own_card(tmp_path, caplog):
    _write(tmp_path, "critic_log.json", [_entry(0, ["Endurance"]), {"iteration": 1, "failed": 5}, _entry(2, [])])
    with caplog.at_level(logging.WARNING):
        cards = critic_pass_cards(tmp_path)
    assert [c.title for c in cards] == ["Design check 1", "Design check 3"]
    assert any("critic_log.json" in r.getMessage() for r in caplog.records)
