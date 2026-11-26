"""EPP foam checks (spec 6.6; new checks, ruling P2): spar-channel crush and bonded length per panel, belly-pad and
nose-block impact energy; every failure is a readable no-kit naming the part and the check."""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.tools.aero_cad.belly_landing import BELLY_ATTITUDE_DEG, BellyContact
from src.tools.database.matcher import select_bom
from src.tools.fabrication import epp_kit, foam_checks
from src.tools.fabrication.foam_checks import (BELLY_SINK_MS, NOSE_STROKE_FRACTION, PAD_STROKE_FRACTION, FoamCheck,
                                               PanelLoad, belly_pad_energy_check, bond_length_check,
                                               nose_block_energy_check, panel_crush_check, require,
                                               require_belly_contact)
from src.tools.fabrication.foam_parts import channel_diameter_m
from src.tools.fabrication.kit import KitUnavailable
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.ui.examples import G1_HAND_LAUNCH
from tests.cad_helpers import _fitted_layout
from tests.test_foam_parts import _case

SETTINGS = DEFAULT_FABRICATION
LIGHT = {"payload_mass_kg": 0.5, "endurance_hours": 1.0}  # the EPP example mission (user decision 2026-11-26)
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
    req = OperationalRequirements.model_validate({**G1_HAND_LAUNCH.model_dump(), "wing_material": EPP_WING,
                                                   "airframe_layout": "pod_boom_tractor", **LIGHT})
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
    assert (BELLY_SINK_MS, PAD_STROKE_FRACTION, NOSE_STROKE_FRACTION) == (1.5, 0.5, 0.5)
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


def test_belly_pad_energy_check() -> None:
    mass, width, thickness = 3.0, 0.08, 0.015
    pad = ((0.14, -0.095), (0.52, -0.095))
    stroke = PAD_STROKE_FRACTION * thickness
    patch = width * stroke / math.sin(math.radians(BELLY_ATTITUDE_DEG))
    check = belly_pad_energy_check(mass, pad, width, thickness, SETTINGS)
    assert check.value_pa == pytest.approx(0.5 * mass * BELLY_SINK_MS**2 / (patch * stroke), rel=1e-6)
    assert check.allowable_pa == SETTINGS.epp_block_crush_allow_pa and check.passes
    heavy = belly_pad_energy_check(40.0, pad, width, thickness, SETTINGS)
    assert not heavy.passes
    assert heavy.message.startswith("EPP belly pad FB-BELLY: belly-landing crush exceeds 0.3")


def test_nose_block_energy_check() -> None:
    mass, speed, area, length = 3.0, 8.0, 0.03, 0.04
    check = nose_block_energy_check(mass, speed, area, length, SETTINGS)
    assert check.value_pa == pytest.approx(0.5 * mass * speed**2 / (area * NOSE_STROKE_FRACTION * length))
    assert check.passes
    small = nose_block_energy_check(mass, speed, 0.005, length, SETTINGS)
    assert not small.passes
    assert small.message.startswith("EPP nose block FB-NOSE: nose-in crush at the stall speed exceeds 0.3")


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
    """The kit path runs every check: the pusher example passes them all and builds; the tractor example's 40 mm chin
    bumper does not absorb a nose-in at the stall speed (about 0.68 MPa against 0.30), an honest no-kit naming the
    part and the check (reported in Task 5; the user decides the fix, the allowables stay)."""
    pusher = _case(catalog, "single_boom_vtail_pusher", with_foam_checks=True)
    report = foam_checks.foam_check_report(pusher.sizing, pusher.layout, pusher.kit.spar,
                                           epp_kit.epp_tail_spars(pusher.sizing, SETTINGS), pusher.kit.foam,
                                           pusher.placed, SETTINGS)
    assert all(c.passes for c in report.checks) and report.belly.pad_touches_first
    with pytest.raises(KitUnavailable, match=r"^EPP nose block FB-NOSE: nose-in crush at the stall speed exceeds "
                                             r"0\.3 MPa \(0\.6\d+ MPa over \d+ cm² and a 20\.0 mm stroke\)$"):
        _case(catalog, "pod_boom_tractor", with_foam_checks=True)
