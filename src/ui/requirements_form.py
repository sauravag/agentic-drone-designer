"""The "Fill in the requirements" box: mission name, Payload, Mission, Envelope and Avionics columns, and the
configuration selects. Session state is the store: one key per `presenters.FIELD_LABELS` field, which main() hands to
`presenters.parse_form` when Design aircraft is clicked.
"""
from typing import Any, Final, Mapping, Optional

import streamlit as st

from src.schemas.payload_catalog import payload_choices, payload_label, payload_spec
from src.schemas.requirements import (
    ARK_JETSON_PAB, BUILT_UP_WING, CUSTOM_PAYLOAD, EPP_LAYOUTS, LAYOUT_LABELS, VTAIL_PUSHER_LAYOUT,
    WING_MATERIAL_LABELS, group1_takes_off_from_a_runway, takes_off_from_a_runway)
from src.ui import form_sync, payload_form, presenters
from src.tools.sizing.topology import VTAIL_AUTO_HAND_NOTE, throws_a_vtail_pusher
from src.ui.field_help import FIELD_HELP, GROUP1_RUNWAY_CAPTION, VTAIL_RUNWAY_CAPTION
from src.ui.form_choices import (AIRFRAMES, BATTERY_CHEMISTRIES, GROUPS, LAUNCHES, LAYOUTS,  # noqa: F401
                                 PROPULSION, SENSOR_TYPES)  # (re-exported)
from src.ui.review_widgets import choice_label
from src.ui.session_keys import RUNS_KEY

COMPANION_CUBE_KEY: Final[str] = presenters.COMPANION_CUBE_KEY
COMPANION_ARK_KEY: Final[str] = "companion_computer_ark"  # greyed, ticked box shown for the ARK stack


def _number_inputs(title: str, disabled: bool = False) -> None:
    """The number boxes of one form group, each with its tooltip."""
    for key, lo, hi, step, fmt in presenters.NUMBER_FIELDS[title]:
        st.number_input(presenters.FIELD_LABELS[key], min_value=lo, max_value=hi, step=step, format=fmt, key=key,
                        disabled=disabled, help=FIELD_HELP[key])


def _fill_payload() -> None:
    """on_change: a catalogue model brings its datasheet mass and power; Custom keeps the current numbers."""
    spec = payload_spec(st.session_state["payload_model"])
    if spec is not None:
        st.session_state["payload_mass_kg"] = spec.mass_kg
        st.session_state["payload_power_w"] = spec.power_w


def _payload_inputs() -> None:
    st.subheader("Payload")
    st.selectbox(presenters.FIELD_LABELS["payload_model"], payload_choices(), key="payload_model",
                 format_func=payload_label, on_change=_fill_payload, help=FIELD_HELP["payload_model"])
    st.selectbox(presenters.FIELD_LABELS["payload_sensor_type"], SENSOR_TYPES, key="payload_sensor_type",
                 format_func=lambda v: choice_label("payload_sensor_type", v),
                 disabled=st.session_state["payload_model"] != CUSTOM_PAYLOAD, help=FIELD_HELP["payload_sensor_type"])
    if (note := presenters.dropped_sensor_note(st.session_state)) is not None:
        st.caption(note)
    _number_inputs("Payload")
    st.caption(payload_form.PAYLOAD_CAPTION)


def _configuration_inputs() -> None:
    st.subheader("Configuration")
    a, layout, launch, p, c, g, r = st.columns(7)
    a.selectbox(presenters.FIELD_LABELS["airframe_topology"], AIRFRAMES, key="airframe_topology",
                format_func=lambda v: choice_label("airframe_topology", v), help=FIELD_HELP["airframe_topology"])
    layout.selectbox(presenters.FIELD_LABELS["airframe_layout"], LAYOUTS, key="airframe_layout",
                     format_func=LAYOUT_LABELS.get,
                     help=FIELD_HELP["airframe_layout"])
    launch.selectbox(presenters.FIELD_LABELS["launch_method"], LAUNCHES, key="launch_method",
                     format_func=lambda v: choice_label("launch_method", v), help=FIELD_HELP["launch_method"])
    p.selectbox(presenters.FIELD_LABELS["propulsion_type"], PROPULSION, key="propulsion_type",
                format_func=lambda v: choice_label("propulsion_type", v), help=FIELD_HELP["propulsion_type"])
    c.selectbox(presenters.FIELD_LABELS["battery_chemistry"], BATTERY_CHEMISTRIES, key="battery_chemistry",
                format_func=lambda v: choice_label("battery_chemistry", v), help=FIELD_HELP["battery_chemistry"])
    g.selectbox(presenters.FIELD_LABELS["group_constraint"], GROUPS, key="group_constraint",
                format_func=lambda v: choice_label("group_constraint", v), help=FIELD_HELP["group_constraint"])
    r.checkbox(presenters.FIELD_LABELS["runway_available"], key="runway_available")
    if (caption := launch_caption(st.session_state)) is not None:
        st.caption(caption)
    _hand_launch_inputs()


