"""ArduPilot parameters that come from the named avionics (spec 7.2 and 7.4): airspeed sensor, GPS, serial ports, RC
protocol, battery monitor and the RC / datalink failsafe. Every name is in tests/data/arduplane_4.7.2_param_names.txt.

Port map (the same on the Cube Orange+ and the ARK PAB / ARKV6X, whose ports follow the Cube/Pixhawk numbering):
SERIAL1 = TELEM1 (datalink), SERIAL3 = GPS1 (only for a serial GPS), SERIAL4 = GPS2 (UART used for a CRSF receiver).
Battery monitor (ruling F-2): the module's interface matches the controller's power port (avionics_catalog
FC_POWER_INTERFACES): an analog module on the Cube's POWER1 takes BATT_VOLT_MULT / BATT_AMP_PERVLT; an I2C module on the
ARK carrier's POWER1 takes BATT_I2C_BUS (ARK_POWER1_I2C_BUS); a DroneCAN module enables the CAN driver.

Datalink: a radio with a serial port is wired to TELEM1 (SERIAL1_PROTOCOL = the catalogue's MAVLink protocol). The DTC
BluSDR-6 has no serial port (two USB ports carrying RNDIS Ethernet, docs/research/2026-12-01-avionics-parts.md), so no
SERIALn_PROTOCOL is written for it: its MAVLink runs over USB/RNDIS, bridged by the companion computer (or the radio's
own MAVLink bridge) - the Cube Orange+ and ARK PAB have no Ethernet port, so the NET_ parameters are not set.

RC failsafe (user decisions: spec 7.2, and 2026-12-02 for the script and the 60 s timeout). RC covers only the local
zone. On RC loss the aircraft continues the mission in AUTO (and GUIDED/LOITER). In the stick-flown modes a Lua
script (src/tools/electrical/rc_loss_script.py, shipped as rc_loss_rtl.lua) returns it instead (RTL, or QRTL in a VTOL
mode). Loss of the datalink as well returns it after FS_LONG_TIMEOUT. ArduPilot Plane 4.7 (parameter metadata, ArduPlane/Parameters.cpp;
https://ardupilot.org/plane/docs/apms-failsafe-function.html):
* THR_FAILSAFE 2 = "EnabledNoFailsafe": RC loss is detected and the dead RC inputs are ignored, but no RC failsafe
  action (short or long) fires, so an AUTO mission just flies on. (FS_LONG_ACTN 0 "Continue" would also continue in
  AUTO, but FS_LONG_ACTN is shared with the GCS failsafe, which must return, and a fired RC long failsafe blocks the
  GCS one, so the RC action is suppressed instead and the script covers the other modes.)
* FS_GCS_ENABL 1 = heartbeat loss triggers the failsafe in every mode, and it runs FS_LONG_ACTN after FS_LONG_TIMEOUT
  seconds: FS_LONG_ACTN 1 = RTL, FS_LONG_TIMEOUT 60 s (user decision). QuadPlane VTOL modes land (QLAND) instead.
* FS_SHORT_ACTN 0 = no mode change in AUTO/GUIDED/LOITER (belt and braces; the short action cannot fire with
  THR_FAILSAFE 2). THR_FS_VALUE keeps ArduPilot's default 950 us.
* SCR_ENABLE 1 runs the script from APM/scripts on the SD card. SCR_HEAP_SIZE is not set: the script needs a few kB and
  the Cube Orange+ / ARKV6X (H7, 1 MB RAM class) default heap is 100-200 kB (AP_Scripting.cpp SCRIPTING_HEAP_SIZE).
"""

from typing import Final, Optional

from src.schemas.avionics_catalog import (ARK_POWER1_I2C_BUS, ARSPD_TYPE_DRONECAN, BATT_MONITOR_ANALOG_VI,
                                          BATT_MONITOR_DRONECAN, FC_POWER_INTERFACES, GPS_TYPE_DRONECAN,
                                          RC_PROTOCOLS_BIT_CRSF)
from src.schemas.requirements import ARK_JETSON_PAB, CUBE_ORANGE_PLUS
from src.schemas.avionics_set import AvionicsSet
from src.tools.electrical.rc_loss_script import DEBOUNCE_MS, SCRIPT_FILE

ParamSet = dict[str, float]

