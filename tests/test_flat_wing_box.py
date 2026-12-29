"""The wing box of a flat-sided pod (pod and boom plan, Task 8b): the wing's tubes through the pod's flat sides, held by
plywood side plates tabbed into the formers. Real kits of the four Group 1 references on explicit flat pods, at front,
middle and back wing stations. Sizes are measured here on the solids and outlines the kit cuts, not read from its
plan."""

import copy
import dataclasses
import itertools
import math
import pickle
import random
import re
from pathlib import Path
from typing import Final, Iterator, Optional, Sequence

import build123d as bd
import pytest

from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.as_built.ledger import sizing_key
from src.tools.fabrication import flat_box_checks as checks
from src.tools.fabrication import flat_wing_box, joint_assembly
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.flat_box import WING_BOX_OFF_SECTION_CAUSE, WingBox, WingBoxOffSection
from src.tools.fabrication.flat_wing_box import ChosenBox, choose_box, with_box_report
from src.tools.fabrication.fuselage_parts import fuselage_parts, wing_box_floor_m, wing_box_mount
from src.tools.fabrication.kit import KitPart, part_solid
from src.tools.fabrication.kit_export import NOT_READY_BANNER, export_kit
from src.tools.fabrication.kit_mass import kit_mass_entries, kit_mass_items
from src.tools.fabrication.nesting import nest
from src.tools.fabrication.overwrap import OverwrapGap
from src.tools.fabrication.rib_outline import rect_face
from src.tools.fabrication.side_plate_tabs import TabRefusal, passes
from src.tools.fabrication.skin import pod_solid
from src.tools.fabrication.spar_choice import wing_box_overwrap, wing_spar_choice
from src.tools.fabrication.tubes import KitUnavailable, all_refused, plate_loads
from src.tools.fabrication.wing_joint_loads import JointCase, joint_cases
from src.tools.sizing.pod_record import wing_joint_of
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.wing_seat import least_pod_width_m
from tests.pod_fixtures import (FLAT_CASES, FlatKit, S, closed_design, common_m3, flat_design, flat_kit, flat_layout,
                                passes_but_for_its_boom, solids)

T_M: Final[float] = 0.003  # every sheet here
WEB_M: Final[float] = 0.002
COVER_M: Final[float] = 0.0015
CLASH_M3: Final[float] = 1e-10
SEED: Final[int] = 82
RANDOM_CASES: Final[int] = 300
SIDES: Final[tuple[tuple[str, float], ...]] = (("R", 1.0), ("L", -1.0))
# Task 17b re-pin (gust cap): g1_hand's lower joint loads need 2 sheets in its fore former (was 3)
FORE_SHEETS: Final[dict[str, int]] = {"g1": 1, "g1_epp_hand": 2, "g1_hand": 2}
# Task 17b: at g1_epp_hand's front station its wing box with its cover strips starts at x = 157 mm, 4 mm ahead of the
# full section (161 mm), so its kit is refused there (`test_a_front_station_ahead_of_the_full_section_is_refused`).
OFF_SECTION: Final[tuple[tuple[str, float], ...]] = (("g1_epp_hand", 0.17),)
EVERY_STATION: Final[list[tuple[str, float]]] = [(case, station) for case, flat in FLAT_CASES.items()
                                                 for station in flat.stations if (case, station) not in OFF_SECTION]
BOX_PREFIXES: Final[tuple[str, ...]] = ("WM-", "CD-", "F-", "C-1", "SK-", "SP-", "PN-", "OW-", "ST-", "FW-", "BM-",
                                        "P-")


def _parts(built: FlatKit) -> dict[str, KitPart]:
    return {part.label: part for part in built.kit.parts}


def _ratios(built: FlatKit) -> dict[str, float]:
    assert built.kit.tabs is not None
    cases = joint_cases(built.sizing, built.layout, built.kit.spar, S)
    return {check.name: check.ratio for check in checks.flat_checks(built.kit.tabs, cases, S)}


def _fore_sheets(built: FlatKit) -> list[KitPart]:
    """The forward socket former and its extra sheets, from the plates forwards."""
    parts, tip = _parts(built), part_solid(_parts(built)["WM-R"], S).bounding_box().min.X
    front = min((p for p in parts.values() if p.family == "former" and p.label.endswith("U")
                 and p.location.position.X >= tip - 1e-9), key=lambda p: p.location.position.X)
    return [front, *(parts[label] for label in (f"{front.label}2", f"{front.label}3") if label in parts)]


def _wood_at(outline: bd.Face, x: float, y: float) -> bool:
    return outline.is_inside(bd.Vector(x, y, 0.0), 1e-9)


def _span(outline: bd.Face, at: float, near: float, along_y: bool = True) -> tuple[float, float]:
    """The unbroken wood on a line through `near`: upright at x = `at`, or level at y = `at`."""
    line = (bd.Edge.make_line((at, -1.0, 0.0), (at, 1.0, 0.0)) if along_y else
            bd.Edge.make_line((-1.0, at, 0.0), (1.0, at, 0.0)))
    found = line.intersect(outline)
    pieces = found if isinstance(found, list) else ([] if found is None else [found])
    for edge in (e for piece in pieces for e in piece.edges()):
        ends = sorted((p.Y if along_y else p.X) for p in (edge @ 0.0, edge @ 1.0))
        if ends[0] - 1e-9 <= near <= ends[1] + 1e-9:
            return ends[0], ends[1]
    return near, near


