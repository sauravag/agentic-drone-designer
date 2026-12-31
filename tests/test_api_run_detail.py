"""GET /api/runs/{id} (record, presenter tables, texts, files, raw chart arrays), whitelisted downloads and the
sandboxed viewer, against one real quick G1 run on the host."""
import gc
import json
import os
import shutil
import threading
from pathlib import Path
from typing import Final

import pytest

from src.agent.design_chat import ChatMessage, WhatIfResult
from src.agent.evaluator import Evaluation
from src.api import routes_runs, run_detail
from src.api.tables import cell_text, pairs, table
from src.schemas.kit_files import BUILD_SHEET_FILE, KIT_SUBDIR
from src.ui.agent_service import AgentRunView
from src.ui.design_archive import DesignRecord, OutsideRunFolderError
from src.ui.cost_presenters import GROUP_LABELS
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.presenters import bom_rows, form_defaults, sizing_summary
from src.ui.results_summary import VERDICT_LABELS, verdict, weight_text
from src.ui.run_files import downloadable_files, open_run_file, resolve_download
from src.schemas.changes import ChangeSet
from src.ui.chat_store import write_chat
from src.ui.chat_text import WHAT_IF_COLUMNS
from src.ui.explore_store import write_explored
from src.ui.run_folder import STATUS_LABELS, OriginRecord, load_run_view, write_origin
from tests.api_helpers import api_client, api_settings, copy_run, edit_summary

HANG_LIMIT_S: Final[float] = 5.0  # a blocked open on a FIFO would never return
VIEWER_CSP: Final[str] = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' data:; "
                          "style-src 'unsafe-inline'; img-src data: blob:")
CSP_KEYWORDS: Final[frozenset[str]] = frozenset({"'none'", "'unsafe-inline'", "data:", "blob:", "allow-scripts"})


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
    client, original_id, original_dir = quick_run
    run_id = "20261214T000010Z-planted"
    run_dir = copy_run(original_dir, run_id)
    (tmp_path / "secret.json").write_text("{}")
    (run_dir / "planted.json").symlink_to(tmp_path / "secret.json")
    # httpx folds a literal "a/../b" to "b" before sending (a listed file, rightly 200), so the dot segment inside a
    # path goes percent-encoded to reach the server unfolded
    for path in ("../../secret.json", "%2e%2e/%2e%2e/secret.json", "/etc/passwd", "planted.json",
                 "assumptions.json/%2e%2e/requirements.json", "design.zip", "%252e%252e/%252e%252e/secret.json",
                 "%252e%252e%252frequirements.json"):
        assert client.get(f"/api/runs/{run_id}/files/{path}").status_code == 404
    for bad_id in ("..", f"{original_id}.first-cad", "debug-roll"):
        assert client.get(f"/api/runs/{bad_id}").status_code == 404


def test_resolve_download_is_equality_with_the_listing(quick_run, tmp_path):
    _client, _run_id, run_dir = quick_run
    assert resolve_download(run_dir, "requirements.json") == run_dir.resolve() / "requirements.json"
    for relative in ("./requirements.json", "kit/../requirements.json", str(run_dir / "requirements.json"), ""):
        assert resolve_download(run_dir, relative) is None
    assert resolve_download(tmp_path / "gone", "requirements.json") is None


def test_the_viewer_is_sandboxed(quick_run):
    client, _run_id, original_dir = quick_run
    run_id = "20261214T000011Z-viewer"
    (copy_run(original_dir, run_id) / "viewer.html").write_text("<html><script>1</script></html>")
    response = client.get(f"/api/runs/{run_id}/viewer")
    assert response.headers["content-security-policy"] == VIEWER_CSP
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.text == "<html><script>1</script></html>"
    assert client.get(f"/api/runs/{run_id}").json()["viewer_url"] == f"/api/runs/{run_id}/viewer"


def test_the_viewer_csp_names_no_host():
    csp = routes_runs.VIEWER_HEADERS["Content-Security-Policy"]
    sources = [token for directive in csp.split(";") for token in directive.split()[1:]]
    assert sources and set(sources) <= CSP_KEYWORDS  # no http(s) host, no wildcard, no 'self'


