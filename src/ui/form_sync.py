"""The form shows the inputs of the run on screen (spec B4): Open, a finished run and a finished description run
queue that run's inputs, and `apply_pending_inputs` writes them at the start of the next render, before any widget
is drawn (Streamlit refuses to assign a widget's key afterwards).

Session keys: `inputs_of_run` (the run id whose inputs the form shows; None after an example pick) and
`pending_inputs` (the queued PendingInputs).
"""

from dataclasses import dataclass
from typing import Any, Final, Optional, Sequence

import streamlit as st

from src.schemas.assumptions import DesignAssumptions
from src.schemas.requirements import OperationalRequirements
from src.ui import assumptions_panel, fabrication_panel, presenters, results_summary, run_depth
from src.ui.agent_service import AgentRunView
from src.ui.session_keys import PRESET_KEY

INPUTS_OF_KEY: Final = "inputs_of_run"
PENDING_INPUTS_KEY: Final = "pending_inputs"
# the example picker's entry while the form shows a run's inputs (so it never names a stale example)
RUN_INPUTS_CHOICE: Final[str] = "__inputs_of_run__"
CAPTION_TEMPLATE: Final[str] = "Inputs of run #{number}"
EDITED_TEMPLATE: Final[str] = "Edited since run #{number}"


@dataclass(frozen=True)
class PendingInputs:
    run_id: str
    requirements: OperationalRequirements
    assumptions: DesignAssumptions
    depth: Optional[run_depth.RunDepth]  # None for a run that does not say: the depth controls stay as they are


def _widget_values(pending: PendingInputs) -> dict[str, Any]:
    """Every session key `apply_pending_inputs` would write, with its value."""
    values: dict[str, Any] = presenters.form_widget_values(pending.requirements)
    if pending.depth is not None:
        values.update(run_depth.depth_widget_values(pending.depth))
    values.update(assumptions_panel.widget_values(pending.assumptions))
    return values


def load_inputs(view: AgentRunView) -> bool:
    """Queue the view's inputs for the next render; True when it queued them. False (nothing queued) for a view
    without a design or without requirements: an error or clarification view must never overwrite what the designer
    typed. The caller reruns when this returns True, so the queue is applied before any widget is drawn."""
    if not view.has_design or view.requirements is None or view.run_id is None:
        return False
    st.session_state[PENDING_INPUTS_KEY] = PendingInputs(
        view.run_id, view.requirements, view.design_assumptions, run_depth.run_depth_of(view))
    return True


def apply_pending_inputs() -> None:
    """Write the queued inputs: form keys, depth controls (and the stage flags they feed), assumptions."""
    pending: Optional[PendingInputs] = st.session_state.pop(PENDING_INPUTS_KEY, None)
    if pending is None:
        return
    for key, value in _widget_values(pending).items():
        st.session_state[key] = value
    if pending.depth is not None:
        run_depth.apply_depth()
    st.session_state[INPUTS_OF_KEY] = pending.run_id
    st.session_state[PRESET_KEY] = RUN_INPUTS_CHOICE


def _is_edited(view: AgentRunView) -> bool:
    """True when any input the run sets differs in the form: requirements, assumptions, depth controls or kit settings.
    A key that is not in the session (a widget the page did not draw this run) cannot have been edited."""
    assert view.requirements is not None and view.run_id is not None
    shown = _widget_values(PendingInputs(view.run_id, view.requirements, view.design_assumptions,
                                         run_depth.run_depth_of(view)))
    return (any(key in st.session_state and st.session_state[key] != value for key, value in shown.items())
            or not fabrication_panel.shows(view.fabrication))


def inputs_caption(runs: Sequence[AgentRunView]) -> Optional[str]:
    """'Inputs of run #3' while the form shows that run's inputs, 'Edited since run #3' once a field differs, else None."""
    run_id: Optional[str] = st.session_state.get(INPUTS_OF_KEY)
    number = results_summary.run_number(runs, run_id)
    view = next((r for r in runs if r.run_id == run_id), None)
    if number is None or view is None or view.requirements is None:
        return None
    return (EDITED_TEMPLATE if _is_edited(view) else CAPTION_TEMPLATE).format(number=number)
