"""A re-run of a run with solver knobs: what the user approved is kept, what the critic moved starts again, and the
review says both. In every case the review is compared with what the engine is given."""
import itertools
import json
from typing import Any, Final, Optional

import pytest

from src.agent.evaluator import Evaluation
from src.agent.explorer import MODEL_ESTIMATE_BASIS_NOTE, ExploreOption
from src.api.rerun_knobs import RULE_KNOBS
from src.schemas.changes import ChangeSet, KnobChanges
from src.schemas.knobs import (CD0_CORRECTION_KEY, GUST_RATING_KEY, MIN_POD_DIAMETER_KEY, OVERRIDE_BOUNDS,
                               OVERRIDE_DEFAULTS, ROOT_THICKNESS_SCALE_KEY)
from src.ui import agent_service
from src.ui.agent_service import AgentRunView
from src.ui.explore_store import write_explored
from src.ui.run_folder import load_run_view
from tests.api_helpers import copy_run, edit_summary, job_events

_RUN_NUMBERS = itertools.count(1)
AR: Final[str] = "aspect_ratio"


@pytest.fixture
def knob_client(quick_run):
    """A fresh copy of the quick run per test; yields (client, run_id)."""
    client, _run_id, run_dir = quick_run
    yield client, copy_run(run_dir, f"20261224T{next(_RUN_NUMBERS):06d}Z-knobs").name


def _folder(client, run_id):
    return client.app.state.settings.outputs_root / run_id


def _change(label="Proposal", knobs=None, **requirements) -> dict[str, Any]:
    return {"label": label, "requirements": requirements, "assumptions": {}, "knobs": knobs or {}}


def _parent(client, run_id, approved: Optional[dict] = None, ended: Optional[dict] = None, **summary) -> None:
    """Make the run a re-run whose reviewed change set `approved`, and that ended at `ended` (`approved` by default)."""
    lineage = {"parent_run_id": "20261101T000000Z-older", "change_source": "chat", "fabrication_changes": [],
               "change_set": _change("Approved earlier", approved)}
    edit_summary(_folder(client, run_id), lineage=lineage if approved else None,
                 final_overrides=ended if ended is not None else (approved or {}), **summary)


def _post(client, run_id, path, body, status=200):
    response = client.post(f"/api/runs/{run_id}/{path}", json=body)
    assert response.status_code == status, response.text
    return response.json()


def _draft(client, run_id, source="manual", change=None):
    return _post(client, run_id, "rerun/draft", {"source": source} | ({} if change is None else {"change": change}))


def _review(client, run_id, draft, status=200, knobs=None, kit=None, **requirements):
    sheet = draft["sheet"]
    return _post(client, run_id, "rerun/review", {
        "source": draft["source"], "original": draft["change"],
        "requirements": {**sheet["requirements"], **requirements}, "design_assumptions": sheet["design_assumptions"],
        "knobs": {**{k["key"]: k["value"] for k in draft["knobs"]}, **(knobs or {})},
        "kit": {**sheet["kit"], "values": {**sheet["kit"]["values"], **(kit or {})}}}, status)


def _engine_knobs(client, run_id, monkeypatch, draft, review) -> dict[str, float]:
    """The knobs the engine is started with when the reviewed change is run, through the real `agent_service.rerun`;
    also checks that the review's rows and what the engine gets tell the same story."""
    calls: list[tuple] = []

    def fake(args, prompt, requirements, knobs, assumptions, lineage, llm, fabrication=None, parse_notes=()):
        calls.append((requirements, knobs, lineage))
        return AgentRunView("converged", run_id=None)

    with monkeypatch.context() as patch:
        patch.setattr(agent_service, "_run_agent", fake)
        body = {"source": draft["source"], "change": review["change"], "kit": review["kit"]}
        events = job_events(client, _post(client, run_id, "rerun", body, 202)["job_id"])
    assert events[-1][0] == "done", events[-1]
    (_requirements, knobs, lineage), = calls
    assert lineage.change_set.model_dump(mode="json") == review["change"]
    started = {k["key"]: OVERRIDE_DEFAULTS[k["key"]] for k in draft["knobs"]} | knobs
    rows = {label: (old, new) for label, old, new in review["rows"]["rows"]}
    for knob in draft["knobs"]:
        if started[knob["key"]] == knob["run_value"]:
            assert knob["label"] not in rows
        else:
            assert float(rows[knob["label"]][0].split(" ")[0]) == knob["run_value"]
            assert float(rows[knob["label"]][1]) == started[knob["key"]]
    return knobs