def test_a_missing_or_linked_viewer_is_404(quick_run, tmp_path):
    client, _run_id, original_dir = quick_run
    run_id = "20261214T000012Z-linked"
    run_dir = copy_run(original_dir, run_id)
    assert client.get(f"/api/runs/{run_id}/viewer").status_code == 404
    (tmp_path / "page.html").write_text("<html></html>")
    (run_dir / "viewer.html").symlink_to(tmp_path / "page.html")
    assert client.get(f"/api/runs/{run_id}/viewer").status_code == 404
    assert client.get(f"/api/runs/{run_id}").json()["viewer_url"] is None


def _bounded(call):
    """`call()` in a thread; fails the test (instead of hanging it) when it has not returned in HANG_LIMIT_S."""
    result: list = []
    worker = threading.Thread(target=lambda: result.append(call()), daemon=True)
    worker.start()
    worker.join(HANG_LIMIT_S)
    assert not worker.is_alive(), "blocked on a FIFO"
    return result[0]


def test_a_fifo_viewer_is_404_without_hanging(quick_run):
    client, _run_id, original_dir = quick_run
    run_id = "20261214T000013Z-fifo"
    os.mkfifo(copy_run(original_dir, run_id) / "viewer.html")
    assert _bounded(lambda: client.get(f"/api/runs/{run_id}/viewer").status_code) == 404


def test_a_viewer_swapped_for_a_fifo_after_the_check_is_404(quick_run, monkeypatch):
    client, _run_id, original_dir = quick_run
    run_id = "20261214T000014Z-fifo-swap"
    run_dir = copy_run(original_dir, run_id)
    (run_dir / "viewer.html").write_text("<html></html>")
    real_open = routes_runs.open_run_file

    def swap_then_open(out_dir: Path, relative: str):
        (run_dir / "viewer.html").unlink()
        os.mkfifo(run_dir / "viewer.html")
        return real_open(out_dir, relative)

    monkeypatch.setattr(routes_runs, "open_run_file", swap_then_open)
    assert _bounded(lambda: client.get(f"/api/runs/{run_id}/viewer").status_code) == 404


def test_a_download_swapped_for_a_symlink_after_listing_is_404(quick_run, tmp_path, monkeypatch):
    client, _run_id, original_dir = quick_run
    run_id = "20261214T000015Z-swap"
    run_dir = copy_run(original_dir, run_id)
    (tmp_path / "secret.json").write_text('{"secret": true}')
    real_resolve = routes_runs.resolve_download

    def resolve_then_swap(out_dir: Path, relative: str):
        found = real_resolve(out_dir, relative)
        (run_dir / "requirements.json").unlink()
        (run_dir / "requirements.json").symlink_to(tmp_path / "secret.json")
        return found

    monkeypatch.setattr(routes_runs, "resolve_download", resolve_then_swap)
    assert client.get(f"/api/runs/{run_id}/files/requirements.json").status_code == 404


def test_a_kit_subfolder_file_downloads(quick_run):
    client, _run_id, original_dir = quick_run
    run_id = "20261214T000016Z-kit"
    kit = copy_run(original_dir, run_id) / KIT_SUBDIR
    kit.mkdir()
    (kit / BUILD_SHEET_FILE).write_text("build sheet")
    files = {f["path"]: f for f in client.get(f"/api/runs/{run_id}").json()["files"]}
    entry = files[f"{KIT_SUBDIR}/{BUILD_SHEET_FILE}"]
    response = client.get(entry["url"])
    assert response.status_code == 200 and response.text == "build sheet"
    assert response.headers["content-length"] == str(entry["size_bytes"])
    assert response.headers["content-disposition"] == f'attachment; filename="{BUILD_SHEET_FILE}"'


