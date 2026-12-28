"""End-to-end design run used by the web form (and the M5 CLI): sizing -> COTS BOM -> aero/CAD -> SITL -> files.

An FPV quad (FpvRequirements) takes its own branch: FPV sizing -> FPV parts list -> files, then it stops with
FPV_LATER_STEPS_NOTE (step 1 of the FPV phase); it never reaches OpenVSP, SITL or the cost estimate.

Every engineering number comes from the deterministic tools; this module only sequences them, writes
the artifacts to `outputs/<run_id>/`, and turns cross-checks into human-readable warnings.
"""

import functools
import importlib.util
import json
import logging
import math
import re
import shutil
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Final, Mapping, Optional, Sequence, TypeVar, Union, overload

from pydantic import BaseModel

from src.fs_atomic import write_text_atomic
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.fpv_requirements import FpvRequirements, Requirements
from src.schemas.fpv_state import FpvBOM, FpvSizingOutput
from src.schemas.requirements import CUSTOM_PAYLOAD, OperationalRequirements
from src.schemas.state import AeroStabilityOutput, CADArtifacts, FCSArtifacts, SizingOutput
from src.tools.aero_cad.cad_packer import CADPackingError
from src.tools.aero_cad.oml_failures import stations_without_oml_text
from src.tools.aero_cad.payload_fit import growth_text, payload_pod_growth
from src.tools.as_built.agreement import as_built_agreement
from src.tools.as_built.pod_growth import overwrap_growth_warning
from src.tools.as_built.closure import (CAD_CAP_FLAG, CAD_FAILED_FLAG, CAD_KEPT_FLAG, CYCLE_SKIP_FLAG, MAX_CAD_RERUNS,
                                       ClosedDesign, cad_moved, cap_reason, rerun_skipped, size_as_built,
                                       size_from_cad)
from src.tools.cost.snapshot import price_run
from src.tools.fabrication.kit import FOLDING_PROP_NOTE
from src.schemas.kit_readiness import NOT_READY_LABEL, kit_fault, trim_fault
from src.tools.fabrication.spar_inserts import TIGHT_INSERTION_MARK, UNVERIFIED_BOND_WARNING
from src.tools.sizing import layouts
from src.tools.aero_cad.stability import LD_DEVIATION_TOLERANCE, AeroAnalysisError, ld_deviations
from src.tools.database.errors import GensetBookingMismatchError
from src.tools.database.matcher import ComponentNotFoundError
from src.tools.electrical.placement import IncompleteAvionicsError
from src.tools.database.seed_data import DEFAULT_DB_PATH, ensure_catalog
from src.tools.sizing.genset_mass import is_estimate_genset
from src.tools.flight_control.flight_model import FlightModelError
from src.tools.flight_control.param_generator import ParamGenerationError
from src.tools.flight_control.stability_notes import roll_sensitivity_warning
from src.tools.flight_control.runtime import (MAX_OVERSHOOT, MAX_SETTLING_S, MAX_STEADY_STATE_ERROR,
                                              MAX_TRANSITION_ALT_LOSS_M,
                                              SitlValidationError, sitl_available)
from src.tools.fpv.bom import select_fpv_bom
from src.tools.fpv.sizing import size_fpv
from src.tools.sizing.mission_solver import SizingDivergenceError
from src.tools.sizing.pod_contents import NoPackArrangementError
from src.tools.sizing.pod_record import cad_pod
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.topology import GroupClassificationError, launch_note
from src.tools.structures.gust_basis import AEP83_EDITION
from src.tools.structures.gust_loads import rating_warning
from src.viewer.build import viewer_warning

logger = logging.getLogger(__name__)

DEFAULT_OUTPUTS_ROOT: Final[Path] = Path(__file__).resolve().parents[1] / "outputs"
MAX_SLUG_LENGTH: Final[int] = 30  # leaves room for a de-duplication suffix within 40 chars
MASS_CONVERGENCE_TOLERANCE: Final[float] = 0.03  # SRS 4.2: as-built vs sized MTOW within +/- 3 %
# Shown with or without a kit (the kit build sheet carries FOLDING_PROP_NOTE too)
FOLDING_PROP_WARNING: Final[str] = (f"{FOLDING_PROP_NOTE}: the propeller tip would touch down on a belly landing, so "
                                    "fit a folding propeller.")
PAYLOAD_TOLERANCE: Final[float] = 0.05  # catalog sensor vs the mass/power the sizing budgeted
SPAR_INSERT_WARNING_PREFIX: Final[str] = "Wing spar inserts: "
# FPV step 1 stops after the parts list: the first warning of every FPV run, and the refusal of aero/CAD or SITL.
FPV_LATER_STEPS_NOTE: Final[str] = ("FPV quad: step 1 only (requirements, catalogue, sizing, parts list). Step 1 "
                                    "sizes 7-inch props only; 3-6 in have no calibrated propeller (declared gaps, "
                                    "ruling FR-28). The frame designer, ArduCopter settings and simulator check, and "
                                    "the cost estimate and report are later steps, not built yet.")
