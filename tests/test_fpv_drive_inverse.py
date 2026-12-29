"""The FPV drive's forward and inverse agree over the whole table (rebaseline fixes 2, item (o)).

`drive_thrust_n` solves the static rpm at throttle x the bus voltage (rpm bracket to `propulsor.ROOT_RTOL`); its
inverse `drive_point` (`Propulsor.point_for_thrust`) re-solves the rpm from that thrust (residual to
`ROOT_THRUST_RTOL`) and refuses a point needing more than the bus voltage or more than the motor's current. At full
throttle the forward point sits exactly on the bus voltage (or, current-limited, on the motor's maximum current), so
the inverse's own solve noise put it a hair past that limit and refused it: a thrust the drive reported had no
operating point. Every thrust the forward returns must have an operating point, at the forward's throttle (within
AGREEMENT_RTOL) unless the motor's current limit holds it, where it draws that current.
"""

from collections.abc import Iterator
from typing import Final

import pytest

from src.tools.database.fpv_seed import registered_fpv_catalog
from src.tools.fpv.calibration import calibrated_drive, stored_calibration
from src.tools.fpv.drive import SEA_LEVEL_SITE, FpvDrive, OutsideTableError, drive_point, drive_thrust_n

THROTTLES: Final[tuple[float, ...]] = tuple(round(0.05 * k, 2) for k in range(1, 21))  # 0.05 ... 1.00
AGREEMENT_RTOL: Final[float] = 1e-6  # ten times the inverse's thrust residual (`propulsor.ROOT_THRUST_RTOL`)
REFUSED: Final[tuple[str, ...]] = ("below table floor", "above table ceiling", "air off table")


def _drives() -> Iterator[tuple[str, FpvDrive]]:
    catalog = registered_fpv_catalog()
    calibration = stored_calibration().final
    volts = sorted({v for pack in catalog.packs
                    for v in (pack.charged_voltage_v, pack.nominal_voltage_v, pack.sagged_voltage_v)})
    for motor in catalog.motors:
        for propeller in catalog.propellers:
            try:
                calibrated_drive(motor, propeller, volts[0], calibration)
            except ValueError:  # no calibration for this pair: never modelled
                continue
            for bus in volts:
                yield f"{motor.name} + {propeller.name} @ {bus:.1f} V", calibrated_drive(motor, propeller, bus,
                                                                                         calibration)


def test_every_forward_thrust_has_its_operating_point_at_its_throttle() -> None:
    checked, misses = 0, []
    for label, drive in _drives():
        for throttle in THROTTLES:
            try:
                thrust = drive_thrust_n(drive, throttle, SEA_LEVEL_SITE)
            except OutsideTableError as refused:
                assert refused.limit in REFUSED
                continue
            try:
                point = drive_point(drive, thrust, SEA_LEVEL_SITE)
            except OutsideTableError as exc:
                misses.append(f"{label} at {throttle}: {thrust:.4f} N has no point ({exc})")
                continue
            checked += 1
            held = point.current_a >= drive.propulsor.max_current_a * (1.0 - AGREEMENT_RTOL)
            if held:  # the current limit holds the drive below its throttle: it draws its maximum current
                ok = point.current_a <= drive.propulsor.max_current_a * (1.0 + AGREEMENT_RTOL)
            else:
                ok = drive.throttle_for(point.throttle) == pytest.approx(throttle, rel=AGREEMENT_RTOL)
            if not ok:
                misses.append(f"{label} at {throttle}: point throttle {drive.throttle_for(point.throttle)!r}, "
                              f"current {point.current_a!r} of {drive.propulsor.max_current_a!r} A")
    assert checked > 0
    assert not misses, f"{len(misses)} of {checked + len(misses)}: " + "; ".join(misses[:5])


def test_the_limit_tolerance_is_not_tighter_than_the_inverse_s_own_stop() -> None:
    """Review round 2 N4: a point counts as on a limit within POINT_LIMIT_RTOL, which on principle is no tighter than
    the thrust residual the inverse stops at."""
    from src.tools.propulsion import propulsor
    assert propulsor.POINT_LIMIT_RTOL >= propulsor.ROOT_THRUST_RTOL
