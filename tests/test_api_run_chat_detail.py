"""The run JSON's `chat`, `chat_info` and `lineage` (Task 4), against copies of one real quick G1 run."""
import json
import logging
from pathlib import Path

import pytest

from src.agent.design_chat import ChatMessage, WhatIfResult
from src.agent.evaluator import Evaluation
from src.api.chat_payload import CHAT_NEEDS_DESIGN, CHAT_RUN_ACTIVE, chat_json
from src.agent.agent_schemas import DesignerTurn
from src.api import routes_runs
from src.api.run_detail import running_placeholder
from src.schemas.changes import ChangeSet
from src.ui.change_format import change_text
from src.ui import agent_service
from src.ui.chat_store import CHAT_MAX_BYTES, write_chat
from src.ui.chat_text import OPENING_GATES, WHAT_IF_COLUMNS, knobs_text
from src.ui.run_folder import OriginRecord, load_run_view, write_origin
from src.ui.run_lineage import lineage_label_text
from tests.agent_fakes import ScriptedLLM
from tests.api_helpers import copy_run, edit_summary
from tests.test_design_chat import _change as _flat_change, _final


def _change(label: str, **requirements: float) -> ChangeSet:
    return ChangeSet.model_validate({"label": label, "requirements": requirements, "assumptions": {}, "knobs": {}})


def _pair(view) -> tuple[ChatMessage, ChatMessage]:
    hours = view.requirements.endurance_hours
    moved = _change("Longer endurance", endurance_hours=hours + 1)
    what_ifs = (WhatIfResult(moved, Evaluation(True, 4.2, 2, "electric", 0.8, 3.4, ""), None),
                WhatIfResult(_change("Odd"), None, "out of\nbounds"))
    designer = ChatMessage(role="designer", text="What if it flew longer?")
    reply = ChatMessage(role="agent", text="Try 3 h.", what_ifs=what_ifs, proposal=moved,
                        stray_numbers=("6.5",), rounds=1)
    return designer, reply


def _saved(quick_run, run_id: str) -> tuple[object, Path, tuple[ChatMessage, ChatMessage]]:
    client, _id, run_dir = quick_run
    copy = copy_run(run_dir, run_id)
    messages = _pair(load_run_view(copy))
    write_chat(copy, run_id, messages)
    return client, copy, messages


def test_the_run_json_carries_each_saved_message_for_display(quick_run):
    client, copy, (designer, reply) = _saved(quick_run, "20261214T010000Z-chat")
    body = client.get("/api/runs/20261214T010000Z-chat").json()
    assert body["chat"] == chat_json((designer, reply), load_run_view(copy))
    assert body["chat"][0] == {"role": "designer", "text": designer.text, "what_ifs": None, "stray_text": None,
                               "rounds_text": None, "proposal": None}
    answer = body["chat"][1]
    assert answer["what_ifs"]["columns"] == list(WHAT_IF_COLUMNS) and len(answer["what_ifs"]["rows"]) == 2
    assert answer["rounds_text"].startswith("1 LLM round") and answer["stray_text"].endswith("6.5")
    proposal = answer["proposal"]
    assert proposal["change"] == reply.proposal.model_dump(mode="json")
    assert proposal["text"].startswith("Proposed: ") and proposal["source"] == "chat"


def test_a_proposal_that_changes_nothing_is_not_offered(quick_run):
    client, _id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T010001Z-same")
    hours = load_run_view(copy).requirements.endurance_hours
    write_chat(copy, copy.name, (ChatMessage(role="agent", text="x", proposal=_change("Same", endurance_hours=hours),
                                             rounds=1),))
    assert client.get(f"/api/runs/{copy.name}").json()["chat"][0]["proposal"] is None


def test_a_malformed_saved_message_is_skipped_and_the_rest_show(quick_run):
    client, _id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T010002Z-bad")
    (copy / "design_chat.json").write_text(json.dumps({"messages": [
        {"role": "user", "text": "x"}, {"role": "designer", "text": "good"}]}))
    chat = client.get(f"/api/runs/{copy.name}").json()["chat"]
    assert [m["text"] for m in chat] == ["good"]


