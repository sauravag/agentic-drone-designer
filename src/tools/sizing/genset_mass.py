"""Genset mass sizing books from the catalogue's own genset rows (later-queue Task 11), replacing the unsourced
700 W/kg specific power.

The rows are the base gensets in `seed_data.ICE_GENERATORS` (catalogue estimates; the regulated output-voltage variants
weigh the same as their base row, so they add nothing here)."""

import math
from typing import Final

from src.tools.database.seed_data import ICE_GENERATORS

# (continuous_power_w, mass_kg) of every base genset row, sorted by power.
_ROWS: Final[tuple[tuple[float, float], ...]] = tuple(sorted((float(r[2]), float(r[1])) for r in ICE_GENERATORS))


def _least_squares_slope(rows: tuple[tuple[float, float], ...]) -> float:
    """Ordinary least-squares slope of mass on power: sum((p - p_mean)(m - m_mean)) / sum((p - p_mean)^2)."""
    mean_p: float = sum(p for p, _ in rows) / len(rows)
    mean_m: float = sum(m for _, m in rows) / len(rows)
    return sum((p - mean_p) * (m - mean_m) for p, m in rows) / sum((p - mean_p) ** 2 for p, _ in rows)


# kg of genset per extra watt of generator power: the least-squares slope of mass on continuous power over the base
# genset rows (derived from ICE_GENERATORS at import, so it follows the catalogue). Used where sizing books the marginal
# cost of a watt of hotel load (mission_profile.hotel_energy_kg_per_w).
GENSET_MARGINAL_KG_PER_W: Final[float] = _least_squares_slope(_ROWS)


def genset_mass_kg(power_w: float) -> float:
    """Mass of a genset delivering `power_w` continuous: 0 at 0 W; the smallest row's mass up to its power;
    piecewise-linear between rows; above the largest row, power x (largest mass / largest power)."""
    if not math.isfinite(power_w) or power_w < 0.0:
        raise ValueError(f"genset power must be finite and >= 0 W, got {power_w!r}")
    if power_w == 0.0:
        return 0.0
    smallest_w, smallest_kg = _ROWS[0]
    if power_w <= smallest_w:
        return smallest_kg
    for (p0, m0), (p1, m1) in zip(_ROWS, _ROWS[1:]):
        if power_w <= p1:
            return m0 + (m1 - m0) * (power_w - p0) / (p1 - p0)
    largest_w, largest_kg = _ROWS[-1]
    return power_w * largest_kg / largest_w
