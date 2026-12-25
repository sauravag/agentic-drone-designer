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
    """Each takes half the weight times 2.25 (14 CFR 23.499) at its wheel, with the kit's factor 1.5; the lever of that
    push up is the leg's offset across the pod, not its length."""
    weight, lever = 3.65 * G0, 0.22
    moment = 1.5 * 2.25 * 0.5 * weight * lever
    wire = gd.main_leg_wire_m(weight, lever)
    assert 32.0 * moment / (math.pi * wire**3) == pytest.approx(gd.wire_strength_pa(wire), rel=1e-6)
    gear = _gear(FLAT)
    track = max(abs(c.y_m) for c in gear.contacts if not c.steerable)
    assert gd.main_leg_lever_m(gear, FLAT) == pytest.approx(track - 0.5 * FLAT.width_m)


def test_no_wheels_no_drag() -> None:
    for launch in ("hand", "vertical"):
        gear = landing_gear(GearInputs(launch, FLAT, 0.157, 1.878, 0.30, PropellerDisc(-0.01, 0.0, 0.33)))
        assert gd.sizing_gear_drag_m2(launch, gear, FLAT, 3.65, SPEED, RHO, MU) == 0.0


def test_a_blunt_flat_nose_counts_its_spring_seats_and_collar() -> None:
    gear = _gear(FLAT)
    found = gd.gear_drag(gear, FLAT, 3.65, SPEED, RHO, MU)
    names = [t.name for t in found.terms]
    assert names == ["main legs", "main wheels", "nose wheel", "nose leg wire", "spring coil", "spring seats",
                     "spring collar", "leg wire and pin in the coil"]
    for term in found.terms:
        assert 0.0 <= term.low_m2 <= term.area_m2 <= term.high_m2, term.name
    assert found.area_m2 == pytest.approx(sum(t.area_m2 for t in found.terms))
    assert found.outer_bound_m2 == pytest.approx(sum(t.high_m2 for t in found.terms) / (1.0 - 0.44))
    legs = found.terms[0]
    wire = gd.main_leg_wire_m(3.65 * G0, gd.main_leg_lever_m(gear, FLAT))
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


def _spring():
    from src.tools.fabrication.nose_leg_strength import leg_spring
    from src.schemas.fabrication import DEFAULT_FABRICATION
    return leg_spring(0.40 * 3.65, 2.1336, 0.18 * 3.65 * G0, DEFAULT_FABRICATION)


def test_the_coil_counts_its_turns_as_rings_in_cross_flow() -> None:
    """Cross-flow on a ring of the wire: the push on each piece goes with the square of the stream's share across it,
    sin^2; round the ring that is pi D / 2 of wire at full stream, pi / 4 of the 2 D a turn shows."""
    from src.tools.fabrication.nose_leg_strength import END_TURNS
    found = {t.name: t for t in gd.gear_drag(_gear(FLAT), FLAT, 3.65, SPEED, RHO, MU).terms}
    s = _spring()
    cd = gd.wire_cd(RHO * SPEED * s.wire_m / MU)
    rings = 0.5 * math.pi * cd * s.coil_m * s.wire_m * (s.turns + END_TURNS)
    assert found["spring coil"].area_m2 == pytest.approx(min(rings, 1.2 * (s.coil_m + s.wire_m) * s.free_m))


def test_the_nose_leg_wire_is_the_one_the_kit_builds() -> None:
    """The kit takes 5 to 7 mm (`LEG_WIRES_M`); sizing counts the thinnest it builds, the thickest as the high end."""
    from src.tools.fabrication.nose_leg_strength import LEG_WIRES_M
    term = next(t for t in gd.gear_drag(_gear(FLAT), FLAT, 3.65, SPEED, RHO, MU).terms if t.name == "nose leg wire")
    long = gd.NOSE_OPEN_WIRE_M
    thin, thick = LEG_WIRES_M[0], LEG_WIRES_M[-1]
    assert term.area_m2 == pytest.approx(gd.wire_cd(RHO * SPEED * thin / MU) * thin * long)
    assert term.high_m2 == pytest.approx((gd.wire_cd(RHO * SPEED * thick / MU) + 0.05) * thick * long)


def test_the_wire_and_pin_inside_the_open_coil_are_counted() -> None:
    """The coil is mostly open: the leg's wire between the seats and the steering pin under the block stand in the
    stream. The low end shields them by the coil's closed share."""
    from src.tools.fabrication.nose_leg_strength import LEG_WIRES_M, PIN_M, PRELOAD_M
    s = _spring()
    term = next(t for t in gd.gear_drag(_gear(FLAT), FLAT, 3.65, SPEED, RHO, MU).terms
                if t.name == "leg wire and pin in the coil")
    wire = LEG_WIRES_M[0]
    inside = s.free_m - PRELOAD_M
    area = (gd.wire_cd(RHO * SPEED * wire / MU) * wire * inside
            + gd.wire_cd(RHO * SPEED * PIN_M / MU) * PIN_M * gd.PIN_IN_COIL_M)
    assert term.area_m2 == pytest.approx(area)
    closed = s.wire_m * (s.turns + 1.5) / s.free_m
    assert term.low_m2 == pytest.approx((1.0 - closed) * area, rel=0.06)
    assert 0.5 < 1.0 - closed < 0.8  # about 65 % open


