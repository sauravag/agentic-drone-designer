"""Headless ArduPilot SITL + JSBSim acceptance test (SRS 4.4 Module D.2) and the damping retry loop.

One attempt: write ardupilot.param (+ simulation-only overrides), then fly it three times: against the
nominal JSBSim plant and against the "hot" and "sluggish" perturbed plants (perturbation.py). Each flight
exports the aircraft, starts the JSON physics bridge and `arduplane --model JSON`, and flies the doublet
sequence over MAVLink (udpin:127.0.0.1:14550). The attempt gates roll/pitch overshoot and settling on the
worst of the three, and the transition altitude loss on the nominal flight.
The perturbed plants change only the roll/pitch control power and damping, the inertia and the static margin;
yaw and the VTOL rotor terms are flown nominal.
`generate_and_verify_fcs` retries with the rate gains scaled two ways (SRS 5.6, `next_gain_scale`): x0.75 after an
overshoot failure or a crashed plant, /0.75 after a settling-only failure, up to MAX_GAIN_SCALE. A step that would
reverse the previous one stops the loop: no scale on the 0.75 grid satisfies both the hot and the sluggish corner.
When no attempt passes, the least severe flown attempt is shipped (R42).

With `SitlConfig.gust_cases` (off by default, so a flight that does not ask for them is unchanged; the product run
turns them on, `pipeline.run_sitl`), every plant of every attempt also flies the AUTO gust leg after the doublets
(`gust_flight`) and an attempt passes only if every step and gust case passes on every plant (spec 2026-12-16). A
gust case fails only on safety (user ruling 2026-12-19): bank or pitch outside the flown limits, or a stall still
there at the end of the window. Such a failure lowers the gains like an overshoot; a case that was not flown or
could not be scored fails too but moves no gain, as no retune fixes it.
"""

import json
import logging
import math
import subprocess
import threading
from contextlib import ExitStack
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Final, Mapping, NoReturn, Optional, Sequence

from pymavlink import mavutil

from src.schemas.assumptions import DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import (AeroStabilityOutput, CADArtifacts, FCSArtifacts, GustCaseResult,
                               PlantCaseResult, SizingOutput)
from src.tools.electrical.rc_loss_script import SCRIPT_FILE, render_rc_loss_script
from src.tools.flight_control import param_generator as pg
from src.tools.flight_control.flight_model import FlightModel, build_flight_model
from src.tools.flight_control.flight_test import (PITCH_STEP_DEG, STEP_HOLD_S, FlightLog, SitlPilot,
                                                  fly_acceptance_test)
from src.tools.flight_control.gust_flight import (GustCaseScore, GustFlightFacts, GustLimits, copy_bridge_record,
                                                  gust_limits, not_flown_scores, score_gust_cases)
from src.tools.flight_control.jsbsim_exporter import export_jsbsim
from src.tools.flight_control.runtime import (ARDUPLANE_BINARY, MAX_OVERSHOOT, MAX_SETTLING_S,
                                              MAX_STEADY_STATE_ERROR, MAX_TRANSITION_ALT_LOSS_M,
                                              SitlUnavailableError,
                                              SitlValidationError, sitl_available)
from src.tools.flight_control.perturbation import NOMINAL_CASE, PERTURBED_CASES, perturbed_model
from src.tools.flight_control.aero_coefficients import estimate_note
from src.tools.flight_control.roll_sensitivity import roll_gain_sensitivity
from src.tools.flight_control.stability_notes import roll_ff_note
from src.tools.flight_control.sitl_bridge import Home, JsonPhysicsBridge
from src.tools.flight_control.step_metrics import StepAnalysisError, StepResponse, altitude_loss_m, analyse_step
from src.tools.sizing import layouts
from src.tools.sizing.layouts import StaticMarginBand
from src.tools.structures.gust_loads import gust_velocities_ms

logger = logging.getLogger(__name__)

DAMPING_FACTOR: Final[float] = 0.75  # SRS 5.6
MAX_ATTEMPTS: Final[int] = 4  # first run + 3 retries
MAX_GAIN_SCALE: Final[float] = 1.0 / DAMPING_FACTOR**2  # R41: at most two up-steps (~1.78x)
GAIN_SCALE_TOLERANCE: Final[float] = 1e-9  # relative: 1/0.75/0.75 and 1/0.75**2 differ in the last bit
DIRECTION_DOWN: Final[int] = -1  # gains lowered: curbs overshoot and crashes
DIRECTION_UP: Final[int] = 1  # gains raised: speeds up a slow settling
DIRECTION_NONE: Final[int] = 0  # no step taken yet
# A robustness retry, not an engineering figure: an attempt that failed only because a gust case could not be flown
# or scored (no gain fixes that) is flown once more at the same gain scale before the loop gives up (fix round 1).
GUST_ERROR_RETRIES: Final[int] = 1
PARAM_FILE: Final[str] = "ardupilot.param"
SITL_PARAM_FILE: Final[str] = "sitl_overrides.param"
REPORT_FILE: Final[str] = "sitl_report.json"
TRUTH_FILE: Final[str] = "jsbsim_truth.json"  # simulator ground truth of each attempt
TELEMETRY_FILE: Final[str] = "telemetry.json"  # full-rate log of each attempt, kept for diagnosis
TELEMETRY_DECIMATION: Final[int] = 3  # every 3rd 25 Hz sample (~8 Hz) in the report
PROCESS_KILL_TIMEOUT_S: Final[float] = 10.0
LOG_TAIL_LINES: Final[int] = 20
COMBINED_STEP_NOTE: Final[str] = (
    "Each attempt's roll/pitch is the worst over the plants that flew: overshoot and settling_s can come from "
    "different plants, while step_deg, target_deg and peak_deg are the governing case's, so peak_deg need not "
    "match overshoot. The per-plant values are in 'cases'.")
