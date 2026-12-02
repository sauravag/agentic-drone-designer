"""RC-loss and datalink-loss behaviour in arduplane SITL (final review M7; user decisions 2026-12-02, ledger T6-1).

The generated parameter file (THR_FAILSAFE 2, FS_LONG_ACTN 1, FS_LONG_TIMEOUT 60) and rc_loss_rtl.lua are flown with
scripting on (SCR_ENABLE 1; the acceptance flight keeps it off). RC is cut by SIM_RC_FAIL 1 (no RC pulses) with the
pilot's overrides released:
* FBWA (stick-flown) -> RTL after the script's debounce;
* QuadPlane QHOVER (VTOL stick mode) -> QRTL;
* AUTO continues on RC loss; with the GCS heartbeat stopped too it returns (RTL) after FS_LONG_TIMEOUT.
Docker only (needs arduplane); skipped on the host:
    docker run --rm -v "$PWD":/app -w /app isr-forge:latest python -m pytest -q tests/test_sitl_rc_loss.py
"""

import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any, Final, Iterator

import pytest

from src.tools.electrical.rc_loss_script import DEBOUNCE_MS, SCRIPT_FILE, render_rc_loss_script
from src.tools.flight_control import param_generator as pg
from src.tools.flight_control.avionics_params import FS_LONG_TIMEOUT_S
from src.tools.flight_control.flight_model import build_flight_model
from tests.test_flight_control import load_design

pytestmark = pytest.mark.docker

MODE_AUTO: Final[int] = 10
MODE_RTL: Final[int] = 11
MODE_QRTL: Final[int] = 21
SCRIPT_DIR: Final[str] = "scripts"  # SITL runs Lua scripts from ./scripts of its working directory
RC_RELEASED: Final[list[int]] = [0, 0, 0, 0]  # RC_CHANNELS_OVERRIDE 0 = release the channel to the radio
# Detection (RC_FS_TIMEOUT 1 s default) + the script's debounce + its 200 ms check period, with margin (sim s).
RC_LOSS_REACTION_S: Final[float] = 1.0 + DEBOUNCE_MS / 1000.0 + 6.0
AUTO_HOLD_S: Final[float] = 15.0  # AUTO must hold this long after RC loss
GCS_HEARTBEAT_PERIOD_S: Final[float] = 0.02  # wall seconds: 0.2 s sim at 10x, inside FS_SHORT_TIMEOUT
DATALINK_MARGIN_S: Final[float] = 15.0
LOITER_ALT_M: Final[float] = 80.0
MISSION_TIMEOUT_S: Final[float] = 10.0
MAV_CMD_NAV_WAYPOINT: Final[int] = 16
MAV_CMD_NAV_LOITER_UNLIM: Final[int] = 17
MAV_FRAME_GLOBAL: Final[int] = 0
MAV_FRAME_GLOBAL_RELATIVE_ALT: Final[int] = 3
DEG_TO_E7: Final[float] = 1e7


def _sitl() -> Any:
    sv = pytest.importorskip("src.tools.flight_control.sitl_validator", exc_type=ImportError)
    if not sv.sitl_available():
        pytest.skip("arduplane not installed (run in the Docker image)")
    return sv


@contextmanager
def _session(case: str, work: Path, gcs_failsafe: bool) -> Iterator[tuple[Any, Any, dict[str, float]]]:
    """arduplane + JSBSim on `case`'s generated parameters, scripting on, the script in ./scripts; yields
    (pilot, connection, merged parameters). The pilot also sends a GCS heartbeat while `pilot.gcs_alive`."""
    sv = _sitl()
    from pymavlink import mavutil

    from src.tools.flight_control import sitl_bridge
    from src.tools.flight_control.flight_test import SitlPilot
    from src.tools.flight_control.jsbsim_exporter import export_jsbsim

    class GcsPilot(SitlPilot):
        gcs_alive: bool = True
        rc_link: bool = True  # False: no more RC overrides (each override message counts as fresh RC input)
        _last_heartbeat: float = 0.0

        def _send_rc(self) -> None:
            if self.rc_link:
                super()._send_rc()

        def pump(self) -> None:
            if self.gcs_alive and time.monotonic() - self._last_heartbeat >= GCS_HEARTBEAT_PERIOD_S:
                self._conn.mav.heartbeat_send(mavutil.mavlink.MAV_TYPE_GCS, mavutil.mavlink.MAV_AUTOPILOT_INVALID,
                                              0, 0, 0)
                self._last_heartbeat = time.monotonic()
            super().pump()

    inputs = load_design(case)
    model = build_flight_model(*inputs)
    params = pg.generate_params(model, inputs[1], inputs[2])
    assert params["THR_FAILSAFE"] == 2 and params["SCR_ENABLE"] == 1
    overrides = pg.sitl_overrides() | {"SCR_ENABLE": 1, "THR_FAILSAFE": 2, "FS_GCS_ENABL": int(gcs_failsafe)}
    pg.write_param_file(params, work / sv.PARAM_FILE)
    pg.write_param_file(overrides, work / sv.SITL_PARAM_FILE)
    (work / SCRIPT_DIR).mkdir()
    (work / SCRIPT_DIR / SCRIPT_FILE).write_text(render_rc_loss_script(model.is_quadplane), encoding="utf-8")
    config = sv.SitlConfig()
    with (sv._SITL_LOCK, sitl_bridge.JsonPhysicsBridge(export_jsbsim(model, work / "jsbsim"), config.home,
                                                       config.physics_port) as bridge, ExitStack() as stack):
        proc = sv._launch(config, work)
        stack.callback(sv._stop, proc)
        conn = mavutil.mavlink_connection(f"udpin:127.0.0.1:{config.mavlink_port}", source_system=255)
        stack.callback(conn.close)
        pilot = GcsPilot(conn, health=sv._health(bridge, proc, work))
        pilot.connect()
        yield pilot, conn, params | overrides


