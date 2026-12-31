"""ArduPilot parameters from the named avionics (spec 7.2, 7.4; plan Task 6)."""

from pathlib import Path
from typing import Final

import pytest

from src.schemas.avionics_set import AvionicsSet
from src.schemas.requirements import OperationalRequirements
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical import avionics_set as avs
from src.tools.flight_control import avionics_params as ap
from src.tools.flight_control import param_generator as pg
from src.tools.sizing.mission_solver import size_aircraft
from tests.reference_designs import G1_ELECTRIC_FW, G1_EPP_HAND, G3_HYBRID_VTOL
from tests.test_flight_control import KNOWN_PARAMS, build_flight_model, load_design

HV_BUS_V: Final[float] = 210.0


@pytest.fixture(scope="module")
def g1() -> AvionicsSet:
    sizing = size_aircraft(G1_ELECTRIC_FW)
    assert sizing.avionics_set is not None
    return sizing.avionics_set


def _link(name: str):
    return next(t for t in catalog_rows("telemetry_links") if t.name == name)


def test_arspd_type_from_sensor(g1: AvionicsSet) -> None:
    params = ap.avionics_params(g1)
    assert g1.airspeed is not None
    assert params["ARSPD_TYPE"] == g1.airspeed.ardupilot_arspd_type and params["ARSPD_USE"] == 1


def test_no_airspeed_sensor_sets_arspd_use_0() -> None:
    req = OperationalRequirements(**{**G1_ELECTRIC_FW.model_dump(), "airspeed_sensor_fitted": False})
    sizing = size_aircraft(req)
    assert sizing.avionics_set is not None and sizing.avionics_set.airspeed is None
    params = ap.avionics_params(sizing.avionics_set)
    assert params["ARSPD_USE"] == 0 and params["ARSPD_TYPE"] == 0


def test_gps1_type_from_gps(g1: AvionicsSet) -> None:
    params = ap.avionics_params(g1)
    assert params["GPS1_TYPE"] == g1.gps.ardupilot_gps_type == 9
    assert "GPS_TYPE" not in params
    assert params["CAN_P1_DRIVER"] == 1 and params["CAN_D1_PROTOCOL"] == 1  # DroneCAN GPS: no serial port
    assert "SERIAL3_PROTOCOL" not in params


def test_serial_protocols_for_gps_and_telemetry(g1: AvionicsSet) -> None:
    serial_radio = g1.model_copy(update={"telemetry": _link("DTC BluSDR-30")})
    assert ap.avionics_params(serial_radio)["SERIAL1_PROTOCOL"] == 2
    usb_radio = g1.model_copy(update={"telemetry": _link("DTC BluSDR-6")})
    params = ap.avionics_params(usb_radio)
    assert "SERIAL1_PROTOCOL" not in params
    assert any("USB/RNDIS" in line for line in ap.avionics_comments(usb_radio))
    uart_gps = g1.model_copy(update={"gps": g1.gps.model_copy(update={"ardupilot_gps_type": 2})})
    uart = ap.avionics_params(uart_gps)
    assert uart["SERIAL3_PROTOCOL"] == 5 and uart["GPS1_TYPE"] == 2


def test_rc_protocol_from_receiver(g1: AvionicsSet) -> None:
    params = ap.avionics_params(g1)
    assert params["RC_PROTOCOLS"] == 1 << g1.receiver.rc_protocols_bit == 512
    assert params["SERIAL4_PROTOCOL"] == 23  # CRSF on a UART


def test_batt_monitor_and_scaling_from_power_module(g1: AvionicsSet) -> None:
    analog = next(m for m in catalog_rows("power_modules") if m.name.startswith("Holybro PM06"))
    params = ap.avionics_params(g1.model_copy(update={"power_module": analog}))
    assert (params["BATT_MONITOR"], params["BATT_VOLT_MULT"], params["BATT_AMP_PERVLT"]) == (4, 18.182, 36.364)
    ark = next(m for m in catalog_rows("power_modules") if m.name.startswith("ARK PAB"))
    params = ap.avionics_params(g1.model_copy(update={"power_module": ark}))
    assert params["BATT_MONITOR"] == 21 and "BATT_VOLT_MULT" not in params
    can = next(m for m in catalog_rows("power_modules") if m.name.startswith("CSKY"))
    assert ap.avionics_params(g1.model_copy(update={"power_module": can}))["BATT_MONITOR"] == 8


