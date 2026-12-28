"""The blunt nose of the two flat Group 1 aircraft on wheels (pod and boom plan, Task 11b): what holds the motor, the
nose wheel's leg and the camera, that nothing is in the way of anything, and that both balance. The neutral point is the
code's own (VSPAERO's share stored); no design uses a flat pod before Task 13."""

import copy
import dataclasses
import math
from functools import lru_cache
from pathlib import Path
from tempfile import mkdtemp
from typing import Final
from unittest.mock import patch

import numpy as np
import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import camera_fit, components, stability  # noqa: E402
from src.tools.aero_cad.cad_packer import PackingResult, pack_layout  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing  # noqa: E402
from src.tools.aero_cad.nose_gear import (SERVO_NAME, NoseLeg, camera_ground_m, leg_clashes, nose_fittings,  # noqa: E402
                                          nose_leg, tip_ground_m)  # noqa: E402
from src.tools.aero_cad.placed import PlacedComponent, chin_payload, hung_camera_top_m  # noqa: E402
from src.tools.fabrication import nose_checks, nose_loads, nose_mount  # noqa: E402
from src.tools.gear import NOSE_INSIDE_M, NOSE_LEG_BAY_M, NOSE_LEG_SHARE  # noqa: E402
from src.tools.fabrication.fuselage_parts import wing_box_mount  # noqa: E402
from src.tools.fabrication.joint_scene import CLASH_M3, common_m3  # noqa: E402
from src.tools.fabrication.rib_outline import common, rect_face  # noqa: E402
from src.tools.fabrication.kit import Kit, KitPart, part_solid  # noqa: E402
from src.tools.fabrication.kit_gate import default_station_layout  # noqa: E402
from src.tools.fabrication.kit_pod import kit_pod  # noqa: E402
from src.tools.fabrication.motor_mount import mount_fault  # noqa: E402
from src.tools.fabrication.side_plate_tabs import TabCheck  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable, StationRefusal  # noqa: E402
from src.tools.gear import GearInputs, PropellerDisc, landing_gear, nose_leg_x_m  # noqa: E402
from src.tools.propulsion.propulsor import propulsor_from_parts, shaft_for_thrust  # noqa: E402
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, PodShape  # noqa: E402
from tests.cad_helpers import _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.pod_fixtures import S, contents_design, flat_design, flat_layout, on_pod  # noqa: E402

SEED: Final[int] = 112
RANDOM_CASES: Final[int] = 300
# Task 13g: g1 alone; the wheeled g1_vtail (a blunt nose with no motor in it) is retired.
CASES: Final[tuple[str, ...]] = ("g1",)
# Task 13f: the spring inside the pod asks for the leg's height and its bay ahead of the camera, as `pod_for` gives them
_LEG_HIGH_M: Final[float] = NOSE_INSIDE_M + 2.0 * S.fuselage_cover_thickness_m
PODS: Final[dict[str, PodShape]] = {
    "g1": PodShape.flat(0.1122, max(0.10323, _LEG_HIGH_M), 0.725 + NOSE_LEG_BAY_M, NOSE_LENGTH_M)}
STATIONS: Final[dict[str, float]] = {"g1": 0.385}
# (the wing's and tail's neutral point behind the wing's quarter chord, in chords; the lift slope per radian): VSPAERO,
# OpenVSP 3.56, 2026-12-24, with the upright tails (Task 11d; before them 0.206, 5.70 and 0.237, 5.86). They depend on
# the tail alone, not on the pod or the wing's place on it.
VSPAERO: Final[dict[str, tuple[float, float]]] = {"g1": (0.2055, 5.70)}


@dataclasses.dataclass(frozen=True)
class Packed:
    sizing: SizingOutput
    bom: SelectedBOM
    layout: AircraftLayout
    result: PackingResult
    loads: nose_loads.NoseLoads  # those that the kit's own report used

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
    seen: list[nose_loads.NoseLoads] = []
    with patch.object(nose_checks, "nose_loads") as asked:
        asked.side_effect = lambda *args: seen.append(nose_loads.nose_loads(*args)) or seen[-1]
        result = pack_layout(design, bom, aero, layout, step, S)
    note = next(n for n in result.kit.notes if n.startswith("The nose:"))
    assert f"{seen[-1].spring.peak_n:.0f} N at the end of it" in note
    return Packed(design, bom, layout, result, seen[-1])


@lru_cache(maxsize=None)
def solids_of(case: str) -> dict[str, bd.Shape]:
    return {p.label: part_solid(p, S) for p in packed(case).kit.parts}


def _loads(case: str) -> nose_loads.NoseLoads:
    return packed(case).loads


def _found(case: str, loads: nose_loads.NoseLoads, has_camera: bool = True) -> dict[str, TabCheck]:
    p = packed(case)
    at = nose_checks.geometry_of(p.kit.parts, p.layout, S)
    plate_m = nose_checks._plate_width_m(p.kit)
    return {c.name: c for c in nose_checks.checks(at, loads, p.part("payload") if has_camera else None, plate_m, S)}


# ------------------------------------------------------------------------------------------------ the two designs ---
@pytest.mark.parametrize("case", CASES)
def test_nothing_in_the_nose_keeps_the_kit_from_being_ready(case: str) -> None:
    p = packed(case)
    assert p.result.interference_count == 0
    assert p.kit.nose is not None and p.kit.nose.fault is None and p.kit.mounts.fault is None
    assert 0.0 < max(c.ratio for c in p.kit.nose.checks) <= 1.0
    assert p.kit.side_plates.is_ready, p.kit.side_plates.fault


# Task 13a review: 0.110 before the nose leg's wire and wheel were booked at the nose (each leg once); 0.129 before
# Task 13d's lighter spring, seats and trays
@pytest.mark.parametrize("case, margin", [("g1", 0.117)])
def test_it_balances_by_the_codes_own_neutral_point(case: str, margin: float) -> None:
    result = packed(case).result
    assert result.is_balanced and result.static_margin == pytest.approx(margin, abs=0.006)


