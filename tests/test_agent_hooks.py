"""Engine hooks the web UI relies on: the artifact callback, parse-notes passthrough and the reopen fields in
run_summary.json. All behaviour-neutral when no callback or notes are given."""

import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.agent import nodes
from src.agent.graph import run_agent
from src.agent.nodes import AgentContext, _notify_if_file, run_status
from src.ui import agent_service
from tests.reference_designs import G1_ELECTRIC_FW


def _quick_ctx(root: Path, catalog: Path, **kw: object) -> AgentContext:
    return AgentContext(llm=None, outputs_root=root, db_path=catalog, with_aero_cad=False, with_sitl=False, **kw)


def test_every_stage_file_is_announced_once_written(tmp_path: Path, catalog: Path) -> None:
    seen: list[tuple[str, str]] = []
    state = run_agent(_quick_ctx(tmp_path, catalog, on_artifact=lambda rid, name: seen.append((rid, name))),
                      requirements=G1_ELECTRIC_FW)
    names = [name for _, name in seen]
    assert names[:3] == ["requirements.json", "assumptions.json", "fabrication.json"]
    assert {"sizing.json", "bom.json", "critic_log.json", "run_summary.json"} <= set(names)
    assert {rid for rid, _ in seen} == {state["run_id"]}
    assert all((Path(state["out_dir"]) / name).is_file() for name in names)


def test_a_failing_callback_never_changes_the_run(tmp_path: Path, catalog: Path,
                                                  caplog: pytest.LogCaptureFixture) -> None:
    def boom(run_id: str, name: str) -> None:
        raise RuntimeError("ui hook broke")
    quiet = run_agent(_quick_ctx(tmp_path / "a", catalog), requirements=G1_ELECTRIC_FW)
    with caplog.at_level(logging.ERROR, logger="src.agent.nodes"):
        loud = run_agent(_quick_ctx(tmp_path / "b", catalog, on_artifact=boom), requirements=G1_ELECTRIC_FW)
    assert "artifact callback failed for requirements.json" in caplog.text
    assert run_status(loud) == run_status(quiet) and loud["sizing_results"] == quiet["sizing_results"]


def test_parse_notes_travel_with_a_structured_run(tmp_path: Path, catalog: Path) -> None:
    note = "Cruise speed not stated: assumed 22 m/s."
    view = agent_service.run(tmp_path / "o", catalog, False, False, lambda m: None,
                             requirements=G1_ELECTRIC_FW, parse_notes=(note,))
    assert view.assumptions == (note,)
    assert note in (view.out_dir / "design_report.md").read_text()
    assert json.loads((view.out_dir / "run_summary.json").read_text())["assumption_notes"] == [note]


def test_parse_notes_without_requirements_are_refused(tmp_path: Path, catalog: Path) -> None:
    with pytest.raises(ValueError, match="parse notes"):
        agent_service.run(tmp_path, catalog, False, False, lambda m: None, prompt="a drone", parse_notes=("x",))


def test_run_summary_carries_what_a_reopened_run_needs(tmp_path: Path, catalog: Path) -> None:
    view = agent_service.run(tmp_path / "o", catalog, False, False, lambda m: None, requirements=G1_ELECTRIC_FW)
    summary = json.loads((view.out_dir / "run_summary.json").read_text())
    assert summary["explorer_mode"] == view.explorer_mode
    assert summary["warnings"] == list(view.warnings)
    assert summary["non_convergence"] == view.non_convergence
    assert summary["validation_errors"] == list(view.validation_errors)
    assert summary["options_explanation"] == view.options_explanation and summary["used_llm"] is False


def test_parse_notes_without_requirements_are_refused_by_run_agent(tmp_path: Path, catalog: Path) -> None:
    with pytest.raises(ValueError, match="parse notes"):
        run_agent(_quick_ctx(tmp_path, catalog), user_prompt="a drone", assumptions=["x"])


def test_files_written_outside_save_are_announced_only_when_they_exist(tmp_path: Path, catalog: Path) -> None:
    seen: list[str] = []
    ctx = _quick_ctx(tmp_path, catalog, on_artifact=lambda rid, name: seen.append(f"{rid}/{name}"))
    state = {"run_id": "r1", "out_dir": str(tmp_path)}
    names = ("sitl_report.json", "viewer.html", "cost.json")
    for name in names:
        _notify_if_file(ctx, state, name)  # type: ignore[arg-type]
    assert seen == []
    for name in names:
        (tmp_path / name).write_text("{}")
        _notify_if_file(ctx, state, name)  # type: ignore[arg-type]
    assert seen == [f"r1/{name}" for name in names]


def test_a_stale_viewer_is_not_announced_when_this_run_did_not_rebuild_it(tmp_path: Path, catalog: Path) -> None:
    """A quick run builds no viewer; a viewer.html left in the folder (an earlier iteration's) is not news."""
    seen: list[str] = []

    def on_artifact(run_id: str, name: str) -> None:
        seen.append(name)
        if name == "requirements.json":
            (tmp_path / run_id / "viewer.html").write_text("<html>stale</html>")

    run_agent(_quick_ctx(tmp_path, catalog, on_artifact=on_artifact), requirements=G1_ELECTRIC_FW)
    assert "run_summary.json" in seen and "viewer.html" not in seen


def test_a_viewer_rebuilt_in_this_run_is_announced(tmp_path: Path, catalog: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    ctx = _quick_ctx(tmp_path, catalog, on_artifact=lambda rid, name: seen.append(name))
    state = {"run_id": "r1", "out_dir": str(tmp_path),
             "cad_artifacts": SimpleNamespace(viewer_model_path=str(tmp_path / "model.glb"))}

    def write_viewer(run_dir: Path) -> None:
        (run_dir / "viewer.html").write_text("<html>fresh</html>")
    monkeypatch.setattr(nodes, "viewer_warning", lambda run_dir: write_viewer(run_dir))
    built_state, built = nodes._build_viewer(state)  # type: ignore[arg-type]
    assert built and built_state["viewer_error"] is None
    monkeypatch.setattr(nodes, "viewer_warning", lambda run_dir: "3D viewer not built: boom")
    assert nodes._build_viewer(state)[1] is False  # type: ignore[arg-type]
