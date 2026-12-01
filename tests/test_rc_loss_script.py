"""The RC-loss return script (user decisions 2026-12-02, ledger T6-1/T6-2): bindings, allow-list, debounce, latch,
syntax and behaviour. The Lua runs on Lua 5.3 through lupa (ArduPilot 4.7 scripting vendors Lua 5.3.6)."""

from typing import Final

import pytest
from lupa.lua53 import LuaRuntime

from src.tools.electrical import rc_loss_script as rs
from tests.test_flight_control import KNOWN_PARAMS

# ArduPlane/mode.h Mode::Number
MODE_NAMES: Final[dict[int, str]] = {
    0: "MANUAL", 1: "CIRCLE", 2: "STABILIZE", 3: "TRAINING", 4: "ACRO", 5: "FBWA", 6: "FBWB", 7: "CRUISE",
    8: "AUTOTUNE", 10: "AUTO", 11: "RTL", 12: "LOITER", 13: "TAKEOFF", 14: "AVOID_ADSB", 15: "GUIDED",
    16: "INITIALISING", 17: "QSTABILIZE", 18: "QHOVER", 19: "QLOITER", 20: "QLAND", 21: "QRTL", 22: "QAUTOTUNE",
    23: "QACRO", 24: "THERMAL", 25: "LOITER_ALT_QLAND", 26: "AUTOLAND"}
ACTING_FIXED_WING: Final[tuple[int, ...]] = (0, 2, 3, 4, 5, 6, 7, 8)
ACTING_VTOL: Final[tuple[int, ...]] = (17, 18, 19, 22, 23)
LEFT_ALONE: Final[tuple[int, ...]] = tuple(m for m in MODE_NAMES if m not in (*ACTING_FIXED_WING, *ACTING_VTOL))
RTL_MODE: Final[int] = 11
QRTL_MODE: Final[int] = 21
DEBOUNCE_STEPS: Final[int] = rs.DEBOUNCE_MS // rs.CHECK_PERIOD_MS

MOCK_BINDINGS = """
log = {}; t = 0; armed = true; valid = true; mode = 5; vtol = false
function millis() return t end
arming = {is_armed = function(self) return armed end}
rc = {has_valid_input = function(self) return valid end}
vehicle = {get_mode = function(self) return mode end, set_mode = function(self, m) mode = m; return true end}
quadplane = {in_vtol_mode = function(self) return vtol end}
gcs = {send_text = function(self, s, x) table.insert(log, x) end}
function step(ms) t = t + ms; update() end
function run(n) for i = 1, n do step(%d) end end
""" % rs.CHECK_PERIOD_MS


def _runtime(is_quadplane: bool) -> LuaRuntime:
    lua = LuaRuntime()
    assert lua.eval("_VERSION") == "Lua 5.3"  # ArduPilot's scripting version
    lua.execute(MOCK_BINDINGS)
    lua.execute(rs.render_rc_loss_script(is_quadplane))
    return lua


def _lose_rc_in(lua: LuaRuntime, mode: int, steps: int, vtol: bool = False) -> int:
    """RC valid once, then lost with the aircraft in `mode`; the mode after `steps` check periods."""
    lua.execute("valid = true; step(0)")
    lua.globals().mode, lua.globals().vtol, lua.globals().valid = mode, vtol, False
    lua.execute(f"run({steps})")
    return int(lua.globals().mode)


def test_scripts_use_the_documented_bindings_and_no_quadplane_on_fixed_wing() -> None:
    fixed = rs.render_rc_loss_script(is_quadplane=False)
    for binding in ("rc:has_valid_input()", "vehicle:get_mode()", "vehicle:set_mode(", "arming:is_armed()",
                    "gcs:send_text(", "millis()"):
        assert binding in fixed, binding
    assert "quadplane" not in fixed and "MODE_QRTL" not in fixed and "17" not in fixed.split("ACT_IN_MODES = ")[1][:40]
    vtol = rs.render_rc_loss_script(is_quadplane=True)
    assert "quadplane:in_vtol_mode()" in vtol and "local MODE_QRTL = 21" in vtol


def test_allow_list_is_the_stick_flown_modes_with_cited_numbers() -> None:
    assert rs.FIXED_WING_STICK_MODES == ACTING_FIXED_WING and rs.VTOL_STICK_MODES == ACTING_VTOL
    assert "local ACT_IN_MODES = { 0, 2, 3, 4, 5, 6, 7, 8, 17, 18, 19, 22, 23 }" in rs.render_rc_loss_script(True)
    assert "local ACT_IN_MODES = { 0, 2, 3, 4, 5, 6, 7, 8 }" in rs.render_rc_loss_script(False)
    assert not {10, 12, 15} & {*rs.FIXED_WING_STICK_MODES, *rs.VTOL_STICK_MODES}  # AUTO, LOITER, GUIDED continue


def test_script_debounces_latches_and_announces() -> None:
    lua = rs.render_rc_loss_script(is_quadplane=False)
    assert f"local DEBOUNCE_MS = {rs.DEBOUNCE_MS}" in lua and rs.DEBOUNCE_MS > 1000  # beyond RC_FS_TIMEOUT's 1 s
    assert "latched = true" in lua and "not latched" in lua and "had_rc" in lua and "RC lost" in lua