@pytest.mark.parametrize("case", CASES)
def test_the_booms_root_has_room_ahead_of_it(case: str) -> None:
    """The battery and its tray end ahead of the boom, which starts in the full section. Its lid lies on the cover, well
    above the boom, and may end over it, but ahead of the mount."""
    p = packed(case)
    ends = [c.x_max for c in p.result.components if c.is_internal]
    ends += [s.bounding_box().max.X for label, s in solids_of(case).items() if label.startswith(("P-", "TR-"))]
    assert p.layout.tail_boom.x_start_m - max(ends) >= 0.003
    mount = solids_of(case)["BM-2"].bounding_box().min.X
    assert all(mount - h.lid_m[1] >= 0.010 for h in p.kit.hatches)


@pytest.mark.parametrize("case", CASES)
def test_no_part_of_the_nose_shares_wood_or_room_with_anything(case: str) -> None:
    p, held = packed(case), solids_of(case)
    ours = [label for label in held if nose_mount.nose_label(label)]
    assert len(ours) == (41 if case == "g1" else 38)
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
    assert plate.max.X == pytest.approx(solids_of("g1")["MB-F"].bounding_box().min.X, abs=1e-9)
    for side in ("MB-R", "MB-L"):  # from the front plate through both sheets of the firewall
        box = solids_of("g1")[side].bounding_box()
        assert (box.min.X, box.max.X) == pytest.approx((plate.max.X, 0.066), abs=1e-9)
    assert p.result.propeller.x_m == pytest.approx(motor.x_min - 0.005)


def test_the_firewall_is_as_large_as_the_pod_inside_its_cover() -> None:
    size = packed("g1").ply("FW-1a").outline.bounding_box().size
    assert (size.X, size.Y) == pytest.approx((0.1092, 0.109), abs=1e-6)  # Task 13f: the pod as high as the leg


def test_the_load_path_past_the_camera_counts_and_a_motor_off_its_plate_does_not() -> None:
    p = packed("g1")
    motor, parts = p.part("cruise_motor"), p.kit.parts
    assert mount_fault(parts, S, motor) is None
    off = motor.at_x(motor.center_m[0] - 0.0185)
    assert "the motor stands 18.5 mm ahead of its plate" in mount_fault(parts, S, off)
    assert "the motor stands 1.0 mm inside its plate" in mount_fault(parts, S, motor.at_x(motor.center_m[0] + 0.001))


@pytest.mark.parametrize("change", ["no box", "a side short", "the front off the plate"])
def test_a_motor_ahead_of_the_firewall_needs_its_box(change: str) -> None:
    parts, motor = packed("g1").kit.parts, packed("g1").part("cruise_motor")
    if change == "no box":
        changed = [p for p in parts if not p.label.startswith("MB-")]
    else:
        label, by = ("MB-R", (-0.002, 0.0, 0.0)) if change == "a side short" else ("MB-F", (0.002, 0.0, 0.0))
        changed = [_moved(p, by) if p.label == label else p for p in parts]
    assert "ahead of the firewall with nothing between them" in mount_fault(changed, S, motor)


def test_the_spinner_goes_on_with_the_cowls_outline_and_leaves_a_gap_for_air() -> None:
    """The cowl opens where it is 56 mm high; the spinner, 40 mm across, ends just ahead of that."""
    p = packed("g1")
    motor, pod = p.part("cruise_motor"), p.layout.pod
    assert pod.section_at(motor.x_min + 0.005).half_height_m == pytest.approx(0.028, abs=0.0015)
    cowl = next(e for e in p.kit.extras if e.label == "nose cowl")
    assert cowl.center_m[0] - 0.5 * cowl.size_m[0] > motor.x_min
    assert any(e.label == "spinner" for e in p.kit.extras)


def test_the_speed_controller_stands_in_the_air_beside_the_motors_box() -> None:
    p = packed("g1")
    esc, motor = p.part("cruise_esc"), p.part("cruise_motor")
    assert esc.mass_kg == p.bom.cruise_esc.mass_kg
    assert motor.mass_kg == pytest.approx(p.bom.cruise_motor.mass_kg + p.bom.cruise_propeller.mass_kg)
    assert esc.x_max == pytest.approx(0.060) and esc.x_min > motor.x_max
    holes = [w.bounding_box() for w in p.ply("FW-1a").outline.inner_wires() if w.bounding_box().size.Y > 0.012]
    assert len(holes) == 2 and all(h.min.Y > esc.center_m[2] + 0.5 * esc.size_m[2] for h in holes)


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
    assert "the crutch starts 150 mm behind the firewall" in mount_fault(changed, S, motor)  # Task 13f: +46 mm


def test_cheeks_need_enough_of_the_crutch_beside_them() -> None:
    parts, motor = packed("g1").kit.parts, packed("g1").part("cruise_motor")
    crutch = [p for p in parts if p.family == "crutch"]
    others = [p for p in parts if p.family != "crutch"]
    assert mount_fault([*others, *(_moved(p, (0.016, 0.0, 0.0)) for p in crutch)], S, motor) is None  # 40.7 mm left
    said = mount_fault([*others, *(_moved(p, (0.018, 0.0, 0.0)) for p in crutch)], S, motor)
    assert "the crutch starts 168 mm behind the firewall" in said


