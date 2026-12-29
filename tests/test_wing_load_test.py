"""The sandbag test on a flat kit's build sheet, taken from the note's own words and done step by step here, on real kits
of the four Group 1 references: no step may load the joint above its limit or roll the pod off its stand, and the pod
rests only on formers that are whole and clear of every hatch. N, m and N m."""

import dataclasses
import math
import random
import re
from dataclasses import dataclass
from typing import Final, Iterator, Optional

import build123d as bd
import pytest

from src.tools.fabrication import flat_wing_box
from src.tools.fabrication.fuselage_parts import wing_box_mount
from src.tools.fabrication.kit import part_solid
from src.tools.fabrication.tubes import KitUnavailable, plate_loads
from src.tools.fabrication.wing_joint_loads import joint_cases
from src.tools.fabrication.wing_load_test import NO_FORMER, NO_TEST_WARNING, NoBlock, Stand, stand
from tests.pod_fixtures import FLAT_CASES, FlatKit, S, flat_kit, passes_but_for_its_boom

SEED: Final[int] = 84
RANDOM_CASES: Final[int] = 300
G: Final[float] = 9.80665
CASES: Final[list[str]] = list(FLAT_CASES)
Step = tuple[list[float], list[float]]  # kg at each mark of the right wing and of the left


NAMED: Final[str] = r"(?:former|bulkhead) (F-\d+|BM-\d)"  # the boom's mount stands in the last former's place


def _whole(name: str) -> str:
    """The label of the part the pod rests on, upside down."""
    return name if name.startswith("BM-") else f"{name}U"


def _said(built: FlatKit) -> str:
    return " ".join(note for note in built.kit.notes if "sandbags" in note or note.startswith("Load test"))


@dataclass(frozen=True)
class Read:
    """What a reader takes from the sheet."""

    bag_kg: float
    a_mark: int
    marks_m: list[float]


def _read(text: str) -> Read:
    kg = (re.search(r"(\d+) bags with ([\d.]+) kg each", text)
          or re.search(r"(3) bags of ([\d.]+) kg on each wing", text))  # the note before the review
    marks = re.search(r"(\d+), (\d+) and (\d+) mm from the middle", text)
    each = re.search(r"(\d+) bags go on each mark", text)
    assert kg is not None and marks is not None
    return Read(float(kg[2]), int(each[1]) if each else 1, [float(mm) / 1e3 for mm in marks.groups()])


def _steps(read: Read) -> Iterator[Step]:
    """One person, one bag at a time: a bag on the right wing, one on the left at the same mark, from the inner marks
    out; back again; full once more; one bag off each mark of one wing, the inner first; back; the other wing."""
    right, left = [0.0] * 3, [0.0] * 3
    on: list[Step] = [(right[:], left[:])]
    for mark in range(3):
        for _ in range(read.a_mark):
            right[mark] += read.bag_kg
            on.append((right[:], left[:]))
            left[mark] += read.bag_kg
            on.append((right[:], left[:]))
    yield from on
    yield from reversed(on)
    full = [read.a_mark * read.bag_kg] * 3
    for is_right_lighter in (False, True):
        light = full[:]
        off = [full[:]]
        for mark in range(3):
            light[mark] -= read.bag_kg if read.a_mark > 1 else 0.25 * read.bag_kg
            off.append(light[:])
        for state in (*off, *reversed(off)):
            yield (state, full) if is_right_lighter else (full, state)


