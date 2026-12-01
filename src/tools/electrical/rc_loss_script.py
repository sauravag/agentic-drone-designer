"""The RC-loss return script (user decisions 2026-12-02, ledger T6-1; spec 7.2): ArduPlane's RC failsafe is set to
"no action" (THR_FAILSAFE 2) so a mission continues on RC loss; this Lua script returns the aircraft when RC is lost
in a STICK-FLOWN mode: RTL, or QRTL when a QuadPlane is in a VTOL mode.

Which modes it acts in is an explicit allow-list (`ACT_IN_MODES` in the Lua, built from FIXED_WING_STICK_MODES / VTOL_STICK_MODES), decided by one test: is the pilot's stick
flying the aircraft (RC loss means nobody is), or is the autopilot following a mission or a GCS command (beyond the
2 km RC zone the aircraft flies on the datalink, so RC loss there is expected and must not interrupt it)? This follows
ArduPilot's own FS_SHORT_ACTN convention, where AUTO, GUIDED and LOITER continue.
* Acts (stick-flown): MANUAL 0, STABILIZE 2, TRAINING 3, ACRO 4, FBWA 5, FBWB 6, CRUISE 7, AUTOTUNE 8 and the Q stick
  modes QSTABILIZE 17, QHOVER 18, QLOITER 19 (pilot-flown position hold), QAUTOTUNE 22, QACRO 23.
* Leaves alone (mission or GCS-commanded, or already returning/landing/launching): CIRCLE 1 (what ArduPilot's own short
  failsafe or a GCS command selects, with no stick input), AUTO 10, RTL 11, LOITER 12, TAKEOFF 13, AVOID_ADSB 14 (the
  autopilot's avoidance), GUIDED 15, INITIALISING 16, QLAND 20, QRTL 21, THERMAL 24 (soaring is entered and left by the
  autopilot from FBWB/CRUISE/AUTO; when it returns to FBWB the script acts), LOITER_ALT_QLAND 25, AUTOLAND 26. A mode
  not on the list (including any added later) is left alone.
A fixed-wing design's list holds the fixed-wing modes only and its script never references the QuadPlane binding.

Bindings (ArduPilot Plane 4.7, libraries/AP_Scripting/docs/docs.lua at tag Plane-4.7.0):
* rc:has_valid_input() - ArduPlane's RC_Channels_Plane::has_valid_input() is false in RC failsafe (throttle below
  THR_FS_VALUE, or no valid frame for RC_FS_TIMEOUT) and until RC has ever been seen (ArduPlane/RC_Channel_Plane.cpp).
* vehicle:get_mode() / vehicle:set_mode(n) - n is the Plane mode number (ArduPlane/mode.h `Mode::Number`, the MAVLink
  PLANE_MODE enum).
* quadplane:in_vtol_mode() - true in a VTOL (Q) mode; the binding exists only on a QuadPlane build.
* arming:is_armed(), millis(), gcs:send_text(severity, text) (severity 6 = Info, 4 = Warning, MAV_SEVERITY).
The `return update, period_ms` rescheduling idiom is the standard ArduPilot scripting loop. ArduPilot's scripting runs
Lua 5.3.6 (libraries/AP_Scripting/README.md: "The Lua 5.3.6 source code is vendored in lua/"); the script uses only
syntax and functions common to 5.3 and 5.4, and the tests run it on Lua 5.3 (lupa.lua53).

The script acts only while armed and only after RC was seen valid in this arming (a bench or ground-start without a
transmitter never triggers it). RC must stay invalid for DEBOUNCE_MS (more than RC_FS_TIMEOUT's 1 s default, so a
momentary dropout never switches mode). A one-shot latch means that after it has switched mode it does not touch the
mode again until RC has returned, so a GCS operator who takes over over the datalink is never fought. If RC was lost
in a mode the script leaves alone and the operator later selects a stick-flown mode, the script returns at once (the
debounce has already elapsed): that is intended, since RC is still lost and nobody is on the sticks.

The loop body runs under pcall: a Lua runtime error (a binding raising) sends a GCS warning and the loop keeps running.
"""

from typing import Final

SCRIPT_FILE: Final[str] = "rc_loss_rtl.lua"
SCRIPT_DIR_ON_SD: Final[str] = "APM/scripts"
CHECK_PERIOD_MS: Final[int] = 200
DEBOUNCE_MS: Final[int] = 3000  # RC invalid this long before the return (RC_FS_TIMEOUT default is 1 s)
SEVERITY_WARNING: Final[int] = 4
SEVERITY_INFO: Final[int] = 6
# ArduPlane/mode.h Mode::Number (stick-flown modes only; every other mode is left alone, see the docstring)
MODE_MANUAL: Final[int] = 0
MODE_STABILIZE: Final[int] = 2
MODE_TRAINING: Final[int] = 3
MODE_ACRO: Final[int] = 4
MODE_FBWA: Final[int] = 5
MODE_FBWB: Final[int] = 6
MODE_CRUISE: Final[int] = 7
MODE_AUTOTUNE: Final[int] = 8
MODE_RTL: Final[int] = 11
MODE_QSTABILIZE: Final[int] = 17
MODE_QHOVER: Final[int] = 18
MODE_QLOITER: Final[int] = 19
MODE_QRTL: Final[int] = 21
MODE_QAUTOTUNE: Final[int] = 22
MODE_QACRO: Final[int] = 23
FIXED_WING_STICK_MODES: Final[tuple[int, ...]] = (MODE_MANUAL, MODE_STABILIZE, MODE_TRAINING, MODE_ACRO, MODE_FBWA,
                                                  MODE_FBWB, MODE_CRUISE, MODE_AUTOTUNE)
