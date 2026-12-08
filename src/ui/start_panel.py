"""The single start path at the top of the page: an example, then the requirements or a description, how thorough
the run is, the Advanced section (collapsed), and Design aircraft.

Clicking a design button only flags the run (PENDING_DESIGN_KEY / PENDING_DESCRIPTION_KEY); main() starts it below
this panel. Streamlit cannot nest expanders, so Advanced is one expander holding three tabs.
"""
from typing import Final, Optional

import streamlit as st

from src import pipeline
from src.agent.providers import LLMConfigError
from src.agent.report import defang
from src.ui import agent_service, form_sync, presenters
from src.ui.assumptions_panel import render_assumptions_panel
from src.ui.examples import EXAMPLE_MISSIONS
from src.ui.fabrication_panel import render_fabrication_panel
from src.ui.requirements_form import requirements_box
from src.ui.results_summary import run_number
from src.ui.run_depth import (DEPTH_CHOICES, RUN_DEPTH_KEY, SHOW_LOG_KEY, SKIP_FLIGHT_KEY, apply_depth,
                              depth_labels, skip_flight_hint)
from src.ui.session_keys import PRESET_KEY, RUNS_KEY

PENDING_DESIGN_KEY: Final = "pending_design"
PENDING_DESCRIPTION_KEY: Final = "pending_description"
PROMPT_KEY: Final[str] = "prompt"
MAX_PROMPT_CHARS: Final[int] = 2000
EXAMPLE_PROMPT: Final[str] = ("Design a runway-independent Group 2 VTOL ISR drone with a 3.5 kg EO/IR gimbal, "
                              "6-hour endurance, and 80 km datalink radius")
TITLE: Final[str] = "ISR-Forge"
SUBTITLE: Final[str] = "Design a Group 1–3 ISR drone from what the mission needs."
START_TABS: Final[tuple[str, str]] = ("Fill in the requirements", "Describe it in words")
ADVANCED_TABS: Final[tuple[str, str, str]] = ("Design assumptions", "Laser kit settings", "Run options")
DEPTH_HELP: Final[str] = ("Quick check: sizing and parts only. Full design: adds OpenVSP aerodynamics, the 3D model "
                          "and an ArduPilot simulated take-off and doublet test.")
HOST_DEPTH_HELP: Final[str] = ("Only the quick check runs here; the full design needs the Docker image: "
                                "docker compose up ui")
SKIP_FLIGHT_HELP: Final[str] = "Full design without the ArduPilot simulated flight test (saves a few minutes)."
SHOW_LOG_HELP: Final[str] = "Also print the agent's raw tool-call lines in the progress box."
DESIGN_HELP: Final[str] = ("Designs from the requirements in the first tab. A description has its own button in "
                           "Describe it in words.")
PROMPT_HELP: Final[str] = "The LLM extracts the requirements; every number is then computed by the physics tools."


def load_preset() -> None:
    """on_change of the example picker (and a fresh page): every input, hardware included, from the example."""
    if st.session_state[PRESET_KEY] == form_sync.RUN_INPUTS_CHOICE:  # defensive: the run's entry loads nothing
        return
    for key, value in presenters.form_widget_values(EXAMPLE_MISSIONS[st.session_state[PRESET_KEY]]).items():
        st.session_state[key] = value
    st.session_state[form_sync.INPUTS_OF_KEY] = None  # the form no longer shows a run's inputs


def _run_inputs_label() -> str:
    """The picker's entry while the form holds a run's inputs: "(inputs of run #n)"."""
    number = run_number(st.session_state.get(RUNS_KEY, []), st.session_state.get(form_sync.INPUTS_OF_KEY))
    return "(inputs of a run)" if number is None else f"(inputs of run #{number})"


def _preset_choices() -> list[str]:
    """The examples, led by the run's entry while the form shows a run's inputs (Open or a finished run)."""
    examples = list(EXAMPLE_MISSIONS)
    return [form_sync.RUN_INPUTS_CHOICE, *examples] if st.session_state.get(PRESET_KEY) == form_sync.RUN_INPUTS_CHOICE \
        else examples


def _llm_info() -> None:
    """Read-only: the provider and model are set only in .env (ISR_FORGE_LLM_PROVIDER, ISR_FORGE_MODEL)."""
    if agent_service.llm_problem() is not None:
        return
    try:
        st.caption(f"LLM: {defang(agent_service.llm_label())} (set in .env)")
    except LLMConfigError as exc:
        st.error(defang(str(exc)))


def _describe_tab() -> None:
    """The description input. The one place the no-LLM note shows (the chat points here)."""
    problem: Optional[str] = agent_service.llm_problem()
    st.text_area("Design request", key=PROMPT_KEY, max_chars=MAX_PROMPT_CHARS, disabled=problem is not None,
                 help=PROMPT_HELP)
    _llm_info()
    if problem:
        st.caption(defang(problem))
    if st.button("Design from description", type="primary", key="submit_prompt", disabled=problem is not None):
        st.session_state[PENDING_DESCRIPTION_KEY] = True


def _depth_choice() -> None:
    """Greyed as a whole on the host (no OpenVSP): only the quick check can run there."""
    available: bool = pipeline.aero_cad_available()
    labels: dict[str, str] = depth_labels(available, pipeline.sitl_available())
    st.radio("How thorough?", DEPTH_CHOICES, key=RUN_DEPTH_KEY, format_func=labels.get, on_change=apply_depth,
             disabled=not available, horizontal=True, help=DEPTH_HELP if available else HOST_DEPTH_HELP)


def _run_options() -> None:
    hint: Optional[str] = skip_flight_hint(pipeline.aero_cad_available(), pipeline.sitl_available())
    if hint is not None:  # nothing can fly here: the box is greyed and ticked
        st.session_state[SKIP_FLIGHT_KEY] = True
    st.checkbox("skip the simulated flight", key=SKIP_FLIGHT_KEY, on_change=apply_depth, disabled=hint is not None,
                help=hint or SKIP_FLIGHT_HELP)
    st.checkbox("show technical log", key=SHOW_LOG_KEY, help=SHOW_LOG_HELP)


def _advanced() -> None:
    with st.expander("Advanced", expanded=False):
        assumptions, kit, options = st.tabs(list(ADVANCED_TABS))
        with assumptions:
            render_assumptions_panel()
        with kit:
            render_fabrication_panel()
        with options:
            _run_options()


def render_start() -> None:
    st.title(TITLE)
    st.caption(SUBTITLE)
    run_inputs = _run_inputs_label()  # worked out now: the label function must not read session state later
    st.selectbox("Start from an example", _preset_choices(), key=PRESET_KEY, on_change=load_preset,
                 format_func=lambda choice: run_inputs if choice == form_sync.RUN_INPUTS_CHOICE else choice)
    requirements, describe = st.tabs(list(START_TABS))
    with requirements:
        requirements_box()
    with describe:
        _describe_tab()
    _depth_choice()
    _advanced()
    if st.button("Design aircraft", type="primary", key="submit", help=DESIGN_HELP):
        st.session_state[PENDING_DESIGN_KEY] = True