@dataclass(frozen=True)
class Joint:
    """The wing box by its own statics: two plates a span apart, each on its fore and its aft tab."""

    built: FlatKit

    def own_nm(self) -> tuple[float, float]:
        """(N, N m about the middle of the pod) of one wing's own weight, 200 strips as wide as the chord is there."""
        wing, half_n = self.built.layout.wing, self.built.sizing.empty_mass_breakdown["wing"] * G / 2
        ys = [(k + 0.5) / 200 * wing.semi_span_m for k in range(200)]
        chords = [wing.chord_at(y) for y in ys]
        return half_n, half_n * sum(c * y for c, y in zip(chords, ys)) / sum(chords)

    def fore_tab_n(self, lift_n: float, roll_nm: float, torque_nm: float = 0.0) -> float:
        tabs = self.built.kit.tabs
        assert tabs is not None
        side = lift_n / 2 + roll_nm / tabs.plate_span_m
        return (side * (tabs.gap_m - tabs.socket_m) + torque_nm / 2) / tabs.gap_m

    def limit_n(self) -> float:
        cases = joint_cases(self.built.sizing, self.built.layout, self.built.kit.spar, S)
        return max(self.fore_tab_n(abs(c.lift_n), abs(c.roll_nm), abs(c.torque_nm)) for c in cases)

    def of(self, step: Step, marks: list[float]) -> tuple[float, float, float]:
        """(the fore tab's load over its limit, the harder bent wing's centre moment, the roll)."""
        own_n, own_nm = self.own_nm()
        moments = [sum(kg * G * y for kg, y in zip(wing, marks)) + own_nm for wing in step]
        lift, roll = sum(map(sum, step)) * G + 2 * own_n, abs(moments[0] - moments[1])
        return self.fore_tab_n(lift, roll) / self.limit_n(), max(moments), roll


# Task 17b: g1_epp_hand's record has its pod's full section from 161 mm now, so at its front station 0.17 the wing box
# (x = 157-337 mm) stands off it and the kit is refused; 0.19 is the nearest station where the box stands on the full
# section (lane 2's probe). The shared station table (pod_fixtures.FLAT_CASES) is left as it is.
EPP_FRONT_STATION: float = 0.19


def _stations(case: str) -> tuple[float, ...]:
    stations = FLAT_CASES[case].stations
    return (EPP_FRONT_STATION, *stations[1:]) if case == "g1_epp_hand" else stations


@pytest.mark.parametrize(("case", "station"), [
    *((case, None) for case in CASES), *((case, at) for case in FLAT_CASES for at in _stations(case))])
def test_no_step_of_the_sandbag_test_passes_the_limit(case: str, station: Optional[float]) -> None:
    """Every step a person passes through, on and off. The hardest is the last bag off in loading 2, and the note gives
    its share. At the other wing stations too, without contents there."""
    built = flat_kit(case, station, station is None)
    text, joint = _said(built), Joint(built)
    read = _read(text)
    found = [joint.of(step, read.marks_m) for step in _steps(read)]
    assert max(share for share, _, _ in found) <= 1.0
    assert max(moment for _, moment, _ in found) <= built.kit.spar.centre_moment_nm * (1 + 1e-9)
    most = re.search(r"The right fore tab then has (\d+) % of its limit", text)
    assert most is not None and max(share for share, _, _ in found) == pytest.approx(int(most[1]) / 100, abs=0.006)


@pytest.mark.parametrize("case", CASES)
def test_the_full_load_is_the_limit_with_the_wings_own_weight(case: str) -> None:
    """Bags and wing together: the centre moment within 2 % under the limit, the lift too, and at 300 random stations
    never more bending than the lift's."""
    built = flat_kit(case, None, True)
    read, joint = _read(_said(built)), Joint(built)
    wing, lift = built.layout.wing, plate_loads(built.sizing, S).shear_n
    own_n, own_nm = joint.own_nm()
    at_mark = read.a_mark * read.bag_kg * G
    full = sum(at_mark * y for y in read.marks_m) + own_nm
    assert 0.98 <= full / built.kit.spar.centre_moment_nm <= 1.0
    assert 0.97 <= (3 * at_mark + own_n) / lift <= 1.0
    strips = [(y, wing.chord_at(y)) for y in ((k + 0.5) / 200 * wing.semi_span_m for k in range(200))]
    area = sum(c for _, c in strips)

    def lift_nm(y: float) -> float:
        x = y / wing.semi_span_m
        return 2 * lift * wing.semi_span_m / (3 * math.pi) * ((2 + x * x) * math.sqrt(1 - x * x) - 3 * x * math.acos(x))
    rnd = random.Random(SEED)
    for y in (rnd.uniform(0.0, wing.semi_span_m) for _ in range(RANDOM_CASES)):
        own = own_n * sum(c * max(0.0, at - y) for at, c in strips) / area
        assert sum(at_mark * max(0.0, mark - y) for mark in read.marks_m) + own <= lift_nm(y) + 2e-3 * full