# The parts list's air mass + payload must equal the sized MTOW (review M-4): sizing reads the in-code catalogue and
# the parts list the SQLite database, which carry the same floats, so only float noise is allowed.
FPV_MASS_REL_TOL: Final[float] = 1e-9
FPV_STAGES: Final[dict[str, bool]] = {"aero_cad": False, "sitl": False}  # FPV step 1 runs neither stage

# OpenVSP is a process-wide singleton: serialise runs from concurrent web sessions.
_OPENVSP_LOCK: Final = threading.Lock()

Progress = Callable[[str], None]
# Progress lines the UI maps onto its step list (src/ui/progress.py); the text is matched, so change it only here.
OPENVSP_WAIT_MESSAGE: Final[str] = "Waiting for another design run to release OpenVSP"
AERO_CAD_MESSAGE: Final[str] = "Building the OpenVSP OML, running VSPAERO and packing the CAD (this can take a few minutes)"
CAD_RESIZE_MESSAGE: Final[str] = ("The kit or pod at the balanced wing station differs from the sizing's: "
                                  "re-sizing on the CAD ledger")
SITL_MESSAGE: Final[str] = "Generating ArduPilot parameters and flying the SITL take-off and doublet test"
RunT = TypeVar("RunT")
# Re-sizes on a CAD ledger and pod (`closure.size_from_cad` with the run's inputs bound)
Resize = Callable[[Mapping[str, float], PodShape, Optional[float]], ClosedDesign]  # the ledger, pod, wing station
AeroCad = tuple[ClosedDesign, Optional[AeroStabilityOutput], Optional[CADArtifacts]]
FIRST_CAD_SUFFIX: Final[str] = ".first-cad"  # the run folder's copy while a CAD re-run might be discarded (K-60)
DISCARDED_CAD_SUFFIX: Final[str] = ".discarded-cad"  # the re-run's folder while the first CAD's is swapped back in


class PipelineError(RuntimeError):
    """The run cannot proceed as requested (e.g. aero/CAD asked for without OpenVSP)."""


# Errors that mean "this mission/design is infeasible" - shown to the user verbatim. Anything else is a
# bug and propagates with its traceback.
DESIGN_ERRORS: Final[tuple[type[Exception], ...]] = (
    PipelineError, SizingDivergenceError, GroupClassificationError, ComponentNotFoundError,
    CADPackingError, AeroAnalysisError, FlightModelError, ParamGenerationError, SitlValidationError,
    IncompleteAvionicsError,  # a partial bom.json (final review M11)
    GensetBookingMismatchError,  # the BOM's genset is not the one sizing booked (L-17; later-queue final review M2)
    NoPackArrangementError,  # the battery's cells fit in no box of its volume, so no flat pod can hold it
)


@dataclass(frozen=True)
class DesignRun:
    run_id: str
    out_dir: Path
    requirements: OperationalRequirements
    sizing: SizingOutput
    bom: SelectedBOM
    aero: Optional[AeroStabilityOutput]
    cad: Optional[CADArtifacts]
    warnings: tuple[str, ...]
    fcs: Optional[FCSArtifacts] = None
    cost: Optional[CostEstimate] = None  # the cost.json snapshot; None when not priced (see warnings)


@dataclass(frozen=True)
class FpvDesignRun:
    run_id: str
    out_dir: Path
    requirements: FpvRequirements
    sizing: FpvSizingOutput
    bom: FpvBOM
    warnings: tuple[str, ...]


def aero_cad_available() -> bool:
    """OpenVSP's compiled Python API exists only in the Docker image."""
    return importlib.util.find_spec("openvsp") is not None


def new_run_id(mission_name: str) -> str:
    """`<UTC timestamp>-<slug>`: safe as a single path component whatever the user typed."""
    stamp: str = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    slug: str = re.sub(r"[^a-z0-9]+", "-", mission_name.lower()).strip("-")[:MAX_SLUG_LENGTH].strip("-")
    return f"{stamp}-{slug or 'design'}"


def create_run_dir(outputs_root: Path, run_id: str) -> tuple[str, Path]:
    """Atomically claim a fresh folder (mkdir fails if another session took the name first)."""
    outputs_root.mkdir(parents=True, exist_ok=True)
    candidate, n = run_id, 1
    while True:
        try:
            (outputs_root / candidate).mkdir()
            return candidate, outputs_root / candidate
        except FileExistsError:
            n += 1
            candidate = f"{run_id}-{n}"


