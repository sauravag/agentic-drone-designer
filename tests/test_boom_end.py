"""What holds a flat pod's tail boom, checked on the kit as cut (pod and boom plan, Task 11c): the loads, each check by
hand, a mount that is missing or loose, the root's stiffness, and that both aircraft with wheels are ready to build."""

import dataclasses
import math
import random
from functools import lru_cache
from typing import Any, Callable, Final, Sequence

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.tools.aero_cad import components  # noqa: E402
from src.tools.aero_cad import mass_properties as mp  # noqa: E402
from src.tools.fabrication import boom_end, boom_loads, boom_mounts, boom_stiffness, boom_words  # noqa: E402
from src.tools.fabrication import flat_wing_box, kit_gate  # noqa: E402
from src.tools.fabrication.boom_loads import MAIN_WHEELS, SLAP, TAIL, BoomCase  # noqa: E402
from src.tools.fabrication.kit import Kit, KitPart, TubePart  # noqa: E402
from src.tools.fabrication.kit_mass import kit_mass_entries  # noqa: E402
from src.tools.fabrication import nose_loads as nose_loads_module  # noqa: E402
from src.tools.fabrication.nose_loads import nose_loads  # noqa: E402
from src.tools.fabrication.rib_outline import Hole, circle_face, drill, rect_face  # noqa: E402
from src.tools.fabrication.side_plate_tabs import TabCheck  # noqa: E402
from src.tools.fabrication.tail_boom import tail_panel_load_n  # noqa: E402
from src.tools.fabrication.tubes import plate_loads  # noqa: E402
from src.tools import gear  # noqa: E402
from src.tools.gear import GearGeometry, landing_gear  # noqa: E402
from src.tools.sizing import mass_model  # noqa: E402
from src.tools.sizing.layouts import layout_spec  # noqa: E402
from src.tools.sizing.pod_shape import PodSection, PodShape  # noqa: E402
from src.tools.tail_contact import SKID_DROP_M, tail_point_of  # noqa: E402
from tests.pod_fixtures import FLAT_CASES, S, contents_design, flat_kit  # noqa: E402
from tests.test_nose_mount import Packed, packed  # noqa: E402

CASES: Final[tuple[str, ...]] = ("g1", "g1_vtail")
SEED: Final[int] = 113
RANDOM_CASES: Final[int] = 300
G: Final[float] = 9.80665
BALSA_GLUE: Final[float] = 0.18 * 2.1e6 / 1.5  # Pa, the factor in it
PLY_GLUE: Final[float] = 3.20e6 / 1.5


@lru_cache(maxsize=None)
def _hold(case: str) -> boom_end.BoomHold:
    p = packed(case)
    found, loose = boom_end.hold_of(p.kit, p.layout, S)
    assert found is not None and loose == []
    return found


def _openings(p: Packed) -> list[tuple[float, float]]:
    return [(h.x0_m, h.x1_m) for h in p.kit.hatches]


def _found(case: str, *cases: BoomCase, **changes: Any) -> dict[str, TabCheck]:
    p = packed(case)
    at = dataclasses.replace(_hold(case), **changes)
    return {c.name: c for c in boom_end.checks(at, cases, p.layout, _openings(p), S)}


def _ratio(found: dict[str, TabCheck], start: str) -> float:
    (check,) = [c for name, c in found.items() if name.startswith(start)]
    return check.ratio


def _masses(p: Packed) -> list[mp.MassItem]:
    return [*(e.item for e in kit_mass_entries(p.kit, S)), *(c.mass_item() for c in p.result.components)]


def _cases(case: str) -> dict[str, BoomCase]:
    p = packed(case)
    layout = components.with_bom_propeller(p.layout, p.bom)
    return {c.name: c for c in boom_loads.boom_cases(p.sizing, layout, p.result.components, _masses(p),
                                                     _hold(case).cone_m, S)}


# ------------------------------------------------------------------------------------------------ the two designs ---
@pytest.mark.parametrize("case", CASES)
def test_the_kit_is_ready_and_balances_with_room_to_spare(case: str) -> None:
    """By the code's own neutral point, whose OpenVSP share is stored. 0.09: a few grams at the tail are 0.01."""
    p = packed(case)
    assert p.kit.side_plates is not None and p.kit.side_plates.is_ready, p.kit.side_plates.fault
    assert p.kit.boom is not None and p.kit.boom.fault is None
    assert p.kit.tail is not None and p.kit.tail.fault is None
    assert 0.0 < max(c.ratio for c in p.kit.boom.checks) <= 1.0
    assert p.result.is_balanced and p.result.interference_count == 0
    assert 0.09 <= p.result.static_margin <= 0.13
    assert not any("Do not build" in note for note in p.kit.notes)


@pytest.mark.parametrize("case", CASES)
def test_what_is_checked_now_is_off_the_list_of_what_is_not(case: str) -> None:
    notes = " ".join(packed(case).kit.notes)
    assert "the way from the tail boom's mounts to the crutch" not in notes
    assert "a pusher motor's pull and torque on the boom's mounts" not in notes
    assert "the pod's shell round a hatch" not in notes and "balsa sides folding beside an open hatch" in notes


