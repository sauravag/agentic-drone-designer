"""What holds the battery, the avionics and a camera in a flat-sided pod (pod and boom plan, Task 11a): the trays on
their formers, the rails, the end strips and the strap, measured on the kit as cut and checked by hand."""

import dataclasses
import math
import random
import re
from typing import Any, Final

import build123d as bd
import pytest

pytest.importorskip("build123d")
from src.tools.aero_cad.placed import PlacedComponent  # noqa: E402
from src.tools.as_built.ledger import sizing_key  # noqa: E402
from src.tools.fabrication import kit_gate, slider_mounts  # noqa: E402
from src.tools.fabrication.flat_wing_box import choose_box, with_box_report  # noqa: E402
from src.tools.fabrication.fuselage_parts import under_trays  # noqa: E402
from src.tools.fabrication.kit import Kit, KitPart, part_solid  # noqa: E402
from src.tools.fabrication.kit_export import export_kit  # noqa: E402
from src.tools.fabrication.kit_mass import kit_mass_entries  # noqa: E402
from src.tools.fabrication.rib_outline import rect_face  # noqa: E402
from src.tools.fabrication.slider_mounts import (Tray, _Case, _reactions, _reactions_on_stiff,  # noqa: E402
                                                 leg_pull_n, with_mounts)
from src.tools.fabrication.tubes import plate_loads  # noqa: E402
from tests.pod_fixtures import FLAT_CASES, FlatKit, S, common_m3, flat_kit, solids  # noqa: E402

CASES: Final[tuple[str, ...]] = tuple(FLAT_CASES)
SEED: Final[int] = 11
RANDOM_CASES: Final[int] = 300
G: Final[float] = 9.80665
CLASH_M3: Final[float] = 1e-10
BATTERY_KG: Final[float] = 0.5  # the fixtures'


def _checks(kit: Kit) -> dict[str, Any]:
    return {c.name: c for c in kit.mounts.checks}


def _parts(kit: Kit) -> dict[str, KitPart]:
    return {p.label: p for p in kit.parts}


def _battery(built: FlatKit) -> PlacedComponent:
    return next(c for c in built.components if c.name == "battery")


def _again(built: FlatKit, components: tuple[PlacedComponent, ...]) -> Kit:
    """The kit's mounts once more, for other contents on the same trays and formers."""
    own = ("TR-", "P-")
    plain = {p.label: p for p in built.kit.parts}
    battery = _battery(built)
    tray = plain["P-battery"].outline.bounding_box()
    whole = dataclasses.replace(plain["P-battery"], outline=rect_face(tray.min.X, tray.min.Y, tray.max.X, tray.max.Y))
    parts = tuple(p for p in built.kit.parts
                  if not p.label.startswith(own) and not re.fullmatch(r"F-\d+L[23]", p.label))
    parts += (whole, plain["P-avionics_bay"])
    assert battery is not None
    bare = dataclasses.replace(built.kit, parts=parts, straps=(), mounts=None, notes=())
    return with_mounts(bare, built.sizing, built.layout, components, S)


# ------------------------------------------------------------------------------------------ the parts as cut ---
@pytest.mark.parametrize("case", CASES)
def test_the_trays_stand_on_two_formers_at_least(case: str) -> None:
    """The formers' openings end right under the tray: they touch along its whole width, and share no volume."""
    built = flat_kit(case, None, True)
    wood = solids(built, ("F-", "P-"))
    for name in ("P-battery", "P-avionics_bay"):
        tray = wood[name]
        box = tray.bounding_box()
        lower = [s for label, s in wood.items() if label.startswith("F-") and s.bounding_box().max.Z <= box.min.Z + 0.05
                 and s.bounding_box().min.X < box.max.X and s.bounding_box().max.X > box.min.X
                 and s.bounding_box().min.Z < box.min.Z - 0.002]
        touching = [s for s in lower if common_m3(s, tray.moved(bd.Location((0.0, 0.0, -1e-4)))) > 0.9e-4 * 0.003
                    * box.size.Y * 0.95]
        assert len(touching) >= 2, (name, len(lower))
        assert all(common_m3(s, tray) <= CLASH_M3 for s in lower)


