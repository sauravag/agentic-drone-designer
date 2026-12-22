"""The AUTO straight leg flown with the CS-VLA 1-cosine gusts and the crosswind, and its scoring (Task 13).

Fake MAVLink connections (as in tests/test_sitl_validation.py) drive the real SitlPilot for the mission upload and
the telemetry; a duck-typed scripted pilot flies the leg in simulation time. The `docker` test flies the saved G1
design in ArduPilot SITL with the gusts on and checks that ArduPilot's own airspeed sees the gust:
    docker run ... python -m pytest -q tests/test_gust_flight.py
"""

import json
import math
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Final, Optional, get_args

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.tools.flight_control import flight_test as ft
from src.tools.flight_control import gust_flight as gf
from src.tools.flight_control import param_generator as pg
from src.tools.flight_control.flight_model import build_flight_model
from src.tools.flight_control.jsbsim_exporter import lift_table
from src.tools.flight_control.runtime import MAX_SETTLING_S
from src.tools.flight_control.sitl_bridge import north_east_m
from src.tools.flight_control.wind import WindCase, WindEvent, gust_duration_s, wind_events
from tests.test_flight_control import load_design

HOME_LAT_DEG: Final[float] = -35.36  # sitl_bridge.Home (ArduPilot's CMAC autotest site)
HOME_LON_DEG: Final[float] = 149.16
ATTITUDE_STEP_MS: Final[int] = 40  # 25 Hz, flight_test.MESSAGE_INTERVALS_US
SCRIPTED_STEP_S: Final[float] = 0.04
LEG_PARAMS: Final[dict[str, float]] = {"AIRSPEED_MIN": 13.0, "AIRSPEED_MAX": 21.4, "AIRSPEED_CRUISE": 18.0,
                                       "ROLL_LIMIT_DEG": 45.0, "PTCH_LIM_MAX_DEG": 20.0, "PTCH_LIM_MIN_DEG": -20.0}
FACTS: Final[gf.GustFlightFacts] = gf.GustFlightFacts(mean_chord_m=0.1691, airspeed_ms=18.0)  # saved G1 (Task 12)
LIMITS: Final[gf.GustLimits] = gf.GustLimits(roll_limit_deg=45.0, pitch_max_deg=20.0, pitch_min_deg=-20.0,
                                             stall_alpha_deg=12.0, recovery_s=MAX_SETTLING_S)
PULSE_S: Final[float] = gust_duration_s(FACTS.mean_chord_m, FACTS.airspeed_ms)


def _north_east(lat_deg: float, lon_deg: float) -> tuple[float, float]:
    return north_east_m(math.radians(lat_deg), math.radians(lon_deg), math.radians(HOME_LAT_DEG),
                        math.radians(HOME_LON_DEG))


# ------------------------------------------------------------------------------------------------ the leg ---
def test_leg_waypoint_lies_ahead_on_the_heading() -> None:
    lat, lon = gf.leg_waypoint(HOME_LAT_DEG, HOME_LON_DEG, 90.0, 500.0)
    assert lat == pytest.approx(HOME_LAT_DEG, abs=1e-12)
    north, east = _north_east(lat, lon)
    assert abs(north) < 0.1 and abs(east - 500.0) < 0.1
    north, east = _north_east(*gf.leg_waypoint(HOME_LAT_DEG, HOME_LON_DEG, 0.0, 500.0))
    assert abs(north - 500.0) < 0.1 and abs(east) < 0.1


class _ScriptedPilot:
    """Duck-typed SitlPilot flying straight and level at `heading_deg` in simulation time."""

    def __init__(self, heading_deg: float = 30.0) -> None:
        self.t_s, self.alt_m = 100.0, 60.0
        self.lat_deg, self.lon_deg, self.heading_deg = HOME_LAT_DEG, HOME_LON_DEG, heading_deg
        self.has_position = True
        self.rc: list[int] = [1700, 1300, 1450, 1600]
        self.log = ft.FlightLog()
        self.modes: list[tuple[float, str]] = []

    def wait(self, sim_seconds: float, until: Optional[Callable[[], bool]] = None, what: str = "") -> bool:
        start: float = self.t_s
        while self.t_s - start < sim_seconds - 1e-9:
            if until is not None and until():
                return True
            self.t_s += SCRIPTED_STEP_S
        return until is None

    def set_rc(self, channel: int, pwm: int) -> float:
        self.rc[channel] = pwm
        self.t_s += SCRIPTED_STEP_S
        return self.t_s

    def set_mode(self, name: str) -> None:
        self.modes.append((self.t_s, name))


