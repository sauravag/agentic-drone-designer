"""The 15 % thrust-table gate per propeller (Task 9; spec §10.3 as amended by the user's calibration decision; rulings
PF-11, FR-22, FR-25 superseding FR-14). A propeller is offered only with maker tables from at least two motors, every
held-out row within 15 % on thrust and on power (V x I) under the fold calibrated without that motor. Fixture rows
are FIXTURE values built from the calibrated model itself, so each test knows its miss in advance."""

import dataclasses
from typing import Final, Optional

import pytest

from src.schemas.fpv_components import FpvPropeller
from src.schemas.fpv_references import ThrustTableRow
from src.tools.database.fpv_seed import FpvCatalog, registered_fpv_catalog
from src.tools.fpv.calibration import Calibration, CalibrationSet, DriveTerms, PropFactors, calibrated_drive
from src.tools.fpv.drive import SEA_LEVEL_SITE, drive_point, drive_thrust_n
from src.tools.fpv.prop_gate import (BELOW_FLOOR, NO_VOLTAGE, THRUST_GATE_MAX_MISS, PropGate, gate_notes,
                                     offered_propellers, prop_gate)
from src.units import G0, G_TO_KG, INCH_TO_M
from tests.fpv_fixtures import fixture_catalog, fixture_motor, fixture_propeller, fixture_thrust_row

PROP: Final[str] = "FIXTURE 5x4.3x3"
SEVEN: Final[str] = "FIXTURE 7x4x3"
MOTOR_A: Final[str] = "FIXTURE 2207 1950KV"
MOTOR_B: Final[str] = "FIXTURE 2207 2400KV"
VOLTS: Final[dict[str, float]] = {MOTOR_A: 24.0, MOTOR_B: 16.0}  # FIXTURE test voltages
THROTTLES: Final[tuple[float, ...]] = (0.5, 0.75, 1.0)
LOW_THROTTLE: Final[float] = 0.02  # FIXTURE: too little voltage to spin the prop up to its table's lowest rpm


def _set(held_out: Optional[str], props: tuple[str, ...] = (PROP, SEVEN)) -> CalibrationSet:
    """FIXTURE factors (not fitted), the same in every fold so the model is known exactly."""
    return CalibrationSet(props=tuple(PropFactors(p, thrust_factor=1.1, power_factor=0.95) for p in props),
                          drives=(DriveTerms("FIXTURE 2207", series_resistance_ohm=0.02, throttle_exponent=0.95),),
                          held_out_motor=held_out, provenance="FIXTURE")


CALIBRATION: Final[Calibration] = Calibration(final=_set(None), folds=(_set(MOTOR_A), _set(MOTOR_B)),
                                              fitted_on="2026-01-01")


def _catalog(rows: tuple[ThrustTableRow, ...] = (), extra_props: tuple[FpvPropeller, ...] = ()) -> FpvCatalog:
    motors = (fixture_motor(name=MOTOR_A, kv=1950.0), fixture_motor(name=MOTOR_B, kv=2400.0))
    return fixture_catalog(motors=motors, propellers=(fixture_propeller(),) + extra_props, thrust_tables=rows)


def _rows(motor_name: str, scale: float = 1.0, power_scale: Optional[float] = 1.0,
          throttles: tuple[float, ...] = THROTTLES, rpm_scale: float = 1.0) -> tuple[ThrustTableRow, ...]:
    """Rows from the calibrated model for (motor, PROP): thrust x `scale`, V x I x `power_scale` (None: no current)."""
    catalog: FpvCatalog = _catalog()
    motor = next(m for m in catalog.motors if m.name == motor_name)
    drive = calibrated_drive(motor, catalog.propellers[0], VOLTS[motor_name], CALIBRATION.final)
    rows: list[ThrustTableRow] = []
    for throttle in throttles:
        thrust: float = drive_thrust_n(drive, throttle, SEA_LEVEL_SITE)
        point = drive_point(drive, thrust, SEA_LEVEL_SITE)
        current: Optional[float] = (None if power_scale is None
                                    else point.electrical_power_w * power_scale / VOLTS[motor_name])
        rows.append(fixture_thrust_row(motor_name=motor_name, propeller_name=PROP, voltage_v=VOLTS[motor_name],
                                       throttle=throttle, thrust_g=thrust / (G_TO_KG * G0) * scale,
                                       current_a=current, rpm=point.rpm * rpm_scale))
    return tuple(rows)


def _gate(rows: tuple[ThrustTableRow, ...], calibration: Calibration = CALIBRATION) -> PropGate:
    return prop_gate(PROP, _catalog(rows), calibration)


def test_prop_within_gate_on_held_out_rows_is_offered() -> None:
    gate: PropGate = _gate(_rows(MOTOR_A) + _rows(MOTOR_B, scale=1.10))
    assert gate.passed and gate.held_out_worst_thrust == pytest.approx(1 - 1 / 1.10)
    assert gate.tables == 2 and gate.motors == (MOTOR_A, MOTOR_B)
    assert gate.rows_checked == 2 * len(THROTTLES)


def test_prop_beyond_gate_is_not_offered() -> None:
    gate: PropGate = _gate(_rows(MOTOR_A) + _rows(MOTOR_B, scale=1.20))
    assert not gate.passed and "15 %" in gate.reason
    assert gate.worst_miss == pytest.approx(1 - 1 / 1.20)


def test_model_above_table_counts_as_a_miss_too() -> None:
    gate: PropGate = _gate(_rows(MOTOR_A) + _rows(MOTOR_B, scale=0.80))
    assert not gate.passed and gate.worst_miss == pytest.approx(1 / 0.80 - 1)


