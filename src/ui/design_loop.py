"""Designer in the loop (spec 6.4 and 8): option cards, the review panel with its linked re-run, and the session's
design history. Rendering only; every number shown comes from the explorer / solver, never from an LLM.

Session keys: `runs` (list of AgentRunView, newest last), `last_run` (the view in the results area),
`pending_change` (tuple[ChangeSet, source] | None), `explored_options` (run_id -> improvement options as JSON).
The keys shared with other modules live in session_keys; the finished run's status line in finish_line; the history
table in history.
"""

import logging
from pathlib import Path
from typing import Any, Final, Literal, Optional

import streamlit as st
from pydantic import BaseModel

from src import pipeline
from src.agent.providers import LLMConfigError
from src.agent.report import defang, inline
from src.schemas.changes import LABEL_MAX_LEN, ChangeSet
from src.ui import (agent_service, edit_panel, fabrication_panel, finish_line, form_sync, progress, results_summary,
                    run_depth)
from src.ui.agent_service import AgentRunView, NoChangeError
from src.ui.change_format import change_rows, change_text
from src.ui.history import ORIGINS_KEY, RunOrigin
from src.ui.option_text import (ALTERNATIVES_HEADING, CHECKED_NOTE, CLOSURE_MODE, EXPLORE_BUSY_TEXT, EXPLORE_FAILURE,  # noqa: F401
                                EXPLORE_HELP, EXPLORE_LABEL, KIT_CLOSED_MARK, NO_ALTERNATIVES, NOT_CHECKED_TEXT,
                                OTHERS_HEADING, SELECT_LABEL, basis_suffix, card_detail, card_title, checked_text,
                                options_heading, other_line, saving_text, savings_text, tried_text)
from src.ui.option_text import outcome_text as _outcome_text  # noqa: F401  (the name the tests import)
from src.ui.plain_labels import CHANGE_LABELS
from src.ui.review_widgets import SECTIONS, clear_review_state, edit_widget, review_key
from src.ui.run_depth import UNKNOWN_DEPTH_CAPTION
from src.ui.session_keys import LAST_RUN_KEY, PENDING_KEY, RERUN_KEY, RUNS_KEY

logger = logging.getLogger(__name__)

EXPLORED_KEY: Final[str] = "explored_options"
EDITED_SUFFIX: Final[str] = " (edited)"
RERUN_FAILURE: Final[str] = "The re-run failed unexpectedly; details are in the server log."
Source = Literal["option", "chat", "manual"]


# ------------------------------------------------------------- session ---
def record_run(view: AgentRunView, finish: Optional[str] = None, origin: Optional[RunOrigin] = None) -> None:
    """Show `view` and add it to the history (views without a run folder are shown but not listed).
    `finish` is the run's status label: kept across the rerun below so it can be redrawn as a line.
    `origin` is how a run was started when its lineage does not say (a form or description run)."""
    st.session_state[LAST_RUN_KEY] = view
    st.session_state[PENDING_KEY] = None
    if view.run_id is not None:
        st.session_state[RUNS_KEY] = [*st.session_state.get(RUNS_KEY, []), view]
        if origin is not None:
            st.session_state[ORIGINS_KEY] = {**st.session_state.get(ORIGINS_KEY, {}), view.run_id: origin}
    # The form and the kit panel follow the shown design (a re-run keeps its parent's kit settings, B4). Error
    # and clarification views carry defaults, not inputs, so they must not overwrite the designer's. Rerun now: the
    # queued inputs are applied before the designer can edit (or reset) anything.
    queued_inputs: bool = form_sync.load_inputs(view)
    queued_kit: bool = view.has_design and fabrication_panel.restore(view.fabrication)
    if queued_inputs or queued_kit:
        if finish is not None:
            finish_line.keep(view.run_id, finish)
        st.rerun()


def _set_fields(model: BaseModel) -> dict[str, Any]:
    return {name: value for name, value in model.model_dump().items() if value is not None}


def _empty_change(label: str) -> dict[str, Any]:
    return {"label": label, "requirements": {}, "assumptions": {}, "knobs": {}}


