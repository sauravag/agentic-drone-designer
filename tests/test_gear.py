"""One landing-gear rule: runway rotation clearance, VTOL level clearance, hand launch has none."""
import math
import random
from typing import Literal

import pytest

from src.tools.gear import (GEAR_FRACTION, LEG_GIVE_M, PROP_TIP_CLEARANCE_FRACTION, ROTATION_ANGLE_DEG, GearGeometry,
                            GearInputs, PropellerDisc, gear_mass_kg, landing_gear)
from src.tools.sizing.pod_shape import PodShape

PROP_D_M = 0.279
TRACTOR_LEG_M = 0.175  # G1: 1.25 x propeller radius


def _inputs(launch: Literal["runway", "hand", "vertical"] = "runway", prop: PropellerDisc | None = None,
            x_cg: float = 0.355, pod: PodShape = PodShape.round_pod(0.166, 0.878)) -> GearInputs:
    return GearInputs(launch, pod=pod, mean_chord_m=0.25, wingspan_m=2.4,
                      x_cg_m=x_cg, propeller=prop or PropellerDisc(0.0, 0.0, PROP_D_M))


def test_unknown_topology_raises_a_named_value_error() -> None:
    with pytest.raises(ValueError, match="flying_saucer"):
        gear_mass_kg(landing_gear(_inputs()), "flying_saucer", 10.0)


def test_gear_fractions_are_immutable() -> None:
    with pytest.raises(TypeError):
        GEAR_FRACTION["fixed_wing"] = 0.5  # type: ignore[index]


def test_hand_launch_gear_has_no_contacts_and_zero_mass() -> None:
    gear = landing_gear(_inputs(launch="hand"))
    assert gear.kind == "none" and gear.contacts == () and gear.leg_height_m == 0.0
    assert gear_mass_kg(gear, "fixed_wing", 5.0) == 0.0


def test_hand_built_tricycle_without_a_base_height_is_rejected() -> None:
    gear = GearGeometry("tricycle", (), 0.2)
    with pytest.raises(ValueError, match="base_leg_height_m"):
        gear_mass_kg(gear, "fixed_wing", 5.0)


def test_tractor_runway_gear_matches_today() -> None:
    gear = landing_gear(_inputs(launch="runway"))
    assert gear.leg_height_m == pytest.approx(TRACTOR_LEG_M, abs=1e-3)
    assert gear_mass_kg(gear, "fixed_wing", 5.0) == pytest.approx(0.04 * 5.0)


def test_boom_end_pusher_runway_gear_clears_at_rotation() -> None:
    prop = PropellerDisc(x_m=1.097, z_m=0.0, diameter_m=PROP_D_M)
    gear = landing_gear(_inputs(launch="runway", prop=prop))
    main, theta, radius = gear.contacts[1], math.radians(ROTATION_ANGLE_DEG), PROP_D_M / 2
    clearance = (prop.z_m - radius - main.z_m) * math.cos(theta) - (prop.x_m - main.x_m) * math.sin(theta)
    assert clearance == pytest.approx(PROP_TIP_CLEARANCE_FRACTION * radius, abs=1e-6)
    assert gear.leg_height_m > TRACTOR_LEG_M
    assert gear_mass_kg(gear, "fixed_wing", 5.0) == pytest.approx(0.04 * 5.0 * gear.leg_height_m / TRACTOR_LEG_M,
                                                                  rel=5e-3)


def test_vertical_gear_level_clearance() -> None:
    high = PropellerDisc(x_m=1.0, z_m=0.12, diameter_m=0.5)  # above the axis: today's leg already clears
    low = PropellerDisc(x_m=1.0, z_m=-0.1, diameter_m=PROP_D_M)  # below the axis: needs a taller leg
    for disc in (high, low):
        gear = landing_gear(_inputs(launch="vertical", prop=disc))
        tip_height = disc.z_m - disc.diameter_m / 2 + gear.leg_height_m
        assert tip_height >= PROP_TIP_CLEARANCE_FRACTION * disc.diameter_m / 2 - 1e-9
    assert landing_gear(_inputs(launch="vertical", prop=low)).leg_height_m > TRACTOR_LEG_M


