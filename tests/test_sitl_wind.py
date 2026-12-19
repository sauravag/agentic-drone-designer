"""Wind and 1-cosine gusts in the SITL JSBSim physics, and the air-relative airspeed ArduPilot's pitot sees (Task 12).

The bridge tests drive the exported saved G1 design (a runway aircraft, resting on its gear at idle) frame by frame
through `JsonPhysicsBridge._handle`, as ArduPilot's JSON SITL would, without a socket.
"""

import json
import math
from pathlib import Path
from typing import Any, Final

import pytest

from src.tools.flight_control.flight_model import FlightModel, build_flight_model
from src.tools.flight_control.jsbsim_exporter import export_jsbsim
from src.tools.flight_control.wind import (WindEvent, gust_duration_s, one_minus_cosine_ms, wind_events,
                                           wind_ned_ms)
from src.tools.structures.gust_basis import CROSSWIND_MS, GUST_UDE_AT_VC_MS
from tests.test_flight_control import load_design

FRAME_RATE_HZ: Final[int] = 400  # a frame rate ArduPilot's JSON SITL sends (as in test_flight_control_surfaces)
IDLE_PWM: Final[tuple[int, ...]] = (1500, 1500, 1000, 1500, *([1000] * 12))  # surfaces centred, throttle closed


# ------------------------------------------------------------------------------------------------ the profile ---
def test_profile_is_zero_at_the_ends_and_peaks_mid_pulse() -> None:
    assert one_minus_cosine_ms(15.2, 0.0, 0.4) == 0.0 and one_minus_cosine_ms(15.2, 0.2, 0.4) == pytest.approx(15.2)
    assert one_minus_cosine_ms(15.2, 0.1, 0.4) == pytest.approx(7.6) and one_minus_cosine_ms(15.2, 0.5, 0.4) == 0.0
    assert one_minus_cosine_ms(15.2, -0.01, 0.4) == 0.0 and one_minus_cosine_ms(15.2, 0.4, 0.4) == pytest.approx(0.0)


def test_pulse_lasts_25_chords_at_the_airspeed() -> None:
    assert gust_duration_s(0.2, 20.0) == pytest.approx(0.25)


@pytest.mark.parametrize("chord, speed", [(0.0, 20.0), (0.2, 0.0), (-0.2, 20.0), (math.nan, 20.0)])
def test_pulse_length_rejects_non_positive_inputs(chord: float, speed: float) -> None:
    with pytest.raises(ValueError):
        gust_duration_s(chord, speed)


def test_profile_rejects_a_pulse_with_no_length() -> None:
    with pytest.raises(ValueError):
        one_minus_cosine_ms(15.2, 0.1, 0.0)


def test_events_blow_from_the_right_of_the_leg_and_up() -> None:
    vertical, lateral, crosswind = wind_events(0.0, 0.2, 20.0)
    assert (vertical.case, lateral.case, crosswind.case) == ("vertical_gust", "lateral_gust", "crosswind")
    assert vertical.peak_ms == lateral.peak_ms == GUST_UDE_AT_VC_MS and crosswind.peak_ms == CROSSWIND_MS
    assert vertical.duration_s == lateral.duration_s == pytest.approx(0.25) and crosswind.duration_s == 0.0
    assert vertical.direction_ned == pytest.approx((0.0, 0.0, -1.0))  # air moving up
    assert lateral.direction_ned == pytest.approx((0.0, -1.0, 0.0)) == crosswind.direction_ned  # from the east
    _, lateral_east, _ = wind_events(90.0, 0.2, 20.0)  # flying east, the right is south: air moves north
    assert lateral_east.direction_ned == pytest.approx((1.0, 0.0, 0.0))


def test_an_event_direction_must_be_a_unit_vector() -> None:
    with pytest.raises(ValueError):
        WindEvent("crosswind", CROSSWIND_MS, 0.0, (0.0, -2.0, 0.0))


def test_wind_is_the_sum_of_the_active_events() -> None:
    vertical, _, crosswind = wind_events(0.0, 0.2, 20.0)
    north, east, down = wind_ned_ms(((crosswind, 1.0), (vertical, 2.0)), 2.125)  # mid-pulse of the gust
    assert (north, east, down) == pytest.approx((0.0, -CROSSWIND_MS, -GUST_UDE_AT_VC_MS))
    assert wind_ned_ms(((crosswind, 1.0),), 0.5) == pytest.approx((0.0, 0.0, 0.0))  # not yet started
    assert wind_ned_ms((), 3.0) == (0.0, 0.0, 0.0)


# ---------------------------------------------------------------------------------------------- the bridge ---
@pytest.fixture(scope="module")
def g1_model() -> FlightModel:
    return build_flight_model(*load_design("g1"))


def _bridge(model: FlightModel, tmp_path: Path) -> Any:
    pytest.importorskip("jsbsim")
    from src.tools.flight_control import sitl_bridge
    bridge = sitl_bridge.JsonPhysicsBridge(export_jsbsim(model, tmp_path), sitl_bridge.Home(), port=0)
    bridge._fdm = bridge._load_fdm()
    return bridge


