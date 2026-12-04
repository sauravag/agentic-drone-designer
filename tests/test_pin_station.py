"""Anti-rotation pin chord station (kit-fix Task 7, rulings K-40/K-41): the kit steps the pin forward from 70 % chord
toward 20 % (past the wing bolt, near the section's thickest point) to the first station where the root doubler's pin
hole passes edge distance, net section and bearing, with the pin load re-sized for that station's arm to the
torque-reacting wing bolt (torque / arm)."""

import dataclasses
from typing import Callable, Optional

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.pin_station import (
    PIN_FORWARD_LIMIT,
    PIN_STATION_STEP,
    StationCheck,
    choose_pin_station,
    overload_refusal,
    pin_stations,
)
from src.tools.fabrication.tubes import PIN_CHORD_FRACTION, KitUnavailable, PinOverload, PinPlan, pin_for_load
from src.tools.fabrication.wing_retention import BOLT_CHORD_FRACTION

SETTINGS = DEFAULT_FABRICATION
CHORD_M = 0.30
TORQUE_NM = 3.0


def arm_at(fraction: float) -> float:
    """K-41: the pin's arm to the torque-reacting wing bolt."""
    return abs(fraction - BOLT_CHORD_FRACTION) * CHORD_M


def passes_from(fraction: float, calls: Optional[list[PinPlan]] = None) -> Callable[[PinPlan], StationCheck]:
    """A fake root-doubler check: e/d grows forward of 70 %; stations at or forward of `fraction` pass."""
    def check(pin: PinPlan) -> StationCheck:
        if calls is not None:
            calls.append(pin)
        e_over_d = 1.5 + (PIN_CHORD_FRACTION - pin.chord_fraction) * 10.0
        ok = pin.chord_fraction <= fraction + 1e-9
        return StationCheck(e_over_d=e_over_d, reason=None if ok else f"WR-01: e/d {e_over_d:.2f} < 2.5")
    return check


def test_stations_step_forward_from_70_percent_past_the_wing_bolt_to_20_percent():
    stations = pin_stations()
    assert stations[0] == pytest.approx(PIN_CHORD_FRACTION) == pytest.approx(0.70)
    assert PIN_STATION_STEP == pytest.approx(0.05) and PIN_FORWARD_LIMIT == pytest.approx(0.20)
    assert stations == pytest.approx((0.70, 0.65, 0.60, 0.55, 0.50, 0.45, 0.40, 0.35, 0.30, 0.25, 0.20))


def test_the_first_passing_station_is_chosen():
    calls: list[PinPlan] = []
    pin = choose_pin_station(TORQUE_NM, arm_at, passes_from(0.60, calls), SETTINGS)
    assert pin.chord_fraction == pytest.approx(0.60)
    assert [c.chord_fraction for c in calls] == pytest.approx([0.70, 0.65, 0.60])  # stops at the first pass


def test_a_pin_that_passes_at_70_percent_stays_there_unchanged():
    pin = choose_pin_station(TORQUE_NM, arm_at, passes_from(0.70), SETTINGS)
    assert pin == pin_for_load(TORQUE_NM / arm_at(0.70), SETTINGS)
    assert pin.chord_fraction == pytest.approx(PIN_CHORD_FRACTION)


def test_the_pin_load_is_resized_for_the_shorter_arm():
    pin = choose_pin_station(TORQUE_NM, arm_at, passes_from(0.55), SETTINGS)
    assert pin.load_n == pytest.approx(TORQUE_NM / ((0.55 - BOLT_CHORD_FRACTION) * CHORD_M))
    assert pin.load_n > TORQUE_NM / arm_at(0.70)  # a shorter arm to the bolt, a higher load


def test_the_rod_is_resized_for_the_station_load():
    """A load the 4 mm rod bears at 70 % overloads it at 50 % (2.5 % chord from the bolt): the ladder re-runs for each
    station's load."""
    t = SETTINGS.sheet_for("plate").thickness_m
    allow = SETTINGS.ply_bearing_allow_pa / SETTINGS.safety_factor
    torque = 0.2 * allow * 0.004 * t * arm_at(0.70)  # bears plain on 4 mm at 70 %; 1.8 x a 4 mm rod's load at 50 %
    pin = choose_pin_station(torque, arm_at, passes_from(0.50), SETTINGS)
    assert pin.rod_m > 0.004
    assert pin == dataclasses.replace(pin_for_load(torque / arm_at(0.50), SETTINGS), chord_fraction=0.50)


def test_no_passing_station_refuses_naming_the_part_its_best_e_over_d_and_station():
    with pytest.raises(KitUnavailable) as err:
        choose_pin_station(TORQUE_NM, arm_at, passes_from(0.0), SETTINGS)
    assert str(err.value) == (
        "WR-01: no anti-rotation pin station from 70 % to 20 % chord passes; the best, 20 % chord, gives e/d 6.50 "
        "(WR-01: e/d 6.50 < 2.5)")


def test_a_pin_overloaded_at_every_station_refuses_with_the_ladder_reason():
    with pytest.raises(KitUnavailable, match=r"^WR-01: no anti-rotation pin station from 70 % to 20 % chord bears "
                                             r"its load \(at the longest arm, 20 % chord: anti-rotation pin: .* "
                                             r"overloads even a 8 mm rod with boss doublers\)$"):
        choose_pin_station(1e6, arm_at, passes_from(0.70), SETTINGS)


def test_a_station_whose_load_overloads_every_rod_is_skipped_not_the_end_of_the_search():
    """Next to the bolt the arm vanishes and the load overloads every rod; further forward the arm grows again."""
    t = SETTINGS.sheet_for("plate").thickness_m
    allow = SETTINGS.ply_bearing_allow_pa / SETTINGS.safety_factor
    torque = 0.9 * allow * 0.004 * t * arm_at(0.35)  # 4 mm plain at 35 %; 45 % and 50 % overload even 8 mm bossed
    calls: list[PinPlan] = []
    pin = choose_pin_station(torque, arm_at, passes_from(0.35, calls), SETTINGS)
    assert pin.chord_fraction == pytest.approx(0.35) and pin.rod_m == pytest.approx(0.004)
    checked = [c.chord_fraction for c in calls]
    assert not [c for c in checked if min(abs(c - 0.45), abs(c - 0.50)) < 1e-9]  # overloaded: never checked


def test_lenient_search_returns_the_best_station_when_none_passes():
    pin = choose_pin_station(TORQUE_NM, arm_at, passes_from(0.0), SETTINGS, strict=False)
    assert pin.chord_fraction == pytest.approx(0.20)  # the best e/d of the fake check


def test_a_pin_no_station_bears_is_reworded_to_name_the_root_doubler():
    """`plan_spar` sizes the pin at the longest arm first; when even that overloads every rod, the kit's refusal names
    the root doubler and the longest-arm station, like the station search's own (K-41)."""
    overload = PinOverload("anti-rotation pin: 490 N from the spar's root torque overloads even a 8 mm rod with boss "
                           "doublers")
    assert str(overload_refusal(overload)) == (
        "WR-01: no anti-rotation pin station from 70 % to 20 % chord bears its load (at the longest arm, 20 % chord: "
        "anti-rotation pin: 490 N from the spar's root torque overloads even a 8 mm rod with boss doublers)")


def test_the_ladder_raises_a_pin_overload():
    with pytest.raises(PinOverload):
        pin_for_load(1e6, SETTINGS)
