"""Bonded nested spar inserts: the flush composite section and its epoxy bond (wing root capacity addendum).

An insert is a stock tube whose OD equals its host's ID (every thin-wall catalogue ID is the next OD). Bonded flush,
the host and its inserts are checked as one tube: the host's OD and the innermost insert's ID. That assumes a perfect
bond with shared strain, so the bond is checked over each development length:

- Each insert carries M_i = M · I_i / ΣI and T_i = T · J_i / ΣJ (for tubes J = 2I, so the shares are equal).
- An inner insert takes its load only through the bonds outside it, so bond j (between insert j and the tube
  outside it, at r_j = insert j's OD / 2) carries M_b = Σ_{k ≥ j} M_k and T_b = Σ_{k ≥ j} T_k (corrected
  2026-12-17: the inner insert loads through the outer bond).
- With the shear taken as uniform along the bond, the peak circumferential shear is M_b / (π r_j² L) plus
  T_b / (2π r_j² L) from torsion.
- Required: L ≥ FS · (M_b / (π r_j²) + T_b / (2π r_j²)) / τ_lap, taking the largest over the bonds.

This is a flagged estimate (the spec's own call): a real lap joint peaks at its ends (Volkersen), which the formula
ignores; that is why the development length is never below min_insertion_diameters × the host OD. The bond is
carbon to carbon, so τ_lap is `DEFAULT_EPOXY_LAP_SHEAR_PA` (schemas.fabrication): the datasheet's composite
(substrate-limited) row, the same constant that sizes the overwrap lap. A user's `FabricationSettings.epoxy_lap_shear_pa`
overrides the overwrap only; the insert and sleeve bonds ignore it (kept from Task 6a).

Kit labels and build-sheet lines (Task 6d): member k of a wing side is `SP-<side><k+1>`, its insert j
`SP-<side><k+1>-I<j+1>`; `insert_notes` gives the bonding lines. The kit cuts a sleeved root's first insert (the
continuous next member) under that member's own label, not as an insert.
"""

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Final, Optional, Sequence

from src.schemas.fabrication import (DEFAULT_EPOXY_LAP_SHEAR_PA, EPOXY_LAP_SHEAR_SOURCED, FabricationSettings,
                                     TubeStock)
from src.units import MM_PER_M

if TYPE_CHECKING:  # tubes imports this module
    from src.tools.fabrication.tubes import SparPlan, SparSegment

# Up to two inserts per member (user decision, 2026-12-16).
MAX_INSERTS_PER_MEMBER: Final[int] = 2
# The warning a design carries when the bond strength is unsourced (spec addendum, "Bond strength").
UNVERIFIED_BOND_WARNING: Final[str] = "relies on a bonded insert (unverified bond)"
# Catalogue sizes are rounded to 1e-9 m (`STOCK_DECIMALS`), so a flush fit is an equality within that dust.
FLUSH_EPS_M: Final[float] = 1e-9
# What an insertion note says when the insertion is tight (`spar_tube.TIGHT_INSERTION_FACTOR`); the run warns on it.
TIGHT_INSERTION_MARK: Final[str] = "(tight)"
SPAR_SIDE_NAMES: Final[tuple[str, ...]] = ("L", "R")  # the order the build sheet lists a pair of labels in


def tube_size_label(tube: TubeStock) -> str:
    """'OD x ID mm' label of a stock tube."""
    return f"{tube.od_m * MM_PER_M:.0f}x{tube.id_m * MM_PER_M:.0f} mm"


def spar_member_label(side: str, k: int) -> str:
    """The kit label of wing spar member k (0 = root) on `side` ("R" or "L")."""
    return f"SP-{side}{k + 1}"


def insert_label(side: str, k: int, j: int) -> str:
    """The kit label of member k's insert j (0 = outermost) on `side`."""
    return f"{spar_member_label(side, k)}-I{j + 1}"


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


def bond_share(host: TubeStock, inserts: Sequence[TubeStock], index: int) -> float:
    """Bond `index`'s share of the stack's moment and torque: the summed shares of inserts index .. n, since an inner
    insert loads only through the bonds outside it."""
    return sum(insert_share(host, inserts, k) for k in range(index, len(inserts)))


