"""Follow-up chips for a finished run, built on the server from what the run found: a question for each failed gate,
an offer to explore lighter alternatives, and a review of each closing option. No model is asked and no number is
invented: a review chip's text is the solver's `change_text`. Kept free of Streamlit.
"""
from typing import Any, Final, Mapping

from src.api.results_rows import gate_title
from src.schemas.changes import ChangeSet
from src.ui.agent_service import AgentRunView, failed_gates
from src.ui.change_format import change_text
from src.ui.chat_text import MAX_MESSAGE_CHARS
from src.ui.run_folder import FINISHED_DESIGN_STATUSES

MAX_GATE_CHIPS: Final[int] = 3
PIPELINE_GATE: Final[str] = "pipeline"
GATE_QUESTION: Final[str] = "What would close {title}?"
PIPELINE_QUESTION: Final[str] = "What would close this design?"
EXPLORE_TEXT: Final[str] = "Explore lighter alternatives"
REVIEW_TEXT: Final[str] = "Review: {change}"
OPTION_SOURCE: Final[str] = "option"


def _gate_chips(view: AgentRunView) -> list[dict[str, Any]]:
    """A chat question per failed gate, at most MAX_GATE_CHIPS. One too long for the chat box is skipped (a damaged
    gate name), and the next gate takes its place."""
    chips: list[dict[str, Any]] = []
    for name, _detail in failed_gates(view.gates):
        text = PIPELINE_QUESTION if name == PIPELINE_GATE else GATE_QUESTION.format(title=gate_title(name))
        if len(text) > MAX_MESSAGE_CHARS:
            continue
        chips.append({"kind": "chat", "text": text, "message": text})
        if len(chips) == MAX_GATE_CHIPS:
            break
    return chips


def _review_chips(panel: Any, view: AgentRunView) -> list[dict[str, Any]]:
    """A review chip for each closing card of one options panel (None when it has none)."""
    if panel is None:
        return []
    chips = []
    for card in panel["cards"]:
        change = ChangeSet.model_validate(card["change"])  # the card was made from a validated ChangeSet
        chips.append({"kind": "review", "text": REVIEW_TEXT.format(change=change_text(change, view, plain=True)),
                      "source": OPTION_SOURCE, "change": change.model_dump(mode="json")})
    return chips


def suggestions(view: AgentRunView, options: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The chips, in order: gate questions, the explore offer, then reviews of the closing options and of the
    alternatives. `options` is `options_json`'s result. The explore offer shows while there are no usable saved
    alternatives (an empty saved result counts as usable). An unfinished run has none."""
    if view.status not in FINISHED_DESIGN_STATUSES:
        return []
    offer_explore = options["can_explore"] and options["alternatives"] is None
    explore = [{"kind": "explore", "text": EXPLORE_TEXT}] if offer_explore else []
    return [*_gate_chips(view), *explore, *_review_chips(options["closure"], view),
            *_review_chips(options["alternatives"], view)]