def _fly_scripted_leg(monkeypatch: pytest.MonkeyPatch) -> tuple[_ScriptedPilot, list[tuple[float, WindEvent]],
                                                                 list[tuple[tuple[float, float], float]]]:
    pilot = _ScriptedPilot()
    triggers: list[tuple[float, WindEvent]] = []
    uploads: list[tuple[tuple[float, float], float]] = []
    monkeypatch.setattr(gf, "upload_leg", lambda p, waypoint, alt_m: uploads.append((waypoint, alt_m)))
    gf.fly_gust_leg(pilot, LEG_PARAMS, FACTS, lambda event: triggers.append((pilot.t_s, event)))
    return pilot, triggers, uploads


def test_leg_is_long_enough_at_the_max_airspeed(monkeypatch: pytest.MonkeyPatch) -> None:
    expected_s: float = ft.CRUISE_SETTLE_S + 3 * (ft.PRE_STEP_HOLD_S + PULSE_S + ft.STEP_HOLD_S)
    assert gf.leg_duration_s(PULSE_S) == pytest.approx(expected_s)
    pilot, _, uploads = _fly_scripted_leg(monkeypatch)
    (lat, lon), alt_m = uploads[0]
    north, east = _north_east(lat, lon)
    assert math.hypot(north, east) == pytest.approx(LEG_PARAMS["AIRSPEED_MAX"] * expected_s, abs=0.1)
    assert math.degrees(math.atan2(east, north)) == pytest.approx(30.0, abs=1e-6) and alt_m == 60.0
    auto_t_s: float = next(t for t, mode in pilot.modes if mode == "AUTO")
    assert pilot.t_s - auto_t_s <= expected_s  # the whole sequence fits in the leg at the max airspeed


def test_gust_leg_triggers_vertical_lateral_then_crosswind_and_records_them(monkeypatch: pytest.MonkeyPatch) -> None:
    pilot, triggers, _ = _fly_scripted_leg(monkeypatch)
    assert pilot.rc[0] == pilot.rc[1] == pilot.rc[3] == ft.PWM_TRIM  # sticks centred: the autopilot alone flies
    assert [mode for _, mode in pilot.modes] == ["AUTO"]
    events = wind_events(30.0, FACTS.mean_chord_m, FACTS.airspeed_ms)
    assert [event for _, event in triggers] == list(events)  # vertical, lateral, crosswind; the crosswind stays on
    auto_t_s: float = pilot.modes[0][0]
    first_s: float = auto_t_s + ft.CRUISE_SETTLE_S + ft.PRE_STEP_HOLD_S
    gap_s: float = PULSE_S + ft.STEP_HOLD_S + ft.PRE_STEP_HOLD_S
    assert [t for t, _ in triggers] == pytest.approx([first_s, first_s + gap_s, first_s + 2 * gap_s], abs=0.05)
    assert pilot.log.wind_events == [gf.WindEventRecord(e.case, t, None, e.duration_s) for t, e in triggers]
    assert pilot.t_s == pytest.approx(triggers[-1][0] + ft.STEP_HOLD_S, abs=0.05)


def test_the_leg_refuses_to_fly_without_a_position_fix(monkeypatch: pytest.MonkeyPatch) -> None:
    pilot = _ScriptedPilot()
    pilot.has_position = False  # no GLOBAL_POSITION_INT yet: lat/lon would be 0, 0
    monkeypatch.setattr(gf, "upload_leg", lambda *a: pytest.fail("uploaded a leg with no position"))
    with pytest.raises(ft.SitlFlightError, match="no position"):
        gf.fly_gust_leg(pilot, LEG_PARAMS, FACTS, lambda event: None)


# --------------------------------------------------------------------------------------- the mission upload ---
def _message(kind: str, **fields: Any) -> Any:
    return SimpleNamespace(get_type=lambda: kind, **fields)


