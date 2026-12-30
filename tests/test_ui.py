"""Local web form: form parsing, result presenters, and a headless Streamlit smoke test."""

import json
import math
from functools import partial
from pathlib import Path
from typing import Any, Final, Optional

import pytest

from src import pipeline
from src.ui import presenters
from src.ui.session_keys import LAST_RUN_KEY
from src.ui.examples import EXAMPLE_MISSIONS
from src.agent.llm import StructuredLLM
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import FCSArtifacts, PlantCaseResult
from tests.reference_designs import G1_ELECTRIC_FW, REQ_FAILED
from tests.ui_helpers import quick as _quick
from tests.ui_helpers import shared_catalog

APP_PATH = Path(__file__).resolve().parents[1] / "src" / "ui" / "app.py"


def test_examples_are_valid_requirements() -> None:
    assert "G1 hand-launched fixed-wing (reference)" in EXAMPLE_MISSIONS
    assert all(req.mission_name for req in EXAMPLE_MISSIONS.values())


def _schema_limits(field: str) -> tuple[float, float]:
    from src.schemas.requirements import OperationalRequirements

    lo, hi = float("-inf"), float("inf")
    for rule in OperationalRequirements.model_fields[field].metadata:
        for attr in ("gt", "ge"):
            lo = getattr(rule, attr, None) if getattr(rule, attr, None) is not None else lo
        for attr in ("lt", "le"):
            hi = getattr(rule, attr, None) if getattr(rule, attr, None) is not None else hi
    return lo, hi


def test_form_bounds_sit_inside_the_schema_and_fit_every_preset() -> None:
    for fields in presenters.NUMBER_FIELDS.values():
        for name, lo, hi, _, _ in fields:
            s_lo, s_hi = _schema_limits(name)
            assert s_lo <= lo < hi <= s_hi, name
            for preset in EXAMPLE_MISSIONS.values():
                assert lo <= presenters.form_defaults(preset)[name] <= hi, (name, preset.mission_name)


def test_parse_form_accepts_valid_values() -> None:
    req, errors = presenters.parse_form(G1_ELECTRIC_FW.model_dump())
    assert errors == [] and req == G1_ELECTRIC_FW


def test_parse_form_maps_auto_group_to_none() -> None:
    req, _ = presenters.parse_form({**G1_ELECTRIC_FW.model_dump(), "group_constraint": "auto"})
    assert req is not None and req.group_constraint is None


def test_parse_form_reports_friendly_field_errors() -> None:
    req, errors = presenters.parse_form({**G1_ELECTRIC_FW.model_dump(), "payload_mass_kg": -1.0, "mission_name": ""})
    assert req is None
    assert any(e.startswith("Payload mass") for e in errors)
    assert any(e.startswith("Mission name") for e in errors)


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> pipeline.DesignRun:
    root = tmp_path_factory.mktemp("ui")
    return pipeline.run_design(G1_ELECTRIC_FW, outputs_root=root / "o", db_path=root / "c.db", with_aero_cad=False)


def test_sizing_summary_has_headline_numbers(run: pipeline.DesignRun) -> None:
    summary = dict(presenters.sizing_summary(run.sizing))
    assert summary["MTOW"] == f"{run.sizing.mtow_kg:.2f} kg"
    assert summary["Size class (US DoD group)"] == "Group 1"
    assert "Wingspan" in summary and "Cruise L/D" in summary


def test_phase_rows_cover_the_mission(run: pipeline.DesignRun) -> None:
    rows = presenters.phase_rows(run.sizing)
    assert [r["Phase"] for r in rows] == [p.name for p in run.sizing.phases]


def test_bom_rows_list_parts_and_total(run: pipeline.DesignRun) -> None:
    rows = presenters.bom_rows(run.bom)
    parts = [r["Part"] for r in rows]
    assert {"Cruise motor", "Cruise ESC", "Battery", "Payload"} <= set(parts)
    # the total is shown to the gram, like every row
    assert rows[-1]["Part"] == "Total" and rows[-1]["Mass (kg)"] == pytest.approx(run.bom.total_hardware_mass_kg,
                                                                                  abs=5e-4)


def test_fcs_rows_compare_against_srs_limits() -> None:
    fcs = FCSArtifacts(param_path="a", sitl_report_path="b", passed=False, roll_overshoot=0.05, pitch_overshoot=0.25,
                       roll_settling_s=1.5, pitch_settling_s=1.0, max_transition_altitude_loss_m=0.3)
    rows = {r["Check"]: r for r in presenters.fcs_rows(fcs)}
    assert rows["Roll overshoot (+15° step)"]["Pass"] == "yes" and rows["Roll overshoot (+15° step)"]["Result"] == "5%"
    assert rows["Pitch overshoot (+10° step)"]["Pass"] == "no"
    assert rows["Transition altitude loss"]["Result"] == "0.30 m"


def _fcs_with_cases(**updates: object) -> FCSArtifacts:
    cases = (PlantCaseResult(case="nominal", roll_overshoot=0.05, roll_settling_s=1.0, pitch_overshoot=0.04,
                             pitch_settling_s=0.9),
             PlantCaseResult(case="hot", roll_overshoot=0.12, roll_settling_s=1.4, pitch_overshoot=0.08,
                             pitch_settling_s=1.1),
             PlantCaseResult(case="ringing", roll_overshoot=0.25, roll_settling_s=1.0, pitch_overshoot=0.04,
                             pitch_settling_s=0.9),
             PlantCaseResult(case="sluggish", roll_overshoot=0.0, roll_settling_s=0.0, pitch_overshoot=0.0,
                             pitch_settling_s=0.0, error="SitlFlightError: stalled"))
    base: dict[str, object] = dict(param_path="a", sitl_report_path="b", passed=False, roll_overshoot=0.12,
                                   pitch_overshoot=0.08, roll_settling_s=1.4, pitch_settling_s=1.1,
                                   max_transition_altitude_loss_m=0.3, governing_case="sluggish",
                                   perturbation_cases=cases)
    return FCSArtifacts(**{**base, **updates})


def test_fcs_rows_name_the_governing_case_and_list_each_plant() -> None:
    rows = {r["Check"]: r for r in presenters.fcs_rows(_fcs_with_cases())}
    worst = rows["Worst case (of nominal, hot, ringing, sluggish)"]
    assert worst["Result"] == "sluggish" and worst["Pass"] == "no"
    assert rows["Plant: ringing"]["Pass"] == "no" and rows["Plant: ringing"]["Result"].startswith("roll 25%")
    assert rows["Plant: hot"]["Result"] == "roll 12% / 1.4 s, pitch 8% / 1.1 s"
    assert rows["Plant: hot"]["Pass"] == "yes"
    assert rows["Plant: sluggish"]["Result"] == "crashed: SitlFlightError: stalled"
    assert rows["Plant: sluggish"]["Pass"] == "no"
    assert rows["Roll overshoot, worst plant (+15° step)"]["Result"] == "12%"
    assert {"Roll settling time, worst plant", "Pitch overshoot, worst plant (+10° step)",
            "Pitch settling time, worst plant"} <= set(rows)
    old = FCSArtifacts(param_path="a", sitl_report_path="b", passed=True, roll_overshoot=0.05, pitch_overshoot=0.05,
                       roll_settling_s=1.0, pitch_settling_s=1.0, max_transition_altitude_loss_m=0.0)
    assert [r["Check"] for r in presenters.fcs_rows(old)] == [
        "Roll overshoot (+15° step)", "Roll settling time", "Pitch overshoot (+10° step)", "Pitch settling time",
        "Transition altitude loss", "Rate-gain scale / attempts"]


def test_downloadable_files_stay_inside_the_run_folder(run: pipeline.DesignRun) -> None:
    files = presenters.downloadable_files(run.out_dir)
    assert {f.name for f in files} >= {"requirements.json", "sizing.json", "bom.json"}
    assert all(f.resolve().parent == run.out_dir.resolve() for f in files)


def test_the_pdf_report_is_downloadable(tmp_path: Path) -> None:
    (tmp_path / "design_report.pdf").write_bytes(b"%PDF-1.4")
    assert [f.name for f in presenters.downloadable_files(tmp_path)] == ["design_report.pdf"]


def test_app_runs_a_sizing_only_design_headlessly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("ISR_FORGE_OUTPUTS", str(tmp_path / "outputs"))
    monkeypatch.setenv("ISR_FORGE_DB", str(tmp_path / "catalog.db"))
    # The ONE UI test on the real default g1 run, cold (its own catalogue, so no closure cached by another test): the
    # whole app from the form to the files. 300 s: g1's default closure (Task 13p: a ready kit in 2-3 passes, 146-232 s
    # at loads of 8-21 on 1-8 workers; its own target, 200 s, is test_g1_closure_time's) and the report. Every other
    # test that designs through the form shares one catalogue (`ui_helpers.shared_catalog`), so the closure of a
    # mission another test has closed is served from the closure's cache.
    at = AppTest.from_file(str(APP_PATH), default_timeout=300)
    at.run()
    assert not at.exception
    assert at.radio(key="run_depth").disabled == (not pipeline.aero_cad_available())
    _quick(at)  # the full depth exists only where OpenVSP does; keep this smoke test fast
    at.button(key="submit").click()
    at.run()
    assert not at.exception
    assert any(s.value.startswith("Works:") for s in at.success)
    assert any(c.value.startswith("Checks:") for c in at.caption)
    assert not at.metric  # the six tiles are gone
    assert any((tmp_path / "outputs").glob("*/bom.json"))
    assert any((tmp_path / "outputs").glob("*/design_report.md"))
    assert at.text_area(key="prompt").disabled  # no API key: description input is off, the form still works


