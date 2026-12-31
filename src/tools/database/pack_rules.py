"""The battery model's rules (Task 13j), each constant with its basis: a pack's mass and volume from its cells, the
energy a cell delivers under load, and the continuous current a cell may give. A leaf: schemas only, no catalogue, so
sizing and the pack builder share it. The research: docs/research/2026-12-27-battery-cells-and-packs.md."""

import math
from typing import Final

from src.schemas.assumptions import DesignAssumptions
from src.schemas.components import Cell
from src.schemas.pack_draw import PackDraw
from src.units import WH_TO_J

# ------------------------------------------------------------------------------------------- cell class ---
POWER_CELL_MIN_C: Final[float] = 4.5
CELL_CLASS_BASIS: Final[str] = (
    "a Li-ion cell is a power cell when its maker's continuous rating is 4.5C or more, else an energy cell. The "
    "research's energy cells are rated 1.5-2.9C and its power cells 5-12C (pack-overhead.md, question 3); the cells "
    "entered fall at 2.9-4.0C (Molicel M35A, M65A; Amprius SA17) or 4.9-12C, so any split between 4.0C and 4.9C sorts "
    "them alike: 4.5C, the middle, is a labelled stand-in (the cells entered in fix round 1 sort the same way: 2-3C, "
    "and 11C for the Ampace JP40)")

# ------------------------------------------------------------------------------------------- pack mass ---
# (largest cell count, pack mass / bare cells' mass): the first row whose count holds the pack's.
PACK_OVERHEAD_STEPS: Final[tuple[tuple[float, float], ...]] = ((6, 1.15), (35, 1.10), (math.inf, 1.07))
PACK_OVERHEAD_BASIS: Final[str] = (
    "pack-overhead.md, question 1: 13 commercial cylindrical Li-ion drone packs with a named cell and a stated mass "
    "(17 rows, WREKD/Nexus's five formula-generated rows counted as one point; Upgrade Energy, GEPRC, WREKD/Nexus, "
    "Dan-Tech), stated pack mass over cell count x the cell's datasheet maximum mass: 1.00-1.17, median about 1.07. "
    "One maker with one construction (Dan-Tech) falls with size: 1.16-1.17 at 6 cells, "
    "1.08-1.10 at 18-36 cells, 1.06-1.08 at 72-112 cells; hence 1.15 for 6 cells or fewer, 1.10 for 7 to 35, 1.07 for "
    "36 or more (the research's recommendation)")
POUCH_OVERHEAD: Final[float] = 1.14
POUCH_OVERHEAD_BASIS: Final[str] = (
    "the one Li-ion pouch pack with a named cell and a stated mass that was opened: Dan-Tech TN6S2P-SA08, 1.49 kg "
    "without a BMS for 12 Amprius SA08 cells, 1.49 / (12 x 108.5 g maximum) = 1.14 (1.17 on the 106.5 g nominal); the "
    "cylindrical packs' steps have no basis for a pouch pack")
SMART_BMS_BASIS: Final[str] = (
    "not modelled: a smart BMS adds about 10 % of the cells' mass (pack-overhead.md: Dan-Tech 12S6P P50B +0.51 kg, "
    "14S8P 50S +0.79 kg), but no design books one (the cost estimate's pack board is a protection board), so no "
    "design carries the mass")
PACK_ROW_OVERHEAD: Final[float] = 1.0  # a "pack" row's mass is a pack's already (cells_catalog)
MASS_ROUNDING_SLACK_G: Final[float] = 1e-3  # a pack row's share x its cells is its stated mass up to float noise

# ----------------------------------------------------------------------------------------- pack volume ---
CYLINDER_VOLUME_ALLOWANCE: Final[float] = 1.09
CYLINDER_VOLUME_BASIS: Final[str] = (
    "Samsung's INR21700-50E specification asks for more than 1 mm between cells in a pack (pack-overhead.md, question "
    "3): a 21.7 mm cell at a 22.7 mm pitch takes (22.7 / 21.7)^2 = 1.09 x its own L x D x D box")
POUCH_VOLUME_ALLOWANCE: Final[float] = 1.06
POUCH_VOLUME_BASIS: Final[str] = (
    "Upgrade Energy GOLD V1 6S3P of Amprius SA08 cells, 154 x 106 x 59 mm = 0.963 L for 18 cells of 145.5 x 53.5 x "
    "6.5 mm (maxima) = 0.911 L: 1.06 (pouch-packs.md; seen in a search snippet only, its page returned 403)")