def launch_caption(state: Mapping[str, Any]) -> Optional[str]:
    """The launch in words under the configuration selects: a stated Group 1 refused off a runway; a V-tail pusher
    refused off a runway, or thrown on `auto` (as sizing resolves it); None when it needs no word."""
    if group1_takes_off_from_a_runway(state):
        return GROUP1_RUNWAY_CAPTION
    if state["airframe_layout"] != VTAIL_PUSHER_LAYOUT:
        return None
    if takes_off_from_a_runway(state):
        return VTAIL_RUNWAY_CAPTION
    is_fixed_wing = (state["airframe_topology"] == "fixed_wing"
                     or (state["airframe_topology"] == "auto" and state["runway_available"]))
    return VTAIL_AUTO_HAND_NOTE if state["launch_method"] == "auto" and is_fixed_wing else None


def _hand_launch_inputs() -> None:
    """Wing material and the hand-launch limits. They stay on screen but grey out unless the launch resolves to a hand
    launch (stated, or auto on a fixed-wing V-tail pusher: `topology.throws_a_vtail_pusher`); an EPP wing needs the
    launch stated as hand and a layout with kit parts; a greyed Wing material select is reset to built-up."""
    state = st.session_state
    is_fixed_wing: bool = state["airframe_topology"] == "fixed_wing" or (
        state["airframe_topology"] == "auto" and (state["runway_available"] or state["launch_method"] == "hand"))
    is_stated_hand: bool = state["launch_method"] == "hand" and state["airframe_topology"] != "quadplane_vtol"
    is_hand: bool = is_stated_hand or (
        is_fixed_wing and throws_a_vtail_pusher(state["airframe_layout"], state["launch_method"]))
    can_be_epp: bool = is_stated_hand and state["airframe_layout"] in EPP_LAYOUTS
    if not can_be_epp:
        st.session_state["wing_material"] = BUILT_UP_WING
    material, limits, _ = st.columns((1, 2, 3))
    material.selectbox(presenters.FIELD_LABELS["wing_material"], tuple(WING_MATERIAL_LABELS), key="wing_material",
                       format_func=WING_MATERIAL_LABELS.get, disabled=not can_be_epp,
                       help=FIELD_HELP["wing_material"])
    with limits:
        _number_inputs("Hand launch", disabled=not is_hand)


def _store_companion() -> None:
    """on_change: keep the Cube's Jetson choice in a plain key that survives runs where the box is not drawn."""
    st.session_state["companion_computer"] = st.session_state[COMPANION_CUBE_KEY]


def _avionics_inputs() -> None:
    """The Avionics column: the Jetson box greys out the moment the ARK stack is chosen (the box is a fragment)."""
    st.subheader("Avionics")
    st.selectbox(presenters.FIELD_LABELS["flight_controller"], tuple(presenters.FLIGHT_CONTROLLER_NAMES),
                 key="flight_controller", format_func=presenters.FLIGHT_CONTROLLER_NAMES.get,
                 help=FIELD_HELP["flight_controller"])
    label: str = presenters.FIELD_LABELS["companion_computer"]
    if st.session_state["flight_controller"] == ARK_JETSON_PAB:
        st.checkbox(label, value=True, disabled=True, key=COMPANION_ARK_KEY)
        st.caption("Built into the ARK stack.")
    else:
        st.checkbox(label, value=st.session_state["companion_computer"], key=COMPANION_CUBE_KEY,
                    on_change=_store_companion, help="Jetson Orin NX on its own carrier board (see Avionics "
                                                     "in Design assumptions for its mass and power).")
    st.checkbox(presenters.FIELD_LABELS["airspeed_sensor_fitted"], key="airspeed_sensor_fitted",
                help="Untick for a design flown without an airspeed sensor (no sensor part, ARSPD_USE 0).")
    st.caption("A description sets its own avionics.")


@st.fragment
def requirements_box() -> None:
    """A fragment, not a form: each edit reruns only this box, so the payload prefill and the ARK greying are live.
    Design aircraft sits outside the box (start_panel), so its click reruns the whole app."""
    with st.container(border=True):
        if (caption := form_sync.inputs_caption(st.session_state.get(RUNS_KEY, []))) is not None:
            st.caption(caption)
        st.text_input(presenters.FIELD_LABELS["mission_name"], key="mission_name", max_chars=200)
        payload, mission, envelope, avionics = st.columns(4)
        with payload:
            _payload_inputs()
        for column, title in ((mission, "Mission"), (envelope, "Envelope")):
            with column:
                st.subheader(title)
                _number_inputs(title)
        with avionics:
            _avionics_inputs()
        _configuration_inputs()