def test_app_designs_from_a_description_when_claude_is_configured(tmp_path: Path,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    from streamlit.testing.v1 import AppTest

    from src.ui import agent_service
    from tests.agent_fakes import SRS_PROMPT, ScriptedLLM

    monkeypatch.setattr(agent_service, "llm_problem", lambda: None)
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM())
    monkeypatch.setenv("ISR_FORGE_OUTPUTS", str(tmp_path / "outputs"))
    monkeypatch.setenv("ISR_FORGE_DB", str(shared_catalog()))
    # a whole design run: about 160 s alone, more beside other work
    at = AppTest.from_file(str(APP_PATH), default_timeout=600)
    at.run()
    _quick(at)
    at.text_area(key="prompt").set_value(SRS_PROMPT)
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    assert any(s.value.startswith(("Works:", "Does not pass", "ISR-Forge found no"))
               for s in [*at.success, *at.error, *at.warning])
    assert any(e.label.startswith("Assumptions") for e in at.expander)
    assert not any(t.key == "llm_model" for t in at.text_input)  # the model is set only in .env


def _llm_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> object:
    from streamlit.testing.v1 import AppTest

    from src.ui import agent_service

    monkeypatch.setattr(agent_service, "llm_problem", lambda: None)
    monkeypatch.setenv("ISR_FORGE_OUTPUTS", str(tmp_path / "outputs"))
    monkeypatch.setenv("ISR_FORGE_DB", str(shared_catalog()))
    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    at.run()
    return at


def test_a_blank_description_is_rejected_without_running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _llm_app(tmp_path, monkeypatch)
    at.text_area(key="prompt").set_value("   ")
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    assert any("Describe the mission first" in e.value for e in at.error)
    assert not (tmp_path / "outputs").exists()


def test_an_unexpected_failure_shows_a_generic_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import agent_service

    def boom(*args: object, **kwargs: object) -> None:
        raise OSError("read-only file system")

    at = _llm_app(tmp_path, monkeypatch)
    monkeypatch.setattr(agent_service, "run", boom)
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    assert any("failed unexpectedly" in e.value for e in at.error)


MASS_SPIRAL_GATE: Final[dict[str, Any]] = {"name": "pipeline", "passed": False, "status": "fail",
                                           "detail": "sizing failed: spiral", "failure_kind": "mass_spiral",
                                           "stage": "sizing"}