# ------------------------------------------------------------------------------------------ the parts are real ---
@pytest.mark.parametrize(("case", "station"), EVERY_STATION)
def test_a_flat_kit_builds_with_its_wing_box(case: str, station: float) -> None:
    """Real parts, nothing patched but the foam blocks: both plates, each with its second sheet, tabbed into two
    formers, cleats at every joint, and a kit with no fault but its boom's mounts."""
    built = flat_kit(case, station)
    parts = _parts(built)
    assert passes_but_for_its_boom(built.kit), built.kit.side_plates
    assert {"WM-R", "WM-L", "WM-RT", "WM-LT"} <= set(parts)
    assert not {"WM-RD", "WM-LD"} & set(parts)  # the boss is one piece with the second sheet
    x0, x1 = (part_solid(parts["WM-R"], S).bounding_box().min.X, part_solid(parts["WM-R"], S).bounding_box().max.X)
    met = {round(p.location.position.X, 6) for p in parts.values()
           if p.family == "former" and p.label.endswith("U") and x0 - 1e-9 <= p.location.position.X < x1}
    assert len([label for label in parts if label.startswith("WM-RC")]) == len(met)
    start, end = built.layout.pod.constant_section_m
    assert start <= x0 and x1 <= end


@pytest.mark.parametrize(("case", "station"), OFF_SECTION)
def test_a_front_station_ahead_of_the_full_section_is_refused(case: str, station: float) -> None:
    with pytest.raises(WingBoxOffSection, match="does not stand on the pod's full section"):
        flat_kit(case, station)


@pytest.mark.parametrize("case", list(FLAT_CASES))
def test_the_tubes_pass_through_the_flat_sides_near_the_top(case: str) -> None:
    """The sleeves, the pins and the wing bolts each have their hole in the plate and in the second sheet, 0.2 mm wider
    than the leaning rod and centred on it."""
    built = flat_kit(case)
    parts, tubes = _parts(built), {t.label: t for t in built.kit.tubes}
    top = built.layout.pod.height_m / 2.0
    for name, side in SIDES:
        for label, tube in ((f"WM-{name}", tubes[f"SK-{name}"]), (f"WM-{name}T", tubes[f"SK-{name}"]),
                            (f"WM-{name}", tubes[f"PN-{name}"])):
            part = parts[label]
            box = part_solid(part, S).bounding_box()
            share = (0.5 * (box.min.Y + box.max.Y) - tube.start_m[1]) / tube.axis[1]
            x, _, z = (s + share * a for s, a in zip(tube.start_m, tube.axis))
            hole = min(part.outline.inner_wires(), key=lambda w: (w.edges()[0].arc_center - bd.Vector(x, z, 0)).length)
            centre, radius = hole.edges()[0].arc_center, hole.edges()[0].radius
            assert (centre - bd.Vector(x, z, 0)).length < 1e-6, label
            assert 0.0002 <= 2 * radius - tube.tube.od_m <= 0.0007, label
            assert 0.015 < top - z < 0.45 * built.layout.pod.height_m
        assert len(parts[f"WM-{name}"].outline.inner_wires()) == 3  # the sleeve's, the pin's and the bolt's


@pytest.mark.parametrize("case", list(FLAT_CASES))
def test_every_slot_and_tab_has_the_size_the_checks_use(case: str) -> None:
    """The fore tab is 6 mm thick and goes through every sheet of its former; each sheet has the same 6 mm slot, the pin
    former a 3 mm one, each as high as the tab."""
    built = flat_kit(case)
    parts, tabs = _parts(built), built.kit.tabs
    sheets = _fore_sheets(built)
    assert tabs is not None and tabs.flat is not None
    assert len(sheets) == tabs.former_sheets == FORE_SHEETS[case] and tabs.tab_sheets == 2
    plate, second = parts["WM-R"], parts["WM-RT"]
    front, behind = sheets[-1].location.position.X, sheets[0].location.position.X + T_M
    solid = part_solid(plate, S).bounding_box()
    assert solid.min.X == pytest.approx(front, abs=1e-9)
    assert part_solid(second, S).bounding_box().min.X == pytest.approx(front, abs=1e-9)
    tab = _span(plate.outline, front + 1e-5, _middle_of_tab(plate.outline, front + 1e-5))
    assert _span(second.outline, front + 1e-5, 0.5 * sum(tab)) == pytest.approx(tab, abs=1e-9)
    assert tab[1] - tab[0] == pytest.approx(tabs.tab_height_m, abs=1e-6)
    assert _span(plate.outline, behind - 1e-5, 0.5 * sum(tab)) == pytest.approx(tab, abs=1e-9)
    for sheet in sheets:
        for side in (1.0, -1.0):
            inner, outer = sorted((side * (solid.max.Y - 0.006), side * solid.max.Y))
            slot = rect_face(inner, tab[0], outer, tab[1])
            assert _area(sheet.outline.intersect(slot)) < 1e-12  # empty as large as the tab
            wider = bd.offset(slot, amount=0.0001)
            assert _area(sheet.outline.intersect(wider)) == pytest.approx(wider.area - slot.area, rel=1e-3)  # no larger
    aft = parts[_former_at(built, solid.max.X - T_M)]
    pin_tab = _span(plate.outline, solid.max.X - 1e-5, _middle_of_tab(plate.outline, solid.max.X - 1e-5))
    assert pin_tab[1] - pin_tab[0] == pytest.approx(tabs.flat.pin.height_m, abs=1e-6)
    slot = rect_face(solid.max.Y - T_M, pin_tab[0], solid.max.Y, pin_tab[1])
    assert _area(aft.outline.intersect(slot)) < 1e-12


def _middle_of_tab(outline: bd.Face, x: float) -> float:
    box = outline.bounding_box()
    levels = [box.min.Y + k * (box.max.Y - box.min.Y) / 400 for k in range(401)]
    inside = [y for y in levels if _wood_at(outline, x, y)]
    return 0.5 * (inside[0] + inside[-1])


def _area(shape: object) -> float:
    pieces = shape if isinstance(shape, list) else ([] if shape is None else [shape])
    return sum(f.area for piece in pieces for f in piece.faces())


def _former_at(built: FlatKit, x: float) -> str:
    return next(p.label for p in built.kit.parts if p.family == "former" and p.label.endswith("U")
                and abs(p.location.position.X - x) < 1e-9)


