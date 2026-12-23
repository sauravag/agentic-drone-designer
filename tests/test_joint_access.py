"""Task 8b's review, on real flat kits of the four Group 1 references: a closed pod holds its battery and hides its wing
bolts, so its kit is not ready; every fuselage part has its place in the order of assembly; no sheet is stepped over;
the checks count the former's wood; and the sandbag note cannot overload the wing."""

import dataclasses
import math
import random
import re
from pathlib import Path
from typing import Final

import build123d as bd
import pytest

from src.tools.fabrication import flat_wing_box, joint_assembly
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


def _reported(built: FlatKit, **changes: object) -> Kit:
    """The kit's report made again on changed parts."""
    loads = plate_loads(built.sizing, S)
    chosen = choose_box(built.sizing, built.layout, built.kit.spar, (), S, loads)
    bare = dataclasses.replace(built.kit, notes=(), side_plates=None, tabs=None, **changes)
    return with_box_report(bare, built.layout, chosen, built.components, loads, S)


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
    return _reported(built)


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
    def crash(*_: object) -> None:
        raise RuntimeError("no")
    monkeypatch.setattr(flat_wing_box, "flat_checks", crash)
    kit = _reported(flat_kit("g1"))
    export_kit(kit, S, tmp_path)
    text = next(tmp_path.rglob("build_sheet.md")).read_text(encoding="utf-8")
    assert "could not be checked" in text and "on a straight jig on the bench" in text
    assert "Insert the sockets through the side plates" not in text


def test_the_note_claims_no_more_than_was_checked() -> None:
    report = flat_kit("g1").kit.side_plates
    assert report is not None
    said = flat_wing_box._result_note(dataclasses.replace(report, fault=None))
    assert "carries the wing" not in said
    assert "every check made here passes, the tightest at 0.91" in said


# --------------------------------------------------------------------------------------------- the sandbags ---
def _bags(note: str) -> tuple[float, list[float]]:
    """(kg a bag, their places in m) as a reader takes them from the note."""
    found = re.search(r"3 bags of ([\d.]+) kg on each wing, their middles (\d+), (\d+) and (\d+) mm", note)
    assert found is not None, note
    return float(found[1]), [float(mm) / 1e3 for mm in found.groups()[1:]]


@pytest.mark.parametrize("case", CASES)
def test_the_sandbags_give_the_limit_and_no_more(case: str) -> None:
    """The bags as the note places them, against the kit's own lift: the same shear, the same moment in the middle of
    the pod, and at 300 random stations never a greater moment."""
    built = flat_kit(case)
    kg, places = _bags(_note(built.kit, "sandbags"))
    span, lift = built.layout.wing.semi_span_m, plate_loads(built.sizing, S).shear_n
    assert 3 * kg * 9.80665 == pytest.approx(lift, rel=2e-3)

    def bags_nm(y: float) -> float:
        return sum(kg * 9.80665 * max(0.0, place - y) for place in places)

    def lift_nm(y: float) -> float:
        x = y / span
        return 2 * lift * span / (3 * math.pi) * ((2 + x * x) * math.sqrt(1 - x * x) - 3 * x * math.acos(x))
    assert bags_nm(0.0) == pytest.approx(built.kit.spar.centre_moment_nm, rel=5e-3)
    rnd = random.Random(SEED)
    for y in (rnd.uniform(0.0, span) for _ in range(RANDOM_CASES)):
        assert bags_nm(y) <= lift_nm(y) + 3e-3 * lift_nm(0.0)  # the note rounds to whole mm and 10 g


# The unsymmetrical case (N m, N, mm), read off the drawn parts: `test_flat_wing_box.HAND`.
@pytest.mark.parametrize(("case", "gap", "sleeve", "span", "limit_n"),
                         [("g1", 96.7, 15.6, 104.0, 154.2), ("g1_hand", 230.2, 23.7, 112.8, 395.8)])
def test_the_note_says_what_each_loading_leaves_out(case: str, gap: float, sleeve: float, span: float,
                                                    limit_n: float) -> None:
    built = flat_kit(case)
    note, lift = _note(built.kit, "sandbags"), plate_loads(built.sizing, S).shear_n
    moment = built.kit.spar.centre_moment_nm
    even = lift * (gap - sleeve) / gap / limit_n
    one_sided = (1.75 * lift / 2 + 0.25 * moment * 1e3 / span) * (gap - sleeve) / gap / limit_n
    assert f"to only {even * 100:.0f} % of their limit" in note and even < 0.6
    assert f"has {one_sided * 100:.0f} % of its limit" in note and 0.9 < one_sided <= 1.0
    mean = 0.5 * (built.kit.spar.joint_y_m + built.layout.wing.semi_span_m)
    assert f"{lift * mean / moment:.2f} times as hard as its limit" in note and 1.2 < lift * mean / moment < 1.3
    for words in ("without the safety factor", "right over the spar, a quarter of the chord behind the leading edge",
                  "Never lay one at mid-chord", "does not prove the case with one wing loaded more",
                  "take 25 % off every bag of one wing"):
        assert words in note, words
