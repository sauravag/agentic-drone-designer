"""Where a flat pod's formers hand the wing's lift to its balsa cover, on real kits of the four Group 1 references: the
plywood doublers beside the two formers that hold the side plates, and the checks on them. Loads in N, lengths in mm."""

import dataclasses
import math
from functools import lru_cache
from typing import Any, Final
from unittest import mock

import build123d as bd
import pytest

from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.as_built.ledger import sizing_key
from src.tools.fabrication import epp_kit, flat_wing_box, wing_joint_loads
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.flat_box_checks import flat_checks
from src.tools.fabrication.flat_wing_box import choose_box, with_box_report
from src.tools.fabrication.kit import Kit, KitPart, part_solid
from src.tools.fabrication.kit_mass import kit_mass_entries
from src.tools.fabrication.side_plate_tabs import TabCheck
from src.tools.fabrication.tubes import plate_loads
from src.tools.fabrication.wing_joint_loads import joint_cases
from tests.pod_fixtures import (FLAT_CASES, FlatKit, S, closed_design, common_m3, flat_design, flat_kit, flat_layout,
                                solids)

# Task 17b: no reference's cover needs the longer sheet any more (the gust cap lowered g1_hand's joint loads; its worst
# spot is at 0.83 with the strip alone). The longer sheet's rule is tested on g1_hand with its joint loads made
# HEAVIER times as large, where the strip alone gives 1.17 (`_built`).
HEAVIER: Final[float] = 1.4
HEAVY: Final[str] = "g1_hand, its joint loads x1.4"
CASES: Final[list[str]] = list(FLAT_CASES)
LABELS: Final[set[str]] = {f"CD-{side}{n}" for side in "RL" for n in (1, 2, 3)}
LONGER: Final[set[str]] = {"CD-R4", "CD-L4"}  # where the cover needs it: on HEAVY only
SPLIT: Final[str] = "its load split evenly fore and aft"  # said on the check itself: it is an assumption
FORE: Final[str] = f"cover beside the fore former, {SPLIT}"
SPOT: Final[str] = f"cover beside the fore former at its worst spot, {SPLIT}"
PIN: Final[str] = f"cover beside the pin former, {SPLIT}"
STEP_M: Final[float] = 1e-4


def _heavier_cases(*args: Any, **kwargs: Any) -> tuple[Any, ...]:
    """The wing joint's load cases, every load HEAVIER times as large."""
    return tuple(dataclasses.replace(case, lift_n=HEAVIER * case.lift_n, torque_nm=HEAVIER * case.torque_nm,
                                     roll_nm=HEAVIER * case.roll_nm, fore_aft_n=HEAVIER * case.fore_aft_n,
                                     side_n=HEAVIER * case.side_n, yaw_nm=HEAVIER * case.yaw_nm)
                 for case in wing_joint_loads.joint_cases(*args, **kwargs))


@lru_cache(maxsize=None)
def _heavy_kit() -> FlatKit:
    """g1_hand's flat kit as `pod_fixtures.flat_kit` builds it, its wing box chosen for HEAVIER loads."""
    flat = FLAT_CASES["g1_hand"]
    closed, bom = closed_design("g1_hand")
    sizing = flat_design(closed, bom, flat.pod, flat.balanced)
    layout = flat_layout(sizing, bom, flat.balanced)
    with mock.patch.object(flat_wing_box, "joint_cases", _heavier_cases), \
            mock.patch.object(epp_kit, "epp_foam", lambda *_: ((), ())):
        kit = build_kit(sizing, layout, load_airfoil(layout.airfoil), (), S)
    return FlatKit(sizing, layout, (), kit)


def _built(case: str) -> FlatKit:
    return _heavy_kit() if case == HEAVY else flat_kit(case)


def _pod_case(case: str) -> str:
    return "g1_hand" if case == HEAVY else case


def _parts(built: FlatKit) -> dict[str, KitPart]:
    return {part.label: part for part in built.kit.parts}


