"""ISR-Forge local web form: describe a mission (or fill in its requirements), run the design agent with its
critic loop, then inspect the design, the critic's decisions and the report, and download every file.

    Full pipeline (OpenVSP aero + CAD + ArduPilot SITL):  docker compose up ui  ->  http://localhost:8501
    Sizing + parts list only (host):     streamlit run src/ui/app.py

Environment: ISR_FORGE_OUTPUTS (run folders, default ./outputs), ISR_FORGE_DB (COTS catalog path),
OPENROUTER_API_KEY or ANTHROPIC_API_KEY (optional: enables designing from a description, the LLM critic and the
report narrative), ISR_FORGE_LLM_PROVIDER and ISR_FORGE_MODEL (see src/agent/providers.py).
"""

import logging
import os
import sys
from pathlib import Path
from typing import Any, Final, Optional

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:  # `streamlit run` only puts src/ui on sys.path
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st  # noqa: E402

from src import pipeline  # noqa: E402
from src.agent.providers import LLMConfigError  # noqa: E402
from src.agent.report import defang  # noqa: E402
from src.schemas.requirements import OperationalRequirements  # noqa: E402
from src.tools.database.seed_data import DEFAULT_DB_PATH  # noqa: E402
from src.schemas.assumptions import DesignAssumptions  # noqa: E402
from src.schemas.fabrication import FabricationSettings  # noqa: E402
from src.ui import (agent_service, design_loop, finish_line, form_sync, history, presenters, progress,  # noqa: E402
                    results_panel, run_depth, start_panel)
from src.ui.agent_service import AgentRunView  # noqa: E402
from src.ui.assumptions_panel import current_assumptions  # noqa: E402
from src.ui.examples import EXAMPLE_MISSIONS  # noqa: E402
from src.ui.fabrication_panel import current_fabrication  # noqa: E402
from src.ui.session_keys import LAST_RUN_KEY, RUNS_KEY  # noqa: E402

logger = logging.getLogger(__name__)

OUTPUTS_ROOT: Final[Path] = Path(os.environ.get("ISR_FORGE_OUTPUTS", str(pipeline.DEFAULT_OUTPUTS_ROOT)))
DB_PATH: Final[Path] = Path(os.environ.get("ISR_FORGE_DB", str(DEFAULT_DB_PATH)))


def _init_state() -> None:
    if "mission_name" not in st.session_state:
        # A fresh page takes every input, hardware included, from the first example.
        st.session_state[start_panel.PRESET_KEY] = next(iter(EXAMPLE_MISSIONS))
        start_panel.load_preset()
    st.session_state.setdefault(start_panel.PROMPT_KEY, start_panel.EXAMPLE_PROMPT)
    run_depth.init_depth()  # writes with_aero_cad / with_sitl from the depth controls


# --------------------------------------------------------------------- run ---
def _fail(status: Any, label: str, message: str) -> None:
    status.update(label=label, state="error")
    st.error(message)
    st.session_state.pop(LAST_RUN_KEY, None)


def _status_label(view: AgentRunView) -> str:
    if view.status == agent_service.STATUS_CLARIFY:
        return "Needs more information"
    if view.status == agent_service.STATUS_ERROR:
        return "Design failed"
    return f"Run {view.run_id} finished: {view.status.replace('_', ' ')}"


def _origin_of(prompt: str) -> history.RunOrigin:
    """How this run starts: from a description, or from the form, which shows the inputs of `inputs_of_run`."""
    if prompt:
        return history.RunOrigin("description")
    return history.RunOrigin("form", st.session_state.get(form_sync.INPUTS_OF_KEY))


def _execute(assumptions: DesignAssumptions, fabrication: FabricationSettings, prompt: str = "",
             requirements: Optional[OperationalRequirements] = None) -> None:
    finish_line.start_run()
    origin = _origin_of(prompt)  # before the run: the form shows the inputs it started from only until it finishes
    with st.status("Designing…", expanded=True) as status:
        try:
            do_aero, do_sitl = run_depth.current_stages()
            tracker = progress.StepTracker(progress.plan_steps(bool(prompt), do_aero, do_sitl))
            write = progress.status_progress(status, tracker, run_depth.technical_log_on())
            view = agent_service.run(OUTPUTS_ROOT, DB_PATH, with_aero_cad=do_aero, with_sitl=do_sitl, progress=write,
                                     prompt=prompt, requirements=requirements,
                                     design_assumptions=assumptions, fabrication=fabrication)
        except (pipeline.PipelineError, LLMConfigError) as exc:
            logger.warning("design run rejected: %s", exc)
            _fail(status, "Design not started", defang(str(exc)))
            return
        except Exception:  # a bug or I/O failure: log the traceback, never leave a stale result on screen
            logger.exception("design run failed")
            _fail(status, "Design failed", results_panel.GENERIC_FAILURE)
            return
        failed: bool = view.status == agent_service.STATUS_ERROR
        label = _status_label(view) if view.run_id is None else progress.finish_label(
            view, st.session_state.get(RUNS_KEY, []), tracker)
        state: finish_line.FinishState = "error" if failed else "complete"
        status.update(label=label, state=state, expanded=False)
    design_loop.record_run(view, (label, state), origin)


def _assumptions_or_stop() -> Optional[DesignAssumptions]:
    """The panel's validated assumptions; None (messages shown, no run) when a value is out of bounds."""
    assumptions, errors = current_assumptions()
    if assumptions is None:
        for message in errors:
            st.error(f"Design assumptions: {message}")
        st.session_state.pop(LAST_RUN_KEY, None)
    return assumptions


def _settings_or_stop() -> Optional[tuple[DesignAssumptions, FabricationSettings]]:
    """Both panels' validated settings; None (every message shown, no run) when either has an invalid value."""
    assumptions = _assumptions_or_stop()
    fabrication, errors = current_fabrication()
    if fabrication is None:
        for message in errors:  # already worded "Laser kit: <field>: <problem>"
            st.error(message)
        st.session_state.pop(LAST_RUN_KEY, None)
    return None if assumptions is None or fabrication is None else (assumptions, fabrication)


def _run_description(prompt: str) -> None:
    settings = _settings_or_stop()
    if settings is None:
        return
    if not prompt.strip():
        st.error("Describe the mission first.")
        st.session_state.pop(LAST_RUN_KEY, None)
        return
    _execute(*settings, prompt=prompt)


def _run_form(values: dict[str, Any]) -> None:
    settings = _settings_or_stop()
    if settings is None:
        return
    req, errors = presenters.parse_form(values)
    if req is None:
        for message in errors:
            st.error(message)
        st.session_state.pop(LAST_RUN_KEY, None)
        return
    _execute(*settings, requirements=req)


# ------------------------------------------------------------------ output ---
def main() -> None:
    st.set_page_config(page_title="ISR-Forge", layout="wide")
    form_sync.apply_pending_inputs()  # before any widget: it writes widget keys
    _init_state()
    start_panel.render_start()
    if st.session_state.pop(start_panel.PENDING_DESCRIPTION_KEY, False):
        _run_description(st.session_state[start_panel.PROMPT_KEY])
    if st.session_state.pop(start_panel.PENDING_DESIGN_KEY, False):
        _run_form({key: st.session_state[key] for key in presenters.FIELD_LABELS})
    finish_line.render_finished_status()
    history.render_history()
    if LAST_RUN_KEY in st.session_state:
        results_panel.render_results(st.session_state[LAST_RUN_KEY], OUTPUTS_ROOT, DB_PATH)


main()
