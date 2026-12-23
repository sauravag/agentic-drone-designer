"""The history listing: one row per run folder, newest first, built from `requirements.json`, `run_summary.json` and
`origin.json` (one small file per row, for where the run came from); nothing else in a folder is opened (an old run's
build sheet is only looked for).

Kept free of Streamlit. Folder names come from the disk, never from the browser; the page number does, so it is
checked here as well as at the route. A folder that cannot be read or is not an operational design is skipped with a
warning, so one corrupt run never hides the others.
"""
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final, Optional

from pydantic import ValidationError

from src import pipeline
from src.schemas.fpv_requirements import FpvRequirements, load_requirements
from src.schemas.kit_files import BUILD_SHEET_FILE, KIT_SUBDIR
from src.schemas.kit_readiness import KIT_NOT_READY_KEY
from src.ui.depth_rules import RunDepth, depth_of_stages
from src.ui.results_summary import VERDICT_LABELS
from src.ui.run_folder import (REQUIREMENTS_FILE, STATUS_INTERRUPTED, STATUS_LABELS, STATUS_RUNNING, SUMMARY_FILE,
                               is_regular_file, read_json, read_origin, run_dir_for, run_stages_of,
                               stored_run_message, summary_status, warn_once)
from src.ui.run_lineage import listing_change_text

RUNS_PAGE_SIZE: Final[int] = 50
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
    change_text: Optional[str]
    message: Optional[str] = None  # the run JSON's message (a failed run's fixed sentence), so a reopened row says it

    def to_json(self) -> dict[str, Any]:
        return {"run_id": self.run_id, "mission_name": self.mission_name, "created_utc": self.created_utc,
                "status": self.status, "status_label": self.status_label, "depth": self.depth,
                "iterations": self.iterations, "parent_run_id": self.parent_run_id,
                "change_label": self.change_label, "change_text": self.change_text, "message": self.message}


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
    """The mission name (verbatim), or None when the folder is not a readable operational design."""
    data = read_json(run_dir / REQUIREMENTS_FILE)
    if not isinstance(data, dict):
        return None
    try:
        record = load_requirements(data)
    except (ValidationError, ValueError):
        warn_once(run_dir / REQUIREMENTS_FILE, "%s in %s does not validate; skipping the run", REQUIREMENTS_FILE,
                  run_dir.name)
        return None
    return None if isinstance(record, FpvRequirements) else record.mission_name


def _text(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value.strip() else None


def _is_kit_blocked(run_dir: Path, summary: dict[str, Any]) -> bool:
    """Whether the run's kit must not be built as drawn. A summary written before that check has no mark: a run with a
    build sheet then has a kit that nobody checked, which the opened run says too (`kit_readiness`)."""
    if KIT_NOT_READY_KEY in summary:
        return summary[KIT_NOT_READY_KEY] is True
    return is_regular_file(run_dir / KIT_SUBDIR / BUILD_SHEET_FILE)


def _status_label(status: str, run_dir: Path, summary: dict[str, Any]) -> str:
    """The status in words; a converged run whose kit must not be built as drawn does not read as working."""
    if STATUS_LABELS[status] == VERDICT_LABELS["works"] and _is_kit_blocked(run_dir, summary):
        return VERDICT_LABELS["kit_not_ready"]
    return STATUS_LABELS[status]


def _item(run_dir: Path, active_run_id: Optional[str]) -> Optional[RunListItem]:
    name = _mission_name(run_dir)
    if name is None:
        return None
    raw = read_json(run_dir / SUMMARY_FILE)
    if raw is not None and not isinstance(raw, dict):
        warn_once(run_dir / SUMMARY_FILE, "%s in %s is not an object; skipping the run", SUMMARY_FILE, run_dir.name)
        return None
    run_id = run_dir.name
    if raw is None:
        if os.path.lexists(run_dir / SUMMARY_FILE):  # present but unreadable or not a regular file (logged once)
            return None
        status = STATUS_RUNNING if run_id == active_run_id else STATUS_INTERRUPTED
    else:
        status = summary_status(raw)
    summary: dict[str, Any] = raw or {}
    lineage = summary.get("lineage")
    lineage = lineage if isinstance(lineage, dict) else {}
    change_set = lineage.get("change_set")
    iterations = summary.get("iterations")
    lineage_parent = _text(lineage.get("parent_run_id"))
    # one source for the parent and the wording: the summary's lineage when it names a parent, else origin.json
    origin = None if lineage_parent else read_origin(run_dir)
    return RunListItem(
        run_id=run_id, mission_name=name, created_utc=_created_utc(run_id), status=status,
        status_label=_status_label(status, run_dir, summary),
        depth=depth_of_stages(run_stages_of(summary)),
        iterations=iterations if isinstance(iterations, int) and not isinstance(iterations, bool) else None,
        parent_run_id=lineage_parent or (origin.parent_run_id if origin else None),
        change_label=_text(change_set.get("label")) if isinstance(change_set, dict) else None,
        change_text=listing_change_text(lineage or None, origin), message=stored_run_message(status))


def _candidate_ids(outputs_root: Path) -> list[str]:
    """Run folders that hold requirements.json, newest first (the UTC stamp prefix sorts by time)."""
    try:
        names = [entry.name for entry in os.scandir(outputs_root) if entry.is_dir(follow_symlinks=False)]
    except OSError:
        return []
    ids = [n for n in names if not n.endswith(_SIBLING_SUFFIXES) and run_dir_for(outputs_root, n) is not None
           and is_regular_file(outputs_root / n / REQUIREMENTS_FILE)]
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