@pytest.mark.parametrize("case", list(FLAT_CASES))
def test_the_wood_round_the_sleeve_is_what_the_checks_count(case: str) -> None:
    """Plate and boss, right above and below the sleeve's hole. The boss goes up to a web under the cover, where the
    plate cannot; both end above the crutch."""
    built = flat_kit(case)
    parts, tabs = _parts(built), built.kit.tabs
    assert tabs is not None and tabs.plate is not None
    pod = built.layout.pod
    for label, over, under in (("WM-R", tabs.plate.over_m, tabs.plate.under_m),
                               ("WM-RT", tabs.plate.boss_over_m, tabs.plate.boss_under_m)):
        part = parts[label]
        hole = max(part.outline.inner_wires(), key=lambda w: w.edges()[0].radius).edges()[0]
        x, z, radius = hole.arc_center.X, hole.arc_center.Y, hole.radius
        above = _span(part.outline, x, z + radius + 1e-6)
        below = _span(part.outline, x, z - radius - 1e-6)
        assert above[1] - (z + radius) == pytest.approx(over, abs=2e-6)
        assert (z - radius) - below[0] == pytest.approx(under, abs=2e-6)
        assert below[0] > 0.5 * T_M  # the crutch's top
        outer_y = part_solid(part, S).bounding_box().max.Y
        room = pod.height_m / 2 - pod.corner_radius_m + math.sqrt(
            pod.corner_radius_m**2 - max(0.0, outer_y - (pod.width_m / 2 - pod.corner_radius_m)) ** 2)
        assert above[1] + COVER_M + WEB_M <= room + 1e-9
    assert tabs.plate.boss_over_m > tabs.plate.over_m + 0.004


@pytest.mark.parametrize("case", list(FLAT_CASES))
def test_the_cleats_stand_in_their_corners(case: str) -> None:
    """Each touches the sheet it is glued on over its whole face, and a former over its whole end."""
    built = flat_kit(case)
    shapes = solids(built, ("WM-", "F-"))
    for label, cleat in ((k, v) for k, v in shapes.items() if k[:5] in ("WM-RC", "WM-LC")):
        side = 1.0 if label[3] == "R" else -1.0
        box = cleat.bounding_box()
        assert T_M - 1e-9 <= box.size.X <= 0.006 + 1e-9
        outward = cleat.moved(bd.Location((0.0, side * 1e-4, 0.0)))
        under = [shapes[name] for name in (f"WM-{label[3]}", f"WM-{label[3]}T")]
        glued = max(common_m3(outward, shape) for shape in under)
        assert glued == pytest.approx(box.size.X * box.size.Z * 1e-4, rel=1e-3), label
        ends = [max(common_m3(cleat.moved(bd.Location((step, 0.0, 0.0))), shape) for name, shape in shapes.items()
                    if name.startswith("F-")) for step in (1e-4, -1e-4)]
        assert max(ends) == pytest.approx(box.size.Y * box.size.Z * 1e-4, rel=1e-3), label


def _pairs(shapes: dict[str, bd.Shape]) -> Iterator[tuple[str, str]]:
    return itertools.combinations(shapes, 2)


def _is_mitre(a: str, b: str) -> bool:
    """Two wing tubes from opposite sides, or a tube and the other side's half of the wrap, which are cut to one line in
    the middle of the pod."""
    sides = {label[3] for label in (a, b) if label[:2] in ("SK", "SP")}
    return sides == {"R", "L"} or (len(sides) == 1 and "OW-1" in (a[:4], b[:4]))


@pytest.mark.parametrize(("case", "station", "has_contents"), [
    *((case, station, False) for case, station in EVERY_STATION),
    *((case, FLAT_CASES[case].balanced, True) for case in FLAT_CASES)])
def test_flat_wing_box_parts_do_not_overlap(case: str, station: float, has_contents: bool) -> None:
    """Every pair of solids in the pod of which one belongs to the wing's joint: plates, cleats, tubes, wrap, and the
    formers that hold them; with the battery and the avionics in the pod too."""
    built = flat_kit(case, station, has_contents)
    shapes = solids(built, BOX_PREFIXES)
    joint = {label for label in shapes if label.startswith(("WM-", "CD-", "SK-", "SP-", "PN-", "OW-"))}
    joint |= {p.label for p in _fore_sheets(built)}
    clashes = {(a, b): common_m3(shapes[a], shapes[b]) for a, b in _pairs(shapes)
               if (a in joint or b in joint) and not _is_mitre(a, b)}
    assert {pair: v for pair, v in clashes.items() if v > CLASH_M3} == {}
    for item in (c for c in built.components if c.is_internal):
        inside = {label: common_m3(shapes[label], item.solid()) for label in joint | {"C-1", "C-1a", "C-1b"}
                  if label in shapes}
        assert {label: v for label, v in inside.items() if v > CLASH_M3} == {}, item.name


@pytest.mark.parametrize(("case", "station"), EVERY_STATION)
def test_the_wing_box_stays_inside_the_pods_skin(case: str, station: float) -> None:
    """Plates, cleats and formers inside the cover; the sleeves end at the pod's side."""
    built = flat_kit(case, station)
    pod = built.layout.pod
    start, end = pod.constant_section_m
    section = pod.full_section.inset(COVER_M)
    inner = PodShape(2 * section.half_width_m, 2 * section.half_height_m, section.corner_radius_m, pod.length_m)
    room, skin = pod_solid(inner), pod_solid(pod)
    for label, shape in solids(built, ("WM-", "CD-", "F-")).items():
        box = shape.bounding_box()
        if box.min.X >= start and box.max.X <= end:
            assert shape.volume - common_m3(shape, room) < CLASH_M3, label
    for label, shape in solids(built, ("SK-",)).items():
        assert shape.volume - common_m3(shape, skin) < CLASH_M3, label