def _rows(review):
    return review["rows"]["rows"]


# ---------------------------------------------------------------------------------------------- the user's own edit ---
def test_a_manual_edit_keeps_the_approved_knob(knob_client, monkeypatch):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    draft = _draft(client, run_id)
    assert draft["change"] is None and draft["review"] is None
    assert draft["knobs"] == [{"key": AR, "label": "Aspect ratio", "min": 4.0, "max": 25.0, "run_value": 14.0,
                               "value": 14.0}]
    review = _review(client, run_id, draft, endurance_hours=1.5)
    assert _rows(review) == [["Endurance (h)", "2", "1.5"]]
    assert review["change"]["knobs"][AR] == 14.0 and review["change"]["label"] == "Endurance (h) 2 → 1.5"
    assert review["caption"].endswith(" Kept from the original: Aspect ratio 14.")
    assert _engine_knobs(client, run_id, monkeypatch, draft, review) == {AR: 14.0}


def test_an_untouched_sheet_with_a_kept_knob_is_no_change(knob_client):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    refused = _review(client, run_id, _draft(client, run_id), status=422)
    assert refused["message"] == "'No edits' does not change anything in this design"
    change = _change("Same", {AR: 14.0})
    kit = _draft(client, run_id)["run"]["kit"]
    refused = _post(client, run_id, "rerun", {"source": "chat", "change": change, "kit": kit}, 422)
    assert refused["message"] == "'Same' does not change anything in this design"


def test_a_kit_only_change_keeps_the_approved_knob(knob_client, monkeypatch):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    draft = _draft(client, run_id)
    review = _review(client, run_id, draft, kit={"bed_width_m": 500})
    assert _rows(review) == [["Bed width (mm)", "600", "500"]]
    assert review["change"]["label"] == "Kit settings: Bed width (mm) 600 → 500"
    assert _engine_knobs(client, run_id, monkeypatch, draft, review) == {AR: 14.0}


@pytest.mark.parametrize("value, new", [(12, "12"), (16, "16")])
def test_a_kept_knob_can_be_set_back_or_moved(knob_client, monkeypatch, value, new):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    draft = _draft(client, run_id)
    review = _review(client, run_id, draft, knobs={AR: value})
    assert _rows(review) == [["Aspect ratio", "14", new]]
    assert review["change"]["label"] == f"Aspect ratio 14 → {new}" and review["change"]["knobs"][AR] == value
    assert "Kept" not in review["caption"] and "checked" not in review["caption"]
    assert _engine_knobs(client, run_id, monkeypatch, draft, review) == {AR: float(value)}


def test_a_run_without_knobs_says_nothing_about_them(knob_client, monkeypatch):
    client, run_id = knob_client
    _parent(client, run_id)
    draft = _draft(client, run_id)
    review = _review(client, run_id, draft, endurance_hours=1.5)
    assert draft["knobs"] == [] and set(review["change"]["knobs"].values()) == {None}
    assert review["caption"].endswith(" It uses the original's laser kit settings.")
    assert _engine_knobs(client, run_id, monkeypatch, draft, review) == {}