@pytest.mark.parametrize("case", CASES)
def test_the_pod_rests_on_whole_formers_clear_of_every_hatch(case: str) -> None:
    """Off the solids: each former the note rests the pod on is one piece, no lid that stays on is over it and no
    opening is; boards stand clear of the wing's root; the battery is out."""
    built = flat_kit(case, None, True)
    text, kit, wing = _said(built), built.kit, built.layout.wing
    said = text.split("loading 1")[0]
    is_block = "hardwood block" in said
    named = [_block(said).fore, _block(said).last, *re.findall(f"Pack the {NAMED}", said)
             ] if is_block else re.findall(NAMED, said)
    assert len(named) == (3 if is_block else 2)
    off = re.search(r"take off (LID-\d)", said)
    on = [h for h in kit.hatches if off is None or h.label != off[1]]
    parts = {p.label: part_solid(p, S).bounding_box() for p in kit.parts if p.family in ("former", "bulkhead")}
    held = [parts[_whole(name)] for name in named]  # a halved former has no such label
    for box in held:
        assert all(box.max.X <= h.lid_m[0] + 1e-9 or box.min.X >= h.lid_m[1] - 1e-9 for h in on)
        assert all(box.max.X <= h.x0_m or box.min.X >= h.x1_m for h in kit.hatches)
        if not is_block:
            assert box.min.X - 0.0075 > wing.x_le_root_m + wing.root_chord_m or box.max.X + 0.0075 < wing.x_le_root_m
    assert is_block == (case in ("g1_epp_hand", "g1_hand"))
    spar_x = wing.x_le_root_m + 0.25 * wing.root_chord_m
    assert held[0].min.X < spar_x < held[1].max.X  # the load comes down between them
    assert "Take the battery out" in said


@pytest.mark.parametrize("case", ["g1"])
def test_the_formers_under_the_boards_can_be_found_from_outside(case: str) -> None:
    """The cover hides them, so the note gives the middle of each from the tip of the nose, off the solids."""
    built = flat_kit(case, None, True)
    said = _said(built).split("loading 1")[0]
    names = re.findall(NAMED, said)
    marks = re.search(r"mark the middle of each former on the cover: (\d+) and (\d+) mm", said)
    assert marks is not None and "measure from the tip of the nose along the pod" in said and len(names) == 2
    for name, mark in zip(names, marks.groups()):
        middle = _solid_of(built, _whole(name)).bounding_box().center().X
        assert float(mark) == pytest.approx(1e3 * middle, abs=0.51), name


@dataclass(frozen=True)
class Block:
    fore: str
    last: str


def _block(text: str) -> Block:
    """The formers the hardwood block starts under and ends at."""
    said = re.search(r"starts under the front of the former (F-\d+) and ends flush with the back face of the former "
                     r"(F-\d+)", text)
    assert said is not None, text
    return Block(said[1], said[2])


def _solid_of(built: FlatKit, label: str) -> bd.Shape:
    return part_solid(next(p for p in built.kit.parts if p.label == label), S)


@pytest.mark.parametrize(("case", "fore", "last"), [("g1_epp_hand", "F-03", "F-04"), ("g1_hand", "F-03", "F-04")])
def test_the_block_ends_at_its_last_former_ahead_of_the_lid(case: str, fore: str, last: str) -> None:
    """The lid that stays on starts right behind that former and stands 1.5 mm proud of the pod's top, its bolts on it.
    A block that ran on would lift the pod off the formers, on to the lid."""
    built = flat_kit(case, None, True)
    said = _said(built).split("loading 1")[0]
    assert _block(said) == Block(fore, last)
    end, lid = _solid_of(built, f"{last}U").bounding_box().max.X, _solid_of(built, "LID-2").bounding_box()
    assert end <= lid.min.X + 1e-9 and lid.min.X - end < 0.004
    assert lid.max.Z == pytest.approx(built.layout.pod.height_m / 2 + 0.0015, abs=1e-6)
    assert "bolt LID-2 on" in said and "LID-2 stands proud of the top right behind it" in said
    assert "ends behind" not in said


@pytest.mark.parametrize(("case", "station"), [(case, at) for case in FLAT_CASES for at in
                                               (None, *_stations(case))])
