"""A run's options as its JSON shows them: closure options of a design that did not close, and the alternatives.

Every string is worded by `src.ui.option_text`, the builders Streamlit's cards use; user and LLM text is returned
verbatim. Options read from a file are already checked (`run_folder.readable_options`); a live result is checked here.
Kept free of Streamlit.
"""
import logging
from operator import itemgetter
from typing import Any, Final, Optional, Sequence

from src.schemas.changes import ChangeSet
from src.ui.agent_service import STATUS_CONVERGED, AgentRunView
from src.ui.change_format import change_text
from src.ui.option_guard import DAMAGED, checked_change, skips_text
from src.ui.option_text import (ALTERNATIVES_HEADING, CLOSURE_MODE, NO_ALTERNATIVES, OTHERS_HEADING, card_detail,
                                card_title, options_heading, other_line, savings_order)

logger: Final[logging.Logger] = logging.getLogger(__name__)
OPTION_SOURCE: Final[str] = "option"


def _card(option: dict[str, Any], change: ChangeSet, view: AgentRunView, saving: bool) -> dict[str, Any]:
    return {"title": card_title(option, change_text(change, view, plain=True), saving), "detail": card_detail(option),
            "label": change.label, "source": OPTION_SOURCE, "change": change.model_dump(mode="json")}


def option_cards(options: Sequence[dict[str, Any]], view: AgentRunView, saving: bool) -> dict[str, Any]:
    """The closing options as cards and the rest as lines, in the explorer's order. `saving` is True for the
    alternatives (with their savings, and the ones that save nothing last), False for the closure options. A skipped
    option is logged by its place in `options`, not by where it would be shown."""
    cards: list[dict[str, Any]] = []
    others: list[str] = []
    kept: list[dict[str, Any]] = []
    skipped: list[tuple[int, Exception]] = []
    for index in savings_order(options) if saving else range(len(options)):
        option = options[index]
        try:
            change = checked_change(option)
            if option["closes"]:
                cards.append(_card(option, change, view, saving))
            else:
                others.append(other_line(option, view))
        except DAMAGED as exc:
            skipped.append((index, exc))
        else:
            kept.append(option)
    if skipped:
        logger.warning("run %s: options from the explorer cannot be used; skipping %s", view.run_id,
                       skips_text(sorted(skipped, key=itemgetter(0)), len(options)))
    return {"heading": ALTERNATIVES_HEADING if saving else options_heading(tuple(kept)), "cards": cards,
            "others_heading": OTHERS_HEADING if others else None, "others": others,
            "empty": NO_ALTERNATIVES if saving and not options else None}


def _panel(options: Optional[Sequence[dict[str, Any]]], view: AgentRunView, saving: bool) -> Optional[dict[str, Any]]:
    """The options' cards, or None when there is nothing to show: none were saved, or every one of a live result is
    damaged (which must not read as "nothing found")."""
    if options is None:
        return None
    panel = option_cards(options, view, saving)
    return panel if panel["cards"] or panel["others"] or panel["empty"] else None


def can_explore(view: AgentRunView) -> bool:
    """What `agent_service.explore` needs: a converged design with its sizing."""
    return view.status == STATUS_CONVERGED and view.sizing is not None


def options_json(view: AgentRunView, explored: Optional[Sequence[dict[str, Any]]]) -> dict[str, Any]:
    """The run JSON's `options`; `explored` is None for a run that was never explored, () when nothing was found."""
    closure = view.options if view.explorer_mode == CLOSURE_MODE else ()
    return {"note": view.explorer_note, "explanation": view.options_explanation,
            "closure": _panel(closure, view, saving=False), "alternatives": _panel(explored, view, saving=True),
            "can_explore": can_explore(view)}