def test_script_ships_with_every_design_and_notes_the_sd_card() -> None:
    assert rs.SCRIPT_FILE == "rc_loss_rtl.lua"
    notes = " ".join(rs.BUILD_SHEET_NOTES)
    assert "APM/scripts" in notes and "SCR_ENABLE 1" in notes and "GUIDED" in notes
    assert "SCR_ENABLE" in KNOWN_PARAMS


@pytest.mark.parametrize("is_quadplane", [False, True])
def test_script_compiles_on_lua_53(is_quadplane: bool) -> None:
    lua = LuaRuntime()
    chunk = lua.eval("function(src) return load(src) end")(rs.render_rc_loss_script(is_quadplane))
    assert chunk is not None


@pytest.mark.parametrize("mode", ACTING_FIXED_WING, ids=lambda m: MODE_NAMES[m])
def test_fixed_wing_stick_modes_return_to_rtl_after_the_debounce(mode: int) -> None:
    lua = _runtime(is_quadplane=False)
    assert _lose_rc_in(lua, mode, DEBOUNCE_STEPS - 2) == mode  # not before the debounce
    lua.execute("run(4)")
    assert int(lua.globals().mode) == RTL_MODE
    assert any("RC lost" in str(m) for m in lua.globals().log.values())


@pytest.mark.parametrize("mode", ACTING_VTOL, ids=lambda m: MODE_NAMES[m])
def test_quadplane_vtol_stick_modes_return_to_qrtl(mode: int) -> None:
    assert _lose_rc_in(_runtime(True), mode, DEBOUNCE_STEPS + 3, vtol=True) == QRTL_MODE


def test_quadplane_flying_a_fixed_wing_stick_mode_returns_to_rtl() -> None:
    assert _lose_rc_in(_runtime(True), 5, DEBOUNCE_STEPS + 3, vtol=False) == RTL_MODE


@pytest.mark.parametrize("mode", LEFT_ALONE, ids=lambda m: MODE_NAMES[m])
def test_mission_commanded_and_returning_modes_are_left_alone(mode: int) -> None:
    lua = _runtime(is_quadplane=True)
    assert _lose_rc_in(lua, mode, 4 * DEBOUNCE_STEPS, vtol=mode in (20, 21, 25)) == mode


def test_latch_does_not_fight_the_operator_and_rearms_when_rc_returns() -> None:
    lua = _runtime(is_quadplane=False)
    assert _lose_rc_in(lua, 5, DEBOUNCE_STEPS + 3) == RTL_MODE
    lua.globals().mode = 5  # the operator takes over on the datalink
    lua.execute(f"run({4 * DEBOUNCE_STEPS})")
    assert int(lua.globals().mode) == 5
    lua.execute("valid = true; step(0)")  # RC regained: latch released
    assert any("RC regained" in str(m) for m in lua.globals().log.values())
    assert _lose_rc_in(lua, 2, DEBOUNCE_STEPS + 3) == RTL_MODE  # a second loss returns again


def test_no_action_while_disarmed_or_before_rc_was_ever_valid() -> None:
    lua = _runtime(is_quadplane=False)
    lua.execute(f"valid = false; mode = 5; run({4 * DEBOUNCE_STEPS})")  # never saw RC: ground start, no transmitter
    assert int(lua.globals().mode) == 5
    lua.execute("valid = true; step(0); armed = false; valid = false")
    lua.execute(f"run({4 * DEBOUNCE_STEPS})")  # disarmed
    assert int(lua.globals().mode) == 5
    lua.execute("armed = true")  # armed again with RC still missing: RC was not seen valid in this arming
    lua.execute(f"run({4 * DEBOUNCE_STEPS})")
    assert int(lua.globals().mode) == 5


def test_rc_lost_in_a_left_alone_mode_then_a_stick_mode_returns_at_once() -> None:
    lua = _runtime(is_quadplane=False)
    assert _lose_rc_in(lua, 15, 4 * DEBOUNCE_STEPS) == 15  # GUIDED on the datalink: untouched
    lua.globals().mode = 5  # the operator selects FBWA with RC still lost: the debounce is long past
    lua.execute("run(1)")
    assert int(lua.globals().mode) == RTL_MODE


def test_a_raising_binding_logs_a_warning_and_the_loop_keeps_running() -> None:
    lua = _runtime(is_quadplane=False)
    lua.execute("good_mode = vehicle.get_mode; vehicle.get_mode = function(self) error('boom') end")
    lua.execute("valid = true; step(0); valid = false; run(%d)" % (DEBOUNCE_STEPS + 3))  # raises every cycle
    texts = [str(m) for m in lua.globals().log.values()]
    assert any("rc_loss_rtl error" in t and "boom" in t for t in texts)
    assert lua.eval("update()") is not None  # still returns the reschedule pair
    lua.execute("vehicle.get_mode = good_mode; mode = 5; run(2)")  # the binding recovers: the script acts again
    assert int(lua.globals().mode) == RTL_MODE
