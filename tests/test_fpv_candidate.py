"""One FPV part set evaluated at its own MTOW (Task 10): the electronics and stack choice, the hotel power and the
rules applied in a fixed order. The drive is the per-propeller calibrated drive (rulings FR-25 to FR-29), so the
happy-path sets use the real calibrated 7-inch parts (FR-28) on the 4S pack: under the true pack current (ruling FR-30)
no catalogued 6S pack carries full throttle on its continuous rating (pinned below). Electronics and stack tests use
FIXTURE rows."""

import dataclasses
from typing import Any, Final, TypeVar

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.fpv_components import FpvPart
from src.schemas.fpv_requirements import FpvRequirements
from src.tools.database.fpv_seed import FpvCatalog, registered_fpv_catalog
from src.tools.fpv import candidate
from src.tools.fpv.calibration import calibrated_drive, stored_calibration
from src.tools.fpv.candidate import (RULE_AIR, RULE_CALIBRATION, RULE_CELLS, RULE_HOVER, RULE_HUB, RULE_MOTOR_CURRENT,
                                     RULE_NO_ELECTRONICS, RULE_PACK_C, RULE_STACK, RULE_TABLE, RULE_TIP_MACH,
                                     SEA_LEVEL_AIR, WIRING_LEFT_OUT, FpvElectronics, FpvEvaluation, FpvParts,
                                     FpvRejection, evaluate_drive, hotel_power_w, lightest_electronics,
                                     lightest_stack)
from src.tools.fpv.drive import SEA_LEVEL_SITE, drive_thrust_n, fpv_site
from src.units import G0, WH_TO_J
from tests.fpv_fixtures import (fixture_antenna, fixture_camera, fixture_catalog, fixture_esc,
                                fixture_flight_controller, fixture_gps, fixture_receiver, fixture_vtx)

PartT = TypeVar("PartT")

CATALOG: Final[FpvCatalog] = registered_fpv_catalog()
REQ: Final[FpvRequirements] = FpvRequirements(mission_name="7-inch scout", fpv_profile="scout")
RESERVE: Final[float] = DEFAULT_ASSUMPTIONS.battery_reserve_fraction
ROTORS: Final[int] = 4
SECONDS_PER_MINUTE: Final[float] = 60.0
STRATOSPHERE_M: Final[float] = 30_000.0  # far thinner air than the FPV density axis reaches
# FIXTURE overrides (test inputs, not figures)
LOW_MAX_CURRENT_A: Final[float] = 20.0
LOW_C_RATING: Final[float] = 5.0
HEAVY_FRAME_KG: Final[float] = 20.0
T_MOUNT_SHAFT_MM: Final[float] = 1.5
# FIXTURE: a near-zero winding resistance and a high current rating let the motor spin the 7 in prop past its
# table's tip-Mach top on a charged 6S pack
FAST_MOTOR: Final[dict[str, float]] = {"kv": 2000.0, "rm_ohm": 0.001, "max_current_a": 500.0}
TIP_MACH_MARGIN: Final[float] = 0.01
PAYLOAD_KG: Final[float] = 0.2
EXTRA_PACK_KG: Final[float] = 0.1
UNCLAMPED_A: Final[float] = 1000.0
LOW_CONTINUOUS_C: Final[float] = 50.0  # FIXTURE: below the 4S full-throttle current, above hover
TINY_CONTINUOUS_C: Final[float] = 2.0  # FIXTURE: below even the hover current
BIG_BURST_C: Final[float] = 1000.0
BURST_C: Final[float] = 240.0
BURST_S: Final[float] = 10.0
HOT_HIGH_ALTITUDE_M: Final[float] = 3000.0  # review I-1 probe site
HOT_HIGH_ISA_OFFSET_C: Final[float] = 30.0


def _named(rows: tuple[PartT, ...], name: str) -> PartT:
    return next(r for r in rows if getattr(r, "name") == name)


