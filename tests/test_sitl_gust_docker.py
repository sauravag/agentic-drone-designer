"""Task 18 (Docker acceptance): the gust and crosswind cases fly on every plant of the saved designs.

Needs the arduplane binary (skipped on the host):
    docker run ... isr-forge:latest python -m pytest -q tests/test_sitl_gust_docker.py
The flights are real; `fly` is only wrapped to keep each flight's log, so the test can line the telemetry up with the
gust starts the pilot recorded (the logs on disk carry the bridge clock only).
"""

import json
import math
from pathlib import Path
from typing import Any, Final

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.tools.flight_control.flight_test import FlightLog
from src.tools.flight_control.perturbation import HOT, SLUGGISH
from src.tools.flight_control.wind import WIND_CASES
from src.tools.structures.gust_basis import CROSSWIND_MS, GUST_UDE_AT_VC_MS
from tests.test_flight_control import load_design

PLANTS: Final[tuple[str, ...]] = ("nominal", HOT.name, SLUGGISH.name)
METRIC_KEYS: Final[tuple[str, ...]] = ("peak_bank_deg", "peak_pitch_deg", "min_pitch_deg", "max_alpha_deg",
                                       "track_recovery_s", "altitude_recovery_s")
WIND_SEEN_FRACTION: Final[float] = 0.5  # the truth must show at least half the event's peak while it blows
AIRSPEED_SEEN_FRACTION: Final[float] = 0.5  # the truth air-relative airspeed must rise by half of |V + U| - V
NOISE_WINDOW_S: Final[float] = 1.0  # the reported airspeed's still-air spread is measured over this before the pulse
STEADY_WIND_CHECK_S: Final[float] = 1.0  # a steady crosswind (no pulse length): the truth over its first second
# ArduPilot's reported airspeed changes about every 0.081 s (Task 18 g1 logs). Master merge: on the Raptor g1 the
# reading's step can land one update after the 0.203 s pulse ends (+1.6 m/s at 0.24 s;
# merge-logs/pitot-probe-g1.log), so the window that looks for it runs one update past the pulse.
AIRSPEED_REPORT_INTERVAL_S: Final[float] = 0.081


def _truth_during(truth: list[dict[str, float]], start_s: float, duration_s: float) -> list[dict[str, float]]:
    end_s: float = start_s + (duration_s if duration_s > 0.0 else STEADY_WIND_CHECK_S)
    return [s for s in truth if start_s <= s["t_s"] <= end_s]


def _peak_wind_ms(samples: list[dict[str, float]], case: str) -> float:
    if case == "vertical_gust":
        return max(-s["wind_down_ms"] for s in samples)  # air moving up: wind-down is negative
    return max(math.hypot(s["wind_north_ms"], s["wind_east_ms"]) for s in samples)


def _assert_flight_saw_the_wind(log: FlightLog, v_cruise_ms: float) -> None:
    """The JSBSim truth shows each event's wind while it blows, and the telemetry airspeed (the pitot) rises in the
    vertical gust."""
    peaks: dict[str, float] = {"vertical_gust": GUST_UDE_AT_VC_MS, "lateral_gust": GUST_UDE_AT_VC_MS,
                               "crosswind": CROSSWIND_MS}
    assert [r.case for r in log.wind_events] == list(WIND_CASES), log.gust_leg_error
    for record in log.wind_events:
        assert record.bridge_t_s is not None, record
        during = _truth_during(log.truth, record.bridge_t_s, record.duration_s)
        assert during and _peak_wind_ms(during, record.case) >= WIND_SEEN_FRACTION * peaks[record.case], record
    vertical = log.wind_events[0]
    rise_ms: float = math.hypot(v_cruise_ms, GUST_UDE_AT_VC_MS) - v_cruise_ms  # |V + U| - V at the gust's peak
    truth = _truth_during(log.truth, vertical.bridge_t_s, vertical.duration_s)
    truth_before: float = [s["airspeed_ms"] for s in log.truth if s["t_s"] < vertical.bridge_t_s][-1]
    assert max(s["airspeed_ms"] for s in truth) - truth_before >= AIRSPEED_SEEN_FRACTION * rise_ms
    # ArduPilot's reported airspeed updates every ~0.08 s and is filtered, so over a ~0.2 s pulse it shows only part
    # of the rise (Task 18 logs: truth 18.30 -> 23.53 m/s, reported 18.26 -> 19.71 m/s); it must still move clear of
    # its own still-air spread over the second before the pulse.
    quiet = [s.airspeed_ms for s in log.samples if vertical.pilot_t_s - NOISE_WINDOW_S <= s.t_s <= vertical.pilot_t_s]
    in_pulse = [s.airspeed_ms for s in log.samples
                if vertical.pilot_t_s <= s.t_s <= vertical.pilot_t_s + vertical.duration_s + AIRSPEED_REPORT_INTERVAL_S]
    assert max(in_pulse) - quiet[-1] > max(quiet) - min(quiet), (quiet, in_pulse)

@pytest.mark.docker
@pytest.mark.parametrize("case", ["g1", "g1_epp_hand"])
def test_gust_cases_fly_on_every_plant(case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sv = pytest.importorskip("src.tools.flight_control.sitl_validator", exc_type=ImportError)
    if not sv.sitl_available():
        pytest.skip("arduplane not installed (run in the Docker image)")
    flights: list[FlightLog] = []
    real_fly = sv.fly

    def keep_log(*args: Any, **kwargs: Any) -> FlightLog:
        log: FlightLog = real_fly(*args, **kwargs)
        flights.append(log)
        return log

    monkeypatch.setattr(sv, "fly", keep_log)
    inputs = load_design(case)
    fcs = sv.generate_and_verify_fcs(*inputs, tmp_path, DEFAULT_ASSUMPTIONS, config=sv.SitlConfig(gust_cases=True))
    rows = [g.model_dump() for g in fcs.gust_cases]
    assert {(r["plant"], r["case"]) for r in rows} == {(p, c) for p in PLANTS for c in WIND_CASES}, rows
    assert all(r["error"] is not None or all(math.isfinite(r[k]) for k in METRIC_KEYS) for r in rows), rows
    assert fcs.gust_passed is not None
    if case == "g1":  # Task 18 acceptance: g1 flies every gust case within its thresholds, not just scores them
        assert fcs.gust_passed is True, rows
    report = json.loads(Path(fcs.sitl_report_path).read_text())
    assert "gust_cases" in report["attempts"][-1] and report["gust_thresholds"] is not None
    flown = [log for log in flights if log.wind_events and log.gust_leg_error is None]  # a cut leg reports an error
    assert flown, [log.gust_leg_error for log in flights]
    for log in flown:
        _assert_flight_saw_the_wind(log, inputs[0].cruise_speed_ms)
