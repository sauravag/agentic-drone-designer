"""The hatches in a flat pod's top (pod and boom plan, Task 8c), on real kits of the four Group 1 references with their
battery and avionics in: the battery comes out, a hand and a key reach the wing bolts, and the parts that carry the wing
stay whole. The moves are followed here step by step on the kit's solids, apart from the kit's own look at them."""

import dataclasses
import math
import random
import re
from pathlib import Path
from typing import Final, Optional, Sequence
from unittest import mock

import build123d as bd
import pytest

from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.as_built.ledger import sizing_key
from src.tools.electrical import placement
from src.tools.fabrication import epp_kit, joint_access
from src.tools.fabrication import hatch as hatch_module
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.flat_box_checks import flat_checks
from src.tools.fabrication.flat_wing_box import choose_box, with_box_report
from src.tools.fabrication.fuselage_parts import former_stations, wing_box_mount
from src.tools.fabrication.hatch import Hatch, hatches
from src.tools.fabrication.kit import Kit, KitPart, part_solid
from src.tools.fabrication.kit_export import NOT_READY_BANNER, export_kit
from src.tools.fabrication.kit_mass import kit_mass_entries
from src.tools.fabrication.tubes import KitUnavailable, plate_loads
from src.tools.fabrication.wing_joint_loads import joint_cases
from src.tools.sizing.pod_shape import PodShape
from tests.pod_fixtures import FLAT_CASES, FlatKit, S, closed_design, common_m3, flat_kit, passes_but_for_its_boom, solids

CASES: Final[list[str]] = list(FLAT_CASES)
CLASH_M3: Final[float] = 1e-10
COVER_M: Final[float] = 0.0015
SEED: Final[int] = 83
RANDOM_CASES: Final[int] = 300
# Every solid in or on the pod but the lids, which come off first.
IN_POD: Final[tuple[str, ...]] = ("WM-", "CD-", "F-", "C-1", "SK-", "SP-", "PN-", "OW-", "ST-", "FW-", "BM-", "P-",
                                  "HN-", "TM-")
# off the drawn parts, mm: the openings' length and width, and the formers open to the top
OPENINGS: Final[dict[str, list[tuple[float, float]]]] = {
    "g1": [(177.8, 80.3)], "g1_epp_hand": [(153.6, 79.1), (104.0, 68.1)],
    "g1_hand": [(177.7, 90.9), (112.4, 80.8)]}
OPEN_FORMERS: Final[dict[str, set[str]]] = {
    "g1": {"F-03U", "F-04U", "F-05U"}, "g1_epp_hand": {"F-01U", "F-02U"},
    "g1_hand": {"F-01U", "F-02U"}}


def _parts(built: FlatKit) -> dict[str, KitPart]:
    return {part.label: part for part in built.kit.parts}


def _battery(built: FlatKit) -> PlacedComponent:
    return next(c for c in built.components if c.name == "battery")


def _met(body: bd.Shape, shapes: dict[str, bd.Shape]) -> list[str]:
    return [label for label, shape in shapes.items() if common_m3(body, shape) > CLASH_M3]


def _with(built: FlatKit, components: Sequence[PlacedComponent]) -> Kit:
    """The reference's kit with other components in."""
    with mock.patch.object(epp_kit, "epp_foam", lambda *_: ((), ())):
        return build_kit(built.sizing, built.layout, load_airfoil(built.layout.airfoil), components, S)


# ------------------------------------------------------------------------------------------------ the battery ---
@pytest.mark.parametrize("case", CASES)
def test_the_battery_lifts_straight_out(case: str) -> None:
    """Every 5 mm of the way up, and back down the same way: it meets no part, tube, stringer or cover. It comes past
    the edge of the cover with 2 mm to spare on every side."""
    built = flat_kit(case, None, True)
    battery, shapes, pod = _battery(built), solids(built, IN_POD), built.layout.pod
    box = battery.solid()
    out = pod.height_m / 2 - (battery.center_m[2] - battery.size_m[2] / 2) + 0.005
    for k in range(math.ceil(out / 0.005) + 1):
        assert _met(box.moved(bd.Location((0.0, 0.0, 0.005 * k))), shapes) == []
    opening = next(h for h in built.kit.hatches if "battery" in h.over)
    assert opening.x0_m == pytest.approx(battery.x_min - 0.002) and opening.x1_m == pytest.approx(battery.x_max + 0.002)
    assert opening.half_width_m == pytest.approx(battery.size_m[1] / 2 + 0.002)