@pytest.mark.parametrize(("case", "has_contents"), [(c, h) for c in FLAT_CASES for h in (False, True)])
def test_no_web_is_under_the_kits_minimum(case: str, has_contents: bool) -> None:
    """Shrunk by just under a millimetre all round, a part of the box stays in one piece with as many holes: nowhere is
    it narrower than 2 mm."""
    built = flat_kit(case, None, has_contents)
    names = {f"WM-{side}{kind}" for side in "RL" for kind in ("", "T")}
    x0 = part_solid(_parts(built)["WM-R"], S).bounding_box()
    for part in built.kit.parts:
        x = part.location.position.X
        is_held = part.family == "former" and "U" in part.label and x0.min.X - 1e-9 <= x < x0.max.X
        if part.label not in names and not is_held:
            continue
        shrunk = bd.offset(part.outline, amount=-(0.5 * WEB_M - 1e-5)).faces()
        assert len(shrunk) == 1, part.label
        assert len(shrunk[0].inner_wires()) == len(part.outline.inner_wires()), part.label


@pytest.mark.parametrize("case", list(FLAT_CASES))
def test_the_upper_side_stringers_stop_at_the_box(case: str) -> None:
    """They would run through the plates and the wing's tubes. The four below go on past it, and the two in the top
    but for a hatch over the box's middle. On the foam aircraft the boards behind its belly pad take the place of the two
    at the sides below."""
    built = flat_kit(case)
    box = part_solid(_parts(built)["WM-R"], S).bounding_box()
    middle = 0.5 * (box.min.X + box.max.X)
    crossing = {re.match(r"ST-\d", s.label)[0] for s in built.kit.linear
                if s.kind == "stringer" and s.start_m[0] < middle < s.end_m[0]}
    is_open = any(h.lid_m[0] < middle < h.lid_m[1] for h in built.kit.hatches)
    below = (6, 7) if case == "g1_epp_hand" else (5, 6, 7, 8)
    assert crossing == {f"ST-{k}" for k in (below if is_open else (2, 3, *below))}
    for name in ("ST-1", "ST-4"):
        pieces = [s for s in built.kit.linear if s.label.startswith(name)]
        ahead, behind = (max(s.end_m[0] for s in pieces if s.end_m[0] < middle),
                         min(s.start_m[0] for s in pieces if s.start_m[0] > middle))
        strip = 0.006  # the cover's, against the box's outer faces; a kit may have a longer sheet in front
        front = box.min.X - (0.030 if "CD-R4" in _parts(built) else strip)
        assert front - 0.001 < ahead <= front + 1e-9
        assert box.max.X + strip - 1e-9 <= behind < box.max.X + strip + 0.001


def test_a_crutch_in_two_pieces_is_doubled_from_below() -> None:
    """On a pod 900 mm long g1_hand's crutch is longer than the bed. A doubler on top would stand in the plates and the
    wrap."""
    parts = _parts(flat_kit("g1_hand", None, False, PodShape.flat(0.1228, 0.1165, 0.900)))
    crutch, doubler = (part_solid(parts[label], S).bounding_box() for label in ("C-1a", "C-1-D1"))
    assert doubler.max.Z == pytest.approx(crutch.min.Z)


# ------------------------------------------------------------------------------------------------- the strength ---
@pytest.mark.parametrize(("case", "station", "has_contents"), [
    *((case, station, False) for case, station in EVERY_STATION),
    *((case, FLAT_CASES[case].balanced, True) for case in FLAT_CASES)])
def test_every_ratio_is_at_most_one(case: str, station: float, has_contents: bool) -> None:
    ratios = _ratios(flat_kit(case, station, has_contents))
    assert max(ratios.values()) <= 1.0, {name: r for name, r in ratios.items() if r > 1.0}
    assert min(ratios.values()) > 0.0


def test_every_link_of_the_load_path_has_a_check_or_a_line() -> None:
    """Task 7b's table of links, by number: what carries the wing in the pod is checked on a flat kit or named on its
    build sheet."""
    ratios = _ratios(flat_kit("g1"))
    checked = {4: "plate bearing on the sleeve", 5: "plate under the sleeve", 6: "plate over the sleeve",
               7: "sleeve boss's glue", 10: "plate across the wing bolt's hole", 11: "plate across the sleeve's hole",
               12: "second tab sheet's glue", 13: "fore tab bearing", 14: "former over the tab",
               15: "pin former under the tab", 20: "pin former bent along the pod", 21: "wing bolt, pulled and sheared"}
    assert set(checked.values()) <= set(ratios)
    assert {"fore tab's glue in its slot, along the pod", "fore former bent along the pod", "fore cleat's glue",
            "pin cleat's glue", "fore tab's shoulders, along the pod", "pin tab's glue in its slot, along the pod",
            "plate bent sideways at the wing bolt", "plate beside the sleeve, along the pod",
            "plate ahead of the sleeve", "plate across the pin's hole",
            "fore former's glue to the cover"} <= set(ratios)
    assert sum(name.startswith("cover beside the fore former") for name in ratios) == 2
    said = " | ".join(flat_wing_box.NOT_CHECKED)
    for link in ("ribs where they bear on the spar", "glue of the sleeves", "formers the plates only pass through",
                 "bending of the formers", "between a former's own sheets", "the formers' glue to the crutch",
                 "the balsa cover away from",
                 "tubes' extra bending fore and aft", "fatigue", "23.349(b)", "nose-first crash",
                 "balsa sides folding beside an open hatch"):
        assert link in said
    assert said.count("|") + 1 == len(flat_wing_box.NOT_CHECKED) == 15
    note = flat_kit("g1").kit.notes[0]
    assert all(line in note for line in flat_wing_box.NOT_CHECKED)


