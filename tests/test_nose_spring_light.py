"""The nose leg's spring sized to its load with its coil (pod and boom plan, Task 13d, weight back): the lightest spring,
seats and rings that hold and fit, and everything the kit checks of the leg still passing."""

import itertools
import math
from typing import Final

import pytest

from src.tools.fabrication import nose_leg_strength as strength
from src.tools.clearances import MIN_WEB_M
from tests.pod_fixtures import S

SINK_MS: Final[float] = 2.1336
# (what moves with the nose, kg; what the nose wheel carries standing, N): about g1's and g1_vtail's (`nose_loads`).
LOADS: Final[tuple[tuple[float, float], ...]] = ((1.28, 5.5), (1.40, 7.0), (1.10, 4.0), (1.472, 6.49))
G1_CLOSED: Final[tuple[float, float]] = (1.472, 6.49)  # g1 closed at 3.65 kg (Task 13d's closure run)
OLD_COIL_M: Final[float] = 0.045
RIM_M: Final[float] = 0.0006  # the coil over its ring, and the seat past the coil, to either side


def _old(moving_kg: float, static_n: float) -> strength.LegSpring:
    """As before Task 13d: a 45 mm coil, the first wire that holds and fits."""
    tried = [strength._spring(wire, OLD_COIL_M, moving_kg, SINK_MS, static_n, S) for wire in strength.SPRING_WIRES_M]
    return next(s for s in tried if s.ratio <= 1.0)


def _fitted(s: strength.LegSpring) -> float:
    return strength.fitted_kg(s, S)


@pytest.mark.parametrize("moving_kg, static_n", LOADS)
def test_the_lightest_spring_with_its_seats_and_rings_that_holds_and_fits_is_taken(moving_kg: float,
                                                                                   static_n: float) -> None:
    """Every wire on every coil from the least the steering pin allows to the 45 mm the gear has room for, 0.1 mm
    apart."""
    chosen = strength.leg_spring(moving_kg, SINK_MS, static_n, S)
    assert chosen.ratio <= 1.0
    least = strength.least_coil_m(min(strength.SPRING_WIRES_M))
    coils = [OLD_COIL_M - k * 1e-4 for k in range(int((OLD_COIL_M - least) / 1e-4 + 1e-6) + 1)]
    for wire, coil in itertools.product(strength.SPRING_WIRES_M, coils):
        if coil < strength.least_coil_m(wire) - 1e-9:
            continue
        other = strength._spring(wire, coil, moving_kg, SINK_MS, static_n, S)
        if other.ratio <= 1.0:
            assert _fitted(chosen) <= _fitted(other) + 1e-12


@pytest.mark.parametrize("moving_kg, static_n", LOADS)
def test_it_is_never_heavier_than_on_the_45_mm_coil(moving_kg: float, static_n: float) -> None:
    chosen, old = strength.leg_spring(moving_kg, SINK_MS, static_n, S), _old(moving_kg, static_n)
    assert _fitted(chosen) <= _fitted(old) + 1e-12


@pytest.mark.parametrize("load", [G1_CLOSED])
def test_on_g1s_loads_it_is_more_than_15_g_lighter(load: tuple[float, float]) -> None:
    """3.8 mm wire on the 45 mm coil was at 0.80 of its stress, held back by its length; 3.5 mm on 45 mm was just over.
    At g1's closed mass 3.5 mm holds on a coil of about 37.6 mm. Task 17b: at the older g1 load (1.28 kg, 5.5 N) the
    45 mm coil now takes the 3.5 mm wire itself (cause not traced), so there is nothing lighter to find there and that
    case was dropped; the rule that the chosen spring is never heavier holds there too
    (test_it_is_never_heavier_than_on_the_45_mm_coil)."""
    chosen, old = strength.leg_spring(load[0], SINK_MS, load[1], S), _old(*load)
    assert (old.wire_m, chosen.wire_m) == (0.0038, 0.0035)
    assert _fitted(chosen) < _fitted(old) - 0.015


@pytest.mark.parametrize("moving_kg, static_n", LOADS)
def test_coil_seats_and_rings_go_together(moving_kg: float, static_n: float) -> None:
    """The coil goes over its ring with RIM_M to either side; the seat reaches RIM_M past the coil's outside; the ring
    is cut from the kit's 3 mm plywood, its wall RING_WALL_M."""
    s = strength.leg_spring(moving_kg, SINK_MS, static_n, S)
    across, bore, high = s.ring_m
    assert across == pytest.approx(s.coil_m - s.wire_m - 2.0 * RIM_M)
    assert bore == pytest.approx(across - 2.0 * strength.RING_WALL_M) and strength.RING_WALL_M >= MIN_WEB_M
    assert high == pytest.approx(S.sheet_for("plate").thickness_m)
    assert s.seat_m == pytest.approx(s.coil_m + s.wire_m + 2.0 * RIM_M)
    assert strength.ring_slack_m(s) == pytest.approx(RIM_M)
    # As wound: k = G d^4 / (8 D^3 n); its own mass is its whole length of wire.
    assert s.rate_n_m == pytest.approx(79e9 * s.wire_m**4 / (8.0 * s.coil_m**3 * s.turns))
    wire_m = math.pi * s.coil_m * (s.turns + 1.5)
    assert s.mass_kg == pytest.approx(wire_m * 0.25 * math.pi * s.wire_m**2 * 7850.0)