def _foremost_sheet(built: FlatKit) -> KitPart:
    """The fore former's front sheet (its extra sheets are glued on its front face: `flat_wing_box._sheets_note`)."""
    parts, label = _parts(built), built.kit.tabs.fore_former
    return next(parts[name] for name in (f"{label}3", f"{label}2", label) if name in parts)


def _checks(built: FlatKit) -> dict[str, TabCheck]:
    cases = (_heavier_cases if built is _heavy_kit() else joint_cases)(built.sizing, built.layout, built.kit.spar, S)
    return {check.name: check for check in flat_checks(built.kit.tabs, cases, S)}


def _touches_m2(a: bd.Shape, b: bd.Shape, way: tuple[float, float, float]) -> float:
    """The area on which `a`, pushed a tenth of a millimetre along `way`, meets `b`."""
    return common_m3(a.moved(bd.Location(tuple(STEP_M * w for w in way))), b) / STEP_M


def _wood_on_m(outline: bd.Face, start: tuple[float, float], end: tuple[float, float]) -> list[float]:
    """The lengths of wood on a line across an outline."""
    found = bd.Edge.make_line((*start, 0.0), (*end, 0.0)).intersect(outline)
    pieces = found if isinstance(found, list) else ([] if found is None else [found])
    return [edge.length for piece in pieces for edge in piece.edges()]


@pytest.mark.parametrize("case", [*CASES, HEAVY])
def test_every_side_has_its_three_doublers_against_the_formers(case: str) -> None:
    """Each lies on the cover's inner face with all of itself and stands against its former; the sheet reaches from the
    fore former to the next one, and past the crutch in one piece."""
    built, half = _built(case), FLAT_CASES[_pod_case(case)].pod.width_m / 2 - 0.0015
    shapes = solids(built, ("CD-", "F-", "C-1"))
    longer = case == HEAVY
    assert {label for label in shapes if label.startswith("CD-")} == LABELS | (LONGER if longer else set())
    formers = [shape for label, shape in shapes.items() if label.startswith("F-")]
    for label in LABELS:
        box, which = shapes[label].bounding_box(), label[4]
        outer = box.max.Y if label[3] == "R" else -box.min.Y
        assert outer == pytest.approx(half - (0.0015 if longer and which == "1" else 0.0), abs=1e-9)
        assert box.size.Y == pytest.approx({"1": 0.003, "2": 0.0015, "3": 0.003}[which], abs=1e-9)
        ways = {"1": (1.0,), "2": (1.0, -1.0), "3": (-1.0,)}[which]
        for way in ways:
            assert max(_touches_m2(shapes[label], former, (way, 0.0, 0.0)) for former in formers) > 40e-6, label
        if which == "2":
            assert box.min.Z == pytest.approx(-box.max.Z) and box.max.Z > 0.03
            assert sum(_wood_on_m(_parts(built)[label].outline, (0.0, 0.0), (5.0, 0.0))) > 0.02


@pytest.mark.parametrize("case", CASES)
def test_the_cover_and_the_glue_carry_the_lift(case: str) -> None:
    """Every check passes with the doublers. Without them the fore former would hang on its own 3 mm edges: more than
    the balsa under them holds across its grain."""
    built = flat_kit(case)
    checks = _checks(built)
    new = [name for name in checks if "cover" in name]
    assert len(new) == 8 and max(checks[name].ratio for name in new) <= 1.0
    pod, tabs = built.layout.pod, built.kit.tabs
    assert tabs is not None
    edge = 3.0 * tabs.former_sheets * ((pod.height_m / 2 - pod.corner_radius_m) * 1e3 - 1.5)
    assert checks[FORE].load_n / edge * 1.5 / (0.18 * 2.1) > 1.3


