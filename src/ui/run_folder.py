"""Rebuilds an AgentRunView from a run folder, so a reopened run behaves exactly like the live one (chat, explore,
re-run), and reads and writes the small per-run files the web UI adds (origin.json, design_chat.json).

Kept free of Streamlit. Run ids come from the browser, so `run_dir_for` is the only way a caller turns one into a
folder: it accepts nothing but a real run folder directly under the outputs root.

A folder is read tolerantly: a stage file that is missing or does not parse leaves that field at its default and
logs a warning, because old folders predate some files. Only `requirements.json` is required.
"""

import json
import logging
import math
import os
import re
import stat
import threading
from pathlib import Path
from typing import Any, Final, Literal, Mapping, Optional, TypeVar

from pydantic import BaseModel, ConfigDict, ValidationError

from src.agent.critic_text import gates_with_flight_gust
from src.fs_atomic import write_text_atomic
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.fpv_requirements import FpvRequirements, load_requirements
from src.schemas.requirements import OperationalRequirements
from src.schemas.retired_payloads import LIDAR_REMOVED_NOTE, bom_names_retired, requirements_name_retired
from src.schemas.state import AeroStabilityOutput, CADArtifacts, FCSArtifacts, RunLineage, SizingOutput
from src.ui.agent_service import STATUS_ERROR, AgentRunView
from src.ui.option_guard import OPTIONS_MAX_BYTES, usable_options
from src.ui.option_text import CLOSURE_MODE
from src.ui.results_summary import VERDICT_LABELS

logger = logging.getLogger(__name__)

CHAT_FILE: Final[str] = "design_chat.json"
ORIGIN_FILE: Final[str] = "origin.json"
SUMMARY_FILE: Final[str] = "run_summary.json"
REQUIREMENTS_FILE: Final[str] = "requirements.json"
OPTIONS_FILE: Final[str] = "options.json"
# `pipeline.new_run_id` plus `create_run_dir`'s `-n`; never a `.first-cad` / `.discarded-cad` sibling.
RUN_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[a-z0-9]+(?:-[a-z0-9]+)*$")
STATUS_INTERRUPTED: Final[str] = "interrupted"
STATUS_RUNNING: Final[str] = "running"
FAILED_RUN_MESSAGE: Final[str] = "This run stopped with an internal error; details are in the server log."
SUMMARY_FAILED: Final[str] = "failed"
SUMMARY_OK: Final[str] = "ok"  # a completed pipeline.run (the non-agent path)
# Every status nodes.run_status and pipeline._summary write.
KNOWN_SUMMARY_STATUSES: Final[frozenset[str]] = frozenset(
    {"converged", "converged_sitl_failed", "not_converged", SUMMARY_FAILED, SUMMARY_OK})
# The one status vocabulary of a run, shared by the history list and the run JSON: the view's words (a summary's
# "failed" reads as STATUS_ERROR), with the label each shows.
STATUS_LABELS: Final[dict[str, str]] = {
    "converged": VERDICT_LABELS["works"], "converged_sitl_failed": VERDICT_LABELS["flight_test_failed"],
    "not_converged": VERDICT_LABELS["does_not_close"], STATUS_ERROR: VERDICT_LABELS["error"],
    SUMMARY_OK: "Completed", STATUS_INTERRUPTED: "Interrupted", STATUS_RUNNING: "Running"}
# The powertrains a drag correction can pin ("auto" itself is never pinned).
PINNABLE_POWERTRAINS: Final[frozenset[str]] = frozenset({"electric", "series_hybrid"})
FINISHED_DESIGN_STATUSES: Final[frozenset[str]] = frozenset(
    {"converged", "converged_sitl_failed", "not_converged", SUMMARY_OK})  # a design came out: the run has a summary

_Model = TypeVar("_Model", bound=BaseModel)