MOTOR = _named(CATALOG.motors, "Hobbywing XRotor 2807 1300KV")
MOTOR_4S = _named(CATALOG.motors, "Hobbywing XRotor 2807 1700KV")  # rated 3-4S
PROP = _named(CATALOG.propellers, "HQProp 7X3.5X3V1S")
PROP_4 = _named(CATALOG.propellers, "HQProp 7X4X3")
PACK = _named(CATALOG.packs, "CNHL MiniStar 1300mAh 4S 120C")  # the only catalogued 4S pack
PACK_6S = _named(CATALOG.packs, "CNHL MiniStar 1800mAh 6S 120C")
# FIXTURE: the same pack made heavier (the catalogue has one 4S pack)
HEAVY_PACK = PACK.model_copy(update={"name": "FIXTURE heavier 4S", "mass_kg": PACK.mass_kg + EXTRA_PACK_KG})
FRAME = _named(CATALOG.frames, "GEPRC GEP-MOZ7")


def _electronics(catalog: FpvCatalog = CATALOG, gps_fitted: bool = True) -> FpvElectronics:
    chosen = lightest_electronics(catalog, gps_fitted)
    assert isinstance(chosen, FpvElectronics), chosen
    return chosen


def _evaluate(**over: Any) -> FpvEvaluation | FpvRejection:
    kwargs: dict[str, Any] = {"motor": MOTOR, "propeller": PROP, "pack": PACK, "frame": FRAME,
                              "electronics": _electronics(), "catalog": CATALOG, "req": REQ,
                              "site": SEA_LEVEL_SITE, "reserve_fraction": RESERVE}
    return evaluate_drive(**{**kwargs, **over})


def _evaluation(**over: Any) -> FpvEvaluation:
    ev = _evaluate(**over)
    assert isinstance(ev, FpvEvaluation), ev
    return ev


def _rejection(**over: Any) -> FpvRejection:
    ev = _evaluate(**over)
    assert isinstance(ev, FpvRejection), ev
    return ev


def _site_kwargs() -> dict[str, float]:
    return {"rho": SEA_LEVEL_SITE.rho, "mu": SEA_LEVEL_SITE.mu,
            "speed_of_sound_ms": SEA_LEVEL_SITE.speed_of_sound_ms}


# ---- electronics, stack and hotel power ----

def test_lightest_electronics_picks_the_lightest_part_per_role() -> None:
    cat = fixture_catalog(receivers=(fixture_receiver(name="RX heavy", mass_kg=0.004), fixture_receiver()),
                          gps_units=(fixture_gps(name="GPS heavy", mass_kg=0.03), fixture_gps()))
    chosen = _electronics(cat)
    assert chosen.receiver.name == "FIXTURE ELRS RX" and chosen.gps is not None and chosen.gps.name == "FIXTURE GPS"


def test_lightest_electronics_without_gps_leaves_it_out() -> None:
    assert _electronics(fixture_catalog(), gps_fitted=False).gps is None


def test_antenna_connector_must_match_the_vtx() -> None:
    cat = fixture_catalog(vtxs=(fixture_vtx(antenna_connector="U.FL"),),
                          antennas=(fixture_antenna(name="SMA antenna", mass_kg=0.001, connector="SMA"),
                                    fixture_antenna(name="UFL antenna", mass_kg=0.004, connector="U.FL")))
    assert _electronics(cat).antenna.name == "UFL antenna"


def test_no_matching_antenna_is_a_rejection() -> None:
    cat = fixture_catalog(antennas=(fixture_antenna(connector="SMA"),))
    chosen = lightest_electronics(cat, gps_fitted=False)
    assert isinstance(chosen, FpvRejection) and chosen.rule == RULE_NO_ELECTRONICS and "antenna" in chosen.detail


def test_gps_fitted_without_a_catalogued_gps_is_a_rejection() -> None:
    chosen = lightest_electronics(fixture_catalog(gps_units=()), gps_fitted=True)
    assert isinstance(chosen, FpvRejection) and chosen.rule == RULE_NO_ELECTRONICS and "GPS" in chosen.detail


def test_lightest_stack_needs_current_cells_and_a_shared_mount() -> None:
    cat = fixture_catalog(
        escs=(fixture_esc(name="ESC small", mass_kg=0.008, continuous_current_a=30.0),
              fixture_esc(name="ESC 4S only", mass_kg=0.009, cells_max=4),
              fixture_esc(name="ESC big", mass_kg=0.015, continuous_current_a=60.0)),
        flight_controllers=(fixture_flight_controller(name="FC 20", mass_kg=0.004, mount_pattern="20x20"),
                            fixture_flight_controller(name="FC 30", mass_kg=0.008)))
    chosen = lightest_stack(cat, series=6, channel_current_a=40.0)
    assert not isinstance(chosen, FpvRejection)
    assert (chosen[0].name, chosen[1].name) == ("ESC big", "FC 30")