@pytest.mark.parametrize("case", CASES)
def test_the_kit_has_no_fault_but_its_boom_with_its_hatches_and_more_without_them(case: str) -> None:
    built = flat_kit(case, None, True)
    assert passes_but_for_its_boom(built.kit), built.kit.side_plates
    loads = plate_loads(built.sizing, S)
    chosen = choose_box(built.sizing, built.layout, built.kit.spar, (), S, loads)
    closed = dataclasses.replace(built.kit, hatches=(), notes=(), side_plates=None, tabs=None)
    fault = with_box_report(closed, built.layout, chosen, built.components, loads, S).side_plates.fault or ""
    assert "the battery cannot be taken out or put in: the pod's top is closed" in fault
    assert "the wing bolt of WM-R cannot be reached from outside: the pod's top is closed" in fault


# ----------------------------------------------------------------------------------------------- the openings ---
@pytest.mark.parametrize("case", CASES)
def test_the_openings_have_these_sizes(case: str) -> None:
    built = flat_kit(case, None, True)
    sizes = [((h.x1_m - h.x0_m) * 1e3, 2e3 * h.half_width_m) for h in built.kit.hatches]
    assert sizes == [pytest.approx(size, abs=0.06) for size in OPENINGS[case]]
    halves = {label[:-1] for label in _parts(built) if label.endswith(("Ua", "Ub"))}
    assert halves == OPEN_FORMERS[case]


def test_the_opening_stays_on_the_flat_top() -> None:
    """Half the opening's width is at most half the pod's less the corner's radius; a wider battery is refused with
    both widths."""
    for case in CASES:
        built = flat_kit(case, None, True)
        for h in built.kit.hatches:
            for x in (*h.lid_m, h.x0_m, h.x1_m):
                section = built.layout.pod.section_at(x)
                assert h.half_width_m <= section.half_width_m - section.corner_radius_m + 1e-9
    built = flat_kit("g1", None, True)
    pod = built.layout.pod
    wide = dataclasses.replace(_battery(built), size_m=(0.1738, 0.086, 0.0802))
    flat = pod.width_m - 2 * pod.corner_radius_m
    with pytest.raises(KitUnavailable, match=f"has to be 90.0 mm wide, and the pod's top is flat over only "
                                             f"{flat * 1e3:.1f} mm"):
        hatches(built.layout, built.kit.spar, (wide,), S)


def test_the_fore_former_is_never_cut() -> None:
    """A battery across it is refused, and so is one under the wing's tubes. On all four pods it is one piece."""
    built = flat_kit("g1", None, True)
    battery = _battery(built)
    fore = part_solid(_parts(built)["F-02U"], S).bounding_box()
    across = dataclasses.replace(battery, center_m=(fore.min.X, 0.0, battery.center_m[2]))
    with pytest.raises(KitUnavailable, match="the battery stands across F-02, which holds the wing's fore tabs"):
        _with(built, (across,))
    under = dataclasses.replace(battery, center_m=(fore.max.X + 0.008 + battery.size_m[0] / 2, 0.0, 0.0))
    with pytest.raises(KitUnavailable, match="the battery stands under the wing's tubes: it has to go .* mm back"):
        _with(built, (under,))
    for case in CASES:
        parts = _parts(flat_kit(case, None, True))
        tip = part_solid(parts["WM-R"], S).bounding_box().min.X
        held = [p for p in parts.values() if p.family == "former" and "U" in p.label
                and tip - 1e-9 <= p.location.position.X < tip + 0.009]
        assert held and all(p.outline.bounding_box().size.X > 0.1 and not p.label.endswith(("a", "b")) for p in held)
        assert {"WM-R", "WM-L", "WM-RT", "WM-LT"} <= set(parts)


