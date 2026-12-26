"""Anti-rotation pin chord station (kit-fix Task 7, rulings K-40/K-41): the kit steps the pin forward from 70 % chord
toward 20 % (past the wing bolt, near the section's thickest point) to the first station where the root doubler's pin
hole passes edge distance, net section and bearing, with the pin load re-sized for that station's arm to the
torque-reacting wing bolt (torque / arm)."""

import dataclasses
from typing import Callable, Iterator, Optional

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.bolt_stock import M2_5, M3, M4, M5, BoltPlan
from src.tools.fabrication.pin_station import (
    BOLT_STATION_STEP,
    PIN_FORWARD_LIMIT,
    PIN_STATION_STEP,
    StationCheck,
    StationSearch,
    bolt_candidates,
    bolt_stations,
    choose_pin_station,
    overload_refusal,
    pin_lever_fraction,
    pin_stations,
    search_bolt_and_pin,
)
from src.tools.fabrication.tubes import (PIN_CHORD_FRACTION, KitUnavailable, PinOverload, PinPlan, StationRefusal,
                                         pin_for_load)
from src.tools.fabrication.bolt_stock import BOLT_CHORD_FRACTION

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
    # Task 7 (m2): with the lever the shorter of pin-to-bolt and pin-to-spar, the longest arm is at 70 % chord
    assert str(overload_refusal(overload)) == (
        "WR-01: no anti-rotation pin station from 70 % to 20 % chord bears its load (at the longest arm, 70 % chord: "
        "anti-rotation pin: 490 N from the spar's root torque overloads even a 8 mm rod with boss doublers)")


def test_the_ladder_raises_a_pin_overload():
    with pytest.raises(PinOverload):
        pin_for_load(1e6, SETTINGS)


# ---------------------------------------------------------------------------------- lever (m2) ---
@pytest.mark.parametrize("fraction,lever", [(0.70, 0.225), (0.40, 0.075), (0.35, 0.10), (0.30, 0.05), (0.25, 0.0),
                                            (0.20, 0.05)])
def test_the_lever_is_the_shorter_of_pin_to_bolt_and_pin_to_spar(fraction, lever):
    """m2: the root torque is reacted by the pin against whichever of the wing bolt and the spar is nearer."""
    assert pin_lever_fraction(fraction) == pytest.approx(lever)


def test_a_station_on_the_spar_has_no_lever_and_bears_no_load():
    pin = choose_pin_station(TORQUE_NM, lambda f: 0.0 if abs(f - 0.25) < 1e-9 else arm_at(f), passes_from(0.25),
                             SETTINGS, strict=False)
    assert pin.chord_fraction != pytest.approx(0.25)  # a zero lever overloads every rod: never chosen


def _clear_station_memo_after() -> Iterator[None]:
    """After the test, whatever it passed or patched: no patched pin search stays in the station memo."""
    from src.tools.fabrication import pin_station

    try:
        yield
    finally:
        pin_station.clear_station_cache()


@pytest.fixture(autouse=True)
def _station_memo_cleared_after_each_test() -> Iterator[None]:
    yield from _clear_station_memo_after()


# ------------------------------------------------------------------------------ cache (K-43) ---
def test_the_station_memo_is_cleared_when_a_test_ends_even_if_it_failed():
    from src.tools.fabrication import pin_station

    teardown = _clear_station_memo_after()
    next(teardown)
    pin_station._STATION_CACHE["patched search"] = object()
    with pytest.raises(StopIteration):
        next(teardown)
    assert not pin_station._STATION_CACHE


