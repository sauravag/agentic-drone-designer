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


def test_the_damped_iteration_steps_back_from_a_wall_instead_of_ending(monkeypatch: pytest.MonkeyPatch) -> None:
    """Seed 5 kg, map m -> 0.5 m + 4 (root 8 kg): damping overshoots... every mass above 7.5 kg past the first steps is
    refused here, so the iteration must step back toward the last mass it could evaluate (review 13j, C2 (c))."""
    from types import SimpleNamespace

    from src.tools.sizing import mission_solver
    from src.tools.sizing.errors import SizingDivergenceError

    def evaluate(mtow: float, design: object) -> SimpleNamespace:
        if mtow > 7.9:
            raise SizingDivergenceError(f"no stock spar at {mtow:.2f} kg")
        return SimpleNamespace(mtow_in=mtow, mtow_out=0.5 * mtow + 3.9)  # root 7.8 kg
    monkeypatch.setattr(mission_solver, "_evaluate", evaluate)
    monkeypatch.setattr(mission_solver, "DAMPING", 3.0)  # 5 kg + 3 x 1.4 = 9.2 kg: past the wall
    design = SimpleNamespace(req=SimpleNamespace(payload_mass_kg=1.0), avionics=SimpleNamespace(mass_kg=0.0),
                             propulsion="electric", airframe="fixed_wing")
    ev = mission_solver._converge(design)  # type: ignore[arg-type]
    assert ev.mtow_in == pytest.approx(7.8, rel=1e-6)


def test_an_infeasible_seed_is_stepped_down_from_not_fatal(monkeypatch: pytest.MonkeyPatch) -> None:
    """The seed (4 x the fixed mass + 1 kg) is a guess: refused there, the iteration starts lower (fix round 1)."""
    from types import SimpleNamespace

    from src.tools.sizing import mission_solver
    from src.tools.sizing.errors import SizingDivergenceError

    def evaluate(mtow: float, design: object) -> SimpleNamespace:
        if mtow > 4.5:  # the 5 kg seed is past the wall
            raise SizingDivergenceError(f"no stock spar at {mtow:.2f} kg")
        return SimpleNamespace(mtow_in=mtow, mtow_out=0.5 * mtow + 1.5)  # root 3 kg
    monkeypatch.setattr(mission_solver, "_evaluate", evaluate)
    design = SimpleNamespace(req=SimpleNamespace(payload_mass_kg=1.0), avionics=SimpleNamespace(mass_kg=0.0),
                             propulsion="electric", airframe="fixed_wing")
    assert mission_solver._converge(design).mtow_in == pytest.approx(3.0, rel=1e-6)  # type: ignore[arg-type]


def _walled(root_side: str):  # type: ignore[no-untyped-def]
    """Residual +0.5 below 1.8 kg, every mass in [1.8, 2.3) refused, and above the wall either -0.5 (a jump across the
    wall: no root) or 2.6 - m (a root at 2.6 kg). Brent's first secant step from (1, 3) lands inside the wall."""
    def probe(mass: float) -> tuple[float, float]:
        if 1.8 <= mass < 2.3:
            raise Wall(f"no spar at {mass:.3f} kg")
        residual = 0.5 if mass < 1.8 else (-0.5 if root_side == "none" else 2.6 - mass)
        return residual, mass + residual
    return probe


def test_a_wall_inside_the_root_bracket_is_stepped_back_from_and_the_root_beyond_it_found() -> None:
    probe = _walled("beyond")
    computed, note = root_or_jump(probe, (1.0, *probe(1.0)), (3.0, *probe(3.0)), TOL, walls=(Wall,))
    assert computed == pytest.approx(2.6, rel=1e-8) and note is None


def test_a_wall_across_the_sign_change_keeps_the_side_that_is_not_heavier_than_assumed() -> None:
    probe = _walled("none")
    computed, note = root_or_jump(probe, (1.0, *probe(1.0)), (3.0, *probe(3.0)), TOL, walls=(Wall,))
    assert computed + 0.5 == pytest.approx(2.3, abs=1e-6)  # sized at the first evaluable mass past the wall
    assert note is not None and "cannot be evaluated" in note


def test_the_damped_iteration_stops_at_a_wall_it_keeps_climbing_back_to(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every mass below 5.08 kg computes 0.3 kg heavier than assumed and every mass from 5.08 kg up is refused
    (g1_epp_hand's strict closure: 817 refusals at its wall in 1718 evaluations). Once the wall is pinned down within
    the solver's tolerance, the wall's refusal ends the sizing."""
    from types import SimpleNamespace

    from src.tools.sizing import mission_solver
    from src.tools.sizing.errors import SizingDivergenceError

    calls: list[float] = []

    def evaluate(mtow: float, design: object) -> SimpleNamespace:
        calls.append(mtow)
        if mtow >= 5.08:
            raise SizingDivergenceError(f"no stock spar at {mtow:.2f} kg")
        return SimpleNamespace(mtow_in=mtow, mtow_out=mtow + 0.3)
    monkeypatch.setattr(mission_solver, "_evaluate", evaluate)
    design = SimpleNamespace(req=SimpleNamespace(payload_mass_kg=0.5), avionics=SimpleNamespace(mass_kg=0.0),
                             propulsion="electric", airframe="fixed_wing")
    with pytest.raises(SizingDivergenceError, match="no stock spar"):
        mission_solver._converge(design)  # type: ignore[arg-type]
    assert len(calls) < 100
