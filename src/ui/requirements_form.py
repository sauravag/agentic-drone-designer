"""The "Fill in the requirements" box: mission name, Payload, Mission, Envelope and Avionics columns, and the
configuration selects. Session state is the store: one key per `presenters.FIELD_LABELS` field, which main() hands to
`presenters.parse_form` when Design aircraft is clicked.
"""
from typing import Final, Optional

import streamlit as st

from src.schemas.payload_catalog import payload_choices, payload_label, payload_spec
from src.schemas.requirements import (
    ARK_JETSON_PAB, BUILT_UP_WING, ENABLED_LAYOUTS, EPP_LAYOUTS, LAYOUT_LABELS, WING_MATERIAL_LABELS)
from src.ui import presenters

AIRFRAMES: Final[tuple[str, ...]] = ("auto", "fixed_wing", "quadplane_vtol")
LAUNCHES: Final[tuple[str, ...]] = ("auto", "runway", "hand")
# Layouts built for at least one topology, in LAYOUT_LABELS order; validation explains a topology it lacks.
LAYOUTS: Final[tuple[str, ...]] = tuple(name for name in LAYOUT_LABELS
                                        if any(name == built for built, _ in ENABLED_LAYOUTS))
PROPULSION: Final[tuple[str, ...]] = ("auto", "electric", "series_hybrid")
GROUPS: Final[tuple[int | str, ...]] = ("auto", 1, 2, 3)
COMPANION_CUBE_KEY: Final[str] = presenters.COMPANION_CUBE_KEY
COMPANION_ARK_KEY: Final[str] = "companion_computer_ark"  # greyed, ticked box shown for the ARK stack


def _number_inputs(title: str, disabled: bool = False, helps: Optional[dict[str, str]] = None) -> None:
    """The number boxes of one form group; `helps` maps a field key to its tooltip."""
    for key, lo, hi, step, fmt in presenters.NUMBER_FIELDS[title]:
        st.number_input(presenters.FIELD_LABELS[key], min_value=lo, max_value=hi, step=step, format=fmt, key=key,
                        disabled=disabled, help=(helps or {}).get(key))


def _fill_payload() -> None:
    """on_change: a catalogue model brings its datasheet mass and power; Custom keeps the current numbers."""
    spec = payload_spec(st.session_state["payload_model"])
    if spec is not None:
        st.session_state["payload_mass_kg"] = spec.mass_kg
        st.session_state["payload_power_w"] = spec.power_w


def _payload_inputs() -> None:
    st.subheader("Payload")
    st.selectbox(presenters.FIELD_LABELS["payload_model"], payload_choices(), key="payload_model",
                 format_func=payload_label, on_change=_fill_payload)
    _number_inputs("Payload")
    st.caption(presenters.PAYLOAD_CAPTION)


def _configuration_inputs() -> None:
    st.subheader("Configuration")
    a, layout, launch, p, g, r = st.columns(6)
    a.selectbox(presenters.FIELD_LABELS["airframe_topology"], AIRFRAMES, key="airframe_topology",
                help="auto: fixed-wing with a runway or a hand launch, VTOL quadplane without")
    layout.selectbox(presenters.FIELD_LABELS["airframe_layout"], LAYOUTS, key="airframe_layout",
                     format_func=LAYOUT_LABELS.get,
                     help="Pod-and-boom tractor: nose propeller, conventional tail. Single-boom V-tail pusher: "
                          "propeller at the boom end behind a V-tail (fixed-wing or quadplane)")
    launch.selectbox(presenters.FIELD_LABELS["launch_method"], LAUNCHES, key="launch_method",
                     help="auto: off a runway if there is one, else VTOL. hand: a hand-launched fixed-wing "
                          "(Group 1, no runway)")
    p.selectbox(presenters.FIELD_LABELS["propulsion_type"], PROPULSION, key="propulsion_type",
                help="auto: battery-electric, falling back to series-hybrid when electric cannot close")
    g.selectbox(presenters.FIELD_LABELS["group_constraint"], GROUPS, key="group_constraint",
                format_func=lambda v: "auto" if v == "auto" else f"Group {v}")
    r.checkbox(presenters.FIELD_LABELS["runway_available"], key="runway_available")
    _hand_launch_inputs()


HAND_LAUNCH_HELP: Final[dict[str, str]] = {
    "hand_launch_max_stall_speed_ms": "Only takes effect when it is below the mission's max stall speed: the design "
                                      "is sized to the lower of the two.",
}


def _hand_launch_inputs() -> None:
    """Wing material and the hand-launch limits. They stay on screen but grey out unless the launch is by hand (an
    EPP wing also needs a layout with kit parts); a greyed Wing material select is reset to built-up."""
    is_hand: bool = (st.session_state["launch_method"] == "hand"
                     and st.session_state["airframe_topology"] != "quadplane_vtol")
    can_be_epp: bool = is_hand and st.session_state["airframe_layout"] in EPP_LAYOUTS
    if not can_be_epp:
        st.session_state["wing_material"] = BUILT_UP_WING
    material, limits, _ = st.columns((1, 2, 3))
    material.selectbox(presenters.FIELD_LABELS["wing_material"], tuple(WING_MATERIAL_LABELS), key="wing_material",
                       format_func=WING_MATERIAL_LABELS.get, disabled=not can_be_epp,
                       help="EPP foam: a foam wing and tail on a carbon spar. Only for a hand-launched fixed-wing "
                            "on a layout with kit parts (pod-and-boom tractor, single-boom V-tail pusher).")
    with limits:
        _number_inputs("Hand launch", disabled=not is_hand, helps=HAND_LAUNCH_HELP)


def _store_companion() -> None:
    """on_change: keep the Cube's Jetson choice in a plain key that survives runs where the box is not drawn."""
    st.session_state["companion_computer"] = st.session_state[COMPANION_CUBE_KEY]


def _avionics_inputs() -> None:
    """The Avionics column: the Jetson box greys out the moment the ARK stack is chosen (the box is a fragment)."""
    st.subheader("Avionics")
    st.selectbox(presenters.FIELD_LABELS["flight_controller"], tuple(presenters.FLIGHT_CONTROLLER_NAMES),
                 key="flight_controller", format_func=presenters.FLIGHT_CONTROLLER_NAMES.get,
                 help="Cube Orange+: flight controller only, Jetson optional. ARK Jetson PAB: flight controller and "
                      "Jetson Orin NX 16 GB on one board stack.")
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
