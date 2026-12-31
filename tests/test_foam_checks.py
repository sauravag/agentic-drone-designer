"""EPP foam checks (spec 6.6; new checks, ruling P2): spar-channel crush and bonded length per panel, belly-pad and
nose-block impact energy (the integral energy method, `structures.foam_impact`), the pad and nose sizes stepped up
from the settings' minimums, crushed-pad belly clearances; every failure is a readable no-kit naming the part and
the check. Sizing books the blocks with the same rules.

Task 16 (the round kit retired, 2026-12-29): the kit's checks run on g1_epp_hand's foam kit on its flat pod
(`test_flat_foam_blocks._foam_kit`, from pinned inputs); the round examples (the Raptor pusher and tractor) are sized
and their foam panels checked without a kit, and asked for one they get the round-pod refusal. The round belly pad's
energy check went with the round kit."""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.aero_cad.belly_landing import BELLY_ATTITUDE_DEG, BellyContact
from src.tools.database.matcher import select_bom
from src.tools.fabrication import epp_kit, foam_checks
from src.tools.fabrication.foam_checks import (BELLY_SINK_MS, NOSE_STROKE_FRACTION, PAD_STROKE_FRACTION, FoamCheck,
                                               PanelLoad, bond_length_check, nose_block_energy_check,
                                               panel_crush_check, require, require_belly_contact)
from src.tools.fabrication.foam_parts import channel_diameter_m
from src.tools.fabrication.kit import KitUnavailable
from src.tools.fabrication.round_pod_kit import NO_ROUND_KIT
from src.tools.sizing.epp_mass import epp_block_sizes, sizing_pad_end_m
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.pod_record import sized_pod
from src.tools.structures import foam_impact
from tests.cad_helpers import RAPTOR_EPP_PUSHER_RATING_MS, _fitted_layout, epp_case, epp_requirements
from tests.reference_designs import RAPTOR_EPP_TRACTOR_RATING_MS
from tests.test_flat_foam_blocks import _foam_kit

FLAT_STATION = 0.30  # the middle of the flat foam kit's wing stations (test_flat_foam_blocks.PLACES)

SETTINGS = DEFAULT_FABRICATION
OD_M = 0.010
ENDS = (0.1, 0.6)


@dataclass(frozen=True)
class Design:
    sizing: Any
    layout: Any
    spar: Any
    tail_members: Any


@pytest.fixture(scope="module")
def tractor(catalog: Path) -> Design:
    req = epp_requirements("pod_boom_tractor")
    sizing = size_aircraft(req)
    layout = _fitted_layout(sizing, select_bom(catalog, component_needs(sizing, req)), with_propeller=True)
    return Design(sizing, layout, epp_kit.epp_spar_plan(sizing, layout, SETTINGS),
                  epp_kit.epp_tail_spars(sizing, SETTINGS))


def _panel(lift_n_m: float = 0.0, torque_nm_m: float = 0.0) -> PanelLoad:
    return PanelLoad(part="EPP wing panel FP-WR1", station="y", ends=ENDS, lift_per_span=lambda s: lift_n_m,
                     torque_per_span=lambda s: torque_nm_m, member_od=lambda s: OD_M)


def _panels(design: Design) -> list[PanelLoad]:
    return [*foam_checks.wing_panel_loads(design.sizing, design.layout, design.spar, SETTINGS),
            *foam_checks.tail_panel_loads(design.sizing, design.layout, design.tail_members, SETTINGS)]


def test_constants_are_the_controllers_calls() -> None:
    # K-26 sourced belly sink: 7 ft/s (14 CFR 23.473(d) floor); the strokes are cited as conservative (Xing et al. 2023, EPP_STROKE_SOURCE)
    assert (BELLY_SINK_MS, PAD_STROKE_FRACTION, NOSE_STROKE_FRACTION) == (2.1336, 0.5, 0.5)
    assert BELLY_ATTITUDE_DEG == 5.0


def test_panel_crush_passes_for_g1_epp_and_fails_when_allowable_cut(tractor: Design) -> None:
    panels = _panels(tractor)
    assert [p.part for p in panels][:2] == ["EPP wing panel FP-WR1", "EPP wing panel FP-WR2"]
    assert any(p.part.startswith("EPP tail panel FP-H") for p in panels)
    checks = [panel_crush_check(p, SETTINGS) for p in panels]
    assert all(c.passes for c in checks)
    root = checks[0]  # SF x w(y) / d(y): the elliptic limit lift on the local (stepped) member, worst station
    semi, (y0, y1) = tractor.layout.wing.semi_span_m, panels[0].ends
    half_lift = SETTINGS.n_limit * tractor.sizing.mtow_kg * 9.80665 / 2.0

    def pressure(y: float) -> float:
        w = 4.0 / math.pi * half_lift / semi * math.sqrt(1.0 - (y / semi) ** 2)
        return SETTINGS.safety_factor * w / panels[0].member_od(y)
    fine = [y0 + (y1 - y0) * k / 4000 for k in range(4001)]
    assert root.value_pa == pytest.approx(max(pressure(y) for y in fine), rel=1e-3)
    assert root.value_pa >= pressure(y0)
    cut = SETTINGS.model_copy(update={"epp_panel_crush_allow_pa": root.value_pa / 2.0})
    failed = panel_crush_check(panels[0], cut)
    assert not failed.passes
    assert failed.message.startswith("EPP wing panel FP-WR1: foam crush at the spar channel exceeds")
    assert "MPa at y = " in failed.message


