"""The RC-loss return script (user decision 2026-12-02, spec 7.2): ArduPlane's RC failsafe is set to "no action"
(THR_FAILSAFE 2) so an AUTO mission continues on RC loss; this Lua script returns the aircraft when RC is lost in any
other mode: RTL, or QRTL when a QuadPlane is in a VTOL mode. It leaves AUTO and every mode that is already returning
or landing alone.

Bindings (ArduPilot Plane 4.7, libraries/AP_Scripting/docs/docs.lua at tag Plane-4.7.0):
* rc:has_valid_input() - ArduPlane's RC_Channels_Plane::has_valid_input() is false in RC failsafe (throttle below
  THR_FS_VALUE, or no valid frame for RC_FS_TIMEOUT) and until RC has ever been seen (ArduPlane/RC_Channel_Plane.cpp).
* vehicle:get_mode() / vehicle:set_mode(n) - n is the Plane mode number (ArduPlane/mode.h `Mode::Number`, the MAVLink
  PLANE_MODE enum): AUTO 10, RTL 11, TAKEOFF 13, INITIALISING 16, QLAND 20, QRTL 21, LOITER_ALT_QLAND 25, AUTOLAND 26.
* quadplane:in_vtol_mode() - true in a VTOL (Q) mode; the binding exists only on a QuadPlane build, so the fixed-wing
  script never references it.
* arming:is_armed(), millis(), gcs:send_text(severity, text) (severity 6 = Info, 4 = Warning, MAV_SEVERITY).
The `return update, period_ms` rescheduling idiom is the standard ArduPilot scripting loop.

The script acts only while armed and only after RC was seen valid in this arming (a bench or ground-start without a
transmitter never triggers it). RC must stay invalid for DEBOUNCE_MS (more than RC_FS_TIMEOUT's 1 s default, so a
momentary dropout never switches mode). A one-shot latch means that after it has switched mode it does not touch the
mode again until RC has returned, so a GCS operator who takes over over the datalink is never fought.
"""

from typing import Final

SCRIPT_FILE: Final[str] = "rc_loss_rtl.lua"
SCRIPT_DIR_ON_SD: Final[str] = "APM/scripts"
CHECK_PERIOD_MS: Final[int] = 200
DEBOUNCE_MS: Final[int] = 3000  # RC invalid this long before the return (RC_FS_TIMEOUT default is 1 s)
SEVERITY_WARNING: Final[int] = 4
SEVERITY_INFO: Final[int] = 6
# ArduPlane/mode.h Mode::Number
MODE_AUTO: Final[int] = 10
MODE_RTL: Final[int] = 11
MODE_TAKEOFF: Final[int] = 13
MODE_INITIALISING: Final[int] = 16
MODE_QLAND: Final[int] = 20
MODE_QRTL: Final[int] = 21
MODE_LOITER_ALT_QLAND: Final[int] = 25
MODE_AUTOLAND: Final[int] = 26
LEAVE_ALONE_MODES: Final[tuple[int, ...]] = (MODE_AUTO, MODE_RTL, MODE_TAKEOFF, MODE_INITIALISING, MODE_QLAND,
                                             MODE_QRTL, MODE_LOITER_ALT_QLAND, MODE_AUTOLAND)

BUILD_SHEET_NOTES: Final[tuple[str, ...]] = (
    f"Flight controller: copy `{SCRIPT_FILE}` (shipped with the parameter file) to `{SCRIPT_DIR_ON_SD}/` on the SD card, "
    "set SCR_ENABLE 1 (it is in `ardupilot.param`) and reboot. The script returns the aircraft (RTL, or QRTL in a VTOL "
    "mode) when RC is lost in any mode except AUTO; AUTO continues the mission.",
)

_HEADER = """-- {file}: return the aircraft on RC loss in any mode except AUTO (ISR-Forge; spec 7.2).
-- THR_FAILSAFE 2 (in ardupilot.param) leaves RC loss with no action, so AUTO continues the mission; this script
-- switches every other mode to {target} after RC has been invalid for {debounce_s:g} s. Modes that are already
-- returning or landing are left alone. One switch per RC loss: it never fights the operator afterwards.
-- Copy to {sd_dir}/ on the SD card; needs SCR_ENABLE 1. Mode numbers: ArduPlane/mode.h Mode::Number.
"""

_BODY = """
local MODE_RTL = {rtl}
{vtol_constant}local LEAVE_ALONE = {{ {leave_alone} }} -- AUTO, RTL, TAKEOFF, INITIALISING, QLAND, QRTL, LOITER_ALT_QLAND, AUTOLAND
local CHECK_PERIOD_MS = {period}
local DEBOUNCE_MS = {debounce}
local SEVERITY_WARNING = {warning}
local SEVERITY_INFO = {info}

local had_rc = false -- RC was valid at least once in this arming
local invalid_since = nil -- millis() when RC became invalid
local latched = false -- already switched for this RC loss
local warned_failure = false

local function leave_alone(mode)
  for _, m in ipairs(LEAVE_ALONE) do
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
  if leave_alone(mode) then return end -- keep watching: a later non-AUTO mode is still switched
  local target = return_mode()
  if vehicle:set_mode(target) then
    latched = true
    gcs:send_text(SEVERITY_WARNING, "RC lost: returning (mode " .. target .. ")")
  elseif not warned_failure then
    warned_failure = true
    gcs:send_text(SEVERITY_WARNING, "RC lost: return mode change failed, retrying")
  end
end

function update()
  if not arming:is_armed() then
    reset()
    return update, CHECK_PERIOD_MS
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
  return update, CHECK_PERIOD_MS
end

gcs:send_text(SEVERITY_INFO, "{file} loaded")
return update, CHECK_PERIOD_MS
"""

_FIXED_WING_RETURN = "  return MODE_RTL\n"
_QUADPLANE_RETURN = "  if quadplane:in_vtol_mode() then return MODE_QRTL end\n  return MODE_RTL\n"


def render_rc_loss_script(is_quadplane: bool) -> str:
    """The Lua source: RTL only for a fixed-wing design, RTL / QRTL (VTOL modes) for a QuadPlane."""
    return (_HEADER + _BODY).format(
        file=SCRIPT_FILE, sd_dir=SCRIPT_DIR_ON_SD, debounce_s=DEBOUNCE_MS / 1000,
        target="RTL (QRTL in a VTOL mode)" if is_quadplane else "RTL",
        rtl=MODE_RTL,
        vtol_constant=f"local MODE_QRTL = {MODE_QRTL}\n" if is_quadplane else "",
        leave_alone=", ".join(str(m) for m in LEAVE_ALONE_MODES), period=CHECK_PERIOD_MS, debounce=DEBOUNCE_MS,
        warning=SEVERITY_WARNING, info=SEVERITY_INFO,
        return_body=_QUADPLANE_RETURN if is_quadplane else _FIXED_WING_RETURN)
