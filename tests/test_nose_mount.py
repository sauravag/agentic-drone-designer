"""The blunt nose of the two flat Group 1 aircraft on wheels (pod and boom plan, Task 11b): what holds the motor, the
nose wheel's leg and the camera, that nothing is in the way of anything, and that both balance. The neutral point is the
code's own (VSPAERO's share stored); no design uses a flat pod before Task 13."""

import dataclasses
import math
from functools import lru_cache
from pathlib import Path
from tempfile import mkdtemp
from typing import Final

import numpy as np
import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import camera_fit, components, stability  # noqa: E402
from src.tools.aero_cad.cad_packer import PackingResult, pack_layout  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing  # noqa: E402
from src.tools.aero_cad.nose_gear import NoseLeg, leg_clashes, nose_leg  # noqa: E402
from src.tools.aero_cad.placed import PlacedComponent, chin_payload, hung_camera_top_m  # noqa: E402
from src.tools.fabrication import nose_checks, nose_loads, nose_mount  # noqa: E402
from src.tools.fabrication.joint_scene import CLASH_M3, common_m3  # noqa: E402
from src.tools.fabrication.kit import Kit, KitPart, part_solid  # noqa: E402
from src.tools.fabrication.kit_gate import default_station_layout  # noqa: E402
from src.tools.fabrication.kit_pod import kit_pod  # noqa: E402
from src.tools.fabrication.motor_mount import mount_fault  # noqa: E402
from src.tools.fabrication.side_plate_tabs import TabCheck  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable, StationRefusal  # noqa: E402
from src.tools.gear import GearInputs, PropellerDisc, landing_gear, nose_leg_x_m  # noqa: E402
from src.tools.propulsion.propulsor import propulsor_from_parts, shaft_for_thrust  # noqa: E402
from src.tools.sizing.pod_shape import BLUNT_NOSE_RADIUS_M, PodShape  # noqa: E402
from tests.cad_helpers import _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.pod_fixtures import (S, contents_design, flat_design, flat_layout, on_pod,  # noqa: E402
                                passes_but_for_its_boom)

SEED: Final[int] = 112
RANDOM_CASES: Final[int] = 300
CASES: Final[tuple[str, ...]] = ("g1", "g1_vtail")
PODS: Final[dict[str, PodShape]] = {
    "g1": PodShape.flat(0.1122, 0.10323, 0.687, BLUNT_NOSE_RADIUS_M),
    "g1_vtail": PodShape.flat(0.1161, 0.10733, 0.800, BLUNT_NOSE_RADIUS_M)}
STATIONS: Final[dict[str, float]] = {"g1": 0.36, "g1_vtail": 0.44}
# (the wing's and tail's neutral point behind the wing's quarter chord, in chords; the lift slope per radian): VSPAERO,
# OpenVSP 3.56, 2026-12-24. They depend on the tail arm alone, not on the pod or the wing's place on it.
VSPAERO: Final[dict[str, tuple[float, float]]] = {"g1": (0.206, 5.70), "g1_vtail": (0.237, 5.86)}


@dataclasses.dataclass(frozen=True)
class Packed:
    sizing: SizingOutput
    bom: SelectedBOM
    layout: AircraftLayout
    result: PackingResult

    @property
    def kit(self) -> Kit:
        assert self.result.kit is not None, self.result.kit_warning
        return self.result.kit

    def part(self, name: str) -> PlacedComponent:
        return next(c for c in self.result.components if c.name == name)

    def ply(self, label: str) -> KitPart:
        return next(p for p in self.kit.parts if p.label == label)

    @property
    def leg(self) -> NoseLeg:
        leg = nose_leg(components.with_bom_propeller(self.layout, self.bom), self.result.gear)
        assert leg is not None
        return leg


def _np_offset(case: str, sizing: SizingOutput, layout: AircraftLayout) -> float:
    wing, (offset, slope) = layout.wing, VSPAERO[case]
    reference = stability.ReferenceGeometry(sizing.wing_area_m2, wing.mac_m, 2.0 * wing.semi_span_m, wing.x_ac_m)
    return offset - stability.fuselage_cm_alpha_per_rad(layout, reference) / slope