# ---------------------------------------------------------------------------------------------------- the critic's ---
def test_what_the_critic_moved_starts_again_and_the_review_says_so(knob_client, monkeypatch):
    client, run_id = knob_client
    _parent(client, run_id, None, {AR: 10.434783, "tail_volume_h": 0.6, "fuselage_length_factor": 0.869565})
    draft = _draft(client, run_id)
    assert draft["knobs"] == []
    review = _review(client, run_id, draft, endurance_hours=1.5)
    assert review["caption"].endswith(
        " Automatic adjustments start again: Aspect ratio from 12 (the original ended at 10.43), Horizontal tail "
        "volume from 0.5 (the original ended at 0.6), Fuselage length factor from 1 (the original ended at 0.8696).")
    assert _rows(review) == [["Endurance (h)", "2", "1.5"]]
    assert _engine_knobs(client, run_id, monkeypatch, draft, review) == {}


def test_the_rule_only_adjustments_are_named_in_words(knob_client):
    client, run_id = knob_client
    _parent(client, run_id, None, {CD0_CORRECTION_KEY: 0.012, ROOT_THICKNESS_SCALE_KEY: 1.06,
                                   MIN_POD_DIAMETER_KEY: 0.15, GUST_RATING_KEY: 9.1, "reserve_fraction": 0.25,
                                   "something_else": 3.0})
    caption = _review(client, run_id, _draft(client, run_id), endurance_hours=1.5)["caption"]
    assert caption.endswith(
        " Automatic adjustments start again: Measured drag correction (m²) from none (the original ended at 0.012), "
        "Wing root thickness scale from 1 (the original ended at 1.06), Minimum pod width (m) from none (the original "
        "ended at 0.15), Gust rating (m/s) from none (the original ended at 9.1), Energy reserve from the design "
        "assumptions (the original ended at 0.25).")


def test_approved_and_automatic_knobs_together(knob_client, monkeypatch):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0, "tail_volume_v": 0.05}, {AR: 16.0, "tail_volume_v": 0.05, "tail_volume_h": 0.6})
    draft = _draft(client, run_id)
    assert [(k["key"], k["run_value"]) for k in draft["knobs"]] == [(AR, 14.0), ("tail_volume_v", 0.05)]
    review = _review(client, run_id, draft, endurance_hours=1.5)
    assert review["caption"].endswith(
        " Kept from the original: Aspect ratio 14, Vertical tail volume 0.05. Automatic adjustments start again: "
        "Aspect ratio from 14 (the original ended at 16), Horizontal tail volume from 0.5 (the original ended at 0.6).")
    assert _engine_knobs(client, run_id, monkeypatch, draft, review) == {AR: 14.0, "tail_volume_v": 0.05}
    moved = _review(client, run_id, draft, knobs={AR: 15})
    assert _rows(moved) == [["Aspect ratio", "14 (approved; this run ended at 16)", "15"]]
    assert _engine_knobs(client, run_id, monkeypatch, draft, moved) == {AR: 15.0, "tail_volume_v": 0.05}


# --------------------------------------------------------------------------------------------------- proposals (1f) ---
RESET = (" Back to the default: Aspect ratio 12 (approved as 14 in the original), because this proposal was checked "
         "without it.")


@pytest.mark.parametrize("source", ["chat", "option"])
def test_a_proposal_checked_at_the_defaults_runs_at_the_defaults(knob_client, monkeypatch, source):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0}, status="not_converged")
    draft = _draft(client, run_id, source, _change("Shorter", endurance_hours=1.5))
    assert draft["knobs"][0]["run_value"] == 14.0 and draft["knobs"][0]["value"] == 12.0
    assert draft["change"]["knobs"][AR] is None  # the proposal as sent; the review's change is the one that runs
    review = draft["review"]
    assert _rows(review) == [["Endurance (h)", "2", "1.5"], ["Aspect ratio", "14", "12"]]
    assert review["caption"].endswith(RESET) and review["change"]["label"] == "Shorter"
    assert _review(client, run_id, draft) == review
    assert _engine_knobs(client, run_id, monkeypatch, draft, review) == {AR: 12.0}
    kept = _review(client, run_id, draft, knobs={AR: 14})  # the user keeps the approved value after all
    assert _rows(kept) == [["Endurance (h)", "2", "1.5"]]
    assert "Kept from the original: Aspect ratio 14." in kept["caption"]
    assert _engine_knobs(client, run_id, monkeypatch, draft, kept) == {AR: 14.0}


