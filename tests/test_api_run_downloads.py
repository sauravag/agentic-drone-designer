"""GET /api/runs/{id}/archive (Streamlit's zip) and /viewer?download=true (viewer.html as a file)."""
import asyncio
import io
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Final, NoReturn

import pytest

from src.api import routes_runs
from src.api.jobs import JobManager
from src.api.run_detail import running_placeholder
from src.api.routes_runs import ARCHIVE_UNAVAILABLE_MESSAGE, RUN_STILL_WRITING_MESSAGE, VIEWER_CSP
from src.ui.design_archive import OutsideRunFolderError, build_zip, zip_name
from src.ui.run_folder import load_run_view
from tests.api_helpers import copy_run

VIEWER_HTML: Final[str] = "<html><script>1</script></html>"


def _raise(exc: Exception) -> Callable[..., NoReturn]:
    def boom(*_args: Any, **_kwargs: Any) -> NoReturn:
        raise exc
    return boom


def test_the_archive_is_the_streamlit_zip(quick_run):
    client, run_id, run_dir = quick_run
    response, view = client.get(f"/api/runs/{run_id}/archive"), load_run_view(run_dir)
    assert response.status_code == 200 and response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == f'attachment; filename="{zip_name(view)}"'
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert names == zipfile.ZipFile(io.BytesIO(build_zip(view))).namelist() and f"{run_id}/design.json" in names


def test_the_archive_of_the_active_run_is_409(quick_run, monkeypatch):
    client, run_id, _ = quick_run
    monkeypatch.setattr(JobManager, "active_run_id", lambda self: run_id)
    response = client.get(f"/api/runs/{run_id}/archive")
    assert (response.status_code, response.json()["error"]) == (409, "busy")
    assert response.json()["message"] == RUN_STILL_WRITING_MESSAGE


def test_an_unknown_or_unzippable_run_is_404(quick_run, monkeypatch):
    client, run_id, _ = quick_run
    assert client.get("/api/runs/20000101T000000Z-nope/archive").status_code == 404
    monkeypatch.setattr(routes_runs, "write_zip", _raise(OutsideRunFolderError("x")))
    response = client.get(f"/api/runs/{run_id}/archive")
    assert (response.status_code, response.json()["message"]) == (404, ARCHIVE_UNAVAILABLE_MESSAGE)


def test_a_run_folder_that_vanishes_or_a_member_that_cannot_be_read_is_404(quick_run, monkeypatch):
    client, run_id, _ = quick_run
    for exc in (FileNotFoundError("gone"), PermissionError("denied")):
        monkeypatch.setattr(routes_runs, "write_zip", _raise(exc))
        response = client.get(f"/api/runs/{run_id}/archive")
        assert (response.status_code, response.json()["message"]) == (404, ARCHIVE_UNAVAILABLE_MESSAGE)


def test_an_unreadable_member_file_is_404_not_500(quick_run):
    client, original_id, original_dir = quick_run
    run_id = "20261214T000021Z-unreadable"
    (copy_run(original_dir, run_id) / "notes.txt").write_text("x")
    (original_dir.parent / run_id / "notes.txt").chmod(0)
    try:
        response = client.get(f"/api/runs/{run_id}/archive")
        if os.access(original_dir.parent / run_id / "notes.txt", os.R_OK):
            pytest.skip("running as a user that ignores file modes")
        assert (response.status_code, response.json()["message"]) == (404, ARCHIVE_UNAVAILABLE_MESSAGE)
    finally:
        (original_dir.parent / run_id / "notes.txt").chmod(0o644)


def test_a_run_whose_record_does_not_validate_is_500(quick_run, monkeypatch):
    client, run_id, _ = quick_run
    monkeypatch.setattr(routes_runs, "load_run_view", _raise(ValueError("bad record")))
    response = client.get(f"/api/runs/{run_id}/archive")
    assert (response.status_code, response.json()["error"]) == (500, "internal")


