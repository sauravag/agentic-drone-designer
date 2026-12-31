"""The nose wheel's leg of a blunt nose as it is built: what its spring stands on, how its wheel is steered, what holds
its collar, and whether the sheet and the shopping list say all of it (pod and boom plan, Task 11b, fix round 2;
Task 13f: the leg inside the pod, behind the firewall)."""

import dataclasses
import math
import re
from typing import Any

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.tools.aero_cad import components  # noqa: E402
from src.tools.fabrication import nose_checks  # noqa: E402
from src.tools.fabrication.joint_scene import common_m3  # noqa: E402
from tests.pod_fixtures import S  # noqa: E402
from tests.test_nose_mount import CASES, _loads, packed, solids_of  # noqa: E402

TRAVEL_M = 0.035
SINK_MS = 2.1336
G0 = 9.80665


def _parts(case: str, up_m: float = 0.0, turn_deg: float = 0.0) -> dict[str, bd.Shape]:
    from src.tools.fabrication.nose_leg_parts import leg_solids
    loads = _loads(case)
    return leg_solids(loads.leg, loads.spring, loads.wire.wire_m, up_m, turn_deg)


def _rows(case: str) -> dict[str, float]:
    return {r.name: r.ratio for r in packed(case).kit.nose.checks}


def _sheet(case: str) -> str:
    return next(n for n in packed(case).kit.notes if n.startswith("The nose:"))


def _bought(case: str) -> dict[str, object]:
    return {e.label: e for e in packed(case).kit.extras}


def _check(case: str, name: str) -> float:
    return next(c.ratio for c in packed(case).kit.nose.checks if c.name == name)


def _box(item: object) -> bd.Shape:
    return bd.Location(item.center_m) * bd.Box(*item.size_m)


# ------------------------------------------------------------------------------------------- 1: the spring's seats ---
@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("up_m", [0.0, 0.010, 0.0175, 0.027, TRAVEL_M])
def test_the_coil_rests_on_both_seats_and_touches_nothing_else(case: str, up_m: float) -> None:
    p, parts, spring = packed(case), _parts(case, up_m), _loads(case).spring
    coil, wire = parts["spring"], spring.wire_m
    box = coil.bounding_box()
    assert box.size.Z == pytest.approx(spring.free_m - 0.001 - up_m) and box.size.X == pytest.approx(spring.coil_m + wire)
    ring_m2 = math.pi * spring.coil_m * wire
    for seat, step in (("upper seat", 1e-5), ("lower seat", -1e-5)):
        pressed_m2 = common_m3(coil.moved(bd.Location((0.0, 0.0, step))), parts[seat]) / 1e-5
        assert pressed_m2 == pytest.approx(ring_m2, rel=0.01), seat
        assert common_m3(coil, parts[seat]) < 1e-13
    for name, solid in parts.items():
        assert name == "spring" or common_m3(coil, solid) < 1e-13, name
    for name, solid in solids_of(case).items():
        if name.startswith("NR-"):  # the leg's own rings, cut with the kit: drawn with the leg as it moves
            continue
        for own in ("spring", "upper seat", "lower seat", "collar", "wire", "wheel", "pin", "block"):
            assert common_m3(parts[own], solid) < 1e-13, (own, name)
    pod = p.layout.pod
    belly = bd.Location((0.5 * pod.length_m, 0.0, -0.5 * pod.height_m + 0.00075)) * bd.Box(
        pod.length_m - 0.12, pod.width_m, 0.0015)
    for own in ("spring", "upper seat", "lower seat"):
        assert common_m3(parts[own], belly) < 1e-13
        for item in p.result.components:
            assert common_m3(parts[own], _box(item)) < 1e-13, (own, item.name)


@pytest.mark.parametrize("case", CASES)
def test_the_leg_hangs_together(case: str) -> None:
    """The upper seat lies under the plate NT-1, the lower one on the collar, the collar on the block with the leg out;
    no two share room."""
    parts, plate = _parts(case), solids_of(case)["NT-1a"]
    down, up = bd.Location((0.0, 0.0, -1e-5)), bd.Location((0.0, 0.0, 1e-5))
    assert common_m3(parts["upper seat"].moved(up), plate) / 1e-5 > 300e-6
    assert common_m3(parts["lower seat"].moved(down), parts["collar"]) / 1e-5 > 80e-6
    rests = sum(common_m3(parts["collar"].moved(down), parts[name]) for name in ("block", "upper bushing"))
    assert rests / 1e-5 > 80e-6  # on the block and its bushing's flange
    for up_m in (0.0, TRAVEL_M):
        parts, names = _parts(case, up_m), list(_parts(case))
        for k, one in enumerate(names):
            for other in names[k + 1:]:
                assert common_m3(parts[one], parts[other]) < 1e-12, (one, other, up_m)


