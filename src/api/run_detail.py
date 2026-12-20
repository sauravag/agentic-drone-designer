"""The run JSON for GET /api/runs/{id}: the DesignRecord, presenter rows as display strings, texts, the run's files
and raw arrays for the charts (decision 9).

Every figure shown as text comes from an existing presenter; chart values are copied from the run's records, never
summed or derived. User and LLM text is returned verbatim (every client renders strings as text nodes; only
`report_markdown` goes through a markdown renderer, with raw HTML disabled). Kept free of Streamlit.
"""
import logging
from dataclasses import replace
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

from src.api.tables import pairs, table
from src.ui import presenters
from src.ui.agent_service import AgentRunView
from src.ui.cost_presenters import GROUP_LABELS, cost_detail_rows, cost_footnote, cost_summary_rows
from src.ui.depth_rules import run_depth_of
from src.ui.design_archive import OutsideRunFolderError, design_record
from src.ui.results_summary import (VERDICT_LABELS, asked_got_rows, checks_line, closing_fix_texts, parts_cost_text,
                                    time_on_station_text, verdict, weight_text)
from src.ui.run_files import downloadable_files, read_report
from src.ui.run_folder import (FINISHED_DESIGN_STATUSES, STATUS_LABELS, STATUS_RUNNING, SUMMARY_OK, OriginRecord,
                               UnsupportedRunError, is_regular_file, read_json)
from src.viewer.build import SITL_REPORT_FILE, VIEWER_FILE, ViewerError, load_trace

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
        return {"kind": SUMMARY_OK, "label": label, "sentence": label, "bullets": [], "fixes": []}
    result = verdict(view)
    return {"kind": result.kind, "label": VERDICT_LABELS[result.kind], "sentence": result.sentence,
            "bullets": list(result.bullets), "fixes": list(closing_fix_texts(view)) if result.fixes else []}


def _summary(view: AgentRunView) -> Optional[dict[str, Any]]:
    """The verdict block, only for a run that produced a design (run_folder.FINISHED_DESIGN_STATUSES)."""
    if view.status not in FINISHED_DESIGN_STATUSES:
        return None
    return {"verdict": _verdict(view),
            "weight": weight_text(view), "time_on_station": time_on_station_text(view),
            "parts_cost": parts_cost_text(view), "checks": checks_line(view),
            "asked_got": table(asked_got_rows(view))}


def _tables(view: AgentRunView) -> dict[str, Optional[dict[str, Any]]]:
    sizing, cost = view.sizing, view.cost
    match = sizing.propulsion_match if sizing is not None else None
    structure = presenters.kit_structure_rows(view.cad, view.fabrication, sizing, view.fabrication_recorded)
    return {
        "sizing": pairs(presenters.sizing_summary(sizing)) if sizing else None,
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
        files.append({"path": relative, "name": path.name, "size_bytes": size,
                      "url": f"{run_url(run_id)}/files/{quote(relative)}"})
    return files


def _flight_trace(out_dir: Path) -> Optional[list[dict[str, float]]]:
    if not is_regular_file(out_dir / SITL_REPORT_FILE):
        return None
    try:
        return load_trace(out_dir)[0]
    except ViewerError:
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


def _charts(view: AgentRunView, out_dir: Path) -> dict[str, Any]:
    sizing, cost = view.sizing, view.cost
    mass_budget = None if sizing is None else [
        *({"item": item, "mass_kg": mass} for item, mass in sizing.empty_mass_breakdown.items()),
        {"item": "payload", "mass_kg": sizing.payload_mass_kg}, {"item": "battery", "mass_kg": sizing.battery_mass_kg},
        {"item": "fuel", "mass_kg": sizing.fuel_mass_kg}]
    cost_by_group = None if cost is None else [
        {"group": group, "label": label,
         "lines": [{"label": ln.label, "low_usd": ln.cost_low_usd, "high_usd": ln.cost_high_usd}
                   for ln in cost.lines if ln.group == group]}
        for group, label in GROUP_LABELS.items() if any(ln.group == group for ln in cost.lines)]
    return {"flight_trace": _flight_trace(out_dir), "sitl_attempts": _sitl_attempts(out_dir),
            "mass_budget": mass_budget, "mtow_kg": None if sizing is None else sizing.mtow_kg,
            "cost_by_group": cost_by_group}


def _chat(chat: tuple[dict[str, Any], ...]) -> list[dict[str, str]]:
    """Role and text of each saved message (the full records stay on disk for Phase 5)."""
    return [{"role": message["role"], "text": message["text"]} for message in chat
            if isinstance(message.get("role"), str) and isinstance(message.get("text"), str)]


def run_detail(view: AgentRunView, origin: Optional[OriginRecord],
               chat: tuple[dict[str, Any], ...]) -> dict[str, Any]:
    """The run JSON for a view rebuilt by `run_folder.load_run_view`. Raises UnsupportedRunError when the record
    cannot be built (an artifact path resolving outside the run folder)."""
    if view.run_id is None or view.out_dir is None:
        raise UnsupportedRunError("this view has no run folder")
    view = _without_stray_report(view)
    out_dir, run_id = Path(view.out_dir), view.run_id
    return {
        "run_id": run_id, "status": view.status, "message": view.message or None,
        "depth": run_depth_of(view), "origin": origin.model_dump(mode="json") if origin else None,
        "chat": _chat(chat), "record": _record(view), "summary": _summary(view),
        "tables": _tables(view), "texts": _texts(view),
        "report_markdown": read_report(out_dir, view.report_path), "files": _files(run_id, out_dir),
        "viewer_url": f"{run_url(run_id)}/viewer" if is_regular_file(out_dir / VIEWER_FILE) else None,
        "charts": _charts(view, out_dir),
    }


def running_placeholder(run_id: str) -> dict[str, Any]:
    """The run JSON of the active run before its requirements.json exists: every key, nothing loaded yet."""
    return {"run_id": run_id, "status": STATUS_RUNNING, "message": None, "depth": None, "origin": None, "chat": [],
            "record": None, "summary": None, "tables": None, "texts": None, "report_markdown": None, "files": [],
            "viewer_url": None, "charts": None}