@pytest.mark.parametrize("case", CASES)
def test_a_cut_former_keeps_a_crutch_tab_on_each_piece(case: str) -> None:
    """Both halves stand in the crutch with their own 6 mm tab and reach up to the flat top."""
    built = flat_kit(case, None, True)
    crutch = [shape for label, shape in solids(built, ("C-1",)).items() if "-D" not in label]
    halves = {label: part for label, part in _parts(built).items() if label.endswith(("Ua", "Ub"))}
    assert len(halves) == 2 * len(OPEN_FORMERS[case])
    for label, part in halves.items():
        tab = part.outline.intersect(bd.Face.make_rect(1.0, 0.0015, bd.Plane(origin=(0, 0.00075, 0))))
        pieces = tab if isinstance(tab, list) else [tab]
        assert sum(f.area for p in pieces for f in p.faces()) == pytest.approx(0.006 * 0.0015, rel=1e-6), label
        assert part.outline.bounding_box().max.Y > 0.9 * (built.layout.pod.height_m / 2 - COVER_M)
        assert _met(part_solid(part, S), dict(enumerate(crutch))) == []


@pytest.mark.parametrize("case", CASES)
def test_what_is_left_of_the_pin_former_carries_its_tab(case: str) -> None:
    """The battery's opening leaves a strip on each side. The pin tab bends it with its load times the slot's reach to
    the cover; by hand, on the narrowest wood between slot and opening and between slot and cover."""
    built = flat_kit(case, None, True)
    cases = joint_cases(built.sizing, built.layout, built.kit.spar, S)
    checks = {c.name: c for c in flat_checks(built.kit.tabs, cases, S)}
    row, tabs = checks["pin former bent beside an opening"], built.kit.tabs
    assert row.ratio <= 1.0
    if case == "g1":  # its battery stands in the pin former
        pod, half = built.layout.pod, _battery(built).size_m[1] / 2 + 0.005
        plate = part_solid(_parts(built)["WM-R"], S).bounding_box()
        posts = (plate.min.Y - half) + (pod.width_m / 2 - COVER_M - plate.max.Y)
        reach = pod.width_m / 2 - COVER_M - plate.min.Y
        assert row.ratio == pytest.approx(6 * row.load_n * reach / (0.003 * posts**2) * 1.5 / 23.44e6, rel=0.01)
        assert tabs is not None and tabs.pin_former is not None
        assert tabs.pin_former.posts_m == pytest.approx(posts, abs=1e-5)


# --------------------------------------------------------------------------------------------- the wing bolts ---
def test_the_wing_bolts_get_their_own_hatch_only_when_the_batterys_misses_them() -> None:
    over = {case: [h.over for h in flat_kit(case, None, True).kit.hatches] for case in CASES}
    assert over["g1"] == [("battery", "wing bolts")]
    assert over["g1_epp_hand"] == over["g1_hand"] == [("battery",), ("wing bolts",)]