@pytest.mark.parametrize("case", CASES)
def test_the_battery_is_stopped_on_every_side_and_strapped(case: str) -> None:
    """Rails on edge 2 mm beside it, strips 0.5 mm off its ends, and two slots 2 mm wide, right beside it, in which the
    strap runs; all inside the 5 mm that every former, plate and the crutch keep clear round the battery."""
    built = flat_kit(case, None, True)
    battery, parts, (strap,) = _battery(built), _parts(built.kit), built.kit.straps
    (cx, _, cz), (lx, ly, lz) = battery.center_m, battery.size_m
    top = cz - lz / 2
    for label, side in (("TR-batteryR", 1), ("TR-batteryL", -1)):
        box = part_solid(parts[label], S).bounding_box()
        assert sorted((side * box.min.Y, side * box.max.Y)) == pytest.approx([ly / 2 + 0.002, ly / 2 + 0.005])
        assert box.min.Z == pytest.approx(top) and box.size.X == pytest.approx(lx + 0.010)
    front, back = (part_solid(parts[f"TR-battery{end}"], S).bounding_box() for end in "FB")
    assert (cx - lx / 2 - front.max.X, back.min.X - cx - lx / 2) == pytest.approx((0.0005, 0.0005))
    straight = [w for w in parts["P-battery"].outline.inner_wires()  # the lightening holes are round at their ends
                if all(e.geom_type == bd.GeomType.LINE for e in w.edges())]
    slots = sorted((w.bounding_box() for w in straight), key=lambda b: b.min.Y)
    assert [(b.min.Y, b.max.Y) for b in slots] == [pytest.approx((-ly / 2 - 0.002, -ly / 2), abs=1e-7),
                                                   pytest.approx((ly / 2, ly / 2 + 0.002), abs=1e-7)]
    assert all(b.size.X == pytest.approx(0.021) and (b.min.X + b.max.X) / 2 + cx == pytest.approx(strap.foot_m[0])
               for b in slots)
    assert strap.length_m >= 2 * (ly + lz + 0.003) + 0.075


@pytest.mark.parametrize("case", CASES)
def test_the_strap_meets_nothing(case: str) -> None:
    """Under the tray it is 1.65 mm thick: it misses every former, and the panel behind a foam aircraft's belly, which
    comes within 0.75 mm of the trays."""
    built = flat_kit(case, None, True)
    battery, (strap,) = _battery(built), built.kit.straps
    around = slider_mounts._strap_boxes(battery, strap.foot_m[0] - battery.center_m[0], 0.003)
    everything = {k: v for k, v in solids(built).items() if k != "P-battery"}
    assert [label for label, solid in everything.items() for body in around if common_m3(body, solid) > CLASH_M3] == []
    formers = [p.location.position.X for p in built.kit.parts if p.label.startswith("F-") and "L" in p.label]
    assert all(x + 0.003 <= strap.foot_m[0] - 0.010 or x >= strap.foot_m[0] + 0.010 for x in formers)


def test_the_strap_moves_off_a_former_under_the_batterys_middle() -> None:
    """The battery with its middle right over a former: the strap goes as near as its own half width, the former and
    room for two more sheets on it let it, and no further than the next millimetre."""
    built = flat_kit("g1", None, True)
    battery, tray = _battery(built), _parts(built.kit)["P-battery"]
    under = next(p.location.position.X for p in built.kit.parts if p.label.startswith("F-") and "L" in p.label
                 and battery.x_min + 0.03 < p.location.position.X < battery.x_max - 0.03)
    moved = battery.at_x(under + 0.0015)
    by = bd.Location((moved.center_m[0] - battery.center_m[0], 0.0, 0.0))
    tray = dataclasses.replace(tray, location=by * tray.location)
    bare = dataclasses.replace(built.kit, parts=tuple(p for p in built.kit.parts
                                                      if not p.label.startswith(("P-", "TR-"))))
    place = slider_mounts._strap_place(moved, tray, bare, S)
    assert place is not None and 0.0175 <= abs(place) <= 0.0185 + 1e-9