def test_the_station_search_is_cached_and_strict_applies_after_the_lookup(g1_kit_inputs, monkeypatch):
    """K-43: the pod search asks leniently, the kit build strictly; both share one search per (layout, airfoil, spar,
    torque, settings), so the second ask never re-runs the checks."""
    from src.tools.fabrication import pin_station

    layout, airfoil, spar, settings = g1_kit_inputs
    calls: list[float] = []

    def failing_check(layout_, airfoil_, candidate, settings_, outlines):
        calls.append(candidate.pin.chord_fraction)
        return 1.0, "WR-01: refused for the test"

    pin_station.clear_station_cache()
    monkeypatch.setattr(pin_station, "root_spar_outlines", lambda *args: (None, None))
    monkeypatch.setattr(pin_station, "root_bolt_check", lambda *args: (3.0, None))  # K-45
    monkeypatch.setattr(pin_station, "root_pin_check", failing_check)
    lenient = pin_station.place_pin(spar, 0.5, layout, airfoil, settings, strict=False)
    searched = len(calls)
    # Task 7 (K-47): the refusal flattened to "WR-01: <bolt reason>; pin: <pin reason>"
    with pytest.raises(KitUnavailable, match=r"^WR-01: the best wing bolt, M3 at 47\.5 % chord .*; pin: no station"):
        pin_station.place_pin(spar, 0.5, layout, airfoil, settings, strict=True)
    assert searched > 0 and len(calls) == searched  # the strict ask reused the lenient search
    pin_station.place_pin(spar, 0.6, layout, airfoil, settings, strict=False)  # another torque: a new search
    assert len(calls) > searched and lenient.pin.chord_fraction in pin_stations()
    pin_station.clear_station_cache()


def test_lenient_search_with_no_station_borne_stands_in_the_heaviest_pin_at_the_longest_arm():
    """Fix round 1: when every station overloads, the pod search's lenient ask still gets a wing-box geometry: the
    ladder's heaviest pin (largest stock rod, bossed) at the longest arm. The kit build (strict) refuses it."""
    pin = choose_pin_station(1e6, arm_at, passes_from(0.70), SETTINGS, strict=False)
    longest = max(pin_stations(), key=arm_at)
    assert (pin.rod_m, pin.plate_boss, pin.root_boss) == (max(SETTINGS.rods_m), True, True)
    assert pin.chord_fraction == pytest.approx(longest) and pin.load_n == pytest.approx(1e6 / arm_at(longest))
    with pytest.raises(KitUnavailable, match="bears its load"):
        choose_pin_station(1e6, arm_at, passes_from(0.70), SETTINGS, strict=True)


# ------------------------------------------------------------------------- wing-box plates (m4) ---
def test_the_search_skips_a_station_whose_plates_refuse_the_pin(g1_kit_inputs, monkeypatch):
    """m4: the plates are cut and checked for each candidate station (rim, bottom, aft end, holes), so the kit never
    refuses `WM-R` for a station the search accepted: a plate refusal sends the search to the next station."""
    from src.tools.fabrication import pin_station

    layout, airfoil, spar, settings = g1_kit_inputs

    def plates(layout_, candidate, components, settings_, loads, plates_only):
        assert plates_only  # K-46: the plates alone, no formers
        if candidate.pin.chord_fraction > 0.66:
            raise KitUnavailable("WM-R: anti-rotation pin hole edge distance 1.0 mm < 8.5 mm (e/d 0.29 < 2.5)")
        return ()

    pin_station.clear_station_cache()
    monkeypatch.setattr(pin_station, "root_spar_outlines", lambda *args: (None, None))
    monkeypatch.setattr(pin_station, "root_bolt_check", lambda *args: (3.0, None))  # K-45
    monkeypatch.setattr(pin_station, "root_pin_check", lambda *args: (3.0, None))
    monkeypatch.setattr(pin_station, "_former_reason", lambda *args: None)
    monkeypatch.setattr(pin_station, "fuselage_parts", plates)
    placed = pin_station.place_pin(spar, 0.5, layout, airfoil, settings)
    assert placed.pin.chord_fraction == pytest.approx(0.65)
    pin_station.clear_station_cache()


def test_a_fuselage_refusal_that_is_not_the_plates_is_left_to_the_kit_build(g1_kit_inputs, monkeypatch):
    """A former's or the skin's refusal does not depend on the pin's station: the search keeps its station and the kit
    build raises that refusal itself."""
    from src.tools.fabrication import pin_station

    layout, airfoil, spar, settings = g1_kit_inputs

    def no_room(*args, **kwargs):
        raise KitUnavailable("the wing-box plates do not fit under the skin at the socket (40 mm rim)")

    pin_station.clear_station_cache()
    monkeypatch.setattr(pin_station, "root_spar_outlines", lambda *args: (None, None))
    monkeypatch.setattr(pin_station, "root_bolt_check", lambda *args: (3.0, None))  # K-45
    monkeypatch.setattr(pin_station, "root_pin_check", lambda *args: (3.0, None))
    monkeypatch.setattr(pin_station, "_former_reason", lambda *args: None)
    monkeypatch.setattr(pin_station, "fuselage_parts", no_room)
    assert pin_station.place_pin(spar, 0.5, layout, airfoil, settings).pin.chord_fraction == pytest.approx(0.70)
    pin_station.clear_station_cache()