def test_bond_length_check_uses_lift_and_pitching_moment() -> None:
    lift, torque = 40.0, 2.0
    length, d_ch = ENDS[1] - ENDS[0], channel_diameter_m(OD_M, SETTINGS)
    area = math.pi * d_ch * length
    lift_only = bond_length_check(_panel(lift), SETTINGS)
    assert lift_only.value_pa == pytest.approx(SETTINGS.safety_factor * lift * length / area, rel=1e-6)
    both = bond_length_check(_panel(lift, torque), SETTINGS)
    torque_shear = SETTINGS.safety_factor * torque * length / (area * d_ch / 2.0)
    assert both.value_pa == pytest.approx(lift_only.value_pa + torque_shear, rel=1e-6)
    assert both.passes
    weak = SETTINGS.model_copy(update={"epp_bond_shear_allow_pa": both.value_pa / 2.0})
    assert bond_length_check(_panel(lift, torque), weak).message.startswith(
        "EPP wing panel FP-WR1: bond shear over the bonded length (lift and pitching moment) exceeds")


def test_bond_torque_carries_cm0_and_control_deflection(tractor: Design) -> None:
    wing = foam_checks.wing_panel_loads(tractor.sizing, tractor.layout, tractor.spar, SETTINGS)
    outer = wing[-1]  # holds the aileron
    y_mid = 0.5 * sum(outer.ends)
    no_deflection = foam_checks.wing_pitching_moment(tractor.sizing, tractor.layout, SETTINGS, with_deflection=False)
    assert outer.torque_per_span(y_mid) > no_deflection(y_mid) > 0.0
    assert all(bond_length_check(p, SETTINGS).passes for p in _panels(tractor))


def test_nose_block_energy_check() -> None:
    """E / V_crushed, the foam in the first NOSE_STROKE_FRACTION of the block's length."""
    mass, speed, area, length = 3.0, 8.0, 0.03, 0.04
    crushed = area * NOSE_STROKE_FRACTION * length
    check = nose_block_energy_check(mass, speed, crushed, length, SETTINGS)
    assert check.value_pa == pytest.approx(0.5 * mass * speed**2 / crushed)
    assert check.passes
    small = nose_block_energy_check(mass, speed, 0.005 * NOSE_STROKE_FRACTION * length, length, SETTINGS)
    assert not small.passes
    assert small.message.startswith("EPP nose block FB-NOSE: nose-in crush at the stall speed exceeds 0.3")


def test_nose_speed_is_the_take_off_true_airspeed() -> None:
    assert foam_impact.nose_speed_ms(9.1, 8.3) == 9.1
    assert foam_impact.nose_speed_ms(None, 8.3) == 8.3  # a legacy record: the sea-level stall speed


def test_stepped_size_starts_at_the_minimum_and_stops_at_the_cap() -> None:
    assert foam_impact.stepped_size(0.040, 0.005, 0.150, lambda x: True) == 0.040
    assert foam_impact.stepped_size(0.040, 0.005, 0.150, lambda x: x >= 0.0625) == pytest.approx(0.065)
    assert foam_impact.stepped_size(0.040, 0.005, 0.068, lambda x: x >= 0.07) is None
    assert foam_impact.stepped_size(0.040, 0.005, 0.030, lambda x: True) == 0.040  # the minimum is always tried
    assert foam_impact.stepped_size(0.040, 0.005, 0.068, lambda x: x >= 0.067) == 0.068  # the cap itself is tried


def test_pad_thickness_steps_up_until_the_crushed_pad_touches_first() -> None:
    """The minimum pad fails: the pad thickens until it passes, the crushed pad still touching first, and sizing books
    that pad. (Task 16, rewritten: on the flat foam kit's runners, where the minimum fails on the runners' crush, not
    on the clearance; it was the round tractor's pad, which the clearance stepped up, and whose booked and built sizes
    then differed.)"""
    built = _foam_kit(FLAT_STATION)
    sizing, layout, placed = built.sizing, built.layout, built.components
    minimum = SETTINGS.epp_belly_pad_thickness_m
    at_min = foam_checks.pad_result(sizing, layout, placed, minimum, SETTINGS)
    assert at_min.failure is not None
    thickness = foam_checks.pad_thickness_m(sizing, layout, placed, SETTINGS)
    assert thickness > minimum
    chosen = foam_checks.pad_result(sizing, layout, placed, thickness, SETTINGS)
    assert chosen.failure is None and chosen.contact.pad_touches_first
    step = foam_impact.PAD_THICKNESS_STEP_M
    thinner = foam_checks.pad_result(sizing, layout, placed, thickness - step, SETTINGS)
    assert thinner.failure is not None
    assert epp_kit.booked_block_sizes(sizing).pad_thickness_m == pytest.approx(thickness)  # sizing books the same pad
    capped = SETTINGS.model_copy(update={"epp_block_crush_allow_pa": 1e3})
    with pytest.raises(KitUnavailable, match=r"^EPP belly pad FB-BELLY: belly-landing crush of its runners exceeds .*; "
                                             r"no belly pad FB-BELLY up to the 40\.0 mm cap passes$"):
        foam_checks.pad_thickness_m(sizing, layout, placed, capped)