def _write_json(path: Path, payload: BaseModel | dict) -> None:
    data = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
    write_text_atomic(path, json.dumps(data, indent=2))


def _offset_text(error: Optional[float]) -> str:
    """A steady roll/pitch offset as a percentage; a record saved before it was measured says so."""
    return "not measured" if error is None else f"{error:.0%}"


def _governing_note(fcs: FCSArtifacts) -> str:
    """'worst case: <plant>', plus the crash when that plant never completed a flight (its metrics are zeros)."""
    crash = next((c.error for c in fcs.perturbation_cases if c.case == fcs.governing_case and c.error), None)
    return f"worst case: {fcs.governing_case}" + (f", crashed: {crash}" if crash else "")


def _ld_notes(sizing: SizingOutput, aero: AeroStabilityOutput) -> list[str]:
    """VSPAERO vs sizing L/D at the sizing cruise and loiter CLs, for each point outside the tolerance."""
    try:
        points = ld_deviations(sizing, aero)
    except ValueError as exc:
        return [f"L/D cross-check skipped: {exc}."]
    return [f"VSPAERO {p.name} L/D {p.vspaero_ld:.1f} vs sizing {p.sizing_ld:.1f} at CL {p.cl:.2f} ({p.deviation:+.0%}); "
            "the VLM drag build-up omits lift-rotor and nacelle drag." for p in points
            if abs(p.deviation) > LD_DEVIATION_TOLERANCE]


def _spar_insert_warns(note: Optional[str]) -> bool:
    """The kit's spar insert note is a run warning when it carries the unverified-bond warning or a tight insertion
    (spec addendum: "relies on a bonded insert (unverified bond)" everywhere the insert is; decision 4)."""
    return note is not None and (UNVERIFIED_BOND_WARNING in note or TIGHT_INSERTION_MARK in note)


def design_warnings(sizing: SizingOutput, aero: Optional[AeroStabilityOutput],
                    cad: Optional[CADArtifacts], fcs: Optional[FCSArtifacts] = None,
                    closure_notes: Sequence[str] = (), *, req: Optional[OperationalRequirements] = None,
                    bom: Optional[SelectedBOM] = None, show_blocking: bool = True) -> tuple[str, ...]:
    """Cross-checks between sizing, VSPAERO, the as-built CAD and SITL that the critic (M5) will act on, and the
    closed design's warning notes (`ClosedDesign.warning_notes`: cycle resolution, CAD re-run). `req` and `bom` let
    the as-built agreement re-check a heavier cycle-resolved kit's limits (K-70); without them such a kit is never
    cleared (its gap is not shown as a mere warning), so the run's callers pass both. `show_blocking` False leaves a
    blocking agreement out: the agent's critic already reports it as a failed gate (shown once)."""
    notes: list[str] = list(closure_notes)
    if fcs is not None and not fcs.passed:
        notes.append(f"SITL doublet test failed after {fcs.attempts} attempt(s) ({_governing_note(fcs)}): "
                     f"roll overshoot {fcs.roll_overshoot:.0%} / settling {fcs.roll_settling_s:.1f} s / "
                     f"offset {_offset_text(fcs.roll_steady_state_error)}, "
                     f"pitch overshoot {fcs.pitch_overshoot:.0%} / settling {fcs.pitch_settling_s:.1f} s / "
                     f"offset {_offset_text(fcs.pitch_steady_state_error)}, "
                     f"transition altitude loss {fcs.max_transition_altitude_loss_m:.1f} m "
                     f"(limits {MAX_OVERSHOOT:.0%}, {MAX_SETTLING_S:g} s, {MAX_STEADY_STATE_ERROR:.0%}, "
                     f"{MAX_TRANSITION_ALT_LOSS_M:g} m).")
    if aero is not None:
        notes.extend(_ld_notes(sizing, aero))
    if fcs is not None and fcs.roll_sensitivity is not None and not fcs.roll_sensitivity.passed:
        notes.append(roll_sensitivity_warning(fcs.roll_sensitivity))
    if cad is not None:
        agreement = as_built_agreement(sizing, cad, req, bom)
        if agreement.warning or (agreement.blocks and show_blocking):  # the pipeline has no critic to show it
            notes.append(f"As-built agreement: {agreement.detail}")
        growth: float = cad.as_built_mass_kg / sizing.mtow_kg - 1
        # a kit-built design's agreement is the gate's (gear excluded, K-66; review I2): the totals line is for the rest
        if not agreement.gated and abs(growth) > MASS_CONVERGENCE_TOLERANCE:
            notes.append(f"As-built mass {cad.as_built_mass_kg:.2f} kg is {growth:+.0%} vs sized MTOW "
                         f"{sizing.mtow_kg:.2f} kg (outside the ±3% convergence band; catalog parts or the "
                         f"enlarged pod differ from the sizing estimate).")
        if cad.stations_without_oml:
            notes.append(f"{stations_without_oml_text(cad.stations_without_oml)}.")
        if cad.pod_length_note:
            notes.append(f"Pod length: {cad.pod_length_note}")
        if cad.kit_warning:
            notes.append(f"Laser-cut kit: {cad.kit_warning}")
        fault = kit_fault(cad)
        if fault is not None:
            notes.append(f"{NOT_READY_LABEL}: {fault}.")
        elif trim_fault(cad) is not None:  # Task 13m: a design without a kit is told too
            notes.append(f"{trim_fault(cad)}.")
        if _spar_insert_warns(cad.spar_insert_note):
            notes.append(f"{SPAR_INSERT_WARNING_PREFIX}{cad.spar_insert_note}")
        if cad.cad_rerun_flag:
            notes.append(f"CAD re-run: {cad.cad_rerun_flag}")
        band = layouts.static_margin_band(sizing.airframe_layout)
        if not band.minimum <= cad.static_margin <= band.maximum:
            notes.append(f"Final static margin {cad.static_margin:.3f} is outside {band.minimum}-{band.maximum}.")
        if cad.collision_count:
            strike: str = f" ({cad.prop_strike})" if cad.prop_strike else ""
            notes.append(f"{cad.collision_count} interference(s) between parts, booms or the skin{strike}.")
        if cad.needs_folding_prop:
            notes.append(FOLDING_PROP_WARNING)
        if cad.viewer_model_path is None:
            notes.append("The 3D viewer mesh could not be exported; the run has no 3D viewer.")
    genset = None if bom is None else bom.ice_generator
    # Ruling L-17: say when the genset is not a real part. The text states the rule the pick applies (the lightest
    # in-window genset, `genset_preference`), not a claim that no sourced row fits (later-queue final review M4).
    if genset is not None and is_estimate_genset(genset.name):
        notes.append(f"Genset {genset.name} ({genset.mass_kg:.2f} kg) is a catalogue estimate, not a sourced part: it "
                     "is the lightest genset in the catalogue for this power and bus window.")
    overwrap = overwrap_growth_warning(sizing)  # Task 6f2: the pod the overwrap widened, with its cost
    if overwrap is not None:
        notes.append(overwrap)
    if sizing.gust_rating_ms is not None:  # Task 6 decision A: built for a gust below the standard's
        notes.append(f"Wing {rating_warning(sizing.gust_rating_ms)}. {AEP83_EDITION} UL5.3 at V_C: the levers "
                     "stopped at a hard limit, so the design is built for a gust below the standard's that closes "
                     "within it.")
    return tuple(notes)


