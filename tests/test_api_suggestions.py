"""The follow-up chips of the run JSON and the explore response: built from what the run found, never by a model."""
import json
from dataclasses import replace
from typing import Any

import pytest

from src.api.options_payload import options_json
from src.api.suggestions import MAX_GATE_CHIPS, MAX_REVIEW_CHIPS, suggestions
from src.ui import agent_service
from src.ui.agent_service import AgentRunView
from src.ui.change_format import change_text
from src.schemas.changes import ChangeSet
from src.ui.chat_text import MAX_MESSAGE_CHARS
from src.ui.option_text import CLOSURE_MODE

EXPLORE_CHIP = {"kind": "explore", "text": "Explore lighter alternatives"}


def _gate(name: Any, passed: Any = False) -> dict[str, Any]:
    return {"name": name, "detail": "x", "passed": passed}


def _option(hours: float, closes: bool = True, saved: float = 0.5, **more: Any) -> dict[str, Any]:
    change = {"label": f"Endurance {hours}", "requirements": {"endurance_hours": hours}, "assumptions": {},
              "knobs": {}}
    result = {"mtow_kg": 2.5, "dod_group": 1} if closes else {"reason": "too heavy"}
    return {"closes": closes, "result": result, "change": change, "mtow_saved_kg": saved if closes else None,
            **more}


def _chips(view: AgentRunView, explored: Any = None) -> list[dict[str, Any]]:
    return suggestions(view, options_json(view, explored), explored)


def _failed(view: AgentRunView, *gates: dict[str, Any]) -> AgentRunView:
    return replace(view, status="not_converged", sizing=None, gates=gates)


def test_a_failed_gate_asks_what_would_close_it(quick_view):
    chips = _chips(_failed(quick_view, _gate("reserve")))
    assert chips == [{"kind": "chat", "text": "What would close Energy reserve?",
                      "message": "What would close Energy reserve?"}]


def test_the_pipeline_gate_reads_as_the_design(quick_view):
    chips = _chips(_failed(quick_view, _gate("pipeline")))
    assert [c["text"] for c in chips] == ["What would close this design?"]
    assert chips[0]["message"] == chips[0]["text"]


def test_a_passing_gate_gets_no_question(quick_view):
    assert _chips(_failed(quick_view, _gate("reserve", True), _gate("stall", None))) == []
    assert len(_chips(_failed(quick_view, _gate("reserve"), _gate("stall", None)))) == 1  # the same gate, failed


def test_at_most_three_gate_questions_and_malformed_gates_are_skipped(quick_view):
    gates = [_gate(None), _gate(7), _gate("a_gate"), _gate("b_gate"), _gate("c_gate"), _gate("d_gate")]
    chips = _chips(_failed(quick_view, *gates))
    assert MAX_GATE_CHIPS == 3
    assert [c["text"] for c in chips] == [f"What would close {n} gate?" for n in ("A", "B", "C")]


def test_a_gate_question_longer_than_the_chat_allows_is_skipped(quick_view):
    long_name = "x" * MAX_MESSAGE_CHARS
    chips = _chips(_failed(quick_view, _gate(long_name), _gate("reserve")))
    assert [c["text"] for c in chips] == ["What would close Energy reserve?"]
    assert all(len(c["message"]) <= MAX_MESSAGE_CHARS for c in chips)


def test_a_converged_run_offers_explore_until_it_is_explored(quick_view):
    assert quick_view.status == "converged" and quick_view.sizing is not None
    assert _chips(quick_view) == [EXPLORE_CHIP]  # never explored
    assert _chips(quick_view, ()) == []  # explored, nothing found: usable results exist, the chip hides
    assert _chips(quick_view, (_option(1.5),))[0]["kind"] == "review"  # explored: no explore chip
    assert EXPLORE_CHIP not in _chips(quick_view, (_option(1.5),))


def test_an_all_damaged_saved_result_still_offers_explore(quick_view):
    # read_explored gives None for it, which options_json shows as no alternatives
    assert _chips(quick_view, None) == [EXPLORE_CHIP]


def test_a_run_that_cannot_be_explored_offers_no_explore(quick_view):
    assert EXPLORE_CHIP in _chips(quick_view)
    assert EXPLORE_CHIP not in _chips(replace(quick_view, sizing=None))
    assert EXPLORE_CHIP not in _chips(replace(quick_view, status="not_converged"))


def _reviewed_hours(chips: list[dict[str, Any]]) -> list[float]:
    return [c["change"]["requirements"]["endurance_hours"] for c in chips if c["kind"] == "review"]


