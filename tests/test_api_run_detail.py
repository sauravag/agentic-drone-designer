"""GET /api/runs/{id} (record, presenter tables, texts, files, raw chart arrays), whitelisted downloads and the
sandboxed viewer, against one real quick G1 run on the host."""
import json
import shutil
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from src.api.tables import cell_text, pairs, table
from src.ui.cost_presenters import GROUP_LABELS
from src.ui.examples import G1_ELECTRIC_FW
from src.ui.presenters import bom_rows, form_defaults, sizing_summary
from src.ui.results_summary import VERDICT_LABELS, verdict, weight_text
from src.ui.run_files import downloadable_files, resolve_download
from src.ui.run_folder import load_run_view
from tests.api_helpers import api_client, api_settings, job_events


@pytest.fixture(scope="module")
def quick_run(tmp_path_factory: pytest.TempPathFactory, catalog: Path) -> Iterator[tuple[TestClient, str, Path]]:
    """One quick G1 run through the API; yields (client, run_id, run_dir) with the client still open."""
    root = tmp_path_factory.mktemp("detail")
    with api_client(api_settings(root, catalog)) as client:
        job_id = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW),
                                                "depth": "quick"}).json()["job_id"]
        kind, done = job_events(client, job_id)[-1]
        assert kind == "done"
        yield client, done["run_id"], root / "outputs" / done["run_id"]


def _copy_run(run_dir: Path, run_id: str) -> Path:
    copy = run_dir.parent / run_id
    shutil.copytree(run_dir, copy)
    return copy


def _edit_summary(folder: Path, **changes: object) -> None:
    summary = json.loads((folder / "run_summary.json").read_text())
    (folder / "run_summary.json").write_text(json.dumps({**summary, **changes}))


def test_cell_text_only_prints():
    assert [cell_text(v) for v in (None, True, 3, 0.123, 1234.0, 2.5e-05, "x")] == \
        ["", "yes", "3", "0.123", "1234", "2.5e-05", "x"]


def test_tables_and_pairs_keep_the_presenter_order():
    assert table([{"A": 1, "B": None}, {"A": False, "B": "x"}]) == {"columns": ["A", "B"],
                                                                    "rows": [["1", ""], ["no", "x"]]}
    assert table([]) == {"columns": [], "rows": []}
    assert pairs([("MTOW", "12.30 kg")]) == {"columns": ["Item", "Value"], "rows": [["MTOW", "12.30 kg"]]}


def test_run_json_matches_the_folder(quick_run):
    client, run_id, run_dir = quick_run
    body = client.get(f"/api/runs/{run_id}").json()
    view = load_run_view(run_dir)
    assert body["record"]["sizing"] == json.loads((run_dir / "sizing.json").read_text())
    assert body["tables"]["bom"] == table(bom_rows(view.bom, view.cost))
    assert body["tables"]["sizing"] == pairs(sizing_summary(view.sizing))
    assert body["summary"]["verdict"]["label"] == VERDICT_LABELS[verdict(view).kind]
    assert body["summary"]["weight"] == weight_text(view) and body["depth"] == "quick"
    assert body["tables"]["aero"] is None and body["viewer_url"] is None  # quick: no aero/CAD
    assert body["origin"] == {"kind": "form", "parent_run_id": None}


def test_charts_copy_engine_values(quick_run):
    client, run_id, run_dir = quick_run
    charts = client.get(f"/api/runs/{run_id}").json()["charts"]
    sizing = json.loads((run_dir / "sizing.json").read_text())
    assert charts["mtow_kg"] == sizing["mtow_kg"]
    assert {r["item"]: r["mass_kg"] for r in charts["mass_budget"]} == {
        **sizing["empty_mass_breakdown"], "payload": sizing["payload_mass_kg"],
        "battery": sizing["battery_mass_kg"], "fuel": sizing["fuel_mass_kg"]}
    cost = json.loads((run_dir / "cost.json").read_text())
    lines = [line for group in charts["cost_by_group"] for line in group["lines"]]
    assert [(l["low_usd"], l["high_usd"]) for l in lines] == \
        [(c["cost_low_usd"], c["cost_high_usd"]) for g in GROUP_LABELS for c in cost["lines"] if c["group"] == g]
    assert charts["flight_trace"] is None and charts["sitl_attempts"] is None


def test_files_listed_are_downloadable(quick_run):
    client, run_id, run_dir = quick_run
    files = client.get(f"/api/runs/{run_id}").json()["files"]
    root = run_dir.resolve()
    assert {f["path"] for f in files} == {p.relative_to(root).as_posix() for p in downloadable_files(run_dir)}
    response = client.get(files[0]["url"])
    assert response.status_code == 200 and response.headers["content-disposition"].startswith("attachment")
    assert response.headers["x-content-type-options"] == "nosniff"