def test_open_run_file_refuses_links_fifos_and_escapes(quick_run, tmp_path):
    _client, _run_id, original_dir = quick_run
    run_dir = copy_run(original_dir, "20261214T000017Z-open")
    opened = open_run_file(run_dir, "requirements.json")
    assert opened is not None and opened.size == (run_dir / "requirements.json").stat().st_size
    os.close(opened.fd)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "x.json").write_text("{}")
    (run_dir / "linked").symlink_to(outside)
    (run_dir / "leaf.json").symlink_to(outside / "x.json")
    os.mkfifo(run_dir / "pipe.json")
    for relative in ("linked/x.json", "leaf.json", "pipe.json", "missing.json", "requirements.json/x",
                     "../x.json", "./requirements.json", "", "kit//x"):
        assert _bounded(lambda: open_run_file(run_dir, relative)) is None, relative


def test_an_interrupted_run_opens_without_a_verdict(quick_run):
    client, run_id, run_dir = quick_run
    copy = run_dir.parent / "20261214T000000Z-copy"
    shutil.copytree(run_dir, copy)
    (copy / "run_summary.json").unlink()
    body = client.get("/api/runs/20261214T000000Z-copy").json()
    assert body["status"] == "interrupted" and body["summary"] is None and body["tables"]["sizing"] is not None


@pytest.mark.parametrize("written, status, has_summary", [
    ("converged", "converged", True), ("not_converged", "not_converged", True),
    ("converged_sitl_failed", "converged_sitl_failed", True), ("ok", "ok", True),
    ("failed", "error", False), ("<b>bogus</b>", "interrupted", False)])
def test_the_list_and_the_detail_use_the_same_status_words(quick_run, written, status, has_summary):
    client, _run_id, run_dir = quick_run
    run_id = f"20261214T000010Z-status-{''.join(c for c in written if c.isalpha())}"
    edit_summary(copy_run(run_dir, run_id), status=written)
    detail = client.get(f"/api/runs/{run_id}").json()
    listed = {item["run_id"]: item for item in client.get("/api/runs").json()["items"]}[run_id]
    assert detail["status"] == listed["status"] == status
    assert listed["status_label"] == STATUS_LABELS[status]
    assert (detail["summary"] is not None) == has_summary
    if status == "ok":  # a completed pipeline run: the list's word is the verdict's label
        assert detail["summary"]["verdict"]["label"] == STATUS_LABELS["ok"]


def test_a_report_path_outside_the_folder_opens_without_a_report(quick_run):
    client, _run_id, run_dir = quick_run
    edit_summary(copy_run(run_dir, "20261214T000001Z-escape"), report="../../outside.md")
    response = client.get("/api/runs/20261214T000001Z-escape")
    assert response.status_code == 200 and response.json()["report_markdown"] is None


def test_user_text_in_the_run_json_comes_back_verbatim(quick_run):
    client, _run_id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T000002Z-hostile")
    edit_summary(copy, warnings=["[x](http://evil)\nnext"], assumption_notes=["<b>bold</b>"],
                  non_convergence="did not close \\ *x*")
    (copy / "design_chat.json").write_text(json.dumps({"messages": [{"role": "designer", "text": "![](http://e)"}]}))
    body = client.get("/api/runs/20261214T000002Z-hostile").json()
    assert body["texts"]["warnings"] == ["[x](http://evil)\nnext"]
    assert body["texts"]["assumptions"] == ["<b>bold</b>"]
    assert body["texts"]["non_convergence"] == "did not close \\ *x*"
    assert body["chat"][0]["text"] == "![](http://e)"


def test_verdict_fixes_and_bullets_come_back_verbatim(quick_run):
    client, _run_id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T000004Z-fixes")
    (copy / "sizing.json").unlink()  # a refusal: the verdict lists the closing options
    edit_summary(copy, status="not_converged")
    label = "Try <b>[x](http://e)</b> \\ *y*"
    change = {"label": label, "requirements": {}, "assumptions": {}, "knobs": {}}
    (copy / "options.json").write_text(json.dumps([{"closes": True, "result": {"mtow_kg": 2.5, "dod_group": 1},
                                                    "change": change}]))
    body = client.get("/api/runs/20261214T000004Z-fixes").json()
    assert body["summary"]["verdict"]["fixes"] == [label]