def insert_bond_length_m(moment_nm: float, torque_nm: float, host: TubeStock, inserts: Sequence[TubeStock],
                         settings: FabricationSettings) -> float:
    """The bond length the stack needs (flagged estimate, see the module docstring); the largest over its bonds."""
    if not (math.isfinite(moment_nm) and math.isfinite(torque_nm)):
        raise ValueError(f"bond loads must be finite: moment {moment_nm} N·m, torque {torque_nm} N·m")
    if not inserts:
        raise ValueError("a bond length needs at least one insert")
    lengths = []
    for index, tube in enumerate(inserts):
        share = bond_share(host, inserts, index)
        radius = tube.od_m / 2.0
        bond_area_per_length = math.pi * radius**2
        demand = share * (abs(moment_nm) / bond_area_per_length + abs(torque_nm) / (2.0 * bond_area_per_length))
        lengths.append(settings.safety_factor * demand / DEFAULT_EPOXY_LAP_SHEAR_PA)
    return max(lengths)


def development_length_m(moment_nm: float, torque_nm: float, host: TubeStock, inserts: Sequence[TubeStock],
                         settings: FabricationSettings) -> float:
    """L_dev = max(min_insertion_diameters × host OD, the bond length)."""
    return max(settings.min_insertion_diameters * host.od_m,
               insert_bond_length_m(moment_nm, torque_nm, host, inserts, settings))


# ------------------------------------------------------------------------------------ build sheet ---
def _pair(label_of: Callable[[str], str]) -> str:
    return " / ".join(label_of(side) for side in SPAR_SIDE_NAMES)


def _bent_where(k: int, segment: "SparSegment") -> str:
    return "the root bending" if k == 0 else f"the bending at the step at y = {segment.y_start_m * MM_PER_M:.0f} mm"


def _host_label(side: str, k: int, j: int, sleeved: bool) -> str:
    """What insert j of member k sits inside: the member, the insert outside it, or, in a sleeve, the continuous
    next member (which the sleeve's first insert is)."""
    if j == 0:
        return spar_member_label(side, k)
    if sleeved and j == 1:
        return spar_member_label(side, k + 1)
    return insert_label(side, k, j - 1)


def _segment_lines(k: int, segment: "SparSegment") -> list[str]:
    """Member k's bonding lines (both sides): a sleeve's over its continuous member, then each insert's."""
    lines = []
    for j, insert in enumerate(segment.inserts):
        extent = f"from the root end to {(insert.y_end_m - insert.y_start_m) * MM_PER_M:.0f} mm (full-length epoxy)"
        carry = f"they carry part of {_bent_where(k, segment)}."
        if segment.sleeved and j == 0:
            lines.append(f"Bond the {tube_size_label(segment.tube)} sleeves {_pair(lambda s: spar_member_label(s, k))} "
                         f"over {_pair(lambda s: spar_member_label(s, k + 1))} {extent} before the spar goes in; "
                         f"{carry}")
            continue
        lines.append(f"Bond the {tube_size_label(insert.tube)} inserts {_pair(lambda s: insert_label(s, k, j))} "
                     f"inside {_pair(lambda s: _host_label(s, k, j, segment.sleeved))} {extent} before the member "
                     f"goes in; {carry}")
    return lines


def insert_notes(spar: "SparPlan", settings: FabricationSettings, *,
                 spar_notes: Sequence[str] = ()) -> tuple[str, ...]:
    """The build sheet's spar insert lines, empty without an insert or sleeve: one bonding line per member insert
    (both sides; a sleeve's line bonds it over its continuous member), then UNVERIFIED_BOND_WARNING when the bond
    strength is not sourced (`EPOXY_LAP_SHEAR_SOURCED`), then `spar_notes` (an EPP spar's own notes,
    `spar_tube.spar_insert_notes`: the root's insertion and each outer member's inserts). The lines read the plan's
    extents alone; `settings` is the kit's, as for the spar notes."""
    lines = [line for k, segment in enumerate(spar.segments) for line in _segment_lines(k, segment)]
    if not lines:
        return ()
    warning = () if EPOXY_LAP_SHEAR_SOURCED else (UNVERIFIED_BOND_WARNING,)
    return (*lines, *warning, *spar_notes)