# The fore and the pin tab's loads and the flat height of the side, off the drawn parts; the sheet's length from former
# to former and its hole for the sleeve. Task 17b re-pins: g1 (closed design regenerated, 2026-12-29: 16 mm socket)
# fore 154.2 -> 124.4, pin 35.7 -> 41.1, long 32.6 -> 34.6, hole 14.7 -> 16.8; g1_hand (gust cap: lower joint loads, a
# 22 mm socket, two sheets in the fore former and no longer sheet) fore 393.4 -> 262.6, pin 69.5 -> 44.6, sheets 3 -> 2,
# long 43.2 -> 41.3, hole 24.7 -> 22.8.
HAND: Final[dict[str, dict[str, float]]] = {
    "g1": {"fore": 124.4, "pin": 41.1, "height": 100.2, "flat": 38.7, "sheets": 1, "long": 34.6, "hole": 16.8},
    "g1_hand": {"fore": 262.6, "pin": 44.6, "height": 112.7, "flat": 43.4, "sheets": 2, "long": 41.3, "hole": 22.8}}


@pytest.mark.parametrize("case", list(HAND))
def test_the_ratios_by_hand(case: str) -> None:
    h, ratios = HAND[case], {name: check.ratio for name, check in _checks(flat_kit(case)).items()}
    up = h["flat"] - 1.5
    assert ratios[FORE] == pytest.approx(
        1.17 * h["fore"] / 2 / (h["height"] * 1.5) * 1.5 / 2.1, rel=0.01)
    is_longer = bool(LONGER & set(_parts(flat_kit(case))))
    ahead = 30 * 2 * h["flat"] if is_longer else 6 * up  # on the cover: the longer sheet, or the strip
    lap = 3 * h["sheets"] * up + ahead + h["long"] * 2 * h["flat"] - math.pi / 4 * h["hole"] ** 2
    spot = (1.16 if is_longer else 1.5) * h["fore"] / 2 / (h["height"] * 1.5) * 1.5 / 2.1
    assert ratios[SPOT] == pytest.approx(spot, rel=0.01) and spot < 1.0
    assert ratios["fore former's glue to the cover"] == pytest.approx(h["fore"] / lap * 1.5 / 0.378, rel=0.02)
    butt = (4.5 + (1.5 if is_longer else 0.0)) * up  # the strip's end and the sheets'
    assert ratios["fore former's glue to its cover doublers"] == pytest.approx(h["fore"] / butt * 1.5 / 3.723, rel=0.02)
    assert ratios["pin former's glue to the cover"] == pytest.approx(h["pin"] / (9 * up) * 1.5 / 0.378, rel=0.02)
    assert ratios[PIN] == pytest.approx(
        2.0 * h["pin"] / 2 / (h["height"] * 1.5) * 1.5 / 2.1, rel=0.02)


def test_the_longer_sheet_takes_the_worst_spot_under_the_limit() -> None:
    """On HEAVY: 30 mm ahead of the fore former, as high as the flat side, past the crutch, the strip on it. Without
    it the check fails, and it comes only where it is needed and fits."""
    built = _heavy_kit()
    parts, checks = _parts(built), _checks(built)
    fore = part_solid(_foremost_sheet(built), S).bounding_box()
    sheet, strip = (part_solid(parts[label], S).bounding_box() for label in ("CD-R4", "CD-R1"))
    assert (sheet.min.X, sheet.max.X) == pytest.approx((fore.min.X - 0.030, fore.min.X), abs=1e-9)
    assert sheet.min.Z == pytest.approx(-sheet.max.Z) and strip.max.Y == pytest.approx(sheet.min.Y, abs=1e-9)
    assert checks[SPOT].ratio < 1.0
    assert 1.5 / 1.16 * checks[SPOT].ratio > 1.0  # with the strip alone
    for case in CASES:
        assert not LONGER & set(_parts(flat_kit(case)))
        assert _checks(flat_kit(case))[SPOT].ratio < 1.0
    for name in ("ST-1", "ST-4", "ST-5", "ST-8"):
        assert not any(s.start_m[0] < fore.min.X - 0.001 < s.end_m[0] for s in built.kit.linear
                       if s.label.startswith(name))


