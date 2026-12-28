"""Battery packs built from catalogue cells (spec 6.3, Task 13j): S cells in series set the bus voltage, P strings in
parallel are the fewest that deliver the mission's energy under load with its reserve and carry its peak current at
the nominal pack voltage.

Mass and box come from the cells (`pack_rules`: the cells' datasheet mass x the pack overhead, their boxes). The energy
a string delivers is its rated energy x the delivered fraction at each segment's own current (`pack_rules.
rated_wh_needed`). The per-cell current is the cell's continuous rating, capped at its class ceiling (`pack_rules.
cell_current_a`, kit-fix ruling K-5), and the pack's C-rate follows from it. Before a pack is picked, sizing prices
energy at the catalogue's best figures (`planning_*`): the editable pack specific energy and density are retired.
"""

import math
from typing import Final, Optional, Sequence

from src.schemas.assumptions import DesignAssumptions
from src.schemas.components import Battery, Cell
from src.schemas.pack_draw import PackDraw
from src.tools.database.cell_voltages import (LI_ION_LOADED_MIN_V_CELL, LIPO_LOADED_MIN_V_CELL,  # noqa: F401
                                             LOADED_MIN_V_CELL)  # (re-exported)
from src.tools.database.pack_rules import (F_CUTOFF_3V0, F_RATE, basis_wh, cell_current_a,  # noqa: F401 (re-exported)
                                           is_offered, pack_mass_kg, pack_overhead, pack_volume_m3, rated_wh_needed)
from src.tools.database.seed_data import catalog_rows, pack_box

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


def loaded_min_voltage_v(chemistry: str, series: int) -> float:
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


LARGEST_PACK_CELLS: Final[int] = 100_000  # a guard on the string search: never reached by a pack within the part limit


def pack_of(cell: Cell, series: int, parallel: int, assumptions: DesignAssumptions,
            box_m: Optional[tuple[float, float, float]] = None) -> Battery:
    """The pack of `series` x `parallel` cells: mass and box from its cells, each cell at `cell_current_a`; `box_m`,
    another box of the same volume (PackBoxError when it is not)."""
    _require_series(series)
    current_a: float = cell_current_a(cell, assumptions)
    count: int = series * parallel
    mass: float = pack_mass_kg(cell, count)
    if mass > PACK_MASS_LIMIT_KG:
        raise PackLimitError(f"battery pack over the {PACK_MASS_LIMIT_KG:g} kg part limit: {cell.name} "
                             f"{series}S{parallel}P would weigh {mass:.1f} kg")
    length, width, height = own_box(cell, count)
    if box_m is not None:
        if not math.isclose(math.prod(box_m), length * width * height, rel_tol=BOX_VOLUME_TOLERANCE):
            sides: str = " x ".join(f"{side * 1000:.0f}" for side in box_m)
            raise PackBoxError(f"a {sides} mm box is not the volume of a {cell.name} {series}S{parallel}P pack: it was "
                               "arranged for another pack")
        length, width, height = box_m
    return Battery(
        name=f"{cell.name} {series}S{parallel}P", chemistry=cell.chemistry, capacity_wh=count * cell.capacity_wh,
        max_c_rate=current_a / cell.rated_ah, voltage_v=series * cell.nominal_voltage_v, mass_kg=mass,
        length_m=length, width_m=width, height_m=height, cell_name=cell.name, series=series, parallel=parallel,
    )


def own_box(cell: Cell, count: int) -> tuple[float, float, float]:
    """A pack's own box: its volume (`pack_rules.pack_volume_m3`) in PACK_ASPECT, but never shorter than the longest
    side of the cell that goes in it (the other two sides then share the volume at the same 1.5 : 1)."""
    volume: float = pack_volume_m3(cell, count)
    length, width, height = pack_box(volume)
    longest: float = max(cell.length_m, cell.width_m, cell.height_m)
    if length >= longest:
        return length, width, height
    across: float = math.sqrt(volume / (longest * 1.5))
    return round(longest, 4), round(1.5 * across, 4), round(across, 4)