def test_a_tray_gets_a_second_former_where_one_can_stand() -> None:
    """A tray from 100 to 250 mm with one former at 200: the second goes as far from it as it can, 20 mm off the others.
    With no room it keeps the one."""
    battery = PlacedComponent("battery", "box", 0.5, (0.140, 0.07, 0.08), (0.175, 0.0, 0.0))
    nothing = PlacedComponent("hatch_column_1", "box", 0.0, (0.140, 0.07, 0.08), (0.375, 0.0, 0.0), is_internal=False)

    def is_free(x: float) -> bool:
        return all(abs(x - other) >= 0.020 for other in (0.090, 0.200))
    (added,) = under_trays((battery, nothing), (0.200,), is_free, 0.003)
    assert added == pytest.approx(0.110, abs=1.1e-3)
    assert under_trays((battery,), (0.200,), lambda _x: False, 0.003) == []
    assert under_trays((battery,), (0.120, 0.200), is_free, 0.003) == []
    assert len(under_trays((battery,), (), lambda _x: True, 0.003)) == 2


# ----------------------------------------------------------------------------------------------- by hand ---
def test_what_the_strap_holds_by_hand() -> None:
    """A battery of 100 N at the limit load, 200 x 80 x 60 mm. In the middle: 50 N a leg upwards; tipping forward 100 x
    30 / 100 / 2 = 15; tipping sideways 100 x 30 / 80 = 37.5. With the strap 20 mm off the middle: 100 x 100 / 80 / 2 =
    62.5. A battery as high as it is wide gets as much sideways as upwards."""
    battery = PlacedComponent("battery", "box", 1.0, (0.200, 0.080, 0.060), (0.3, 0.0, 0.0))
    assert leg_pull_n(battery, 0.0, 100.0) == pytest.approx(50.0)
    assert leg_pull_n(battery, -0.020, 100.0) == pytest.approx(62.5)
    tall = dataclasses.replace(battery, size_m=(0.200, 0.080, 0.100))
    assert leg_pull_n(tall, 0.0, 100.0) == pytest.approx(62.5)


def test_a_wider_strap_of_the_same_stock_when_the_narrow_one_does_not_hold() -> None:
    """Task 13p: g1's 6S3P pack (1.38 kg) pulled the 20 mm strap's closure to 1.05 of its limit. The stock comes 20 and
    25 mm wide with one closure shear (STRAP_BASIS); a strap is the narrowest of them that holds, and its closure, its
    tearing and the tray's slots each carry the pull over its own width."""
    from src.tools.fabrication.rib_outline import rect_face
    assert slider_mounts.STRAP_WIDTHS_M == (0.020, 0.025) and "25 mm" in slider_mounts.STRAP_BASIS
    item = PlacedComponent("battery", "box", 1.38, (0.131, 0.067, 0.070), (0.45, 0.0, 0.0))
    plate = rect_face(-0.07, -0.0365, 0.07, 0.0365)
    tray = Tray("P-battery", item, plate, 0.003, ((-0.05, 1e-4), (0.05, 1e-4)))
    ends = [KitPart("TR-batteryF", "tray", rect_face(-0.07, -0.0355, -0.066, 0.0355), bd.Location())]
    rows = [{c.name: c.ratio for c in slider_mounts._strap_checks(item, tray, ends, 0.0, 50.0, S, width)}
            for width in slider_mounts.STRAP_WIDTHS_M]
    for name in ("strap BS-1 where it closes, worn", "strap BS-1 torn", "slots of P-battery crushed by the strap"):
        assert rows[1][name] == pytest.approx(rows[0][name] * 0.020 / 0.025, rel=1e-12)
    assert slider_mounts._held_by(rows[0] | {"strap BS-1 where it closes, worn": 1.05}) is False
    assert slider_mounts._held_by(rows[1]) is True


@pytest.mark.parametrize("case", CASES)
def test_the_straps_figures_on_the_kit(case: str) -> None:
    """1.5 x the pull over 20 x 75 mm of closure at half of 70 kPa, which is what the source leaves after 100 closures,
    and over 20 mm of strap at 12 N a millimetre."""
    built = flat_kit(case, None, True)
    battery, (strap,), found = _battery(built), built.kit.straps, _checks(built.kit)
    pull = leg_pull_n(battery, strap.foot_m[0] - battery.center_m[0], BATTERY_KG * 4 * G)
    assert found["strap BS-1 where it closes, worn"].load_n == pytest.approx(pull)
    assert found["strap BS-1 where it closes, worn"].ratio == pytest.approx(1.5 * pull / (0.020 * 0.075) / 35e3)
    assert found["strap BS-1 torn"].ratio == pytest.approx(1.5 * pull / 0.020 / 12e3)
    assert found["strap BS-1 where it closes, worn"].ratio < 1.0


