"""Export a design: every file of its run folder plus `design.json`, in one zip.

`design.json` is a versioned `DesignRecord` built at download time from the in-memory `AgentRunView`, so any
design on screen can be exported, including runs made before this existed. Paths in it are relative to the run
folder (no absolute paths from this machine), and it exists only inside the zip, never in the run folder.
Opening a zip in the app is parked (docs/superpowers/specs/2026-11-19-share-designs-design.md); the record is
what that opener will validate. Kept free of Streamlit so it is unit-testable.
"""

import io
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, Final, Literal, Optional

from pydantic import BaseModel, ConfigDict

from src.schemas.assumptions import DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import AeroStabilityOutput, CADArtifacts, FCSArtifacts, RunLineage, SizingOutput
from src.ui.agent_service import AgentRunView

RECORD_FILE: Final[str] = "design.json"
ZIP_MIME: Final[str] = "application/zip"
ZIP_LABEL: Final[str] = "Download all files (.zip)"
_CAD_PATHS: Final[tuple[str, ...]] = ("oml_vsp3_path", "oml_step_path", "assembly_step_path", "viewer_model_path",
                                       "kit_dir", "build_sheet_path", "connections_path")
_FCS_PATHS: Final[tuple[str, ...]] = ("param_path", "sitl_report_path", "rc_loss_script_path")


class OutsideRunFolderError(ValueError):
    """A report or artifact path of the view resolves outside its run folder."""


class DesignRecord(BaseModel):
    """Everything the results view shows for one design; `out_dir` is omitted and paths are run-folder relative."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    format: Literal["isr-forge-design"] = "isr-forge-design"
    format_version: Literal[1] = 1
    created_utc: datetime
    status: str
    message: Optional[str] = None
    run_id: str
    requirements: Optional[OperationalRequirements] = None
    sizing: Optional[SizingOutput] = None
    bom: Optional[SelectedBOM] = None
    aero: Optional[AeroStabilityOutput] = None
    cad: Optional[CADArtifacts] = None
    fcs: Optional[FCSArtifacts] = None
    iterations: int = 0
    warnings: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    gates: tuple[dict[str, Any], ...] = ()
    critic_log: tuple[dict[str, Any], ...] = ()
    report_path: Optional[str] = None
    used_llm: bool = False
    design_assumptions: DesignAssumptions
    fabrication: FabricationSettings = DEFAULT_FABRICATION  # absent in records made before the kit existed
    explorer_mode: str = "none"
    options: tuple[dict[str, Any], ...] = ()
    options_explanation: Optional[str] = None
    explorer_note: Optional[str] = None
    lineage: Optional[RunLineage] = None
    cost: Optional[CostEstimate] = None  # absent in records made before cost estimates
    sizing_overrides: dict[str, float] = {}  # the critic knobs the run was sized with (absent in older records)
    propulsion_pinned: Optional[str] = None  # an "auto" run's powertrain once a drag correction is booked


def _relative(path: str | Path, root: Path) -> str:
    """`path` as a POSIX path relative to the run folder; OutsideRunFolderError if it lies outside it."""
    try:
        return Path(path).resolve().relative_to(root).as_posix()
    except ValueError:
        raise OutsideRunFolderError(f"{Path(path).name} is outside the run folder") from None


def _relative_paths(model: Optional[BaseModel], fields: tuple[str, ...], root: Path) -> Optional[BaseModel]:
    """A copy of an artifact model with its (set) path fields made run-folder relative."""
    if model is None:
        return None
    update: dict[str, str] = {name: _relative(value, root) for name in fields if (value := getattr(model, name)) is not None}
    return model.model_copy(update=update)


def design_record(view: AgentRunView, now: Optional[datetime] = None) -> DesignRecord:
    """The design.json record for `view`. Raises ValueError for a view without a run folder, or one whose report
    or artifact paths lie outside it."""
    if view.run_id is None or view.out_dir is None:
        raise ValueError("this design has no run folder to export")
    root: Path = Path(view.out_dir).resolve()
    return DesignRecord(
        created_utc=now or datetime.now(timezone.utc), status=view.status, message=view.message,
        run_id=view.run_id, requirements=view.requirements, sizing=view.sizing, bom=view.bom, aero=view.aero,
        cad=_relative_paths(view.cad, _CAD_PATHS, root), fcs=_relative_paths(view.fcs, _FCS_PATHS, root),
        iterations=view.iterations, warnings=view.warnings, assumptions=view.assumptions, gates=view.gates,
        critic_log=view.critic_log,
        report_path=None if view.report_path is None else _relative(view.report_path, root),
        used_llm=view.used_llm, design_assumptions=view.design_assumptions, fabrication=view.fabrication,
        explorer_mode=view.explorer_mode,
        options=view.options, options_explanation=view.options_explanation, explorer_note=view.explorer_note,
        lineage=view.lineage, cost=view.cost, sizing_overrides=dict(view.sizing_overrides),
        propulsion_pinned=view.propulsion_pinned,
    )


def zip_name(view: AgentRunView) -> str:
    return f"{view.run_id}.zip"


def _is_atomic_temp(path: Path) -> bool:
    """`fs_atomic.write_text_atomic`'s temp file (`.<name>.<random>.tmp`), present only while a write is under way."""
    return path.name.startswith(".") and path.name.endswith(".tmp")


def _run_files(root: Path) -> list[Path]:
    """Regular files under the run folder, recursively; symlinks (and anything beneath a symlinked folder, or
    resolving outside the folder) and half-written `fs_atomic` temp files are skipped. The folder's own design.json
    is replaced by the fresh record."""
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        relative: Path = path.relative_to(root)
        under_link: bool = any((root / Path(*relative.parts[:i])).is_symlink() for i in range(1, len(relative.parts)))
        if path.is_symlink() or under_link or not path.is_file() or relative == Path(RECORD_FILE) \
                or _is_atomic_temp(path):
            continue
        if path.resolve().is_relative_to(root):
            files.append(path)
    return files


def write_zip(view: AgentRunView, target: BinaryIO, now: Optional[datetime] = None) -> None:
    """Write the design's zip to `target`: `<run_id>/design.json` plus every run file at
    `<run_id>/<path in the run folder>`. Raises FileNotFoundError when the run folder is gone and ValueError as
    `design_record` does."""
    record: DesignRecord = design_record(view, now)
    root: Path = Path(view.out_dir).resolve()  # type: ignore[arg-type]  # design_record checked it is set
    if not root.is_dir():
        raise FileNotFoundError(f"the run folder {root.name} no longer exists")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{record.run_id}/{RECORD_FILE}", record.model_dump_json(indent=2))
        for path in _run_files(root):
            archive.write(path, f"{record.run_id}/{path.relative_to(root).as_posix()}")


def build_zip(view: AgentRunView, now: Optional[datetime] = None) -> bytes:
    """The design's zip in memory (Streamlit's download button); `write_zip` writes the same zip to a file."""
    buffer: io.BytesIO = io.BytesIO()
    write_zip(view, buffer, now)
    return buffer.getvalue()
