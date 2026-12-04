"""Fit the FPV drive calibration to the catalogued maker thrust tables (ruling FR-25).

One least-squares fit over the rows' log thrust and log V x I power errors gives a thrust and a power factor per
propeller and a series resistance and throttle exponent per motor family. The final fit uses every row; one fold per
motor leaves that motor's rows out (hold-out by motor / KV), so the gate can judge each motor's rows on a fit that never
saw them. `python -m src.tools.fpv.calibration_fit --write` re-fits and rewrites `calibration_values.py`.
"""

import datetime as dt
import math
import pprint
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Optional, Sequence

import numpy as np
from scipy.optimize import least_squares

from src.schemas.fpv_references import ThrustTableRow
from src.tools.database.fpv_seed import FpvCatalog, registered_fpv_catalog
from src.tools.fpv.calibration import (Calibration, CalibrationSet, DriveTerms, PropFactors, calibrated_drive,
                                       calibration_to_data, motor_family, row_parts)
from src.tools.fpv.drive import SEA_LEVEL_SITE, OutsideTableError, drive_point, drive_thrust_n

# Search bounds of the fit (limits on where the optimiser looks, not figures of the model).
THRUST_FACTOR_BOUNDS: Final[tuple[float, float]] = (0.5, 2.5)
POWER_FACTOR_BOUNDS: Final[tuple[float, float]] = (0.5, 2.5)
SERIES_RESISTANCE_BOUNDS_OHM: Final[tuple[float, float]] = (0.0, 0.2)
THROTTLE_EXPONENT_BOUNDS: Final[tuple[float, float]] = (0.5, 2.0)
START: Final[tuple[float, float, float, float]] = (1.0, 1.0, 0.01, 1.0)  # k_T, k_P, R_s, exponent
OUT_OF_TABLE_RESIDUAL: Final[float] = 1.0  # log error charged for a row the trial model cannot place on its table
DIFF_STEP: Final[float] = 1e-4
FIT_TOLERANCE: Final[float] = 1e-12
STORED_DIGITS: Final[int] = 6  # significant digits kept in the stored figures
WRITE_FLAG: Final[str] = "--write"
VALUES_PATH: Final[Path] = Path(__file__).with_name("calibration_values.py")


@dataclass(frozen=True)
class _Layout:
    """Which parameter slots belong to which propeller and motor family."""
    props: tuple[str, ...]
    families: tuple[str, ...]

    def start(self) -> np.ndarray:
        return np.array(START[:2] * len(self.props) + START[2:] * len(self.families))

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        pairs = ((THRUST_FACTOR_BOUNDS, POWER_FACTOR_BOUNDS) * len(self.props)
                 + (SERIES_RESISTANCE_BOUNDS_OHM, THROTTLE_EXPONENT_BOUNDS) * len(self.families))
        return np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])

    def unpack(self, x: np.ndarray, held_out: Optional[str], provenance: str) -> CalibrationSet:
        n: int = 2 * len(self.props)
        return CalibrationSet(
            props=tuple(PropFactors(p, float(x[2 * i]), float(x[2 * i + 1])) for i, p in enumerate(self.props)),
            drives=tuple(DriveTerms(f, float(x[n + 2 * i]), float(x[n + 2 * i + 1]))
                         for i, f in enumerate(self.families)),
            held_out_motor=held_out, provenance=provenance)


def _rounded(x: np.ndarray) -> np.ndarray:
    """The solution at STORED_DIGITS significant digits (what is stored, so the stored set is exactly the fit's)."""
    return np.array([float(f"{value:.{STORED_DIGITS}g}") for value in x])