VTOL_STICK_MODES: Final[tuple[int, ...]] = (MODE_QSTABILIZE, MODE_QHOVER, MODE_QLOITER, MODE_QAUTOTUNE, MODE_QACRO)

BUILD_SHEET_NOTES: Final[tuple[str, ...]] = (
    f"Flight controller: copy `{SCRIPT_FILE}` (shipped with the parameter file) to `{SCRIPT_DIR_ON_SD}/` on the SD card, "
    "set SCR_ENABLE 1 (it is in `ardupilot.param`) and reboot. The script returns the aircraft (RTL, or QRTL in a VTOL "
    "mode) when RC is lost in a stick-flown mode; AUTO, GUIDED and LOITER continue.",
)

_HEADER = """-- {file}: return the aircraft on RC loss in a stick-flown mode (ISR-Forge; spec 7.2).
-- THR_FAILSAFE 2 (in ardupilot.param) leaves RC loss with no action, so AUTO, GUIDED and LOITER continue (beyond the
-- RC zone the aircraft flies on the datalink). This script switches the stick-flown modes only to {target} after RC
-- has been invalid for {debounce_s:g} s; every other mode is left alone. One switch per RC loss: it never fights the
-- operator afterwards. If RC was lost in a mode left alone and the operator later selects a stick-flown mode, the
-- script returns at once (the debounce has already elapsed): intended. Runs on ArduPilot's Lua 5.3.
-- Copy to {sd_dir}/ on the SD card; needs SCR_ENABLE 1. Mode numbers: ArduPlane/mode.h Mode::Number.
"""

_BODY = """
local MODE_RTL = {rtl}
{vtol_constant}-- Modes the script acts in (stick-flown); any other mode is left alone: {mode_names}
local ACT_IN_MODES = {{ {act_modes} }}
local CHECK_PERIOD_MS = {period}
local DEBOUNCE_MS = {debounce}
local SEVERITY_WARNING = {warning}
local SEVERITY_INFO = {info}

local had_rc = false -- RC was valid at least once in this arming
local invalid_since = nil -- millis() when RC became invalid
local latched = false -- already switched for this RC loss
local warned_failure = false

local function acts_in(mode)
  for _, m in ipairs(ACT_IN_MODES) do
    if m == mode then return true end
  end
  return false
end

local function return_mode()
{return_body}end

local function reset()
  had_rc = false
  invalid_since = nil
  latched = false
  warned_failure = false
end

local function act()
  local mode = vehicle:get_mode()
  if not acts_in(mode) then return end -- keep watching: a later stick-flown mode is still switched
  local target = return_mode()
  if vehicle:set_mode(target) then
    latched = true
    gcs:send_text(SEVERITY_WARNING, "RC lost: returning (mode " .. target .. ")")
  elseif not warned_failure then
    warned_failure = true
    gcs:send_text(SEVERITY_WARNING, "RC lost: return mode change failed, retrying")
  end
end

local function check()
  if not arming:is_armed() then
    reset()
    return
  end
  if rc:has_valid_input() then
    if latched then gcs:send_text(SEVERITY_INFO, "RC regained") end
    had_rc = true
    invalid_since = nil
    latched = false
    warned_failure = false
  elseif had_rc and not latched then
    local now = millis()
    if invalid_since == nil then invalid_since = now end
    if now - invalid_since >= DEBOUNCE_MS then act() end
  end
end

function update()
  local ok, err = pcall(check) -- a runtime error must not stop the loop
  if not ok then gcs:send_text(SEVERITY_WARNING, "rc_loss_rtl error: " .. tostring(err)) end
  return update, CHECK_PERIOD_MS
end

gcs:send_text(SEVERITY_INFO, "{file} loaded")
return update, CHECK_PERIOD_MS
"""

_FIXED_WING_RETURN = "  return MODE_RTL\n"
_QUADPLANE_RETURN = "  if quadplane:in_vtol_mode() then return MODE_QRTL end\n  return MODE_RTL\n"


def render_rc_loss_script(is_quadplane: bool) -> str:
    """The Lua source: RTL only for a fixed-wing design, RTL / QRTL (VTOL modes) for a QuadPlane."""
    modes: tuple[int, ...] = (*FIXED_WING_STICK_MODES, *VTOL_STICK_MODES) if is_quadplane else FIXED_WING_STICK_MODES
    return (_HEADER + _BODY).format(
        file=SCRIPT_FILE, sd_dir=SCRIPT_DIR_ON_SD, debounce_s=DEBOUNCE_MS / 1000,
        target="RTL (QRTL in a VTOL mode)" if is_quadplane else "RTL",
        rtl=MODE_RTL,
        vtol_constant=f"local MODE_QRTL = {MODE_QRTL}\n" if is_quadplane else "",
        act_modes=", ".join(str(m) for m in modes),
        mode_names="MANUAL, STABILIZE, TRAINING, ACRO, FBWA, FBWB, CRUISE, AUTOTUNE" + (
            ", QSTABILIZE, QHOVER, QLOITER, QAUTOTUNE, QACRO" if is_quadplane else ""), period=CHECK_PERIOD_MS, debounce=DEBOUNCE_MS,
        warning=SEVERITY_WARNING, info=SEVERITY_INFO,
        return_body=_QUADPLANE_RETURN if is_quadplane else _FIXED_WING_RETURN)