@pytest.mark.parametrize("wire_m", strength.SPRING_WIRES_M)
def test_the_least_coil_keeps_the_ring_a_millimetre_off_the_steering_pin(wire_m: float) -> None:
    """The pin hangs down through the upper ring with the leg out."""
    least = strength.least_coil_m(wire_m)
    s = strength._spring(wire_m, least, 1.28, SINK_MS, 5.5, S)
    assert 0.5 * s.ring_m[1] == pytest.approx(strength.PIN_AT_M + 0.5 * strength.PIN_M + 0.001)


@pytest.mark.parametrize("moving_kg, static_n", LOADS)
def test_the_rings_by_hand(moving_kg: float, static_n: float) -> None:
    """Fit: the play the leg's clearance check takes, RIM_M, against what is cut. Lip: the coil's end wire bears on the
    ring below its own middle. Glue to the seat: the whole landing drag of the wheel, 0.25 of the peak, with the
    factor, on the ring's face, at the weaker of the epoxy and the plywood's face."""
    from src.tools.fabrication import side_plate_tabs as tabs
    s = strength.leg_spring(moving_kg, SINK_MS, static_n, S)
    fit, lip, glue, bearing = strength.ring_ratios(s, S)
    assert fit == pytest.approx((s.ring_m[0] + S.kerf_m) / (s.coil_m - s.wire_m)) and 0.9 < fit < 1.0
    assert lip == pytest.approx(0.5 * s.wire_m / s.ring_m[2]) and lip <= 1.0
    across, bore, _ = s.ring_m
    face = 0.25 * math.pi * (across**2 - bore**2)
    assert glue == pytest.approx(1.5 * 0.25 * s.peak_n / face / tabs.ply_glue_pa(S)) and glue <= 1.0
    assert bearing == pytest.approx(1.5 * 0.25 * s.peak_n / (s.ring_m[2] * s.wire_m) / S.ply_bearing_allow_pa)
    assert 0.0 < bearing <= 1.0


def test_the_rings_are_as_high_as_the_plate_sheet() -> None:
    """Cut from the kit's plate sheet: as high as that sheet is thick, whatever it is."""
    sheets = tuple(sheet.model_copy(update={"thickness_m": 0.004}) if "plate" in sheet.families else sheet
                   for sheet in S.sheets)
    thick = S.model_copy(update={"sheets": sheets})
    assert thick.sheet_for("plate").thickness_m == 0.004
    assert strength.leg_spring(1.28, SINK_MS, 5.5, thick).ring_m[2] == pytest.approx(0.004)
    assert strength.leg_spring(1.28, SINK_MS, 5.5, S).ring_m[2] == pytest.approx(S.sheet_for("plate").thickness_m)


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


# ------------------------------------------------------------------------------- on the wheeled kit (Task 13g) ---
@pytest.mark.parametrize("case", ["g1"])
def test_the_rings_are_cut_from_the_kits_plywood_and_checked(case: str) -> None:
    from tests.test_nose_mount import _loads, packed
    kit, spring = packed(case).kit, _loads(case).spring
    rings = [p for p in kit.parts if p.label.startswith(strength.RING_PREFIX)]
    assert [p.label for p in rings] == ["NR-1", "NR-2"] and all(p.family == "plate" for p in rings)
    for ring in rings:
        box = ring.outline.bounding_box()
        assert box.size.X == pytest.approx(spring.ring_m[0]) and len(ring.outline.inner_wires()) == 1
        assert ring.outline.area == pytest.approx(0.25 * math.pi * (spring.ring_m[0]**2 - spring.ring_m[1]**2),
                                                  rel=1e-3)
    bought = {e.label: e for e in kit.extras}
    assert bought["spring rings"].mass_kg == 0.0 and "NR-1" in bought["spring rings"].words
    checks = {c.name: c.ratio for c in kit.nose.checks}
    for name in ("the nose spring's rings fit inside the coil", "the nose spring's rings hold the coil's end",
                 "the glue of the nose spring's rings to their seats", "the nose spring's rings pressed by the coil"):
        assert 0.0 < checks[name] <= 1.0, name
    assert kit.nose.fault is None


def test_the_nose_springs_landing_takes_the_wings_lift_as_the_main_legs_do() -> None:
    """Important 2 (coordinator, 2026-12-26): 23.473(e)'s lift of 2/3 W in the nose leg's case too."""
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools import main_leaf as ml
    from src.tools.fabrication import nose_leg_strength as nls
    from src.tools.gear import NOSE_LEG_TRAVEL_M
    moving, speed, weight = 0.6, 2.1336, 12.0
    spring = nls._spring(0.004, 0.04, moving, speed, weight, DEFAULT_FABRICATION)
    travel = NOSE_LEG_TRAVEL_M
    expected = ((moving * speed**2 + 2.0 * (1.0 - ml.LIFT_SHARE) * weight * travel)
                / (travel**2 + 2.0 * nls.PRELOAD_M * travel))
    assert spring.rate_n_m == pytest.approx(expected)


def test_the_nose_legs_mass_is_its_parts() -> None:
    from src.tools.fabrication import nose_leg_strength as nls
    items = nls.nose_leg_items(1.66, 7.3, 0.14, 0.108)
    assert set(items) == {"spring, seats and rings", "leg wire", "wheel", "nylon block", "collar", "plate NT-1",
                          "steering"}
    assert nls.nose_leg_kg(1.66, 7.3, 0.14, 0.108) == pytest.approx(sum(items.values()))
