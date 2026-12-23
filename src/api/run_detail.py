"""The run JSON for GET /api/runs/{id}: the DesignRecord, presenter rows as display strings, texts, the run's files
and raw arrays for the charts (decision 9).

Every figure shown as text comes from an existing presenter; chart values are copied from the run's records, never
summed or derived. User and LLM text is returned verbatim (every client renders strings as text nodes; only
`report_markdown` goes through a markdown renderer, with raw HTML disabled). Every key added since Phase 1 is
optional for a record written by an older server (the M3 contract), so clients default what is missing.
Kept free of Streamlit.
"""
import logging
from dataclasses import replace
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

from src.agent.design_chat import ChatMessage
from src.api.chat_payload import CHAT_RUN_ACTIVE, chat_info, chat_json
from src.api.options_payload import options_json
from src.api.results_rows import (CRITIC_COLUMNS, avionics_notes, critic_iteration_rows, electrical_tables,
                                  file_size_text, gate_lines, kpi_tiles, mass_item_label, mass_text)
from src.api.run_text import UNREADABLE, RunFileTooLarge, run_text_reader
from src.api.scene_payload import MAX_TRACE_BYTES
from src.api.stage_cards import results_stage_cards
from src.api.suggestions import suggestions
from src.api.tables import pairs, table
from src.ui import electrical_presenters, presenters
from src.ui.agent_service import AgentRunView
from src.ui.cost_presenters import (COST_COLUMN, GROUP_LABELS, SUMMARY_ITEM, cost_detail_rows, cost_footnote,
                                    cost_summary_rows, group_priced_range)
from src.ui.depth_rules import run_depth_of
from src.ui.design_archive import OutsideRunFolderError, design_record
from src.ui.explore_store import read_explored
from src.ui.results_summary import (VERDICT_LABELS, asked_got_rows, assumptions_used_text, checks_line,
                                    closing_fix_texts, critic_note, fixes_note, parts_cost_text, technical_line_texts,
                                    time_on_station_text, verdict, weight_text)
from src.ui.run_lineage import detail_change_text, parent_run_id_of
from src.ui.run_files import downloadable_files, read_report
from src.ui.run_folder import (FINISHED_DESIGN_STATUSES, STATUS_LABELS, STATUS_RUNNING, SUMMARY_OK, OriginRecord,
                               UnsupportedRunError, is_regular_file, read_json)
from src.viewer.build import SITL_REPORT_FILE, VIEWER_FILE, VIEWER_MODEL_FILE, load_trace

logger = logging.getLogger(__name__)


def run_url(run_id: str) -> str:
    return f"/api/runs/{quote(run_id)}"


def _without_stray_report(view: AgentRunView) -> AgentRunView:
    """The view with its report path dropped when the summary names a file outside the run folder."""
    if view.report_path is None or view.out_dir is None:
        return view
    if Path(view.report_path).resolve().parent == Path(view.out_dir).resolve():
        return view
    logger.warning("run %s names a report outside its folder; ignoring it", view.run_id)
    return replace(view, report_path=None)


def _record(view: AgentRunView) -> dict[str, Any]:
    try:
        return design_record(view).model_dump(mode="json")
    except OutsideRunFolderError as exc:  # an artifact path resolves outside it (e.g. through a planted link)
        raise UnsupportedRunError(f"{view.run_id}: {exc}") from exc


def _verdict(view: AgentRunView) -> dict[str, Any]:
    if view.status == SUMMARY_OK:  # a completed pipeline.run has no critic verdict: the history's word, nothing more
        label = STATUS_LABELS[SUMMARY_OK]
        return {"kind": SUMMARY_OK, "label": label, "sentence": label, "bullets": [], "fixes": [],
                "technical": [], "fixes_note": None}
    result = verdict(view)
    return {"kind": result.kind, "label": VERDICT_LABELS[result.kind], "sentence": result.sentence,
            "bullets": list(result.bullets), "fixes": list(closing_fix_texts(view)) if result.fixes else [],
            "technical": technical_line_texts(view), "fixes_note": fixes_note(view)}


def _summary(view: AgentRunView) -> Optional[dict[str, Any]]:
    """The verdict block, only for a run that produced a design (run_folder.FINISHED_DESIGN_STATUSES)."""
    if view.status not in FINISHED_DESIGN_STATUSES:
        return None
    return {"verdict": _verdict(view),
            "weight": weight_text(view), "time_on_station": time_on_station_text(view),
            "parts_cost": parts_cost_text(view), "checks": checks_line(view),
            "asked_got": table(asked_got_rows(view)),
            "kpis": kpi_tiles(view), "gates": gate_lines(view), "assumptions_used": assumptions_used_text(view)}