def test_downloads_carry_the_media_type_of_their_suffix(quick_run):
    client, run_id, _run_dir = quick_run
    response = client.get(f"/api/runs/{run_id}/files/requirements.json")
    assert response.headers["content-type"] == "application/json"
    assert response.headers["content-disposition"] == 'attachment; filename="requirements.json"'


def test_file_paths_outside_the_whitelist_are_404(quick_run, tmp_path):
    client, run_id, run_dir = quick_run
    (tmp_path / "secret.json").write_text("{}")
    (run_dir / "planted.json").symlink_to(tmp_path / "secret.json")
    # httpx folds a literal "a/../b" to "b" before sending (a listed file, rightly 200), so the dot segment inside a
    # path goes percent-encoded to reach the server unfolded
    for path in ("../../secret.json", "%2e%2e/%2e%2e/secret.json", "/etc/passwd", "planted.json",
                 "assumptions.json/%2e%2e/requirements.json", "design.zip"):
        assert client.get(f"/api/runs/{run_id}/files/{path}").status_code == 404
    for bad_id in ("..", f"{run_id}.first-cad", "debug-roll"):
        assert client.get(f"/api/runs/{bad_id}").status_code == 404
    (run_dir / "planted.json").unlink()


def test_resolve_download_is_equality_with_the_listing(quick_run, tmp_path):
    _client, _run_id, run_dir = quick_run
    assert resolve_download(run_dir, "requirements.json") == run_dir.resolve() / "requirements.json"
    for relative in ("./requirements.json", "kit/../requirements.json", str(run_dir / "requirements.json"), ""):
        assert resolve_download(run_dir, relative) is None
    assert resolve_download(tmp_path / "gone", "requirements.json") is None


def test_the_viewer_is_sandboxed(quick_run):
    client, run_id, run_dir = quick_run
    (run_dir / "viewer.html").write_text("<html><script>1</script></html>")
    response = client.get(f"/api/runs/{run_id}/viewer")
    assert response.headers["content-security-policy"] == "sandbox allow-scripts; frame-ancestors 'self'"
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get(f"/api/runs/{run_id}").json()["viewer_url"] == f"/api/runs/{run_id}/viewer"
    (run_dir / "viewer.html").unlink()


def test_a_missing_or_linked_viewer_is_404(quick_run, tmp_path):
    client, run_id, run_dir = quick_run
    assert client.get(f"/api/runs/{run_id}/viewer").status_code == 404
    (tmp_path / "page.html").write_text("<html></html>")
    (run_dir / "viewer.html").symlink_to(tmp_path / "page.html")
    assert client.get(f"/api/runs/{run_id}/viewer").status_code == 404
    assert client.get(f"/api/runs/{run_id}").json()["viewer_url"] is None
    (run_dir / "viewer.html").unlink()


def test_an_interrupted_run_opens_without_a_verdict(quick_run):
    client, run_id, run_dir = quick_run
    copy = run_dir.parent / "20261214T000000Z-copy"
    shutil.copytree(run_dir, copy)
    (copy / "run_summary.json").unlink()
    body = client.get("/api/runs/20261214T000000Z-copy").json()
    assert body["status"] == "interrupted" and body["summary"] is None and body["tables"]["sizing"] is not None


def test_a_report_path_outside_the_folder_opens_without_a_report(quick_run):
    client, _run_id, run_dir = quick_run
    _edit_summary(_copy_run(run_dir, "20261214T000001Z-escape"), report="../../outside.md")
    response = client.get("/api/runs/20261214T000001Z-escape")
    assert response.status_code == 200 and response.json()["report_markdown"] is None


def test_user_text_in_the_run_json_is_defanged(quick_run):
    client, _run_id, run_dir = quick_run
    copy = _copy_run(run_dir, "20261214T000002Z-hostile")
    _edit_summary(copy, warnings=["[x](http://evil)\nnext"], assumption_notes=["<b>bold</b>"])
    (copy / "design_chat.json").write_text(json.dumps({"messages": [{"role": "user", "text": "![](http://e)"}]}))
    body = client.get("/api/runs/20261214T000002Z-hostile").json()
    assert body["texts"]["warnings"] == ["\\[x\\](http://evil) next"]
    assert body["texts"]["assumptions"] == ["&lt;b>bold&lt;/b>"]
    assert body["chat"] == [{"role": "user", "text": "!\\[\\](http://e)"}]


def test_an_unsupported_folder_is_404(quick_run):
    client, _run_id, run_dir = quick_run
    (run_dir.parent / "20261214T000003Z-empty").mkdir()
    assert client.get("/api/runs/20261214T000003Z-empty").status_code == 404
