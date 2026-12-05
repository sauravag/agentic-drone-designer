"""The thrust-table gate per propeller (spec §10.3 as amended by the user's 2026-12-04 decision to calibrate on maker
data; rulings PF-11, FR-22, FR-25, which supersedes FR-14's per-family gate).

Each propeller is calibrated on the maker tables (`calibration`). It is offered only when it has maker tables from
at least two motors, so a hold-out exists, and every gateable row of each motor lands within THRUST_GATE_MAX_MISS of
the fold calibrated WITHOUT that motor: static thrust always, and electrical power V x I where the row gives voltage
and current (PF-11). The miss is |modelled - table| / table and the worst held-out row governs; the final fit's error
is reported beside it. The rpm error (FR-27: the calibration fits the maker's rpm too) is reported, not gated, since
the gate rule (FR-25) is thrust and power. Tables are compared at ISA sea level, because maker tables state no air
conditions.

A row is not gated, and is recorded with the reason, when the model cannot place it on its propeller table (below the
floor, above the tip-Mach ceiling: never extrapolated, FR-22), when it has no test voltage, or when no fold calibrated
without its motor covers the propeller.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Final, Iterable, Optional

from src.schemas.fpv_components import FpvPropeller
from src.schemas.fpv_references import ThrustTableRow
from src.tools.database.fpv_seed import FpvCatalog
from src.tools.fpv.calibration import (Calibration, CalibrationSet, calibrated_drive, motor_family, row_parts,
                                       stored_calibration)
from src.tools.fpv.drive import (ABOVE_CEILING, BELOW_FLOOR, SEA_LEVEL_SITE, OutsideTableError, drive_point,
                                 drive_thrust_n)

__all__ = ["ABOVE_CEILING", "BELOW_FLOOR", "NO_VOLTAGE", "THRUST_GATE_MAX_MISS", "PropGate", "RowCheck",
           "check_row", "gate_notes", "offered_propellers", "prop_gate"]

# Controller's call (spec §10.3): no source states an acceptable model-vs-maker miss.
THRUST_GATE_MAX_MISS: Final[float] = 0.15
MIN_MOTORS_FOR_HOLD_OUT: Final[int] = 2
NO_VOLTAGE: Final[str] = "no test voltage"
NOT_CALIBRATED: Final[str] = "propeller or motor family not calibrated in this fold"
NO_THRUST_TABLE: Final[str] = "no maker thrust table"
PERCENT: Final[float] = 100.0
GATE_STATEMENT: Final[str] = (
    "thrust-table gate 15 % (controller's call, spec §10.3) on held-out rows: each propeller is calibrated on maker "
    "tables (user decision 2026-12-04, ruling FR-25) and each motor's rows are judged on the fit with that motor held "
    "out; tables compared at ISA sea level")


def _worst(misses: Iterable[Optional[float]]) -> Optional[float]:
    present: list[float] = [m for m in misses if m is not None]
    return max(present) if present else None


def _no_fold(motor_name: str) -> str:
    return f"no calibration fold holding out {motor_name}"


@dataclass(frozen=True)
class RowCheck:
    """One maker row against a calibrated model: misses are None when the row was not gated (`not_gated` says why)."""

    row: ThrustTableRow
    modelled_thrust_n: Optional[float] = None
    thrust_miss: Optional[float] = None
    modelled_power_w: Optional[float] = None
    power_miss: Optional[float] = None
    not_gated: Optional[str] = None
    modelled_rpm: Optional[float] = None
    rpm_miss: Optional[float] = None  # reported, not gated (FR-27)

    @property
    def power_checked(self) -> bool:
        return self.power_miss is not None

    @property
    def miss(self) -> Optional[float]:
        """The row's governing miss: the larger of its thrust and (where checked) power misses."""
        return _worst((self.thrust_miss, self.power_miss))


@dataclass(frozen=True)
class PropGate:
    propeller: str
    passed: bool
    tables: int  # distinct (motor, test voltage) maker tables
    motors: tuple[str, ...]
    rows_checked: int  # held-out rows inside the model's range
    reason: str
    held_out_rows: tuple[RowCheck, ...] = ()  # each row against the fold fitted without its motor
    fit_rows: tuple[RowCheck, ...] = ()  # each row against the final fit (every row)

    @property
    def worst_miss(self) -> Optional[float]:
        return _worst(c.miss for c in self.held_out_rows)

    @property
    def held_out_worst_thrust(self) -> Optional[float]:
        return _worst(c.thrust_miss for c in self.held_out_rows)

    @property
    def held_out_worst_power(self) -> Optional[float]:
        return _worst(c.power_miss for c in self.held_out_rows)

    @property
    def held_out_worst_rpm(self) -> Optional[float]:
        return _worst(c.rpm_miss for c in self.held_out_rows)

    @property
    def fit_worst_rpm(self) -> Optional[float]:
        return _worst(c.rpm_miss for c in self.fit_rows)

    @property
    def fit_worst_thrust(self) -> Optional[float]:
        return _worst(c.thrust_miss for c in self.fit_rows)

    @property
    def fit_worst_power(self) -> Optional[float]:
        return _worst(c.power_miss for c in self.fit_rows)


def _relative_miss(modelled: float, table: float) -> float:
    return abs(modelled - table) / table


