"""The thrust-table gate per propeller family (spec §10.3; rulings PF-11, FR-14, FR-22).

A family (maker + material + series) is offered only when the drive model reproduces every gateable row of the maker
static thrust tables for its members within THRUST_GATE_MAX_MISS: static thrust always, and electrical power V x I
where the row gives both voltage and current (PF-11). The miss is |modelled - table| / table and the worst row
governs. Tables are compared at ISA sea level, because maker tables state no air conditions (spec §10.3).

A row is not gated, and is recorded with the reason, when the model cannot place it on its propeller table (below
the table floor, above the tip-Mach ceiling: never extrapolated, FR-22) or when it has no test voltage (the model
needs the bus voltage to turn a throttle into a drive point).
"""

from collections import Counter
from dataclasses import dataclass
from typing import Final, Iterable, Optional

from src.schemas.fpv_components import FpvMotor, FpvPropeller
from src.schemas.fpv_references import ThrustTableRow
from src.tools.database.fpv_seed import FpvCatalog
from src.tools.fpv.drive import (ABOVE_CEILING, BELOW_FLOOR, SEA_LEVEL_SITE, OutsideTableError, fpv_propulsor,
                                 static_point, static_thrust_n)
from src.tools.propulsion.propulsor import Propulsor

__all__ = ["ABOVE_CEILING", "BELOW_FLOOR", "NO_VOLTAGE", "THRUST_GATE_MAX_MISS", "FamilyGate", "RowCheck",
           "check_row", "family_gate", "gate_notes", "modelled_power_w", "modelled_thrust_n", "offered_propellers"]

# Controller's call (spec §10.3): no source states an acceptable model-vs-maker miss.
THRUST_GATE_MAX_MISS: Final[float] = 0.15
NO_VOLTAGE: Final[str] = "no test voltage"
NO_THRUST_TABLE: Final[str] = "no thrust table"
PERCENT: Final[float] = 100.0
GATE_STATEMENT: Final[str] = ("thrust-table gate 15 % (controller's call, spec §10.3); tables compared at ISA sea "
                              "level")


def _worst(misses: Iterable[Optional[float]]) -> Optional[float]:
    present: list[float] = [m for m in misses if m is not None]
    return max(present) if present else None


@dataclass(frozen=True)
class RowCheck:
    """One maker row against the model: misses are None when the row was not gated (`not_gated` says why)."""

    row: ThrustTableRow
    modelled_thrust_n: Optional[float] = None
    thrust_miss: Optional[float] = None
    modelled_power_w: Optional[float] = None
    power_miss: Optional[float] = None
    not_gated: Optional[str] = None

    @property
    def power_checked(self) -> bool:
        return self.power_miss is not None

    @property
    def miss(self) -> Optional[float]:
        """The row's governing miss: the larger of its thrust and (where checked) power misses."""
        return _worst((self.thrust_miss, self.power_miss))


@dataclass(frozen=True)
class FamilyGate:
    family: str
    passed: bool
    worst_miss: Optional[float]
    rows_checked: int
    reason: str
    rows: tuple[RowCheck, ...] = ()

    @property
    def worst_thrust_miss(self) -> Optional[float]:
        return _worst(c.thrust_miss for c in self.rows)

    @property
    def worst_power_miss(self) -> Optional[float]:
        return _worst(c.power_miss for c in self.rows)


def _motor(catalog: FpvCatalog, name: str) -> FpvMotor:
    for motor in catalog.motors:
        if motor.name == name:
            return motor
    raise ValueError(f"thrust row names motor {name!r}, which is not in the FPV catalogue")


def _propeller(catalog: FpvCatalog, name: str) -> FpvPropeller:
    for propeller in catalog.propellers:
        if propeller.name == name:
            return propeller
    raise ValueError(f"thrust row names propeller {name!r}, which is not in the FPV catalogue")


def _row_propulsor(row: ThrustTableRow, catalog: FpvCatalog) -> Propulsor:
    if row.voltage_v is None:
        raise ValueError(f"thrust row {row.motor_name} / {row.propeller_name} has {NO_VOLTAGE}")
    return fpv_propulsor(_motor(catalog, row.motor_name), _propeller(catalog, row.propeller_name), row.voltage_v)


def modelled_thrust_n(row: ThrustTableRow, catalog: FpvCatalog) -> float:
    """The model's static thrust (N) for the row's motor, propeller, voltage and throttle at ISA sea level;
    OutsideTableError when the point lies outside the propeller table (FR-22)."""
    return static_thrust_n(_row_propulsor(row, catalog), row.throttle, SEA_LEVEL_SITE)