# ---------------------------------------------------------------------------------------- the leg and the camera ---
@pytest.mark.parametrize("case", CASES)
def test_the_leg_stands_behind_the_firewall_clear_of_everything(case: str) -> None:
    """Task 13f: its axis 30 mm behind the firewall's back face, inside the pod."""
    p = packed(case)
    nose_contact = next(c for c in p.result.gear.contacts if c.steerable)
    assert nose_contact.x_m == pytest.approx(0.060 + 0.006 + 0.030) == nose_leg_x_m(p.layout.pod)
    layout = dataclasses.replace(p.layout, propeller=p.result.propeller)
    assert leg_clashes(p.leg, layout, p.result.components) == ()
    wall = solids_of(case)["FW-1b"].bounding_box()
    assert p.leg.front_m == pytest.approx(wall.max.X)
    # The wire's end, with the leg all the way in; the lower block reaches just under the pod, its screws do not.
    assert p.leg.top_m < wall.max.Z and p.leg.foot_m + 0.011 > wall.min.Z + 0.006


@pytest.mark.parametrize("case, least_mm", [("g1", 70)])
def test_the_camera_stays_40_mm_off_the_ground(case: str, least_mm: float) -> None:
    p = packed(case)
    camera = p.part("payload")
    ground_m = p.result.gear.leg_height_m + camera.center_m[2] - 0.5 * camera.size_m[2]
    assert p.result.camera.ground_m == pytest.approx(ground_m) and ground_m * 1e3 >= max(least_mm, 40)
    assert camera_fit.low_camera_fault(camera, p.result.gear.leg_height_m) is None
    said = camera_fit.low_camera_fault(camera, p.result.gear.leg_height_m - ground_m + 0.0399)
    assert "40 mm above the ground and needs 40 mm" in said


def test_nothing_touches_the_ground_or_the_wheel_on_the_legs_whole_way() -> None:
    """The wheel rises 35 mm; the propeller's disc stands far ahead of it, and the nose dips about the main wheels."""
    p = packed("g1")
    layout = dataclasses.replace(p.layout, propeller=p.result.propeller)
    out, dipped = tip_ground_m(layout, p.result.gear, p.leg)
    main = next(c.x_m for c in p.result.gear.contacts if not c.steerable)
    assert out == pytest.approx(p.result.gear.leg_height_m - 0.1016)
    assert out - dipped == pytest.approx(0.035 * (main - layout.propeller.x_m) / (main - p.leg.x_m)) and dipped >= 0.010
    assert p.leg.wheel[0][0] - (layout.propeller.x_m + 0.005) > 0.020
    assert p.leg.wheel[1][2] == pytest.approx(p.leg.ground_z_m + 0.040 + 0.035)
    camera = p.part("payload")
    out, dipped = camera_ground_m(camera, p.result.gear, p.leg)
    assert out >= 0.040 and dipped > 0.020


def test_the_gear_is_tall_enough_for_the_spring_and_for_the_tip_with_the_leg_in() -> None:
    def height(pod: PodShape, x_m: float, across_m: float = 0.2032) -> float:
        gear = landing_gear(GearInputs("runway", pod, 0.146, 1.75, 0.33, PropellerDisc(x_m, 0.0, across_m)))
        return gear.leg_height_m
    blunt, pointed = PODS["g1"], dataclasses.replace(PODS["g1"], nose_length_m=0.0)
    assert height(pointed, 0.0) == pytest.approx(0.127)
    # Task 13f: the spring is inside; under the pod the travel, 5 mm, the crank and the wheel (a small pusher's disc)
    assert height(blunt, 0.0) >= 0.5 * blunt.height_m + 0.035 + 0.005 + 0.024 + 0.040 - 1e-9  # the formula: test_nose_inside
    tall = height(blunt, 0.0, 0.36)
    assert tall >= 0.180 + 0.010 + 0.035 and tall > height(blunt, 0.0)


@pytest.mark.parametrize("name, by, said", [
    ("payload", (-0.030, 0.0, 0.0), "leg or its block stands in the camera"),
    ("payload", (-0.008, 0.0, -0.030), "comes within 2 mm of the camera"),
    ("cruise_motor", (0.070, 0.0, 0.0), "leg or its block stands in the motor"),  # Task 13f: into the leg's bay
    ("cruise_esc", (0.040, 0.0, 0.0), "leg or its block stands in the speed controller"),
    ("nose_servo", (0.040, 0.0, 0.0), "leg or its block stands in the steering servo")])
def test_what_stands_in_the_legs_way_is_named(name: str, by: tuple[float, float, float], said: str) -> None:
    p = packed("g1")
    item = p.part(name)
    moved = dataclasses.replace(item, center_m=tuple(a + b for a, b in zip(item.center_m, by)))
    layout = dataclasses.replace(p.layout, propeller=p.result.propeller)
    assert any(said in clash for clash in leg_clashes(p.leg, layout, [moved])), leg_clashes(p.leg, layout, [moved])


def test_random_noses_have_room_for_leg_camera_and_plate() -> None:
    """Any pod wide and high enough for the camera, with any propeller."""
    rng, (sizing, bom) = np.random.default_rng(SEED), contents_design("g1")
    for width, height, length, across in rng.uniform((0.108, 0.1025, 0.60, 0.15), (0.16, 0.15, 1.1, 0.36),
                                                     (RANDOM_CASES, 4)):
        pod = PodShape.flat(width, height, length, NOSE_LENGTH_M)
        layout = layout_from_sizing(on_pod(sizing, pod), 0.4, None, across)
        prop = dataclasses.replace(layout.propeller, x_m=0.0)
        layout = dataclasses.replace(layout, propeller=prop)
        gear = landing_gear(GearInputs("runway", pod, 0.146, 1.75, 0.4 * length, PropellerDisc(0.0, 0.0, across)))
        camera = chin_payload(bom, layout)
        leg = nose_leg(layout, gear)
        found = leg_clashes(leg, layout, [camera, components.cruise_motor(bom, layout),
                                          *nose_fittings(bom, layout)])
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
    loads = _loads(case)
    dragged, sideways, slap = loads.wheel
    assert dragged.up_n == pytest.approx(2.25 * loads.static_n) == sideways.up_n
    assert 0.08 < loads.static_n / (packed(case).sizing.mtow_kg * 9.80665) < 0.22
    assert (dragged.along_n, sideways.across_n) == pytest.approx((0.8 * dragged.up_n, 0.7 * sideways.up_n))
    assert loads.spring.peak_n < slap.up_n < 1.35 * loads.spring.peak_n
    assert slap.along_n == pytest.approx(0.25 * slap.up_n)
    assert loads.motor is not None  # a tractor's motor is in the nose