class _MissionConnection:
    """A pymavlink stand-in: ATTITUDE at 25 Hz, and the vehicle side of the mission protocol. `ack` is the
    MISSION_ACK type after the last item (None: never acknowledges); seq 0 and the last are requested with
    MISSION_REQUEST_INT, the others with the older MISSION_REQUEST, as ArduPilot may use either. `extra` messages
    arrive first."""
    target_system = target_component = 1

    def __init__(self, ack: Optional[int] = 0, extra: tuple[Any, ...] = ()) -> None:
        self.ack, self.boot_ms = ack, 0
        self.queue: list[Any] = list(extra)
        self.sent: list[tuple[str, tuple[Any, ...]]] = []
        self.mav = SimpleNamespace(rc_channels_override_send=lambda *a: None,
                                   mission_count_send=self._count, mission_item_int_send=self._item)

    def _count(self, *args: Any) -> None:
        self.sent.append(("count", args))
        self.queue.append(_message("MISSION_REQUEST_INT", seq=0))

    def _item(self, *args: Any) -> None:
        self.sent.append(("item", args))
        count: int = self.sent[0][1][2]
        seq: int = args[2] + 1
        if seq < count:
            self.queue.append(_message("MISSION_REQUEST_INT" if seq == count - 1 else "MISSION_REQUEST", seq=seq))
        elif self.ack is not None:
            self.queue.append(_message("MISSION_ACK", type=self.ack))

    def recv_match(self, blocking: bool = False, timeout: float = 0.0) -> Any:
        if self.queue:
            return self.queue.pop(0)
        if not blocking:
            return None
        self.boot_ms += ATTITUDE_STEP_MS
        return _message("ATTITUDE", time_boot_ms=self.boot_ms, roll=0.0, pitch=0.0)


def test_upload_answers_every_request_then_returns_on_ack() -> None:
    # ArduPlane does not cross-track the first leg after entering AUTO (it flies straight at the first waypoint from
    # wherever it is; NTUN.XT stayed 0 on the 2026-12-19 G1 flight), so the leg runs from a waypoint at the aircraft's
    # position (reached at once) to the leg end: the measured leg is the tracked second one.
    conn = _MissionConnection()
    pilot = ft.SitlPilot(conn)
    pilot.lat_deg, pilot.lon_deg = HOME_LAT_DEG, HOME_LON_DEG
    gf.upload_leg(pilot, (-35.35, 149.17), 55.0)
    assert [kind for kind, _ in conn.sent] == ["count", "item", "item", "item"]
    assert conn.sent[0][1][2] == 3  # home, the leg start and the leg end
    home, start, end = (args for _, args in conn.sent[1:])
    assert (home[2], start[2], end[2]) == (0, 1, 2)
    for item in (start, end):
        assert item[4] == gf.MAV_CMD_NAV_WAYPOINT and item[3] == gf.MAV_FRAME_GLOBAL_RELATIVE_ALT
    assert (start[11], start[12], start[13]) == (round(HOME_LAT_DEG * 1e7), round(HOME_LON_DEG * 1e7), 55.0)
    assert (end[11], end[12], end[13]) == (round(-35.35 * 1e7), round(149.17 * 1e7), 55.0)


@pytest.mark.parametrize("ack, match", [(1, "refused"), (None, "timed out")])
def test_a_refused_or_silent_upload_is_a_readable_flight_error(ack: Optional[int], match: str) -> None:
    pilot = ft.SitlPilot(_MissionConnection(ack=ack))
    with pytest.raises(ft.SitlFlightError, match=match):
        gf.upload_leg(pilot, (-35.35, 149.17), 55.0)


def test_a_stale_ack_before_the_upload_is_ignored() -> None:
    pilot = ft.SitlPilot(_MissionConnection(ack=None, extra=(_message("MISSION_ACK", type=0),)))
    pilot.pump()  # the stale acknowledgement arrives before the upload starts
    with pytest.raises(ft.SitlFlightError, match="timed out"):
        gf.upload_leg(pilot, (-35.35, 149.17), 55.0)


def test_the_pilot_keeps_position_heading_and_cross_track() -> None:
    conn = _MissionConnection(extra=(
        _message("GLOBAL_POSITION_INT", lat=-353600000, lon=1491600000, relative_alt=42_000, hdg=9_000),
        _message("NAV_CONTROLLER_OUTPUT", nav_roll=1.0, nav_pitch=2.0, xtrack_error=-3.5),
        _message("ATTITUDE", time_boot_ms=1_000, roll=0.0, pitch=0.0)))
    pilot = ft.SitlPilot(conn)
    assert not pilot.has_position
    pilot.pump()
    assert pilot.has_position
    assert (pilot.lat_deg, pilot.lon_deg, pilot.heading_deg) == (pytest.approx(-35.36), pytest.approx(149.16), 90.0)
    assert pilot.log.samples[-1].xtrack_m == -3.5 and pilot.log.samples[-1].alt_m == 42.0


# ------------------------------------------------------------------------------------------- the recovery ---
def _series(f: Callable[[float], float], start_s: float = 0.0, end_s: float = 20.0) -> tuple[list[float], list[float]]:
    times: list[float] = [start_s + i * SCRIPTED_STEP_S for i in range(round((end_s - start_s) / SCRIPTED_STEP_S))]
    return times, [f(t) for t in times]