def test_a_proposed_knob_wins_over_the_approved_one(knob_client, monkeypatch):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    draft = _draft(client, run_id, "chat", _change("Slimmer", {AR: 16.0}))
    assert _rows(draft["review"]) == [["Aspect ratio", "14", "16"]]
    assert _engine_knobs(client, run_id, monkeypatch, draft, draft["review"]) == {AR: 16.0}


def test_a_proposal_of_the_default_is_a_change_on_an_approved_knob(knob_client, monkeypatch):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    draft = _draft(client, run_id, "chat", _change("Back", {AR: 12.0}))
    assert draft["problems"] == [] and _rows(draft["review"]) == [["Aspect ratio", "14", "12"]]
    assert _engine_knobs(client, run_id, monkeypatch, draft, draft["review"]) == {AR: 12.0}


@pytest.mark.parametrize("proposal", [_change("Same", endurance_hours=2.0), _change("Same")])
def test_draft_and_review_agree_on_a_proposal_that_only_resets_the_knob(knob_client, monkeypatch, proposal):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    draft = _draft(client, run_id, "chat", proposal)
    assert draft["problems"] == [] and _rows(draft["review"]) == [["Aspect ratio", "14", "12"]]
    assert _review(client, run_id, draft) == draft["review"]
    assert _engine_knobs(client, run_id, monkeypatch, draft, draft["review"]) == {AR: 12.0}


def test_draft_and_review_agree_on_a_proposal_that_changes_nothing(knob_client):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    draft = _draft(client, run_id, "chat", _change("Same", {AR: 14.0}))
    words = "'Same' does not change anything in this design"
    assert draft["review"] is None and draft["problems"] == [words]
    assert _review(client, run_id, draft, status=422)["message"] == words


def _explored(client, run_id, change, kit_closed):
    option = ExploreOption("endurance", ChangeSet.model_validate(change),
                           Evaluation(True, 2.5, 1, "electric", 0.8, None, ""), 0.25, True, 0.6, False,
                           basis=MODEL_ESTIMATE_BASIS_NOTE, kit_closed=kit_closed, kit_closed_saved_kg=0.3)
    write_explored(_folder(client, run_id), run_id, [option.to_json()])


@pytest.mark.parametrize("kit_closed, value", [(True, 14.0), (False, 12.0)])
def test_an_alternative_closed_on_the_runs_own_knobs_keeps_them(knob_client, monkeypatch, kit_closed, value):
    """Explore closes its chosen option on the run's knobs; the rest are ranked at the defaults."""
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    change = _change("Shorter", endurance_hours=1.5)
    _explored(client, run_id, change, kit_closed)
    draft = _draft(client, run_id, "option", change)
    assert draft["knobs"][0]["value"] == value
    assert (RESET in draft["review"]["caption"]) is not kit_closed
    assert _engine_knobs(client, run_id, monkeypatch, draft, draft["review"]) == {AR: value}


@pytest.mark.parametrize("closed_at_draft", [True, False])
def test_exploring_again_does_not_label_an_unedited_alternative_edited(knob_client, monkeypatch, closed_at_draft):
    """The draft showed 14 (closed on the kit) or 12 (only ranked). Another alternative is the closed one by the time of
    the review, which would now draft the other value; the user changed nothing."""
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    change = _change("Shorter", endurance_hours=1.5)
    _explored(client, run_id, change, kit_closed=closed_at_draft)
    draft = _draft(client, run_id, "option", change)
    shown = draft["knobs"][0]["value"]
    assert shown == (14.0 if closed_at_draft else 12.0)
    _explored(client, run_id, change, kit_closed=not closed_at_draft)
    review = _review(client, run_id, draft)
    assert review["change"] == draft["review"]["change"] and review["change"]["label"] == "Shorter"
    assert _rows(review) == _rows(draft["review"])
    # The caption gives the knob's state, with a reason only when the alternative closed by now was checked without it.
    knob_note = (" Kept from the original: Aspect ratio 14." if closed_at_draft else BACK)
    assert review["caption"].endswith(knob_note)
    assert _engine_knobs(client, run_id, monkeypatch, draft, review) == {AR: shown}
    for edits in ({"knobs": {AR: 16}}, {"endurance_hours": 1.4}):  # what the user does change is still said
        assert _review(client, run_id, draft, **edits)["change"]["label"] == "Shorter (edited)"