def test_stack_mount_patterns_must_match() -> None:
    cat = fixture_catalog(escs=(fixture_esc(mount_pattern="30.5x30.5"),),
                          flight_controllers=(fixture_flight_controller(mount_pattern="20x20"),))
    chosen = lightest_stack(cat, series=6, channel_current_a=10.0)
    assert isinstance(chosen, FpvRejection) and chosen.rule == RULE_STACK


def test_hotel_power_counts_the_vtx_at_its_top_level() -> None:
    fc = fixture_flight_controller(power_w=1.0)
    electronics = FpvElectronics(gps=fixture_gps(power_w=0.5), receiver=fixture_receiver(power_w=0.3),
                                 camera=fixture_camera(power_w=1.0), vtx=fixture_vtx(max_level_power_w=4.0),
                                 antenna=fixture_antenna())
    power, unpowered = hotel_power_w(fc, electronics, payload_power_w=2.0)
    assert power == pytest.approx(1.0 + 0.5 + 0.3 + 1.0 + 4.0 + 2.0) and unpowered == ()


def test_unpublished_draw_is_listed_not_counted_in_hotel_power() -> None:
    electronics = FpvElectronics(gps=None, receiver=fixture_receiver(power_w=0.3),
                                 camera=fixture_camera(power_w=None), vtx=fixture_vtx(max_level_power_w=None),
                                 antenna=fixture_antenna())
    power, unpowered = hotel_power_w(fixture_flight_controller(power_w=1.0), electronics, payload_power_w=0.0)
    assert power == pytest.approx(1.3) and unpowered == ("FIXTURE camera", "FIXTURE VTX")


def test_parts_mass_and_names() -> None:
    electronics = _electronics()
    esc, fc = CATALOG.escs[0], CATALOG.flight_controllers[0]
    parts = FpvParts(motor=MOTOR, propeller=PROP, pack=PACK, esc=esc, flight_controller=fc,
                     electronics=electronics, frame=FRAME)
    expected = (FRAME.mass_kg + ROTORS * (MOTOR.mass_kg + PROP.mass_kg) + esc.mass_kg + PACK.mass_kg + fc.mass_kg
                + electronics.mass_kg)
    assert parts.air_mass_kg == pytest.approx(expected, rel=1e-12)
    assert MOTOR.name in parts.names and FRAME.name in parts.names and electronics.vtx.name in parts.names


# ---- evaluate_drive ----

def test_evaluation_is_at_the_mtow_of_its_own_set() -> None:
    ev = _evaluation()
    assert ev.mtow_kg == pytest.approx(ev.parts.air_mass_kg + REQ.payload_mass_kg, rel=1e-12)
    nominal = calibrated_drive(MOTOR, PROP, PACK.nominal_voltage_v, stored_calibration().final)
    assert ev.hover == nominal.propulsor.point_for_thrust("Hover", ev.mtow_kg * G0 / ROTORS, 0.0, **_site_kwargs())
    assert ev.hover_throttle == pytest.approx(nominal.throttle_for(ev.hover.throttle))


def test_payload_mass_raises_mtow() -> None:
    heavy = _evaluation(req=REQ.model_copy(update={"payload_mass_kg": PAYLOAD_KG}))
    assert heavy.mtow_kg == pytest.approx(_evaluation().mtow_kg + PAYLOAD_KG, rel=1e-12)


def test_heavier_pack_raises_mtow_and_lowers_thrust_to_weight() -> None:
    light, heavy = _evaluation(), _evaluation(pack=HEAVY_PACK)
    assert heavy.mtow_kg > light.mtow_kg and heavy.thrust_to_weight < light.thrust_to_weight


def test_thrust_to_weight_is_full_throttle_on_the_sagged_pack() -> None:
    ev = _evaluation()
    sagged = calibrated_drive(MOTOR, PROP, PACK.sagged_voltage_v, stored_calibration().final)
    thrust = drive_thrust_n(sagged, 1.0, SEA_LEVEL_SITE)
    assert ev.thrust_to_weight == pytest.approx(ROTORS * thrust / (ev.mtow_kg * G0), rel=1e-12)