def _cut_rc(pilot: Any, conn: Any) -> float:
    """No RC pulses (SIM_RC_FAIL 1), the overrides released once and then no more override messages (ArduPilot takes
    every override message as fresh RC input, so a pilot that keeps sending them hides the loss); returns the sim
    time of the cut."""
    from pymavlink import mavutil
    conn.mav.param_set_send(conn.target_system, conn.target_component, b"SIM_RC_FAIL", 1.0,
                            mavutil.mavlink.MAV_PARAM_TYPE_INT8)
    pilot.rc = list(RC_RELEASED)
    pilot.set_rc(0, 0)
    pilot.rc_link = False
    return pilot.t_s


def _texts(pilot: Any) -> str:
    """The last STATUSTEXTs, for a failure message."""
    return "; ".join(f"{t:.1f}s {text}" for t, text in pilot.log.texts[-8:])


def _returns(pilot: Any, mode: int, what: str) -> None:
    """Require `mode` within RC_LOSS_REACTION_S, naming the mode reached and the recent messages otherwise."""
    if not pilot.wait(RC_LOSS_REACTION_S, lambda: pilot.mode == mode):
        raise AssertionError(f"no {what} within {RC_LOSS_REACTION_S:.0f} s (mode {pilot.mode}): {_texts(pilot)}")


def _script_loaded(pilot: Any) -> bool:
    return any(SCRIPT_FILE in text for _, text in pilot.log.texts)


def _upload_loiter(conn: Any, home: Any) -> None:
    """A two-item mission: home, then an unlimited loiter over it at LOITER_ALT_M (the GCS heartbeat kept up)."""
    from pymavlink import mavutil
    items = ((MAV_FRAME_GLOBAL, MAV_CMD_NAV_WAYPOINT, 0.0),
             (MAV_FRAME_GLOBAL_RELATIVE_ALT, MAV_CMD_NAV_LOITER_UNLIM, LOITER_ALT_M))
    conn.mav.mission_count_send(conn.target_system, conn.target_component, len(items), 0)
    deadline = time.monotonic() + MISSION_TIMEOUT_S
    while time.monotonic() < deadline:
        conn.mav.heartbeat_send(mavutil.mavlink.MAV_TYPE_GCS, mavutil.mavlink.MAV_AUTOPILOT_INVALID, 0, 0, 0)
        msg = conn.recv_match(type=["MISSION_REQUEST_INT", "MISSION_REQUEST", "MISSION_ACK"], blocking=True,
                              timeout=GCS_HEARTBEAT_PERIOD_S)
        if msg is None:
            continue
        if msg.get_type() == "MISSION_ACK":
            assert msg.type == 0, f"mission refused (MAV_MISSION_RESULT {msg.type})"
            return
        frame, command, alt = items[msg.seq]
        conn.mav.mission_item_int_send(conn.target_system, conn.target_component, msg.seq, frame, command, 0, 1,
                                       0.0, 0.0, 0.0, 0.0, int(home.lat_deg * DEG_TO_E7),
                                       int(home.lon_deg * DEG_TO_E7), alt, 0)
    raise AssertionError("mission upload timed out")


def test_fbwa_returns_after_rc_loss(tmp_path: Path) -> None:
    from src.tools.flight_control.flight_test import _take_off_fixed_wing
    with _session("g1", tmp_path, gcs_failsafe=False) as (pilot, conn, params):
        _take_off_fixed_wing(pilot, params)
        assert _script_loaded(pilot)
        pilot.wait(5.0)
        _cut_rc(pilot, conn)
        _returns(pilot, MODE_RTL, "RTL after RC loss in FBWA")


def test_quadplane_hover_returns_by_qrtl_after_rc_loss(tmp_path: Path) -> None:
    from src.tools.flight_control.flight_test import _take_off_quadplane
    with _session("g2", tmp_path, gcs_failsafe=False) as (pilot, conn, _):
        _take_off_quadplane(pilot)
        assert _script_loaded(pilot)
        _cut_rc(pilot, conn)
        _returns(pilot, MODE_QRTL, "QRTL after RC loss in QHOVER")


def test_auto_continues_on_rc_loss_and_returns_on_datalink_loss(tmp_path: Path) -> None:
    sv = _sitl()
    from src.tools.flight_control.flight_test import _take_off_fixed_wing
    with _session("g1", tmp_path, gcs_failsafe=True) as (pilot, conn, params):
        _take_off_fixed_wing(pilot, params)
        _upload_loiter(conn, sv.SitlConfig().home)  # once flying: the mission store is ready
        pilot.set_mode("AUTO")
        _cut_rc(pilot, conn)
        pilot.wait(AUTO_HOLD_S, lambda: pilot.mode != MODE_AUTO)
        assert pilot.mode == MODE_AUTO, "AUTO must continue on RC loss"
        pilot.gcs_alive = False  # the datalink drops as well
        lost_at = pilot.t_s
        pilot.wait(FS_LONG_TIMEOUT_S - DATALINK_MARGIN_S, lambda: pilot.mode != MODE_AUTO)
        assert pilot.mode == MODE_AUTO, f"left AUTO {pilot.t_s - lost_at:.0f} s after the datalink loss"
        pilot.require(2 * DATALINK_MARGIN_S, lambda: pilot.mode == MODE_RTL,
                      f"RTL {FS_LONG_TIMEOUT_S} s after the datalink loss")
