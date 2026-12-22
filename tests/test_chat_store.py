"""The Streamlit-free chat store: ChatMessage.from_json and design_chat.json in Streamlit's own format."""

import json
import logging
import os
from pathlib import Path

import pytest

from src.agent.agent_schemas import DesignerTurn
from src.agent.design_chat import ChatMessage, WhatIfResult, answer
from src.ui.chat_store import message_json, read_chat_history, write_chat
from src.ui.run_folder import CHAT_FILE
from tests.agent_fakes import ScriptedLLM
from tests.test_design_chat import _ctx, _endurance, _final, db  # noqa: F401  (db is a fixture)

MESSAGE_KEYS = {"role", "text", "what_if_results", "rounds", "stray_numbers", "proposal"}


def _reply(db: Path) -> ChatMessage:
    turn = DesignerTurn(message="3 h closes", what_ifs=[_endurance(3.0)], proposal=_endurance(3.0), done=True)
    return answer(ScriptedLLM(designer_turns=[turn]), _ctx(db), (), "q")


def test_a_message_round_trips_through_json(db: Path) -> None:
    reply = _reply(db)
    restored = ChatMessage.from_json(message_json(reply))
    assert message_json(restored) == message_json(reply)
    assert restored.to_json() == reply.to_json() and restored.proposal == reply.proposal
    assert [w.facts() for w in restored.what_ifs] == [w.facts() for w in reply.what_ifs]


def test_a_what_if_with_an_error_and_no_result_round_trips(db: Path) -> None:
    what_if = _reply(db).what_ifs[0]
    failed = WhatIfResult(change=what_if.change, result=None, error="out of bounds")
    assert WhatIfResult.from_json(failed.to_json()) == failed


def test_write_then_read_gives_the_history_back(tmp_path: Path, db: Path) -> None:
    designer = ChatMessage(role="designer", text="q")
    reply = _reply(db)
    write_chat(tmp_path, "r", (designer, reply))
    raw = json.loads((tmp_path / CHAT_FILE).read_text(encoding="utf-8"))
    assert raw["run_id"] == "r" and len(raw["messages"]) == 2
    assert all(set(m) == MESSAGE_KEYS for m in raw["messages"])
    restored = read_chat_history(tmp_path)
    assert [m.to_json() for m in restored] == [m.to_json() for m in (designer, reply)]
    assert [message_json(m) for m in restored] == raw["messages"]


def test_an_older_message_with_only_role_and_text_reads(tmp_path: Path) -> None:
    (tmp_path / CHAT_FILE).write_text(json.dumps({"messages": [{"role": "designer", "text": "hi"}]}))
    assert read_chat_history(tmp_path) == (ChatMessage(role="designer", text="hi"),)


def test_a_missing_chat_file_reads_as_empty(tmp_path: Path) -> None:
    assert read_chat_history(tmp_path) == ()


GOOD = {"role": "designer", "text": "hi"}


@pytest.mark.parametrize("bad", [{"role": "user", "text": "x"}, {"role": "agent", "text": 3},
                                 {"role": "agent", "text": "x", "what_if_results": "no"},
                                 {"role": "agent", "text": "x", "rounds": "two"},
                                 {"role": "agent", "text": "x", "stray_numbers": "7"},
                                 {"role": "agent", "text": "x", "proposal": {"label": ""}}])
def test_a_malformed_message_is_skipped_with_a_warning(tmp_path: Path, caplog: pytest.LogCaptureFixture,
                                                       bad: dict[str, object]) -> None:
    (tmp_path / CHAT_FILE).write_text(json.dumps({"messages": [GOOD, bad, GOOD]}))
    with caplog.at_level(logging.WARNING):
        history = read_chat_history(tmp_path)
    assert history == (ChatMessage(role="designer", text="hi"),) * 2
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and "message(s) 1" in warnings[0].getMessage()
    assert str(tmp_path) in warnings[0].getMessage()