def test_an_unsupported_folder_is_404(quick_run):
    client, _run_id, run_dir = quick_run
    (run_dir.parent / "20261214T000003Z-empty").mkdir()
    assert client.get("/api/runs/20261214T000003Z-empty").status_code == 404


def test_a_record_outside_the_folder_is_404_but_a_bug_is_500(quick_run, monkeypatch):
    client, run_id, _run_dir = quick_run

    def outside(_view):
        raise OutsideRunFolderError("model.step is outside the run folder")

    def invalid(_view):
        return DesignRecord.model_validate({})  # a ValidationError: a bug, not a missing run

    monkeypatch.setattr(run_detail, "design_record", outside)
    assert client.get(f"/api/runs/{run_id}").status_code == 404
    monkeypatch.setattr(run_detail, "design_record", invalid)
    response = client.get(f"/api/runs/{run_id}")
    assert (response.status_code, response.json()["error"]) == (500, "internal")


def _running(tmp_path: Path, catalog: Path, run_id: str, write_requirements: bool) -> dict:
    """GET /api/runs/{run_id} while a fake design holds the worker with `run_id` as its folder."""
    entered, gate = threading.Event(), threading.Event()
    settings = api_settings(tmp_path, catalog)

    def runner(spec, settings, hooks):
        run_dir = settings.outputs_root / run_id
        run_dir.mkdir(parents=True)
        if write_requirements:
            (run_dir / "requirements.json").write_text(G1_ELECTRIC_FW.model_dump_json())
        hooks.on_artifact(run_id, "requirements.json")
        entered.set()
        gate.wait(HANG_LIMIT_S)
        return AgentRunView("converged", run_id=None)

    with api_client(settings, runner) as client:
        try:
            client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick"})
            assert entered.wait(HANG_LIMIT_S)
            response = client.get(f"/api/runs/{run_id}")
        finally:
            gate.set()
    assert response.status_code == 200
    return response.json()


def test_the_active_run_reads_running(tmp_path, catalog):
    body = _running(tmp_path, catalog, "20261214T000020Z-live", write_requirements=True)
    assert body["status"] == "running" and body["summary"] is None
    assert body["record"]["requirements"]["mission_name"] == G1_ELECTRIC_FW.mission_name


def test_the_active_run_before_its_requirements_reads_running(tmp_path, catalog):
    body = _running(tmp_path, catalog, "20261214T000021Z-early", write_requirements=False)
    assert (body["run_id"], body["status"], body["record"], body["files"]) == \
        ("20261214T000021Z-early", "running", None, [])
    assert body["options"] is None


def _invalid_record(_view):
    return DesignRecord.model_validate({})  # a ValidationError, as a half-written stage file could raise


def test_a_half_written_active_run_reads_running_not_500(tmp_path, catalog, monkeypatch):
    monkeypatch.setattr(run_detail, "design_record", _invalid_record)
    body = _running(tmp_path, catalog, "20261214T000022Z-partial", write_requirements=True)
    assert (body["status"], body["record"]) == ("running", None)


def test_an_unstarted_download_closes_its_descriptor(quick_run):
    _client, _run_id, run_dir = quick_run
    opened = open_run_file(run_dir, "requirements.json")
    response = routes_runs._stream(opened, "application/json", {})
    del response
    gc.collect()
    with pytest.raises(OSError):
        os.fstat(opened.fd)  # EBADF: closed although the body was never iterated


def test_a_streamed_download_closes_its_descriptor_once(quick_run, monkeypatch):
    client, run_id, _run_dir = quick_run
    closed: list[int] = []
    real_close = routes_runs.close_fd

    def counting_close(fd: int) -> None:
        closed.append(fd)
        real_close(fd)

    monkeypatch.setattr(routes_runs, "close_fd", counting_close)
    assert client.get(f"/api/runs/{run_id}/files/requirements.json").status_code == 200
    gc.collect()
    assert len(closed) == 1


