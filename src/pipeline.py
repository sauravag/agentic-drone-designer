"""End-to-end design run used by the web form (and the M5 CLI): sizing -> COTS BOM -> aero/CAD -> SITL -> files.

An FPV quad (FpvRequirements) takes its own branch: FPV sizing -> FPV parts list -> files, then it stops with
FPV_LATER_STEPS_NOTE (step 1 of the FPV phase); it never reaches OpenVSP, SITL or the cost estimate.

Every engineering number comes from the deterministic tools; this module only sequences them, writes
the artifacts to `outputs/<run_id>/`, and turns cross-checks into human-readable warnings.
"""

import importlib.util
import json
import logging
import math
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Final, Optional, TypeVar, Union, overload

from pydantic import BaseModel

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.fpv_requirements import FpvRequirements, Requirements
from src.schemas.fpv_state import FpvBOM, FpvSizingOutput
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import AeroStabilityOutput, CADArtifacts, FCSArtifacts, SizingOutput
from src.tools.aero_cad.cad_packer import CADPackingError
from src.tools.cost.snapshot import price_run
from src.tools.fabrication.kit import FOLDING_PROP_NOTE
from src.tools.sizing import layouts
from src.tools.aero_cad.stability import LD_DEVIATION_TOLERANCE, AeroAnalysisError, ld_deviations
from src.tools.database.matcher import ComponentNotFoundError, select_bom
from src.tools.electrical.placement import IncompleteAvionicsError
from src.tools.database.seed_data import CATALOG_VERSION, DEFAULT_DB_PATH, catalog_version, seed_database
from src.tools.flight_control.flight_model import FlightModelError
from src.tools.flight_control.param_generator import ParamGenerationError
from src.tools.flight_control.runtime import (MAX_OVERSHOOT, MAX_SETTLING_S, MAX_TRANSITION_ALT_LOSS_M,
                                              SitlValidationError, sitl_available)
from src.tools.fpv.bom import select_fpv_bom
from src.tools.fpv.sizing import size_fpv
from src.tools.sizing.mission_solver import SizingDivergenceError, component_needs, size_aircraft
from src.tools.sizing.topology import GroupClassificationError
from src.viewer.build import viewer_warning

logger = logging.getLogger(__name__)

DEFAULT_OUTPUTS_ROOT: Final[Path] = Path(__file__).resolve().parents[1] / "outputs"
MAX_SLUG_LENGTH: Final[int] = 30  # leaves room for a de-duplication suffix within 40 chars
MASS_CONVERGENCE_TOLERANCE: Final[float] = 0.03  # SRS 4.2: as-built vs sized MTOW within +/- 3 %
# Shown with or without a kit (the kit build sheet carries FOLDING_PROP_NOTE too)
FOLDING_PROP_WARNING: Final[str] = (f"{FOLDING_PROP_NOTE}: the propeller tip would touch down on a belly landing, so "
                                    "fit a folding propeller.")
PAYLOAD_TOLERANCE: Final[float] = 0.05  # catalog sensor vs the mass/power the sizing budgeted
# FPV step 1 stops after the parts list: the first warning of every FPV run, and the refusal of aero/CAD or SITL.
FPV_LATER_STEPS_NOTE: Final[str] = ("FPV quad: step 1 only (requirements, catalogue, sizing, parts list). Step 1 "
                                    "sizes 7-inch props only; 3-6 in have no calibrated propeller (declared gaps, "
                                    "ruling FR-28). The frame designer, ArduCopter settings and simulator check, and "
                                    "the cost estimate and report are later steps, not built yet.")
# The parts list's air mass + payload must equal the sized MTOW (review M-4): sizing reads the in-code catalogue and
# the parts list the SQLite database, which carry the same floats, so only float noise is allowed.
FPV_MASS_REL_TOL: Final[float] = 1e-9
FPV_STAGES: Final[dict[str, bool]] = {"aero_cad": False, "sitl": False}  # FPV step 1 runs neither stage

# OpenVSP is a process-wide singleton: serialise runs from concurrent web sessions. The catalog is
# seeded at most once per process even if several sessions start their first run together.
_OPENVSP_LOCK: Final = threading.Lock()
_SEED_LOCK: Final = threading.Lock()

Progress = Callable[[str], None]
RunT = TypeVar("RunT")


class PipelineError(RuntimeError):
    """The run cannot proceed as requested (e.g. aero/CAD asked for without OpenVSP)."""


