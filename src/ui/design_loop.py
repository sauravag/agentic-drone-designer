"""Designer in the loop (spec 6.4 and 8): option cards, the review panel with its linked re-run, and the session's
design history. Rendering only; every number shown comes from the explorer / solver, never from an LLM.

Session keys: `runs` (list of AgentRunView, newest last), `last_run` (the view in the results area),
`pending_change` (tuple[ChangeSet, source] | None), `explored_options` (run_id -> improvement options as JSON).
RUNS_KEY and PENDING_KEY are defined in review_widgets (edit_panel needs them; defining them here would be an import
cycle) and re-exported here.
"""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal, Optional

import streamlit as st
from pydantic import BaseModel

from src import pipeline
from src.agent.evaluator import fact_text, floor_note
from src.agent.explorer import TIME_BUDGET_REASON
from src.agent.providers import LLMConfigError
from src.agent.report import defang, inline
from src.schemas.changes import FIELD_LABELS, LABEL_MAX_LEN, ChangeSet
from src.ui import agent_service, edit_panel, fabrication_panel, form_sync, progress, run_depth
from src.ui.agent_service import AgentRunView, NoChangeError
from src.ui.change_format import change_text
from src.ui.review_widgets import (PENDING_KEY, RUNS_KEY, SECTIONS, clear_review_state, edit_widget, review_key)
from src.ui.run_depth import UNKNOWN_DEPTH_CAPTION

logger = logging.getLogger(__name__)

FINISHED_KEY: Final[str] = "finished_status"  # the FinishedStatus of the run the rerun wiped the live status box of
FinishState = Literal["complete", "error"]
FINISH_MARKS: Final[dict[str, str]] = {"complete": "✓", "error": "✗"}
LAST_RUN_KEY: Final[str] = "last_run"
EXPLORED_KEY: Final[str] = "explored_options"
CLOSURE_MODE: Final[str] = "closure"
CLOSING_HEADING: Final[str] = "Options that would close the design"
NONE_CLOSE_HEADING: Final[str] = "No single change closes the design (checked with sizing + catalog)"
NOT_CHECKED_TEXT: Final[str] = "not checked (ran out of time)"  # what a time-budget-cut option reads
NONE_EVALUATED_HEADING: Final[str] = "No option was checked"
CHECKED_NOTE: Final[str] = "checked with sizing + catalog only"
# Final review M2: the card whose result is the kit-closed evaluation is marked, without "only"
KIT_CLOSED_MARK: Final[str] = "kit-closed"
KIT_CHECKED_NOTE: Final[str] = "checked with sizing + catalog and the kit closure"
EDITED_SUFFIX: Final[str] = " (edited)"
MINUS: Final[str] = "−"  # the typographic minus for mass savings
MODEL_SAVING_LABEL: Final[str] = "model estimate"  # K-59: the improvement ranking basis
KIT_SAVING_LABEL: Final[str] = "kit-closed"  # K-59: base closed MTOW - chosen option closed MTOW
HISTORY_COLUMNS: Final[list[int]] = [4, 1]
RERUN_FAILURE: Final[str] = "The re-run failed unexpectedly; details are in the server log."
EXPLORE_FAILURE: Final[str] = "Exploring alternatives failed unexpectedly; details are in the server log."
Source = Literal["option", "chat", "manual"]


# ------------------------------------------------------------- session ---
@dataclass(frozen=True)
class FinishedStatus:
    run_id: Optional[str]
    label: str
    state: FinishState


def render_finished_status() -> None:
    """Redraw the finished run's label as a plain status line after the rerun that filled the form (the rerun wipes
    the live status box, so `record_run` kept its label and state). Shown only while that run is on screen."""
    saved: Optional[FinishedStatus] = st.session_state.get(FINISHED_KEY)
    last: Optional[AgentRunView] = st.session_state.get(LAST_RUN_KEY)
    if saved is not None and last is not None and last.run_id == saved.run_id:
        st.markdown(f"{FINISH_MARKS[saved.state]} {inline(saved.label)}")