@lru_cache(maxsize=None)
def packed(case: str) -> Packed:
    sizing, bom = contents_design(case)
    design = flat_design(sizing, bom, PODS[case], STATIONS[case])
    layout = flat_layout(design, bom, STATIONS[case])
    step = _synthetic_oml(layout, Path(mkdtemp()) / "oml.step")
    aero = _synthetic_aero(layout, _np_offset(case, design, layout))
    return Packed(design, bom, layout, pack_layout(design, bom, aero, layout, step, S))


@lru_cache(maxsize=None)
def solids_of(case: str) -> dict[str, bd.Shape]:
    return {p.label: part_solid(p, S) for p in packed(case).kit.parts}


def _loads(case: str) -> nose_loads.NoseLoads:
    p = packed(case)
    return nose_loads.nose_loads(p.sizing, components.with_bom_propeller(p.layout, p.bom), p.result.components, S)


def _found(case: str, loads: nose_loads.NoseLoads, has_camera: bool = True) -> dict[str, TabCheck]:
    p = packed(case)
    at = nose_checks.geometry_of(p.kit.parts, p.layout, S)
    plate_m = nose_checks._plate_width_m(p.kit)
    return {c.name: c for c in nose_checks.checks(at, loads, p.part("payload") if has_camera else None, plate_m, S)}


# ------------------------------------------------------------------------------------------------ the two designs ---
@pytest.mark.parametrize("case", CASES)
def test_only_the_booms_mounts_keep_the_kit_from_being_ready(case: str) -> None:
    p = packed(case)
    assert p.result.interference_count == 0
    assert p.kit.nose is not None and p.kit.nose.fault is None and p.kit.mounts.fault is None
    assert 0.0 < max(c.ratio for c in p.kit.nose.checks) <= 1.0
    assert passes_but_for_its_boom(p.kit), p.kit.side_plates.fault


@pytest.mark.parametrize("case, margin", [("g1", 0.109), ("g1_vtail", 0.103)])
def test_it_balances_by_the_codes_own_neutral_point(case: str, margin: float) -> None:
    result = packed(case).result
    assert result.is_balanced and result.static_margin == pytest.approx(margin, abs=0.006)


def test_the_booms_root_has_room_ahead_of_it_on_g1() -> None:
    """Task 11c starts the boom 80 to 105 mm further forward: at 513 to 538 mm."""
    p = packed("g1")
    boom_m = p.layout.tail_boom.x_start_m
    ends = max(c.x_max for c in p.result.components if c.is_internal)
    trays = max(s.bounding_box().max.X for label, s in solids_of("g1").items() if label.startswith(("P-", "TR-")))
    assert boom_m - 0.105 - max(ends, trays) >= 0.015


@pytest.mark.parametrize("case", CASES)
def test_no_part_of_the_nose_shares_wood_or_room_with_anything(case: str) -> None:
    p, held = packed(case), solids_of(case)
    ours = [label for label in held if nose_mount.nose_label(label)]
    assert len(ours) == 21
    for label in ours:
        clashes = [other for other in held if other != label and common_m3(held[label], held[other]) > CLASH_M3]
        clashes += [c.name for c in p.result.components if c.name not in ("gps_mast",)
                    and common_m3(held[label], c.solid()) > CLASH_M3]
        assert not clashes, (label, clashes)


@pytest.mark.parametrize("case", CASES)
def test_the_whole_nose_lies_inside_the_pods_cover(case: str) -> None:
    from src.tools.fabrication.skin import section_bar
    p, held = packed(case), solids_of(case)
    inside = section_bar(p.layout.pod.full_section.inset(S.fuselage_cover_thickness_m), 0.0, p.layout.pod.length_m)
    for label in filter(nose_mount.nose_label, held):
        assert common_m3(held[label], inside) == pytest.approx(held[label].volume, rel=1e-6), label


# ------------------------------------------------------------------------------------------------- the motor ---
def test_the_motor_stands_on_its_plate_and_the_propeller_on_the_motor() -> None:
    p = packed("g1")
    motor, plate = p.part("cruise_motor"), solids_of("g1")["MP-C"].bounding_box()
    assert motor.x_max == pytest.approx(plate.min.X, abs=1e-9)
    assert plate.max.X == pytest.approx(solids_of("g1")["FW-1a"].bounding_box().min.X, abs=1e-9)
    assert p.result.propeller.x_m == pytest.approx(motor.x_min - 0.005)