@pytest.mark.parametrize("gone", ["CD-R1", "CD-L2", "CD-R3", "CD-L4"])
def test_a_missing_doubler_is_noticed(gone: str) -> None:
    """The checks measure the kit's own parts (on HEAVY, which has the longer sheet)."""
    built = _heavy_kit()
    loads = plate_loads(built.sizing, S)
    with mock.patch.object(flat_wing_box, "joint_cases", _heavier_cases):
        chosen = choose_box(built.sizing, built.layout, built.kit.spar, (), S, loads)
    parts = tuple(p for p in built.kit.parts if p.label != gone)
    assert len(parts) == len(built.kit.parts) - 1
    bare: Kit = dataclasses.replace(built.kit, parts=parts, notes=(), side_plates=None, tabs=None)
    again = with_box_report(bare, built.layout, chosen, (), loads, S)
    report, place = again.side_plates, "pin" if gone[-1] == "3" else "fore"
    laps = [getattr(kit.tabs.flat.cover, place).lap_m2 for kit in (built.kit, again)]
    area = {p.label: p.outline.area for p in built.kit.parts}
    # the strip lies on the longer sheet here, and on the cover only when that is gone
    lost = {"CD-R1": 0.0, "CD-L4": area["CD-L4"] - area["CD-L1"]}.get(gone, area[gone])
    assert laps[0] - laps[1] == pytest.approx(lost, rel=1e-6, abs=1e-12)
    assert report is not None and "Do not build or fly this kit" in (report.fault or "")
    said = {"CD-L4": "at its worst spot", "CD-L2": "cover doubler past the crutch"}
    assert said.get(gone, f"{place} former's glue to") in (report.fault or "")


@pytest.mark.parametrize("case", CASES)
def test_the_crutch_keeps_its_rails_beside_the_notches(case: str) -> None:
    """The sheet passes the crutch in a notch of its edge, and the rail there keeps its 8 mm, beside the battery too."""
    built = flat_kit(case, None, True)
    sheet = part_solid(_parts(built)["CD-R2"], S).bounding_box()
    x, seen = 0.5 * (sheet.min.X + sheet.max.X), 0
    for part in (p for p in built.kit.parts if p.label.startswith("C-1") and "-D" not in p.label):
        at, outer = x - part.location.position.X, part.outline.bounding_box().max.Y
        whole, notched = (_wood_on_m(part.outline, (at, y), (at, -1.0)) for y in (1.0, outer - 0.00171))
        if whole:
            seen += 1
            assert sum(whole) == pytest.approx(sum(notched), abs=2e-5)  # nothing in the outer 1.7 mm
            assert min(whole) >= 0.008
    assert seen == 1


@pytest.mark.parametrize("case", [*CASES, HEAVY])
def test_the_lower_side_stringers_stop_at_the_sheet(case: str) -> None:
    built = _built(case)
    sheet = part_solid(_parts(built)["CD-R2"], S).bounding_box()
    front = part_solid(_parts(built)["CD-R4"], S).bounding_box().min.X if case == HEAVY else sheet.min.X
    for name in ("ST-5", "ST-8"):
        strips = [s for s in built.kit.linear if s.label.startswith(name)]
        ahead = max(s.end_m[0] for s in strips if s.start_m[0] < front)
        behind = min(s.start_m[0] for s in strips if s.end_m[0] > sheet.max.X)
        assert front - 0.001 < ahead <= front + 1e-9 and sheet.max.X - 1e-9 <= behind < sheet.max.X + 0.001


def test_the_doublers_are_booked_as_fuselage_mass() -> None:
    built = flat_kit("g1")
    booked = {e.item.name: (sizing_key(e.kind, e.family_or_role, e.item.name), e.item.mass_kg)
              for e in kit_mass_entries(built.kit, S)}
    assert {booked[label][0] for label in LABELS} == {"fuselage"}
    assert 0.004 < sum(booked[label][1] for label in LABELS) < 0.010
    assert booked["HL-01"][0] == "tail"