def start_run() -> None:
    """A new run is starting: the previous run's saved status line is no longer wanted."""
    st.session_state.pop(FINISHED_KEY, None)


def record_run(view: AgentRunView, finish: Optional[tuple[str, FinishState]] = None) -> None:
    """Show `view` and add it to the history (views without a run folder are shown but not listed).
    `finish` is the run's status (label, state): kept across the rerun below so it can be redrawn as a line."""
    st.session_state[LAST_RUN_KEY] = view
    st.session_state[PENDING_KEY] = None
    if view.run_id is not None:
        st.session_state[RUNS_KEY] = [*st.session_state.get(RUNS_KEY, []), view]
    # The form and the kit panel follow the shown design (a re-run's kit settings are the panel's own, R37). Error
    # and clarification views carry defaults, not inputs, so they must not overwrite the designer's. Rerun now: the
    # queued inputs are applied before the designer can edit (or reset) anything.
    queued_inputs: bool = form_sync.load_inputs(view)
    queued_kit: bool = view.has_design and fabrication_panel.restore(view.fabrication)
    if queued_inputs or queued_kit:
        if finish is not None:
            st.session_state[FINISHED_KEY] = FinishedStatus(view.run_id, finish[0], finish[1])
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


def _open(view: AgentRunView) -> None:
    st.session_state[LAST_RUN_KEY] = view
    if view.has_design:
        fabrication_panel.restore(view.fabrication)  # on_click: applied by the rerun that follows the callback
    form_sync.load_inputs(view)
    st.session_state[PENDING_KEY] = None
    start_run()  # the saved finish line belongs to the run that just finished


# ------------------------------------------------------------- options ---
def _as_number(text: str) -> Optional[float]:
    try:
        return float(text)
    except ValueError:
        return None


def _tried_row(label: str, old: str, new: str) -> str:
    """'Endurance (h): tried down to 0.5' for a scanned number; 'Airframe quadplane_vtol → fixed_wing' otherwise."""
    old_num, new_num = _as_number(old), _as_number(new)
    if old_num is None or new_num is None:
        return f"{label} {old} → {new}"
    return f"{label}: tried {'down' if new_num < old_num else 'up'} to {new}"


def _tried_text(change: ChangeSet, view: AgentRunView) -> str:
    """What a non-closing option tried, worded so it does not read as a proposal."""
    rows = change.describe(view.requirements, view.design_assumptions) if view.requirements else []
    return "; ".join(_tried_row(*row) for row in rows) or inline(change.label)


def _not_checked_text(change: ChangeSet, view: AgentRunView) -> str:
    """'Endurance (h) 5.0, Cruise speed (m/s) 20.0: not checked (ran out of time)': no "tried", the suffix once."""
    rows = change.describe(view.requirements, view.design_assumptions) if view.requirements else []
    what = ", ".join(f"{label} {new}" for label, _old, new in rows) or inline(change.label)
    return f"{what}: {NOT_CHECKED_TEXT}"


def _outcome_text(result: dict[str, Any]) -> str:
    """Solver figures at the precision the explanation's facts carry, plus the reserve-floor note if any."""
    parts: list[str] = [f"MTOW {fact_text(result['mtow_kg'])} kg", f"Group {result['dod_group']}"]
    if result.get("battery_mass_kg"):
        parts.append(f"battery {fact_text(result['battery_mass_kg'])} kg")
    if result.get("fuel_mass_kg"):
        parts.append(f"fuel {fact_text(result['fuel_mass_kg'])} kg")
    note = floor_note(result.get("reserve_floor_applied"))
    return " · ".join([*parts, *([note] if note else [])])


def saving_text(mtow_saved_kg: float) -> str:
    """'MTOW − 3.1 kg' for a lighter design, 'MTOW + 0.1 kg' when the step makes it heavier."""
    sign = MINUS if mtow_saved_kg >= 0 else "+"
    return f"MTOW {sign} {abs(mtow_saved_kg):.1f} kg"