@pytest.mark.parametrize("closed_at_draft, other", [(True, 12.0), (False, 14.0)])
def test_known_limit_switching_an_alternatives_knob_by_hand_is_not_labelled(knob_client, monkeypatch, closed_at_draft,
                                                                           other):
    """A known limit, pinned so that a change to it is noticed: an alternative may have been drafted with the approved
    knob or with the default, and the server cannot tell which. Moving it from one to the other by hand is therefore not
    labelled "(edited)". What runs and what the rows list are the user's values."""
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    change = _change("Shorter", endurance_hours=1.5)
    _explored(client, run_id, change, kit_closed=closed_at_draft)
    draft = _draft(client, run_id, "option", change)
    assert draft["knobs"][0]["value"] == (14.0 if closed_at_draft else 12.0)
    review = _review(client, run_id, draft, knobs={AR: other})
    assert review["change"]["label"] == "Shorter"
    assert (["Aspect ratio", "14", "12"] in _rows(review)) is (other == 12.0)
    assert _engine_knobs(client, run_id, monkeypatch, draft, review) == {AR: other}


def test_keeping_the_approved_knob_of_a_chat_proposal_is_an_edit(knob_client):
    """A chat proposal is always checked without the approved knob, so its draft can only have shown the default."""
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    draft = _draft(client, run_id, "chat", _change("Shorter", endurance_hours=1.5))
    assert _review(client, run_id, draft, knobs={AR: 14})["change"]["label"] == "Shorter (edited)"


BACK = " Back to the default: Aspect ratio 12 (approved as 14 in the original)."


def test_the_user_setting_a_kit_closed_alternative_to_the_default_is_given_no_reason(knob_client, monkeypatch):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    change = _change("Shorter", endurance_hours=1.5)
    _explored(client, run_id, change, kit_closed=True)  # checked with 14, so "checked without it" would be false
    draft = _draft(client, run_id, "option", change)
    review = _review(client, run_id, draft, knobs={AR: 12})
    assert review["caption"].endswith(BACK) and ["Aspect ratio", "14", "12"] in _rows(review)
    assert _engine_knobs(client, run_id, monkeypatch, draft, review) == {AR: 12.0}


@pytest.mark.parametrize("proposed", [12.0, 16.0])
def test_a_knob_the_proposal_sets_itself_is_given_no_reason(knob_client, proposed):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    draft = _draft(client, run_id, "chat", _change("Back", {AR: proposed}, endurance_hours=1.5))
    review = _review(client, run_id, draft, knobs={AR: 12})
    assert review["caption"].endswith(BACK)
    if proposed == 12.0:
        assert review == draft["review"]


def test_each_reset_knob_gets_the_reason_only_where_it_is_true(knob_client):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0, "tail_volume_v": 0.05})
    draft = _draft(client, run_id, "chat", _change("Back", {AR: 12.0}))
    assert draft["review"]["caption"].endswith(
        " Back to the default: Aspect ratio 12 (approved as 14 in the original). Back to the default: Vertical tail "
        "volume 0.04 (approved as 0.05 in the original), because this proposal was checked without it.")
    assert _review(client, run_id, draft) == draft["review"]


