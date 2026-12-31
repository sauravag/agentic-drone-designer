"""Task 13j fix round 4: every refusal of the propulsion passes reaches the user with its own message.

Fix round 3's fall-back (`propulsion_loop._Loop.fall_back`) closes the other buses from the last design that could be
sized. Three refusals inside the passes carry no such design: the pass limit (`_unsettled`), a cycle of one set's
records with no self-consistent member (`_resolve_cycle`) and the heavier set of a cycle of sets that does not size
(`_resolve`). They are re-raised as they are. When every bus refuses, the message names the matched bus's refusal and
lists the other buses' refusals, one line each.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Optional

import pytest

from src.schemas.propulsion import PropulsionMatch
from src.tools.propulsion.match_types import PropulsionMatchError
from src.tools.sizing import propulsion_loop as loop
from src.tools.sizing.bus_closure import BusClosure
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.layouts import layout_spec
from src.tools.sizing.mission_profile import seed_efficiencies
from tests.test_propulsion_loop import _match

FALL_BACK_BUSES: tuple[str, ...] = ("6z", "4x")


@dataclass(frozen=True)
class Sized:
    tag: Optional[str]
    mtow_kg: float


def _run(free: list[PropulsionMatch], size: Callable[[Optional[PropulsionMatch]], Sized]):  # type: ignore[no-untyped-def]
    """The loop with bus closure on: the free passes match `free` in turn; each bus to fall back on has a set."""
    sequence = iter(free)

    def match(context: tuple[Optional[str], Sized]) -> PropulsionMatch:
        bus, _ = context
        return next(sequence) if bus is None else _match(bus, 0.3, int(bus[0]))

    buses = BusClosure(buses=lambda evaluation, series: (), restrict=lambda context, bus: (bus, context[1]),
                       all_buses=lambda evaluation, refused: FALL_BACK_BUSES)
    return loop.size_with_matching(lambda _eff, found: size(found), lambda ev: (None, ev),
                                   seed_efficiencies(layout_spec("pod_boom_tractor"), 0.95), match,
                                   mtow_of=lambda ev: ev.mtow_kg, buses=buses)


def _refusal(free: list[PropulsionMatch], size: Callable[[Optional[PropulsionMatch]], Sized]) -> Exception:
    """What the loop raised (any exception, so a wrong one fails on the assertions, not as an error)."""
    with pytest.raises(Exception) as raised:
        _run(free, size)
    return raised.value


def _tag(found: Optional[PropulsionMatch]) -> Optional[str]:
    return None if found is None else found.cruise_motor


def _with_rpm(record: PropulsionMatch, rpm: float) -> PropulsionMatch:
    point = record.operating_points[0].model_copy(update={"rpm": rpm})
    return record.model_copy(update={"operating_points": (point,)})


def test_the_pass_limit_ends_in_its_own_refusal() -> None:
    """A new set on every pass: no cycle, and the pass limit is reached."""
    free = [_match(f"s{i}", 0.3 + 0.01 * i) for i in range(loop.MAX_PROPULSION_PASSES)]
    refusal = _refusal(free, lambda found: Sized(_tag(found), 3.0))
    assert isinstance(refusal, PropulsionMatchError)
    assert f"did not settle in {loop.MAX_PROPULSION_PASSES} passes" in str(refusal)


def test_a_cycle_of_records_with_no_design_at_its_own_mass_ends_in_its_own_refusal() -> None:
    """One set's records A1 -> A2 -> A1. With real masses one member is always self-consistent (K-10); with no
    comparable mass (NaN) none is, and the cycle is refused."""
    first = _match("A", 0.3)
    refusal = _refusal([first, _with_rpm(first, 5100.0), first], lambda found: Sized(_tag(found), math.nan))
    assert isinstance(refusal, PropulsionMatchError)
    assert "did not settle: its re-matches cycled" in str(refusal)


def test_the_heavier_set_of_a_cycle_that_does_not_size_ends_in_its_own_refusal() -> None:
    """Sets A -> B -> A with no self-consistent member (NaN masses): the heavier set B is sized once more, and
    refuses."""
    seen: list[Optional[PropulsionMatch]] = []

    def size(found: Optional[PropulsionMatch]) -> Sized:
        seen.append(found)
        if _tag(found) == "motor B" and len(seen) > 3:
            raise SizingDivergenceError("no stock spar works for the heavier set")
        return Sized(_tag(found), math.nan)

    refusal = _refusal([_match("A", 0.3), _match("B", 0.5, 6), _match("A", 0.3)], size)
    assert isinstance(refusal, SizingDivergenceError)
    assert "no stock spar works for the heavier set" in str(refusal)


def test_when_every_bus_refuses_the_message_lists_each_bus_refusal() -> None:
    def size(found: Optional[PropulsionMatch]) -> Sized:
        if found is not None:
            raise SizingDivergenceError(f"no stock spar works for {found.cruise_motor}")
        return Sized(None, 2.4)

    refusal = _refusal([_match("A", 0.3, 6)], size)
    assert isinstance(refusal, SizingDivergenceError)
    first, *others = str(refusal).splitlines()
    assert "no stock spar works for motor A" in first
    for bus in FALL_BACK_BUSES:
        assert sum(f"no stock spar works for motor {bus}" in line for line in others) == 1
