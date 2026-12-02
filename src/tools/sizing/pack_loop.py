"""The pack loop inside each matched propulsion pass (kit-fix spec 5.1, rulings K2 and K3).

Sizing books the rounded pack instead of its continuous battery estimate: after a sizing, `pick` chooses the lightest
whole-string pack at the energy and peak power that sizing needs, and the design is re-sized with that pack's mass
fixed. The loop stops when the pick repeats the pack the design was just sized with AND MTOW moved by less than
PACK_LOOP_MTOW_TOL over that sizing. A cycle between packs (A -> B -> A) takes the heaviest pack of the cycle, which
holds the energy at every MTOW of the cycle, re-sizes once with it and notes it (the `propulsion_loop._cycle_choice`
pattern). The payload is booked once before sizing starts (ruling K1), so within one loop the state is the pack.

Like `propulsion_loop`, this module never imports mission_solver: the solver hands in callables.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Generic, Optional, TypeVar

from src.schemas.components import Battery
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.propulsion_loop import MAX_PROPULSION_PASSES

logger: logging.Logger = logging.getLogger(__name__)

# Relative MTOW change below which a repeated pack counts as settled. Basis: two orders of magnitude below
# matcher.MTOW_TOLERANCE (0.03); tunable under spec 6.8.
PACK_LOOP_MTOW_TOL: Final[float] = 1e-4
# Sizings with a fixed pack per matched propulsion pass. Basis: at one parallel string per pass it covers the observed
# moves of up to 3 strings; the actual passes are recorded at the re-baseline.
MAX_PACK_PASSES: Final[int] = 8
# Airfoil-converged sizings one design may run (ruling K2): each matched propulsion pass sizes once without a pack,
# then up to MAX_PACK_PASSES times with one.
SIZING_BUDGET: Final[int] = MAX_PROPULSION_PASSES * (1 + MAX_PACK_PASSES)

E = TypeVar("E")


@dataclass(frozen=True)
class PackSizing(Generic[E]):
    evaluation: E  # the design sized with `pack` fixed
    pack: Battery
    passes: int  # sizings with a fixed pack (the first, pack-free sizing not counted)
    notes: tuple[str, ...]


def _describe(pack: Battery) -> str:
    return f"{pack.name} ({pack.mass_kg:.3f} kg)"


def _is_settled(previous_mtow: float, mtow: float) -> bool:
    return abs(mtow - previous_mtow) < PACK_LOOP_MTOW_TOL * mtow


def _cycle_choice(found: Battery, history: tuple[Battery, ...]) -> tuple[Battery, str]:
    """The heaviest pack of the cycle (from the earlier visit of `found` to now), and the note that records it."""
    start: int = next(i for i, pack in enumerate(history) if pack.name == found.name)
    latest: dict[str, Battery] = {pack.name: pack for pack in (*history[start:], found)}
    heaviest: Battery = max(latest.values(), key=lambda pack: (pack.mass_kg, pack.name))
    note: str = (f"battery packs cycled between {' / '.join(_describe(p) for p in latest.values())}; using the "
                 f"heavier pack {_describe(heaviest)}, which holds the energy at every mass of the cycle")
    logger.warning(note)
    return heaviest, note


def size_with_pack(size_fixed: Callable[[Optional[Battery]], E], pick: Callable[[E], Battery],
                   mtow_of: Callable[[E], float]) -> PackSizing[E]:
    """Size without a pack, then pick the pack and re-size with it fixed until the pick repeats with MTOW settled.
    SizingDivergenceError (naming the packs tried) when no pack settles within MAX_PACK_PASSES sizings."""
    evaluation: E = size_fixed(None)
    previous_mtow: float = mtow_of(evaluation)
    history: tuple[Battery, ...] = ()
    for pass_no in range(1, MAX_PACK_PASSES + 2):
        pack: Battery = pick(evaluation)
        repeats: bool = bool(history) and pack.name == history[-1].name
        if repeats and _is_settled(previous_mtow, mtow_of(evaluation)):
            return PackSizing(evaluation, history[-1], len(history), ())
        if not repeats and any(sized.name == pack.name for sized in history):
            chosen, note = _cycle_choice(pack, history)
            return PackSizing(size_fixed(chosen), chosen, len(history) + 1, (note,))
        if pass_no > MAX_PACK_PASSES:
            break
        logger.info("Pack pass %d: %s", pass_no, _describe(pack))
        previous_mtow = mtow_of(evaluation)
        evaluation = size_fixed(pack)
        history = (*history, pack)
    tried: str = "; ".join(_describe(p) for p in (*history, pack))
    raise SizingDivergenceError(f"the battery pack did not settle in {MAX_PACK_PASSES} passes (packs tried: {tried})")


def pack_output_fields(pack: Optional[Battery], passes: Optional[int],
                       notes: tuple[str, ...]) -> dict[str, object]:
    """The SizingOutput pack fields: the booked pack, its passes and notes (all empty for a design sized without a
    matched pack)."""
    if pack is None or passes is None:
        return {}
    summary: str = (f"battery pack {pack.name} ({pack.mass_kg:.3f} kg, {pack.capacity_wh:.0f} Wh) settled after "
                    f"{passes} pack pass(es); pass budget {MAX_PROPULSION_PASSES} propulsion passes x "
                    f"(1 + {MAX_PACK_PASSES}) = {SIZING_BUDGET} sizings")
    return {"battery_pack_name": pack.name, "battery_cell_name": pack.cell_name, "battery_series": pack.series,
            "battery_parallel": pack.parallel, "pack_passes": passes, "sizing_notes": (summary, *notes)}