def test_api_run_detail_returns_the_new_tables_verbatim(quick_run):
    """Gust-flutter Task 16: the structure and gust-flight tables are the presenter rows, verbatim; a run without a kit
    or the gust cases (here the quick run) has both as null."""
    from src.ui import presenters
    from tests.gate_fixtures import cad_artifacts
    from tests.test_gust_presenters import CHECKS, _fcs, _nine

    client, run_id, _ = quick_run
    body = client.get(f"/api/runs/{run_id}").json()
    assert body["tables"]["structure"] is None and body["tables"]["gust_flight"] is None
    assert body["texts"]["structure_estimates"] is None and body["texts"]["gust_characterisation"] is None
    view = AgentRunView("converged", cad=cad_artifacts(structure_checks=CHECKS), fcs=_fcs(*_nine()))
    tables, texts = run_detail._tables(view), run_detail._texts(view)
    assert tables["structure"] == table(presenters.structure_rows(CHECKS, n_limit=view.fabrication.n_limit))
    assert tables["gust_flight"] == table(presenters.gust_case_rows(view.fcs))
    assert texts["structure_estimates"] == list(presenters.structure_estimates(None))
    assert texts["gust_characterisation"] == presenters.gust_flight_note(view.fcs)


def test_a_kit_record_without_structure_checks_has_a_null_structure_table():
    """Review minor 9: a CAD record without `structure_checks` (no kit, or saved before them) gives null."""
    from tests.gate_fixtures import cad_artifacts

    view = AgentRunView("converged", cad=cad_artifacts())
    assert run_detail._tables(view)["structure"] is None
    assert run_detail._texts(view)["structure_estimates"] is None
WEB_FIXTURES: Final[Path] = Path(__file__).resolve().parent.parent / "web" / "src" / "test" / "fixtures"
WEB_FIXTURE: Final[Path] = WEB_FIXTURES / "run_detail.json"
TRACE_SAMPLE_KEYS: Final[frozenset[str]] = frozenset({"t_s", "roll_deg", "pitch_deg"})  # the quick run has no flight


def _key_sets(items: list) -> set[frozenset[str]]:
    return {frozenset(item) for item in items}


def _first(items: list, what: str) -> dict:
    assert items, f"the quick run emitted no {what}; the parity check would be vacuous"
    return items[0]


def _real_chat_run(client, run_dir: Path) -> dict:
    """The JSON of a quick-run copy given an airframe summary, a saved two-message chat and an origin."""
    copy = copy_run(run_dir, "20261214T000009Z-parity")
    edit_summary(copy, explorer_mode="airframe")
    log = json.loads((copy / "critic_log.json").read_text()) if (copy / "critic_log.json").exists() else [{}]
    log[-1] = {**log[-1], "gates": [{"name": "reserve", "detail": "20 % short", "passed": False}]}
    (copy / "critic_log.json").write_text(json.dumps(log))
    hours = load_run_view(copy).requirements.endurance_hours
    change = ChangeSet.model_validate({"label": "More", "requirements": {"endurance_hours": hours + 1},
                                       "assumptions": {}, "knobs": {}})
    result = WhatIfResult(change, Evaluation(True, 4.2, 2, "electric", 0.8, 3.4, ""), None)
    write_chat(copy, copy.name, (ChatMessage(role="designer", text="more?"),
                                 ChatMessage(role="agent", text="yes", what_ifs=(result,), proposal=change, rounds=1)))
    write_origin(copy, OriginRecord(kind="form", parent_run_id="20261214T000008Z-parent"))
    return client.get(f"/api/runs/{copy.name}").json()


def _real_explored_run(client, run_dir: Path) -> dict:
    """The JSON of a quick-run copy with one closing and one failing alternative in its explore.json."""
    copy = copy_run(run_dir, "20261214T000011Z-explored")
    change = {"label": "x", "requirements": {"endurance_hours": 1.0}, "assumptions": {}, "knobs": {}}
    write_explored(copy, copy.name, [
        {"closes": True, "change": change, "result": {"mtow_kg": 2.5, "dod_group": 1}, "mtow_saved_kg": 0.6},
        {"closes": False, "change": change, "result": {"reason": "too heavy"}}])
    return client.get(f"/api/runs/{copy.name}").json()


