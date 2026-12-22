"""A run's options as its JSON shows them: closure options of a design that did not close, and the saved alternatives.

Every string is worded by `src.ui.option_text`, the builders Streamlit's cards use; user and LLM text is returned
verbatim. The options come from files that may be damaged or hand-edited: one that cannot be shown whole is skipped
(warned about once per file version), so it never stops a run from opening. Kept free of Streamlit.
"""
import json
import math
from pathlib import Path
from typing import Any, Final, Mapping, Optional, Sequence

from src.schemas.changes import ChangeSet
from src.ui.agent_service import STATUS_CONVERGED, AgentRunView
from src.ui.change_format import change_text
from src.ui.explore_store import EXPLORE_FILE
from src.ui.option_text import (ALTERNATIVES_HEADING, CLOSURE_MODE, NO_ALTERNATIVES, OTHERS_HEADING, card_detail,
                                card_title, options_heading, other_line, readable_change)
from src.ui.run_folder import OPTIONS_FILE, warn_once

OPTION_SOURCE: Final[str] = "option"
SKIPPED_OPTIONS: Final[str] = "%s in %s has options that cannot be shown; skipping option(s) %s"
# What the text builders raise on a damaged option (a huge integer overflows; a deeply nested value recurses).
DAMAGED: Final[tuple[type[Exception], ...]] = (KeyError, TypeError, ValueError, AttributeError, OverflowError,
                                               RecursionError)


def _checked_change(option: Mapping[str, Any]) -> ChangeSet:
    """The option's change; raises one of DAMAGED unless the option can be sent as JSON and holds what its text states
    (whether it closes, and the mass of a closing one or the reason of any other)."""
    json.dumps(option, allow_nan=False, ensure_ascii=False).encode("utf-8")  # as the response is: no NaN, no surrogate
    if not isinstance(option["closes"], bool):
        raise TypeError("closes is not true or false")
    result = option["result"]
    if option["closes"]:
        mass = result["mtow_kg"]
        if isinstance(mass, bool) or not math.isfinite(mass):
            raise TypeError("mtow_kg is not a number")
    elif not isinstance(result["reason"], str):
        raise TypeError("reason is not text")
    change = readable_change(option)
    if change is None:
        raise ValueError("the change does not validate")
    return change


def _card(option: dict[str, Any], change: ChangeSet, view: AgentRunView, saving: bool) -> dict[str, Any]:
    return {"title": card_title(option, change_text(change, view, plain=True), saving), "detail": card_detail(option),
            "label": change.label, "source": OPTION_SOURCE, "change": change.model_dump(mode="json")}


def option_cards(options: Sequence[dict[str, Any]], view: AgentRunView, saving: bool) -> dict[str, Any]:
    """The closing options as cards and the rest as lines, in the explorer's order. `saving` is True for the
    alternatives (explore.json, with their savings), False for the closure options (options.json)."""
    cards: list[dict[str, Any]] = []
    others: list[str] = []
    kept: list[dict[str, Any]] = []
    skipped: list[str] = []
    for index, option in enumerate(options):
        try:
            change = _checked_change(option)
            if option["closes"]:
                cards.append(_card(option, change, view, saving))
            else:
                others.append(other_line(option, view))
        except DAMAGED as exc:
            skipped.append(f"{index} ({type(exc).__name__})")
        else:
            kept.append(option)
    if skipped:
        name = EXPLORE_FILE if saving else OPTIONS_FILE
        warn_once(Path(view.out_dir or ".") / name, SKIPPED_OPTIONS, name, view.run_id, ", ".join(skipped),
                  kind="skipped-options")
    return {"heading": ALTERNATIVES_HEADING if saving else options_heading(tuple(kept)), "cards": cards,
            "others_heading": OTHERS_HEADING if others else None, "others": others,
            "empty": NO_ALTERNATIVES if saving and not options else None}


def _panel(options: Optional[Sequence[dict[str, Any]]], view: AgentRunView, saving: bool) -> Optional[dict[str, Any]]:
    """The options' cards, or None when there is nothing to show: none were saved, or every one is damaged (which must
    not read as "nothing found")."""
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