def test_a_stiff_tray_shares_its_load_between_its_formers() -> None:
    """100 N in the middle of two: half each. Right over one: all of it. Beyond it by their distance: twice there, and
    the other is pulled the other way."""
    seats = ((0.0, 1e-4), (0.1, 1e-4))
    assert _reactions(seats, [(0.05, 100.0)]) == pytest.approx([50.0, 50.0])
    assert _reactions(seats, [(0.1, 100.0)]) == pytest.approx([0.0, 100.0])
    assert _reactions(seats, [(0.2, 100.0)]) == pytest.approx([-100.0, 200.0])
    rng = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        at = sorted(rng.uniform(-0.1, 0.1) for _ in range(rng.randint(2, 5)))
        if min(b - a for a, b in zip(at, at[1:])) < 0.005:
            continue
        pushes = [(rng.uniform(-0.1, 0.1), rng.uniform(-50.0, 50.0)) for _ in range(4)]
        held = _reactions([(x, 1e-4) for x in at], pushes)
        assert sum(held) == pytest.approx(sum(n for _, n in pushes), abs=1e-6)
        assert sum(n * x for n, x in zip(held, at)) == pytest.approx(sum(n * x for x, n in pushes), abs=1e-6)


def test_a_bending_tray_on_seats_that_do_not_give_way() -> None:
    """The textbook's beam on three supports: 100 N in the middle of the first of two equal spans gives 13/32, 22/32 and
    -3/32 of it. On two seats both models agree. With random loads the force and the moment balance."""
    seats = ((0.0, 1e-4), (0.1, 1e-4), (0.2, 1e-4))
    assert _reactions_on_stiff(seats, [(0.05, 100.0)]) == pytest.approx([40.625, 68.75, -9.375])
    assert _reactions_on_stiff(seats[:2], [(0.03, 100.0)]) == pytest.approx(_reactions(seats[:2], [(0.03, 100.0)]))
    rng = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        at = [0.02 * k + rng.uniform(0.0, 0.01) for k in range(rng.randint(2, 6))]
        pushes = [(rng.uniform(-0.05, 0.15), rng.uniform(-50.0, 50.0)) for _ in range(4)]
        held = _reactions_on_stiff([(x, 1e-4) for x in at], pushes)
        assert sum(held) == pytest.approx(sum(n for _, n in pushes), abs=1e-6)
        assert sum(n * x for n, x in zip(held, at)) == pytest.approx(sum(n * x for x, n in pushes), abs=1e-6)


def test_the_worse_of_the_two_models_counts() -> None:
    """100 N down in the middle of the first of two spans: 68.75 N on the middle seat of a bending tray, 58.3 on the
    first of a stiff one. And 100 N right over the middle one of three close ones: all of it, not a third."""
    item = PlacedComponent("battery", "box", 1.0, (0.200, 0.080, 0.080), (0.3, 0.0, 0.0))
    tray = Tray("P-x", item, rect_face(-0.12, -0.043, 0.12, 0.043), 0.003, ((-0.1, 1e-4), (0.0, 1e-4), (0.1, 1e-4)))

    def crushed(at_m: float) -> float:
        cases = [_Case(((at_m, -100.0),), 0.0, "down", 100.0)]
        found = {c.name: c.ratio for c in slider_mounts._tray_checks(tray, cases, 1.0, S)}
        return found["P-x crushed on the formers"] * slider_mounts.BIRCH_FLAT_CRUSH_PA * 1e-4 / 1.5
    assert crushed(-0.05) == pytest.approx(68.75)
    assert crushed(0.0) == pytest.approx(100.0)
    assert crushed(-0.12) == pytest.approx(max(-min(_reactions(tray.seats, [(-0.12, -100.0)])),
                                               -min(_reactions_on_stiff(tray.seats, [(-0.12, -100.0)]))))


