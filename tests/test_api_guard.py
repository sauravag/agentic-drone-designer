"""Cross-site request guard: a state-changing request from another site, or a POST that is not JSON, never reaches a
route (a page on another origin could otherwise start designs on this localhost server). GETs are unaffected."""
from typing import Any, Final

import pytest

from src.api.settings import ApiSettings
from tests.api_helpers import api_client

HOSTS: Final[tuple[str, ...]] = ("testserver", "127.0.0.1")
FPV_RUN: Final[dict[str, Any]] = {"requirements": {"airframe_topology": "fpv_quad"}, "depth": "quick"}
BODIES: Final[dict[str, dict[str, Any]]] = {"/api/parse": {"text": "a plane"}, "/api/runs": FPV_RUN}
ROUTES: Final[tuple[str, ...]] = tuple(BODIES)


def _client(tmp_path, catalog):
    return api_client(ApiSettings(outputs_root=tmp_path / "outputs", db_path=catalog, allowed_hosts=HOSTS))


@pytest.mark.parametrize("path", ROUTES)
def test_a_cross_site_fetch_is_403(tmp_path, catalog, path):
    with _client(tmp_path, catalog) as client:
        response = client.post(path, json=BODIES[path], headers={"Sec-Fetch-Site": "cross-site"})
    assert (response.status_code, response.json()["error"]) == (403, "forbidden")


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize("origin", ["http://evil.example", "http://127.0.0.1.evil.example:8000", "null"])
def test_a_foreign_origin_is_403(tmp_path, catalog, path, origin):
    with _client(tmp_path, catalog) as client:
        response = client.post(path, json=BODIES[path], headers={"Origin": origin})
    assert (response.status_code, response.json()["error"]) == (403, "forbidden")


@pytest.mark.parametrize("path", ROUTES)
def test_a_text_plain_post_is_415(tmp_path, catalog, path):
    with _client(tmp_path, catalog) as client:
        response = client.post(path, content='{"text": "a plane"}', headers={"Content-Type": "text/plain"})
    assert (response.status_code, response.json()["error"]) == (415, "unsupported_media_type")


def test_a_post_without_a_content_type_is_415(tmp_path, catalog):
    with _client(tmp_path, catalog) as client:
        response = client.post("/api/runs", content=b"{}")
    assert response.status_code == 415


@pytest.mark.parametrize("headers", [
    {"Origin": "http://127.0.0.1:8000", "Sec-Fetch-Site": "same-origin"},
    {"Origin": "http://testserver"},
    {"Sec-Fetch-Site": "none"},
    {}])  # no Origin: curl and the tests
def test_same_origin_and_originless_posts_are_allowed(tmp_path, catalog, headers):
    with _client(tmp_path, catalog) as client:
        response = client.post("/api/runs", json=FPV_RUN, headers=headers)
    assert response.status_code == 200 and response.json()["clarification"]


def test_json_with_a_charset_is_allowed(tmp_path, catalog):
    with _client(tmp_path, catalog) as client:
        response = client.post("/api/runs", content=b'{"requirements": {"airframe_topology": "fpv_quad"}, '
                                                    b'"depth": "quick"}',
                               headers={"Content-Type": "Application/JSON; charset=utf-8"})
    assert response.status_code == 200


def test_gets_are_unaffected(tmp_path, catalog):
    with _client(tmp_path, catalog) as client:
        response = client.get("/api/meta", headers={"Origin": "http://evil.example", "Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 200