def modelled_power_w(row: ThrustTableRow, catalog: FpvCatalog) -> float:
    """The model's bus electrical power (W, ESC loss included) at the row's modelled static point."""
    propulsor: Propulsor = _row_propulsor(row, catalog)
    thrust: float = static_thrust_n(propulsor, row.throttle, SEA_LEVEL_SITE)
    return static_point(propulsor, thrust, SEA_LEVEL_SITE).electrical_power_w


def _relative_miss(modelled: float, table: float) -> float:
    return abs(modelled - table) / table


def check_row(row: ThrustTableRow, catalog: FpvCatalog) -> RowCheck:
    """One row against the model (thrust always; power V x I where the row gives voltage and current)."""
    if row.voltage_v is None:
        return RowCheck(row=row, not_gated=NO_VOLTAGE)
    propulsor: Propulsor = _row_propulsor(row, catalog)
    try:
        thrust: float = static_thrust_n(propulsor, row.throttle, SEA_LEVEL_SITE)
        power: float = static_point(propulsor, thrust, SEA_LEVEL_SITE).electrical_power_w
    except OutsideTableError as error:
        return RowCheck(row=row, not_gated=error.limit)
    power_miss: Optional[float] = None
    if row.current_a is not None:
        power_miss = _relative_miss(power, row.voltage_v * row.current_a)
    return RowCheck(row=row, modelled_thrust_n=thrust, thrust_miss=_relative_miss(thrust, row.thrust_n),
                    modelled_power_w=power, power_miss=power_miss)


def _family_rows(family: str, catalog: FpvCatalog) -> tuple[ThrustTableRow, ...]:
    members: set[str] = {p.name for p in catalog.propellers if p.family == family}
    return tuple(row for row in catalog.thrust_tables if row.propeller_name in members)


def _percent(miss: float) -> str:
    return f"{miss * PERCENT:.1f} %"


def _not_gated_note(checks: tuple[RowCheck, ...]) -> str:
    counts: Counter[str] = Counter(c.not_gated for c in checks if c.not_gated is not None)
    return "".join(f"; {n} not gated ({why})" for why, n in sorted(counts.items()))


def _power_note(gated: list[RowCheck]) -> str:
    powered: int = sum(c.power_checked for c in gated)
    if powered == 0:
        return "power not checked (no row gives voltage and current)"
    return f"power checked on {powered} of {len(gated)} rows"


def _verdict(family: str, checks: tuple[RowCheck, ...]) -> FamilyGate:
    gated: list[RowCheck] = [c for c in checks if c.not_gated is None]
    if not gated:
        return FamilyGate(family, False, None, 0, "no row inside the model's range" + _not_gated_note(checks),
                          checks)
    worst: float = _worst(c.miss for c in gated) or 0.0
    thrust: float = _worst(c.thrust_miss for c in gated) or 0.0
    power: Optional[float] = _worst(c.power_miss for c in gated)
    passed: bool = worst <= THRUST_GATE_MAX_MISS
    misses: str = f"worst thrust miss {_percent(thrust)}"
    if power is not None:
        misses += f", worst power miss {_percent(power)}"
    verdict: str = "within" if passed else "exceeds"
    reason: str = (f"{misses}: {verdict} the 15 % gate over {len(gated)} rows; {_power_note(gated)}"
                   f"{_not_gated_note(checks)}")
    return FamilyGate(family, passed, worst, len(gated), reason, checks)


def family_gate(family: str, catalog: FpvCatalog) -> FamilyGate:
    """The family's gate over every maker row naming one of its members (ruling FR-14: all its tables)."""
    rows: tuple[ThrustTableRow, ...] = _family_rows(family, catalog)
    if not rows:
        return FamilyGate(family, False, None, 0, NO_THRUST_TABLE)
    return _verdict(family, tuple(check_row(row, catalog) for row in rows))


def _families(catalog: FpvCatalog) -> tuple[str, ...]:
    return tuple(sorted({p.family for p in catalog.propellers}))


def offered_propellers(catalog: FpvCatalog, size_in: int) -> tuple[FpvPropeller, ...]:
    """The propellers of size class `size_in` whose family passed the gate."""
    passed: set[str] = {f for f in _families(catalog) if family_gate(f, catalog).passed}
    return tuple(p for p in catalog.propellers if p.size_class_in == size_in and p.family in passed)


def gate_notes(catalog: FpvCatalog) -> tuple[str, ...]:
    """One line per family (pass / FAIL and why), then the statement of the gate's basis."""
    lines: tuple[str, ...] = tuple(f"{gate.family}: {'pass' if gate.passed else 'FAIL'} - {gate.reason}"
                                   for gate in (family_gate(f, catalog) for f in _families(catalog)))
    return lines + (GATE_STATEMENT,)