def select_change(change: ChangeSet, source: Source) -> None:
    """on_click: load `change` into the review panel, seeding its editable widgets with the proposed values."""
    clear_review_state()
    for section in SECTIONS:
        for field, value in _set_fields(getattr(change, section)).items():
            st.session_state[review_key(section, field)] = value
    st.session_state[PENDING_KEY] = (change, source)


def _cancel() -> None:
    st.session_state[PENDING_KEY] = None


# ------------------------------------------------------------- options ---
def _tried_text(change: ChangeSet, view: AgentRunView) -> str:
    return tried_text(change, view, inline)


def _closing_card(index: int, option: dict[str, Any], view: AgentRunView, saving: bool) -> None:
    change = ChangeSet.model_validate(option["change"])
    with st.container(border=True):
        # only the change is bold; the savings follow it after the colon
        st.markdown(f"**{change_text(change, view)}**{card_title(option, '', saving)}")
        st.caption(card_detail(option))
        st.button(SELECT_LABEL, key=f"select_option_{index}", on_click=select_change, args=(change, "option"))


def _option_cards(options: tuple[dict[str, Any], ...], view: AgentRunView, saving: bool) -> None:
    """Closing options as cards (in the explorer's ranked order), then the rest compactly with their reason."""
    for index, option in enumerate(o for o in options if o.get("closes")):
        _closing_card(index, option, view, saving)
    others = [o for o in options if not o.get("closes")]
    if others:
        st.caption(OTHERS_HEADING)
        st.markdown("\n".join(f"- {other_line(o, view, inline)}" for o in others))


def _explore(view: AgentRunView, db_path: Path) -> None:
    try:
        with st.spinner(EXPLORE_BUSY_TEXT):
            options = agent_service.explore(view, db_path)
    except ValueError as exc:
        st.error(defang(str(exc)))
        return
    except Exception:  # a bug or I/O failure: log the traceback, keep the page usable
        logger.exception("improvement explorer failed")
        st.error(EXPLORE_FAILURE)
        return
    explored: dict[str, tuple[dict[str, Any], ...]] = st.session_state.get(EXPLORED_KEY, {})
    st.session_state[EXPLORED_KEY] = {**explored, view.run_id: tuple(o.to_json() for o in options)}


def render_options(view: AgentRunView, db_path: Path) -> None:
    """Closure cards for a design that did not close; on demand, improvement cards for a converged one."""
    if view.requirements is None:
        return
    if view.explorer_note:
        st.info(inline(view.explorer_note))
    if view.explorer_mode == CLOSURE_MODE and view.options:
        st.subheader(options_heading(view.options))
        if view.options_explanation:
            st.markdown(defang(view.options_explanation))
        _option_cards(view.options, view, saving=False)
    if view.status != agent_service.STATUS_CONVERGED:
        return
    if st.button(EXPLORE_LABEL, key="explore_alternatives", help=EXPLORE_HELP):
        _explore(view, db_path)
    improved: Optional[tuple[dict[str, Any], ...]] = st.session_state.get(EXPLORED_KEY, {}).get(view.run_id)
    if improved is not None:
        st.subheader(ALTERNATIVES_HEADING)
        if not improved:
            st.info(NO_ALTERNATIVES)
        _option_cards(improved, view, saving=True)


# -------------------------------------------------------------- review ---
def _old_value(change: ChangeSet, section: str, field: str, value: Any, view: AgentRunView) -> str:
    """The run's current value of one changed field, as the change rows word it."""
    single = ChangeSet.model_validate({**_empty_change(change.label), section: {field: value}})
    rows = change_rows(single, view)
    return rows[0][1] if rows else "unchanged"


def _review_rows(change: ChangeSet, view: AgentRunView) -> None:
    for section in SECTIONS:
        for field, value in _set_fields(getattr(change, section)).items():
            old_col, new_col = st.columns(2)
            old_col.markdown(f"{CHANGE_LABELS[field]}: **{_old_value(change, section, field, value, view)}** →")
            with new_col:
                edit_widget(section, field, value)