PACK_ROW_VOLUME_ALLOWANCE: Final[float] = 1.0  # a pack row's box is its named pack's own (cells_catalog)
# -------------------------------------------------------------------------------- energy under load ---
# Delivered energy / rated energy (rated Ah x nominal V) to 2.5-2.8 V on fresh cells, by class and C-rate.
F_RATE: Final[dict[str, tuple[tuple[float, float], ...]]] = {
    "energy": ((0.5, 0.95), (1.0, 0.92), (2.0, 0.87)),
    "power": ((0.5, 0.96), (1.0, 0.95), (2.0, 0.93), (3.0, 0.91), (5.0, 0.87)),
}
F_RATE_BASIS: Final[str] = (
    "pack-overhead.md, question 2: lygte-info.dk tests of single fresh cells (measured Wh over rated Ah x 3.6 V to "
    "2.8 V: Samsung 50E, 50G, 35E, LG M50, Panasonic GA as energy cells; Molicel P42A, Samsung 40T, Sony VTC6 as power "
    "cells) with Samsung's 50E and 50S sheets. Linear between the tabulated rates; below 0.5C the 0.5C value "
    "(delivered "
    "energy only rises as the rate falls, so it is the conservative end); above the top rate refused, never "
    "extrapolated: "
    "an energy cell is not allowed above 2C")
F_CUTOFF_3V0: Final[float] = 0.97
F_CUTOFF_BASIS: Final[str] = (
    "pack-overhead.md, question 2: the rate factors run to 2.5-2.8 V; a 3.0 V loaded cut-off "
    "(LI_ION_LOADED_MIN_V_CELL, cell_voltages) takes off a further 1-3 points (lygte energy charts, 50E and P42A): "
    "x 0.97")
RATE_ENERGY_BASIS: Final[str] = (
    "the fractions were measured as delivered Wh over the maker's rated Ah x nominal voltage (3.6 V for the cells "
    "tested), so they are applied to rated Ah x the cell's own nominal voltage, not to its printed Wh")
NO_RATE_DATA_BASIS: Final[str] = (
    "no rate-capability or cut-off data for LiPo, high-voltage LiPo or semi-solid-state packs was read "
    "(pouch-packs.md: the makers' curves are images, and no independent test was found): their rated energy is used "
    "as delivered")

# ------------------------------------------------------------------------------- current ceilings ---
BATTERY_CEILING_BASIS: Final[str] = (
    "a cell gives the lower of its maker's continuous rating (without a temperature cut-off where given) and its class "
    "ceiling. Li-ion energy cells 2C: their makers allow 1.5-2.9C and the delivered-energy table stops at 2C. Li-ion "
    "power cells 4C: Samsung's own 50S data reach 53.7 °C at 3C, 65.9 °C at 4C and 79.3 °C at 5C in a single cell, and "
    "a pack keeps more heat; Dan-Tech rates its 50S and P50B packs at 1C per cell (pack-overhead.md, question 3). "
    "LiPo 25C: the lowest label of the plain packs read (Gens Ace G-Tech 2200 3S, Tattu G-Tech 30000 6S); a pack that "
    "states an amp limit (the Tattu Plus packs) keeps it, and a plain pack keeps its label as printed (the maker says "
    "its C-ratings describe the cells only, so no pack limit is invented). High-voltage LiPo 2.73C: 60 A on the "
    "Tattu HV 22000 at 10-45 °C. Semi-solid 2C: "
    "labelled stand-in, the makers contradict themselves between 1C (Grepow's series text, Tattu's 350 Wh/kg page) "
    "and 3C (Grepow's tables); 2C is the middle (pouch-packs.md)")
PEAK_RATING_BASIS: Final[str] = (
    "a segment's peak (the installed hover or climb power) is held to the continuous ceiling, as before: the makers' "
    "higher ratings with a temperature cut-off or a pulse limit are recorded on the cell and not used, since no "
    "segment's duration is set against them")


def class_max_c_rate(cell: Cell, assumptions: DesignAssumptions) -> float:
    """The continuous-current ceiling of the cell's class, in C (BATTERY_CEILING_BASIS)."""
    if cell.cell_class == "energy":
        return assumptions.liion_energy_cell_max_c_rate
    if cell.cell_class == "power":
        return assumptions.liion_power_cell_max_c_rate
    by_chemistry: dict[str, float] = {"lipo": assumptions.lipo_pack_max_c_rate,
                                      "lipo_hv": assumptions.lipo_hv_max_c_rate,
                                      "semi_solid": assumptions.semi_solid_max_c_rate}
    if cell.chemistry not in by_chemistry:
        raise ValueError(f"{cell.name}: no current ceiling for a {cell.chemistry} pack row")
    return by_chemistry[cell.chemistry]


def cell_current_a(cell: Cell, assumptions: DesignAssumptions) -> float:
    """Continuous current one cell may supply: its maker's rating, capped at its class ceiling (ruling K-5: a ceiling,
    so a user's setting is never silently dead)."""
    return min(cell.max_current_a, class_max_c_rate(cell, assumptions) * cell.rated_ah)