class OriginRecord(BaseModel):
    """How a run was started, for the history table (what the old session key `run_origins` held)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["form", "description", "rerun"]
    parent_run_id: Optional[str] = None


class UnsupportedRunError(ValueError):
    """The folder has no readable requirements.json, or holds an FPV record (not an operational design)."""


# ------------------------------------------------------------- run ids and paths ---
def run_dir_for(outputs_root: Path, run_id: str) -> Optional[Path]:
    """The run's folder, or None unless `run_id` is a well-formed id naming a real directory (not a symlink)
    whose resolved parent is the outputs root."""
    if not RUN_ID_PATTERN.fullmatch(run_id):
        return None
    candidate = outputs_root / run_id
    if candidate.is_symlink() or not candidate.is_dir():
        return None
    if candidate.resolve().parent != outputs_root.resolve():
        return None
    return candidate


def rebase_artifact_path(value: str, run_dir: Path) -> Optional[str]:
    """Point a path stored in a run's JSON into `run_dir` (the folder may have moved, e.g. out of Docker's /app).
    None when a relative value would resolve outside the folder."""
    path = Path(value)
    if not path.is_absolute():
        return _inside(run_dir / value, run_dir)
    parts = path.parts
    if run_dir.name in parts:
        last = len(parts) - 1 - parts[::-1].index(run_dir.name)
        return _inside(run_dir.joinpath(*parts[last + 1:]), run_dir)
    return _inside(run_dir / path.name, run_dir)


def _inside(candidate: Path, run_dir: Path) -> Optional[str]:
    """`candidate` as text when its normalised form stays under `run_dir` (the text itself is kept as joined)."""
    root, normal = Path(os.path.normpath(run_dir)), Path(os.path.normpath(candidate))
    return str(candidate) if normal == root or root in normal.parents else None


# ------------------------------------------------------------- tolerant file reading ---
def is_regular_file(path: Path) -> bool:
    """A plain file that is not a symlink (a link or FIFO planted in a run folder is never opened)."""
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except OSError:
        return False


ORIGIN_MAX_BYTES: Final[int] = 4096  # origin.json holds a kind and a run id; anything bigger is not ours
_warned: set[tuple[str, int, str]] = set()  # (path, mtime_ns, kind) of the files already warned about
_warned_lock = threading.Lock()


def warn_once(path: Path, message: str, *args: object, exc_info: bool = False, kind: str = "") -> None:
    """Log a warning about `path`, once per file version and `kind` (so one warning cannot hide another about the
    same file): a listing re-reads every folder on each request, and a corrupt folder must not fill the log."""
    try:
        key = (str(path), path.lstat().st_mtime_ns, kind)
    except OSError:
        key = (str(path), 0, kind)
    with _warned_lock:
        if key in _warned:
            return
        _warned.add(key)
    logger.warning(message, *args, exc_info=exc_info)


def read_json(path: Path, max_bytes: Optional[int] = None) -> Optional[Any]:
    """The parsed file, or None when it is absent. A symlink, FIFO, unreadable file or one over `max_bytes` (when
    given; checked before reading) is logged (once) and also reads as None; nothing but a regular file is opened."""
    if not os.path.lexists(path):
        return None
    if not is_regular_file(path):
        warn_once(path, "%s is not a regular file; ignoring it", path)
        return None
    try:
        if max_bytes is not None and path.stat().st_size > max_bytes:
            warn_once(path, "%s is over %d bytes; ignoring it", path, max_bytes, kind="size")
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):  # RecursionError: brackets nested thousands deep
        warn_once(path, "could not read %s", path, exc_info=True)
        return None


def _strings(data: Any) -> tuple[str, ...]:
    return tuple(str(item) for item in data) if isinstance(data, list) else ()


def _dicts(data: Any) -> tuple[dict[str, Any], ...]:
    return tuple(item for item in data if isinstance(item, dict)) if isinstance(data, list) else ()


CAD_PATH_FIELDS: Final[tuple[str, ...]] = ("oml_vsp3_path", "oml_step_path", "assembly_step_path",
                                           "viewer_model_path", "kit_dir", "build_sheet_path", "connections_path")
FCS_PATH_FIELDS: Final[tuple[str, ...]] = ("param_path", "sitl_report_path", "rc_loss_script_path")


def _rebased_record(data: dict[str, Any], run_dir: Path, model: type[_Model],
                    fields: tuple[str, ...]) -> Optional[dict[str, Any]]:
    """`data` with its path fields rebased into `run_dir`. A set field that would leave the folder becomes None when
    the schema allows it; when it is required the whole record is rejected (None), never half-valid."""
    updates: dict[str, Any] = {}
    for name in fields:
        value = data.get(name)
        if not isinstance(value, str) or not value:
            continue
        rebased = rebase_artifact_path(value, run_dir)
        if rebased is None and model.model_fields[name].is_required():
            logger.warning("%s in %s points outside the run folder; dropping the block", name, run_dir)
            return None
        updates[name] = rebased
    return data | updates


def load_stage(run_dir: Path, name: str, model: type[_Model], path_fields: tuple[str, ...] = ()) -> Optional[_Model]:
    """The stage file validated as `model` (through normal validation, after rebasing its path fields)."""
    data = read_json(run_dir / name)
    if data is None:
        return None
    if path_fields and isinstance(data, dict):
        data = _rebased_record(data, run_dir, model, path_fields)
        if data is None:
            return None
    try:
        return model.model_validate(data)
    except ValidationError:
        logger.warning("%s in %s does not validate; ignoring it", name, run_dir, exc_info=True)
        return None


def readable_options(path: Path, raw: list[Any]) -> tuple[dict[str, Any], ...]:
    """The usable options of the list read from `path`; what is left out is logged once per file version."""
    options, problem = usable_options(raw)
    if problem:
        warn_once(path, "%s holds options that cannot be used; skipping %s", path, problem, kind="options")
    return options


# ------------------------------------------------------------- the run view ---
def _closure_options(run_dir: Path) -> tuple[dict[str, Any], ...]:
    """The options the explorer saved with the run, so its record, zip, chat, verdict and cards all use the same."""
    raw = read_json(run_dir / OPTIONS_FILE, OPTIONS_MAX_BYTES)
    return readable_options(run_dir / OPTIONS_FILE, raw) if isinstance(raw, list) else ()


def _explorer_mode(facts: Mapping[str, Any], status: str, options: tuple[dict[str, Any], ...]) -> str:
    """The mode the summary recorded ("none" included, which always wins). A summary written before the field existed
    has no such key; options.json was only ever written by the closure explorer (git history: no other mode saved it),
    so a run that did not converge and has usable options in it is "closure". Without that, a reopened run would hide
    the closing options its report lists."""
    if "explorer_mode" not in facts and status == "not_converged" and options:
        return CLOSURE_MODE
    return _optional_text(facts.get("explorer_mode")) or "none"


def _requirements(run_dir: Path) -> OperationalRequirements:
    data = read_json(run_dir / REQUIREMENTS_FILE)
    if not isinstance(data, dict):
        raise UnsupportedRunError(f"{run_dir.name} has no readable {REQUIREMENTS_FILE}")
    try:
        record = load_requirements(data)
    except (ValidationError, ValueError) as exc:
        raise UnsupportedRunError(f"{run_dir.name}: {REQUIREMENTS_FILE} does not validate") from exc
    if isinstance(record, FpvRequirements):
        raise UnsupportedRunError(f"{run_dir.name} is an FPV design, which the web UI does not open")
    return record


def _retired_payload_notes(run_dir: Path) -> tuple[str, ...]:
    """The plain note when the saved requirements or parts list name the removed LiDAR (retired_payloads): the
    record loads, read as an unstated Custom payload, and the reopened run says why."""
    requirements = read_json(run_dir / REQUIREMENTS_FILE)
    named: bool = ((isinstance(requirements, dict) and requirements_name_retired(requirements))
                   or bom_names_retired(read_json(run_dir / "bom.json")))
    return (LIDAR_REMOVED_NOTE,) if named else ()


def _last_gates(run_dir: Path) -> tuple[tuple[dict[str, Any], ...], tuple[dict[str, Any], ...]]:
    """(critic_log, gates): the log entries and the last entry's gate results."""
    log = _dicts(read_json(run_dir / "critic_log.json"))
    return log, (_dicts(log[-1].get("gates")) if log else ())


