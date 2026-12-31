"""The history listing: built from run_summary.json and requirements.json only, newest first, 50 per page."""
import json
import logging
import shutil
import threading
from pathlib import Path
from typing import Any, Optional

from src import pipeline
import pytest

from src.ui.agent_service import AgentRunView
from tests.reference_designs import FPV7_SCOUT, G1_ELECTRIC_FW
from src.ui.presenters import form_defaults
from src.ui.run_index import list_runs
from src.ui.run_lineage import FORM_FROM_RUN
from tests.api_helpers import api_client, api_settings


def _write_run(root: Path, run_id: str, *, name: str = "Demo", summary: Optional[dict[str, Any]] = {"status": "converged"},
               requirements: Optional[dict[str, Any]] = None) -> Path:
    run_dir = root / run_id
    run_dir.mkdir(parents=True)
    sheet = requirements or G1_ELECTRIC_FW.model_copy(update={"mission_name": name}).model_dump(mode="json")
    (run_dir / "requirements.json").write_text(json.dumps(sheet))
    if summary is not None:
        (run_dir / "run_summary.json").write_text(json.dumps(summary))
    return run_dir


def test_runs_are_newest_first_from_summary_and_requirements(tmp_path):
    _write_run(tmp_path, "20261213T035849Z-a", summary={"status": "converged", "iterations": 1,
                                                       "run_stages": {"aero_cad": False, "sitl": False}})
    _write_run(tmp_path, "20261214T115305Z-b", summary={"status": "not_converged", "iterations": 8,
                                                       "run_stages": {"aero_cad": True, "sitl": True}})
    page = list_runs(tmp_path)
    assert [i.run_id for i in page.items] == ["20261214T115305Z-b", "20261213T035849Z-a"]
    assert (page.items[0].status_label, page.items[0].depth, page.items[0].iterations) == ("Does not close", "full", 8)
    assert page.items[1].created_utc == "2026-12-13T03:58:49Z" and (page.total, page.has_more) == (2, False)


def test_a_folder_without_summary_is_interrupted_or_running(tmp_path):
    _write_run(tmp_path, "20261214T115305Z-b", summary=None)
    assert list_runs(tmp_path).items[0].status == "interrupted"
    assert list_runs(tmp_path, active_run_id="20261214T115305Z-b").items[0].status == "running"


def test_cad_rerun_siblings_and_non_run_folders_are_skipped(tmp_path):
    _write_run(tmp_path, "20261214T115305Z-b")
    for suffix in (pipeline.FIRST_CAD_SUFFIX, pipeline.DISCARDED_CAD_SUFFIX):
        shutil.copytree(tmp_path / "20261214T115305Z-b", tmp_path / f"20261214T115305Z-b{suffix}")
    (tmp_path / "debug-roll").mkdir()
    (tmp_path / "20261214T115306Z-empty").mkdir()
    _write_run(tmp_path, "20261214T115307Z-fpv", requirements=FPV7_SCOUT.model_dump(mode="json"))
    assert [i.run_id for i in list_runs(tmp_path).items] == ["20261214T115305Z-b"]


def test_a_corrupt_folder_is_skipped_not_fatal(tmp_path):
    _write_run(tmp_path, "20261214T115305Z-b")
    _write_run(tmp_path, "20261214T115306Z-c")
    (tmp_path / "20261214T115306Z-c" / "run_summary.json").write_text("{oops")
    assert [i.run_id for i in list_runs(tmp_path).items] == ["20261214T115305Z-b"]


def test_pages_hold_fifty(tmp_path):
    for n in range(51):
        _write_run(tmp_path, f"20261214T{n:06d}Z-r")
    first, second = list_runs(tmp_path), list_runs(tmp_path, page=2)
    assert (len(first.items), first.has_more, len(second.items), second.has_more, first.total) == (50, True, 1, False, 51)
    assert list_runs(tmp_path, page=3).items == ()


def test_lineage_and_mission_names_come_back_verbatim(tmp_path):
    _write_run(tmp_path, "20261214T115305Z-b", name="[x](http://evil)\nsecond line",
               summary={"status": "converged", "lineage": {"parent_run_id": "20261213T035849Z-a",
                        "change_source": "chat", "change_set": {"label": "Longer <b>wing</b>"}}})
    item = list_runs(tmp_path).items[0]
    assert item.mission_name == "[x](http://evil)\nsecond line"
    assert item.parent_run_id == "20261213T035849Z-a" and item.change_label == "Longer <b>wing</b>"


