"""review-17d, the battery web: two component openings in the crutch closer than a rail are parted by a crossbar.

Every crutch opening is its component's footprint and half COMPONENT_GAP_M round it, and the packer stands neighbours a
whole gap apart: two components packed nose to tail at the gap give openings that touch. On g1 the avionics bay's
opening (219.0 to 401.0 mm, +/-30.5) and the battery's (from 401.0) touch, and the hair of wood between them is the
only tie between the crutch's two halves (the bay's opening reaches the crutch's front, the battery's the boom's slot).
Joining them cut the crutch in two; it was withdrawn. Each facing end is shortened, by at most its half gap (as
`crutch_rails` shortens an inner end), toward a crossbar as wide as a rail (8 mm): the controller's rulings of
2026-12-31. An end gives what it holds free: a battery's ends hold the strips that stop it fore and aft and give
nothing; any other end gives up to its half gap, and its tray `P-<name>` shortens with its opening, so the tray still
goes down through it. On g1 the bay gives 5 mm and the battery none: a 5 mm bar, told to the builder. A bar that would
be under MIN_WEB_M is refused in words; any other pair of holes closer than MIN_WEB_M is still refused."""

import tempfile
from pathlib import Path

import pytest

pytest.importorskip("build123d")

import build123d as bd  # noqa: E402

from src.tools.fabrication.component_rooms import parted_openings  # noqa: E402
from src.tools.fabrication.formers import MIN_WEB_M  # noqa: E402

BAY = (0.219, -0.0305, 0.401, 0.0305)
PACK = (0.40101, -0.0378, 0.54221, 0.0378)


RAIL, HALF_GAP = 0.008, 0.005


def test_each_end_gives_what_it_holds_free_toward_a_rail_wide_bar() -> None:
    (bay, pack), bars, refused = parted_openings([BAY, PACK], RAIL, MIN_WEB_M, [HALF_GAP, HALF_GAP])
    assert pack[0] - bay[2] == pytest.approx(RAIL) and bars == [] and refused == []
    assert 0.0 < BAY[2] - bay[2] <= HALF_GAP and 0.0 < pack[0] - PACK[0] <= HALF_GAP
    assert (bay[1], bay[3], pack[1], pack[3]) == (BAY[1], BAY[3], PACK[1], PACK[3])  # widths as they were


def test_a_battery_gives_nothing_so_the_bay_gives_its_half_gap_and_the_bar_is_told() -> None:
    (bay, pack), bars, refused = parted_openings([BAY, PACK], RAIL, MIN_WEB_M, [HALF_GAP, 0.0])
    assert pack == PACK and BAY[2] - bay[2] == pytest.approx(HALF_GAP)
    assert len(bars) == 1 and bars[0][1] == pytest.approx(0.00501) and refused == []


def test_two_ends_that_give_nothing_leave_a_pair_refused() -> None:
    boxes, bars, refused = parted_openings([BAY, PACK], RAIL, MIN_WEB_M, [0.0, 0.0])
    assert boxes == [BAY, PACK] and refused == [(0, 1, pytest.approx(0.00001))]


def test_openings_a_rail_apart_or_side_by_side_are_left_alone() -> None:
    apart = (BAY[2] + RAIL, PACK[1], PACK[2] + RAIL, PACK[3])
    beside = (0.30, 0.0405, 0.35, 0.06)
    assert parted_openings([BAY, apart], RAIL, MIN_WEB_M, [HALF_GAP] * 2) == ([BAY, apart], [], [])
    assert parted_openings([BAY, beside], RAIL, MIN_WEB_M, [HALF_GAP] * 2) == ([BAY, beside], [], [])


def test_two_batteries_nose_to_tail_are_refused_in_words() -> None:
    from src.tools.aero_cad.placed import PlacedComponent  # noqa: PLC0415
    from src.tools.fabrication.component_rooms import rooms_x_m  # noqa: PLC0415
    from src.tools.fabrication.tubes import KitUnavailable  # noqa: PLC0415

    fore = PlacedComponent("battery", "box", 0.5, (0.10, 0.07, 0.04), (0.30, 0.0, -0.03), is_internal=True)
    aft = PlacedComponent("battery_2", "box", 0.5, (0.10, 0.07, 0.04), (0.41, 0.0, -0.03), is_internal=True)
    with pytest.raises(KitUnavailable, match="battery and the battery_2 leave 0.0 mm of wood between them"):
        rooms_x_m([fore, aft], RAIL)


def test_two_holes_a_millimetre_apart_that_are_not_a_component_pair_are_still_refused() -> None:
    from src.tools.fabrication.kit import KitPart  # noqa: PLC0415
    from src.tools.fabrication.kit_webs import thin_webs  # noqa: PLC0415
    from src.tools.fabrication.rib_outline import rect_face  # noqa: PLC0415

    sheet = rect_face(0.0, -0.05, 0.2, 0.05).cut(rect_face(0.02, -0.01, 0.05, 0.01),
                                                  rect_face(0.051, -0.01, 0.08, 0.01))
    part = KitPart("T-1", "crutch", sheet.faces()[0], bd.Location())
    assert thin_webs(part)