def test_the_warned_index_is_the_position_in_the_messages_array(tmp_path: Path,
                                                                caplog: pytest.LogCaptureFixture) -> None:
    bad = {"role": "user", "text": "x"}
    (tmp_path / CHAT_FILE).write_text(json.dumps({"messages": ["stray", GOOD, bad]}))
    with caplog.at_level(logging.WARNING):
        history = read_chat_history(tmp_path)
    assert history == (ChatMessage(role="designer", text="hi"),)
    assert "message(s) 0, 2" in [r for r in caplog.records if r.levelno == logging.WARNING][0].getMessage()


def test_one_warning_kind_does_not_hide_another_for_the_same_file(tmp_path: Path,
                                                                  caplog: pytest.LogCaptureFixture) -> None:
    from src.ui.run_folder import warn_once
    path = tmp_path / CHAT_FILE
    path.write_text("{}")
    with caplog.at_level(logging.WARNING):
        warn_once(path, "first kind", kind="a")
        warn_once(path, "second kind", kind="b")
        warn_once(path, "first kind again", kind="a")
    assert [r.getMessage() for r in caplog.records] == ["first kind", "second kind"]


@pytest.mark.parametrize("field,value", [("closes", "yes"), ("closes", 1), ("mtow_kg", "x"), ("mtow_kg", True),
                                         ("dod_group", True), ("dod_group", 1.5), ("propulsion", 3),
                                         ("battery_mass_kg", "1"), ("fuel_mass_kg", [1]), ("reason", None),
                                         ("reserve_floor_applied", "0.2")])
def test_a_wrong_typed_evaluation_field_is_a_value_error(db: Path, field: str, value: object) -> None:
    data = _reply(db).what_ifs[0].to_json()
    data["result"] = {**data["result"], field: value}
    with pytest.raises(ValueError):
        WhatIfResult.from_json(data)


def test_a_bad_message_warns_once_per_file_not_on_every_read(tmp_path: Path,
                                                             caplog: pytest.LogCaptureFixture) -> None:
    (tmp_path / CHAT_FILE).write_text(json.dumps({"messages": [GOOD, {"role": "user", "text": "x"}]}))
    with caplog.at_level(logging.WARNING):
        read_chat_history(tmp_path)
        read_chat_history(tmp_path)
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


def test_a_failed_write_leaves_the_old_file_whole(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_chat(tmp_path, "r", (ChatMessage(role="designer", text="first"),))
    before = read_chat_history(tmp_path)

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(OSError):
        write_chat(tmp_path, "r", (ChatMessage(role="designer", text="second"),))
    monkeypatch.undo()
    assert read_chat_history(tmp_path) == before
    assert [p.name for p in tmp_path.iterdir()] == [CHAT_FILE]


def test_append_chat_adds_the_new_turns_after_what_is_on_disk(tmp_path: Path) -> None:
    from src.ui.chat_store import append_chat
    web = (ChatMessage(role="designer", text="web q"), ChatMessage(role="agent", text="web a"))
    write_chat(tmp_path, "r", web)
    new = (ChatMessage(role="designer", text="st q"), ChatMessage(role="agent", text="st a"))
    saved = append_chat(tmp_path, "r", new)
    assert [m.text for m in saved] == ["web q", "web a", "st q", "st a"]
    assert read_chat_history(tmp_path) == saved


def test_append_chat_starts_the_file_when_there_is_none(tmp_path: Path) -> None:
    from src.ui.chat_store import append_chat
    new = (ChatMessage(role="designer", text="q"), ChatMessage(role="agent", text="a"))
    assert append_chat(tmp_path, "r", new) == new
    assert read_chat_history(tmp_path) == new


def test_an_oversized_chat_is_too_long_and_append_chat_leaves_it_alone(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import chat_store
    from src.ui.chat_store import ChatTooLong, append_chat, chat_too_long
    assert not chat_too_long(tmp_path)  # no file yet
    write_chat(tmp_path, "r", (ChatMessage(role="designer", text="x" * 200),))
    assert not chat_too_long(tmp_path)
    before = (tmp_path / CHAT_FILE).read_bytes()
    monkeypatch.setattr(chat_store, "CHAT_MAX_BYTES", 100)
    assert chat_too_long(tmp_path)
    with pytest.raises(ChatTooLong):
        append_chat(tmp_path, "r", (ChatMessage(role="designer", text="more"),))
    assert (tmp_path / CHAT_FILE).read_bytes() == before