# The unsymmetrical case (lift N, torque and roll N m), the worst one along the pod (x N, yaw N m). Lengths in mm, read
# off the drawn parts: the wood over the sleeve, from tab to tab, from the fore tab to the sleeve, between the plates,
# the fore tab's height and its shoulders'.
# Task 17b re-pins: g1 (closed design regenerated, 2026-12-29) lift 173.3 -> 136.56, torque 1.43 -> 1.57, roll 9.20 ->
# 8.01, x 5.2 -> 6.50, yaw 4.55 -> 6.29, over 12.11 -> 11.97, gap 96.7 -> 77.96, sleeve 15.6 -> 16.64, tab 12.93 ->
# 14.87; g1_hand (gust cap) lift 326.3 -> 212.20, torque 9.16 -> 8.57, roll 28.86 -> 18.36, yaw 26.4 -> 24.62, over
# 29.88 -> 19.99, gap 230.2 -> 223.52, sleeve 23.7 -> 21.18, sheets 3 -> 2, tab 31.46 -> 24.58, shoulders 10.16 -> 9.78.
HAND: Final[dict[str, dict[str, float]]] = {
    "g1": {"lift": 136.56, "torque": 1.57, "roll": 8.01, "x": 6.50, "yaw": 6.29, "over": 11.97, "gap": 77.96,
           "sleeve": 16.64, "span": 104.0, "sheets": 1, "tab": 14.87, "shoulders": 8.07},
    "g1_hand": {"lift": 212.20, "torque": 8.57, "roll": 18.36, "x": 0.0, "yaw": 24.62, "over": 19.99, "gap": 223.52,
                "sleeve": 21.18, "span": 112.8, "sheets": 2, "tab": 24.58, "shoulders": 9.78}}


@pytest.mark.parametrize("case", list(HAND))
def test_the_ratios_by_hand(case: str) -> None:
    """The loads and the lengths typed in, the ratios worked here from them (N, mm, MPa; safety factor 1.5)."""
    h, ratios = HAND[case], _ratios(flat_kit(case))
    side = h["lift"] / 2 + h["roll"] * 1e3 / h["span"]
    fore = (side * (h["gap"] - h["sleeve"]) + h["torque"] * 1e3 / 2) / h["gap"]
    assert ratios["fore tab bearing"] == pytest.approx(fore / (6 * 3 * h["sheets"]) * 1.5 / 15, rel=0.01)
    assert ratios["fore tab shear"] == pytest.approx(1.5 * fore / (6 * h["tab"]) * 1.5 / 7, rel=0.01)
    # the wood just ahead of the sleeve's hole passes on what the fore tab holds
    assert ratios["plate over the sleeve"] == pytest.approx(fore / (3 * h["over"]) * 1.5 / 7, rel=0.01)
    along = h["x"] / 2 + h["yaw"] * 1e3 / h["span"]
    # 8 mm from the slot's inner side to the cover; strips as high as the shoulders and 8 mm more on either side
    bent = 6 * along * 8 / ((h["shoulders"] + 16) * (3 * h["sheets"]) ** 2)
    assert ratios["fore former bent along the pod"] == pytest.approx(bent * 1.5 / 23.44, rel=0.01)
    glue = along / (h["tab"] * 3 * h["sheets"])  # the outer side of the tab alone
    assert ratios["fore tab's glue in its slot, along the pod"] == pytest.approx(glue * 1.5 / 3.723, rel=0.01)
    pin = along / (1 + h["sheets"])  # by thickness; 5 mm to the cover, 8 mm of shoulders
    assert ratios["pin former bent along the pod"] == pytest.approx(6 * pin * 5 / (18 * 9) * 1.5 / 23.44, rel=0.01)


def test_the_peak_side_is_the_plates_own_statics() -> None:
    """300 random plates, a beam on its two tabs with the sleeve's push and the pin's pair on it: both plates, the pair
    either way round, the pin behind the sleeve or ahead of it. The shear on the plane just ahead of the sleeve is what
    the fore tab holds; the one just behind has the rest of the push."""
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        gap, span = rnd.uniform(0.05, 0.4), rnd.uniform(0.06, 0.3)
        sleeve = rnd.uniform(0.05, 0.6) * gap
        is_ahead = rnd.random() < 0.2
        lever = rnd.uniform(0.05, 0.95) * (-sleeve if is_ahead else gap - sleeve)
        case = JointCase("x", rnd.uniform(-900.0, 900.0), rnd.uniform(-20.0, 20.0), rnd.uniform(-60.0, 60.0))
        for way in (checks.UP, checks.DOWN):
            worst = 0.0
            for side, turn in itertools.product((1.0, -1.0), (1.0, -1.0)):
                pair = turn * case.torque_nm / 2.0 / lever  # with the push at the sleeve, against it at the pin
                push = way * (case.lift_n / 2.0 + side * case.roll_nm / span) + pair
                aft = (push * sleeve - pair * (sleeve + lever)) / gap  # the tabs' reactions, against the push
                fore = push - pair - aft
                worst = max(worst, fore, push - fore)
            places = checks.SleevePlaces(gap, sleeve, lever)
            assert checks.sleeve_planes_n(case, way, span, places) == pytest.approx(worst, rel=1e-9, abs=1e-9)
            wood = checks.least_wood_m((case,), way, span, places, S)
            assert wood == pytest.approx(worst * 1.5 / (0.003 * 7e6), rel=1e-9, abs=1e-12)


def test_up_and_down_count_against_their_own_wood() -> None:
    places = checks.SleevePlaces(0.1, 0.02, 0.05)  # the fore tab takes 0.8
    down_only = JointCase("down", -300.0, 0.0, 0.0)
    assert checks.sleeve_planes_n(down_only, checks.UP, 0.1, places) == 0.0
    assert checks.sleeve_planes_n(down_only, checks.DOWN, 0.1, places) == pytest.approx(0.8 * 150.0)
    rolled = JointCase("rolled", 100.0, 0.0, 10.0)  # 50 +- 100 N: one plate up 150, the other down 50
    assert checks.sleeve_planes_n(rolled, checks.UP, 0.1, places) == pytest.approx(0.8 * 150.0)
    assert checks.sleeve_planes_n(rolled, checks.DOWN, 0.1, places) == pytest.approx(0.8 * 50.0)


