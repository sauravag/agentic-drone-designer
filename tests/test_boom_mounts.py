"""The mounts of a flat pod's tail boom as cut (pod and boom plan, Task 11c), on the two Group 1 aircraft with wheels as
they are packed: where they stand, that they fit together, and that they can be put together."""

import dataclasses
import itertools
import math
import random
from typing import Final

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing  # noqa: E402
from src.tools.as_built.ledger import kit_ledger  # noqa: E402
from src.tools.fabrication import joint_assembly  # noqa: E402
from src.tools.fabrication.boom_mounts import BoomPlaces, _cone_mount, boom_places, crutch_slot  # noqa: E402
from src.tools.fabrication.formers import Frame, inner_section  # noqa: E402
from src.tools.fabrication.fuselage_parts import former_stations, wing_box_mount  # noqa: E402
from src.tools.fabrication.joint_scene import CLASH_M3, Scene, common_m3, strip_solid  # noqa: E402
from src.tools.fabrication.kit import KitUnavailable, part_solid, tube_solid  # noqa: E402
from src.tools.fabrication.kit_mass import part_item  # noqa: E402
from src.tools.fabrication.rib_outline import rect_face  # noqa: E402
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, PodShape  # noqa: E402
from tests.pod_fixtures import S, contents_design, on_pod  # noqa: E402
from tests.test_nose_mount import packed  # noqa: E402

CASES: Final[tuple[str, ...]] = ("g1", "g1_vtail")
SEED: Final[int] = 113
RANDOM_CASES: Final[int] = 300
LABELS: Final[tuple[str, ...]] = ("BM-1", "BM-2", *(f"BM-C{n}" for n in range(1, 5)), *(f"BM-S{n}" for n in range(1, 5)))
NEIGHBOURS: Final[tuple[str, ...]] = ("BM-", "TB-", "C-1", "F-", "ST-", "P-", "TR-", "LID-", "HN-", "VR-", "TM-", "MC-")


def _solids(case: str) -> dict[str, bd.Shape]:
    kit = packed(case).kit
    found = {p.label: part_solid(p, S) for p in kit.parts}
    found.update({t.label: tube_solid(t) for t in kit.tubes})
    found.update({s.label: strip_solid(s) for s in kit.linear if s.kind == "stringer"})
    return {label: solid for label, solid in found.items() if label.startswith(NEIGHBOURS)}


def _box(case: str, label: str) -> bd.BoundBox:
    return _solids(case)[label].bounding_box()


def _places(layout: AircraftLayout) -> BoomPlaces:
    at = boom_places(layout, S)
    assert at is not None
    return at


@pytest.mark.parametrize(("case", "full_mm", "cone_mm"), [("g1", 580.0, 655.5), ("g1_vtail", 670.4, 757.2)])
def test_the_mounts_stand_where_the_full_section_and_the_cone_hold_the_boom(case: str, full_mm: float,
                                                                            cone_mm: float) -> None:
    """By hand: `BM-2` ends at 0.8 of the pod's length, four 3 mm rings stand on its front, 2 mm of boom ahead of them;
    `BM-1` is where it always was, 3 mm behind 0.9 of the length."""
    assert _box(case, "BM-2").max.X * 1e3 == pytest.approx(full_mm, abs=0.01)
    assert _box(case, "BM-1").min.X * 1e3 == pytest.approx(cone_mm, abs=0.01)
    for n in range(1, 5):
        assert _box(case, f"BM-C{n}").min.X * 1e3 == pytest.approx(full_mm - 3.0 - 3.0 * (5 - n), abs=0.01)
    assert _box(case, "TB-1").min.X * 1e3 == pytest.approx(full_mm - 17.0, abs=0.01)


@pytest.mark.parametrize("case", CASES)
def test_every_part_of_the_boom_s_end_is_there_once_and_booked_with_the_pod(case: str) -> None:
    kit = packed(case).kit
    labels = [p.label for p in kit.parts if p.label.startswith("BM-")]
    assert sorted(labels) == sorted(LABELS) and len(labels) == len(set(p.label for p in kit.parts if p.label in labels))
    without = dataclasses.replace(kit, parts=tuple(p for p in kit.parts if not p.label.startswith("BM-")))
    whole, less = (kit_ledger(k, 0.0, 0.0, S) for k in (kit, without))
    mounts = sum(part_item(p, S).mass_kg for p in kit.parts if p.label.startswith("BM-"))
    assert whole["fuselage"] - less["fuselage"] == pytest.approx(mounts)
    assert whole["tail"] == less["tail"] and whole["tail_boom"] == less["tail_boom"]
    assert 0.028 < mounts < 0.036