STATION_REFUSALS = (  # re-review minor 1: each depends on the pin and bolt stations
    "the wing box (pin former ending at x = 0.500 m) lies aft of the tail-boom root (x = 0.450 m)",
    "the wing box (pin former ending at x = 0.500 m) lies aft of the pod (x = 0.450 m)",
    "the wing-box plates would reach down to the crutch",
    "the wing-box plates are too shallow (5.0 mm) for their tabs",
    "former stations collide: x = 0.300 m and 0.310 m (firewall / wing box) are closer than 20 mm",
)


@pytest.mark.parametrize("message", STATION_REFUSALS)
def test_the_search_moves_on_for_every_station_dependent_fuselage_refusal(g1_kit_inputs, monkeypatch, message):
    """Re-review minor 1: a fuselage refusal that depends on the station (`StationRefusal`), not only a `WM-` plate's,
    sends the search to the next station."""
    from src.tools.fabrication import pin_station

    layout, airfoil, spar, settings = g1_kit_inputs

    def plates(layout_, candidate, components, settings_, loads, plates_only):
        if candidate.pin.chord_fraction > 0.66:
            raise StationRefusal(message)
        return ()

    pin_station.clear_station_cache()
    monkeypatch.setattr(pin_station, "root_spar_outlines", lambda *args: (None, None))
    monkeypatch.setattr(pin_station, "root_bolt_check", lambda *args: (3.0, None))
    monkeypatch.setattr(pin_station, "root_pin_check", lambda *args: (3.0, None))
    monkeypatch.setattr(pin_station, "_former_reason", lambda *args: None)
    monkeypatch.setattr(pin_station, "fuselage_parts", plates)
    assert pin_station.place_pin(spar, 0.5, layout, airfoil, settings).pin.chord_fraction == pytest.approx(0.65)
    pin_station.clear_station_cache()


def test_the_fuselage_raises_its_station_dependent_refusals_as_station_refusals():
    """Re-review minor 1: the wing box aft of the pod or the tail-boom root, and colliding former stations, are
    `StationRefusal`s (the plates' crutch and depth refusals are raised the same way in `_mount`)."""
    from types import SimpleNamespace

    from src.tools.fabrication import fuselage_parts

    pod = SimpleNamespace(fuselage_length_m=0.450, tail_boom=None)
    with pytest.raises(StationRefusal, match=r"lies aft of the pod \(x = 0\.450 m\)$"):
        fuselage_parts._check_layout_order(pod, 0.05, 0.20, 0.50)
    boom = SimpleNamespace(fuselage_length_m=0.600, tail_boom=SimpleNamespace(x_start_m=0.450))
    with pytest.raises(StationRefusal, match=r"lies aft of the tail-boom root"):
        fuselage_parts._check_layout_order(boom, 0.05, 0.20, 0.50)
    with pytest.raises(StationRefusal, match=r"^former stations collide"):
        fuselage_parts._check_no_collision((0.30, 0.301))


# ------------------------------------------------------------------------- wing bolt (K-45) ---
def test_bolt_stations_start_at_the_r36_station_and_step_forward_then_aft():
    stations = bolt_stations()
    assert stations[0] == pytest.approx(BOLT_CHORD_FRACTION) and BOLT_STATION_STEP == pytest.approx(0.025)
    assert stations == pytest.approx((0.475, 0.45, 0.425, 0.40, 0.375, 0.35, 0.325, 0.30, 0.275, 0.50))


def test_bolt_candidates_run_smallest_size_first_through_every_station():
    candidates = bolt_candidates()
    assert [c.size for c in candidates[:len(bolt_stations())]] == [M3] * len(bolt_stations())
    assert candidates[0] == BoltPlan(M3, 0.475) and candidates[-1] == BoltPlan(M2_5, 0.50)  # Task 11c fallback last


