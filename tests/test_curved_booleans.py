"""The common volume of curved solids against hand values (review minor 5 of Task 13e): `joint_scene.common_m3`, which
the assembly, access and strap checks judge clashes by, run on the host and in the app's image alike. Lengths in mm in the
hand values, the solids built in metres as the kit's are.

Hand values: two cylinders of radius r at right angles, axes crossing (Steinmetz): 16 r^3 / 3; two parallel ones of
radius r, axes d apart, length L: L (2 r^2 acos(d / 2r) - (d / 2) sqrt(4 r^2 - d^2)); a cylinder cut by a box whose face
is d from its axis: L (r^2 acos(d / r) - d sqrt(r^2 - d^2)); a wire of radius r swept round a quarter bend of radius R,
taken by a box round the bend: pi r^2 R pi / 2 (Pappus). Spheres are left out: OCC gives a wrong common volume for two
partly overlapping spheres on build123d 0.13 and 0.14 alike (see `common_m3`); no kit part is a sphere."""

import math
from typing import Final

import pytest

bd = pytest.importorskip("build123d")
from src.tools.fabrication.joint_scene import common_m3  # noqa: E402

M3_PER_MM3: Final[float] = 1e-9
R_MM: Final[float] = 10.0
RELATIVE: Final[float] = 1e-4  # OCC's booleans on these solids, as measured, are well inside this


def _mm3(volume_m3: float) -> float:
    return volume_m3 / M3_PER_MM3


def test_two_cylinders_at_right_angles_share_the_steinmetz_volume() -> None:
    # Arrange: r = 10 mm, 60 mm long, axes crossing at the origin
    a = bd.Cylinder(0.010, 0.060)
    b = bd.Cylinder(0.010, 0.060).rotate(bd.Axis.X, 90)
    # Act / Assert: 16 x 10^3 / 3 = 5333.33 mm3
    assert _mm3(common_m3(a, b)) == pytest.approx(16.0 * R_MM ** 3 / 3.0, rel=RELATIVE)
    assert 16.0 * R_MM ** 3 / 3.0 == pytest.approx(5333.33, abs=0.01)


def test_two_parallel_cylinders_a_radius_apart_share_their_lens() -> None:
    d_mm, length_mm = 10.0, 40.0
    a = bd.Cylinder(0.010, 0.040)
    b = bd.Cylinder(0.010, 0.040).moved(bd.Location((0.010, 0.0, 0.0)))
    lens = 2.0 * R_MM ** 2 * math.acos(d_mm / (2.0 * R_MM)) - 0.5 * d_mm * math.sqrt(4.0 * R_MM ** 2 - d_mm ** 2)
    assert _mm3(common_m3(a, b)) == pytest.approx(length_mm * lens, rel=RELATIVE)  # 4913.48 mm3


def test_a_cylinder_and_a_box_share_its_segment() -> None:
    d_mm, length_mm = 5.0, 40.0
    a = bd.Cylinder(0.010, 0.040)
    box = bd.Box(0.100, 0.050, 0.040).moved(bd.Location((0.0, 0.005 + 0.025, 0.0)))  # its near face 5 mm off the axis
    segment = R_MM ** 2 * math.acos(d_mm / R_MM) - d_mm * math.sqrt(R_MM ** 2 - d_mm ** 2)
    assert _mm3(common_m3(a, box)) == pytest.approx(length_mm * segment, rel=RELATIVE)  # 2456.74 mm3


def test_a_wire_swept_round_a_bend_shares_its_quarter_torus_with_a_box_round_the_bend() -> None:
    # Arrange: a 6 mm wire down 40 mm, round a 20 mm bend, then 40 mm along y (the nose leg's wire is swept so)
    wire_r, bend = 0.003, 0.020
    path = bd.Line((0.0, 0.0, 0.0), (0.0, 0.0, -0.040))
    path += bd.TangentArc((0.0, 0.0, -0.040), (0.0, bend, -0.040 - bend), tangent=(0.0, 0.0, -1.0))
    path += bd.Line((0.0, bend, -0.040 - bend), (0.0, 0.060, -0.040 - bend))
    wire = bd.sweep(bd.Plane((0.0, 0.0, 0.0), z_dir=(0.0, 0.0, -1.0)) * bd.Circle(wire_r), path=path)
    box = bd.Box(0.020, 0.030, 0.030).moved(bd.Location((0.0, 0.005, -0.055)))  # y -10..20, z -70..-40 mm
    # Act
    common = _mm3(common_m3(wire, box))
    # Assert: pi x 3^2 x (20 pi / 2) = 888.26 mm3, and the whole wire by Pappus
    assert common == pytest.approx(math.pi * 3.0 ** 2 * 20.0 * math.pi / 2.0, rel=RELATIVE)
    whole = math.pi * 3.0 ** 2 * (40.0 + 20.0 * math.pi / 2.0 + 40.0)
    assert _mm3(wire.volume) == pytest.approx(whole, rel=RELATIVE)
