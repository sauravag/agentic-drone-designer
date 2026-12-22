"""Design chat panel (spec 7.1, 7.3): the designer asks, the assistant checks what-ifs with the solver and may
propose a change. A proposal never runs by itself: its button only fills the review panel (design_loop).

Session key: `chat_<run_id>` (tuple of ChatMessage, designer and agent turns, oldest first). Every exchange is
also appended to the run folder's `design_chat.json` (after any turns the web saved). All LLM-written (and designer-typed) text is rendered
through `report.defang` / `inline` (st.dataframe cells show text verbatim, so they get plain single-line text);
every number in the what-if table comes from the evaluator. After an airframe failure the chat opens with a
deterministic message (failed gates and the knobs that may change); it is not an LLM turn and is not saved.
"""

import logging
from pathlib import Path
from typing import Final, Optional

import streamlit as st

from src.agent.design_chat import ChatMessage
from src.agent.llm import LLMError
from src.agent.providers import LLMConfigError
from src.agent.report import defang, inline
from src.ui import agent_service, design_loop
from src.ui.agent_service import AgentRunView
from src.ui.change_format import change_text
from src.ui.chat_store import ChatTooLong, append_chat
from src.ui.chat_text import (AIRFRAME_MODE, AUTO_OPEN_MODES, CHAT_FAILURE, CHAT_HEADING, LLM_FAILURE,
                              MAX_MESSAGE_CHARS, NO_LLM_SHORT, OPENING_GATES, PLACEHOLDER, REVIEW_CHANGE, SAVE_FAILURE,
                              SPINNER_TEXT, failed_gate_details, has_effect, knobs_text, rounds_text,
                              stray_numbers_text, what_if_rows)

logger = logging.getLogger(__name__)

_what_if_rows = what_if_rows  # the old private name, kept for tests/test_ui.py

CHAT_INPUT_KEY: Final[str] = "design_chat"
HISTORY_PREFIX: Final[str] = "chat_"
PROPOSAL_PREFIX: Final[str] = "use_proposal_"
ROLE_AVATARS: Final[dict[str, str]] = {"designer": "user", "agent": "assistant"}
# The no-LLM reason shows once, in the Describe tab; the chat only points there.
NO_LLM_CAPTION: Final[str] = f"{NO_LLM_SHORT} (see Describe it in words)"


# ------------------------------------------------------------- history ---
def _history_key(view: AgentRunView) -> str:
    return f"{HISTORY_PREFIX}{view.run_id}"


def _history(view: AgentRunView) -> tuple[ChatMessage, ...]:
    return st.session_state.get(_history_key(view), ())


def _save(view: AgentRunView, new: tuple[ChatMessage, ...]) -> None:
    """Append the new turns to the run folder's design_chat.json, after whatever is on disk (the web's turns
    included); the screen's history stays session-only. An oversized file is left alone."""
    if view.out_dir is None:
        return
    try:
        append_chat(Path(view.out_dir), view.run_id, new)
    except ChatTooLong as exc:
        st.warning(str(exc))
    except OSError:
        logger.exception("saving the chat of run %s failed", view.run_id)
        st.warning(SAVE_FAILURE)


# ---------------------------------------------------------------- reply ---
def _ask(view: AgentRunView, message: str, db_path: Path) -> None:
    """Get the assistant's answer; on success append both turns and save. Errors keep the history as it was."""
    history = _history(view)
    try:
        with st.spinner(SPINNER_TEXT):
            reply = agent_service.chat(view, history, message, db_path)
    except LLMError as exc:
        st.error(LLM_FAILURE.format(error=inline(str(exc))))
        return
    except (ValueError, LLMConfigError) as exc:
        st.error(defang(str(exc)))
        return
    except Exception:  # a bug or I/O failure: log the traceback, keep the page and the options usable
        logger.exception("design chat failed")
        st.error(CHAT_FAILURE)
        return
    new = (ChatMessage(role="designer", text=message), reply)
    st.session_state[_history_key(view)] = (*history, *new)
    _save(view, new)


# --------------------------------------------------------------- render ---
def _agent_extras(message: ChatMessage, ordinal: int, view: AgentRunView) -> None:
    """Under an answer: the solver's what-if table, stray-number warning, cost, and the proposal button."""
    if message.what_ifs:
        st.dataframe(what_if_rows(message, view), hide_index=True)
    stray = stray_numbers_text(message.stray_numbers, inline)
    if stray is not None:
        st.caption(stray)
    st.caption(rounds_text(message.rounds))
    if message.proposal is not None and has_effect(message, view):
        st.markdown(f"Proposed: **{change_text(message.proposal, view)}**")
        st.button(REVIEW_CHANGE, key=f"{PROPOSAL_PREFIX}{ordinal}", on_click=design_loop.select_change,
                  args=(message.proposal, "chat"), help="Fills the review panel; nothing runs until you press Re-run")


def opening_message(view: AgentRunView) -> str:
    """The airframe-mode opening (spec 6.1, 7.1): failed gates with their details, and the knobs with bounds."""
    gates = [f"- **{inline(name)}**: {inline(detail)}" for name, detail in failed_gate_details(view)]
    return "\n".join([OPENING_GATES, *gates, "", knobs_text()])


def _render_history(view: AgentRunView) -> None:
    if not _history(view) and view.explorer_mode == AIRFRAME_MODE:
        with st.chat_message(ROLE_AVATARS["agent"]):
            st.markdown(opening_message(view))
    agent_ordinal = 0
    for message in _history(view):
        with st.chat_message(ROLE_AVATARS[message.role]):
            st.markdown(defang(message.text))
            if message.role == "agent":
                _agent_extras(message, agent_ordinal, view)
                agent_ordinal += 1


def render_chat(view: AgentRunView, db_path: Path) -> None:
    """The chat below the options; opens by itself when the design did not close (spec 7.1)."""
    if view.requirements is None or view.run_id is None:
        return
    with st.expander(CHAT_HEADING, expanded=view.explorer_mode in AUTO_OPEN_MODES):
        problem: Optional[str] = agent_service.llm_problem()
        if problem is not None:
            st.caption(NO_LLM_CAPTION)
        history_box = st.container()  # drawn after the input is handled, so a new reply shows at once
        message: Optional[str] = st.chat_input(PLACEHOLDER, key=CHAT_INPUT_KEY, disabled=problem is not None,
                                               max_chars=MAX_MESSAGE_CHARS)
        if message and message.strip():
            _ask(view, message.strip(), db_path)
        with history_box:
            _render_history(view)
