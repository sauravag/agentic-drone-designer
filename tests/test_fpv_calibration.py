"""Per-propeller calibration on maker thrust tables (ruling FR-25): thrust and power factors per propeller, series
resistance and throttle exponent per motor family, all fitted; one fold per motor held out; the stored values are the
fit's own output with their provenance."""

import dataclasses
from typing import Final

import pytest

from src.schemas.fpv_references import ThrustTableRow
from src.tools.database.fpv_seed import FpvCatalog, registered_fpv_catalog
from src.tools.fpv.calibration import (Calibration, CalibrationSet, DriveTerms, PropFactors, calibrated_drive,
                                       calibration_from_data, calibration_to_data, stored_calibration)
from src.tools.fpv.calibration_fit import THRUST_FACTOR_BOUNDS, fit_calibration, render_module
from src.tools.fpv.drive import SEA_LEVEL_SITE, drive_point, drive_thrust_n
from src.units import G0, G_TO_KG
from tests.fpv_fixtures import fixture_catalog, fixture_motor, fixture_propeller, fixture_thrust_row

PROP: Final[str] = "FIXTURE 5x4.3x3"
MOTORS: Final[tuple[tuple[str, float, float], ...]] = (  # FIXTURE (name, KV, test voltage)
    ("FIXTURE 2207 1950KV", 1950.0, 24.0), ("FIXTURE 2207 2400KV", 2400.0, 16.0))
THROTTLES: Final[tuple[float, ...]] = (0.5, 0.7, 0.9)
TRUE_SET: Final[CalibrationSet] = CalibrationSet(  # FIXTURE truth the fit must recover
    props=(PropFactors(PROP, thrust_factor=1.15, power_factor=0.92),),
    drives=(DriveTerms("FIXTURE 2207", series_resistance_ohm=0.02, throttle_exponent=0.95),),
    held_out_motor=None, provenance="FIXTURE")
FIT_DATE: Final[str] = "2026-12-04"
RECOVERY_RTOL: Final[float] = 0.02
STORED_RTOL: Final[float] = 1e-3


def _truth_rows(catalog: FpvCatalog) -> tuple[ThrustTableRow, ...]:
    rows: list[ThrustTableRow] = []
    for motor in catalog.motors:
        volts: float = next(v for name, _, v in MOTORS if name == motor.name)
        drive = calibrated_drive(motor, catalog.propellers[0], volts, TRUE_SET)
        for throttle in THROTTLES:
            thrust: float = drive_thrust_n(drive, throttle, SEA_LEVEL_SITE)
            point = drive_point(drive, thrust, SEA_LEVEL_SITE)
            rows.append(fixture_thrust_row(motor_name=motor.name, propeller_name=PROP, voltage_v=volts,
                                           throttle=throttle, thrust_g=thrust / (G_TO_KG * G0),
                                           current_a=point.electrical_power_w / volts, rpm=point.rpm))
    return tuple(rows)


def _truth_catalog() -> FpvCatalog:
    motors = tuple(fixture_motor(name=name, kv=kv) for name, kv, _ in MOTORS)
    base: FpvCatalog = fixture_catalog(motors=motors, propellers=(fixture_propeller(),))
    return dataclasses.replace(base, thrust_tables=_truth_rows(base))


@pytest.fixture(scope="module")
def fitted() -> Calibration:
    return fit_calibration(_truth_catalog(), FIT_DATE)


def test_fit_recovers_the_factors_behind_noise_free_rows(fitted: Calibration) -> None:
    prop: PropFactors = fitted.final.prop(PROP)
    drive: DriveTerms = fitted.final.drive("FIXTURE 2207")
    assert prop.thrust_factor == pytest.approx(1.15, rel=RECOVERY_RTOL)
    assert prop.power_factor == pytest.approx(0.92, rel=RECOVERY_RTOL)
    assert drive.throttle_exponent == pytest.approx(0.95, rel=RECOVERY_RTOL)
    assert drive.series_resistance_ohm == pytest.approx(0.02, rel=RECOVERY_RTOL)  # review M-5


def test_fit_is_deterministic(fitted: Calibration) -> None:  # review I-1: seeded multi-start
    assert fit_calibration(_truth_catalog(), FIT_DATE) == fitted