def test_builder_supplied_sensing_is_never_a_module_setting(g1: AvionicsSet) -> None:
    choice = avs.choose_power_module(catalog_rows("power_modules"), HV_BUS_V, 40.0)
    module, notes = choice.module, choice.notes
    hv = g1.model_copy(update={"power_module": module, "notes": notes, "builder_supplied_sensing": True})
    params = ap.avionics_params(hv)
    assert params["BATT_MONITOR"] == 4 and "BATT_VOLT_MULT" not in params and "BATT_AMP_PERVLT" not in params
    assert any("BATT_VOLT_MULT" in line for line in ap.avionics_comments(hv))
    assert not g1.builder_supplied_sensing
    assert size_aircraft(G3_HYBRID_VTOL).avionics_set.builder_supplied_sensing  # HV bus: structured flag, not text


def test_rc_loss_continues_auto_datalink_loss_returns(g1: AvionicsSet) -> None:
    fs = ap.failsafe_params()
    assert fs["THR_FAILSAFE"] == 2  # RC loss detected, no failsafe action: AUTO flies on
    assert fs["FS_GCS_ENABL"] == 1 and fs["FS_LONG_ACTN"] == 1  # heartbeat loss -> RTL in every mode
    assert fs["FS_SHORT_ACTN"] == 0 and fs["FS_LONG_TIMEOUT"] == 60 and fs["SCR_ENABLE"] == 1
    assert set(fs) <= KNOWN_PARAMS and "FS_SHORT_TIMEOUT" not in fs
    text = " ".join(ap.avionics_comments(g1))  # the header tells the builder what RC loss does per mode
    for phrase in ("AUTO, GUIDED and LOITER continue", "stick-flown modes", "CIRCLE, THERMAL", "rc_loss_rtl.lua", "RTL", "QRTL", "APM/scripts", "SCR_ENABLE 0",
                   "MANUAL/FBWA", "glides", "QHOVER/QLOITER", "GCS operator must command", "FS_LONG_TIMEOUT 60 s",
                   "MAV_GCS_SYSID", "forward the GCS heartbeat"):
        assert phrase in text, phrase


def test_telemetry_serial_port_comes_from_the_catalogue() -> None:
    no_port = [t.name for t in catalog_rows("telemetry_links") if not t.has_serial_port]
    assert no_port == ["DTC BluSDR-6"]  # the only radio whose research documents USB/RNDIS-only interfaces


def test_sitl_overrides_unchanged() -> None:
    sitl = pg.sitl_overrides()
    assert sitl["BATT_MONITOR"] == 0 and sitl["THR_FAILSAFE"] == 0 and sitl["FS_GCS_ENABL"] == 0
    assert sitl["RC_OVERRIDE_TIME"] == -1 and sitl["FLTMODE_CH"] == 16
    assert sitl["SCR_ENABLE"] == 0  # SITL flies without scripting
    assert (sitl["ARSPD_TYPE"], sitl["GPS1_TYPE"], sitl["RC_PROTOCOLS"], sitl["CAN_P1_DRIVER"]) == (2, 1, 1, 0)
    assert set(sitl) <= KNOWN_PARAMS


@pytest.mark.parametrize("req", [G1_ELECTRIC_FW, G3_HYBRID_VTOL, G1_EPP_HAND], ids=["g1", "g3", "g1_epp_hand"])
def test_avionics_names_are_known_ardupilot_params(req: OperationalRequirements) -> None:
    sizing = size_aircraft(req)
    assert set(ap.avionics_params(sizing.avionics_set)) <= KNOWN_PARAMS


def test_legacy_sizing_without_avionics_keeps_defaults() -> None:
    params = ap.avionics_params(None)
    assert params["ARSPD_USE"] == 1 and params["BATT_MONITOR"] == 4 and params["THR_FAILSAFE"] == 2


def test_generate_params_carries_avionics_over_a_saved_design(g1: AvionicsSet) -> None:
    inputs = load_design("g1")
    sizing = inputs[1].model_copy(update={"avionics_set": g1})
    params = pg.generate_params(build_flight_model(*inputs), sizing, inputs[2])
    assert params["ARSPD_TYPE"] == g1.airspeed.ardupilot_arspd_type and params["GPS1_TYPE"] == 9
    assert params["BATT_MONITOR"] == g1.power_module.batt_monitor and params["THR_FAILSAFE"] == 2
    assert set(params) <= KNOWN_PARAMS
    assert pg.hardware_notes(sizing)


def test_param_file_header_lists_builder_notes(tmp_path: Path, g1: AvionicsSet) -> None:
    out = pg.write_param_file({"GPS1_TYPE": 9}, tmp_path / "a.param", header="\n".join(ap.avionics_comments(g1)))
    assert "# RC loss, per mode" in out.read_text()