def _frame(bridge: Any, count: int) -> dict[str, Any]:
    from src.tools.flight_control import sitl_bridge
    packet = sitl_bridge.PWM_16.pack(sitl_bridge.MAGIC_16, FRAME_RATE_HZ, count, *IDLE_PWM)
    return json.loads(bridge._handle(packet))


def test_a_triggered_crosswind_reaches_jsbsim_and_the_reported_airspeed(g1_model: FlightModel,
                                                                         tmp_path: Path) -> None:
    from src.tools.flight_control.sitl_bridge import FT_TO_M
    bridge = _bridge(g1_model, tmp_path)
    still = [_frame(bridge, n) for n in range(1, 41)][-1]
    crosswind = wind_events(0.0, g1_model.mean_chord_m, g1_model.v_cruise_ms)[2]
    bridge.trigger(crosswind)
    replies = [_frame(bridge, n) for n in range(41, 81)]
    fdm = bridge._fdm
    assert fdm["atmosphere/wind-east-fps"] == pytest.approx(crosswind.direction_ned[1] * CROSSWIND_MS / FT_TO_M)
    assert fdm["atmosphere/wind-north-fps"] == 0.0 and fdm["atmosphere/wind-down-fps"] == 0.0
    ground_speed = math.hypot(*replies[-1]["velocity"])
    assert still["airspeed"] < 0.1 and ground_speed < 0.1  # at rest on the runway in still air
    assert replies[-1]["airspeed"] == pytest.approx(CROSSWIND_MS, rel=0.02)  # the pitot sees the air, not the ground
    assert replies[-1]["airspeed"] == pytest.approx(fdm["velocities/vt-fps"] * FT_TO_M)


def test_a_vertical_gust_rises_and_falls_in_the_reported_airspeed(g1_model: FlightModel, tmp_path: Path) -> None:
    bridge = _bridge(g1_model, tmp_path)
    for n in range(1, 11):
        _frame(bridge, n)
    vertical = wind_events(0.0, g1_model.mean_chord_m, g1_model.v_cruise_ms)[0]
    bridge.trigger(vertical)
    pulse_frames: int = math.ceil(vertical.duration_s * FRAME_RATE_HZ)
    replies = [_frame(bridge, n) for n in range(11, 11 + pulse_frames + 20)]
    airspeeds = [r["airspeed"] for r in replies]
    assert max(airspeeds) == pytest.approx(GUST_UDE_AT_VC_MS, rel=0.02)  # peak mid-pulse
    assert airspeeds.index(max(airspeeds)) == pytest.approx(pulse_frames / 2, abs=2)
    assert airspeeds[-1] < 0.1 and bridge._fdm["atmosphere/wind-down-fps"] == 0.0  # still air after the pulse
    downs = [s["wind_down_ms"] for s in bridge.stats.truth]
    assert min(downs) < -GUST_UDE_AT_VC_MS / 2 and downs[-1] == 0.0  # the truth log carries the gust


def test_wind_starts_are_recorded_in_bridge_time(g1_model: FlightModel, tmp_path: Path) -> None:
    bridge = _bridge(g1_model, tmp_path)
    last = [_frame(bridge, n) for n in range(1, 21)][-1]
    lateral = wind_events(0.0, g1_model.mean_chord_m, g1_model.v_cruise_ms)[1]
    bridge.trigger(lateral)
    assert bridge.stats.wind_starts == []  # applied from the next physics frame, not on the caller's thread
    _frame(bridge, 21)
    assert bridge.stats.wind_starts == [("lateral_gust", pytest.approx(last["timestamp"]))]
    _frame(bridge, 21)  # a resent frame does not advance physics or start anything twice
    assert len(bridge.stats.wind_starts) == 1


def test_a_restart_clears_the_active_wind(g1_model: FlightModel, tmp_path: Path) -> None:
    bridge = _bridge(g1_model, tmp_path)
    for n in range(1, 21):
        _frame(bridge, n)
    bridge.trigger(wind_events(0.0, g1_model.mean_chord_m, g1_model.v_cruise_ms)[2])
    _frame(bridge, 21)
    assert bridge._fdm["atmosphere/wind-east-fps"] != 0.0
    _frame(bridge, 1)  # ArduPilot restarted: the flight starts over in still air
    assert bridge.stats.resets == 1 and bridge._fdm["atmosphere/wind-east-fps"] == 0.0


def test_no_trigger_means_still_air(g1_model: FlightModel, tmp_path: Path) -> None:
    bridge = _bridge(g1_model, tmp_path)
    for n in range(1, 101):
        _frame(bridge, n)
    fdm = bridge._fdm
    assert all(fdm[f"atmosphere/wind-{axis}-fps"] == 0.0 for axis in ("north", "east", "down"))
    assert bridge.stats.wind_starts == []
    assert all(s[f"wind_{axis}_ms"] == 0.0 for s in bridge.stats.truth for axis in ("north", "east", "down"))