def test_a_block_goes_from_one_whole_former_to_the_next(case: str, station: Optional[float]) -> None:
    """At every wing station: nothing but the two formers it names is over it, and neither a lid that stays on nor an
    opening."""
    built = flat_kit(case, station, station is None)
    said = _said(built).split("loading 1")[0]
    if "hardwood block" not in said:
        return
    block = _block(said)
    start, end = (_solid_of(built, f"{n}U").bounding_box() for n in (block.fore, block.last))
    between = [p.label for p in built.kit.parts if p.family == "former" and "U" in p.label
               and start.max.X < part_solid(p, S).center().X < end.min.X]
    assert between == []
    off = re.search(r"take off (LID-\d)", said)
    for hatch in built.kit.hatches:
        assert hatch.x1_m <= start.min.X or hatch.x0_m >= end.max.X
        assert (off is not None and hatch.label == off[1]) or hatch.lid_m[0] >= end.max.X - 1e-9


def test_a_kit_with_a_cut_former_where_the_block_would_end_gets_no_test(monkeypatch: pytest.MonkeyPatch) -> None:
    """Where no whole formers carry a block (`test_a_lid_over_a_whole_former_rules_it_out`) the sheet says so,
    first of all, and describes no test."""
    built = flat_kit("g1", 0.40)
    reason = f"{NO_FORMER} next to F-02: the one behind it is cut open or lies under a lid"

    def nowhere(*_args: object) -> Stand:
        raise NoBlock(reason)
    monkeypatch.setattr(flat_wing_box, "stand", nowhere)
    loads = plate_loads(built.sizing, S)
    chosen = flat_wing_box.choose_box(built.sizing, built.layout, built.kit.spar, (), S, loads)
    bare = dataclasses.replace(built.kit, notes=(), side_plates=None, tabs=None)
    kit = flat_wing_box.with_box_report(bare, built.layout, chosen, (), loads, S)
    assert passes_but_for_its_boom(kit)
    (note,) = [note for note in kit.notes if note.startswith("Load test")]
    result = next(note for note in kit.notes if "Not checked where the wing joins the pod" in note)
    assert NO_TEST_WARNING in result
    assert {kit.notes[0], kit.notes[1]} == {note, result} and note.startswith("Load test: none on this sheet")
    assert reason in note and "test the joint another way before its first flight" in note
    assert "hardwood block" not in " ".join(kit.notes)


@pytest.mark.parametrize(("case", "station"), [(case, at) for case in ("g1_epp_hand", "g1_hand") for at in
                                               (None, *_stations(case))])
def test_the_stand_does_not_tip(case: str, station: Optional[float]) -> None:
    """Narrow at the top only. By the weight on it alone, not counting its clamps, it stands at every step, 1.5 times
    over, against the uneven bags and somebody's 40 N push at the pod."""
    built = flat_kit(case, station, station is None)
    text, joint = _said(built), Joint(built)
    if "hardwood block" not in text:
        return
    base = re.search(r"base at least (\d+) mm square", text)
    high = re.search(r"at least (\d+) mm above the base", text)
    assert base is not None and high is not None
    for words in ("a post no wider than the pod", "Only the post is narrow", "clamp the base down",
                  "brace the post to it lengthways and, below the wings, sideways"):
        assert words in text
    read = _read(text)
    for step in _steps(read):
        weight = (sum(map(sum, step)) + 15.0) * G
        up_m = int(high[1]) / 1e3 + built.layout.pod.height_m / 2  # the push is on the pod's side, above the block
        tips = joint.of(step, read.marks_m)[2] + 40.0 * up_m
        assert weight * int(base[1]) / 2e3 >= 1.5 * tips
    if (case, station) == ("g1_hand", None):
        assert int(base[1]) == 650  # by hand 93 + 3 x 40 x 0.658 / 147.1 x 1000 = 630 mm, in steps of 50
    total = 15.0 + 6 * read.a_mark * read.bag_kg + built.sizing.mtow_kg
    said = re.search(r"about (\d+) kg in all", text)
    assert said is not None and int(said[1]) == pytest.approx(total, abs=0.6)


@pytest.mark.parametrize(("case", "station"), [(case, at) for case in ("g1_epp_hand", "g1_hand") for at in
                                               (None, *_stations(case))])