def test_the_firewall_is_as_large_as_the_pod_inside_its_cover() -> None:
    size = packed("g1").ply("FW-1a").outline.bounding_box().size
    assert (size.X, size.Y) == pytest.approx((0.1092, 0.10023), abs=1e-6)


def test_the_load_path_past_the_camera_counts_and_a_motor_off_its_plate_does_not() -> None:
    p = packed("g1")
    motor, parts = p.part("cruise_motor"), p.kit.parts
    assert mount_fault(parts, S, motor) is None
    off = motor.at_x(motor.center_m[0] - 0.0185)
    assert "the motor stands 18.5 mm ahead of its plate" in mount_fault(parts, S, off)
    assert "the motor stands 1.0 mm inside its plate" in mount_fault(parts, S, motor.at_x(motor.center_m[0] + 0.001))


def _moved(part: KitPart, by: tuple[float, float, float]) -> KitPart:
    return dataclasses.replace(part, location=bd.Location(by) * part.location)


@pytest.mark.parametrize("change", ["one missing", "short of the former", "out of the firewall", "outside the crutch"])
def test_cheeks_that_do_not_touch_what_they_join_are_no_path(change: str) -> None:
    parts, motor = packed("g1").kit.parts, packed("g1").part("cruise_motor")
    cheek = next(p for p in parts if p.label == "NC-R")
    others = [p for p in parts if p is not cheek]
    by = {"short of the former": (-0.001, 0.0, 0.0), "out of the firewall": (0.001, 0.0, 0.0),
          "outside the crutch": (0.0, 0.002, 0.0)}
    changed = others if change == "one missing" else [*others, _moved(cheek, by[change])]
    assert "the crutch starts 100 mm behind the firewall" in mount_fault(changed, S, motor)


def test_cheeks_need_enough_of_the_crutch_beside_them() -> None:
    parts, motor = packed("g1").kit.parts, packed("g1").part("cruise_motor")
    crutch = [p for p in parts if p.family == "crutch"]
    others = [p for p in parts if p.family != "crutch"]
    assert mount_fault([*others, *(_moved(p, (0.020, 0.0, 0.0)) for p in crutch)], S, motor) is None  # 40.7 mm left
    said = mount_fault([*others, *(_moved(p, (0.022, 0.0, 0.0)) for p in crutch)], S, motor)
    assert "the crutch starts 122 mm behind the firewall" in said


# ---------------------------------------------------------------------------------------- the leg and the camera ---
@pytest.mark.parametrize("case", CASES)
def test_the_leg_stands_on_the_firewall_clear_of_everything(case: str) -> None:
    p = packed(case)
    nose_contact = next(c for c in p.result.gear.contacts if c.steerable)
    assert nose_contact.x_m == pytest.approx(0.014) == nose_leg_x_m(p.layout.pod)
    layout = dataclasses.replace(p.layout, propeller=p.result.propeller)
    assert leg_clashes(p.leg, layout, p.result.components) == ()
    wall = solids_of(case)["FW-1a"].bounding_box()
    assert p.leg.front_m == pytest.approx(wall.min.X)
    for z in p.leg.blocks_z_m:
        assert wall.min.Z < z - 0.015 and z + 0.015 < wall.max.Z
    assert len(p.leg.blocks_z_m) == (1 if case == "g1" else 2)


@pytest.mark.parametrize("case, least_mm", [("g1", 60), ("g1_vtail", 200)])
def test_the_camera_stays_40_mm_off_the_ground(case: str, least_mm: float) -> None:
    p = packed(case)
    camera = p.part("payload")
    ground_m = p.result.gear.leg_height_m + camera.center_m[2] - 0.5 * camera.size_m[2]
    assert p.result.camera.ground_m == pytest.approx(ground_m) and ground_m * 1e3 >= max(least_mm, 40)
    assert camera_fit.low_camera_fault(camera, p.result.gear.leg_height_m) is None
    said = camera_fit.low_camera_fault(camera, p.result.gear.leg_height_m - ground_m + 0.0399)
    assert "40 mm above the ground and needs 40 mm" in said