def _pin(fraction: float) -> PinPlan:
    return PinPlan(rod_m=0.003, load_n=10.0, plate_boss=False, root_boss=False, chord_fraction=fraction)


def test_the_first_bolt_whose_pin_search_passes_is_chosen_and_failing_bolts_skip_the_pin_search():
    searched: list[BoltPlan] = []
    bolts = [BoltPlan(M3, 0.475), BoltPlan(M3, 0.45), BoltPlan(M3, 0.425), BoltPlan(M4, 0.475)]

    def bolt_check(bolt: BoltPlan) -> StationCheck:  # the 47.5 % station is too shallow for the bolt hole
        return StationCheck(2.4, "WR-01: wing bolt hole edge distance") if bolt.chord_fraction > 0.46 else \
            StationCheck(2.6, None)

    def pin_search(bolt: BoltPlan) -> StationSearch:
        searched.append(bolt)
        if bolt.chord_fraction > 0.44:
            return StationSearch(passed=None, best=_pin(0.40), refusal=KitUnavailable("WR-01: pin refused"))
        return StationSearch(passed=_pin(0.35), best=_pin(0.35), refusal=None)

    outcome = search_bolt_and_pin(bolts, bolt_check, pin_search)
    assert outcome.passed == (BoltPlan(M3, 0.425), _pin(0.35))
    assert searched == [BoltPlan(M3, 0.45), BoltPlan(M3, 0.425)]  # 47.5 % never reached the pin search


def test_no_bolt_and_pin_passing_refuses_naming_the_part_its_best_e_over_d_and_stations():
    bolts = [BoltPlan(M3, 0.45), BoltPlan(M3, 0.40)]

    def bolt_check(bolt: BoltPlan) -> StationCheck:
        return StationCheck(2.7 if bolt.chord_fraction < 0.42 else 2.4,
                            None if bolt.chord_fraction < 0.42 else "WR-01: wing bolt hole edge distance 8.2 mm")

    def pin_search(bolt: BoltPlan) -> StationSearch:
        return StationSearch(passed=None, best=_pin(0.55), refusal=KitUnavailable("WR-01: pin e/d 2.10 at 55 %"),
                             best_e_over_d=2.10, best_reason="WR-01: anti-rotation pin hole edge distance 5.0 mm")

    outcome = search_bolt_and_pin(bolts, bolt_check, pin_search)
    assert outcome.passed is None and outcome.best == (BoltPlan(M3, 0.40), _pin(0.55))
    assert str(outcome.refusal) == (  # Task 7 (K-47): flattened to "WR-01: <bolt reason>; pin: <pin reason>"
        "WR-01: the best wing bolt, M3 at 40 % chord (M3 to M5, then M2.5 at 27.5 to 50 % searched), passes; pin: no "
        "station from 70 % to 20 % chord passes, the best, 55 % chord, gives e/d 2.10 (anti-rotation pin hole edge "
        "distance 5.0 mm)")


def test_no_bolt_passing_refuses_with_the_best_bolt_reason_and_no_pin_searched():
    """K-47: the flat refusal when no bolt passes its own checks: the best bolt's reason, the pin never searched."""
    def bolt_check(bolt: BoltPlan) -> StationCheck:
        return StationCheck(2.4 if bolt.chord_fraction < 0.42 else 2.2, "WR-01: wing bolt hole edge distance 8.2 mm")

    def pin_search(bolt: BoltPlan) -> StationSearch:
        raise AssertionError("no bolt passed: the pin is not searched")

    outcome = search_bolt_and_pin([BoltPlan(M3, 0.45), BoltPlan(M4, 0.40)], bolt_check, pin_search)
    assert outcome.passed is None and outcome.best is None
    assert str(outcome.refusal) == (
        "WR-01: no wing bolt (M3 to M5, then M2.5 at 27.5 to 50 % chord) passes, the best, M4 at 40 %, gives e/d 2.40 "
        "(wing bolt hole edge distance 8.2 mm); pin: not searched, no wing bolt passed")


def test_the_lever_runs_to_the_chosen_bolt():
    assert pin_lever_fraction(0.45, bolt_fraction=0.35) == pytest.approx(0.10)
    assert pin_lever_fraction(0.30, bolt_fraction=0.35) == pytest.approx(0.05)  # the spar (25 %) and the bolt tie