def test_the_hidden_formers_can_be_found_from_outside(case: str, station: Optional[float]) -> None:
    """Measured on the solids from the tip of the nose: the block's two ends, and the former that is packed up."""
    built = flat_kit(case, station, station is None)
    said = _said(built).split("loading 1")[0]
    if "hardwood block" not in said:
        return
    block = _block(said)
    marks = re.search(r"from the tip of the nose along the pod and mark both lines on the cover: (\d+) and (\d+) mm",
                      said)
    packed = re.search(f"Pack the {NAMED}, (\\d+) mm from the nose", said)
    assert marks is not None and packed is not None
    ends = (_solid_of(built, f"{block.fore}U").bounding_box().min.X,
            _solid_of(built, f"{block.last}U").bounding_box().max.X)
    assert [int(mark) for mark in marks.groups()] == [round(1e3 * end) for end in ends]
    held = _solid_of(built, _whole(packed[1])).bounding_box().min.X
    assert int(packed[2]) == round(1e3 * held)


@pytest.mark.parametrize("case", ["g1_epp_hand", "g1_hand"])
def test_the_ballast_lies_on_the_formers_and_is_strapped(case: str) -> None:
    built = flat_kit(case, None, True)
    said = _said(built).split("loading 1")[0]
    block = _block(said)
    assert f"Lay a board on the belly across the formers {block.fore} and {block.last}" in said
    assert "not on the 1.5 mm balsa between them" in said
    assert "Put 15 kg of ballast on it" in said and "strap ballast, board and pod to the stand" in said
    assert {f"{block.fore}L", f"{block.last}L"} <= {p.label.rstrip("23") for p in built.kit.parts}


def test_a_lid_over_a_whole_former_rules_it_out() -> None:
    """g1's boards stand at F-01 and the boom's mount BM-2 with the wing at 0.40. A lid over either leaves only the
    block, from the fore former to the one behind it."""
    built = flat_kit("g1", 0.40)
    kit, layout = built.kit, built.layout
    mount = wing_box_mount(layout, kit.spar, S)
    hatch = kit.hatches[0]

    def stood(*lids: tuple[float, float]) -> Stand:
        """With an opening under each of these lids too, 5 mm shorter at either end."""
        more = [dataclasses.replace(hatch, label=f"LID-{9 - n}", x0_m=x0 + 0.005, x1_m=x1 - 0.005,
                                    strips_m=((x0, x0 + 0.005), (x1 - 0.005, x1))) for n, (x0, x1) in enumerate(lids)]
        return stand(kit.parts, (*kit.hatches, *more), kit.spar, layout, mount, 99.0, 31.2, S)
    first, over_f01, over_bm2 = stood(), (0.180, 0.200), (0.530, 0.560)
    assert (first.fore, first.aft, first.block) == ("former F-01", "bulkhead BM-2", None)
    over_first, over_last = stood(over_f01), stood(over_bm2)
    assert over_first.block is not None and over_last.block is not None
    assert (over_first.fore, over_first.block.last, over_first.aft) == ("former F-02", "F-03", "bulkhead BM-2")
    assert (over_last.fore, over_last.block.last, over_last.aft) == ("former F-02", "F-03", "bulkhead BM-1")
    for where in ((0.334, 0.350), (0.312, 0.336)):  # over the former behind the fore one; in the bay between them
        with pytest.raises(KitUnavailable, match="no whole former to rest the pod on next to F-02"):
            stood(over_f01, where)


@pytest.mark.parametrize(("case", "station"), [
    *((case, None) for case in CASES), *((case, at) for case in FLAT_CASES for at in _stations(case))])
def test_no_step_rolls_the_pod_off_its_stand(case: str, station: Optional[float]) -> None:
    """The weight on the stand, the aircraft itself not counted, has 1.5 times the moment that the uneven bags have,
    about the edge of the block or of the base."""
    built = flat_kit(case, station, station is None)
    text, joint = _said(built), Joint(built)
    read = _read(text)
    wide = re.search(r"block (\d+) mm wide", text) or re.search(r"base at least (\d+) mm wide", text)
    ballast = re.search(r"Put (\d+) kg of ballast on it", text)
    assert wide is not None
    if "block" in text:
        section = built.layout.pod.full_section
        assert int(wide[1]) / 1e3 <= 2 * (section.half_width_m - section.corner_radius_m)  # all of it on the flat top
    for step in _steps(read):
        weight = (sum(map(sum, step)) + (float(ballast[1]) if ballast else 0.0)) * G
        assert weight * int(wide[1]) / 2e3 >= 1.5 * joint.of(step, read.marks_m)[2] - 1e-9