@pytest.mark.parametrize("case", CASES)
def test_a_hand_and_a_key_reach_both_wing_bolts(case: str) -> None:
    """With the battery out: a flat hand of 100 x 55 mm down to the bolt; the bolt with its washer inwards along its own
    line, to under the opening and up; and the long arm of an L-shaped key through a sixth of a turn. The sizes are
    typed in here from MIL-STD-1472H and ISO 2936."""
    built = flat_kit(case, None, True)
    shapes, kit, pod = solids(built, IN_POD), built.kit, built.layout.pod
    shapes["avionics_bay"] = next(c for c in built.components if c.name == "avionics_bay").solid()
    opening = next(h for h in kit.hatches if "wing bolts" in h.over)
    long, short = {"M2.5": (0.052, 0.018), "M3": (0.0585, 0.0205)}[kit.wing_bolt.size_name]
    washer, length = kit.spar.bolt.size.washer_diameter_m, kit.wing_bolt.length_m + 0.0045
    top = pod.height_m / 2
    for name, side in (("R", 1.0), ("L", -1.0)):
        plate = part_solid(_parts(built)[f"WM-{name}"], S).bounding_box()
        inner = min(abs(plate.min.Y), abs(plate.max.Y))
        x, z = kit.wing_bolt.plate_x_m, kit.wing_bolt.plate_z_m
        axis = next(t for t in kit.tubes if t.label == f"PN-{name}").axis
        bolt = bd.Solid.make_cylinder(washer / 2, length, bd.Plane(origin=(x, side * inner, z),
                                                                   z_dir=tuple(-c for c in axis)))
        inwards = max(0.001, inner - opening.half_width_m + 0.001)
        for by in [(0.0, -side * s * inwards / 4, 0.0) for s in range(1, 5)] + \
                  [(0.0, -side * inwards, 0.005 * k) for k in range(1, 9)]:
            assert _met(bolt.moved(bd.Location(by)), shapes) == [], (name, by)
        along, across = (0.100, 0.055) if opening.x1_m - opening.x0_m >= 0.100 else (0.055, 0.100)
        x0 = min(max(x - along / 2, opening.x0_m), opening.x1_m - along)
        y0 = opening.half_width_m - across if side > 0 else -opening.half_width_m
        hand = bd.Solid.make_box(along, across, top + 0.02 - z - washer / 2,
                                 bd.Plane(origin=(x0, y0, z + washer / 2)))
        assert _met(hand, shapes) == []
        free = [deg for deg in range(-75, 76, 5) if _key_is_free(deg, x, side * (inner - 0.0045 - short), z, long, top,
                                                                opening, shapes)]
        assert max(b - a for a in free for b in free if set(range(a, b + 1, 5)) <= set(free)) >= 60


def _key_is_free(deg: int, x: float, y: float, z: float, long: float, top: float, opening: Hatch,
                 shapes: dict[str, bd.Shape]) -> bool:
    lean = math.radians(deg)
    arm = bd.Solid.make_cylinder(0.0014, long, bd.Plane(origin=(x, y, z), z_dir=(math.sin(lean), 0.0, math.cos(lean))))
    passes = opening.x0_m < x + (top - z) * math.tan(lean) < opening.x1_m and abs(y) < opening.half_width_m
    return z + long * math.cos(lean) > top and passes and _met(arm, shapes) == []


def test_openings_that_would_touch_become_one() -> None:
    """A battery that starts just behind the wing bolts."""
    built = flat_kit("g1", None, True)
    bolt_x = built.kit.wing_bolt.plate_x_m
    behind = dataclasses.replace(_battery(built), size_m=(0.120, 0.0763, 0.0802), center_m=(bolt_x + 0.068, 0.0, 0.0))
    found = hatches(built.layout, built.kit.spar, (behind,), S)
    assert [h.over for h in found] == [("battery", "wing bolts")]
    assert found[0].x0_m < bolt_x - 0.003 and found[0].x1_m == pytest.approx(behind.x_max + 0.002)


def test_nut_strips_never_stand_in_a_former() -> None:
    """300 random rows of formers and edges, forwards and aft: each strip is wide enough for its bolt, lies outside the
    opening and in the first room for it."""
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        way, edge = rnd.choice((1, -1)), rnd.uniform(0.2, 0.4)
        whole, at = [], 0.0
        for _ in range(rnd.randint(0, 5)):
            at += rnd.uniform(0.0, 0.04)
            whole += [tuple(sorted((edge + way * at, edge + way * (at + rnd.choice((0.003, 0.009))))))]
            at += 0.009
        x0, x1 = hatch_module._strip_place(edge, way, whole)
        assert 0.0085 - 1e-9 <= x1 - x0 <= 0.010 + 1e-9
        assert all(x1 <= a + 1e-9 or x0 >= b - 1e-9 for a, b in whole)
        near = x0 - edge if way > 0 else edge - x1
        assert near >= -1e-9
        stops = sorted([0.0, *(way * (v - edge) for span in whole for v in span), near])
        gaps = [b - a for a, b in zip(stops, stops[1:]) if b <= near + 1e-9
                and not any(min(way * (v - edge) for v in span) < 0.5 * (a + b) < max(way * (v - edge) for v in span)
                            for span in whole)]
        assert all(gap < 0.0085 for gap in gaps)