def _unevaluated(option: dict[str, Any]) -> bool:
    """An option the time budget cut (re-review N2): it was never checked, so no basis is shown."""
    return (option.get("result") or {}).get("reason") == TIME_BUDGET_REASON


def basis_suffix(option: dict[str, Any]) -> str:
    """' (<how the option was ranked>)' for an evaluated option, '' otherwise (K-58; shown on every evaluated one)."""
    return f" ({option['basis']})" if option.get("basis") and not _unevaluated(option) else ""


def checked_text(option: dict[str, Any]) -> str:
    """How the card's result was checked: marked "kit-closed" when it is the kit-closed evaluation (review M2), else
    sizing + catalog only; each with the option's ranking basis."""
    if _unevaluated(option):
        return NOT_CHECKED_TEXT
    if option.get("kit_closed"):
        return f"{KIT_CLOSED_MARK}: {KIT_CHECKED_NOTE}{basis_suffix(option)}"
    return f"{CHECKED_NOTE}{basis_suffix(option)}"


def savings_text(option: dict[str, Any]) -> str:
    """The card's savings, each with its basis (ruling K-59: no card mixes bases): the model-estimate ranking saving,
    and for the chosen option its kit-closed saving."""
    parts = [f"{MODEL_SAVING_LABEL}: {saving_text(option['mtow_saved_kg'])}"]
    if option.get("kit_closed_saved_kg") is not None:
        parts.append(f"{KIT_SAVING_LABEL}: {saving_text(option['kit_closed_saved_kg'])}")
    return "; ".join(parts)


def _closing_card(index: int, option: dict[str, Any], view: AgentRunView, saving: bool) -> None:
    change = ChangeSet.model_validate(option["change"])
    with st.container(border=True):
        text = change_text(change, view)
        if saving and option.get("mtow_saved_kg") is not None:
            drop = ", drops a DoD group" if option.get("group_drop") else ""
            st.markdown(f"**{text}**: {savings_text(option)}{drop}")
        else:
            st.markdown(f"**{text}**")
        st.caption(f"{_outcome_text(option['result'])} — {checked_text(option)}")
        st.button("Select", key=f"select_option_{index}", on_click=select_change, args=(change, "option"))


def _option_cards(options: tuple[dict[str, Any], ...], view: AgentRunView, saving: bool) -> None:
    """Closing options as cards (in the explorer's ranked order), then the rest compactly with their reason."""
    for index, option in enumerate(o for o in options if o.get("closes")):
        _closing_card(index, option, view, saving)
    others = [o for o in options if not o.get("closes")]
    if others:
        st.caption("Other options (checked and not closing, or not checked):")
        st.markdown("\n".join(_other_line(o, view) for o in others))


def _other_line(option: dict[str, Any], view: AgentRunView) -> str:
    """One bullet of the compact list: what was tried and why it does not close, or that it was never checked."""
    change = ChangeSet.model_validate(option["change"])
    if _unevaluated(option):
        return f"- {_not_checked_text(change, view)}"
    return f"- {_tried_text(change, view)} — {inline(str(option['result']['reason']))}{basis_suffix(option)}"


def _options_heading(options: tuple[dict[str, Any], ...]) -> str:
    """The cards' heading; the "checked" claim only when at least one option was actually evaluated."""
    if any(o.get("closes") for o in options):
        return CLOSING_HEADING
    return NONE_CLOSE_HEADING if not all(_unevaluated(o) for o in options) else NONE_EVALUATED_HEADING


def _explore(view: AgentRunView, db_path: Path) -> None:
    try:
        with st.spinner("Checking alternatives with sizing + catalog…"):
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
        st.subheader(_options_heading(view.options))
        if view.options_explanation:
            st.markdown(defang(view.options_explanation))
        _option_cards(view.options, view, saving=False)
    if view.status != agent_service.STATUS_CONVERGED:
        return
    if st.button("Explore alternatives", key="explore_alternatives",
                 help="What would make this design lighter (sizing + catalog checks, no full run)"):
        _explore(view, db_path)
    improved: Optional[tuple[dict[str, Any], ...]] = st.session_state.get(EXPLORED_KEY, {}).get(view.run_id)
    if improved is not None:
        st.subheader("Alternatives")
        if not improved:
            st.info("No alternative within the explored ranges makes this design lighter.")
        _option_cards(improved, view, saving=True)


