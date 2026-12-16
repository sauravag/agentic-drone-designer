"""Bonded nested spar inserts: the flush composite section and its epoxy bond (wing root capacity addendum).

An insert is a stock tube whose OD equals its host's ID (every thin-wall catalogue ID is the next OD). Bonded flush,
the host and its inserts are checked as one tube: the host's OD and the innermost insert's ID. That assumes a perfect
bond with shared strain, so the bond is checked over each development length:

- Each insert carries M_i = M · I_i / ΣI and T_i = T · J_i / ΣJ (for tubes J = 2I, so the shares are equal).
- Through a thin bond at r = the insert's OD / 2, the peak circumferential shear is M_i / (π r² L), plus
  T_i / (2π r² L) from torsion, with the shear taken as uniform along the bond.
- Required: L ≥ FS · (M_i / (π r²) + T_i / (2π r²)) / τ_lap.

This is a flagged estimate (the spec's own call): a real lap joint peaks at its ends (Volkersen), which the formula
ignores; that is why the development length is never below min_insertion_diameters × the host OD. τ_lap is
`FabricationSettings.epoxy_lap_shear_pa`, whose basis is `EPOXY_LAP_SHEAR_BASIS`.
"""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings, TubeStock

# Up to two inserts per member (user decision, 2026-12-16).
MAX_INSERTS_PER_MEMBER: Final[int] = 2
# The warning a design carries when the bond strength is unsourced (spec addendum, "Bond strength").
UNVERIFIED_BOND_WARNING: Final[str] = "relies on a bonded insert (unverified bond)"
# Catalogue sizes are rounded to 1e-9 m (`STOCK_DECIMALS`), so a flush fit is an equality within that dust.
FLUSH_EPS_M: Final[float] = 1e-9


@dataclass(frozen=True)
class SparInsert:
    """One bonded insert: physically from y_start_m to y_end_m, its section credited from the member's inboard
    station to credited_to_m (the outboard development length lies beyond the credit)."""

    tube: TubeStock
    y_start_m: float
    y_end_m: float
    credited_to_m: float

    def __post_init__(self) -> None:
        if not self.y_start_m < self.y_end_m:
            raise ValueError(f"insert extent must run outboard: {self.y_start_m} .. {self.y_end_m} m")
        if not self.y_start_m <= self.credited_to_m <= self.y_end_m:
            raise ValueError(
                f"credited_to_m {self.credited_to_m} m lies outside the insert {self.y_start_m} .. {self.y_end_m} m")


def _is_flush(outer: TubeStock, inner: TubeStock) -> bool:
    return outer.id_m > 0.0 and abs(inner.od_m - outer.id_m) <= FLUSH_EPS_M


def flush_insert(host: TubeStock, settings: FabricationSettings) -> Optional[TubeStock]:
    """The stock tube that fits the host's bore flush (smallest ID when several do); None for a rod or no match."""
    candidates = [tube for tube in settings.tubes if _is_flush(host, tube)]
    if not candidates:
        return None
    return min(candidates, key=lambda tube: tube.id_m)


def insert_chain(host: TubeStock, count: int, settings: FabricationSettings) -> Optional[tuple[TubeStock, ...]]:
    """`count` nested flush inserts, outermost first; None when the chain breaks before `count`."""
    if not 1 <= count <= MAX_INSERTS_PER_MEMBER:
        raise ValueError(f"insert count must be 1 .. {MAX_INSERTS_PER_MEMBER}, got {count}")
    chain: tuple[TubeStock, ...] = ()
    outer = host
    for _ in range(count):
        inner = flush_insert(outer, settings)
        if inner is None:
            return None
        chain = (*chain, inner)
        outer = inner
    return chain


def bonded_section(host: TubeStock, inserts: Sequence[TubeStock]) -> TubeStock:
    """The flush stack checked as one tube: the host's OD and the innermost insert's ID."""
    if not inserts:
        raise ValueError("a bonded section needs at least one insert")
    outer = host
    for inner in inserts:
        if not _is_flush(outer, inner):
            raise ValueError(
                f"insert OD {inner.od_m * 1e3:g} mm is not flush in its host's {outer.id_m * 1e3:g} mm bore")
        outer = inner
    return TubeStock(od_m=host.od_m, id_m=inserts[-1].id_m)


def insert_share(host: TubeStock, inserts: Sequence[TubeStock], index: int) -> float:
    """Insert `index`'s share of the stack's bending (I_i / ΣI); for tubes it is the torsion (J) share too."""
    bonded_section(host, inserts)  # refuses a stack that is not flush
    if not 0 <= index < len(inserts):
        raise IndexError(f"insert index {index} outside 0 .. {len(inserts) - 1}")
    total = host.second_moment_m4 + sum(tube.second_moment_m4 for tube in inserts)
    return inserts[index].second_moment_m4 / total


def insert_bond_length_m(moment_nm: float, torque_nm: float, host: TubeStock, inserts: Sequence[TubeStock],
                         settings: FabricationSettings) -> float:
    """The bond length each insert needs (flagged estimate, see the module docstring); the largest over inserts."""
    lengths = []
    for index, tube in enumerate(inserts):
        share = insert_share(host, inserts, index)
        radius = tube.od_m / 2.0
        bond_area_per_length = math.pi * radius**2
        demand = share * (abs(moment_nm) / bond_area_per_length + abs(torque_nm) / (2.0 * bond_area_per_length))
        lengths.append(settings.safety_factor * demand / settings.epoxy_lap_shear_pa)
    return max(lengths)


def development_length_m(moment_nm: float, torque_nm: float, host: TubeStock, inserts: Sequence[TubeStock],
                         settings: FabricationSettings) -> float:
    """L_dev = max(min_insertion_diameters × host OD, the bond length)."""
    return max(settings.min_insertion_diameters * host.od_m,
               insert_bond_length_m(moment_nm, torque_nm, host, inserts, settings))