def test_a_symlink_out_of_the_run_folder_is_not_zipped(quick_run, tmp_path):
    client, _id, original_dir = quick_run
    run_id = "20261214T000022Z-link"
    folder = copy_run(original_dir, run_id)
    secret = tmp_path / "secret.txt"
    secret.write_text("top secret")
    (folder / "leak.txt").symlink_to(secret)
    body = client.get(f"/api/runs/{run_id}/archive").content
    archive = zipfile.ZipFile(io.BytesIO(body))
    assert not any("leak" in name for name in archive.namelist())
    assert all(b"top secret" not in archive.read(name) for name in archive.namelist())


def test_the_archive_cap_is_1_gib():
    assert routes_runs.MAX_ARCHIVE_BYTES == 1024 * 1024 * 1024


EIGHTY_MIB: Final[int] = 80 * 1024 * 1024


def _spool_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point tempfile at an empty folder of its own, so the test can see the zip's temp file come and go."""
    spool = tmp_path / "spool"
    spool.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(spool))
    return spool


def test_an_80_mib_run_downloads_and_its_temp_file_is_removed(quick_run, tmp_path, monkeypatch):
    # Real full-depth runs are 54-84 MiB (SITL .BIN logs, STEP files); a sparse 80 MiB log stands in for them.
    client, _id, original_dir = quick_run
    run_id = "20261214T000027Z-big"
    folder = copy_run(original_dir, run_id)
    with (folder / "sitl_big.BIN").open("wb") as handle:
        handle.truncate(EIGHTY_MIB)
    spool = _spool_dir(tmp_path, monkeypatch)
    response = client.get(f"/api/runs/{run_id}/archive")
    assert response.status_code == 200 and response.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert archive.getinfo(f"{run_id}/sitl_big.BIN").file_size == EIGHTY_MIB
    assert list(spool.iterdir()) == []


def test_a_zip_that_fails_part_way_leaves_no_temp_file(quick_run, tmp_path, monkeypatch):
    client, run_id, _ = quick_run
    spool = _spool_dir(tmp_path, monkeypatch)
    monkeypatch.setattr(routes_runs, "write_zip", _raise(PermissionError("denied")))
    response = client.get(f"/api/runs/{run_id}/archive")
    assert (response.status_code, response.json()["message"]) == (404, ARCHIVE_UNAVAILABLE_MESSAGE)
    assert list(spool.iterdir()) == []


def test_a_symlinked_folder_inside_the_run_is_not_zipped(quick_run, tmp_path):
    client, _id, original_dir = quick_run
    run_id = "20261214T000026Z-dirlink"
    folder = copy_run(original_dir, run_id)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("top secret")
    (folder / "linked").symlink_to(outside, target_is_directory=True)
    archive = zipfile.ZipFile(io.BytesIO(client.get(f"/api/runs/{run_id}/archive").content))
    assert not any("secret" in name or "linked" in name for name in archive.namelist())
    assert all(b"top secret" not in archive.read(name) for name in archive.namelist())


def test_the_active_run_json_offers_no_download_links(quick_run, monkeypatch):
    client, run_id, _ = quick_run
    monkeypatch.setattr(JobManager, "active_run_id", lambda self: run_id)
    body = client.get(f"/api/runs/{run_id}").json()
    assert body["status"] == "running"
    assert body["archive_url"] is None and body["viewer_download_url"] is None


def test_an_oversized_run_is_413(quick_run, monkeypatch):
    client, run_id, _ = quick_run
    monkeypatch.setattr(routes_runs, "MAX_ARCHIVE_BYTES", 10)
    response = client.get(f"/api/runs/{run_id}/archive")
    assert (response.status_code, response.json()["error"]) == (413, "too_large")
    assert response.json()["message"] == routes_runs.ARCHIVE_TOO_LARGE_MESSAGE