_SITL_LOCK = threading.Lock()  # one SITL at a time: the physics/MAVLink UDP ports are fixed


@dataclass(frozen=True)
class SitlConfig:
    speedup: float = 10.0
    rate_hz: int = 1200  # ArduPilot default; a quadplane's 300 Hz loop needs >= 1.8x that from the IMU
    physics_port: int = 9002  # ArduPilot's JSON backend default
    mavlink_port: int = 14550  # SRS
    home: Home = field(default_factory=Home)
    binary: str = ARDUPLANE_BINARY
    extra_params: Mapping[str, float] = field(default_factory=lambda: MappingProxyType({}))  # SITL-only, on top
    gust_cases: bool = False  # fly the AUTO gust leg after the doublets (off: the flight is unchanged)
    # A gust-rated design's V_C gust (`SizingOutput.gust_rating_ms`): the leg flies it instead of AEP-83 UL5.3's
    # (user ruling 2026-12-20 "Fly its own rating"); None flies the standard's.
    gust_rating_ms: Optional[float] = None

    def __post_init__(self) -> None:
        # Freeze a caller-passed plain dict too, so the frozen config cannot be changed through it.
        object.__setattr__(self, "extra_params", MappingProxyType(dict(self.extra_params)))


@dataclass(frozen=True)
class AttemptResult:
    gain_scale: float
    passed: bool
    roll: Optional[StepResponse] = None
    pitch: Optional[StepResponse] = None
    transition_alt_loss_m: float = 0.0
    trim_throttle_pct: Optional[float] = None
    error: Optional[str] = None
    cases: tuple["CaseScore", ...] = ()  # per-plant scores behind a combined attempt
    governing_case: str = NOMINAL_CASE
    gust: tuple[GustCaseScore, ...] = ()  # this plant's gust cases; a combined attempt's: every plant's, in order
    gust_limits: Optional[GustLimits] = None  # the limits this plant's cases were scored on (None: not scored)
    gust_leg_error: Optional[str] = None  # why this plant's gust leg stopped early (its doublets still count)


@dataclass(frozen=True)
class CaseScore:
    case: str
    result: AttemptResult


def _launch(config: SitlConfig, work_dir: Path) -> "subprocess.Popen[bytes]":
    command: list[str] = [
        config.binary, "--wipe", "--model", "JSON:127.0.0.1", "--speedup", str(config.speedup),
        "--rate", str(config.rate_hz), "--home", config.home.arg(), "--defaults", f"{PARAM_FILE},{SITL_PARAM_FILE}",
        "--serial0", f"udpclient:127.0.0.1:{config.mavlink_port}",
    ]
    with (work_dir / "arduplane.log").open("wb") as log:  # the child keeps its own descriptor
        return subprocess.Popen(command, cwd=work_dir, stdout=log, stderr=subprocess.STDOUT)


def climb_throttle_pct(model: FlightModel) -> float:
    """Extra throttle (percentage points) to climb at +PITCH_STEP_DEG at cruise speed: the throttle for drag +
    W sin(step) minus the trim throttle on the cruise thrust curve, capped at full throttle."""
    speed: float = model.v_cruise_ms
    drag: float = model.drag_n(speed, model.cruise_lift_coefficient(speed))
    extra_n: float = model.weight_n * math.sin(math.radians(PITCH_STEP_DEG))
    climb: Optional[float] = model.cruise_throttle_for(drag + extra_n, speed)
    return 100.0 * ((1.0 if climb is None else climb) - pg.trim_throttle(model))


