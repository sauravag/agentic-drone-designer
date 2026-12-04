"""FPV drive model and the 15 % thrust-table gate per propeller family (Task 9, spec §10.3, rulings PF-11, FR-14,
FR-22). Fixture rows are FIXTURE values built from the model's own output, so each test knows its miss in advance."""

import dataclasses
from typing import Final, Optional

import pytest

from src.schemas.fpv_components import FpvPropeller
from src.schemas.fpv_references import ThrustTableRow
from src.tools.database.catalog_variants import ESC_EFFICIENCY_SMALL
from src.tools.database.fpv_seed import FpvCatalog, registered_fpv_catalog
from src.tools.fpv.drive import (SEA_LEVEL_SITE, FpvSite, OutsideTableError, air_on_table, fpv_propulsor, fpv_site)
from src.tools.fpv.prop_gate import (BELOW_FLOOR, NO_VOLTAGE, THRUST_GATE_MAX_MISS, FamilyGate, family_gate,
                                     gate_notes, modelled_power_w, modelled_thrust_n, offered_propellers)
from src.tools.sizing.aero_model import air_properties, speed_of_sound_ms
from src.units import G0, G_TO_KG, INCH_TO_M
from tests.fpv_fixtures import fixture_catalog, fixture_motor, fixture_propeller, fixture_thrust_row

FAMILY: Final[str] = "FX"
GATE_THROTTLES: Final[tuple[float, ...]] = (0.5, 0.75, 1.0)
LOW_THROTTLE: Final[float] = 0.02  # FIXTURE: too little voltage to spin the prop up to its table's lowest rpm
# FIXTURE: a winding and current rating that would spin the 5 in prop past its table's tip-Mach top
FAST_MOTOR: Final[dict[str, float]] = {"kv": 4000.0, "max_current_a": 500.0}
STRATOSPHERE_M: Final[float] = 30_000.0  # far thinner air than any table's density axis reaches


def _prop(**over: object) -> FpvPropeller:
    return fixture_propeller(family=FAMILY, **over)


def _base_catalog(motor: Optional[dict[str, float]] = None, **over: object) -> FpvCatalog:
    return fixture_catalog(motors=(fixture_motor(**(motor or {})),), propellers=(_prop(),), **over)


def _row(throttle: float, thrust_g: float = 1.0, **over: object) -> ThrustTableRow:
    return fixture_thrust_row(throttle=throttle, thrust_g=thrust_g, **over)


def _scaled_row(catalog: FpvCatalog, throttle: float, scale: float, power_scale: Optional[float]) -> ThrustTableRow:
    """A row whose thrust is the model's own x `scale` and whose V x I is the model's power x `power_scale` (no
    current when None)."""
    probe: ThrustTableRow = _row(throttle)
    probe_catalog: FpvCatalog = dataclasses.replace(catalog, thrust_tables=(probe,))
    thrust_g: float = modelled_thrust_n(probe, probe_catalog) / (G_TO_KG * G0) * scale
    current_a: Optional[float] = None
    if power_scale is not None:
        current_a = modelled_power_w(probe, probe_catalog) * power_scale / probe.voltage_v
    return _row(throttle, thrust_g=thrust_g, current_a=current_a)


def catalog_with_rows(scale: float, power_scale: Optional[float] = 1.0,
                      throttles: tuple[float, ...] = GATE_THROTTLES) -> FpvCatalog:
    """FIXTURE catalogue whose thrust rows are the model's own thrust x `scale` (power x `power_scale`)."""
    base: FpvCatalog = _base_catalog()
    rows = tuple(_scaled_row(base, t, scale, power_scale) for t in throttles)
    return dataclasses.replace(base, thrust_tables=rows)


# --- drive model ---------------------------------------------------------------------------------------------------

def test_sea_level_site_is_isa_sea_level() -> None:
    rho, mu = air_properties(0.0, 0.0)
    assert SEA_LEVEL_SITE == FpvSite(rho=rho, mu=mu, speed_of_sound_ms=speed_of_sound_ms(0.0, 0.0))
    assert fpv_site(0.0, 0.0) == SEA_LEVEL_SITE


def test_hot_high_site_is_thinner() -> None:
    site: FpvSite = fpv_site(2000.0, 20.0)
    assert site.rho < SEA_LEVEL_SITE.rho