@pytest.mark.parametrize("case", CASES)
def test_the_stand_is_high_enough(case: str) -> None:
    """Upside down the wing tips and the fin hang lower than the pod's top."""
    built = flat_kit(case, None, True)
    high = re.search(r"at least (\d+) mm above the base", _said(built))
    wing, top, stiffness = built.layout.wing, built.layout.pod.height_m / 2, built.kit.spar.stiffness
    assert high is not None and stiffness is not None
    g = 2 * plate_loads(built.sizing, S).shear_n / (built.sizing.mtow_kg * G)
    tip = wing.z_root_m + wing.semi_span_m * math.sin(math.radians(3.0)) - top + g * stiffness.tip_deflection_m
    tails = [t.planform.z_root_m + t.planform.semi_span_m * math.sin(math.radians(t.dihedral_deg)) - top
             for t in built.layout.tail_surfaces]
    assert 0.09 <= int(high[1]) / 1e3 - max(tip, *tails) <= 0.16


def test_the_note_warns_of_what_overloads_the_joint() -> None:
    for case in CASES:
        built = flat_kit(case, None, True)
        text, joint = _said(built), Joint(built)
        read = _read(text)
        full = [read.a_mark * read.bag_kg] * 3
        wrong = joint.of((full, [*full[:2], 0.0]), read.marks_m)[0]
        assert wrong > 1.4 and f"outer bags on one wing first would load its fore tab to {wrong:.1f} times" in text
        for words in ("without the safety factor",
                      "right over the spar, a quarter of the chord behind the leading edge",
                      "Never lay a bag at mid-chord", "Do not spread the weight evenly", "one bag at a time",
                      "does not prove the case with one wing loaded more", "never let one wing have more than one bag",
                      "in exactly the reverse order", "own weight ("):
            assert words in text, (case, words)
        assert ("the fore tab is not shown to its limit" in text) == ("block" in text)


@pytest.mark.parametrize("case", ["g1"])
def test_the_boards_do_not_overload_the_cover(case: str) -> None:
    """The boards take the load at the pod's two ends of the wing box. By their levers the cover ahead of the fore
    former gets more than half of it; on the hardest step it stays under what balsa holds, the factor of 1.5
    included."""
    built = flat_kit(case, None, True)
    text, joint = _said(built), Joint(built)
    read, named = _read(text), re.findall(NAMED, text)[:2]
    fore, aft = (part_solid(next(p for p in built.kit.parts if p.label == _whole(n)), S).bounding_box().center().X
                 for n in named)
    spar_x = built.layout.wing.x_le_root_m + 0.25 * built.layout.wing.root_chord_m
    ahead = (aft - spar_x) / (aft - fore)
    hardest = max(joint.of(step, read.marks_m)[0] for step in _steps(read)) * joint.limit_n()
    section = (built.layout.pod.height_m - 0.003) * 0.0015
    assert 0.6 < ahead < 0.9 and ahead * hardest / section * 1.5 * 1.5 / 2.1e6 < 1.0


def test_the_missing_sandbag_test_reads_as_a_note_not_a_refusal() -> None:
    """Ruling (Task 13i review, minor 5): a sheet without a sandbag test is a condition on flying, not on building; the
    words must not read like the kit's refusals ("Do not build ...", "Do not fly ...")."""
    from src.tools.fabrication.side_plate_tabs import TabReport
    text = flat_wing_box._result_note(TabReport(None, None), has_test=False)
    assert NO_TEST_WARNING in text and NO_TEST_WARNING.startswith("Note:")
    assert "do not" not in NO_TEST_WARNING.lower() and "can be built" in NO_TEST_WARNING
    assert "sandbag test" in NO_TEST_WARNING and "before its first flight" in NO_TEST_WARNING


def test_the_load_test_note_without_a_test_reads_as_a_note_too() -> None:
    """The second form (the sheet's load-test note) per the same ruling: a condition on flying, not a refusal."""
    from src.tools.fabrication.wing_load_test import no_load_test_note
    text = no_load_test_note(NoBlock("no whole former"))
    assert "do not fly" not in text.lower() and "The kit can be built; test the joint another way before its first " \
        "flight" in text and "no whole former" in text
