"""The price of hotel power (rebaseline fixes 2, item (h)): what a watt of whole-flight draw costs the avionics choice.

The choice trades a link's mass against its draw at `energy_kg_per_w`. Sizing books whole pack strings, so a small
extra draw costs nothing until a string is added and then a whole string (g1: 10 W more takes the 4S4P EVE 50E pack to
4S5P, +0.312 kg). The expected cost of a draw over where the design sits within a string is the growth of the pack
without the rounding: the matched voltage class's continuous pack (`packs.continuous_pack_mass_kg`, the matcher's own
price, at the delivered fraction of its own currents and the overhead of its own cell count). In a matched electric
pass the price is that pack's mass per delivered joule at the draw the set was matched on; before a match, the
chemistry's best large-pack figure (`packs.planning_specific_energy_wh_kg`), which is 3.2 % under the g1 class's.
"""

from dataclasses import replace
from typing import Final

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.tools.database.packs import class_cells, continuous_pack_mass_kg
from src.tools.electrical.links import energy_draw_w
from src.tools.sizing import mission_solver as ms
from src.tools.sizing.topology import select_airframe
from tests.reference_designs import CASES

EXTRA_DRAW_W: Final[float] = 10.0
FIRST_ORDER_REL_TOL: Final[float] = 0.03  # the price is first order: the pack's mass per joule, not its derivative


@pytest.fixture(scope="module")
def g1_priced() -> tuple[object, list[tuple[object, float]]]:
    """g1's settled electric pass, and the price each pass handed the avionics choice."""
    handed: list[tuple[object, float]] = []
    real = ms.avionics_for_pass

    def captured(req, assumptions, match, rotors, is_hybrid, price) -> object:  # type: ignore[no-untyped-def]
        handed.append((match, price))
        return real(req, assumptions, match, rotors, is_hybrid, price)
    patch = pytest.MonkeyPatch()
    patch.setattr(ms, "avionics_for_pass", captured)
    try:
        req = CASES["g1"]
        ev = ms._size_powertrain(req, select_airframe(req), "electric", ms._validate_overrides({}),
                                 DEFAULT_ASSUMPTIONS)
    finally:
        patch.undo()
    return ev, handed


def _continuous_growth_kg(ev) -> float:
    """The matched class's pack without the rounding, grown by EXTRA_DRAW_W of whole-flight hotel draw."""
    link = ev.design.avionics.telemetry
    louder = link.model_copy(update={"typical_power_w": energy_draw_w(link) + EXTRA_DRAW_W})
    base = replace(ev.design, pack=None)
    design = replace(base, avionics=base.avionics.model_copy(update={"telemetry": louder}))
    cells = class_cells(ev.design.match.cell_name, DEFAULT_ASSUMPTIONS)
    draws = (ms._evaluate(ev.mtow_in, base).storage.draw, ms._evaluate(ev.mtow_in, design).storage.draw)
    low, high = (continuous_pack_mass_kg(cells, d, DEFAULT_ASSUMPTIONS) for d in draws)
    return high - low


def test_the_matched_price_is_the_unrounded_pack_growth(g1_priced) -> None:
    ev, handed = g1_priced
    settled = [price for match, price in handed if match is not None and match.set_key == ev.design.match.set_key
               and match.cell_name == ev.design.match.cell_name]
    assert settled
    growth = _continuous_growth_kg(ev)
    assert settled[-1] * EXTRA_DRAW_W == pytest.approx(growth, rel=FIRST_ORDER_REL_TOL)
    assert settled[-1] * EXTRA_DRAW_W >= growth * (1.0 - 1e-9)  # first order never under-prices a draw


def test_pass_zero_keeps_the_planning_price(g1_priced) -> None:
    from src.tools.sizing.mission_profile import hotel_energy_kg_per_w
    _, handed = g1_priced
    req = CASES["g1"]
    reserve = ms.reserve_fraction(ms._validate_overrides({}), "electric", DEFAULT_ASSUMPTIONS)
    planning = hotel_energy_kg_per_w(req, select_airframe(req), "electric", reserve, DEFAULT_ASSUMPTIONS,
                                     req.pack_chemistry)
    unmatched = [price for match, price in handed if match is None]
    assert unmatched and unmatched == pytest.approx([planning] * len(unmatched))
