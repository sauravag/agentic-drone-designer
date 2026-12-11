"""Genset mass sizing books from the catalogue's own genset rows (later-queue Task 11), replacing the unsourced
700 W/kg specific power.

The curve's points (later-queue Task 13c) are every genset whose mass and continuous power are known: the estimate
base rows in `seed_data.ICE_GENERATORS` (above 3 kW only), the sourced rows in `SOURCED_ICE_GENERATORS`, and the
`GENSET_MASS_ANCHORS` (real gensets with a sourced mass and power that miss another row field, so they are never
matched). The regulated output-voltage variants weigh the same as their base row, so they add nothing here.

Ruling L-17: the curve books the genset only in sizing pass 0. Once a propulsion set is matched, the pass books the
genset the BOM will pick for that bus (`matched_genset`), so a design never closes on a genset lighter than its
BOM's."""

import math
from collections.abc import Sequence
from typing import Final, Optional

from src.schemas.components import IceGenerator
from src.tools.database.matcher import SAFETY_MARGIN, pick_genset
from src.tools.database.seed_data import (GENSET_MASS_ANCHORS, ICE_GENERATORS, SOURCED_GENSET_NAMES,
                                          SOURCED_ICE_GENERATORS, catalog_rows)
from src.tools.propulsion.match_types import PropulsionMatchError


def lightest_at_least(points: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...]:
    """The (power_w, mass_kg) points that are the lightest genset delivering at least their power, sorted by power.
    A point is dropped when another genset of the same or more power weighs no more (it would never be the lightest
    choice; at a tie in power and mass one copy stays). The result rises strictly in power and never falls in mass,
    so the curve between points is well defined and its slope is never negative."""
    kept: list[tuple[float, float]] = []
    for power_w, mass_kg in sorted(points, key=lambda pm: (-pm[0], pm[1])):  # most power first, lightest first
        if not kept or mass_kg < kept[-1][1]:
            kept.append((power_w, mass_kg))
    return tuple(reversed(kept))


# (continuous_power_w, mass_kg) of the curve: the lightest genset delivering at least each listed power.
_ROWS: Final[tuple[tuple[float, float], ...]] = lightest_at_least(
    tuple((float(r[2]), float(r[1])) for r in [*ICE_GENERATORS, *SOURCED_ICE_GENERATORS])
    + tuple((float(power), float(mass)) for _, power, mass in GENSET_MASS_ANCHORS))


def _least_squares_slope(rows: tuple[tuple[float, float], ...]) -> float:
    """Ordinary least-squares slope of mass on power: sum((p - p_mean)(m - m_mean)) / sum((p - p_mean)^2)."""
    mean_p: float = sum(p for p, _ in rows) / len(rows)
    mean_m: float = sum(m for _, m in rows) / len(rows)
    return sum((p - mean_p) * (m - mean_m) for p, m in rows) / sum((p - mean_p) ** 2 for p, _ in rows)


# kg of genset per extra watt of generator power with no operating point known: the least-squares slope of mass on
# continuous power over the curve's points (derived from the seed data at import, so it follows the catalogue).
# Only sizing pass 0 prices hotel load with it (mission_profile.hotel_energy_kg_per_w). A matched pass books the BOM's
# catalogue genset (ruling L-17), whose mass does not grow with one more watt, so it prices no genset growth.
GENSET_MARGINAL_KG_PER_W: Final[float] = _least_squares_slope(_ROWS)


def _checked(power_w: float) -> float:
    if not math.isfinite(power_w) or power_w < 0.0:
        raise ValueError(f"genset power must be finite and >= 0 W, got {power_w!r}")
    return power_w


def genset_mass_kg(power_w: float) -> float:
    """Mass of a genset delivering `power_w` continuous: 0 at 0 W; the smallest row's mass up to its power;
    piecewise-linear between rows; above the largest row, power x (largest mass / largest power)."""
    if _checked(power_w) == 0.0:
        return 0.0
    smallest_w, smallest_kg = _ROWS[0]
    if power_w <= smallest_w:
        return smallest_kg
    for (p0, m0), (p1, m1) in zip(_ROWS, _ROWS[1:]):
        if power_w <= p1:
            return m0 + (m1 - m0) * (power_w - p0) / (p1 - p0)
    largest_w, largest_kg = _ROWS[-1]
    return power_w * largest_kg / largest_w


def is_estimate_genset(name: str) -> bool:
    """True for a catalogue estimate row (a generic class or one of its regulated variants), False for a sourced
    part."""
    return name not in SOURCED_GENSET_NAMES


def in_window_genset(power_w: float, bus_window_v: tuple[float, float],
                     rows: Optional[Sequence[IceGenerator]] = None) -> Optional[IceGenerator]:
    """The genset the BOM picks for this bus at `power_w` (`matcher.pick_genset` over the catalogue's rows, or
    `rows`), or None when no row in the window carries it."""
    _checked(power_w)
    candidates: Sequence[IceGenerator] = catalog_rows("ice_generators") if rows is None else rows
    return pick_genset(candidates, power_w, bus_window_v)


def matched_genset(power_w: float, bus_window_v: tuple[float, float],
                   rows: Optional[Sequence[IceGenerator]] = None) -> IceGenerator:
    """The genset the BOM picks for this bus (ruling L-17): of the rows (default: the catalogue's) with
    SAFETY_MARGIN x `power_w` continuous and their output inside the bus window, the first by `genset_preference`
    (lightest, a sourced row before an estimate at equal mass, ruling L-19), the BOM's own rule. Raises
    PropulsionMatchError when no row fits, so the pass refuses rather than books a part that is not there."""
    genset: Optional[IceGenerator] = in_window_genset(power_w, bus_window_v, rows)
    if genset is None:
        low, high = bus_window_v
        raise PropulsionMatchError(f"no genset in the catalogue gives {SAFETY_MARGIN * power_w:.0f} W continuous with "
                                   f"its output inside the {low:.1f}-{high:.1f} V bus window")
    return genset