def test_the_airframe_opening_lists_failed_gates_and_knob_bounds(quick_run):
    client, _id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T010003Z-airframe")
    edit_summary(copy, explorer_mode="airframe")
    log = json.loads((copy / "critic_log.json").read_text()) if (copy / "critic_log.json").exists() else [{}]
    log[-1] = {**log[-1], "gates": [{"name": "reserve", "detail": "20 % short", "passed": False}]}
    (copy / "critic_log.json").write_text(json.dumps(log))
    info = client.get(f"/api/runs/{copy.name}").json()["chat_info"]
    assert info["opening"] == {"heading": OPENING_GATES, "gates": [{"name": "reserve", "detail": "20 % short"}],
                               "knobs": knobs_text()}
    assert info["closed_reason"] is None


def test_chat_info_says_why_a_run_cannot_take_a_question(quick_run, monkeypatch):
    client, run_id, run_dir = quick_run
    body = client.get(f"/api/runs/{run_id}").json()
    assert body["chat_info"] == {"opening": None, "closed_reason": None}
    copy = copy_run(run_dir, "20261214T010004Z-stopped")
    (copy / "run_summary.json").unlink()
    assert client.get(f"/api/runs/{copy.name}").json()["chat_info"]["closed_reason"] == CHAT_NEEDS_DESIGN
    monkeypatch.setattr(client.app.state.jobs, "active_run_id", lambda: run_id)
    assert client.get(f"/api/runs/{run_id}").json()["chat_info"]["closed_reason"] == CHAT_RUN_ACTIVE
    assert running_placeholder(run_id)["chat_info"] == {"opening": None, "closed_reason": CHAT_RUN_ACTIVE}
    assert running_placeholder(run_id)["chat"] == [] and running_placeholder(run_id)["lineage"] is None


def test_lineage_reads_like_streamlits_history(quick_run):
    client, parent_id, run_dir = quick_run
    parent_view = load_run_view(run_dir)
    change = _change("Endurance (h) 2 → 8", endurance_hours=8.0)
    copy = copy_run(run_dir, "20261214T010005Z-child")
    edit_summary(copy, lineage={"parent_run_id": parent_id, "change_set": change.model_dump(mode="json"),
                                "change_source": "manual"})
    body = client.get(f"/api/runs/{copy.name}").json()
    worded = change_text(change, parent_view, plain=True)
    assert body["lineage"] == {"text": f"{worded} (from run {parent_id}, edited)", "parent_run_id": parent_id}
    orphan = copy_run(run_dir, "20261214T010006Z-orphan")
    edit_summary(orphan, lineage={"parent_run_id": "20250101T000000Z-gone",
                                  "change_set": change.model_dump(mode="json"), "change_source": "manual"})
    assert client.get(f"/api/runs/{orphan.name}").json()["lineage"] == {
        "text": lineage_label_text(change.label, "20250101T000000Z-gone", "manual"),
        "parent_run_id": "20250101T000000Z-gone"}
    described = copy_run(run_dir, "20261214T010007Z-words")
    write_origin(described, OriginRecord(kind="description"))
    assert client.get(f"/api/runs/{described.name}").json()["lineage"] == {"text": "from description",
                                                                          "parent_run_id": None}
    assert client.get(f"/api/runs/{parent_id}").json()["lineage"] is None


def _lineage_of(change: ChangeSet, parent_id: str) -> dict:
    return {"parent_run_id": parent_id, "change_set": change.model_dump(mode="json"), "change_source": "manual"}


def test_a_parent_folder_that_does_not_open_reads_as_the_stored_label(quick_run, tmp_path, caplog):
    client, _id, run_dir = quick_run
    parent_id = "20261214T010008Z-hollow"
    (run_dir.parent / parent_id).mkdir()  # a run folder with no requirements.json: UnsupportedRunError
    change = _change("Endurance (h) 2 → 8", endurance_hours=8.0)
    copy = copy_run(run_dir, "20261214T010009Z-hollowchild")
    edit_summary(copy, lineage=_lineage_of(change, parent_id))
    with caplog.at_level(logging.WARNING):
        response = client.get(f"/api/runs/{copy.name}")
    assert response.status_code == 200
    assert response.json()["lineage"] == {"text": lineage_label_text(change.label, parent_id, "manual"),
                                          "parent_run_id": parent_id}
    assert any(parent_id in record.getMessage() and "cannot be opened" in record.getMessage()
               for record in caplog.records)