def test_a_coil_with_nothing_to_stand_on_or_in_the_way_is_named(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """As it was: a collar and a block that both go through the coil."""
    from src.tools.fabrication import nose_leg_parts
    p = packed("g1")
    layout = components.with_bom_propeller(p.layout, p.bom)
    assert p.kit.nose.fault is None
    monkeypatch.setattr(nose_leg_parts, "seat_m", lambda _: 0.036)
    kit = nose_checks.with_nose(p.kit, p.sizing, layout, p.result.components, S)
    assert "the nose leg's spring does not rest on its upper seat" in kit.nose.fault
    monkeypatch.undo()
    near = [dataclasses.replace(c, center_m=(c.center_m[0] - 0.006, *c.center_m[1:])) if c.name == "payload" else c
            for c in p.result.components]
    kit = nose_checks.with_nose(p.kit, p.sizing, layout, near, S)
    assert "the nose leg's lower seat comes within 3 mm of the camera" in kit.nose.fault


@pytest.mark.parametrize("case", CASES)
def test_seats_collar_and_spring_are_parts_with_mass_and_size(case: str) -> None:
    bought, solids = _bought(case), _parts(case)
    for label, name in (("upper spring seat", "upper seat"), ("lower spring seat", "lower seat"),
                        ("spring collar", "collar")):
        item, size = bought[label], solids[name].bounding_box().size
        assert item.mass_kg > 0.001 and item.size_m == pytest.approx((size.X, size.Y, size.Z), abs=1e-6)
    across = f"{_loads(case).spring.seat_m * 1e3:.1f} mm"  # the coil and its wire, and 0.6 mm to either side
    assert across in bought["upper spring seat"].words and across in bought["lower spring seat"].words
    assert "5754" in bought["lower spring seat"].words and "slot" not in bought["upper spring seat"].words
    for word in ("upper seat", "lower seat", "collar", across):
        assert word in _sheet(case)


@pytest.mark.parametrize("case", CASES)
def test_the_seats_bending_by_hand(case: str) -> None:
    """A strip of the disc as wide as the edge it hangs over, the coil's push at half its coil: over the collar, 14 mm
    across, and over the block's front edge, 10 mm from the wire."""
    push, coil = 1.5 * _loads(case).spring.peak_n, 0.5 * _loads(case).spring.coil_m
    lower = 6.0 * push * (coil - 0.007) / (2.0 * math.pi * 0.007) / 0.003**2 / 130e6
    upper = 6.0 * push * (coil - 0.010) / (2.0 * math.pi * 0.010) / 0.002**2 / 130e6
    assert _check(case, "the lower seat of the nose leg's spring bent") == pytest.approx(lower, rel=0.02)
    assert _check(case, "the upper seat of the nose leg's spring bent") == pytest.approx(upper, rel=0.02)
    assert max(lower, upper) < 1.0


def test_the_leg_is_inside_and_the_gear_tall_enough_for_travel_and_crank() -> None:
    """Task 13f: block, collar, seats and spring inside the pod; under it the travel, 5 mm, the crank and the wheel."""
    p = packed("g1")
    leg, half = p.leg, 0.5 * p.layout.pod.height_m
    assert -half < leg.foot_m and leg.most_plate_m + 0.006 <= half - S.fuselage_cover_thickness_m + 1e-9
    assert leg.foot_m - leg.ground_z_m >= 0.035 + 0.005 + 0.024 + 0.040


# ---------------------------------------------------------------------------------------- 2: the packed aircraft ---
@pytest.mark.parametrize("case", CASES)
def test_the_sheets_spring_is_for_the_packed_aircraft_and_the_booms_root(case: str) -> None:
    p, mass = packed(case), packed(case).result.mass
    nose, main = p.result.gear.contacts[0].x_m, p.result.gear.contacts[1].x_m
    turning = mass.inertia_kgm2[1][1] / mass.mass_kg
    heavy = max(mass.mass_kg, p.sizing.mtow_kg) + 0.100
    moving = heavy / (1.0 + (mass.cg_m[0] - nose) ** 2 / turning)
    weight = heavy * G0 * (main - mass.cg_m[0]) / (main - nose)
    rate = (moving * SINK_MS**2 + 2.0 * weight * TRAVEL_M) / (TRAVEL_M**2 + 2.0 * 0.001 * TRAVEL_M)
    needed = rate * (TRAVEL_M + 0.001)
    said = re.search(r"([\d.]+) N/mm, 35 mm of travel, (\d+) N at the end of it", _sheet(case))
    assert said is not None
    assert needed * 0.99 <= float(said[2]) <= needed * 1.05
    assert float(said[1]) == pytest.approx(float(said[2]) / 36.0, abs=0.06)
    assert f"{said[1]} N/mm" in _bought(case)["nose leg spring"].words


@pytest.mark.parametrize("case", CASES)
def test_the_kit_weighs_itself_with_the_spring_it_buys(case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The spring that is chosen is heavier than the first one tried: it has to ride on the nose wheel too."""
    p, weighed = packed(case), []
    real = nose_checks.nose_loads

    def asked(*args):  # noqa: ANN002, ANN202
        weighed.append({item.name: item.mass_kg for item in args[4]})
        return real(*args)
    monkeypatch.setattr(nose_checks, "nose_loads", asked)
    layout = components.with_bom_propeller(p.layout, p.bom)
    kit = nose_checks.with_nose(p.kit, p.sizing, layout, p.result.components, S)
    for extra in kit.extras:
        assert extra.mass_kg == 0.0 or weighed[-1][extra.label] >= extra.mass_kg - 0.0005, extra.label
    assert len(weighed) <= 5


# ---------------------------------------------------------------------------------------------- 3: the pin ---
@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("up_m", [0.0, 0.012, 0.024, TRAVEL_M])
@pytest.mark.parametrize("turn_deg", [-20.0, 0.0, 20.0])
def test_the_pin_stays_in_the_arm_and_clear_of_all_else(case: str, up_m: float, turn_deg: float) -> None:
    parts = _parts(case, up_m, turn_deg)
    pin, arm = parts["pin"].bounding_box(), parts["arm"].bounding_box()
    assert pin.min.Z <= arm.min.Z - 0.0015 and pin.max.Z >= arm.max.Z + 0.001
    for name in ("arm", "block", "upper seat", "lower seat", "collar", "wire", "spring"):
        assert common_m3(parts["pin"], parts[name]) < 1e-13, name
    for name, solid in solids_of(case).items():
        assert common_m3(parts["pin"], solid) + common_m3(parts["collar"], solid) < 1e-13, name


@pytest.mark.parametrize("case", CASES)
def test_the_pin_is_ordered_as_long_as_drawn_and_holds_the_servos_turn(case: str) -> None:
    long = _parts(case)["pin"].bounding_box().size.Z
    assert long == pytest.approx(0.0535)  # 5.5 in the collar, the travel, from the block's top to the arm's foot, 2
    assert "53.5 mm" in _bought(case)["nose steering"].words and "53.5 mm" in _sheet(case)
    load_nm = 2.5 * 0.0980665 * 5.0 / 4.8  # review-17d C1: the higher stall, at the 5 V rail
    push, free = 1.5 * load_nm / 0.008, 0.042
    assert _check(case, "the steering pin bent") == pytest.approx(  # 2.5 mm, 4.5 mm wire's 1680 MPa counting for it
        32.0 * push * free / (math.pi * 0.0025**3) / 1680e6, rel=0.02)



@pytest.mark.parametrize("case", CASES)
def test_the_thicker_pin_keeps_its_room_in_the_blocks_notch_at_full_turn(case: str) -> None:
    """review-17d C1: the 2.5 mm pin turned 20 degrees comes 8 cos 20 - 1.25 = 6.27 mm from the wire's middle; the
    notch keeps more than twice the wire's play in its bushings (0.1 mm) off it."""
    for up_m in (0.0, _loads(case).leg.travel_m):
        parts = _parts(case, up_m, 20.0)
        assert parts["pin"].distance_to(parts["block"]) >= 0.00025


@pytest.mark.parametrize("case", CASES)
def test_the_collars_nose_holds_the_pin_with_two_millimetres_of_steel_and_is_checked(case: str) -> None:
    """review-17d C1 follow-up: the 2.5 mm pin in the steel collar's nose, 5.5 mm deep, 8 mm from the wire, the nose
    keeping 2 mm round it. Its couple (31.9 N x 42 mm) bears on the socket linearly: 6M / (d L^2); each half's
    resultant 1.5 M / L shears the side wall out over 2 x 3.25 x 2.75 mm^2. AISI 1018 hot rolled, yield 240 MPa."""
    from src.tools.fabrication import nose_leg_parts as drawn
    assert drawn.LUG_M == pytest.approx((0.01125, 0.00325)) and drawn.PIN_IN_CLAMP_M == pytest.approx(0.0055)
    m = 2.5 * 0.0980665 * 5.0 / 4.8 / 0.008 * 0.042
    bearing = 1.5 * 6.0 * m / (0.0025 * 0.0055**2) / 240e6
    shear = 1.5 * 1.5 * m / 0.0055 / (2.0 * 0.00325 * 0.00275) / (240e6 / math.sqrt(3.0))
    assert _check(case, "the collar's nose round the steering pin, in bearing") == pytest.approx(bearing, rel=1e-3)
    assert _check(case, "the collar's nose sheared out beside the steering pin") == pytest.approx(shear, rel=1e-3)
    assert "nose 6.5 mm wide reaching 11.2 mm from the wire's middle" in _bought(case)["spring collar"].words


@pytest.mark.parametrize("case", CASES)
def test_the_notch_is_deep_enough_for_a_hand_cut_and_the_sheet_gives_its_depth(case: str) -> None:
    """The nylon block is cut by hand: the turned pin passes 8 cos 20 - 1.25 - 5.75 = 0.52 mm from the notch's back,
    five times the wire's play; the sheet gives the notch's depth to cut to."""
    for up_m in (0.0, _loads(case).leg.travel_m):
        parts = _parts(case, up_m, 20.0)
        assert parts["pin"].distance_to(parts["block"]) >= 0.0005
    assert "to 5.8 mm ahead of the wire's middle" in _sheet(case)


@pytest.mark.parametrize("case", CASES)
def test_the_blocks_wall_beside_each_bushing_at_the_pins_notch_is_checked(case: str) -> None:
    """review-17d C1, the controller's ruling: the wire a beam on its two bushings, the slap's level load (the wire's
    own case) at the axle pointing whichever way pushes each toward the notch, and the steering rod's stall force at
    the arm shared by the two. The wall left between a bushing's bore (radius r) and the notch (c = 5.75 mm from the
    wire's middle) is a beam fixed where the bore stops cutting it, 2r long, as deep as the bore leaves it; its
    moments lie between those of a uniform beam fixed at both ends and of two cantilevers. Hand check at its thinnest,
    the middle, 2.25 mm on a 5 mm wire's bushing: M = q (2r)^2 / 24."""
    from src.tools.fabrication.nose_leg_strength import ARM_M, BUSHINGS
    from src.tools.fabrication.nose_loads import LANDING_DRAG
    loads = _loads(case)
    leg, bushing = loads.leg, BUSHINGS[loads.wire.wire_m]
    level = LANDING_DRAG * loads.wheel[-1].up_n
    rod = 2.5 * 0.0980665 * 5.0 / 4.8 / (0.012 * math.cos(math.radians(20.0)))
    z0, z1 = leg.bearings_z_m
    lever, span, arm_z = z0 - leg.axle_z_m, leg.bearing_m, leg.foot_m + 0.5 * sum(ARM_M)
    pushes = {"lower": level * (lever + span) / span + rod * (z1 - arm_z) / span,
              "upper": level * lever / span + rod * (arm_z - z0) / span}
    r, c, long_m = 0.5 * bushing.across_m, 0.00575, bushing.long_m
    for name, push in pushes.items():
        rows = {k: v for k, v in _rows(case).items() if f"beside its {name} bushing" in k}
        middle = push / (2.0 * r) * (2.0 * r) ** 2 / 24.0
        bent = 1.5 * 6.0 * middle / (long_m * (c - r) ** 2) / 68.9e6
        sheared = 1.5 * 1.5 * (0.5 * push) / (c * long_m) / 69e6
        bearing = 1.5 * push / (bushing.across_m * long_m) / 93.1e6
        assert next(v for k, v in rows.items() if k.endswith("bent")) == pytest.approx(bent, rel=2e-3)
        assert next(v for k, v in rows.items() if k.endswith("sheared")) == pytest.approx(sheared, rel=1e-3)
        assert next(v for k, v in rows.items() if k.endswith("in bearing")) == pytest.approx(bearing, rel=1e-3)
    assert any("0.82 of the bushing's width" in k for k in _rows(case))


def test_a_block_too_thin_beside_its_bushing_is_refused_with_what_would_cure_it() -> None:
    """The controller's ruling: a wider block would not help (the wall is the bushing's bore to the pin's notch); the
    refusal says what would, and what the user can change: the wire is the first of 5, 6, 7 mm that holds the slap."""
    from src.tools.fabrication import nose_checks
    from src.tools.fabrication.side_plate_tabs import TabCheck
    wall = TabCheck("the nose leg's block's wall at the pin's notch (1.25 mm; the notch 0.64 of the bushing's width "
                    "from the wire's middle) beside its lower bushing, bent", 1.96, "the nose slapping down", 375.0)
    said = nose_checks._fault([wall])[0]
    assert said.startswith("Do not build or fly this kit: its nose is too weak:") and "1.96 times its limit" in said
    assert ("a sleeved bushing or a notch cut only at the pin's height would cure it, which this kit does not yet "
            "make: a lighter aircraft keeps its nose leg on the 5 or 6 mm wire") in said
    other = TabCheck("the firewall bent", 1.2, "the nose slapping down", 1.0)
    assert "sleeved bushing" not in nose_checks._fault([other])[0]

# ---------------------------------------------------------------------------------------- 4: the wheel and servo ---
@pytest.mark.parametrize("case", CASES)
def test_the_wheel_runs_under_the_wires_line(case: str) -> None:
    parts, leg, wire_m = _parts(case), _loads(case).leg, _loads(case).wire.wire_m
    wheel = parts["wheel"].bounding_box()
    assert (wheel.center().X, wheel.center().Y) == pytest.approx((leg.x_m, 0.0), abs=1e-9)
    beside = parts["wire"] & (bd.Location((leg.x_m, 0.0, leg.axle_z_m + 0.015)) * bd.Box(0.1, 0.1, 0.002))
    beside = beside[0] if isinstance(beside, list) else beside
    assert beside.bounding_box().min.Y >= 0.0075 + 0.001
    assert beside.bounding_box().size.Y == pytest.approx(wire_m, rel=0.02)
    assert "crank" in _sheet(case) and "crank" in _bought(case)["nose wheel"].words


@pytest.mark.parametrize("case", CASES)
def test_the_servo_holds_the_wheel_against_the_landing_drag(case: str) -> None:
    """Built 1 mm off its line the wheel is turned by the drag; standing, the tyre is turned on the spot. The larger
    of the two counts."""
    loads = _loads(case)
    slap = loads.wheel[2]
    dragged = max(w.along_n + w.across_n for w in (*loads.wheel[:2], slap)) * 0.001
    turned = 0.8 * loads.static_n * 0.010
    assert _check(case, "the steering servo") == pytest.approx(1.5 * max(dragged, turned) / 0.157, rel=0.05)
    assert _check(case, "the steering servo") < 0.6
    assert "within 1 mm" in _sheet(case)
    light = dataclasses.replace(loads, static_n=0.0)  # nothing to turn on the spot: the drag alone
    servo = next(c for c in nose_checks._leg_checks(light, S) if c.name == "the steering servo")
    assert servo.ratio == pytest.approx(1.5 * dragged / 0.157) and servo.ratio > 0.3


@pytest.mark.parametrize("case", CASES)
def test_the_drag_twists_the_wire_beside_the_wheel(case: str) -> None:
    from src.tools.fabrication import nose_leg_strength as strength
    loads = _loads(case)
    leg, slap, d = loads.leg, loads.wheel[2], loads.wire.wire_m
    below, beside = leg.bearings_z_m[0] - leg.axle_z_m - TRAVEL_M, 0.0075 + 0.001 + 2.0 * d
    pole = math.pi**2 * 203e9 * math.pi * d**4 / 64.0 / (4.0 * below**2)
    grown = 1.0 / (1.0 - 1.5 * slap.up_n / pole)
    turned = math.sqrt(slap.along_n**2 * below**2 + (slap.up_n * beside) ** 2 + 0.75 * (slap.along_n * beside) ** 2)
    stress = 32.0 * 1.5 * turned * grown / (math.pi * d**3) + 1.5 * slap.up_n / (0.25 * math.pi * d**2)
    assert loads.wire.bent == pytest.approx(stress / strength.wire_tensile_pa(d)) and loads.wire.bent < 1.0


# ---------------------------------------------------------------------------------------------- 5: the collar ---
@pytest.mark.parametrize("case", CASES)
def test_the_collar_is_a_checked_solder_joint(case: str) -> None:
    from src.tools.fabrication import nose_leg_strength as strength
    loads = _loads(case)
    soldered_m2 = math.pi * loads.wire.wire_m * 0.006
    ratio = 1.5 * loads.spring.peak_n / soldered_m2 / (73.1e6 / 10.0)
    assert _check(case, "the solder of the spring's collar") == pytest.approx(ratio, rel=0.02)
    assert ratio < 1.0
    assert "10,600 psi" in strength.SOLDER_BASIS and "stand-in" in strength.SOLDER_BASIS
    assert "solder" in _sheet(case) and "solder" in _bought(case)["spring collar"].words
    assert "the clamps on the wire" not in _sheet(case)


# ---------------------------------------------------------------------------------------------- 6 to 9: the rest ---
def test_the_cooling_air_has_as_wide_a_way_out_as_in() -> None:
    p = packed("g1")
    ways_in = math.pi / 4.0 * (0.050**2 - 0.040**2)
    round_holes = [w for w in p.ply("FW-1a").outline.inner_wires()
                   if w.bounding_box().center().Y > 0.020 and w.bounding_box().size.X > 0.010]
    assert len(round_holes) == 2
    assert sum(math.pi / 4.0 * w.bounding_box().size.X ** 2 for w in round_holes) >= ways_in
    camera = p.part("payload")
    inner = {side: solids_of("g1")[f"NS-{side}1c"].bounding_box() for side in "RL"}
    for wire in round_holes:
        box = wire.bounding_box()
        assert max(abs(box.min.X), abs(box.max.X)) <= min(abs(inner["R"].min.Y), abs(inner["L"].max.Y)) + 1e-6
        assert math.pi * box.size.X * (camera.x_min - 0.066) >= 0.9 * math.pi / 4.0 * box.size.X**2


def test_the_sheet_puts_the_motor_on_before_the_cowl() -> None:
    # nose lane (99159ddd, 3a3bf91b): the leg stands behind the firewall, out of the motor's way; the cowl comes off
    said = _sheet("g1")
    assert "Screw the motor on before the cowl goes on" in said
    assert "To change the motor: take the propeller and the spinner off, then the cowl" in said
    assert "leg stand behind the firewall, out of its way" in said


@pytest.mark.parametrize("case", CASES)
def test_the_sheet_says_how_much_crush_the_nose_needs(case: str) -> None:
    worst = max(c.ratio for c in packed(case).kit.nose.checks if c.case.startswith("running in"))
    said = re.search(r"counts on (\d+) mm of the (spinner|cowl) being crushed, which nobody has tested: under (\d+) mm",
                     _sheet(case))
    assert said is not None and said[1] == "30" and said[2] == ("spinner" if case == "g1" else "cowl")
    assert int(said[3]) == math.ceil(30.0 * worst)


@pytest.mark.parametrize("case", CASES)
def test_the_sheet_gives_every_size_that_the_leg_is_drawn_with(case: str) -> None:
    """Enough to make it from the sheet alone: what is cut and drilled where, and what keeps the wheel on its axle."""
    said = _sheet(case)
    for words in ("round an inside radius of", "16 mm wide, 19 to 23 mm above its foot", "a hole of 22 mm through the belly",
                  "NT-1a and NT-1b", "8 mm ahead of the wire's middle", "right through its right side",
                  "a 1 mm washer between the wheel and the bend", "a collar on its other side"):
        assert words in said, words
    assert "1 mm washer" in _bought(case)["nose wheel"].words and "1 collar" in _bought(case)["nose wheel"].words


# ------------------------------------------------------------------ round 3: rings, preload, camera, bushings ---
def _slack_m(case: str) -> float:
    """From the ring to the inside of the coil."""
    spring = _loads(case).spring
    return 0.5 * (spring.coil_m - spring.wire_m - spring.ring_m[0])


def _aside(case: str, up_m: float, coil_m: tuple[float, float], low_m: tuple[float, float]) -> dict[str, bd.Shape]:
    from src.tools.fabrication.nose_leg_parts import leg_solids
    loads = _loads(case)
    return leg_solids(loads.leg, loads.spring, loads.wire.wire_m, up_m, 0.0, coil_m, low_m)


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("up_m", [0.0, 0.0175, TRAVEL_M])
def test_a_ring_on_each_disc_keeps_the_coil_on_it(case: str, up_m: float) -> None:
    slack = _slack_m(case)
    for aside in ((slack, 0.0), (-slack, 0.0), (0.0, slack), (0.0, -slack)):
        held = _aside(case, up_m, tuple(0.99 * a for a in aside), (0.0, 0.0))
        for name in ("upper ring", "lower ring"):
            size = held[name].bounding_box().size
            assert (size.X, size.Z) == pytest.approx((_loads(case).spring.ring_m[0], 0.003))
            assert common_m3(held["spring"], held[name]) < 1e-13
            assert common_m3(held["pin"], held[name]) < 1e-13
        further = _aside(case, up_m, tuple(1.5 * a for a in aside), (0.0, 0.0))
        assert all(common_m3(further["spring"], further[name]) > 1e-10 for name in ("upper ring", "lower ring"))
        for seat, step in (("upper seat", 1e-5), ("lower seat", -1e-5)):
            pressed_m2 = common_m3(held["spring"].moved(bd.Location((0.0, 0.0, step))), held[seat]) / 1e-5
            assert pressed_m2 > 0.98 * math.pi * _loads(case).spring.coil_m * _loads(case).spring.wire_m


@pytest.mark.parametrize("case", CASES)
def test_the_spring_is_fitted_pressed_and_still_has_its_travel(case: str) -> None:
    """1 mm shorter than free with the leg out: a few newtons. Its energy over the travel is the falling nose's."""
    spring, loads = _loads(case).spring, _loads(case)
    fitted_m = _parts(case)["spring"].bounding_box().size.Z
    assert spring.free_m - fitted_m == pytest.approx(0.001)
    assert 3.0 < spring.rate_n_m * 0.001 < 8.0
    taken = 0.5 * spring.rate_n_m * ((TRAVEL_M + 0.001) ** 2 - 0.001**2)
    moving = (taken - loads.static_n * TRAVEL_M) * 2.0 / SINK_MS**2
    assert 0.9 < moving < 1.7 and spring.peak_n == pytest.approx(spring.rate_n_m * (TRAVEL_M + 0.001))
    assert spring.free_m - 0.001 - TRAVEL_M > (spring.turns + 1.5) * spring.wire_m  # not solid at the end
    assert "Press it 1 mm" in _sheet(case) and "not pressed" not in _sheet(case)


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("up_m", [0.0, 0.0175, TRAVEL_M])
def test_coil_and_disc_at_their_worst_stay_3_mm_off_the_camera(case: str, up_m: float) -> None:
    from src.tools.fabrication import nose_leg_strength as strength
    p, loads = packed(case), _loads(case)
    camera = _box(p.part("payload"))
    # cowl, firewall (three 3 mm sheets since 251c69ce; Task 17a re-pin: was two), leg's bay
    assert p.part("payload").x_min == pytest.approx(0.060 + 0.009 + 0.060)
    shift = strength.seat_shift_m(loads.leg, loads.spring, loads.wire.wire_m, up_m, 0.25)
    held = _aside(case, up_m, (shift + _slack_m(case), 0.0), (shift, 0.0))
    for name in ("spring", "lower seat", "collar", "upper seat"):
        assert held[name].distance_to(camera) >= 0.003, name


@pytest.mark.parametrize("case", CASES)
def test_how_far_the_lower_disc_moves_by_hand(case: str) -> None:
    """The wire as a beam on its two bushings with the drag on its lower end: it leaves the upper one at M span / 6 E I
    and runs straight up to the collar, which carries the lower disc; larger by the push along it; and the play."""
    from src.tools.fabrication import nose_leg_strength as strength
    loads = _loads(case)
    leg, spring, d = loads.leg, loads.spring, loads.wire.wire_m
    span = leg.bearings_z_m[1] - leg.bearings_z_m[0]
    end = leg.bearings_z_m[0] - leg.axle_z_m - TRAVEL_M
    over = leg.foot_m + 0.030 + 0.006 - leg.bearings_z_m[1] + TRAVEL_M
    drag, push = 0.25 * loads.wheel[2].up_n, loads.wheel[2].up_n
    stiff = 203e9 * math.pi * d**4 / 64.0
    bent = drag * end * span * over / (6.0 * stiff)
    bent /= 1.0 - push / (math.pi**2 * stiff / (4.0 * end**2))
    play = 0.0001 * (1.0 + 2.0 * over / span) + 0.0001
    found = strength.seat_shift_m(leg, spring, d, TRAVEL_M, 0.25)
    assert found == pytest.approx(bent + play, rel=0.02) and 0.0003 < found < 0.0015


def test_a_camera_too_near_the_coil_is_named() -> None:
    p = packed("g1")
    layout = components.with_bom_propeller(p.layout, p.bom)
    gap = p.part("payload").x_min - (p.leg.x_m + 0.5 * _loads("g1").spring.seat_m)  # Task 13f: 8 mm on g1
    by = gap - 0.002  # the camera 2 mm from the seats
    near = [dataclasses.replace(c, center_m=(c.center_m[0] - by, *c.center_m[1:])) if c.name == "payload" else c
            for c in p.result.components]
    kit = nose_checks.with_nose(p.kit, p.sizing, layout, near, S)
    assert "within 3 mm of the camera" in kit.nose.fault


@pytest.mark.parametrize("case, code, outside_mm, long_mm", [
    ("g1", "GFM-0507-05", 7, 5)])
def test_the_wire_runs_in_two_bushings(case: str, code: str, outside_mm: int, long_mm: int) -> None:
    from src.tools.fabrication import nose_leg_strength as strength
    parts, item, wire_m = _parts(case), _bought(case)["nose leg bushings"], _loads(case).wire.wire_m
    assert code in item.words and "2 " in item.words and "iglidur G" in item.words and code in _sheet(case)
    for name in ("lower bushing", "upper bushing"):
        size = parts[name].bounding_box().size
        assert size.Z == pytest.approx(long_mm / 1e3)
        for other in ("block", "wire", "collar", "arm", "pin", "upper seat"):
            for up_m in (0.0, TRAVEL_M):
                moved = _parts(case, up_m)
                assert common_m3(moved[name], moved[other]) < 1e-12, (name, other)
    leg = _loads(case).leg
    middles = [parts[name].bounding_box().center().Z for name in ("lower bushing", "upper bushing")]
    assert middles == pytest.approx(leg.bearings_z_m, abs=0.001)
    # The wire touches the block nowhere else.
    assert parts["wire"].distance_to(parts["block"]) >= 0.0004
    assert "0.08 to 0.15" in strength.FRICTION_BASIS and "igus" in strength.FRICTION_BASIS
    slap = _loads(case).wheel[2]
    level, arm = slap.along_n, leg.bearings_z_m[0] - leg.axle_z_m
    pressed = 1.5 * level * (arm / leg.bearing_m + 1.0) / (wire_m * long_mm / 1e3) / 60e6
    assert _check(case, "the bushings of the nose leg pressed") == pytest.approx(pressed, rel=0.02)
    assert f"{outside_mm} mm" in _sheet(case)


@pytest.mark.parametrize("case", CASES)
def test_the_leg_is_checked_with_the_bushings_highest_friction(case: str) -> None:
    from src.tools.fabrication import nose_leg_strength as strength
    loads = _loads(case)
    risen, locks = strength.friction_rise(loads.leg, 0.25)
    assert strength.FRICTION == 0.15 and 1.0 < risen < 1.35 and locks > 2.0 * 0.15
    assert loads.wheel[2].up_n == pytest.approx(loads.spring.peak_n * risen)
    assert max(c.ratio for c in packed(case).kit.nose.checks) <= 1.0


@pytest.mark.parametrize("case", CASES)
def test_the_sheet_says_what_the_builder_must_not_do(case: str) -> None:
    said, spring = _sheet(case), _bought(case)["nose leg spring"].words
    assert "ends closed and ground flat" in spring
    for words in ("cold, in a bender, never heated", "no silver brazing", "keep the heat off the nylon",
                  "How the spring is changed in the finished pod is not worked out", "13.5 mm past the wheel's middle",
                  "Z-bend into the arm's outer hole", "grease it lightly", "rings"):
        assert words in said, words
    bought = _bought(case)
    assert "2 rings" in bought["spring rings"].words and "NR-1 and NR-2" in bought["spring rings"].words
    assert "straight across to the servo" in bought["nose steering"].words  # task 17d: no hole in the firewall


# ------------------------------------------------------------------------------------------------ a 7 mm wire ---
THICK = 0.007
# Task 13g fix round 1: no remaining design needs the 7 mm wire (g1 takes 5 mm; g1_vtail took 6), so these tests stand
# it on g1's leg made LONGER_LEG_M longer, which has room for its crank (probed 2026-12-27: 4 mm is enough, g1's own
# leg has 24 mm where the crank needs more), and on g1's own leg, which refuses it in words.
LONGER_LEG_M = 0.006


def _longer_leg(leg: Any) -> Any:
    return dataclasses.replace(leg, ground_z_m=leg.ground_z_m - LONGER_LEG_M)


def _around_g1() -> Any:
    from src.tools.fabrication.nose_checks import _around
    p = packed("g1")
    return _around(p.kit, components.with_bom_propeller(p.layout, p.bom), p.result.components, S)


def test_a_seven_millimetre_wire_on_a_leg_too_short_for_its_crank_is_refused_in_words() -> None:
    from src.tools.fabrication import nose_leg_parts as drawn
    loads = _loads("g1")
    faults = drawn.leg_faults(loads.leg, loads.spring, THICK, 0.25, _around_g1())
    assert faults == ["the nose wheel's leg has no room for a crank in 7 mm wire (24 mm are there)"]


def test_a_seven_millimetre_wire_s_leg_fits_as_drawn() -> None:
    """Crank, seats, rings, collar, bushings and pin, all the way in and out and steered to both sides. The flange of the
    maker's bushing is 15 mm wide and reaches 0.5 mm into the steering pin's way: it is cut off flush with the slot."""
    from src.tools.fabrication import nose_leg_parts as drawn
    from src.tools.fabrication import nose_leg_strength as strength
    loads = _loads("g1")
    leg = _longer_leg(loads.leg)
    assert drawn.leg_faults(leg, loads.spring, THICK, 0.25, _around_g1()) == []
    parts = drawn.leg_solids(leg, loads.spring, THICK)
    size = parts["upper bushing"].bounding_box().size
    assert size.Z == pytest.approx(0.006) and size.Y == pytest.approx(0.015)
    assert parts["lower bushing"].distance_to(parts["pin"]) >= 0.0005
    assert strength.bushing_ratio(leg, THICK, 60.0, S) < 1.0


def test_the_sheet_and_the_list_name_the_thick_wire_s_bushing_and_its_cut() -> None:
    from src.tools.fabrication import nose_extras, nose_leg_words
    from src.tools.fabrication import nose_leg_parts as drawn
    from src.tools.fabrication import nose_leg_strength as strength
    loads = _loads("g1")
    leg = _longer_leg(loads.leg)
    said = nose_leg_words.leg_words(leg, loads.spring, THICK, 0.25)
    assert "GFM-0709-06" in said and "9 mm" in said and "15 mm" in said and "flanges off flush" in said
    # review-17d C1: the notch at 5.75 mm cuts the 12 mm flanges of the 5 and 6 mm wires' bushings too
    assert ("flanges off flush" in _sheet("g1")) is drawn.is_flange_cut(loads.wire.wire_m)
    assert drawn.is_flange_cut(0.005) and drawn.is_flange_cut(0.006)
    thick, thin = ({item.label: item for item in nose_extras._leg_parts(leg, loads.spring, d)}
                   for d in (THICK, 0.006))
    more_g = 1e3 * (sum(i.mass_kg for i in thick.values()) - sum(i.mass_kg for i in thin.values()))
    long_m = float(re.search(r"(\d+) mm with its crank", thick["nose wheel"].words)[1]) / 1e3
    # the extra steel of a 7 mm wire over a 6 mm one by hand: the code's steel, the drawn wire's own length
    drawn_m = float(drawn.leg_solids(leg, loads.spring, THICK)["wire"].volume) / (0.25 * math.pi * THICK**2)
    wire = strength.STEEL_KG_M3 * 0.25 * math.pi * (0.007**2 - 0.006**2) * drawn_m * 1e3
    assert "hub that takes a 7 mm axle" in thick["nose wheel"].words and "drill" in thick["nose wheel"].words
    assert "bush" in thick["nose wheel"].words
    # Task 13a review: the wheel and all of its wire are the kit's (the gear's share keeps the two main legs)
    whole = math.pi / 4.0 * 0.007**2 * strength.STEEL_KG_M3 * long_m * 1e3
    assert thin["nose wheel"].mass_kg > nose_extras.NOSE_WHEEL_KG
    assert 1e3 * thick["nose wheel"].mass_kg == pytest.approx(1e3 * nose_extras.NOSE_WHEEL_KG + whole, rel=0.02)
    assert "GFM-0709-06" in thick["nose leg bushings"].words and drawn_m == pytest.approx(long_m, abs=0.001)
    extra_g = 1e3 * (thick["nose wheel"].mass_kg - thin["nose wheel"].mass_kg)
    assert extra_g == pytest.approx(wire, rel=0.03) and more_g > wire - 1.0


def test_the_blocks_screws_into_the_firewall_have_a_place_under_the_pocket_in_whole_nylon(monkeypatch):
    """review-17d M9: the block's two M3 screws had no stated place, and the rod's pocket now takes the block's
    material 17.5 to 24.5 mm above its foot. They stand 8.5 mm above its foot, 8.5 mm either side of its middle, 12 mm
    into it: wholly in nylon, clear of the pin's notch, the pocket and the bushings; the sheet says so, and a screw put
    in the pocket's height is named."""
    from src.tools.fabrication import nose_leg_parts as drawn
    loads = _loads("g1")
    assert drawn.leg_faults(loads.leg, loads.spring, loads.wire.wire_m, 0.25, []) == []
    sheet = _sheet("g1")
    assert ("with two M3 screws and 12 mm washers on the firewall's front, 8.5 mm above its foot and 8.5 mm either "
            "side of its middle, 12 mm into it, under the arm's pocket") in sheet
    monkeypatch.setattr(drawn, "LEG_SCREW_Z_M", 0.021)  # at the pocket's height,
    monkeypatch.setattr(drawn, "LEG_SCREW_INTO_M", 0.016)  # and past the 13.5 mm the pocket starts behind the front
    said = drawn.leg_faults(loads.leg, loads.spring, loads.wire.wire_m, 0.25, [])
    assert any("screw" in s and "block" in s for s in said), said