def test_a_missing_outputs_root_lists_nothing(tmp_path):
    assert list_runs(tmp_path / "nope").total == 0


def test_the_endpoint_pages_and_validates(tmp_path, catalog):
    settings = api_settings(tmp_path, catalog)
    _write_run(settings.outputs_root, "20261214T115305Z-b")
    with api_client(settings) as client:
        body = client.get("/api/runs").json()
        assert body["items"][0]["run_id"] == "20261214T115305Z-b" and body["page_size"] == 50
        assert client.get("/api/runs?page=0").status_code == 422
        assert client.get("/api/runs?page=abc").status_code == 422
        assert client.get("/api/runs?page=99999999999999999999").status_code == 422
        assert client.get("/api/runs?page=2").json()["items"] == []


@pytest.mark.parametrize("status", ["<script>alert(1)</script>", "", 42, None])
def test_an_unknown_status_in_the_summary_reads_as_interrupted(tmp_path, status):
    _write_run(tmp_path, "20261214T115305Z-b", summary={"status": status})
    item = list_runs(tmp_path).items[0]
    assert (item.status, item.status_label) == ("interrupted", "Interrupted")


def test_a_symlinked_summary_or_requirements_file_skips_the_run(tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"status": "converged"}))
    runs = tmp_path / "runs"
    _write_run(runs, "20261214T115305Z-b")
    _write_run(runs, "20261214T115306Z-c", summary=None)
    (runs / "20261214T115306Z-c" / "run_summary.json").symlink_to(outside)
    _write_run(runs, "20261214T115307Z-d", summary=None)
    (runs / "20261214T115307Z-d" / "requirements.json").unlink()
    (runs / "20261214T115307Z-d" / "requirements.json").symlink_to(outside)
    assert [i.run_id for i in list_runs(runs).items] == ["20261214T115305Z-b"]


def test_a_symlinked_run_folder_is_skipped(tmp_path):
    runs, elsewhere = tmp_path / "runs", tmp_path / "elsewhere"
    _write_run(elsewhere, "20261214T115305Z-b")
    runs.mkdir()
    (runs / "20261214T115305Z-b").symlink_to(elsewhere / "20261214T115305Z-b")
    assert list_runs(runs).items == ()


def test_a_corrupt_folder_warns_once_not_on_every_request(tmp_path, caplog):
    _write_run(tmp_path, "20261214T115306Z-c")
    (tmp_path / "20261214T115306Z-c" / "run_summary.json").write_text("{oops")
    with caplog.at_level(logging.WARNING):
        list_runs(tmp_path)
        list_runs(tmp_path)
    assert len([r for r in caplog.records if "20261214T115306Z-c" in r.getMessage()]) == 1


def test_the_endpoint_marks_only_the_active_run_as_running(tmp_path, catalog):
    entered, gate = threading.Event(), threading.Event()
    settings = api_settings(tmp_path, catalog)
    active, stale = "20261214T115305Z-act", "20261214T115306Z-old"

    def runner(spec, settings, hooks):
        _write_run(settings.outputs_root, active, summary=None)
        hooks.on_artifact(active, "requirements.json")
        entered.set()
        gate.wait(10.0)
        return AgentRunView("converged", run_id=None)

    _write_run(settings.outputs_root, stale, summary=None)
    with api_client(settings, runner) as client:
        try:
            client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick"})
            assert entered.wait(10.0)
            rows = {i["run_id"]: i["status"] for i in client.get("/api/runs").json()["items"]}
        finally:
            gate.set()
    assert rows == {active: "running", stale: "interrupted"}


@pytest.mark.parametrize("written, status, label", [("ok", "ok", "Completed"), ("failed", "error", "Error")])
def test_summaries_written_by_the_pipeline_read_in_the_run_vocabulary(tmp_path, written, status, label):
    summary = pipeline._summary("20261214T115305Z-b", {"aero_cad": False, "sitl": False}, written)
    _write_run(tmp_path, "20261214T115305Z-b", summary=summary)
    item = list_runs(tmp_path).items[0]
    assert (item.status, item.status_label) == (status, label)  # the words the run detail uses


@pytest.mark.parametrize("stages, depth", [({"aero_cad": False, "sitl": False}, "quick"),
                                           ({"aero_cad": True, "sitl": False}, "full_no_flight"),
                                           ({"aero_cad": True, "sitl": True}, "full")])
