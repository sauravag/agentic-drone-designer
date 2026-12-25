"""The nose leg's spring sized to its load with its coil (pod and boom plan, Task 13d, weight back): the lightest spring,
seats and rings that hold and fit, and everything the kit checks of the leg still passing."""

import itertools
import math
from typing import Final

import pytest

from src.tools.fabrication import nose_leg_strength as strength
from tests.pod_fixtures import S

SINK_MS: Final[float] = 2.1336
# (what moves with the nose, kg; what the nose wheel carries standing, N): about g1's and g1_vtail's (`nose_loads`).
LOADS: Final[tuple[tuple[float, float], ...]] = ((1.28, 5.5), (1.40, 7.0), (1.10, 4.0))
OLD_COIL_M: Final[float] = 0.045
RIM_M: Final[float] = 0.0006  # the coil over its ring, and the seat past the coil, to either side


def _old(moving_kg: float, static_n: float) -> strength.LegSpring:
    """As before Task 13d: a 45 mm coil, the first wire that holds and fits."""
    tried = [strength._spring(wire, OLD_COIL_M, moving_kg, SINK_MS, static_n, S) for wire in strength.SPRING_WIRES_M]
    return next(s for s in tried if s.ratio <= 1.0)


@pytest.mark.parametrize("moving_kg, static_n", LOADS)
def test_the_lightest_spring_with_its_seats_and_rings_that_holds_and_fits_is_taken(moving_kg: float,
                                                                                   static_n: float) -> None:
    chosen = strength.leg_spring(moving_kg, SINK_MS, static_n, S)
    assert chosen.ratio <= 1.0
    for wire, tube in itertools.product(strength.SPRING_WIRES_M, strength.RING_TUBES):
        other = strength._spring(wire, tube.od_m + wire + 2.0 * RIM_M, moving_kg, SINK_MS, static_n, S, tube)
        if other.ratio <= 1.0:
            assert strength.fitted_kg(chosen) <= strength.fitted_kg(other) + 1e-12


@pytest.mark.parametrize("moving_kg, static_n", LOADS)
def test_it_is_never_heavier_than_on_the_45_mm_coil(moving_kg: float, static_n: float) -> None:
    chosen, old = strength.leg_spring(moving_kg, SINK_MS, static_n, S), _old(moving_kg, static_n)
    assert strength.fitted_kg(chosen) <= strength.fitted_kg(old) + 0.001  # 45 mm itself is no ring's coil


def test_on_g1s_load_it_is_more_than_20_g_lighter() -> None:
    """3.8 mm wire on the 45 mm coil was at 0.80 of its stress, held back by its length; 3.5 mm on 45 mm was just over."""
    chosen, old = strength.leg_spring(*LOADS[0][:1], SINK_MS, LOADS[0][1], S), _old(*LOADS[0])
    assert (old.wire_m, chosen.wire_m) == (0.0038, 0.0035)
    assert strength.fitted_kg(chosen) < strength.fitted_kg(old) - 0.020


@pytest.mark.parametrize("moving_kg, static_n", LOADS)
def test_coil_seats_and_rings_go_together(moving_kg: float, static_n: float) -> None:
    """The coil goes over its ring with RIM_M to either side; the seat reaches RIM_M past the coil's outside."""
    s = strength.leg_spring(moving_kg, SINK_MS, static_n, S)
    assert s.ring in strength.RING_TUBES
    assert s.coil_m == pytest.approx(s.ring.od_m + s.wire_m + 2.0 * RIM_M)
    assert s.seat_m == pytest.approx(s.coil_m + s.wire_m + 2.0 * RIM_M)
    assert strength.ring_slack_m(s) == pytest.approx(RIM_M)
    # As wound: k = G d^4 / (8 D^3 n); its own mass is its whole length of wire.
    assert s.rate_n_m == pytest.approx(79e9 * s.wire_m**4 / (8.0 * s.coil_m**3 * s.turns))
    wire_m = math.pi * s.coil_m * (s.turns + 1.5)
    assert s.mass_kg == pytest.approx(wire_m * 0.25 * math.pi * s.wire_m**2 * 7850.0)


def test_the_ring_clears_the_steering_pin() -> None:
    """The pin hangs down through the upper ring with the leg out: every tube's bore clears it by a millimetre."""
    pin_out_m = strength.PIN_AT_M + 0.5 * strength.PIN_M
    for tube in strength.RING_TUBES:
        assert 0.5 * tube.od_m - tube.wall_m >= pin_out_m + 0.001, tube.name
        assert tube.basis


def test_the_spring_by_hand_stress_and_seats() -> None:
    """Wahl's factor on the coil it has; the seats hang over block and collar by half the coil less what holds them."""
    s = strength.leg_spring(1.28, SINK_MS, 5.5, S)
    index = s.coil_m / s.wire_m
    wahl = (4.0 * index - 1.0) / (4.0 * index - 4.0) + 0.615 / index
    shear = wahl * 8.0 * s.peak_n * s.coil_m / (math.pi * s.wire_m**3)
    by_stress = 1.5 * shear / (0.45 * strength.wire_tensile_pa(s.wire_m))
    assert s.ratio == pytest.approx(max(by_stress, (s.free_m - 0.001) / 0.062))
    upper, lower = strength.seat_ratios(s, 0.010, (0.002, 0.003), S)
    hung = 0.5 * s.coil_m - 0.010
    assert upper == pytest.approx(6.0 * 1.5 * s.peak_n * hung / (2.0 * math.pi * 0.010) / 0.002**2 / 130e6)
    hung = 0.5 * s.coil_m - strength.COLLAR_M
    assert lower == pytest.approx(6.0 * 1.5 * s.peak_n * hung / (2.0 * math.pi * strength.COLLAR_M) / 0.003**2 / 130e6)