@pytest.mark.parametrize("case", CASES)
def test_the_springs_peak_is_that_of_a_plain_spring_in_the_legs_travel(case: str) -> None:
    """Its energy is the falling nose's and what the nose weighs on the way; it is fitted 1 mm pressed."""
    loads = _loads(case)
    spring, travel = loads.spring, 0.035
    taken = 0.5 * spring.rate_n_m * ((travel + 0.001) ** 2 - 0.001**2)
    moving = 2.0 * (taken - loads.static_n * travel) / 2.1336**2
    assert spring.peak_n == pytest.approx(spring.rate_n_m * (travel + 0.001))
    heavy = loads.run_in_n * 0.030 / 2.1336**2
    assert 0.25 < moving / heavy < 0.6
    # the gear's share over what is packed: the two main legs since the Task 13a review (0.095 to 0.180 kg for three)
    mains = 1.0 - NOSE_LEG_SHARE
    assert packed(case).result.mass.mass_kg + 0.095 * mains < heavy < packed(case).result.mass.mass_kg + 0.180 * mains
    assert loads.stop_ms2 >= 2.1336**2 / 0.030
    # As wound: k = G d^4 / (8 D^3 n), and it fits between the block and the collar.
    assert spring.rate_n_m == pytest.approx(79e9 * spring.wire_m**4 / (8.0 * spring.coil_m**3 * spring.turns))
    assert (spring.turns + 1.5) * spring.wire_m + travel < spring.free_m - 0.001 <= 0.062


@pytest.mark.parametrize("case, wire_mm", [("g1", 5)])
def test_the_kit_sizes_the_legs_wire(case: str, wire_mm: int) -> None:
    """By hand for the leg all the way in, a pole held at one end; its bending is in `test_nose_leg`."""
    loads, leg = _loads(case), _loads(case).leg
    wire, slap = loads.wire, loads.wheel[2]
    assert wire.wire_m == pytest.approx(wire_mm / 1e3) and max(wire.bent, wire.buckled) <= 1.0
    below = leg.bearings_z_m[0] - leg.axle_z_m - 0.035
    pole = math.pi**2 * 203e9 * math.pi * wire.wire_m**4 / 64.0 / (4.0 * below**2)
    assert wire.buckled == pytest.approx(1.5 * slap.up_n / pole)


def test_a_wire_or_a_spring_that_does_not_hold_leaves_the_kit_not_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.tools.fabrication import nose_leg_strength as strength
    p, loads = packed("g1"), _loads("g1")  # Task 13g: on g1, for the retired g1_vtail
    slap = loads.wheel[2]
    thin = strength.leg_wire(loads.leg, slap.up_n, slap.along_n, S, (0.004,))
    assert max(thin.bent, thin.buckled) > 1.0
    soft = strength.leg_spring(1.3, 2.1336, 6.0, S, (0.002,))
    assert soft.ratio > 1.0
    weak = dataclasses.replace(thin, wire_m=0.005)  # the thinnest that has bushings
    monkeypatch.setattr(nose_loads, "leg_wire", lambda *_: weak)
    kit = nose_checks.with_nose(p.kit, p.sizing, components.with_bom_propeller(p.layout, p.bom), p.result.components, S)
    assert "the nose leg's wire" in kit.nose.fault and "Do not build" in kit.nose.fault


# ------------------------------------------------------------------------------------------------- the steering ---
@pytest.mark.parametrize("case", CASES)
def test_the_wheel_is_steered_by_its_own_servo(case: str) -> None:
    """A placed part with its mass, a shelf, a lead and a check; its rod runs level to the arm in the block, through
    the firewall (Task 13f)."""
    p = packed(case)
    servo, shelf = p.part("nose_servo"), solids_of(case)["NV-1"].bounding_box()
    assert servo.mass_kg == pytest.approx(0.009) and servo.x_max == pytest.approx(0.060)
    low = servo.center_m[2] - 0.5 * servo.size_m[2]
    assert shelf.max.X == pytest.approx(0.066) and low < shelf.min.Z < low + servo.size_m[2]
    arm = p.leg.foot_m + 0.021  # the middle of the arm's slot
    assert 0.0 < servo.center_m[2] - 0.5 * servo.size_m[2] - arm < 0.006
    assert any("nose_servo" in str(run) for run in p.result.wiring)
    check = next(c for c in p.kit.nose.checks if c.name == "the steering servo")
    assert 1.5 * 0.8 * _loads(case).static_n * 0.010 / 0.157 * 0.95 <= check.ratio < 1.0
    assert any(e.label == "nose steering" and e.mass_kg > 0.0 for e in p.kit.extras)


