"""The FPV drive model (Task 9): site air, the propulsor of one motor and propeller on the FPV table grid (FR-26),
static points refused outside the table (FR-22), the calibrated drive (FR-25), and real hover inside the tables."""

from typing import Final

import pytest

from src.schemas.fpv_references import ThrustTableRow
from src.schemas.requirements import ISA_OFFSET_MAX_C, MAX_TAKEOFF_ALTITUDE_M
from src.tools.database.catalog_variants import ESC_EFFICIENCY_SMALL
from src.tools.database.fpv_seed import FpvCatalog, registered_fpv_catalog
from src.tools.fpv.calibration import (CalibrationSet, DriveTerms, PropFactors, calibrated_drive, motor_family)
from src.tools.fpv.drive import (SEA_LEVEL_SITE, FpvDrive, FpvSite, OutsideTableError, air_on_table, drive_point,
                                 drive_thrust_n, fpv_propulsor, fpv_site, fpv_table, static_thrust_n)
from src.tools.propulsion.prop_tables import FPV_GRID
from src.tools.propulsion.propulsor import shaft_for_thrust
from src.tools.sizing.aero_model import air_properties, speed_of_sound_ms
from src.units import G0, INCH_TO_M
from tests.fpv_fixtures import fixture_motor, fixture_propeller

LOW_THROTTLE: Final[float] = 0.02  # FIXTURE: too little voltage to spin the prop up to its table's lowest rpm
# FIXTURE: a winding and current rating that would spin the 5 in prop past its table's tip-Mach top
FAST_MOTOR: Final[dict[str, float]] = {"kv": 4000.0, "max_current_a": 500.0}
STRATOSPHERE_M: Final[float] = 30_000.0  # far thinner air than any table's density axis reaches
BUS_V: Final[float] = 24.0
ROTORS: Final[int] = 4
MOTOR_NAME: Final[str] = "FIXTURE 2207 1950KV"
SHORT_MESSAGE_CHARS: Final[int] = 200  # the old message embedded the ~450-character provenance
FIXTURE_SET: Final[CalibrationSet] = CalibrationSet(  # FIXTURE factors, not fitted
    props=(PropFactors("FIXTURE 5x4.3x3", thrust_factor=1.2, power_factor=0.9),),
    drives=(DriveTerms("FIXTURE 2207", series_resistance_ohm=0.03, throttle_exponent=0.9),),
    held_out_motor=None, provenance="FIXTURE")


def _site_kwargs(site: FpvSite) -> dict[str, float]:
    return {"rho": site.rho, "mu": site.mu, "speed_of_sound_ms": site.speed_of_sound_ms}


def test_sea_level_site_is_isa_sea_level() -> None:
    rho, mu = air_properties(0.0, 0.0)
    assert SEA_LEVEL_SITE == FpvSite(rho=rho, mu=mu, speed_of_sound_ms=speed_of_sound_ms(0.0, 0.0))
    assert fpv_site(0.0, 0.0) == SEA_LEVEL_SITE
    assert fpv_site(2000.0, 20.0).rho < SEA_LEVEL_SITE.rho


def test_fpv_propulsor_is_a_lift_rotor_on_the_fpv_grid() -> None:
    motor, prop = fixture_motor(), fixture_propeller()
    propulsor = fpv_propulsor(motor, prop, BUS_V)
    assert propulsor.role == "lift"
    assert propulsor.esc_efficiency == ESC_EFFICIENCY_SMALL
    assert (propulsor.kv, propulsor.rm_ohm, propulsor.i0_a) == (motor.kv, motor.rm_ohm, motor.i0_a)
    assert propulsor.bus_voltage_v == BUS_V
    assert propulsor.table.n_blades == prop.blades
    assert propulsor.table.diameter_m == pytest.approx(5.0 * INCH_TO_M)
    assert propulsor.table.grid == FPV_GRID.spec  # FR-26


def test_air_on_table_at_sea_level_but_not_in_the_stratosphere() -> None:
    assert air_on_table(fixture_propeller(), SEA_LEVEL_SITE)
    assert not air_on_table(fixture_propeller(), fpv_site(STRATOSPHERE_M, 0.0))


def test_point_below_table_floor_raises_out_of_range() -> None:
    with pytest.raises(OutsideTableError, match="below the table floor"):
        static_thrust_n(fpv_propulsor(fixture_motor(), fixture_propeller(), BUS_V), LOW_THROTTLE, SEA_LEVEL_SITE)


