"""The researched avionics catalogue (spec 7.1): named GPS, airspeed, power-module, receiver and datalink rows."""

import re
import sqlite3
from pathlib import Path

import pytest

from src.schemas.avionics_catalog import (
    AIRSPEED_SENSORS,
    AVIONICS_RESEARCH_DATE,
    GPS_UNITS,
    POWER_MODULES,
    PRICE_NOT_FOUND,
    RC_RECEIVERS,
    TELEMETRY_LINKS,
)
from src.schemas.components import AirspeedSensor, GpsUnit, PowerModule, RcReceiver, TelemetryLink
from src.schemas.payload_catalog import NOT_PUBLIC, QUOTE_ONLY
from src.tools.database.matcher import load_catalog, part_by_name
from src.tools.database.seed_data import CATALOG_TABLES, CATALOG_VERSION, catalog_rows, catalog_version, seed_database

TABLES = {
    "gps_units": GpsUnit,
    "airspeed_sensors": AirspeedSensor,
    "power_modules": PowerModule,
    "rc_receivers": RcReceiver,
    "telemetry_links": TelemetryLink,
}
COMBAT_RADII_KM = (10.0, 50.0, 100.0, 150.0)  # the reference missions G1-G3 and the top of the range
LINK_RANGE_MARGIN = 1.25  # spec 7.2
RC_LOCAL_RANGE_KM = 2.0
MIN_HV_MODULE_SERIES = 14  # the highest COTS power module found is a 14S one; HV buses beyond are a documented gap
LI_ION_MAX_CELL_V = 4.2
PARAM_NAMES = Path(__file__).parent / "data" / "arduplane_4.7.2_param_names.txt"
# ArduPilot Plane-4.7.2 @Values / @Bitmask (libraries/AP_GPS, AP_Airspeed, AP_BattMonitor, RC_Channel).
GPS1_TYPES = {0, 1, 2, 5, 6, 7, 8, 9, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26}
ARSPD_TYPES = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 100}
BATT_MONITORS = {0, *range(3, 33)}
RC_PROTOCOL_BITS = {*range(0, 17), 18}
SERIAL_PROTOCOLS = {1, 2, 5, 23, 28, 32, 34, 35}
DATED_PRICE = re.compile(rf"{AVIONICS_RESEARCH_DATE}\)$")


def _rows(table: str) -> list:
    return catalog_rows(table)


@pytest.mark.parametrize("table", TABLES)
def test_tables_are_registered_and_typed(table: str) -> None:
    assert CATALOG_TABLES[table] is TABLES[table]
    assert _rows(table) and all(isinstance(r, TABLES[table]) for r in _rows(table))


def test_no_compass_or_barometer_tables() -> None:
    assert not {"compasses", "barometers", "compass_units", "baro_units"} & set(CATALOG_TABLES)


def test_every_table_has_a_part_for_each_group() -> None:
    assert {"CubePilot Here3", "CubePilot Here4"} <= {g.name for g in _rows("gps_units")}
    airspeed = _rows("airspeed_sensors")  # fitted by default on every design: 3-5+ real digital sensors, both buses
    assert len(airspeed) >= 3 and {a.bus for a in airspeed} == {"i2c", "dronecan"}
    links = _rows("telemetry_links")
    for radius in COMBAT_RADII_KM:  # the datalink must reach 1.25 x the radius at every mission radius
        assert any(link.rated_range_km >= LINK_RANGE_MARGIN * radius for link in links), radius
    assert any(r.rated_range_km is not None and r.rated_range_km >= RC_LOCAL_RANGE_KM for r in _rows("rc_receivers"))
    assert max(m.max_voltage_v for m in _rows("power_modules")) >= LI_ION_MAX_CELL_V * MIN_HV_MODULE_SERIES
    assert all(m.max_current_a >= 30.0 for m in _rows("power_modules"))


def test_blusdr_and_doodle_labs_links_are_catalogued() -> None:
    names = {link.name for link in _rows("telemetry_links")}
    assert any(n.startswith("Doodle Labs") for n in names)
    assert any(n.startswith("DTC BluSDR") for n in names)


