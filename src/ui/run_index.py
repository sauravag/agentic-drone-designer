"""The history listing: one row per run folder, newest first, built from `requirements.json` and `run_summary.json`
only (nothing else in a folder is opened).

Kept free of Streamlit. Folder names come from the disk, never from the browser; the page number does, so it is
checked here as well as at the route. A folder that cannot be read or is not an operational design is skipped with a
warning, so one corrupt run never hides the others.
"""
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final, Optional

from pydantic import ValidationError

from src import pipeline
from src.agent.report import inline
from src.schemas.fpv_requirements import FpvRequirements, load_requirements
from src.ui.depth_rules import RunDepth, depth_of_stages
from src.ui.results_summary import VERDICT_LABELS
from src.ui.run_folder import (REQUIREMENTS_FILE, STATUS_INTERRUPTED, STATUS_RUNNING, SUMMARY_FILE, read_json,
                               run_dir_for)

logger = logging.getLogger(__name__)

RUNS_PAGE_SIZE: Final[int] = 50
STATUS_LABELS: Final[dict[str, str]] = {
    "converged": VERDICT_LABELS["works"], "converged_sitl_failed": VERDICT_LABELS["flight_test_failed"],
    "not_converged": VERDICT_LABELS["does_not_close"], "failed": VERDICT_LABELS["error"],
    STATUS_INTERRUPTED: "Interrupted", STATUS_RUNNING: "Running"}
_STAMP_FORMAT: Final[str] = "%Y%m%dT%H%M%SZ"
_STAMP_LENGTH: Final[int] = len("20261214T115305Z")
_SIBLING_SUFFIXES: Final[tuple[str, ...]] = (pipeline.FIRST_CAD_SUFFIX, pipeline.DISCARDED_CAD_SUFFIX)


@dataclass(frozen=True)
class RunListItem:
    run_id: str
    mission_name: str
    created_utc: Optional[str]
    status: str
    status_label: str
    depth: Optional[RunDepth]
    iterations: Optional[int]
    parent_run_id: Optional[str]
    change_label: Optional[str]

    def to_json(self) -> dict[str, Any]:
        return {"run_id": self.run_id, "mission_name": self.mission_name, "created_utc": self.created_utc,
                "status": self.status, "status_label": self.status_label, "depth": self.depth,
                "iterations": self.iterations, "parent_run_id": self.parent_run_id,
                "change_label": self.change_label}


@dataclass(frozen=True)
class RunPage:
    items: tuple[RunListItem, ...]
    page: int
    page_size: int
    total: int
    has_more: bool


def _created_utc(run_id: str) -> Optional[str]:
    try:
        stamp = datetime.strptime(run_id[:_STAMP_LENGTH], _STAMP_FORMAT)
    except ValueError:
        return None
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")


def _mission_name(run_dir: Path) -> Optional[str]:
    """The inlined mission name, or None when the folder is not a readable operational design."""
    data = read_json(run_dir / REQUIREMENTS_FILE)
    if not isinstance(data, dict):
        return None
    try:
        record = load_requirements(data)
    except (ValidationError, ValueError):
        logger.warning("%s in %s does not validate; skipping the run", REQUIREMENTS_FILE, run_dir)
        return None
    return None if isinstance(record, FpvRequirements) else inline(record.mission_name)


def _text(value: Any) -> Optional[str]:
    return inline(value) if isinstance(value, str) and value.strip() else None


def _item(run_dir: Path, active_run_id: Optional[str]) -> Optional[RunListItem]:
    name = _mission_name(run_dir)
    if name is None:
        return None
    raw = read_json(run_dir / SUMMARY_FILE)
    if raw is not None and not isinstance(raw, dict):
        logger.warning("%s in %s is not an object; skipping the run", SUMMARY_FILE, run_dir)
        return None
    run_id = run_dir.name
    if raw is None:
        if (run_dir / SUMMARY_FILE).exists():  # present but unreadable (read_json logged it)
            return None
        status = STATUS_RUNNING if run_id == active_run_id else STATUS_INTERRUPTED
    else:
        status = raw.get("status") if isinstance(raw.get("status"), str) else STATUS_INTERRUPTED
    summary: dict[str, Any] = raw or {}
    stages, lineage = summary.get("run_stages"), summary.get("lineage")
    lineage = lineage if isinstance(lineage, dict) else {}
    change_set = lineage.get("change_set")
    iterations = summary.get("iterations")
    return RunListItem(
        run_id=run_id, mission_name=name, created_utc=_created_utc(run_id), status=status,
        status_label=STATUS_LABELS.get(status, status),
        depth=depth_of_stages({k: bool(stages.get(k, False)) for k in ("aero_cad", "sitl")})
        if isinstance(stages, dict) else None,
        iterations=iterations if isinstance(iterations, int) and not isinstance(iterations, bool) else None,
        parent_run_id=_text(lineage.get("parent_run_id")),
        change_label=_text(change_set.get("label")) if isinstance(change_set, dict) else None)


def _candidate_ids(outputs_root: Path) -> list[str]:
    """Run folders that hold requirements.json, newest first (the UTC stamp prefix sorts by time)."""
    try:
        names = [entry.name for entry in os.scandir(outputs_root) if entry.is_dir(follow_symlinks=False)]
    except OSError:
        return []
    ids = [n for n in names if not n.endswith(_SIBLING_SUFFIXES) and run_dir_for(outputs_root, n) is not None
           and (outputs_root / n / REQUIREMENTS_FILE).is_file()]
    return sorted(ids, reverse=True)


def list_runs(outputs_root: Path, page: int = 1, page_size: int = RUNS_PAGE_SIZE,
              active_run_id: Optional[str] = None) -> RunPage:
    """One page (1-based) of the history. `total` counts the readable runs; a page past the end has no items."""
    if page < 1 or page_size < 1:
        raise ValueError("page and page_size start at 1")
    items = [item for run_id in _candidate_ids(outputs_root)
             if (item := _item(outputs_root / run_id, active_run_id)) is not None]
    start = (page - 1) * page_size
    return RunPage(items=tuple(items[start:start + page_size]), page=page, page_size=page_size, total=len(items),
                   has_more=start + page_size < len(items))
