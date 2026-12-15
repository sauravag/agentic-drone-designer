"""How thorough a run is: the "How thorough?" radio plus the Advanced "skip the simulated flight" box.

The two controls are mapped onto the `with_aero_cad` / `with_sitl` session keys that `agent_service.run` / `rerun`
already read, so neither signature changes. `stage_flags` is the whole mapping and is pinned by a test.
"""
from typing import Any, Final, Optional

import streamlit as st

from src import pipeline
from src.ui.depth_rules import (  # noqa: F401 (re-exported)
    DEPTH_CHOICES, DEPTH_LABELS, DOCKER_HINT, FULL, FULL_NO_FLIGHT_LABEL, NO_SITL_HINT, QUICK, RESULT_DEPTH_LABELS,
    UNKNOWN_DEPTH_CAPTION, RunDepth, depth_flags, depth_labels, run_depth_of, skip_flight_hint, stage_flags)

RUN_DEPTH_KEY: Final = "run_depth"
SKIP_FLIGHT_KEY: Final = "skip_flight"
SHOW_LOG_KEY: Final = "show_log"  # read through technical_log_on()
WITH_AERO_CAD_KEY: Final[str] = "with_aero_cad"
WITH_SITL_KEY: Final[str] = "with_sitl"


def depth_widget_values(depth: RunDepth, aero_available: Optional[bool] = None,
                        sitl_available: Optional[bool] = None) -> dict[str, Any]:
    """The radio and skip-flight box values that show `depth`, leaving out any control the page forces: the radio is
    greyed where OpenVSP is missing and the skip box is forced ticked where SITL is missing. A quick run leaves the
    skip box alone (it means nothing at that depth, and unticking it would make a later full run fly)."""
    aero = pipeline.aero_cad_available() if aero_available is None else aero_available
    sitl = pipeline.sitl_available() if sitl_available is None else sitl_available
    values: dict[str, Any] = {}
    if aero:
        values[RUN_DEPTH_KEY] = QUICK if depth == "quick" else FULL
    if depth != "quick" and skip_flight_hint(aero, sitl) is None:
        values[SKIP_FLIGHT_KEY] = depth == "full_no_flight"
    return values


def current_stages() -> tuple[bool, bool]:
    """(with_aero_cad, with_sitl) for the run about to start; the flight never runs without aero + CAD."""
    aero_cad: bool = st.session_state[WITH_AERO_CAD_KEY]
    return aero_cad, aero_cad and st.session_state[WITH_SITL_KEY]


def technical_log_on() -> bool:
    """The Advanced "show technical log" box: raw progress lines go into the status box too."""
    return st.session_state.get(SHOW_LOG_KEY, False)


def apply_depth() -> None:
    """on_change of both controls: write the stage flags the run reads."""
    aero_cad, sitl = stage_flags(st.session_state[RUN_DEPTH_KEY], st.session_state[SKIP_FLIGHT_KEY],
                                 pipeline.aero_cad_available(), pipeline.sitl_available())
    st.session_state[WITH_AERO_CAD_KEY] = aero_cad
    st.session_state[WITH_SITL_KEY] = sitl


def init_depth() -> None:
    """First render only: the full design where OpenVSP exists, the quick check otherwise; the flight is skipped
    where SITL cannot run. Later renders keep the user's choice (and any stage flags a rerun set)."""
    if RUN_DEPTH_KEY in st.session_state:
        return
    st.session_state[RUN_DEPTH_KEY] = FULL if pipeline.aero_cad_available() else QUICK
    st.session_state[SKIP_FLIGHT_KEY] = not pipeline.sitl_available()
    apply_depth()