def _pod_growth_warnings(req: OperationalRequirements, bom: SelectedBOM, sizing: Optional[SizingOutput]) -> list[str]:
    """Warn when the internal payload takes the pod's diameter or length past the kit's growth cap (MAX_POD_GROWTH);
    the text states the cap (spec decision 4)."""
    growth = None if sizing is None else payload_pod_growth(sizing, bom, req)
    if growth is None or not growth.past_cap:
        return []
    return [growth_text(growth, sizing)]


def launch_warnings(req: OperationalRequirements) -> tuple[str, ...]:
    """How `auto` resolved the launch, where the run should say so (`topology.launch_note`)."""
    note = launch_note(req)
    return () if note is None else (note,)


def payload_warnings(req: OperationalRequirements, bom: Optional[SelectedBOM], *,
                     sizing: Optional[SizingOutput] = None) -> tuple[str, ...]:
    """A named model is booked at its datasheet mass and power: say so when the designer's edit was ignored. A Custom
    payload is sized and built at its stated mass and power (ruling K-17); the catalog class the parts list shows is a
    size and power reference only, so say when it differs."""
    if bom is None:
        return ()
    part, notes = bom.payload, []
    notes.extend(_pod_growth_warnings(req, bom, sizing))
    if req.payload_model != CUSTOM_PAYLOAD:
        if req.payload_edited:
            notes.append(f"{part.name}: booked at datasheet {part.mass_kg:.2f} kg / {part.power_w:.0f} W "
                         f"(requested {req.payload_mass_kg:.2f} kg / {req.payload_power_w:.0f} W); edited values "
                         "ignored — choose Custom to size a different payload.")
        return tuple(notes)
    if part.power_w > req.payload_power_w * (1 + PAYLOAD_TOLERANCE):
        notes.append(f"Catalog payload class '{part.name}' shown in the parts list draws {part.power_w:.0f} W; the "
                     f"design is sized and wired for the stated {req.payload_power_w:.0f} W. If the real payload "
                     "draws more, set its power and re-run.")
    if part.mass_kg > req.payload_mass_kg * (1 + PAYLOAD_TOLERANCE):
        notes.append(f"Catalog payload class '{part.name}' shown in the parts list is {part.mass_kg:.2f} kg; the "
                     f"design is sized and built at the stated {req.payload_mass_kg:.2f} kg.")
    return tuple(notes)


