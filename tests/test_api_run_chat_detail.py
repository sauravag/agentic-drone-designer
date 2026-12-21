"""The run JSON's `chat`, `chat_info` and `lineage` (Task 4), against copies of one real quick G1 run."""
import json
from pathlib import Path

import pytest

from src.agent.design_chat import ChatMessage, WhatIfResult
from src.agent.evaluator import Evaluation
from src.api.chat_payload import CHAT_NEEDS_DESIGN, CHAT_RUN_ACTIVE, chat_json
from src.api.run_detail import running_placeholder
from src.schemas.changes import ChangeSet
from src.ui.change_format import change_text
from src.ui.chat_store import write_chat
from src.ui.chat_text import OPENING_GATES, WHAT_IF_COLUMNS, knobs_text
from src.ui.run_folder import OriginRecord, load_run_view, write_origin
from src.ui.run_lineage import lineage_label_text
from tests.api_helpers import copy_run, edit_summary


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
    assert body["lineage"] == {"text": f"{change_text(change, parent_view, plain=True)} (from run {parent_id}, edited)",
                               "parent_run_id": parent_id}
    orphan = copy_run(run_dir, "20261214T010006Z-orphan")
    edit_summary(orphan, lineage={"parent_run_id": "20250101T000000Z-gone", "change_set": change.model_dump(mode="json"),
                                  "change_source": "manual"})
    assert client.get(f"/api/runs/{orphan.name}").json()["lineage"] == {
        "text": lineage_label_text(change.label, "20250101T000000Z-gone", "manual"),
        "parent_run_id": "20250101T000000Z-gone"}
    described = copy_run(run_dir, "20261214T010007Z-words")
    write_origin(described, OriginRecord(kind="description"))
    assert client.get(f"/api/runs/{described.name}").json()["lineage"] == {"text": "from description",
                                                                          "parent_run_id": None}
    assert client.get(f"/api/runs/{parent_id}").json()["lineage"] is None