def test_recovery_time_uses_the_band_and_the_noise_floor() -> None:
    onset, end, tau = 10.0, 10.25, 0.5
    times, decay = _series(lambda t: 0.0 if t < onset else 5.0 * math.exp(-max(0.0, t - end) / tau))
    # band = 5 % of the 5 m peak: the decay leaves it last at tau ln(20) after the pulse end
    assert gf.recovery_time_s(times, decay, onset, end, ft.STEP_HOLD_S) == pytest.approx(tau * math.log(20), abs=0.05)
    noise = [0.1 * (-1) ** i for i in range(len(times))]  # +-0.1 everywhere: inside the pre-event peak-to-peak
    assert gf.recovery_time_s(times, noise, onset, end, ft.STEP_HOLD_S) == 0.0
    _, offset = _series(lambda t: 0.0 if t < onset else 5.0)  # never comes back
    assert gf.recovery_time_s(times, offset, onset, end, ft.STEP_HOLD_S) == ft.STEP_HOLD_S
    assert gf.characterise_recovery(times, offset, onset, end, ft.STEP_HOLD_S) == gf.RecoveryCharacter(
        ft.STEP_HOLD_S, settled=False, residual=5.0)
    settled = gf.characterise_recovery(times, decay, onset, end, ft.STEP_HOLD_S)
    last_in_window: float = max(t for t in times if t <= end + ft.STEP_HOLD_S)
    assert settled.settled and settled.residual == pytest.approx(5.0 * math.exp(-(last_in_window - end) / tau))


# --------------------------------------------------------------------------------------------- the scoring ---
BRIDGE_OFFSET_S: Final[float] = 0.7  # bridge (JSBSim) clock minus ArduPilot's boot clock: the two clocks differ
CASE_ONSETS: Final[dict[str, float]] = {"vertical_gust": 20.0, "lateral_gust": 32.0, "crosswind": 44.0}


def _gust_log(bank: Callable[[float], float] = lambda t: 0.0, alpha: Callable[[float], float] = lambda t: 4.0,
              xtrack: Callable[[float], float] = lambda t: 0.0, cases: tuple[str, ...] = tuple(CASE_ONSETS),
              starts_epoch: int = 0) -> ft.FlightLog:
    """A clean leg: level, no cross-track, constant altitude and alpha; telemetry in pilot time, truth in bridge
    time; each gust's pulse is PULSE_S long (the crosswind's 0)."""
    log = ft.FlightLog()
    for t in _series(lambda t: t, 0.0, 60.0)[0]:
        log.samples.append(ft.Sample(t, bank(t), 2.0, 0.0, 2.0, 60.0, 18.0, 45.0, xtrack_m=xtrack(t)))
        log.truth.append({"t_s": t + BRIDGE_OFFSET_S, "alpha_deg": alpha(t)})
    for case in cases:
        log.wind_events.append(gf.WindEventRecord(case, CASE_ONSETS[case], None,
                                                  0.0 if case == "crosswind" else PULSE_S))
        log.wind_starts.append((case, CASE_ONSETS[case] + BRIDGE_OFFSET_S, starts_epoch))
    return log


def _case(scores: tuple[gf.GustCaseScore, ...], case: str) -> gf.GustCaseScore:
    return next(s for s in scores if s.case == case)


def test_a_clean_leg_passes_every_case() -> None:
    scores = gf.score_gust_cases(_gust_log(), LIMITS)
    assert [s.case for s in scores] == ["vertical_gust", "lateral_gust", "crosswind"]
    assert gf.GUST_CASES == get_args(WindCase)  # one list of cases, wind.py's
    assert all(s.passed and not s.limit_exceeded for s in scores)
    assert all(s.track_settled and s.altitude_settled and s.time_above_stall_s == 0.0 for s in scores)


def test_an_in_pulse_alpha_peak_is_reported_not_a_stall() -> None:
    onset: float = CASE_ONSETS["vertical_gust"]
    scores = gf.score_gust_cases(_gust_log(alpha=lambda t: 25.0 if onset < t < onset + PULSE_S else 4.0), LIMITS)
    vertical = _case(scores, "vertical_gust")
    assert vertical.max_alpha_deg == 25.0 and not vertical.stalled and vertical.passed


