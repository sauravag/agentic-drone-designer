"""API skeleton: settings from the environment, the error envelope, the host check, start-up seeding, /api/meta."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src import pipeline
from src.agent import providers
from src.agent.llm import LLMError
from src.api.app import create_app
from src.api.errors import INTERNAL_MESSAGE
from src.api.settings import ApiSettings
from src.ui import agent_service
from tests.api_helpers import api_client, api_settings


def test_meta_without_a_key_says_the_llm_is_unavailable(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        body = client.get("/api/meta").json()
    assert body["llm"]["available"] is False
    assert body["llm"]["problem"] == agent_service.llm_problem()
    assert body["toolchain"] == {"aero_cad": pipeline.aero_cad_available(), "sitl": pipeline.sitl_available()}
    assert [d["id"] for d in body["depths"]] == ["quick", "full_no_flight", "full"]
    assert body["depths"][0]["available"] is True


def test_meta_with_a_key_reports_the_label(tmp_path, catalog, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    with api_client(api_settings(tmp_path, catalog)) as client:
        llm = client.get("/api/meta").json()["llm"]
    assert llm == {"available": True, "label": agent_service.llm_label(), "problem": None}


def test_an_invalid_model_setting_is_reported_not_raised(tmp_path, catalog, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setenv("ISR_FORGE_MODEL", "gpt; rm -rf /")
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.get("/api/meta")
    assert response.status_code == 200 and response.json()["llm"]["available"] is False


def test_the_catalog_is_seeded_at_start_up(tmp_path):
    db = tmp_path / "fresh.db"
    with api_client(api_settings(tmp_path, db)):
        assert db.is_file()


def test_a_foreign_host_header_is_rejected(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        assert client.get("/api/meta", headers={"host": "evil.example"}).status_code == 400


@pytest.mark.parametrize("exc, status, code", [
    (pipeline.PipelineError("no OpenVSP"), 409, "not_started"),
    (providers.LLMConfigError("bad model"), 409, "not_started"),
    (agent_service.NoChangeError("nothing"), 422, "invalid"),
    (ValueError("bad <b>value</b>"), 422, "invalid"),
    (LLMError("timeout"), 502, "llm_failed"),
    (RuntimeError("secret /etc/path"), 500, "internal")])
def test_errors_map_to_the_envelope(tmp_path, catalog, exc, status, code):
    app = create_app(api_settings(tmp_path, catalog))

    def boom() -> None:
        raise exc
    app.add_api_route("/boom", boom)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom")
    assert response.status_code == status and response.json()["error"] == code
    assert "<b>" not in response.json()["message"]
    if code == "internal":
        assert response.json()["message"] == INTERNAL_MESSAGE


def test_settings_read_the_streamlit_environment_names():
    s = ApiSettings.from_env({"ISR_FORGE_OUTPUTS": "/x/out", "ISR_FORGE_DB": "/x/c.db",
                              "ISR_FORGE_ALLOWED_HOSTS": "127.0.0.1, localhost ,box"})
    assert (s.outputs_root, s.db_path, s.allowed_hosts) == (Path("/x/out"), Path("/x/c.db"),
                                                             ("127.0.0.1", "localhost", "box"))


def test_a_bad_query_parameter_gets_a_labelled_field_error(tmp_path, catalog):
    app = create_app(api_settings(tmp_path, catalog))

    def needs_int(wing_span_m: int) -> dict:
        return {"ok": wing_span_m}
    app.add_api_route("/needs", needs_int)
    with TestClient(app) as client:
        response = client.get("/needs", params={"wing_span_m": "x"})
    body = response.json()
    assert response.status_code == 422 and body["error"] == "invalid"
    assert body["field_errors"] and body["field_errors"][0].startswith("wing_span_m: ")
