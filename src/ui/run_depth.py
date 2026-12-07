"""How thorough a run is: the "How thorough?" radio plus the Advanced "skip the simulated flight" box.

The two controls are mapped onto the `with_aero_cad` / `with_sitl` session keys that `agent_service.run` / `rerun`
already read, so neither signature changes. `stage_flags` is the whole mapping and is pinned by a test.
"""
from typing import Final, Literal

import streamlit as st

from src import pipeline

RunDepth = Literal["quick", "full_no_flight", "full"]
RUN_DEPTH_KEY: Final = "run_depth"
SKIP_FLIGHT_KEY: Final = "skip_flight"
SHOW_LOG_KEY: Final = "show_log"  # read by progress.status_progress callers
WITH_AERO_CAD_KEY: Final[str] = "with_aero_cad"
WITH_SITL_KEY: Final[str] = "with_sitl"
QUICK: Final[str] = "quick"
FULL: Final[str] = "full"
DEPTH_CHOICES: Final[tuple[str, ...]] = (QUICK, FULL)
DEPTH_LABELS: Final[dict[str, str]] = {QUICK: "Quick check (seconds)",
                                       FULL: "Full design with simulated flight (minutes)"}
RESULT_DEPTH_LABELS: Final[dict[RunDepth, str]] = {"quick": "Quick", "full_no_flight": "Full, no flight",
                                                   "full": "Full"}


def stage_flags(depth: str, skip_flight: bool, aero_available: bool, sitl_available: bool) -> tuple[bool, bool]:
    """(with_aero_cad, with_sitl): the full depth runs aero + CAD where OpenVSP exists, and the flight test after it
    unless skipped or ArduPilot SITL is missing. The flight needs the aero + CAD stage, so it never runs alone."""
    aero_cad: bool = depth == FULL and aero_available
    return aero_cad, aero_cad and sitl_available and not skip_flight


def sitl_possible() -> bool:
    """The simulated flight can run here: it needs both OpenVSP (aero + CAD) and ArduPilot SITL."""
    return pipeline.aero_cad_available() and pipeline.sitl_available()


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
