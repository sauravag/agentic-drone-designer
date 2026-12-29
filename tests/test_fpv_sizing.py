"""FPV sizing (Task 11): every catalogued set evaluated at its own MTOW, the feasible ones ranked by the profile's
objective (scout: lightest; freestyle: highest T/W to 0.01, then lightest), and `auto` over every prop size.

Step 1 is 7-inch only (ruling FR-28): the only calibrated propellers are the two HQProp 7-inch props, so the real
catalogue sizes at 7 in and every other size is skipped with its PROPULSION_GAPS reason. Under the true pack current
(FR-30/FR-32) only 4S sets pass at 7 in. Tests that need a second feasible size stub `best_at_size`; FIXTURE packs
are test inputs, not figures."""

import dataclasses
from typing import Any, Final, Union

import pytest

from src.schemas.fpv_components import FpvPack
from src.schemas.fpv_requirements import PROP_SIZES_IN, FpvRequirements
from src.schemas.fpv_state import MASS_KEYS, FpvSizingOutput
from src.tools.database.fpv_seed import FpvCatalog, registered_fpv_catalog
from src.tools.fpv import sizing
from src.tools.fpv.calibration import motor_family, stored_calibration
from src.tools.fpv.candidate import WIRING_LEFT_OUT, FpvEvaluation
from src.tools.fpv.limits import FpvSizingError
from src.tools.fpv.prop_gate import GATE_STATEMENT
from src.tools.fpv.sizing import TW_RANK_DECIMALS, SizeFailure, best_at_size, freestyle_key, scout_key, size_fpv
from tests.fpv_fixtures import fixture_pack

CATALOG: Final[FpvCatalog] = registered_fpv_catalog()
SCOUT_MINUTES: Final[float] = 5.0  # FIXTURE requirement: below the lightest 7-in set's ~6.2 min
LONG_SCOUT_MINUTES: Final[float] = 6.5  # FIXTURE: beyond the catalogued 4S pack, within the bigger FIXTURE pack
UNREACHABLE_MINUTES: Final[float] = 30.0  # FIXTURE: no catalogued set flies this long
LOOSE_CAP_KG: Final[float] = 1.0  # FIXTURE user cap above every 7-in freestyle set
TINY_CAP_KG: Final[float] = 0.05  # FIXTURE user cap below every set
CAP_MARGIN_KG: Final[float] = 1e-4
LOW_TW: Final[float] = 2.0  # FIXTURE: a T/W floor every 7-in set clears
HOT_HIGH_ALTITUDE_M: Final[float] = 3000.0  # Review Focus 4
HOT_HIGH_ISA_OFFSET_C: Final[float] = 30.0
HOT_HIGH_MINUTES: Final[float] = 4.0  # FIXTURE: thinner air shortens hover endurance
# pinned: the hot-high design's T/W on the current catalogue and calibration, with the current limits also checked in
# sea-level ISA air (USER DECISION 2026-12-05, review I-1): the same 4S set as at sea level
HOT_HIGH_TW: Final[float] = 4.089
HOT_HIGH_TW_TOL: Final[float] = 0.005
HOT_HIGH_BEST_MINUTES: Final[str] = "best 4.91 min"  # pinned: the 4S set at 3000 m ISA+30 (4.88 before the 2026-12-29 refit)
# FIXTURE: a bigger 4S pack than the catalogue's only one
BIG_4S: Final[FpvPack] = fixture_pack(name="FIXTURE 4S 1800mAh", series=4, capacity_mah=1800.0, continuous_c=120.0,
                                      nominal_voltage_v=14.8, mass_kg=0.2)


def _scout(**over: Any) -> FpvRequirements:
    return FpvRequirements(**{"mission_name": "scout", "fpv_profile": "scout", "flight_time_min": SCOUT_MINUTES,
                              **over})


def _freestyle(**over: Any) -> FpvRequirements:
    return FpvRequirements(**{"mission_name": "freestyle", "fpv_profile": "freestyle", "prop_size_in": 7, **over})


