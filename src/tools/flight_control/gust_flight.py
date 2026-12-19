"""The AUTO straight leg flown with the gusts and the crosswind, and its scoring (spec 2026-12-16 gust-flutter).

After the doublets the pilot centres the sticks (SITL sets STICK_MIXING 0, so the response is the autopilot's alone),
uploads a straight leg ahead and flies it in AUTO. ArduPlane does not cross-track the first leg after entering AUTO (it
flies straight at the first waypoint from wherever it is: NTUN.XT stayed 0 on the 2026-12-19 G1 flight), so the
mission starts with a waypoint at the aircraft's own position, reached at once, and the measured leg is the second. Once settled it triggers, in order, the vertical
gust, the lateral gust and the steady crosswind (`wind.wind_events`), each after PRE_STEP_HOLD_S of steady flight and
held for its pulse + STEP_HOLD_S; the crosswind stays on to the end of the leg.

Scoring (spec "Flight-test pass criteria"): no stall and no loss of control, the peak bank and pitch within the
autopilot's own configured limits (ROLL_LIMIT_DEG, PTCH_LIM_MAX_DEG, PTCH_LIM_MIN_DEG), and the cross-track error and
altitude back within the existing settling time (runtime.MAX_SETTLING_S, the SRS 4.4 step criterion). A stall is
JSBSim's true alpha above the lift table's stall alpha after the pulse has ended; the in-pulse peak alpha is reported
(AEP-83 UL47.4 asks for the gust response to be characterised), not gated. Telemetry is in ArduPilot's boot clock,
the JSBSim truth in the bridge clock; each is windowed on its own clock's event start. Bridge time runs on across an
ArduPilot restart, so only the final restart epoch's truth and wind starts are scored.
"""

import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Callable, Final, Mapping, Optional, Sequence

import numpy as np
from pymavlink import mavutil

from src.tools.flight_control.flight_model import FlightModel
from src.tools.flight_control.flight_test import (CRUISE_SETTLE_S, MODE_TIMEOUT_S, PRE_STEP_HOLD_S, PWM_TRIM,
                                                  STEP_HOLD_S, FlightLog, Sample, SitlFlightError, SitlPilot)
from src.tools.flight_control.jsbsim_exporter import lift_table
from src.tools.flight_control.runtime import MAX_SETTLING_S
from src.tools.flight_control.sitl_bridge import EARTH_RADIUS_M
from src.tools.flight_control.step_metrics import SETTLING_BAND, StepAnalysisError
from src.tools.flight_control.wind import WindCase, WindEvent, wind_events

if TYPE_CHECKING:
    from src.tools.flight_control.sitl_bridge import BridgeStats

MAV_CMD_NAV_WAYPOINT: Final[int] = mavutil.mavlink.MAV_CMD_NAV_WAYPOINT
MAV_FRAME_GLOBAL: Final[int] = mavutil.mavlink.MAV_FRAME_GLOBAL  # mission item 0, home (ArduPilot rewrites it)
MAV_FRAME_GLOBAL_RELATIVE_ALT: Final[int] = mavutil.mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT
MAV_MISSION_ACCEPTED: Final[int] = mavutil.mavlink.MAV_MISSION_ACCEPTED
DEGE7_PER_DEG: Final[float] = 1e7  # MISSION_ITEM_INT x/y are degrees x 1e7 (MAVLink common)
HOME_SEQ: Final[int] = 0
LEG_START_SEQ: Final[int] = 1  # at the aircraft's position at upload, within any waypoint radius: reached at once
LEG_END_SEQ: Final[int] = 2
LEG_MISSION_ITEMS: Final[int] = 3  # home, the leg start and the leg end
STICK_CHANNELS: Final[tuple[int, int, int]] = (0, 1, 3)  # roll, pitch, yaw (0-based RC channels)
GUST_CASES: Final[tuple[WindCase, ...]] = ("vertical_gust", "lateral_gust", "crosswind")  # wind_events' order
NOT_FLOWN: Final[str] = "not flown"
NO_WIND_START: Final[str] = "no wind start in the final flight"


@dataclass(frozen=True)
class GustFlightFacts:
    """What the leg needs from the design: the mean chord (the gust length) and the airspeed it flies."""
    mean_chord_m: float
    airspeed_ms: float