# Ruling 2026-12-19 (user): "Gate on safety, report the rest". A case fails only on (a) attitude beyond the flown
# limits or (b) a sustained stall, alpha still above the stall alpha at the end of the window; the rest is reported.
G1_STALL_ALPHA_DEG: Final[float] = 8.892144368038533  # gust_limits for the saved G1 (Docker run 2026-12-19)
G1_REBOUND_PEAK_DEG: Final[float] = 12.24  # G1 vertical gust's short-period rebound, truth 0.2-0.4 s after pulse
G1_REBOUND_S: Final[tuple[float, float]] = (0.2, 0.4)


def test_the_g1_post_pulse_stall_overshoot_is_reported_and_passes() -> None:
    end: float = CASE_ONSETS["vertical_gust"] + PULSE_S
    rebound = lambda t: G1_REBOUND_PEAK_DEG if end + G1_REBOUND_S[0] <= t < end + G1_REBOUND_S[1] else 4.0  # noqa: E731
    scores = gf.score_gust_cases(_gust_log(alpha=rebound), replace(LIMITS, stall_alpha_deg=G1_STALL_ALPHA_DEG))
    vertical = _case(scores, "vertical_gust")
    assert vertical.passed and not vertical.stalled and not vertical.limit_exceeded
    assert vertical.post_pulse_peak_alpha_deg == G1_REBOUND_PEAK_DEG
    assert vertical.time_above_stall_s == pytest.approx(G1_REBOUND_S[1] - G1_REBOUND_S[0], abs=SCRIPTED_STEP_S)


def test_a_stall_still_there_at_the_end_of_the_window_fails() -> None:
    end: float = CASE_ONSETS["vertical_gust"] + PULSE_S
    scores = gf.score_gust_cases(_gust_log(alpha=lambda t: 14.0 if t > end + 1.0 else 4.0), LIMITS)
    vertical = _case(scores, "vertical_gust")
    assert vertical.stalled and not vertical.passed and vertical.limit_exceeded
    assert vertical.time_above_stall_s == pytest.approx(ft.STEP_HOLD_S - 1.0, abs=2 * SCRIPTED_STEP_S)


def test_bank_beyond_the_roll_limit_fails_the_case() -> None:
    onset: float = CASE_ONSETS["lateral_gust"]
    scores = gf.score_gust_cases(_gust_log(bank=lambda t: -50.0 if onset + 0.5 < t < onset + 0.6 else 0.0), LIMITS)
    lateral = _case(scores, "lateral_gust")
    assert lateral.peak_bank_deg == 50.0 and lateral.attitude_limit_exceeded and lateral.limit_exceeded
    assert not lateral.passed and not lateral.stalled
    assert _case(scores, "vertical_gust").passed


def test_slow_track_recovery_is_reported_not_failed() -> None:
    onset: float = CASE_ONSETS["crosswind"]
    scores = gf.score_gust_cases(_gust_log(xtrack=lambda t: 0.0 if t < onset else 8.0 * math.exp(-(t - onset) / 2.0)),
                                 LIMITS)
    crosswind = _case(scores, "crosswind")
    assert crosswind.track_recovery_s == pytest.approx(2.0 * math.log(20), abs=0.05)  # ~6 s > MAX_SETTLING_S
    assert crosswind.passed and not crosswind.limit_exceeded


def test_a_track_that_never_settles_is_reported_with_its_residual_and_passes() -> None:
    onset: float = CASE_ONSETS["crosswind"]
    scores = gf.score_gust_cases(_gust_log(xtrack=lambda t: 0.0 if t < onset else 5.0), LIMITS)
    crosswind = _case(scores, "crosswind")
    assert crosswind.track_recovery_s == ft.STEP_HOLD_S and not crosswind.track_settled
    assert crosswind.track_residual_m == 5.0 and crosswind.passed


@pytest.mark.parametrize("cut", ["truth", "telemetry"])
def test_a_log_that_stops_inside_the_window_is_an_error_not_a_score(cut: str) -> None:
    # A flight log that ends mid-window cannot show a stall still there at the window's end: the case fails with
    # an error instead of being scored on the part it has.
    log = _gust_log()
    stop_s: float = CASE_ONSETS["crosswind"] + ft.STEP_HOLD_S / 2
    if cut == "truth":
        log.truth[:] = [s for s in log.truth if s["t_s"] <= stop_s + BRIDGE_OFFSET_S]
    else:
        log.samples[:] = [s for s in log.samples if s.t_s <= stop_s]
    crosswind = _case(gf.score_gust_cases(log, LIMITS), "crosswind")
    assert crosswind.error is not None and "window not complete" in crosswind.error and not crosswind.passed
    assert _case(gf.score_gust_cases(log, LIMITS), "lateral_gust").passed  # earlier windows are whole


