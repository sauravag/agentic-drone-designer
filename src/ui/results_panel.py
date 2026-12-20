"""The results of a run: the summary at the top (verdict, Asked / Got table), then the design and agent tabs.

`render_results` is the entry point for `app.py`; `render_summary` draws the part above the options and the tabs.
"""
import logging
from pathlib import Path
from typing import Any, Final, Optional

import streamlit as st

from src.agent.report import defang, inline
from src.ui import (agent_service, chat_panel, cost_presenters, design_archive, design_loop, edit_panel,
                    electrical_presenters, gate_text, presenters, results_summary, run_files, viewer_panel)
from src.ui.agent_service import AgentRunView
from src.ui.session_keys import RUNS_KEY

logger = logging.getLogger(__name__)

DESIGN_TABS: Final[tuple[str, ...]] = ("Sizing", "Components", "Aero & CAD", "3D", "Flight test")
AGENT_TABS: Final[tuple[str, ...]] = ("Critic", "Report", "Files")
GENERIC_FAILURE: Final[str] = ("The design run failed unexpectedly; details are in the server log and the run "
                               "folder's run_summary.json.")
NONE_CLOSE: Final[str] = "No single change closes it"
TECHNICAL_DETAIL: Final[str] = "Technical detail"
VERDICT_COLUMNS: Final[list[int]] = [4, 1]
VERDICT_WIDGETS: Final[dict[str, str]] = {"works": "success", "flight_test_failed": "warning",
                                          "does_not_close": "error", "needs_info": "info", "error": "error"}


def _table(rows: list[tuple[str, str]]) -> None:
    st.dataframe([{"Quantity": k, "Value": v} for k, v in rows], hide_index=True, width="stretch")


def _electrical_panel(view: AgentRunView) -> None:
    """The named avionics' notes, link budget, power budget, wiring and pod (as in the report's electrical section)."""
    aset = view.sizing.avionics_set if view.sizing else None
    if view.bom is None or aset is None or view.requirements is None or view.sizing is None:
        return
    notes = electrical_presenters.avionics_note_lines(
        view.bom, view.sizing.regulated_rails, view.cost,
        power_module_gap=electrical_presenters.power_module_gap_of(view.sizing))
    if notes:
        st.markdown("**Avionics notes**\n" + "\n".join(f"- {inline(note)}" for note in notes))
    rc_loss = electrical_presenters.rc_loss_text(view.fcs.rc_loss_script_path if view.fcs else None)
    if rc_loss:
        st.caption(defang(rc_loss))
    st.subheader("Link budget")
    _table(electrical_presenters.link_budget_rows(view.requirements, aset))
    st.subheader("Power budget")
    st.dataframe(electrical_presenters.power_budget_rows(aset, presenters.booked_payload_power_w(view.requirements),
                                                         view.sizing.avionics_power_w), hide_index=True,
                 width="stretch")
    _table([*electrical_presenters.wiring_rows(view.sizing, view.cad),
            *electrical_presenters.pod_rows(view.sizing, view.cad)])


def _cost_panel(view: AgentRunView) -> None:
    """Cost subtotals, the per-line detail and the basis footnote under the parts list (spec §5.5)."""
    cost = view.cost
    if cost is None:
        st.caption(cost_presenters.NOT_PRICED_TEXT)
        return
    st.subheader("Cost estimate")
    for warning in cost.warnings:
        st.warning(defang(warning))
    st.dataframe(cost_presenters.cost_summary_rows(cost), hide_index=True, width="stretch")
    with st.expander("Cost detail: sources and flags per line"):
        st.dataframe(cost_presenters.cost_detail_rows(cost), hide_index=True, width="stretch")
    st.caption(defang(cost_presenters.cost_footnote(cost)))


def structure_panel(view: AgentRunView) -> None:
    """The kit's gust loads and flutter estimates under the CAD rows, with their flagged estimates; nothing without
    them (no kit, or a record saved before them)."""
    rows = presenters.kit_structure_rows(view.cad, view.fabrication, view.sizing, view.fabrication_recorded)
    if rows is None:
        return
    st.subheader("Gust loads and flutter")
    st.dataframe(rows, hide_index=True, width="stretch")
    st.caption(" ".join(presenters.structure_estimates(view.sizing.gust_rating_ms if view.sizing else None)))


