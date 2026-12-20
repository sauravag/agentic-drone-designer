"""POST /api/parse: chips, origins and notes; the 2,000-character cap; the rate limit; 409 / 502; verbatim text."""
import pytest

from src.agent.agent_schemas import Mass, RequirementsDraft
from src.api.limits import RateLimiter
from src.ui import agent_service
from src.ui.plain_labels import FIELD_LABELS
from tests.agent_fakes import SRS_DRAFT, SRS_PROMPT, ScriptedLLM
from tests.api_helpers import api_client, api_settings


@pytest.fixture
def llm_client(tmp_path, catalog, monkeypatch):
    """A client per test (so each has its own rate limiter) with a key set and a scripted LLM behind make_llm."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(draft=SRS_DRAFT))
    with api_client(api_settings(tmp_path, catalog)) as client:
        yield client


def test_parse_returns_chips_origins_and_notes(llm_client):
    body = llm_client.post("/api/parse", json={"text": SRS_PROMPT}).json()
    assert body["status"] == "ok" and body["origins"]["endurance_hours"] == "chat"
    assert {"field": "endurance_hours", "label": FIELD_LABELS["endurance_hours"], "text": "6"} in body["chips"]
    assert body["clarification"] is None and body["notes"]


def test_parse_without_an_llm_is_409(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/parse", json={"text": "a drone"})
    assert response.status_code == 409 and response.json()["message"] == agent_service.llm_problem()


def test_parse_caps_the_text_at_2000_characters(llm_client):
    assert llm_client.post("/api/parse", json={"text": "x" * 2001}).status_code == 422
    assert llm_client.post("/api/parse", json={"text": "   "}).status_code == 422


def test_parse_is_rate_limited(llm_client):
    llm_client.app.state.parse_limiter = RateLimiter(1, 60.0)
    assert llm_client.post("/api/parse", json={"text": SRS_PROMPT}).status_code == 200
    limited = llm_client.post("/api/parse", json={"text": SRS_PROMPT})
    assert limited.status_code == 429 and limited.json()["error"] == "rate_limited"


def test_parse_text_comes_back_verbatim(llm_client, monkeypatch):
    draft = SRS_DRAFT.model_copy(update={"mission_name": "[x](http://evil) <img src=x>", "endurance": None})
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(draft=draft))
    body = llm_client.post("/api/parse", json={"text": "x"}).json()
    assert body["fields"]["mission_name"] == "[x](http://evil) <img src=x>"
    assert {"field": "mission_name", "label": FIELD_LABELS["mission_name"],
            "text": "[x](http://evil) <img src=x>"} in body["chips"]


def test_an_llm_failure_is_502(llm_client, monkeypatch):
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(fail_on=(RequirementsDraft,)))
    assert llm_client.post("/api/parse", json={"text": "x"}).json()["error"] == "llm_failed"


def test_an_fpv_request_is_a_clarification_response(llm_client):
    body = llm_client.post("/api/parse", json={"text": "a 5 inch FPV quad"}).json()
    assert body["status"] == "clarification" and body["fields"] == {} and body["chips"] == []
    assert body["note_fields"] == []


def test_notes_come_back_verbatim(llm_client, monkeypatch):
    evil = "[x](http://evil)\n<b>hi</b>"
    asked = SRS_DRAFT.model_copy(update={"ambiguities": [evil]})
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(draft=asked))
    notes = llm_client.post("/api/parse", json={"text": "x"}).json()["notes"]
    assert f"Ambiguity noted by the parser: {evil}" in notes
    huge = SRS_DRAFT.model_copy(update={"endurance": None, "isa_temperature_offset": float("nan")})
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(draft=huge))
    response = llm_client.post("/api/parse", json={"text": "x"})
    assert response.status_code == 200 and "isa_temperature_offset_c" not in response.json()["fields"]


def test_the_clarification_text_comes_back_verbatim(llm_client, monkeypatch):
    import src.agent.parse_preview as pp
    monkeypatch.setattr(pp, "FPV_CLARIFICATION", "ask\n[x](http://evil) <i>")
    body = llm_client.post("/api/parse", json={"text": "an fpv quad"}).json()
    assert body["clarification"] == "ask\n[x](http://evil) <i>"


def test_an_infinite_payload_mass_is_a_clarification_not_a_422(llm_client, monkeypatch):
    draft = SRS_DRAFT.model_copy(update={"payload_mass": Mass(value=float("inf"), unit="kg")})
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(draft=draft))
    response = llm_client.post("/api/parse", json={"text": "x"})
    assert response.status_code == 200 and response.json()["status"] == "clarification"
    assert "payload_mass_kg" not in response.json()["fields"]


def test_parse_runs_on_the_side_pool_not_the_design_worker(llm_client, monkeypatch):
    import threading
    from src.api import routes_parse
    threads: list[str] = []
    real_preview = routes_parse.preview
    def recording_preview(*args, **kwargs):
        threads.append(threading.current_thread().name)
        return real_preview(*args, **kwargs)
    monkeypatch.setattr(routes_parse, "preview", recording_preview)
    assert llm_client.post("/api/parse", json={"text": SRS_PROMPT}).status_code == 200
    assert len(threads) == 1 and threads[0].startswith("side")


def test_parse_returns_the_fields_each_note_is_about(llm_client):
    body = llm_client.post("/api/parse", json={"text": SRS_PROMPT}).json()
    assert len(body["note_fields"]) == len(body["notes"])
    assert body["note_fields"][0] == [] and ["cruise_speed_ms"] in body["note_fields"]