def _edited_change(change: ChangeSet) -> ChangeSet:
    """The pending change with the review panel's (possibly edited) values; raises ValidationError on bad input."""
    sections = {section: {field: st.session_state[review_key(section, field)]
                          for field in _set_fields(getattr(change, section))} for section in SECTIONS}
    edited = ChangeSet.model_validate({**_empty_change(change.label), **sections})
    if edited == change:
        return change
    label = change.label[:LABEL_MAX_LEN - len(EDITED_SUFFIX)] + EDITED_SUFFIX
    return edited.model_copy(update={"label": label})


def _change_to_run(view: AgentRunView, change: ChangeSet, source: Source) -> ChangeSet:
    """The change to apply: an edit panel's own fields against the run, else the pending change as edited."""
    return edit_panel.manual_change(view, edit_panel.panel_values(view)) if source == "manual" \
        else _edited_change(change)


def _rerun(view: AgentRunView, change: ChangeSet, source: Source, outputs_root: Path, db_path: Path) -> None:
    depth = run_depth.run_depth_of(view)
    do_aero, do_sitl = run_depth.depth_flags(depth) if depth is not None else run_depth.current_stages()
    tracker = progress.StepTracker(progress.plan_steps(False, do_aero, do_sitl))
    new_view: Optional[AgentRunView] = None  # stays None when the re-run is refused or fails
    with st.status("Re-running with the change…", expanded=True) as status:
        write = progress.status_progress(status, tracker, run_depth.technical_log_on())
        try:
            new_view = agent_service.rerun(view, _change_to_run(view, change, source), source, outputs_root, db_path,
                                           with_aero_cad=do_aero, with_sitl=do_sitl, progress=write,
                                           fabrication=view.fabrication)
        except (NoChangeError, ValueError, pipeline.PipelineError, LLMConfigError) as exc:
            # ValueError also covers pydantic's out-of-bounds ValidationError
            status.update(label="Re-run not started", state="error")
            st.error(defang(str(exc)))
        except Exception:  # a bug or I/O failure: log the traceback, keep the current run on screen
            logger.exception("re-run failed")
            status.update(label="Re-run failed", state="error")
            st.error(RERUN_FAILURE)
        if new_view is not None:
            label = progress.finish_label(new_view, st.session_state.get(RUNS_KEY, []), tracker)
            status.update(label=label, state="complete", expanded=False)
    if new_view is None:
        finish_line.show()  # nothing was re-run: the run on screen keeps its line, drawn below the failed status box
        return
    finish_line.start_run()  # accepted and finished: the old finish line is replaced (a refused edit keeps it)
    record_run(new_view, label)
    # The results header, cards and this panel were already drawn for the parent run in this script pass;
    # start a fresh pass so the page shows the new run (and the panel closes, pending_change is now None).
    st.rerun()


def render_review_panel(view: AgentRunView, outputs_root: Path, db_path: Path) -> None:
    """Old → new for the selected change; the designer may edit the new values, then Re-run or Cancel."""
    pending: Optional[tuple[ChangeSet, Source]] = st.session_state.get(PENDING_KEY)
    if pending is None or view.requirements is None:
        return
    change, source = pending
    with st.container(border=True):
        if source == "manual":
            edit_panel.render_edit_rows(view)
        else:
            st.subheader("Review the change")
            number = results_summary.run_number(st.session_state.get(RUNS_KEY, []), view.run_id)
            st.caption(f"{edit_panel.inheritance_text(view, number)} Source: {source}. Edit the new values if "
                       "needed.")
            if run_depth.run_depth_of(view) is None:
                st.caption(UNKNOWN_DEPTH_CAPTION)
            _review_rows(change, view)
        run_col, cancel_col = st.columns(2)
        pressed: bool = run_col.button("Re-run", key=RERUN_KEY, type="primary")
        cancel_col.button("Cancel", key="cancel_change", on_click=_cancel)
    if pressed:
        _rerun(view, change, source, outputs_root, db_path)


def render_assumptions_used(view: AgentRunView) -> None:
    """The run's own design assumptions (not the panel's current values)."""
    st.caption(results_summary.assumptions_used_text(view))
