"""Shared helpers for the API tests: settings that point at a temp folder and a client that runs the lifespan."""
from pathlib import Path
from typing import Final, Optional

from fastapi.testclient import TestClient

from src.api.app import DesignRunner, create_app
from src.api.settings import ApiSettings

TEST_HOSTS: Final[tuple[str, ...]] = ("testserver",)


def api_settings(tmp_path: Path, db_path: Path) -> ApiSettings:
    return ApiSettings(outputs_root=tmp_path / "outputs", db_path=db_path, allowed_hosts=TEST_HOSTS)


def api_client(settings: ApiSettings, runner: Optional[DesignRunner] = None) -> TestClient:
    """Always use as a context manager (`with api_client(...) as client`) so the lifespan runs."""
    return TestClient(create_app(settings, runner))