ARSPD_TYPE_NONE: Final[int] = 0
ARSPD_TYPE_SITL: Final[int] = 2  # ArduPilot's SITL default (AP_Airspeed.cpp: analog), which the sim plant feeds
GPS_TYPE_SITL: Final[int] = 1  # AUTO: the SITL GPS on SERIAL3
RC_PROTOCOLS_ALL: Final[int] = 1
SERIAL_PROTOCOL_GPS: Final[int] = 5
SERIAL_PROTOCOL_RCIN: Final[int] = 23
SERIAL_PROTOCOL_MAVLINK2: Final[int] = 2
TELEMETRY_SERIAL: Final[int] = 1  # TELEM1
GPS_SERIAL: Final[int] = 3  # GPS1
RC_SERIAL: Final[int] = 4  # GPS2 UART, as the CRSF receiver's port
UART_RC_PROTOCOL_BITS: Final[frozenset[int]] = frozenset({RC_PROTOCOLS_BIT_CRSF})  # others use the dedicated RC pin
CAN_P1_DRIVER_FIRST: Final[int] = 1  # CAN_P1_DRIVER: the first CAN driver slot
CAN_PROTOCOL_DRONECAN: Final[int] = 1  # CAN_D1_PROTOCOL: DroneCAN
# Failsafe (see the module docstring).
THR_FAILSAFE_NO_ACTION: Final[int] = 2
THR_FS_VALUE_DEFAULT: Final[int] = 950
FS_SHORT_ACTN_NO_CHANGE: Final[int] = 0
FS_LONG_ACTN_RTL: Final[int] = 1
FS_LONG_TIMEOUT_S: Final[int] = 60  # user decision 2026-12-02
SCR_ENABLE_LUA: Final[int] = 1
FS_GCS_HEARTBEAT: Final[int] = 1


# What RC loss does per mode with THR_FAILSAFE 2 (ArduPlane 4.7.2 radio.cpp / system.cpp / events.cpp), told to the
# builder in the parameter file header: only an AUTO mission is protected, and the datalink failsafe is the sole
# automatic recovery.
RC_LOSS_DISCLOSURE: Final[tuple[str, ...]] = (
    "RC loss, per mode (THR_FAILSAFE 2: ArduPilot's own RC failsafe takes no action): AUTO, GUIDED and LOITER continue "
    "(beyond the RC zone the aircraft flies on the datalink); in the stick-flown modes (MANUAL, STABILIZE, FBWA, FBWB, "
    f"CRUISE, ACRO, TRAINING, AUTOTUNE and, on a QuadPlane, QHOVER/QLOITER/QSTABILIZE/QACRO/QAUTOTUNE) the script "
    f"{SCRIPT_FILE} switches to RTL (QRTL in a VTOL mode) after RC has been invalid for {DEBOUNCE_MS // 1000} s, once "
    "per RC loss; CIRCLE, THERMAL and modes already returning or landing are left alone. If RC was lost in a mode "
    "the script leaves alone and the operator later selects a stick-flown mode, the script returns at once (the "
    "debounce has already elapsed): this is intended. Copy the script to "
    "APM/scripts on the SD card: without it (or with SCR_ENABLE 0) MANUAL/FBWA take no action (sticks neutral, "
    "throttle zero, the aircraft glides), QHOVER/QLOITER hold a hover at the failsafe throttle, and nothing happens "
    "automatically until the datalink also drops, so the GCS operator must command RTL, AUTO or QLAND",
    f"Datalink loss as well as RC loss: FS_GCS_ENABL 1 returns (RTL; QLAND in a VTOL mode) after FS_LONG_TIMEOUT "
    f"{FS_LONG_TIMEOUT_S} s; it arms only after a MAVLink heartbeat from MAV_GCS_SYSID, so the companion computer / "
    "radio bridge must forward the GCS heartbeat",
)


def failsafe_params() -> ParamSet:
    """RC loss continues the AUTO mission (the script returns other modes); loss of the datalink heartbeat returns."""
    return {"THR_FAILSAFE": THR_FAILSAFE_NO_ACTION, "THR_FS_VALUE": THR_FS_VALUE_DEFAULT,
            "FS_SHORT_ACTN": FS_SHORT_ACTN_NO_CHANGE, "FS_LONG_ACTN": FS_LONG_ACTN_RTL,
            "FS_LONG_TIMEOUT": FS_LONG_TIMEOUT_S, "FS_GCS_ENABL": FS_GCS_HEARTBEAT,
            "SCR_ENABLE": SCR_ENABLE_LUA}


def airspeed_params(avionics: AvionicsSet) -> ParamSet:
    if avionics.airspeed is None:
        return {"ARSPD_TYPE": ARSPD_TYPE_NONE, "ARSPD_USE": 0}
    return {"ARSPD_TYPE": avionics.airspeed.ardupilot_arspd_type, "ARSPD_USE": 1}


def _builder_monitor(avionics: AvionicsSet) -> int:
    """With builder-supplied sensing: analog voltage and current where the controller has an analog power port, else
    DroneCAN (the ARK carrier's ports are I2C/CAN only, ruling F-2)."""
    ports = FC_POWER_INTERFACES.get(avionics.flight_controller_id or CUBE_ORANGE_PLUS, ("analog",))
    return BATT_MONITOR_ANALOG_VI if "analog" in ports else BATT_MONITOR_DRONECAN