def test_the_web_fixture_has_the_servers_option_keys(quick_run):
    client, _run_id, run_dir = quick_run
    real_run = _real_explored_run(client, run_dir)
    real = real_run["options"]
    fixture = json.loads(WEB_FIXTURE.read_text(encoding="utf-8"))["options"]
    assert set(fixture) == set(real) and fixture["closure"] is None and fixture["can_explore"] is True
    panel, real_panel = fixture["alternatives"], real["alternatives"]
    assert set(panel) == set(real_panel)
    assert _key_sets(panel["cards"]) == {frozenset(_first(real_panel["cards"], "option cards"))}
    assert set(panel["cards"][0]["change"]) == set(real_panel["cards"][0]["change"])
    assert panel["others"] and {type(line) for line in panel["others"]} == {type(line) for line in real_panel["others"]}
    fixture_chips = json.loads(WEB_FIXTURE.read_text(encoding="utf-8"))["suggestions"]
    review = next(chip for chip in fixture_chips if chip["kind"] == "review")
    real_review = _first([c for c in real_run["suggestions"] if c["kind"] == "review"], "review chips")
    assert set(review) == set(real_review) and set(review["change"]) == set(real_review["change"])


def test_the_web_fixture_has_the_servers_keys(quick_run):
    client, run_id, run_dir = quick_run
    real_chat = _real_chat_run(client, run_dir)
    real, fixture = client.get(f"/api/runs/{run_id}").json(), json.loads(WEB_FIXTURE.read_text(encoding="utf-8"))
    assert set(fixture) == set(real)
    for section in ("summary", "texts", "charts", "tables"):
        assert set(fixture[section]) == set(real[section]), section
    assert set(fixture["summary"]["verdict"]) == set(real["summary"]["verdict"])
    for key in ("kpis", "gates"):
        assert _key_sets(fixture["summary"][key]) == {frozenset(_first(real["summary"][key], key))}
    assert _key_sets(fixture["files"]) == {frozenset(_first(real["files"], "files"))}
    assert fixture["stages"], "the fixture has no stage cards"
    assert _key_sets(fixture["stages"]) == {frozenset(_first(real["stages"], "stage cards"))}
    charts, real_charts = fixture["charts"], real["charts"]
    assert _key_sets(charts["cost_by_group"]) == {frozenset(_first(real_charts["cost_by_group"], "cost groups"))}
    assert _key_sets(charts["mass_budget"]) == {frozenset(_first(real_charts["mass_budget"], "mass items"))}
    assert charts["flight_trace"] and _key_sets(charts["flight_trace"]) == {TRACE_SAMPLE_KEYS}
    for name, fixture_table in fixture["tables"].items():
        assert set(fixture_table) == {"columns", "rows"}, name
    for name, real_table in real["tables"].items():  # a table the quick run lacks (None) is only shape-checked above
        if real_table is not None:
            assert set(fixture["tables"][name]) == set(real_table), name
    assert set(fixture["summary"]["asked_got"]) == set(_first([real["summary"]["asked_got"]], "asked_got"))
    assert set(fixture["origin"]) == set(real_chat["origin"]) == {"kind", "parent_run_id"}
    assert {m["role"] for m in fixture["chat"]} == {"designer", "agent"}
    assert _key_sets(fixture["chat"]) == {frozenset(_first(real_chat["chat"], "chat messages"))}
    agent = next(m for m in fixture["chat"] if m["role"] == "agent")
    real_agent = next(m for m in real_chat["chat"] if m["role"] == "agent")
    assert agent["what_ifs"]["columns"] == list(WHAT_IF_COLUMNS) == real_agent["what_ifs"]["columns"]
    assert set(agent["what_ifs"]) == set(real_agent["what_ifs"])
    assert {len(row) for row in agent["what_ifs"]["rows"]} == {len(row) for row in real_agent["what_ifs"]["rows"]}
    assert set(agent["proposal"]) == set(real_agent["proposal"])
    assert set(agent["proposal"]["change"]) == set(real_agent["proposal"]["change"])
    assert set(fixture["chat_info"]) == set(real["chat_info"])
    fixture_opening, real_opening = fixture["chat_info"]["opening"], real_chat["chat_info"]["opening"]
    assert set(fixture_opening) == set(real_opening) == {"heading", "gates", "knobs"}
    assert _key_sets(fixture_opening["gates"]) == {frozenset(_first(real_opening["gates"], "opening gates"))}
    assert set(fixture["lineage"]) == set(_first([real_chat["lineage"]], "lineage"))
    real_chips = {chip["kind"]: chip for chip in real_chat["suggestions"]}
    assert set(real_chips) == {"chat", "explore"}, "the quick run did not give a gate chip and an explore chip"
    for chip in fixture["suggestions"]:
        if chip["kind"] != "review":
            assert set(chip) == set(real_chips[chip["kind"]]), chip["kind"]
    assert {chip["kind"] for chip in fixture["suggestions"]} == {"chat", "explore", "review"}