def gust_panel(view: AgentRunView) -> None:
    """The SITL gust cases under the SITL table, with the characterisation note; nothing without them."""
    if view.fcs is None or not view.fcs.gust_cases:
        return
    st.subheader("Gust and crosswind cases (AUTO leg)")
    st.dataframe(presenters.gust_case_rows(view.fcs), hide_index=True, width="stretch")
    st.caption(presenters.gust_flight_note(view.fcs))


def gate_sentence_panel(view: AgentRunView) -> None:
    """The flutter and flight-gust gates in plain words (`gate_text.GATE_WRITERS`), above the gate table."""
    sentences = gate_text.structure_gate_sentences(view)
    if sentences:
        st.markdown("\n".join(f"- {inline(sentence)}" for sentence in sentences))


def _design_tabs(view: AgentRunView, sizing_tab: Any, parts_tab: Any, aero_tab: Any, viewer_tab: Any,
                  fcs_tab: Any) -> None:
    with sizing_tab:
        _table(presenters.sizing_summary(view.sizing, presenters.correction_area_m2(view.sizing_overrides)))
        st.subheader("Mission phases")
        st.dataframe(presenters.phase_rows(view.sizing), hide_index=True, width="stretch")
    with parts_tab:
        if view.bom is None:
            st.info("No parts list: the catalog step did not complete for the final iteration.")
        else:
            st.dataframe(presenters.bom_rows(view.bom, view.cost), hide_index=True, width="stretch")
            st.caption("Catalog parts are representative; verify against manufacturer datasheets.")
            _cost_panel(view)
            _electrical_panel(view)
    with aero_tab:
        if view.aero is None or view.cad is None:
            st.info("OpenVSP aerodynamics and CAD were not run for this design.")
        else:
            st.dataframe(presenters.aero_rows(view.aero), hide_index=True, width="stretch")
            _table(presenters.cad_rows(view.cad, view.fabrication))
            structure_panel(view)
    with viewer_tab:
        viewer_panel.render_viewer(view)
    with fcs_tab:
        if view.fcs is None:
            st.info("The ArduPilot SITL flight test was not run for this design.")
        else:
            st.dataframe(presenters.fcs_rows(view.fcs), hide_index=True, width="stretch")
            st.caption("ardupilot.param was flown in arduplane + JSBSim: take-off (VTOL climb and transition for a "
                       "quadplane), then +15° roll and +10° pitch steps in FBWA. Details in sitl_report.json.")
            gust_panel(view)


def _zip_download(view: AgentRunView) -> None:
    """Every file of the run plus design.json in one zip; nothing when the run folder is gone.

    The record is checked now (cheap) so a broken run shows a warning; the archive itself (tens of MB) is built
    only when the button is clicked, on Streamlit's download thread, not on every rerun of the page."""
    if view.out_dir is None or not Path(view.out_dir).is_dir():
        return
    try:
        design_archive.design_record(view)
    except ValueError as exc:
        logger.warning("run %s cannot be zipped: %s", view.run_id, exc)
        st.warning(f"This run's files cannot be zipped: {exc}")
        return
    st.download_button(design_archive.ZIP_LABEL, data=lambda: design_archive.build_zip(view),
                       file_name=design_archive.zip_name(view), mime=design_archive.ZIP_MIME,
                       type="primary", key=f"dl-zip-{view.run_id}")


def _agent_tabs(view: AgentRunView, critic_tab: Any, report_tab: Any, files_tab: Any) -> None:
    with critic_tab:
        st.subheader("Final critic gates")
        gate_sentence_panel(view)
        st.dataframe(presenters.gate_rows(view.gates), hide_index=True, width="stretch")
        st.subheader("Critic iterations")
        st.dataframe(presenters.critic_rows(view.critic_log, with_summary=True), hide_index=True, width="stretch")
        st.caption("Critic: " + ("the LLM proposes knob changes; " if view.used_llm else "")
                   + "bounded rule-table steps are applied and always win on failed gates.")
    with report_tab:
        text: Optional[str] = run_files.read_report(view.out_dir, view.report_path)
        if text is None:
            st.info("No report is available for this run.")
        else:
            st.markdown(text)  # LLM prose in it is defanged by report.render; raw HTML stays disabled
    with files_tab:
        if view.out_dir:
            st.caption(f"Files in `{view.out_dir}`")
        _zip_download(view)
        for path in run_files.downloadable_files(view.out_dir) if view.out_dir else []:
            st.download_button(path.name, data=path.read_bytes(), file_name=path.name, key=f"dl-{view.run_id}-{path.name}")