@pytest.mark.parametrize("case", CASES)
def test_cowl_spring_and_steering_are_in_the_mass(case: str) -> None:
    p = packed(case)
    names = {item.name: item.mass_kg for item in p.result.kit_items}
    for extra in p.kit.extras:
        assert extra.mass_kg == 0.0 or names[extra.label] == extra.mass_kg
    assert 0.004 < names["nose cowl"] < 0.020 and 0.03 < names["nose leg spring"] < 0.10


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
    front = cheek.min.X + 0.009  # behind the firewall (three sheets since Task 13p)
    x = front + (59.5 / 60.0) * (cheek.max.X - front)
    moment = slap.up_n * (x - alone.leg.x_m) + slap.along_n * abs(alone.leg.axle_z_m)
    modulus = 2.0 * 0.006 * 0.070**2 / 6.0 * (1.0 - (3.0 / 70.0) ** 3)  # both of two sheets (13p), less the notch
    pressed = 0.5 * slap.along_n / (0.067 * 0.006)
    found = _found(case, alone, has_camera=False)["the cheeks NC-R and NC-L bent"]
    assert found.case == "the nose slapping down"
    assert found.ratio == pytest.approx(1.5 * (moment / modulus + pressed) / 23.4423e6, rel=0.01)


@pytest.mark.parametrize("case", CASES)
def test_the_glue_of_the_cheeks_tabs_by_hand(case: str) -> None:
    """The wheel's aft push turns the firewall: each cheek pulls at one tab and pushes at the other, 40 mm apart. A tab
    is 9 mm deep (the firewall's three sheets since Task 13p), 14 mm high and 3 mm thick and glued on three of its long
    sides."""
    alone, slap = _slap_alone(case)
    pull = slap.along_n * abs(alone.leg.axle_z_m) / 2.0 / 0.040
    # 13p: the lower tab ends a web below the servo shelf's tab where the shelf reaches the cheeks (11.5 mm here)
    high = min(b - a for a, b in nose_checks.geometry_of(packed(case).kit.parts, packed(case).layout, S).tabs_m)
    assert high == pytest.approx(0.0115, abs=1e-6)
    ratio = 1.5 * pull / (0.009 * (high + 2.0 * 0.006)) / min(S.epoxy_lap_shear_pa, 3.20e6)  # 6 mm thick (13p)
    found = _found(case, alone, has_camera=False)["glue of the cheeks' tabs in the firewall"]
    assert found.ratio == pytest.approx(ratio)


def test_the_firewalls_bending_by_hand() -> None:
    """Running in: the whole aircraft on the two sides of the motor's box, 17.5 mm beside the middle; the holes taken
    off. Three sheets since Task 13p: 9 mm, at table 3-2's 9 mm board's 45.6 MPa."""
    loads = dataclasses.replace(_loads("g1"), wheel=(), leg=None)
    free, height = 2.0 * (0.0546 - 0.006), 0.109 - 0.022  # between cheeks of two sheets (13p)
    moment = 0.5 * loads.run_in_n * (0.5 * free - 0.019)  # the box's sides two sheets (13p)
    ratio = 1.5 * 6.0 * moment / (height * 0.009**2) / 45.6e6
    assert _found("g1", loads)["the firewall bent"].ratio == pytest.approx(ratio, rel=0.01)


def test_the_motors_box_by_hand() -> None:
    """Running in, on the ends of its two sides beside their tabs; the thrust and the turn pull at the tabs' glue. A side
    is two 3 mm sheets since Task 13p."""
    loads = _loads("g1")
    found, motor = _found("g1", loads), loads.motor
    crushed = loads.run_in_n / 2.0 / (0.006 * (0.052 - 2.0 * 0.006)) / 4.1e6
    assert found["the firewall crushed under the motor's box"].ratio == pytest.approx(1.5 * crushed)
    reach = 0.060 - motor.x_m
    bent = 4.0 * 9.80665 * motor.mass_kg * reach + motor.gyro_nm
    pull = (motor.thrust_n / 2.0 + motor.gyro_nm / 0.038) / 2.0 + bent / 2.0 / 0.034
    glued = 0.003 * 2.0 * (0.006 + 0.006)
    assert found["glue of the motor's box in its tabs"].ratio == pytest.approx(
        1.5 * pull / glued / min(S.epoxy_lap_shear_pa, 3.20e6))
    at = nose_checks.geometry_of(packed("g1").kit.parts, packed("g1").layout, S)
    flight = next(row for row in nose_checks._box_rows(at, loads, S) if row[0] == "the sides of the motor's box bent")
    on_edge = (bent / 2.0 + motor.torque_nm / 0.038 * reach) * 6.0 / (0.006 * 0.052**2)
    flat = motor.gyro_nm / 0.038 / 2.0 * reach / 4.0 * 6.0 / (0.052 * 0.006**2)
    pulled = motor.thrust_n / 2.0 / (0.052 * 0.006)
    assert flight[1] == pytest.approx((on_edge + flat + pulled) / 23.44e6, rel=1e-3)
    bare = [q for q in packed("g1").kit.parts if not q.label.startswith("MB-")]
    at = nose_checks.geometry_of(bare, packed("g1").layout, S)
    assert any(math.isinf(c.ratio) for c in nose_checks.checks(at, loads, None, 0.0322, S))


@pytest.mark.parametrize("case", CASES)
def test_the_corner_blocks_that_hold_the_cheeks_square(case: str) -> None:
    """The camera pushed sideways at 4 g: each cheek bends flat between its two ends, held there by three sheets of
    corner block and its own end, 61 mm high and 12 mm wide."""
    p = packed(case)
    cheek = solids_of(case)["NC-R"].bounding_box()
    push = 4.0 * 9.80665 * p.part("payload").mass_kg
    held = push / 2.0 * 0.5 * (cheek.max.X - cheek.min.X - 0.009)  # behind the firewall's three sheets (Task 13p)
    stress = 6.0 * held / (0.061 * 0.012**2)
    check = _found(case, _loads(case))["glue of the cheeks' corner blocks to firewall and former"]
    assert check.ratio == pytest.approx(1.5 * stress / min(S.epoxy_lap_shear_pa, 3.20e6), rel=0.01)
    thin = [q for q in p.kit.parts if q.label not in ("NS-R1c", "NS-R2c")]
    at = nose_checks.geometry_of(thin, p.layout, S)
    assert any("corner blocks, which the kit does not have" in c.name
               for c in nose_checks.checks(at, _loads(case), p.part("payload"), None, S))


