"""Run folder reader: a reopened run equals the live one, old folders load, run ids are validated strictly."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Optional

import pytest

from src.agent.design_chat import ChatMessage
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.state import CADArtifacts, FCSArtifacts
from src.ui import agent_service
from src.ui.agent_service import STATUS_ERROR, AgentRunView
from src.ui.chat_store import read_chat_history
from src.ui.run_folder import (CAD_PATH_FIELDS, CHAT_FILE, FAILED_RUN_MESSAGE, FCS_PATH_FIELDS, RUN_ID_PATTERN,
                               STATUS_INTERRUPTED, OriginRecord, UnsupportedRunError, load_run_view,
                               read_origin, rebase_artifact_path, run_dir_for, write_origin)
from tests.reference_designs import FPV7_SCOUT, G1_ELECTRIC_FW

RUN_ID = "20261214T115305Z-demo"


def _folder(path: Path, requirements: Optional[dict[str, Any]] = None,
            summary: Optional[dict[str, Any]] = None) -> Path:
    path.mkdir(parents=True)
    data = G1_ELECTRIC_FW.model_dump(mode="json") if requirements is None else requirements
    (path / "requirements.json").write_text(json.dumps(data))
    if summary is not None:
        (path / "run_summary.json").write_text(json.dumps(summary))
    return path


def _normalised(view: AgentRunView) -> AgentRunView:  # a JSON round-trip turns tuples inside dicts into lists
    return replace(view, gates=json.loads(json.dumps(view.gates)), critic_log=json.loads(json.dumps(view.critic_log)),
                   options=json.loads(json.dumps(view.options)))


def test_a_reopened_quick_run_equals_the_live_view(tmp_path: Path, catalog: Path) -> None:
    live = agent_service.run(tmp_path / "o", catalog, False, False, lambda m: None, requirements=G1_ELECTRIC_FW,
                             parse_notes=("note one",))
    assert _normalised(load_run_view(live.out_dir)) == _normalised(live)


def test_a_folder_without_a_summary_is_interrupted(tmp_path: Path, catalog: Path) -> None:
    live = agent_service.run(tmp_path / "o", catalog, False, False, lambda m: None, requirements=G1_ELECTRIC_FW)
    (live.out_dir / "run_summary.json").unlink()
    view = load_run_view(live.out_dir)
    assert view.status == STATUS_INTERRUPTED and view.requirements == G1_ELECTRIC_FW and view.sizing == live.sizing


def test_an_old_folder_without_new_files_still_loads(tmp_path: Path, catalog: Path) -> None:
    live = agent_service.run(tmp_path / "o", catalog, False, False, lambda m: None, requirements=G1_ELECTRIC_FW)
    (live.out_dir / "cost.json").unlink()
    summary = json.loads((live.out_dir / "run_summary.json").read_text())
    for key in ("explorer_mode", "warnings", "assumption_notes", "used_llm", "run_stages"):
        summary.pop(key)
    (live.out_dir / "run_summary.json").write_text(json.dumps(summary))
    (live.out_dir / "bom.json").write_text("{not json")
    view = load_run_view(live.out_dir)
    assert (view.cost, view.bom, view.run_stages, view.explorer_mode) == (None, None, None, "none")


def test_a_failed_summary_hides_the_exception_text(tmp_path: Path) -> None:
    view = load_run_view(_folder(tmp_path / RUN_ID, summary={"run_id": "x", "status": "failed",
                                                              "error": "KeyError: /secret"}))
    assert (view.status, view.message) == (STATUS_ERROR, FAILED_RUN_MESSAGE)


def test_docker_absolute_paths_are_rebased(tmp_path: Path) -> None:
    run = tmp_path / RUN_ID
    assert rebase_artifact_path(f"/app/outputs/{RUN_ID}/kit/build_sheet.md", run) == str(run / "kit" / "build_sheet.md")
    assert rebase_artifact_path("sizing.json", run) == str(run / "sizing.json")
    assert rebase_artifact_path("/elsewhere/oml.step", run) == str(run / "oml.step")


def test_fpv_and_empty_folders_are_unsupported(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedRunError):
        load_run_view(_folder(tmp_path / "f", requirements=FPV7_SCOUT.model_dump(mode="json")))
    (tmp_path / "e").mkdir()
    with pytest.raises(UnsupportedRunError):
        load_run_view(tmp_path / "e")


def test_run_dir_for_rejects_anything_but_a_run_folder(tmp_path: Path) -> None:
    root = tmp_path / "o"
    (root / RUN_ID).mkdir(parents=True)
    (root / f"{RUN_ID}.first-cad").mkdir()
    (root / "20261214T115306Z-link").symlink_to(tmp_path)
    assert run_dir_for(root, RUN_ID) == root / RUN_ID
    for bad in ("٢٠٢٦١٢١٤T115305Z-demo", f"{RUN_ID}.first-cad", "20261214T115306Z-link", "..", "debug-roll",
                "../o/x", f"{RUN_ID}/..", ""):
        assert run_dir_for(root, bad) is None


def test_origin_and_chat_round_trip(tmp_path: Path) -> None:
    write_origin(tmp_path, OriginRecord(kind="form", parent_run_id=RUN_ID))
    assert read_origin(tmp_path) == OriginRecord(kind="form", parent_run_id=RUN_ID)
    (tmp_path / CHAT_FILE).write_text(json.dumps({"run_id": "r", "messages": [{"role": "designer", "text": "hi"}]}))
    assert read_chat_history(tmp_path) == (ChatMessage(role="designer", text="hi"),)
    assert read_origin(tmp_path / "missing") is None and read_chat_history(tmp_path / "missing") == ()


def test_unreadable_origin_and_chat_are_absent(tmp_path: Path) -> None:
    (tmp_path / "origin.json").write_text("{nope")
    (tmp_path / CHAT_FILE).write_text(json.dumps({"messages": "not a list"}))
    assert read_origin(tmp_path) is None and read_chat_history(tmp_path) == ()


def test_path_field_lists_cover_every_path_field_of_the_schemas() -> None:
    def paths(model: type) -> set[str]:
        return {name for name in model.model_fields if name.endswith(("_path", "_dir"))}
    assert set(CAD_PATH_FIELDS) == paths(CADArtifacts) and set(FCS_PATH_FIELDS) == paths(FCSArtifacts)


def test_a_non_numeric_iteration_count_reads_as_zero(tmp_path: Path) -> None:
    view = load_run_view(_folder(tmp_path / RUN_ID, summary={"status": "converged", "iterations": "many"}))
    assert (view.status, view.iterations) == ("converged", 0)


def test_a_rebased_path_that_escapes_the_run_folder_is_none(tmp_path: Path) -> None:
    run = tmp_path / RUN_ID
    assert rebase_artifact_path("../../etc/passwd", run) is None
    assert rebase_artifact_path("kit/../../x", run) is None
    assert rebase_artifact_path("kit/../ok.step", run) == str(run / "kit" / ".." / "ok.step")


def test_run_id_pattern_rejects_non_ascii_digits() -> None:
    assert RUN_ID_PATTERN.fullmatch(RUN_ID) and not RUN_ID_PATTERN.fullmatch("٢٠٢٦١٢١٤T115305Z-demo")


CAD_RECORD: dict[str, Any] = {
    "oml_vsp3_path": "oml.vsp3", "oml_step_path": "oml.step", "assembly_step_path": "asm.step", "x_cg_m": 0.1,
    "static_margin": 0.1, "collision_count": 0, "as_built_mass_kg": 1.0, "ixx_kgm2": 0.1, "iyy_kgm2": 0.1,
    "izz_kgm2": 0.1, "ixz_kgm2": 0.0, "viewer_model_path": "viewer.glb"}
FCS_RECORD: dict[str, Any] = {
    "param_path": "fcs.param", "sitl_report_path": "sitl.json", "passed": True, "roll_overshoot": 0.1,
    "pitch_overshoot": 0.1, "roll_settling_s": 1.0, "pitch_settling_s": 1.0, "max_transition_altitude_loss_m": 0.0,
    "rc_loss_script_path": "rc.py"}


def _view_with(tmp_path: Path, name: str, record: dict[str, Any]) -> AgentRunView:
    run = _folder(tmp_path / RUN_ID, summary={"status": "converged"})
    (run / name).write_text(json.dumps(record))
    return load_run_view(run)


def test_a_cad_block_with_an_escaping_required_path_is_dropped(tmp_path: Path) -> None:
    assert _view_with(tmp_path, "cad.json", CAD_RECORD | {"oml_step_path": "../../x.step"}).cad is None


def test_an_escaping_optional_cad_path_becomes_none_and_the_block_is_kept(tmp_path: Path) -> None:
    cad = _view_with(tmp_path, "cad.json", CAD_RECORD | {"viewer_model_path": "../../v.glb"}).cad
    assert cad is not None and cad.viewer_model_path is None and cad.oml_step_path == str(tmp_path / RUN_ID / "oml.step")


def test_an_fcs_block_with_an_escaping_required_path_is_dropped(tmp_path: Path) -> None:
    assert _view_with(tmp_path, "fcs.json", FCS_RECORD | {"param_path": "../../p"}).fcs is None


def test_an_escaping_optional_fcs_path_becomes_none_and_the_block_is_kept(tmp_path: Path) -> None:
    fcs = _view_with(tmp_path, "fcs.json", FCS_RECORD | {"rc_loss_script_path": "../../rc.py"}).fcs
    assert fcs is not None and fcs.rc_loss_script_path is None


def test_a_non_normalised_run_folder_still_accepts_its_own_paths(tmp_path: Path) -> None:
    run = tmp_path / "o" / ".." / "o" / RUN_ID
    assert rebase_artifact_path("kit/a.dxf", run) == str(run / "kit" / "a.dxf")
    assert rebase_artifact_path("../../x", run) is None


def test_a_summary_written_by_the_pipeline_is_completed_not_interrupted(tmp_path: Path) -> None:
    from src import pipeline
    summary = pipeline._summary(RUN_ID, {"aero_cad": False, "sitl": False}, "ok", warnings=[])
    assert load_run_view(_folder(tmp_path / RUN_ID, summary=summary)).status == "ok"


def test_a_pipeline_summary_gives_run_stages_from_its_flat_flags() -> None:
    from src import pipeline
    from src.ui.run_folder import run_stages_of
    flat = pipeline._summary(RUN_ID, {"aero_cad": True, "sitl": False}, "ok")
    assert run_stages_of(flat) == {"aero_cad": True, "sitl": False}
    assert run_stages_of({"status": "converged"}) is None
    nested = {"run_stages": {"aero_cad": False, "sitl": False}, "aero_cad": True, "sitl": True}
    assert run_stages_of(nested) == {"aero_cad": False, "sitl": False}  # the agent's stamp wins


# --- a reopened run keeps the powertrain its drag correction pinned (drag correction x web UI)

@pytest.fixture
def pinned_run(tmp_path: Path, catalog: Path, monkeypatch: pytest.MonkeyPatch) -> AgentRunView:
    """A live "auto" run whose VSPAERO parasite gap books a measured correction, which pins its powertrain."""
    from tests.test_drag_correction_agent import PARASITE_GAP, _install_vspaero
    _install_vspaero(monkeypatch, PARASITE_GAP)
    live = agent_service.run(tmp_path / "o", catalog, False, False, lambda m: None, requirements=G1_ELECTRIC_FW)
    assert live.propulsion_pinned == "electric" and live.requirements.propulsion_type == "auto"
    return live


def test_a_reopened_run_with_a_pinned_powertrain_equals_the_live_view(pinned_run: AgentRunView) -> None:
    reopened = load_run_view(pinned_run.out_dir)
    assert reopened.propulsion_pinned == "electric"
    # the VSPAERO fake returns another saved design's aero/CAD and writes no aero.json / cad.json, so only those two
    # blocks cannot round-trip here (the cad.json / fcs.json tests below cover reading those files)
    assert (reopened.aero, reopened.cad) == (None, None)
    assert _normalised(reopened) == _normalised(replace(pinned_run, aero=None, cad=None))


def test_explore_on_a_reopened_run_sizes_the_pinned_powertrain(pinned_run: AgentRunView, catalog: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def spy(req: Any, *args: Any, **kwargs: Any) -> tuple[()]:
        seen.append(req.propulsion_type)
        return ()

    monkeypatch.setattr(agent_service, "explore_improvement", spy)
    agent_service.explore(load_run_view(pinned_run.out_dir), catalog)
    assert seen == ["electric"]


def test_an_unknown_pinned_powertrain_reads_as_unpinned(tmp_path: Path) -> None:
    for value in ("auto", "rocket", 3, ["electric"]):
        run = _folder(tmp_path / f"{RUN_ID}-{len(str(value))}{type(value).__name__}",
                      summary={"status": "converged", "propulsion_pinned": value})
        assert load_run_view(run).propulsion_pinned is None
    pinned = _folder(tmp_path / RUN_ID, summary={"status": "converged", "propulsion_pinned": "series_hybrid"})
    assert load_run_view(pinned).propulsion_pinned == "series_hybrid"


def _legacy_option(hours: float = 1.5) -> dict[str, Any]:
    """The seven keys an options.json had before the explorer grew more (as in the saved 2026-11 runs)."""
    change = {"label": "Endurance", "requirements": {"endurance_hours": hours}, "assumptions": {}, "knobs": {}}
    return {"closes": True, "result": {"mtow_kg": 2.5, "dod_group": 1}, "change": change, "group_drop": 0,
            "lever": "endurance", "mtow_saved_kg": 0.5, "relative_change": 0.2}


def _old_folder(path: Path, status: str, summary_extra: Optional[dict[str, Any]] = None,
                options: Any = None) -> Path:
    """A run folder whose run_summary.json predates the explorer_mode key."""
    folder = _folder(path, summary={"run_id": path.name, "status": status, **(summary_extra or {})})
    if options is not None:
        (folder / "options.json").write_text(json.dumps(options))
    return folder


def test_an_old_run_that_did_not_converge_with_options_reads_as_closure(tmp_path: Path) -> None:
    folder = _old_folder(tmp_path / RUN_ID, "not_converged", options=[_legacy_option()])
    view = load_run_view(folder)
    assert view.explorer_mode == "closure" and len(view.options) == 1  # non-empty, so the check proves something


def test_a_recorded_none_stays_none(tmp_path: Path) -> None:
    folder = _old_folder(tmp_path / RUN_ID, "not_converged", {"explorer_mode": "none"}, [_legacy_option()])
    view = load_run_view(folder)
    assert view.options and view.explorer_mode == "none"


@pytest.mark.parametrize("recorded", ["airframe", "improvement", "closure"])
def test_a_recorded_mode_is_kept(tmp_path: Path, recorded: str) -> None:
    folder = _old_folder(tmp_path / RUN_ID, "not_converged", {"explorer_mode": recorded}, [_legacy_option()])
    assert load_run_view(folder).explorer_mode == recorded


def test_an_old_converged_run_or_one_without_options_is_unchanged(tmp_path: Path) -> None:
    converged = load_run_view(_old_folder(tmp_path / "20261214T115305Z-a", "converged", options=[_legacy_option()]))
    bare = load_run_view(_old_folder(tmp_path / "20261214T115305Z-b", "not_converged"))
    empty = load_run_view(_old_folder(tmp_path / "20261214T115305Z-c", "not_converged", options=[]))
    assert converged.explorer_mode == bare.explorer_mode == empty.explorer_mode == "none"


def test_damaged_options_do_not_make_an_old_run_closure(tmp_path: Path) -> None:
    folder = _old_folder(tmp_path / RUN_ID, "not_converged", options=[{"closes": True}, "junk"])
    assert load_run_view(folder).explorer_mode == "none"
    unreadable = _old_folder(tmp_path / "20261214T115305Z-d", "not_converged")
    (unreadable / "options.json").write_text("{not json")
    assert load_run_view(unreadable).explorer_mode == "none"


@pytest.mark.parametrize("content, recorded", [
    ({}, True), ({"liion_specific_energy_wh_kg": 250.0}, True), (None, False), ("{ damaged", False), ([], False),
    ({"liion_specific_energy_wh_kg": -1}, False), ({"unknown": 1}, False)])
def test_a_run_says_whether_its_assumptions_were_recorded(tmp_path: Path, content: Any, recorded: bool) -> None:
    """The defaults stand in for a file that is missing, damaged or no longer valid, so the view must say so."""
    folder = _folder(tmp_path / "20260101T000000Z-a")
    if content is not None:
        (folder / "assumptions.json").write_text(content if isinstance(content, str) else json.dumps(content))
    view = load_run_view(folder)
    assert view.assumptions_recorded is recorded
    if not recorded:
        assert view.design_assumptions == DEFAULT_ASSUMPTIONS


@pytest.mark.parametrize("damaged", ["1" + "0" * 400, "1e999", "NaN"])
def test_a_solver_setting_that_is_no_finite_number_is_left_out(tmp_path: Path, damaged: str) -> None:
    folder = _folder(tmp_path / "20260101T000000Z-a")
    (folder / "run_summary.json").write_text(
        f'{{"status": "converged", "final_overrides": {{"aspect_ratio": {damaged}, "tail_volume_h": 0.6}}}}')
    assert load_run_view(folder).sizing_overrides == {"tail_volume_h": 0.6}