# -------------------------------------------------------------- review ---
def _old_value(change: ChangeSet, section: str, field: str, value: Any, view: AgentRunView) -> str:
    """The run's current value of one changed field, formatted by ChangeSet.describe."""
    single = ChangeSet.model_validate({**_empty_change(change.label), section: {field: value}})
    rows = single.describe(view.requirements, view.design_assumptions) if view.requirements else []
    return rows[0][1] if rows else "unchanged"


def _review_rows(change: ChangeSet, view: AgentRunView) -> None:
    for section in SECTIONS:
        for field, value in _set_fields(getattr(change, section)).items():
            old_col, new_col = st.columns(2)
            old_col.markdown(f"{FIELD_LABELS[field]}: **{_old_value(change, section, field, value, view)}** →")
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
            return
        except Exception:  # a bug or I/O failure: log the traceback, keep the current run on screen
            logger.exception("re-run failed")
            status.update(label="Re-run failed", state="error")
            st.error(RERUN_FAILURE)
            return
        label = progress.finish_label(new_view, st.session_state.get(RUNS_KEY, []), tracker)
        status.update(label=label, state="complete", expanded=False)
    start_run()  # accepted and finished: the old finish line is replaced (a refused edit keeps it)
    record_run(new_view, (label, "complete"))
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
            st.caption(f"Applied to run `{view.run_id}` · source: {source}. Edit the new values if needed.")
            if run_depth.run_depth_of(view) is None:
                st.caption(UNKNOWN_DEPTH_CAPTION)
            _review_rows(change, view)
        run_col, cancel_col = st.columns(2)
        pressed: bool = run_col.button("Re-run", key="rerun", type="primary")
        cancel_col.button("Cancel", key="cancel_change", on_click=_cancel)
    if pressed:
        _rerun(view, change, source, outputs_root, db_path)


# ------------------------------------------------------------- history ---
def _change_label(view: AgentRunView) -> str:
    if view.lineage is None:
        return "initial run"
    lineage = view.lineage
    return f"{inline(lineage.change_set.label)} (from `{lineage.parent_run_id}`, {lineage.change_source})"


def render_history() -> None:
    """The session's runs, oldest first; any of them can be reopened in the results view."""
    runs: list[AgentRunView] = st.session_state.get(RUNS_KEY, [])
    if not runs:
        return
    with st.expander("Design history", expanded=len(runs) > 1):
        for view in runs:
            text_col, button_col = st.columns(HISTORY_COLUMNS)
            text_col.markdown(f"`{view.run_id}` · {view.status.replace('_', ' ')} · {_change_label(view)}")
            button_col.button("Open", key=f"open_run_{view.run_id}", on_click=_open, args=(view,))


def render_kit_settings_note(view: AgentRunView) -> None:
    """R37: say when a re-run used kit settings edited in the panel rather than its parent's."""
    changed = () if view.lineage is None else view.lineage.fabrication_changes
    if changed:
        names = ", ".join(fabrication_panel.field_label(name) for name in changed)
        st.info(f"This re-run used edited laser kit settings, not those of run `{view.lineage.parent_run_id}`: "
                f"{names}.")


def render_assumptions_used(view: AgentRunView) -> None:
    """The run's own design assumptions (not the panel's current values)."""
    changed = view.design_assumptions.non_default()
    if not changed:
        st.caption("Assumptions used: defaults")
        return
    st.caption("Assumptions used: " + ", ".join(
        f"{FIELD_LABELS.get(name, name)} {value:g} (default {default:g})" for name, (default, value) in changed.items()))