def test_main_gear_keeps_the_tip_back_margin_at_the_taller_leg() -> None:
    gear = landing_gear(_inputs(prop=PropellerDisc(1.097, 0.0, PROP_D_M)))
    main = gear.contacts[1]
    assert math.degrees(math.atan2(main.x_m - 0.355, gear.leg_height_m)) >= 15.0 - 1e-9


def test_ground_clearance_follows_the_pods_height_not_its_width() -> None:
    small_prop = PropellerDisc(0.0, 0.0, 0.05)
    for launch in ("runway", "vertical"):
        gear = landing_gear(_inputs(launch=launch, prop=small_prop, pod=PodShape.flat(0.20, 0.12, 0.878)))
        assert gear.leg_height_m == gear.base_leg_height_m == pytest.approx(1.25 * 0.06)


# ------------------------------------------------------------------------------------------------ the tail boom ---
FLAT = PodShape.flat(0.1122, 0.10323, 0.725)


def _with_tail(tail: tuple[float, float] | None, prop: PropellerDisc = PropellerDisc(0.0, 0.0, 0.25), x_cg: float = 0.26,
               launch: Literal["runway", "hand", "vertical"] = "runway") -> GearGeometry:
    return landing_gear(GearInputs(launch, FLAT, 0.146, 1.75, x_cg, prop, tail))


def test_gear_clears_the_boom_end_at_rotation() -> None:
    """The main legs bent by LEG_GIVE_M in a firm landing, the boom's end just clears the ground 12 degrees nose-up."""
    gear = _with_tail((1.03, -0.011))
    main = gear.contacts[1]
    by_hand = (1.03 - main.x_m) * math.tan(math.radians(12.0)) + 0.011 + 0.030
    assert LEG_GIVE_M == 0.030 and gear.leg_height_m == pytest.approx(by_hand, abs=1e-6)
    assert gear.leg_height_m > _with_tail(None).leg_height_m == pytest.approx(1.25 * 0.125)
    assert main.x_m >= 0.26 + gear.leg_height_m * math.tan(math.radians(15.0)) - 1e-9


def test_gear_clears_whatever_boom_at_rotation() -> None:
    """300 random tails of tractors: with the legs bent nothing at the back touches at 12 degrees. (Task 13g: no pusher
    stands on wheels, so no propeller behind the boom's end.)"""
    rng = random.Random(12)
    taller = 0
    for _ in range(300):
        x_end, z_end, x_cg = rng.uniform(0.75, 1.6), rng.uniform(-0.03, 0.02), rng.uniform(0.2, 0.45)
        across = rng.uniform(0.15, 0.40)
        prop = PropellerDisc(0.0, 0.0, across)
        gear = _with_tail((x_end, z_end), prop, x_cg)
        main = gear.contacts[1]
        taller += gear.leg_height_m > _with_tail(None, prop, x_cg).leg_height_m
        for x, z in ((x_end, z_end), (prop.x_m, prop.z_m - 0.5 * across)):
            if x > main.x_m:
                angle = math.degrees(math.atan2(z - main.z_m - 0.030, x - main.x_m))
                assert angle >= 12.0 - 1e-6, (x_end, z_end, x_cg, across)
    assert 50 < taller < 300


def test_gear_without_a_tail_point_is_unchanged() -> None:
    """And a tail clear of the ground, or a launch that never rotates on its wheels, asks for nothing."""
    plain = _with_tail(None)
    assert _with_tail((0.60, 0.05)) == plain
    assert _with_tail((1.03, -0.011), launch="vertical") == _with_tail(None, launch="vertical")
    assert _with_tail((1.03, -0.011), launch="hand").kind == "none"