def test_a_run_that_names_itself_as_its_parent_opens(quick_run):
    client, _id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T010010Z-selfish")
    change = _change("Endurance (h) 2 → 8", endurance_hours=8.0)
    edit_summary(copy, lineage=_lineage_of(change, copy.name))
    response = client.get(f"/api/runs/{copy.name}")
    assert response.status_code == 200
    lineage = response.json()["lineage"]
    assert lineage["parent_run_id"] == copy.name and lineage["text"].endswith(f"(from run {copy.name}, edited)")


def test_an_oversized_chat_file_is_unreadable_and_warns_once(quick_run, caplog):
    client, _id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T010011Z-huge")
    padding = "x" * (CHAT_MAX_BYTES + 1)
    (copy / "design_chat.json").write_text(json.dumps({"messages": [{"role": "designer", "text": padding}]}))
    with caplog.at_level(logging.WARNING):
        first, second = client.get(f"/api/runs/{copy.name}"), client.get(f"/api/runs/{copy.name}")
    assert first.status_code == second.status_code == 200 and first.json()["chat"] == []
    assert sum("design_chat.json" in record.getMessage() for record in caplog.records) == 1


def test_a_real_reply_with_a_failed_what_if_goes_through_the_run_json(quick_run, monkeypatch):
    client, _id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T010012Z-live")
    view = load_run_view(copy)
    hours = view.requirements.endurance_hours
    turns = [DesignerTurn(message="checking", done=False, proposal=None,
                          what_ifs=[_flat_change("Longer", endurance_hours=hours + 1),
                                    _flat_change("Absurd", endurance_hours=-5)]),
             _final("Longer works.", _flat_change("Longer", endurance_hours=hours + 1))]
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(designer_turns=turns))
    question = ChatMessage(role="designer", text="more endurance?")
    reply = agent_service.chat(view, (), question.text, client.app.state.settings.db_path)
    write_chat(copy, copy.name, (question, reply))
    answer = client.get(f"/api/runs/{copy.name}").json()["chat"][1]
    assert answer["what_ifs"]["columns"] == list(WHAT_IF_COLUMNS) and len(answer["what_ifs"]["rows"]) == 2
    assert answer["rounds_text"].startswith("2 LLM rounds") and answer["proposal"]["text"].startswith("Proposed: ")
    failed_what_if = next(w for w in reply.what_ifs if w.error is not None)
    failed_row = answer["what_ifs"]["rows"][[w.change.label for w in reply.what_ifs].index("Absurd")]
    assert failed_what_if.error and failed_what_if.error in failed_row[answer["what_ifs"]["columns"].index("Note")]
    assert answer == chat_json((question, reply), view)[1]


def test_an_oversized_chat_closes_the_chat_in_plain_words(quick_run):
    from src.ui.chat_store import CHAT_TOO_LONG
    client, _id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T010013Z-huge")
    padding = "x" * (CHAT_MAX_BYTES + 1)
    (copy / "design_chat.json").write_text(json.dumps({"messages": [{"role": "designer", "text": padding}]}))
    info = client.get(f"/api/runs/{copy.name}").json()["chat_info"]
    assert info["closed_reason"] == CHAT_TOO_LONG


@pytest.mark.parametrize("bad_gate", [{"detail": "no name", "passed": False}, {"name": 7, "passed": False},
                                      {"name": None, "detail": "x", "passed": False}])
def test_a_failed_gate_without_a_string_name_is_skipped_not_a_500(quick_run, bad_gate):
    client, _id, run_dir = quick_run
    copy = copy_run(run_dir, f"20261214T0100{14 + len(json.dumps(bad_gate)) % 40:02d}Z-gate")
    edit_summary(copy, explorer_mode="airframe")
    log = json.loads((copy / "critic_log.json").read_text()) if (copy / "critic_log.json").exists() else [{}]
    log[-1] = {**log[-1], "gates": [bad_gate, {"name": "reserve", "detail": "20 % short", "passed": False}]}
    (copy / "critic_log.json").write_text(json.dumps(log))
    response = client.get(f"/api/runs/{copy.name}")
    assert response.status_code == 200
    assert response.json()["chat_info"]["opening"]["gates"] == [{"name": "reserve", "detail": "20 % short"}]