def battery_monitor_params(avionics: AvionicsSet) -> ParamSet:
    """BATT_MONITOR and its scaling from the power module: analog modules their divider (BATT_VOLT_MULT /
    BATT_AMP_PERVLT), an I2C module on the ARK carrier its POWER1 bus (BATT_I2C_BUS). With builder-supplied sensing
    only the closest honest setting is written (no scale): the builder sets the scaling."""
    if avionics.builder_supplied_sensing:
        return {"BATT_MONITOR": _builder_monitor(avionics)}
    module = avionics.power_module
    params: ParamSet = {"BATT_MONITOR": module.batt_monitor}
    if module.volt_mult is not None:
        params["BATT_VOLT_MULT"] = module.volt_mult
    if module.amp_per_volt is not None:
        params["BATT_AMP_PERVLT"] = module.amp_per_volt
    if module.interface == "i2c" and avionics.flight_controller_id == ARK_JETSON_PAB:
        params["BATT_I2C_BUS"] = ARK_POWER1_I2C_BUS
    return params


def _uses_dronecan(avionics: AvionicsSet, monitor: float) -> bool:
    return (avionics.gps.ardupilot_gps_type == GPS_TYPE_DRONECAN or monitor == BATT_MONITOR_DRONECAN
            or (avionics.airspeed is not None and avionics.airspeed.ardupilot_arspd_type == ARSPD_TYPE_DRONECAN))


def serial_and_rc_params(avionics: AvionicsSet) -> ParamSet:
    params: ParamSet = {"GPS1_TYPE": avionics.gps.ardupilot_gps_type}
    if avionics.gps.ardupilot_gps_type != GPS_TYPE_DRONECAN:
        params[f"SERIAL{GPS_SERIAL}_PROTOCOL"] = SERIAL_PROTOCOL_GPS
    if avionics.telemetry.has_serial_port:
        params[f"SERIAL{TELEMETRY_SERIAL}_PROTOCOL"] = avionics.telemetry.serial_protocol
    bit: int = avionics.receiver.rc_protocols_bit
    params["RC_PROTOCOLS"] = 1 << bit
    if bit in UART_RC_PROTOCOL_BITS:
        params[f"SERIAL{RC_SERIAL}_PROTOCOL"] = SERIAL_PROTOCOL_RCIN
    return params


def avionics_params(avionics: Optional[AvionicsSet]) -> ParamSet:
    """Parameters from the named avionics; the RC/datalink failsafe is always set. A legacy design without an
    avionics set keeps the pre-avionics defaults (airspeed used, analog battery monitor, no port map)."""
    if avionics is None:
        return failsafe_params() | {"ARSPD_USE": 1, "BATT_MONITOR": BATT_MONITOR_ANALOG_VI}
    monitor: ParamSet = battery_monitor_params(avionics)
    params: ParamSet = failsafe_params() | airspeed_params(avionics) | monitor | serial_and_rc_params(avionics)
    if _uses_dronecan(avionics, monitor["BATT_MONITOR"]):
        params |= {"CAN_P1_DRIVER": CAN_P1_DRIVER_FIRST, "CAN_D1_PROTOCOL": CAN_PROTOCOL_DRONECAN}
    return params


def avionics_comments(avionics: Optional[AvionicsSet]) -> tuple[str, ...]:
    """What the builder configures that no parameter can say (header lines of the parameter file)."""
    if avionics is None:
        return RC_LOSS_DISCLOSURE  # the failsafe set is written for a legacy record too (final review M1)
    notes: list[str] = []
    if avionics.builder_supplied_sensing:
        notes.append(f"BATT_MONITOR {_builder_monitor(avionics)} is the closest setting: no catalogue power module "
                     "senses this pack; the builder supplies the voltage/current sensing and must set its scaling "
                     "(BATT_VOLT_MULT and BATT_AMP_PERVLT for an analog sensor) from its datasheet before flight (the "
                     "battery failsafes read these values)")
    if not avionics.telemetry.has_serial_port:
        notes.append(f"{avionics.telemetry.name} has no serial port: MAVLink runs over USB/RNDIS (bridge it through "
                     f"the companion computer or the radio's MAVLink bridge); no SERIAL{TELEMETRY_SERIAL}_PROTOCOL "
                     "is set for it")
    else:
        notes.append(f"{avionics.telemetry.name} on TELEM1 (SERIAL{TELEMETRY_SERIAL}): the builder sets the "
                     "matching SERIAL1_BAUD; an Ethernet-only radio needs the companion computer instead")
    notes.extend(RC_LOSS_DISCLOSURE)
    return tuple(notes)


def sitl_avionics_overrides() -> ParamSet:
    """Neutral values for the hardware-only settings, so SITL flies as before (ArduPilot's SITL defaults)."""
    return {"ARSPD_TYPE": ARSPD_TYPE_SITL, "GPS1_TYPE": GPS_TYPE_SITL, "RC_PROTOCOLS": RC_PROTOCOLS_ALL,
            "CAN_P1_DRIVER": 0, "SCR_ENABLE": 0, f"SERIAL{RC_SERIAL}_PROTOCOL": SERIAL_PROTOCOL_GPS,
            f"SERIAL{GPS_SERIAL}_PROTOCOL": SERIAL_PROTOCOL_GPS,
            f"SERIAL{TELEMETRY_SERIAL}_PROTOCOL": SERIAL_PROTOCOL_MAVLINK2}