def test_flight_time_keeps_the_battery_reserve() -> None:
    ev = _evaluation()
    usable_j = PACK.capacity_wh * WH_TO_J * (1.0 - RESERVE)
    expected = usable_j / (ROTORS * ev.hover.electrical_power_w + ev.hotel_power_w) / SECONDS_PER_MINUTE
    assert ev.flight_time_min == pytest.approx(expected, rel=1e-12)
    assert _evaluation(reserve_fraction=0.0).flight_time_min > ev.flight_time_min


def test_full_throttle_pack_current_is_the_true_battery_current() -> None:
    # FR-30: (sum of rotor bus power, ESC loss already in electrical_power_w, + hotel) / charged pack voltage
    ev = _evaluation()
    expected = (ROTORS * ev.full_throttle.electrical_power_w + ev.hotel_power_w) / PACK.charged_voltage_v
    assert ev.pack_current_a == pytest.approx(expected, rel=1e-12)
    assert ev.pack_current_a > ROTORS * ev.full_throttle_current_a  # the ESC loss and hotel load are carried
    assert ev.full_throttle_current_a == ev.full_throttle.current_a < MOTOR.max_current_a


def test_hover_pack_current_is_the_true_battery_current_over_the_sagged_pack_voltage() -> None:
    ev = _evaluation()  # FR-32: the end-of-flight sagged voltage is the worst case for a sustained point
    expected = (ROTORS * ev.hover.electrical_power_w + ev.hotel_power_w) / PACK.sagged_voltage_v
    assert ev.hover_pack_current_a == pytest.approx(expected, rel=1e-12)


def test_full_throttle_uses_continuous_c_when_no_burst_duration_is_published() -> None:
    ev = _evaluation()  # the real 4S pack publishes 240C burst but no duration
    assert PACK.burst_c is not None and PACK.burst_duration_s is None
    assert ev.pack_current_limit_a == pytest.approx(PACK.max_continuous_a) and "continuous" in ev.pack_current_basis


def test_full_throttle_is_checked_against_burst_c_with_its_duration() -> None:
    rated = PACK.model_copy(update={"continuous_c": LOW_CONTINUOUS_C, "burst_c": BURST_C,
                                    "burst_duration_s": BURST_S})
    ev = _evaluation(pack=rated)
    assert ev.pack_current_a > rated.max_continuous_a
    assert ev.pack_current_limit_a == pytest.approx(rated.max_burst_a) and "burst" in ev.pack_current_basis
    no_duration = rated.model_copy(update={"burst_duration_s": None})
    rejection = _rejection(pack=no_duration)
    assert rejection.rule == RULE_PACK_C and "continuous" in rejection.detail


def test_hover_pack_current_is_checked_against_continuous_c() -> None:
    hover_limited = PACK.model_copy(update={"continuous_c": TINY_CONTINUOUS_C, "burst_c": BIG_BURST_C,
                                            "burst_duration_s": BURST_S})
    rejection = _rejection(pack=hover_limited)
    assert rejection.rule == RULE_PACK_C and "hover" in rejection.detail


def test_no_catalogued_6s_pack_carries_full_throttle_on_its_continuous_rating() -> None:
    # The honest FR-30 result for the calibrated 1300KV + 7X3.5X3V1S drive: every 6S pack is refused on pack C.
    for pack in (p for p in CATALOG.packs if p.series == 6):
        assert _rejection(pack=pack).rule == RULE_PACK_C, pack.name


def test_hot_high_6s_set_is_refused_on_its_sea_level_pack_current() -> None:
    # USER DECISION 2026-12-05 (review I-1): current limits are checked in the worst of the stated site and sea-level
    # ISA air. This set passed at 3000 m ISA+30 (173.0 A against 180 A) but draws more at sea level (review probe).
    pack = _named(CATALOG.packs, "CNHL MiniStar 1500mAh 6S 120C")
    rejection = _rejection(pack=pack, site=fpv_site(HOT_HIGH_ALTITUDE_M, HOT_HIGH_ISA_OFFSET_C))
    assert rejection.rule == RULE_PACK_C and SEA_LEVEL_AIR in rejection.detail