def _noop(_: str) -> None:
    return None


def run_aero_cad(sizing: SizingOutput, bom: SelectedBOM, req: OperationalRequirements, out_dir: Path,
                 progress: Progress,
                 settings: FabricationSettings = DEFAULT_FABRICATION) -> tuple[AeroStabilityOutput, CADArtifacts]:
    from src.tools.aero_cad.build import build_aero_cad  # imports OpenVSP

    if not _OPENVSP_LOCK.acquire(blocking=False):
        progress(OPENVSP_WAIT_MESSAGE)
        _OPENVSP_LOCK.acquire()
    try:
        progress(AERO_CAD_MESSAGE)
        return build_aero_cad(sizing, bom, req.service_ceiling_m, out_dir, settings, req.isa_temperature_offset_c)
    finally:
        _OPENVSP_LOCK.release()


def _backup_path(out_dir: Path) -> Path:
    return out_dir.with_name(out_dir.name + FIRST_CAD_SUFFIX)


def _snapshot(out_dir: Path) -> Path:
    """A copy of the run folder beside it, so a discarded re-run can put the first CAD's files back (K-60)."""
    backup = _backup_path(out_dir)
    shutil.rmtree(backup, ignore_errors=True)
    shutil.copytree(out_dir, backup)
    return backup


def _restore(out_dir: Path, backup: Path) -> None:
    """Swap the snapshot back in through a trash name (review M1): the run folder is either the re-run's or the
    first CAD's, never half-deleted; the re-run's files are removed after the swap."""
    trash = out_dir.with_name(out_dir.name + DISCARDED_CAD_SUFFIX)
    shutil.rmtree(trash, ignore_errors=True)
    out_dir.rename(trash)
    try:
        backup.rename(out_dir)
    except OSError:
        trash.rename(out_dir)  # put the re-run's folder back rather than leave none
        raise
    shutil.rmtree(trash, ignore_errors=True)


def _discard_backup(out_dir: Path) -> None:
    shutil.rmtree(_backup_path(out_dir), ignore_errors=True)


def _cad_seed(cad: Optional[CADArtifacts]) -> tuple[Mapping[str, float], PodShape]:
    """The CAD ledger and pod a re-run re-sizes on (`closure.cad_moved` only lets a CAD with both through)."""
    pod = None if cad is None or cad.built_pod_m is None else cad_pod(cad)
    if cad is None or cad.as_built_ledger is None or pod is None:
        raise ValueError("CAD re-run: the first CAD has no as-built ledger or pod to re-size on")
    return cad.as_built_ledger, pod


def _restored(out_dir: Path) -> Optional[str]:
    """Put the first CAD's files back from the snapshot: None, or why that failed (logged), naming the backup, which
    is then kept (the only copy of the first CAD's files; final review M9: one restore block for both callers)."""
    try:
        _restore(out_dir, _backup_path(out_dir))
    except OSError as exc:
        logger.exception("restoring the first CAD's files failed; they are kept at %s", _backup_path(out_dir))
        return f"restoring the first CAD's files: {exc}; they are kept at {_backup_path(out_dir)}"
    return None


def _keep_first(first: AeroCad, flag: str, out_dir: Path, restore: bool) -> tuple[AeroCad, str]:
    """The first design and CAD with `flag`, its files restored when a snapshot was taken. A restore error is K-63's
    file error: the flag says so and names the backup, which is kept."""
    failure = _restored(out_dir) if restore else None
    if failure is not None:
        return first, f"{CAD_FAILED_FLAG} ({failure})"
    _discard_backup(out_dir)
    return first, flag


def _restore_before_raise(exc: BaseException, out_dir: Path, restore: bool) -> None:
    """Put the first CAD's files back before `exc` is raised. A restore error is noted on `exc` (the original error is
    the one raised), and the backup is kept."""
    failure = _restored(out_dir) if restore else None
    if failure is not None:
        exc.add_note(failure)
        return
    _discard_backup(out_dir)


