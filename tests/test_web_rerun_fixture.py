"""The web tests' explore and re-run fixtures against the routes' real answers, on a real run. Its own file, because the
Docker image has the API tests but no `web/` source."""
import copy
import json
from typing import Any, Final

import pytest

from scripts.dump_web_fixtures import WEB_FIXTURES_DIR, fixture_text
from scripts.rerun_fixture import MISSION_NAME, PROPOSAL, RUN_ID
from src.agent.evaluator import Evaluation
from src.agent.explorer import MODEL_ESTIMATE_BASIS_NOTE, ExploreOption
from src.schemas.changes import ChangeSet
from src.ui import agent_service
from src.ui.edit_change import LOCKED_FIELDS, LOCKED_REASON
from tests.api_helpers import copy_run

HOSTILE: Final[str] = "<img src=x onerror=alert(1)>"


def _fixture(name: str) -> dict[str, Any]:
    return json.loads((WEB_FIXTURES_DIR / name).read_text(encoding="utf-8"))


def _answer(client, run_id: str, action: str, body: Any = None) -> dict[str, Any]:
    response = client.post(f"/api/runs/{run_id}/{action}", json=body)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def coast(quick_run):
    """The quick run under the fixture's run id and mission name; yields (client, run_id)."""
    client, _run_id, run_dir = quick_run
    folder = run_dir.parent / RUN_ID
    if not folder.exists():
        copy_run(run_dir, RUN_ID)
        path = folder / "requirements.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "mission_name": MISSION_NAME}))
    return client, RUN_ID


def test_the_draft_fixture_is_the_routes_answer_for_a_real_run(coast):
    client, run_id = coast
    draft = _answer(client, run_id, "rerun/draft", {"source": "chat", "change": PROPOSAL})
    fixture = _fixture("rerun_draft.json")
    assert draft == fixture
    assert draft["review"]["rows"] == {"columns": ["Input", "This run", "New run"],
                                       "rows": [["Endurance (h)", "2", "3"], ["Aspect ratio", "12", "14"]]}
    assert draft["locked"] == {name: LOCKED_REASON for name in LOCKED_FIELDS}
    assert HOSTILE in draft["change"]["label"] and HOSTILE in draft["review"]["change"]["label"]


def test_a_manual_draft_is_the_fixture_without_its_proposal(coast):
    """What `rawManualDraft` in web/src/test/fixtures/index.ts builds."""
    client, run_id = coast
    fixture = _fixture("rerun_draft.json")
    assert _answer(client, run_id, "rerun/draft", {"source": "manual"}) == {
        **fixture, "source": "manual", "change": None, "sheet": fixture["run"], "knobs": [], "review": None}


def test_the_review_and_the_rerun_take_what_the_web_client_sends(coast):
    """The bodies web/src/api/rerunClient.ts builds: the draft's change as the original, then the review's own change
    and kit."""
    client, run_id = coast
    fixture = _fixture("rerun_draft.json")
    body = {"source": fixture["source"], "original": fixture["change"], **copy.deepcopy(fixture["sheet"]),
            "knobs": {knob["key"]: knob["value"] for knob in fixture["knobs"]}}
    reviewed = _answer(client, run_id, "rerun/review", body)
    assert reviewed == fixture["review"]
    real = client.app.state.runner
    seen: list[Any] = []

    def runner(spec, _settings, _hooks):
        seen.append(spec)
        return agent_service.AgentRunView("converged", run_id=None)

    client.app.state.runner = runner
    try:
        response = client.post(f"/api/runs/{run_id}/rerun", json={
            "source": fixture["source"], "change": reviewed["change"], "kit": reviewed["kit"]})
        assert response.status_code == 202, response.text
        with client.stream("GET", f"/api/jobs/{response.json()['job_id']}/events") as events:
            list(events.iter_lines())  # until it ends
    finally:
        client.app.state.runner = real
    assert set(response.json()) == {"job_id", "clarification"}
    assert seen[0].rerun.change == ChangeSet.model_validate(fixture["review"]["change"])


def test_the_explore_fixture_is_the_routes_answer(coast, monkeypatch):
    """The search is replaced by one closing and one failing option; everything the page gets is the route's own."""
    client, run_id = coast
    shorter, smaller = (ChangeSet.model_validate({"label": label, "requirements": requirements, "assumptions": {},
                                                  "knobs": {}})
                        for label, requirements in ((f"Shorter {HOSTILE}", {"endurance_hours": 1.5}),
                                                    ("Smaller radius", {"combat_radius_km": 7.0})))
    closing = ExploreOption("endurance", shorter, Evaluation(True, 4.2, 1, "electric", 0.8, None, ""), 0.25, True, 0.6,
                            False, basis=MODEL_ESTIMATE_BASIS_NOTE, kit_closed=True, kit_closed_saved_kg=0.3)
    failing = ExploreOption("radius", smaller, Evaluation(False, None, None, None, None, None, f"too heavy {HOSTILE}"),
                            0.5, False, None, False)
    monkeypatch.setattr(agent_service, "explore", lambda _view, _db: (closing, failing))
    answer = _answer(client, run_id, "explore")
    assert answer["options"]["alternatives"]["cards"] and answer["options"]["alternatives"]["others"]
    assert answer == _fixture("explore_response.json"), (
        f"explore_response.json is stale; its new text is:\n{fixture_text(answer)}")