def _evaluation(req: FpvRequirements, size_in: int = 7, catalog: FpvCatalog = CATALOG) -> FpvEvaluation:
    best = best_at_size(req, catalog, size_in, sizing.DEFAULT_ASSUMPTIONS)
    assert isinstance(best, FpvEvaluation), best
    return best


# ---- objectives ----

def test_scout_key_is_mass_then_names() -> None:
    ev = _evaluation(_scout())
    assert scout_key(ev) == (ev.mtow_kg, ev.parts.names)


def test_scout_picks_the_lightest_feasible_set() -> None:
    out = size_fpv(_scout(prop_size_in=7))
    assert (out.motor_name, out.propeller_name, out.pack_name) == (
        "Hobbywing XRotor 2807 1300KV", "HQProp 7X3.5X3V1S", "CNHL MiniStar 1300mAh 4S 120C")
    same_gear_for_tw = size_fpv(_freestyle(gps_fitted=True, thrust_to_weight_min=3.0, weight_cap_kg=LOOSE_CAP_KG))
    assert out.mtow_kg < same_gear_for_tw.mtow_kg  # ranked for T/W, the same gear gives a heavier set


def test_longer_flight_time_picks_a_bigger_pack() -> None:
    catalog = dataclasses.replace(CATALOG, packs=CATALOG.packs + (BIG_4S,))
    short = size_fpv(_scout(prop_size_in=7), catalog=catalog)
    long = size_fpv(_scout(prop_size_in=7, flight_time_min=LONG_SCOUT_MINUTES), catalog=catalog)
    assert short.pack_name == "CNHL MiniStar 1300mAh 4S 120C" and long.pack_name == BIG_4S.name
    assert long.flight_time_min >= LONG_SCOUT_MINUTES and long.mtow_kg > short.mtow_kg


def test_freestyle_picks_highest_thrust_to_weight_under_the_cap() -> None:
    loose = size_fpv(_freestyle(weight_cap_kg=LOOSE_CAP_KG))
    assert loose.propeller_name == "HQProp 7X4X3"  # higher T/W, heavier
    tight = size_fpv(_freestyle(weight_cap_kg=loose.mtow_kg - CAP_MARGIN_KG))
    assert tight.thrust_to_weight < loose.thrust_to_weight and tight.mtow_kg < loose.mtow_kg
    assert tight.weight_cap_basis == "user-stated" and tight.weight_cap_kg == loose.mtow_kg - CAP_MARGIN_KG


def test_freestyle_key_ranks_on_rounded_thrust_to_weight_first() -> None:
    ev = _evaluation(_freestyle(weight_cap_kg=LOOSE_CAP_KG))
    assert freestyle_key(ev) == (-round(ev.thrust_to_weight, TW_RANK_DECIMALS), ev.mtow_kg, ev.parts.names)


def test_freestyle_rounded_tw_tie_goes_to_the_lighter_set() -> None:
    ev = _evaluation(_freestyle(weight_cap_kg=LOOSE_CAP_KG))
    heavy_strong = dataclasses.replace(ev, thrust_to_weight=6.004, mtow_kg=0.80)  # FIXTURE values
    light_weak = dataclasses.replace(ev, thrust_to_weight=6.001, mtow_kg=0.70)
    clearly_stronger = dataclasses.replace(ev, thrust_to_weight=6.02, mtow_kg=0.90)
    assert min((heavy_strong, light_weak), key=freestyle_key) is light_weak
    assert min((heavy_strong, light_weak, clearly_stronger), key=freestyle_key) is clearly_stronger


def test_freestyle_flight_time_is_optional() -> None:
    out = size_fpv(_freestyle(weight_cap_kg=LOOSE_CAP_KG))
    assert out.flight_time_min_required is None and out.flight_time_basis is None and out.flight_time_min > 0
    assert out.gps_name is None and out.thrust_to_weight_min == 5.0


# ---- caps (Review Focus 1 and 3) ----

def test_freestyle_without_cap_asks_for_one() -> None:
    with pytest.raises(FpvSizingError, match="no sourced freestyle weight cap for 7-inch props: state weight_cap_kg"):
        size_fpv(_freestyle())


