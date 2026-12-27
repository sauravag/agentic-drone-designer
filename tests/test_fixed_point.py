"""The mass fixed point's root find (Task 13j fix round 1): a residual with a jump has no root, a region below the
root can be infeasible, and neither may end a sizing."""

import pytest

from src.tools.sizing.fixed_point import bracket, root_or_jump

TOL: float = 1e-9


class Wall(Exception):
    """A trial mass the design cannot be evaluated at (a stand-in for a spar refusal)."""


class Spiral(Wall):
    """A fatal refusal (a stand-in for the mass spiral), never a wall even though it subclasses one."""


def _jump(at: float, before: float, after: float):
    """computed mass = `before` below `at`, `after` from `at` up: residual + then - with no root between."""
    def probe(mass: float) -> tuple[float, float]:
        computed = before if mass < at else after
        return computed - mass, computed
    return probe


def test_a_jump_keeps_the_side_whose_computed_mass_is_not_above_the_assumed_one() -> None:
    probe = _jump(1.66272, 1.6674, 1.6588)
    positive = (1.6620, *probe(1.6620))
    negative = (1.6630, *probe(1.6630))
    computed, note = root_or_jump(probe, positive, negative, TOL)
    assert computed == 1.6588  # the conservative side: computed at or below the assumed mass
    assert note is not None and "1.6588" in note and "1.6627" in note


def test_a_continuous_residual_gives_its_root_and_no_note() -> None:
    def probe(mass: float) -> tuple[float, float]:
        computed = 0.5 * mass + 1.0  # root at 2.0
        return computed - mass, computed
    computed, note = root_or_jump(probe, (1.0, *probe(1.0)), (3.0, *probe(3.0)), TOL)
    assert computed == pytest.approx(2.0, rel=1e-8) and note is None


def test_the_bracket_steps_back_from_an_infeasible_region_below_the_root() -> None:
    """Root at 2.0002; every mass below 1.9 is refused. Starting at 2.37 (residual -0.18), stepping down must not end the
    search at the wall."""
    def probe(mass: float) -> tuple[float, float]:
        if mass < 1.9:
            raise Wall(f"no spar at {mass}")
        computed = 0.5 * mass + 1.0001
        return computed - mass, computed
    (m_pos, r_pos, _), (m_neg, r_neg, _) = bracket(probe, 2.37, 0.1, 1000.0, walls=(Wall,), fatal=(Spiral,))
    assert r_pos >= 0 > r_neg and 1.9 <= m_pos <= 2.0002 + 1e-9 < m_neg  # a step may land on the root itself


def test_a_fatal_refusal_is_never_a_wall() -> None:
    def probe(mass: float) -> tuple[float, float]:
        if mass < 1.9:
            raise Spiral("runaway")
        return 1.0 - 0.5 * mass, 1.0 + 0.5 * mass
    with pytest.raises(Spiral):
        bracket(probe, 2.3, 0.1, 1000.0, walls=(Wall,), fatal=(Spiral,))


def test_the_bracket_starts_with_a_step_the_size_of_the_residual() -> None:
    seen: list[float] = []

    def probe(mass: float) -> tuple[float, float]:
        seen.append(mass)
        computed = 0.5 * mass + 1.0
        return computed - mass, computed
    bracket(probe, 2.02, 0.1, 1000.0, walls=(Wall,))
    assert seen[1] == pytest.approx(2.02 - 0.01)  # residual -0.01 at 2.02: one step of 0.01 down


def test_g1_epp_hand_closes_across_its_spar_step() -> None:
    """The reference whose fixed point sits on an EPP spar step (review 13j, C2): it closes, on one side of the step."""
    from src.tools.sizing.mission_solver import size_aircraft
    from tests.reference_designs import CASES, DESIGN_KNOBS

    sizing = size_aircraft(CASES["g1_epp_hand"], DESIGN_KNOBS["g1_epp_hand"])
    assert 1.5 < sizing.mtow_kg < 3.0