def test_fpv_propulsor_is_a_lift_rotor_with_the_small_esc_efficiency() -> None:
    motor, prop = fixture_motor(), _prop()
    propulsor = fpv_propulsor(motor, prop, 24.0)
    assert propulsor.role == "lift"
    assert propulsor.esc_efficiency == ESC_EFFICIENCY_SMALL
    assert (propulsor.kv, propulsor.rm_ohm, propulsor.i0_a) == (motor.kv, motor.rm_ohm, motor.i0_a)
    assert propulsor.bus_voltage_v == 24.0
    assert propulsor.table.n_blades == prop.blades
    assert propulsor.table.diameter_m == pytest.approx(5.0 * INCH_TO_M)


def test_air_on_table_at_sea_level_but_not_in_the_stratosphere() -> None:
    assert air_on_table(_prop(), SEA_LEVEL_SITE)
    assert not air_on_table(_prop(), fpv_site(STRATOSPHERE_M, 0.0))


def test_modelled_thrust_is_the_propulsor_thrust_at_isa_sea_level() -> None:
    # Arrange
    catalog: FpvCatalog = _base_catalog()
    row: ThrustTableRow = _row(0.75)
    # Act
    modelled: float = modelled_thrust_n(row, catalog)
    # Assert
    direct: float = fpv_propulsor(fixture_motor(), _prop(), row.voltage_v).thrust_n(
        row.throttle, 0.0, rho=SEA_LEVEL_SITE.rho, mu=SEA_LEVEL_SITE.mu,
        speed_of_sound_ms=SEA_LEVEL_SITE.speed_of_sound_ms)
    assert modelled == direct > 0.0


def test_point_below_table_floor_raises_out_of_range() -> None:
    with pytest.raises(OutsideTableError, match="below the table floor"):
        modelled_thrust_n(_row(LOW_THROTTLE), _base_catalog())


def test_point_above_table_ceiling_raises_out_of_range() -> None:
    # FR-22: never hold the thrust at the table top as if it were a prediction
    with pytest.raises(OutsideTableError, match="above the table ceiling"):
        modelled_thrust_n(_row(1.0), _base_catalog(motor=FAST_MOTOR))


# --- the gate --------------------------------------------------------------------------------------------------------

def test_family_within_gate_is_offered() -> None:
    gate: FamilyGate = family_gate(FAMILY, catalog_with_rows(scale=1.10))
    assert gate.passed and gate.worst_miss == pytest.approx(1 - 1 / 1.10)
    assert gate.rows_checked == len(GATE_THROTTLES)


def test_family_beyond_gate_is_not_offered() -> None:
    gate: FamilyGate = family_gate(FAMILY, catalog_with_rows(scale=1.20))
    assert not gate.passed and "15 %" in gate.reason
    assert gate.worst_miss == pytest.approx(1 - 1 / 1.20)


def test_model_above_table_counts_as_a_miss_too() -> None:
    gate: FamilyGate = family_gate(FAMILY, catalog_with_rows(scale=0.80))
    assert not gate.passed and gate.worst_miss == pytest.approx(1 / 0.80 - 1)


def test_gate_uses_the_worst_row() -> None:
    # Arrange: rows at the model's own thrust, then one at 1.20
    good: FpvCatalog = catalog_with_rows(scale=1.0, throttles=(0.5, 0.75))
    bad: FpvCatalog = catalog_with_rows(scale=1.20, throttles=(1.0,))
    catalog: FpvCatalog = dataclasses.replace(good, thrust_tables=good.thrust_tables + bad.thrust_tables)
    # Act
    gate: FamilyGate = family_gate(FAMILY, catalog)
    # Assert
    assert not gate.passed
    assert gate.worst_miss == pytest.approx(1 - 1 / 1.20)


def test_power_beyond_gate_fails_the_family() -> None:
    gate: FamilyGate = family_gate(FAMILY, catalog_with_rows(scale=1.0, power_scale=1.25))
    assert not gate.passed and "15 %" in gate.reason
    assert gate.worst_thrust_miss == pytest.approx(0.0, abs=1e-9)
    assert gate.worst_power_miss == pytest.approx(1 - 1 / 1.25)