# ------------------------------------------------------------------------------------------- it reads the parts ---
def _box_parts(built: FlatKit, components: Sequence[PlacedComponent] = ()) -> tuple[ChosenBox, tuple[KitPart, ...]]:
    loads = plate_loads(built.sizing, S)
    chosen = choose_box(built.sizing, built.layout, built.kit.spar, components, S, loads)
    return chosen, fuselage_parts(built.layout, built.kit.spar, components, S, loads=loads, box=chosen.box)


def test_the_check_reads_the_formers_as_cut() -> None:
    """A battery across the former behind the pin leaves it less wood beside the plates' tabs."""
    built = flat_kit("g1")
    pin_x = part_solid(_parts(built)["WM-R"], S).bounding_box().max.X
    battery = PlacedComponent("battery", "box", 0.5, (0.05, 0.0763, 0.0802), (pin_x, 0.0, 0.0))
    chosen, _ = _box_parts(built, (battery,))
    whole = built.kit.tabs
    assert whole is not None and whole.pin_former is not None and chosen.geometry.pin_former is not None
    # from the tab's inner side to the battery's opening, 5 mm beside it, and the 2 mm web outside
    inner = 0.057 - COVER_M - WEB_M - T_M - (0.0763 / 2 + 0.005)
    assert chosen.geometry.pin_former.posts_m == pytest.approx(inner + WEB_M, abs=1e-6)
    assert whole.pin_former.posts_m > chosen.geometry.pin_former.posts_m + 0.003  # only the bolts' hatch is cut in it


@dataclasses.dataclass(frozen=True)
class Fault:
    """A part cut wrong, and what must notice."""

    label: str
    cut: tuple[float, float, float, float]  # taken away, in shares of the part's box
    check: Optional[str]  # None: the kit says that it could not be checked


FAULTS: Final[dict[str, Fault]] = {
    "no fore tab": Fault("WM-R", (0.0, 0.0, 0.012, 1.0), None),
    "a second sheet without its tab": Fault("WM-LT", (0.0, 0.0, 0.05, 1.0), None),
    "a boss cut off above the sleeve": Fault("WM-RT", (0.0, 0.80, 1.0, 1.0), "plate over the sleeve"),
    "a plate cut off below the sleeve": Fault("WM-L", (0.0, 0.0, 0.5, 0.16), "plate under the sleeve")}


@pytest.mark.parametrize("fault", list(FAULTS))
def test_a_part_that_is_cut_wrong_is_noticed(fault: str) -> None:
    """The checks read the kit's own parts, not the plan they were cut from."""
    built, wrong = flat_kit("g1"), FAULTS[fault]
    part = _parts(built)[wrong.label]
    box = part.outline.bounding_box()
    x0, y0, x1, y1 = wrong.cut
    gone = rect_face(box.min.X + x0 * box.size.X, box.min.Y + y0 * box.size.Y, box.min.X + x1 * box.size.X,
                     box.min.Y + y1 * box.size.Y)
    left = max(part.outline.cut(gone).faces(), key=lambda f: f.area)
    parts = tuple(dataclasses.replace(p, outline=left) if p.label == wrong.label else p for p in built.kit.parts)
    report = _reported(built, parts=parts).side_plates
    assert report is not None and not report.is_ready
    assert (wrong.check or "could not be checked") in report.fault


def _reported(built: FlatKit, scale: float = 1.0, components: Sequence[PlacedComponent] = (), **changes: object):
    """The kit's report made again, on changed parts or loads."""
    loads = plate_loads(built.sizing, S)
    chosen = choose_box(built.sizing, built.layout, built.kit.spar, (), S, loads)
    cases = tuple(JointCase(c.name, *(scale * v for v in dataclasses.astuple(c)[1:])) for c in chosen.cases)
    bare = dataclasses.replace(built.kit, notes=(), side_plates=None, tabs=None, **changes)
    return with_box_report(bare, built.layout, dataclasses.replace(chosen, cases=cases), components, loads, S)


def test_a_kit_that_is_too_weak_names_every_failing_check() -> None:
    kit = _reported(flat_kit("g1"), scale=1.6)
    assert kit.side_plates is not None and not kit.side_plates.is_ready
    fault = kit.side_plates.fault or ""
    assert "Do not build or fly this kit" in fault and kit.notes[0].startswith(fault)
    # 1.6 x 0.86, 0.91 and 0.66
    for name in ("fore tab bearing", "plate over the sleeve", "fore former bent along the pod"):
        assert name in fault
    assert "plate ahead of the sleeve" not in fault  # 0.39
    assert fault.index("plate over the sleeve") < fault.index("fore tab bearing")  # the worst first


def test_one_more_sheet_is_the_cure() -> None:
    """The lightest former that carries the tabs: with a sheet fewer one check fails. (Until Task 13e fix round 2 this
    also refused g1_hand far aft on a short flat pod: hand launch on a flat balsa pod is no product path.)"""
    for case, count in FORE_SHEETS.items():
        built = flat_kit(case)
        if count == 1:
            continue
        cases = joint_cases(built.sizing, built.layout, built.kit.spar, S)
        box = dataclasses.replace(_box_parts(built)[0].box, former_sheets=count - 1)
        parts = fuselage_parts(built.layout, built.kit.spar, (), S, loads=plate_loads(built.sizing, S), box=box)
        geometry = flat_wing_box.flat_geometry(built.layout, built.kit.spar, S, parts, box)
        assert not passes(checks.flat_tab_checks(geometry, cases, S))


# --------------------------------------------------------------------------------------------- how it goes together ---
def _moves(built: FlatKit) -> tuple[joint_assembly.Move, ...]:
    chosen, _ = _box_parts(built)
    mount = wing_box_mount(built.layout, built.kit.spar, S, chosen.box)
    return joint_assembly.steps(built.kit.parts, built.kit.tubes, mount, built.kit.wing_bolt,
                                built.layout.pod.height_m, S)


