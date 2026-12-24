"""The strip of a lower former that a flat pod's tray stands on (pod and boom plan, Task 11a, review): by hand, and
measured on the kits as cut."""

import dataclasses
import math
import re
from types import SimpleNamespace
from typing import Final

import pytest

pytest.importorskip("build123d")
from src.tools.fabrication import flat_box_geometry, tray_floor  # noqa: E402
from src.tools.fabrication.formers import station_location  # noqa: E402
from src.tools.fabrication.joint_scene import CLASH_M3  # noqa: E402
from src.tools.fabrication.kit import Kit, KitPart, part_solid  # noqa: E402
from src.tools.fabrication.kit_mass import kit_mass_entries  # noqa: E402
from src.tools.fabrication.rib_outline import rect_face  # noqa: E402
from src.tools.fabrication.tray_floor import Floor, floor_of, ratio  # noqa: E402
from tests.pod_fixtures import FLAT_CASES, S, common_m3, flat_kit, solids  # noqa: E402

RUNWAY_AND_HAND: Final[tuple[str, ...]] = ("g1", "g1_vtail", "g1_hand")


def _even(depth_m: float, post_m: float, span_m: float = 0.090, height_m: float = 0.045) -> Floor:
    """A strip of one depth on posts of one width."""
    half = span_m / 2
    return Floor("F-09L", tuple((k * half / 100, depth_m) for k in range(-100, 101)),
                 tuple(((k + 0.5) * height_m / 50, post_m) for k in range(50)), span_m, height_m, 0.003)


def _u_former(width_m: float, depth_m: float, floor_m: float, wall_m: float) -> KitPart:
    """A U: `floor_m` of wood under the opening, `wall_m` at its sides, up to z = 0."""
    whole = rect_face(-width_m / 2, -depth_m, width_m / 2, 0.0)
    hole = rect_face(-width_m / 2 + wall_m, -depth_m + floor_m, width_m / 2 - wall_m, 1.0)
    return KitPart("F-01L", "former", whole.cut(hole).faces()[0], station_location(0.3))


def _sheets(kit: Kit) -> list[str]:
    """What is glued on the lower formers."""
    return [p.label for p in kit.parts if re.fullmatch(r"F-\d+L[23]", p.label)]


# ------------------------------------------------------------------------------------------------------- by hand ---
def test_a_clamped_strip_by_hand() -> None:
    """100 N over 90 mm on posts much stiffer than the strip: 100 x 0.09 / 12 = 0.75 N m at the ends, where 3 x 7 mm
    has 24.5 mm3: 30.6 MPa, times 1.5. The hinged posts let go of next to nothing."""
    floor = _even(0.007, 0.050)
    assert floor.fixity > 0.99
    assert ratio(floor, 100.0, 1, S) == pytest.approx(1.5 * 0.75 / 24.5e-9 / tray_floor.PLY_TENSILE_ALLOW_PA, rel=1e-3)


def test_thin_posts_leave_the_strip_to_carry_itself() -> None:
    """Posts of 0.5 mm hold no end: 100 x 0.09 / 8 = 1.125 N m in the middle, before the posts themselves fail."""
    floor = _even(0.007, 0.0005)
    assert floor.fixity < 0.01
    across, end_nm = tray_floor._strip_moments(floor, 100.0, floor.fixity)
    assert max(moment for moment, _, _ in across) == pytest.approx(1.125, rel=0.01) and end_nm < 0.01


def test_the_end_fixity_is_the_frames_own() -> None:
    """Moment distribution at a corner: a post hinged at its far end takes 3 I / h, a strip bent evenly by both ends
    2 I / L. Post 10 mm and 45 long, strip 7 and 90: 3 x 1000 / 45 = 66.7 against 2 x 343 / 90 = 7.62."""
    assert _even(0.007, 0.010).fixity == pytest.approx(66.67 / (66.67 + 7.62), rel=1e-3)