@pytest.mark.parametrize("case", ["g1", "g1_hand"])
def test_a_battery_anywhere_gets_its_way_out_or_a_reason(case: str) -> None:
    """30 random batteries on each of two pods: refused in words, or an opening round all of it that keeps off the fore
    former, with strips clear of every former that stays whole and lids that do not overlap."""
    built, rnd = flat_kit(case, None, True), random.Random(SEED)
    pod, spar, battery = built.layout.pod, built.kit.spar, _battery(built)
    start, end = pod.constant_section_m
    refused = 0
    for _ in range(30):
        size = rnd.uniform(0.08, 0.19), rnd.uniform(0.05, battery.size_m[1] + 0.004), battery.size_m[2]
        x = rnd.uniform(start + size[0] / 2, end - size[0] / 2)
        item = dataclasses.replace(battery, size_m=size, center_m=(x, 0.0, battery.center_m[2]))
        try:
            found = hatches(built.layout, spar, (item,), S)
        except KitUnavailable as exc:
            assert "the battery stands" in str(exc) or "flat over only" in str(exc) or "hatch: two lids" in str(exc)
            refused += 1
            continue
        mount = wing_box_mount(built.layout, spar, S)
        over = next(h for h in found if "battery" in h.over)
        assert over.x0_m <= item.x_min - 0.002 + 1e-9 and over.x1_m >= item.x_max + 0.002 - 1e-9
        assert over.half_width_m >= size[1] / 2 + 0.002 - 1e-9
        assert sum("wing bolts" in h.over for h in found) == 1
        columns = hatch_module.hatch_columns(built.layout, spar, (item,), S)
        opening = [(c.x_min - 0.005, c.x_max + 0.005) for c in columns]
        strips = [strip for h in found for strip in h.strips_m]
        assert all(b <= mount.body_x_m[0] - 0.009 + 1e-9 or a >= mount.body_x_m[0] - 1e-9 for a, b in opening)
        assert all(a.lid_m[1] <= b.lid_m[0] + 1e-9 for a, b in zip(found, found[1:]))
        for x_former in former_stations(built.layout, spar, S, (item,))[1:]:
            if not any(a < x_former + 0.003 and x_former < b for a, b in opening):
                assert all(b <= x_former + 1e-9 or a >= x_former + 0.003 - 1e-9 for a, b in strips)
    assert 3 < refused < 27


# ------------------------------------------------------------------------------------- the cover and stringers ---
@pytest.mark.parametrize("case", CASES)
def test_the_cover_and_the_top_stringers_lose_what_the_hatch_takes(case: str) -> None:
    built = flat_kit(case, None, True)
    whole = flat_kit(case)
    lost = sum((h.x1_m - h.x0_m) * 2 * h.half_width_m for h in built.kit.hatches)
    assert lost == pytest.approx(sum(a * b for a, b in OPENINGS[case]) * 1e-6, rel=2e-3)
    before = sum((h.x1_m - h.x0_m) * 2 * h.half_width_m for h in whole.kit.hatches)
    assert whole.kit.fuselage_cover_area_m2 + before - built.kit.fuselage_cover_area_m2 == pytest.approx(lost, rel=1e-6)
    for h in built.kit.hatches:
        inside = [s.label for s in built.kit.linear if s.kind == "stringer" and s.start_m[2] > 0
                  and abs(s.start_m[1]) < h.half_width_m and s.start_m[0] < h.lid_m[1] - 1e-9
                  and s.end_m[0] > h.lid_m[0] + 1e-9]
        assert inside == []
    below = [s for s in built.kit.linear if s.label.startswith(("ST-6", "ST-7"))]
    if case != "g1_epp_hand":  # there the panel behind the belly pad divides them
        assert not any(s.label.endswith(("a", "b")) for s in below)


