"""Task 8b's review, on real flat kits of the four Group 1 references: a closed pod holds its battery and hides its wing
bolts, so its kit is not ready; every fuselage part has its place in the order of assembly; no sheet is stepped over;
and the checks count the former's wood. (The sandbag note: `test_wing_load_test`.)"""

import dataclasses
import math
import random
import re
from pathlib import Path
from typing import Final

import build123d as bd
import pytest

from src.tools.fabrication.refusals import KitUnavailable

from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication import flat_wing_box, joint_access, joint_assembly
from src.tools.fabrication.flat_box_checks import flat_checks
from src.tools.fabrication.flat_wing_box import choose_box, with_box_report
from src.tools.fabrication.joint_scene import Scene, way_in
from src.tools.fabrication.kit import Kit, KitPart, part_solid
from src.tools.fabrication.kit_export import NOT_READY_BANNER, export_kit
from src.tools.fabrication.rib_outline import rect_face
from src.tools.fabrication.tubes import plate_loads
from src.tools.fabrication.wing_joint_loads import joint_cases
from tests.pod_fixtures import FLAT_CASES, FlatKit, S, flat_kit

SEED: Final[int] = 83
RANDOM_CASES: Final[int] = 300
CASES: Final[list[str]] = list(FLAT_CASES)


def _reported(built: FlatKit, more: tuple[PlacedComponent, ...] = (), **changes: object) -> Kit:
    """The kit's report made again on changed parts, or with `more` components."""
    loads = plate_loads(built.sizing, S)
    chosen = choose_box(built.sizing, built.layout, built.kit.spar, (), S, loads)
    bare = dataclasses.replace(built.kit, notes=(), side_plates=None, tabs=None, **changes)
    return with_box_report(bare, built.layout, chosen, (*built.components, *more), loads, S)


def _note(kit: Kit, has: str) -> str:
    return next(note for note in kit.notes if has in note)


# -------------------------------------------------------------------------------------- the battery and the bolts ---
@pytest.mark.parametrize("case", CASES)
def test_a_pod_without_an_opening_holds_its_battery_and_its_wings(case: str) -> None:
    built = flat_kit(case, None, True)
    fault = (_closed(built).side_plates.fault or "")
    assert "the battery cannot be taken out or put in: the pod's top is closed" in fault
    for side in "RL":
        assert f"the wing bolt of WM-{side} cannot be reached from outside: the pod's top is closed" in fault


def _closed(built: FlatKit) -> Kit:
    """The kit as it was before it had hatches."""
    return _reported(built, hatches=())


def _gps(x_m: float, over_top_m: float, pod_height_m: float) -> PlacedComponent:
    """A puck of 68 x 68 x 16 mm with its underside this far over the pod's top."""
    return PlacedComponent("gps", "box", 0.05, (0.068, 0.068, 0.016), (x_m, 0.0, pod_height_m / 2 + over_top_m + 0.008),
                           False)


@pytest.mark.parametrize("case", CASES)
def test_the_battery_needs_its_own_height_under_the_gps(case: str) -> None:
    """The puck half over the battery's front: 105 mm up, as on its mast, the battery comes out whole under it and goes
    sideways; at the battery's height less 1 mm it does not."""
    built = flat_kit(case, None, True)
    battery, high = next(c for c in built.components if c.name == "battery"), built.layout.pod.height_m
    tall = battery.size_m[2] + joint_access.ABOVE_POD_M
    assert tall < 0.105
    for up, is_free in ((0.105, True), (tall + 0.001, True), (tall - 0.001, False)):
        fault = _reported(built, (_gps(battery.x_min, up, high),)).side_plates.fault or ""
        assert ("the battery cannot be taken out or put in: gps is in the way" not in fault) is is_free, up


def test_a_lid_lifts_by_a_hands_thickness_and_a_mast_on_it_stops_it() -> None:
    built = flat_kit("g1", None, True)
    lid, high = built.kit.hatches[0], built.layout.pod.height_m
    for up, is_free in ((0.056, True), (0.054, False)):
        fault = _reported(built, (_gps(lid.lid_m[0], up, high),)).side_plates.fault or ""
        assert (f"the lid {lid.label} cannot be taken off: gps is in the way" not in fault) is is_free, up
    mast = PlacedComponent("gps_mast", "box", 0.0, (0.012, 0.012, 0.100), (lid.lid_m[0], 0.0, high / 2 + 0.055), False)
    fault = _reported(built, (mast,)).side_plates.fault or ""  # it is booked without a mass, and is there all the same
    assert f"the lid {lid.label} cannot be taken off: gps_mast is in the way" in fault


def test_the_banner_is_on_the_closed_pods_build_sheet(tmp_path: Path) -> None:
    export_kit(_closed(flat_kit("g1", None, True)), S, tmp_path)
    assert NOT_READY_BANNER in next(tmp_path.rglob("build_sheet.md")).read_text(encoding="utf-8")


# ----------------------------------------------------------------------------------------------- the order ---
@pytest.mark.parametrize("case", CASES)
def test_every_part_in_the_pod_has_its_step(case: str) -> None:
    """The other upper formers and both trays too, the trays before the box that would cover their way in."""
    built = flat_kit(case, None, True)
    note = _note(built.kit, "Order of assembly")
    uppers = [p.label for p in built.kit.parts if re.match(r"^F-\d+U", p.label)]
    for label in (*uppers, "P-battery", "P-avionics_bay", "WM-RC1", "WM-LT"):
        assert re.search(rf"\b{re.escape(label)}\b", note), label
    steps = [note.index(text) for text in ("glue the lower formers", "let P-battery", "let the box down",
                                           "glue the other upper formers", "once the stringers")]
    assert steps == sorted(steps)