def _tables(view: AgentRunView) -> dict[str, Optional[dict[str, Any]]]:
    sizing, cost = view.sizing, view.cost
    match = sizing.propulsion_match if sizing is not None else None
    structure = presenters.kit_structure_rows(view.cad, view.fabrication, sizing, view.fabrication_recorded)
    return {
        "sizing": pairs(presenters.sizing_summary(
            sizing, presenters.correction_area_m2(view.sizing_overrides))) if sizing else None,
        "phases": table(presenters.phase_rows(sizing)) if sizing else None,
        "propulsion": table(presenters.propulsion_match_rows(match)) if match else None,
        "bom": table(presenters.bom_rows(view.bom, cost)) if view.bom else None,
        "aero": table(presenters.aero_rows(view.aero)) if view.aero else None,
        "cad": pairs(presenters.cad_rows(view.cad, view.fabrication)) if view.cad else None,
        "gates": table(presenters.gate_rows(view.gates)),
        "fcs": table(presenters.fcs_rows(view.fcs)) if view.fcs else None,
        # gust-flutter Task 16 (additive): the kit's gust loads and flutter estimates, and the SITL gust cases
        "structure": table(structure) if structure is not None else None,
        "gust_flight": table(presenters.gust_case_rows(view.fcs)) if view.fcs and view.fcs.gust_cases else None,
        "cost_summary": table(cost_summary_rows(cost)) if cost else None,
        "cost_detail": table(cost_detail_rows(cost)) if cost else None,
        "critic_iterations": (table(critic_iteration_rows(view.critic_log)) if view.critic_log
                              else {"columns": list(CRITIC_COLUMNS), "rows": []}),
        **electrical_tables(view),
    }


def _texts(view: AgentRunView) -> dict[str, Any]:
    req = view.requirements
    rating = view.sizing.gust_rating_ms if view.sizing else None
    return {
        "experimental_banner": presenters.experimental_banner(view.sizing) if view.sizing else None,
        "kit_summary": presenters.kit_summary(view.cad, view.fabrication) if view.cad else None,
        "cost_footnote": cost_footnote(view.cost) if view.cost else None,
        "payload_summary": presenters.payload_summary(req) if req else None,
        "avionics_summary": presenters.avionics_summary(req, view.design_assumptions) if req else None,
        "non_convergence": view.non_convergence or None,
        # gust-flutter Task 16 (additive): the notes under the structure and gust-flight tables, null without them
        "structure_estimates": (list(presenters.structure_estimates(rating))
                                if view.cad and view.cad.structure_checks else None),
        # says when a gust-rated design flew its own rating (ruling 2026-12-20); the fcs table's gust row says so too
        "gust_characterisation": presenters.gust_flight_note(view.fcs) if view.fcs and view.fcs.gust_cases else None,
        "warnings": list(view.warnings),
        "assumptions": list(view.assumptions),
        "avionics_notes": avionics_notes(view),
        "rc_loss": electrical_presenters.rc_loss_text(view.fcs.rc_loss_script_path if view.fcs else None),
        "cost_warnings": list(view.cost.warnings) if view.cost else [],
        "critic_note": critic_note(view),
    }


def _files(run_id: str, out_dir: Path) -> list[dict[str, Any]]:
    root = out_dir.resolve()
    files: list[dict[str, Any]] = []
    for path in downloadable_files(out_dir):
        relative = path.relative_to(root).as_posix()
        try:
            size = path.stat().st_size
        except OSError:  # removed since it was listed
            continue
        files.append({"path": relative, "name": path.name, "size_bytes": size, "size_text": file_size_text(size),
                      "url": f"{run_url(run_id)}/files/{quote(relative)}"})
    return files


def _flight_trace(out_dir: Path) -> Optional[list[dict[str, float]]]:
    if not is_regular_file(out_dir / SITL_REPORT_FILE):
        return None
    try:
        # never through a link or a FIFO
        return load_trace(out_dir, read_text=run_text_reader(out_dir, MAX_TRACE_BYTES))[0]
    except (RunFileTooLarge, *UNREADABLE):
        logger.warning("run %s: the flight trace cannot be read", out_dir.name, exc_info=True)
        return None


def _sitl_attempts(out_dir: Path) -> Optional[list[Any]]:
    report = read_json(out_dir / SITL_REPORT_FILE)  # absent, linked or unreadable: None (read_json warns)
    if report is None:
        return None
    attempts = report.get("attempts") if isinstance(report, dict) else None
    if not isinstance(attempts, list):
        logger.warning("run %s: %s has no attempts list", out_dir.name, SITL_REPORT_FILE)
        return None
    return attempts