def test_row_without_current_is_gated_on_thrust_only_and_says_so() -> None:
    gate: FamilyGate = family_gate(FAMILY, catalog_with_rows(scale=1.05, power_scale=None))
    assert gate.passed and gate.worst_power_miss is None
    assert all(not check.power_checked for check in gate.rows)
    assert "power not checked" in gate.reason


def test_row_without_voltage_is_not_gated() -> None:
    catalog: FpvCatalog = _base_catalog(thrust_tables=(_row(0.75, voltage_v=None, current_a=None),))
    gate: FamilyGate = family_gate(FAMILY, catalog)
    assert not gate.passed and gate.rows_checked == 0
    assert gate.rows[0].not_gated == NO_VOLTAGE


def test_row_below_table_floor_is_not_gated() -> None:
    # Arrange: two good rows plus one the model cannot place on its table
    good: FpvCatalog = catalog_with_rows(scale=1.0, throttles=(0.5, 1.0))
    catalog: FpvCatalog = dataclasses.replace(good, thrust_tables=good.thrust_tables + (_row(LOW_THROTTLE),))
    # Act
    gate: FamilyGate = family_gate(FAMILY, catalog)
    # Assert: the floor row is recorded, not compared, and does not fail the family
    assert gate.passed and gate.rows_checked == 2
    assert [check.not_gated for check in gate.rows].count(BELOW_FLOOR) == 1
    assert "1 not gated (below table floor)" in gate.reason


def test_family_with_only_ungated_rows_is_not_offered() -> None:
    gate: FamilyGate = family_gate(FAMILY, _base_catalog(thrust_tables=(_row(LOW_THROTTLE),)))
    assert not gate.passed and gate.worst_miss is None
    assert "no row inside the model's range" in gate.reason


def test_family_without_thrust_table_is_not_offered() -> None:
    gate: FamilyGate = family_gate(FAMILY, _base_catalog(thrust_tables=()))
    assert not gate.passed and gate.reason == "no thrust table"
    assert gate.rows_checked == 0 and gate.worst_miss is None


def test_row_naming_an_unknown_motor_fails_loudly() -> None:
    catalog: FpvCatalog = _base_catalog(thrust_tables=(_row(0.75, motor_name="no such motor"),))
    with pytest.raises(ValueError, match="no such motor"):
        family_gate(FAMILY, catalog)


def test_offered_props_filter_size_class() -> None:
    # Arrange: a passed family with a 5 in and a 7 in member
    seven: FpvPropeller = _prop(name="FIXTURE 7x4x3", size_class_in=7, diameter_m=7.0 * INCH_TO_M)
    base: FpvCatalog = catalog_with_rows(scale=1.0)
    catalog: FpvCatalog = dataclasses.replace(base, propellers=base.propellers + (seven,))
    # Act + Assert
    assert [p.name for p in offered_propellers(catalog, 5)] == ["FIXTURE 5x4.3x3"]
    assert [p.name for p in offered_propellers(catalog, 7)] == ["FIXTURE 7x4x3"]


def test_failed_family_offers_nothing() -> None:
    assert offered_propellers(catalog_with_rows(scale=1.20), 5) == ()


def test_gate_notes_state_the_controllers_call() -> None:
    notes: tuple[str, ...] = gate_notes(catalog_with_rows(scale=1.0))
    assert any("15 %" in n and "controller's call" in n and "ISA sea level" in n for n in notes)
    assert any(n.startswith(f"{FAMILY}: pass") for n in notes)


def test_gate_threshold_is_fifteen_percent() -> None:
    assert THRUST_GATE_MAX_MISS == 0.15


# --- the real catalogue ----------------------------------------------------------------------------------------------

def test_real_catalogue_gate_accounts_for_every_row() -> None:
    catalog: FpvCatalog = registered_fpv_catalog()
    families: set[str] = {p.family for p in catalog.propellers}
    gates = [family_gate(f, catalog) for f in sorted(families)]
    assert sum(len(g.rows) for g in gates) == len(catalog.thrust_tables)
    for gate in gates:
        assert all((check.thrust_miss is None) == (check.not_gated is not None) for check in gate.rows)
    notes: tuple[str, ...] = gate_notes(catalog)
    assert len(notes) == len(families) + 1
