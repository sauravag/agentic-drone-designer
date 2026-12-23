"""Follow-up chips for a finished run, built on the server from what the run found: a question for each failed gate,
an offer to explore lighter alternatives, and a review of the first closing options. No model is asked and no number is
invented: a review chip's text is the solver's `change_text`. Kept free of Streamlit.
"""
from typing import Any, Final, Mapping, Optional, Sequence

from src.api.results_rows import gate_title
from src.schemas.changes import ChangeSet
from src.ui.agent_service import AgentRunView, failed_gates
from src.ui.change_format import change_text
from src.ui.chat_text import MAX_MESSAGE_CHARS
from src.ui.option_guard import checked_change, is_usable
from src.ui.option_text import is_no_lighter
from src.ui.run_folder import FINISHED_DESIGN_STATUSES

MAX_GATE_CHIPS: Final[int] = 3
MAX_REVIEW_CHIPS: Final[int] = 2  # the closing options and the alternatives together; the rest are on their cards
PIPELINE_GATE: Final[str] = "pipeline"
GATE_QUESTION: Final[str] = "What would close {title}?"
PIPELINE_QUESTION: Final[str] = "What would close this design?"
EXPLORE_TEXT: Final[str] = "Explore lighter alternatives"
REVIEW_TEXT: Final[str] = "Review: {change}"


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


def _no_lighter_changes(explored: Optional[Sequence[dict[str, Any]]]) -> list[dict[str, Any]]:
    """The changes of the alternatives that save nothing, as their cards hold them."""
    return [checked_change(option).model_dump(mode="json") for option in explored or ()
            if is_usable(option) and is_no_lighter(option)]


def _review_chips(options: Mapping[str, Any], explored: Optional[Sequence[dict[str, Any]]],
                  view: AgentRunView) -> list[dict[str, Any]]:
    """A review chip for the first MAX_REVIEW_CHIPS closing cards in the order shown, the closure options before the
    alternatives; an alternative that is no lighter gets none."""
    closure, alternatives = ([] if options[name] is None else options[name]["cards"]
                             for name in ("closure", "alternatives"))
    no_lighter = _no_lighter_changes(explored)
    cards = [*closure, *(card for card in alternatives if card["change"] not in no_lighter)]
    chips = []
    for card in cards[:MAX_REVIEW_CHIPS]:
        # the words alone: an alternative's title carries its savings too
        words = change_text(ChangeSet.model_validate(card["change"]), view, plain=True)
        chips.append({"kind": "review", "text": REVIEW_TEXT.format(change=words), "source": card["source"],
                      "change": card["change"]})
    return chips


def suggestions(view: AgentRunView, options: Mapping[str, Any],
                explored: Optional[Sequence[dict[str, Any]]]) -> list[dict[str, Any]]:
    """The chips, in order: gate questions, the explore offer, then reviews of the first closing options or
    alternatives. `options` is `options_json`'s result for the same `explored`. The explore offer shows while there
    are no usable saved alternatives (an empty saved result counts as usable). An unfinished run has none."""
    if view.status not in FINISHED_DESIGN_STATUSES:
        return []
    offer_explore = options["can_explore"] and options["alternatives"] is None
    explore = [{"kind": "explore", "text": EXPLORE_TEXT}] if offer_explore else []
    return [*_gate_chips(view), *explore, *_review_chips(options, explored, view)]
