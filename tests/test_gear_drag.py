"""Landing gear drag (pod and boom plan, Task 13c): legs, wheels and a blunt nose's spring in the open, on every design
that takes off from a runway, round or flat; none on a hand launch or a vertical one."""

import math
from typing import Final

import pytest

from src.tools import gear_drag as gd
from src.tools.gear import GearInputs, PropellerDisc, landing_gear
from src.tools.sizing.aero_model import parasite_drag_coefficient
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, PodShape

RHO: Final[float] = 1.2
MU: Final[float] = 1.8e-5
SPEED: Final[float] = 17.0
G0: Final[float] = 9.80665
FLAT = PodShape.flat(0.116, 0.107, 0.745, NOSE_LENGTH_M)


def _gear(pod: PodShape, prop_x: float = -0.01):
    return landing_gear(GearInputs("runway", pod, 0.157, 1.878, 0.30, PropellerDisc(prop_x, 0.0, 0.33)))


def test_the_wire_coefficient_is_wieselsbergers() -> None:
    """NACA TN 84 (1922), Fig. 1 and p. 7: about 0.95 from Re 1,000 to 3,000, 1.2 from 15,000 to 180,000."""
    assert gd.wire_cd(1500.0) == pytest.approx(0.95) and gd.wire_cd(2e4) == pytest.approx(1.2)
    assert 0.95 < gd.wire_cd(8000.0) < 1.2 and gd.wire_cd(10.0) == pytest.approx(0.95)
    for basis in (gd.WIRE_CD_BASIS, gd.WHEEL_CD_BASIS):
        assert "Hoerner" in basis and "could not be read" in basis
    assert "NACA TN 84" in gd.WIRE_CD_BASIS and "Report 485" in gd.WHEEL_CD_BASIS


def test_a_wheel_grows_with_the_square_root_of_the_mass() -> None:
    """Through Du-Bro's 4.00 in (102 mm, 29.2 mm wide) wheel tested to 22 kg; about the kit's 40 mm at 3.5 kg."""
    across, wide = gd.main_wheel_m(22.0)
    assert (across, wide) == pytest.approx((0.102, 0.0292))
    assert gd.main_wheel_m(5.5)[0] == pytest.approx(0.051)
    assert 0.039 < gd.main_wheel_m(3.5)[0] < 0.042


def test_a_main_leg_is_sized_by_the_nose_legs_bending_rule() -> None:
    """Each takes half the weight times 2.25 (14 CFR 23.499) at its end, with the kit's factor 1.5."""
    weight, long = 3.65 * G0, 0.30
    moment = 1.5 * 2.25 * 0.5 * weight * long
    wire = gd.main_leg_wire_m(weight, long)
    assert 32.0 * moment / (math.pi * wire**3) == pytest.approx(gd.wire_strength_pa(wire), rel=1e-6)


def test_no_wheels_no_drag() -> None:
    for launch in ("hand", "vertical"):
        gear = landing_gear(GearInputs(launch, FLAT, 0.157, 1.878, 0.30, PropellerDisc(-0.01, 0.0, 0.33)))
        assert gd.sizing_gear_drag_m2(launch, gear, FLAT, 3.65, SPEED, RHO, MU) == 0.0


def test_a_blunt_flat_nose_counts_its_spring_seats_and_collar() -> None:
    gear = _gear(FLAT)
    found = gd.gear_drag(gear, FLAT, 3.65, SPEED, RHO, MU)
    names = [t.name for t in found.terms]
    assert names == ["main legs", "main wheels", "nose wheel", "nose leg wire", "spring coil", "spring seats",
                     "spring collar"]
    for term in found.terms:
        assert 0.0 <= term.low_m2 <= term.area_m2 <= term.high_m2, term.name
    assert found.area_m2 == pytest.approx(sum(t.area_m2 for t in found.terms))
    assert found.high_m2 == pytest.approx(sum(t.high_m2 for t in found.terms) / (1.0 - 0.44))
    legs = found.terms[0]
    wire = gd.main_leg_wire_m(3.65 * G0, gd.main_leg_m(gear, FLAT))
    assert legs.area_m2 == pytest.approx(2.0 * wire * gd.main_leg_m(gear, FLAT)
                                         * gd.wire_cd(RHO * SPEED * wire / MU))
    across, wide = gd.main_wheel_m(3.65)
    assert found.terms[1].area_m2 == pytest.approx(2.0 * 0.35 * across * wide)
    assert found.terms[2].area_m2 == pytest.approx(0.35 * 0.040 * 0.015)


def test_a_round_pod_has_a_plain_nose_leg() -> None:
    pod = PodShape.round_pod(0.162, 0.809)
    found = gd.gear_drag(_gear(pod), pod, 3.2, SPEED, RHO, MU)
    assert [t.name for t in found.terms] == ["main legs", "main wheels", "nose wheel", "nose leg wire"]
    assert found.area_m2 > 0.0


def test_sizing_books_it_outside_the_misc_factor() -> None:
    pod = FLAT
    base = parasite_drag_coefficient(0.29, 0.05, 0.010, pod, 8e5, (), 0, 0.0)
    more = parasite_drag_coefficient(0.29, 0.05, 0.010, pod, 8e5, (), 0, 0.0, gear_drag_m2=0.002)
    assert more - base == pytest.approx(0.002 / 0.29)