def test_the_worse_of_the_held_and_the_clamped_ends_counts() -> None:
    """Notched to 4 mm near its ends the strip is worst with its ends clamped, notched in its middle with posts that let
    go of them. These posts hold 0.26 of a clamped end's moment."""
    even = _even(0.007, 0.0034)
    assert even.fixity == pytest.approx(0.256, abs=1e-3)

    def notched(at_m: float) -> Floor:
        return dataclasses.replace(even, strip=tuple((y, 0.004 if abs(abs(y) - at_m) < 0.002 else d)
                                                     for y, d in even.strip),
                                   posts=((0.0449, 0.0034),))  # looked at where it hardly bends: the strip decides
    for at_m, clamped_is_worse in ((0.043, True), (0.0, False)):
        floor = notched(at_m)
        held, clamped = (tray_floor._frame_ratio(floor, 100.0, end, 0.003, S) for end in (floor.fixity, 1.0))
        assert (clamped > held) is clamped_is_worse
        assert ratio(floor, 100.0, 1, S) == pytest.approx(1.5 * max(held, clamped))


def test_a_doubled_sheet_does_not_hold_the_wing_plate() -> None:
    """`flat_box_geometry` measures the plate's free length from the bolt to the next former; a sheet that ends under
    the crutch is none."""
    mount = SimpleNamespace(holes=SimpleNamespace(bolt=SimpleNamespace(x_m=0.35)), x_min_m=0.30, x_max_m=0.40)

    def former(label: str, x_m: float, top_m: float) -> KitPart:
        return KitPart(label, "former", rect_face(-0.05, -0.05, 0.05, top_m), station_location(x_m))
    whole = [former("F-01L", 0.30, 0.0015), former("F-02L", 0.38, 0.0015)]
    bay = flat_box_geometry._bolt_bay_m(whole, mount, 0.003)
    assert bay == (pytest.approx(0.047), pytest.approx(0.030))
    glued = [*whole, former("F-01L2", 0.303, -0.0015), former("F-02L2", 0.377, -0.0015)]
    assert flat_box_geometry._bolt_bay_m(glued, mount, 0.003) == bay


def test_a_strip_cut_through_is_two_brackets() -> None:
    """60 mm of 90 are gone: 50 N on each 15 mm end piece, 50 x 7.5 mm = 0.375 N m at its root."""
    even = _even(0.007, 0.050)
    cut = dataclasses.replace(even, strip=tuple((y, 0.0 if abs(y) < 0.030 - 1e-9 else d) for y, d in even.strip))
    assert not cut.is_whole
    assert ratio(cut, 100.0, 1, S) == pytest.approx(1.5 * 0.375 / 24.5e-9 / tray_floor.PLY_TENSILE_ALLOW_PA, rel=0.01)
    gone = dataclasses.replace(even, strip=tuple((y, 0.0) for y, _ in even.strip))
    assert ratio(gone, 100.0, 1, S) == math.inf


def test_every_sheet_carries_its_share() -> None:
    floor = _even(0.005, 0.012)
    assert ratio(floor, 80.0, 2, S) == pytest.approx(ratio(floor, 80.0, 1, S) / 2)
    assert ratio(floor, 80.0, 3, S) == pytest.approx(ratio(floor, 80.0, 1, S) / 3)


def test_the_strip_is_measured_off_the_outline() -> None:
    """A U of 110 x 50 mm with 7 mm of floor and 10 mm walls, notched 3 mm deep from below at 20 mm off the middle."""
    former = _u_former(0.110, 0.050, 0.007, 0.010)
    notched = dataclasses.replace(former, outline=former.outline.cut(
        rect_face(0.018, -0.050, 0.022, -0.047)).faces()[0])
    floor = floor_of([notched], 0.045, -0.043, -0.0015, S)
    depths = {round(y, 4): d for y, d in floor.strip}
    assert depths[0.02] == pytest.approx(0.004, abs=1e-5) and depths[-0.02] == pytest.approx(0.007, abs=1e-5)
    assert floor.span_m == pytest.approx(0.090) and floor.height_m == pytest.approx(0.0415)
    assert all(w == pytest.approx(0.010, abs=1e-5) for _, w in floor.posts)