def test_parameters_on_a_search_bound_are_flagged() -> None:  # review I-1
    # Arrange: rows whose thrust is 3x the model's own push the thrust factor onto its upper bound (2.5)
    base: FpvCatalog = _truth_catalog()
    rows = tuple(r.model_copy(update={"thrust_g": 3.0 * r.thrust_g}) for r in base.thrust_tables)
    # Act
    result: Calibration = fit_calibration(dataclasses.replace(base, thrust_tables=rows), FIT_DATE)
    # Assert
    assert any("thrust_factor" in flag and "upper bound" in flag for flag in result.final.flags)
    assert result.final.prop(PROP).thrust_factor == pytest.approx(THRUST_FACTOR_BOUNDS[1])


def test_one_fold_per_motor_each_without_that_motor(fitted: Calibration) -> None:
    assert sorted(f.held_out_motor for f in fitted.folds) == sorted(name for name, _, _ in MOTORS)
    assert fitted.final.held_out_motor is None
    for fold in fitted.folds:
        assert f"held out {fold.held_out_motor}" in fold.provenance


def test_every_stored_value_says_it_is_fitted_and_to_what(fitted: Calibration) -> None:
    for calibration_set in (fitted.final, *fitted.folds):
        assert calibration_set.provenance.startswith("fitted to ")
        assert FIT_DATE in calibration_set.provenance


def test_calibration_round_trips_through_its_data_form(fitted: Calibration) -> None:
    assert calibration_from_data(calibration_to_data(fitted)) == fitted


def test_rendered_module_holds_the_calibration(fitted: Calibration) -> None:
    namespace: dict[str, object] = {}
    exec(render_module(fitted), namespace)  # the module text the --write command saves
    assert calibration_from_data(namespace["CALIBRATION_DATA"]) == fitted


# --- the stored calibration of the real catalogue --------------------------------------------------------------------

def test_stored_calibration_has_a_fold_for_every_maker_motor() -> None:
    stored: Calibration = stored_calibration()
    motors: set[str] = {r.motor_name for r in registered_fpv_catalog().thrust_tables}
    assert {f.held_out_motor for f in stored.folds} == motors


def _values(calibration_set: CalibrationSet) -> dict[str, float]:
    """Every fitted figure of a set by label ("<part>.<field>"), the labels BlockFit.unidentified uses."""
    values: dict[str, float] = {}
    for factors in calibration_set.props:
        values[f"{factors.propeller_name}.thrust_factor"] = factors.thrust_factor
        values[f"{factors.propeller_name}.power_factor"] = factors.power_factor
    for terms in calibration_set.drives:
        values[f"{terms.motor_family}.series_resistance_ohm"] = terms.series_resistance_ohm
        values[f"{terms.motor_family}.throttle_exponent"] = terms.throttle_exponent
    return values


def test_stored_calibration_is_the_fit_of_the_current_tables() -> None:
    # the stored figures are what the fit gives today (re-run `python -m src.tools.fpv.calibration_fit --write` after
    # any change to the maker tables or the model). Review I-2: identified parameters are compared by value; a poorly
    # identified one (flat valley across the starts) only through its block's cost, so float noise between platforms
    # cannot move the verdict of this test.
    catalog: FpvCatalog = registered_fpv_catalog()
    stored: Calibration = stored_calibration()
    refit: Calibration = fit_calibration(catalog, stored.fitted_on)
    assert len(refit.folds) == len(stored.folds)
    for old, new in zip((stored.final, *stored.folds), (refit.final, *refit.folds)):
        assert (old.held_out_motor, old.provenance, old.flags) == (new.held_out_motor, new.provenance, new.flags)
        assert [(b.props, b.families, b.unidentified) for b in old.blocks] == \
            [(b.props, b.families, b.unidentified) for b in new.blocks]
        for old_block, new_block in zip(old.blocks, new.blocks):
            assert new_block.cost == pytest.approx(old_block.cost, rel=STORED_RTOL, abs=1e-9)
        unidentified: set[str] = {label for b in old.blocks for label in b.unidentified}
        old_values, new_values = _values(old), _values(new)
        for label, value in old_values.items():
            if label not in unidentified:
                assert new_values[label] == pytest.approx(value, rel=STORED_RTOL, abs=1e-6), label