@pytest.mark.parametrize("case", tuple(FLAT_CASES))
def test_every_flat_kit_says_how_its_boom_is_held(case: str) -> None:
    """On the hand-launched pair too, whose tails load the boom ten times as hard and whose balsa kits stay refused."""
    kit = flat_kit(case).kit
    assert kit.boom is not None and kit.side_plates is not None
    assert (kit.boom.fault is None) == all(c.ratio <= 1.0 + 1e-9 for c in kit.boom.checks)
    if case in ("g1_epp_hand", "g1_hand"):
        assert kit.boom.fault is not None and "what holds its tail boom is too weak or loose" in kit.boom.fault
        assert kit.boom.fault in str(kit.side_plates.fault) and not kit.side_plates.is_ready
        assert kit_gate.not_ready(kit).grows is None


# ------------------------------------------------------------------------------------------------------ the loads ---
@pytest.mark.parametrize("case", CASES)
def test_the_tail_s_load_takes_pitch_yaw_twist_and_four_g_together(case: str) -> None:
    p, at = packed(case), _hold(case).cone_m
    surfaces, load = p.layout.tail_surfaces, _cases(case)[TAIL]
    up = side = twist = 0.0
    for s in surfaces:
        panels, lean = (2 if s.planform.is_symmetric else 1), math.radians(s.dihedral_deg)
        n = panels * tail_panel_load_n(p.sizing, p.layout, s, S)
        up, side = up + n * abs(math.cos(lean)), side + n * abs(math.sin(lean))
        twist += n * s.planform.y_mac_m if s.dihedral_deg > 0.0 else 0.0  # full lift at the panel's middle chord
    pushed = math.hypot(up, side)
    held = [(m.mass_kg, m.cg_m[0]) for m in _masses(p) if m.cg_m[0] > at]
    boom, tail_x = p.layout.tail_boom, max(s.planform.x_ac_m for s in surfaces)
    lead = 2 * 0.02 * (tail_x - boom.x_start_m)
    held += [(2 * 0.009, tail_x), (lead, 0.5 * (tail_x + boom.x_start_m))]  # two servos and their leads on either tail
    held += [(0.09 * boom.length_m, boom.x_start_m + 0.5 * boom.length_m)] if case == "g1_vtail" else []
    held = [(kg, x) for kg, x in held if x > at]
    layout = components.with_bom_propeller(p.layout, p.bom)
    motor = boom_loads._pusher(p.sizing, layout, p.result.components)
    turning = 0.0 if motor is None else motor.gyro_nm
    moment = pushed * (tail_x - at) + 4.0 * G * sum(kg * (x - at) for kg, x in held) + turning
    assert load.push_n == pytest.approx(pushed + 4.0 * G * sum(kg for kg, _ in held), rel=1e-6)
    assert load.moment_nm == pytest.approx(moment, rel=1e-6) and turning < 1.0
    assert load.torque_nm == pytest.approx(twist, rel=0.12 if case == "g1_vtail" else 1e-3)
    assert (load.along_n > 25.0 and load.torque_nm > twist) if case == "g1_vtail" else load.along_n == 0.0


@pytest.mark.parametrize("case", CASES)
def test_the_nose_slapping_down_throws_the_tail_down(case: str) -> None:
    """By hand: the spring's peak at the leg turns the aircraft about its middle. A mass behind it goes down by the
    turning, less what the whole aircraft goes up."""
    p, at = packed(case), _hold(case).cone_m
    layout = components.with_bom_propeller(p.layout, p.bom)
    masses = _masses(p)
    whole, loads = mp.combine([m for m in masses if m.mass_kg > 0]), nose_loads(p.sizing, layout, p.result.components, S,
                                                                               masses)
    n, x_cg = loads.spring.peak_n, whole.cg_m[0]
    turn = n * (x_cg - loads.leg.x_m) / whole.inertia_kgm2[1][1]
    held = [(m.mass_kg, m.cg_m[0]) for m in masses if m.cg_m[0] > at]
    by_hand = sum(kg * (abs(n / whole.mass_kg - turn * (x - x_cg)) + G) * (x - at) for kg, x in held)
    slap = _cases(case)[SLAP]
    assert 0.6 * slap.moment_nm < by_hand < slap.moment_nm  # the servos and wires are the rest
    assert _cases(case)[MAIN_WHEELS].moment_nm < slap.moment_nm
    tail = _cases(case)[TAIL]
    assert slap.moment_nm < tail.moment_nm  # so the tail's load sets every mount


def test_a_motor_behind_the_tail_pulls_with_what_one_in_the_nose_would() -> None:
    """g1's motor: 21 N bounded, 0.2 N m. On the boom's end of g1_vtail the same rule gives its pull and torque."""
    load = _cases("g1_vtail")[TAIL]
    assert 25.0 < load.along_n < 45.0
    assert _cases("g1_vtail")[SLAP].along_n == 0.0


# ------------------------------------------------------------------------------------------------- the tail strike ---
@pytest.mark.parametrize(("case", "what"), [("g1", "the tail skid"), ("g1_vtail", "the propeller")])
def test_what_the_gear_lets_the_tail_do(case: str, what: str) -> None:
    """The kit places the main wheels by its own balance point, without the wires and the servos: 2 to 3 mm further back
    or forward, a quarter of a degree. Standing, the leaves sag (Task 13f); the take-off rotation is checked so."""
    p = packed(case)
    gear = p.result.gear
    main = next(c for c in gear.contacts if not c.steerable)
    sag = 0.0 if gear.main_leaf is None else gear.main_leaf.clear_sag_m
    boom, prop = p.layout.tail_boom, p.result.propeller
    x, z = (boom.x_end_m, -0.0125 - SKID_DROP_M) if case == "g1" else (prop.x_m, -0.5 * prop.diameter_m)
    by_hand = math.degrees(math.atan((z - main.z_m - sag) / (x - main.x_m)))
    strike = p.kit.boom.strike
    assert strike.what == what and strike.angle_deg == pytest.approx(by_hand, abs=0.25)
    assert 12.0 < strike.angle_deg < 18.0 and strike.boom_angle_deg >= strike.angle_deg
    check = next(c for c in p.kit.boom.checks if c.name.startswith("the way of"))
    assert check.ratio == pytest.approx(12.0 / strike.angle_deg) and check.ratio <= 1.0 + 1e-9