def delivers(cell: Cell, count: int, draw: PackDraw) -> bool:
    """`count` cells deliver the draw's energy under load with its reserve kept (on `pack_rules.basis_wh`)."""
    capacity: float = count * basis_wh(cell)
    return rated_wh_needed(cell, capacity, draw) <= capacity * (1.0 + _CEIL_SLACK)


def holds(cell: Cell, series: int, parallel: int, draw: PackDraw, assumptions: DesignAssumptions) -> bool:
    """`parallel` strings of `series` cells carry the draw's highest power on the cells' continuous ceiling and deliver
    its energy under load with the reserve kept."""
    current_a: float = cell_current_a(cell, assumptions)
    if parallel * current_a < draw.highest_power_w / (series * cell.nominal_voltage_v) * (1.0 - _CEIL_SLACK):
        return False
    return delivers(cell, series * parallel, draw)


def strings_needed(cell: Cell, series: int, draw: PackDraw, assumptions: DesignAssumptions) -> int:
    """The fewest parallel strings that hold the draw (`holds`): from the current's and the delivered energy's lower
    bounds up (the delivered fraction is at most 1 and only rises with more strings)."""
    _require_series(series)
    current_a: float = cell_current_a(cell, assumptions)
    parallel: int = max(_strings(draw.highest_power_w / (series * cell.nominal_voltage_v), current_a),
                        _strings(draw.delivered_wh, series * basis_wh(cell)))
    while not holds(cell, series, parallel, draw, assumptions):
        parallel += 1
        if series * parallel > LARGEST_PACK_CELLS:
            raise PackLimitError(f"no pack of {cell.name} at {series}S holds {draw.delivered_wh:.0f} Wh")
    return parallel


def build_pack(cell: Cell, series: int, draw: PackDraw, assumptions: DesignAssumptions,
               box_m: Optional[tuple[float, float, float]] = None) -> Battery:
    """The pack of `series` cells per string with the fewest parallel strings that hold `draw` (`strings_needed`). No
    safety margin is added here (the caller owns margins). `box_m`: another box of the same volume to arrange the cells
    in (`pod_contents.pack_arrangements`); PackBoxError when it is not this pack's."""
    parallel: int = strings_needed(cell, series, draw, assumptions)
    try:
        return pack_of(cell, series, parallel, assumptions, box_m)
    except PackLimitError as exc:
        raise PackLimitError(f"{exc} for {draw.delivered_wh:.0f} Wh") from exc


def voltage_class(cell: Cell) -> tuple[str, float, float]:
    """(chemistry, nominal V, max V): cells sharing it give the same bus voltage at any series count."""
    return (cell.chemistry, cell.nominal_voltage_v, cell.max_voltage_v)


def class_cells(cell_name: str, assumptions: Optional[DesignAssumptions] = None) -> tuple[Cell, ...]:
    """The catalogue cells in the voltage class of the named cell (including it); with `assumptions`, only those the
    choice may take (`pack_rules.is_offered`) beside the named one."""
    cells: list[Cell] = catalog_rows("cells")
    for named in cells:
        if named.name == cell_name:
            return tuple(c for c in cells if voltage_class(c) == voltage_class(named)
                         and (c.name == cell_name or assumptions is None or is_offered(c, assumptions)))
    raise ValueError(f"unknown cell '{cell_name}'")


PackPin = tuple[str, int, int]  # (cell, series, parallel strings)


