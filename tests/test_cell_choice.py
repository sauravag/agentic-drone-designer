"""Task 13j fix round 2: adding a cell to the catalogue never makes a design heavier.

With the eight cells entered in fix round 1 (item 6), g1's propulsion passes cycled between a 6S and a 4S set and the
cycle rule kept a 4S design with an oversized pack (4.049 kg) where the catalogue without those cells closed at
3.972 kg. The matcher now prices a voltage class without string rounding (smooth in the draw), and a cycle of sets is
settled by closing each bus of the cycle's series counts to its own fixed point, the lightest take-off mass winning.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.pack_draw import PackDraw
from src.schemas.state import SizingOutput
from src.tools.database import seed_data
from src.tools.database.packs import PackLimitError, class_cells, lightest_pack, offered_cells
from src.tools.propulsion import matching
from src.tools.propulsion.match_types import FlightPoint, MatchContext
from src.tools.propulsion.series_offer import offered_series
from src.tools.sizing.mission_solver import MTOW_REL_TOL, size_aircraft
from src.units import WH_TO_J
from tests.reference_designs import CASES

# Fix round 1, item 6: the cells entered at other nominal voltages (the "round-1-before-item-6" list is the rest).
ITEM_6_CELLS: frozenset[str] = frozenset({
    "Amprius SA110", "Amprius SA112", "Amprius SA117", "LG INR18650 MJ1", "LG INR21700M58T", "EVE INR21700/50E",
    "Samsung INR21700-50E", "Ampace 21700A (JP40)"})
# Fix round 3: g1_epp_hand and g2 added (the eight sizings take about 32 s). The lightest-pack check stays on g1 and
# g1_hand: on g1_epp_hand the Samsung 50E 4S2P pack is lighter for the final draw (0.612 against 0.625 kg), but its
# bus closes at 3.038 kg against 2.422 kg (it holds the draw only below a whole-string step): the take-off mass decides.
CASES_CHECKED: tuple[str, ...] = ("g1", "g1_hand", "g1_epp_hand", "g2")
PACK_CASES: tuple[str, ...] = ("g1", "g1_hand")
# The solver's tolerance on the take-off mass (the fixed point closes within MTOW_REL_TOL; a record re-matched within
# OPERATING_POINT_REL_TOL moves the mass by about 1.6e-9 of itself, so ten times the fixed point's tolerance).
MASS_REL_TOL: float = 10.0 * MTOW_REL_TOL
# The largest step the matcher's price per joule may take between two draws 0.25 % apart (a rounding step to the next
# whole string is 15-35 % at these pack sizes; the delivered fraction moves the smooth price by far less).
MAX_PRICE_STEP: float = 0.01


@contextmanager
def _catalogue_without(names: frozenset[str]) -> Iterator[None]:
    real = seed_data.build_catalog
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(seed_data, "build_catalog",
                      lambda: {**real(), "cells": [c for c in real()["cells"] if c.name not in names]})
        seed_data._cached_catalog.cache_clear()
        try:
            yield
        finally:
            seed_data._cached_catalog.cache_clear()
    seed_data._cached_catalog.cache_clear()


@pytest.fixture(scope="module")
def sized() -> dict[tuple[str, bool], SizingOutput]:
    """(case, with the item-6 cells) -> the plain sizing on the default assumptions."""
    results: dict[tuple[str, bool], SizingOutput] = {}
    for case in CASES_CHECKED:
        results[(case, True)] = size_aircraft(CASES[case])
        with _catalogue_without(ITEM_6_CELLS):
            results[(case, False)] = size_aircraft(CASES[case])
    return results


@pytest.mark.parametrize("case", CASES_CHECKED)
def test_adding_cells_never_makes_the_design_heavier(sized: dict[tuple[str, bool], SizingOutput], case: str) -> None:
    full, filtered = sized[(case, True)].mtow_kg, sized[(case, False)].mtow_kg
    assert full <= filtered * (1.0 + MASS_REL_TOL), f"{case}: {full:.4f} kg with the cells, {filtered:.4f} without"


def _lightest_real_pack_kg(sizing: SizingOutput) -> tuple[float, str]:
    """The lightest real pack over the offered cells of the sizing's chemistry, at every series count the battery
    rule offers its take-off mass, for its final draw."""
    rows = seed_data.catalog_rows("cells")
    chemistry = next(r for r in rows if r.name == sizing.battery_cell_name).chemistry
    cells = [c for c in offered_cells(DEFAULT_ASSUMPTIONS) if c.chemistry == chemistry]
    best: tuple[float, str] = (float("inf"), "")
    for series in offered_series(sizing.mtow_kg):
        for cell in cells:
            try:
                _, pack = lightest_pack((cell,), series, sizing.battery_draw, DEFAULT_ASSUMPTIONS)
            except PackLimitError:
                continue
            best = min(best, (pack.mass_kg, pack.name))
    return best


CLOSED_BUS: Final[re.Pattern[str]] = re.compile(r", ([^,;()]+): (\d+\.\d+) kg")


@pytest.mark.parametrize("case", PACK_CASES)
def test_the_pack_is_the_lightest_real_pack_for_the_final_draw_or_its_bus_closes_heavier(
        sized: dict[tuple[str, bool], SizingOutput], case: str) -> None:
    """The requirement is the lightest take-off mass (fix round 2). A lighter real pack for the final draw is fine only
    where its bus was closed and came out heavier, as the closure note lists it (Task 13r: with item 1's CG, g1's
    lightest pack for its draw is Molicel M35A 6S4P / 4S6P, 1.268 kg, against its Samsung 50E 6S3P, 1.377 kg; the M35A
    buses close at 4.038 kg (6S, the P50B class, on the pack and its pod) and 4.094 kg (4S) against 3.976 kg).
    The lightest pack stays a reported diagnostic."""
    sizing = sized[(case, True)]
    lightest_kg, name = _lightest_real_pack_kg(sizing)
    if sizing.battery_mass_kg <= lightest_kg + 1e-9:
        return
    closed = [float(kg) for note in sizing.propulsion_match.notes if "closed to their own take-off mass" in note
              for _, kg in CLOSED_BUS.findall(note)]
    cells = {cell.strip() for note in sizing.propulsion_match.notes for cell, _ in CLOSED_BUS.findall(note)}
    assert closed and name.rsplit(" ", 1)[0] in cells, (
        f"{case}: {sizing.battery_pack_name} {sizing.battery_mass_kg:.3f} kg, lighter {name} {lightest_kg:.3f} kg, "
        "and its bus was not closed")
    assert sizing.mtow_kg <= min(closed) + 1e-6, f"{case}: {sizing.mtow_kg:.4f} kg, a bus closed at {min(closed):.4f}"


def _context(draw: PackDraw) -> MatchContext:
    point = FlightPoint(name="Ingress", is_hover=False, airspeed_ms=18.0, rho=1.1, mu=1.8e-5, speed_of_sound_ms=338.0,
                        thrust_n=5.0, duration_s=3600.0, check_sagged=False)
    return MatchContext(points=(point,), chemistry=None, is_hybrid=False, lift_rotor_count=0,
                        min_lift_rotor_diameter_m=0.0, max_cruise_prop_diameter_m=0.3, require_folding_prop=False,
                        pusher_factor=1.0, hotel_w=15.0, assumptions=DEFAULT_ASSUMPTIONS, draw=draw)


def test_the_matcher_price_does_not_jump_on_a_string_step() -> None:
    """g1's size of draw (about 240 Wh at 250 W, 20 % reserve) on the 3.6 V class at 6S, swept +-5 % in 0.25 % steps:
    the rounded pack crosses whole-string steps there; the price per joule must not jump with them."""
    cells = class_cells("Molicel INR-21700-P50B", DEFAULT_ASSUMPTIONS)
    prices: list[float] = []
    for step in range(41):
        scale = 0.95 + 0.0025 * step
        draw = PackDraw(segments=((250.0, scale * 240.0 * WH_TO_J),), reserve=0.2, peak_power_w=300.0)
        prices.append(matching._pack_kg_per_j(_context(draw), cells, 6))
    steps = [abs(b / a - 1.0) for a, b in zip(prices, prices[1:])]
    assert max(steps) < MAX_PRICE_STEP, f"largest step {max(steps):.1%}"


# ------------------------------------------------------------------ the cycle rule (fake sizing and matching)


def _cycle_run(refused: frozenset[str] = frozenset()):  # type: ignore[no-untyped-def]
    """Free passes A (4S, 4.08 kg) -> B (6S, 4.6 kg) -> A: a cycle of sets. The buses of 4S and 6S close at their own
    masses; 6z is the lightest, then 4x. A bus in `refused` has no set (its match raises)."""
    from dataclasses import dataclass
    from typing import Optional

    from src.schemas.propulsion import PropulsionMatch
    from src.tools.propulsion.match_types import PropulsionMatchError
    from src.tools.sizing import propulsion_loop as loop
    from src.tools.sizing.bus_closure import BusClosure
    from src.tools.sizing.layouts import layout_spec
    from src.tools.sizing.mission_profile import seed_efficiencies
    from tests.test_propulsion_loop import _match

    @dataclass(frozen=True)
    class Sized:
        tag: Optional[str]
        mtow_kg: float

    records = {"A": _match("A", 0.30, 4), "B": _match("B", 0.50, 6), "4x": _match("4x", 0.30, 4),
               "6y": _match("6y", 0.45, 6), "6z": _match("6z", 0.46, 6)}
    mtow = {None: 4.2, "A": 4.08, "B": 4.6, "4x": 4.06, "6y": 4.5, "6z": 3.97}
    free = iter(["A", "B", "A"])

    def size_pass(_efficiencies, match: Optional[PropulsionMatch]) -> Sized:  # type: ignore[no-untyped-def]
        tag = None if match is None else match.cruise_motor.split()[1]
        return Sized(tag, mtow[tag])

    def match(context: tuple[Optional[str], Sized]) -> PropulsionMatch:
        bus, _ = context
        if bus is None:
            return records[next(free)]
        if bus in refused:
            raise PropulsionMatchError(f"no set on bus {bus}")
        return records[bus]

    buses = BusClosure(
        buses=lambda evaluation, series: tuple((b, False) for b in ("4x", "6y", "6z")
                                               if series and int(b[0]) in series),
        restrict=lambda context, bus: (bus, context[1]))
    return loop.size_with_matching(size_pass, lambda ev: (None, ev), seed_efficiencies(layout_spec("pod_boom_tractor"),
                                                                                        0.95),
                                   match, mtow_of=lambda ev: ev.mtow_kg, buses=buses)


def test_a_cycle_of_sets_closes_each_bus_and_keeps_the_lightest_take_off_mass() -> None:
    result = _cycle_run()
    assert result.evaluation.mtow_kg == 3.97 and result.match.cruise_motor == "motor 6z"
    note = next(n for n in result.match.notes if "cycled" in n)
    assert all(text in note for text in ("cycled", "3.970 kg", "4.060 kg", "4.500 kg", "lightest"))


def test_a_bus_with_no_set_is_named_and_left_out() -> None:
    result = _cycle_run(refused=frozenset({"6z"}))
    assert result.evaluation.mtow_kg == 4.06 and result.match.cruise_motor == "motor 4x"
    assert any("no set on bus 6z" in n for n in result.match.notes)


# ------------------------------------------------------------------ fix round 3: a refused bus falls back


def _refused_run(closing: frozenset[str]):  # type: ignore[no-untyped-def]
    """Free passes pick A (6S); sizing it refuses (a spar wall). The other buses, lightest pack first: 6z, 4x; only
    those in `closing` close."""
    from dataclasses import dataclass
    from typing import Optional

    from src.schemas.propulsion import PropulsionMatch
    from src.tools.sizing import propulsion_loop as loop
    from src.tools.sizing.bus_closure import BusClosure
    from src.tools.sizing.errors import SizingDivergenceError
    from src.tools.sizing.layouts import layout_spec
    from src.tools.sizing.mission_profile import seed_efficiencies
    from tests.test_propulsion_loop import _match

    @dataclass(frozen=True)
    class Sized:
        tag: Optional[str]
        mtow_kg: float

    records = {"A": _match("A", 0.30, 6), "4x": _match("4x", 0.30, 4), "6z": _match("6z", 0.46, 6)}
    mtow = {None: 2.4, "4x": 3.07, "6z": 2.9}

    def size_pass(_efficiencies, match: Optional[PropulsionMatch]) -> Sized:  # type: ignore[no-untyped-def]
        tag = None if match is None else match.cruise_motor.split()[1]
        if tag is not None and tag not in closing:  # A never closes
            raise SizingDivergenceError(f"no stock spar works for {tag}")
        return Sized(tag, mtow[tag])

    def match(context) -> PropulsionMatch:  # type: ignore[no-untyped-def]
        bus, _ = context
        return records["A" if bus is None else bus]

    buses = BusClosure(buses=lambda evaluation, series: (), restrict=lambda context, bus: (bus, context[1]),
                       all_buses=lambda evaluation, refused: tuple(b for b in ("6z", "4x")))
    return loop.size_with_matching(size_pass, lambda ev: (None, ev), seed_efficiencies(layout_spec("pod_boom_tractor"),
                                                                                        0.95),
                                   match, mtow_of=lambda ev: ev.mtow_kg, buses=buses)


def test_a_refused_bus_falls_back_to_the_next_that_closes() -> None:
    """The lightest other bus (6z) refuses too; the next (4x) closes: it is the design, and the note says so."""
    result = _refused_run(closing=frozenset({"4x"}))
    assert result.match.cruise_motor == "motor 4x" and result.evaluation.mtow_kg == 3.07
    note = next(n for n in result.match.notes if "refused" in n)
    assert "no stock spar works for A" in note and "no stock spar works for 6z" in note


def test_when_every_bus_refuses_the_design_is_refused_with_the_matched_bus_refusal() -> None:
    from src.tools.sizing.errors import SizingDivergenceError

    with pytest.raises(SizingDivergenceError, match="no stock spar works for A"):
        _refused_run(closing=frozenset())


def test_g1_epp_hand_with_the_switch_on_closes_as_built() -> None:
    """Round 1 closed it as built at 3.067 kg; fix round 2's bus closure turned it into a refusal (its plain design
    moved to 6S, whose kit climbs to the spar wall at 3.8 kg). The refused bus now falls back to the others."""
    import tempfile
    from pathlib import Path

    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.as_built.closure import size_as_built
    from tests.reference_designs import DESIGN_KNOBS

    allow = DEFAULT_ASSUMPTIONS.model_copy(update={"allow_tentative_or_unconfirmed_cells": 1.0})
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "c.db"
        seed_data.seed_database(db)
        closed = size_as_built(CASES["g1_epp_hand"], dict(DESIGN_KNOBS["g1_epp_hand"]), allow, DEFAULT_FABRICATION, db)
    assert closed.sizing.mtow_kg > 0.0


def test_packs_of_one_mass_are_a_tie_broken_by_the_cells_name() -> None:
    """Task 13p ruling: EVE INR21700/50E and Molicel INR-21700-P50B are 71 g and 5.0 Ah each, so their 6S3P packs
    weigh the same; packs within PACK_TIE_KG of the lightest are a tie, broken by the cell's name (the catalogue's
    alphabetical order), never by the order the cells come in."""
    from types import SimpleNamespace
    from unittest import mock

    from src.tools.database import packs
    cells = [SimpleNamespace(name=n) for n in ("Molicel INR-21700-P50B", "EVE INR21700/50E", "Samsung INR21700-50E")]
    masses = {"Molicel INR-21700-P50B": 1.406, "EVE INR21700/50E": 1.406 + 0.5 * packs.PACK_TIE_KG,
              "Samsung INR21700-50E": 1.5}
    with mock.patch.object(packs, "build_pack", lambda cell, *_: SimpleNamespace(mass_kg=masses[cell.name])):
        for order in (cells, cells[::-1]):
            assert packs.lightest_pack(order, 6, None, None)[0].name == "EVE INR21700/50E"  # type: ignore[arg-type]
        masses["EVE INR21700/50E"] = 1.406 + 2.0 * packs.PACK_TIE_KG
        assert packs.lightest_pack(cells, 6, None, None)[0].name == "Molicel INR-21700-P50B"  # type: ignore[arg-type]
    assert "name" in packs.PACK_TIE_BASIS