def _mass_item(item: str, mass_kg: float) -> dict[str, Any]:
    return {"item": item, "label": mass_item_label(item), "mass_kg": mass_kg, "mass_text": mass_text(mass_kg)}


def _cost_groups(cost: Any) -> list[dict[str, Any]]:
    """Each group's lines and its summary-table text and priced range (all from the cost presenters)."""
    texts = {row[SUMMARY_ITEM]: row[COST_COLUMN] for row in cost_summary_rows(cost)}
    groups = []
    for group, label in GROUP_LABELS.items():
        lines = [ln for ln in cost.lines if ln.group == group]
        if not lines:
            continue
        low, high = group_priced_range(lines)
        groups.append({"group": group, "label": label, "cost_text": texts[label],
                       "priced_low_usd": low, "priced_high_usd": high,
                       "lines": [{"label": ln.label, "low_usd": ln.cost_low_usd, "high_usd": ln.cost_high_usd}
                                 for ln in lines]})
    return groups


def _charts(view: AgentRunView, out_dir: Path) -> dict[str, Any]:
    sizing, cost = view.sizing, view.cost
    mass_budget = None if sizing is None else [
        *(_mass_item(item, mass) for item, mass in sizing.empty_mass_breakdown.items()),
        _mass_item("payload", sizing.payload_mass_kg), _mass_item("battery", sizing.battery_mass_kg),
        _mass_item("fuel", sizing.fuel_mass_kg)]
    cost_by_group = None if cost is None else _cost_groups(cost)
    return {"flight_trace": _flight_trace(out_dir), "sitl_attempts": _sitl_attempts(out_dir),
            "mass_budget": mass_budget, "mtow_kg": None if sizing is None else sizing.mtow_kg,
            "cost_by_group": cost_by_group}


def _lineage(view: AgentRunView, origin: Optional[OriginRecord],
             parent: Optional[AgentRunView]) -> Optional[dict[str, Any]]:
    """Where the run came from, in words, and the parent's id; None for a fresh run."""
    text = detail_change_text(view, origin, parent)
    return None if text is None else {"text": text, "parent_run_id": parent_run_id_of(view, origin)}


def run_detail(view: AgentRunView, origin: Optional[OriginRecord], chat: tuple[ChatMessage, ...],
               parent: Optional[AgentRunView] = None) -> dict[str, Any]:
    """The run JSON for a view rebuilt by `run_folder.load_run_view`; `parent` is the run it was derived from, when
    that is at hand. Raises UnsupportedRunError when the record cannot be built (an artifact path resolving outside
    the run folder)."""
    if view.run_id is None or view.out_dir is None:
        raise UnsupportedRunError("this view has no run folder")
    view = _without_stray_report(view)
    out_dir, run_id = Path(view.out_dir), view.run_id
    viewer_url = f"{run_url(run_id)}/viewer" if is_regular_file(out_dir / VIEWER_FILE) else None
    scene_url = f"{run_url(run_id)}/scene" if is_regular_file(out_dir / VIEWER_MODEL_FILE) else None
    explored = read_explored(out_dir)
    options = options_json(view, explored)
    return {
        "run_id": run_id, "status": view.status, "message": view.message or None,
        "depth": run_depth_of(view), "origin": origin.model_dump(mode="json") if origin else None,
        "chat": chat_json(chat, view), "chat_info": chat_info(view),
        "options": options, "suggestions": suggestions(view, options, explored),
        "lineage": _lineage(view, origin, parent), "record": _record(view), "summary": _summary(view),
        "tables": _tables(view), "texts": _texts(view),
        "report_markdown": read_report(out_dir, view.report_path), "files": _files(run_id, out_dir),
        "viewer_url": viewer_url, "viewer_download_url": None if viewer_url is None else f"{viewer_url}?download=true",
        "archive_url": f"{run_url(run_id)}/archive", "scene_url": scene_url,
        "charts": _charts(view, out_dir), "stages": [card.to_json() for card in results_stage_cards(out_dir)],
    }


def running_placeholder(run_id: str) -> dict[str, Any]:
    """The run JSON of the active run before its requirements.json exists: every key, nothing loaded yet."""
    return {"run_id": run_id, "status": STATUS_RUNNING, "message": None, "depth": None, "origin": None, "chat": [],
            "chat_info": {"opening": None, "closed_reason": CHAT_RUN_ACTIVE}, "options": None, "suggestions": [],
            "lineage": None, "record": None, "summary": None, "tables": None, "texts": None, "report_markdown": None,
            "files": [], "viewer_url": None, "viewer_download_url": None, "archive_url": None, "scene_url": None,
            "charts": None, "stages": []}