def test_user_cap_above_sourced_cap_is_refused_for_an_explicit_size() -> None:
    with pytest.raises(FpvSizingError, match=r"above the sourced 5-inch cap 0\.695 kg \(sourced: https://"):
        size_fpv(_freestyle(prop_size_in=5, weight_cap_kg=LOOSE_CAP_KG))  # listed beside the 5-in propeller gap


def test_cap_below_lightest_feasible_names_the_lightest_mtow() -> None:
    loose = size_fpv(_freestyle(weight_cap_kg=LOOSE_CAP_KG, thrust_to_weight_min=LOW_TW))
    lightest = size_fpv(_freestyle(weight_cap_kg=loose.mtow_kg - CAP_MARGIN_KG, thrust_to_weight_min=LOW_TW))
    with pytest.raises(FpvSizingError, match=r"weight cap \(2 sets\)"):  # two sets in all: `lightest` is the lighter
        size_fpv(_freestyle(weight_cap_kg=lightest.mtow_kg - CAP_MARGIN_KG, thrust_to_weight_min=LOW_TW))
    with pytest.raises(FpvSizingError, match=rf"the lightest feasible set is {lightest.mtow_kg:.3f} kg MTOW"):
        size_fpv(_freestyle(weight_cap_kg=TINY_CAP_KG, thrust_to_weight_min=LOW_TW))


def test_cap_failure_reports_the_cap_as_the_limiting_rule() -> None:
    failure = best_at_size(_freestyle(weight_cap_kg=TINY_CAP_KG), CATALOG, 7, sizing.DEFAULT_ASSUMPTIONS)
    assert isinstance(failure, SizeFailure) and failure.lightest_mtow_kg is not None
    assert any(r.startswith(sizing.RULE_WEIGHT_CAP) for r in failure.reasons)


# ---- auto (Review Focus 1 and 5) ----

def test_auto_size_skips_sizes_without_offered_props() -> None:
    out = size_fpv(_scout())
    assert out.prop_size_in == 7
    for size in (3, 4, 5, 6):
        assert any(f"{size}-inch" in n and "no offered propellers" in n for n in out.notes), size
    assert any("3-inch" in n and "No maker thrust table" in n for n in out.notes)  # its PROPULSION_GAPS reason


def _stub_sizes(monkeypatch: pytest.MonkeyPatch, by_size: dict[int, FpvEvaluation], delegate: bool) -> None:
    """Make `size_fpv` see FIXTURE bests at the given sizes; other sizes run for real (`delegate`) or fail."""
    real = sizing._best_at_size

    def fake(req: FpvRequirements, catalog: FpvCatalog, size_in: int, assumptions: Any,
             limits: Any) -> Union["sizing._SizeBest", SizeFailure]:
        if size_in in by_size:
            return sizing._SizeBest(by_size[size_in], None)
        if delegate:
            return real(req, catalog, size_in, assumptions, limits)
        return SizeFailure(size_in, ("FIXTURE gap",), None)

    monkeypatch.setattr(sizing, "_best_at_size", fake)


def _lighter_seven(seven: FpvEvaluation) -> FpvEvaluation:
    """The same set on the lighter 7-in frame: a FIXTURE best for a stubbed size."""
    light_frame = min((f for f in CATALOG.frames if f.prop_size_in == 7), key=lambda f: f.mass_kg)
    parts = dataclasses.replace(seven.parts, frame=light_frame)
    return dataclasses.replace(seven, parts=parts, mtow_kg=parts.air_mass_kg)


def test_auto_picks_the_lightest_size(monkeypatch: pytest.MonkeyPatch) -> None:
    seven = _evaluation(_scout())
    lighter = _lighter_seven(seven)
    _stub_sizes(monkeypatch, {6: lighter, 7: seven}, delegate=False)
    out = size_fpv(_scout())
    assert out.prop_size_in == 6 and out.mtow_kg == pytest.approx(lighter.mtow_kg)
    assert any("3-inch skipped: FIXTURE gap" in n for n in out.notes)


