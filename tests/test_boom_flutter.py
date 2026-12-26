"""The rough flutter estimate of a tail on its boom, held against closed forms (pod and boom plan, Task 12)."""

import dataclasses
import math
import random
from typing import Final

import numpy as np
import pytest

from src.tools.aero_cad.mass_properties import MassItem, point_item
from src.tools.structures import boom_flutter as bf
from src.tools.structures.boom_flutter import FlexibleBoom, TailPanel

EI, GJ, L = 380.0, 54.0, 0.5
SEA: Final[float] = 1.225
STIFF: Final[float] = 1e9
BOOM: Final[FlexibleBoom] = FlexibleBoom(0.6, 0.6 + L, EI, GJ, 0.1, STIFF, STIFF)
LIGHT: Final[FlexibleBoom] = dataclasses.replace(BOOM, kg_m=1e-6)
FLAT: Final[TailPanel] = TailPanel(1.1, 0.0, 0.0, (0.0, 1.0), 0.04, 0.1, 4.0)


def _solid(kg: float, x: float, z: float, own: float) -> MassItem:
    return MassItem("tail", kg, (x, 0.0, z), ((own, 0.0, 0.0), (0.0, own, 0.0), (0.0, 0.0, own)))


def test_a_bare_tube_swings_as_the_textbook_says() -> None:
    """A cantilever's first two swings: 3.516 and 22.03 over the length squared, each both ways."""
    still = bf.boom_flutter(BOOM, (), (), SEA, 25.0).still_hz
    unit = math.sqrt(EI / 0.1) / L**2 / math.tau
    assert still == pytest.approx([3.516 * unit] * 2 + [22.03 * unit] * 2, rel=2e-3)


def test_a_mass_on_a_light_boom_and_a_soft_root() -> None:
    item = point_item("m", 0.1, (0.6 + L, 0.0, 0.0))
    first = bf.boom_flutter(LIGHT, (item,), (), SEA, 25.0).still_hz[0]
    assert first == pytest.approx(math.sqrt(3.0 * EI / (0.1 * L**3)) / math.tau, rel=1e-3)
    soft = dataclasses.replace(LIGHT, root_bending_nm_rad=1500.0)
    give = L**3 / (3.0 * EI) + L**2 / 1500.0
    assert bf.boom_flutter(soft, (item,), (), SEA, 25.0).still_hz[0] == pytest.approx(
        1.0 / math.sqrt(0.1 * give) / math.tau, rel=1e-3)


def test_twist_is_root_and_boom_in_a_row() -> None:
    """A wheel on the boom's axis only twists slowly here."""
    wheel = MassItem("wheel", 1e-4, (0.6 + L, 0.0, 0.0), ((0.002, 0.0, 0.0), (0.0, 1e-9, 0.0), (0.0, 0.0, 1e-9)))
    soft = dataclasses.replace(LIGHT, root_twist_nm_rad=250.0)
    kt = 1.0 / (1.0 / 250.0 + L / GJ)
    got = bf.boom_flutter(soft, (wheel,), (FLAT,), SEA, 25.0).still_hz
    assert min(abs(hz - math.sqrt(kt / 0.002) / math.tau) for hz in got) < 0.05


def _by_hand_ms(kg: float, own: float, panel: TailPanel) -> float:
    """The two movements of a mass at the end of a weightless boom, its height w and slope s, with the panel's lift, by
    Routh's rule for a fourth-degree equation: growth starts where a1 a2 a3 = a3^2 + a1^2 a4."""
    k0 = np.linalg.inv(np.array([[L**3 / (3 * EI), L**2 / (2 * EI)], [L**2 / (2 * EI), L / EI]]))
    lift = panel.area_m2 * panel.slope_per_rad
    # one hundredth of the critical damping of each of the two swings
    root = np.diag([kg**-0.5, own**-0.5])
    squares, ways = np.linalg.eigh(root @ k0 @ root)
    c0 = np.linalg.inv(root) @ ways @ np.diag(0.02 * np.sqrt(squares)) @ ways.T @ np.linalg.inv(root)
    for v in np.arange(1.0, 200.0, 0.05):
        q, c = 0.5 * SEA * v * v, panel.chord_m
        (k11, k12), (k21, k22) = k0 + q * lift * np.array([[0.0, 1.0], [0.0, 0.0]])
        # the lift at a quarter of the chord by the speed at three quarters; a turn's own lift, c / 4 of it, there
        (c11, c12), (c21, c22) = c0 + q * lift / v * np.array([[1.0, c / 2 + c / 4], [0.0, c / 2 * c / 4]])
        # (kg p^2 + c11 p + k11)(own p^2 + c22 p + k22) - (c12 p + k12)(c21 p + k21) = 0
        a0, a1 = kg * own, kg * c22 + own * c11
        a2 = kg * k22 + own * k11 + c11 * c22 - c12 * c21
        a3 = c11 * k22 + c22 * k11 - c12 * k21 - c21 * k12
        a4 = k11 * k22 - k12 * k21
        a1, a2, a3, a4 = (a / a0 for a in (a1, a2, a3, a4))
        if min(a1, a2, a3, a4) <= 0.0 or a1 * a2 * a3 <= a3**2 + a1**2 * a4:
            return float(v)
    return math.inf