def test_the_propellers_tip_clears_the_nose_wheel() -> None:
    p = packed("g1")
    tip = -0.5 * p.result.propeller.diameter_m
    assert tip - p.leg.wheel[1][2] == pytest.approx(0.005)
    held = dataclasses.replace(p.leg, ground_z_m=p.leg.ground_z_m + 0.002)
    layout = dataclasses.replace(p.layout, propeller=p.result.propeller)
    assert leg_clashes(held, layout, ()) == ("the nose wheel comes within 3 mm of the propeller",)


def test_only_a_propeller_ahead_of_a_blunt_nose_needs_the_taller_leg() -> None:
    def height(pod: PodShape, x_m: float) -> float:
        return landing_gear(GearInputs("runway", pod, 0.146, 1.75, 0.30, PropellerDisc(x_m, 0.0, 0.2032))).leg_height_m
    blunt, pointed = PODS["g1"], dataclasses.replace(PODS["g1"], nose_radius_m=0.0)
    assert height(blunt, -0.012) == pytest.approx(0.1016 + 0.045) and height(pointed, -0.012) == pytest.approx(0.127)
    assert height(blunt, 1.0) == height(pointed, 1.0)


@pytest.mark.parametrize("name, by, said", [
    ("payload", (-0.022, 0.0, 0.0), "leg or its block stands in the camera"),
    ("payload", (0.0, 0.0, -0.030), "comes within 4 mm of the camera"),
    ("cruise_motor", (0.0, 0.0, -0.010), "leg or its block stands in the motor")])
def test_what_stands_in_the_legs_way_is_named(name: str, by: tuple[float, float, float], said: str) -> None:
    p = packed("g1")
    item = p.part(name)
    moved = dataclasses.replace(item, center_m=tuple(a + b for a, b in zip(item.center_m, by)))
    layout = dataclasses.replace(p.layout, propeller=p.result.propeller)
    assert any(said in clash for clash in leg_clashes(p.leg, layout, [moved])), leg_clashes(p.leg, layout, [moved])


def test_random_noses_have_room_for_leg_camera_and_plate() -> None:
    """Any pod wide and high enough for the camera, with any propeller."""
    rng, (sizing, bom) = np.random.default_rng(SEED), contents_design("g1")
    for width, height, length, across in rng.uniform((0.108, 0.095, 0.55, 0.15), (0.16, 0.15, 1.1, 0.40),
                                                     (RANDOM_CASES, 4)):
        pod = PodShape.flat(width, height, length, BLUNT_NOSE_RADIUS_M)
        layout = layout_from_sizing(on_pod(sizing, pod), 0.4, None, across)
        prop = dataclasses.replace(layout.propeller, x_m=-0.012)
        layout = dataclasses.replace(layout, propeller=prop)
        gear = landing_gear(GearInputs("runway", pod, 0.146, 1.75, 0.4 * length, PropellerDisc(-0.012, 0.0, across)))
        camera = chin_payload(bom, layout)
        leg = nose_leg(layout, gear)
        found = leg_clashes(leg, layout, [camera, components.cruise_motor(bom, layout)])
        tight = [clash for clash in found if "camera" not in clash]
        assert not tight, (pod, across)
        inner = pod.full_section.inset(S.fuselage_cover_thickness_m)
        top = hung_camera_top_m(pod) + 0.003
        assert inner.half_width_at(top) >= inner.half_width_m - 0.003 - 1e-9  # the hangers' tabs, under the cover
        assert top <= inner.half_height_m - 0.003 + 1e-12


def test_the_gps_mast_stands_just_behind_the_camera() -> None:
    p = packed("g1")
    mast, camera = p.part("gps_mast"), p.part("payload")
    assert camera.x_max < mast.x_min < camera.x_max + 0.060
    assert mast.x_max < min(h.lid_m[0] for h in p.kit.hatches)


