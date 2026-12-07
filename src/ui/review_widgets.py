"""The widgets of the review panel: one editable box per changed field, keyed `review_<section>_<field>`.

Shared by the change review (`design_loop`) and the edit panel (`edit_panel`), which seeds the same keys.
"""

from typing import Any, Final, Optional, get_args

import streamlit as st
from pydantic import BaseModel

from src.schemas.changes import FIELD_LABELS, AssumptionChanges, KnobChanges, RequirementChanges
from src.schemas.payload_catalog import payload_choices, payload_label, payload_spec
from src.schemas.requirements import LAYOUT_LABELS, WING_MATERIAL_LABELS
from src.ui.gate_text import AIRFRAME_WORDS
from src.ui.presenters import FLIGHT_CONTROLLER_NAMES
from src.ui.results_summary import LAUNCH_WORDS, PROPULSION_ASKED

REVIEW_PREFIX: Final[str] = "review_"
AUTO: Final[str] = "auto"
# Plain words for every select whose values are identifiers (the form and the review / edit panels share them).
CHOICE_LABELS: Final[dict[str, Any]] = {
    "airframe_layout": LAYOUT_LABELS, "wing_material": WING_MATERIAL_LABELS,
    "flight_controller": FLIGHT_CONTROLLER_NAMES,
    "propulsion_type": {AUTO: AUTO, **PROPULSION_ASKED},
    "airframe_topology": {AUTO: AUTO, **AIRFRAME_WORDS},
    "launch_method": {AUTO: AUTO, **LAUNCH_WORDS},
}
SECTIONS: Final[dict[str, type[BaseModel]]] = {
    "requirements": RequirementChanges, "assumptions": AssumptionChanges, "knobs": KnobChanges,
}


def review_key(section: str, field: str) -> str:
    return f"{REVIEW_PREFIX}{section}_{field}"


def clear_review_state() -> None:
    """Forget every review widget's value (a new change is about to seed them)."""
    for key in [k for k in st.session_state if str(k).startswith(REVIEW_PREFIX)]:
        del st.session_state[key]


def _choices(section: str, field: str) -> Optional[tuple[Any, ...]]:
    """The allowed values of a Literal field (e.g. propulsion type), or None for a free number / flag."""
    annotation = SECTIONS[section].model_fields[field].annotation
    literal = next((arg for arg in get_args(annotation) if get_args(arg)), None)
    return get_args(literal) if literal is not None else None


def field_choices(section: str, field: str) -> Optional[tuple[Any, ...]]:
    """Selectable values: the payload catalogue for the payload model, else a Literal field's values (or None)."""
    if section == "requirements" and field == "payload_model":
        return payload_choices()
    return _choices(section, field)


def fill_review_payload() -> None:
    """on_change: picking a catalogue model refills the panel's payload mass and power boxes (when the change shows
    them) with its datasheet values, as the requirements box does. Custom keeps the numbers; a change without those
    boxes needs nothing, because applying it brings the model's datasheet values."""
    spec = payload_spec(st.session_state[review_key("requirements", "payload_model")])
    if spec is None:
        return
    for field, value in (("payload_mass_kg", spec.mass_kg), ("payload_power_w", spec.power_w)):
        if review_key("requirements", field) in st.session_state:
            st.session_state[review_key("requirements", field)] = value


def choice_label(field: str, value: Any) -> str:
    """A selectbox option as plain words (the form's own labels), falling back to the value."""
    if field == "group_constraint":
        return AUTO if value == AUTO else f"Group {value}"
    return str(CHOICE_LABELS.get(field, {}).get(value, value))


def edit_widget(section: str, field: str, value: Any) -> None:
    """The box for one field, chosen by the kind of `value` and the field's allowed values."""
    key, label = review_key(section, field), FIELD_LABELS[field]
    choices = field_choices(section, field)
    if isinstance(value, bool):
        st.checkbox(label, key=key)
    elif field == "payload_model":
        st.selectbox(label, choices, key=key, format_func=payload_label, on_change=fill_review_payload)
    elif choices is not None:
        st.selectbox(label, choices, key=key, format_func=lambda v: choice_label(field, v))
    else:
        st.number_input(label, key=key, format="%g")