def test_the_flutter_speed_of_a_mass_on_a_weightless_boom_by_hand() -> None:
    """300 random booms' ends against Routh's rule, with one that turns as slowly as it swings among them."""
    rng, found = random.Random(12), 0
    for _ in range(300):
        kg, own = rng.uniform(0.03, 0.3), 10 ** rng.uniform(-3.6, -2.0)
        panel = dataclasses.replace(FLAT, area_m2=rng.uniform(0.02, 0.15), chord_m=rng.uniform(0.08, 0.16))
        # the wheel's own inertia about the boom is made too great for twist to matter
        item = MassItem("tail", kg, (0.6 + L, 0.0, 0.0), ((1.0, 0.0, 0.0), (0.0, own, 0.0), (0.0, 0.0, 1.0)))
        want = _by_hand_ms(kg, own, panel)
        got = bf.boom_flutter(LIGHT, (item,), (panel,), SEA, 25.0).speed_ms
        if want > 199.0:
            assert got is None or got > 197.0
        else:
            found += 1
            assert got == pytest.approx(want, abs=1.2), (kg, own, panel)
    assert found > 30


def test_a_fin_ties_twist_to_bending_and_a_softer_root_flutters_sooner() -> None:
    fin = TailPanel(1.1, 0.0, 0.11, (-1.0, 0.0), 0.037, 0.16, 2.5)
    tail = _solid(0.1, 1.12, 0.05, 2e-4)
    speeds = []
    for share in (1.0, 0.25):
        root = dataclasses.replace(BOOM, root_bending_nm_rad=1500.0 * share, root_twist_nm_rad=250.0 * share)
        speeds += [bf.boom_flutter(root, (tail,), (FLAT, fin), SEA, 25.0).speed_ms or math.inf]
    assert speeds[1] < speeds[0]


def test_the_lift_a_bent_boom_keeps_by_hand() -> None:
    """The tail's lift bends the boom, and its slope takes some of the angle away: 1 / (1 + q S a L^2 / 2 EI)."""
    kept = bf.boom_flutter(LIGHT, (point_item("m", 0.1, (1.1, 0.0, 0.0)),), (FLAT,), SEA, 25.0).lift_kept
    assert kept == pytest.approx(1.0 / (1.0 + 0.5 * SEA * 25.0**2 * 0.04 * 4.0 * L**2 / (2.0 * EI)), rel=1e-4)
    assert bf.boom_flutter(BOOM, (), (), SEA, 25.0).lift_kept == 1.0


def test_the_estimate_says_what_it_cannot_see() -> None:
    said = " ".join(bf.__doc__.split())
    assert "commonest flutter" in said and "an order of magnitude, not a margin" in said


def test_the_panels_of_a_real_tail() -> None:
    from tests.pod_fixtures import flat_kit  # noqa: PLC0415 (it loads the CAD kernel)

    for case, count in (("g1", 3),):
        layout = flat_kit(case).layout
        panels = bf.tail_panels_of(layout.tail_surfaces, 0.0)
        assert len(panels) == count and sum(p.area_m2 for p in panels) == pytest.approx(
            sum(t.planform.area_m2 for t in layout.tail_surfaces))
        assert all(math.hypot(*p.normal) == pytest.approx(1.0) for p in panels)
        assert sum(p.normal[0] for p in panels if p.normal[1] > 1e-6) == pytest.approx(0.0, abs=1e-9)


def test_the_signs_of_panels_and_twist() -> None:
    """Task 13g: on the round g1_epp_hand's V-tail (the flat g1_vtail, the one whose boom flutter was modelled, is
    retired)."""
    from src.tools.aero_cad.layout import layout_from_sizing  # noqa: PLC0415
    from tests.pod_fixtures import closed_design  # noqa: PLC0415 (it loads the CAD kernel)
    (tail,) = layout_from_sizing(closed_design("g1_epp_hand")[0]).tail_surfaces
    right, left = bf.tail_panels_of((tail,), 0.0)
    assert right.y_m > 0.0 > left.y_m and right.z_m == left.z_m > 0.0
    assert right.normal[0] < 0.0 < left.normal[0] and right.normal[1] == left.normal[1] > 0.0
    across, up = bf._System(BOOM, (), (FLAT,)).moves(1.1, 0.03, 0.05)  # at the tail, a turn from y towards z
    assert across[-1] == pytest.approx(-0.05) and up[-1] == pytest.approx(0.03)