def test_the_buckling_of_a_cheek_by_hand() -> None:
    limit = math.pi**2 * 6.8e9 * 0.070 * 0.006**3 / 12.0 / 0.150**2  # Task 13f: the camera 46 mm further back; 13p: 2 sheets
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
    for name in ("the cheeks buckled beside the camera",
                 "washers of the nose leg's screws pressed into the firewall"):
        assert after[name].ratio == pytest.approx(2.0 * before[name].ratio)


def test_the_checks_read_the_parts_as_cut() -> None:
    p, loads = packed("g1"), _loads("g1")

    def ratio(parts: list[KitPart], name: str) -> float:
        at = nose_checks.geometry_of(parts, p.layout, S)
        return next(c.ratio for c in nose_checks.checks(at, loads, p.part("payload"), 0.0322, S) if c.name == name)
    whole = list(p.kit.parts)
    cheek = p.ply("NC-R")
    hole = bd.Face(bd.Wire.make_polygon([(0.20, -0.035, 0), (0.21, -0.035, 0), (0.21, -0.005, 0), (0.20, -0.005, 0)]))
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
    for words in ("its outline an ellipse", "Leave the belly's cover open from 121 to 216 mm", "every check passes",
                  "Not checked: whether the air", "a nylon block", "turns that give", "N/mm", "35 mm of travel",
                  "rod with a clevis at each end joins the arm",
                  "there are 97 mm" if case == "g1" else "there are 101 mm",
                  "one so wide does not fit"):
        assert words in note, words
    assert ("glue MP-C on the front of the box" in note) == (case == "g1")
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


@pytest.mark.parametrize("case", CASES)
def test_the_sandbag_tests_boards_keep_clear_of_what_stands_on_the_pod(case: str) -> None:
    """Upside down the pod lies in two boards: the GPS and its mast come off first, and a board stands under nothing
    that stays."""
    from src.tools.fabrication.wing_load_test import BOARD_M, stand
    p = packed(case)
    (note,) = [n for n in p.kit.notes if n.startswith("Load test, the stand")]
    assert "take the GPS off the pod's top with its mast, and turn the aircraft upside down" in note
    layout = p.layout
    mount = wing_box_mount(layout, p.kit.spar, S)

    def held(*more: PlacedComponent):  # noqa: ANN202
        return stand(p.kit.parts, p.kit.hatches, p.kit.spar, layout, mount, 99.0, 31.2, S,
                     (*p.result.components, *more))
    plain = held()
    if plain.block is not None:
        return
    top = 0.5 * layout.pod.height_m
    on_it = PlacedComponent("antenna", "box", 0.01, (0.010, 0.010, 0.050), (plain.fore_x_m, 0.0, top + 0.025), False)
    moved = held(on_it)
    assert moved.block is not None or abs(moved.fore_x_m + 0.0015 - on_it.center_m[0]) >= 0.5 * BOARD_M + 0.005


# ------------------------------------------------------------------------------------------------- the search ---
def test_a_nose_without_room_for_its_lap_asks_for_length() -> None:
    """The wing so far forward that its first former stands right behind the camera."""
    sizing, bom = contents_design("g1")
    design = flat_design(sizing, bom, PODS["g1"], 0.36)
    layout = components.with_bom_propeller(flat_layout(design, bom, 0.20), bom)
    from src.tools.aero_cad.airfoil_geometry import load_airfoil
    from src.tools.fabrication.build_kit import build_kit
    held = [components.cruise_motor(bom, layout), chin_payload(bom, layout)]
    with pytest.raises(StationRefusal, match="past the camera") as refused:
        build_kit(design, layout, load_airfoil(layout.airfoil), held, S)
    assert refused.value.grows == "length"


def test_a_short_lap_says_the_pod_length_at_which_the_wing_s_former_would_give_it() -> None:
    """Task 13p: g1 at 3.94 kg put its wing box's forward former 27 mm behind the crutch's start. That former stands with
    the wing at its share of the pod's length (`layout.wing_station`), so the pod's length plus what the lap lacks over
    that share gives the lap; the pod search grows the pod to it (`kit_pod._cured`)."""
    from types import SimpleNamespace
    pod = SimpleNamespace(length_m=0.6935)
    frame = SimpleNamespace(stations=(0.060, 0.2427, 0.2801), settings=S, crutch_x=(0.216, 0.5648), components=(),
                            mount=SimpleNamespace(x_min_m=0.2427),
                            layout=SimpleNamespace(wing_station=0.30, pod=pod),
                            inner_section=lambda _x: SimpleNamespace(half_width_m=0.05))
    with pytest.raises(StationRefusal, match="reach only 27 mm past the camera") as refused:
        nose_mount.nose_places(frame)
    assert refused.value.grows == "length"
    assert refused.value.needed_m == pytest.approx(0.6935 + (0.040 - (0.2427 - 0.216)) / 0.30, abs=1e-12)
    assert copy.copy(refused.value).needed_m == refused.value.needed_m  # a kept refusal is raised afresh as a copy