def test_full_throttle_currents_are_the_worst_of_site_and_sea_level_air() -> None:
    # Thin air unloads the propeller, so the sea-level full-throttle point governs a hot-high site; hover (thin air is
    # its worst case) keeps the site value.
    sea, hot = _evaluation(), _evaluation(site=fpv_site(HOT_HIGH_ALTITUDE_M, HOT_HIGH_ISA_OFFSET_C))
    assert hot.pack_current_a == pytest.approx(sea.pack_current_a, rel=1e-12)
    assert hot.full_throttle_current_a == pytest.approx(sea.full_throttle_current_a, rel=1e-12)
    assert hot.current_air == SEA_LEVEL_AIR and sea.current_air == SEA_LEVEL_AIR
    assert hot.hover_pack_current_a > sea.hover_pack_current_a


def test_hover_refusal_in_sea_level_air_is_labelled_with_that_air(monkeypatch: pytest.MonkeyPatch) -> None:
    # Rereview minor 1: the hover rules re-run in sea-level air for the hover current; a refusal found only there
    # must say so, never read as a stated-site result.
    real = candidate._hover

    def sea_level_fails(drives: Any, weight_n: float, site: Any) -> Any:
        if site == SEA_LEVEL_SITE:
            return candidate.FpvRejection(RULE_TIP_MACH, "FIXTURE hover tip Mach over the limit")
        return real(drives, weight_n, site)
    monkeypatch.setattr(candidate, "_hover", sea_level_fails)
    rejection = _rejection(site=fpv_site(HOT_HIGH_ALTITUDE_M, HOT_HIGH_ISA_OFFSET_C))
    assert rejection.rule == RULE_TIP_MACH and rejection.detail.endswith(f"(in {SEA_LEVEL_AIR})")


def test_left_out_reports_wiring_and_the_motor_mass_basis() -> None:
    ev = _evaluation()
    assert WIRING_LEFT_OUT in ev.left_out
    assert any(MOTOR.name in item and "leads" in item for item in ev.left_out)


def test_full_throttle_point_survives_root_solve_noise() -> None:
    # With this FIXTURE current rating the rpm root lands the motor voltage ~5e-10 over the bus (measured); the point
    # must still be found, not refused as if the current clamp were reached.
    ev = _evaluation(motor=MOTOR.model_copy(update={"max_current_a": UNCLAMPED_A}))
    assert ev.full_throttle_current_a < MOTOR.max_current_a


def test_seven_by_four_on_charged_six_cells_exceeds_the_1300kv_max_current() -> None:
    # Physical, not noise: the maker's own 24 V full-throttle row for this pair is already at 56.7 A, the motor max.
    rejection = _rejection(propeller=PROP_4, pack=PACK_6S)
    assert rejection.rule == RULE_MOTOR_CURRENT and "A against" in rejection.detail


def test_cell_count_outside_motor_rating_is_rejected() -> None:
    assert _rejection(motor=MOTOR_4S, pack=PACK_6S).rule == RULE_CELLS


def test_hub_must_fit_the_motor_shaft() -> None:
    t_mount = PROP.model_copy(update={"hub_shaft_mm": T_MOUNT_SHAFT_MM})
    assert _rejection(propeller=t_mount).rule == RULE_HUB


def test_propeller_without_a_maker_table_is_refused_naming_the_gap() -> None:
    rejection = _rejection(propeller=_named(CATALOG.propellers, "HQProp 7X4.5"))
    assert rejection.rule == RULE_CALIBRATION and "HQProp 7X4.5" in rejection.detail


def test_propeller_that_failed_its_gate_is_refused() -> None:
    rejection = _rejection(propeller=_named(CATALOG.propellers, "HQProp 4X4.3X3V1S"),
                           motor=_named(CATALOG.motors, "EMAX E3 1507 2700KV"))
    assert rejection.rule == RULE_CALIBRATION and "not offered" in rejection.detail


def test_uncalibrated_motor_family_is_refused_naming_it() -> None:
    rejection = _rejection(motor=_named(CATALOG.motors, "EMAX E3 2807 1300KV"))
    assert rejection.rule == RULE_CALIBRATION and "EMAX E3 2807" in rejection.detail


def test_motor_name_without_a_kv_is_a_calibration_refusal() -> None:
    rejection = _rejection(motor=MOTOR.model_copy(update={"name": "FIXTURE motor"}))
    assert rejection.rule == RULE_CALIBRATION and "KV" in rejection.detail