def check_row(row: ThrustTableRow, catalog: FpvCatalog, calibration: Optional[CalibrationSet]) -> RowCheck:
    """One row against `calibration` (thrust always; power V x I where the row gives voltage and current)."""
    motor, propeller = row_parts(row, catalog)  # an unknown motor or propeller fails loudly
    if row.voltage_v is None:
        return RowCheck(row=row, not_gated=NO_VOLTAGE)
    if calibration is None:
        return RowCheck(row=row, not_gated=_no_fold(row.motor_name))
    if calibration.prop(propeller.name) is None or calibration.drive(motor_family(motor.name)) is None:
        return RowCheck(row=row, not_gated=NOT_CALIBRATED)
    drive = calibrated_drive(motor, propeller, row.voltage_v, calibration)
    try:
        thrust: float = drive_thrust_n(drive, row.throttle, SEA_LEVEL_SITE)
        point = drive_point(drive, thrust, SEA_LEVEL_SITE)
    except OutsideTableError as error:
        return RowCheck(row=row, not_gated=error.limit)
    power_miss: Optional[float] = None
    if row.current_a is not None:
        power_miss = _relative_miss(point.electrical_power_w, row.voltage_v * row.current_a)
    rpm_miss: Optional[float] = None if row.rpm is None else _relative_miss(point.rpm, row.rpm)
    return RowCheck(row=row, modelled_thrust_n=thrust, thrust_miss=_relative_miss(thrust, row.thrust_n),
                    modelled_power_w=point.electrical_power_w, power_miss=power_miss, modelled_rpm=point.rpm,
                    rpm_miss=rpm_miss)


def _percent(miss: Optional[float]) -> str:
    return "n/a" if miss is None else f"{miss * PERCENT:.1f} %"


def _not_gated_note(checks: tuple[RowCheck, ...]) -> str:
    counts: Counter[str] = Counter(c.not_gated for c in checks if c.not_gated is not None)
    return "".join(f"; {n} not gated ({why})" for why, n in sorted(counts.items()))


def _power_note(gated: list[RowCheck]) -> str:
    powered: int = sum(c.power_checked for c in gated)
    if powered == 0:
        return "power not checked (no row gives voltage and current)"
    return f"power checked on {powered} of {len(gated)} rows"


def _blocker(motors: tuple[str, ...], held_out: tuple[RowCheck, ...]) -> Optional[str]:
    """Why the propeller cannot be judged at all, or None."""
    if len(motors) < MIN_MOTORS_FOR_HOLD_OUT:
        return f"maker tables from {len(motors)} motor; a hold-out needs at least 2 motors"
    missing: list[str] = sorted({c.row.motor_name for c in held_out if c.not_gated == _no_fold(c.row.motor_name)})
    if missing:
        return "; ".join(_no_fold(m) for m in missing)
    if not any(c.not_gated is None for c in held_out):
        return "no held-out row inside the model's range"
    return None


def _verdict(gate: PropGate) -> PropGate:
    blocker: Optional[str] = _blocker(gate.motors, gate.held_out_rows)
    gated: list[RowCheck] = [c for c in gate.held_out_rows if c.not_gated is None]
    if blocker is not None:
        return PropGate(gate.propeller, False, gate.tables, gate.motors, len(gated),
                        blocker + _not_gated_note(gate.held_out_rows), gate.held_out_rows, gate.fit_rows)
    passed: bool = (gate.worst_miss or 0.0) <= THRUST_GATE_MAX_MISS
    reason: str = (f"held-out worst thrust miss {_percent(gate.held_out_worst_thrust)}, worst power miss "
                   f"{_percent(gate.held_out_worst_power)}: {'within' if passed else 'exceeds'} the 15 % gate over "
                   f"{len(gated)} rows from {len(gate.motors)} motors; fit worst thrust "
                   f"{_percent(gate.fit_worst_thrust)}, power {_percent(gate.fit_worst_power)}; rpm (reported, not "
                   f"gated) held-out worst {_percent(gate.held_out_worst_rpm)}, fit worst "
                   f"{_percent(gate.fit_worst_rpm)}; {_power_note(gated)}"
                   f"{_not_gated_note(gate.held_out_rows)}")
    return PropGate(gate.propeller, passed, gate.tables, gate.motors, len(gated), reason, gate.held_out_rows,
                    gate.fit_rows)


def prop_gate(propeller_name: str, catalog: FpvCatalog, calibration: Optional[Calibration] = None) -> PropGate:
    """The gate of one propeller over every maker row naming it (default: the stored calibration)."""
    calibration = stored_calibration() if calibration is None else calibration
    rows: tuple[ThrustTableRow, ...] = tuple(r for r in catalog.thrust_tables if r.propeller_name == propeller_name)
    if not rows:
        return PropGate(propeller_name, False, 0, (), 0, NO_THRUST_TABLE)
    held_out = tuple(check_row(r, catalog, calibration.fold_without(r.motor_name)) for r in rows)
    fit = tuple(check_row(r, catalog, calibration.final) for r in rows)
    motors: tuple[str, ...] = tuple(sorted({r.motor_name for r in rows}))
    tables: int = len({(r.motor_name, r.voltage_v) for r in rows})
    return _verdict(PropGate(propeller_name, False, tables, motors, 0, "", held_out, fit))


def offered_propellers(catalog: FpvCatalog, size_in: int,
                       calibration: Optional[Calibration] = None) -> tuple[FpvPropeller, ...]:
    """The propellers of size class `size_in` that passed their own gate."""
    calibration = stored_calibration() if calibration is None else calibration
    return tuple(p for p in catalog.propellers
                 if p.size_class_in == size_in and prop_gate(p.name, catalog, calibration).passed)


def gate_notes(catalog: FpvCatalog, calibration: Optional[Calibration] = None) -> tuple[str, ...]:
    """One line per propeller (pass / FAIL and why), then the statement of the gate's basis."""
    calibration = stored_calibration() if calibration is None else calibration
    gates = (prop_gate(p.name, catalog, calibration) for p in catalog.propellers)
    lines: tuple[str, ...] = tuple(f"{g.propeller}: {'pass' if g.passed else 'FAIL'} - {g.reason}" for g in gates)
    return lines + (GATE_STATEMENT,)
