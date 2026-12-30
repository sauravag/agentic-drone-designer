"""The dev-only design runners in scripts/dev_runners.py: a slow run, a run that fails after its third step and a replay
of a saved run."""
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, List, Optional, Sequence

import pytest

from scripts import dev_runners
from src.api.jobs import RunHooks
from src.api.run_service import RerunPlan, RunSpec
from src.api.settings import ApiSettings
from src.schemas.changes import ChangeSet
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.ui import agent_service
from src.ui.agent_service import AgentRunView
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.progress import step_of
from src.ui.run_folder import RUN_ID_PATTERN, OriginRecord

# Four step-changing lines with one plain line between the first two (prefixes from src.ui.progress.STEP_PREFIXES).
STEP_LINES: List[str] = ["run_sizing: sizing", "loading the propeller table", "match_cots: picking parts",
                         "design_critic: pass 1", "compile_report: writing"]


def _hooks(progress: Callable[[str], Any]) -> RunHooks:
    return RunHooks(progress=progress, on_artifact=lambda run_id, name: None)


def _fake_engine(lines: List[str], view: AgentRunView) -> Callable[[Any, Any, RunHooks], AgentRunView]:
    def fake_run_design(spec: Any, settings: Any, hooks: RunHooks) -> AgentRunView:
        for line in lines:
            hooks.progress(line)
        return view
    return fake_run_design


def test_the_fixture_lines_change_the_step_where_expected() -> None:
    assert [step_of(line) is not None for line in STEP_LINES] == [True, False, True, True, True]


def test_slow_run_delays_every_progress_line(monkeypatch: pytest.MonkeyPatch) -> None:
    view = AgentRunView("converged", run_id=None)
    monkeypatch.setattr(dev_runners, "run_design", _fake_engine(["a", "b", "c"], view))
    events: List[str] = []
    monkeypatch.setattr(dev_runners.time, "sleep", lambda seconds: events.append(f"sleep {seconds}"))
    monkeypatch.setenv(dev_runners.SLOW_RUN_DELAY_S_ENV, "0.5")

    result = dev_runners.slow_run(None, None, _hooks(events.append))  # type: ignore[arg-type]

    assert result is view
    assert events == ["sleep 0.5", "a", "sleep 0.5", "b", "sleep 0.5", "c"]