def test_the_cheeks_end_at_the_wing_box_s_foremost_sheet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Task 13p: a wing box whose fore former has extra sheets on its front face (`Mount.former_sheets`) stands first at
    its foremost sheet, ahead of its station: cheeks drawn to the station ran through those sheets ("WM-R cannot get to
    its place: NC-R is in the way"). They end at the foremost sheet, and the lap is measured to it."""
    from types import SimpleNamespace
    frame = SimpleNamespace(stations=(0.060, 0.262, 0.300), settings=S, crutch_x=(0.216, 0.56), components=(),
                            mount=SimpleNamespace(x_min_m=0.259), bulkhead_t_m=0.003,
                            layout=SimpleNamespace(wing_station=0.30, pod=SimpleNamespace(length_m=0.75)),
                            inner_section=lambda _x: SimpleNamespace(half_width_m=0.05))
    assert nose_mount.nose_places(frame).former_m == 0.259


def test_the_cheeks_are_two_sheets_and_are_checked_as_one_plate_of_both(monkeypatch: pytest.MonkeyPatch) -> None:
    """Task 13p: g1's 3 mm cheeks buckled beside the camera 1.02 times their limit when the nose runs in. A sheet more:
    each cheek is two sheets glued face to face (`NC-R` outside, `NC-Rb` inside), the hangers on the inner one, and the
    checks take the cheek as 6 mm thick (eight times the buckling load of one sheet)."""
    from types import SimpleNamespace
    sheet = S.sheet_for(nose_mount.FAMILY).thickness_m
    assert nose_mount.CHEEK_SHEETS == 2
    frame = SimpleNamespace(stations=(0.060, 0.272), settings=S, crutch_x=(0.216, 0.56), components=(),
                            mount=SimpleNamespace(x_min_m=0.300), bulkhead_t_m=0.003,
                            layout=SimpleNamespace(wing_station=0.30, pod=SimpleNamespace(length_m=0.75)),
                            inner_section=lambda _x: SimpleNamespace(half_width_m=0.052), crutch_t_m=0.003)
    at = nose_mount.nose_places(frame)
    assert at.y_m == pytest.approx((0.052 - 2.0 * sheet, 0.052), abs=1e-12)
    outer, inner = (nose_mount._cheek(frame, at, 1, k) for k in range(2))
    assert (outer.label, inner.label) == ("NC-R", "NC-Rb")
    assert outer.location.position.Y == pytest.approx(0.052) and inner.location.position.Y == pytest.approx(0.052 - sheet)
    parts = {p.label: p for p in [outer, inner, nose_mount._cheek(frame, at, -1, 0), nose_mount._cheek(frame, at, -1, 1)]}
    t = nose_checks.cheek_thickness_m(parts, S)
    assert t == pytest.approx(2.0 * sheet)


def test_the_motor_s_box_has_sides_of_two_sheets() -> None:
    """Task 13p: g1 at 3.98 kg crushed the firewall under the edges of its motor box's 3 mm sides 1.002 times the limit
    when the nose runs in. A sheet more: each side is two sheets glued face to face (`MB-R` inside, `MB-Rb` outside),
    their tabs through the front plate and the firewall, and the checks take a side as 6 mm thick."""
    from types import SimpleNamespace
    sheet = S.sheet_for(nose_mount.FAMILY).thickness_m
    assert nose_mount.BOX_SIDE_SHEETS == 2 and nose_mount.BOX_DOUBLER_LABELS == ("MB-Rb", "MB-Lb")
    motor = PlacedComponent("cruise_motor", "cylinder", 0.15, (0.03, 0.035, 0.035), (0.02, 0.0, 0.0), False)
    frame = SimpleNamespace(settings=S, stations=(0.060,), bulkhead_t_m=0.003)
    parts = {p.label: p for p in nose_mount._motor_box(frame, motor)}
    assert set(parts) == {"MB-F", "MB-R", "MB-L", "MB-Rb", "MB-Lb"}
    # what stands beside the box moved out by the sheet: the shelf's inner edge and the speed controller
    from src.tools.aero_cad import nose_gear
    outer = nose_mount.BOX_INNER_Y_M + 2.0 * sheet
    assert nose_mount.SHELF_TABS_Y_M[0][0] - outer == pytest.approx(0.0005) and nose_gear.ESC_Y_M >= outer
    assert parts["MB-R"].location.position.Y == pytest.approx(nose_mount.BOX_INNER_Y_M + sheet)
    assert parts["MB-Rb"].location.position.Y == pytest.approx(nose_mount.BOX_INNER_Y_M + 2.0 * sheet)
    assert nose_checks.box_side_m(parts, S) == pytest.approx(2.0 * sheet)


def test_a_camera_too_wide_for_its_hangers_says_the_pod_width_it_needs() -> None:
    """Task 13p: told only "wider", the search bisected to a pod 0.25 mm wider, where the nose's lap refused first; the
    two refusals took turns until the search gave up. The hangers stand on the cheeks' inner faces, which move out with
    the pod's sides, so the width they need is the pod's own plus twice what they lack."""
    from types import SimpleNamespace
    sheet = S.sheet_for(nose_mount.FAMILY).thickness_m
    camera = PlacedComponent("payload", "box", 0.3, (0.085, 0.084, 0.05), (0.17, 0.0, 0.0), False)
    at = nose_mount.NosePlaces((0.06, 0.066), 0.272, 0.216, (0.045, 0.045 + sheet), camera)
    frame = SimpleNamespace(settings=S, layout=SimpleNamespace(pod=SimpleNamespace(width_m=0.1024)))
    with pytest.raises(StationRefusal, match="no room between the hangers") as refused:
        nose_mount._camera_mount(frame, at, camera)
    short = 0.042 + nose_mount.MIN_WEB_M - (0.045 - sheet)
    assert refused.value.grows == "width"
    assert refused.value.needed_m == pytest.approx(0.1024 + 2.0 * short, abs=1e-12)


def _g1_nose(box_front_m: float, has_cover_sheet: bool = False) -> tuple[object, nose_mount.NosePlaces]:
    """g1's nose at 3.79 kg as the kit cut it (Task 13p): a 104 mm pod, the cheeks' inner faces 47.5 mm out, the
    steering servo's shelf at z -13.5 mm, the first former, the wing box's, at 256 mm."""
    from types import SimpleNamespace
    servo = PlacedComponent(SERVO_NAME, "box", 0.009, (0.0122, 0.023, 0.027), (0.054, 0.038, -0.016), False)
    frame = SimpleNamespace(crutch_t_m=0.003, settings=S, components=(servo,),
                            mount=SimpleNamespace(x_min_m=box_front_m, has_cover_sheet=has_cover_sheet))
    return frame, nose_mount.NosePlaces((0.060, 0.066), 0.256, 0.216, (0.0475, 0.0505), None)


def test_the_cheeks_tabs_keep_clear_of_the_servo_shelf_s_tab() -> None:
    """Task 13p: on g1's 104 mm pod the shelf NV-1's outer tab (y 47 to 49.5 mm, z -13.5 to -10.5) went through the
    firewall into the right cheek's lower tab (z -27 to -13) by 0.5 mm: "NV-1 cannot get to its place: NC-R is in the
    way". The cheeks' tab beside it ends a web below the shelf's tab; on a pod wide enough the tabs stay as drawn."""
    from types import SimpleNamespace
    frame, at = _g1_nose(0.256)
    foot = -0.0135
    assert nose_mount._shelf_foot_m(frame.components[0]) == pytest.approx(foot, abs=1e-12)
    (low, high) = nose_mount.cheek_tabs_z_m(frame, at)
    assert low == pytest.approx((-0.027, foot - nose_mount.MIN_WEB_M), abs=1e-12) and high == (0.013, 0.027)
    wide = dataclasses.replace(at, y_m=(0.0545, 0.0575))  # the shelf's outer tab ends at 52.5 mm since Task 13p
    assert nose_mount.cheek_tabs_z_m(frame, wide) == nose_mount.CHEEK_TABS_Z_M
    no_servo = SimpleNamespace(**{**vars(frame), "components": ()})
    assert nose_mount.cheek_tabs_z_m(no_servo, at) == nose_mount.CHEEK_TABS_Z_M
    cheek = nose_mount._cheek(frame, at, 1)
    # the checks of the tabs read them off the cheek as cut
    spans = [z for span in nose_checks.tab_spans_m(cheek, at.firewall_m) for z in span]
    assert spans == pytest.approx([-0.027, foot - nose_mount.MIN_WEB_M, 0.013, 0.027], abs=1e-9)


def test_a_blunt_nose_has_a_firewall_of_three_sheets_checked_as_a_9_mm_board() -> None:
    """Task 13p: g1's firewall of two sheets bent 1.01 times its limit in the nose slapping down (the leg's block on its
    back face). A third sheet: the firewall is 9 mm of birch plywood of 9 plies, checked with table 3-2's figure for
    the 9 mm board of 7 plies, 45.6 MPa along the face grain (BIRCH_PLY_BENDING_9MM_PA_BASIS), against 50.9 for two
    sheets. The cheeks', the box's and the shelf's tabs go through all three."""
    from types import SimpleNamespace
    from src.tools.fabrication import formers, wood_basis
    assert nose_mount.FIREWALL_LABELS == ("FW-1a", "FW-1b", "FW-1c") == nose_mount.FIREWALL_LABELS[:formers.BLUNT_FIREWALL_SHEETS]
    assert wood_basis.BIRCH_PLY_BENDING_9MM_PA == 45.6e6 and "9 mm and 7 plies" in wood_basis.BIRCH_PLY_BENDING_9MM_PA_BASIS
    assert nose_checks.firewall_bending_pa(2) == wood_basis.BIRCH_PLY_BENDING_PA
    assert nose_checks.firewall_bending_pa(3) == wood_basis.BIRCH_PLY_BENDING_9MM_PA
    frame = SimpleNamespace(stations=(0.060, 0.272), settings=S, crutch_x=(0.216, 0.56), components=(),
                            mount=SimpleNamespace(x_min_m=0.300),
                            layout=SimpleNamespace(wing_station=0.30, pod=SimpleNamespace(length_m=0.74)),
                            inner_section=lambda _x: SimpleNamespace(half_width_m=0.05), bulkhead_t_m=0.003)
    assert nose_mount.nose_places(frame).firewall_m == pytest.approx((0.060, 0.069), abs=1e-12)


@pytest.mark.parametrize("case", CASES)
def test_the_search_ends_on_a_blunt_pod_whose_kit_is_ready(case: str) -> None:
    sizing, bom = contents_design(case)
    found = kit_pod(sizing, bom, S)
    assert found.pod.has_blunt_nose
    assert found.pod.length_m == pytest.approx({"g1": 0.771}[case], abs=1e-3)  # +46: the leg
    assert (found.pod.width_m, found.pod.height_m) == pytest.approx((PODS[case].width_m, PODS[case].height_m), abs=2e-4)
    assert found.refusal is None
    layout = default_station_layout(on_pod(sizing, found.pod), bom, found.pod, S)
    if case == "g1":
        assert layout.propeller.x_m == pytest.approx(0.0, abs=0.001)


@pytest.mark.parametrize("case", CASES)
def test_the_leg_s_sheet_sizes_the_seats_holes_as_they_are_drawn(case: str) -> None:
    """A tight hole in the upper seat would make the wire rub; the loose lower seat has to sit close on it."""
    p = packed(case)
    note = next(n for n in p.kit.notes if "The nose wheel's leg" in n)
    wire = 1e3 * p.loads.wire.wire_m
    bought = {part.label: part.words for part in p.kit.extras}
    assert f"with a hole of {wire + 1.0:.1f} mm for the wire" in note and f"a hole of {wire + 0.2:.1f} mm" in note
    assert f"a hole of {wire + 1.0:.1f} mm for the wire" in bought["upper spring seat"]
    assert f"a hole of {wire + 0.2:.1f} mm for the wire" in bought["lower spring seat"]
    for words in ("ream", "Polish the wire where it slides with fine emery cloth, and grease it lightly.",
                  "Look at the collar's solder and at the two centring rings before each flight"):
        assert words in note, words
