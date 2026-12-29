"""The matched draw travels on the matched set's own record (rebaseline fixes 2, follow-up to item (h)).

The hotel price of a matched electric pass is the matched class's unrounded pack per delivered joule at the draw the
set was matched on (`hotel_price`). That draw is a field of the frozen `PropulsionMatch` (by value, left out of the
saved record), so any copy of the set prices the same; a matched electric pass whose set carries no draw is an error,
never the planning figure. Pass 0 (no set) and a hybrid keep the planning figure by their own branches.
"""

from dataclasses import replace

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.tools.database.packs import class_cells, continuous_pack_mass_kg
from src.tools.sizing import mission_solver as ms
from src.tools.sizing.hotel_price import hotel_price_kg_per_w
from src.tools.sizing.mission_profile import hotel_energy_kg_per_w, mission_duration_s
from src.tools.sizing.topology import select_airframe
from tests.reference_designs import CASES


@pytest.fixture(scope="module")
def g1_settled() -> tuple[object, str, float, object]:
    req = CASES["g1"]
    airframe = select_airframe(req)
    params = ms._validate_overrides({})
    ev = ms._size_powertrain(req, airframe, "electric", params, DEFAULT_ASSUMPTIONS)
    return req, airframe, ms.reserve_fraction(params, "electric", DEFAULT_ASSUMPTIONS), ev


def _price(g1, match) -> float:
    req, airframe, reserve, _ = g1
    return hotel_price_kg_per_w(req, airframe, "electric", reserve, DEFAULT_ASSUMPTIONS, "li_ion", None, match)


def test_the_matched_draw_is_on_the_record_and_left_out_of_what_is_saved(g1_settled) -> None:
    match = g1_settled[3].design.match
    assert getattr(match, "matched_draw", None) is not None
    assert "matched_draw" not in match.model_dump_json()


def test_a_copied_set_prices_at_its_class(g1_settled) -> None:
    req, airframe, reserve, ev = g1_settled
    match = ev.design.match
    copied = match.model_copy(update={"notes": (*match.notes, "a note added on the way")})
    carried = replace(ev.design, pack=None).match  # the design, copied by value, carries its set
    draw = match.matched_draw
    expected = (mission_duration_s(req, airframe) / (1.0 - reserve)
                * continuous_pack_mass_kg(class_cells(match.cell_name, DEFAULT_ASSUMPTIONS), draw, DEFAULT_ASSUMPTIONS)
                / draw.delivered_j)
    assert _price(g1_settled, copied) == _price(g1_settled, carried) == expected
    assert expected != hotel_energy_kg_per_w(req, airframe, "electric", reserve, DEFAULT_ASSUMPTIONS, "li_ion")


def test_a_matched_electric_pass_without_its_draw_is_an_error(g1_settled) -> None:
    bare = g1_settled[3].design.match.model_copy(update={"matched_draw": None})
    with pytest.raises(ValueError, match="matched on no draw"):
        _price(g1_settled, bare)


def test_pass_zero_and_a_hybrid_keep_the_planning_price(g1_settled) -> None:
    req, airframe, reserve, ev = g1_settled
    planning = hotel_energy_kg_per_w(req, airframe, "electric", reserve, DEFAULT_ASSUMPTIONS, "li_ion")
    assert _price(g1_settled, None) == planning
    hybrid = hotel_price_kg_per_w(req, airframe, "series_hybrid", reserve, DEFAULT_ASSUMPTIONS, "lipo", 900.0,
                                  ev.design.match.model_copy(update={"matched_draw": None}))
    assert hybrid == hotel_energy_kg_per_w(req, airframe, "series_hybrid", reserve, DEFAULT_ASSUMPTIONS, "lipo", 900.0)


def test_a_draw_past_the_pack_limit_still_prices_at_its_class(g1_settled) -> None:
    """Review M4: the price is a mass per joule of the matched class, buildable or not (an over-limit pack is refused
    by the sizing itself, `PackLimitError`), so it never falls back to the planning figure; and (M5) the share of the
    delivered energy the mission may use is the draw's own reserve."""
    from src.tools.database.packs import PACK_MASS_LIMIT_KG
    req, airframe, reserve, ev = g1_settled
    match = ev.design.match
    draw = match.matched_draw
    huge = draw.model_copy(update={"segments": tuple((p, e * 1000.0) for p, e in draw.segments)})
    cells = class_cells(match.cell_name, DEFAULT_ASSUMPTIONS)
    mass = continuous_pack_mass_kg(cells, huge, DEFAULT_ASSUMPTIONS)
    assert mass > PACK_MASS_LIMIT_KG
    price = _price(g1_settled, match.model_copy(update={"matched_draw": huge}))
    assert price == mission_duration_s(req, airframe) / (1.0 - huge.reserve) * mass / huge.delivered_j
