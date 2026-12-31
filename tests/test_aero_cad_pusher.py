"""Milestone 3 acceptance tests: the boom-end pusher, the V-tail in VSPAERO, the reference V-tail pushers and the hand launch.

Split out of test_aero_cad.py (Task 17 review, 800-line rule); shared helpers are in tests/cad_helpers.py."""


import math
from pathlib import Path
from typing import Optional

import pytest

build123d = pytest.importorskip("build123d")

from src.schemas.state import NO_KIT_PREFIX  # noqa: E402
from src.tools.aero_cad import build, cad_packer, components, stability  # noqa: E402
from src.tools.aero_cad.camera_fit import camera_note  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing  # noqa: E402
from src.tools.fabrication.kit import FOLDING_PROP_NOTE  # noqa: E402
from src.tools.fabrication.kit_mass import GEAR_NAME  # noqa: E402
from src.tools.fabrication.kit_pod import kit_pod  # noqa: E402
from src.tools.sizing.topology import surface_laminar_fraction  # noqa: E402
from src.tools.sizing.pod_record import sized_pod  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.cad_helpers import _fitted_layout, _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.reference_designs import CASES  # noqa: E402
from tests.cad_helpers import _cases, _coeffs, _pack, _synthetic_analyser  # noqa: E402
from src.tools.fabrication.round_pod_kit import round_pod_text, without_lead  # noqa: E402
from src.tools.sizing.pod_pass import ROUND_FOR_BELLY, ROUND_FOR_BOOMS  # noqa: E402

DEG: float = math.pi / 180.0


# ------------------------------------------------- boom-end pusher: station, clearance (phase 2, Task 6) ---
from dataclasses import replace as _replace  # noqa: E402

from src.tools.aero_cad.clearance import BELLY_LANDING_PITCH_DEG, PropClearance, prop_clearance  # noqa: E402
from src.tools.gear import (PROP_TIP_CLEARANCE_FRACTION, GearGeometry, cuts_nose_leg,
                            GearInputs, PropellerDisc, gear_mass_kg, landing_gear)  # noqa: E402
from src.tools.sizing import layouts as sizing_layouts  # noqa: E402


def _pusher_layout(sizing, bom, station: float = 0.30) -> AircraftLayout:
    """The pusher's layout on its own pod: a round pod grown for its parts, or a flat one as sized (the hand-launched
    EPP pusher since 2026-12-31: a flat pod with a pointed nose)."""
    if not sized_pod(sizing).is_round:
        return layout_from_sizing(sizing, station, propeller_diameter_m=bom.cruise_propeller.diameter_m)
    diameter: float = max(sizing.fuselage_diameter_m, kit_pod(sizing, bom).pod.width_m)
    return layout_from_sizing(sizing, station,
                              PodShape.round_pod(diameter,
                                                 components.required_fuselage_length_m(sizing, bom, diameter)),
                              propeller_diameter_m=bom.cruise_propeller.diameter_m)


def _layout_gear(sizing, layout: AircraftLayout, launch: str, x_cg: float) -> GearGeometry:
    """The gear the packer builds: the sized airframe (as the flight model reads it) with the layout's propeller."""
    p = layout.propeller
    return landing_gear(GearInputs(launch, sized_pod(sizing), sizing.mean_chord_m,
                                   sizing.wingspan_m, x_cg, PropellerDisc(p.x_m, p.z_m, p.diameter_m)))


def _pack_pusher(sizing, bom, tmp_path: Path) -> cad_packer.PackingResult:
    lay = _pusher_layout(sizing, bom)
    return cad_packer.pack_layout(sizing, bom, _synthetic_aero(lay), lay, _synthetic_oml(lay, tmp_path / "oml.step"))