def test_a_dropped_packet_at_the_window_end_still_leaves_a_complete_window() -> None:
    # One ATTITUDE packet lost just before the crosswind window ends: the last in-window sample is two intervals
    # short of the end, more than the mean spacing, but the log runs on past the end, so the window is whole.
    log = _gust_log()
    window_end_s: float = CASE_ONSETS["crosswind"] + ft.STEP_HOLD_S
    dropped = [s for s in log.samples if window_end_s - 1.5 * SCRIPTED_STEP_S < s.t_s <= window_end_s]
    log.samples[:] = [s for s in log.samples if s not in dropped]
    last_in_window: float = max(s.t_s for s in log.samples if s.t_s <= window_end_s)
    assert window_end_s - last_in_window > SCRIPTED_STEP_S  # beyond one mean interval
    crosswind = _case(gf.score_gust_cases(log, LIMITS), "crosswind")
    assert crosswind.error is None and crosswind.passed


def test_a_case_with_an_error_fails_without_claiming_a_limit() -> None:
    # Ruling (review M1): limit_exceeded is (a) attitude or (b) a sustained stall only; an unflown case fails through
    # passed/error, since no retune fixes a flight that never flew.
    case = _case(gf.score_gust_cases(_gust_log(cases=("vertical_gust",)), LIMITS), "crosswind")
    assert case.error == "not flown" and not case.passed and not case.limit_exceeded


def test_an_event_never_reached_scores_as_not_flown() -> None:
    scores = gf.score_gust_cases(_gust_log(cases=("vertical_gust",)), LIMITS)
    assert [s.case for s in scores] == ["vertical_gust", "lateral_gust", "crosswind"]
    for missing in ("lateral_gust", "crosswind"):
        case = _case(scores, missing)
        assert case.error == "not flown" and not case.passed


def test_only_the_final_restart_epoch_is_scored() -> None:
    # JSBSim's clock runs on across an ArduPilot restart and the truth log keeps the earlier flight: an earlier
    # epoch's samples (a stall right where the final flight's vertical gust is) and starts must not be scored.
    log = _gust_log(starts_epoch=1)
    early = [{"t_s": t + BRIDGE_OFFSET_S, "alpha_deg": 30.0} for t in _series(lambda t: t, 0.0, 60.0)[0]]
    log.truth[:0] = early
    log.truth_epoch_starts.append(len(early))
    log.wind_starts.insert(0, ("vertical_gust", CASE_ONSETS["vertical_gust"] + 5.0, 0))
    scores = gf.score_gust_cases(log, LIMITS)
    assert all(s.passed for s in scores) and _case(scores, "vertical_gust").max_alpha_deg == 4.0
    log.wind_starts[:] = [start for start in log.wind_starts if start[2] == 0]  # the final flight started none
    assert _case(gf.score_gust_cases(log, LIMITS), "vertical_gust").error == "no wind start in the final flight"


def test_the_bridge_marks_where_each_restart_epoch_starts_in_the_truth(tmp_path: Path) -> None:
    pytest.importorskip("jsbsim")
    from tests.test_sitl_wind import _bridge, _frame
    bridge = _bridge(build_flight_model(*load_design("g1")), tmp_path)
    for n in range(1, 41):
        _frame(bridge, n)
    before: int = len(bridge.stats.truth)
    _frame(bridge, 1)  # ArduPilot restarted
    assert bridge.stats.resets == 1 and bridge.stats.truth_epoch_starts == [before]
    log = ft.FlightLog()
    gf.copy_bridge_record(log, bridge.stats)
    assert log.truth == bridge.stats.truth and log.truth is not bridge.stats.truth
    assert log.truth_epoch_starts == [before] and log.wind_starts == bridge.stats.wind_starts


def test_gust_limits_come_from_the_flown_params_and_the_lift_table() -> None:
    model = build_flight_model(*load_design("g1"))
    limits = gf.gust_limits(LEG_PARAMS, model)
    alphas, cls = lift_table(model)
    assert limits.stall_alpha_deg == pytest.approx(math.degrees(alphas[cls.index(max(cls))]))
    assert (limits.roll_limit_deg, limits.pitch_max_deg, limits.pitch_min_deg) == (45.0, 20.0, -20.0)
    assert limits.recovery_s == MAX_SETTLING_S


# ----------------------------------------------------------------------------------- the acceptance flight ---
@pytest.mark.parametrize("with_trigger, with_facts, flies_leg", [
    (True, True, True), (True, False, False), (False, True, False), (False, False, False)])
