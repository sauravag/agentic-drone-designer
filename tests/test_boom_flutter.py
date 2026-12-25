"""The rough flutter estimate of a tail on its boom, held against closed forms (pod and boom plan, Task 12)."""

import dataclasses
import math
import random
from typing import Any, Final

import numpy as np
import pytest
from scipy.linalg import eigh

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

    for case, count in (("g1", 3), ("g1_vtail", 2)):
        layout = flat_kit(case).layout
        panels = bf.tail_panels_of(layout.tail_surfaces, 0.0)
        assert len(panels) == count and sum(p.area_m2 for p in panels) == pytest.approx(
            sum(t.planform.area_m2 for t in layout.tail_surfaces))
        assert all(math.hypot(*p.normal) == pytest.approx(1.0) for p in panels)
        assert sum(p.normal[0] for p in panels if p.normal[1] > 1e-6) == pytest.approx(0.0, abs=1e-9)


# ------------------------------------------------------------------------------ g1_vtail by a model of its own ---
SHAPES: Final[tuple[int, ...]] = (1, 2, 3, 4, 5)  # powers of the way along the boom: the root's turn, then bending


def _g1_vtail() -> dict[str, Any]:
    """What the kit and the layout of g1_vtail say, without a line of `boom_flutter`."""
    from src.schemas.fabrication import DEFAULT_FABRICATION as s  # noqa: PLC0415
    from tests.test_nose_mount import packed  # noqa: PLC0415 (it loads the CAD kernel)
    p = packed("g1_vtail")
    tube, root = next(t.tube for t in p.kit.tubes if t.label == "TB-1"), p.kit.boom.stiffness
    second = math.pi / 64.0 * (tube.od_m**4 - tube.id_m**4)
    return {"ei": 70e9 * second, "gj": 5e9 * 2.0 * second, "root": root, "end_m": p.layout.tail_boom.x_end_m,
            "kg_m": tube.area_m2 * s.carbon_density_kg_m3 + 0.09, "tail": p.layout.tail_surfaces[0],
            "items": [i for i in p.result.mass_items if i.name != "TB-1" and i.cg_m[0] > root.at_m], "packed": p}


def _own_flutter_ms(g: dict[str, Any]) -> float:
    """Ritz: the boom's two bendings as polynomials and one twist, seen from the air by hand. A V-tail's right panel
    stands out to +y and up; its lift is square to it, up and to the left. A boom that turns by t takes a point at (y, z)
    by (-z t, y t)."""
    root, plan, lean = g["root"], g["tail"].planform, math.radians(g["tail"].dihedral_deg)
    long, reach = plan.x_ac_m - root.at_m, g["end_m"] - root.at_m
    n = 2 * len(SHAPES) + 1
    twist = 1.0 / (1.0 / root.twist_nm_rad + long / g["gj"])

    def share(x: float) -> float:
        return twist * (1.0 / root.twist_nm_rad + min(x, long) / g["gj"])

    def rows(x: float, y: float, z: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        place = np.array([(x / long) ** k for k in SHAPES])
        slope = np.array([k * x ** (k - 1) / long**k for k in SHAPES])
        none = np.zeros(len(SHAPES))
        return (np.r_[place, none, -z * share(x)], np.r_[none, place, y * share(x)], np.r_[slope, none, 0.0],
                np.r_[none, slope, 0.0])
    stiff, mass = np.zeros((n, n)), np.zeros((n, n))
    grid = np.linspace(0.0, reach, 4001)
    bent = np.array([k * (k - 1) * grid ** max(k - 2, 0) / long**k for k in SHAPES])
    one = g["ei"] * np.trapezoid(bent[:, None, :] * bent[None, :, :], grid)
    one[0, 0] += root.bending_nm_rad / long**2
    stiff[:5, :5], stiff[5:10, 5:10], stiff[-1, -1] = one, one, twist
    pieces = [(i.mass_kg, *i.cg_m, i.inertia_kgm2) for i in g["items"]]
    step = reach / 40
    pieces += [(g["kg_m"] * step, root.at_m + (k + 0.5) * step, 0.0, 0.0, np.zeros((3, 3))) for k in range(40)]
    for kg, x, y, z, own in pieces:
        across, up, sideways, upwards = rows(x - root.at_m, y, z)
        mass += kg * (np.outer(across, across) + np.outer(up, up))
        mass += own[2][2] * np.outer(sideways, sideways) + own[1][1] * np.outer(upwards, upwards)
        mass[-1, -1] += own[0][0] * share(x - root.at_m) ** 2
    squares, ways = eigh(stiff, mass)
    ways, omega = ways[:, :6], np.sqrt(squares[:6])
    aspect = 4.0  # a V-tail's, tip to tip, by sizing
    slope = 2.0 * math.pi * aspect / (2.0 + math.sqrt(aspect**2 + 4.0))  # Helmbold's without compressibility
    out, chord, area = plan.y_mac_m, plan.mac_m, 0.5 * plan.area_m2
    felt = []
    for side in (1.0, -1.0):
        across, up, sideways, upwards = rows(long, side * out * math.cos(lean), out * math.sin(lean))
        left, lift = -side * math.sin(lean), math.cos(lean)
        felt += [((left * across + lift * up) @ ways, (left * sideways + lift * upwards) @ ways)]
    for v in np.arange(20.0, 200.0, 0.5):
        push = 0.5 * SEA * v**2 * area * slope
        k, c = np.diag(omega**2), np.diag(0.02 * omega)
        for moved, sloped in felt:
            behind = moved + 0.5 * chord * sloped
            k = k + push * np.outer(moved, sloped)
            c = c + push / v * (np.outer(moved, behind) + 0.25 * chord * np.outer(behind, sloped))
        if np.linalg.eigvals(np.block([[np.zeros((6, 6)), np.eye(6)], [-k, -c]])).real.max() > 0.0:
            return float(v)
    return math.inf


def test_g1_vtail_flutters_where_a_model_of_its_own_says() -> None:
    """The V-tail's panels: which way each one's lift points, how high it acts, and which way a twist takes it."""
    g = _g1_vtail()
    root = g["root"]
    boom = FlexibleBoom(root.at_m, g["end_m"], g["ei"], g["gj"], g["kg_m"], root.bending_nm_rad, root.twist_nm_rad)
    panels = bf.tail_panels_of((g["tail"],), 0.0)
    found = bf.boom_flutter(boom, g["items"], panels, SEA, 25.0).speed_ms
    want = _own_flutter_ms(g)
    assert 60.0 < want < 130.0 and found == pytest.approx(want, rel=0.04)

    def with_panels(**changed: Any) -> float:
        turned = tuple(dataclasses.replace(q, **{k: f(q) for k, f in changed.items()}) for q in panels)
        return bf.boom_flutter(boom, g["items"], turned, SEA, 25.0).speed_ms or math.inf
    assert with_panels(normal=lambda q: (-q.normal[0], q.normal[1])) > 1.2 * want
    assert with_panels(z_m=lambda q: 0.0) > 1.2 * want


def test_the_signs_of_panels_and_twist() -> None:
    g = _g1_vtail()
    right, left = bf.tail_panels_of((g["tail"],), 0.0)
    assert right.y_m > 0.0 > left.y_m and right.z_m == left.z_m > 0.0
    assert right.normal[0] < 0.0 < left.normal[0] and right.normal[1] == left.normal[1] > 0.0
    across, up = bf._System(BOOM, (), (FLAT,)).moves(1.1, 0.03, 0.05)  # at the tail, a turn from y towards z
    assert across[-1] == pytest.approx(-0.05) and up[-1] == pytest.approx(0.03)