@pytest.mark.parametrize(("case", "station"), [*EVERY_STATION, *((c, FLAT_CASES[c].balanced) for c in FLAT_CASES)])
def test_the_joint_can_be_put_together_and_taken_apart(case: str, station: float) -> None:
    """Every part of the box comes in along a straight line past what is there, checked here apart from the kit's own
    look at it: the solids moved out by 1 to 60 mm on the way meet nothing."""
    built = flat_kit(case, station)
    shapes, placed = solids(built, BOX_PREFIXES), set()
    seen: list[str] = []
    for move in _moves(built):
        total = math.hypot(*move.away_m)
        labels = {k for k in shapes if k in move.labels or (k.startswith("OW-1") and "OW-1" in move.labels)}
        for out in (o for o in (0.001, 0.0025, 0.007, 0.018, 0.035, 0.060) if o < total):
            by = bd.Location(tuple(c * out / total for c in move.away_m))
            for label, other in itertools.product(labels, placed - labels):
                if not _is_mitre(label, other):
                    assert common_m3(shapes[label].moved(by), shapes[other]) <= CLASH_M3, (label, other, out)
        placed |= labels
        seen += [label for label in move.labels if label not in seen]
    wing_box = {label for label in shapes if label.startswith(("WM-", "CD-", "SK-", "SP-", "PN-"))}
    assert wing_box <= set(seen)


@pytest.mark.parametrize("case", list(FLAT_CASES))
def test_the_wings_come_off_with_the_battery_out(case: str) -> None:
    """The bolts need their own length inside the pod. With the battery beside the plates there is less than that."""
    built = flat_kit(case, None, True)
    note = next(n for n in built.kit.notes if n.startswith("Order of assembly"))
    lids = ", ".join(hatch.label for hatch in built.kit.hatches)
    assert f"To take the wings off, take off {lids}, take the battery out, undo the two bolts and pull" in note
    order = [note.index(text) for text in
             ("glue the mitre", "slide WM-R", "onto both plates from behind", "onto the fore tabs", "onto the aft tabs",
              "in their corners", "let the box down", "right wing on", "wing bolts", "put the battery in last")]
    assert order == sorted(order)


def test_a_part_that_cannot_reach_its_place_is_reported() -> None:
    """The avionics beside the wing bolts, and a wrap that is longer than the room between the plates."""
    built = flat_kit("g1")
    bolt = built.kit.wing_bolt
    bay = PlacedComponent("avionics_bay", "box", 0.2, (0.05, 0.070, 0.02), (bolt.plate_x_m, 0.0, bolt.plate_z_m))
    fault = _reported(built, components=(bay,)).side_plates.fault or ""
    assert "the wing bolt of WM-R cannot be reached from outside: avionics_bay in its way out" in fault
    battery = dataclasses.replace(bay, name="battery")  # it comes out first
    fault = _reported(built, components=(battery,)).side_plates.fault or ""
    assert "the battery cannot be taken out" in fault and "wing bolt" not in fault  # it is wider than this opening
    # Task 17b: g1's wrap has far more room between the plates on its regenerated joint (it had 1 mm, and a lap 3 mm
    # longer was too long): each lap is made longer by half the room, and 1 mm more
    inner = [part_solid(_parts(built)[label], S).bounding_box() for label in ("WM-RT", "WM-LT")]
    room_m = (inner[0].min.Y - inner[1].max.Y) - 2 * built.kit.overwrap.lap_m
    long = dataclasses.replace(built.kit.overwrap, lap_m=built.kit.overwrap.lap_m + room_m / 2 + 0.001)
    fault = _reported(built, overwrap=long).side_plates.fault or ""
    assert "WM-RT cannot get to its place: OW-1 is in the way" in fault


# ------------------------------------------------------------------------------------------------ the pod's size ---
@pytest.mark.parametrize("case", list(FLAT_CASES))
def test_the_least_width_is_the_narrowest_that_builds(case: str) -> None:
    """At the width the joint asks for the wrap fits between the second sheets with 1 mm to spare; at 1 mm less it just
    fits, and half a millimetre narrower it does not."""
    flat, (sizing, bom) = FLAT_CASES[case], closed_design(case)
    joint = wing_joint_of(flat_design(sizing, bom, flat.pod, flat.balanced))
    assert joint is not None
    for less_m, spare_m in ((0.0, 0.001), (0.001, 0.0), (0.0015, None)):
        pod = PodShape.flat(least_pod_width_m(joint) - less_m, flat.pod.height_m + 0.0005, flat.pod.length_m)
        design = flat_design(sizing, bom, pod, flat.balanced)
        layout = flat_layout(design, bom, flat.balanced)
        spar = wing_spar_choice(design, layout, load_airfoil(layout.airfoil), S, fit_overwrap=False)
        loads = plate_loads(design, S)
        chosen = choose_box(design, layout, spar, (), S, loads)
        if spare_m is not None:
            wrap = wing_box_overwrap(layout, spar, loads, S)
            parts = {p.label: p for p in fuselage_parts(layout, spar, (), S, loads=loads, box=chosen.box)}
            inner = [part_solid(parts[label], S).bounding_box() for label in ("WM-RT", "WM-LT")]
            assert (inner[0].min.Y - inner[1].max.Y) - 2 * wrap.lap_m == pytest.approx(spare_m, abs=1e-9)
        else:
            with pytest.raises(OverwrapGap):
                wing_box_overwrap(layout, spar, loads, S)


