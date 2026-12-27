"""The closure's pin of a pack that its passes took turns between (pod and boom plan Task 13e, part 2): which pack, and
what still takes turns under it. Moved out of `as_built.closure` to keep that module under its line limit."""

import logging
from typing import Final, Optional, Sequence

from src.tools.as_built.closed_design import ClosureState, describe_states
from src.schemas.components import Battery
from src.schemas.pack_draw import PackDraw
from src.schemas.state import SizingOutput
from src.tools.database.pack_rules import rated_wh_needed
from src.tools.database.packs import PackPin
from src.tools.database.seed_data import catalog_rows
from src.tools.sizing.pod_record import sized_pod
from src.units import WH_TO_J

logger = logging.getLogger(__name__)
HOLD_EPS: Final[float] = 1e-9  # a pack built for exactly this draw holds it (float noise)


def _holds(pack: Battery, draw: PackDraw) -> bool:
    """The pack delivers the draw's energy under load with its reserve (`pack_rules.rated_wh_needed`) and carries its
    highest power on its rated C-rate."""
    cell = next(c for c in catalog_rows("cells") if c.name == pack.cell_name)
    if pack.max_c_rate * pack.capacity_wh < draw.highest_power_w * (1.0 - HOLD_EPS):
        return False
    return rated_wh_needed(cell, pack.capacity_wh, draw) <= pack.capacity_wh * (1.0 + HOLD_EPS)


def _pick(packs: Sequence[Battery], draw: PackDraw) -> tuple[Battery, bool]:
    """The lightest pack that holds the draw (then by name), and True; when none holds it, the one with the most
    energy, and False (the pin then gains strings, `packs.held_pack`)."""
    holding = [pack for pack in packs if _holds(pack, draw)]
    if holding:
        return min(holding, key=lambda b: (b.mass_kg, b.name)), True
    return max(packs, key=lambda b: (b.capacity_wh, b.mass_kg, b.name)), False


def _draw_of(sizing: SizingOutput) -> PackDraw:
    """The draw a pass's pack was built for (a record without one: its energy at its peak, as
    `ComponentNeeds.pack_draw`)."""
    if sizing.battery_draw is not None:
        return sizing.battery_draw
    return PackDraw.single(sizing.battery_peak_power_w, sizing.battery_energy_j, 0.0)


def _pack_pin(cycle: Sequence[ClosureState]) -> Optional[tuple[ClosureState, PackPin, str]]:
    """A cycle whose passes took turns between packs (another cell, series count or strings): the lightest of its packs
    that holds the energy and peak power the cycle's heaviest pass needs is pinned whole (the user's rule: the lighter
    pack; it holds them at every mass of the cycle). Returns its pass (one with a ready kit, else with a kit, where that
    pack has one), the pin and the note; None when the pack never changed."""
    packs: dict[str, Battery] = {s.bom.battery.name: s.bom.battery for s in cycle if s.bom.battery is not None}
    if len(packs) < 2 or not (_is_flat(cycle) or _is_pack_only(cycle, packs)):
        return None
    heaviest = max(cycle, key=lambda s: s.sizing.mtow_kg).sizing
    draw = _draw_of(heaviest)
    energy_j, peak_w = draw.delivered_j, draw.highest_power_w
    pack, holds = _pick(list(packs.values()), draw)
    heavy = min((s for s in cycle if s.bom.battery is not None and s.bom.battery.name == pack.name),
                key=lambda s: (s.next_built is None, s.refusal is not None))
    names = " / ".join(sorted(packs))
    why = (f"the lightest that holds the {energy_j / WH_TO_J:.0f} Wh and {peak_w:.0f} W the cycle's heaviest pass "
           f"({heaviest.mtow_kg:.3f} kg) needs" if holds else
           f"none holds the {energy_j / WH_TO_J:.0f} Wh and {peak_w:.0f} W the cycle's heaviest pass needs, so the one "
           "with the most energy, which gains strings where it must")
    note = (f"battery packs took turns between closure passes ({names}); pinned {pack.name} ({pack.capacity_wh:.0f} "
            f"Wh, {pack.mass_kg:.3f} kg), {why}: its cell, series count and strings; sized on it")
    return heavy, (pack.cell_name, pack.series, pack.parallel), note


def raised_pin(pin: Optional[PackPin], state: ClosureState) -> Optional[PackPin]:
    """The pin raised to the strings a pinned pass of a flat closure needed (`packs.held_pack` adds them where the pin's
    no longer hold the energy or peak power), so the pack only gains strings and never takes turns back down (Task 13e
    fix round 2: g1_vtail at root 1.06 went 6S5P / 6S6P under its pin). None when nothing is raised."""
    pack = state.bom.battery
    if pin is None or pack is None or not _is_flat([state]):
        return None
    cell, series, parallel = pin
    is_more = pack.cell_name == cell and pack.series == series and pack.parallel > parallel
    return (cell, series, pack.parallel) if is_more else None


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


def _is_pack_only(cycle: Sequence[ClosureState], packs: dict[str, Battery]) -> bool:
    """Task 13a's trigger for a round closure, kept until the re-baseline (Task 17; what it pins is the whole pack, as
    for a flat closure): a kit-only cycle of packs at one series
    count whose kits are ready or not alike."""
    return (all(s.next_built is not None for s in cycle) and len({p.series for p in packs.values()}) == 1
            and len({s.refusal is None for s in cycle}) == 1)