def test_a_run_whose_final_sizing_failed_renders_without_design_tabs(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import agent_service

    view = agent_service.AgentRunView("not_converged", run_id="r1", out_dir=tmp_path, requirements=G1_ELECTRIC_FW,
                                      non_convergence="NON-CONVERGENCE: sizing: mass spiral", gates=(MASS_SPIRAL_GATE,))
    at = _llm_app(tmp_path, monkeypatch)
    monkeypatch.setattr(agent_service, "run", lambda *a, **k: view)
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    assert any(e.value.startswith("ISR-Forge found no") for e in at.error)
    assert not any("Sizing did not converge" in e.value for e in at.error)
    assert not at.metric


def test_read_report_is_confined_to_the_run_folder(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "design_report.md").write_text("# ok", encoding="utf-8")
    (tmp_path / "outside.md").write_text("secret")
    assert presenters.read_report(run_dir, run_dir / "design_report.md") == "# ok"
    assert presenters.read_report(run_dir, tmp_path / "outside.md") is None
    assert presenters.read_report(run_dir, run_dir / "missing.md") is None
    assert presenters.read_report(None, run_dir / "design_report.md") is None


def test_app_shows_the_clarification_question(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from streamlit.testing.v1 import AppTest

    from src.ui import agent_service
    from tests.agent_fakes import SRS_DRAFT, ScriptedLLM

    monkeypatch.setattr(agent_service, "llm_problem", lambda: None)
    monkeypatch.setattr(agent_service, "make_llm",
                        lambda: ScriptedLLM(draft=SRS_DRAFT.model_copy(update={"payload_mass": None})))
    monkeypatch.setenv("ISR_FORGE_OUTPUTS", str(tmp_path / "outputs"))
    monkeypatch.setenv("ISR_FORGE_DB", str(shared_catalog()))
    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    at.run()
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    assert any("payload mass" in i.value for i in at.info)


def test_app_shows_validation_errors_instead_of_running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("ISR_FORGE_OUTPUTS", str(tmp_path / "outputs"))
    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    at.run()
    at.text_input(key="mission_name").set_value("")
    at.button(key="submit").click()
    at.run()
    assert not at.exception
    assert any("Mission name" in e.value for e in at.error)
    assert not (tmp_path / "outputs").exists()


def test_assumptions_panel_shows_defaults_and_applies_to_description_runs(tmp_path: Path,
                                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from tests.agent_fakes import SRS_CLOSING_DRAFT, SRS_CLOSING_PROMPT, ScriptedLLM

    from src.agent import nodes
    from src.tools.sizing.errors import SizingDivergenceError
    from src.ui import agent_service

    # Review 13p-b, I3: this test is about the panel's values reaching the run, which sizing receives as the
    # assumptions of its closure; the closure itself (a 24 kg hybrid's, 207-299 s under load, shared with no other test
    # because the assumption changes its key) is not under test here. So the closure records what it was given and
    # stops the run, as a sizing that does not close would.
    received: list[float] = []

    def closure_seen(req, overrides, assumptions, *rest):  # noqa: ANN001, ANN002, ANN202
        received.append(assumptions.liion_power_cell_max_c_rate)
        raise SizingDivergenceError("stopped by the test once the assumptions were seen")

    monkeypatch.setattr(nodes, "size_as_built", closure_seen)
    monkeypatch.setattr(nodes, "unchanged_closes", lambda *a, **k: False)  # the report's check would size again
    monkeypatch.setattr(nodes, "explore_closure", lambda *a, **k: [])  # no closure search after the stopped run
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(draft=SRS_CLOSING_DRAFT))
    at = _llm_app(tmp_path, monkeypatch)
    _quick(at)
    assert at.number_input(key="assume_liion_power_cell_max_c_rate").value == 4.0
    at.number_input(key="assume_liion_power_cell_max_c_rate").set_value(3.0)
    at.text_area(key="prompt").set_value(SRS_CLOSING_PROMPT)
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    (saved,) = (tmp_path / "outputs").glob("*/assumptions.json")
    assert json.loads(saved.read_text())["liion_power_cell_max_c_rate"] == 3.0
    assert received and set(received) == {3.0}  # sizing was given the panel's value


def test_reset_restores_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _llm_app(tmp_path, monkeypatch)
    at.number_input(key="assume_pusher_efficiency_factor").set_value(0.85)
    at.run()
    at.button(key="reset_assumptions").click()
    at.run()
    assert at.number_input(key="assume_pusher_efficiency_factor").value == pytest.approx(0.95)


def test_assumptions_apply_to_the_structured_form_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import agent_service

    seen: list[object] = []

    def fake_run(*args: object, **kwargs: object) -> object:
        seen.append(kwargs.get("design_assumptions"))
        return agent_service.AgentRunView("error", message="stop")

    at = _llm_app(tmp_path, monkeypatch)
    monkeypatch.setattr(agent_service, "run", fake_run)
    at.number_input(key="assume_bsfc_kg_per_kwh").set_value(0.4)
    at.button(key="submit").click()
    at.run()
    assert not at.exception
    assert seen and seen[0].bsfc_kg_per_kwh == pytest.approx(0.4)


SELECT_FIELDS = ("airframe_topology", "airframe_layout", "launch_method", "propulsion_type", "group_constraint",
                 "wing_material", "payload_sensor_type", "battery_chemistry")  # Task 13p: the chemistry is a selectbox
NO_LLM_PROBLEM = "no LLM in this test"


HAND_ONLY_FIELDS = ("wing_material", "hand_launch_max_mtow_kg", "hand_launch_max_stall_speed_ms")


def _fill_form_widget(at: Any, key: str, value: object) -> None:
    if key in HAND_ONLY_FIELDS:  # greyed out unless hand-launched: a user cannot touch them, so neither can the test
        widget = at.selectbox(key=key) if key == "wing_material" else at.number_input(key=key)
        if widget.disabled:
            return
    if key == "payload_sensor_type" and at.selectbox(key=key).disabled:  # Custom only: a named model greys it out
        return
    if key in ("flight_controller", "payload_model"):  # these redraw (Jetson box) or refill (mass, power) others
        at.selectbox(key=key).set_value(value)
        at.run()
    elif key == "companion_computer":
        if at.session_state["flight_controller"] == "cube_orange_plus":
            box = at.checkbox(key="companion_computer_cube")
            box.check() if value else box.uncheck()
            at.run()
    elif isinstance(value, bool):
        box = at.checkbox(key=key)
        box.check() if value else box.uncheck()
    elif key in SELECT_FIELDS:
        at.selectbox(key=key).set_value(value)
    elif isinstance(value, str):
        at.text_input(key=key).set_value(value)
    else:
        at.number_input(key=key).set_value(value)


# The canned two-closing-option view's cards (`_two_closing_options_view`): Li-ion first, the hybrid second.
LIION_OPTION: Final[str] = "select_option_0"  # Li-ion power-cell ceiling
HYBRID_OPTION: Final[str] = "select_option_1"  # propulsion -> series hybrid (+ fuel reserve)
# REQ_FAILED's one closing option on the real explorer: since payload placement's final review I1 its Li-ion option no
# longer closes as built (no kit: sizing flies its parts' pod; tests/test_explorer.py), so the hybrid is the first card.
REQ_FAILED_HYBRID_OPTION: Final[str] = "select_option_0"


def _form_app_with(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, req: OperationalRequirements,
                   llm: Optional[StructuredLLM] = None) -> Any:
    """Fill the structured form from `req`, quick check, (optionally) a scripted LLM; submit and return the app."""
    from streamlit.testing.v1 import AppTest

    from src.agent import explorer, nodes
    from src.ui import agent_service

    # No wall-clock budget (as tests/test_explorer.py): under load the budget cut the hybrid option (kit-fix Step 1)
    monkeypatch.setattr(nodes, "explore_closure", partial(explorer.explore_closure, time_budget_s=math.inf))
    monkeypatch.setattr(agent_service, "llm_problem", lambda: None if llm is not None else NO_LLM_PROBLEM)
    monkeypatch.setattr(agent_service, "make_llm", lambda: llm)
    monkeypatch.setenv("ISR_FORGE_OUTPUTS", str(tmp_path / "outputs"))
    monkeypatch.setenv("ISR_FORGE_DB", str(shared_catalog()))
    at = AppTest.from_file(str(APP_PATH), default_timeout=300)
    at.run()
    _quick(at)
    # Payload model and avionics first: choosing a model refills mass/power; the stack decides the Jetson box key.
    first = ("payload_model", *presenters.HARDWARE_KEYS)
    values = sorted(presenters.form_defaults(req).items(), key=lambda kv: kv[0] not in first)
    for key, value in values:
        if key in presenters.FIELD_LABELS:
            _fill_form_widget(at, key, value)
    at.button(key="submit").click()
    at.run()
    assert not at.exception
    return at


def test_failed_design_offers_cards_and_a_linked_rerun(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, REQ_FAILED)
    assert any(b.key.startswith("select_option_") for b in at.button)
    assert any("kit-closed: checked with sizing + catalog and the kit closure" in c.value for c in at.caption)
    at.button(key="select_option_0").click()
    at.run()
    at.button(key="rerun").click()
    at.run()
    assert not at.exception
    summaries = sorted((tmp_path / "outputs").glob("*/run_summary.json"))
    assert json.loads(summaries[-1].read_text())["lineage"]["change_source"] == "option"
    assert len([b for b in at.button if b.key.startswith("open_run_")]) == 2
    assert at.session_state["pending_change"] is None


def test_reopening_a_run_loads_its_own_assumptions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    first = at.session_state[LAST_RUN_KEY].run_id
    at.number_input(key="assume_liion_power_cell_max_c_rate").set_value(3.0)
    at.button(key="submit").click()
    at.run()
    at.button(key=f"open_run_{first}").click()
    at.run()
    assert not at.exception
    assert at.session_state[LAST_RUN_KEY].design_assumptions.liion_power_cell_max_c_rate == 4.0
    assert at.number_input(key="assume_liion_power_cell_max_c_rate").value == 4.0  # Open loads the run's own


def test_open_fills_the_form_and_the_depth_controls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    first = at.session_state[LAST_RUN_KEY].run_id
    at.number_input(key="endurance_hours").set_value(1.0)
    at.button(key="submit").click()
    at.run()
    assert at.number_input(key="endurance_hours").value == 1.0
    at.button(key=f"open_run_{first}").click()
    at.run()
    assert not at.exception
    assert at.number_input(key="endurance_hours").value == 2.0
    assert at.radio(key="run_depth").value == "quick"
    assert any(c.value == "Inputs of run #1" for c in at.caption)


def test_a_finished_description_run_fills_the_form(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import agent_service
    from tests.reference_designs import G2_VTAIL_PUSHER_VTOL  # Task 13g: for the retired G1 V-tail

    view = agent_service.AgentRunView("converged", run_id="r1", out_dir=tmp_path,
                                      requirements=G2_VTAIL_PUSHER_VTOL)
    at = _llm_app(tmp_path, monkeypatch)
    depth_before = (at.radio(key="run_depth").value, at.checkbox(key="skip_flight").value)
    monkeypatch.setattr(agent_service, "run", lambda *a, **k: view)
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    assert at.selectbox(key="airframe_layout").value == G2_VTAIL_PUSHER_VTOL.airframe_layout
    assert at.text_input(key="mission_name").value == G2_VTAIL_PUSHER_VTOL.mission_name
    assert any(c.value == "Inputs of run #1" for c in at.caption)
    # a run that does not say its depth leaves the depth controls as they were
    assert (at.radio(key="run_depth").value, at.checkbox(key="skip_flight").value) == depth_before


def test_a_finished_run_keeps_its_status_label_and_the_caption_names_it(tmp_path: Path,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    assert at.session_state[LAST_RUN_KEY].run_stages is not None
    assert any(m.value.startswith("✓ Run #1: ") for m in at.markdown)
    assert any(c.value == "Inputs of run #1" for c in at.caption)
    at.number_input(key="endurance_hours").set_value(1.0)
    at.button(key="submit").click()
    at.run()
    assert any(m.value.startswith("✓ Run #2: ") for m in at.markdown)
    assert any(c.value == "Inputs of run #2" for c in at.caption)
    assert not any(c.value == "Inputs of run #1" for c in at.caption)


def test_a_run_never_changes_the_skip_flight_box(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _llm_app(tmp_path, monkeypatch)
    before = at.checkbox(key="skip_flight").value
    from src.ui import agent_service
    from tests.reference_designs import G1_ELECTRIC_FW as REQ

    view = agent_service.AgentRunView("converged", run_id="r1", out_dir=tmp_path, requirements=REQ,
                                      run_stages={"aero_cad": False, "sitl": False})
    monkeypatch.setattr(agent_service, "run", lambda *a, **k: view)
    at.button(key="submit_prompt").click()
    at.run()
    assert at.checkbox(key="skip_flight").value is before


def test_the_caption_says_edited_once_the_form_differs_from_the_run(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.number_input(key="endurance_hours").set_value(1.5)
    at.run()
    assert any(c.value == "Edited since run #1" for c in at.caption)
    assert not any(c.value == "Inputs of run #1" for c in at.caption)


def test_an_error_view_never_overwrites_the_form(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import agent_service

    at = _llm_app(tmp_path, monkeypatch)
    at.text_input(key="mission_name").set_value("My typed name")
    at.run()
    monkeypatch.setattr(agent_service, "run", lambda *a, **k: agent_service.AgentRunView("error", "boom"))
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    assert at.text_input(key="mission_name").value == "My typed name"
    assert not any(c.value.startswith("Inputs of run") for c in at.caption)


def test_converged_design_can_explore_improvements(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.agent.explorer import explore_improvement
    from src.ui import agent_service

    # search without a wall-clock budget: the assertions read searched results (a slow machine would cut it short)
    monkeypatch.setattr(agent_service, "explore_improvement", partial(explore_improvement, time_budget_s=math.inf))
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    run_id = at.session_state[LAST_RUN_KEY].run_id
    at.button(key="explore_alternatives").click()
    at.run()
    assert not at.exception
    assert any("kg" in m.value for m in at.markdown if "−" in m.value or "-" in m.value)
    explored = at.session_state["explored_options"][run_id]
    assert explored and any(o["closes"] for o in explored)
    assert any(m.value.startswith("**") and "MTOW \u2212 " in m.value and m.value.endswith(("kg", "group"))
               for m in at.markdown)  # a saving card, not the headline metric


def test_a_change_that_alters_nothing_shows_an_error_and_does_not_run(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, REQ_FAILED)
    at.button(key="select_option_0").click()
    at.run()
    view = at.session_state[LAST_RUN_KEY]
    widgets = [w for w in [*at.number_input, *at.selectbox, *at.checkbox] if (w.key or "").startswith("review_")]
    assert widgets
    for widget in widgets:  # put every proposed value back to the run's own value
        _, section, field = widget.key.split("_", 2)
        source = view.requirements if section == "requirements" else view.design_assumptions
        widget.set_value(getattr(source, field))
    at.button(key="rerun").click()
    at.run()
    assert not at.exception
    assert any("does not change anything" in e.value for e in at.error)
    assert len(list((tmp_path / "outputs").glob("*/run_summary.json"))) == 1


def test_cancel_clears_the_pending_change(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, REQ_FAILED)
    at.button(key="select_option_0").click()
    at.run()
    assert any(b.key == "rerun" for b in at.button)
    at.button(key="cancel_change").click()
    at.run()
    assert at.session_state["pending_change"] is None
    assert not any(b.key == "rerun" for b in at.button)


def test_improvement_savings_read_with_a_true_minus_and_gains_in_words() -> None:
    from src.ui.design_loop import saving_text

    assert saving_text(3.14) == "MTOW − 3.1 kg"
    assert saving_text(-0.12) == "0.1 kg heavier"


def test_every_improvement_option_shows_its_ranking_basis() -> None:  # Task 14 re-review minor 2
    from src.ui.design_loop import basis_suffix

    assert basis_suffix({"basis": "ranked on the model estimate; kit closure applied to the chosen option"}) == (
        " (ranked on the model estimate; kit closure applied to the chosen option)")
    assert basis_suffix({"basis": ""}) == "" and basis_suffix({}) == ""


def test_the_kit_closed_card_is_marked_and_drops_only() -> None:
    """Final review M2: every card said "sizing + catalog only (...kit closure applied to the chosen option)" and none
    said which one was kit-closed."""
    from src.ui.design_loop import CHECKED_NOTE, KIT_CLOSED_MARK, checked_text

    basis = "ranked on the model estimate; kit closure applied to the chosen option"
    chosen = checked_text({"basis": basis, "kit_closed": True})
    other = checked_text({"basis": basis, "kit_closed": False})
    assert chosen.startswith(KIT_CLOSED_MARK) and "only" not in chosen and basis in chosen
    assert other == f"{CHECKED_NOTE} ({basis})" and KIT_CLOSED_MARK not in other


def test_a_card_labels_each_saving_with_its_basis() -> None:  # K-59: no card mixes bases
    from src.ui.design_loop import savings_text

    assert savings_text({"mtow_saved_kg": 0.61}) == "model estimate: MTOW − 0.6 kg"
    assert (savings_text({"mtow_saved_kg": 0.61, "kit_closed_saved_kg": 0.31})
            == "model estimate: MTOW − 0.6 kg; kit-closed: MTOW − 0.3 kg")


def _rerun_seen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stages: Optional[dict[str, bool]],
                controls: tuple[bool, bool]) -> tuple[dict[str, object], Any, list[str]]:
    """Click Re-run on a parent stamped with `stages` while the page controls say `controls`; what rerun() got."""
    from dataclasses import replace

    from src.ui import agent_service

    at = _form_app_with(tmp_path, monkeypatch, REQ_FAILED)
    at.session_state[LAST_RUN_KEY] = replace(at.session_state[LAST_RUN_KEY], run_stages=stages)
    seen: dict[str, object] = {}
    review_captions: list[str] = []

    def fake_rerun(*args: object, **kwargs: object) -> object:
        seen.update(kwargs)
        return agent_service.AgentRunView("error", message="stop")  # never touches the toolchain

    monkeypatch.setattr(agent_service, "rerun", fake_rerun)
    at.button(key="select_option_0").click()
    at.run()
    at.session_state["with_aero_cad"], at.session_state["with_sitl"] = controls
    review_captions.extend(c.value for c in at.caption)  # the review panel as the designer sees it before Re-run
    at.button(key="rerun").click()
    at.run()
    assert not at.exception
    return seen, at, review_captions


@pytest.mark.parametrize("stages, controls", [
    ({"aero_cad": False, "sitl": False}, (True, True)),   # quick parent, page says full
    ({"aero_cad": True, "sitl": True}, (False, False)),   # full parent, page says quick
    ({"aero_cad": True, "sitl": False}, (True, True)),    # full-without-flight parent, page says full
])
def test_rerun_uses_the_parents_depth_not_the_controls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                       stages: dict[str, bool], controls: tuple[bool, bool]) -> None:
    from src.ui.design_loop import UNKNOWN_DEPTH_CAPTION

    seen, at, captions = _rerun_seen(tmp_path, monkeypatch, stages, controls)
    assert (seen["with_aero_cad"], seen["with_sitl"]) == (stages["aero_cad"], stages["sitl"])
    assert seen["fabrication"] == at.session_state[LAST_RUN_KEY].fabrication
    assert UNKNOWN_DEPTH_CAPTION not in captions


def test_a_run_with_no_recorded_depth_reruns_with_the_controls_and_says_so(tmp_path: Path,
                                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui.design_loop import UNKNOWN_DEPTH_CAPTION

    seen, _, captions = _rerun_seen(tmp_path, monkeypatch, None, (True, False))
    assert (seen["with_aero_cad"], seen["with_sitl"]) == (True, False)
    assert UNKNOWN_DEPTH_CAPTION in captions


def test_an_out_of_bounds_review_value_is_rejected_without_running(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    # On the canned options (review 13p-b, I3): which options the real explorer offers REQ_FAILED moves with the
    # models (its hybrid option no longer carries a fuel reserve); the rejection of a value out of bounds does not.
    at = _two_closing_options_app(tmp_path, monkeypatch)
    at.button(key=HYBRID_OPTION).click()
    at.run()
    at.number_input(key="review_assumptions_fuel_reserve_fraction").set_value(5.0)
    at.button(key="rerun").click()
    at.run()
    assert not at.exception
    assert any("fuel_reserve_fraction" in e.value for e in at.error)
    assert not list((tmp_path / "outputs").glob("*/run_summary.json"))  # nothing ran
    assert at.session_state["pending_change"] is not None  # the panel stays open to fix the value


def _two_closing_options_view(tmp_path: Path) -> Any:
    """A run whose explorer offered two canned closing options: Li-ion first, the hybrid second (so switching
    between options is exercised whatever the real explorer ranks)."""
    from src.schemas.changes import ChangeSet
    from src.ui import agent_service

    def option(lever: str, change: dict[str, object]) -> dict[str, object]:
        result = {"closes": True, "mtow_kg": 20.0, "dod_group": 2, "propulsion": "electric", "battery_mass_kg": 8.0,
                  "fuel_mass_kg": 0.0, "reason": ""}
        return {"lever": lever, "change": ChangeSet.model_validate(change).model_dump(), "result": result,
                "relative_change": 0.5, "closes": True, "mtow_saved_kg": None, "group_drop": False}

    options = (
        option("liion_power_cell_max_c_rate", {"label": "Li-ion", "requirements": {}, "knobs": {},
                                         "assumptions": {"liion_power_cell_max_c_rate": 5.0}}),
        option("propulsion", {"label": "hybrid", "requirements": {"propulsion_type": "series_hybrid"}, "knobs": {},
                              "assumptions": {"fuel_reserve_fraction": 0.15}}),
    )
    return agent_service.AgentRunView("not_converged", run_id="r1", out_dir=tmp_path, requirements=REQ_FAILED,
                                      explorer_mode="closure", options=options)


def _two_closing_options_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The app after the run of `_two_closing_options_view`."""
    from src.ui import agent_service

    view = _two_closing_options_view(tmp_path)
    at = _llm_app(tmp_path, monkeypatch)
    monkeypatch.setattr(agent_service, "run", lambda *a, **k: view)
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    return at


def test_selecting_another_option_reseeds_the_review_widgets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _two_closing_options_app(tmp_path, monkeypatch)
    at.button(key=HYBRID_OPTION).click()
    at.run()
    at.number_input(key="review_assumptions_fuel_reserve_fraction").set_value(0.3)
    at.run()
    at.button(key=HYBRID_OPTION).click()  # same option again, panel still open: the edit must not stick
    at.run()
    assert at.number_input(key="review_assumptions_fuel_reserve_fraction").value == pytest.approx(0.15)
    at.number_input(key="review_assumptions_fuel_reserve_fraction").set_value(0.3)
    at.run()
    at.button(key=LIION_OPTION).click()
    at.run()
    keys = {w.key for w in [*at.number_input, *at.selectbox] if (w.key or "").startswith("review_")}
    assert keys == {"review_assumptions_liion_power_cell_max_c_rate"}
    proposed = at.session_state["pending_change"][0].assumptions.liion_power_cell_max_c_rate
    assert at.number_input(key="review_assumptions_liion_power_cell_max_c_rate").value == proposed
    at.button(key="cancel_change").click()
    at.run()
    at.button(key=HYBRID_OPTION).click()
    at.run()
    assert at.number_input(key="review_assumptions_fuel_reserve_fraction").value == pytest.approx(0.15)


def test_options_explanation_and_non_closing_options_render_safely(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    from src.schemas.changes import ChangeSet
    from src.ui import agent_service

    def change(label: str, **req: object) -> dict[str, object]:
        return ChangeSet.model_validate({"label": label, "requirements": req, "assumptions": {},
                                         "knobs": {}}).model_dump()

    result = {"closes": True, "mtow_kg": 16.9, "dod_group": 2, "propulsion": "series_hybrid",
              "battery_mass_kg": 0.8, "fuel_mass_kg": 1.7, "reason": ""}
    options = (
        {"lever": "propulsion", "change": change("hybrid", propulsion_type="series_hybrid"), "result": result,
         "relative_change": 1.0, "closes": True, "mtow_saved_kg": None, "group_drop": False},
        {"lever": "endurance", "change": change("endurance", endurance_hours=0.5),
         "result": {**result, "closes": False, "reason": "mass spiral"}, "relative_change": 0.0, "closes": False,
         "mtow_saved_kg": None, "group_drop": False},
    )
    view = agent_service.AgentRunView("not_converged", run_id="r1", out_dir=tmp_path, requirements=REQ_FAILED,
                                      explorer_mode="closure", options=options,
                                      options_explanation="Try ![x](https://evil.example/a.png) or [this](http://x)")
    at = _llm_app(tmp_path, monkeypatch)
    monkeypatch.setattr(agent_service, "run", lambda *a, **k: view)
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    texts = [m.value for m in at.markdown]
    assert any("!\\[x\\]" in t for t in texts)
    assert not any("![x](" in t or "[this](" in t for t in texts)
    assert any("Endurance (h): tried down to 0.5 — mass spiral" in t for t in texts)


def test_chat_tests_a_what_if_and_hands_a_proposal_to_the_review_panel(tmp_path: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    from src.agent.agent_schemas import DesignerTurn
    from src.agent.design_chat import to_change_set
    from tests.agent_fakes import ScriptedLLM
    from tests.test_design_chat import _endurance

    turns = [DesignerTurn(message="3 h closes", what_ifs=[_endurance(3.0)], proposal=_endurance(3.0), done=True)]
    at = _form_app_with(tmp_path, monkeypatch, REQ_FAILED, llm=ScriptedLLM(designer_turns=turns))
    at.chat_input(key="design_chat").set_value("Keep electric?").run()
    assert not at.exception
    assert any("3 h closes" in m.markdown[0].value for m in at.chat_message if m.name == "assistant")
    assert any("Keep electric?" in m.markdown[0].value for m in at.chat_message if m.name == "user")
    assert any("1 LLM round" in c.value for c in at.caption)
    assert any("What-if" in d.value.columns for d in at.dataframe)  # the what-if table under the answer
    at.button(key="use_proposal_0").click()
    at.run()
    assert not at.exception
    assert at.session_state["pending_change"][1] == "chat"
    assert at.session_state["pending_change"][0] == to_change_set(_endurance(3.0))
    assert at.number_input(key="review_requirements_endurance_hours").value == pytest.approx(3.0)
    saved = json.loads(next((tmp_path / "outputs").glob("*/design_chat.json")).read_text())
    assert [m["role"] for m in saved["messages"]] == ["designer", "agent"]
    agent = saved["messages"][1]
    assert agent["rounds"] == 1 and agent["proposal"]["requirements"]["endurance_hours"] == 3.0
    what_if = agent["what_if_results"][0]
    assert what_if["error"] is None and what_if["result"]["reason"]  # the solver's verdict, saved verbatim
    assert what_if["change"]["requirements"]["endurance_hours"] == 3.0


def test_chat_is_disabled_without_a_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, REQ_FAILED, llm=None)
    assert not [c for c in at.chat_input if c.key == "design_chat"] or at.chat_input(key="design_chat").disabled
    assert any("design chat needs an LLM" in c.value for c in at.caption)
    assert any(b.key.startswith("select_option_") for b in at.button)  # option cards still work


def test_the_no_llm_note_shows_once_and_the_chat_points_to_it(tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, REQ_FAILED, llm=None)
    assert sum(NO_LLM_PROBLEM in e.value for e in [*at.caption, *at.info]) == 1
    assert any(c.value == "The design chat needs an LLM (see Describe it in words)" for c in at.caption)


def test_chat_llm_error_shows_a_short_error_and_keeps_the_history(tmp_path: Path,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    from src.agent.agent_schemas import DesignerTurn
    from tests.agent_fakes import ScriptedLLM

    turns = [DesignerTurn(message="Ask me about [x](http://evil.example) margins", what_ifs=[], proposal=None,
                          done=True)]
    llm = ScriptedLLM(designer_turns=turns)
    at = _form_app_with(tmp_path, monkeypatch, REQ_FAILED, llm=llm)
    at.chat_input(key="design_chat").set_value("Hello").run()
    assistant = [m.markdown[0].value for m in at.chat_message if m.name == "assistant"]
    assert assistant and "\\[x\\]" in assistant[0] and "[x](" not in assistant[0]
    assert not [b for b in at.button if b.key.startswith("use_proposal_")]  # no proposal, no button
    llm.fail_on = (DesignerTurn,)
    at.chat_input(key="design_chat").set_value("Again").run()
    assert not at.exception
    assert any("scripted failure" in e.value for e in at.error)
    assert len([m for m in at.chat_message if m.name == "assistant"]) == 1
    assert any(b.key.startswith("select_option_") for b in at.button)


# ------------------------------------------------------ final review fixes ---
def _change_json(label: str, **req: object) -> dict[str, object]:
    from src.schemas.changes import ChangeSet

    return ChangeSet.model_validate({"label": label, "requirements": req, "assumptions": {}, "knobs": {}}).model_dump()


def _show(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, view: Any) -> Any:
    """Render `view` as the result of a description run (no solver, no LLM call)."""
    from src.ui import agent_service

    at = _llm_app(tmp_path, monkeypatch)
    monkeypatch.setattr(agent_service, "run", lambda *a, **k: view)
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    return at


def test_what_if_rows_are_plain_text_at_solver_precision_with_the_floor_note() -> None:  # findings 2, 3, 9
    from src.agent.design_chat import ChatMessage, WhatIfResult
    from src.agent.evaluator import Evaluation
    from src.schemas.changes import ChangeSet
    from src.ui import agent_service, chat_panel

    change = ChangeSet.model_validate({"label": "Try [x] *bold*", "requirements": {}, "assumptions": {}, "knobs": {}})
    result = Evaluation(True, 16.623456789, 2, "series_hybrid", 0.8, 3.4, "", reserve_floor_applied=0.12)
    message = ChatMessage(role="agent", text="x", what_ifs=(WhatIfResult(change, result, "bad \\ value [y]"),))
    view = agent_service.AgentRunView("not_converged", run_id="r1", requirements=REQ_FAILED)
    (row,) = chat_panel._what_if_rows(message, view)
    assert row["What-if"] == "Try [x] *bold*" and row["Change"] == "Try [x] *bold*"
    assert row["MTOW (kg)"] == "16.62"
    assert row["Note"].startswith("bad \\ value [y]")
    assert "sized with the 15 % reserve floor (requested 12 %)" in row["Note"]


def test_option_outcome_uses_solver_precision_and_names_the_reserve_floor() -> None:  # findings 2, 3
    from src.ui.design_loop import _outcome_text

    text = _outcome_text({"mtow_kg": 16.623456789, "dod_group": 2, "battery_mass_kg": 0.8,
                          "fuel_mass_kg": 3.4567891, "reserve_floor_applied": 0.1})
    assert "MTOW 16.62 kg" in text and "fuel 3.46 kg" in text
    assert "sized with the 15 % reserve floor (requested 10 %)" in text


def test_no_closing_option_gets_an_honest_heading(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # 7
    from src.ui import agent_service

    result = {"closes": False, "mtow_kg": 40.0, "dod_group": 2, "propulsion": "electric", "battery_mass_kg": 20.0,
              "fuel_mass_kg": 0.0, "reason": "mass spiral"}
    options = ({"lever": "endurance", "change": _change_json("endurance", endurance_hours=0.5), "result": result,
                "relative_change": 0.0, "closes": False, "mtow_saved_kg": None, "group_drop": False},)
    view = agent_service.AgentRunView("not_converged", run_id="r1", out_dir=tmp_path, requirements=REQ_FAILED,
                                      explorer_mode="closure", options=options)
    headings = [s.value for s in _show(tmp_path, monkeypatch, view).subheader]
    assert "No single change closes the design (checked with sizing + catalog)" in headings
    assert "Options that would close the design" not in headings


def test_airframe_chat_opens_with_the_failed_gates_and_the_knobs(tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:  # 1, 8
    from src.ui import agent_service

    gates = ({"name": "static_margin", "passed": False, "detail": "SM 3 % below the 5 % minimum"},
             {"name": "lift_to_drag", "passed": True, "detail": "L/D fine"})
    note = "Sizing + catalog close unchanged; the failure is in static_margin"
    view = agent_service.AgentRunView("not_converged", run_id="r1", out_dir=tmp_path, requirements=G1_ELECTRIC_FW,
                                      explorer_mode="airframe", gates=gates, explorer_note=note)
    at = _show(tmp_path, monkeypatch, view)
    first = next(m for m in at.chat_message if m.name == "assistant").markdown[0].value
    assert "static_margin" in first and "SM 3 % below the 5 % minimum" in first and "L/D fine" not in first
    assert "Aspect ratio (4–25)" in first and "Fuselage length factor (0.6–2.5)" in first
    assert any(note in i.value for i in at.info)
    assert not (tmp_path / "design_chat.json").exists()  # the opening is not an LLM turn and is not saved


# ------------------------------------------------------------ 3D viewer tab ---
def _viewer_view(run: pipeline.DesignRun, out_dir: Optional[Path]) -> Any:
    from src.ui import agent_service

    return agent_service.AgentRunView("converged", run_id="r1", out_dir=out_dir, requirements=G1_ELECTRIC_FW,
                                      sizing=run.sizing)


def test_3d_tab_offers_the_viewer_download_when_the_file_exists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                run: pipeline.DesignRun) -> None:
    (tmp_path / "viewer.html").write_text("<html><body>viewer</body></html>", encoding="utf-8")
    at = _show(tmp_path, monkeypatch, _viewer_view(run, tmp_path))
    assert any(b.label == "Download viewer.html" for b in at.get("download_button"))
    labels = [t.label for t in at.tabs]
    labels = labels[labels.index("Sizing"):]  # the start tabs and the Advanced tabs come first
    assert labels[:5] == ["Sizing", "Components", "Aero & CAD", "3D", "Flight test"]
    assert not any("3D viewer" in i.value for i in at.info)


def test_3d_tab_explains_when_there_is_no_output_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        run: pipeline.DesignRun) -> None:
    at = _show(tmp_path, monkeypatch, _viewer_view(run, None))
    assert any("3D viewer" in i.value for i in at.info)
    assert not any(b.label == "Download viewer.html" for b in at.get("download_button"))


def test_3d_tab_explains_when_the_run_folder_has_no_viewer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                           run: pipeline.DesignRun) -> None:
    at = _show(tmp_path, monkeypatch, _viewer_view(run, tmp_path))
    assert any("3D viewer" in i.value and "Docker" in i.value for i in at.info)
    assert not any(b.label == "Download viewer.html" for b in at.get("download_button"))


def test_render_viewer_embeds_the_page_at_the_fixed_height(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                           run: pipeline.DesignRun) -> None:
    from src.ui import viewer_panel

    (tmp_path / "viewer.html").write_text("<html>PAGE</html>", encoding="utf-8")
    calls: list[tuple[str, int]] = []
    monkeypatch.setattr(viewer_panel.components, "html", lambda html, height: calls.append((html, height)))
    viewer_panel.render_viewer(_viewer_view(run, tmp_path))
    assert calls == [("<html>PAGE</html>", viewer_panel.VIEWER_HEIGHT_PX)]
    assert viewer_panel.VIEWER_HEIGHT_PX == 640


def test_render_viewer_sends_the_page_once_and_the_download_lazily(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                   run: pipeline.DesignRun) -> None:
    from src.ui import viewer_panel

    (tmp_path / "viewer.html").write_text("<html>PAGE</html>", encoding="utf-8")
    pages: list[str] = []
    downloads: list[object] = []
    monkeypatch.setattr(viewer_panel.components, "html", lambda html, height: pages.append(html))
    monkeypatch.setattr(viewer_panel.st, "download_button", lambda label, data, **_kw: downloads.append(data))
    viewer_panel.render_viewer(_viewer_view(run, tmp_path))
    assert pages == ["<html>PAGE</html>"]
    (data,) = downloads
    assert callable(data) and data() == b"<html>PAGE</html>"  # read only when the user downloads


def test_render_viewer_reads_an_unchanged_page_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                    run: pipeline.DesignRun) -> None:
    from src.ui import viewer_panel

    viewer_panel.read_viewer_page.clear()
    page = tmp_path / "viewer.html"
    page.write_text("<html>PAGE</html>", encoding="utf-8")
    monkeypatch.setattr(viewer_panel.components, "html", lambda html, height: None)
    reads: list[str] = []
    real = viewer_panel.Path.read_text
    monkeypatch.setattr(viewer_panel.Path, "read_text", lambda self, **kw: reads.append(str(self)) or real(self, **kw))
    for _ in range(3):
        viewer_panel.render_viewer(_viewer_view(run, tmp_path))
    assert len(reads) == 1


def test_render_viewer_warns_when_the_page_is_not_valid_utf8(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                              run: pipeline.DesignRun) -> None:
    from src.ui import viewer_panel

    (tmp_path / "viewer.html").write_bytes(b"\xff\xfe\x00bad")
    warnings: list[str] = []
    monkeypatch.setattr(viewer_panel.st, "warning", warnings.append)
    viewer_panel.render_viewer(_viewer_view(run, tmp_path))
    assert len(warnings) == 1 and "could not be read" in warnings[0]


# ------------------------------------------------------------------ avionics ---
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402


def _avionics_req(**update: object) -> OperationalRequirements:
    return OperationalRequirements(**{**G1_ELECTRIC_FW.model_dump(), **update})


def test_avionics_inputs_start_from_the_first_example(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _llm_app(tmp_path, monkeypatch)
    first = next(iter(EXAMPLE_MISSIONS.values()))
    assert at.selectbox(key="flight_controller").value == first.flight_controller
    box = at.checkbox(key="companion_computer_cube")
    assert box.value is first.companion_computer and not box.disabled
    assert at.session_state["companion_computer"] is first.companion_computer


def test_jetson_checkbox_greys_out_live_under_ark(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _llm_app(tmp_path, monkeypatch)
    at.checkbox(key="companion_computer_cube").uncheck()
    at.run()
    at.selectbox(key="flight_controller").set_value("ark_jetson_pab")
    at.run()
    shown = at.checkbox(key="companion_computer_ark")
    assert shown.disabled and shown.value is True
    at.selectbox(key="flight_controller").set_value("cube_orange_plus")
    at.run()
    assert at.checkbox(key="companion_computer_cube").value is False  # the earlier Cube choice survives
    assert not at.checkbox(key="companion_computer_cube").disabled


def test_preset_loads_the_examples_own_avionics(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _llm_app(tmp_path, monkeypatch)
    at.checkbox(key="companion_computer_cube").check()
    at.run()
    at.checkbox(key="airspeed_sensor_fitted").set_value(False)
    at.run()
    name = list(EXAMPLE_MISSIONS)[1]
    example = EXAMPLE_MISSIONS[name]
    at.selectbox(key="preset").set_value(name)
    at.run()
    assert at.session_state["companion_computer"] is False
    assert at.checkbox(key="companion_computer_cube").value is False
    assert at.selectbox(key="flight_controller").value == example.flight_controller
    assert at.checkbox(key="airspeed_sensor_fitted").value is example.airspeed_sensor_fitted
    assert at.session_state["inputs_of_run"] is None


def test_preset_after_the_ark_stack_loads_the_examples_cube_avionics(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    at = _llm_app(tmp_path, monkeypatch)
    at.selectbox(key="flight_controller").set_value("ark_jetson_pab")
    at.run()
    name = list(EXAMPLE_MISSIONS)[1]
    at.selectbox(key="preset").set_value(name)
    at.run()
    example = EXAMPLE_MISSIONS[name]
    assert at.selectbox(key="flight_controller").value == example.flight_controller
    assert at.checkbox(key="companion_computer_cube").value is example.companion_computer
    assert not at.checkbox(key="companion_computer_cube").disabled


def test_avionics_group_in_assumptions_panel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _llm_app(tmp_path, monkeypatch)
    assert at.number_input(key="assume_jetson_power_w").value == pytest.approx(25.0)
    assert at.number_input(key="assume_ark_pab_stack_mass_kg").value == pytest.approx(0.166)


def test_avionics_summary_texts() -> None:
    summary = presenters.avionics_summary
    assert summary(_avionics_req(companion_computer=True), DEFAULT_ASSUMPTIONS) == \
        "Cube Orange+ · Jetson Orin NX companion (25 W, 0.2 kg)"
    assert summary(_avionics_req(), DEFAULT_ASSUMPTIONS) == "Cube Orange+ · no Jetson"
    assert summary(_avionics_req(flight_controller="ark_jetson_pab"), DEFAULT_ASSUMPTIONS) == \
        "ARK Jetson PAB + Orin NX 16 GB (25 W, 0.166 kg)"


def test_report_requirements_list_avionics() -> None:
    from src.agent import report
    rows = dict(report.requirement_rows(_avionics_req(flight_controller="ark_jetson_pab")))
    assert rows["Flight controller"] == "ARK Jetson PAB (Orin NX 16 GB)"
    assert rows["Jetson companion computer"] == "built into the ARK stack"


def test_avionics_column_caption(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _llm_app(tmp_path, monkeypatch)
    assert any(c.value == "A description sets its own avionics." for c in at.caption)


def test_assumptions_panel_has_no_efficiency_rows() -> None:
    from src.schemas.assumptions import DesignAssumptions
    from src.ui import assumptions_panel

    # The propeller, motor and ESC efficiencies come from the matched hardware, not from assumptions.
    panel_fields = {field for fields in assumptions_panel.GROUPS.values() for field, _ in fields}
    assert {f for f in panel_fields if "efficiency" in f} == {"pusher_efficiency_factor"}
    assert {f for f in DesignAssumptions.model_fields if "efficiency" in f} == {"pusher_efficiency_factor"}
    assert not any("efficiency" in label.lower() and "pusher" not in label.lower()
                   for fields in assumptions_panel.GROUPS.values() for _, label in fields)


# ------------------------------------------------- the summary at the top ---
def test_a_converged_run_opens_with_the_verdict_and_the_asked_got_table(tmp_path: Path,
                                                                        monkeypatch: pytest.MonkeyPatch,
                                                                        run: pipeline.DesignRun) -> None:
    from dataclasses import replace

    view = replace(_viewer_view(run, tmp_path), bom=run.bom)
    at = _show(tmp_path, monkeypatch, view)
    # Streamlit moves the sentence's leading emoji into the alert's icon
    assert any(s.value.startswith("Works:") and s.icon == "✅" for s in at.success)
    # a static table, so every row shows without an inner scrollbar and long cells wrap (spec Step 1 mockup)
    assert any(list(t.value.columns) == ["Row", "Asked", "Got"] and "Parts cost" in set(t.value["Row"])
               for t in at.table)
    assert not any("Got" in d.value.columns for d in at.dataframe)
    assert any(c.value.startswith("Checks: ") for c in at.caption)
    assert any(c.value == "Run #1 · `r1`" for c in at.caption)
    assert not at.metric


def test_a_refused_run_shows_the_sentence_fixes_and_technical_detail(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    view = replace(_two_closing_options_view(tmp_path), gates=(MASS_SPIRAL_GATE,),
                   non_convergence="NON-CONVERGENCE: sizing failed: spiral")
    at = _show(tmp_path, monkeypatch, view)
    assert any(e.value.startswith("ISR-Forge found no battery-electric quadplane") for e in at.error)
    assert any(m.value.startswith("Closest fixes:\n- ") for m in at.markdown)
    assert any(e.label == "Technical detail" for e in at.expander)
    assert not any(w.value.startswith("NON-CONVERGENCE") for w in at.warning)


def test_an_auto_to_hybrid_run_shows_the_chosen_marker_and_its_reason(tmp_path: Path,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    from src.tools.sizing.mission_solver import size_aircraft
    from src.ui import agent_service
    from tests.reference_designs import G2_ELECTRIC_VTOL

    req = G2_ELECTRIC_VTOL.model_copy(update={"propulsion_type": "auto", "endurance_hours": 8.0})
    view = agent_service.AgentRunView("converged", run_id="h1", out_dir=tmp_path, requirements=req,
                                      sizing=size_aircraft(req))
    at = _show(tmp_path, monkeypatch, view)
    got = [row["Got"] for t in at.table if "Got" in t.value.columns for _, row in t.value.iterrows()]
    assert any("series hybrid (petrol generator) · chosen: " in cell for cell in got)


# ------------------------------------------------------ review fixes (round 1) ---
def test_a_clarification_shows_the_needs_information_verdict(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import agent_service

    view = agent_service.AgentRunView(agent_service.STATUS_CLARIFY, "What is the payload mass? [x](http://e.com)")
    at = _show(tmp_path, monkeypatch, view)
    (info,) = [i for i in at.info if i.value.startswith("Needs more information:")]
    assert "\\[x\\]" in info.value  # defanged once, by the verdict
    assert not at.error and not any("Clarification needed" in i.value for i in at.info)


def test_an_error_run_shows_the_error_verdict(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import agent_service

    view = agent_service.AgentRunView(agent_service.STATUS_ERROR, "parser unavailable")
    at = _show(tmp_path, monkeypatch, view)
    assert any(e.value == "parser unavailable" and e.icon == "❌" for e in at.error)


def test_a_converged_view_without_a_sizing_does_not_say_no_change_closes_it(tmp_path: Path,
                                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import agent_service

    view = agent_service.AgentRunView("converged", run_id="r1", out_dir=tmp_path, requirements=G1_ELECTRIC_FW)
    at = _show(tmp_path, monkeypatch, view)
    assert not any("No single change closes it" in m.value for m in at.markdown)


def test_a_refusal_without_closing_options_says_no_change_closes_it(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import agent_service

    view = agent_service.AgentRunView("not_converged", run_id="r1", out_dir=tmp_path, requirements=REQ_FAILED,
                                      gates=(MASS_SPIRAL_GATE,))
    at = _show(tmp_path, monkeypatch, view)
    assert any(m.value == "No single change closes it" for m in at.markdown)


def test_technical_detail_lists_a_failed_gates_detail_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    view = replace(_two_closing_options_view(tmp_path), gates=(MASS_SPIRAL_GATE,),
                   non_convergence="NON-CONVERGENCE: the design did not pass every critic gate: "
                                   "sizing failed: spiral", validation_errors=("sizing failed: spiral",))
    at = _show(tmp_path, monkeypatch, view)
    detail = " ".join(m.value for m in at.markdown if "NON-CONVERGENCE" in m.value)
    assert detail.count("sizing failed: spiral") == 1


def test_a_failed_gates_detail_missing_from_the_validation_errors_still_shows(tmp_path: Path,
                                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    view = replace(_two_closing_options_view(tmp_path), gates=(MASS_SPIRAL_GATE,),
                   non_convergence="NON-CONVERGENCE: the design did not pass every critic gate: other",
                   validation_errors=("other",))
    at = _show(tmp_path, monkeypatch, view)
    detail = " ".join(m.value for m in at.markdown if "NON-CONVERGENCE" in m.value)
    assert detail.index("NON-CONVERGENCE") < detail.index("sizing failed: spiral")


def test_a_run_shows_step_labels_and_ends_with_the_run_number_verdict_and_time(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    from src.ui import agent_service

    view = replace(_two_closing_options_view(tmp_path), status="converged", non_convergence=None, gates=())

    def fake_run(*args: Any, progress: Any, **kwargs: Any) -> Any:
        progress("run_sizing (iteration 0, overrides none)")
        return view

    at = _llm_app(tmp_path, monkeypatch)
    monkeypatch.setattr(agent_service, "run", fake_run)
    at.button(key="submit_prompt").click()
    at.run()
    assert not at.exception
    label = next(m.value for m in at.markdown if m.value.startswith("✓ Run #1: "))
    assert label.startswith("✓ Run #1: ") and label.rsplit(" · ", 1)[1].count(":") == 1


def test_a_flight_failed_runs_gate_detail_shows_even_when_it_is_a_validation_error(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    view = replace(_two_closing_options_view(tmp_path), status="converged_sitl_failed", non_convergence=None,
                   gates=(MASS_SPIRAL_GATE,), validation_errors=("sizing failed: spiral",))
    at = _show(tmp_path, monkeypatch, view)
    assert any("sizing failed: spiral" in m.value for m in at.markdown)


def test_an_unknown_gates_detail_is_defanged_in_the_bullets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                            run: pipeline.DesignRun) -> None:
    from dataclasses import replace

    gate = {"name": "mystery", "passed": False, "status": "fail", "detail": "see [x](http://e.com)"}
    view = replace(_viewer_view(run, tmp_path), status="not_converged", gates=(gate,))
    at = _show(tmp_path, monkeypatch, view)
    assert any("\\[x\\]" in m.value for m in at.markdown) and not any("[x](" in m.value for m in at.markdown)


# ------------------------------------------------------ tooltips and unchecked options (Task 9) ---
def test_every_number_field_and_select_has_help() -> None:
    from src.ui.field_help import FIELD_HELP, SELECT_FIELDS

    keys = {key for fields in presenters.NUMBER_FIELDS.values() for key, *_ in fields} | set(SELECT_FIELDS)
    assert {k for k in keys if not FIELD_HELP.get(k, "").strip()} == set()
    assert presenters.FIELD_LABELS["isa_temperature_offset_c"] == "Day temperature vs standard (°C)"
    assert "15 °C at sea level" in FIELD_HELP["isa_temperature_offset_c"]


def test_the_drawn_inputs_carry_their_help(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui.field_help import FIELD_HELP

    at = _llm_app(tmp_path, monkeypatch)
    assert at.number_input(key="endurance_hours").help == FIELD_HELP["endurance_hours"]
    assert at.selectbox(key="propulsion_type").help == FIELD_HELP["propulsion_type"]


def test_an_option_the_explorer_never_evaluated_reads_not_checked(tmp_path: Path,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    from src.agent.explorer import TIME_BUDGET_REASON
    from src.ui import agent_service
    from src.ui.design_loop import NOT_CHECKED_TEXT

    result = {"closes": False, "mtow_kg": None, "dod_group": None, "reason": TIME_BUDGET_REASON}
    options = ({"lever": "endurance", "change": _change_json("endurance", endurance_hours=5.0), "result": result,
                "relative_change": 0.0, "closes": False, "mtow_saved_kg": None, "group_drop": False},)
    view = agent_service.AgentRunView("not_converged", run_id="r1", out_dir=tmp_path, requirements=REQ_FAILED,
                                      explorer_mode="closure", options=options)
    texts = [m.value for m in _show(tmp_path, monkeypatch, view).markdown]
    assert any(NOT_CHECKED_TEXT in t and "tried" not in t for t in texts)
    assert not any(TIME_BUDGET_REASON in t for t in texts)


def test_tooltip_numbers_come_from_their_sources() -> None:
    from src.schemas.requirements import HAND_LAUNCH_DEFAULTS, OperationalRequirements
    from src.tools.sizing import topology
    from src.ui import field_help
    from src.units import LB_TO_KG

    help_ = field_help.FIELD_HELP
    for name, default in HAND_LAUNCH_DEFAULTS.items():
        assert f"{default:.2f}" in help_[name]
    for upper_kg in (topology.GROUP1_UPPER_KG, topology.GROUP2_UPPER_KG, topology.GROUP3_UPPER_KG):
        assert f"{upper_kg:g} kg" in help_["group_constraint"]
    assert f"{topology.GROUP1_UPPER_KG / LB_TO_KG:.0f} lb" in help_["group_constraint"]
    fields = OperationalRequirements.model_fields
    assert f"Default {fields['ground_antenna_height_m'].default:g} m" in help_["ground_antenna_height_m"]
    assert f"{fields['design_wind_ms'].default:g} means no wind" in help_["design_wind_ms"]
    assert f"{fields['takeoff_altitude_m'].default:g} = at sea level" in help_["takeoff_altitude_m"]
    assert f"{fields['isa_temperature_offset_c'].default:g} = standard day" in help_["isa_temperature_offset_c"]


def test_the_combat_radius_help_says_the_aircraft_flies_out_and_back() -> None:
    from src.ui.field_help import FIELD_HELP

    assert "out and back" in FIELD_HELP["combat_radius_km"]


def _cut_view(tmp_path: Path, requirements: Any, change: dict[str, object]) -> Any:
    from src.agent.explorer import TIME_BUDGET_REASON
    from src.ui import agent_service

    result = {"closes": False, "mtow_kg": None, "dod_group": None, "reason": TIME_BUDGET_REASON}
    options = ({"lever": "endurance", "change": change, "result": result, "relative_change": 0.0, "closes": False,
                "mtow_saved_kg": None, "group_drop": False},)
    return agent_service.AgentRunView("not_converged", run_id="r1", out_dir=tmp_path, requirements=requirements,
                                      explorer_mode="closure", options=options)


def test_a_cut_option_with_no_describe_rows_still_reads_not_checked(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui.design_loop import NOT_CHECKED_TEXT

    view = _cut_view(tmp_path, REQ_FAILED, _change_json("a label with no rows"))
    texts = [m.value for m in _show(tmp_path, monkeypatch, view).markdown]
    assert any("a label with no rows" in t and NOT_CHECKED_TEXT in t for t in texts)


def test_when_every_option_was_cut_the_heading_does_not_claim_a_check(tmp_path: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    view = _cut_view(tmp_path, REQ_FAILED, _change_json("endurance", endurance_hours=5.0))
    headings = [s.value for s in _show(tmp_path, monkeypatch, view).subheader]
    assert not any("checked with sizing + catalog" in h for h in headings)


def test_not_checked_appears_once_per_option_not_once_per_row(tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui.design_loop import NOT_CHECKED_TEXT

    change = _change_json("two levers", endurance_hours=5.0, cruise_speed_ms=20.0)
    texts = [m.value for m in _show(tmp_path, monkeypatch, _cut_view(tmp_path, REQ_FAILED, change)).markdown]
    line = next(t for t in texts if NOT_CHECKED_TEXT in t)
    assert line.count(NOT_CHECKED_TEXT) == 1 and "Endurance" in line and "Cruise" in line


def _stop_at_sizing(monkeypatch: pytest.MonkeyPatch) -> list[OperationalRequirements]:
    """From here on a run's sizing records the requirements it was given and stops, as one that does not close would,
    with no closure search after it (review 13p-b, I3: a round trip through the panel needs the re-run's inputs and
    lineage, not its closure, which is a new one each time: 165 s at a load of 5, 580 s at 15). The requirements seen."""
    from src.agent import nodes
    from src.tools.sizing.errors import SizingDivergenceError

    seen: list[OperationalRequirements] = []

    def closure_seen(req, *rest):  # noqa: ANN001, ANN002, ANN202
        seen.append(req)
        raise SizingDivergenceError("stopped by the test once the requirements were seen")

    monkeypatch.setattr(nodes, "size_as_built", closure_seen)
    monkeypatch.setattr(nodes, "unchanged_closes", lambda *a, **k: False)  # the report's check would size again
    monkeypatch.setattr(nodes, "explore_closure", lambda *a, **k: [])
    return seen


def test_edit_and_rerun_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.button(key="edit_rerun").click()
    at.run()
    assert any(s.value == "Edit run #1 and re-run" for s in at.subheader)
    at.number_input(key="review_requirements_endurance_hours").set_value(1.5)
    at.run()
    assert any(m.value.startswith("Endurance (h): **2** →") for m in at.markdown)
    at.number_input(key="review_requirements_endurance_hours").set_value(2.0)
    at.run()
    assert any("at its depth (Quick)" in c.value and "with its kit settings" in c.value for c in at.caption)
    at.number_input(key="review_requirements_endurance_hours").set_value(1.5)
    at.run()
    seen = _stop_at_sizing(monkeypatch)
    at.button(key="rerun").click()
    at.run()
    assert not at.exception
    view = at.session_state[LAST_RUN_KEY]
    assert view.lineage.change_source == "manual" and view.requirements.endurance_hours == 1.5
    assert at.number_input(key="endurance_hours").value == 1.5  # the form follows (Task 11)
    assert seen and {req.endurance_hours for req in seen} == {1.5}  # the re-run sized the edited mission


def test_an_edit_that_changes_nothing_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.button(key="edit_rerun").click()
    at.run()
    at.button(key="rerun").click()
    at.run()
    assert any("does not change anything" in e.value for e in at.error)
    assert len(list((tmp_path / "outputs").glob("*/run_summary.json"))) == 1


def test_an_auto_size_class_is_form_only_and_the_panel_says_so(tmp_path: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.button(key="edit_rerun").click()
    at.run()
    assert any("Size class is auto; change it in the form." in c.value for c in at.caption)
    assert "review_requirements_group_constraint" not in at.session_state


def test_the_edit_button_opens_the_panel_for_the_run_on_screen(tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.button(key="edit_rerun").click()
    at.run()
    change, source = at.session_state["pending_change"]
    assert source == "manual" and change.is_empty()
    at.button(key="cancel_change").click()
    at.run()
    assert at.session_state["pending_change"] is None
    assert not any(s.value.startswith("Edit run") for s in at.subheader)


def test_the_caption_says_edited_after_an_assumption_only_edit(tmp_path: Path,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.number_input(key="assume_liion_power_cell_max_c_rate").set_value(3.0)
    at.run()
    assert any(c.value == "Edited since run #1" for c in at.caption)


def test_the_caption_says_edited_after_a_depth_only_edit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    if at.radio(key="run_depth").disabled:
        pytest.skip("depth radio is greyed on this host")
    at.radio(key="run_depth").set_value("full")
    at.run()
    assert any(c.value == "Edited since run #1" for c in at.caption)


def test_the_finish_line_is_plain_and_clears_on_open_and_on_a_new_run(tmp_path: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    assert not at.status  # no empty expandable box
    assert any(m.value.startswith("✓ Run #1: ") for m in at.markdown)
    first = at.session_state[LAST_RUN_KEY].run_id
    at.button(key=f"open_run_{first}").click()
    at.run()
    assert not any(m.value.startswith("✓ Run") for m in at.markdown)


def test_the_caption_says_edited_after_a_kit_only_edit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.number_input(key="fab_bed_width_m").set_value(777.0)
    at.run()
    assert any(c.value == "Edited since run #1" for c in at.caption)


def test_a_refused_edit_keeps_the_finish_line_and_a_new_run_replaces_it(tmp_path: Path,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.button(key="edit_rerun").click()
    at.run()
    at.button(key="rerun").click()
    at.run()  # refused: nothing changed
    assert at.session_state["finished_status"].label.startswith("Run #1: ")
    assert any(m.value.startswith("✓ Run #1") for m in at.markdown)  # drawn again after the refusal
    at.number_input(key="review_requirements_endurance_hours").set_value(1.5)
    at.run()
    _stop_at_sizing(monkeypatch)  # the finish line is under test, not the 1.5 h closure (over 300 s under load)
    at.button(key="rerun").click()
    at.run()
    assert at.session_state["finished_status"].label.startswith("Run #2: ")
    assert not any(m.value.startswith("✓ Run #1") for m in at.markdown)


def test_a_refused_edit_draws_the_finish_line_outside_the_failed_status_box(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.button(key="edit_rerun").click()
    at.run()
    at.button(key="rerun").click()
    at.run()  # refused: nothing changed
    assert any(m.value.startswith("✓ Run #1") for m in at.markdown)
    assert not any(m.value.startswith("✓ Run #1") for box in at.status for m in box.markdown)


def test_edit_panel_choices_read_as_words(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.button(key="edit_rerun").click()
    at.run()
    options = at.selectbox(key="review_requirements_airframe_layout").options
    assert "pod_boom_tractor" not in options


def test_history_table_compares_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # the hand-launched G1 the form offers (a user cannot submit the wheeled test fixture's runway G1); its quick run
    # closes on a round pod in seconds, where the wheeled g1's kit closure ran past AppTest's 300 s in the image
    from src.ui.examples import G1_HAND_LAUNCH

    at = _form_app_with(tmp_path, monkeypatch, G1_HAND_LAUNCH)
    at.number_input(key="endurance_hours").set_value(1.5)
    at.button(key="submit").click()
    at.run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "form: Endurance (h) 2 → 1.5 (from #1)" in text
    assert len([b for b in at.button if b.key.startswith("open_run_")]) == 2


def test_the_finish_line_is_hidden_while_a_rerun_is_pressed() -> None:
    from streamlit.testing.v1 import AppTest

    def script() -> None:
        import streamlit as st

        from src.ui import finish_line
        from src.ui.agent_service import AgentRunView
        from src.ui.session_keys import LAST_RUN_KEY, RERUN_KEY

        st.session_state[LAST_RUN_KEY] = AgentRunView("converged", run_id="r1")
        finish_line.keep("r1", "Run #1: done")
        finish_line.render_finished_status()
        if st.session_state.get("refused"):
            finish_line.show()
        assert RERUN_KEY == "rerun"

    at = AppTest.from_function(script).run()
    assert any("Run #1: done" in m.value for m in at.markdown)
    at.session_state["rerun"] = True
    at.run()
    assert not any("Run #1: done" in m.value for m in at.markdown)
    at.session_state["refused"] = True  # a refused re-run puts the run's own line back
    at.run()
    assert any("Run #1: done" in m.value for m in at.markdown)