# Errors that mean "this mission/design is infeasible" - shown to the user verbatim. Anything else is a
# bug and propagates with its traceback.
DESIGN_ERRORS: Final[tuple[type[Exception], ...]] = (
    PipelineError, SizingDivergenceError, GroupClassificationError, ComponentNotFoundError,
    CADPackingError, AeroAnalysisError, FlightModelError, ParamGenerationError, SitlValidationError,
    IncompleteAvionicsError,  # a partial bom.json (final review M11)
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
    path.write_text(json.dumps(data, indent=2))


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


def design_warnings(sizing: SizingOutput, aero: Optional[AeroStabilityOutput],
                    cad: Optional[CADArtifacts], fcs: Optional[FCSArtifacts] = None) -> tuple[str, ...]:
    """Cross-checks between sizing, VSPAERO, the as-built CAD and SITL that the critic (M5) will act on."""
    notes: list[str] = []
    if fcs is not None and not fcs.passed:
        notes.append(f"SITL doublet test failed after {fcs.attempts} attempt(s) ({_governing_note(fcs)}): "
                     f"roll overshoot {fcs.roll_overshoot:.0%} / settling {fcs.roll_settling_s:.1f} s, "
                     f"pitch overshoot {fcs.pitch_overshoot:.0%} / settling {fcs.pitch_settling_s:.1f} s, "
                     f"transition altitude loss {fcs.max_transition_altitude_loss_m:.1f} m "
                     f"(limits {MAX_OVERSHOOT:.0%}, {MAX_SETTLING_S:g} s, {MAX_TRANSITION_ALT_LOSS_M:g} m).")
    if aero is not None:
        notes.extend(_ld_notes(sizing, aero))
    if cad is not None:
        growth: float = cad.as_built_mass_kg / sizing.mtow_kg - 1
        if abs(growth) > MASS_CONVERGENCE_TOLERANCE:
            notes.append(f"As-built mass {cad.as_built_mass_kg:.2f} kg is {growth:+.0%} vs sized MTOW "
                         f"{sizing.mtow_kg:.2f} kg (outside the ±3% convergence band; catalog parts or the "
                         f"enlarged pod differ from the sizing estimate).")
        if cad.kit_warning:
            notes.append(f"Laser-cut kit: {cad.kit_warning}")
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
    return tuple(notes)


def payload_warnings(req: OperationalRequirements, bom: Optional[SelectedBOM]) -> tuple[str, ...]:
    """The sizing budgets the requested payload mass/power; the catalog snaps to the next sensor up, which
    can be heavier or hungrier. Flag the gap so an optimistic energy budget is never silent."""
    if bom is None:
        return ()
    part, notes = bom.payload, []
    if part.power_w > req.payload_power_w * (1 + PAYLOAD_TOLERANCE):
        notes.append(f"Catalog payload '{part.name}' draws {part.power_w:.0f} W but the sizing budgeted "
                     f"{req.payload_power_w:.0f} W: endurance is optimistic. Set the payload power to "
                     f"{part.power_w:.0f} W and re-run for a closed energy budget.")
    if part.mass_kg > req.payload_mass_kg * (1 + PAYLOAD_TOLERANCE):
        notes.append(f"Catalog payload '{part.name}' weighs {part.mass_kg:.2f} kg vs the {req.payload_mass_kg:.2f} kg "
                     "requested; the sizing used the requested mass, so the as-built aircraft is heavier.")
    return tuple(notes)


def _noop(_: str) -> None:
    return None


def ensure_catalog(db_path: Path) -> None:
    with _SEED_LOCK:
        if not db_path.is_file() or catalog_version(db_path) != CATALOG_VERSION:  # stale: rebuilt in place
            seed_database(db_path)


def run_aero_cad(sizing: SizingOutput, bom: SelectedBOM, req: OperationalRequirements, out_dir: Path,
                 progress: Progress,
                 settings: FabricationSettings = DEFAULT_FABRICATION) -> tuple[AeroStabilityOutput, CADArtifacts]:
    from src.tools.aero_cad.build import build_aero_cad  # imports OpenVSP

    if not _OPENVSP_LOCK.acquire(blocking=False):
        progress("Waiting for another design run to release OpenVSP")
        _OPENVSP_LOCK.acquire()
    try:
        progress("Building the OpenVSP OML, running VSPAERO and packing the CAD (this can take a few minutes)")
        return build_aero_cad(sizing, bom, req.service_ceiling_m, out_dir, settings, req.isa_temperature_offset_c)
    finally:
        _OPENVSP_LOCK.release()


def run_sitl(req: OperationalRequirements, sizing: SizingOutput, bom: SelectedBOM, aero: AeroStabilityOutput,
          cad: CADArtifacts, out_dir: Path, progress: Progress, assumptions: DesignAssumptions) -> FCSArtifacts:
    """Fly SITL with the run's `assumptions` (the ones sizing used)."""
    from src.tools.flight_control.sitl_validator import generate_and_verify_fcs  # pymavlink + JSBSim

    progress("Generating ArduPilot parameters and flying the SITL take-off and doublet test")
    return generate_and_verify_fcs(req, sizing, bom, aero, cad, out_dir, assumptions)


def _summary(run_id: str, stages: dict[str, bool], status: str, **extra: object) -> dict[str, object]:
    return {"run_id": run_id, "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **stages, "status": status, **extra}


def _execute(req: OperationalRequirements, run_id: str, out_dir: Path, db_path: Path, stages: dict[str, bool],
             progress: Progress, settings: FabricationSettings = DEFAULT_FABRICATION,
             assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS) -> DesignRun:
    _write_json(out_dir / "requirements.json", req)
    _write_json(out_dir / "fabrication.json", settings)
    progress("Sizing the aircraft (time-stepped mission simulation + MTOW convergence)")
    sizing: SizingOutput = size_aircraft(req, None, assumptions)
    _write_json(out_dir / "sizing.json", sizing)
    progress("Selecting COTS components from the catalog")
    ensure_catalog(db_path)
    bom: SelectedBOM = select_bom(db_path, component_needs(sizing, req), assumptions)
    _write_json(out_dir / "bom.json", bom)
    aero, cad = run_aero_cad(sizing, bom, req, out_dir, progress, settings) if stages["aero_cad"] else (None, None)
    fcs: Optional[FCSArtifacts] = None
    if aero is not None and cad is not None:
        _write_json(out_dir / "aero.json", aero)
        _write_json(out_dir / "cad.json", cad)
        if stages["sitl"]:
            fcs = run_sitl(req, sizing, bom, aero, cad, out_dir, progress, assumptions)
            _write_json(out_dir / "fcs.json", fcs)
    progress("Estimating the BOM cost from the price list")
    cost, cost_warning = price_run(out_dir, req, sizing, bom, cad)  # last: after CAD wrote the kit and wiring table
    warnings = design_warnings(sizing, aero, cad, fcs) + payload_warnings(req, bom)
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