def test_the_viewer_downloads_as_an_attachment(quick_run):
    client, _id, original_dir = quick_run
    run_id = "20261214T000023Z-viewer"
    (copy_run(original_dir, run_id) / "viewer.html").write_text(VIEWER_HTML)
    plain = client.get(f"/api/runs/{run_id}/viewer")
    download = client.get(f"/api/runs/{run_id}/viewer?download=true")
    assert download.text == plain.text == VIEWER_HTML
    assert download.headers["content-security-policy"] == VIEWER_CSP
    assert download.headers["content-disposition"] == 'attachment; filename="viewer.html"'
    assert "content-disposition" not in plain.headers
    assert "content-disposition" not in client.get(f"/api/runs/{run_id}/viewer?download=false").headers


def test_the_run_json_links_the_downloads(quick_run):
    client, run_id, original_dir = quick_run
    assert client.get(f"/api/runs/{run_id}").json()["archive_url"] == f"/api/runs/{run_id}/archive"
    viewer_id = "20261214T000024Z-links"
    (copy_run(original_dir, viewer_id) / "viewer.html").write_text(VIEWER_HTML)
    body = client.get(f"/api/runs/{viewer_id}").json()
    assert body["viewer_download_url"] == f"/api/runs/{viewer_id}/viewer?download=true"
    assert client.get(f"/api/runs/{run_id}").json()["viewer_download_url"] is None  # quick run: no viewer


def test_the_running_placeholder_has_no_download_links():
    body = running_placeholder("20261214T000025Z-x")
    assert body["archive_url"] is None and body["viewer_download_url"] is None


SCOPE: Final[dict[str, Any]] = {"type": "http", "method": "GET", "path": "/", "headers": [], "query_string": b"",
                                "http_version": "1.1", "scheme": "http", "server": ("test", 80), "client": ("test", 1)}
# Starlette sends a file one way before ASGI spec 2.4 (racing a disconnect listener) and another from 2.4 on (send
# raises when the client goes); the temp file must go either way.
SCOPES: Final[dict[str, dict[str, Any]]] = {
    "asgi-2.3": {**SCOPE, "asgi": {"version": "3.0", "spec_version": "2.3"}},
    "asgi-2.4": {**SCOPE, "asgi": {"version": "3.0", "spec_version": "2.4"}},
}


async def _client_waiting() -> dict[str, Any]:
    # Like a real server's receive: it waits until the client sends or leaves. One that returned at once would make
    # Starlette's disconnect listener spin without ever yielding, so the send would never run (the test would hang).
    await asyncio.Event().wait()
    return {"type": "http.disconnect"}


def _temp_zip(tmp_path: Path) -> Path:
    path = tmp_path / "isr-forge-archive-x.zip"
    path.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    return path


@pytest.mark.parametrize("scope", SCOPES.values(), ids=SCOPES.keys())
def test_the_temp_zip_is_removed_after_a_full_send(tmp_path, scope):
    path = _temp_zip(tmp_path)
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    asyncio.run(routes_runs.TempFileResponse(path, media_type="application/zip")(scope, _client_waiting, send))
    assert sent[0]["type"] == "http.response.start" and sent[-1]["type"] == "http.response.body"
    assert not path.exists()


@pytest.mark.parametrize("scope", SCOPES.values(), ids=SCOPES.keys())
def test_the_temp_zip_is_removed_when_the_client_goes_mid_send(tmp_path, scope):
    # ASGI 2.4+ servers raise inside send when the client has gone, which skips Starlette's background task.
    path = _temp_zip(tmp_path)

    async def send(_message: dict[str, Any]) -> None:
        raise OSError("client disconnected")

    with pytest.raises(OSError):
        asyncio.run(routes_runs.TempFileResponse(path, media_type="application/zip")(scope, _client_waiting, send))
    assert not path.exists()


def test_nothing_between_making_the_temp_zip_and_sending_it_can_leak_it(quick_run, tmp_path, monkeypatch):
    client, run_id, _ = quick_run
    spool = _spool_dir(tmp_path, monkeypatch)
    monkeypatch.setattr(routes_runs, "_attachment", _raise(RuntimeError("header failed")))
    with pytest.raises(RuntimeError):
        client.get(f"/api/runs/{run_id}/archive")
    assert list(spool.iterdir()) == []
