"""The tail's spars through a flat pod's boom, on g1's flat kit (rb-faults, 2026-12-29): where each spar starts across
the boom and where it stops, and that no tail rib or plate shares wood with a tail rod."""

import dataclasses
import math
from typing import Final

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME  # noqa: E402
from src.tools.aero_cad.structure import SPAR_CHORD_STATION  # noqa: E402
from src.tools.fabrication import tail_joint  # noqa: E402
from src.tools.fabrication.kit import KitPart, TubePart, part_solid, tube_solid  # noqa: E402
from src.tools.fabrication.rib_outline import camber_point, keeps_web, notched_profile  # noqa: E402
from src.tools.fabrication.tail_parts import (panel_planform, panel_start_m, tail_spar_depth_end_m,  # noqa: E402
                                              tail_spar_hole)
from src.tools.fabrication.tail_spars import tail_spar_tubes  # noqa: E402
from tests.pod_fixtures import closed_design, common_m3  # noqa: E402

TAIL_PANELS: Final[tuple[str, ...]] = ("HR-", "HL-", "V-")
TAIL_RODS: Final[tuple[str, ...]] = ("TS-", "TP-", "TJ-")
CLASH_M3: Final[float] = 1e-12  # `build_kit.CLASH_VOLUME_M3`: float round-off of two faces that touch
ON_FACE_M: Final[float] = 1e-6  # a rod's end whose middle is this close to a face rests on it


def _tubes(kit) -> dict[str, TubePart]:
    return {t.label: t for t in kit.tubes}


def _seats(layout) -> dict[str, tail_joint.PanelSeat]:
    sizing, _ = closed_design("g1")
    tail = load_airfoil(TAIL_AIRFOIL_NAME)
    return {s.name: s for s in tail_joint.seats(sizing, layout, tail, tail_spar_tubes(sizing, layout, tail, S), S)}


# ---------------------------------------------------------------------------------- (a) the far end ---
def _gap_m(rod: TubePart, part: KitPart) -> float:
    """From the middle of the rod's far end to the nearer face of the part as built, along the part's normal."""
    height = (bd.Vector(*rod.start_m) - part.location.position).dot(_normal(part))
    return min(abs(height), abs(height - S.sheet_for(part.family).thickness_m))


def test_a_horizontal_tail_spar_ends_on_the_other_halfs_root_rib(g1_kit, g1_kit_inputs):
    """By hand, g1: the boom is 25 mm across, so its wall is 12.5 mm from its axis; the tail's root ribs start where
    the boom does (`panel_start_m`: 12.5 mm) and stand outboard of that. A spar through the boom may stand out
    PAST_M = 1 mm past the far wall, to 13.5 mm, but the other half's root rib is there from 12.5 mm on and has no
    hole for it: it ends on that rib's face as built, which is turned with its panel (the tail lane's b91b9c5c), so
    within a micrometre of 12.5 mm. The fin has nothing under the boom: its spar still stands out to 13.5 mm."""
    layout = g1_kit_inputs[0]
    rods = {r.label: r for r in tail_joint.joined_rods(layout, tuple(_seats(layout).values()), S)}
    boom = layout.tail_boom
    assert boom is not None
    parts, tubes = {p.label: p for p in g1_kit.parts}, _tubes(g1_kit)
    for spar, rib, side in (("TS-HL", "HR-01", 1.0), ("TS-HR", "HL-01", -1.0)):
        assert _gap_m(tubes[spar], parts[rib]) == pytest.approx(0.0, abs=1e-9), spar
        assert tubes[spar].start_m[1] == pytest.approx(side * 0.0125, abs=1e-6), spar
    assert rods["TS-V"].start_m[2] == pytest.approx(boom.z_m - 0.0135, abs=1e-9)


def test_g1s_right_spar_is_a_millimetre_shorter(g1_kit_inputs):
    """By hand, g1's TS-HR: its last rib stands at 139.29 mm (the depth end, 158.29 mm, less 19 whole millimetres to
    the first station where its rib keeps the web round the spar, which stands 5.78 mm ahead of its line); the spar
    ends a rib (1.5 mm) and PAST_M (1 mm) past it, at 141.79 mm, and starts at -12.5 mm: 154.29 mm across the span,
    times hypot(1, 0.0625) = 1.00195 for its sweep, 154.59 mm long (155.59 mm when it started at -13.5 mm)."""
    layout = g1_kit_inputs[0]
    seats = _seats(layout)
    assert seats["HR"].ribs.stations[seats["HR"].ribs.carried - 1] == pytest.approx(0.13929, abs=1e-5)
    rods = {r.label: r for r in tail_joint.joined_rods(layout, tuple(seats.values()), S)}
    assert rods["TS-HR"].length_m == pytest.approx(0.15459, abs=2e-5)


