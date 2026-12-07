"""The finished run's status line. The rerun that fills the form after a run wipes the live status box, so the run's
label and state are kept in session state and redrawn here as a plain line, for as long as that run is on screen."""

from dataclasses import dataclass
from typing import Final, Literal, Optional

import streamlit as st

from src.agent.report import inline
from src.ui.agent_service import AgentRunView
from src.ui.session_keys import LAST_RUN_KEY, RERUN_KEY

FINISHED_KEY: Final[str] = "finished_status"  # the FinishedStatus of the run the rerun wiped the live status box of
FinishState = Literal["complete", "error"]
FINISH_MARKS: Final[dict[str, str]] = {"complete": "✓", "error": "✗"}


@dataclass(frozen=True)
class FinishedStatus:
    run_id: Optional[str]
    label: str
    state: FinishState


def render_finished_status() -> None:
    """Draw the saved line, only while the run it belongs to is on screen, and not in the pass where a re-run was
    just pressed: that re-run's own status box replaces it (`show` brings it back if the re-run is refused)."""
    if not st.session_state.get(RERUN_KEY):
        show()


def show() -> None:
    """Draw the saved line when it belongs to the run on screen."""
    saved: Optional[FinishedStatus] = st.session_state.get(FINISHED_KEY)
    last: Optional[AgentRunView] = st.session_state.get(LAST_RUN_KEY)
    if saved is not None and last is not None and last.run_id == saved.run_id:
        st.markdown(f"{FINISH_MARKS[saved.state]} {inline(saved.label)}")


def start_run() -> None:
    """A new run is starting (or another one was opened): the saved line is no longer wanted."""
    st.session_state.pop(FINISHED_KEY, None)


def keep(run_id: Optional[str], label: str, state: FinishState) -> None:
    """Save a run's status line for the redraw after the rerun that follows it."""
    st.session_state[FINISHED_KEY] = FinishedStatus(run_id, label, state)
