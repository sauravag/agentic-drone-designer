"""The main wheels' track (Task 13f, Fix 3): on a runway aircraft the narrowest that keeps the lateral overturn angle
within OVERTURN_DEG, not under MIN_TRACK_FRACTION of the span a side; every other design keeps today's 0.15."""
import math

import pytest

from src.tools import gear as g
from src.tools.gear import GearInputs, PropellerDisc, landing_gear
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, PodShape

G1_POD = PodShape.flat(0.1122, 0.10323, 0.725, NOSE_LENGTH_M)
VTAIL_POD = PodShape.flat(0.1161, 0.10733, 0.838, NOSE_LENGTH_M)
# (pod, chord, span, x_cg, propeller, tail point): the two wheeled test designs of `test_nose_mount`, roughly
DESIGNS = {
    "g1": (G1_POD, 0.157, 1.751, 0.3155, PropellerDisc(0.0, 0.0, 0.2032), None),
    "g1_vtail": (VTAIL_POD, 0.16, 1.906, 0.4106, PropellerDisc(1.103, 0.0, 0.254), (1.05, -0.01)),
}


def _gear(name: str, launch: str = "runway"):
    pod, chord, span, x_cg, prop, tail = DESIGNS[name]
    return landing_gear(GearInputs(launch, pod, chord, span, x_cg, prop, tail)), DESIGNS[name]


def _track(gear) -> float:
    return max(abs(c.y_m) for c in gear.contacts if not c.steerable)


def test_the_overturn_angle_is_the_usual_one() -> None:
    """psi = atan(h / d), d the CG's distance in plan from the line through the nose and a main wheel."""
    contacts = (g.GearContact("NOSE", 0.0, 0.0, -0.2, True), g.GearContact("R", 0.4, 0.3, -0.2, False))
    d = 0.3 * 0.3 / math.hypot(0.4, 0.3)
    assert g.overturn_deg(contacts, 0.3, 0.25) == pytest.approx(math.degrees(math.atan(0.25 / d)))


@pytest.mark.parametrize("name", ["g1"])
def test_a_runway_track_is_the_narrowest_that_does_not_overturn(name: str) -> None:
    gear, (pod, _, span, x_cg, _, _) = _gear(name)
    track, height = _track(gear), gear.leg_height_m + g.CG_ABOVE_AXIS_SHARE * pod.height_m
    angle = g.overturn_deg(gear.contacts, x_cg, height)
    assert track >= g.MIN_TRACK_FRACTION * span - 1e-12
    assert angle <= g.OVERTURN_DEG + 1e-9
    assert track == pytest.approx(g.MIN_TRACK_FRACTION * span) or angle == pytest.approx(g.OVERTURN_DEG)


def test_both_narrow_within_the_overturn_limit() -> None:
    """With 61.6 deg (R3) both test designs narrow from 0.15 of the span and stand within the limit."""
    for name in ("g1", "g1_vtail"):
        gear, (pod, _, span, x_cg, _, _) = _gear(name)
        angle = g.overturn_deg(gear.contacts, x_cg, gear.leg_height_m + g.CG_ABOVE_AXIS_SHARE * pod.height_m)
        assert _track(gear) <= g.MAIN_GEAR_TRACK_FRACTION * span + 1e-12
        assert angle <= g.OVERTURN_DEG + 1e-9 and gear.faults == ()


def test_the_track_never_runs_off_to_metres() -> None:
    """Near the CG's limit the rule asks for metres (a mass spiral in sizing, Task 13f): the cap holds it."""
    pod, chord, span, _, prop, _ = DESIGNS["g1"]
    for x_cg in (0.20, 0.25, 0.28, 0.30, 0.3155, 0.35):
        gear = landing_gear(GearInputs("runway", pod, chord, span, x_cg, prop))
        assert _track(gear) <= g.MAIN_GEAR_TRACK_FRACTION * span + 1e-12


@pytest.mark.parametrize("launch", ["vertical"])
def test_other_launches_keep_todays_track(launch: str) -> None:
    gear, (_, _, span, _, _, _) = _gear("g1", launch)
    assert _track(gear) == g.MAIN_GEAR_TRACK_FRACTION * span


@pytest.mark.parametrize("name", list(DESIGNS))
def test_a_wing_tip_clears_the_ground_rolled_five_degrees(name: str) -> None:
    gear, (pod, _, span, _, _, _) = _gear(name)
    assert g.tip_roll_deg(gear, pod, span) >= g.ROLL_CLEAR_DEG


def test_the_criteria_say_where_they_come_from() -> None:
    assert "CR-205551" in g.OVERTURN_BASIS and "read 2026-12-26" in g.OVERTURN_BASIS
    assert "5" in g.ROLL_CLEAR_BASIS and "stand-in" in g.CG_HEIGHT_BASIS


def test_the_overturn_limit_is_the_read_rule_of_0_54_cg_heights() -> None:
    """R3 (coordinator, 2026-12-26): Chai & Mason, NASA CR-205551, 3.3.2: the main wheels' line at least 0.54 h_cg
    from the CG (Torenbeek), 63 degrees (Currey); the more critical governs."""
    import math
    assert g.OVERTURN_DEG == pytest.approx(math.degrees(math.atan(1 / 0.54)), abs=1e-9)
    assert round(g.OVERTURN_DEG, 1) == 61.6
    for words in ("CR-205551", "0.54", "Torenbeek", "Currey", "not read", "rough-field"):
        assert words in g.OVERTURN_BASIS


def test_taxi_turns_are_capped_at_a_share_of_the_tipping_side_load() -> None:
    assert g.tipping_side_g(59.6) == pytest.approx(0.587, abs=1e-3)
    assert g.taxi_turn_g(59.6) == pytest.approx(g.TAXI_TURN_SHARE * 0.587, abs=1e-3)
    assert g.TAXI_TURN_SHARE == 0.3 and "stand-in" in g.TAXI_TURN_BASIS