def _rerun(req: OperationalRequirements, first: AeroCad, out_dir: Path, progress: Progress,
           settings: FabricationSettings, resize: Resize) -> tuple[AeroCad, Optional[str]]:
    """One re-run on the first CAD's ledger, re-size + snapshot + re-run CAD under one guard (K-63). Kept: (the re-run,
    None), or past the Group 2 kit cap (the re-sized design without a kit, K-71): (the re-run, CAD_CAP_FLAG). Not kept
    (K-60, K-63): (the first, its flag), the run folder holding the first CAD's files again. Any other error,
    interrupts included, restores those files and is raised as is."""
    ledger, pod = _cad_seed(first[2])
    progress(CAD_RESIZE_MESSAGE)
    snapshot = False
    try:
        resized = resize(ledger, pod, first[2].wing_station if first[2] is not None else None)
        _snapshot(out_dir)
        snapshot = True
        aero, rerun = run_aero_cad(resized.sizing, resized.bom, req, out_dir, progress, settings)
    except (*DESIGN_ERRORS, OSError) as exc:
        logger.warning("CAD re-run failed, first CAD kept: %s", exc)
        return _keep_first(first, f"{CAD_FAILED_FLAG} ({exc})", out_dir, snapshot)
    except BaseException as exc:
        _restore_before_raise(exc, out_dir, snapshot)
        raise
    if resized.built is None:  # K-71: re-sized past the Group 2 line, reported without a kit
        _discard_backup(out_dir)
        return (resized, aero, rerun), f"{CAD_CAP_FLAG} ({cap_reason(resized.sizing)})"
    if rerun.as_built_ledger is None:
        return _keep_first(first, f"{CAD_KEPT_FLAG} ({rerun.kit_warning or 'no kit'})", out_dir, True)
    _discard_backup(out_dir)
    return (resized, aero, rerun), None


def closed_aero_cad(req: OperationalRequirements, closed: ClosedDesign, out_dir: Path, progress: Progress,
                    settings: FabricationSettings, resize: Resize) -> AeroCad:
    """Aero/CAD on the closed design; while its CAD kit or pod at the balanced station moved (`closure.cad_moved`),
    re-size on the CAD ledger (`resize`, BOM included) and run aero/CAD again, at most MAX_CAD_RERUNS times (plan Task
    15). A cycle-resolved kit skips the re-run (K-60). A re-size past the Group 2 kit cap is reported, flagged, without
    a kit (K-71). The first design and CAD are kept, flagged, when the re-run loses the kit (K-60) or fails with a
    design error or a file error (K-63); any other error restores the first CAD's files and is raised. The CAD returned records the re-runs ATTEMPTED (`cad_reruns`, kept or not) and why one was
    skipped or not kept (`cad_rerun_flag`); a stage that gave no CAD is handed on as is."""
    aero, cad = run_aero_cad(closed.sizing, closed.bom, req, out_dir, progress, settings)
    outcome: AeroCad = (closed, aero, cad)
    reruns, flag = 0, None
    unjudged: set[float] = set() if cad is None else set(cad.stations_without_oml)
    lengthened: Optional[str] = None if cad is None else cad.pod_length_note  # the re-run starts on that pod
    while reruns < MAX_CAD_RERUNS and flag is None and cad_moved(outcome[0], outcome[2]):
        if rerun_skipped(outcome[0]):
            flag = CYCLE_SKIP_FLAG
            break
        reruns += 1
        outcome, flag = _rerun(req, outcome, out_dir, progress, settings, resize)
    closed, aero, cad = outcome
    update = {"cad_reruns": reruns, "cad_rerun_flag": flag}
    if cad is not None:  # the first CAD's unjudged stations shaped the re-run's sizing too
        update["stations_without_oml"] = tuple(sorted(unjudged | set(cad.stations_without_oml)))
        update["pod_length_note"] = cad.pod_length_note or lengthened
    return closed, aero, None if cad is None else cad.model_copy(update=update)


def cad_resize(req: OperationalRequirements, overrides: Optional[Mapping[str, float]],
               assumptions: DesignAssumptions, settings: FabricationSettings, db_path: Path) -> Resize:
    """`closure.size_from_cad` bound to the run's inputs."""
    return functools.partial(size_from_cad, req, overrides, assumptions, settings, db_path)


def run_sitl(req: OperationalRequirements, sizing: SizingOutput, bom: SelectedBOM, aero: AeroStabilityOutput,
          cad: CADArtifacts, out_dir: Path, progress: Progress, assumptions: DesignAssumptions) -> FCSArtifacts:
    """Fly SITL with the run's `assumptions` (the ones sizing used), the gust and crosswind cases on every plant of
    every attempt (spec 2026-12-16 gust-flutter); a gust-rated design flies its own rating (ruling 2026-12-20)."""
    from src.tools.flight_control.sitl_validator import SitlConfig, generate_and_verify_fcs  # pymavlink + JSBSim

    progress(SITL_MESSAGE)
    return generate_and_verify_fcs(req, sizing, bom, aero, cad, out_dir, assumptions,
                                   config=SitlConfig(gust_cases=True, gust_rating_ms=sizing.gust_rating_ms))


