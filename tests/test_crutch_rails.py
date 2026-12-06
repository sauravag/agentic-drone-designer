"""Crutch side rails along the whole opening (ruling K-51, R28): the narrowest rail comes from the outline geometry,
not from probes; a free sliver tip is trimmed back to the minimum rail, an opening end inside the crutch is shortened
only within the component's gap allowance, and otherwise the kit refuses naming the part and its rail."""

import pytest

pytest.importorskip("build123d")

import build123d as bd  # noqa: E402

from src.tools.fabrication.crutch_rails import RailPlan, check_rails, narrowest_rail_m, plan_rails  # noqa: E402
from src.tools.fabrication.kit import KitUnavailable  # noqa: E402
from src.tools.fabrication.rib_outline import rect_face  # noqa: E402

LEAST_M = 0.008  # the default crutch_rail_min_m
ALLOWANCE_M = 0.005  # half the 10 mm component gap
TOL_M = 1e-6
FLAT = ((0.0, 0.10), (0.6, 0.10))  # a constant 100 mm half-width
NOSE = ((0.0, 0.02), (0.2, 0.10), (0.6, 0.10))  # the half-width grows 20 -> 100 mm over the first 0.2 m
TAIL = ((0.0, 0.10), (0.4, 0.10), (0.6, 0.02))  # and shrinks 100 -> 20 mm over the last 0.2 m
NARROW_NOSE = ((0.0, 0.02), (0.6, 0.07))


def _body(outline: tuple[tuple[float, float], ...], plan: RailPlan) -> bd.Face:
    """The crutch outline (mirrored about y = 0) less the planned opening and trims, largest piece kept."""
    upper = [(x, y, 0.0) for x, y in outline]
    face = bd.Face(bd.Wire.make_polygon(upper + [(x, -y, 0.0) for x, y, _ in reversed(upper)], close=True))
    cuts = [rect_face(*box) for box in (plan.opening, *plan.trims)]
    return max(face.cut(*cuts).faces(), key=lambda f: f.area)


def test_an_ordinary_opening_is_unchanged() -> None:
    opening = (0.2, -0.05, 0.4, 0.05)
    plan = plan_rails("battery", opening, FLAT, LEAST_M, ALLOWANCE_M)
    assert plan == RailPlan(opening, ())
    assert narrowest_rail_m(_body(FLAT, plan), plan.opening) == pytest.approx(0.05, abs=TOL_M)


def test_a_free_sliver_tip_is_trimmed_to_the_minimum_rail() -> None:
    """A chin opening wider than the nose: each rail starts as a sliver where the crutch edge leaves the opening's
    side (x = 0.10 m); it is trimmed back to where the rail is 8 mm wide (half-width 68 mm, x = 0.12 m)."""
    opening = (0.0, -0.06, 0.3, 0.06)
    plan = plan_rails("payload", opening, NOSE, LEAST_M, ALLOWANCE_M)
    assert plan.opening == opening  # the component's opening never shrinks for a free tip
    assert len(plan.trims) == 2 and all(t[2] == pytest.approx(0.12, abs=TOL_M) for t in plan.trims)
    body = _body(NOSE, plan)
    assert body.bounding_box().min.X == pytest.approx(0.12, abs=TOL_M)  # the crutch starts at the full rail
    assert narrowest_rail_m(body, plan.opening) == pytest.approx(LEAST_M, abs=TOL_M)


def test_an_inner_end_is_shortened_within_the_gap_allowance() -> None:
    """The opening's aft end sits in the tail taper with a 6.5 mm rail; 3.75 mm shorter it has 8 mm, inside the
    5 mm gap allowance, so the component still passes."""
    plan = plan_rails("battery", (0.3, -0.0535, 0.5, 0.0535), TAIL, LEAST_M, ALLOWANCE_M)
    assert plan.trims == () and plan.opening[2] == pytest.approx(0.49625, abs=TOL_M)
    assert narrowest_rail_m(_body(TAIL, plan), plan.opening) == pytest.approx(LEAST_M, abs=TOL_M)


def test_a_trim_that_would_block_the_component_refuses() -> None:
    """3.8 mm of rail at the aft end needs 10.5 mm of shortening, more than the 5 mm gap allowance."""
    with pytest.raises(KitUnavailable, match=r"^C-1: a side rail beside the battery is 3\.8 mm wide, under the 8 mm"):
        plan_rails("battery", (0.3, -0.0562, 0.5, 0.0562), TAIL, LEAST_M, ALLOWANCE_M)


def test_a_rail_that_never_reaches_the_minimum_refuses() -> None:
    with pytest.raises(KitUnavailable, match=r"^C-1: a side rail beside the payload is 5\.0 mm wide, under the 8 mm"):
        plan_rails("payload", (0.0, -0.04, 0.3, 0.04), NARROW_NOSE, LEAST_M, ALLOWANCE_M)


def test_an_opening_through_the_whole_width_has_no_rail_to_check() -> None:
    opening = (0.0, -0.08, 0.15, 0.08)  # wider than the nose all along: the crutch starts behind it
    assert plan_rails("payload", opening, NOSE, LEAST_M, ALLOWANCE_M) == RailPlan(opening, ())


def test_narrowest_rail_is_exact_between_probe_points() -> None:
    """The narrowest rail is found at a vertex of the outline, not only at the opening's ends."""
    outline = ((0.0, 0.10), (0.25, 0.06), (0.5, 0.10))  # a waist mid-opening
    plan = RailPlan((0.1, -0.05, 0.4, 0.05), ())
    assert narrowest_rail_m(_body(outline, plan), plan.opening) == pytest.approx(0.01, abs=TOL_M)


# ----------------------------------------------------------------------- slots (ruling K-53) ---
SLOT_X_M, SLOT_W_M = (0.30, 0.303), 0.006  # a 3 mm former-thickness slot, 6 mm wide, in the rail beside the opening


def _slotted_body() -> tuple[bd.Face, bd.Face, tuple[float, float, float, float]]:
    """A flat crutch (100 mm half-width) with an opening leaving 30 mm rails, and a slot in the +y rail leaving a 3 mm
    strip beside the opening."""
    opening = (0.2, -0.07, 0.4, 0.07)
    slot = rect_face(SLOT_X_M[0], 0.073, SLOT_X_M[1], 0.073 + SLOT_W_M)
    plan = RailPlan(opening, ())
    return _body(FLAT, plan).cut(slot).faces()[0], slot, opening


def test_an_open_slot_counts_against_the_rail_minimum() -> None:
    face, _, opening = _slotted_body()
    with pytest.raises(KitUnavailable, match=r"side rail beside the battery is 3\.0 mm wide"):
        check_rails(face, [("battery", opening)], LEAST_M)


def test_a_slot_filled_by_its_glued_tab_does_not_count() -> None:
    face, slot, opening = _slotted_body()
    check_rails(face, [("battery", opening)], LEAST_M, filled=(slot,))  # the 30 mm rail, the tab glued in
