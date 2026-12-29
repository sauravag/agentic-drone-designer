"""Where a flat tail's spar ends on the other half's root rib, on every flat tail the kit builds (fault (m), rb-tail,
2026-12-29).

g1's contents design with its wing x 1.10 and its root x 1.09, on `test_nose_mount.PODS["g1"]` at station 0.36, was
refused: "TS-HL runs into HR-01 (0.3 mm^3)". The spar's square-cut end slants to the rib and rests half its end in it,
a wedge the check admits (`tail_clash.end_wedge_m3`), but only for an end whose middle lies on the rib's face, and
there it lay 1.13 micrometres off it: the spar was ended on the plane of the other half's root station, while that
rib is turned with its panel about its own spar (`tail_joint._turn`), which stands 9.6 mm from this one, so its face
stands off that plane where this spar meets it. These tests sweep the wing and root around g1, take the synthetic
flat g1_hand, and check the end's wedge against a solid boolean of a rod on a slab."""

import dataclasses
import math
from functools import lru_cache
from typing import Final, Sequence

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.schemas.fabrication import TubeStock  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME, AircraftLayout  # noqa: E402
from src.tools.fabrication import tail_clash, tail_joint  # noqa: E402
from src.tools.fabrication.kit import KitPart, TubePart, part_solid, tube_solid  # noqa: E402
from src.tools.fabrication.rib_outline import rect_face  # noqa: E402
from src.tools.fabrication.tail_spars import tail_spar_tubes  # noqa: E402
from tests.pod_fixtures import (FLAT_CASES, closed_design, common_m3, contents_design, flat_design,  # noqa: E402
                                flat_kit, flat_layout)
from tests.test_nose_mount import PODS  # noqa: E402

STATION: Final[float] = 0.36  # fault (m)'s wing station on PODS["g1"]
# The sweep: wing x scale and root thickness x scale around g1 (a root scale is 1 or more, `root_blend`). Not here,
# refused before their tails for faults of their own (2026-12-29, this worktree): wing x 0.9 with root x 1.0 (no wing
# bolt passes at WR-01) and x 1.05 (the wing spar too flexible); wing x 1.2 with any root ("a hole breaks out of rib
# HR-01", `rib_outline.drill`, a hole of the tail's root rib).
SWEEP: Final[tuple[tuple[float, float], ...]] = (
    (0.9, 1.09), (0.9, 1.2), (1.0, 1.0), (1.0, 1.05), (1.0, 1.09), (1.0, 1.2),
    (1.1, 1.0), (1.1, 1.05), (1.1, 1.09), (1.1, 1.2))
FAULT_M: Final[tuple[float, float]] = (1.1, 1.09)
PAIRS: Final[tuple[tuple[str, str], ...]] = (("TS-HL", "HR-01"), ("TS-HR", "HL-01"))
ON_FACE_M: Final[float] = 1e-9  # placed by arithmetic: only round-off between the end's middle and the face


@dataclasses.dataclass(frozen=True)
class Tail:
    layout: AircraftLayout
    ribs: tuple[KitPart, ...]
    rods: tuple[TubePart, ...]


def _tail_of(sizing, bom, station: float) -> Tail:
    layout = flat_layout(sizing, bom, station)
    tail = load_airfoil(TAIL_AIRFOIL_NAME)
    seats = tail_joint.seats(sizing, layout, tail, tail_spar_tubes(sizing, layout, tail, S), S)
    return Tail(layout, tail_joint.joined_ribs(layout, tail, seats, S), tail_joint.joined_rods(layout, seats, S))


def _scaled(wing: float, root: float):
    base, bom = contents_design("g1")
    update = {"wing_area_m2": base.wing_area_m2 * wing**2, "wingspan_m": base.wingspan_m * wing,
              "mean_chord_m": base.mean_chord_m * wing, "root_thickness_scale": root}
    return flat_design(base.model_copy(update=update), bom, PODS["g1"], STATION), bom


@lru_cache(maxsize=None)
def scaled_tail(wing: float, root: float) -> Tail:
    """g1's contents design scaled, as fault (m) builds it: its tail's ribs, plates and rods as cut."""
    return _tail_of(*_scaled(wing, root), STATION)


@lru_cache(maxsize=None)
def hand_tail() -> Tail:
    """The synthetic flat g1_hand's, at its balanced station on its own pod."""
    case = FLAT_CASES["g1_hand"]
    sizing, bom = closed_design("g1_hand")
    return _tail_of(flat_design(sizing, bom, case.pod, case.balanced), bom, case.balanced)


def _normal(part: KitPart) -> bd.Vector:
    return (part.location * bd.Location((0.0, 0.0, 1.0))).position - part.location.position


def _gap_m(rod: TubePart, part: KitPart) -> float:
    """From the middle of the rod's far end to the nearer face of the part, along the part's normal."""
    height = (bd.Vector(*rod.start_m) - part.location.position).dot(_normal(part))
    return min(abs(height), abs(height - S.sheet_for(part.family).thickness_m))


def _pair(tail: Tail, rod_label: str, rib_label: str) -> tuple[TubePart, KitPart]:
    return (next(r for r in tail.rods if r.label == rod_label), next(p for p in tail.ribs if p.label == rib_label))


# ------------------------------------------------------------------------- the end's geometry, alone ---
def _slab() -> KitPart:
    """A rib-thick slab 100 mm square, its faces at z = 0 and z = its thickness."""
    return KitPart("SLAB", "rib", rect_face(-0.05, -0.05, 0.05, 0.05), bd.Location((0.0, 0.0, 0.0)))


