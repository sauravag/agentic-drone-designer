"""POST /api/runs/{id}/chat: a question about a finished design, answered on the side pool and saved."""
import itertools
import json
import threading

import pytest

from src.agent.agent_schemas import DesignerTurn
from src.agent.design_chat import ChatMessage
from src.api import chat_service
from src.api.chat_payload import CHAT_NEEDS_DESIGN, CHAT_RUN_ACTIVE
from src.api.limits import CHAT_CALLS_PER_MINUTE, RateLimiter
from src.api.routes_chat import BLANK_QUESTION, CHAT_BUSY_MESSAGE
from src.api.run_gate import RunGate as ChatGate
from src.ui import agent_service
from src.ui.chat_store import CHAT_MAX_BYTES, append_chat, read_chat_history
from src.ui.chat_text import CHAT_FAILURE, LLM_FAILURE, MAX_MESSAGE_CHARS, SAVE_FAILURE
from tests.agent_fakes import ScriptedLLM
from tests.api_helpers import copy_run
from tests.test_design_chat import _endurance

TURN = DesignerTurn(message="3 h closes", what_ifs=[_endurance(3.0)], proposal=_endurance(3.0), done=True)
_RUN_NUMBERS = itertools.count(1)
MESSAGE_KEYS = {"role", "text", "what_if_results", "rounds", "stray_numbers", "proposal"}


@pytest.fixture
def chat_client(quick_run, monkeypatch):
    """The quick run copied to a fresh id per test, a key set, a scripted LLM, a fresh limiter and gate."""
    client, _run_id, run_dir = quick_run
    copy = copy_run(run_dir, f"20261221T{next(_RUN_NUMBERS):06d}Z-chat")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    llm = ScriptedLLM(designer_turns=[TURN, TURN])
    monkeypatch.setattr(agent_service, "make_llm", lambda: llm)
    # Plain assignment, as test_api_parse does: monkeypatch's undo deletes attributes of Starlette's State.
    client.app.state.chat_limiter = RateLimiter(CHAT_CALLS_PER_MINUTE, 60.0)
    client.app.state.chat_gate = ChatGate()
    return client, copy, llm


def _ask(client, copy, message="Would 3 hours close?"):
    return client.post(f"/api/runs/{copy.name}/chat", json={"message": message})


def test_a_question_gets_an_answer_saved_in_streamlits_format(chat_client):
    client, copy, _llm = chat_client
    response = _ask(client, copy)
    assert response.status_code == 200
    body = response.json()
    assert [entry["role"] for entry in body["chat"]] == ["designer", "agent"] and body["warning"] is None
    saved = json.loads((copy / "design_chat.json").read_text())
    assert saved["run_id"] == copy.name and len(saved["messages"]) == 2
    assert all(set(message) == MESSAGE_KEYS for message in saved["messages"])


def test_the_answer_runs_on_the_side_pool(chat_client, monkeypatch):
    client, copy, _llm = chat_client
    jobs = client.app.state.jobs
    calls = []
    real = jobs.run_side
    monkeypatch.setattr(jobs, "run_side", lambda fn: calls.append(fn) or real(fn))
    assert _ask(client, copy).status_code == 200
    assert len(calls) == 1


def test_without_an_llm_it_is_409_and_nothing_is_written(chat_client, monkeypatch):
    client, copy, _llm = chat_client
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(agent_service, "llm_problem", lambda: "No LLM key is set.")
    response = _ask(client, copy)
    assert response.status_code == 409 and response.json()["error"] == "not_started"
    assert not (copy / "design_chat.json").exists()


def test_the_question_is_capped_at_2000_characters_and_must_not_be_blank(chat_client):
    client, copy, _llm = chat_client
    assert _ask(client, copy, "x" * (MAX_MESSAGE_CHARS + 1)).status_code == 422
    blank = _ask(client, copy, "   ")
    assert blank.status_code == 422 and BLANK_QUESTION in json.dumps(blank.json())
    assert client.post(f"/api/runs/{copy.name}/chat", json={"message": "hi", "extra": 1}).status_code == 422
    assert not (copy / "design_chat.json").exists()