def test_the_build_sheet_says_how_the_cover_goes_on() -> None:
    said = " ".join(flat_kit("g1").kit.notes)
    for words in ("CD-R1 to CD-R3 and CD-L1 to CD-L3", "Lay the cover's grain along the pod", "at least 160 kg/m3",
                  "glue CD-R1, CD-R2 and CD-R3 against the formers from outside"):
        assert words in said, words
    said = " ".join(_heavy_kit().kit.notes)
    assert "CD-R1 to CD-R4 and CD-L1 to CD-L4" in said and "glue CD-R1 on CD-R4 and CD-L1 on CD-L4" in said


# ------------------------------------------------------------------------------------- a cheek in its place ---
def _seat_parts(with_strip: bool) -> dict[str, KitPart]:
    """Doublers and cheeks in (x, z) as `cover_doublers` and `nose_mount` draw them: g1's nose at 3.79 kg (Task 13p),
    the cheeks ending at the wing box's fore former at 256 mm."""
    from src.tools.fabrication.rib_outline import rect_face
    found = {}
    for side in "RL":
        found[f"NC-{side}"] = KitPart(f"NC-{side}", "plate", rect_face(0.066, -0.035, 0.256, 0.035), bd.Location())
        found[f"CD-{side}2"] = KitPart(f"CD-{side}2", "rib", rect_face(0.259, -0.043, 0.2934, 0.043), bd.Location())
        found[f"CD-{side}3"] = KitPart(f"CD-{side}3", "plate", rect_face(0.3362, 0.0015, 0.3422, 0.043), bd.Location())
        if with_strip:
            found[f"CD-{side}1"] = KitPart(f"CD-{side}1", "plate", rect_face(0.250, 0.0015, 0.256, 0.043),
                                           bd.Location())
    return found


def test_a_cheek_ending_at_the_fore_former_counts_as_its_strip() -> None:
    """Task 13p: where the nose's cheeks end at the wing box's fore former, CD-R1 / CD-L1 would lie in their place
    ("CD-R1 cannot get to its place: NC-R is in the way"). The kit leaves them out; the cheek, plate stock glued to the
    cover in its whole length and to the former's face, is measured instead over the strip's length from the crutch up:
    no more of it, though more of it is glued."""
    from src.tools.fabrication import cover_joint
    from src.tools.fabrication.flat_box import COVER_STRIP_M
    from src.tools.fabrication.rib_outline import rect_face
    from src.tools.sizing.pod_shape import PodShape
    pod = PodShape.flat(0.104, 0.112, 0.741, 0.060)
    former = [rect_face(-0.0505, 0.0, 0.0505, 0.0545)]

    def crossed(_faces: object, _y: float, levels: tuple[float, float]) -> float:
        return levels[1] - levels[0]
    seats = [cover_joint.joint(pod, _seat_parts(strip), [former], former, crossed, S).fore for strip in (True, False)]
    low = 0.5 * S.sheet_for("crutch").thickness_m
    behind = 0.0344 * 0.086
    assert seats[0].lap_m2 == pytest.approx(COVER_STRIP_M * (0.043 - low) + behind, rel=1e-9)
    assert seats[1].lap_m2 == pytest.approx(COVER_STRIP_M * (0.035 - low) + behind, rel=1e-9)
    assert seats[1].butt_m2 < seats[0].butt_m2  # the cheek stands 35 mm high against the former, the strip 43
    bare = {k: v for k, v in _seat_parts(False).items() if not k.startswith("NC-")}
    assert cover_joint.joint(pod, bare, [former], former, crossed, S).fore.lap_m2 == pytest.approx(behind, rel=1e-9)