def _normal(part: KitPart) -> bd.Vector:
    return (part.location * bd.Location((0.0, 0.0, 1.0))).position - part.location.position


def _end_wedge_m3(rod: TubePart, part: KitPart) -> float:
    """What a square-cut end of `rod` that rests on a face of `part` shares with it: the rod crosses the face's normal
    at an angle, so half its end stands past its centre, by R sin(angle) at most; a wedge of (2/3) (R^3 - r^3)
    tan(angle) for a tube of radii R and r. On g1's 4 mm rod, 0.33 mm^3, 0.125 mm deep: less than the kit's 0.2 mm fit
    clearance (`DEFAULT_FIT_CLEARANCE_M`)."""
    along = abs(sum(a * n for a, n in zip(rod.axis, _normal(part))))
    if along <= 0.0:
        return 0.0
    cubes = (0.5 * rod.tube.od_m) ** 3 - (0.5 * rod.tube.id_m) ** 3
    slab = 0.25 * math.pi * (rod.tube.od_m**2 - rod.tube.id_m**2) * ON_FACE_M / along  # its middle 1 um past the face
    return 2.0 / 3.0 * cubes * math.sqrt(max(1.0 - along**2, 0.0)) / along + slab


def test_no_tail_rib_or_plate_shares_wood_with_a_tail_rod(g1_kit):
    """Every rib and root plate of g1's tail against every rod of it: none shares more than the wedge of a rod's end
    that rests on its face (`_end_wedge_m3`), so no rod runs into a rib that has no hole for it."""
    parts = [p for p in g1_kit.parts if p.label.startswith(TAIL_PANELS)]
    rods = [t for t in g1_kit.tubes if t.label.startswith(TAIL_RODS)]
    found = []
    for part in parts:
        solid = part_solid(part, S)
        for rod in rods:
            shared = common_m3(solid, tube_solid(rod))
            if shared > _end_wedge_m3(rod, part) + CLASH_M3:
                found += [f"{part.label} / {rod.label}: {shared * 1e9:.2f} mm^3"]
    assert not found, found


# ------------------------------------------------------------------------------- (b) the outer end ---
def _station(rod: TubePart, side: float) -> float:
    """The panel station (y out along the panel) of a horizontal tail spar's outer end."""
    return side * (rod.start_m[1] + rod.length_m * rod.axis[1])


def _x_at(rod: TubePart, y_m: float) -> float:
    return rod.start_m[0] + rod.axis[0] * (y_m - rod.start_m[1]) / rod.axis[1]


@pytest.mark.parametrize("name, side", [("HR", 1.0), ("HL", -1.0)])
def test_each_horizontal_tail_spar_runs_to_its_stop(g1_kit, g1_kit_inputs, name, side):
    """Each spar of g1's horizontal tail ends a rib and PAST_M past its last rib, which stands at the tip, at the depth
    end, or where a rib 1 mm (`tail_joint.STEP_M`) further out could not keep the web round the spar where the spar
    is: off its line by as much as the boom made it move (TS-HR 5.78 mm ahead, so its rib stops at 139.29 mm, not at
    the 158.29 mm the depth on its line would admit)."""
    layout, tail = g1_kit_inputs[0], load_airfoil(TAIL_AIRFOIL_NAME)
    rod = _tubes(g1_kit)[f"TS-{name}"]
    surface = next(t for t in layout.tail_surfaces if t.name == "htail")
    plan = panel_planform(surface)
    t_rib = S.sheet_for("rib").thickness_m
    last = _station(rod, side) - t_rib - tail_joint.PAST_M
    line = plan.x_le_at(last) + camber_point(tail, plan.chord_at(last), SPAR_CHORD_STATION)[0]
    shift = _x_at(rod, side * last) - line

    def holds(s: float) -> bool:
        hole = tail_spar_hole(plan, tail, rod.tube, 1, s, S, shift)
        return keeps_web(notched_profile(tail, plan.chord_at(s), S), hole, [])
    start = panel_start_m(layout, surface, S)
    limit = min(plan.semi_span_m - t_rib - tail_joint.PAST_M, tail_spar_depth_end_m(plan, start, rod.tube, tail, S))
    assert holds(last)
    assert last == pytest.approx(limit, abs=1e-9) or not holds(last + tail_joint.STEP_M)