def test_questions_are_rate_limited(chat_client, monkeypatch):
    client, copy, _llm = chat_client
    client.app.state.chat_limiter = RateLimiter(1, 60.0)
    assert _ask(client, copy).status_code == 200
    second = _ask(client, copy)
    assert second.status_code == 429 and second.json()["error"] == "rate_limited"


def test_an_unknown_run_is_404(chat_client):
    client, _copy, _llm = chat_client
    assert client.post("/api/runs/20261221T999999Z-nope/chat", json={"message": "hi"}).status_code == 404


def test_the_active_run_is_409(chat_client, monkeypatch):
    client, copy, _llm = chat_client
    monkeypatch.setattr(client.app.state.jobs, "active_run_id", lambda: copy.name)
    response = _ask(client, copy)
    assert response.status_code == 409 and response.json()["message"] == CHAT_RUN_ACTIVE
    assert response.json()["error"] == "busy"


def test_an_interrupted_run_cannot_chat(chat_client):
    client, copy, _llm = chat_client
    (copy / "run_summary.json").unlink()
    response = _ask(client, copy)
    assert response.status_code == 409 and response.json()["error"] == "not_started"
    assert response.json()["message"] == CHAT_NEEDS_DESIGN


def test_a_second_question_while_one_is_answered_is_409(chat_client):
    client, copy, _llm = chat_client
    assert client.app.state.chat_gate.claim(copy.name)
    response = _ask(client, copy)
    assert response.status_code == 409 and response.json()["error"] == "busy"
    assert response.json()["message"] == CHAT_BUSY_MESSAGE


def test_an_llm_failure_is_502_in_streamlits_words_and_history_is_unchanged(chat_client, monkeypatch):
    client, copy, _llm = chat_client
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(fail_on=(DesignerTurn,)))
    response = _ask(client, copy)
    assert response.status_code == 502 and response.json()["error"] == "llm_failed"
    assert response.json()["message"] == LLM_FAILURE.format(error="scripted failure for DesignerTurn")
    assert not (copy / "design_chat.json").exists()


def test_the_gate_is_released_after_a_failure(chat_client, monkeypatch):
    client, copy, llm = chat_client
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(fail_on=(DesignerTurn,)))
    assert _ask(client, copy).status_code == 502
    monkeypatch.setattr(agent_service, "make_llm", lambda: llm)
    assert _ask(client, copy).status_code == 200


def test_the_gate_is_held_until_the_pool_work_finishes(chat_client, monkeypatch):
    client, copy, _llm = chat_client
    gate = client.app.state.chat_gate
    release = threading.Event()
    started = threading.Event()
    real = chat_service.ask

    def slow(*args, **kwargs):
        started.set()
        release.wait(5)
        return real(*args, **kwargs)

    monkeypatch.setattr(chat_service, "ask", slow)
    first = []
    thread = threading.Thread(target=lambda: first.append(_ask(client, copy)))
    thread.start()
    assert started.wait(5)
    busy = _ask(client, copy)  # the same run is still being answered
    assert busy.status_code == 409 and busy.json()["message"] == CHAT_BUSY_MESSAGE
    release.set()
    thread.join(10)
    assert first[0].status_code == 200 and gate.claim(copy.name)


def test_an_unexpected_failure_is_500_with_streamlits_words(chat_client, monkeypatch, caplog):
    client, copy, _llm = chat_client

    def boom(*_args, **_kwargs):
        raise RuntimeError("secret internals")

    monkeypatch.setattr(agent_service, "chat", boom)
    response = _ask(client, copy)
    assert response.status_code == 500 and response.json()["error"] == "internal"
    assert response.json()["message"] == CHAT_FAILURE and "secret" not in response.text
    assert "secret internals" in caplog.text


