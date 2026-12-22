"""The design chat's copy and row builders, Streamlit-free (the Streamlit panel and the web UI share them)."""

import dataclasses

from src.agent.design_chat import ChatMessage, WhatIfResult
from src.agent.evaluator import Evaluation, fact_text
from src.agent.report import inline
from src.schemas.changes import ChangeSet
from src.ui import chat_panel
from src.ui.change_format import change_text
from src.ui.chat_text import (OPENING_GATES, STRAY_PREFIX, WHAT_IF_COLUMNS, failed_gate_details, knobs_text,
                              proposal_text, rounds_text, stray_numbers_text, what_if_rows)


def _change(label: str, **requirements: float) -> ChangeSet:
    return ChangeSet.model_validate({"label": label, "requirements": requirements, "assumptions": {}, "knobs": {}})


def test_what_if_rows_keep_streamlits_columns_and_cells(quick_view) -> None:
    closed = WhatIfResult(_change("Shorter"), Evaluation(True, 4.2, 2, "series_hybrid", 0.8, 3.4, ""), None)
    broken = WhatIfResult(_change("Odd"), None, "out of\nbounds")
    message = ChatMessage(role="agent", text="x", what_ifs=(closed, broken))
    rows = what_if_rows(message, quick_view)
    assert [list(r) for r in rows] == [list(WHAT_IF_COLUMNS)] * 2
    assert (rows[0]["Closes"], rows[0]["MTOW (kg)"], rows[0]["Group"], rows[0]["Note"]) == (
        "yes", fact_text(4.2), "2", "-")
    assert (rows[1]["Closes"], rows[1]["MTOW (kg)"], rows[1]["Note"]) == ("-", "-", "out of bounds")
    assert chat_panel._what_if_rows is what_if_rows


def test_stray_rounds_and_proposal_texts() -> None:
    assert stray_numbers_text(("6.5", "12")) == STRAY_PREFIX + "6.5, 12" and stray_numbers_text(()) is None
    assert rounds_text(1) == "1 LLM round · what-ifs checked with sizing + catalog only"
    assert rounds_text(2).startswith("2 LLM rounds · ")


def test_a_proposal_reads_only_when_it_changes_the_design(quick_view) -> None:
    hours = quick_view.requirements.endurance_hours
    moved = ChatMessage(role="agent", text="x", proposal=_change("Move", endurance_hours=hours + 1))
    same = ChatMessage(role="agent", text="x", proposal=_change("Same", endurance_hours=hours))
    assert proposal_text(moved, quick_view) == f"Proposed: {change_text(moved.proposal, quick_view, plain=True)}"
    assert proposal_text(same, quick_view) is None


def test_the_opening_is_built_from_the_same_parts_streamlit_shows(quick_view) -> None:
    gate = {"name": "reserve", "detail": "<b>20 %</b>", "passed": False}
    view = dataclasses.replace(quick_view, gates=(gate, {"name": "ok", "detail": "", "passed": True}))
    assert failed_gate_details(view) == [("reserve", "<b>20 %</b>")]
    assert chat_panel.opening_message(view) == "\n".join(
        [OPENING_GATES, f"- **{inline('reserve')}**: {inline('<b>20 %</b>')}", "", knobs_text()])