@dataclass(frozen=True)
class WindEventRecord:
    """One triggered event: its start in the pilot's (ArduPilot boot) clock and, once matched, in the bridge's."""
    case: WindCase
    pilot_t_s: float
    bridge_t_s: Optional[float]
    duration_s: float


@dataclass(frozen=True)
class GustLimits:
    roll_limit_deg: float  # the autopilot's configured limits (the flown ROLL_LIMIT_DEG, PTCH_LIM_MAX/MIN_DEG)
    pitch_max_deg: float
    pitch_min_deg: float
    stall_alpha_deg: float  # the exported lift table's CL_max alpha
    recovery_s: float  # the existing settling time, runtime.MAX_SETTLING_S


@dataclass(frozen=True)
class GustCaseScore:
    case: WindCase
    peak_bank_deg: float
    peak_pitch_deg: float
    min_pitch_deg: float
    max_alpha_deg: float  # over the pulse and the hold: characterised, not gated
    stalled: bool  # true alpha above the stall alpha after the pulse
    track_recovery_s: float
    altitude_recovery_s: float
    passed: bool
    error: Optional[str] = None
    attitude_limit_exceeded: bool = False  # bank or pitch outside the limits

    @property
    def limit_exceeded(self) -> bool:
        """A loss-of-control failure: attitude outside the limits, a stall, or a case not flown or not scoreable."""
        return self.attitude_limit_exceeded or self.stalled or self.error is not None

    @property
    def recovery_only_failure(self) -> bool:
        return not self.passed and not self.limit_exceeded


# ------------------------------------------------------------------------------------------------ the leg ---
def leg_waypoint(lat_deg: float, lon_deg: float, heading_deg: float, distance_m: float) -> tuple[float, float]:
    """(lat, lon) `distance_m` ahead on `heading_deg`: flat earth, the inverse of `sitl_bridge.north_east_m`."""
    heading_rad: float = math.radians(heading_deg)
    north_m, east_m = distance_m * math.cos(heading_rad), distance_m * math.sin(heading_rad)
    return (lat_deg + math.degrees(north_m / EARTH_RADIUS_M),
            lon_deg + math.degrees(east_m / (EARTH_RADIUS_M * math.cos(math.radians(lat_deg)))))


def leg_duration_s(pulse_s: float) -> float:
    """The leg's flying time: the settle, then three events of hold + pulse + hold (existing figures only)."""
    return CRUISE_SETTLE_S + len(GUST_CASES) * (PRE_STEP_HOLD_S + pulse_s + STEP_HOLD_S)


def _send_item(pilot: SitlPilot, seq: int, start: tuple[float, float], end: tuple[float, float],
               alt_m: float) -> None:
    conn = pilot.connection
    lat, lon = end if seq == LEG_END_SEQ else start
    frame: int = MAV_FRAME_GLOBAL if seq == HOME_SEQ else MAV_FRAME_GLOBAL_RELATIVE_ALT
    z: float = 0.0 if seq == HOME_SEQ else alt_m
    conn.mav.mission_item_int_send(conn.target_system, conn.target_component, seq, frame, MAV_CMD_NAV_WAYPOINT,
                                   0, 1, 0.0, 0.0, 0.0, 0.0, round(lat * DEGE7_PER_DEG), round(lon * DEGE7_PER_DEG), z)


def upload_leg(pilot: SitlPilot, waypoint: tuple[float, float], alt_m: float) -> None:
    """Upload home and the leg, from the aircraft's position to `waypoint`, as two NAV_WAYPOINTs at `alt_m` above
    home: MISSION_COUNT, then a MISSION_ITEM_INT for each MISSION_REQUEST(_INT). Raises SitlFlightError on a refusal
    or with no MISSION_ACK within MODE_TIMEOUT_S."""
    conn = pilot.connection
    start: tuple[float, float] = (pilot.lat_deg, pilot.lon_deg)
    pilot.mission_request = pilot.mission_ack = None  # an earlier acknowledgement is not this upload's
    deadline_s: float = pilot.t_s + MODE_TIMEOUT_S
    conn.mav.mission_count_send(conn.target_system, conn.target_component, LEG_MISSION_ITEMS)
    while pilot.mission_ack is None:
        pilot.require(max(0.0, deadline_s - pilot.t_s),
                      lambda: pilot.mission_request is not None or pilot.mission_ack is not None,
                      "the gust-leg mission upload")
        if pilot.mission_request is None:
            continue
        seq: int = pilot.mission_request
        pilot.mission_request = None
        if not HOME_SEQ <= seq < LEG_MISSION_ITEMS:
            raise SitlFlightError(f"the gust-leg mission upload: ArduPilot asked for item {seq} of "
                                  f"{LEG_MISSION_ITEMS}")
        _send_item(pilot, seq, start, waypoint, alt_m)
    if pilot.mission_ack != MAV_MISSION_ACCEPTED:
        raise SitlFlightError(f"ArduPilot refused the gust-leg mission (MISSION_ACK type {pilot.mission_ack})")