def test_only_the_first_two_options_shown_get_a_review_chip(quick_view):
    assert MAX_REVIEW_CHIPS == 2
    closing = (_option(1.8), _option(1.7, closes=False), _option(1.6), _option(1.5), _option(1.4))
    failed = replace(quick_view, status="not_converged", explorer_mode=CLOSURE_MODE, options=closing)
    assert _reviewed_hours(_chips(failed)) == [1.8, 1.6]
    assert _reviewed_hours(_chips(quick_view, closing)) == [1.8, 1.6]
    both = replace(failed, options=closing[:2])  # one cap over the closing options and the alternatives together
    assert _reviewed_hours(_chips(both, (_option(1.3), _option(1.2)))) == [1.8, 1.3]


def test_an_alternative_that_is_no_lighter_gets_no_chip(quick_view):
    explored = (_option(1.8, saved=0.04), _option(1.7, saved=-0.2), _option(1.6, saved=0.9, kit_closed_saved_kg=0.0),
                _option(1.5))
    assert _reviewed_hours(_chips(quick_view, explored)) == [1.5]
    assert _chips(quick_view, explored[:3]) == []  # explored, so no explore chip either
    titles = [card["title"] for card in options_json(quick_view, explored)["alternatives"]["cards"]]
    assert [title.split(" → ")[1] for title in titles] == [
        "1.5: model estimate: MTOW − 0.5 kg", "1.8: model estimate: about the same weight",
        "1.7: model estimate: 0.2 kg heavier",
        "1.6: model estimate: MTOW − 0.9 kg; kit-closed: about the same weight"]


def test_each_closing_option_can_be_reviewed(quick_view):
    closure = replace(quick_view, status="not_converged", explorer_mode=CLOSURE_MODE,
                      options=(_option(1.5), _option(1.0, closes=False), _option(1.2)))
    chips = _chips(closure)
    assert len(chips) == 2
    for chip, source in zip(chips, (_option(1.5), _option(1.2))):
        expected = change_text(ChangeSet.model_validate(source["change"]), closure, plain=True)
        assert chip == {"kind": "review", "text": f"Review: {expected}", "source": "option",
                        "change": ChangeSet.model_validate(source["change"]).model_dump(mode="json")}
    assert "Endurance (h)" in chips[0]["text"] and "→" in chips[0]["text"]  # the solver's numbers, not the label


def test_closing_options_come_before_alternatives_and_after_gates(quick_view):
    view = replace(quick_view, status="not_converged", explorer_mode=CLOSURE_MODE, options=(_option(1.5),),
                   gates=(_gate("reserve"),))
    chips = _chips(view, (_option(1.0),))
    assert [c["kind"] for c in chips] == ["chat", "review", "review"]
    assert [c["change"]["requirements"]["endurance_hours"] for c in chips[1:]] == [1.5, 1.0]


def test_no_llm_is_ever_called(quick_view, monkeypatch):
    def touched(*_args, **_kwargs):
        raise AssertionError("a chip must not need a model")

    monkeypatch.setattr(agent_service, "make_llm", touched)
    monkeypatch.setattr(agent_service, "chat", touched)
    monkeypatch.setattr(agent_service, "explore", touched)
    view = replace(quick_view, gates=(_gate("reserve"),), explorer_mode=CLOSURE_MODE, options=(_option(1.5),))
    chips = _chips(view)
    assert {c["kind"] for c in chips} == {"chat", "explore", "review"}  # non-empty, so the guard above proved something


def test_an_unfinished_run_has_none(quick_view):
    for status in ("running", "error", "clarification", "interrupted"):
        view = replace(quick_view, status=status, gates=(_gate("reserve"),), options=(_option(1.5),),
                       explorer_mode=CLOSURE_MODE)
        assert _chips(view, (_option(1.0),)) == [], status
        finished = _chips(replace(view, status="not_converged"), (_option(1.0),))
        assert [c["kind"] for c in finished] == ["chat", "review", "review"]  # only the status hides them


def test_an_old_run_with_little_saved_has_none(quick_view):
    bare = AgentRunView("not_converged")  # no gates, no sizing, no options
    assert _chips(bare) == []
    assert _chips(AgentRunView("converged")) == []  # no sizing: nothing to explore
    assert _chips(AgentRunView("converged", sizing=quick_view.sizing)) == [EXPLORE_CHIP]


def test_a_chip_survives_a_json_round_trip(quick_view):
    view = replace(quick_view, gates=(_gate("reserve"),))
    chips = _chips(view)
    assert chips and json.loads(json.dumps(chips)) == chips
