"""FPV limits (Task 11): the resolved T/W and flight-time requirements, the freestyle weight cap and the frame stand-in.
Every limit carries its basis: a dated source or "user-stated". A missing default is never filled silently (Review
Focus 2); a cap above the sourced one is refused (Review Focus 3); a size without a frame raises FpvSizeUnavailable
(ruling PF-9). Builds, frames and practice rows here are FIXTURE values."""

from typing import Final

import pytest

from src.schemas.fpv_references import CommercialBuild
from src.schemas.fpv_requirements import FpvRequirements
from src.tools.database.fpv_seed import FpvCatalog, registered_fpv_catalog
from src.tools.fpv.limits import (USER_STATED, FpvSizeUnavailable, FpvSizingError, Stated,
                                  frame_stand_in, resolved_flight_time, resolved_thrust_to_weight, sourced_cap,
                                  weight_cap)
from src.tools.sizing.errors import SizingDivergenceError
from tests.fpv_fixtures import (FIXTURE_RETRIEVED, FIXTURE_SOURCE_HOST, fixture_build, fixture_catalog,
                                fixture_frame, fixture_practice_default)

FIXTURE_BASIS: Final[str] = f"sourced: https://{FIXTURE_SOURCE_HOST}/source ({FIXTURE_RETRIEVED.isoformat()})"
FIVE_INCH_WEIGHTS: Final[list[float]] = [0.60, 0.70, 0.65, 0.80]  # FIXTURE all-up weights


def builds_at(size_in: int, weights: list[float], category: str = "freestyle") -> tuple[CommercialBuild, ...]:
    """FIXTURE builds of one size and category, one per all-up weight."""
    return tuple(fixture_build(name=f"FIXTURE {category} {size_in}in {i}", category=category, prop_size_in=size_in,
                               all_up_weight_kg=w) for i, w in enumerate(weights))


def _freestyle(**over: object) -> FpvRequirements:
    return FpvRequirements(mission_name="freestyle", fpv_profile="freestyle", **over)  # type: ignore[arg-type]


CAT_5: Final[FpvCatalog] = fixture_catalog(builds=builds_at(5, FIVE_INCH_WEIGHTS)
                                           + builds_at(5, [2.0], category="long_range"))


def test_fpv_sizing_error_is_a_sizing_divergence() -> None:
    assert issubclass(FpvSizingError, SizingDivergenceError) and issubclass(FpvSizeUnavailable, FpvSizingError)


def test_sourced_cap_is_the_upper_median_of_freestyle_all_up_weights() -> None:
    cap = sourced_cap(CAT_5, 5)
    assert cap == Stated(0.70, FIXTURE_BASIS)  # the long-range build is not counted


def test_sourced_cap_is_none_without_freestyle_builds_at_the_size() -> None:
    assert sourced_cap(CAT_5, 7) is None


def test_sourced_caps_of_the_catalogue_are_the_ruled_values() -> None:
    catalog = registered_fpv_catalog()
    caps = {size: sourced_cap(catalog, size) for size in (3, 4, 5, 6, 7)}
    assert {s: (c.value if c else None) for s, c in caps.items()} == pytest.approx(
        {3: None, 4: 0.493, 5: 0.695, 6: 0.710, 7: None})  # rulings FR-11..FR-13
    assert all(c.basis.startswith("sourced: https://") for c in caps.values() if c is not None)


def test_user_cap_lower_than_sourced_is_used() -> None:
    assert weight_cap(_freestyle(weight_cap_kg=0.5), CAT_5, 5) == Stated(0.5, USER_STATED)


def test_sourced_cap_applies_when_the_user_states_none() -> None:
    assert weight_cap(_freestyle(), CAT_5, 5) == Stated(0.70, FIXTURE_BASIS)


def test_user_cap_above_sourced_cap_is_refused() -> None:
    with pytest.raises(FpvSizingError, match=r"weight_cap_kg 0\.9 kg is above the sourced 5-inch cap 0\.7 kg "
                                             r"\(sourced: https://fixture\.invalid/source \(2026-01-01\)\): state a "
                                             r"lower cap or none"):
        weight_cap(_freestyle(weight_cap_kg=0.9), CAT_5, 5)


