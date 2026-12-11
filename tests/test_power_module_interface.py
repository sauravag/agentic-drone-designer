"""The power module's monitor interface matches the flight controller's power ports (final review I2, ruling F-2).

Cube Orange+ (standard / ADS-B carrier): POWER1/POWER2 carry analog CURRENT/VOLTAGE pins, plus CAN1&2 for DroneCAN.
ARK Jetson PAB carrier (ARKV6X): POWER1-3 are I2C (Molex CLIK-Mate), plus CAN1/CAN2. Sources in avionics_catalog.
"""

from typing import Final

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.avionics_catalog import ARK_POWER1_I2C_BUS, FC_POWER_INTERFACES
from src.schemas.components import PowerModule
from src.schemas.requirements import ARK_JETSON_PAB, CUBE_ORANGE_PLUS, OperationalRequirements
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical import run_set
from src.tools.electrical.avionics_set import PowerModuleError, choose_power_module, select_avionics
from src.tools.flight_control import avionics_params as ap
from src.tools.sizing.mission_solver import size_aircraft
from src.ui.examples import G1_ELECTRIC_FW
from tests.reference_designs import CASES
from tests.test_flight_control import KNOWN_PARAMS

SIX_S_CHARGED_V: Final[float] = 25.2
LIGHT_CURRENT_A: Final[float] = 40.0
HV_BUS_V: Final[float] = 210.0


def _req(**update: object) -> OperationalRequirements:
    return OperationalRequirements(**{**G1_ELECTRIC_FW.model_dump(), **update})


def _module(name_start: str) -> PowerModule:
    return next(m for m in catalog_rows("power_modules") if m.name.startswith(name_start))


def test_every_module_states_its_interface() -> None:
    interfaces = {m.name: m.interface for m in catalog_rows("power_modules")}
    assert interfaces == {"ARK PAB power module": "i2c", "Holybro PM06 V2-14S power module": "analog",
                          "CSKY GaN DroneCAN PMU (4S-14S)": "dronecan"}


def test_flight_controller_ports_come_from_the_vendor_docs() -> None:
    assert FC_POWER_INTERFACES[CUBE_ORANGE_PLUS] == ("analog", "dronecan")
    assert FC_POWER_INTERFACES[ARK_JETSON_PAB] == ("i2c", "dronecan")


def test_selection_only_picks_a_compatible_module() -> None:
    rows = catalog_rows("power_modules")
    cube = FC_POWER_INTERFACES[CUBE_ORANGE_PLUS]
    ark = FC_POWER_INTERFACES[ARK_JETSON_PAB]
    # the I2C ARK PAB is the lightest, but a Cube cannot read it: the analog PM06 instead
    assert choose_power_module(rows, SIX_S_CHARGED_V, LIGHT_CURRENT_A, cube).module == _module("Holybro PM06")
    assert choose_power_module(rows, SIX_S_CHARGED_V, LIGHT_CURRENT_A, ark).module == _module("ARK PAB")
    assert choose_power_module(rows, 50.4, LIGHT_CURRENT_A, ark).module == _module("CSKY")  # above the PAB's 33 V
    assert choose_power_module(rows, HV_BUS_V, LIGHT_CURRENT_A, cube).module.interface in cube
    with pytest.raises(PowerModuleError, match="no power module the flight controller can read"):
        choose_power_module([_module("ARK PAB")], SIX_S_CHARGED_V, LIGHT_CURRENT_A, cube)


@pytest.mark.parametrize("case", ["g1", "g1_vtail"])
def test_cube_references_no_longer_pair_with_the_i2c_ark_module(case: str) -> None:
    avionics = size_aircraft(CASES[case]).avionics_set
    assert avionics is not None and avionics.flight_controller_id == CUBE_ORANGE_PLUS
    assert avionics.power_module.interface in FC_POWER_INTERFACES[CUBE_ORANGE_PLUS]
    params = ap.avionics_params(avionics)
    assert params["BATT_MONITOR"] == 4 and "BATT_VOLT_MULT" in params and "BATT_AMP_PERVLT" in params
    assert "BATT_I2C_BUS" not in params


def test_ark_design_takes_the_i2c_module_on_its_power1_bus() -> None:
    avionics = select_avionics(_req(flight_controller=ARK_JETSON_PAB), DEFAULT_ASSUMPTIONS, SIX_S_CHARGED_V,
                               LIGHT_CURRENT_A)
    assert avionics.power_module == _module("ARK PAB")
    params = ap.avionics_params(avionics)
    assert (params["BATT_MONITOR"], params["BATT_I2C_BUS"]) == (21, ARK_POWER1_I2C_BUS)
    assert "BATT_VOLT_MULT" not in params
    assert set(params) <= KNOWN_PARAMS


def test_connection_table_routes_the_module_to_the_right_port() -> None:
    def pm_note(fc: str) -> str:
        avionics = select_avionics(_req(flight_controller=fc), DEFAULT_ASSUMPTIONS, SIX_S_CHARGED_V, LIGHT_CURRENT_A)
        inputs = run_set.RunInputs(None, avionics, 0.0, False, (), ())
        _, loads = run_set.run_loads(inputs, strict=False)
        return next(ld.note for ld in loads if ld.connector == "pm_cable")
    assert "POWER1 (analog voltage/current sense)" in pm_note(CUBE_ORANGE_PLUS)
    assert "POWER1 (I2C" in pm_note(ARK_JETSON_PAB)


def test_builder_supplied_sensing_on_the_ark_is_not_analog() -> None:
    avionics = select_avionics(_req(flight_controller=ARK_JETSON_PAB), DEFAULT_ASSUMPTIONS, HV_BUS_V, LIGHT_CURRENT_A)
    assert avionics.builder_supplied_sensing
    assert ap.avionics_params(avionics)["BATT_MONITOR"] == 8  # the ARK carrier has no analog power port


def test_a_legacy_module_record_without_an_interface_loads() -> None:
    raw = _module("ARK PAB").model_dump(exclude={"interface"})
    assert PowerModule.model_validate(raw).interface == "i2c"
    raw = _module("Holybro PM06").model_dump(exclude={"interface"})
    assert PowerModule.model_validate(raw).interface == "analog"
