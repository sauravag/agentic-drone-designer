"""The pack loop inside each matched propulsion pass (kit-fix spec 5.1, rulings K2, K3 and K-6).

Sizing books the rounded pack instead of its continuous battery estimate: after a sizing, `pick` chooses the lightest
whole-string pack at the energy and peak power that sizing needs, and the design is re-sized with that pack's mass
fixed. Sizing is assumed deterministic (the same pack gives the same evaluation), so the loop stops as soon as the
pick repeats the pack the evaluation was sized with: that evaluation is the fixed point (ruling K-6). Each matched
pass starts pack-free, so the result never depends on an earlier pass (ruling K-9). A cycle
between packs (A -> B -> A) takes the heaviest pack of the cycle (the `propulsion_loop._cycle_choice` pattern), reuses
its evaluation, and re-picks at that evaluation's MTOW: a pick heavier than the chosen pack is a readable failure. The
payload is booked once before sizing starts (ruling K1), so within one loop the state is the pack.

A design near a whole-string step can have two fixed points: g1 on the Samsung 50E bus (Task 13r) is one at 6S4P
(4.556 kg) and one at 6S3P (3.917 kg), and the pack-free start reaches the heavier. So from a fixed point the loop
tries one string fewer (`fewer`): when the pick repeats that pack it is a fixed point too, and the lighter one is kept,
down to the first that does not hold.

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

# Sizings with a fixed pack per matched propulsion pass. Basis: raised from 8 under spec 6.8 (tuned for closure, like
# MAX_PROPULSION_PASSES): the power-limited VTOL of test_sizing's C-rate case needs 10 passes on its first matched pass
# (an intermediate 46-49 kg design climbs about one string per pass at 3C); the references need 1-3. The actual passes
# are recorded at the re-baseline.
MAX_PACK_PASSES: Final[int] = 12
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


def _no_fewer(_pack: Battery) -> Optional[Battery]:
    return None


def _lighter_fixed_point(found: PackSizing[E], size_fixed: Callable[[Optional[Battery]], E],
                         pick: Callable[[E], Battery], mtow_of: Callable[[E], float],
                         fewer: Callable[[Battery], Optional[Battery]]) -> PackSizing[E]:
    """From a fixed point, each pack one string down that the pick repeats at its own sizing (module docstring). When
    the pick at a trial's sizing is another pack lighter than the one found (another cell of the class at the same
    series: review minor of Task 13r), the ordinary loop runs on from that sizing, and its result is kept when it
    settles on a lighter pack; the search goes on from there. Every step keeps a strictly lighter pack, so it ends."""
    while (trial := fewer(found.pack)) is not None:
        evaluation: E = size_fixed(trial)
        picked: Battery = pick(evaluation)
        if picked.name == trial.name:
            logger.info("Pack %s is a lighter fixed point than %s", _describe(trial), _describe(found.pack))
            found = PackSizing(evaluation, trial, found.passes + 1, found.notes)
            continue
        if picked.mass_kg >= found.pack.mass_kg:
            break
        try:
            other, _ = _settled(evaluation, (trial,), {trial.name: evaluation}, size_fixed, pick, mtow_of)
        except SizingDivergenceError:
            break
        if other.pack.mass_kg >= found.pack.mass_kg:
            break
        logger.info("Pack %s, picked at the sizing one string down, settles lighter than %s", _describe(other.pack),
                    _describe(found.pack))
        found = PackSizing(other.evaluation, other.pack, found.passes + other.passes, (*found.notes, *other.notes))
    return found


def _settled(evaluation: E, history: tuple[Battery, ...], evaluations: dict[str, E],
             size_fixed: Callable[[Optional[Battery]], E], pick: Callable[[E], Battery],
             mtow_of: Callable[[E], float]) -> tuple[PackSizing[E], bool]:
    """The ordinary loop from `evaluation` (sized with history[-1], or pack-free with no history): the pack it settles
    on, and whether that is a fixed point (False: a cycle's heaviest pack). SizingDivergenceError (naming the packs
    tried) when no pack settles within MAX_PACK_PASSES sizings with a pack."""
    for _ in range(MAX_PACK_PASSES + 1):
        pack: Battery = pick(evaluation)
        if history and pack.name == history[-1].name:
            return PackSizing(evaluation, history[-1], len(history), ()), True
        if pack.name in evaluations:
            chosen, chosen_evaluation, note = _cycle_choice(pack, history, evaluations, pick)
            return PackSizing(chosen_evaluation, chosen, len(history), (note,)), False
        if len(history) == MAX_PACK_PASSES:
            break
        logger.info("Pack pass %d: %s (picked at %.3f kg)", len(history) + 1, _describe(pack), mtow_of(evaluation))
        evaluation = size_fixed(pack)
        history = (*history, pack)
        evaluations = {**evaluations, pack.name: evaluation}
    tried: str = "; ".join(_describe(p) for p in (*history, pack))
    raise SizingDivergenceError(f"the battery pack did not settle in {MAX_PACK_PASSES} passes (packs tried: {tried})")


def size_with_pack(size_fixed: Callable[[Optional[Battery]], E], pick: Callable[[E], Battery],
                   mtow_of: Callable[[E], float],
                   fewer: Callable[[Battery], Optional[Battery]] = _no_fewer) -> PackSizing[E]:
    """Size with the continuous battery estimate, then pick the pack and re-size with it fixed until the pick repeats
    the pack the evaluation was sized with; then the lighter fixed points one string down (`fewer`: the pack with one
    string fewer, None at the last; module docstring). SizingDivergenceError (naming the packs tried) when no pack
    settles within MAX_PACK_PASSES sizings with a pack. `mtow_of` names each pass in the log."""
    found, is_fixed_point = _settled(size_fixed(None), (), {}, size_fixed, pick, mtow_of)
    return _lighter_fixed_point(found, size_fixed, pick, mtow_of, fewer) if is_fixed_point else found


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
        f"booked cell {pack.cell_name} differs from the matched cell {matched_cell} (same voltage class and series: "
        f"the matched bus voltages, sag check, currents and ratings are unchanged)",)
    return {"battery_pack_name": pack.name, "battery_cell_name": pack.cell_name, "battery_series": pack.series,
            "battery_parallel": pack.parallel, "pack_passes": passes, "sizing_notes": (summary, *cell_note, *notes)}


def with_solver_notes(fields: dict[str, object], notes: tuple[str, ...]) -> dict[str, object]:
    """The pack's record fields (`pack_output_fields`) with the mass root find's notes added to the sizing notes."""
    if not notes:
        return fields
    kept = fields.get("sizing_notes", ())
    return {**fields, "sizing_notes": (*(kept if isinstance(kept, tuple) else ()), *notes)}