def _rod_on(slab: KitPart, tube: TubeStock, slope: float, tilt: float, into_m: float = 0.0) -> TubePart:
    """A rod whose far end's middle lies on the slab's top face (`into_m` below it), leaning `slope` in x and `tilt`
    in y for each metre up, its end square to its axis."""
    top = S.sheet_for(slab.family).thickness_m
    norm = math.sqrt(slope**2 + tilt**2 + 1.0)
    axis = (slope / norm, tilt / norm, 1.0 / norm)
    return TubePart("ROD", "tail_spar", tube, 0.03, (0.0, 0.0, top - into_m), axis)


@pytest.mark.parametrize("od_m, id_m, slope, tilt", [
    (0.004, 0.0, -0.0624, 0.0), (0.004, 0.0, -0.0624, 0.0036), (0.003, 0.0, 0.15, 0.0), (0.006, 0.004, 0.25, 0.0),
    (0.010, 0.008, 0.10, -0.05)])
def test_a_square_end_on_a_slanted_axis_shares_the_exact_wedge(od_m, id_m, slope, tilt):
    """A solid boolean of the rod and the slab against (2/3) (R^3 - r^3) tan(angle): the same to 0.2 %, OCC's own
    volume. The check admits it; a rod 1 mm further in it refuses."""
    slab, tube = _slab(), TubeStock(od_m=od_m, id_m=id_m)
    rod = _rod_on(slab, tube, slope, tilt)
    cos = 1.0 / math.sqrt(slope**2 + tilt**2 + 1.0)
    shared = common_m3(tube_solid(rod), part_solid(slab, S))
    assert shared == pytest.approx(tail_clash.end_wedge_m3(od_m, id_m, cos), rel=2e-3)
    assert shared <= tail_clash._end_allowance_m3(rod, slab, S) + tail_clash.CLASH_VOLUME_M3
    deeper = _rod_on(slab, tube, slope, tilt, into_m=0.001)
    assert common_m3(tube_solid(deeper), part_solid(slab, S)) > tail_clash._end_allowance_m3(deeper, slab, S)


# ----------------------------------------------------------------------------- the end, on the rib ---
@pytest.mark.parametrize("wing, root", [FAULT_M, (1.0, 1.0)])
@pytest.mark.parametrize("rod_label, rib_label", PAIRS)
def test_each_spars_far_end_lies_on_the_other_halfs_root_rib_as_built(wing, root, rod_label, rib_label):
    """The middle of the spar's far end on the inner face of the root rib across the boom, turned as it is built: on
    fault (m)'s case it lay 1.13 micrometres off it, on g1's own scale 0.47."""
    rod, rib = _pair(scaled_tail(wing, root), rod_label, rib_label)
    assert _gap_m(rod, rib) <= ON_FACE_M


def _says_clear(tail: Tail) -> list[tuple[str, str, float]]:
    return tail_clash.tail_clashes(tail.layout, tail.ribs, tail.rods, S)


@pytest.mark.parametrize("wing, root", SWEEP)
def test_the_sweep_builds_its_tail_with_no_rod_in_a_rib(wing, root):
    assert _says_clear(scaled_tail(wing, root)) == []


def test_g1_hand_builds_its_tail_with_no_rod_in_a_rib():
    tail = hand_tail()
    assert {r.label for r in tail.rods} >= {"TS-HL", "TS-HR"}
    assert _says_clear(tail) == []
    for rod_label, rib_label in PAIRS:
        assert _gap_m(*_pair(tail, rod_label, rib_label)) <= ON_FACE_M


def _moved_in(rods: Sequence[TubePart], label: str, by_m: float) -> tuple[TubePart, ...]:
    """`rods` with `label`'s far end `by_m` further out, along its axis."""
    def moved(rod: TubePart) -> TubePart:
        if rod.label != label:
            return rod
        start = tuple(p - by_m * a for p, a in zip(rod.start_m, rod.axis))
        return dataclasses.replace(rod, start_m=start, length_m=rod.length_m + by_m)
    return tuple(moved(rod) for rod in rods)


@pytest.mark.parametrize("rod_label, rib_label", PAIRS)
def test_a_spar_a_millimetre_into_the_rib_is_still_refused(rod_label, rib_label):
    tail = scaled_tail(*FAULT_M)
    found = tail_clash.tail_clashes(tail.layout, tail.ribs, _moved_in(tail.rods, rod_label, 0.001), S)
    assert [(rod, part) for rod, part, _ in found] == [(rod_label, rib_label)]
    assert found[0][2] > 1e-9  # more than a cubic millimetre: a millimetre of the rod's 12.6 mm^2


# ------------------------------------------------------------------------------- the kit, and its sheet ---
# Fault (m)'s whole kit does not build in this worktree for a fault of the nose's (`nose_checks`: a division by a free
# length of nothing, with only the cruise motor placed); g1_hand's does, and its spars end on the root ribs as (m)'s.
def test_g1_hands_sheet_gives_each_ends_own_proud():
    """The sheet's figure for what a slanting end stands proud of the other half's root rib, which the builder files
    flush, is R sin(angle) to that rib as it is built (its face tilted by the panel's turn too), worked out here from
    the rib's own normal; each spar stands out of its far wall as far as that rib, to the sheet's 0.1 mm."""
    kit = flat_kit("g1_hand").kit
    parts, tubes = {p.label: p for p in kit.parts}, {t.label: t for t in kit.tubes}
    proud = max(0.5 * tubes[rod].tube.od_m * math.sqrt(1.0 - bd.Vector(*tubes[rod].axis).dot(_normal(parts[rib])) ** 2)
                for rod, rib in PAIRS)
    note = next(n for n in kit.notes if n.startswith("The tail on the boom"))
    assert f"stands up to {proud * 1e3:.2f} mm proud on one side, so file it flush" in note
    assert "as far as the other half's root rib (TS-HR 0.7 mm and TS-HL 0.7 mm)" in note