# --------------------------------------------------------------------------------- the kit's check ---
def test_the_kits_check_finds_a_rod_in_a_root_rib(g1_kit, g1_kit_inputs):
    """`tail_clash.tail_clashes` on g1's kit as built finds nothing; with TS-HL a millimetre longer at its far end, as
    it was cut before (standing out of the boom into HR-01), it finds HR-01 and its 12.6 mm^3."""
    from src.tools.fabrication import tail_clash  # noqa: PLC0415

    layout = g1_kit_inputs[0]
    assert tail_clash.tail_clashes(layout, g1_kit.parts, g1_kit.tubes, S) == []
    left = _tubes(g1_kit)["TS-HL"]
    back = 0.001 / abs(left.axis[1])
    longer = dataclasses.replace(left, start_m=tuple(p - back * a for p, a in zip(left.start_m, left.axis)),
                                 length_m=left.length_m + back)
    tubes = tuple(longer if t.label == "TS-HL" else t for t in g1_kit.tubes)
    found = tail_clash.tail_clashes(layout, g1_kit.parts, tubes, S)
    assert [(rod, part) for rod, part, _ in found] == [("TS-HL", "HR-01")]
    assert found[0][2] == pytest.approx(12.6e-9, rel=0.02)


def test_the_wedge_of_a_resting_end_by_hand():
    """g1's 4 mm rod at 3.58 degrees to the rib's normal (its sweep, tan = 0.0625): (2/3) 2^3 0.0625 = 0.333 mm^3; a
    10 x 8 mm tube at the same angle: (2/3) (5^3 - 4^3) 0.0625 = 2.542 mm^3; along the face, none."""
    from src.tools.fabrication.tail_clash import end_wedge_m3  # noqa: PLC0415

    cos = 1.0 / math.hypot(1.0, 0.0625)
    assert end_wedge_m3(0.004, 0.0, cos) == pytest.approx(0.3333e-9, rel=1e-3)
    assert end_wedge_m3(0.010, 0.008, cos) == pytest.approx(2.5417e-9, rel=1e-3)
    assert end_wedge_m3(0.004, 0.0, 0.0) == 0.0


def test_g1_hands_tube_spars_and_their_rods_end_on_the_other_root_rib():
    """The synthetic flat g1_hand (tests/pod_fixtures): its root ribs start at 14.7 mm (the layout's 29.4 mm boom), its
    boom is a 28 mm tube, so a rod through it would stand out to 15 mm, into the other half's root rib; its 10 x 8 mm
    spars and the 8 mm rods in them end at 14.7 mm, and the kit's check finds nothing else."""
    from src.tools.fabrication import tail_clash  # noqa: PLC0415
    from src.tools.fabrication.tubes import tail_boom_tube  # noqa: PLC0415
    from tests.pod_fixtures import flat_kit  # noqa: PLC0415

    built = flat_kit("g1_hand")
    surface = next(t for t in built.layout.tail_surfaces if t.name == "htail")
    root = panel_start_m(built.layout, surface, S)
    boom = built.layout.tail_boom
    assert boom is not None
    wall = 0.5 * tail_boom_tube(boom, S).od_m
    assert root == pytest.approx(0.0147, abs=1e-4) and wall == pytest.approx(0.014, abs=1e-9)
    assert wall < root < wall + tail_joint.PAST_M
    tubes, parts = _tubes(built.kit), {p.label: p for p in built.kit.parts}
    for label, rib, side in (("TS-HL", "HR-01", 1.0), ("TJ-HL", "HR-01", 1.0), ("TS-HR", "HL-01", -1.0),
                             ("TJ-HR", "HL-01", -1.0)):
        assert _gap_m(tubes[label], parts[rib]) == pytest.approx(0.0, abs=1e-9), label
        assert tubes[label].start_m[1] == pytest.approx(side * root, abs=1e-6), label
    assert tail_clash.tail_clashes(built.layout, built.kit.parts, built.kit.tubes, S) == []