def test_the_strip_is_left_out_only_where_a_cheek_ends_at_the_fore_former(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace
    from src.tools.fabrication import cover_doublers, nose_mount
    monkeypatch.setattr(nose_mount, "nose_places", lambda frame: SimpleNamespace(former_m=frame.end_m))

    def frame(end_m: float, sheet: bool = False, blunt: bool = True) -> object:
        return SimpleNamespace(end_m=end_m, layout=SimpleNamespace(pod=SimpleNamespace(has_blunt_nose=blunt)),
                               mount=SimpleNamespace(x_min_m=0.256, has_cover_sheet=sheet))
    assert cover_doublers.cheek_takes_strip(frame(0.256))
    assert not cover_doublers.cheek_takes_strip(frame(0.236))  # the nose's own former, ahead of the box
    assert not cover_doublers.cheek_takes_strip(frame(0.256, sheet=True))  # the longer sheet lies there too
    assert not cover_doublers.cheek_takes_strip(frame(0.256, blunt=False))


def test_the_build_sheet_and_the_order_name_the_doublers_that_are_cut() -> None:
    """Without CD-R1 / CD-L1 the sheet with the sleeve's hole is still CD-R2, and the build sheet says the cheeks take
    the strips' place."""
    from types import SimpleNamespace
    from src.tools.fabrication import joint_assembly
    from src.tools.fabrication.flat_wing_box import _sheets_note
    parts = [p for p in _seat_parts(False).values()]
    moves = joint_assembly._at_the_cover(parts)
    assert [m.labels for m in moves] == [("CD-R2", "CD-R3"), ("CD-L2", "CD-L3")]
    assert "CD-R2 over the end of the sleeve" in moves[0].text
    note = _sheets_note(SimpleNamespace(tab_sheets=2, fore_former="F-01"), parts, S)
    assert "CD-R2 to CD-R3 and CD-L2 to CD-L3 lead" in note and "take the place of CD-R1 and CD-L1" in note
    assert "CD-R1 to CD-R3" in _sheets_note(SimpleNamespace(tab_sheets=2, fore_former="F-01"),
                                            list(_seat_parts(True).values()), S)


def test_where_a_cheek_stands_in_the_cover_takes_the_bare_spread() -> None:
    """Review of Task 13p, item 4: COVER_SPREAD and SPOT_STRIP come from a model with a strip the full height of the
    side above the crutch (z 1.5 to 42.2 mm); a cheek reaches 35 mm. Where it stands in, the cover is checked with
    the bare factor, COVER_SPREAD_BARE, for both rows."""
    from src.tools.fabrication import cover_joint
    from src.tools.fabrication.rib_outline import rect_face
    from src.tools.sizing.pod_shape import PodShape
    pod = PodShape.flat(0.104, 0.112, 0.741, 0.060)
    former = [rect_face(-0.0505, 0.0, 0.0505, 0.0545)]

    def crossed(_faces: object, _y: float, levels: tuple[float, float]) -> float:
        return levels[1] - levels[0]
    strip, cheek = (cover_joint.joint(pod, _seat_parts(w), [former], former, crossed, S) for w in (True, False))
    assert not strip.cheek_ahead and cheek.cheek_ahead
    cases = [type('Case', (), {'name': 'a case'})()]
    rows = [{c.name: c for c in cover_joint.checks(j, lambda _c: 100.0, lambda _c: 100.0, cases, S)}
            for j in (strip, cheek)]
    for name, factor in ((cover_joint.FORE_COVER, cover_joint.COVER_SPREAD), (cover_joint.FORE_SPOT,
                                                                               cover_joint.SPOT_STRIP)):
        assert rows[1][name].ratio == pytest.approx(rows[0][name].ratio * cover_joint.COVER_SPREAD_BARE / factor)


def test_a_cheek_standing_in_carries_the_nose_and_the_fore_former_on_one_glue_line() -> None:
    """The cheek's glue to the cover takes the nose's load (`nose_checks`) and the fore former's (`cover_joint`): both
    in flight at the limit load factor, so they are added in one row."""
    from src.tools.fabrication.flat_wing_box import CHEEK_COVER_ROW, cheek_cover_row
    nose = [TabCheck("glue of the cheeks to the pod's cover", 0.194, "the limit load factor", 50.0)]
    box = [TabCheck("fore former's glue to the cover", 0.169, "pull-up", 300.0)]
    row = cheek_cover_row(True, nose, box)
    assert row is not None and row.name == CHEEK_COVER_ROW and row.ratio == pytest.approx(0.363)
    assert cheek_cover_row(False, nose, box) is None