def test_auto_ranks_sizes_by_the_profile_objective(monkeypatch: pytest.MonkeyPatch) -> None:
    seven = _evaluation(_scout())
    light_weak = dataclasses.replace(_lighter_seven(seven), thrust_to_weight=4.0)  # FIXTURE size 6
    heavy_strong = dataclasses.replace(seven, thrust_to_weight=6.5)  # FIXTURE size 7: heavier, higher T/W
    _stub_sizes(monkeypatch, {6: light_weak, 7: heavy_strong}, delegate=False)
    assert size_fpv(_scout()).prop_size_in == 6  # ruling FR-33: scout takes the lighter size
    free = size_fpv(_freestyle(prop_size_in="auto", gps_fitted=True, weight_cap_kg=LOOSE_CAP_KG,
                               thrust_to_weight_min=3.0))
    assert free.prop_size_in == 7  # freestyle takes the higher T/W size


def test_auto_skips_uncapped_freestyle_sizes(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(FpvSizingError, match="7-inch: no sourced freestyle weight cap") as caught:
        size_fpv(_freestyle(prop_size_in="auto"))
    assert "4-inch" in str(caught.value)  # every size is listed; never an uncapped design
    _stub_sizes(monkeypatch, {6: _evaluation(_freestyle(weight_cap_kg=LOOSE_CAP_KG))}, delegate=True)
    out = size_fpv(_freestyle(prop_size_in="auto"))
    assert out.prop_size_in == 6
    assert any("7-inch skipped" in n and "state weight_cap_kg" in n for n in out.notes)


def test_auto_with_no_feasible_size_lists_each_size() -> None:
    with pytest.raises(FpvSizingError) as caught:
        size_fpv(_scout(flight_time_min=UNREACHABLE_MINUTES))
    message = str(caught.value)
    for size in PROP_SIZES_IN:
        assert f"{size}-inch:" in message, size
    assert "no offered propellers" in message and "flight time (" in message  # 7 in: the rule with its count


def test_explicit_size_without_offered_props_is_refused_naming_the_gap() -> None:
    with pytest.raises(FpvSizingError, match=r"5-inch: no offered propellers: No maker thrust table"):
        size_fpv(_scout(prop_size_in=5))


def test_missing_thrust_to_weight_default_is_refused_through_size_fpv() -> None:
    with pytest.raises(FpvSizingError, match=r"no sourced default for thrust_to_weight_min \(scout\): state "
                                             r"thrust_to_weight_min in the requirements"):
        size_fpv(_scout(), catalog=dataclasses.replace(CATALOG, practice=()))


def test_missing_scout_flight_time_is_refused_naming_the_field() -> None:
    with pytest.raises(FpvSizingError, match=r"no sourced default for flight_time_min \(scout\): state "
                                             r"flight_time_min"):
        size_fpv(FpvRequirements(mission_name="scout", fpv_profile="scout"))


# ---- the output ----

def test_output_mass_closes() -> None:
    out = size_fpv(_scout(payload_mass_kg=0.05))
    assert set(out.mass_breakdown) == set(MASS_KEYS)
    assert sum(out.mass_breakdown.values()) == pytest.approx(out.mtow_kg, rel=1e-12)
    assert out.mass_breakdown["payload"] == 0.05


def test_fpv_is_group_one() -> None:
    out = size_fpv(_scout())
    assert isinstance(out, FpvSizingOutput) and out.dod_group == 1 and out.airframe_topology == "fpv_quad"


def test_output_carries_limits_and_their_bases() -> None:
    out = size_fpv(_scout())
    assert out.thrust_to_weight >= out.thrust_to_weight_min == 3.0
    assert out.thrust_to_weight_basis.startswith("sourced: https://oscarliang.com")
    assert out.flight_time_min >= SCOUT_MINUTES and out.flight_time_min_required == SCOUT_MINUTES
    assert out.flight_time_basis == "user-stated" and out.weight_cap_kg is None and out.weight_cap_basis is None
    assert out.gps_name is not None and out.frame_stand_in_name == "GEPRC GEP-MOZ7"
    assert out.pack_current_a > out.full_throttle_current_a > 0 and 0 < out.hover_throttle < 1


def test_notes_report_what_is_not_modelled() -> None:
    out = size_fpv(_scout())
    assert ("phase 1: commercial frame GEPRC GEP-MOZ7 stands in; replaced by the designed frame in step 2 (310 g, "
            "upper median of 2 sourced 7-in frames)" in out.notes)
    assert WIRING_LEFT_OUT in out.notes
    assert any("Hobbywing XRotor 2807 1300KV mass" in n and "leads" in n for n in out.notes)
    assert any("ESC efficiency 0.95" in n for n in out.notes)
    assert GATE_STATEMENT in out.notes and any(n.startswith("HQProp 7X3.5X3V1S: pass") for n in out.notes)
    assert any(n.startswith("draw unpublished") for n in out.notes)


def test_notes_state_the_calibration_applied() -> None:
    # review M-2: the fitted figures the design runs on, with their provenance
    out = size_fpv(_scout())
    final = stored_calibration().final
    factors, terms = final.prop(out.propeller_name), final.drive(motor_family(out.motor_name))
    assert factors is not None and terms is not None
    figures = (f"thrust factor {factors.thrust_factor:g}", f"power factor {factors.power_factor:g}",
               f"series resistance {terms.series_resistance_ohm:g} ohm",
               f"throttle exponent {terms.throttle_exponent:g}", final.provenance)
    assert any(n.startswith(f"calibration applied (fitted, not sourced): {out.propeller_name} ")
               and all(f in n for f in figures) for n in out.notes)


def test_notes_state_the_thrust_to_weight_and_current_bases() -> None:
    out = size_fpv(_scout())
    # review M-7: what T/W assumes about pack sag, and what the pack limit rests on
    assert any(n.startswith("T/W: full throttle on the pack sagged to 3.5 V per cell") and "C rating" in n
               for n in out.notes)
    # review I-1 (user decision 2026-12-05): which airs the current limits were checked in
    assert any("worst of the take-off site air and sea-level ISA air" in n for n in out.notes)


def test_hot_high_site_lowers_thrust_to_weight() -> None:
    sea = size_fpv(_scout(flight_time_min=HOT_HIGH_MINUTES))
    hot = size_fpv(_scout(flight_time_min=HOT_HIGH_MINUTES, takeoff_altitude_m=HOT_HIGH_ALTITUDE_M,
                          isa_temperature_offset_c=HOT_HIGH_ISA_OFFSET_C))  # Review Focus 4: a design, no exception
    assert hot.thrust_to_weight == pytest.approx(HOT_HIGH_TW, abs=HOT_HIGH_TW_TOL)
    assert (hot.motor_name, hot.propeller_name, hot.pack_name) == (sea.motor_name, sea.propeller_name, sea.pack_name)
    assert hot.thrust_to_weight < sea.thrust_to_weight and hot.hover_power_w > sea.hover_power_w
    assert hot.pack_current_a == pytest.approx(sea.pack_current_a)  # full throttle is worst in sea-level air


def test_hot_high_reference_requirement_is_refused_not_sized_on_a_6s_pack() -> None:
    # Review I-1: at 3000 m ISA+30 the 5-min scout used to size on the CNHL 1500 mAh 6S pack (173.0 A against 180 A
    # in the site air). Checked also in sea-level ISA air, every 6S set is refused and the 4S sets fly too short.
    with pytest.raises(FpvSizingError) as caught:
        size_fpv(_scout(takeoff_altitude_m=HOT_HIGH_ALTITUDE_M, isa_temperature_offset_c=HOT_HIGH_ISA_OFFSET_C))
    message = str(caught.value)
    assert "flight time (" in message and HOT_HIGH_BEST_MINUTES in message and "pack C rating (" in message


def test_calibration_refusals_say_the_motor_family_is_not_calibrated() -> None:
    with pytest.raises(FpvSizingError, match=r"calibration \(\d+ sets: motor family not calibrated\)"):
        size_fpv(_scout(flight_time_min=UNREACHABLE_MINUTES, prop_size_in=7))