def test_a_battery_that_tips_pulls_the_tray_by_a_lever() -> None:
    """100 N forward or back at 40 mm over the tray, 200 mm long: 4 N m. The strap in the middle pulls up 40 N against
    40 N on the end; avionics without a strap hold with their other end, 20 N."""
    battery = PlacedComponent("battery", "box", 1.0, (0.200, 0.080, 0.080), (0.3, 0.0, 0.0))
    assert slider_mounts._tipping(battery, 0.0, 100.0) == [[(0.0, pytest.approx(40.0)), (-0.1, pytest.approx(-40.0))],
                                                           [(0.0, pytest.approx(40.0)), (0.1, pytest.approx(-40.0))]]
    assert slider_mounts._tipping(battery, None, 100.0)[0] == [(0.1, pytest.approx(20.0)), (-0.1, pytest.approx(-20.0))]


def test_a_sideways_push_turns_the_tray_on_its_seats() -> None:
    """100 N at 40 mm over two seats of 86 x 3 mm: 0.194 MPa along the glue, and 6 x 4 N m over 516 mm2 x 86 mm = 0.541
    across it; together 0.575 of 3.2 MPa, times 1.5."""
    item = PlacedComponent("avionics_bay", "box", 1.0, (0.100, 0.076, 0.080), (0.3, 0.0, 0.0))
    tray = Tray("P-x", item, rect_face(-0.055, -0.043, 0.055, 0.043), 0.003, ((-0.05, 258e-6), (0.05, 258e-6)))
    found = {c.name: c for c in slider_mounts._tray_checks(tray, [], 100.0, S)}
    assert found["glue of P-x on the formers"].ratio == pytest.approx(1.5 * math.hypot(0.1938, 0.5408) / 3.20, rel=1e-3)


def test_rails_stiffen_a_tray_by_hand() -> None:
    """86 x 3 mm with two rails of 3 x 10 mm on it: 258 mm2 at 1.5 and 60 mm2 at 8 mm, middle at 2.726 mm; second moment
    193.5 + 500 + 258 x 1.226^2 + 60 x 5.274^2 = 2750 mm4; 10.27 mm to the rails' top. Alone 193.5 mm4 and 1.5 mm."""
    item = PlacedComponent("battery", "box", 0.5, (0.170, 0.076, 0.08), (0.3, 0.0, 0.0))
    plain = Tray("P-battery", item, rect_face(-0.09, -0.043, 0.09, 0.043), 0.003, ((-0.05, 1e-4), (0.05, 1e-4)))
    railed = dataclasses.replace(plain, rail_m=0.010).beam_at(0.0)
    assert railed.second_m4 == pytest.approx(2750e-12, rel=1e-3)
    assert railed.furthest_m == pytest.approx(0.010274, rel=1e-3)
    assert railed.first_m3 == pytest.approx(60e-6 * 0.005274, rel=1e-3)
    alone = plain.beam_at(0.0)
    assert (alone.second_m4, alone.furthest_m) == (pytest.approx(193.5e-12), pytest.approx(0.0015))
    # 100 N in the middle of 100 mm: 50 N x 50 mm = 2.5 N m
    bent, sheared, _ = slider_mounts._bent(plain, [(0.0, 100.0)], [50.0, 50.0])
    assert bent == pytest.approx(2.5 * 0.0015 / 193.5e-12, rel=0.02)
    assert sheared == pytest.approx(1.5 * 50.0 / 258e-6, rel=1e-6)


