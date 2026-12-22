"""The design chat's user-facing copy and row builders, with no Streamlit import.

Streamlit's `chat_panel` and the web UI (through the run JSON) show the same strings and the same what-if rows.
Every number in a what-if row comes from the evaluator; LLM-written text is only flattened to one line here, the
caller escapes or defangs it for its own medium.
"""

from typing import Callable, Final, Mapping, Optional, Sequence

from src.agent.design_chat import ChatMessage, WhatIfResult
from src.agent.evaluator import fact_text
from src.schemas.changes import KnobChanges
from src.schemas.knobs import OVERRIDE_BOUNDS
from src.ui.agent_service import AgentRunView, failed_gates
from src.ui.change_format import change_text
from src.ui.plain_labels import CHANGE_LABELS

AIRFRAME_MODE: Final[str] = "airframe"
AUTO_OPEN_MODES: Final[tuple[str, ...]] = ("closure", AIRFRAME_MODE)  # non-convergence opens the chat (spec 7.1)
MAX_MESSAGE_CHARS: Final[int] = 2000
PLACEHOLDER: Final[str] = "Ask about this design, e.g. what would close it while staying electric?"
CHAT_HEADING: Final[str] = "Design chat"
SPINNER_TEXT: Final[str] = "Checking what-ifs with sizing + catalog…"
STRAY_PREFIX: Final[str] = "Warning: numbers in this answer that no solver result backs: "
REVIEW_CHANGE: Final[str] = "Review this change"  # under a proposal: opens the review, runs nothing
NO_LLM_SHORT: Final[str] = "The design chat needs an LLM"
LLM_FAILURE: Final[str] = "The design assistant could not answer: {error}"
CHAT_FAILURE: Final[str] = "The design chat failed unexpectedly; details are in the server log."
SAVE_FAILURE: Final[str] = "The chat could not be saved to the run folder; details are in the server log."
CHECKED_NOTE: Final[str] = "what-ifs checked with sizing + catalog only"
OPENING_GATES: Final[str] = "This design did not pass these checks:"
OPENING_KNOBS: Final[str] = ("I can propose changes to the airframe knobs: {knobs}. Ask what to try; I check every "
                             "what-if with sizing + catalog before I answer.")
WHAT_IF_COLUMNS: Final[tuple[str, ...]] = ("What-if", "Change", "Closes", "MTOW (kg)", "Group", "Note")


def plain(text: str) -> str:
    """One line of text for a st.dataframe cell (shown verbatim, never rendered as markdown)."""
    return " ".join(text.split())


def what_if_note(what_if: WhatIfResult) -> str:
    result = what_if.result
    parts = [what_if.error or (result.reason if result else ""), result.floor_note if result else ""]
    return plain("; ".join(part for part in parts if part)) or "-"


def what_if_rows(message: ChatMessage, view: AgentRunView,
                 knobs: Optional[Mapping[str, float]] = None) -> list[dict[str, str]]:
    """`knobs`: what a knob change is compared with (`change_format.change_rows`)."""
    rows: list[dict[str, str]] = []
    for what_if in message.what_ifs:
        result = what_if.result
        rows.append({
            "What-if": plain(what_if.change.label),
            "Change": change_text(what_if.change, view, plain=True, knobs=knobs),
            "Closes": "-" if result is None else ("yes" if result.closes else "no"),
            "MTOW (kg)": fact_text(None if result is None else result.mtow_kg),
            "Group": "-" if result is None or result.dod_group is None else str(result.dod_group),
            "Note": what_if_note(what_if),
        })
    return rows


def has_effect(message: ChatMessage, view: AgentRunView, knobs: Optional[Mapping[str, float]] = None) -> bool:
    """A proposal worth reviewing: it moves at least one field of the shown run (a knob against `knobs`)."""
    change = message.proposal
    if change is None or change.is_empty() or view.requirements is None:
        return False
    return bool(change.describe(view.requirements, view.design_assumptions, knobs))


def _unchanged(text: str) -> str:
    """The default `escape`: the number text as it is."""
    return text


def stray_numbers_text(numbers: Sequence[str], escape: Callable[[str], str] = _unchanged) -> Optional[str]:
    """The warning under an answer that quotes numbers no solver result backs; None when there are none."""
    if not numbers:
        return None
    return STRAY_PREFIX + ", ".join(escape(n) for n in numbers)


def rounds_text(rounds: int) -> str:
    """The caption under an answer: how many LLM rounds it took, and that what-ifs were checked by solvers only."""
    return f"{rounds} LLM round{'s' if rounds != 1 else ''} · {CHECKED_NOTE}"


def proposal_text(message: ChatMessage, view: AgentRunView,
                  knobs: Optional[Mapping[str, float]] = None) -> Optional[str]:
    """The plain-text proposal line, only when it changes the shown design."""
    if message.proposal is None or not has_effect(message, view, knobs):
        return None
    return f"Proposed: {change_text(message.proposal, view, plain=True, knobs=knobs)}"


def failed_gate_details(view: AgentRunView) -> list[tuple[str, str]]:
    """(name, detail) of each gate the run failed (agent_service.failed_gates: malformed gates are skipped)."""
    return failed_gates(view.gates)


def knobs_text() -> str:
    knobs = ", ".join(f"{CHANGE_LABELS[name]} ({OVERRIDE_BOUNDS[name][0]:g}–{OVERRIDE_BOUNDS[name][1]:g})"
                      for name in KnobChanges.model_fields)
    return OPENING_KNOBS.format(knobs=knobs)