def _lineage(summary: Mapping[str, Any]) -> Optional[RunLineage]:
    raw = summary.get("lineage")
    if raw is None:
        return None
    try:
        return RunLineage.model_validate(raw)
    except ValidationError:
        logger.warning("the summary's lineage does not validate; ignoring it", exc_info=True)
        return None


def run_stages_of(summary: Mapping[str, Any]) -> Optional[dict[str, bool]]:
    """The stages the run executed: the agent's `run_stages` stamp, else the flat `aero_cad` / `sitl` flags that
    `pipeline._summary` writes for a non-agent run; None when the summary has neither."""
    raw = summary.get("run_stages")
    if not isinstance(raw, dict):
        flat = {key: summary.get(key) for key in ("aero_cad", "sitl")}
        raw = flat if all(isinstance(value, bool) for value in flat.values()) else None
    if raw is None:
        return None
    return {key: bool(raw.get(key, False)) for key in ("aero_cad", "sitl")}


def _optional_text(value: Any) -> Optional[str]:
    return value if isinstance(value, str) else None


def _count(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _overrides(summary: Mapping[str, Any]) -> dict[str, float]:
    raw = summary.get("final_overrides")
    if not isinstance(raw, dict):
        return {}
    numbers = {str(name): _finite(value) for name, value in raw.items()}
    dropped = [name for name, value in numbers.items() if value is None]
    if dropped:
        logger.warning("the summary's final_overrides hold no usable number for %r; ignoring them", dropped)
    return {name: value for name, value in numbers.items() if value is not None}


def _finite(value: Any) -> Optional[float]:
    """The number, or None: JSON can hold an integer too large for a float, and 1e999 reads as infinity."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        return float(value) if math.isfinite(value) else None
    except OverflowError:
        return None


def _pinned_powertrain(summary: Mapping[str, Any]) -> Optional[str]:
    """The powertrain the run's drag correction pinned; None when unset or not a real powertrain (the value re-sizes
    the design in explore and re-runs, so an unknown word is dropped rather than trusted)."""
    raw = summary.get("propulsion_pinned")
    if raw is None:
        return None
    if not isinstance(raw, str) or raw not in PINNABLE_POWERTRAINS:
        logger.warning("the summary's propulsion_pinned %r is not a powertrain; ignoring it", raw)
        return None
    return raw


def summary_status(summary: Optional[Mapping[str, Any]]) -> str:
    """The run's status (a STATUS_LABELS key) from the summary the pipeline wrote: "failed" reads as STATUS_ERROR;
    anything unknown (absent, empty, hostile text, a non-string) reads as STATUS_INTERRUPTED, so only known words
    ever reach a caller."""
    status = None if summary is None else summary.get("status")
    if not isinstance(status, str) or status not in KNOWN_SUMMARY_STATUSES:
        return STATUS_INTERRUPTED
    return STATUS_ERROR if status == SUMMARY_FAILED else status


def stored_run_message(status: str) -> Optional[str]:
    """The message a run read back from its folder carries: the fixed failure sentence for an error, else None
    (the run JSON and the history row say the same)."""
    return FAILED_RUN_MESSAGE if status == STATUS_ERROR else None


def load_run_view(run_dir: Path) -> AgentRunView:
    """The view the live run produced, rebuilt from the folder. Raises UnsupportedRunError for a folder without
    readable operational requirements. No run_summary.json means the run never finished (STATUS_INTERRUPTED)."""
    requirements = _requirements(run_dir)
    raw_summary = read_json(run_dir / SUMMARY_FILE)
    summary: Optional[Mapping[str, Any]] = raw_summary if isinstance(raw_summary, dict) else None
    status = summary_status(summary)
    facts: Mapping[str, Any] = summary or {}
    log, gates = _last_gates(run_dir)
    fcs = load_stage(run_dir, "fcs.json", FCSArtifacts, FCS_PATH_FIELDS)
    assumptions = load_stage(run_dir, "assumptions.json", DesignAssumptions)
    fabrication = load_stage(run_dir, "fabrication.json", FabricationSettings)
    report_name = _optional_text(facts.get("report"))
    options = _closure_options(run_dir)
    return AgentRunView(
        status=status, message=stored_run_message(status),
        run_id=run_dir.name, out_dir=run_dir, requirements=requirements,
        sizing=load_stage(run_dir, "sizing.json", SizingOutput),
        bom=load_stage(run_dir, "bom.json", SelectedBOM),
        aero=load_stage(run_dir, "aero.json", AeroStabilityOutput),
        cad=load_stage(run_dir, "cad.json", CADArtifacts, CAD_PATH_FIELDS),
        fcs=fcs,
        iterations=_count(facts.get("iterations")), warnings=_strings(facts.get("warnings")),
        assumptions=(*_retired_payload_notes(run_dir), *_strings(facts.get("assumption_notes"))),
        gates=gates_with_flight_gust(gates, fcs), critic_log=log,  # a passing gust run's row too (Task 16)
        report_path=run_dir / report_name if report_name else None, used_llm=bool(facts.get("used_llm", False)),
        design_assumptions=assumptions or DEFAULT_ASSUMPTIONS, assumptions_recorded=assumptions is not None,
        fabrication=fabrication or DEFAULT_FABRICATION, fabrication_recorded=fabrication is not None,
        explorer_mode=_explorer_mode(facts, status, options),
        options=options,
        options_explanation=_optional_text(facts.get("options_explanation")),
        explorer_note=_optional_text(facts.get("explorer_note")), lineage=_lineage(facts),
        cost=load_stage(run_dir, "cost.json", CostEstimate), sizing_overrides=_overrides(facts),
        propulsion_pinned=_pinned_powertrain(facts),
        run_stages=run_stages_of(facts), non_convergence=_optional_text(facts.get("non_convergence")),
        validation_errors=_strings(facts.get("validation_errors")))


# ------------------------------------------------------------- origin and chat files ---
def read_origin(run_dir: Path) -> Optional[OriginRecord]:
    data = read_json(run_dir / ORIGIN_FILE, ORIGIN_MAX_BYTES)
    if data is None:
        return None
    try:
        return OriginRecord.model_validate(data)
    except ValidationError:
        warn_once(run_dir / ORIGIN_FILE, "%s in %s does not validate; ignoring it", ORIGIN_FILE, run_dir,
                  exc_info=True, kind="origin")
        return None


def write_origin(run_dir: Path, origin: OriginRecord) -> None:
    """Rewrite origin.json (temp file + rename, so a reader never sees half a file)."""
    target = run_dir / ORIGIN_FILE
    write_text_atomic(target, json.dumps(origin.model_dump(mode="json"), indent=2))