# ------------------------------------------------------------------------------------------------ the verdict ---
@pytest.mark.parametrize("case", CASES)
def test_every_direction_passes_on_the_four_kits_and_the_sheet_says_what_does_not_count(case: str) -> None:
    """All but the strips under the foam aircraft's trays in a belly landing (`test_tray_floor`)."""
    kit = flat_kit(case, None, True).kit
    is_foam = case == "g1_epp_hand"
    assert (kit.mounts.fault is None) != is_foam, kit.mounts.fault
    assert [c.name for c in kit.mounts.checks if c.ratio > 1.0 and not c.name.startswith("floor of ")] == []
    names = set(_checks(kit))
    for what in ("glue of P-battery on the formers", "P-battery bent along the pod", "P-battery sheared",
                 "P-battery crushed on the formers", "glue of the rails on P-battery",
                 "slots of P-battery crushed by the strap", "glue of the strips at the ends of P-battery",
                 "glue of a rail on P-battery, pushed sideways", "glue of P-avionics_bay on the formers",
                 "P-avionics_bay bent along the pod"):
        assert what in names, what
    note = next(n for n in kit.notes if n.startswith("Battery and avionics"))
    assert "Checked at 4 g in every direction, upside down too" in note and ("Every check passes" in note) != is_foam
    assert "It loses half its grip in 100 openings and is checked at that: fit a new one after 100" in note
    assert "Not checked: what holds each avionics box on its tray" in note


def test_only_a_foam_aircraft_is_checked_for_a_belly_landing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its battery pushes down with the stand-in of 59 g, not the runners' 23; one constant holds it."""
    foam, wood = flat_kit("g1_epp_hand", None, True), flat_kit("g1", None, True)
    landing = [c for c in foam.kit.mounts.checks if c.case == "a belly landing"]
    assert landing and not [c for c in wood.kit.mounts.checks if c.case == "a belly landing"]
    crushed = _checks(foam.kit)["P-battery crushed on the formers"]
    assert crushed.load_n == pytest.approx(BATTERY_KG * 59.0 * G)
    note = next(n for n in foam.kit.notes if n.startswith("Battery and avionics"))
    assert "59 g down in a belly landing (a provisional figure)" in note
    monkeypatch.setattr(slider_mounts, "LANDING_G", 30.0)
    again = _checks(_again(foam, foam.components))["P-battery crushed on the formers"]
    assert again.load_n == pytest.approx(BATTERY_KG * 30.0 * G)


def test_a_camera_outside_is_named_as_not_checked_with_what_it_pulls() -> None:
    """The kit has no part for its mount. On the foam aircraft it also gets the landing's 85 g."""
    for case, landing in (("g1", False), ("g1_epp_hand", True)):
        built = flat_kit(case, None, True)
        camera = PlacedComponent("payload", "box", 0.640, (0.085, 0.085, 0.129), (0.07, 0.0, 0.0), is_internal=False)
        note = _again(built, (*built.components, camera)).notes[0]
        assert "the camera's mount, for which the kit has no part: it has to hold 640 g, which is 25 N in every" in note
        assert (f"{0.640 * 85 * G:.0f} N down in a belly landing" in note) is landing


def test_a_battery_too_heavy_for_what_holds_it_makes_the_kit_not_ready() -> None:
    built = flat_kit("g1", None, True)
    heavy = tuple(dataclasses.replace(c, mass_kg=6.0) if c.name == "battery" else c for c in built.components)
    kit = _again(built, heavy)
    assert "what holds the battery and the avionics is too weak: " in kit.mounts.fault
    assert "strap BS-1 where it closes, worn" in kit.mounts.fault
    loads = plate_loads(built.sizing, S)
    chosen = choose_box(built.sizing, built.layout, built.kit.spar, (), S, loads)
    told = with_box_report(kit, built.layout, chosen, heavy, loads, S)
    assert kit.mounts.fault in told.side_plates.fault and kit.mounts.fault in told.side_plates.mount_fault
    refusal = kit_gate.not_ready(told)
    assert refusal is not None and refusal.grows is None  # no other pod holds it better


def test_a_heavier_load_gets_higher_rails() -> None:
    built, high = flat_kit("g1", None, True), []
    for kg in (0.5, 4.0, 9.0):
        kit = _again(built, tuple(dataclasses.replace(c, mass_kg=kg) if c.name == "battery" else c
                                  for c in built.components))
        high += [_parts(kit)["TR-batteryR"].outline.bounding_box().size.Y]
    assert high == sorted(high) and high[-1] > high[0] >= 0.006 - 1e-9