def test_a_save_failure_still_answers_with_a_warning(chat_client, monkeypatch):
    client, copy, _llm = chat_client

    def full_disk(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(chat_service, "append_chat", full_disk)
    response = _ask(client, copy)
    assert response.status_code == 200 and response.json()["warning"] == SAVE_FAILURE
    assert [entry["role"] for entry in response.json()["chat"]] == ["designer", "agent"]


def _saving_during_the_answer(monkeypatch, save):
    real = agent_service.chat

    def answer_while_streamlit_saves(*args):
        reply = real(*args)
        save()
        return reply

    monkeypatch.setattr(agent_service, "chat", answer_while_streamlit_saves)


def test_a_turn_saved_by_streamlit_while_the_answer_is_written_is_kept(chat_client, monkeypatch):
    client, copy, _llm = chat_client
    streamlit = (ChatMessage(role="designer", text="streamlit q"), ChatMessage(role="agent", text="streamlit a"))
    _saving_during_the_answer(monkeypatch, lambda: append_chat(copy, copy.name, streamlit))
    body = _ask(client, copy, "web q").json()
    saved = [m.text for m in read_chat_history(copy)]
    assert saved[:3] == ["streamlit q", "streamlit a", "web q"] and len(saved) == 4
    assert saved[3].startswith(TURN.message)  # the engine adds its what-if notes
    assert [entry["text"] for entry in body["chat"]] == saved and body["warning"] is None


def test_a_chat_that_outgrows_its_cap_during_the_answer_is_answered_and_left_alone(chat_client, monkeypatch):
    client, copy, _llm = chat_client
    path = copy / "design_chat.json"
    _saving_during_the_answer(monkeypatch, lambda: path.write_text(" " * (CHAT_MAX_BYTES + 1)))
    response = _ask(client, copy)
    assert response.status_code == 200 and response.json()["warning"] == SAVE_FAILURE
    assert path.stat().st_size == CHAT_MAX_BYTES + 1


@pytest.mark.parametrize("damage", [{"failed": [None, 7, "reserve"], "changes": None}, {"failed": 3, "changes": [{}]},
                                    {"gates": [{"name": ["a"], "passed": False}, {"name": {}, "passed": True}]}])
def test_a_damaged_critic_log_breaks_neither_the_run_nor_a_question(chat_client, damage):
    client, copy, _llm = chat_client
    path = copy / "critic_log.json"
    log = json.loads(path.read_text()) if path.exists() else [{}]
    path.write_text(json.dumps([{**log[-1], **damage}]))
    assert client.get(f"/api/runs/{copy.name}").status_code == 200
    assert _ask(client, copy).status_code == 200


def test_hostile_text_comes_back_verbatim(chat_client, monkeypatch):
    client, copy, _llm = chat_client
    hostile = "<img src=x onerror=alert(1)> [x](javascript:alert(1))"
    turn = DesignerTurn(message=hostile, what_ifs=[], proposal=None, done=True)
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(designer_turns=[turn]))
    body = _ask(client, copy, hostile).json()
    assert [entry["text"] for entry in body["chat"]] == [hostile, hostile]


def test_the_schema_gives_the_chat_cap(chat_client):
    client, _copy, _llm = chat_client
    assert client.get("/api/schema").json()["limits"]["chat_max_chars"] == MAX_MESSAGE_CHARS == 2000


def test_an_oversized_chat_is_409_in_plain_words_and_the_file_is_left_alone(chat_client):
    from src.ui.chat_store import CHAT_MAX_BYTES, CHAT_TOO_LONG
    client, copy, llm = chat_client
    path = copy / "design_chat.json"
    path.write_text(json.dumps({"messages": [{"role": "designer", "text": "x" * (CHAT_MAX_BYTES + 1)}]}))
    before = path.read_bytes()
    response = _ask(client, copy)
    assert response.status_code == 409 and response.json()["error"] == "not_started"
    assert response.json()["message"] == CHAT_TOO_LONG == "This run's chat is too long to continue here."
    assert path.read_bytes() == before
    assert llm.calls == []  # refused before the LLM is asked


def test_a_malformed_failed_gate_does_not_break_a_question(chat_client):
    """A failed gate without a string name (or without a detail) in critic_log.json is skipped in the briefing."""
    client, copy, llm = chat_client
    path = copy / "critic_log.json"
    log = json.loads(path.read_text()) if path.exists() else [{}]
    log[-1] = {**log[-1], "gates": [{"detail": "no name", "passed": False}, {"name": 7, "passed": False},
                                    {"name": "reserve", "passed": False}]}
    path.write_text(json.dumps(log))
    response = _ask(client, copy)
    assert response.status_code == 200
    briefing = json.loads(llm.calls[0][1])
    assert briefing["failed_gates"] == ["reserve: "]