def test_sheets_go_on_the_free_side_and_only_as_many_as_it_takes() -> None:
    former = _u_former(0.110, 0.050, 0.007, 0.010)
    floor = floor_of([former], 0.045, -0.043, -0.0015, S)
    one = 100.0 / ratio(floor, 100.0, 1, S)  # what one sheet carries
    parts, way = tray_floor.doubled([former], floor, 0.9 * one, -0.0015, [former], [], S)
    assert (parts, way) == ([], 0)
    parts, way = tray_floor.doubled([former], floor, 1.9 * one, -0.0015, [former], [], S)
    assert [p.label for p in parts] == ["F-01L2"] and way == -1
    assert parts[0].outline.bounding_box().max.Y == pytest.approx(-0.0015, abs=1e-6)  # no tabs
    ahead = KitPart("X", "former", former.outline, station_location(0.3 - 0.0045))
    parts, way = tray_floor.doubled([former], floor, 2.9 * one, -0.0015, [former, ahead], [], S)
    assert [p.label for p in parts] == ["F-01L2", "F-01L3"] and way == 1
    behind = part_solid(KitPart("Y", "former", former.outline, station_location(0.3 + 0.0045)), S)
    assert tray_floor.doubled([former], floor, 2.9 * one, -0.0015, [former, ahead], [behind], S) == ([], 0)


# -------------------------------------------------------------------------------------------------- on the kits ---
@pytest.mark.parametrize("case", tuple(FLAT_CASES))
def test_the_kits_strips_are_the_ones_the_review_measured(case: str) -> None:
    """7 mm deep and 4 where a stringer is let in; every former under a tray is checked."""
    built = flat_kit(case, None, True)
    parts = {p.label: p for p in built.kit.parts}
    checked = [c.name for c in built.kit.mounts.checks if c.name.startswith("floor of ")]
    assert len(checked) >= 4
    for name in checked:
        label, tray = name.removeprefix("floor of ").split(" under ")
        box = parts[tray].outline.bounding_box()
        floor = floor_of([parts[label]], box.size.Y / 2, parts[tray].location.position.Z, -0.0015, S)
        depths = [d for _, d in floor.strip]
        assert max(depths) == pytest.approx(0.007, abs=2e-4) and min(depths) == pytest.approx(0.004, abs=2e-4), name


@pytest.mark.parametrize("case", RUNWAY_AND_HAND)
def test_the_wooden_kits_strips_hold_and_their_sheets_meet_nothing(case: str) -> None:
    built = flat_kit(case, None, True)
    floors = [c for c in built.kit.mounts.checks if c.name.startswith("floor of ")]
    assert floors and max(c.ratio for c in floors) <= 1.0
    sheets = _sheets(built.kit)
    wood = solids(built)
    assert [(a, b) for a in sheets for b in wood if a != b and common_m3(wood[a], wood[b]) > CLASH_M3] == []
    booked = {e.item.name for e in kit_mass_entries(built.kit, S)}
    note = next(n for n in built.kit.notes if n.startswith("Battery and avionics"))
    assert set(sheets) <= booked and all(label in note for label in sheets)


def test_some_wooden_kit_needs_a_second_sheet() -> None:
    """Otherwise nothing above has looked at one."""
    assert any(_sheets(flat_kit(case, None, True).kit) for case in RUNWAY_AND_HAND)


def test_the_foam_aircrafts_strips_do_not_hold_a_landing_and_its_kit_says_so() -> None:
    """Nothing is glued on there: the boards behind the belly are let into single formers. What the pod becomes is an
    open question to the user."""
    kit = flat_kit("g1_epp_hand", None, True).kit
    assert _sheets(kit) == []
    over = [c for c in kit.mounts.checks if c.ratio > 1.0]
    assert over and all(c.name.startswith("floor of ") and c.case == "a belly landing" for c in over)
    assert "floor of F-" in kit.mounts.fault and not kit.side_plates.is_ready