def test_prices_are_dated_or_marked() -> None:
    for table in TABLES:
        for row in _rows(table):
            price = row.reference_price_usd
            assert price, (table, row.name)
            assert price in (PRICE_NOT_FOUND, QUOTE_ONLY, NOT_PUBLIC) or DATED_PRICE.search(price), (row.name, price)


def test_ardupilot_values_are_known_params() -> None:
    names = set(PARAM_NAMES.read_text().split())
    assert {"GPS1_TYPE", "ARSPD_TYPE", "BATT_MONITOR", "BATT_VOLT_MULT", "BATT_AMP_PERVLT", "RC_PROTOCOLS",
            "SERIAL1_PROTOCOL"} <= names
    assert all(g.ardupilot_gps_type in GPS1_TYPES for g in _rows("gps_units"))
    assert all(a.ardupilot_arspd_type in ARSPD_TYPES for a in _rows("airspeed_sensors"))
    assert all(p.batt_monitor in BATT_MONITORS for p in _rows("power_modules"))
    assert all(r.rc_protocols_bit in RC_PROTOCOL_BITS for r in _rows("rc_receivers"))
    assert all(t.serial_protocol in SERIAL_PROTOCOLS for t in _rows("telemetry_links"))
    analog = [p for p in _rows("power_modules") if p.batt_monitor == 4]
    assert analog and all(p.volt_mult and p.amp_per_volt for p in analog)


def test_rows_are_unique_and_links_carry_power() -> None:
    for table in TABLES:
        names = [r.name for r in _rows(table)]
        assert len(names) == len(set(names)), table
    assert all(link.power_w for link in _rows("telemetry_links"))


def test_source_rows_match_the_catalogue() -> None:
    sources = {"gps_units": GPS_UNITS, "airspeed_sensors": AIRSPEED_SENSORS, "power_modules": POWER_MODULES,
               "rc_receivers": RC_RECEIVERS, "telemetry_links": TELEMETRY_LINKS}
    assert {t: len(_rows(t)) for t in sources} == {t: len(rows) for t, rows in sources.items()}


def test_catalog_version_bumped() -> None:
    assert CATALOG_VERSION >= 7


@pytest.fixture()
def catalog(tmp_path: Path) -> Path:
    return seed_database(tmp_path / "cots.db")


def test_seeded_db_round_trips_every_new_table(catalog: Path) -> None:
    assert catalog_version(catalog) == CATALOG_VERSION
    for table in TABLES:
        loaded = [r.model_copy(update={"id": None}) for r in load_catalog(catalog, table)]
        assert loaded == _rows(table)
    assert part_by_name(catalog, "gps_units", "CubePilot Here4", GpsUnit).has_compass


def test_legacy_catalog_rows_load(catalog: Path) -> None:
    # A catalogue seeded at the previous version (no avionics tables) still loads its old tables, and is reseeded.
    with sqlite3.connect(catalog) as conn:
        for table in TABLES:
            conn.execute(f"DROP TABLE {table}")
        conn.execute("PRAGMA user_version = 6")
    assert len(load_catalog(catalog, "payloads")) == 35
    assert load_catalog(catalog, "cells")
    from src import pipeline

    pipeline.ensure_catalog(catalog)
    assert catalog_version(catalog) == CATALOG_VERSION and load_catalog(catalog, "gps_units")


def test_minimal_records_validate_without_optional_fields() -> None:
    # Records written before the optional fields existed must still validate.
    GpsUnit(name="g", mass_kg=0.05, ardupilot_gps_type=9, has_compass=True, can_protocol="DroneCAN")
    AirspeedSensor(name="a", mass_kg=0.01, ardupilot_arspd_type=1, bus="i2c")
    PowerModule(name="p", mass_kg=0.02, max_voltage_v=30, max_current_a=60, batt_monitor=21)
    RcReceiver(name="r", mass_kg=0.001, protocol="CRSF", rc_protocols_bit=9)
    TelemetryLink(name="t", mass_kg=0.04, power_w=5, band="x", rated_range_km=10, serial_protocol=2)