def test_slow_run_paces_a_rerun(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    view = AgentRunView("converged", run_id="parent", requirements=G1_ELECTRIC_FW)
    change = ChangeSet.model_validate({"label": "x", "requirements": {"endurance_hours": 3.0}, "assumptions": {},
                                       "knobs": {}})
    spec = RunSpec(G1_ELECTRIC_FW, False, False, None, DEFAULT_FABRICATION, (), OriginRecord(kind="rerun"),
                   RerunPlan(view, change, "chat"))
    events: List[str] = []
    calls: List[tuple[Any, ...]] = []
    child = AgentRunView("converged", run_id="child")

    def rerun(*args: Any, fabrication: Any, on_artifact: Any, parent_knobs: Any) -> AgentRunView:
        assert parent_knobs == {}
        calls.append((*args[:7], fabrication))
        args[7]("line")
        on_artifact("child", "sizing.json")
        return child

    monkeypatch.setattr(agent_service, "rerun", rerun)
    monkeypatch.setattr(agent_service, "run", lambda *a, **k: pytest.fail("a re-run must not start a fresh run"))
    monkeypatch.setattr(dev_runners.time, "sleep", lambda seconds: events.append(f"sleep {seconds}"))
    monkeypatch.setenv(dev_runners.SLOW_RUN_DELAY_S_ENV, "0.5")
    settings = ApiSettings(outputs_root=tmp_path, db_path=tmp_path / "c.db", allowed_hosts=())
    hooks = RunHooks(progress=events.append, on_artifact=lambda run_id, name: events.append(f"{run_id} {name}"))

    assert dev_runners.slow_run(spec, settings, hooks) is child
    assert events == ["sleep 0.5", "line", "child sizing.json"]
    assert calls == [(view, change, "chat", tmp_path, tmp_path / "c.db", False, False, DEFAULT_FABRICATION)]


def test_slow_run_defaults_to_twenty_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(dev_runners.SLOW_RUN_DELAY_S_ENV, raising=False)

    assert dev_runners.SLOW_RUN_DELAY_S_ENV == "ISR_FORGE_SLOW_RUN_DELAY_S"
    assert dev_runners.slow_run_delay_s() == 20.0


@pytest.mark.parametrize("raw", ["soon", "-1", "nan"])
def test_slow_run_rejects_a_delay_that_is_not_a_finite_non_negative_number(monkeypatch: pytest.MonkeyPatch,
                                                                            raw: str) -> None:
    monkeypatch.setenv(dev_runners.SLOW_RUN_DELAY_S_ENV, raw)

    with pytest.raises(ValueError, match=dev_runners.SLOW_RUN_DELAY_S_ENV):
        dev_runners.slow_run_delay_s()


def test_failing_run_raises_after_the_third_step(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dev_runners, "run_design", _fake_engine(STEP_LINES, AgentRunView("converged")))
    forwarded: List[str] = []

    with pytest.raises(RuntimeError, match="^dev: failing after the third step$"):
        dev_runners.failing_run(None, None, _hooks(forwarded.append))  # type: ignore[arg-type]

    # The third step's own line is forwarded first, so the page shows the step the run failed on.
    assert forwarded == STEP_LINES[:4]


# --- replay_run: a saved run folder copied as a new run, its stages reported in order ---------------------------------

def _saved_run(folder: Path, files: Sequence[str]) -> Path:
    """A loadable run folder: G1 requirements plus each named stage file holding a small JSON object."""
    folder.mkdir(parents=True)
    (folder / "requirements.json").write_text(json.dumps(G1_ELECTRIC_FW.model_dump(mode="json")))
    for name in files:
        (folder / name).write_text(json.dumps({"stage": name}))
    return folder


def _replay(tmp_path: Path, saved: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[AgentRunView, List[tuple[str, str]]]:
    monkeypatch.setenv(dev_runners.REPLAY_RUN_DIR_ENV, str(saved))
    settings = SimpleNamespace(outputs_root=tmp_path / "outputs")
    reported: List[tuple[str, str]] = []
    hooks = RunHooks(progress=lambda line: None, on_artifact=lambda run_id, name: reported.append((run_id, name)))
    return dev_runners.replay_run(None, settings, hooks), reported  # type: ignore[arg-type]


def test_replay_run_copies_the_folder_and_reports_each_stage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    saved = _saved_run(tmp_path / "saved" / "20261214T115305Z-mapping", ["viewer_model.json", "cad.json", "sizing.json"])

    view, reported = _replay(tmp_path, saved, monkeypatch)

    assert dev_runners.REPLAY_RUN_DIR_ENV == "ISR_FORGE_REPLAY_RUN_DIR"
    run_id = view.run_id
    assert run_id is not None and RUN_ID_PATTERN.match(run_id) and run_id.endswith("-replay")
    assert reported == [(run_id, "sizing.json"), (run_id, "cad.json"), (run_id, "viewer_model.json")]
    copy = tmp_path / "outputs" / run_id
    assert view.out_dir == copy
    assert (copy / "cad.json").read_text() == (saved / "cad.json").read_text()
    assert (saved / "cad.json").is_file()  # the saved run is left as it was


def test_replay_run_stage_files_are_in_pipeline_order() -> None:
    assert dev_runners.REPLAY_STAGE_FILES == ("sizing.json", "bom.json", "aero.json", "cad.json", "viewer_model.json",
                                              "viewer.html", "critic_log.json", "sitl_report.json", "cost.json",
                                              "design_report.md")


def test_replay_run_twice_in_one_second_gets_a_numbered_folder(tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    saved = _saved_run(tmp_path / "saved" / "run", ["sizing.json"])
    monkeypatch.setattr(dev_runners, "_utc_now", lambda: datetime(2026, 12, 20, 10, 15, 0, tzinfo=timezone.utc))

    ids = [_replay(tmp_path, saved, monkeypatch)[0].run_id for _ in range(3)]

    assert ids == ["20261220T101500Z-replay", "20261220T101500Z-replay-2", "20261220T101500Z-replay-3"]
    assert all(RUN_ID_PATTERN.match(run_id or "") for run_id in ids)


@pytest.mark.parametrize("setting", [None, "missing", "a-file"])
def test_replay_run_without_a_folder_names_the_setting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                       setting: Optional[str]) -> None:
    (tmp_path / "a-file").write_text("not a folder")
    if setting is None:
        monkeypatch.delenv(dev_runners.REPLAY_RUN_DIR_ENV, raising=False)
    else:
        monkeypatch.setenv(dev_runners.REPLAY_RUN_DIR_ENV, str(tmp_path / setting))
    hooks = RunHooks(progress=lambda line: None, on_artifact=lambda run_id, name: None)

    with pytest.raises(ValueError, match=dev_runners.REPLAY_RUN_DIR_ENV):
        dev_runners.replay_run(None, SimpleNamespace(outputs_root=tmp_path / "out"), hooks)  # type: ignore[arg-type]
    assert not (tmp_path / "out").exists()
