"""The researched avionics catalogue (spec 7.1): named GPS, airspeed, power-module, receiver and datalink rows."""

import sqlite3
from pathlib import Path

import pytest

from src.schemas.avionics_catalog import (
    AIRSPEED_SENSORS,
    GPS_UNITS,
    POWER_MODULES,
    PRICE_NOT_FOUND,
    RC_RECEIVERS,
    TELEMETRY_LINKS,
)
from src.schemas.components import AirspeedSensor, GpsUnit, PowerModule, RcReceiver, TelemetryLink
from src.schemas.payload_catalog import QUOTE_ONLY
from src.tools.cost.price_list import default_price_list, reference_text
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
# ArduPilot Plane-4.7.2 enum values (libraries/AP_GPS, AP_Airspeed, AP_BattMonitor, RC_Channel, AP_SerialManager):
# GPS1_TYPE 9 = DroneCAN; ARSPD_TYPE 1 = I2C-MS4525D0, 8 = DroneCAN; BATT_MONITOR 4 = analog V+I, 8 = DroneCAN
# BatteryInfo, 21 = INA2XX; RC_PROTOCOLS bit 9 = CRSF; SERIALn_PROTOCOL 2 = MAVLink2. Pinned per named row.
GPS_TYPE = {"CubePilot Here3": 9, "CubePilot Here4": 9}
ARSPD_TYPE_BY_BUS = {"i2c": 1, "dronecan": 8}
BATT_MONITOR = {"ARK PAB power module": 21, "Holybro PM06 V2-14S power module": 4,
                "CSKY GaN DroneCAN PMU (10S-14S)": 8}
CRSF_BIT = 9
MAVLINK2 = 2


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


def test_blusdr_90_ul_is_rated_for_its_product_page_range() -> None:
    link = next(t for t in _rows("telemetry_links") if t.name == "DTC BluSDR-90-UL")
    assert link.rated_range_km == 90.0  # "over 90 km" (the 150 km on the family page belongs to the 90-R)


def test_80_km_light_link_depends_on_an_inferred_pair() -> None:
    needed_km = LINK_RANGE_MARGIN * 80.0
    light = [l for l in _rows("telemetry_links") if l.mass_kg <= 1.0 and l.rated_range_km >= needed_km]
    assert light, "no link of 1 kg or less is rated for 1.25 x 80 km"
    # the only such links are the assumed Doodle radio + Boost pairs: their range is inferred, not published
    assert all(l.range_inferred and "(assumed pair)" in l.name for l in light)
    assert [l for l in _rows("telemetry_links") if l.mass_kg <= 1.0 and not l.range_inferred and l.rated_range_km >= needed_km] == []


def test_inferred_pairs_are_flagged_with_their_ground_end() -> None:
    inferred = [l for l in _rows("telemetry_links") if l.range_inferred]
    assert len(inferred) == 2
    for link in inferred:
        assert link.range_note and "unstated" in link.range_note
        assert link.power_basis and "sum of the two maximum published draws" in link.power_basis
        assert "Boost" in link.ground_unit_name and link.ground_mass_kg == pytest.approx(link.mass_kg)
    assert not any(l.range_inferred for l in _rows("telemetry_links") if "Boost" not in l.name)


def test_blusdr_6_is_the_boxed_variant_with_a_typical_power() -> None:
    link = next(l for l in _rows("telemetry_links") if l.name == "DTC BluSDR-6")
    assert (link.mass_kg, link.power_w, link.rated_range_km) == (pytest.approx(0.062), 4.0, 6.0)
    assert "no peak published" in link.power_basis


def test_blusdr_90_ul_row_is_the_cooled_heatsink_assembly() -> None:
    link = next(t for t in _rows("telemetry_links") if t.name == "DTC BluSDR-90-UL")
    # datasheet: "External heatsink or fan required"; heatsink assembly 300 g, 132 x 60 x 40 mm (bare module 210 g)
    assert (link.mass_kg, link.length_m, link.width_m, link.height_m) == pytest.approx((0.300, 0.132, 0.060, 0.040))


def test_blusdr_and_doodle_labs_links_are_catalogued() -> None:
    names = {link.name for link in _rows("telemetry_links")}
    assert any(n.startswith("Doodle Labs") for n in names)
    assert any(n.startswith("DTC BluSDR") for n in names)


def test_prices_come_from_the_price_list_or_are_marked() -> None:
    prices = default_price_list()
    for table in TABLES:
        for row in _rows(table):
            text = reference_text(prices, row.name)
            if text is None:
                assert row.reference_price_usd in (PRICE_NOT_FOUND, QUOTE_ONLY), (table, row.name)
            else:
                assert row.reference_price_usd == text, (table, row.name)


def test_ardupilot_values_are_known_params() -> None:
    names = set(PARAM_NAMES.read_text().split())
    assert {"GPS1_TYPE", "ARSPD_TYPE", "BATT_MONITOR", "BATT_VOLT_MULT", "BATT_AMP_PERVLT", "RC_PROTOCOLS",
            "SERIAL1_PROTOCOL"} <= names
    assert {g.name: g.ardupilot_gps_type for g in _rows("gps_units")} == GPS_TYPE
    assert all(a.ardupilot_arspd_type == ARSPD_TYPE_BY_BUS[a.bus] for a in _rows("airspeed_sensors"))
    assert {p.name: p.batt_monitor for p in _rows("power_modules")} == BATT_MONITOR
    assert all(r.rc_protocols_bit == CRSF_BIT for r in _rows("rc_receivers"))
    assert all(t.serial_protocol == MAVLINK2 for t in _rows("telemetry_links"))
    analog = [p for p in _rows("power_modules") if p.batt_monitor == 4]
    assert analog and all(p.volt_mult and p.amp_per_volt for p in analog)


def test_rows_are_unique_and_links_carry_power() -> None:
    for table in TABLES:
        names = [r.name for r in _rows(table)]
        assert len(names) == len(set(names)), table
    assert all(link.power_w and link.power_basis for link in _rows("telemetry_links"))  # one stated basis per link
    assert all(a.mass_includes for a in _rows("airspeed_sensors"))  # every airspeed mass says what it covers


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
    assert len(load_catalog(catalog, "payloads")) == 34  # 35 less the LiDAR row (removed 2026-12-17)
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
