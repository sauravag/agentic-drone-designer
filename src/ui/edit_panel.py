"""Edit and re-run (spec "Step 2: change one thing and compare runs"): every requirement of the run on screen is an
editable box, and only the fields that differ from the run are sent as the change.

The panel is the review panel opened with `source == "manual"`; its boxes are the review widgets
(`review_requirements_<field>`), seeded here with the run's own values. The re-run inherits the run's depth and kit
settings (`design_loop._rerun`). Size class "auto" has no value to edit, so it stays a form-only choice.
"""

from typing import Any, Final, Mapping, Optional

import streamlit as st

from src.schemas.changes import LABEL_MAX_LEN, AssumptionChanges, ChangeSet, KnobChanges, RequirementChanges
from src.schemas.requirements import HAND_LAUNCH_DEFAULTS
from src.ui import results_summary
from src.ui.agent_service import AgentRunView
from src.ui.change_format import change_rows, change_text
from src.ui.plain_labels import CHANGE_LABELS
from src.ui.presenters import HAND_LIMIT_FORM_TOLERANCE
from src.ui.review_widgets import clear_review_state, edit_widget, review_key
from src.ui.run_depth import RESULT_DEPTH_LABELS, UNKNOWN_DEPTH_CAPTION, run_depth_of
from src.ui.session_keys import PENDING_KEY, RUNS_KEY

SECTION: Final[str] = "requirements"
EDITABLE_FIELDS: Final[tuple[str, ...]] = tuple(RequirementChanges.model_fields)
NO_EDIT_LABEL: Final[str] = "No edits"
AUTO_SIZE_NOTE: Final[str] = " Size class is auto; change it in the form."
FIXED_SIZE_NOTE: Final[str] = " Size class auto can be set only in the form."
GRID_COLUMNS: Final[int] = 3
ROW_COLUMNS: Final[int] = 2
ALL_INPUTS: Final[str] = "All inputs"


def edit_values(view: AgentRunView) -> dict[str, Any]:
    """The run's value of every editable field. A hand limit that was never set holds its default (the form's boxes
    always hold a number); an auto size class has no value, so it is left out."""
    assert view.requirements is not None
    values: dict[str, Any] = {name: getattr(view.requirements, name) for name in EDITABLE_FIELDS}
    for name, default in HAND_LAUNCH_DEFAULTS.items():
        if values[name] is None:
            values[name] = default
    if values["group_constraint"] is None:
        del values["group_constraint"]
    return values


def _is_edited(name: str, run_value: Any, new: Any) -> bool:
    """A hand limit within the form's tolerance of the run's counts as unchanged. A None value is treated as unedited
    (defensive: the boxes are never empty today, but a silent drop would be wrong for a box that could be)."""
    if new is None:
        return False
    if name in HAND_LAUNCH_DEFAULTS:
        return abs(new - run_value) >= HAND_LIMIT_FORM_TOLERANCE
    return bool(new != run_value)


def _edited_fields(view: AgentRunView, values: Mapping[str, Any]) -> dict[str, Any]:
    """The fields of `values` that differ from the run, in field order."""
    run_values = edit_values(view)
    return {name: values[name] for name in EDITABLE_FIELDS
            if name in values and name in run_values and _is_edited(name, run_values[name], values[name])}


def manual_change(view: AgentRunView, values: Mapping[str, Any]) -> ChangeSet:
    """The change that takes the run to `values`: only the edited fields, labelled 'Endurance (h) 2 → 8'."""
    change = ChangeSet(label=NO_EDIT_LABEL, requirements=RequirementChanges(**_edited_fields(view, values)),
                       assumptions=AssumptionChanges(), knobs=KnobChanges())
    if change.is_empty():
        return change
    return change.model_copy(update={"label": change_text(change, view, plain=True)[:LABEL_MAX_LEN]})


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


def _old_text(view: AgentRunView, name: str, value: Any) -> str:
    """The run's value of `name` as the change rows word it. `value` is the edited one: a field is listed only when
    it differs from the run's."""
    single = ChangeSet(label=NO_EDIT_LABEL, requirements=RequirementChanges(**{name: value}),
                       assumptions=AssumptionChanges(), knobs=KnobChanges())
    return next((old for label, old, _new in change_rows(single, view) if label == CHANGE_LABELS[name]), "unchanged")


def inheritance_text(view: AgentRunView, number: Optional[int]) -> str:
    """What a re-run of `view` inherits: its depth (when the run says) and its kit settings. Shared by this panel
    and the option / chat review panel, so neither hides that choice (ruling U-17)."""
    depth = run_depth_of(view)
    at_depth = "" if depth is None else f", at its depth ({RESULT_DEPTH_LABELS[depth]})"
    based_on = f"#{number}" if number is not None else f"`{view.run_id}`"
    return f"Applies to a new run based on {based_on}{at_depth} and with its kit settings."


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