def test_a_knob_set_to_where_the_run_ended_is_not_said_twice(knob_client):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0}, {AR: 16.0, "tail_volume_h": 0.6})
    caption = _review(client, run_id, _draft(client, run_id), knobs={AR: 16})["caption"]
    assert caption.endswith(" Automatic adjustments start again: Aspect ratio from 16, Horizontal tail volume from 0.5 "
                            "(the original ended at 0.6).")


def test_the_chat_offers_the_review_of_a_default_on_an_approved_knob(knob_client):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    message = {"role": "agent", "text": "Try it.", "what_ifs": [], "proposal": _change("Back", {AR: 12.0}),
               "stray_numbers": [], "rounds": 1}
    (_folder(client, run_id) / "design_chat.json").write_text(json.dumps({"run_id": run_id, "messages": [message]}))
    chat = client.get(f"/api/runs/{run_id}").json()["chat"]
    assert chat[0]["proposal"]["text"] == "Proposed: Aspect ratio 14 → 12"


# ------------------------------------------------------------------------------------------------ hand-written ---
def test_a_change_that_leaves_out_an_approved_knob_is_refused(knob_client):
    client, run_id = knob_client
    _parent(client, run_id, {AR: 14.0})
    kit = _draft(client, run_id)["run"]["kit"]
    body = {"source": "manual", "change": _change("x", endurance_hours=1.5), "kit": kit}
    refused = _post(client, run_id, "rerun", body, 422)
    assert refused["field_errors"] == ["Aspect ratio: this is not the reviewed change, because it leaves out this "
                                       "run's approved value (14). Review the change again, then re-run"]
    assert client.get("/api/jobs").json()["jobs"] == []


@pytest.mark.parametrize("value", [99.0, 12.0])
def test_a_damaged_or_default_approved_value_is_not_carried(knob_client, value):
    client, run_id = knob_client
    _parent(client, run_id, {AR: value}, {})
    assert _draft(client, run_id)["knobs"] == []


# ------------------------------------------------------------------------------------------------------ chains ---
def test_a_chain_of_two_reruns_keeps_the_approved_knob_and_reads_sensibly(knob_client):
    """Real designs: 14 is approved on the first, and only the endurance is edited on the next."""
    client, run_id = knob_client

    def run(parent_id, draft, review):
        body = {"source": draft["source"], "change": review["change"], "kit": review["kit"]}
        return job_events(client, _post(client, parent_id, "rerun", body, 202)["job_id"])[-1][1]["run_id"]

    draft = _draft(client, run_id, "chat", _change("Slimmer", {AR: 13.0}))
    first = run(run_id, draft, draft["review"])
    draft = _draft(client, first)
    second = run(first, draft, _review(client, first, draft, endurance_hours=1.5))
    child = load_run_view(_folder(client, second))
    assert child.lineage.change_set.knobs.aspect_ratio == 13.0
    passes = json.loads((_folder(client, second) / "critic_log.json").read_text())
    assert child.sizing_overrides.get(AR) is not None and passes
    if len(passes) == 1:
        assert child.sizing.aspect_ratio == pytest.approx(13.0)
    assert client.get(f"/api/runs/{second}").json()["lineage"]["text"] == (
        f"Endurance (h) 2 → 1.5 (from run {first}, edited)")
    listed = next(i for i in client.get("/api/runs").json()["items"] if i["run_id"] == second)
    assert listed["change_text"] == f"Endurance (h) 2 → 1.5 (from run {first}, edited)"
    report = (_folder(client, second) / "design_report.md").read_text()
    assert f"Derived from run {first} (manual): Endurance (h) 2 → 1.5\n" in report
    assert [k["value"] for k in _draft(client, second)["knobs"]] == [13.0]  # and a third would keep it too


def test_every_solver_adjustment_is_a_knob_or_named_in_the_caption():
    """One that is neither would start again without a word: a new one needs its words in RULE_KNOBS."""
    known = {*KnobChanges.model_fields, *RULE_KNOBS}
    assert set(OVERRIDE_BOUNDS) | set(OVERRIDE_DEFAULTS) == known