def test_power_beyond_gate_fails_the_prop() -> None:
    gate: PropGate = _gate(_rows(MOTOR_A) + _rows(MOTOR_B, power_scale=1.25))
    assert not gate.passed and "15 %" in gate.reason
    assert gate.held_out_worst_thrust == pytest.approx(0.0, abs=1e-9)
    assert gate.held_out_worst_power == pytest.approx(1 - 1 / 1.25)


def test_rpm_error_is_reported_but_does_not_gate() -> None:  # FR-27: rpm is fitted and reported; FR-25 gates T, P
    gate: PropGate = _gate(_rows(MOTOR_A) + _rows(MOTOR_B, rpm_scale=1.25))
    assert gate.passed
    assert gate.held_out_worst_rpm == pytest.approx(1 - 1 / 1.25)
    assert "rpm" in gate.reason


def test_fit_error_is_reported_from_the_final_calibration() -> None:
    gate: PropGate = _gate(_rows(MOTOR_A) + _rows(MOTOR_B, scale=1.10))
    assert gate.fit_worst_thrust == pytest.approx(1 - 1 / 1.10)
    assert gate.fit_worst_power == pytest.approx(0.0, abs=1e-9)


def test_prop_with_tables_from_one_motor_is_not_offered() -> None:
    gate: PropGate = _gate(_rows(MOTOR_A))
    assert not gate.passed and "at least 2 motors" in gate.reason


def test_prop_without_thrust_table_is_not_offered() -> None:
    gate: PropGate = _gate(())
    assert not gate.passed and gate.reason == "no maker thrust table"
    assert gate.tables == 0 and gate.worst_miss is None


def test_prop_without_a_fold_for_a_motor_is_not_offered() -> None:
    partial = Calibration(final=_set(None), folds=(_set(MOTOR_A),), fitted_on="2026-01-01")
    gate: PropGate = _gate(_rows(MOTOR_A) + _rows(MOTOR_B), partial)
    assert not gate.passed and f"no calibration fold holding out {MOTOR_B}" in gate.reason


def test_row_without_current_is_gated_on_thrust_only_and_says_so() -> None:
    gate: PropGate = _gate(_rows(MOTOR_A, power_scale=None) + _rows(MOTOR_B, power_scale=None))
    assert gate.passed and gate.held_out_worst_power is None
    assert "power not checked" in gate.reason


def test_row_without_voltage_is_not_gated() -> None:
    no_volts: ThrustTableRow = fixture_thrust_row(motor_name=MOTOR_B, propeller_name=PROP, voltage_v=None,
                                                  current_a=None, throttle=0.75)
    gate: PropGate = _gate(_rows(MOTOR_A) + _rows(MOTOR_B) + (no_volts,))
    assert gate.passed
    assert [c.not_gated for c in gate.held_out_rows].count(NO_VOLTAGE) == 1


def test_row_below_table_floor_is_not_gated() -> None:
    floor_row: ThrustTableRow = fixture_thrust_row(motor_name=MOTOR_B, propeller_name=PROP, voltage_v=VOLTS[MOTOR_B],
                                                   throttle=LOW_THROTTLE, thrust_g=1.0, current_a=0.1)
    gate: PropGate = _gate(_rows(MOTOR_A) + _rows(MOTOR_B) + (floor_row,))
    assert gate.passed and gate.rows_checked == 2 * len(THROTTLES)
    assert [c.not_gated for c in gate.held_out_rows].count(BELOW_FLOOR) == 1
    assert "1 not gated (below table floor)" in gate.reason


def test_row_naming_an_unknown_motor_fails_loudly() -> None:
    stray: ThrustTableRow = fixture_thrust_row(motor_name="no such motor 1000KV", propeller_name=PROP)
    with pytest.raises(ValueError, match="no such motor"):
        _gate(_rows(MOTOR_A) + (stray,))


def test_offered_props_filter_size_class_and_need_their_own_gate() -> None:
    # Arrange: the 5 in prop passes; a 7 in prop with no table of its own is not offered (FR-25: per propeller)
    seven: FpvPropeller = fixture_propeller(name=SEVEN, size_class_in=7, diameter_m=7.0 * INCH_TO_M)
    catalog: FpvCatalog = _catalog(_rows(MOTOR_A) + _rows(MOTOR_B), extra_props=(seven,))
    # Act + Assert
    assert [p.name for p in offered_propellers(catalog, 5, CALIBRATION)] == [PROP]
    assert offered_propellers(catalog, 7, CALIBRATION) == ()


def test_gate_notes_state_the_controllers_call_and_the_method() -> None:
    notes: tuple[str, ...] = gate_notes(_catalog(_rows(MOTOR_A) + _rows(MOTOR_B)), CALIBRATION)
    statement: str = notes[-1]
    assert "15 %" in statement and "controller's call" in statement and "ISA sea level" in statement
    assert "calibrated" in statement and "held out" in statement
    assert any(n.startswith(f"{PROP}: pass") for n in notes)


def test_gate_threshold_is_fifteen_percent() -> None:
    assert THRUST_GATE_MAX_MISS == 0.15


# --- the real catalogue ----------------------------------------------------------------------------------------------

def test_real_catalogue_gate_accounts_for_every_row() -> None:
    catalog: FpvCatalog = registered_fpv_catalog()
    gates = [prop_gate(p.name, catalog) for p in catalog.propellers]
    assert sum(len(g.held_out_rows) for g in gates) == len(catalog.thrust_tables)
    for gate in gates:
        assert all((c.thrust_miss is None) == (c.not_gated is not None) for c in gate.held_out_rows)
        assert not gate.passed or len(gate.motors) >= 2
    assert len(gate_notes(catalog)) == len(catalog.propellers) + 1
