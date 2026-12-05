"""Per-propeller calibration of the FPV drive model on maker thrust tables (user decision 2026-12-04 "Calibrate on maker
data", ruling FR-25; spec §10.3 as amended).

The generic BEMT blade is corrected per propeller by a thrust factor on CT and a power factor on CP; the drive side
gets, per motor family (the motor name without its KV), a series resistance for the ESC and wiring drop (added to the
winding's Rm) and a throttle exponent (the motor sees throttle ** exponent x the bus voltage). No maker publishes the
ESC / wiring resistance or the throttle curve, so all four terms are FITTED, never sourced; the ESC efficiency stays
the existing sourced ESC_EFFICIENCY_SMALL. `calibration_fit` fits them; `calibration_values` stores the fit's output
with its provenance ("fitted to <tables>, <date>").
"""

import dataclasses
import re
from dataclasses import dataclass
from typing import Any, Final, Optional

from src.schemas.fpv_components import FpvMotor, FpvPropeller
from src.schemas.fpv_references import ThrustTableRow
from src.tools.database.fpv_seed import FpvCatalog
from src.tools.fpv.calibration_values import CALIBRATION_DATA
from src.tools.fpv.drive import FpvDrive, fpv_propulsor
from src.tools.propulsion.prop_tables import PropellerTable

KV_SUFFIX: Final[re.Pattern[str]] = re.compile(r"\s+\d+(?:\.\d+)?KV$")
NO_CALIBRATION: Final[str] = "no calibration"
Grid3 = tuple[tuple[tuple[float, ...], ...], ...]


@dataclass(frozen=True)
class PropFactors:
    propeller_name: str
    thrust_factor: float  # x CT (fitted)
    power_factor: float  # x CP (fitted)


@dataclass(frozen=True)
class DriveTerms:
    motor_family: str
    series_resistance_ohm: float  # ESC + wiring drop, in series with the winding (fitted)
    throttle_exponent: float  # motor voltage = throttle ** exponent x bus (fitted)


@dataclass(frozen=True)
class BlockFit:
    """One independent block of a fit: propellers and motor families joined by shared maker rows. `cost` is the
    least-squares cost (half the sum of squared log errors) at the best of the seeded starts; `unidentified` names the
    parameters ("<part>.<field>") that still varied across the starts that reached that cost (a flat valley)."""

    props: tuple[str, ...]
    families: tuple[str, ...]
    cost: float
    unidentified: tuple[str, ...] = ()


@dataclass(frozen=True)
class CalibrationSet:
    """One fit: factors per propeller and terms per motor family. `held_out_motor` names the motor whose rows were
    left out of this fit (None for the final fit on every row). `flags` lists parameters that ended on a search bound
    and rows the optimum could not place on their table (review I-1, M-3)."""

    props: tuple[PropFactors, ...]
    drives: tuple[DriveTerms, ...]
    held_out_motor: Optional[str]
    provenance: str
    blocks: tuple[BlockFit, ...] = ()
    flags: tuple[str, ...] = ()

    def prop(self, propeller_name: str) -> Optional[PropFactors]:
        return next((p for p in self.props if p.propeller_name == propeller_name), None)

    def drive(self, family: str) -> Optional[DriveTerms]:
        return next((d for d in self.drives if d.motor_family == family), None)


@dataclass(frozen=True)
class Calibration:
    final: CalibrationSet
    folds: tuple[CalibrationSet, ...]
    fitted_on: str  # ISO date of the fit

    def fold_without(self, motor_name: str) -> Optional[CalibrationSet]:
        return next((f for f in self.folds if f.held_out_motor == motor_name), None)


def motor_family(motor_name: str) -> str:
    """The motor family: the catalogue name without its trailing KV (e.g. "Hobbywing XRotor 2807")."""
    family: str = KV_SUFFIX.sub("", motor_name)
    if family == motor_name:
        raise ValueError(f"motor name {motor_name!r} does not end in a KV (e.g. '1300KV'): no motor family")
    return family


def row_parts(row: ThrustTableRow, catalog: FpvCatalog) -> tuple[FpvMotor, FpvPropeller]:
    """The catalogued motor and propeller a maker row names; ValueError when either is not in the catalogue."""
    motor: Optional[FpvMotor] = next((m for m in catalog.motors if m.name == row.motor_name), None)
    propeller: Optional[FpvPropeller] = next((p for p in catalog.propellers if p.name == row.propeller_name), None)
    if motor is None or propeller is None:
        missing: str = row.motor_name if motor is None else row.propeller_name
        raise ValueError(f"thrust row names {missing!r}, which is not in the FPV catalogue")
    return motor, propeller


def _scaled(grid: Grid3, factor: float) -> Grid3:
    return tuple(tuple(tuple(value * factor for value in row) for row in plane) for plane in grid)