def test_g1_kit_first_balance_builds_its_balanced_station() -> None:
    """RED before the parting: the balanced candidate (SM 0.102) was refused for 0.01 mm of wood."""
    import tests.test_wiring as tw  # noqa: PLC0415
    from tests.pod_fixtures import closed_design  # noqa: PLC0415

    tmp = Path(tempfile.mkdtemp())
    sizing, bom = closed_design("g1")

    def analyse(layout):  # noqa: ANN001, ANN202
        return tw.OmlAnalysis(tw._synthetic_aero(layout), tmp / "oml.vsp3", tw._synthetic_oml(layout, tmp / "o.step"))

    result = tw.balance_design(sizing, bom, analyse).packing
    assert result.kit is not None, result.kit_warning
    assert result.is_balanced
    crutch = next(p for p in result.kit.parts if p.label == "C-1")
    outer = crutch.outline.outer_wire()
    assert all(w.distance_to(outer) >= MIN_WEB_M - 1e-6 for w in crutch.outline.inner_wires())


def test_the_packed_g1_crutch_keeps_its_halves_tied_by_the_bays_half_gap_and_its_tray_follows() -> None:
    """The packed g1 (test_nose_mount) built with its halves tied by 0.01 mm. The bay (to 396.0 mm) gives its 5 mm,
    the battery (from 406.004, its strips at both ends) none: a 5 mm bar at 396.0 to 401.004, told; the bay's tray ends
    where its opening does, and the bay stands wholly on it."""
    from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: PLC0415
    from src.tools.fabrication.kit import part_solid  # noqa: PLC0415
    from tests.test_nose_mount import packed  # noqa: PLC0415

    p = packed("g1")
    crutch = next(q for q in p.kit.parts if q.label == "C-1")
    x0 = crutch.location.position.X
    bay, pack = sorted(b for b in crutch.openings if b[1] < 0.0 < b[3] and b[3] - b[1] > 0.05)[:2]
    battery = next(c for c in p.result.components if c.name == "battery")
    bay_parts = [c for c in p.result.components if c.is_internal and c.x_max < battery.x_min]  # the bay's contents
    bay_end = max(c.x_max for c in bay_parts)  # 396.0: the bay gives its whole half gap
    assert (x0 + bay[2], x0 + pack[0]) == pytest.approx((bay_end, battery.x_min - 0.005), abs=1e-6)
    tray = part_solid(next(q for q in p.kit.parts if q.label == "P-avionics_bay"), S).bounding_box()
    assert tray.max.X == pytest.approx(bay_end, abs=1e-6) and tray.min.X <= min(c.x_min for c in bay_parts)
    middle = 0.5 * (bay_end + battery.x_min - 0.005)  # 398.5 mm: the pack stands at 406.004
    assert (f"C-1 has a bar only 5.0 mm wide between two openings, {middle * 1e3:.0f} mm from the pod's front: handle "
            "the crutch with care until it is glued to the formers") in p.kit.notes


def test_a_bar_under_a_rail_is_told_to_the_builder_with_its_width_and_place() -> None:
    from src.tools.fabrication.crutch import crutch_bar_notes  # noqa: PLC0415
    from src.tools.fabrication.kit import KitPart  # noqa: PLC0415
    from src.tools.fabrication.rib_outline import rect_face  # noqa: PLC0415

    x0 = 0.219  # the crutch's local frame starts at its front
    # a 6 mm bar, its middle at 219 + 179 = 398 mm
    openings = ((0.0, -0.0305, 0.176, 0.0305), (0.182, -0.0378, 0.32, 0.0378))
    part = KitPart("C-1", "crutch", rect_face(0.0, -0.05, 0.4, 0.05), bd.Location((x0, 0.0, 0.0)), openings=openings)
    assert crutch_bar_notes(part, RAIL) == [
        "C-1 has a bar only 6.0 mm wide between two openings, 398 mm from the pod's front: handle the crutch with "
        "care until it is glued to the formers"]
    wide = dataclasses_replace(part, openings=((0.0, -0.0305, 0.174, 0.0305), (0.182, -0.0378, 0.32, 0.0378)))
    assert crutch_bar_notes(wide, RAIL) == []


def dataclasses_replace(part, **changes):  # noqa: ANN001, ANN003, ANN201
    import dataclasses  # noqa: PLC0415

    return dataclasses.replace(part, **changes)


def test_the_kit_tells_the_builder_what_the_crutch_says_of_its_bars() -> None:
    from unittest.mock import patch  # noqa: PLC0415

    import src.tools.fabrication.build_kit as bk  # noqa: PLC0415
    import tests.test_nose_mount as tm  # noqa: PLC0415

    sizing, bom = tm.contents_design("g1")
    design = tm.flat_design(sizing, bom, tm.PODS["g1"], tm.STATIONS["g1"])
    layout = tm.flat_layout(design, bom, tm.STATIONS["g1"])
    step = tm._synthetic_oml(layout, Path(tempfile.mkdtemp()) / "oml.step")
    aero = tm._synthetic_aero(layout, tm._np_offset("g1", design, layout))
    with patch.object(bk, "crutch_bar_notes", lambda part, bar_m: [f"BAR of {part.label} under {bar_m * 1e3:.0f}"]):
        result = tm.pack_layout(design, bom, aero, layout, step, tm.S)
    assert "BAR of C-1 under 8" in result.kit.notes
