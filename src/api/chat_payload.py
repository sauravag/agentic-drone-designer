"""The chat as the run JSON shows it: every string is display text formatted here (the browser computes nothing).

What-if rows, the stray-number warning, the rounds caption, the proposal line and the airframe opening all come from
`src.ui.chat_text`, the same builders Streamlit's chat panel uses. User and LLM text is returned verbatim. Kept free
of Streamlit.
"""
from typing import Any, Final, Optional, Sequence

from src.agent.design_chat import ChatMessage
from src.api.tables import table
from src.ui.agent_service import AgentRunView
from src.ui.chat_text import (AIRFRAME_MODE, OPENING_GATES, failed_gate_details, has_effect, knobs_text,
                              proposal_text, rounds_text, stray_numbers_text, what_if_rows)
from src.ui.run_folder import FINISHED_DESIGN_STATUSES

CHAT_NEEDS_DESIGN: Final[str] = "The design chat needs a finished design, and this run did not finish one."
CHAT_RUN_ACTIVE: Final[str] = "This run is still being designed; ask about it once it finishes."
PROPOSAL_SOURCE: Final[str] = "chat"


def chat_closed_reason(view: AgentRunView) -> Optional[str]:
    """Why this run cannot take a question; None when it can (a design came out)."""
    return None if view.status in FINISHED_DESIGN_STATUSES else CHAT_NEEDS_DESIGN


def _proposal(message: ChatMessage, view: AgentRunView) -> Optional[dict[str, Any]]:
    """The proposal as text plus its `ChangeSet` data, only when it changes the shown design."""
    if message.proposal is None or not has_effect(message, view):
        return None
    return {"label": message.proposal.label, "text": proposal_text(message, view), "source": PROPOSAL_SOURCE,
            "change": message.proposal.model_dump(mode="json")}


def chat_entry(message: ChatMessage, view: AgentRunView) -> dict[str, Any]:
    rows = what_if_rows(message, view)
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