def test_the_leg_is_flown_after_the_doublets_only_with_a_trigger_and_facts(
        monkeypatch: pytest.MonkeyPatch, with_trigger: bool, with_facts: bool, flies_leg: bool) -> None:
    order: list[str] = []
    for name in ("_take_off_fixed_wing", "_enter_cruise", "_hold_trim_in_fbwa"):
        monkeypatch.setattr(ft, name, lambda *a, **k: None)
    monkeypatch.setattr(ft, "_doublets", lambda *a, **k: order.append("doublets"))
    monkeypatch.setattr(gf, "fly_gust_leg", lambda *a, **k: order.append("gust leg"))
    pilot = SimpleNamespace(connect=lambda: None, log=ft.FlightLog())
    ft.fly_acceptance_test(pilot, LEG_PARAMS, False, 5.0, trigger=(lambda e: None) if with_trigger else None,
                           gust_facts=FACTS if with_facts else None)
    assert order == (["doublets", "gust leg"] if flies_leg else ["doublets"])


def test_stick_mixing_is_off_in_sitl_only() -> None:
    inputs = load_design("g1")
    model = build_flight_model(*inputs)
    assert pg.sitl_overrides()["STICK_MIXING"] == 0
    assert "STICK_MIXING" not in pg.generate_params(model, inputs[1], inputs[2])


