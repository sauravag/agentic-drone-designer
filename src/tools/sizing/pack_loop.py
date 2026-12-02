"""The pack loop inside each matched propulsion pass (kit-fix spec 5.1, rulings K2, K3 and K-6).

Sizing books the rounded pack instead of its continuous battery estimate: after a sizing, `pick` chooses the lightest
whole-string pack at the energy and peak power that sizing needs, and the design is re-sized with that pack's mass
fixed. Sizing is deterministic, so the loop stops as soon as the pick repeats the pack the evaluation was sized with:
that evaluation is the fixed point (ruling K-6; the MTOW settle is kept as an assertion, PACK_LOOP_MTOW_TOL). A cycle
between packs (A -> B -> A) takes the heaviest pack of the cycle (the `propulsion_loop._cycle_choice` pattern), reuses
its evaluation, and re-picks at that evaluation's MTOW: a pick heavier than the chosen pack is a readable failure. The
payload is booked once before sizing starts (ruling K1), so within one loop the state is the pack.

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

# Relative MTOW tolerance of the settle assertion on the evaluation the loop stops on (ruling K-6: the stop itself is
# the repeated pack). Basis: two orders of magnitude below matcher.MTOW_TOLERANCE (0.03); tunable under spec 6.8.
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


def _assert_settled(recorded_mtow: float, mtow: float, pack: Battery) -> None:
    """The evaluation the loop stops on is the one sized with the repeated pack: its MTOW must still be the MTOW
    recorded when it was sized (guards the reuse of stored evaluations, which relies on deterministic sizing)."""
    if abs(mtow - recorded_mtow) >= PACK_LOOP_MTOW_TOL * mtow:
        raise SizingDivergenceError(f"internal: the evaluation sized with {pack.name} moved from {recorded_mtow:.4f} "
                                    f"to {mtow:.4f} kg without a re-size")


def _cycle_members(found: Battery, history: tuple[Battery, ...]) -> dict[str, Battery]:
    start: int = next(i for i, pack in enumerate(history) if pack.name == found.name)
    return {pack.name: pack for pack in (*history[start:], found)}


def _cycle_choice(found: Battery, history: tuple[Battery, ...], evaluations: dict[str, E],
                  pick: Callable[[E], Battery]) -> tuple[Battery, E, str]:
    """The heaviest pack of the cycle, its stored evaluation, and the note that records it. The pack is re-picked at
    that evaluation's MTOW; needing a heavier pack there is a SizingDivergenceError."""
    members: dict[str, Battery] = _cycle_members(found, history)
    heaviest: Battery = max(members.values(), key=lambda pack: (pack.mass_kg, pack.name))
    evaluation: E = evaluations[heaviest.name]
    repick: Battery = pick(evaluation)
    cycle: str = " / ".join(_describe(p) for p in members.values())
    if repick.mass_kg > heaviest.mass_kg:
        raise SizingDivergenceError(f"battery packs cycled between {cycle}, and at the heaviest pack's MTOW the sized "
                                    f"energy needs a heavier pack still ({_describe(repick)})")
    note: str = (f"battery packs cycled between {cycle}; using the heavier pack {_describe(heaviest)}, which holds "
                 f"the energy at every mass of the cycle")
    logger.warning(note)
    return heaviest, evaluation, note


def size_with_pack(size_fixed: Callable[[Optional[Battery]], E], pick: Callable[[E], Battery],
                   mtow_of: Callable[[E], float], start: Optional[Battery] = None) -> PackSizing[E]:
    """Size with `start` (None: the continuous estimate; a pack: a warm start), then pick the pack and re-size with it
    fixed until the pick repeats the pack the evaluation was sized with. SizingDivergenceError (naming the packs
    tried) when no pack settles within MAX_PACK_PASSES sizings with a pack."""
    evaluation: E = size_fixed(start)
    history: tuple[Battery, ...] = () if start is None else (start,)
    evaluations: dict[str, E] = {} if start is None else {start.name: evaluation}
    recorded: dict[str, float] = {name: mtow_of(ev) for name, ev in evaluations.items()}
    for _ in range(MAX_PACK_PASSES + 1):
        pack: Battery = pick(evaluation)
        if history and pack.name == history[-1].name:
            _assert_settled(recorded[pack.name], mtow_of(evaluation), pack)
            return PackSizing(evaluation, history[-1], len(history), ())
        if pack.name in evaluations:
            chosen, chosen_evaluation, note = _cycle_choice(pack, history, evaluations, pick)
            return PackSizing(chosen_evaluation, chosen, len(history), (note,))
        if len(history) == MAX_PACK_PASSES:
            break
        logger.info("Pack pass %d: %s", len(history) + 1, _describe(pack))
        evaluation = size_fixed(pack)
        history = (*history, pack)
        evaluations = {**evaluations, pack.name: evaluation}
        recorded = {**recorded, pack.name: mtow_of(evaluation)}
    tried: str = "; ".join(_describe(p) for p in (*history, pack))
    raise SizingDivergenceError(f"the battery pack did not settle in {MAX_PACK_PASSES} passes (packs tried: {tried})")


def pack_output_fields(pack: Optional[Battery], passes: Optional[int], notes: tuple[str, ...],
                       matched_cell: Optional[str] = None) -> dict[str, object]:
    """The SizingOutput pack fields: the booked pack, its passes and notes (all empty for a design sized without a
    matched pack)."""
    if pack is None or passes is None:
        return {}
    summary: str = (f"battery pack {pack.name} ({pack.mass_kg:.3f} kg, {pack.capacity_wh:.0f} Wh) settled after "
                    f"{passes} pack pass(es); pass budget {MAX_PROPULSION_PASSES} propulsion passes x "
                    f"(1 + {MAX_PACK_PASSES}) = {SIZING_BUDGET} sizings")
    cell_note: tuple[str, ...] = () if matched_cell is None or pack.cell_name == matched_cell else (
        f"booked cell {pack.cell_name} differs from the matched cell {matched_cell}, whose data set the propulsion "
        f"operating points (approximate for the booked pack)",)
    return {"battery_pack_name": pack.name, "battery_cell_name": pack.cell_name, "battery_series": pack.series,
            "battery_parallel": pack.parallel, "pack_passes": passes, "sizing_notes": (summary, *cell_note, *notes)}