def test_cruise_motor_sits_ahead_of_its_station(round_designs: dict, vtail_hand) -> None:
    sizing, bom = round_designs["g1"]  # a pointed nose (a blunt one's motor: `test_nose_mount`)
    tractor = components.cruise_motor(bom, layout_from_sizing(sizing))
    assert tractor.x_max == pytest.approx(-components.COMPONENT_GAP_M) and tractor.center_m[1:] == (0.0, 0.0)
    vsizing, vbom = vtail_hand
    lay = _pusher_layout(vsizing, vbom)
    pusher = components.cruise_motor(vbom, lay)
    assert pusher.x_max == pytest.approx(lay.propeller.x_m)
    assert pusher.x_min >= lay.tail_boom.x_end_m and pusher.center_m[2] == lay.tail_boom.z_m
    esc_kg = vbom.cruise_esc.mass_kg if vbom.cruise_esc is not None else 0.0  # matched BOMs carry the cruise ESC
    assert pusher.mass_kg == pytest.approx(vbom.cruise_motor.mass_kg + vbom.cruise_propeller.mass_kg + esc_kg)
    assert not pusher.is_internal


def test_vertical_clearance_is_level(vtail_g2) -> None:
    sizing, bom = vtail_g2
    lay = _pusher_layout(sizing, bom)
    x_cg = lay.wing.x_ac_m
    gear = _layout_gear(sizing, lay, "vertical", x_cg)
    clearance = prop_clearance(lay, gear, "vertical")
    assert clearance.ground_m == pytest.approx(lay.propeller.z_m - lay.propeller.diameter_m / 2 + gear.leg_height_m)


def test_hand_launched_pusher_needs_folding_prop(vtail_hand) -> None:
    sizing, bom = vtail_hand
    lay = _pusher_layout(sizing, bom)
    x_cg = lay.wing.x_ac_m
    gear = _layout_gear(sizing, lay, "hand", x_cg)
    clearance = prop_clearance(lay, gear, "hand")
    assert gear.kind == "none"
    assert clearance.ground_m is None and clearance.belly_m is not None
    assert clearance.needs_folding_prop


def test_belly_line_is_taken_at_the_landing_pitch(round_designs: dict) -> None:
    """Hand-launched tractor with a tiny propeller: clear of the belly line at BELLY_LANDING_PITCH_DEG, no fold (a belly
    lander has a round pod)."""
    sizing, _ = round_designs["g1"]
    lay = layout_from_sizing(sizing, propeller_diameter_m=0.02)
    clearance = prop_clearance(lay, GearGeometry("none", (), 0.0), "hand")
    pitch = math.radians(BELLY_LANDING_PITCH_DEG)
    tip_drop = -0.01 * math.cos(pitch)  # tip of the disc at the nose (x = 0)
    lowest = min(-lay.fuselage_diameter_m / 2 * math.cos(pitch) - 0.80 * lay.fuselage_length_m * math.sin(pitch),
                 -lay.tail_boom.diameter_m / 2 * math.cos(pitch) - lay.tail_boom.x_end_m * math.sin(pitch))
    assert clearance.belly_m == pytest.approx(tip_drop - lowest)
    assert clearance.belly_m > PROP_TIP_CLEARANCE_FRACTION * 0.01 and not clearance.needs_folding_prop


def test_epp_hand_launched_tractor_always_folds(designs: dict) -> None:
    """Spec 6.1: an EPP tractor carries the folding-propeller requirement even when its tip clears the belly."""
    lay = layout_from_sizing(designs["g1"][0], propeller_diameter_m=0.02)
    assert prop_clearance(lay, GearGeometry("none", (), 0.0), "hand", epp_wing=True).needs_folding_prop


def test_prop_disc_into_tail_is_a_collision(vtail_hand, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                            no_kit: None) -> None:
    monkeypatch.setattr(sizing_layouts, "PUSHER_TAIL_GAP_FRACTION", -0.5)  # disc pulled into the V-tail
    sizing, bom = vtail_hand
    result = _pack_pusher(sizing, bom, tmp_path)
    assert result.clearance.tail_gap_m < 0
    assert result.collision_count >= 1 and not result.is_balanced


