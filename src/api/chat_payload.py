"""The chat as the run JSON shows it: every string is display text formatted here (the browser computes nothing).

What-if rows, the stray-number warning, the rounds caption, the proposal line and the airframe opening all come from
`src.ui.chat_text`, the same builders Streamlit's chat panel uses. User and LLM text is returned verbatim. Kept free
of Streamlit.
"""
from pathlib import Path
from typing import Any, Final, Optional, Sequence

from src.agent.design_chat import ChatMessage
from src.api.tables import table
from src.ui.agent_service import AgentRunView
from src.ui.change_format import approved_knobs
from src.ui.chat_store import CHAT_TOO_LONG, chat_too_long
from src.ui.chat_text import (AIRFRAME_MODE, OPENING_GATES, failed_gate_details, has_effect, knobs_text,
                              proposal_text, rounds_text, stray_numbers_text, what_if_rows)
from src.ui.run_folder import FINISHED_DESIGN_STATUSES

CHAT_NEEDS_DESIGN: Final[str] = "The design chat needs a finished design, and this run did not finish one."
CHAT_RUN_ACTIVE: Final[str] = "This run is still being designed; ask about it once it finishes."
PROPOSAL_SOURCE: Final[str] = "chat"


def chat_closed_reason(view: AgentRunView) -> Optional[str]:
    """Why this run cannot take a question; None when it can (a design came out and its saved chat is readable:
    an oversized design_chat.json reads as empty, so answering would overwrite it)."""
    if view.status not in FINISHED_DESIGN_STATUSES:
        return CHAT_NEEDS_DESIGN
    if view.out_dir is not None and chat_too_long(Path(view.out_dir)):
        return CHAT_TOO_LONG
    return None


def _proposal(message: ChatMessage, view: AgentRunView) -> Optional[dict[str, Any]]:
    """The proposal as text plus its `ChangeSet` data, only when it changes the shown design. A knob is compared with
    the value approved on the run, as in the review."""
    knobs = approved_knobs(view)
    if message.proposal is None or not has_effect(message, view, knobs):
        return None
    return {"label": message.proposal.label, "text": proposal_text(message, view, knobs), "source": PROPOSAL_SOURCE,
            "change": message.proposal.model_dump(mode="json")}


def chat_entry(message: ChatMessage, view: AgentRunView) -> dict[str, Any]:
    rows = what_if_rows(message, view, approved_knobs(view))
    return {"role": message.role, "text": message.text, "what_ifs": table(rows) if rows else None,
            "stray_text": stray_numbers_text(message.stray_numbers),
            "rounds_text": rounds_text(message.rounds) if message.role == "agent" else None,
            "proposal": _proposal(message, view)}


def chat_json(history: Sequence[ChatMessage], view: AgentRunView) -> list[dict[str, Any]]:
    return [chat_entry(message, view) for message in history]


def opening_json(view: AgentRunView) -> Optional[dict[str, Any]]:
    """The airframe opening message (failed gates and knob bounds); None for any other run."""
    if view.explorer_mode != AIRFRAME_MODE:
        return None
    return {"heading": OPENING_GATES, "gates": [{"name": name, "detail": detail}
                                                 for name, detail in failed_gate_details(view)],
            "knobs": knobs_text()}


def chat_info(view: AgentRunView) -> dict[str, Any]:
    return {"opening": opening_json(view), "closed_reason": chat_closed_reason(view)}