@pytest.mark.parametrize("case", list(FLAT_CASES))
def test_the_avionics_pass_under_the_box(case: str) -> None:
    """5 mm between the bay and the lowest part of the box, and the floor the packer is given is that part."""
    built = flat_kit(case)
    chosen, _ = _box_parts(built)
    floor = wing_box_floor_m(built.layout, built.kit.spar, S, plate_loads(built.sizing, S), box=chosen.box)
    lowest = min(shape.bounding_box().min.Z for shape in solids(built, ("WM-", "SK-", "OW-")).values())
    assert floor == pytest.approx(lowest, abs=2e-4) and floor <= lowest + 1e-9
    bay_top = -built.layout.pod.height_m / 2 + 0.0065 + 0.005 + 0.040
    assert floor - bay_top >= 0.005


def test_a_pod_too_low_for_the_wood_under_the_sleeve_says_by_how_much() -> None:
    """g1_hand's sleeve, pushed down by a wingtip on the ground, needs about 1 mm more than a 102 mm pod. Task 17b
    re-pin (gust cap): its 22 mm sleeve now fits a pod as low as 104 mm; the pod asked for here is 102.0 mm (was
    114.5 mm, its contents' height, when its sleeve was 24 mm)."""
    with pytest.raises(KitUnavailable, match="reach down to the crutch: the pod is 102.0 mm high and would have to "
                                             "be at least 0.8 mm higher"):
        flat_kit("g1_hand", None, False, PodShape.flat(0.1228, 0.1020, 0.780))


def test_a_wing_box_off_the_full_section_says_by_how_much() -> None:
    sizing, bom = closed_design("g1_hand")
    pod = PodShape.flat(0.1228, 0.1165, 0.687)
    design = flat_design(sizing, bom, pod, 0.30)
    with pytest.raises(WingBoxOffSection) as caught:
        layout = flat_layout(design, bom, 0.10)
        build_kit(design, layout, load_airfoil(layout.airfoil), (), S)
    exc = caught.value
    assert exc.cause == WING_BOX_OFF_SECTION_CAUSE and exc.section_end_m == pytest.approx(0.80 * 0.687)
    assert 0.2 < exc.aft_m < exc.section_end_m and "x = 172 to 550 mm" in str(exc)
    for clone in (copy.deepcopy(exc), pickle.loads(pickle.dumps(exc))):
        assert isinstance(clone, WingBoxOffSection) and str(clone) == str(exc)
        assert (clone.aft_m, clone.section_end_m) == (exc.aft_m, exc.section_end_m)
    tube = S.tubes[3]
    lead = all_refused([(tube, KitUnavailable("another")), (tube, exc)])
    assert isinstance(lead, WingBoxOffSection) and lead.aft_m == exc.aft_m and "another" in str(lead)


def test_a_wing_box_behind_the_full_section_names_where_it_ends() -> None:
    sizing, bom = closed_design("g1")
    pod = FLAT_CASES["g1"].pod
    with pytest.raises(WingBoxOffSection) as caught:
        flat_design(sizing, bom, pod, 0.70)
    assert caught.value.aft_m > caught.value.section_end_m == pytest.approx(0.80 * 0.687)


# ------------------------------------------------------------------------------------------- the books, the files ---
@pytest.mark.parametrize("case", list(FLAT_CASES))
def test_new_parts_are_booked_as_fuselage_mass(case: str) -> None:
    built = flat_kit(case)
    booked = {e.item.name: sizing_key(e.kind, e.family_or_role, e.item.name) for e in kit_mass_entries(built.kit, S)}
    new = [label for label in booked if label.startswith("WM-") or label[-2:] in ("U2", "U3")]
    assert len(new) >= 8 and {booked[label] for label in new} == {"fuselage"}
    masses = {item.name: item.mass_kg for item in kit_mass_items(built.kit, S)}
    second = _parts(built)["WM-RT"]
    assert masses["WM-RT"] == pytest.approx(second.outline.area * T_M * 680.0)


@pytest.mark.parametrize("case", ["g1", "g1_hand"])
def test_the_build_sheet_says_how_to_make_it_and_what_is_unproven(case: str, tmp_path: Path) -> None:
    built = flat_kit(case)
    files = export_kit(built.kit, S, tmp_path)
    text = next(tmp_path.rglob("build_sheet.md")).read_text(encoding="utf-8")
    assert files is not None and (NOT_READY_BANNER in text) is (case == "g1_hand")  # its boom is held too weakly
    # the bags; the wings weigh the rest. Task 17b re-pins: g1 19.7 -> 15.6 kg (closed design regenerated, 2026-12-29),
    # g1_hand 37.0 -> 23.5 kg (gust cap)
    limit_kg = {"g1": 15.6, "g1_hand": 23.5}[case]
    for words in ("glue WM-RT on the inner face of WM-R",
                  "every check made here passes, the tightest at", "Order of assembly",
                  "this wing has one tube and a pin, and the pod's side of it is unproven",
                  f"{limit_kg} kg in all",
                  "second sheet of the fore tab with the socket boss, inner face of `WM-R`", "on a straight jig"):
        assert words in text, words
    assert ("Glue F-03U2 to the front face of F-03U" in text) == (case == "g1_hand")  # its one extra sheet (gust cap)
    placed = {p.part.label for sheet in nest(built.kit.parts, S).values() for p in sheet}
    assert {p.label for p in built.kit.parts} == placed


def test_a_round_pods_box_ignores_what_only_a_flat_one_has(g1_kit_inputs: tuple) -> None:
    """Task 17b: g1's kit inputs are on its flat pod now; its layout is put on the round pod of the same equivalent
    diameter (a round pod's wing box is still drawn for its CAD)."""
    flat_layout_, _, spar, settings = g1_kit_inputs
    pod = flat_layout_.pod
    layout = dataclasses.replace(flat_layout_, pod=PodShape.round_pod(pod.equivalent_diameter_m, pod.length_m))
    assert layout.pod.is_round
    plain = wing_box_mount(layout, spar, settings)
    assert wing_box_mount(layout, spar, settings, WingBox(former_sheets=3, wood_under_m=0.02)) == plain
    assert plain.keel_m is None and plain.tab_sheets == plain.former_sheets == 1