# ------------------------------------------------------------------------------------------------- the loads ---
def test_the_thrust_and_the_torque_are_not_under_the_propellers_own() -> None:
    """The bound knows only the match; the propeller's table and the motor's constants say what is really there."""
    p, motor = packed("g1"), _loads("g1").motor
    real = propulsor_from_parts(p.bom.cruise_motor, p.bom.cruise_propeller, p.bom.cruise_esc, p.bom.battery)
    thrust = real.thrust_n(1.0, 0.0, 1.225, 1.789e-5, 340.3)
    rpm, torque = shaft_for_thrust(real.table, thrust, 0.0, 1.225, 1.789e-5, 340.3)
    assert 8.0 < thrust < motor.thrust_n < 3.0 * thrust
    assert torque < motor.torque_nm < 1.5 * torque
    inertia = p.bom.cruise_propeller.mass_kg * 0.2032**2 / 12.0
    assert motor.gyro_nm > 2.5 * inertia * rpm * 2.0 * math.pi / 60.0


def test_a_motor_without_a_match_is_refused() -> None:
    p = packed("g1")
    bare = p.sizing.model_copy(update={"propulsion_match": None})
    with pytest.raises(KitUnavailable, match="no matched motor"):
        nose_loads.motor_loads(bare, p.layout, p.result.components)


@pytest.mark.parametrize("case", CASES)
def test_the_wheels_loads_follow_the_regulation(case: str) -> None:
    p, loads = packed(case), _loads(case)
    stop = 2.1336**2 / 0.04
    assert loads.stop_ms2 == pytest.approx(stop) and loads.run_in_n == pytest.approx(p.sizing.mtow_kg * stop)
    dragged, sideways, slap = loads.wheel
    static = dragged.up_n / 2.25
    assert 0.08 < static / (p.sizing.mtow_kg * 9.80665) < 0.22
    assert (dragged.along_n, sideways.across_n) == pytest.approx((0.8 * dragged.up_n, 0.7 * sideways.up_n))
    assert sideways.up_n == dragged.up_n and slap.along_n == pytest.approx(0.25 * slap.up_n)
    assert 0.2 < slap.up_n / loads.run_in_n < 0.7  # the study had 0.23 of the mass at the nose
    assert (loads.motor is None) == (case == "g1_vtail")
    # The kit does not know where the aircraft balances: its leg is within 2 % of the packed one's.
    assert loads.leg.axle_z_m == pytest.approx(-(p.result.gear.leg_height_m - 0.020), rel=0.02)


# ------------------------------------------------------------------------------------------------- the checks ---
def _slap_alone(case: str) -> tuple[nose_loads.NoseLoads, nose_loads.WheelLoad]:
    loads = _loads(case)
    slap = loads.wheel[2]
    return dataclasses.replace(loads, wheel=(slap,), motor=None, run_in_n=0.0), slap


@pytest.mark.parametrize("case", CASES)
def test_the_cheeks_bending_by_hand(case: str) -> None:
    """The nose slapping down, at the last place looked at ahead of the first former: up at the wheel, and a quarter of
    it aft at the axle, 20 mm above the ground."""
    alone, slap = _slap_alone(case)
    cheek = solids_of(case)["NC-R"].bounding_box()
    front = cheek.min.X + 0.006  # behind the firewall
    x = front + (59.5 / 60.0) * (cheek.max.X - front)
    moment = slap.up_n * (x - 0.014) + slap.along_n * abs(alone.leg.axle_z_m)
    modulus = 2.0 * 0.003 * 0.060**2 / 6.0 * (1.0 - 0.05**3)  # both cheeks, less the notch for the crutch's edge
    pressed = 0.5 * slap.along_n / (0.057 * 0.003)
    found = _found(case, alone, has_camera=False)["the cheeks NC-R and NC-L bent"]
    assert found.case == "the nose slapping down"
    assert found.ratio == pytest.approx(1.5 * (moment / modulus + pressed) / 23.4423e6, rel=0.01)