def test_a_pipeline_summary_gives_its_depth_from_the_flat_stage_flags(tmp_path, stages, depth):
    _write_run(tmp_path, "20261214T115305Z-b", summary=pipeline._summary("20261214T115305Z-b", stages, "ok"))
    assert list_runs(tmp_path).items[0].depth == depth


def test_each_row_carries_its_change_text(tmp_path):
    _write_run(tmp_path, "20261214T115305Z-b", summary={"status": "converged", "lineage": {
        "parent_run_id": "20261213T035849Z-a", "change_source": "chat", "change_set": {"label": "Longer <b>wing</b>"}}})
    assert list_runs(tmp_path).items[0].change_text == "Longer <b>wing</b> (from run 20261213T035849Z-a, chat)"
    assert list_runs(tmp_path).items[0].to_json()["change_text"] == "Longer <b>wing</b> (from run 20261213T035849Z-a, chat)"


def test_a_described_run_reads_from_description(tmp_path):
    run_dir = _write_run(tmp_path, "20261214T115305Z-b")
    (run_dir / "origin.json").write_text(json.dumps({"kind": "description"}))
    item = list_runs(tmp_path).items[0]
    assert (item.change_text, item.parent_run_id) == ("from description", None)


def test_a_form_run_with_a_parent_lists_the_parent(tmp_path):
    parent = "20261213T035849Z-a"
    run_dir = _write_run(tmp_path, "20261214T115305Z-b")
    (run_dir / "origin.json").write_text(json.dumps({"kind": "form", "parent_run_id": parent}))
    item = list_runs(tmp_path).items[0]
    assert item.parent_run_id == parent and item.change_text == FORM_FROM_RUN.format(run_id=parent)


def test_a_run_without_origin_or_lineage_has_no_change_text(tmp_path):
    _write_run(tmp_path, "20261214T115305Z-b")
    assert list_runs(tmp_path).items[0].change_text is None


def test_a_bad_origin_file_is_skipped_and_warned_once(tmp_path, caplog):
    run_dir = _write_run(tmp_path, "20261214T115305Z-b")
    (run_dir / "origin.json").write_text(json.dumps({"kind": "bogus"}))
    with caplog.at_level(logging.WARNING):
        first, second = list_runs(tmp_path).items[0], list_runs(tmp_path).items[0]
    assert first.change_text is None and second.change_text is None
    assert len([r for r in caplog.records if "origin.json" in r.getMessage()]) == 1


def test_a_lineage_without_a_label_does_not_name_a_second_parent(tmp_path):
    origin_parent = "20261212T000000Z-z"
    run_dir = _write_run(tmp_path, "20261214T115305Z-b", summary={"status": "converged", "lineage": {
        "parent_run_id": "20261213T035849Z-a", "change_source": "chat", "change_set": {}}})
    (run_dir / "origin.json").write_text(json.dumps({"kind": "form", "parent_run_id": origin_parent}))
    item = list_runs(tmp_path).items[0]
    assert item.parent_run_id == "20261213T035849Z-a"
    assert origin_parent not in (item.change_text or "")


def test_an_oversized_origin_file_is_ignored_and_warned_once(tmp_path, caplog):
    run_dir = _write_run(tmp_path, "20261214T115305Z-b")
    (run_dir / "origin.json").write_text(json.dumps({"kind": "description"}) + " " * 100_000)
    with caplog.at_level(logging.WARNING):
        first, second = list_runs(tmp_path).items[0], list_runs(tmp_path).items[0]
    assert first.change_text is None and second.change_text is None
    assert len([r for r in caplog.records if "origin.json" in r.getMessage()]) == 1


def test_a_failed_row_carries_the_message_its_run_json_gives(tmp_path):
    from src.ui.run_folder import FAILED_RUN_MESSAGE, load_run_view
    _write_run(tmp_path, "20261214T115305Z-b", summary={"status": "failed"})
    _write_run(tmp_path, "20261213T035849Z-a")
    _write_run(tmp_path, "20261212T035849Z-c", summary=None)
    failed, done, stopped = list_runs(tmp_path).items
    assert failed.to_json()["message"] == FAILED_RUN_MESSAGE == load_run_view(tmp_path / failed.run_id).message
    assert done.to_json()["message"] is None and stopped.to_json()["message"] is None
