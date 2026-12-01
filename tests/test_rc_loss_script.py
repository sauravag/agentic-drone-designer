"""The RC-loss return script (user decision 2026-12-02): bindings, modes, debounce, latch, syntax."""

import shutil
import subprocess
from pathlib import Path

import pytest

from src.tools.electrical import rc_loss_script as rs
from tests.test_flight_control import KNOWN_PARAMS


def test_fixed_wing_script_returns_to_rtl_only() -> None:
    lua = rs.render_rc_loss_script(is_quadplane=False)
    for binding in ("rc:has_valid_input()", "vehicle:get_mode()", "vehicle:set_mode(", "arming:is_armed()",
                    "gcs:send_text(", "millis()"):
        assert binding in lua, binding
    assert "quadplane" not in lua and "MODE_QRTL" not in lua  # no binding a fixed-wing build lacks
    assert "local MODE_RTL = 11" in lua


def test_quadplane_script_uses_qrtl_in_vtol_modes() -> None:
    lua = rs.render_rc_loss_script(is_quadplane=True)
    assert "quadplane:in_vtol_mode()" in lua and "local MODE_QRTL = 21" in lua and "return MODE_QRTL" in lua


def test_script_leaves_auto_and_returning_or_landing_modes_alone() -> None:
    lua = rs.render_rc_loss_script(is_quadplane=True)
    assert rs.LEAVE_ALONE_MODES == (10, 11, 13, 16, 20, 21, 25, 26)  # AUTO RTL TAKEOFF INIT QLAND QRTL LOITER_ALT_QLAND AUTOLAND
    assert "local LEAVE_ALONE = { 10, 11, 13, 16, 20, 21, 25, 26 }" in lua


def test_script_debounces_latches_and_announces() -> None:
    lua = rs.render_rc_loss_script(is_quadplane=False)
    assert f"local DEBOUNCE_MS = {rs.DEBOUNCE_MS}" in lua and rs.DEBOUNCE_MS > 1000  # beyond RC_FS_TIMEOUT's 1 s
    assert "latched = true" in lua and "not latched" in lua  # one switch per RC loss
    assert "had_rc" in lua and "RC lost" in lua  # never fires before RC was seen / without a notice


def test_script_ships_with_every_design_and_notes_the_sd_card() -> None:
    assert rs.SCRIPT_FILE == "rc_loss_rtl.lua"
    assert "APM/scripts" in " ".join(rs.BUILD_SHEET_NOTES) and "SCR_ENABLE 1" in " ".join(rs.BUILD_SHEET_NOTES)
    assert "SCR_ENABLE" in KNOWN_PARAMS


@pytest.mark.parametrize("is_quadplane", [False, True])
def test_script_is_valid_lua(tmp_path: Path, is_quadplane: bool) -> None:
    luac = shutil.which("luac") or shutil.which("luac5.3") or shutil.which("luac5.4")
    if luac is None:
        pytest.skip("no luac on this host")
    path = tmp_path / rs.SCRIPT_FILE
    path.write_text(rs.render_rc_loss_script(is_quadplane))
    result = subprocess.run([luac, "-p", str(path)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


MOCK_BINDINGS = """
log = {}; t = 0; armed = true; valid = true; mode = 5; vtol = false
function millis() return t end
arming = {is_armed = function(self) return armed end}
rc = {has_valid_input = function(self) return valid end}
vehicle = {get_mode = function(self) return mode end, set_mode = function(self, m) mode = m; return true end}
quadplane = {in_vtol_mode = function(self) return vtol end}
gcs = {send_text = function(self, s, x) table.insert(log, x) end}
function step(ms) t = t + ms; update() end
"""
FIXED_WING_SCENARIO = """
step(200); valid = false
for i = 1, 10 do step(200) end
assert(mode == 5, 'acted before the debounce')
for i = 1, 6 do step(200) end
assert(mode == 11, 'no RTL')
mode = 5; for i = 1, 20 do step(200) end
assert(mode == 5, 'fought the operator after switching')
valid = true; step(200); valid = false; mode = 10
for i = 1, 30 do step(200) end
assert(mode == 10, 'touched AUTO')
"""
QUADPLANE_SCENARIO = """
valid = true; step(200); mode = 18; vtol = true; valid = false
for i = 1, 20 do step(200) end
assert(mode == 21, 'no QRTL in a VTOL mode')
"""


@pytest.mark.parametrize("is_quadplane", [False, True])
def test_script_behaviour_with_mocked_bindings(is_quadplane: bool) -> None:
    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()
    lua.execute(MOCK_BINDINGS)
    lua.execute(rs.render_rc_loss_script(is_quadplane))
    lua.execute(FIXED_WING_SCENARIO)
    if is_quadplane:
        lua.execute(QUADPLANE_SCENARIO)