def test_a_tray_on_one_former_is_refused_in_words() -> None:
    built = flat_kit("g1", None, True)
    battery = _battery(built)
    under = sorted((p for p in built.kit.parts if p.label.startswith("F-") and "L" in p.label
                    and battery.x_min - 0.005 <= p.location.position.X <= battery.x_max + 0.002),
                   key=lambda p: p.location.position.X)
    gone = {p.label for p in under[1:]}
    fewer = FlatKit(built.sizing, built.layout, built.components,
                    dataclasses.replace(built.kit, parts=tuple(p for p in built.kit.parts if p.label not in gone)))
    fault = _again(fewer, built.components).mounts.fault
    assert "P-battery stands on one former only, so nothing keeps it level" in fault


def test_a_round_pod_and_an_empty_one_get_none_of_it(g1_kit: Any) -> None:
    assert g1_kit.mounts is None and g1_kit.straps == ()
    assert not [p.label for p in g1_kit.parts if p.label.startswith("TR-")]
    assert flat_kit("g1").kit.mounts is None and flat_kit("g1").kit.straps == ()


# ------------------------------------------------------------------------------------------- the books, the sheet ---
def test_strap_and_rails_are_booked_and_bought(tmp_path: Any) -> None:
    built = flat_kit("g1", None, True)
    booked = {e.item.name: (sizing_key(e.kind, e.family_or_role, e.item.name), e.item.mass_kg)
              for e in kit_mass_entries(built.kit, S)}
    assert {booked[label][0] for label in ("BS-1", "TR-batteryR", "TR-batteryF", "P-battery")} == {"fuselage"}
    (strap,) = built.kit.straps
    assert booked["BS-1"][1] == pytest.approx(0.020 * strap.length_m * 0.55) and 0.001 < booked["BS-1"][1] < 0.005
    export_kit(built.kit, S, tmp_path)
    text = next(tmp_path.rglob("build_sheet.md")).read_text(encoding="utf-8")
    assert f"1 self-gripping strap 20 × {strap.length_m * 1e3:.0f} mm for BS-1" in text.split("## Hardware")[1]
    assert "a spare for every 100 openings" in text.split("## Hardware")[1]
    order = next(n for n in built.kit.notes if n.startswith("Order of assembly"))
    assert "glue TR-" in order and "on their trays; let P-" in order
    assert "put the battery in last, pull BS-1 tight over it" in order
    assert math.isfinite(sum(m for _, m in booked.values()))


def test_a_strap_is_one_the_stock_sells_or_cut_from_its_roll() -> None:
    """Review of Task 13p, item 1: g1's strap is 400 mm long (its loop about 325 mm and the 75 mm lap), and the cited
    listing sells ONE-WRAP straps 20 mm wide only up to 330 mm and 25 mm wide only in 300 mm. The maker's sell sheet
    (Sell Sheet_007, December 2019) sells the same fastener as 25 m rolls 10 to 30 mm wide: a strap no ready strap
    covers is cut from the roll; one of a width with no roll either is not in the stock, and the kit says so."""
    from src.tools.fabrication import strap_stock
    assert strap_stock.STRAP_LENGTHS_M == {0.013: (0.200,), 0.020: (0.150, 0.200, 0.260, 0.330), 0.025: (0.300,)}
    assert strap_stock.cut(0.020, 0.300) == "a 20 x 330 mm ONE-WRAP strap"
    assert strap_stock.cut(0.020, 0.400) == "400 mm cut from a 20 mm x 25 m ONE-WRAP roll"
    assert strap_stock.cut(0.025, 0.400) == "400 mm cut from a 25 mm x 25 m ONE-WRAP roll"
    assert strap_stock.cut(0.022, 0.200) is None and strap_stock.cut(0.020, 26.0) is None
    assert "Sell Sheet_007" in strap_stock.STOCK_BASIS and "330" in strap_stock.STOCK_BASIS
    assert set(slider_mounts.STRAP_WIDTHS_M) <= set(strap_stock.ROLL_WIDTHS_M)
    strap = slider_mounts._strap(PlacedComponent("battery", "box", 1.4, (0.131, 0.067, 0.070), (0.45, 0.0, 0.0)), 0.0,
                                 0.003, 0.020)
    (line,) = slider_mounts.strap_hardware((strap,))
    assert strap_stock.cut(0.020, strap.length_m) in line