def _row_residuals(row: ThrustTableRow, catalog: FpvCatalog, calibration: CalibrationSet) -> list[float]:
    """log(model / maker) for thrust, and for V x I power where the row gives current."""
    count: int = 1 if row.current_a is None else 2
    motor, propeller = row_parts(row, catalog)
    try:
        drive = calibrated_drive(motor, propeller, row.voltage_v, calibration)
        thrust: float = drive_thrust_n(drive, row.throttle, SEA_LEVEL_SITE)
        power: float = drive_point(drive, thrust, SEA_LEVEL_SITE).electrical_power_w
    except OutsideTableError:
        return [OUT_OF_TABLE_RESIDUAL] * count
    residuals: list[float] = [math.log(thrust / row.thrust_n)]
    if row.current_a is not None:
        residuals.append(math.log(power / (row.voltage_v * row.current_a)))
    return residuals


def _provenance(rows: Sequence[ThrustTableRow], held_out: Optional[str], fitted_on: str) -> str:
    tables: list[str] = sorted({f"{r.motor_name} + {r.propeller_name} @ {r.voltage_v:g} V" for r in rows})
    held: str = "" if held_out is None else f", held out {held_out}"
    return f"fitted to {len(rows)} maker thrust rows ({'; '.join(tables)}){held}, {fitted_on}"


def fit_set(rows: Sequence[ThrustTableRow], catalog: FpvCatalog, held_out: Optional[str],
            fitted_on: str) -> CalibrationSet:
    """Least-squares fit of every propeller's factors and every motor family's terms to `rows` (rows without a test
    voltage cannot be modelled and are left out)."""
    used: list[ThrustTableRow] = [r for r in rows if r.voltage_v is not None]
    layout = _Layout(props=tuple(sorted({r.propeller_name for r in used})),
                     families=tuple(sorted({motor_family(r.motor_name) for r in used})))
    provenance: str = _provenance(used, held_out, fitted_on)

    def residuals(x: np.ndarray) -> np.ndarray:
        trial: CalibrationSet = layout.unpack(x, held_out, provenance)
        return np.array([value for row in used for value in _row_residuals(row, catalog, trial)])

    solution = least_squares(residuals, layout.start(), bounds=layout.bounds(), diff_step=DIFF_STEP,
                             ftol=FIT_TOLERANCE, xtol=FIT_TOLERANCE, gtol=FIT_TOLERANCE)
    return layout.unpack(_rounded(solution.x), held_out, provenance)


def fit_calibration(catalog: FpvCatalog, fitted_on: str) -> Calibration:
    """The final fit on every maker row and one fold per motor fitted without that motor's rows."""
    rows: tuple[ThrustTableRow, ...] = catalog.thrust_tables
    motors: list[str] = sorted({r.motor_name for r in rows})
    folds = tuple(fit_set([r for r in rows if r.motor_name != m], catalog, m, fitted_on) for m in motors)
    return Calibration(final=fit_set(rows, catalog, None, fitted_on), folds=folds, fitted_on=fitted_on)


def render_module(calibration: Calibration) -> str:
    """The text of `calibration_values.py` holding `calibration`."""
    body: str = pprint.pformat(calibration_to_data(calibration), width=116, sort_dicts=False)
    return (f'"""FPV drive calibration FITTED to the catalogued maker thrust tables on {calibration.fitted_on} '
            '(ruling FR-25).\n\nGenerated by `python -m src.tools.fpv.calibration_fit --write`; do not edit by hand. '
            'Every figure is fitted\n(see each set\'s provenance), none is sourced.\n"""\n\n'
            "from typing import Any, Final\n\n"
            f"CALIBRATION_DATA: Final[dict[str, Any]] = {body}\n")


def main(argv: Optional[Sequence[str]] = None) -> None:
    """`python -m src.tools.fpv.calibration_fit --write`: re-fit and rewrite calibration_values.py."""
    args: list[str] = list(sys.argv[1:] if argv is None else argv)
    if args != [WRITE_FLAG]:
        raise SystemExit(f"usage: python -m src.tools.fpv.calibration_fit {WRITE_FLAG}")
    calibration: Calibration = fit_calibration(registered_fpv_catalog(), dt.date.today().isoformat())
    VALUES_PATH.write_text(render_module(calibration), encoding="utf-8")
    print(f"[Tool] calibration_fit: wrote {VALUES_PATH} ({len(calibration.folds)} folds)")


if __name__ == "__main__":
    main()