# ------------------------------------------------------------------------------------- the Docker flight ---
def _fly_with_gusts(case: str, work: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[ft.FlightLog, gf.GustLimits]:
    """One `sitl_validator.fly` of a saved design with the gust leg on (Task 14 wires this into `fly` itself)."""
    from src.tools.flight_control import sitl_validator as sv
    inputs = load_design(case)
    model = sv.fcs_flight_model(*inputs, DEFAULT_ASSUMPTIONS)
    params = pg.generate_params(model, inputs[1], inputs[2])
    bridges: list[Any] = []

    class RecordingBridge(sv.JsonPhysicsBridge):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            bridges.append(self)

    def with_gusts(pilot: Any, merged: Any, *args: Any) -> ft.FlightLog:
        log = ft.fly_acceptance_test(pilot, merged, *args, trigger=bridges[-1].trigger,
                                     gust_facts=gf.GustFlightFacts(model.mean_chord_m, model.v_cruise_ms))
        gf.copy_bridge_record(log, bridges[-1].stats)
        return log

    monkeypatch.setattr(sv, "JsonPhysicsBridge", RecordingBridge)
    monkeypatch.setattr(sv, "fly_acceptance_test", with_gusts)
    work.mkdir(parents=True, exist_ok=True)
    log = sv.fly(model, params, work, sv.SitlConfig())
    return log, gf.gust_limits(params | pg.sitl_overrides(), model)


def _pitot_airspeeds(work: Path) -> list[tuple[float, float]]:
    """(ArduPilot boot time s, airspeed m/s) of every ARSP record in the flight's dataflash log: its pitot driver."""
    from pymavlink import DFReader
    log = DFReader.DFReader_binary(str(next((work / "logs").glob("*.BIN"))))
    readings: list[tuple[float, float]] = []
    while (msg := log.recv_match(type="ARSP")) is not None:
        readings.append((msg.TimeUS / 1e6, msg.Airspeed))
    return readings


def _ground_speeds(truth: list[dict[str, float]]) -> list[tuple[float, float]]:
    """(bridge time s, ground speed m/s) from consecutive JSBSim truth positions."""
    return [(b["t_s"], math.hypot(b["north_m"] - a["north_m"], b["east_m"] - a["east_m"]) / (b["t_s"] - a["t_s"]))
            for a, b in zip(truth, truth[1:])]


@pytest.mark.docker
def test_g1_flies_the_gust_leg_and_its_pitot_sees_the_gust(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The saved G1 flies the doublets, then the AUTO leg with the gusts, in ArduPilot SITL. ArduPilot's own pitot
    (dataflash ARSP) reads more than any ground speed over the vertical gust: it sees the air-relative airspeed the
    bridge replies with, not a ground-speed estimate. ArduPilot tracks the leg: its cross-track moves in the
    crosswind."""
    from src.tools.flight_control import sitl_validator as sv
    if not sv.sitl_available():
        pytest.skip("arduplane not installed (run in the Docker image)")
    log, limits = _fly_with_gusts("g1", tmp_path / "g1", monkeypatch)
    scores = gf.score_gust_cases(log, limits)
    (tmp_path / "gust_scores.json").write_text(json.dumps({"limits": asdict(limits),
                                                           "scores": [asdict(s) for s in scores]}, indent=1))
    assert [s.case for s in scores] == ["vertical_gust", "lateral_gust", "crosswind"]
    assert all(s.error is None for s in scores), scores
    assert all(s.passed for s in scores), scores  # ruling 2026-12-19: G1 passes every case
    vertical = next(r for r in log.wind_events if r.case == "vertical_gust")
    assert vertical.bridge_t_s is not None
    hold_s: float = vertical.duration_s + ft.STEP_HOLD_S
    pitot = [v for t, v in _pitot_airspeeds(tmp_path / "g1") if vertical.pilot_t_s <= t <= vertical.pilot_t_s + hold_s]
    ground = [v for t, v in _ground_speeds(log.truth) if vertical.bridge_t_s <= t <= vertical.bridge_t_s + hold_s]
    assert max(pitot) > max(ground), (pitot, ground)
    crosswind = next(s for s in scores if s.case == "crosswind")
    assert crosswind.track_recovery_s > 0.0  # the tracked leg's cross-track left its band in the crosswind


# Task 14 fix round 1 (I2): a window cut short is still judged on what it shows. A breach already there is a limit
# failure (the gains step down) whose detail says the window was cut short; only a partial window with no breach is
# an error.
def _cut_telemetry(log: ft.FlightLog, stop_s: float) -> None:
    log.samples[:] = [s for s in log.samples if s.t_s <= stop_s]


def test_a_cut_window_with_an_attitude_breach_is_a_limit_failure() -> None:
    onset: float = CASE_ONSETS["crosswind"]
    log = _gust_log(bank=lambda t: 50.0 if onset + 0.5 < t < onset + 0.6 else 0.0)
    _cut_telemetry(log, onset + ft.STEP_HOLD_S / 2)
    crosswind = _case(gf.score_gust_cases(log, LIMITS), "crosswind")
    assert crosswind.limit_exceeded and crosswind.attitude_limit_exceeded and not crosswind.passed
    assert crosswind.error is None and crosswind.peak_bank_deg == 50.0
    assert crosswind.detail is not None and gf.WINDOW_NOT_COMPLETE in crosswind.detail
    assert "cut short" in crosswind.detail


def test_a_cut_window_still_stalled_at_its_last_sample_is_a_limit_failure() -> None:
    onset: float = CASE_ONSETS["crosswind"]
    stop_s: float = onset + ft.STEP_HOLD_S / 2
    log = _gust_log(alpha=lambda t: 14.0 if t > onset + 1.0 else 4.0)
    log.truth[:] = [s for s in log.truth if s["t_s"] <= stop_s + BRIDGE_OFFSET_S]
    crosswind = _case(gf.score_gust_cases(log, LIMITS), "crosswind")
    assert crosswind.stalled and crosswind.limit_exceeded and crosswind.error is None
    assert crosswind.detail is not None and "cut short" in crosswind.detail


def test_a_whole_window_carries_no_detail() -> None:
    assert all(s.detail is None for s in gf.score_gust_cases(_gust_log(), LIMITS))


# Task 14 re-review Low 2 (ruling): a window cut inside the pulse shows only in-pulse alpha, which is reported, never
# a stall; an attitude breach inside the pulse still counts.
def test_a_window_cut_inside_the_pulse_with_alpha_above_stall_is_an_error_not_a_limit() -> None:
    onset: float = CASE_ONSETS["vertical_gust"]
    stop_s: float = onset + PULSE_S / 2
    log = _gust_log(alpha=lambda t: 14.0 if t > onset else 4.0)
    log.truth[:] = [s for s in log.truth if s["t_s"] <= stop_s + BRIDGE_OFFSET_S]
    vertical = _case(gf.score_gust_cases(log, LIMITS), "vertical_gust")
    assert not vertical.limit_exceeded and not vertical.passed
    assert vertical.error is not None and gf.WINDOW_NOT_COMPLETE in vertical.error


def test_a_window_cut_inside_the_pulse_with_a_bank_breach_is_a_limit() -> None:
    onset: float = CASE_ONSETS["vertical_gust"]
    stop_s: float = onset + PULSE_S / 2
    log = _gust_log(bank=lambda t: 50.0 if onset < t else 0.0)
    _cut_telemetry(log, stop_s)
    vertical = _case(gf.score_gust_cases(log, LIMITS), "vertical_gust")
    assert vertical.attitude_limit_exceeded and vertical.limit_exceeded and vertical.error is None
    assert vertical.detail is not None and "cut short" in vertical.detail