@pytest.mark.parametrize("case", CASES)
def test_the_lid_lies_on_the_cover_over_its_nuts(case: str) -> None:
    """The lid on top of the pod, the strips against the cover's inner face, a hole of each strip under each of the
    lid's; no strip where a former stands."""
    built = flat_kit(case, None, True)
    parts, pod = _parts(built), built.layout.pod
    shapes = solids(built, IN_POD)
    assert len(built.kit.hatches) == len(OPENINGS[case])
    for n, h in enumerate(built.kit.hatches, start=1):
        lid = part_solid(parts[h.label], S)
        box = lid.bounding_box()
        assert box.min.Z == pytest.approx(pod.height_m / 2) and box.size.Z == pytest.approx(0.0015)
        assert (box.min.X, box.max.X) == pytest.approx(h.lid_m)
        assert box.min.X <= h.x0_m - 0.0085 + 1e-9 and box.max.X >= h.x1_m + 0.0085 - 1e-9
        assert box.max.Y >= h.half_width_m
        holes = [w.bounding_box().center() for w in parts[h.label].outline.inner_wires()]
        assert len(holes) == 4
        for end in "ab":
            strip = part_solid(parts[f"HN-{n}{end}"], S)
            b = strip.bounding_box()
            assert _met(strip, {k: v for k, v in shapes.items() if k != f"HN-{n}{end}"}) == []
            for x in (b.min.X + 1e-6, b.max.X - 1e-6):
                inner = pod.section_at(x).half_height_m - COVER_M
                assert b.max.Z <= pod.height_m / 2 - COVER_M + 1e-9 and inner - b.min.Z < 0.0027
            under = [c for c in holes if b.min.X < c.X < b.max.X]
            assert len(under) == 2
            for c in under:
                rod = bd.Solid.make_cylinder(0.0014, 0.02, bd.Plane(origin=(c.X, c.Y, pod.height_m / 2 - 0.01)))
                assert _met(rod, {"strip": strip, "lid": lid}) == []


def test_the_strips_follow_the_cover_where_the_nose_tapers() -> None:
    """g1_epp_hand's battery stands right behind the taper: its front strip lies on the slope, no corner through the
    cover, and the note says what to pack under the lid."""
    built = flat_kit("g1_epp_hand", None, True)
    pod, part = built.layout.pod, _parts(built)["HN-1a"]
    for vertex in part_solid(part, S).vertices():
        assert abs(vertex.Z) <= pod.section_at(vertex.X).half_height_m - COVER_M + 1e-5
    slab = part_solid(part, S).bounding_box()
    for x in (slab.min.X, slab.max.X):  # its upper face touches the cover at both ends
        tops = [v.Z for v in part_solid(part, S).vertices() if abs(v.X - x) < 2e-4]
        assert max(tops) == pytest.approx(pod.section_at(x).half_height_m - COVER_M, abs=3e-5)
    x0 = built.kit.hatches[0].lid_m[0]
    drop = (pod.height_m / 2 - pod.section_at(x0).half_height_m) * 1e3
    assert drop > 0.5 and f"pack its front end by {drop:.1f} mm with balsa" in " ".join(built.kit.notes)


