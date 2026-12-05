"""Fit the FPV drive calibration to the catalogued maker thrust tables (rulings FR-25, FR-27).

The objective is the rows' log errors in thrust, in V x I power (where the row gives current) and in rpm (where it
gives the maker's speed, FR-27). The fitted figures are a thrust and a power factor per propeller and a series
resistance and throttle exponent per motor family. Propellers and families that share no maker row are independent
blocks, so each block is fitted on its own from several starts: the given START plus EXTRA_STARTS Latin-hypercube
points drawn with a fixed seed, so the result is deterministic. The lowest cost wins (review I-1). A parameter that ends on a search
bound is flagged, as is a row the optimum cannot place on its table. A parameter that still varies across the starts
reaching that cost is recorded as poorly identified.

The final fit uses every row. One fold per motor leaves that motor's rows out (hold-out by motor / KV), so the gate
judges each motor's rows on a fit that never saw them. `python -m src.tools.fpv.calibration_fit --write` re-fits and
rewrites `calibration_values.py`.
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
from scipy.stats import qmc

from src.schemas.fpv_references import ThrustTableRow
from src.tools.database.fpv_seed import FpvCatalog, registered_fpv_catalog
from src.tools.fpv.calibration import (BlockFit, Calibration, CalibrationSet, DriveTerms, PropFactors,
                                       calibrated_drive, calibration_to_data, motor_family, row_parts)
from src.tools.fpv.drive import SEA_LEVEL_SITE, OutsideTableError, drive_point, drive_thrust_n

# Search bounds of the fit (limits on where the optimiser looks; confirmed by ruling FR-27).
THRUST_FACTOR_BOUNDS: Final[tuple[float, float]] = (0.5, 2.5)
POWER_FACTOR_BOUNDS: Final[tuple[float, float]] = (0.5, 2.5)
SERIES_RESISTANCE_BOUNDS_OHM: Final[tuple[float, float]] = (0.0, 0.2)
THROTTLE_EXPONENT_BOUNDS: Final[tuple[float, float]] = (0.5, 2.0)
START: Final[tuple[float, float, float, float]] = (1.0, 1.0, 0.01, 1.0)  # k_T, k_P, R_s, exponent
# Seeded Latin-hypercube starts inside the bounds, besides START: stratified, so every part of each parameter's range
# is tried (the 4-inch block has two basins, and about half of random starts fall into the worse one).
EXTRA_STARTS: Final[int] = 15
FIT_SEED: Final[int] = 20261205
# A row the trial model cannot place on its table is charged this log error per term. It is a constant, with no
# gradient (review M-3): the multi-start keeps the lowest cost, and a row still off the table at the optimum is flagged.
OUT_OF_TABLE_RESIDUAL: Final[float] = 1.0
DIFF_STEP: Final[float] = 1e-4
FIT_TOLERANCE: Final[float] = 1e-12
STORED_DIGITS: Final[int] = 6  # significant digits kept in the stored figures
BOUND_FLAG_FRACTION: Final[float] = 1e-6  # within this fraction of the bound range of a bound: "on the bound"
# Starts whose cost is within these of the best reached the same valley floor; a parameter that spreads across them by
# more than IDENTIFIED_SPREAD_FRACTION of its bound range is poorly identified.
SAME_COST_RTOL: Final[float] = 1e-6
SAME_COST_ATOL: Final[float] = 1e-10
IDENTIFIED_SPREAD_FRACTION: Final[float] = 1e-3
WRITE_FLAG: Final[str] = "--write"
VALUES_PATH: Final[Path] = Path(__file__).with_name("calibration_values.py")


@dataclass(frozen=True)
class _Layout:
    """Which parameter slots belong to which propeller and motor family in one block."""
    props: tuple[str, ...]
    families: tuple[str, ...]

    def labels(self) -> tuple[str, ...]:
        return (tuple(f"{p}.{field}" for p in self.props for field in ("thrust_factor", "power_factor"))
                + tuple(f"{f}.{field}" for f in self.families
                        for field in ("series_resistance_ohm", "throttle_exponent")))

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        pairs = ((THRUST_FACTOR_BOUNDS, POWER_FACTOR_BOUNDS) * len(self.props)
                 + (SERIES_RESISTANCE_BOUNDS_OHM, THROTTLE_EXPONENT_BOUNDS) * len(self.families))
        return np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])

    def starts(self) -> list[np.ndarray]:
        """START, then EXTRA_STARTS seeded Latin-hypercube points inside the bounds (the same for every run)."""
        low, high = self.bounds()
        sampler = qmc.LatinHypercube(d=len(low), seed=FIT_SEED)
        first = np.array(START[:2] * len(self.props) + START[2:] * len(self.families))
        return [first] + list(qmc.scale(sampler.random(EXTRA_STARTS), low, high))

    def unpack(self, x: np.ndarray) -> tuple[tuple[PropFactors, ...], tuple[DriveTerms, ...]]:
        n: int = 2 * len(self.props)
        props = tuple(PropFactors(p, float(x[2 * i]), float(x[2 * i + 1])) for i, p in enumerate(self.props))
        drives = tuple(DriveTerms(f, float(x[n + 2 * i]), float(x[n + 2 * i + 1])) for i, f in enumerate(self.families))
        return props, drives

    def trial(self, x: np.ndarray) -> CalibrationSet:
        props, drives = self.unpack(x)
        return CalibrationSet(props=props, drives=drives, held_out_motor=None, provenance="trial")


def _rounded(x: np.ndarray) -> np.ndarray:
    """The solution at STORED_DIGITS significant digits (what is stored, so the stored set is exactly the fit's)."""
    return np.array([float(f"{value:.{STORED_DIGITS}g}") for value in x])


def _term_count(row: ThrustTableRow) -> int:
    return 1 + (row.current_a is not None) + (row.rpm is not None)


def _row_residuals(row: ThrustTableRow, catalog: FpvCatalog, calibration: CalibrationSet) -> Optional[list[float]]:
    """log(model / maker) for thrust, V x I power (where the row gives current) and rpm (where it gives speed); None
    when the trial model cannot place the row on its table."""
    motor, propeller = row_parts(row, catalog)
    try:
        drive = calibrated_drive(motor, propeller, row.voltage_v, calibration)
        thrust: float = drive_thrust_n(drive, row.throttle, SEA_LEVEL_SITE)
        point = drive_point(drive, thrust, SEA_LEVEL_SITE)
    except OutsideTableError:
        return None
    residuals: list[float] = [math.log(thrust / row.thrust_n)]
    if row.current_a is not None:
        residuals.append(math.log(point.electrical_power_w / (row.voltage_v * row.current_a)))
    if row.rpm is not None:
        residuals.append(math.log(point.rpm / row.rpm))
    return residuals


def _block_residuals(x: np.ndarray, layout: _Layout, rows: Sequence[ThrustTableRow],
                     catalog: FpvCatalog) -> np.ndarray:
    trial: CalibrationSet = layout.trial(x)
    values: list[float] = []
    for row in rows:
        residuals: Optional[list[float]] = _row_residuals(row, catalog, trial)
        values.extend([OUT_OF_TABLE_RESIDUAL] * _term_count(row) if residuals is None else residuals)
    return np.array(values)


@dataclass(frozen=True)
class _BlockResult:
    layout: _Layout
    x: np.ndarray
    fit: BlockFit
    flags: tuple[str, ...]


def _unidentified(layout: _Layout, solutions: list[tuple[float, np.ndarray]], best: float) -> tuple[str, ...]:
    """Parameters that still spread across the starts reaching the best cost (a flat valley floor)."""
    low, high = layout.bounds()
    floor = [x for cost, x in solutions if cost <= best * (1.0 + SAME_COST_RTOL) + SAME_COST_ATOL]
    spread: np.ndarray = np.ptp(np.array(floor), axis=0) / (high - low)
    return tuple(label for label, s in zip(layout.labels(), spread) if s > IDENTIFIED_SPREAD_FRACTION)


def _bound_flags(layout: _Layout, x: np.ndarray) -> list[str]:
    low, high = layout.bounds()
    flags: list[str] = []
    for label, value, lo, hi in zip(layout.labels(), x, low, high):
        margin: float = BOUND_FLAG_FRACTION * (hi - lo)
        if value <= lo + margin:
            flags.append(f"{label} at lower bound {lo:g}")
        elif value >= hi - margin:
            flags.append(f"{label} at upper bound {hi:g}")
    return flags


def _fit_block(layout: _Layout, rows: tuple[ThrustTableRow, ...], catalog: FpvCatalog) -> _BlockResult:
    """The lowest-cost least-squares solution over the seeded starts, with its flags and identifiability."""
    solutions: list[tuple[float, np.ndarray]] = []
    for start in layout.starts():
        solution = least_squares(_block_residuals, start, args=(layout, rows, catalog), bounds=layout.bounds(),
                                 diff_step=DIFF_STEP, ftol=FIT_TOLERANCE, xtol=FIT_TOLERANCE, gtol=FIT_TOLERANCE)
        solutions.append((float(solution.cost), solution.x))
    best_cost, best_x = min(solutions, key=lambda s: s[0])
    x: np.ndarray = _rounded(best_x)
    trial: CalibrationSet = layout.trial(x)
    off_table: list[str] = [f"{r.motor_name} + {r.propeller_name} at throttle {r.throttle:g} is off the table at "
                            f"the optimum" for r in rows if _row_residuals(r, catalog, trial) is None]
    fit = BlockFit(props=layout.props, families=layout.families, cost=float(f"{best_cost:.{STORED_DIGITS}g}"),
                   unidentified=_unidentified(layout, solutions, best_cost))
    return _BlockResult(layout, x, fit, tuple(_bound_flags(layout, x) + off_table))


def _blocks(rows: Sequence[ThrustTableRow]) -> list[tuple[_Layout, tuple[ThrustTableRow, ...]]]:
    """Connected groups of propellers and motor families (joined by a shared row), each with its rows."""
    groups: list[tuple[frozenset[str], frozenset[str], tuple[ThrustTableRow, ...]]] = []
    for row in rows:
        prop, family = row.propeller_name, motor_family(row.motor_name)
        joined = [g for g in groups if prop in g[0] or family in g[1]]
        merged = (frozenset({prop}).union(*(g[0] for g in joined)), frozenset({family}).union(*(g[1] for g in joined)),
                  tuple(r for g in joined for r in g[2]) + (row,))
        groups = [g for g in groups if g not in joined] + [merged]
    blocks = [(_Layout(tuple(sorted(p)), tuple(sorted(f))), rows_) for p, f, rows_ in groups]
    return sorted(blocks, key=lambda block: block[0].props)


def _provenance(rows: Sequence[ThrustTableRow], held_out: Optional[str], fitted_on: str) -> str:
    tables: list[str] = sorted({f"{r.motor_name} + {r.propeller_name} @ {r.voltage_v:g} V" for r in rows})
    held: str = "" if held_out is None else f", held out {held_out}"
    return f"fitted to {len(rows)} maker thrust rows ({'; '.join(tables)}){held}, {fitted_on}"


BlockCache = dict[tuple[ThrustTableRow, ...], _BlockResult]


def fit_set(rows: Sequence[ThrustTableRow], catalog: FpvCatalog, held_out: Optional[str], fitted_on: str,
            cache: Optional[BlockCache] = None) -> CalibrationSet:
    """The fit of every block of `rows` (rows without a test voltage cannot be modelled and are left out). `cache`
    reuses a block fitted on exactly the same rows (e.g. the EMAX block in every fold holding out a Hobbywing motor)."""
    cache = {} if cache is None else cache
    used: list[ThrustTableRow] = [r for r in rows if r.voltage_v is not None]
    results: list[_BlockResult] = []
    for layout, block_rows in _blocks(used):
        if block_rows not in cache:
            cache[block_rows] = _fit_block(layout, block_rows, catalog)
        results.append(cache[block_rows])
    unpacked = [r.layout.unpack(r.x) for r in results]
    return CalibrationSet(
        props=tuple(p for props, _ in unpacked for p in props),
        drives=tuple(d for _, drives in unpacked for d in drives), held_out_motor=held_out,
        provenance=_provenance(used, held_out, fitted_on), blocks=tuple(r.fit for r in results),
        flags=tuple(flag for r in results for flag in r.flags))


def fit_calibration(catalog: FpvCatalog, fitted_on: str) -> Calibration:
    """The final fit on every maker row and one fold per motor fitted without that motor's rows."""
    rows: tuple[ThrustTableRow, ...] = catalog.thrust_tables
    cache: BlockCache = {}
    motors: list[str] = sorted({r.motor_name for r in rows})
    folds = tuple(fit_set([r for r in rows if r.motor_name != m], catalog, m, fitted_on, cache) for m in motors)
    return Calibration(final=fit_set(rows, catalog, None, fitted_on, cache), folds=folds, fitted_on=fitted_on)


def render_module(calibration: Calibration) -> str:
    """The text of `calibration_values.py` holding `calibration`."""
    body: str = pprint.pformat(calibration_to_data(calibration), width=116, sort_dicts=False)
    return (f'"""FPV drive calibration FITTED to the catalogued maker thrust tables on {calibration.fitted_on} '
            '(rulings FR-25, FR-27).\n\nGenerated by `python -m src.tools.fpv.calibration_fit --write`; do not edit '
            'by hand. Every figure is fitted\n(see each set\'s provenance), none is sourced.\n"""\n\n'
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