def test_prop_ground_strike_is_reported(vtail_g2, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                        no_kit: None) -> None:
    real = cad_packer.as_built_gear

    def short_legs(sizing, x_cg_m: float, propeller: PropellerDisc, tail_point=None, z_cg_m=None) -> GearGeometry:
        gear = real(sizing, x_cg_m, propeller, tail_point, z_cg_m)
        stub = sizing.fuselage_diameter_m / 2
        return _replace(gear, contacts=tuple(_replace(c, z_m=-stub) for c in gear.contacts), leg_height_m=stub)

    monkeypatch.setattr(cad_packer, "as_built_gear", short_legs)
    sizing, bom = vtail_g2  # the vertical V-tail pusher stands on legs (Task 13g: the wheeled one is retired)
    result = _pack_pusher(sizing, bom, tmp_path)
    assert result.clearance.ground_m < 0
    assert result.collision_count >= 1 and not result.is_balanced


def test_vtail_pusher_balances_on_host(vtail_hand, tmp_path: Path) -> None:
    """Task 13g: on the hand-launched V-tail pusher (the wheeled G1 V-tail and its gear are retired): no gear, the
    belly line instead of the ground."""
    sizing, bom = vtail_hand
    design = build.balance_design(sizing, bom, _synthetic_analyser(tmp_path))
    packing = design.packing
    assert packing.is_balanced and packing.interference_count == 0
    assert design.layout.propeller.is_pusher
    assert design.layout.propeller.diameter_m == bom.cruise_propeller.diameter_m
    assert packing.gear.kind == "none" and packing.clearance.ground_m is None
    assert packing.clearance.tail_gap_m > 0 and packing.clearance.belly_m is not None
    # Task 16 rewrite (was: Task 8's kit, with its motor wiring note); since 2026-12-31 (Task 1 of the hand-launched
    # flat pod plan) the EPP pusher is flat with a pointed nose, and its kit is refused in words of its own until that
    # plan's later tasks make it ready, never in the round pod's
    assert not design.layout.pod.is_round and not design.layout.pod.has_blunt_nose
    assert packing.kit is None and (packing.kit_warning or "").startswith(NO_KIT_PREFIX)
    assert without_lead(round_pod_text(ROUND_FOR_BELLY)) not in packing.kit_warning


# Task 16: the round V-tail pusher's kit at every balance station went with the round kit (a hand-launched design
# keeps a round pod and gets no kit); the flat V-tail pusher kit: test_fabrication_kit_vtail.py


def test_g2_vtail_pusher_packs_no_kit_and_says_why(vtail_g2, tmp_path: Path) -> None:
    """Task 7 (M5; was "packs its kit with the default stock", on a 6 mm pin at e/d 1.04 / 1.69): the run falls back to
    the shell model and says why. Task 16: the reason is its round pod (lift booms)."""
    sizing, bom = vtail_g2
    lay = _pusher_layout(sizing, bom, 0.35)
    result = cad_packer.pack_layout(sizing, bom, _synthetic_aero(lay), lay, _synthetic_oml(lay, tmp_path / "oml.step"))
    # Task 16 rewrite: the G2 V-tail (lift booms) keeps a round pod, which gets no kit (was the socket's refusal)
    assert result.kit is None and result.kit_warning == NO_KIT_PREFIX + without_lead(round_pod_text(ROUND_FOR_BOOMS))


KIT_BUILDING_VTAIL_STATION: float = 0.30  # the station the host V-tail balance settles at


