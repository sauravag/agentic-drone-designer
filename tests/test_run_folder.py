"""Run folder reader: a reopened run equals the live one, old folders load, run ids are validated strictly."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Optional

import pytest

from src.ui import agent_service
from src.ui.agent_service import STATUS_ERROR, AgentRunView
from src.schemas.state import CADArtifacts, FCSArtifacts
from src.ui.run_folder import (CAD_PATH_FIELDS, RUN_ID_PATTERN, CHAT_FILE, FAILED_RUN_MESSAGE, FCS_PATH_FIELDS, STATUS_INTERRUPTED, OriginRecord, UnsupportedRunError,
                               load_run_view, read_chat, read_origin, rebase_artifact_path, run_dir_for, write_origin)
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
    for bad in ("٢٠٢٦١٢١٤T115305Z-demo", f"{RUN_ID}.first-cad", "20261214T115306Z-link", "..", "debug-roll", "../o/x", f"{RUN_ID}/..", ""):
        assert run_dir_for(root, bad) is None


def test_origin_and_chat_round_trip(tmp_path: Path) -> None:
    write_origin(tmp_path, OriginRecord(kind="form", parent_run_id=RUN_ID))
    assert read_origin(tmp_path) == OriginRecord(kind="form", parent_run_id=RUN_ID)
    (tmp_path / CHAT_FILE).write_text(json.dumps({"run_id": "r", "messages": [{"role": "designer", "text": "hi"}]}))
    assert read_chat(tmp_path) == ({"role": "designer", "text": "hi"},)
    assert read_origin(tmp_path / "missing") is None and read_chat(tmp_path / "missing") == ()


def test_unreadable_origin_and_chat_are_absent(tmp_path: Path) -> None:
    (tmp_path / "origin.json").write_text("{nope")
    (tmp_path / CHAT_FILE).write_text(json.dumps({"messages": "not a list"}))
    assert read_origin(tmp_path) is None and read_chat(tmp_path) == ()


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