@pytest.mark.parametrize("case", CASES)
def test_nothing_at_the_boom_s_end_shares_wood_with_anything(case: str) -> None:
    solids = _solids(case)
    ours = [label for label in solids if label.startswith(("BM-", "TB-"))]
    assert len(ours) == 11
    for a, b in itertools.product(ours, solids):
        if a != b:
            assert common_m3(solids[a], solids[b]) <= CLASH_M3, (a, b)


@pytest.mark.parametrize("case", CASES)
def test_the_crutch_runs_through_the_mount_on_two_fingers(case: str) -> None:
    """Off the solids: 10 mm behind the mount, a slot as wide as the collar that starts 15 mm ahead of the boom."""
    crutch, full, ring = (_box(case, label) for label in ("C-1", "BM-2", "BM-C1"))
    assert crutch.max.X - full.max.X == pytest.approx(0.010, abs=1e-6)
    solid = _solids(case)["C-1"]

    def wood(x: float, y: float) -> bool:
        return bool(solid.is_inside(bd.Vector(x, y, 0.0)))
    half, boom = 0.5 * ring.size.Y, _box(case, "TB-1").min.X
    is_far = packed(case).part("battery").x_max + 0.005 < boom - 0.0155  # else its opening runs into the slot
    for x in (*([boom - 0.0145] if is_far else []), boom, full.min.X + 0.001, full.max.X + 0.005):
        assert not wood(x, 0.0) and not wood(x, half) and wood(x, half + 0.001) and wood(x, -half - 0.001), x
    assert wood(boom - 0.0155, 0.0) is is_far


@pytest.mark.parametrize("case", CASES)
def test_the_full_mount_is_as_large_as_the_pod_inside_its_cover_and_carries_the_stringers(case: str) -> None:
    p = packed(case)
    box, pod = _box(case, "BM-2"), p.layout.pod
    assert (box.size.Y, box.size.Z) == (pytest.approx(pod.width_m - 0.003), pytest.approx(pod.height_m - 0.003))
    ends = {label: _box(case, label).max.X for label in _solids(case) if label.startswith("ST-")}
    last = [end for end in ends.values() if end > box.min.X]
    assert len(last) == 8 and all(end == pytest.approx(box.max.X) for end in last)


@pytest.mark.parametrize("case", CASES)
def test_the_strips_lie_on_the_cover_and_against_the_cone_mount(case: str) -> None:
    """Each strip's two outer long edges, on the solid, against the inside of the cover at their station."""
    p, cone = packed(case), _box(case, "BM-1")
    for n, axis in ((1, "Z"), (2, "Z"), (3, "Y"), (4, "Y")):
        solid = _solids(case)[f"BM-S{n}"]
        assert solid.bounding_box().max.X == pytest.approx(cone.min.X, abs=1e-6)
        outer = sorted(solid.vertices(), key=lambda v: -abs(getattr(v, axis)))[:2]
        for vertex in outer:
            section = inner_section(p.layout, S, vertex.X)
            wall = section.half_height_m if axis == "Z" else section.half_width_m
            assert abs(getattr(vertex, axis)) == pytest.approx(wall, abs=1e-6)
            assert section.holds_box(vertex.Y, vertex.Z, 0.0, 0.0, 1e-6)


def test_the_places_hold_on_every_flat_pod() -> None:
    sizing, bom = contents_design("g1")
    rng = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        pod = PodShape.flat(rng.uniform(0.09, 0.25), rng.uniform(0.09, 0.25), rng.uniform(0.60, 0.95),
                            rng.choice((0.0, NOSE_LENGTH_M)))
        at = _places(layout_from_sizing(on_pod(sizing, pod), 0.40, None, bom.cruise_propeller.diameter_m))
        assert at.root_m < at.collar_m[0] < at.collar_m[1] == at.full_m[0] < at.full_m[1] < at.cone_m[0]
        assert at.full_m[1] == pytest.approx(0.80 * pod.length_m)
        assert at.cone_m[0] - at.full_m[1] == pytest.approx(0.10 * pod.length_m + 0.003)
        assert at.collar_od_m == pytest.approx(at.bore.diameter_m + 0.012)


def test_a_round_pod_has_none_of_it() -> None:
    sizing, bom = contents_design("g1")
    pod = PodShape.round_pod(0.16, 0.8)
    held = sizing.model_copy(update={"pod": None, "fuselage_diameter_m": 0.16, "fuselage_length_m": 0.8})
    layout = layout_from_sizing(held, 0.40, pod, bom.cruise_propeller.diameter_m)
    assert layout.pod.is_round and boom_places(layout, S) is None


def _frame(layout: AircraftLayout) -> Frame:
    at = _places(layout)
    return Frame(layout, S, (), (0.06, 0.226), (), wing_box_mount(layout, packed("g1").kit.spar, S), 0.003, 0.003, 0.003,
                 at.crutch_end_m)


