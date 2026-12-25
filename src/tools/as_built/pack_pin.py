"""The closure's pin of a pack that its passes took turns between (pod and boom plan Task 13e, part 2): which pack, and
what still takes turns under it. Moved out of `as_built.closure` to keep that module under its line limit."""

import logging
from typing import Optional, Sequence

from src.tools.as_built.closed_design import ClosureState, describe_states
from src.tools.database.packs import PackPin
from src.tools.sizing.pod_record import sized_pod

logger = logging.getLogger(__name__)


def _pack_pin(cycle: Sequence[ClosureState]) -> Optional[tuple[ClosureState, PackPin, str]]:
    """A cycle whose passes took turns between packs (another cell, series count or strings): the pack that holds the
    most energy (then the heavier) is pinned whole, as the pack loop inside one sizing keeps the heavier pack
    (`pack_loop._cycle_choice`): it holds the energy at every mass of the cycle. Returns its pass (one with a ready kit,
    else with a kit, where that pack has one), the pin and the note; None when the pack never changed."""
    packs = {s.bom.battery.name: s.bom.battery for s in cycle if s.bom.battery is not None}
    if len(packs) < 2 or not (_is_flat(cycle) or _is_pack_only(cycle, packs)):
        return None
    pack = max(packs.values(), key=lambda b: (b.capacity_wh, b.mass_kg, b.name))
    heavy = min((s for s in cycle if s.bom.battery is not None and s.bom.battery.name == pack.name),
                key=lambda s: (s.next_built is None, s.refusal is not None))
    names = " / ".join(sorted(packs))
    note = (f"battery packs took turns between closure passes ({names}); pinned the pack that holds the most energy, "
            f"{pack.name} ({pack.capacity_wh:.0f} Wh, {pack.mass_kg:.3f} kg), which holds it at every mass of the "
            "cycle: its cell, series count and strings, a string more only where it no longer holds; sized on it")
    return heavy, (pack.cell_name, pack.series, pack.parallel), note


def _alternates(cycle: Sequence[ClosureState]) -> str:
    """What still takes turns in a cycle under a pinned pack, in words."""
    built = [s.next_built for s in cycle if s.next_built is not None]
    found = [("kit yes/no", len({s.next_built is None for s in cycle}) > 1),
             ("kit ready or not", len({s.refusal is None for s in cycle if s.next_built is not None}) > 1),
             ("the strings", len({s.sizing.battery_pack_name for s in cycle}) > 1),
             ("the tail boom's tube", len({b.tail_boom_tube_m for b in built}) > 1),
             ("the pod", len({tuple(round(x, 4) for x in (b.pod.width_m, b.pod.height_m, b.pod.length_m))
                              for b in built}) > 1)]
    return ", ".join(what for what, differs in found if differs) or "the mass"


def _pinned_note(pin: PackPin, cycle: Sequence[ClosureState]) -> str:
    cell, series, parallel = pin
    return (f"the pinned pack {cell} {series}S{parallel}P did not settle the closure: under it the passes still take "
            f"turns in {_alternates(cycle)} ({describe_states(cycle)})")


def _is_flat(cycle: Sequence[ClosureState]) -> bool:
    """A flat-pod closure: the whole-pack pin is the user's battery rule's (Task 13e), flat designs now."""
    return not sized_pod(cycle[0].sizing).is_round


def _is_pack_only(cycle: Sequence[ClosureState], packs: dict[str, object]) -> bool:
    """Task 13a's pin for a round closure, kept until the re-baseline (Task 17): a kit-only cycle of packs at one series
    count whose kits are ready or not alike."""
    return (all(s.next_built is not None for s in cycle) and len({getattr(p, "series") for p in packs.values()}) == 1
            and len({s.refusal is None for s in cycle}) == 1)