@pytest.mark.parametrize("case", CASES)
def test_the_glue_of_the_cheeks_tabs_by_hand(case: str) -> None:
    """The wheel's aft push turns the firewall: each cheek pulls at one tab and pushes at the other, 40 mm apart. A tab
    is 6 mm deep, 14 mm high and 3 mm thick and glued on three of its long sides."""
    alone, slap = _slap_alone(case)
    pull = slap.along_n * abs(alone.leg.axle_z_m) / 2.0 / 0.040
    ratio = 1.5 * pull / (0.006 * (0.014 + 2.0 * 0.003)) / min(S.epoxy_lap_shear_pa, 3.20e6)
    found = _found(case, alone, has_camera=False)["glue of the cheeks' tabs in the firewall"]
    assert found.ratio == pytest.approx(ratio)


def test_the_firewalls_bending_by_hand() -> None:
    """Running in: the whole aircraft on the motor's plate, 32.2 mm wide, between the cheeks; the holes taken off."""
    loads = dataclasses.replace(_loads("g1"), wheel=())
    free, height = 2.0 * (0.0546 - 0.003), 0.10023 - 0.014
    moment = loads.run_in_n * (free / 4.0 - 0.0322 / 8.0)
    ratio = 1.5 * 6.0 * moment / (height * 0.006**2) / 50.9e6
    assert _found("g1", loads)["the firewall bent"].ratio == pytest.approx(ratio, rel=0.01)


def test_the_buckling_of_a_cheek_by_hand() -> None:
    limit = math.pi**2 * 6.8e9 * 0.060 * 0.003**3 / 12.0 / 0.100**2
    found = _found("g1", _loads("g1"))["the cheeks buckled beside the camera"]
    assert found.ratio == pytest.approx(1.5 * _loads("g1").run_in_n / 2.0 / limit, rel=1e-3)


@pytest.mark.parametrize("case", CASES)
def test_twice_the_load_is_never_less_than_the_load(case: str) -> None:
    """Every load that is doubled raises, or leaves, every check it reaches, and all of them together double the wheel's
    and the motor's own."""
    loads = _loads(case)
    twice = dataclasses.replace(
        loads, run_in_n=2.0 * loads.run_in_n, stop_ms2=2.0 * loads.stop_ms2,
        wheel=tuple(dataclasses.replace(w, up_n=2 * w.up_n, along_n=2 * w.along_n, across_n=2 * w.across_n)
                    for w in loads.wheel),
        motor=None if loads.motor is None else dataclasses.replace(
            loads.motor, thrust_n=2 * loads.motor.thrust_n, torque_nm=2 * loads.motor.torque_nm,
            gyro_nm=2 * loads.motor.gyro_nm))
    before, after = _found(case, loads), _found(case, twice)
    assert all(after[name].ratio >= check.ratio for name, check in before.items())
    for name in ("the firewall bent", "the cheeks buckled beside the camera",
                 "washers of the nose leg's screws pressed into the firewall"):
        assert after[name].ratio == pytest.approx(2.0 * before[name].ratio)


def test_the_checks_read_the_parts_as_cut() -> None:
    p, loads = packed("g1"), _loads("g1")

    def ratio(parts: list[KitPart], name: str) -> float:
        at = nose_checks.geometry_of(parts, p.layout, S)
        return next(c.ratio for c in nose_checks.checks(at, loads, p.part("payload"), 0.0322, S) if c.name == name)
    whole = list(p.kit.parts)
    cheek = p.ply("NC-R")
    hole = bd.Face(bd.Wire.make_polygon([(0.17, -0.030, 0), (0.18, -0.030, 0), (0.18, -0.005, 0), (0.17, -0.005, 0)]))
    weak = dataclasses.replace(cheek, outline=cheek.outline.cut(hole).face())
    changed = [weak if q is cheek else q for q in whole]
    assert ratio(changed, "the cheeks NC-R and NC-L bent") > 1.3 * ratio(whole, "the cheeks NC-R and NC-L bent")
    without = [q for q in whole if q.label != "CM-1"]
    at = nose_checks.geometry_of(without, p.layout, S)
    assert any(math.isinf(c.ratio) for c in nose_checks.checks(at, loads, p.part("payload"), 0.0322, S))


def test_a_nose_too_weak_says_so_in_the_kits_fault() -> None:
    p = packed("g1")
    heavy = p.sizing.model_copy(update={"mtow_kg": 3.0 * p.sizing.mtow_kg})
    layout = components.with_bom_propeller(p.layout, p.bom)
    kit = nose_checks.with_nose(p.kit, heavy, layout, p.result.components, S)
    assert "its nose is too weak: " in kit.nose.fault and "times its limit in the nose slapping down" in kit.nose.fault


