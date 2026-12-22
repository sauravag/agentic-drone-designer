"""The API server also serves the built web page (web/dist) when ISR_FORGE_WEB_DIR names it, as the Docker image does."""
import base64
import dataclasses
import hashlib
from pathlib import Path

import pytest

from src.api.settings import ApiSettings
from src.api.web_page import WebPageError
from tests.api_helpers import api_client, api_settings

THEME_SCRIPT = '\n      document.documentElement.dataset.theme = "dark";\n    '
INDEX = (f'<!doctype html><html><head><script>{THEME_SCRIPT}</script>'
         '<script type="module" crossorigin src="/assets/index-abc.js"></script></head><body></body></html>')


@pytest.fixture
def web_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "dist"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(INDEX)
    (folder / "assets" / "index-abc.js").write_text("console.log(1)")
    (folder / "assets" / "font.woff2").write_bytes(b"wOF2")
    (folder / "secret.txt").write_text("not published")
    return folder


@pytest.fixture
def client(tmp_path: Path, catalog: Path, web_dir: Path):
    with api_client(dataclasses.replace(api_settings(tmp_path, catalog), web_dir=web_dir)) as opened:
        yield opened


def test_the_page_and_its_files_are_served(client) -> None:
    page = client.get("/")
    assert page.status_code == 200 and page.text == INDEX
    assert page.headers["content-type"].startswith("text/html")
    script = client.get("/assets/index-abc.js")
    assert script.status_code == 200 and "javascript" in script.headers["content-type"]
    assert client.get("/assets/font.woff2").headers["content-type"] == "font/woff2"


def test_a_new_version_is_picked_up_but_its_files_are_kept(client) -> None:
    # The page must be re-checked after an image rebuild; the files' names change with their content.
    assert client.get("/").headers["cache-control"] == "no-cache"
    assert "immutable" in client.get("/assets/index-abc.js").headers["cache-control"]


@pytest.mark.parametrize("path", ["/api/nope", "/api", "/assets/gone.js", "/secret.txt", "/index-abc.js", "/runs/1",
                                  "/assets/../secret.txt", "/assets/%2e%2e/secret.txt"])
def test_anything_else_is_a_404_in_the_api_envelope_never_the_page(client, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 404 and response.json()["error"] == "not_found"


def test_the_api_keeps_its_own_answers(client) -> None:
    assert client.get("/api/meta").status_code == 200
    assert client.post("/api/meta").status_code == 405 and client.get("/api/parse").status_code == 405


def test_the_page_may_only_run_and_reach_what_this_server_sends(client) -> None:
    headers = client.get("/").headers
    policy = {part.split()[0]: part.split()[1:] for part in headers["content-security-policy"].split(";")}
    digest = base64.b64encode(hashlib.sha256(THEME_SCRIPT.encode()).digest()).decode()
    assert policy["script-src"] == ["'self'", f"'sha256-{digest}'"]  # the theme script in index.html, nothing inline else
    assert policy["default-src"] == ["'self'"] and policy["connect-src"] == ["'self'"]
    assert policy["object-src"] == policy["base-uri"] == policy["frame-ancestors"] == ["'none'"]
    assert headers["x-content-type-options"] == "nosniff"


def test_without_a_web_folder_the_server_is_the_api_alone(tmp_path: Path, catalog: Path) -> None:
    with api_client(api_settings(tmp_path, catalog)) as client:
        assert client.get("/").status_code == 404 and client.get("/api/meta").status_code == 200


def test_the_folder_comes_from_the_environment() -> None:
    assert ApiSettings.from_env({"ISR_FORGE_WEB_DIR": "/opt/web"}).web_dir == Path("/opt/web")
    assert ApiSettings.from_env({}).web_dir is None and ApiSettings.from_env({"ISR_FORGE_WEB_DIR": " "}).web_dir is None


def test_a_folder_without_a_built_page_stops_the_server_with_the_reason(tmp_path: Path, catalog: Path) -> None:
    settings = dataclasses.replace(api_settings(tmp_path, catalog), web_dir=tmp_path / "nothing")
    with pytest.raises(WebPageError, match="ISR_FORGE_WEB_DIR.*npm run build"):
        api_client(settings)