def test_the_constants_are_the_kits_own() -> None:
    from src.tools.fabrication import nose_leg_parts, nose_leg_strength
    assert gd.NOSE_AXLE_END_M is nose_leg_strength.AXLE_END_M
    assert nose_leg_parts.AXLE_END_M is nose_leg_strength.AXLE_END_M
    assert gd.COLLAR_ACROSS_M == 2.0 * nose_leg_strength.COLLAR_M
    from src.tools.aero_cad.nose_gear import ARM_M, LOWER_BLOCK_M, UPPER_SEAT_M
    under_block = nose_leg_parts.PIN_LENGTH_M - nose_leg_parts.PIN_IN_CLAMP_M - LOWER_BLOCK_M
    assert gd.PIN_IN_COIL_M == pytest.approx(under_block - UPPER_SEAT_M) and ARM_M
    assert gd.PIN_IN_COIL_M is nose_leg_strength.PIN_IN_COIL_M  # derived from the leg's geometry, no literal
    assert ARM_M is nose_leg_strength.ARM_M and nose_leg_parts.PIN_END_M is nose_leg_strength.PIN_END_M


def test_the_outer_bound_is_labelled_and_nothing_sizes_on_it() -> None:
    """Task 13f: the stacked worst cases over 0.56 are an outer bound only."""
    found = gd.gear_drag(_gear(FLAT), FLAT, 3.65, SPEED, RHO, MU)
    assert not hasattr(found, "high_m2")
    assert found.outer_bound_m2 > found.area_m2
    assert "outer bound" in gd.OUTER_BOUND_BASIS and "nothing sizes" in gd.OUTER_BOUND_BASIS


def test_the_wire_in_the_coil_takes_the_thickest_wire_at_its_high_end() -> None:
    from src.tools.fabrication.nose_leg_strength import LEG_WIRES_M, PIN_M, PRELOAD_M
    s = _spring()
    term = next(t for t in gd.gear_drag(_gear(FLAT), FLAT, 3.65, SPEED, RHO, MU).terms
                if t.name == "leg wire and pin in the coil")
    thick, inside = LEG_WIRES_M[-1], s.free_m - PRELOAD_M
    high = ((gd.wire_cd(RHO * SPEED * thick / MU) + 0.05) * thick * inside
            + (gd.wire_cd(RHO * SPEED * PIN_M / MU) + 0.05) * PIN_M * gd.PIN_IN_COIL_M)
    assert term.high_m2 == pytest.approx(high)


def test_no_line_of_the_leg_modules_is_too_long() -> None:
    from pathlib import Path
    for name in ("src/tools/fabrication/nose_leg_parts.py", "src/tools/gear_drag.py"):
        assert max(len(line) for line in Path(name).read_text().splitlines()) <= 120, name


def test_what_is_not_counted_is_said() -> None:
    for words in ("slipstream", "interference", "boundary layer", "possibly low"):
        assert words in gd.NOT_COUNTED_BASIS, words


def test_a_non_runway_designs_cd0_is_bit_identical() -> None:
    gear = landing_gear(GearInputs("vertical", FLAT, 0.157, 1.878, 0.30, PropellerDisc(-0.01, 0.0, 0.33)))
    for launch in ("hand", "vertical"):
        booked = gd.sizing_gear_drag_m2(launch, gear, FLAT, 3.65, SPEED, RHO, MU)
        for camera in (0.0, 0.002):
            plain = parasite_drag_coefficient(0.29, 0.05, 0.010, FLAT, 8e5, (), 0, 0.0, camera_open_m2=camera)
            same = parasite_drag_coefficient(0.29, 0.05, 0.010, FLAT, 8e5, (), 0, 0.0, camera_open_m2=camera,
                                             gear_drag_m2=booked)
            assert same == plain and booked == 0.0


def test_the_openvsp_path_agrees_with_sizing_on_the_same_design() -> None:
    """g1 sized; what sizing booked at its mass, against the layout's own figure: within 3 %."""
    from src.tools.aero_cad.layout import layout_from_sizing
    from src.tools.sizing import mission_solver as ms
    from tests.reference_designs import CASES
    seen, real = [], ms.sizing_gear_drag_m2

    def spy(*args):  # noqa: ANN002, ANN202
        seen.append((args, real(*args)))
        return seen[-1][1]
    import unittest.mock as mock
    with mock.patch.object(ms, "sizing_gear_drag_m2", spy):
        sizing = ms.size_aircraft(CASES["g1"])
    args, booked = min(seen, key=lambda one: abs(one[0][3] - sizing.mtow_kg))
    layout = layout_from_sizing(sizing, propeller_diameter_m=sizing.propulsion_match.cruise_propeller_diameter_m)
    assert booked > 0.0
    assert gd.layout_gear_drag_m2(layout, sizing, *args[4:]) == pytest.approx(booked, rel=0.03)
