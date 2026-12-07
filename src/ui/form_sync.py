"""The form shows the inputs of the run on screen (spec B4): Open, a finished run and a finished description run
queue that run's inputs, and `apply_pending_inputs` writes them at the start of the next render, before any widget
is drawn (Streamlit refuses to assign a widget's key afterwards).

Session keys: `inputs_of_run` (the run id whose inputs the form shows; None after an example pick) and
`pending_inputs` (the queued PendingInputs).
"""

from dataclasses import dataclass
from typing import Any, Final, Optional

import streamlit as st

from src.schemas.assumptions import DesignAssumptions
from src.schemas.requirements import OperationalRequirements
from src.ui import assumptions_panel, presenters, results_summary, run_depth
from src.ui.agent_service import AgentRunView, with_saved_stages

INPUTS_OF_KEY: Final = "inputs_of_run"
PENDING_INPUTS_KEY: Final = "pending_inputs"
_MISSING: Final = object()
CAPTION_TEMPLATE: Final[str] = "Inputs of run #{number}"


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
    """Queue the view's inputs for the next render. False (nothing queued) for a view without a design or without
    requirements: an error or clarification view must never overwrite what the designer typed. When the form already
    shows exactly these inputs (a run of the form itself) nothing is queued, so the caller need not rerun and the
    finished-run status box survives; only the caption's run id is recorded."""
    if not view.has_design or view.requirements is None or view.run_id is None:
        return False
    pending = PendingInputs(view.run_id, view.requirements, view.design_assumptions,
                            run_depth.run_depth_of(with_saved_stages(view)))
    if all(st.session_state.get(key, _MISSING) == value for key, value in _widget_values(pending).items()):
        st.session_state[INPUTS_OF_KEY] = view.run_id
        return False
    st.session_state[PENDING_INPUTS_KEY] = pending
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


def inputs_caption() -> Optional[str]:
    """'Inputs of run #3' while the form shows a listed run's inputs, else None."""
    from src.ui.design_loop import RUNS_KEY  # lazy: design_loop imports this module

    run_id: Optional[str] = st.session_state.get(INPUTS_OF_KEY)
    number = results_summary.run_number(st.session_state.get(RUNS_KEY, []), run_id)
    return None if number is None else CAPTION_TEMPLATE.format(number=number)