def _summary(run_id: str, stages: dict[str, bool], status: str, **extra: object) -> dict[str, object]:
    return {"run_id": run_id, "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **stages, "status": status, **extra}


def _execute(req: OperationalRequirements, run_id: str, out_dir: Path, db_path: Path, stages: dict[str, bool],
             progress: Progress, settings: FabricationSettings = DEFAULT_FABRICATION,
             assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS) -> DesignRun:
    _write_json(out_dir / "requirements.json", req)
    _write_json(out_dir / "fabrication.json", settings)
    progress("Sizing the aircraft (time-stepped mission simulation + MTOW convergence)")
    progress("Selecting COTS components from the catalog and closing the mass on the as-built kit")
    ensure_catalog(db_path)
    closed: ClosedDesign = size_as_built(req, None, assumptions, settings, db_path)
    _write_json(out_dir / "sizing.json", closed.sizing)
    _write_json(out_dir / "bom.json", closed.bom)
    aero: Optional[AeroStabilityOutput] = None
    cad: Optional[CADArtifacts] = None
    if stages["aero_cad"]:
        resize = cad_resize(req, None, assumptions, settings, db_path)
        closed, aero, cad = closed_aero_cad(req, closed, out_dir, progress, settings, resize)
        _write_json(out_dir / "sizing.json", closed.sizing)  # re-sized when the CAD re-ran
        _write_json(out_dir / "bom.json", closed.bom)
    sizing: SizingOutput = closed.sizing
    bom: SelectedBOM = closed.bom
    fcs: Optional[FCSArtifacts] = None
    if aero is not None and cad is not None:
        _write_json(out_dir / "aero.json", aero)
        _write_json(out_dir / "cad.json", cad)
        if stages["sitl"]:
            fcs = run_sitl(req, sizing, bom, aero, cad, out_dir, progress, assumptions)
            _write_json(out_dir / "fcs.json", fcs)
    progress("Estimating the BOM cost from the price list")
    cost, cost_warning = price_run(out_dir, req, sizing, bom, cad)  # last: after CAD wrote the kit and wiring table
    warnings = design_warnings(sizing, aero, cad, fcs, closed.warning_notes, req=req, bom=bom)
    warnings = warnings + payload_warnings(req, bom, sizing=sizing) + launch_warnings(req)
    warnings = warnings + ((cost_warning,) if cost_warning else ())
    viewer_error: Optional[str] = (viewer_warning(out_dir)
                                   if cad is not None and cad.viewer_model_path is not None else None)
    warnings = warnings + ((viewer_error,) if viewer_error else ())
    _write_json(out_dir / "run_summary.json", _summary(run_id, stages, "ok", warnings=list(warnings)))
    progress("Done")
    return DesignRun(run_id, out_dir, req, sizing, bom, aero, cad, warnings, fcs, cost)


def resolve_stages(with_aero_cad: Optional[bool], with_sitl: Optional[bool]) -> dict[str, bool]:
    """None means "run it when the toolchain is installed". SITL flies the aero/CAD model, so it needs both."""
    aero_ok: bool = aero_cad_available()
    do_aero: bool = aero_ok if with_aero_cad is None else with_aero_cad
    if do_aero and not aero_ok:
        raise PipelineError("Aero/CAD needs OpenVSP, which is only installed in the Docker image "
                            "(run the form with `docker compose up ui`).")
    do_sitl: bool = (do_aero and sitl_available()) if with_sitl is None else with_sitl
    if do_sitl and not do_aero:
        raise PipelineError("The SITL flight test flies the aero/CAD model: enable aero/CAD too.")
    if do_sitl and not sitl_available():
        raise PipelineError("The SITL flight test needs ArduPilot's arduplane, which is only installed in the "
                            "Docker image (run the form with `docker compose up ui`).")
    return {"aero_cad": do_aero, "sitl": do_sitl}


def _check_fpv_mass(req: FpvRequirements, sizing: FpvSizingOutput, bom: FpvBOM, db_path: Path) -> None:
    """PipelineError when the parts list's air mass + payload is not the sized MTOW (a stale or foreign database)."""
    built_kg: float = bom.air_mass_kg + req.payload_mass_kg
    if not math.isclose(built_kg, sizing.mtow_kg, rel_tol=FPV_MASS_REL_TOL):
        raise PipelineError(f"the parts list's air mass {bom.air_mass_kg:.4f} kg + payload {req.payload_mass_kg:g} kg "
                            f"does not match the sized MTOW {sizing.mtow_kg:.4f} kg: the catalogue database at "
                            f"{db_path} disagrees with the in-code catalogue (reseed it)")


def _execute_fpv(req: FpvRequirements, run_id: str, out_dir: Path, db_path: Path, progress: Progress,
                 assumptions: DesignAssumptions) -> FpvDesignRun:
    """FPV step 1: size, take the parts by name, write the files, and stop with FPV_LATER_STEPS_NOTE."""
    _write_json(out_dir / "requirements.json", req)
    progress("Sizing the FPV quad (every catalogued part set at its own MTOW)")
    sizing: FpvSizingOutput = size_fpv(req, assumptions)
    _write_json(out_dir / "sizing.json", sizing)
    progress("Selecting the FPV parts from the catalog")
    ensure_catalog(db_path)
    bom: FpvBOM = select_fpv_bom(db_path, sizing)
    _check_fpv_mass(req, sizing, bom, db_path)
    _write_json(out_dir / "bom.json", bom)
    warnings: tuple[str, ...] = (FPV_LATER_STEPS_NOTE, *sizing.notes)
    _write_json(out_dir / "run_summary.json", _summary(run_id, dict(FPV_STAGES), "ok", warnings=list(warnings)))
    progress("Done")
    return FpvDesignRun(run_id, out_dir, req, sizing, bom, warnings)


def _guarded(run_id: str, out_dir: Path, stages: dict[str, bool], run: Callable[[], RunT]) -> RunT:
    """`run()`; when it raises, the run folder keeps a `run_summary.json` with status "failed" (both branches)."""
    try:
        return run()
    except Exception as exc:
        _write_json(out_dir / "run_summary.json",
                    _summary(run_id, stages, "failed", error=f"{type(exc).__name__}: {exc}"))
        raise


def _run_fpv(req: FpvRequirements, outputs_root: Path, db_path: Path, with_aero_cad: Optional[bool],
             with_sitl: Optional[bool], progress: Progress, assumptions: DesignAssumptions) -> FpvDesignRun:
    """The FPV branch: aero/CAD and SITL are refused (not built yet) before a run folder is claimed."""
    if with_aero_cad or with_sitl:
        raise PipelineError(FPV_LATER_STEPS_NOTE)
    stages: dict[str, bool] = dict(FPV_STAGES)
    run_id, out_dir = create_run_dir(outputs_root, new_run_id(req.mission_name))
    logger.info("[Tool] run_design %s -> %s (%s)", run_id, out_dir, stages)
    return _guarded(run_id, out_dir, stages,
                    lambda: _execute_fpv(req, run_id, out_dir, db_path, progress, assumptions))


@overload
def run_design(req: OperationalRequirements, outputs_root: Path = ..., db_path: Path = ...,
               with_aero_cad: Optional[bool] = ..., progress: Progress = ..., with_sitl: Optional[bool] = ...,
               settings: FabricationSettings = ..., assumptions: DesignAssumptions = ...) -> DesignRun: ...


@overload
def run_design(req: FpvRequirements, outputs_root: Path = ..., db_path: Path = ...,
               with_aero_cad: Optional[bool] = ..., progress: Progress = ..., with_sitl: Optional[bool] = ...,
               settings: FabricationSettings = ..., assumptions: DesignAssumptions = ...) -> FpvDesignRun: ...


def run_design(req: Requirements, outputs_root: Path = DEFAULT_OUTPUTS_ROOT,
               db_path: Path = DEFAULT_DB_PATH, with_aero_cad: Optional[bool] = None,
               progress: Progress = _noop, with_sitl: Optional[bool] = None,
               settings: FabricationSettings = DEFAULT_FABRICATION,
               assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS) -> Union[DesignRun, FpvDesignRun]:
    """Run the design pipeline for `req`. `with_aero_cad` / `with_sitl` = None run OpenVSP/CAD and the
    ArduPilot SITL flight test when installed. An FpvRequirements takes the FPV branch, which stops after the parts
    list and raises PipelineError(FPV_LATER_STEPS_NOTE) when either stage is asked for. Raises one of DESIGN_ERRORS
    when the mission cannot be designed; a failed run's folder keeps a `run_summary.json` with status "failed"."""
    if isinstance(req, FpvRequirements):  # before resolve_stages: FPV step 1 has neither stage
        return _run_fpv(req, outputs_root, db_path, with_aero_cad, with_sitl, progress, assumptions)
    stages: dict[str, bool] = resolve_stages(with_aero_cad, with_sitl)
    run_id, out_dir = create_run_dir(outputs_root, new_run_id(req.mission_name))
    logger.info("[Tool] run_design %s -> %s (%s)", run_id, out_dir, stages)
    return _guarded(run_id, out_dir, stages,
                    lambda: _execute(req, run_id, out_dir, db_path, stages, progress, settings, assumptions))