def test_no_look_along_a_move_steps_over_a_sheet() -> None:
    """300 random moves: the looks are nowhere further apart than the thinnest sheet of the kit, the last of them where
    the move starts."""
    thinnest = min(sheet.thickness_m for sheet in S.sheets)
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        away = tuple(rnd.uniform(-0.12, 0.12) for _ in range(3))
        looks = [0.0, *(math.hypot(*by) for by in way_in(away))]
        assert looks[-1] == pytest.approx(math.hypot(*away))
        assert max(b - a for a, b in zip(looks, looks[1:])) < thinnest


def test_a_thin_sheet_across_a_long_move_is_found() -> None:
    """A 3 mm sheet slides 100 mm along its thickness, past another 53 mm away."""
    def sheet(label: str, z_m: float) -> KitPart:
        return KitPart(label, "former", rect_face(0.0, 0.0, 0.01, 0.01), bd.Location((0.0, 0.0, z_m)))
    parts = (sheet("F-01U", 0.0), sheet("F-02U", 0.053))
    moves = (joint_assembly.Move("", ("F-02U",)), joint_assembly.Move("", ("F-01U",), (0.0, 0.0, 0.1)))
    said = joint_assembly.blocked(moves, Scene(parts, (), (), (), S), (), ())
    assert said == ("F-01U cannot get to its place: F-02U is in the way",)


# ------------------------------------------------------------------------------------------------ the checks ---
def test_the_shoulders_count_only_where_the_former_has_wood() -> None:
    """The fore former cut away behind the plate's upper shoulder: the plate has nothing to push on there."""
    built = flat_kit("g1")
    whole = built.kit.tabs
    assert whole is not None and whole.flat is not None
    plate = next(p for p in built.kit.parts if p.label == "WM-R")
    slab, top = part_solid(plate, S).bounding_box(), plate.outline.bounding_box().max.Y
    tab_top = whole.tab_height_m + _tab_bottom(plate.outline)
    gone = rect_face(slab.min.Y - 0.003, tab_top + 0.0005, slab.max.Y, top)
    former = whole.fore_former
    parts = tuple(dataclasses.replace(p, outline=max(p.outline.cut(gone).faces(), key=lambda f: f.area))
                  if p.label == former else p for p in built.kit.parts)
    cut = _reported(built, parts=parts).tabs
    assert cut is not None and cut.flat is not None
    lost = top - tab_top - 0.0005
    assert whole.flat.fore.shoulder_m - cut.flat.fore.shoulder_m == pytest.approx(lost, abs=2e-5)
    assert whole.flat.fore.shoulder_m2 - cut.flat.fore.shoulder_m2 == pytest.approx(2 * lost * 0.003, rel=0.01)


def _tab_bottom(outline: bd.Face) -> float:
    x = outline.bounding_box().min.X + 1e-5
    line = bd.Edge.make_line((x, -1.0, 0.0), (x, 1.0, 0.0)).intersect(outline)
    pieces = line if isinstance(line, list) else [line]
    return min((edge @ share).Y for piece in pieces for edge in piece.edges() for share in (0.0, 1.0))


@pytest.mark.parametrize("case", CASES)
def test_the_bolts_nut_is_checked_on_the_root_rib(case: str) -> None:
    """By hand: the hexagon of the nut less the bolt's hole in the rib, under the greatest pull on one bolt."""
    built = flat_kit(case)
    cases = joint_cases(built.sizing, built.layout, built.kit.spar, S)
    ratios = {check.name: check.ratio for check in flat_checks(built.kit.tabs, cases, S)}
    flats, hole = {"M2.5": (5.0, 2.9), "M3": (5.5, 3.4)}[built.kit.wing_bolt.size_name]
    lean = math.sin(math.radians(built.layout.wing.dihedral_deg))
    pull = max(abs(c.side_n) + max(0.0, -c.lift_n) / 2 * lean for c in cases)
    seat = math.sqrt(3) / 2 * flats**2 - math.pi / 4 * hole**2
    assert ratios["root rib crushed by the bolt's nut"] == pytest.approx(pull / seat * 1.5 / 4.1, rel=0.12)
    punched = 2 * math.sqrt(3) * flats * 3.0
    assert ratios["root rib punched by the bolt's nut"] == pytest.approx(pull / punched * 1.5 / 7.0, rel=1e-3)
    said = " | ".join(flat_wing_box.NOT_CHECKED)
    assert "a wing pushed inwards" in said and "hold on its root rib" in said


# ------------------------------------------------------------------------------------------- the build sheet ---
def test_a_crashed_check_keeps_the_flat_pods_wrap_order(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The sleeve of a flat pod is wrapped before the plates go on, whether the check ran or not."""
    def crash(*_: object) -> None:  # a check that fails on the kit (the kit fix lane narrowed the catch to KitUnavailable)
        raise KitUnavailable("no")
    monkeypatch.setattr(flat_wing_box, "access_faults", crash)
    kit = _reported(flat_kit("g1"))
    export_kit(kit, S, tmp_path)
    text = next(tmp_path.rglob("build_sheet.md")).read_text(encoding="utf-8")
    assert "could not be checked" in text and "on a straight jig on the bench" in text
    assert "Insert the sockets through the side plates" not in text


def test_the_note_claims_no_more_than_was_checked() -> None:
    said = flat_kit("g1").kit.notes[0]
    assert "carries the wing" not in said
    # Task 17b re-pin (closed design regenerated, 2026-12-29): 0.91 -> 0.90 (fore former bent along the pod); Task 17a
    # (the one regeneration, 2026-12-30): 0.91
    assert "every check made here passes, the tightest at 0.91" in said