def test_the_web_fixture_has_what_the_client_tests_need():
    paths = (WEB_FIXTURE, WEB_FIXTURES / "job_events.json")
    fixture, events = (json.loads(p.read_text(encoding="utf-8")) for p in paths)
    assert fixture["run_id"] == events[-1]["data"]["run_id"]
    assert any("<img src=x onerror=alert(1)>" in cell for row in fixture["tables"]["bom"]["rows"] for cell in row)
    assert "&lt;img" in fixture["report_markdown"] and "|---" in fixture["report_markdown"]
    assert [c["tone"] for c in fixture["stages"] if c["stage"] == "check"] == ["fail", "ok"]


def test_the_run_json_carries_chips_for_a_failed_gate_and_the_explore_offer(quick_run):
    client, _run_id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T000012Z-chips")
    log = json.loads((copy / "critic_log.json").read_text()) if (copy / "critic_log.json").exists() else [{}]
    log[-1] = {**log[-1], "gates": [{"name": "reserve", "detail": "20 % short", "passed": False}]}
    (copy / "critic_log.json").write_text(json.dumps(log))
    chips = client.get(f"/api/runs/{copy.name}").json()["suggestions"]
    assert chips == [{"kind": "chat", "text": "What would close Energy reserve?",
                      "message": "What would close Energy reserve?"},
                     {"kind": "explore", "text": "Explore lighter alternatives"}]


def test_the_active_run_has_no_chips(tmp_path, catalog, quick_run):
    client, run_id, _run_dir = quick_run
    assert client.get(f"/api/runs/{run_id}").json()["suggestions"]  # the same design, finished, has some
    assert run_detail.running_placeholder("20261214T000030Z-live")["suggestions"] == []
    body = _running(tmp_path, catalog, "20261214T000031Z-live", write_requirements=True)
    assert body["suggestions"] == []


def test_an_old_run_without_an_explorer_mode_shows_its_closing_options_and_review_chips(quick_run):
    client, _run_id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T000040Z-oldshape")
    (copy / "sizing.json").unlink()
    summary = json.loads((copy / "run_summary.json").read_text())
    summary.pop("explorer_mode", None)
    (copy / "run_summary.json").write_text(json.dumps({**summary, "status": "not_converged"}))
    change = {"label": "Longer", "requirements": {"endurance_hours": 1.5}, "assumptions": {}, "knobs": {}}
    (copy / "options.json").write_text(json.dumps([{"closes": True, "result": {"mtow_kg": 2.5, "dod_group": 1},
                                                    "change": change, "group_drop": 0, "lever": "endurance",
                                                    "mtow_saved_kg": 0.5, "relative_change": 0.2}]))
    body = client.get(f"/api/runs/{copy.name}").json()
    assert body["options"]["closure"] is not None and len(body["options"]["closure"]["cards"]) == 1
    reviews = [chip for chip in body["suggestions"] if chip["kind"] == "review"]
    assert len(reviews) == 1 and reviews[0]["text"].startswith("Review: Endurance (h) ")