def test_freestyle_without_cap_asks_for_one() -> None:
    with pytest.raises(FpvSizingError, match=r"no sourced freestyle weight cap for 7-inch props: state weight_cap_kg"):
        weight_cap(_freestyle(), CAT_5, 7)


def test_user_cap_at_a_size_without_sourced_cap_is_used() -> None:
    assert weight_cap(_freestyle(weight_cap_kg=1.0), CAT_5, 7) == Stated(1.0, USER_STATED)


def test_scout_has_no_weight_cap() -> None:
    assert weight_cap(FpvRequirements(mission_name="s", fpv_profile="scout"), CAT_5, 5) is None


def test_missing_default_asks_user_to_state_it() -> None:
    no_practice = fixture_catalog(practice=())
    scout = FpvRequirements(mission_name="s", fpv_profile="scout")
    with pytest.raises(FpvSizingError, match=r"no sourced default for thrust_to_weight_min \(scout\): state "
                                             r"thrust_to_weight_min in the requirements"):
        resolved_thrust_to_weight(scout, no_practice)
    with pytest.raises(FpvSizingError, match=r"no sourced default for flight_time_min \(scout\): state "
                                             r"flight_time_min in the requirements"):
        resolved_flight_time(scout, no_practice)


def test_scout_flight_time_has_no_sourced_default_in_the_catalogue() -> None:
    with pytest.raises(FpvSizingError, match="state flight_time_min"):  # ruling FR-9
        resolved_flight_time(FpvRequirements(mission_name="s", fpv_profile="scout"), registered_fpv_catalog())


def test_catalogue_thrust_to_weight_defaults_are_sourced() -> None:
    catalog = registered_fpv_catalog()
    scout = resolved_thrust_to_weight(FpvRequirements(mission_name="s", fpv_profile="scout"), catalog)
    free = resolved_thrust_to_weight(_freestyle(), catalog)
    assert (scout.value, free.value) == (3.0, 5.0)  # ruling FR-9 (Oscar Liang)
    assert scout.basis.startswith("sourced: https://oscarliang.com") and free.basis.startswith(
        "sourced: https://oscarliang.com")
    # ruling FR-36 (review M-9): the scout basis carries the source's interpretation
    assert "slow aerial photography rigs, >3:1" in scout.basis and "floor of 3" in scout.basis
    assert "photography" not in free.basis


def test_user_values_win_and_are_user_stated() -> None:
    req = FpvRequirements(mission_name="s", fpv_profile="scout", thrust_to_weight_min=2.5, flight_time_min=9.0)
    catalog = fixture_catalog(practice=(fixture_practice_default(profile="scout"),))
    assert resolved_thrust_to_weight(req, catalog) == Stated(2.5, USER_STATED)
    assert resolved_flight_time(req, catalog) == Stated(9.0, USER_STATED)


def test_freestyle_flight_time_is_the_users_or_none() -> None:
    catalog = fixture_catalog(practice=(fixture_practice_default(field="flight_time_min", value=4.0),))
    assert resolved_flight_time(_freestyle(), catalog) is None
    assert resolved_flight_time(_freestyle(flight_time_min=3.0), catalog) == Stated(3.0, USER_STATED)


def test_frame_stand_in_is_the_upper_median_frame() -> None:
    frames = tuple(fixture_frame(name=f"FIXTURE frame {m}", mass_kg=m) for m in (0.15, 0.10, 0.20))
    frames += (fixture_frame(name="FIXTURE 7in frame", prop_size_in=7, mass_kg=0.5),)
    assert frame_stand_in(fixture_catalog(frames=frames), 5).name == "FIXTURE frame 0.15"
    two = fixture_catalog(frames=frames[:2])
    assert frame_stand_in(two, 5).name == "FIXTURE frame 0.15"  # upper of the two middle rows


def test_frame_stand_in_of_the_catalogue_at_7_inch_is_the_moz7() -> None:
    assert frame_stand_in(registered_fpv_catalog(), 7).name == "GEPRC GEP-MOZ7"


def test_size_without_a_frame_raises_size_unavailable() -> None:
    with pytest.raises(FpvSizeUnavailable, match="6-inch props: no sourced frame stand-in") as caught:
        frame_stand_in(fixture_catalog(), 6)
    assert caught.value.size_in == 6