def pack_overhead(cell: Cell, count: int) -> float:
    """Pack mass over its cells' mass: 1 for a pack row, POUCH_OVERHEAD for a Li-ion pouch, PACK_OVERHEAD_STEPS for
    round cells."""
    if cell.cell_class == "pack":
        return PACK_ROW_OVERHEAD
    if cell.is_pouch:
        return POUCH_OVERHEAD
    return next(k for largest, k in PACK_OVERHEAD_STEPS if count <= largest)


def pack_mass_kg(cell: Cell, count: int) -> float:
    """The pack's mass from its cells (to the gram, rounded up): count x the cell's mass x the overhead (no smart BMS:
    SMART_BMS_BASIS)."""
    return math.ceil(count * cell.mass_kg * pack_overhead(cell, count) * 1000.0 - MASS_ROUNDING_SLACK_G) / 1000.0


def volume_allowance(cell: Cell) -> float:
    """A pack's box over its cells' own boxes (CYLINDER_VOLUME_BASIS, POUCH_VOLUME_BASIS; 1 for a pack row)."""
    if cell.cell_class == "pack":
        return PACK_ROW_VOLUME_ALLOWANCE
    return POUCH_VOLUME_ALLOWANCE if cell.is_pouch else CYLINDER_VOLUME_ALLOWANCE


def pack_volume_m3(cell: Cell, count: int) -> float:
    """The pack's volume: its cells' boxes with the packing allowance."""
    return count * cell.length_m * cell.width_m * cell.height_m * volume_allowance(cell)


def basis_wh(cell: Cell) -> float:
    """A cell's energy on the basis its delivered fraction is taken on (RATE_ENERGY_BASIS): rated Ah x nominal V for a
    Li-ion cell, the stated Wh for a pack row."""
    return cell.capacity_wh if cell.cell_class == "pack" else cell.rated_ah * cell.nominal_voltage_v


def f_rate(cell_class: str, c_rate: float) -> float:
    """Delivered over rated energy at `c_rate` (F_RATE_BASIS). ValueError above the class's top rate."""
    table = F_RATE.get(cell_class)
    if table is None:
        raise ValueError(f"no delivered-energy table for cell class {cell_class!r}")
    if not math.isfinite(c_rate) or c_rate < 0.0:
        raise ValueError(f"C-rate must be finite and not negative, got {c_rate!r}")
    top_c: float = table[-1][0]
    if c_rate > top_c * (1.0 + 1e-9):
        raise ValueError(f"{c_rate:.2f}C is above the {cell_class} cells' top tabulated rate {top_c:g}C: refused, "
                         "never extrapolated")
    if c_rate <= table[0][0]:
        return table[0][1]
    for (c0, f0), (c1, f1) in zip(table, table[1:]):
        if c_rate <= c1:
            return f0 + (f1 - f0) * (c_rate - c0) / (c1 - c0)
    return table[-1][1]


def delivered_fraction(cell: Cell, c_rate: float) -> float:
    """Delivered over rated energy for this cell at `c_rate`: f_rate x f_cutoff for a Li-ion cell, 1 for a pack row
    (NO_RATE_DATA_BASIS)."""
    if cell.cell_class == "pack":
        return 1.0
    return f_rate(cell.cell_class, c_rate) * F_CUTOFF_3V0


def rated_wh_needed(cell: Cell, capacity_wh: float, draw: PackDraw) -> float:
    """The energy, on `basis_wh`'s basis, a pack of `capacity_wh` (count x `basis_wh`) built of `cell` uses to fly
    `draw` with its reserve kept: each segment's energy over the delivered fraction at the segment's own C-rate (its
    power over the pack's basis Wh: current over Ah), the reserve taken off the energy delivered."""
    used_j: float = sum(energy / delivered_fraction(cell, power / capacity_wh) for power, energy in draw.segments)
    return used_j / (1.0 - draw.reserve) / WH_TO_J


def is_offered(cell: Cell, assumptions: DesignAssumptions) -> bool:
    """Whether a choice may take the cell: one with a final sheet and confirmed availability always; the others only
    with `allow_tentative_or_unconfirmed_cells` on (OFFERED_BASIS)."""
    if assumptions.allow_tentative_or_unconfirmed_cells:
        return True
    return not cell.tentative and cell.availability == "confirmed"


OFFERED_BASIS: Final[str] = (
    "ruling of fix round 1 (13j review): the automatic choice uses only cells with a final datasheet and confirmed "
    "availability to a small builder; the others stay in the catalogue, labelled, and one assumption admits them")
