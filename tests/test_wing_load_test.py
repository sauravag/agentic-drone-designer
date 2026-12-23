"""The sandbag test on a flat kit's build sheet, taken from the note's own words and done step by step here, on real kits
of the four Group 1 references: no step may load the joint above its limit or roll the pod off its stand, and the pod
rests only on formers that are whole and clear of every hatch. N, m and N m."""

import dataclasses
import math
import random
import re
from dataclasses import dataclass
from typing import Final, Iterator, Optional

import pytest

from src.tools.fabrication.fuselage_parts import wing_box_mount
from src.tools.fabrication.kit import part_solid
from src.tools.fabrication.tubes import plate_loads
from src.tools.fabrication.wing_joint_loads import joint_cases
from src.tools.fabrication.wing_load_test import Stand, stand
from tests.pod_fixtures import FLAT_CASES, FlatKit, S, flat_kit

SEED: Final[int] = 84
RANDOM_CASES: Final[int] = 300
G: Final[float] = 9.80665
CASES: Final[list[str]] = list(FLAT_CASES)
Step = tuple[list[float], list[float]]  # kg at each mark of the right wing and of the left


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


@pytest.mark.parametrize(("case", "station"), [
    *((case, None) for case in CASES), *((case, at) for case, flat in FLAT_CASES.items() for at in flat.stations)])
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
    stand = text.split("loading 1")[0]
    named = re.findall(r"former (F-\d+)", stand)
    assert len(named) == 2
    is_block = "hardwood block" in stand
    off = re.search(r"take off (LID-\d)", stand)
    on = [h for h in kit.hatches if off is None or h.label != off[1]]
    parts = {p.label: part_solid(p, S).bounding_box() for p in kit.parts if p.family == "former"}
    behind = min((b for k, b in parts.items() if "U" in k and b.min.X > parts[f"{named[0]}U"].max.X),
                 key=lambda b: b.min.X)
    held = [parts[f"{name}U"] for name in named] + ([behind] if is_block else [])  # a halved former has no such label
    for box in held:
        assert all(box.max.X <= h.lid_m[0] + 1e-9 or box.min.X >= h.lid_m[1] - 1e-9 for h in on)
        assert all(box.max.X <= h.x0_m or box.min.X >= h.x1_m for h in kit.hatches)
        if not is_block:
            assert box.min.X - 0.0075 > wing.x_le_root_m + wing.root_chord_m or box.max.X + 0.0075 < wing.x_le_root_m
    assert is_block == (case in ("g1_epp_hand", "g1_hand"))
    spar_x = wing.x_le_root_m + 0.25 * wing.root_chord_m
    assert held[0].min.X < spar_x < (behind if is_block else held[1]).max.X  # the load comes down between them
    assert "Take the battery out" in stand


def test_a_lid_over_a_whole_former_rules_it_out() -> None:
    """g1's boards stand at F-01 and F-06. A lid over either leaves only the block under the fore former."""
    built = flat_kit("g1", None, True)
    kit, layout = built.kit, built.layout
    mount = wing_box_mount(layout, kit.spar, S)
    hatch = kit.hatches[0]

    def stood(lid: tuple[float, float]) -> Stand:
        moved = dataclasses.replace(hatch, label="LID-9", strips_m=((lid[0], lid[0] + 0.01), (lid[1] - 0.01, lid[1])))
        return stand(kit.parts, (*kit.hatches, moved), kit.spar, layout, mount, 99.0, 31.2, S)
    assert stand(kit.parts, kit.hatches, kit.spar, layout, mount, 99.0, 31.2, S).fore == "former F-01"
    over_first, over_last, over_fore = stood((0.18, 0.21)), stood((0.54, 0.56)), stood((0.25, 0.29))
    assert (over_first.fore, over_first.aft, over_first.lids_off) == ("former F-02", "former F-06", ())
    assert (over_last.fore, over_last.aft) == ("former F-02", "bulkhead BM-1")
    assert over_first.block_m is not None and over_last.block_m is not None
    assert over_fore.fore == "former F-01" and over_fore.block_m is None


@pytest.mark.parametrize(("case", "station"), [
    *((case, None) for case in CASES), *((case, at) for case, flat in FLAT_CASES.items() for at in flat.stations)])
def test_no_step_rolls_the_pod_off_its_stand(case: str, station: Optional[float]) -> None:
    """The weight on the stand, the aircraft itself not counted, has 1.5 times the moment that the uneven bags have,
    about the edge of the block or of the base."""
    built = flat_kit(case, station, station is None)
    text, joint = _said(built), Joint(built)
    read = _read(text)
    wide = re.search(r"block (\d+) mm wide", text) or re.search(r"base at least (\d+) mm wide", text)
    ballast = re.search(r"Lay (\d+) kg of ballast on the belly", text)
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
    high = re.search(r"at least (\d+) mm (?:above the base|high)", _said(built))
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


@pytest.mark.parametrize("case", ["g1", "g1_vtail"])
def test_the_boards_do_not_overload_the_cover(case: str) -> None:
    """The boards take the load at the pod's two ends of the wing box. By their levers the cover ahead of the fore
    former gets more than half of it; on the hardest step it stays under what balsa holds, the factor of 1.5
    included."""
    built = flat_kit(case, None, True)
    text, joint = _said(built), Joint(built)
    read, named = _read(text), re.findall(r"former (F-\d+)", text)[:2]
    fore, aft = (part_solid(next(p for p in built.kit.parts if p.label == f"{n}U"), S).center().X for n in named)
    spar_x = built.layout.wing.x_le_root_m + 0.25 * built.layout.wing.root_chord_m
    ahead = (aft - spar_x) / (aft - fore)
    hardest = max(joint.of(step, read.marks_m)[0] for step in _steps(read)) * joint.limit_n()
    section = (built.layout.pod.height_m - 0.003) * 0.0015
    assert 0.6 < ahead < 0.9 and ahead * hardest / section * 1.5 * 1.5 / 2.1e6 < 1.0
