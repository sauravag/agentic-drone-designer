"""Which buses a settled design is closed on again (Task 13j fix round 2).

The matcher picks a bus (a series count and a voltage class) on its own estimate: hardware plus a continuous pack
price. Sizing then books the lightest real pack of that bus for the design's own draw, rounded to whole strings. Where
the two disagree, the design can settle (or cycle) on a bus that does not give the lightest aircraft: with the eight
cells of fix round 1, g1 settled at 4.049 kg on 4S where 6S closes at 3.972 kg, and g1_hand at 4.652 kg on the LG
MJ1's voltage class where the 3.6 V class closes at 4.602 kg (the MJ1 is left out since fix round 2). So, once the
propulsion passes settle or cycle, other buses are closed to their own take-off mass (`propulsion_loop._Loop`), and
the lightest take-off mass wins. The buses closed:
- the matched cell's voltage class at each other series count looked at (the series choice is checked on take-off
  mass: g1_epp_hand's continuous price prefers 2S, 2.477 kg, where 4S closes at 2.394 kg), once each;
- any voltage class of the matched cell's chemistry, at a series count looked at, whose lightest real pack for the
  design's final draw is lighter than the booked bus's. These are looked at again from every lighter design (a
  smaller draw), so a pack that serves only a lighter design's draw is reached from that design.
The series counts looked at: those the battery rule offers (a flat pod's `MatchContext.offered_series`; for a round
pod, which the rule does not limit, the counts it would offer at the design's take-off mass,
`series_offer.offered_series`), the set's own count and a cycle's counts. A hybrid: its own and its cycle's counts (the
rule offers it every count, ruling R1).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final, Optional

from src.schemas.pack_draw import PackDraw
from src.schemas.propulsion import PropulsionMatch
from src.tools.database.packs import PackLimitError, class_cells, lightest_pack
from src.tools.propulsion.match_types import MatchContext
from src.tools.propulsion.matching import buses_of, on_bus
from src.tools.propulsion.series_offer import offered_series

PACK_MASS_TOL_KG: Final[float] = 1e-9  # a pack this little lighter is the same pack (float noise)
Bus = tuple[int, str]  # (series count, a cell of the voltage class)
Candidate = tuple[Bus, bool]  # a bus, and whether it is closed once only (another series count of the own class)


@dataclass(frozen=True)
class BusClosure:
    """`buses(evaluation, series)`: the buses to close a settled design on, best first, each with whether it is closed
    once only (`series`: a cycle's series counts, None when the passes settled); `restrict(context, bus)`: a matching
    context limited to one bus; `all_buses(evaluation, refused)`: every bus to fall back on when the matched set
    `refused` cannot be sized from `evaluation` (fix round 3), lightest real pack first, the refused bus left out."""
    buses: Callable[[Any, Optional[frozenset[int]]], tuple[Any, ...]]
    restrict: Callable[[Any, Any], Any]
    all_buses: Callable[[Any, Optional[Any]], tuple[Any, ...]] = lambda evaluation, refused: ()


def _chemistry(context: MatchContext, bus: Bus) -> str:
    return next(c.chemistry for c in class_cells(bus[1], context.assumptions) if c.name == bus[1])


def _real_pack_kg(context: MatchContext, bus: Bus, draw: PackDraw) -> Optional[float]:
    """The lightest real pack of the bus's offered cells for the draw; None when every one breaks the part limit."""
    count, cell = bus
    try:
        return lightest_pack(class_cells(cell, context.assumptions), count, draw, context.assumptions)[1].mass_kg
    except PackLimitError:
        return None


def _scope(context: MatchContext, match: PropulsionMatch, mtow_kg: float,
           series: Optional[frozenset[int]]) -> frozenset[int]:
    """The series counts looked at (module docstring)."""
    if context.offered_series is not None:
        rule: frozenset[int] = frozenset(context.offered_series)
    else:
        rule = frozenset() if context.is_hybrid else frozenset(offered_series(mtow_kg))
    return rule | {match.series} | (series or frozenset())


def lighter_buses(context: MatchContext, storage: tuple[Optional[PackDraw], Optional[PropulsionMatch], float],
                  series: Optional[frozenset[int]]) -> tuple[Candidate, ...]:
    """The buses to close the design on (module docstring), the own bus left out, the lightest real pack first.
    `storage`: (final draw, matched set, take-off mass)."""
    draw, match, mtow_kg = storage
    if draw is None or match is None:
        return ()
    own: Optional[float] = _real_pack_kg(context, (match.series, match.cell_name), draw)
    if own is None:
        return ()
    own_class: tuple[str, ...] = tuple(c.name for c in class_cells(match.cell_name, context.assumptions))
    chemistry: str = _chemistry(context, (match.series, match.cell_name))
    found: list[tuple[float, Bus, bool]] = []
    for bus in buses_of(context, _scope(context, match, mtow_kg, series)):
        if _chemistry(context, bus) != chemistry or (bus[0] == match.series and bus[1] in own_class):
            continue
        mass = _real_pack_kg(context, bus, draw)
        if mass is None:
            continue
        if bus[1] in own_class:
            found.append((mass, bus, True))
        elif mass < own - PACK_MASS_TOL_KG:
            found.append((mass, bus, False))
    return tuple((bus, once) for _, bus, once in sorted(found))


def fallback_buses(context: MatchContext, storage: tuple[Optional[PackDraw], Optional[PropulsionMatch], float],
                   refused: Optional[PropulsionMatch]) -> tuple[Bus, ...]:
    """Fix round 3: every bus of the counts looked at (`_scope` on the refused set; on the evaluation's own set when
    none is named), of the matched chemistry, but the refused one, lightest real pack for the evaluation's draw
    first (a bus whose pack breaks the part limit last)."""
    draw, match, mtow_kg = storage
    named = refused if refused is not None else match
    if draw is None or named is None:
        return ()
    chemistry: str = _chemistry(context, (named.series, named.cell_name))
    refused_class: tuple[str, ...] = tuple(c.name for c in class_cells(named.cell_name, context.assumptions))
    found: list[tuple[float, Bus]] = []
    for bus in buses_of(context, _scope(context, named, mtow_kg, None)):
        if _chemistry(context, bus) != chemistry or (bus[0] == named.series and bus[1] in refused_class):
            continue
        mass = _real_pack_kg(context, bus, draw)
        found.append((float("inf") if mass is None else mass, bus))
    return tuple(bus for _, bus in sorted(found))


def matcher_buses(context_for: Callable[[Any], MatchContext],
                  storage_of: Callable[[Any], tuple[Optional[PackDraw], Optional[PropulsionMatch], float]]
                  ) -> BusClosure:
    """The closure sizing uses: an evaluation's matching context, and its (final draw, matched set, take-off mass)."""
    return BusClosure(lambda ev, series: lighter_buses(context_for(ev), storage_of(ev), series), on_bus,
                      lambda ev, refused: fallback_buses(context_for(ev), storage_of(ev), refused))