# ------------------------------------------------------------------------------------------ other places, books ---
def test_the_gps_mast_keeps_off_the_hatches() -> None:
    _, bom = closed_design("g1")
    built = flat_kit("g1", None, True)
    lids = [(h.label, *h.lid_m) for h in built.kit.hatches]
    base_z = built.layout.pod.height_m / 2 + 0.006
    bands = placement._blocked_bands(bom, built.layout, base_z, None, lids)
    assert set(lids) <= set(bands) and set(lids).isdisjoint(placement._blocked_bands(bom, built.layout, base_z))
    long = dataclasses.replace(built.layout, pod=PodShape.flat(0.114, 0.1032, 1.2))
    mast, _ = placement.gps_parts(bom, long)
    lid = ("LID-1", mast.x_min - 0.05, mast.x_max + 0.05)
    moved, _ = placement.gps_parts(bom, long, None, [lid])
    assert moved.x_min >= lid[2] or moved.x_max <= lid[1]


def test_a_kit_without_a_battery_has_no_battery_hatch() -> None:
    for case in CASES:
        built = flat_kit(case)
        assert [h.over for h in built.kit.hatches] == [("wing bolts",)]
        assert passes_but_for_its_boom(built.kit)


def test_a_round_pod_has_no_hatch(g1_kit_inputs: tuple) -> None:
    layout, _, spar, settings = g1_kit_inputs
    battery = PlacedComponent("battery", "box", 0.5, (0.05, 0.03, 0.03), (0.3, 0.0, 0.0))
    assert hatches(layout, spar, (battery,), settings) == ()
    assert hatch_module.hatch_columns(layout, spar, (battery,), settings) == ()


def test_the_hatches_are_booked_as_fuselage_mass_and_the_tail_keeps_its_ribs() -> None:
    """`HL-` is taken: `HL-01` is the left tail half's root rib."""
    built = flat_kit("g1_hand", None, True)
    booked = {e.item.name: (sizing_key(e.kind, e.family_or_role, e.item.name), e.item.mass_kg)
              for e in kit_mass_entries(built.kit, S)}
    mine = [label for label in booked if label.startswith(("LID-", "HN-"))]
    assert len(mine) == 6 and {booked[label][0] for label in mine} == {"fuselage"}
    assert booked["HL-01"][0] == "tail"
    # two lids and four strips of 1.5 mm plywood, 680 kg/m3: by hand off their sides, less the holes
    lids = 0.2104 * 0.0923 + 0.1294 * 0.0939
    strips = (0.010 * 2) * 0.0909 + (0.0085 * 2) * 0.0808
    assert sum(booked[label][1] for label in mine) == pytest.approx((lids + strips) * 0.0015 * 680, rel=0.01)


def _bolts(lids: str) -> str:
    """review-17d M2: 4 bolts on each lid, counted for all of them."""
    count = len(lids.split(", "))
    return "4 bolts" if count == 1 else f"{4 * count} bolts (4 on each lid)"


@pytest.mark.parametrize("case", CASES)
def test_the_build_sheet_says_how_the_lid_is_held_and_what_a_hard_landing_breaks(case: str, tmp_path: Path) -> None:
    built = flat_kit(case, None, True)
    export_kit(built.kit, S, tmp_path)
    text = next(tmp_path.rglob("build_sheet.md")).read_text(encoding="utf-8")
    assert (NOT_READY_BANNER in text) is not built.kit.side_plates.is_ready
    to_bolts = built.kit.hatches[-1].label
    battery_out = ", the battery out" if len(built.kit.hatches) == 1 else ""
    lids = ", ".join(h.label for h in built.kit.hatches)
    for words in ("held by 4 nylon bolts M3 x 10 mm", "Fly only with it on", "tape them down",
                  f"Reach the wing bolts with an L-shaped key through {to_bolts}{battery_out}.",
                  "The lids' bolts are not checked.",
                  "The lid does not hold the battery down",
                  f"Before every flight check the {_bolts(lids)} and the tape of "
                  f"{' and '.join(lids.split(', '))}. A lid that comes off in flight can hit the tail",
                  f"After a hard landing take off {lids} and the wings. The nylon wing bolts may have snapped: replace "
                  "them. Look for cracks in WM-L and WM-R round the sleeve and the pin, in the fore former's tab "
                  "slots, at the wrap's ends and in the formers' glue to the cover. Nothing in this joint is made to "
                  "break first.",
                  "Wet the 1.5 mm balsa cover to bend it round the pod's corners",
                  f"To take the wings off, take off {lids}, take the battery out, undo the two bolts and pull"):
        assert words in text, words
    assert ("can hit the tail or the propeller behind it" in text) == (case == "g1_epp_hand")  # the pusher
    count = 4 * len(built.kit.hatches)
    assert f"- {count} nylon bolts M3 × 10 mm and {count} M3 nuts for LID-1" in text.split("## Hardware")[1]
    for former in OPEN_FORMERS[case]:
        assert former in next(n for n in built.kit.notes if n.startswith("Hatch LID-1"))