def held_pack(pin: PackPin, series: int, draw: PackDraw, assumptions: DesignAssumptions) -> Battery:
    """The pack a closure pinned (`as_built.closure`: the pack that holds the most energy of those its passes took
    turns between): its cell, its series and its strings, and a string more only where it no longer holds this draw.
    ValueError for a match at another series count (the matcher is offered the pin's alone)."""
    cell_name, pinned_series, parallel = pin
    if pinned_series != series:
        raise ValueError(f"the battery is pinned at {pinned_series}S ({cell_name}, {parallel} strings), and the set "
                          "was "
                         f"matched at {series}S")
    cell = next(c for c in catalog_rows("cells") if c.name == cell_name)
    needed: int = strings_needed(cell, series, draw, assumptions)
    return pack_of(cell, series, max(needed, parallel), assumptions)


def one_string_fewer(pack: Battery, assumptions: DesignAssumptions) -> Optional[Battery]:
    """The same cell and series with one parallel string fewer; None for a single string (`pack_loop`, Task 13r)."""
    if pack.cell_name is None or pack.series is None or pack.parallel is None or pack.parallel <= 1:
        return None
    cell = next(c for c in catalog_rows("cells") if c.name == pack.cell_name)
    return pack_of(cell, pack.series, pack.parallel - 1, assumptions)


PACK_TIE_KG: Final[float] = 1e-6  # packs this close in mass are a tie (`lightest_pack`)
PACK_TIE_BASIS: Final[str] = (
    "Task 13p ruling: packs within PACK_TIE_KG (1 mg, far below the 0.1 g a datasheet mass is given to) of the lightest "
    "weigh the same, and the tie goes to the cell's name in alphabetical order, never to the order the cells come in: "
    "EVE INR21700/50E and Molicel INR-21700-P50B are 71 g and 5.0 Ah each")


def lightest_pack(cells: Sequence[Cell], series: int, draw: PackDraw,
                  assumptions: DesignAssumptions) -> tuple[Cell, Battery]:
    """The lightest rounded pack over `cells` at `series` for this draw; a tie (PACK_TIE_BASIS) to the cell's name."""
    packs = rounded_packs(cells, series, draw, assumptions)
    least = min(pack.mass_kg for _, pack in packs)
    return min((item for item in packs if item[1].mass_kg <= least + PACK_TIE_KG), key=lambda item: item[0].name)


def rounded_packs(cells: Sequence[Cell], series: int, draw: PackDraw,
                  assumptions: DesignAssumptions) -> list[tuple[Cell, Battery]]:
    """Each cell's rounded pack. A cell whose pack breaks the part limit is skipped; the first refusal is raised when
    every cell breaks it."""
    packs: list[tuple[Cell, Battery]] = []
    refused: list[PackLimitError] = []
    for cell in cells:
        try:
            packs.append((cell, build_pack(cell, series, draw, assumptions)))
        except PackLimitError as exc:  # this cell's pack breaks the part limit; another cell's may not
            refused.append(exc)
    if not packs:
        raise refused[0]
    return packs


# ------------------------------------------------------------------ before a pack is picked (planning) ---
LARGE_PACK_CELLS: Final[int] = 1_000  # the overhead step of the largest packs (pack_rules.PACK_OVERHEAD_STEPS)
PLANNING_PASSES: Final[int] = 12  # the energy-limited cell count settles in a few: the delivered fraction rises with it


def offered_cells(assumptions: DesignAssumptions) -> tuple[Cell, ...]:
    """The catalogue cells a choice may take (`pack_rules.is_offered`): final sheet and confirmed availability, or all
    with `allow_tentative_or_unconfirmed_cells`."""
    return tuple(c for c in catalog_rows("cells") if is_offered(c, assumptions))


def chemistry_cells(chemistry: str, assumptions: DesignAssumptions) -> tuple[Cell, ...]:
    """The offered cells of one chemistry (ValueError when it has none)."""
    cells = tuple(c for c in offered_cells(assumptions) if c.chemistry == chemistry)
    if not cells:
        raise ValueError(f"no {chemistry} cells in the catalogue that the choice may take (a cell with a tentative "
                         "sheet or unconfirmed availability needs allow_tentative_or_unconfirmed_cells)")
    return cells


