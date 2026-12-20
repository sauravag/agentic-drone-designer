"""Shared helpers for the API tests: settings that point at a temp folder and a client that runs the lifespan."""
import json
import shutil
from pathlib import Path
from typing import Any, Final, Iterable, Iterator, Optional

from fastapi.testclient import TestClient

from src.api.app import DesignRunner, create_app
from src.api.settings import ApiSettings

TEST_HOSTS: Final[tuple[str, ...]] = ("testserver",)


def api_settings(tmp_path: Path, db_path: Path) -> ApiSettings:
    return ApiSettings(outputs_root=tmp_path / "outputs", db_path=db_path, allowed_hosts=TEST_HOSTS)


def api_client(settings: ApiSettings, runner: Optional[DesignRunner] = None) -> TestClient:
    """Always use as a context manager (`with api_client(...) as client`) so the lifespan runs."""
    return TestClient(create_app(settings, runner))


def parse_sse(lines: Iterable[str]) -> Iterator[tuple[str, dict[str, Any]]]:
    """(event, json data) pairs from SSE lines as they arrive; heartbeat comments are skipped."""
    kind: Optional[str] = None
    for line in lines:
        if line.startswith("event: "):
            kind = line[len("event: "):]
        elif line.startswith("data: ") and kind is not None:
            yield kind, json.loads(line[len("data: "):])
            kind = None


def job_events(client: TestClient, job_id: str) -> list[tuple[str, dict[str, Any]]]:
    """Read a job's SSE stream until the server closes it (it always does after the terminal event)."""
    with client.stream("GET", f"/api/jobs/{job_id}/events") as response:
        assert response.status_code == 200
        return list(parse_sse(response.iter_lines()))


def copy_run(run_dir: Path, run_id: str) -> Path:
    """Copy a finished run's folder beside it under a new id (so a test can damage it)."""
    copy = run_dir.parent / run_id
    shutil.copytree(run_dir, copy)
    return copy


def edit_summary(folder: Path, **changes: object) -> None:
    """Rewrite a run folder's run_summary.json with `changes` applied."""
    summary = json.loads((folder / "run_summary.json").read_text())
    (folder / "run_summary.json").write_text(json.dumps({**summary, **changes}))