def fly_gust_leg(pilot: SitlPilot, params: Mapping[str, float], facts: GustFlightFacts,
                 trigger: Callable[[WindEvent], None]) -> None:
    """Fly the AUTO leg straight ahead and trigger the vertical gust, the lateral gust, then the crosswind (which
    stays on), recording each in `pilot.log.wind_events`. The leg is AIRSPEED_MAX x `leg_duration_s` long: the wind
    is across the leg, so the along-track ground speed cannot exceed AIRSPEED_MAX."""
    for channel in STICK_CHANNELS:
        pilot.rc[channel] = PWM_TRIM
    events = wind_events(pilot.heading_deg, facts.mean_chord_m, facts.airspeed_ms)
    distance_m: float = params["AIRSPEED_MAX"] * leg_duration_s(max(e.duration_s for e in events))
    upload_leg(pilot, leg_waypoint(pilot.lat_deg, pilot.lon_deg, pilot.heading_deg, distance_m), pilot.alt_m)
    pilot.set_mode("AUTO")
    pilot.wait(CRUISE_SETTLE_S)
    for event in events:
        pilot.wait(PRE_STEP_HOLD_S)
        trigger(event)
        pilot.log.wind_events.append(WindEventRecord(event.case, pilot.t_s, None, event.duration_s))
        pilot.wait(event.duration_s + STEP_HOLD_S)


def copy_bridge_record(log: FlightLog, stats: "BridgeStats") -> None:
    """Copy the bridge's truth log, wind starts and restart-epoch marks into the flight log for scoring, and give
    each recorded event its start in bridge time (the final flight's; None if the bridge never started it)."""
    log.truth = list(stats.truth)
    log.wind_starts = list(stats.wind_starts)
    log.truth_epoch_starts = list(stats.truth_epoch_starts)
    starts = _final_epoch(log)[1]
    log.wind_events = [replace(r, bridge_t_s=_bridge_start(starts, r.case)) for r in log.wind_events]


# -------------------------------------------------------------------------------------------- the scoring ---
def gust_limits(params: Mapping[str, float], model: FlightModel) -> GustLimits:
    alphas_rad, cls = lift_table(model)
    return GustLimits(roll_limit_deg=params["ROLL_LIMIT_DEG"], pitch_max_deg=params["PTCH_LIM_MAX_DEG"],
                      pitch_min_deg=params["PTCH_LIM_MIN_DEG"],
                      stall_alpha_deg=math.degrees(alphas_rad[cls.index(max(cls))]), recovery_s=MAX_SETTLING_S)


def recovery_time_s(times_s: Sequence[float], values: Sequence[float], onset_t_s: float, end_t_s: float,
                    window_s: float) -> float:
    """Time from the pulse end `end_t_s` until the response last comes back into its band, over the samples from
    `onset_t_s` to `end_t_s + window_s`. The excursion is from the mean over the PRE_STEP_HOLD_S before the onset;
    the band is SETTLING_BAND x the peak excursion, or the pre-event peak-to-peak if wider (the noise floor).
    `window_s` if it is still outside at the end, 0.0 if it never leaves the band."""
    t = np.asarray(times_s, dtype=float)
    y = np.asarray(values, dtype=float)
    pre = (t >= onset_t_s - PRE_STEP_HOLD_S) & (t < onset_t_s)
    win = (t >= onset_t_s) & (t <= end_t_s + window_s)
    if pre.sum() < 2 or win.sum() < 2:
        raise StepAnalysisError(f"not enough samples around the event at t={onset_t_s:.2f} s")
    excursion: np.ndarray = np.abs(y[win] - float(y[pre].mean()))
    band: float = max(SETTLING_BAND * float(excursion.max()), float(np.ptp(y[pre])))
    outside: np.ndarray = excursion > band
    if not outside.any():
        return 0.0
    if outside[-1]:
        return window_s
    back_t_s: float = float(t[win][np.nonzero(outside)[0][-1] + 1])
    return max(0.0, back_t_s - end_t_s)


