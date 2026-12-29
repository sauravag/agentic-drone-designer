"""API skeleton: settings from the environment, the error envelope, the host check, start-up seeding, /api/meta."""
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src import pipeline
from src.agent import providers
from src.agent.llm import LLMError
from src.api.app import create_app
from src.api.errors import INTERNAL_MESSAGE, INVALID_MESSAGE
from src.api.settings import ApiSettings
from src.ui import agent_service
from src.ui.run_folder import OriginRecord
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


@pytest.mark.parametrize("exc, status, code, message", [
    (pipeline.PipelineError("no <OpenVSP> [x](y)"), 409, "not_started", "no <OpenVSP> [x](y)"),
    (providers.LLMConfigError("bad model [x]"), 409, "not_started", "bad model [x]"),
    (agent_service.NoChangeError("'<b>' changes nothing"), 422, "invalid", "'<b>' changes nothing"),
    (ValueError("secret /etc/path <b>value</b>"), 422, "invalid", INVALID_MESSAGE),
    (LLMError("timeout"), 502, "llm_failed", "timeout"),
    (RuntimeError("secret /etc/path"), 500, "internal", INTERNAL_MESSAGE)])
def test_errors_map_to_the_envelope(tmp_path, catalog, exc, status, code, message):
    app = create_app(api_settings(tmp_path, catalog))

    def boom() -> None:
        raise exc
    app.add_api_route("/boom", boom)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom")
    assert (response.status_code, response.json()["error"]) == (status, code)
    assert response.json()["message"] == message  # verbatim, or a fixed text for an exception of unknown origin


def test_a_stray_value_error_is_logged_and_answered_with_a_fixed_message(tmp_path, catalog, caplog):
    app = create_app(api_settings(tmp_path, catalog))

    def boom() -> None:
        raise ValueError("internal detail /srv/x")
    app.add_api_route("/boom", boom)
    with caplog.at_level(logging.ERROR, logger="src.api.errors"), TestClient(app) as client:
        body = client.get("/boom").json()
    assert body == {"error": "invalid", "message": INVALID_MESSAGE, "field_errors": []}
    assert "internal detail /srv/x" in caplog.text  # the traceback goes to the log


def test_a_pydantic_error_in_a_route_keeps_labelled_field_errors(tmp_path, catalog):
    app = create_app(api_settings(tmp_path, catalog))

    def boom() -> None:
        OriginRecord.model_validate({"kind": "elsewhere"})
    app.add_api_route("/boom", boom)
    with TestClient(app) as client:
        body = client.get("/boom").json()
    assert body["error"] == "invalid" and body["message"] == INVALID_MESSAGE and body["field_errors"]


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


def test_meta_text_comes_back_verbatim(tmp_path, catalog, monkeypatch):
    monkeypatch.setattr(agent_service, "llm_problem", lambda: "see [x](http://evil) <b>")
    with api_client(api_settings(tmp_path, catalog)) as client:
        problem = client.get("/api/meta").json()["llm"]["problem"]
    assert problem == "see [x](http://evil) <b>"  # every client renders strings as text nodes


def test_meta_label_comes_back_verbatim(tmp_path, catalog, monkeypatch):
    monkeypatch.setattr(agent_service, "llm_problem", lambda: None)
    monkeypatch.setattr(agent_service, "llm_label", lambda: "p\n[x](http://evil)")
    with api_client(api_settings(tmp_path, catalog)) as client:
        label = client.get("/api/meta").json()["llm"]["label"]
    assert label == "p\n[x](http://evil)"


def test_settings_are_resolved_once_when_none_are_passed(tmp_path, catalog, monkeypatch):
    calls: list[int] = []
    real = ApiSettings.from_env.__func__

    def counting(cls, env=None):
        calls.append(1)
        return real(cls, {"ISR_FORGE_DB": str(catalog), "ISR_FORGE_ALLOWED_HOSTS": "testserver"})
    monkeypatch.setattr(ApiSettings, "from_env", classmethod(counting))
    application = create_app()
    with TestClient(application) as client:
        assert client.get("/api/meta").status_code == 200
        assert application.state.settings.allowed_hosts == ("testserver",)
    assert len(calls) == 1


def test_an_unknown_path_gets_the_envelope(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.get("/api/nope")
    assert response.status_code == 404 and response.json()["error"] == "not_found"
    assert set(response.json()) == {"error", "message", "field_errors"}


def test_a_wrong_method_gets_the_envelope(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/meta")
    assert response.status_code == 405 and response.json()["error"] == "invalid"


def test_an_ipv6_host_header_is_parsed(tmp_path, catalog):
    settings = ApiSettings(outputs_root=tmp_path / "outputs", db_path=catalog, allowed_hosts=("::1",))
    with api_client(settings) as client:
        allowed = client.get("/api/meta", headers={"host": "[::1]:8000"})
        foreign = client.get("/api/meta", headers={"host": "[::2]:8000"})
    assert (allowed.status_code, foreign.status_code) == (200, 400)


def test_a_foreign_host_gets_the_envelope(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.get("/api/meta", headers={"host": "evil.example"})
    assert response.status_code == 400 and response.json()["error"] == "invalid"
    assert response.headers["content-type"].startswith("application/json")


def test_the_api_extra_pins_the_starlette_major_the_host_middleware_relies_on():
    """EnvelopeTrustedHostMiddleware reads TrustedHostMiddleware's attributes, which are not public API."""
    import tomllib
    from importlib.metadata import version

    from packaging.requirements import Requirement

    extra = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())
    starlette = [Requirement(r) for r in extra["project"]["optional-dependencies"]["api"]
                 if Requirement(r).name == "starlette"]
    major = int(version("starlette").split(".")[0])
    assert len(starlette) == 1 and starlette[0].specifier.contains(version("starlette"))
    # the extra holds the installed major and no other (an exact pin from the lock does too: Task 17a)
    assert not starlette[0].specifier.contains(f"{major - 1}.99") and not starlette[0].specifier.contains(f"{major + 1}.0")