def test_sizing_books_the_blocks_with_the_same_rules(tractor: Design) -> None:
    sizing = tractor.sizing
    foam = epp_kit.kit_epp_foam(sizing)
    sizes = epp_block_sizes(sizing.mtow_kg, sized_pod(sizing),
                            sizing_pad_end_m(sizing.fuselage_length_m, sizing.wing_area_m2, sizing.wingspan_m), foam)
    assert sizes.pad_thickness_m > SETTINGS.epp_belly_pad_thickness_m  # stepped up, as the kit's
    area = foam_impact.nose_frontal_area_m2(sized_pod(sizing), sizes.pad_thickness_m, is_pusher=False)
    speed = foam_impact.nose_speed_ms(sizing.v_stall_takeoff_ms, sizing.v_stall_ms)
    allow, shorter = SETTINGS.epp_block_crush_allow_pa, sizes.nose_length_m - foam_impact.NOSE_LENGTH_STEP_M
    if sizes.nose_length_m < foam_impact.NOSE_MAX_LENGTH_M:
        assert foam_impact.nose_passes(sizing.mtow_kg, speed, area, sizes.nose_length_m, allow)
    assert not foam_impact.nose_passes(sizing.mtow_kg, speed, area, shorter, allow)


def test_each_failure_is_a_readable_no_kit() -> None:
    failing = FoamCheck(part="EPP tail panel FP-HR1", check="foam crush at the spar channel", value_pa=0.34e6,
                        allowable_pa=0.21e6, where=" at s = 0.12 m")
    require([FoamCheck("EPP nose block FB-NOSE", "x", 1.0, 2.0)])  # passing checks raise nothing
    with pytest.raises(KitUnavailable, match=r"^EPP tail panel FP-HR1: foam crush at the spar channel exceeds "
                                             r"0\.21 MPa \(0\.34 MPa at s = 0\.12 m\)$"):
        require([failing])
    struck = BellyContact(pad_lowest_m=-0.1, clearances=(("gimbal turret", -0.004),), struck="gimbal turret",
                          attitude_deg=5.0)
    with pytest.raises(KitUnavailable, match="^EPP belly landing: gimbal turret strikes before the belly pad"):
        require_belly_contact(struck)
    require_belly_contact(BellyContact(-0.1, (("gimbal turret", 0.01),), None, 5.0))


def test_epp_kits_run_the_foam_checks(catalog: Path) -> None:
    """The kit path sizes the blocks and runs every check: the flat foam kit passes them all, with the blocks sizing
    booked. (Task 16: it was the round Raptor pusher's kit; the round tractor gets no kit: its pod is round.)"""
    built = _foam_kit(FLAT_STATION)
    sizing, kit = built.sizing, built.kit
    thickness = foam_checks.pad_thickness_m(sizing, built.layout, built.components, SETTINGS)
    report = foam_checks.foam_check_report(sizing, built.layout, kit.spar, epp_kit.epp_tail_spars(sizing, SETTINGS),
                                           kit.foam, built.components, thickness, SETTINGS)
    assert all(c.passes for c in report.checks) and report.belly.pad_touches_first
    assert report.pad_thickness_m >= SETTINGS.epp_belly_pad_thickness_m
    assert report.nose_length_m >= SETTINGS.epp_nose_block_length_m
    booked = epp_kit.booked_block_sizes(sizing)
    # STEP 3's invariant, booked == built, holds on the flat kit (the round pusher's pinned pairs differed)
    assert (booked.pad_thickness_m, booked.nose_length_m) == pytest.approx((report.pad_thickness_m,
                                                                            report.nose_length_m), abs=1e-6)
    tractor = epp_case(catalog, "pod_boom_tractor", SETTINGS, gust_rating_ms=RAPTOR_EPP_TRACTOR_RATING_MS)
    assert tractor.kit is None and str(tractor.refusal).startswith(NO_ROUND_KIT), tractor.refusal
    # Since 2026-12-31 the pusher is flat (pointed nose): at sizing's own pod, with no pod search, its wing-box plates
    # reach the crutch (the hand-launched flat pod plan's Task 8 owns it; the kit pod search grows the pod past it)
    pusher = epp_case(catalog, "single_boom_vtail_pusher", SETTINGS, gust_rating_ms=RAPTOR_EPP_PUSHER_RATING_MS)
    assert not pusher.layout.pod.is_round and not pusher.layout.pod.has_blunt_nose
    assert pusher.kit is None and str(pusher.refusal).startswith("the wing-box plates would reach down to the crutch"), pusher.refusal