def test_point_above_table_ceiling_raises_out_of_range() -> None:
    # FR-22: never hold the thrust at the table top as if it were a prediction
    propulsor = fpv_propulsor(fixture_motor(**FAST_MOTOR), fixture_propeller(), BUS_V)
    with pytest.raises(OutsideTableError, match="above the table ceiling"):
        static_thrust_n(propulsor, 1.0, SEA_LEVEL_SITE)


# --- the calibrated drive (FR-25) ------------------------------------------------------------------------------------

def test_motor_family_drops_the_kv() -> None:
    assert motor_family("Hobbywing XRotor 2807 1300KV") == "Hobbywing XRotor 2807"
    assert motor_family(MOTOR_NAME) == "FIXTURE 2207"
    with pytest.raises(ValueError, match="KV"):
        motor_family("FIXTURE 2207 motor")


def test_calibrated_drive_scales_the_table_and_adds_the_drive_terms() -> None:
    # Arrange
    motor, prop = fixture_motor(name=MOTOR_NAME), fixture_propeller()
    raw = fpv_propulsor(motor, prop, BUS_V)
    # Act
    drive: FpvDrive = calibrated_drive(motor, prop, BUS_V, FIXTURE_SET)
    # Assert: CT x 1.2 and CP x 0.9 cell by cell; series resistance on the winding; throttle mapped by its exponent
    assert drive.propulsor.table.ct[3][4][5] == pytest.approx(1.2 * raw.table.ct[3][4][5])
    assert drive.propulsor.table.cp[3][4][5] == pytest.approx(0.9 * raw.table.cp[3][4][5])
    assert drive.propulsor.rm_ohm == pytest.approx(motor.rm_ohm + 0.03)
    assert drive.throttle_exponent == 0.9
    expected: float = static_thrust_n(drive.propulsor, 0.6 ** 0.9, SEA_LEVEL_SITE)
    assert drive_thrust_n(drive, 0.6, SEA_LEVEL_SITE) == pytest.approx(expected)
    point = drive_point(drive, expected, SEA_LEVEL_SITE)
    assert point.electrical_power_w > 0.0


def test_calibrated_drive_refuses_an_uncalibrated_prop_or_family() -> None:
    with pytest.raises(ValueError, match="no calibration"):
        calibrated_drive(fixture_motor(name=MOTOR_NAME), fixture_propeller(name="FIXTURE other"), BUS_V,
                         FIXTURE_SET)
    with pytest.raises(ValueError, match=r"motor family 'FIXTURE 2306' \(calibrated: FIXTURE 2207\)"):
        calibrated_drive(fixture_motor(name="FIXTURE 2306 1700KV"), fixture_propeller(), BUS_V, FIXTURE_SET)
    # review M-2: both missing parts are named, and the provenance is not dumped into the message
    with pytest.raises(ValueError, match="propeller 'FIXTURE other'.* or motor family 'FIXTURE 2306'") as caught:
        calibrated_drive(fixture_motor(name="FIXTURE 2306 1700KV"), fixture_propeller(name="FIXTURE other"), BUS_V,
                         FIXTURE_SET)
    assert len(str(caught.value)) < SHORT_MESSAGE_CHARS


# --- the real catalogue: hover inside the FPV tables (FR-26) ---------------------------------------------------------

@pytest.mark.parametrize("site", [SEA_LEVEL_SITE, fpv_site(MAX_TAKEOFF_ALTITUDE_M, ISA_OFFSET_MAX_C)],
                         ids=["sea-level", "hottest-highest-site"])
def test_commercial_build_hover_lies_inside_every_same_size_prop_table(site: FpvSite) -> None:
    # hover thrust per rotor (all-up weight / 4) of every catalogued build is reachable on the FPV table of every
    # catalogued prop of its size class, without extrapolation
    catalog: FpvCatalog = registered_fpv_catalog()
    misses: list[str] = []
    for build in catalog.builds:
        hover_n: float = build.all_up_weight_kg * G0 / ROTORS
        for prop in (p for p in catalog.propellers if p.size_class_in == build.prop_size_in):
            if shaft_for_thrust(fpv_table(prop), hover_n, 0.0, **_site_kwargs(site)) is None:
                misses.append(f"{build.name} / {prop.name}")
    assert misses == []


def test_every_maker_row_names_a_motor_with_a_kv_suffix() -> None:
    rows: tuple[ThrustTableRow, ...] = registered_fpv_catalog().thrust_tables
    assert all(motor_family(r.motor_name) for r in rows)