def closest_fixes_text(fixes: tuple[str, ...]) -> str:
    """The closing options as a list, one fix per line, so a fix that changes several fields reads as one."""
    return "Closest fixes:\n" + "\n".join(f"- {fix}" for fix in fixes)


def _closest_fixes(verdict: results_summary.Verdict, view: AgentRunView) -> None:
    """The closest fixes under a refusal; the closing options are already defanged in the verdict."""
    if verdict.fixes:
        st.markdown(closest_fixes_text(verdict.fixes))
    elif verdict.kind == "does_not_close" and view.sizing is None:
        st.markdown(NONE_CLOSE)


def technical_lines(view: AgentRunView) -> list[str]:
    """The raw failure text: the critic note, then every failed gate's detail (a legacy gate without a status is read
    from `passed`, as the verdict reads it)."""
    # the note carries every validation_errors entry, so they are filtered only when the note is shown; a failed
    # gate's detail that is not one of them (or any, with no note: a converged run whose flight test failed) is listed
    lines: list[str] = [inline(view.non_convergence)] if view.non_convergence else []
    covered: tuple[str, ...] = view.validation_errors if view.non_convergence else ()
    return lines + [inline(str(g["detail"])) for g in view.gates
                    if results_summary.gate_status(g) == "fail" and g.get("detail") and g["detail"] not in covered]


def _technical_detail(view: AgentRunView) -> None:
    """The raw failure text, kept out of the headline."""
    lines = technical_lines(view)
    if lines:
        with st.expander(TECHNICAL_DETAIL):
            st.markdown("\n".join(f"- {line}" for line in lines))


def _show_verdict(verdict: results_summary.Verdict) -> None:
    getattr(st, VERDICT_WIDGETS[verdict.kind])(verdict.sentence)  # already defanged by results_summary


def _verdict_with_edit(verdict: results_summary.Verdict, view: AgentRunView) -> None:
    """The verdict, with "Edit and re-run" beside it when the run has inputs to edit."""
    if view.requirements is None or view.run_id is None:
        _show_verdict(verdict)
        return
    verdict_col, edit_col = st.columns(VERDICT_COLUMNS)
    with verdict_col:
        _show_verdict(verdict)
    edit_col.button("Edit and re-run", key="edit_rerun", on_click=edit_panel.open_edit, args=(view,))


def render_summary(view: AgentRunView, number: Optional[int]) -> None:
    """The top of the results: the Group 3 banner, the verdict, the Asked / Got table, the checks line and the
    run caption."""
    banner = presenters.experimental_banner(view.sizing) if view.sizing is not None else None
    if banner:
        st.warning(banner)
    verdict = results_summary.verdict(view)
    _verdict_with_edit(verdict, view)
    if verdict.bullets:
        st.markdown("\n".join(f"- {inline(bullet)}" for bullet in verdict.bullets))
    _closest_fixes(verdict, view)
    _technical_detail(view)
    # a static table: every row shows with no inner scrollbar, and the long Got cells wrap (spec Step 1 mockup)
    st.table(results_summary.asked_got_rows(view), hide_index=True)
    st.caption(results_summary.checks_line(view))
    if view.requirements is not None:
        st.caption("Payload: " + presenters.payload_summary(view.requirements))
        st.caption("Avionics: " + presenters.avionics_summary(view.requirements, view.design_assumptions))
    st.caption(results_summary.run_caption(view, number))


def render_results(view: AgentRunView, outputs_root: Path, db_path: Path) -> None:
    if view.status in (agent_service.STATUS_CLARIFY, agent_service.STATUS_ERROR):
        _show_verdict(results_summary.verdict(view))
        return
    if view.requirements is None:
        st.error(GENERIC_FAILURE)
        return
    st.header(defang(view.requirements.mission_name))
    render_summary(view, results_summary.run_number(st.session_state.get(RUNS_KEY, []), view.run_id))
    design_loop.render_assumptions_used(view)
    for note in view.warnings:
        st.warning(note)
    if view.assumptions:
        with st.expander("Assumptions made while reading the request"):
            st.markdown("\n".join(f"- {inline(a)}" for a in view.assumptions))
    design_loop.render_options(view, db_path)
    design_loop.render_review_panel(view, outputs_root, db_path)
    chat_panel.render_chat(view, db_path)
    tabs = st.tabs([*DESIGN_TABS, *AGENT_TABS])
    if view.sizing is not None:
        _design_tabs(view, *tabs[:len(DESIGN_TABS)])
    _agent_tabs(view, *tabs[len(DESIGN_TABS):])