def calibrated_table(table: PropellerTable, factors: PropFactors) -> PropellerTable:
    """A new table with CT x thrust_factor and CP x power_factor (the cached table is never changed)."""
    return dataclasses.replace(table, ct=_scaled(table.ct, factors.thrust_factor),
                               cp=_scaled(table.cp, factors.power_factor))


def parameter_values(calibration: CalibrationSet) -> dict[str, float]:
    """Every fitted figure of a set by label ("<part>.<field>"), the labels BlockFit.unidentified uses."""
    values: dict[str, float] = {}
    for factors in calibration.props:
        values[f"{factors.propeller_name}.thrust_factor"] = factors.thrust_factor
        values[f"{factors.propeller_name}.power_factor"] = factors.power_factor
    for terms in calibration.drives:
        values[f"{terms.motor_family}.series_resistance_ohm"] = terms.series_resistance_ohm
        values[f"{terms.motor_family}.throttle_exponent"] = terms.throttle_exponent
    return values


def _missing_calibration(propeller: FpvPropeller, family: str, calibration: CalibrationSet) -> str:
    """Which of the propeller and the motor family the set lacks, and what it does calibrate (review M-2)."""
    missing: list[str] = []
    if calibration.prop(propeller.name) is None:
        known: str = ", ".join(p.propeller_name for p in calibration.props) or "none"
        missing.append(f"propeller {propeller.name!r} (calibrated: {known})")
    if calibration.drive(family) is None:
        known = ", ".join(d.motor_family for d in calibration.drives) or "none"
        missing.append(f"motor family {family!r} (calibrated: {known})")
    return f"{NO_CALIBRATION} for " + " or ".join(missing)


def calibrated_drive(motor: FpvMotor, propeller: FpvPropeller, bus_voltage_v: float,
                     calibration: CalibrationSet) -> FpvDrive:
    """The calibrated drive of a motor and propeller; ValueError when the set has no factors for the propeller or no
    terms for the motor's family (an uncalibrated pair is never modelled as if it were calibrated)."""
    family: str = motor_family(motor.name)
    factors: Optional[PropFactors] = calibration.prop(propeller.name)
    terms: Optional[DriveTerms] = calibration.drive(family)
    if factors is None or terms is None:
        raise ValueError(_missing_calibration(propeller, family, calibration))
    raw = fpv_propulsor(motor, propeller, bus_voltage_v)
    propulsor = dataclasses.replace(raw, table=calibrated_table(raw.table, factors),
                                    rm_ohm=raw.rm_ohm + terms.series_resistance_ohm)
    return FpvDrive(propulsor=propulsor, throttle_exponent=terms.throttle_exponent)


def _block_to_data(block: BlockFit) -> dict[str, Any]:
    return {"props": list(block.props), "families": list(block.families), "cost": block.cost,
            "unidentified": list(block.unidentified)}


def _block_from_data(data: dict[str, Any]) -> BlockFit:
    return BlockFit(props=tuple(data["props"]), families=tuple(data["families"]), cost=data["cost"],
                    unidentified=tuple(data["unidentified"]))


def _set_to_data(calibration: CalibrationSet) -> dict[str, Any]:
    return {"props": [dataclasses.asdict(p) for p in calibration.props],
            "drives": [dataclasses.asdict(d) for d in calibration.drives],
            "held_out_motor": calibration.held_out_motor, "provenance": calibration.provenance,
            "blocks": [_block_to_data(b) for b in calibration.blocks], "flags": list(calibration.flags)}


def _set_from_data(data: dict[str, Any]) -> CalibrationSet:
    return CalibrationSet(props=tuple(PropFactors(**p) for p in data["props"]),
                          drives=tuple(DriveTerms(**d) for d in data["drives"]),
                          held_out_motor=data["held_out_motor"], provenance=data["provenance"],
                          blocks=tuple(_block_from_data(b) for b in data["blocks"]), flags=tuple(data["flags"]))


def calibration_to_data(calibration: Calibration) -> dict[str, Any]:
    """Plain dicts and lists (the form `calibration_values` stores)."""
    return {"fitted_on": calibration.fitted_on, "final": _set_to_data(calibration.final),
            "folds": [_set_to_data(f) for f in calibration.folds]}


def calibration_from_data(data: Any) -> Calibration:
    """Inverse of `calibration_to_data`; KeyError / TypeError on a malformed form."""
    return Calibration(final=_set_from_data(data["final"]), folds=tuple(_set_from_data(f) for f in data["folds"]),
                       fitted_on=data["fitted_on"])


def stored_calibration() -> Calibration:
    """The calibration fitted to the catalogued maker tables (`calibration_values`, generated by
    `python -m src.tools.fpv.calibration_fit --write`)."""
    return calibration_from_data(CALIBRATION_DATA)
