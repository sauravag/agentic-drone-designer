"""Battery packs built from catalogue cells (spec 6.3): S cells in series set the bus voltage, P strings in
parallel are the fewest that meet the energy and the peak current at the nominal pack voltage.

Mass and box come from `pack_envelope` with the run's specific energy and energy density, so the editable
assumption still governs pack mass. The per-cell current is the cell's continuous rating, derated to the run's
editable C-rate for the chemistry (kit-fix ruling K-5), and the pack's C-rate follows from it.
"""

import math
from typing import Final, Optional, Sequence

from src.schemas.assumptions import Chemistry, DesignAssumptions
from src.schemas.components import Battery, Cell
from src.tools.database.cell_voltages import (LI_ION_LOADED_MIN_V_CELL, LIPO_LOADED_MIN_V_CELL,  # noqa: F401
                                             LOADED_MIN_V_CELL)
from src.tools.database.seed_data import catalog_rows, pack_envelope
from src.units import WH_TO_J

# The Battery part schema's mass bound (read from the schema, so the two never drift apart).
PACK_MASS_LIMIT_KG: Final[float] = next(m.le for m in Battery.model_fields["mass_kg"].metadata
                                        if getattr(m, "le", None) is not None)


class PackLimitError(ValueError):
    """The pack for this energy and power would break the Battery part's mass limit (the message says so)."""


class PackBoxError(ValueError):
    """The box asked for is not this pack's volume: it was arranged for another pack (the message says so)."""


BOX_VOLUME_TOLERANCE: Final[float] = 0.01  # an arranged box's sides are rounded to 0.1 mm
# Relative slack on the parallel-count ceiling: an exact fit must not round up on float noise.
_CEIL_SLACK: Final[float] = 1e-9


def _require_series(series: int) -> int:
    if isinstance(series, bool) or not isinstance(series, int) or series < 1:
        raise ValueError(f"series cell count must be a positive integer, got {series!r}")
    return series


def _require_positive(value: float, name: str) -> float:
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number, got {value!r}")
    return value


def loaded_min_voltage_v(chemistry: Chemistry, series: int) -> float:
    """End-of-reserve loaded pack voltage: series x the chemistry's loaded minimum cell voltage."""
    return _require_series(series) * LOADED_MIN_V_CELL[chemistry]


def charged_voltage_v(cell: Cell, series: int) -> float:
    """Fully charged pack voltage: series x the cell's max voltage."""
    return _require_series(series) * cell.max_voltage_v


def bus_window_v(cell: Cell, series: int) -> tuple[float, float]:
    """(end-of-reserve loaded, fully charged) pack voltage: the window a hybrid's generator output must sit in."""
    return loaded_min_voltage_v(cell.chemistry, series), charged_voltage_v(cell, series)


def _strings(required: float, per_string: float) -> int:
    return max(1, math.ceil(required / per_string * (1.0 - _CEIL_SLACK)))


def cell_current_a(cell: Cell, assumptions: DesignAssumptions) -> float:
    """Continuous current one cell may supply: its rating, capped at the run's C-rate for its chemistry (ruling K-5:
    the editable `*_max_c_rate` assumption is a derating ceiling, so a user's setting is never silently dead)."""
    capacity_ah: float = cell.capacity_wh / cell.nominal_voltage_v
    return min(cell.max_current_a, assumptions.max_c_rate(cell.chemistry) * capacity_ah)