def test_the_gate_runs_once_per_propeller_and_calibration(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    real_gate = candidate.prop_gate

    def counting_gate(*args: Any, **kwargs: Any) -> Any:
        calls.append(args[0])
        return real_gate(*args, **kwargs)

    monkeypatch.setattr(candidate, "prop_gate", counting_gate)
    candidate.clear_gate_cache()
    _evaluate(), _evaluate(pack=HEAVY_PACK)
    assert calls == [PROP.name]
    _evaluate(catalog=dataclasses.replace(CATALOG))  # an equal but distinct catalogue is gated afresh, never served
    assert calls == [PROP.name, PROP.name]
    candidate.clear_gate_cache()


def test_site_off_the_table_is_rejected() -> None:
    assert _rejection(site=fpv_site(STRATOSPHERE_M, 0.0)).rule == RULE_AIR


def test_full_throttle_over_motor_max_current_is_rejected() -> None:
    weak = MOTOR.model_copy(update={"max_current_a": LOW_MAX_CURRENT_A})
    rejection = _rejection(motor=weak)
    assert rejection.rule == RULE_MOTOR_CURRENT and f"{LOW_MAX_CURRENT_A:g} A" in rejection.detail


def test_full_throttle_past_the_table_top_is_refused_not_extrapolated() -> None:
    assert _rejection(motor=MOTOR.model_copy(update=FAST_MOTOR), pack=PACK_6S).rule == RULE_TABLE


def test_no_stack_for_the_full_throttle_current_is_rejected() -> None:
    small_escs = tuple(e.model_copy(update={"continuous_current_a": LOW_MAX_CURRENT_A}) for e in CATALOG.escs)
    assert _rejection(catalog=dataclasses.replace(CATALOG, escs=small_escs)).rule == RULE_STACK


def test_pack_c_rating_limits_current() -> None:
    weak_pack = PACK.model_copy(update={"continuous_c": LOW_C_RATING, "burst_c": None})
    rejection = _rejection(pack=weak_pack)
    assert rejection.rule == RULE_PACK_C and PACK.name in rejection.detail


def test_hover_out_of_reach_is_rejected() -> None:
    assert _rejection(frame=FRAME.model_copy(update={"mass_kg": HEAVY_FRAME_KG})).rule == RULE_HOVER


def test_hover_tip_mach_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    tip_mach = _evaluation().hover.tip_mach
    monkeypatch.setattr(candidate, "PROP_TIP_MACH_MAX", tip_mach * (1.0 - TIP_MACH_MARGIN))
    assert _rejection().rule == RULE_TIP_MACH
    monkeypatch.setattr(candidate, "PROP_TIP_MACH_MAX", tip_mach * (1.0 + TIP_MACH_MARGIN))
    assert isinstance(_evaluate(), FpvEvaluation)


def test_unpublished_draw_is_listed_not_counted() -> None:
    dark_camera = fixture_camera(power_w=None)
    electronics = dataclasses.replace(_electronics(), camera=dark_camera)
    ev = _evaluation(electronics=electronics)
    assert dark_camera.name in ev.unpowered
    lit = _evaluation(electronics=dataclasses.replace(electronics, camera=fixture_camera(power_w=1.0)))
    assert lit.hotel_power_w == pytest.approx(ev.hotel_power_w + 1.0)


def test_real_scout_lists_every_unpublished_draw() -> None:
    ev = _evaluation()
    unpublished: list[FpvPart] = [ev.parts.flight_controller]
    unpublished += [p for p in (ev.parts.electronics.gps, ev.parts.electronics.receiver) if p is not None]
    assert all(p.name in ev.unpowered for p in unpublished)  # their power_w is None in the catalogue
    assert ev.parts.electronics.vtx.name not in ev.unpowered  # TX ULTRA publishes its top-level draw (FR-19)


def test_hot_high_site_lowers_thrust_to_weight() -> None:
    hot = _evaluate(site=fpv_site(3000.0, 30.0))
    cold = _evaluation()
    if isinstance(hot, FpvRejection):
        assert hot.rule in (RULE_AIR, RULE_TABLE)
    else:
        assert hot.thrust_to_weight < cold.thrust_to_weight
        assert hot.hover.electrical_power_w > cold.hover.electrical_power_w


def test_hot_high_example_site_is_evaluated_not_refused() -> None:
    assert isinstance(_evaluate(site=fpv_site(3000.0, 30.0)), FpvEvaluation)