# ----------------------------------------------------------------------------------------- the look at the access ---
def _fault(built: FlatKit, extra: Optional[PlacedComponent] = None, **changes: object) -> str:
    loads = plate_loads(built.sizing, S)
    chosen = choose_box(built.sizing, built.layout, built.kit.spar, (), S, loads)
    bare = dataclasses.replace(built.kit, notes=(), side_plates=None, tabs=None, **changes)
    components = (*built.components, *(() if extra is None else (extra,)))
    report = with_box_report(bare, built.layout, chosen, components, loads, S).side_plates
    assert report is not None
    return report.fault or ""


def test_something_in_the_way_is_named() -> None:
    """A stringer left whole over the battery; a mast on the lid; an opening too small for a hand; one too short for
    the key; and a former left standing in the bolt's way."""
    built = flat_kit("g1", None, True)
    strip = next(s for s in built.kit.linear if s.label == "ST-2a")
    whole = dataclasses.replace(strip, label="ST-2", end_m=(0.55, *strip.end_m[1:]), length_m=0.55 - strip.start_m[0])
    assert "the battery cannot be taken out or put in: ST-2 is in the way" in _fault(
        built, linear=(*(s for s in built.kit.linear if not s.label.startswith("ST-2")), whole))
    mast = PlacedComponent("gps_mast", "box", 0.01, (0.012, 0.012, 0.1), (0.40, 0.0, 0.108), False)
    assert "gps_mast is in the way" in _fault(built, mast)
    hatch, x = built.kit.hatches[0], built.kit.wing_bolt.plate_x_m
    small = dataclasses.replace(hatch, x0_m=x - 0.02, x1_m=x + 0.03)
    assert "the opening LID-1, 50 x 80 mm, is too small for a hand (100 x 55 mm)" in _fault(built, hatches=(small,))
    edge = dataclasses.replace(hatch, x0_m=x - 0.004)  # 4 mm ahead of the bolts, and a box just above the pod behind
    above = PlacedComponent("gps", "box", 0.01, (0.012, 0.100, 0.05), (x + 0.018, 0.0, 0.083), False)
    said = _fault(built, above, hatches=(edge,))
    assert "the battery cannot be taken out or put in: no opening in the pod's top is over all of it" in said
    turns = [int(deg) for deg in re.findall(r"an L-shaped key can turn by (\d+) degrees only", said)]
    assert len(turns) == 2 and max(turns) < 60


def test_a_key_needs_a_sixth_of_a_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(joint_access, "KEY_LEAN_DEG", 27.0)  # no more than 54 degrees in all
    assert "an L-shaped key can turn by 54 degrees only, and a hexagon needs 60" in _fault(flat_kit("g1", None, True))


def test_every_wing_station_keeps_its_way_to_the_bolts() -> None:
    """Front, middle and back stations; where the bay behind the sleeve is too short for a hand, the opening goes on
    past the pin former."""
    for case, flat in FLAT_CASES.items():
        for station in flat.stations:
            built = flat_kit(case, station)
            opening = built.kit.hatches[0]
            assert opening.x1_m - opening.x0_m >= 0.100 and opening.half_width_m >= 0.0275
            assert opening.x0_m < built.kit.wing_bolt.plate_x_m < opening.x1_m
