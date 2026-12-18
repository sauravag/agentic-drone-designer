"""Task 6 fix round 1, user decision A (2026-12-18): a design whose wing-capacity levers stop at a hard requirement
limit is built with a gust rating, the largest V_C gust U <= 15.2 m/s (AEP-83 Ed A UL5.3) that closes within the
limits. V_Cmax's gust scales in the same proportion (the spec gives it no basis of its own: Ed A's 7.6 m/s is half
the V_C value). The rating is a rule-only sizing parameter booked on the sizing output; a design that meets
15.2 m/s is unchanged."""

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.knobs import GUST_RATING_KEY, OVERRIDE_BOUNDS, OVERRIDE_DEFAULTS
from src.tools.fabrication.epp_kit import kit_wing_spar_inputs
from src.tools.fabrication.tubes import design_gust_cases
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.structures.gust_basis import GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS
from src.tools.structures.gust_loads import WingGustBasis, wing_gust_cases
from tests.reference_designs import CASES

SETTINGS = DEFAULT_FABRICATION
BASIS = WingGustBasis(3.0, 0.32, 0.17, 12.0, 18.0)


def _rated(rating: float) -> WingGustBasis:
    return WingGustBasis(3.0, 0.32, 0.17, 12.0, 18.0, gust_rating_ms=rating)


def test_the_rating_knob_is_unset_by_default_and_bounded_by_the_standard():
    assert OVERRIDE_DEFAULTS[GUST_RATING_KEY] == 0.0  # 0: no rating, the full STANAG gust
    assert OVERRIDE_BOUNDS[GUST_RATING_KEY] == (0.0, GUST_UDE_AT_VC_MS)


def test_no_rating_keeps_the_standard_gusts():
    vc, vcmax = wing_gust_cases(BASIS)
    assert (vc.gust_ms, vcmax.gust_ms) == (GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS)


def test_a_rating_scales_both_gusts_in_the_same_proportion():
    vc, vcmax = wing_gust_cases(_rated(10.0))
    assert vc.gust_ms == 10.0
    assert vcmax.gust_ms == pytest.approx(GUST_UDE_AT_VCMAX_MS * 10.0 / GUST_UDE_AT_VC_MS)
    full_vc, full_vcmax = wing_gust_cases(BASIS)
    assert vc.load_factor < full_vc.load_factor and vcmax.load_factor < full_vcmax.load_factor


@pytest.mark.parametrize("rating", [0.0, -1.0, GUST_UDE_AT_VC_MS + 0.1])
def test_a_rating_outside_the_standard_is_refused(rating):
    with pytest.raises(ValueError):
        wing_gust_cases(_rated(rating))


def test_sizing_books_the_rating_and_the_kit_and_epp_inputs_see_it():
    rated = size_aircraft(CASES["g1"], {GUST_RATING_KEY: 10.0})
    assert rated.gust_rating_ms == 10.0
    assert [c.gust_ms for c in design_gust_cases(rated)] == pytest.approx(
        [10.0, GUST_UDE_AT_VCMAX_MS * 10.0 / GUST_UDE_AT_VC_MS])
    epp_inputs = kit_wing_spar_inputs(rated, SETTINGS)
    assert epp_inputs.gust_rating_ms == 10.0 and epp_inputs.gust_basis().gust_rating_ms == 10.0


def test_an_unrated_sizing_books_none_and_serialises_as_before():
    sizing = size_aircraft(CASES["g1"])
    assert sizing.gust_rating_ms is None
    assert "gust_rating_ms" not in sizing.model_dump_json()


# ------------------------------------------------------------------------------------ the search on U ---
from src.tools.as_built.gust_rating import (  # noqa: E402
    GUST_RATING_FLOOR_MS, GUST_RATING_RESOLUTION_MS, MAX_RATING_EVALUATIONS, search_gust_rating,
)


def _closing_below(threshold: float, asked: list[float]):
    def closes(rating: float) -> bool:
        asked.append(rating)
        return rating <= threshold + 1e-9
    return closes


def test_the_search_finds_the_largest_closing_rating_on_its_grid():
    asked: list[float] = []
    assert search_gust_rating(_closing_below(11.37, asked)) == pytest.approx(11.3)
    assert len(asked) <= MAX_RATING_EVALUATIONS
    assert all(GUST_RATING_FLOOR_MS - 1e-9 <= u <= GUST_UDE_AT_VC_MS + 1e-9 for u in asked)


def test_the_search_is_bounded_and_documented():
    assert GUST_RATING_FLOOR_MS == GUST_UDE_AT_VCMAX_MS  # the standard's own lower gust value (a flagged call)
    assert GUST_RATING_RESOLUTION_MS == 0.1


def test_no_rating_when_even_the_floor_does_not_close_or_the_standard_already_does():
    assert search_gust_rating(_closing_below(5.0, [])) is None
    assert search_gust_rating(_closing_below(20.0, [])) is None


def test_the_floor_itself_can_be_the_rating():
    assert search_gust_rating(_closing_below(GUST_RATING_FLOOR_MS, [])) == pytest.approx(GUST_RATING_FLOOR_MS)
