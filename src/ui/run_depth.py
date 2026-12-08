"""How thorough a run is: the "How thorough?" radio plus the Advanced "skip the simulated flight" box.

The two controls are mapped onto the `with_aero_cad` / `with_sitl` session keys that `agent_service.run` / `rerun`
already read, so neither signature changes. `stage_flags` is the whole mapping and is pinned by a test.
"""
from typing import TYPE_CHECKING, Any, Final, Literal, Optional

import streamlit as st

from src import pipeline

if TYPE_CHECKING:
    from src.ui.agent_service import AgentRunView

RunDepth = Literal["quick", "full_no_flight", "full"]
RUN_DEPTH_KEY: Final = "run_depth"
SKIP_FLIGHT_KEY: Final = "skip_flight"
SHOW_LOG_KEY: Final = "show_log"  # read through technical_log_on()
WITH_AERO_CAD_KEY: Final[str] = "with_aero_cad"
WITH_SITL_KEY: Final[str] = "with_sitl"
QUICK: Final[str] = "quick"
FULL: Final[str] = "full"
DEPTH_CHOICES: Final[tuple[str, ...]] = (QUICK, FULL)
DEPTH_LABELS: Final[dict[str, str]] = {QUICK: "Quick check (seconds)",
                                       FULL: "Full design with simulated flight (minutes)"}
FULL_NO_FLIGHT_LABEL: Final[str] = "Full design (minutes)"  # OpenVSP here but no ArduPilot SITL: nothing can fly
DOCKER_HINT: Final[str] = "Needs the Docker image: docker compose up ui"
NO_SITL_HINT: Final[str] = "ArduPilot SITL is not installed here, so the simulated flight cannot run."
RESULT_DEPTH_LABELS: Final[dict[RunDepth, str]] = {"quick": "Quick", "full_no_flight": "Full, no flight",
                                                   "full": "Full"}
UNKNOWN_DEPTH_CAPTION: Final[str] = ("This run does not record how thorough it was, so the re-run uses the current "
                                    "'How thorough?' setting.")


def stage_flags(depth: str, skip_flight: bool, aero_available: bool, sitl_available: bool) -> tuple[bool, bool]:
    """(with_aero_cad, with_sitl): the full depth runs aero + CAD where OpenVSP exists, and the flight test after it
    unless skipped or ArduPilot SITL is missing. The flight needs the aero + CAD stage, so it never runs alone."""
    aero_cad: bool = depth == FULL and aero_available
    return aero_cad, aero_cad and sitl_available and not skip_flight


def depth_labels(aero_available: bool, sitl_available: bool) -> dict[str, str]:
    """The radio's labels. With OpenVSP but no SITL the full design does not promise a flight; on the host the
    whole radio is greyed with the Docker hint, so it keeps the Docker image's labels."""
    return {**DEPTH_LABELS, FULL: FULL_NO_FLIGHT_LABEL} if aero_available and not sitl_available else DEPTH_LABELS


def skip_flight_hint(aero_available: bool, sitl_available: bool) -> Optional[str]:
    """Why "skip the simulated flight" is greyed (None when the flight can run): on the host the whole toolchain is
    missing (the Docker hint); with OpenVSP but no SITL only SITL is missing, so the Docker hint would be wrong."""
    if not aero_available:
        return DOCKER_HINT
    return None if sitl_available else NO_SITL_HINT


def run_depth_of(view: "AgentRunView") -> Optional[RunDepth]:
    """The depth a run was started at, read from the stages stamped on it (`run_stages`). Never inferred from
    `cad` / `fcs` being None: a failed CAD stage is not a quick check. None when the run does not say (an older run)."""
    stages = view.run_stages
    if stages is None:
        return None
    if not stages["aero_cad"]:
        return "quick"
    return "full" if stages["sitl"] else "full_no_flight"


def depth_flags(depth: RunDepth) -> tuple[bool, bool]:
    """(with_aero_cad, with_sitl) of a depth, as the run reads them."""
    return depth != "quick", depth == "full"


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