def _stop(proc: "subprocess.Popen[bytes]") -> None:
    proc.kill()
    try:
        proc.wait(timeout=PROCESS_KILL_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        logger.error("arduplane (pid %d) did not exit after SIGKILL", proc.pid)


def _log_tail(work_dir: Path) -> str:
    path: Path = work_dir / "arduplane.log"
    lines: list[str] = path.read_text(errors="replace").splitlines() if path.is_file() else []
    return " | ".join(line for line in lines[-LOG_TAIL_LINES:] if line.strip())


def _health(bridge: JsonPhysicsBridge, proc: "subprocess.Popen[bytes]", work_dir: Path) -> Callable[[], Optional[str]]:
    """Pilot callback: why the simulation can no longer progress (None while healthy)."""
    def check() -> Optional[str]:
        if bridge.stats.fatal is not None:
            return f"JSBSim bridge failed: {bridge.stats.fatal}"
        code: Optional[int] = proc.poll()
        return None if code is None else f"arduplane exited with code {code}: {_log_tail(work_dir)}"
    return check


def _finish(bridge: JsonPhysicsBridge, work_dir: Path) -> None:
    logger.info("SITL bridge: %d frames at %d Hz, errors=%s", bridge.stats.frames, bridge.stats.frame_rate,
                bridge.stats.errors[:3])
    (work_dir / TRUTH_FILE).write_text(json.dumps(bridge.stats.truth))


def _sitl_overrides(config: SitlConfig) -> pg.ParamSet:
    return pg.sitl_overrides() | dict(config.extra_params)


def flown_params(params: pg.ParamSet, config: SitlConfig) -> pg.ParamSet:
    """The parameter set ArduPilot flies: the vehicle's with the SITL-only overrides on top."""
    return params | _sitl_overrides(config)


def fly(model: FlightModel, params: pg.ParamSet, work_dir: Path, config: SitlConfig) -> FlightLog:
    """One SITL flight. Raises SitlFlightError if a phase cannot complete. Every resource is released by
    the ExitStack even if a later cleanup step fails (arduplane is killed before the logs are written).
    With `config.gust_cases` the gust leg follows the doublets, and the bridge's truth, wind starts and restart
    epochs are copied into the log for scoring (`copy_bridge_record`)."""
    pg.write_param_file(params, work_dir / PARAM_FILE)
    overrides: pg.ParamSet = _sitl_overrides(config)
    pg.write_param_file(overrides, work_dir / SITL_PARAM_FILE, header="SITL-only overrides")
    jsb = export_jsbsim(model, work_dir / "jsbsim")
    merged: pg.ParamSet = params | overrides
    with _SITL_LOCK, JsonPhysicsBridge(jsb, config.home, config.physics_port) as bridge, ExitStack() as stack:
        stack.callback(_finish, bridge, work_dir)
        proc = _launch(config, work_dir)
        stack.callback(_stop, proc)  # guard: arduplane dies even if the MAVLink socket cannot open
        conn = mavutil.mavlink_connection(f"udpin:127.0.0.1:{config.mavlink_port}", source_system=255)
        stack.callback(conn.close)
        pilot = SitlPilot(conn, health=_health(bridge, proc, work_dir))
        stack.callback(_dump_log, pilot.log, work_dir / TELEMETRY_FILE)
        stack.callback(_stop, proc)  # LIFO: runs first, so arduplane stops before the logs are written
        if not config.gust_cases:
            return fly_acceptance_test(pilot, merged, model.is_quadplane, climb_throttle_pct(model), model.launch)
        log: FlightLog = fly_acceptance_test(
            pilot, merged, model.is_quadplane, climb_throttle_pct(model), model.launch, trigger=bridge.trigger,
            gust_facts=gust_leg_facts(model, config))
        copy_bridge_record(log, bridge.stats)
        return log


def gust_leg_facts(model: FlightModel, config: SitlConfig) -> GustFlightFacts:
    """The gust leg's facts: the V_C gust is `gust_velocities_ms`'s for the config's rating (the leg flies at cruise,
    V_C, so the V_Cmax gust is not flown); the crosswind is not part of the rating."""
    return GustFlightFacts(model.mean_chord_m, model.v_cruise_ms, gust_velocities_ms(config.gust_rating_ms)[0])


def _dump_log(log: FlightLog, path: Path) -> None:
    path.write_text(json.dumps({"texts": log.texts, "samples": [asdict(s) for s in log.samples], "pid": log.pid}))


def _step(log: FlightLog, attr: str, step_t: Optional[float]) -> StepResponse:
    if step_t is None:
        raise StepAnalysisError(f"no {attr} step was flown")
    s = log.samples
    return analyse_step([x.t_s for x in s], [getattr(x, f"{attr}_deg") for x in s],
                        [getattr(x, f"nav_{attr}_deg") for x in s], step_t, STEP_HOLD_S)


def score(log: FlightLog, gain_scale: float, limits: Optional[GustLimits] = None) -> AttemptResult:
    """The doublets against the SRS limits and, given the gust `limits` (the gusts were flown), every gust case;
    the plant passes only if both do."""
    roll = _step(log, "roll", log.roll_step_t_s)
    pitch = _step(log, "pitch", log.pitch_step_t_s)
    loss: float = 0.0
    if log.transition_start_t_s is not None and log.transition_start_alt_m is not None:
        end: float = log.transition_end_t_s if log.transition_end_t_s is not None else log.samples[-1].t_s
        segment: list[float] = [x.alt_m for x in log.samples if log.transition_start_t_s <= x.t_s <= end]
        loss = altitude_loss_m(segment, log.transition_start_alt_m)
    gust: tuple[GustCaseScore, ...] = score_gust_cases(log, limits) if limits is not None else ()
    passed: bool = (_passes(roll) and _passes(pitch)
                    and loss < MAX_TRANSITION_ALT_LOSS_M and all(g.passed for g in gust))
    return AttemptResult(gain_scale=gain_scale, passed=passed, roll=roll, pitch=pitch, transition_alt_loss_m=loss,
                         trim_throttle_pct=log.trim_throttle_pct, gust=gust, gust_limits=limits,
                         gust_leg_error=log.gust_leg_error if limits is not None else None)


def _passes(step: StepResponse) -> bool:
    return step.passes(MAX_OVERSHOOT, MAX_SETTLING_S, MAX_STEADY_STATE_ERROR)


def _ratio(step: StepResponse) -> float:
    return max(step.overshoot / MAX_OVERSHOOT, step.settling_s / MAX_SETTLING_S,
               step.steady_state_error / MAX_STEADY_STATE_ERROR)


def _limit_ratio(value: float, limit: float) -> float:
    return value / limit if limit else math.inf


def _gust_ratio(gust: GustCaseScore, limits: Optional[GustLimits]) -> float:
    """How close a gust case came to its gated limits: |bank| / roll limit, pitch over its upper and lower limits;
    a case not flown or not scored, or a sustained stall, is infinitely severe. The recovery times are reported,
    not gated (ruling 2026-12-19), so they do not count."""
    if gust.error is not None or gust.stalled or limits is None:
        return math.inf
    return max(_limit_ratio(gust.peak_bank_deg, limits.roll_limit_deg),
               _limit_ratio(gust.peak_pitch_deg, limits.pitch_max_deg),
               _limit_ratio(gust.min_pitch_deg, limits.pitch_min_deg))


def _gust_severity(result: AttemptResult) -> float:
    if result.cases:  # a combined attempt: each plant against its own limits
        return max(_gust_severity(c.result) for c in result.cases)
    return max((_gust_ratio(g, result.gust_limits) for g in result.gust), default=0.0)


def _case_severity(result: AttemptResult) -> float:
    if result.roll is None or result.pitch is None:
        return math.inf  # a crashed flight is the worst case
    return max(_ratio(result.roll), _ratio(result.pitch), _gust_severity(result))


def _worst_step(results: Sequence[AttemptResult], attr: str, governing: AttemptResult) -> Optional[StepResponse]:
    """Max overshoot and max settling over the completed cases; step geometry from the governing case.

    The result is a synthetic mix (COMBINED_STEP_NOTE): peak_deg is the governing case's and need not match the
    overshoot, which may come from another plant."""
    steps: list[StepResponse] = [s for s in (getattr(r, attr) for r in results) if s is not None]
    if not steps:
        return None
    base: StepResponse = getattr(governing, attr) or steps[0]
    return StepResponse(step_deg=base.step_deg, target_deg=base.target_deg, peak_deg=base.peak_deg,
                        overshoot=max(s.overshoot for s in steps), settling_s=max(s.settling_s for s in steps),
                        final_deg=base.final_deg,
                        steady_state_error=max(s.steady_state_error for s in steps))


def combine(gain_scale: float, scores: Sequence[CaseScore]) -> AttemptResult:
    """Worst-case roll/pitch over all plants; transition loss from the nominal flight only; every plant's gust
    cases, which must all pass.

    A crashed plant has no step metrics: the worst values cover the plants that completed a flight, while the
    crashed plant governs (its error is carried as "<case>: <error>") and the attempt fails. A gust case's error
    stays on the case: it fails the attempt but is not a crashed plant."""
    if not scores:
        raise ValueError("combine needs at least one case")
    results: list[AttemptResult] = [c.result for c in scores]
    governing: CaseScore = max(scores, key=lambda c: _case_severity(c.result))
    roll = _worst_step(results, "roll", governing.result)
    pitch = _worst_step(results, "pitch", governing.result)
    nominal: Optional[AttemptResult] = next((c.result for c in scores if c.case == NOMINAL_CASE), None)
    loss: float = nominal.transition_alt_loss_m if nominal is not None else 0.0
    errors: list[str] = [f"{c.case}: {c.result.error}" for c in scores if c.result.error]
    all_done: bool = all(c.result.roll is not None and c.result.pitch is not None for c in scores)
    gust: tuple[GustCaseScore, ...] = tuple(g for c in scores for g in c.result.gust)
    passed: bool = (all_done and roll is not None and pitch is not None
                    and _passes(roll) and _passes(pitch)
                    and loss < MAX_TRANSITION_ALT_LOSS_M and all(g.passed for g in gust))
    return AttemptResult(gain_scale=gain_scale, passed=passed, roll=roll, pitch=pitch, transition_alt_loss_m=loss,
                         trim_throttle_pct=nominal.trim_throttle_pct if nominal else None,
                         error="; ".join(errors) or None, cases=tuple(scores), governing_case=governing.case,
                         gust=gust)


PlantGust = tuple[str, GustCaseScore, Optional[GustLimits]]  # plant, case score, the limits it was judged against


def _plant_gusts(result: AttemptResult) -> list[PlantGust]:
    """(plant, case score, limits) for every gust case behind an attempt, plant by plant in flight order."""
    if result.cases:
        return [(c.case, g, c.result.gust_limits) for c in result.cases for g in c.result.gust]
    return [(NOMINAL_CASE, g, result.gust_limits) for g in result.gust]


def _limit_fields(limits: Optional[GustLimits]) -> dict[str, Optional[float]]:
    """The gated limits a case was judged against (None each when it was not scored against any)."""
    return {"roll_limit_deg": limits.roll_limit_deg if limits else None,
            "pitch_max_deg": limits.pitch_max_deg if limits else None,
            "pitch_min_deg": limits.pitch_min_deg if limits else None,
            "stall_alpha_deg": limits.stall_alpha_deg if limits else None}


def _without_gust_fields(record: dict[str, Any]) -> dict[str, Any]:
    """The record without the raw gust fields ("gust_cases" carries them), and without `gust_leg_error` when None,
    so a run with the gusts off reports exactly the keys it did before."""
    return {k: v for k, v in record.items()
            if k not in ("gust", "gust_limits") and not (k == "gust_leg_error" and v is None)}


def _attempt_record(result: AttemptResult) -> dict[str, Any]:
    """An attempt for the report: its fields, with the gust cases as one "gust_cases" row per plant x case."""
    record: dict[str, Any] = _without_gust_fields(asdict(result))
    record["cases"] = [{**c, "result": _without_gust_fields(c["result"])} for c in record["cases"]]
    record["gust_cases"] = [{"plant": plant, **asdict(g), "limit_exceeded": g.limit_exceeded, **_limit_fields(limits)}
                            for plant, g, limits in _plant_gusts(result)]
    return record


def _report(attempts: list[AttemptResult], final_log: Optional[FlightLog], params: pg.ParamSet,
            replay_attempt: Optional[int], gust_thresholds: Optional[GustLimits] = None) -> dict[str, Any]:
    return {
        "passed": any(a.passed for a in attempts),
        "replay_attempt": replay_attempt,  # attempt number whose sitl/attempt_N trace is the final flight
        "combined_step_note": COMBINED_STEP_NOTE,
        "thresholds": {"max_overshoot": MAX_OVERSHOOT, "max_settling_s": MAX_SETTLING_S,
                       "max_steady_state_error": MAX_STEADY_STATE_ERROR,
                       "max_transition_alt_loss_m": MAX_TRANSITION_ALT_LOSS_M},
        # the gust cases' gated limits and the reference for their reported recovery (None: gusts not flown)
        "gust_thresholds": asdict(gust_thresholds) if gust_thresholds is not None else None,
        "attempts": [_attempt_record(a) for a in attempts],
        "final_params": params,
        "status_texts": [{"t_s": t, "text": text} for t, text in (final_log.texts if final_log else [])],
        "telemetry": [asdict(s) for s in final_log.samples[::TELEMETRY_DECIMATION]] if final_log else [],
    }


def _attempt(model: FlightModel, params: pg.ParamSet, work: Path, scale: float,
             config: SitlConfig) -> tuple[AttemptResult, Optional[FlightLog]]:
    """Fly and score one attempt. Runtime failures (flight phase timeouts, a crashed arduplane or bridge,
    UDP/JSBSim errors, unscoreable telemetry) become a failed attempt so the retry loop can continue."""
    work.mkdir(parents=True, exist_ok=True)
    limits: Optional[GustLimits] = _gust_thresholds(model, params, config)
    try:
        log: FlightLog = fly(model, params, work, config)
        return score(log, scale, limits), log
    except (OSError, RuntimeError, StepAnalysisError) as exc:  # SitlFlightError is a RuntimeError
        logger.warning("SITL attempt (gain scale %.3f) failed: %s", scale, exc)
        error: str = f"{type(exc).__name__}: {exc}"
        gust: tuple[GustCaseScore, ...] = not_flown_scores(error) if limits is not None else ()
        return AttemptResult(gain_scale=scale, passed=False, error=error, gust=gust, gust_limits=limits), None


def _gust_thresholds(model: FlightModel, params: pg.ParamSet, config: SitlConfig) -> Optional[GustLimits]:
    """The gust limits of `model` flying `params` (None when the gusts are not flown)."""
    return gust_limits(flown_params(params, config), model) if config.gust_cases else None


def _fly_cases(model: FlightModel, params: pg.ParamSet, work: Path, scale: float,
               config: SitlConfig, band: StaticMarginBand) -> tuple[AttemptResult, Optional[FlightLog]]:
    """Fly one parameter set against the nominal plant (in `work`) and each perturbed plant (`work/<case>`).
    Returns the combined attempt and the nominal log, which is the one replayed in the viewer."""
    nominal, nominal_log = _attempt(model, params, work, scale, config)
    scores: list[CaseScore] = [CaseScore(NOMINAL_CASE, nominal)]
    for case in PERTURBED_CASES:
        result, _ = _attempt(perturbed_model(model, case, band), params, work / case.name, scale, config)
        scores.append(CaseScore(case.name, result))
    return combine(scale, scores), nominal_log


def _case_results(result: AttemptResult) -> tuple[PlantCaseResult, ...]:
    """Per-plant metrics for the saved design; a crashed flight records zeros plus its error."""
    def metrics(score_: AttemptResult) -> dict[str, float]:
        roll, pitch = score_.roll, score_.pitch
        return {"roll_overshoot": roll.overshoot if roll else 0.0, "roll_settling_s": roll.settling_s if roll else 0.0,
                "pitch_overshoot": pitch.overshoot if pitch else 0.0,
                "pitch_settling_s": pitch.settling_s if pitch else 0.0,
                "roll_steady_state_error": roll.steady_state_error if roll else 0.0,
                "pitch_steady_state_error": pitch.steady_state_error if pitch else 0.0}
    return tuple(PlantCaseResult(case=c.case, error=_plant_error(c.result), **metrics(c.result))
                 for c in result.cases)


def _plant_error(result: AttemptResult) -> Optional[str]:
    """A plant's crash, else why its gust leg stopped early (its doublet metrics are then real), else None."""
    if result.error is not None:
        return result.error
    return f"gust leg: {result.gust_leg_error}" if result.gust_leg_error is not None else None


def _gust_case_results(result: AttemptResult) -> tuple[GustCaseResult, ...]:
    """Every plant's gust cases for the saved design, each with the limits it was judged against; a case not flown
    records zeros plus its error."""
    return tuple(GustCaseResult(plant=plant, case=g.case, peak_bank_deg=g.peak_bank_deg,
                                peak_pitch_deg=g.peak_pitch_deg, min_pitch_deg=g.min_pitch_deg,
                                max_alpha_deg=g.max_alpha_deg, stalled=g.stalled,
                                track_recovery_s=g.track_recovery_s, altitude_recovery_s=g.altitude_recovery_s,
                                passed=g.passed, error=g.error, detail=g.detail, **_limit_fields(limits),
                                **_characterisation(g))
                 for plant, g, limits in _plant_gusts(result))


def _characterisation(score: GustCaseScore) -> dict[str, Any]:
    """What the case reports and never gates (user ruling 2026-12-19), carried onto the record for the report, the UI
    and the API."""
    return {"post_pulse_peak_alpha_deg": score.post_pulse_peak_alpha_deg,
            "time_above_stall_s": score.time_above_stall_s, "track_settled": score.track_settled,
            "track_residual_m": score.track_residual_m, "altitude_settled": score.altitude_settled,
            "altitude_residual_m": score.altitude_residual_m}


def _write_rc_loss_script(out_dir: Path, is_quadplane: bool) -> Path:
    """The RC-loss return script beside ardupilot.param (every design; RTL only for a fixed-wing one)."""
    path: Path = out_dir / SCRIPT_FILE
    path.write_text(render_rc_loss_script(is_quadplane), encoding="utf-8")
    return path


def _param_header(req: OperationalRequirements, result: AttemptResult, notes: tuple[str, ...] = ()) -> str:
    nominal_crashed: bool = any(c.case == NOMINAL_CASE and c.result.error for c in result.cases) or (
        not result.cases and result.error is not None)
    status: str = "PASSED" if result.passed else "FAILED (unverified)" if nominal_crashed else "FAILED"
    test: str = "SITL doublet test"
    if result.gust:  # the gust cases flew too: say which part failed
        test = "SITL test"
        status = status if status != "FAILED" else f"FAILED ({_failed_parts(result)})"
    return (f"ISR-Forge ArduPilot Plane 4.7 parameters for '{req.mission_name}'\n"
            f"{test} {status} at rate-gain scale {result.gain_scale:.3f}, "
            f"worst case: {result.governing_case}" + "".join(f"\nBuilder: {note}" for note in notes))


def _doublets_pass(result: AttemptResult) -> bool:
    """Every plant flew its doublets and transition within the SRS limits."""
    return (result.error is None and result.roll is not None and result.pitch is not None
            and _passes(result.roll) and _passes(result.pitch)
            and result.transition_alt_loss_m < MAX_TRANSITION_ALT_LOSS_M)


def _failed_parts(result: AttemptResult) -> str:
    parts: list[str] = (["doublets"] if not _doublets_pass(result) else []) + (
        ["gust cases"] if not all(g.passed for g in result.gust) else [])
    return ", ".join(parts)


def fails_on_gust_errors_only(result: AttemptResult) -> bool:
    """The doublets pass and every failed gust case failed with an error (not flown or not scoreable), none on a
    limit: no gain scale fixes that."""
    return (_doublets_pass(result) and any(g.error is not None for g in result.gust)
            and not any(g.limit_exceeded for g in result.gust))


def next_gain_scale(result: AttemptResult, scale: float, last_direction: int) -> Optional[tuple[float, int]]:
    """Gain scale and direction for the retry after a failed attempt, or None to stop.
    Overshoot at or over the limit, a crashed plant, or a gust case over the attitude limits or still stalled at the
    end of its window (`GustCaseScore.limit_exceeded`) lowers the gains; a settling-only failure raises them.
    A failure on the steady-state error alone stops the loop: the offset comes from the P-only angle loop (TCONST),
    not the rate gains, so no gain scale removes it. So does a gust case that failed with an error alone (not flown
    or not scoreable: ruling 2026-12-19, no retune fixes it); the gust recovery times are reported, never gated.
    Reversing the previous step means no scale on the 0.75 grid satisfies both corners, so the loop stops; so does an
    up-step past MAX_GAIN_SCALE (R41)."""
    steps: list[StepResponse] = [x for x in (result.roll, result.pitch) if x is not None]
    needs_less: bool = (result.error is not None or any(x.overshoot >= MAX_OVERSHOOT for x in steps)
                        or any(g.limit_exceeded for g in result.gust))
    needs_more: bool = not needs_less and any(x.settling_s >= MAX_SETTLING_S for x in steps)
    offset_only: bool = any(x.steady_state_error >= MAX_STEADY_STATE_ERROR for x in steps)
    if not needs_less and not needs_more and (offset_only or fails_on_gust_errors_only(result)):
        return None
    direction: int = DIRECTION_UP if needs_more else DIRECTION_DOWN
    if last_direction == -direction:
        return None
    new_scale: float = scale / DAMPING_FACTOR if direction == DIRECTION_UP else scale * DAMPING_FACTOR
    if new_scale > MAX_GAIN_SCALE * (1.0 + GAIN_SCALE_TOLERANCE):
        return None
    return new_scale, direction


FlownAttempt = tuple[AttemptResult, FlightLog, pg.ParamSet, int]  # result, nominal log, params, attempt number


def _attempt_severity(result: AttemptResult) -> float:
    """R42: the governing case's largest limit ratio; a crashed plant makes the attempt infinitely severe."""
    return math.inf if result.error is not None else _case_severity(result)


def _shipped_attempt(flown: Sequence[FlownAttempt]) -> FlownAttempt:
    """The passing attempt if there is one, else the least severe flown attempt, ties to the lower gain scale."""
    passing: list[FlownAttempt] = [f for f in flown if f[0].passed]
    if passing:
        return passing[-1]
    return min(flown, key=lambda f: (_attempt_severity(f[0]), f[0].gain_scale))


def fcs_flight_model(req: OperationalRequirements, sizing: SizingOutput, bom: SelectedBOM, aero: AeroStabilityOutput,
                     cad: CADArtifacts, assumptions: DesignAssumptions) -> FlightModel:
    """The flight model SITL flies, with the run's technology constants (the pusher installation factor)."""
    return build_flight_model(req, sizing, bom, aero, cad,
                              pusher_installation_factor=assumptions.pusher_efficiency_factor)


def _fail_unflown(req: OperationalRequirements, attempts: list[AttemptResult], params: pg.ParamSet,
                  notes: tuple[str, ...], out_dir: Path, is_quadplane: bool,
                  gust_thresholds: Optional[GustLimits]) -> NoReturn:
    """No nominal flight completed: still leave the generated (unverified) parameters, the script and the attempt
    log behind, then refuse."""
    (out_dir / REPORT_FILE).write_text(json.dumps(_report(attempts, None, params, None, gust_thresholds), indent=2))
    pg.write_param_file(params, out_dir / PARAM_FILE, header=_param_header(req, attempts[-1], notes))
    _write_rc_loss_script(out_dir, is_quadplane)
    raise SitlValidationError(f"no nominal SITL flight completed: {attempts[-1].error}")


def _retune(model: FlightModel, sizing: SizingOutput, bom: SelectedBOM, out_dir: Path, config: SitlConfig,
            max_attempts: int) -> tuple[list[AttemptResult], list[FlownAttempt], pg.ParamSet]:
    """Fly attempts until one passes, `next_gain_scale` stops or the attempts run out. An attempt that failed only on
    gust case errors is flown again at the same scale, up to GUST_ERROR_RETRIES times, before the loop stops.
    Returns every attempt, the flown ones (nominal log present) and the last parameter set."""
    band: StaticMarginBand = layouts.static_margin_band(sizing.airframe_layout)
    attempts: list[AttemptResult] = []
    flown: list[FlownAttempt] = []
    params: pg.ParamSet = {}
    scale: float = 1.0
    direction: int = DIRECTION_NONE
    retries_left: int = GUST_ERROR_RETRIES
    for index in range(max_attempts):
        params = pg.generate_params(model, sizing, bom, gain_scale=scale)
        result, log = _fly_cases(model, params, out_dir / "sitl" / f"attempt_{index + 1}", scale, config, band)
        attempts.append(result)
        if log is not None:
            flown.append((result, log, params, index + 1))
        if result.passed:
            break
        step = next_gain_scale(result, scale, direction)
        if step is None and retries_left > 0 and fails_on_gust_errors_only(result):
            retries_left -= 1  # the same scale again: the leg may fly this time
            continue
        if step is None:
            break
        scale, direction = step
    return attempts, flown, params


def generate_and_verify_fcs(req: OperationalRequirements, sizing: SizingOutput, bom: SelectedBOM,
                            aero: AeroStabilityOutput, cad: CADArtifacts, out_dir: Path,
                            assumptions: DesignAssumptions, config: SitlConfig = SitlConfig(),
                            max_attempts: int = MAX_ATTEMPTS) -> FCSArtifacts:
    """Generate ardupilot.param, fly it in SITL and retry with two-way gain steps (`next_gain_scale`).

    The loop ends when an attempt passes, a step would reverse or pass MAX_GAIN_SCALE, or attempts run out.
    Writes out_dir/ardupilot.param and out_dir/sitl_report.json for the shipped attempt: the passing one, else the
    least severe attempt whose nominal flight completed (R42, `_shipped_attempt`)."""
    if not sitl_available(config.binary):
        raise SitlUnavailableError(f"{config.binary} not found: run inside the ISR-Forge Docker image")
    model: FlightModel = fcs_flight_model(req, sizing, bom, aero, cad, assumptions)
    notes: tuple[str, ...] = pg.hardware_notes(sizing)
    said = estimate_note(model.aero)  # Task 13m / 13r: the gains rest on estimates (formulas, or the lattice's)
    if said is not None:
        notes = (*notes, said)
    attempts, flown, params = _retune(model, sizing, bom, out_dir, config, max_attempts)
    report_path: Path = out_dir / REPORT_FILE
    if not flown:
        _fail_unflown(req, attempts, params, notes, out_dir, model.is_quadplane,
                      _gust_thresholds(model, params, config))
    best, best_log, best_params, best_number = _shipped_attempt(flown)
    ff_cut = pg.roll_ff_factor(model, best.gain_scale)
    notes = (*notes, *((ff_note,) if (ff_note := roll_ff_note(ff_cut)) else ()))
    report_path.write_text(json.dumps(_report(attempts, best_log, best_params, best_number,
                                              _gust_thresholds(model, best_params, config)), indent=2))
    param_path: Path = pg.write_param_file(best_params, out_dir / PARAM_FILE, header=_param_header(req, best, notes))
    script_path: Path = _write_rc_loss_script(out_dir, model.is_quadplane)
    aileron = None if cad.avl is None else cad.avl.point("cruise").control("aileron")
    sensitivity = roll_gain_sensitivity(model, None if aileron is None else aileron.cl_roll, best.gain_scale)
    artifacts = _artifacts(best, len(attempts), param_path, report_path, script_path, config)
    return artifacts.model_copy(update={"roll_sensitivity": sensitivity,
                                        "roll_ff_factor": ff_cut if model.aero.from_avl else None})


def _artifacts(best: AttemptResult, attempts: int, param_path: Path, report_path: Path, script_path: Path,
               config: SitlConfig) -> FCSArtifacts:
    """The saved record of the shipped attempt; `gust_passed` is None when the gusts were not flown, and
    `gust_rating_flown_ms` is the rating a gust-rated design flew (None for the standard's gust)."""
    gusts_flown: bool = config.gust_cases
    if best.roll is None or best.pitch is None:  # score() always sets both; guard against future changes
        raise SitlValidationError("a scored SITL attempt is missing its step responses")
    gust_cases: tuple[GustCaseResult, ...] = _gust_case_results(best)
    return FCSArtifacts(param_path=str(param_path), sitl_report_path=str(report_path),
                        rc_loss_script_path=str(script_path), passed=best.passed,
                        roll_overshoot=best.roll.overshoot, pitch_overshoot=best.pitch.overshoot,
                        roll_settling_s=best.roll.settling_s, pitch_settling_s=best.pitch.settling_s,
                        roll_steady_state_error=best.roll.steady_state_error,
                        pitch_steady_state_error=best.pitch.steady_state_error,
                        max_transition_altitude_loss_m=best.transition_alt_loss_m, gain_scale=best.gain_scale,
                        attempts=attempts, governing_case=best.governing_case,
                        perturbation_cases=_case_results(best), gust_cases=gust_cases,
                        gust_passed=all(g.passed for g in gust_cases) if gusts_flown else None,
                        gust_rating_flown_ms=config.gust_rating_ms if gusts_flown else None)