def _best_delivered_wh_kg(cell: Cell) -> float:
    """A large pack's delivered Wh/kg of this cell at its best (lowest tabulated) rate and the cut-off."""
    best: float = 1.0 if cell.cell_class == "pack" else F_RATE[cell.cell_class][0][1] * F_CUTOFF_3V0
    return basis_wh(cell) * best / (cell.mass_kg * pack_overhead(cell, LARGE_PACK_CELLS))


def planning_specific_energy_wh_kg(chemistry: str, assumptions: DesignAssumptions) -> float:
    """What sizing prices a marginal joule at before a pack is picked (the hotel load's and the drag's price): the best
    delivered large-pack Wh/kg of the chemistry's offered cells."""
    return max(_best_delivered_wh_kg(c) for c in chemistry_cells(chemistry, assumptions))


def planning_energy_density_wh_l(chemistry: str, assumptions: DesignAssumptions) -> float:
    """The best rated Wh per litre of pack box (`pack_rules.pack_volume_m3`) of the offered cells, before a pack is
    picked."""
    return max(c.capacity_wh / (pack_volume_m3(c, 1) * 1000.0) for c in chemistry_cells(chemistry, assumptions))


def _current_cells(cell: Cell, peak_power_w: float, assumptions: DesignAssumptions) -> float:
    """Cells (series x strings, at any series count) whose continuous ceiling carries the peak power."""
    return peak_power_w / (cell.nominal_voltage_v * cell_current_a(cell, assumptions))


def _energy_cells(cell: Cell, draw: PackDraw, floor: float) -> float:
    """Cells, continuous, that deliver the draw: the count at which its basis Wh covers what the draw uses, from at "
    "least
    `floor` (the count that carries the current, so no segment is above the cell's ceiling)."""
    count: float = max(floor, draw.delivered_wh / basis_wh(cell))
    for _ in range(PLANNING_PASSES):
        count = max(floor, rated_wh_needed(cell, count * basis_wh(cell), draw) / basis_wh(cell))
    return count


def _continuous_mass_kg(cell: Cell, draw: PackDraw, assumptions: DesignAssumptions) -> float:
    current: float = _current_cells(cell, draw.highest_power_w, assumptions)
    count: float = max(current, _energy_cells(cell, draw, current))
    return count * cell.mass_kg * pack_overhead(cell, max(1, math.ceil(count)))


def continuous_pack_mass_kg(cells: Sequence[Cell], draw: PackDraw, assumptions: DesignAssumptions) -> float:
    """The lightest continuous pack over `cells` for this draw (no rounding to whole strings; the matcher's price)."""
    return min(_continuous_mass_kg(c, draw, assumptions) for c in cells)


def current_limited_mass_kg(cells: Sequence[Cell], peak_power_w: float, assumptions: DesignAssumptions) -> float:
    """The lightest continuous pack mass over `cells` that carries the peak power (ruling K-13)."""
    def mass(cell: Cell) -> float:
        count: float = _current_cells(cell, peak_power_w, assumptions)
        return count * cell.mass_kg * pack_overhead(cell, max(1, math.ceil(count)))
    return min(mass(c) for c in cells)


def planning_mass_kg(draw: PackDraw, assumptions: DesignAssumptions, chemistry: str,
                     cells: Optional[Sequence[Cell]] = None, series: Optional[int] = None) -> float:
    """The pack mass sizing books before a pack is picked. Matched (`cells` of the matched class and its `series`):
    the lightest real pack of those cells for this draw. Before any match: the lightest continuous pack over the
    chemistry's offered cells, at the overhead of its own cell count and the delivered fraction at the draw."""
    if cells is not None and series is not None:
        return lightest_pack(cells, series, draw, assumptions)[1].mass_kg
    return min(_continuous_mass_kg(c, draw, assumptions) for c in chemistry_cells(chemistry, assumptions))