@pytest.mark.parametrize("case", CASES)
def test_packing_kit_and_record_give_the_gear_the_same_tail(case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The tail's ground point reaches every reader of the gear's rule on a flat pod; on a round one none sees it.
    Fix round 4: on a runway aircraft with a skid it is the skid's contact, under the boom's end."""
    p = packed(case)
    boom = p.layout.tail_boom
    point = tail_point_of(p.layout, p.sizing.launch_method)
    assert point == p.result.tail_point
    assert p.layout.boom_end_point == (boom.x_end_m, -0.5 * boom.diameter_m)
    assert dataclasses.replace(p.layout, pod=PodShape.round_pod(0.12, 0.8)).boom_end_point is None
    asked: list[Any] = []
    for module in (boom_loads, nose_loads_module):
        monkeypatch.setattr(module, "landing_gear", lambda inputs: asked.append(inputs) or landing_gear(inputs))
    boom_loads.gear_of(p.sizing, p.layout, 0.32)
    nose_loads_module.nose_loads(p.sizing, p.layout, p.result.components, S)
    assert len(asked) >= 2 and all(inputs.tail_point == point for inputs in asked)


def test_sizing_s_own_gear_clears_its_long_boom_too() -> None:
    """The mass of the longer legs is sizing's to book. A round pod's gear stays as it was."""
    sizing, _ = contents_design("g1")
    spec, arm = layout_spec(sizing.airframe_layout), 5.0 * sizing.mean_chord_m
    tails = tuple(t.model_copy(update={"arm_m": arm}) for t in sizing.tail_surfaces)

    def gear_on(pod: PodShape) -> GearGeometry:
        geometry = mass_model.Geometry(
            wing_area_m2=sizing.wing_area_m2, aspect_ratio=sizing.aspect_ratio, wingspan_m=sizing.wingspan_m,
            mean_chord_m=sizing.mean_chord_m, pod=pod, horizontal_tail_area_m2=sizing.horizontal_tail_area_m2,
            vertical_tail_area_m2=sizing.vertical_tail_area_m2, tail_arm_m=arm, tail_surfaces=tails)
        end = mass_model._tail_boom_end_m(geometry, spec, 0.25)
        found = mass_model.sizing_gear(geometry, spec, "runway", 0.25)
        main, low = found.contacts[1], 0.5 * mass_model.sizing_booms(geometry, spec, 0.0, 0.25)[0].diameter_m
        low += 0.0 if pod.is_round else SKID_DROP_M  # fix round 4: a flat pod's tail touches on its skid
        angles.append(math.degrees(math.atan2(-low - 0.030 - main.z_m, end - main.x_m)))
        return found
    angles: list[float] = []
    flat = gear_on(PodShape.flat(0.1122, 0.10323, 0.725))
    round_pod = gear_on(PodShape.round_pod(0.116, 0.725))
    assert angles[0] == pytest.approx(12.0) and angles[1] < 12.0 and flat.leg_height_m > round_pod.leg_height_m


@pytest.mark.parametrize(("angle_deg", "is_said"), [(-1.0, "there is none"), (0.0, "there is none"),
                                                   (10.0, "1.20 times its limit"), (12.1, None)])
def test_a_tail_that_touches_too_early_refuses_the_kit(angle_deg: float, is_said: Any) -> None:
    check = boom_end.strike_check(boom_loads.TailStrike(angle_deg, "the end of the tail boom", angle_deg, angle_deg))
    said = boom_end.fault((check,))
    assert (said is None) if is_said is None else (is_said in said and "the end of the tail boom to the ground" in said)


@pytest.mark.parametrize("case", CASES)
def test_the_push_the_mounts_hold_at_the_boom_s_end_is_their_limit(case: str) -> None:
    p, at = packed(case), _hold(case)
    push = p.kit.boom.end_push_n
    arm = p.layout.tail_boom.x_end_m - at.cone_m
    assert max(c.ratio for c in _found(case, BoomCase("", push, push * arm)).values()) == pytest.approx(1.0)
    assert 30.0 < push < 100.0 and f"hold a push of {push:.0f} N at the boom's end and no more" in p.kit.notes[
        next(n for n, note in enumerate(p.kit.notes) if note.startswith("The tail boom:"))]


# ------------------------------------------------------------------------------------------------ the checks by hand ---
PUSHED: Final[BoomCase] = BoomCase("a push", 10.0, 4.0, 2.0, 30.0)
SIMPLE: Final[dict[str, float]] = {"full_m": 0.500, "cone_m": 0.600, "full_rim_m": 0.40, "cone_glue_m2": 0.0020,
                                   "finger_m": 0.060, "finger_y_m": 0.036, "collar_m": 0.012, "ring_od_m": 0.037}


def test_the_glue_by_hand() -> None:
    """10 N across and 4 N m at the cone's mount, 100 mm apart: 40 N on the full mount, 50 N on the cone's; 2 N m of
    twist and 30 N along the boom, all of it on the full mount. `BM-2` is 109.2 x 109.0 mm (Task 13f: the pod is as
    high as the nose leg inside it)."""
    found = _found("g1", PUSHED, **SIMPLE)
    pulled, rim = math.hypot(40.0, 30.0), 0.40 * 0.003
    arm = 0.25 * (0.1092 + 0.109)
    assert _ratio(found, "glue of the boom's mount BM-2") == pytest.approx(
        (pulled / rim + 2.0 / (rim * arm)) / BALSA_GLUE, rel=1e-3)
    fingers = 2 * 0.060 * 0.003
    assert _ratio(found, "glue of BM-2 to the crutch") == pytest.approx(
        (pulled / fingers + 2.0 / (fingers * 0.036)) / PLY_GLUE, rel=1e-6)
    bond = math.pi * 0.025 * 0.015
    assert _ratio(found, "glue of the boom in its collar") == pytest.approx(
        math.hypot(30.0, 2.0 / 0.0125) / bond / PLY_GLUE, rel=1e-6)
    ring = math.pi / 4 * (0.037**2 - 0.025**2)
    assert _ratio(found, "glue of the collar on BM-2") == pytest.approx(
        (30.0 / ring + 2.0 / (ring * 0.0155)) / PLY_GLUE, rel=1e-6)
    untwisted = _found("g1", dataclasses.replace(PUSHED, torque_nm=0.0), **SIMPLE)
    assert _ratio(untwisted, "glue of the boom's mount BM-1") == pytest.approx(50.0 / 0.0020 / BALSA_GLUE, rel=1e-6)
    assert (found["glue of the boom's mount BM-1 and its strips to the cover"].load_n) == pytest.approx(50.0)


def test_the_cone_and_the_hatch_by_hand() -> None:
    p, cover = packed("g1"), 0.0015
    plain = _found("g1", dataclasses.replace(PUSHED, torque_nm=0.0), **SIMPLE)
    section = p.layout.pod.section_at(0.600)
    tall, wide = 2 * section.half_height_m - cover, 2 * section.half_width_m - cover
    # a sharp-cornered box of the same size is a little stiffer: V Q / (2 I t) of it is up to 8 % less
    box = 50.0 * (wide / 2 + tall / 4) / (2 * cover * tall * (wide / 2 + tall / 6))
    cone = _ratio(plain, "cover of the tail cone beside BM-1") * 2.1e6 / 1.5
    assert box <= cone <= 1.08 * box
    (front, _), full = _openings(p)[0], p.layout.pod.full_section
    side = 5.0
    flat = 2 * (full.half_height_m - full.corner_radius_m)
    assert _ratio(plain, "the pod's sides beside the open hatch, sheared") == pytest.approx(
        1.5 * side / (flat * cover) / (2.1e6 / 1.5), rel=1e-6)
    tall, wide = 2 * full.half_height_m - cover, 2 * full.half_width_m - cover
    area, first = 2 * tall + wide, wide * tall / 2
    drop = first / area
    second = cover * (2 * tall**3 / 12 + 2 * tall * drop**2 + wide * (tall / 2 - drop) ** 2)
    moment = 4.0 + 10.0 * (0.600 - front)
    assert _ratio(plain, "the pod's sides beside the open hatch, bent") == pytest.approx(
        moment * (tall / 2 + drop) / second / (14.9e6 / 1.5), rel=1e-6)
    twisted = _found("g1", BoomCase("twist", 0.0, 0.0, 2.0), **SIMPLE)
    assert _ratio(twisted, "the pod's sides beside the open hatch, sheared") == pytest.approx(
        1.5 * 2.0 / wide / (flat * cover) / (2.1e6 / 1.5), rel=1e-6)
    # Were the boom to stick in BM-1, the cone would take the twist beside the tube, each by its stiffness.
    middle = p.layout.pod.section_at(0.550).inset(cover / 2)
    in_cone = 4 * middle.area_m2**2 * 0.13e9 * cover / middle.perimeter_m
    in_tube = 5e9 * math.pi / 32 * (0.025**4 - 0.023**4)
    plate = _hold("g1").cone.outline.bounding_box().size
    assert _ratio(twisted, "cover of the tail cone beside BM-1") == pytest.approx(
        2.0 * in_cone / (in_cone + in_tube) / (2 * plate.X * plate.Y * cover) / (2.1e6 / 1.5), rel=1e-6)


def test_the_plywood_by_hand() -> None:
    """`BM-1` between the pod's walls, a beam with the boom's hole in it: 50 N in the middle, W L / 4."""
    cone = _hold("g1").cone.outline.bounding_box().size
    found = _found("g1", dataclasses.replace(PUSHED, torque_nm=0.0, along_n=0.0), **SIMPLE)
    assert _ratio(found, "plywood round the boom in BM-1") == pytest.approx(50.0 / (0.025 * 0.003) / (15e6 / 1.5))
    hole = 0.0252
    across = [50.0 * free / 4 * 6 * deep / (0.003 * (deep**3 - hole**3)) for free, deep in
              ((cone.X, cone.Y), (cone.Y, cone.X))]
    allowed = 3400 * 6894.757 / 1.5
    assert _ratio(found, "BM-1 bent in its own plane") == pytest.approx(max(across) / allowed, rel=1e-3)
    # the boom's slope over the full mount is M s / 6 E I
    second = math.pi / 64 * (0.025**4 - 0.023**4)
    slope = 4.0 * 0.1 / (6 * 70e9 * second)
    reach, inner = 0.0546, 0.0185
    turning = 2 * 3 * math.pi * 6.8e9 * 0.003**3 / 12 * reach**3 / (reach - inner) ** 3 * slope
    assert boom_end._tilt_nm(dataclasses.replace(_hold("g1"), **SIMPLE), PUSHED, reach, S) == pytest.approx(turning)
    solid = turning / (math.pi * reach) * (reach - inner) * 6 / (inner * 0.003**2) / (10.6e6 / 1.5)
    assert solid * 0.8 < _ratio(found, "BM-2 bent by the boom's slope") < 1.8 * solid  # its holes take some wood


def test_the_tube_by_hand() -> None:
    second = math.pi / 64 * (0.025**4 - 0.023**4)
    found = _found("g1", BoomCase("bent", 10.0, 4.0), **SIMPLE)
    bent = 4.0 * 0.0125 / second / (500e6 / 1.5)
    assert _ratio(found, "the tail boom bent") == pytest.approx(bent, rel=0.02)
    assert _ratio(found, "the tail boom at a 6 mm hole for its wires") == pytest.approx(4 * bent, rel=0.02)


def test_every_check_but_the_tube_grows_with_the_load() -> None:
    rng, at = random.Random(SEED), _hold("g1_vtail")
    p = packed("g1_vtail")
    share = 0.5
    for _ in range(RANDOM_CASES):
        load = BoomCase("", *(rng.uniform(0.1, 50.0) for _ in range(4)))
        k = rng.uniform(1.0, 5.0)
        more = BoomCase("", k * load.push_n, k * load.moment_nm, k * load.torque_nm, k * load.along_n)
        for rows in (lambda c: boom_end._glue_rows(at, c, share, S),
                     lambda c: boom_end._cover_rows(at, c, share, p.layout, _openings(p), S)):
            for small, large in zip(rows(load), rows(more)):
                assert large[1] == pytest.approx(k * small[1]) and small[1] > 0.0


def test_a_mount_too_weak_is_said_with_its_number() -> None:
    hard = _found("g1", BoomCase("a gust of ten", 300.0, 40.0, 20.0))
    said = boom_end.fault(tuple(hard.values()))
    assert said is not None and said.startswith("Do not build or fly this kit: what holds its tail boom is too weak")
    assert "times its limit in a gust of ten" in said


# ------------------------------------------------------------------------------------------------ missing or loose ---
def _without(kit: Kit, *labels: str) -> Kit:
    return dataclasses.replace(kit, parts=tuple(p for p in kit.parts if p.label not in labels))


def _changed(kit: Kit, label: str, change: Callable[[KitPart], KitPart]) -> Kit:
    return dataclasses.replace(kit, parts=tuple(change(p) if p.label == label else p for p in kit.parts))


def _tube(kit: Kit, change: Callable[[TubePart], TubePart]) -> Kit:
    return dataclasses.replace(kit, tubes=tuple(change(t) if t.label == "TB-1" else t for t in kit.tubes))


def _moved(dx: float) -> Callable[[KitPart], KitPart]:
    return lambda p: dataclasses.replace(p, location=bd.Location((dx, 0.0, 0.0)) * p.location)


def _bored(diameter: float) -> Callable[[KitPart], KitPart]:
    def change(p: KitPart) -> KitPart:
        return dataclasses.replace(p, outline=drill(bd.Face(p.outline.outer_wire()), (Hole(0.0, 0.0, diameter),), "x"))
    return change


RINGS: Final[Sequence[str]] = tuple(f"BM-C{n}" for n in range(1, 5))
LOOSE: Final[dict[str, tuple[Callable[[Kit], Kit], str]]] = {
    "no cone mount": (lambda k: _without(k, "BM-1"), "BM-1, which the kit does not have"),
    "no full mount": (lambda k: _without(k, "BM-2"), "BM-2, which the kit does not have"),
    "neither": (lambda k: _without(k, "BM-1", "BM-2"), "BM-1 and BM-2, which the kit does not have"),
    "no boom": (lambda k: dataclasses.replace(k, tubes=()), "TB-1, which the kit does not have"),
    "renamed": (lambda k: _changed(k, "BM-2", lambda p: dataclasses.replace(p, label="BM-3")), "BM-2, which the kit"),
    "no collar": (lambda k: _without(k, *RINGS), "no collar stands on the front of BM-2"),
    "a gap behind the collar": (lambda k: _changed(k, "BM-C4", _moved(-0.0005)), "no collar stands on the front"),
    "a collar too wide": (lambda k: _changed(k, "BM-C4", _bored(0.027)), "no collar stands on the front"),
    "a full mount too wide": (lambda k: _changed(k, "BM-2", _bored(0.030)), "the hole of BM-2 does not fit the boom"),
    "a cone mount too wide": (lambda k: _changed(k, "BM-1", _bored(0.030)), "the hole of BM-1 does not fit the boom"),
    "a boom that starts in the collar": (lambda k: _tube(k, lambda t: dataclasses.replace(
        t, start_m=(t.start_m[0] + 0.006, 0.0, 0.0))), "the boom does not reach through the collar"),
    "a boom that ends ahead of the cone": (lambda k: _tube(k, lambda t: dataclasses.replace(t, length_m=0.080)),
                                           "the boom does not reach through BM-1"),
    "a boom beside its holes": (lambda k: _tube(k, lambda t: dataclasses.replace(
        t, start_m=(t.start_m[0], 0.001, 0.0))), "the hole of BM-2 does not fit the boom"),
    "a crutch that ends ahead": (lambda k: _changed(k, "C-1", lambda p: dataclasses.replace(p, outline=(
        p.outline.cut(rect_face(0.400, -0.1, 0.5, 0.1))).faces()[0])), "BM-2 does not stand on the crutch"),
    "a full mount off the cover": (lambda k: _changed(k, "BM-2", lambda p: dataclasses.replace(p, outline=drill(
        circle_face(Hole(0.0, 0.0, 0.098)), (Hole(0.0, 0.0, 0.0252),), "x"))), "BM-2 does not reach the cover all round"),
    "a cone mount pushed forward": (lambda k: _changed(k, "BM-1", _moved(-0.010)),
                                    "BM-1 does not reach the cover all round"),
    "mounts side by side": (lambda k: _changed(k, "BM-1", _moved(-0.060)), "stand less than 30 mm apart")}


@pytest.mark.parametrize("what", tuple(LOOSE))
def test_a_boom_with_a_missing_or_loose_mount_is_refused(what: str) -> None:
    change, said = LOOSE[what]
    p = packed("g1")
    held = boom_end.with_boom(change(p.kit), p.sizing, components.with_bom_propeller(p.layout, p.bom),
                              p.result.components, S)
    assert held.boom is not None and held.boom.fault is not None and said in held.boom.fault, held.boom.fault
    assert held.boom.fault.startswith("Do not build or fly this kit: ")


def test_fewer_rings_or_no_strips_only_count_for_less() -> None:
    p = packed("g1")
    two, _ = boom_end.hold_of(_without(p.kit, "BM-C1", "BM-C2"), p.layout, S)
    bare, _ = boom_end.hold_of(_without(p.kit, *(f"BM-S{n}" for n in range(1, 5))), p.layout, S)
    off, _ = boom_end.hold_of(_changed(p.kit, "BM-S1", _moved(-0.002)), p.layout, S)
    whole = _hold("g1")
    assert (two.collar_m, whole.collar_m) == (pytest.approx(0.006), pytest.approx(0.012))
    assert bare.cone_glue_m2 == pytest.approx(0.003 * bare.cone.outline.outer_wire().length, rel=1e-3)
    assert bare.cone_glue_m2 < off.cone_glue_m2 < whole.cone_glue_m2 < 4.0 * bare.cone_glue_m2


def test_the_glued_edges_are_measured_as_cut() -> None:
    """`BM-2` lies on the cover all round but for eight 3 mm notches for stringers and two for the crutch."""
    p, at = packed("g1"), _hold("g1")
    inside = p.layout.pod.full_section.inset(0.0015)
    assert at.full_rim_m == pytest.approx(inside.perimeter_m - 10 * 0.003, abs=1e-4)
    ring = at.ring_od_m / 2 + 0.0002
    assert at.finger_m == pytest.approx(2 * (inside.half_width_m - ring), abs=1e-4)


def test_no_boom_and_a_round_pod_ask_for_nothing() -> None:
    p = packed("g1")
    without = dataclasses.replace(p.layout, tail_booms=())
    bare = dataclasses.replace(p.kit, boom=None)
    assert boom_end.with_boom(bare, p.sizing, without, p.result.components, S) is bare


# ------------------------------------------------------------------------------------------------------ the stiffness ---
def test_a_closed_tube_by_the_textbook() -> None:
    """A round tube: shear 2 V / A at the middle, torsion constant 2 pi r^3 t, second moment pi r^3 t."""
    r, t = 0.05, 0.0015
    circle = PodSection(r + t / 2, r + t / 2, r + t / 2)
    assert boom_stiffness.closed_shear_pa(circle, t, 100.0) == pytest.approx(2 * 100.0 / (2 * math.pi * r * t))
    assert boom_stiffness.closed_twist_nm2(circle, t, S) == pytest.approx(
        S.balsa_shear_modulus_pa * 2 * math.pi * r**3 * t)


def test_the_pod_twists_two_to_three_times_more_easily_over_the_open_hatch() -> None:
    """The review of Task 8c had about 2.5, by its own sums."""
    p = packed("g1_vtail")
    (front, back), = _openings(p)
    full, long = p.layout.pod.full_section, back - front
    opened = boom_stiffness.open_twist_rad_nm(full, 0.0015, long, S)
    closed = long / boom_stiffness.closed_twist_nm2(full, 0.0015, S)
    assert 2.0 < opened / closed < 3.5


@pytest.mark.parametrize("case", CASES)
def test_the_root_s_stiffness_is_its_pieces_in_a_row(case: str) -> None:
    p, at = packed(case), _hold(case)
    stiffness, long = p.kit.boom.stiffness, at.cone_m - at.full_m
    second = math.pi / 64 * (0.025**4 - 0.023**4)
    boom_twist = long / (5e9 * 2 * second)
    closed = boom_stiffness.root_stiffness(p.layout, at.tube, (at.full_m, at.cone_m), [], S)
    (front, back), spar = _openings(p)[0], p.layout.wing.x_ac_m
    opened, full = back - max(front, spar), p.layout.pod.full_section
    more = (boom_stiffness.open_twist_rad_nm(full, 0.0015, opened, S)
            - opened / boom_stiffness.closed_twist_nm2(full, 0.0015, S))
    assert 1 / stiffness.twist_nm_rad == pytest.approx(1 / closed.twist_nm_rad + more)
    assert boom_twist < 1 / closed.twist_nm_rad < 1 / stiffness.twist_nm_rad
    assert stiffness.bending_nm_rad < closed.bending_nm_rad and stiffness.at_m == at.cone_m
    assert 100.0 < stiffness.twist_nm_rad < 1000.0 < stiffness.bending_nm_rad < 5000.0
    bend_m, twist_m = boom_stiffness.as_free_boom_m(stiffness, at.tube, S)
    assert bend_m == pytest.approx(70e9 * second / stiffness.bending_nm_rad)
    assert twist_m == pytest.approx(5e9 * 2 * second / stiffness.twist_nm_rad)


# --------------------------------------------------------------------------------------------------- the build sheet ---
@pytest.mark.parametrize("case", CASES)
def test_the_sheet_says_how_to_glue_it_set_it_square_and_wire_it(case: str) -> None:
    p, at = packed(case), _hold(case)
    (note,) = [n for n in p.kit.notes if n.startswith("The tail boom:")]
    gap = (at.cone_m - at.full_m) * 1e3 - 3
    for words in (f"BM-1 stands {gap:.0f} mm behind BM-2", "keep glue out of there", "both wings on dry",
                  "does not come out again", "inside the boom", "6 mm across at most", "every check passes",
                  "2.1 m/s on the nose wheel and one at 2.67 g on the main wheels"):
        assert words in note, words
    assert "the tail's own hold" not in note  # `tail_hold` checks it
    assert ("both tips of the V-tail" in note) is (case == "g1_vtail")
    assert ("the motor at full thrust" in note) is (case == "g1_vtail")
    assert f"touches the ground at {p.kit.boom.strike.angle_deg:.1f} degrees nose-up" in note
    assert ("and breaks first; the boom itself would touch only at 26" in note) is (case == "g1_vtail")
    assert f"{p.kit.boom.stiffness.twist_nm_rad:.0f} twisted" in note


@pytest.mark.parametrize("case", CASES)
def test_the_sheet_says_plainly_how_to_land(case: str) -> None:
    """The angles belong to the design: the wing stalls at about 10, and with the main legs bent by their leaves' own
    give (Task 13f; 30 mm before) the tail end is 2 to 3.5 degrees nearer to the ground for every 30 mm of it."""
    p = packed(case)
    (note,) = [n for n in p.kit.notes if n.startswith("The tail boom:")]
    strike = p.kit.boom.strike
    bent = f"at {strike.bent_deg:.1f} when the legs of the main wheels bend up by {strike.give_m * 1e3:.0f} mm"
    low, best, never = boom_words.landing_deg(strike, boom_words.wing_stall_deg(p.sizing))
    assert never <= boom_words.wing_stall_deg(p.sizing)  # 23.481(a)(2): the lesser of the stall and the clearance
    for words in (f"touch down {low} to {best} degrees nose-up, never above {never}",
                  "Do not hold the nose up after touchdown",
                  "If it bounces, go around", bent):
        assert words in note, words
    assert 2.0 < (strike.angle_deg - strike.bent_deg) * 0.030 / strike.give_m < 3.5  # no floor: R2, Task 13f
    layout = components.with_bom_propeller(p.layout, p.bom)
    gear = boom_loads.gear_of(p.sizing, layout, p.result.mass.cg_m[0])
    main = next(c for c in gear.contacts if not c.steerable)
    prop, end = layout.propeller, layout.tail_boom.x_end_m
    x, z = (prop.x_m, prop.z_m - prop.diameter_m / 2) if case == "g1_vtail" else (end, -0.0125 - SKID_DROP_M)
    by_hand = math.degrees(math.atan2(z - main.z_m - strike.give_m, x - main.x_m))
    assert strike.bent_deg == pytest.approx(by_hand, abs=0.3)


def test_the_landing_angles_follow_the_wing_and_the_tail() -> None:
    strike = boom_loads.TailStrike(15.0, "the propeller", 25.0, 12.2)
    assert boom_words.landing_deg(strike, 10.3) == (5, 8, 10)
    assert boom_words.landing_deg(strike, 9.4) == (4, 7, 9)
    assert boom_words.landing_deg(dataclasses.replace(strike, bent_deg=7.9), 10.3) == (1, 4, 6)
    assert boom_words.landing_deg(dataclasses.replace(strike, bent_deg=2.0), 10.3) == (0, 1, 1)


@pytest.mark.parametrize("case", CASES)
def test_the_boom_is_held_until_the_cover_is_on(case: str) -> None:
    """The blocks stand on the board the flat belly's formers stand on, and reach the underside of the boom."""
    p, at = packed(case), _hold(case)
    (note,) = [n for n in p.kit.notes if n.startswith("The tail boom:")]
    belly = min(p.kit.parts, key=lambda q: 0.0 if q.label == "BM-2" else 1.0).outline.bounding_box().min.Y
    assert f"put a block {1e3 * (-belly - 0.0125):.1f} mm high under the boom right behind BM-1" in note
    for words in ("another as high under its rear end", "until the glue is hard and the cover of the cone is on",
                  "the stringers and the crutch end at BM-2"):
        assert words in note, words
    assert at.cone_m > at.full_m


@pytest.mark.parametrize("case", CASES)
def test_flutter_is_said_to_be_unchecked_and_felt_for(case: str) -> None:
    p = packed(case)
    (note,) = [n for n in p.kit.notes if n.startswith("The tail boom:")]
    for words in ("Flutter of the tail on its boom has not been checked", "Raise the speed in steps", "start at 17 m/s",
                  "2 m/s at a time", "Never fly above 25 m/s", "whether the tail and the boom can flutter"):
        assert words in note, words
    slowest = p.kit.boom.flutter.still_hz[0]
    assert f"about {slowest:.0f} times a second" in note and f"Below {0.75 * slowest:.0f} something" in note
    assert 20.0 < slowest < 200.0


@pytest.mark.parametrize("case", CASES)
def test_a_sound_tail_passes_its_tap_test_and_a_boom_half_as_stiff_does_not(case: str) -> None:
    """Heavier contents than the kit's own list make a sound tail swing slower: as the flutter model has it for g1 at
    4.0 chords, 58 a second packed for 64 on the sheet (review of Task 12). A boom and root half as stiff swing at 0.71."""
    slowest = packed(case).kit.boom.flutter.still_hz[0]
    assert boom_words.slowest_sound_hz(slowest) < 58.0 / 64.0 * slowest
    assert math.sqrt(0.5) * slowest < boom_words.slowest_sound_hz(slowest)
    assert "tenth" in boom_words.TAP_BASIS and "comes out low" not in boom_words.TAP_BASIS


def test_a_boom_that_holds_less_than_a_knock_says_both_figures() -> None:
    p, at = packed("g1"), _hold("g1")
    def note(push_n: float) -> str:
        return boom_words.boom_note(dataclasses.replace(p.kit.boom, end_push_n=push_n), at, p.sizing, p.layout, S)
    assert "a push of 38 N at the boom's end and no more" in note(38.0)
    assert "less than the 40 N asked for knocks in the hand and in transport" in note(38.0)
    assert "asked for knocks" not in note(40.0)


def test_the_square_check_s_lengths_by_hand() -> None:
    """Half a degree over g1's tail, 392 mm from tip to tip: 3 mm. Swung sideways by it at an arm of 485 mm, the tail's
    middle moves 4.2 mm, and with the wing's tip 796 mm out each way to it changes by 0.85 of that, one up, one down."""
    p = packed("g1")
    (note,) = [n for n in p.kit.notes if n.startswith("The tail boom:")]
    tail = next(t for t in p.layout.tail_surfaces if t.planform.is_symmetric).planform
    arm, semi = tail.x_ac_m - p.layout.wing.x_ac_m, p.layout.wing.semi_span_m
    moved = arm * math.radians(0.5)
    ways = [math.hypot(semi + s * moved, arm) for s in (1, -1)]
    assert f"level too: {2e3 * tail.semi_span_m * math.sin(math.radians(0.5)):.0f} mm from tip to tip" in note
    assert f"may differ by {1e3 * (ways[0] - ways[1]):.0f} mm at most" in note


def test_the_mounts_sizes_say_where_they_come_from() -> None:
    assert "study" in boom_mounts.SIZES_BASIS and "stand-in" in boom_loads.UNBOOKED_BASIS
    assert "stand-in" in boom_end.FIT_STIFFNESS_BASIS and "stand-in" in gear.LEG_GIVE_BASIS
    assert "stand-in" in boom_words.TAP_BASIS and "review" in boom_words.LANDING_BASIS


def test_a_kit_whose_boom_nobody_looked_at_is_not_ready() -> None:
    p = packed("g1")
    loads = plate_loads(p.sizing, S)
    layout = components.with_bom_propeller(p.layout, p.bom)
    chosen = flat_wing_box.choose_box(p.sizing, layout, p.kit.spar, p.result.components, S, loads)
    bare = dataclasses.replace(p.kit, boom=None, notes=(), side_plates=None, tabs=None)
    kit = flat_wing_box.with_box_report(bare, layout, chosen, p.result.components, loads, S)
    assert not kit.side_plates.is_ready and flat_wing_box.UNSEEN_BOOM in kit.side_plates.fault


# --------------------------------------------------------------------------------------- handling, and the flutter ---
@pytest.mark.parametrize("case", CASES)
def test_the_sheet_says_what_the_boom_s_end_takes_in_the_hand(case: str) -> None:
    report = packed(case).kit.boom
    (note,) = [n for n in packed(case).kit.notes if n.startswith("The tail boom:")]
    assert f"a push of {report.end_push_n:.0f} N at the boom's end" in note
    assert f"about {report.end_push_n / G:.1f} kg" in note and "never lift, hold or push the aircraft by its tail" in note
    assert report.end_push_n == pytest.approx(1.0 / max(c.ratio for c in report.end_checks))


@pytest.mark.parametrize("case", CASES)
def test_the_sheet_gives_the_flutter_estimate_and_how_little_it_is_worth(case: str) -> None:
    from src.tools.structures.flutter import required_flutter_speed_ms  # noqa: PLC0415
    p = packed(case)
    (note,) = [n for n in p.kit.notes if n.startswith("The tail boom:")]
    asked = required_flutter_speed_ms(p.sizing.v_cruise_ms, 0.0)
    assert p.kit.boom.flutter is not None
    if case == "g1":
        assert p.kit.boom.flutter.speed_ms is None and "no flutter up to 200 m/s" in note
    else:
        assert 70.0 < p.kit.boom.flutter.speed_ms < 110.0 and f"flutter at {p.kit.boom.flutter.speed_ms:.0f} m/s" in note
    assert f"{asked:.0f} m/s are asked for" in note and "an order of magnitude, not a margin" in note
    assert "a control surface that flaps" in note and "has not been checked" in note
    assert "whether the tail and the boom can flutter" in note.split("Not checked", 1)[1]
