"""Which buses a settled design is closed on again (Task 13j fix round 2).

The matcher picks a bus (a series count and a voltage class) on its own estimate of the pack; sizing then books the
lightest real pack of that bus for the design's own draw. Where those disagree at a whole-string step, the design can
settle (or cycle) on a bus whose real pack is heavier than another bus's: with the eight cells of fix round 1, g1
settled at 4.049 kg on 4S where 6S closes at 3.972 kg, and g1_hand at 4.652 kg on the LG MJ1's voltage class where
the 3.6 V class closes at 4.602 kg (the MJ1 is left out since fix round 2). So, once the propulsion passes settle or
cycle, every bus that could carry a lighter real pack is closed to its own take-off mass (`propulsion_loop._Loop`),
and the lightest take-off mass wins.

"Could": its lightest real pack for the design's final draw is lighter than the lightest real pack of the booked bus.
Buses are closed one at a time, the lightest pack first, and a lighter design (a smaller draw) is looked at anew, so a
bus whose pack serves only the smaller draw of a lighter design is reached from that design. The buses looked at are
those of the matched cell's chemistry at the series counts the battery rule offers (a flat pod's
`MatchContext.offered_series`), else (a round pod or a hybrid, which the rule does not limit) the set's own count, and
a cycle's counts.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final, Optional

from src.schemas.pack_draw import PackDraw
from src.schemas.propulsion import PropulsionMatch
from src.tools.database.packs import PackLimitError, class_cells, lightest_pack
from src.tools.propulsion.match_types import MatchContext
from src.tools.propulsion.matching import buses_of, on_bus

PACK_MASS_TOL_KG: Final[float] = 1e-9  # a pack this little lighter is the same pack (float noise)
Bus = tuple[int, str]  # (series count, a cell of the voltage class)


@dataclass(frozen=True)
class BusClosure:
    """`buses(evaluation, series)`: the buses to close a settled design on (`series`: a cycle's series counts, None
    when the passes settled); `restrict(context, bus)`: a matching context limited to one bus."""
    buses: Callable[[Any, Optional[frozenset[int]]], tuple[Any, ...]]
    restrict: Callable[[Any, Any], Any]


def _chemistry(context: MatchContext, bus: Bus) -> str:
    return next(c.chemistry for c in class_cells(bus[1], context.assumptions) if c.name == bus[1])


def _real_pack_kg(context: MatchContext, bus: Bus, draw: PackDraw) -> Optional[float]:
    """The lightest real pack of the bus's offered cells for the draw; None when every one breaks the part limit."""
    count, cell = bus
    try:
        return lightest_pack(class_cells(cell, context.assumptions), count, draw, context.assumptions)[1].mass_kg
    except PackLimitError:
        return None


def _scope(context: MatchContext, match: PropulsionMatch, series: Optional[frozenset[int]]) -> frozenset[int]:
    """The series counts looked at (module docstring)."""
    rule: frozenset[int] = frozenset(context.offered_series or ())
    return rule | {match.series} | (series or frozenset())


def lighter_buses(context: MatchContext, storage: tuple[Optional[PackDraw], Optional[PropulsionMatch], float],
                  series: Optional[frozenset[int]]) -> tuple[Bus, ...]:
    """The buses of the counts looked at (`_scope`) that could carry a lighter real pack than the matched set's own bus
    (module docstring), the own bus left out, the lightest pack first. `storage`: (final draw, matched set, take-off
    mass)."""
    draw, match, _ = storage
    if draw is None or match is None:
        return ()
    own: Optional[float] = _real_pack_kg(context, (match.series, match.cell_name), draw)
    if own is None:
        return ()
    lighter: list[Bus] = []
    own_class: tuple[str, ...] = tuple(c.name for c in class_cells(match.cell_name, context.assumptions))
    chemistry: str = next(c.chemistry for c in class_cells(match.cell_name, context.assumptions)
                          if c.name == match.cell_name)
    for bus in buses_of(context, _scope(context, match, series)):
        if (bus[0] == match.series and bus[1] in own_class) or _chemistry(context, bus) != chemistry:
            continue
        mass = _real_pack_kg(context, bus, draw)
        if mass is not None and mass < own - PACK_MASS_TOL_KG:
            lighter.append((mass, bus))
    return tuple(bus for _, bus in sorted(lighter))


def matcher_buses(context_for: Callable[[Any], MatchContext],
                  storage_of: Callable[[Any], tuple[Optional[PackDraw], Optional[PropulsionMatch], float]]
                  ) -> BusClosure:
    """The closure sizing uses: an evaluation's matching context, and its (final draw, matched set, take-off mass)."""
    return BusClosure(lambda ev, series: lighter_buses(context_for(ev), storage_of(ev), series), on_bus)