def build_pack(cell: Cell, series: int, energy_j: float, peak_power_w: float,
               assumptions: DesignAssumptions, box_m: Optional[tuple[float, float, float]] = None) -> Battery:
    """The pack of `series` cells per string with the fewest parallel strings that hold `energy_j` and supply
    `peak_power_w` at the nominal pack voltage, each cell at `cell_current_a`. No safety margin is added here (the
    caller owns margins). `box_m`: another box of the same volume to arrange the cells in
    (`pod_contents.pack_arrangements`); PackBoxError when it is not this pack's."""
    _require_series(series)
    energy_wh: float = _require_positive(energy_j, "energy_j") / WH_TO_J
    peak_w: float = _require_positive(peak_power_w, "peak_power_w")
    voltage: float = series * cell.nominal_voltage_v
    current_a: float = cell_current_a(cell, assumptions)
    parallel: int = max(_strings(energy_wh, series * cell.capacity_wh), _strings(peak_w / voltage, current_a))
    capacity_wh: float = series * parallel * cell.capacity_wh
    chem: Chemistry = cell.chemistry
    mass, length, width, height = pack_envelope(
        capacity_wh, assumptions.specific_energy_wh_kg(chem), assumptions.energy_density_wh_l(chem)
    )
    if mass > PACK_MASS_LIMIT_KG:
        raise PackLimitError(f"battery pack over the {PACK_MASS_LIMIT_KG:g} kg part limit: {cell.name} "
                             f"{series}S{parallel}P would weigh {mass:.1f} kg for {energy_wh:.0f} Wh")
    if box_m is not None:
        if not math.isclose(math.prod(box_m), length * width * height, rel_tol=BOX_VOLUME_TOLERANCE):
            sides: str = " x ".join(f"{side * 1000:.0f}" for side in box_m)
            raise PackBoxError(f"a {sides} mm box is not the volume of a {cell.name} {series}S{parallel}P pack: it was "
                               "arranged for another pack")
        length, width, height = box_m
    cell_capacity_ah: float = cell.capacity_wh / cell.nominal_voltage_v
    return Battery(
        name=f"{cell.name} {series}S{parallel}P", chemistry=chem, capacity_wh=capacity_wh,
        max_c_rate=current_a / cell_capacity_ah, voltage_v=voltage, mass_kg=mass,
        length_m=length, width_m=width, height_m=height, cell_name=cell.name, series=series, parallel=parallel,
    )


def voltage_class(cell: Cell) -> tuple[str, float, float]:
    """(chemistry, nominal V, max V): cells sharing it give the same bus voltage at any series count."""
    return (cell.chemistry, cell.nominal_voltage_v, cell.max_voltage_v)


def class_cells(cell_name: str) -> tuple[Cell, ...]:
    """The catalogue cells in the voltage class of the named cell (including it)."""
    cells: list[Cell] = catalog_rows("cells")
    for named in cells:
        if named.name == cell_name:
            return tuple(c for c in cells if voltage_class(c) == voltage_class(named))
    raise ValueError(f"unknown cell '{cell_name}'")


PackPin = tuple[str, int, int]  # (cell, series, parallel strings)


def held_pack(pin: PackPin, series: int, energy_j: float, peak_power_w: float,
              assumptions: DesignAssumptions) -> Battery:
    """The pack a closure pinned (`as_built.closure`: the pack that holds the most energy of those its passes took
    turns between): its cell, its series and its strings, and a string more only where it no longer holds this energy
    or peak power. ValueError for a match at another series count (the matcher is offered the pin's alone)."""
    cell_name, pinned_series, parallel = pin
    if pinned_series != series:
        raise ValueError(f"the battery is pinned at {pinned_series}S ({cell_name}, {parallel} strings), and the set was "
                         f"matched at {series}S")
    cell = next(c for c in catalog_rows("cells") if c.name == cell_name)
    needed = build_pack(cell, series, energy_j, peak_power_w, assumptions)
    if needed.parallel >= parallel:
        return needed
    capacity_j: float = series * parallel * cell.capacity_wh * WH_TO_J
    held = build_pack(cell, series, capacity_j * (1.0 - 1e-12), peak_power_w, assumptions)
    if held.parallel != parallel:  # the capacity of `parallel` strings is `parallel` strings
        raise ValueError(f"internal: the pinned {cell_name} {series}S{parallel}P rebuilt as {held.name}")
    return held


def lightest_pack(cells: Sequence[Cell], series: int, energy_j: float, peak_power_w: float,
                  assumptions: DesignAssumptions) -> tuple[Cell, Battery]:
    """The lightest rounded pack over `cells` at `series` for this energy and peak power (ties by cell name)."""
    return min(rounded_packs(cells, series, energy_j, peak_power_w, assumptions),
               key=lambda item: (item[1].mass_kg, item[0].name))


def rounded_packs(cells: Sequence[Cell], series: int, energy_j: float, peak_power_w: float,
                  assumptions: DesignAssumptions) -> list[tuple[Cell, Battery]]:
    """Each cell's rounded pack. A cell whose pack breaks the part limit is skipped; the first refusal is raised when
    every cell breaks it."""
    packs: list[tuple[Cell, Battery]] = []
    refused: list[PackLimitError] = []
    for cell in cells:
        try:
            packs.append((cell, build_pack(cell, series, energy_j, peak_power_w, assumptions)))
        except PackLimitError as exc:  # this cell's pack breaks the part limit; another cell's may not
            refused.append(exc)
    if not packs:
        raise refused[0]
    return packs