# ------------------------------------------------------------------------------------------------- the sheet ---
@pytest.mark.parametrize("case", CASES)
def test_the_sheet_says_how_the_nose_is_built_and_what_is_not_checked(case: str) -> None:
    kit = packed(case).kit
    (note,) = [n for n in kit.notes if n.startswith("The nose:")]
    for words in ("rounded to a radius of 22 mm", "Leave the belly's cover open from 33 to 128 mm",
                  "every check passes", "Not checked: cooling of the motor", "nose gear block"):
        assert words in note, words
    assert ("glue MP-C on the firewall" in note) == (case == "g1")
    assert not any("for which the kit has no part" in n for n in kit.notes)
    (order,) = [n for n in kit.notes if n.startswith("Order of assembly")]
    steps = [order.index(words) for words in ("glue the lower formers under the crutch", "glue NC-R into the notch",
                                              "from ahead onto the tabs", "glue CM-1 from above", "let the box down")]
    assert steps == sorted(steps) and "glue FW-1a and FW-1b together and onto the crutch" not in order


def test_every_part_of_the_nose_gets_to_its_place_and_one_in_the_way_is_named() -> None:
    """The kit's own check found nothing stuck; a stick just outside the cheek's place would stop it."""
    from src.tools.fabrication import joint_assembly
    from src.tools.fabrication.joint_scene import Scene
    p = packed("g1")
    moves = joint_assembly._nose(p.kit.parts)
    scene = Scene(p.kit.parts, p.kit.tubes, p.kit.overwrap_halves(), p.kit.linear, S)
    crutch = joint_assembly.Move("", tuple(q.label for q in p.kit.parts if q.family == "crutch"))
    assert joint_assembly.blocked([crutch, *moves], scene, (), ()) == ()
    named = {label for move in moves for label in move.labels}
    assert named == {q.label for q in p.kit.parts if nose_mount.nose_label(q.label)}
    stick = dataclasses.replace(_moved(p.ply("NS-R1"), (0.0, 0.008, 0.0)), label="stick")
    beside = Scene((*p.kit.parts, stick), p.kit.tubes, p.kit.overwrap_halves(), p.kit.linear, S)
    first = joint_assembly.Move("", (*crutch.labels, "stick"))
    assert joint_assembly.blocked([first, *moves], beside, (), ()) == (
        "NC-R cannot get to its place: stick is in the way",)


# ------------------------------------------------------------------------------------------------- the search ---
def test_a_nose_without_room_for_its_lap_asks_for_length() -> None:
    """The wing so far forward that its first former stands right behind the camera."""
    sizing, bom = contents_design("g1")
    design = flat_design(sizing, bom, PODS["g1"], 0.36)
    layout = components.with_bom_propeller(flat_layout(design, bom, 0.16), bom)
    from src.tools.aero_cad.airfoil_geometry import load_airfoil
    from src.tools.fabrication.build_kit import build_kit
    held = [components.cruise_motor(bom, layout), chin_payload(bom, layout)]
    with pytest.raises(StationRefusal, match="past the camera") as refused:
        build_kit(design, layout, load_airfoil(layout.airfoil), held, S)
    assert refused.value.grows == "length"


@pytest.mark.parametrize("case", CASES)
def test_the_search_ends_on_a_blunt_pod_that_only_its_boom_refuses(case: str) -> None:
    sizing, bom = contents_design(case)
    found = kit_pod(sizing, bom, S)
    assert found.pod.has_blunt_nose
    assert (found.pod.width_m, found.pod.height_m) == pytest.approx((PODS[case].width_m, PODS[case].height_m), abs=2e-4)
    assert found.refusal is not None and "hold its tail boom are too weak" in found.refusal.text
    assert found.refusal.text.count("Do not build") == 1
    layout = default_station_layout(on_pod(sizing, found.pod), bom, found.pod, S)
    if case == "g1":
        assert layout.propeller.x_m == pytest.approx(-0.012)