def _failed(case: WindCase, error: str) -> GustCaseScore:
    return GustCaseScore(case, 0.0, 0.0, 0.0, 0.0, False, 0.0, 0.0, passed=False, error=error)


def _final_epoch(log: FlightLog) -> tuple[list[dict[str, float]], list[tuple[str, float]]]:
    """The truth samples and wind starts of the last restart epoch (the flight the pilot flew)."""
    epoch: int = len(log.truth_epoch_starts)
    first: int = log.truth_epoch_starts[-1] if log.truth_epoch_starts else 0
    return log.truth[first:], [(case, t_s) for case, t_s, start_epoch in log.wind_starts if start_epoch == epoch]


def _bridge_start(starts: Sequence[tuple[str, float]], case: WindCase) -> Optional[float]:
    return next((t_s for started, t_s in starts if started == case), None)


def _alpha_peaks(truth: Sequence[Mapping[str, float]], start_s: float, end_s: float,
                 stall_alpha_deg: float) -> tuple[float, bool]:
    """(max alpha over the pulse and hold, whether alpha exceeds the stall alpha after the pulse) in bridge time."""
    window = [(s["t_s"], s["alpha_deg"]) for s in truth if start_s <= s["t_s"] <= end_s + STEP_HOLD_S]
    if not window:
        raise StepAnalysisError(f"no JSBSim truth over the event at bridge t={start_s:.2f} s")
    return max(a for _, a in window), any(a > stall_alpha_deg for t, a in window if t > end_s)


def _score_case(samples: Sequence[Sample], record: WindEventRecord, bridge_t_s: float,
                truth: Sequence[Mapping[str, float]], limits: GustLimits) -> GustCaseScore:
    end_s: float = record.pilot_t_s + record.duration_s
    window = [s for s in samples if record.pilot_t_s <= s.t_s <= end_s + STEP_HOLD_S]
    if not window:
        raise StepAnalysisError(f"no telemetry over the {record.case} at t={record.pilot_t_s:.2f} s")
    max_alpha, stalled = _alpha_peaks(truth, bridge_t_s, bridge_t_s + record.duration_s, limits.stall_alpha_deg)
    times: list[float] = [s.t_s for s in samples]
    track: float = recovery_time_s(times, [s.xtrack_m for s in samples], record.pilot_t_s, end_s, STEP_HOLD_S)
    altitude: float = recovery_time_s(times, [s.alt_m for s in samples], record.pilot_t_s, end_s, STEP_HOLD_S)
    peak_bank: float = max(abs(s.roll_deg) for s in window)
    peak_pitch, min_pitch = max(s.pitch_deg for s in window), min(s.pitch_deg for s in window)
    attitude_exceeded: bool = (peak_bank > limits.roll_limit_deg or peak_pitch > limits.pitch_max_deg
                               or min_pitch < limits.pitch_min_deg)
    passed: bool = (not attitude_exceeded and not stalled and track <= limits.recovery_s
                    and altitude <= limits.recovery_s)
    return GustCaseScore(record.case, peak_bank, peak_pitch, min_pitch, max_alpha, stalled, track, altitude,
                         passed=passed, attitude_limit_exceeded=attitude_exceeded)


def score_gust_cases(log: FlightLog, limits: GustLimits) -> tuple[GustCaseScore, ...]:
    """One score per case in flight order; a case the flight never reached fails with error "not flown"."""
    truth, starts = _final_epoch(log)
    scores: list[GustCaseScore] = []
    for case in GUST_CASES:
        record: Optional[WindEventRecord] = next((r for r in log.wind_events if r.case == case), None)
        bridge_t_s: Optional[float] = _bridge_start(starts, case)
        if record is None:
            scores.append(_failed(case, NOT_FLOWN))
        elif bridge_t_s is None:
            scores.append(_failed(case, NO_WIND_START))
        else:
            try:
                scores.append(_score_case(log.samples, record, bridge_t_s, truth, limits))
            except StepAnalysisError as exc:
                scores.append(_failed(case, str(exc)))
    return tuple(scores)