def test_a_pod_too_small_for_the_boom_says_which_side_has_to_grow() -> None:
    p = packed("g1")
    narrow = dataclasses.replace(p.layout, pod=PodShape.flat(0.052, 0.103, 0.725, NOSE_LENGTH_M))
    with pytest.raises(KitUnavailable, match="beside the tail boom's collar") as refused:
        crutch_slot(_frame(narrow))
    assert refused.value.grows == "width"
    low = dataclasses.replace(p.layout, pod=PodShape.flat(0.112, 0.045, 0.725, NOSE_LENGTH_M))
    with pytest.raises(KitUnavailable, match="BM-1: the tail cone is too thin") as refused:
        _cone_mount(low, _places(low), S)
    assert refused.value.grows == "height"


@pytest.mark.parametrize("case", CASES)
def test_the_mount_stands_in_the_last_formers_place(case: str) -> None:
    p = packed(case)
    stations = former_stations(p.layout, p.kit.spar, S, p.result.components)
    assert max(stations) <= _places(p.layout).root_m - 0.020
    assert not any(max(stations) < x.location.position.X for x in p.kit.parts if x.family == "former")


# ------------------------------------------------------------------------------------------ putting it together ---
def _moves(case: str) -> tuple[joint_assembly.Move, ...]:
    p = packed(case)
    mount = wing_box_mount(p.layout, p.kit.spar, S)
    return joint_assembly.steps(p.kit.parts, p.kit.tubes, mount, p.kit.wing_bolt, p.layout.pod.height_m, S)


@pytest.mark.parametrize("case", CASES)
def test_the_boom_goes_in_after_the_upper_formers_and_before_the_cover(case: str) -> None:
    moves = _moves(case)
    where = {label: n for n, move in enumerate(moves) for label in move.labels}
    assert {label for label in LABELS} | {"TB-1"} <= set(where)
    last_former = max(n for label, n in where.items() if label.startswith("F-"))
    assert last_former < where["BM-2"] < where["BM-C1"] == where["BM-C4"] < where["TB-1"]
    assert where["TB-1"] == where["BM-1"] == where["BM-S1"]
    assert where["TB-1"] < where["CD-R1"] < next(n for n, m in enumerate(moves) if "once the stringers and the cover" in
                                                 m.text)
    text = moves[where["TB-1"]].text
    assert "from behind through BM-2 and the collar until 2 mm of it stand out" in text and "set the tail square" in text


def test_a_boom_that_cannot_pass_is_named() -> None:
    """The mount with a hole as small as the tube's bore: the boom would have to go through wood."""
    p = packed("g1")
    solid = dataclasses.replace(next(x for x in p.kit.parts if x.label == "BM-2"),
                                outline=rect_face(-0.02, -0.02, 0.02, 0.02))
    parts = tuple(solid if x.label == "BM-2" else x for x in p.kit.parts)
    scene = Scene(parts, p.kit.tubes, p.kit.overwrap_halves(), p.kit.linear, S)
    assert any(f.startswith("TB-1 cannot get to its place: BM-2") or f.startswith("BM-2 cannot")
               for f in joint_assembly.blocked(_moves("g1"), scene, p.kit.tubes, ()))


@pytest.mark.parametrize("case", CASES)
def test_the_wires_have_a_way_out_ahead_of_the_boom(case: str) -> None:
    """Round the boom's open end, over and under the crutch, nothing stands for 15 mm but the pod's own trays below."""
    p, boom = packed(case), _box(case, "TB-1")
    radius = 0.5 * next(t for t in p.kit.tubes if t.label == "TB-1").tube.id_m
    assert radius * 2.0 >= 0.020
    clear = bd.Pos(boom.min.X - 0.007, 0.0, 0.0) * bd.Rot(0.0, 90.0, 0.0) * bd.Cylinder(radius, 0.013)
    for label, solid in _solids(case).items():
        assert common_m3(clear, solid) <= CLASH_M3, label
    battery = p.part("battery")
    assert boom.min.X - battery.x_max >= 0.010 - 1e-6 and math.isfinite(battery.x_max)


def test_the_motor_goes_on_its_box_before_the_wheel_s_leg() -> None:
    """The leg stands right under the motor's box: later no screwdriver gets there. Only where there is a box."""
    texts = [move.text for move in _moves("g1")]
    (at,) = [k for k, text in enumerate(texts) if "screw the motor on MB-F now, before the nose wheel's leg" in text]
    assert "MB-F" in texts[at - 1] and texts[at - 1].endswith("glue them")
    assert not any("screw the motor on MB-F" in move.text for move in _moves("g1_vtail"))
