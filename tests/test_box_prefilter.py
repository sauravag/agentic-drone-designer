"""An exact pre-filter before the solid booleans of the assembly and access checks (Task 13e, fix round 1).

Two solids share no more volume than their bounding boxes do, so a pair whose boxes overlap by at most CLASH_M3 cannot
clash and the boolean is skipped (`joint_scene.may_clash`). Tested on the function itself (fix round 2): over random
plates and tubes, what a kit is made of, moved by random offsets, the common volume never exceeds the boxes' overlap, so
the filter never skips a pair that clashes."""

import random
from typing import Final

import pytest

bd = pytest.importorskip("build123d")
from src.tools.fabrication.joint_scene import CLASH_M3, common_m3, may_clash, overlap_m3  # noqa: E402

SEED: Final[int] = 1351
PAIRS: Final[int] = 150


def test_the_overlap_of_two_boxes() -> None:
    a = bd.Box(1.0, 1.0, 1.0).bounding_box()  # centred: -0.5..0.5
    b = bd.Box(1.0, 1.0, 1.0).moved(bd.Location((0.5, 0.0, 0.0))).bounding_box()
    assert overlap_m3(a, b) == pytest.approx(0.5)
    assert overlap_m3(a, b, (-0.5, 0.0, 0.0)) == pytest.approx(0.0)
    assert overlap_m3(a, b, (0.5, 0.0, 0.0)) == pytest.approx(1.0)


def _solid(rnd: random.Random) -> "bd.Shape":
    """A plate or a tube's solid, what a kit is made of, 2 to 60 mm, turned and placed within 50 mm. No spheres: the
    app's image (build123d 0.14) gives the whole of one sphere as its common volume with another it only partly meets
    (pair 91 of this seed: 13.16 cm3, more than the other sphere's 6.10 cm3), a boolean fault the filter cannot cause."""
    size = [rnd.uniform(0.002, 0.060) for _ in range(3)]
    shape = rnd.choice([lambda: bd.Box(*size), lambda: bd.Cylinder(0.5 * size[0], size[1])])()
    turn = bd.Rotation(*(rnd.uniform(0.0, 90.0) for _ in range(3)))
    return shape.moved(bd.Location(tuple(rnd.uniform(-0.025, 0.025) for _ in range(3))) * turn)


def test_the_filter_never_skips_a_pair_that_clashes() -> None:
    # Arrange
    rnd = random.Random(SEED)
    clashing = 0
    for _ in range(PAIRS):
        a, b = _solid(rnd), _solid(rnd)
        by = tuple(rnd.uniform(-0.01, 0.01) for _ in range(3))
        # Act
        common = common_m3(a.moved(bd.Location(by)), b)
        # Assert: the solids share no more than their boxes, so a pair the filter skips does not clash
        assert common <= overlap_m3(a.bounding_box(), b.bounding_box(), by) + 1e-12
        if not may_clash(a.bounding_box(), b.bounding_box(), by):
            assert common <= CLASH_M3
        clashing += common > CLASH_M3
    assert clashing > 10  # the random pairs do clash, often enough to mean something
