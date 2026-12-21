"""Acceptance: a follow-up asked through the API on a reopened run matches the live run, across two restarts, and
"changed from run X" survives a restart."""
import pytest

pytest.importorskip("fastapi")

from src.agent.design_chat import ChatMessage
from src.api.chat_payload import chat_json
from src.schemas.changes import ChangeSet
from src.ui import agent_service
from src.ui.change_format import change_text
from src.ui.examples import G1_ELECTRIC_FW
from src.ui.presenters import form_defaults
from src.ui.run_folder import load_run_view
from src.ui.run_lineage import lineage_label_text
from tests.agent_fakes import ScriptedLLM
from tests.api_helpers import api_client, api_settings, copy_run, edit_summary, job_events
from tests.test_design_chat import _checking, _endurance, _final

Q1, Q2 = "What would close it with less mass?", "And at 2.5 h?"
# Each question takes two model calls: one checks a what-if, one answers.
TURN_1 = (_checking(_endurance(3.0)), _final("3 h closes", _endurance(3.0)))
TURN_2 = (_checking(_endurance(2.5)), _final("2.5 h is also worth a look"))


def _post(client, run_id: str, message: str):
    return client.post(f"/api/runs/{run_id}/chat", json={"message": message})


def test_a_follow_up_on_a_reopened_run_matches_the_live_run(tmp_path, catalog, monkeypatch):
    settings = api_settings(tmp_path, catalog)
    live = agent_service.run(settings.outputs_root, catalog, False, False, lambda m: None,
                             requirements=G1_ELECTRIC_FW)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    live_llm, api_llm = (ScriptedLLM(designer_turns=[*TURN_1, *TURN_2]) for _ in range(2))
    monkeypatch.setattr(agent_service, "make_llm", lambda: live_llm)
    first = agent_service.chat(live, (), Q1, catalog)
    second = agent_service.chat(live, (ChatMessage("designer", Q1), first), Q2, catalog)
    monkeypatch.setattr(agent_service, "make_llm", lambda: api_llm)
    with api_client(settings) as client:  # a fresh server: the run exists only on disk
        assert _post(client, live.run_id, Q1).status_code == 200
    with api_client(settings) as client:  # restarted: the first turn comes back from design_chat.json
        second_response = _post(client, live.run_id, Q2)
        assert second_response.status_code == 200
        body = second_response.json()
    assert api_llm.calls == live_llm.calls  # the same briefing, round for round, for both questions
    history = (ChatMessage("designer", Q1), first, ChatMessage("designer", Q2), second)
    assert body["chat"] == chat_json(history, live)


def test_changed_from_survives_a_restart(tmp_path, catalog):
    settings = api_settings(tmp_path, catalog)
    change = ChangeSet.model_validate({"label": "Raise endurance", "requirements": {"endurance_hours": 8.0},
                                       "assumptions": {}, "knobs": {}})
    with api_client(settings) as client:
        job_id = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick",
                                                "source": "description"}).json()["job_id"]
        parent_id = job_events(client, job_id)[-1][1]["run_id"]
        parent_dir = settings.outputs_root / parent_id
        child = copy_run(parent_dir, "20261221T230000Z-child")
        edit_summary(child, lineage={"parent_run_id": parent_id, "change_set": change.model_dump(mode="json"),
                                     "change_source": "manual"})
    with api_client(settings) as client:  # restarted: nothing in memory, the parent is loaded from disk
        items = {item["run_id"]: item for item in client.get("/api/runs").json()["items"]}
        detail = client.get(f"/api/runs/{child.name}").json()
    assert items[parent_id]["change_text"] == "from description"
    assert items[child.name]["change_text"] == lineage_label_text(change.label, parent_id, "manual")
    worded = change_text(change, load_run_view(parent_dir), plain=True)
    assert worded != change.label  # so the page text can only have come from the loaded parent
    assert detail["lineage"] == {"text": f"{worded} (from run {parent_id}, edited)", "parent_run_id": parent_id}
    assert items[child.name]["parent_run_id"] == detail["lineage"]["parent_run_id"] == parent_id
