"""Edit and re-run (spec "Step 2: change one thing and compare runs"): every requirement of the run on screen is an
editable box, and only the fields that differ from the run are sent as the change.

The panel is the review panel opened with `source == "manual"`; its boxes are the review widgets
(`review_requirements_<field>`), seeded here with the run's own values; `edit_change` turns them into the change. The
re-run inherits the run's depth and kit settings (`design_loop._rerun`). Size class "auto" has no value to edit, so it
stays a form-only choice.
"""

from typing import Any, Final, Optional

import streamlit as st

from src.schemas.changes import AssumptionChanges, ChangeSet, KnobChanges, RequirementChanges
from src.ui import edit_change, results_summary
from src.ui.agent_service import AgentRunView
from src.ui.edit_change import NO_EDIT_LABEL, edit_values
from src.ui.edit_change import EDITABLE_FIELDS, manual_change  # noqa: F401 (re-exported: design_loop and the tests)
from src.ui.edit_change import edited_fields as _edited_fields
from src.ui.edit_change import old_text as _old_text
from src.ui.plain_labels import CHANGE_LABELS
from src.ui.review_widgets import clear_review_state, edit_widget, review_key
from src.ui.run_depth import UNKNOWN_DEPTH_CAPTION, run_depth_of
from src.ui.session_keys import PENDING_KEY, RUNS_KEY

SECTION: Final[str] = "requirements"
AUTO_SIZE_NOTE: Final[str] = " Size class is auto; change it in the form."
FIXED_SIZE_NOTE: Final[str] = " Size class auto can be set only in the form."
GRID_COLUMNS: Final[int] = 3
ROW_COLUMNS: Final[int] = 2
ALL_INPUTS: Final[str] = "All inputs"


def panel_values(view: AgentRunView) -> dict[str, Any]:
    """The values in the panel's boxes now (a box that is not drawn keeps the run's value)."""
    return {name: st.session_state.get(review_key(SECTION, name), value) for name, value in edit_values(view).items()}


def open_edit(view: AgentRunView) -> None:
    """on_click: open the panel for `view`, every box holding the run's own value."""
    clear_review_state()
    for name, value in edit_values(view).items():
        st.session_state[review_key(SECTION, name)] = value
    template = ChangeSet(label=NO_EDIT_LABEL, requirements=RequirementChanges(), assumptions=AssumptionChanges(),
                         knobs=KnobChanges())
    st.session_state[PENDING_KEY] = (template, "manual")


def inheritance_text(view: AgentRunView, number: Optional[int]) -> str:
    """`edit_change.inheritance_text`, with the run named as this page does: its number in the session, else its id."""
    return edit_change.inheritance_text(view, f"#{number}" if number is not None else f"`{view.run_id}`")


def _caption(view: AgentRunView, number: Optional[int]) -> str:
    is_auto = view.requirements is not None and view.requirements.group_constraint is None
    return inheritance_text(view, number) + (AUTO_SIZE_NOTE if is_auto else FIXED_SIZE_NOTE)


def render_edit_rows(view: AgentRunView) -> None:
    """The panel: title, caption, the edited fields as old → new rows, then every other input in a grid."""
    number = results_summary.run_number(st.session_state.get(RUNS_KEY, []), view.run_id)
    st.subheader(f"Edit run #{number} and re-run" if number is not None else f"Edit run `{view.run_id}` and re-run")
    st.caption(_caption(view, number))
    if run_depth_of(view) is None:
        st.caption(UNKNOWN_DEPTH_CAPTION)
    run_values = edit_values(view)
    edited = _edited_fields(view, panel_values(view))
    for name in edited:
        old_col, new_col = st.columns(ROW_COLUMNS)
        old_col.markdown(f"{CHANGE_LABELS[name]}: **{_old_text(view, name, edited[name])}** →")
        with new_col:
            edit_widget(SECTION, name, run_values[name])
    with st.expander(ALL_INPUTS):
        columns = st.columns(GRID_COLUMNS)
        for index, name in enumerate(n for n in run_values if n not in edited):
            with columns[index % GRID_COLUMNS]:
                edit_widget(SECTION, name, run_values[name])