def test_packed_kit_notes_the_folding_prop_when_the_clearance_needs_one(kit_designs: dict, tmp_path: Path,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    """Task 16: on g1's flat kit, the one packed kit (was the round V-tail pusher's kit, which a hand-launched design no
    longer gets; its motor wiring note: test_fabrication_kit_vtail.py)."""
    real = cad_packer.prop_clearance

    def folding(layout, gear, launch, **kwargs):
        return _replace(real(layout, gear, launch, **kwargs), needs_folding_prop=True)

    monkeypatch.setattr(cad_packer, "prop_clearance", folding)
    result = _pack(kit_designs, "g1", tmp_path)
    assert result.kit is not None, result.kit_warning
    # the packer's folding-prop note last, once; on a flat pod only the camera's note, which the packer adds after it
    # when the camera stands out (`cad_packer._noted_kit`), may follow it
    camera = camera_note(result.camera)
    notes = result.kit.notes if camera is None else result.kit.notes[:-1]
    assert camera is None or result.kit.notes[-1] == camera
    assert notes[-1] == FOLDING_PROP_NOTE and result.kit.notes.count(FOLDING_PROP_NOTE) == 1


def test_packing_carries_the_real_gear_and_clearance(kit_designs: dict, packed) -> None:
    r = packed("g1")
    sizing, bom = kit_designs["g1"]
    lay = _fitted_layout(sizing, bom)
    assert r.propeller == _replace(lay.propeller, diameter_m=bom.cruise_propeller.diameter_m)
    assert r.gear.kind == "tricycle" and isinstance(r.clearance, PropClearance)
    assert r.clearance.tail_gap_m > 0 and r.clearance.ground_m > 0
    gear_item = next(i for i in r.mass_items if i.name == GEAR_NAME)
    # Task 16 re-pin (flat kit): g1's blunt nose has its nose leg cut by the kit, so the residual gear item leaves it out
    # (0.3725 -> 0.1756 kg on the flat g1 as closed)
    assert cuts_nose_leg(lay.pod)
    assert gear_item.mass_kg == pytest.approx(gear_mass_kg(r.gear, sizing.airframe_topology, sizing.mtow_kg,
                                                           nose_leg_cut=True))


def test_a_mount_shorter_than_its_motor_is_made_as_long_as_the_motor(vtail_hand,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """Task 13a fix round 2: the hub stands at least the matched motor and its plate behind the boom's end, so the old
    packing error (a 13 mm mount for a 26 mm motor) cannot arise from a layout any more (`_check_motor_mount` stays for
    one built by hand)."""
    monkeypatch.setattr(sizing_layouts, "PUSHER_MOTOR_MOUNT_FRACTION", 0.05)
    sizing, bom = vtail_hand
    lay = _pusher_layout(sizing, bom)
    cad_packer._check_motor_mount(lay, bom)
    assert lay.propeller.x_m - lay.tail_boom.x_end_m >= bom.cruise_motor.length_m


def test_strike_is_warned_once_for_the_final_design(vtail_g2, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                    caplog: pytest.LogCaptureFixture, no_kit: None) -> None:
    import logging

    real = cad_packer.as_built_gear

    def short_legs(sizing, x_cg_m: float, propeller: PropellerDisc, tail_point=None, z_cg_m=None) -> GearGeometry:
        gear = real(sizing, x_cg_m, propeller, tail_point, z_cg_m)
        stub = sizing.fuselage_diameter_m / 2
        return _replace(gear, contacts=tuple(_replace(c, z_m=-stub) for c in gear.contacts), leg_height_m=stub)

    monkeypatch.setattr(cad_packer, "as_built_gear", short_legs)
    sizing, bom = vtail_g2  # on legs: the vertical V-tail pusher (Task 13g)
    with caplog.at_level(logging.DEBUG):
        design = build.balance_design(sizing, bom, _synthetic_analyser(tmp_path))
    strikes = [r for r in caplog.records if "propeller strike" in r.getMessage()]
    assert design.total_iterations > 1
    assert [r.levelno for r in strikes if r.levelno >= logging.WARNING] == [logging.WARNING]
    assert sum(r.levelno == logging.DEBUG for r in strikes) == design.total_iterations


# ----------------------------------------------------------- V-tail ruddervators in VSPAERO (Docker, Task 7) ---
def test_vtail_panel_derivatives_from_vspaero(vtail_hand, tmp_path: Path) -> None:
    """Each ruddervator deflected alone: both panels pitch nose-down for trailing edge down, the symmetric sum is the
    elevator power, the antisymmetric difference yaws (rudder convention), and the roll couplings are opposite."""
    pytest.importorskip("openvsp")
    from src.tools.aero_cad.openvsp_builder import analyse_layout

    sizing, bom = vtail_hand
    layout = layout_from_sizing(sizing, propeller_diameter_m=bom.cruise_propeller.diameter_m)
    aero, vsp3, *_ = analyse_layout(layout, sizing, CASES["g1_epp_hand"].service_ceiling_m, tmp_path)
    panels = {s.name: s for s in aero.control_surfaces}
    assert list(panels) == ["aileron", "ruddervator_left", "ruddervator_right"]
    left, right = panels["ruddervator_left"], panels["ruddervator_right"]
    assert left.cm_per_rad < 0 and right.cm_per_rad < 0  # positive deflection = trailing edge down
    assert aero.cm_delta_e_per_rad == pytest.approx(left.cm_per_rad + right.cm_per_rad) and aero.cm_delta_e_per_rad < 0
    assert aero.cn_delta_r_per_rad == pytest.approx(left.cn_per_rad - right.cn_per_rad)
    assert abs(aero.cn_delta_r_per_rad) > 1e-3 and aero.cn_delta_r_per_rad < 0  # trailing edges left -> nose left
    assert left.cl_roll_per_rad * right.cl_roll_per_rad < 0  # left/right roll coupling of opposite sign
    assert left.cn_per_rad < 0 < right.cn_per_rad  # a panel's trailing edge down pushes the tail away from it
    assert aero.cl_delta_a_per_rad > 1e-4 and aero.cm_alpha_per_rad < 0 and aero.cn_beta_per_rad > 0
    assert "VTailPair" in Path(vsp3).read_text()


def test_vtail_convention_check_rejects_a_swapped_panel_pair(g1_layout: AircraftLayout) -> None:
    """Swapping the panels (or an inverted geometry) makes the antisymmetric pair yaw the wrong way: refused."""
    ref = stability.ReferenceGeometry(sref_m2=0.8, cref_m=0.3, bref_m=2.0, x_ref_m=0.6)
    right = _coeffs(0.0, d_cmy=-0.145, d_cmx=0.003, d_cmz=-0.007, d_cl=0.05)  # raw (1, 0): right panel TE down
    left = _coeffs(0.0, d_cmy=0.148, d_cmx=0.003, d_cmz=-0.007, d_cl=-0.05)  # raw (0, 1): left panel TE up
    vtail = _cases(elevator=None, rudder=None, ruddervator_left=left, ruddervator_right=right)
    out = stability.derive_stability(vtail, ref, g1_layout, cd0=0.03, cl_cruise=0.6)
    names = [s.name for s in out.control_surfaces]
    assert names == ["aileron", "ruddervator_left", "ruddervator_right"]
    swapped = _cases(elevator=None, rudder=None, ruddervator_left=right, ruddervator_right=left)
    with pytest.raises(stability.AeroAnalysisError, match="ruddervator"):
        stability.derive_stability(swapped, ref, g1_layout, cd0=0.03, cl_cruise=0.6)


_VTAIL_REF = stability.ReferenceGeometry(sref_m2=0.8, cref_m=0.3, bref_m=2.0, x_ref_m=0.6)
_RAW_RIGHT = dict(d_cmy=-0.145, d_cmx=0.003, d_cmz=-0.007, d_cl=0.05)  # raw (1, 0): right panel, G1-like values
_RAW_LEFT = dict(d_cmy=0.148, d_cmx=0.003, d_cmz=-0.007, d_cl=-0.05)  # raw (0, 1): left panel


def test_vtail_gate_rejects_raw_panels_that_pitch_together(g1_layout: AircraftLayout) -> None:
    """The raw (pre-normalisation) panel cases pitching with the same sign break the mirrored-pair convention: the
    symmetric deflection would not pitch. The normalised records alone could never show this."""
    same_sign_left = _coeffs(0.0, **{**_RAW_LEFT, "d_cmy": -0.148, "d_cmx": -0.003, "d_cmz": 0.007})
    bad = _cases(elevator=None, rudder=None, ruddervator_left=same_sign_left,
                 ruddervator_right=_coeffs(0.0, **_RAW_RIGHT))
    with pytest.raises(stability.AeroAnalysisError, match="mirrored pair"):
        stability.derive_stability(bad, _VTAIL_REF, g1_layout, cd0=0.03, cl_cruise=0.6)


def test_vtail_gate_rejects_a_case_with_both_panels_deflected_symmetrically(g1_layout: AircraftLayout) -> None:
    """Gains (1, -1) instead of (1, 0): both panels move together, pitch twice as hard, neither rolls nor yaws."""
    symmetric_pair = _coeffs(0.0, d_cmy=-0.298, d_cmx=0.0, d_cmz=0.0, d_cl=0.105)
    bad = _cases(elevator=None, rudder=None, ruddervator_left=_coeffs(0.0, **_RAW_LEFT),
                 ruddervator_right=symmetric_pair)
    with pytest.raises(stability.AeroAnalysisError, match="ruddervator_right case does not yaw"):
        stability.derive_stability(bad, _VTAIL_REF, g1_layout, cd0=0.03, cl_cruise=0.6)


def test_live_tractor_thrust_station_matches_the_legacy_path(round_designs: dict, tmp_path: Path) -> None:
    """A tractor CAD record that carries the packed propeller station (Task 6) exports exactly the JSBSim file the
    legacy record (no station: nose hub) gives, so the golden reference tractor is unchanged."""
    from src.tools.flight_control.flight_model import build_flight_model
    from src.tools.flight_control.jsbsim_exporter import export_jsbsim
    from tests.test_flight_control import load_design

    sizing, bom = round_designs["g1"]  # the legacy record's round g1
    packing = build.balance_design(sizing, bom, _synthetic_analyser(tmp_path)).packing
    assert (packing.propeller.x_m, packing.propeller.z_m) == (0.0, 0.0) and not packing.propeller.is_pusher
    req, fsizing, fbom, aero, cad = load_design("g1")
    # Task 16 rewrite: the stored g1 record is now the flat g1's, which carries its own blunt nose's station; the
    # legacy record is that record with no station (was the stored record itself, the round g1's, which had none)
    legacy = cad.model_copy(update={"propeller_x_m": None, "propeller_z_m": None})
    live = cad.model_copy(update={"propeller_x_m": packing.propeller.x_m, "propeller_z_m": packing.propeller.z_m})
    legacy_xml = export_jsbsim(build_flight_model(req, fsizing, fbom, aero, legacy), tmp_path / "legacy").xml_path
    live_model = build_flight_model(req, fsizing, fbom, aero, live)
    assert (live_model.propeller_x_m, live_model.propeller_z_m) == (packing.propeller.x_m, packing.propeller.z_m)
    live_xml = export_jsbsim(live_model, tmp_path / "live").xml_path
    assert live_xml.read_text() == legacy_xml.read_text()


# ------------------------------------- reference V-tail pushers and hand launch close (phase 2, Task 9) ---


def _close(case: str, designs: dict, tmp_path: Path) -> build.BalancedDesign:
    """A reference design closed on the host: sizing + BOM (the `designs` fixture), the balance search with the
    synthetic aero, and the kit."""
    sizing, bom = designs[case]
    return build.balance_design(sizing, bom, _synthetic_analyser(tmp_path))


@pytest.mark.parametrize("case", ["g2_vtail"])
def test_vtail_pusher_closes_sizing_and_cad(case: str, designs: dict, tmp_path: Path) -> None:
    design = _close(case, designs, tmp_path)
    assert design.layout.propeller.is_pusher
    assert design.packing.is_balanced and design.packing.interference_count == 0
    assert design.packing.kit is not None or NO_KIT_PREFIX in (design.packing.kit_warning or "")
    assert design.packing.clearance.ground_m is None or design.packing.clearance.ground_m >= 0


def test_g2_vtail_reference_has_no_kit_on_default_stock(designs: dict, tmp_path: Path) -> None:
    """Task 8 ruling: the G2 V-tail's wing-root torque overloads the default anti-rotation pin stock, so the run says
    why instead of building a kit."""
    packing = _close("g2_vtail", designs, tmp_path).packing
    assert packing.kit is None and (packing.kit_warning or "").startswith(NO_KIT_PREFIX)


def test_hand_launched_g1_closes(designs: dict, tmp_path: Path) -> None:
    """Task 16 rewrite (was saved g1_hand's record and its round kit, with the folding-propeller note in the kit's
    notes): the hand-launched G1 as sized closes on its round pod with the round pod's refusal and no kit."""
    sizing, _ = designs["g1_hand"]
    assert sizing.launch_method == "hand" and sizing.gear_kind == "none"
    packing = _close("g1_hand", designs, tmp_path).packing
    assert packing.is_balanced and packing.interference_count == 0
    assert packing.gear.kind == "none" and GEAR_NAME not in {i.name for i in packing.mass_items}
    assert packing.clearance.ground_m is None and packing.clearance.belly_m is not None
    assert packing.kit is None and packing.kit_warning == NO_KIT_PREFIX + without_lead(round_pod_text(ROUND_FOR_BELLY))


# --------------------------------------- hand launch assumes 30 % laminar flow (phase 2, Task 9 fix round 2) ---
SIZING_VSPAERO_CD0_TOLERANCE: float = 0.05  # same laminar assumption on both sides: the build-ups agree to 5 %


@pytest.fixture()
def openvsp():
    """The OpenVSP module (Docker toolchain); the test is skipped where it is not installed."""
    return pytest.importorskip("openvsp")


def _parasite(case: str, designs: dict, tmp_path: Path, laminar_fraction: Optional[float]) -> tuple[object, float]:
    from src.tools.aero_cad import openvsp_builder as ob  # imports openvsp: only after the fixture's skip check

    sizing, bom = designs[case]
    layout = _fitted_layout(sizing, bom)
    model = ob.build_model(layout, tmp_path, laminar_fraction)
    ob.vsp.SetVSP3FileName(str(tmp_path / "model.vsp3"))  # ParasiteDrag writes its tables next to this file
    cond = ob.flight_condition(layout, sizing, CASES[case].service_ceiling_m)
    return sizing, ob.parasite_cd0(model, cond)


def _surface_laminar_percent(vsp) -> dict[str, float]:
    return {vsp.GetGeomName(g): vsp.GetParmVal(vsp.GetParm(g, "PercLam", "ParasiteDragProps"))
            for g in vsp.FindGeoms()}


def test_hand_launched_vspaero_cd0_takes_the_30_percent_laminar_surfaces_and_matches_sizing(
        openvsp, designs: dict, tmp_path: Path) -> None:
    sizing, laminar = _parasite("g1_hand", designs, tmp_path / "lam", surface_laminar_fraction("hand"))
    _, turbulent = _parasite("g1_hand", designs, tmp_path / "turb", None)
    assert laminar < turbulent
    assert laminar == pytest.approx(sizing.cd0, rel=SIZING_VSPAERO_CD0_TOLERANCE)


def test_runway_design_keeps_the_fully_turbulent_parasite_build_up(openvsp, designs: dict, tmp_path: Path) -> None:
    sizing, _ = designs["g1"]
    assert surface_laminar_fraction(sizing.launch_method) is None
    _, cd0 = _parasite("g1", designs, tmp_path, None)
    assert cd0 > 0.0 and set(_surface_laminar_percent(openvsp).values()) == {0.0}


def test_exported_vsp3_of_a_hand_launched_design_carries_its_laminar_fraction(openvsp, designs: dict,
                                                                              tmp_path: Path) -> None:
    """The saved oml.vsp3 reproduces the ParasiteDrag analysis: 30 % laminar on the wing and tails only."""
    from src.tools.aero_cad import openvsp_builder as ob

    sizing, bom = designs["g1_hand"]
    ob.build_model(_fitted_layout(sizing, bom), tmp_path, surface_laminar_fraction(sizing.launch_method))
    vsp3, _ = ob.export_oml(tmp_path)
    openvsp.VSPRenew()
    openvsp.ReadVSPFile(str(vsp3))
    percent = _surface_laminar_percent(openvsp)
    assert {name: percent[name] for name in ("Wing", "HTail", "VTail")} == pytest.approx(
        {"Wing": 30.0, "HTail": 30.0, "VTail": 30.0})
    assert percent["Fuselage"] == 0.0 and percent["TailBoom"] == 0.0
