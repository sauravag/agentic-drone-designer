"""EPP kit (spec 6.5): foam panels split into equal segments on the continuous spar, spar channels sized to the tube
OD plus the fit clearance, control surfaces cut from the core at the hinge line, servo pocket, nose block and belly
pad; no ribs, LE/TE stock, film or D-box on foam surfaces; the plywood root rib and the V-tail root block kept; foam
mass from solid volume x density, and the as-built mass agreeing with sizing (`MASS_CONVERGENCE_TOLERANCE`).

Task 16 (the round kit retired, 2026-12-29): the app built no kit for an EPP design (hand-launched, so on a round pod;
since 2026-12-31 the EPP boom-end pusher is flat, `test_hand_launched_flat_pod`).
The foam kit's rules live on in the flat kit: the kit here is g1_epp_hand's, a foam-winged V-tail pusher, on the flat
pod the kit pod search finds for it (`test_flat_foam_blocks._foam_kit`, from the pinned inputs of
tests/data/flat_kit_inputs). The round examples (the pusher and tractor on the NextVision Raptor) stay for what needs no
kit: their sizing, their spar plan and the tractor's surface parts (the pusher sized round on purpose); asked for a kit
they get the round-pod refusal."""

import dataclasses
import re
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional, Sequence

import build123d as bd
import pytest

from src.pipeline import MASS_CONVERGENCE_TOLERANCE
from src.schemas.fabrication import DEFAULT_FABRICATION, TubeStock
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import AILERON_ETA, TAIL_AIRFOIL_NAME, TAIL_CONTROL_ETA, layout_from_sizing
from src.tools.fabrication import build_kit as build_kit_module
from src.tools.fabrication import epp_kit
from src.tools.fabrication.belly_window import belly_windows
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.foam_export import foam_sections
from src.tools.fabrication.foam_parts import (FoamPart, channel_diameter_m, check_servo_pocket, foam_blocks,
                                              foam_panels, nose_bay_m, panel_spans, servo_pocket_web_m)
from src.tools.fabrication.kit import Kit, KitUnavailable, part_solid, tube_solid
from src.tools.fabrication.kit_mass import kit_mass_items
from src.tools.fabrication.rib_outline import camber_point
from src.tools.fabrication.round_pod_kit import NO_ROUND_KIT
from src.tools.fabrication.tail_parts import TAIL_HINGE_FRACTION, panel_planform, panel_start_m
from src.tools.fabrication.tubes import FOAM_CHANNEL_WALL_M, SparSegment
from src.tools.fabrication.wing_parts import AILERON_HINGE_FRACTION, SERVO_CHORD_FRACTION, spar_member_at
from src.tools.sizing.errors import SparTubeError
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.tools.sizing.pod_pass import round_pod_reason
from tests.cad_helpers import (RAPTOR_EPP_LIGHT_PUSHER_RATING_MS, RAPTOR_EPP_PUSHER_RATING_MS, EppCase, epp_case,
                               epp_requirements)
from tests.pod_fixtures import contents_design
from tests.round_pods import round_pods
from tests.test_flat_foam_blocks import CASE, RUNNER_M, _foam_kit, _with_window

SETTINGS = DEFAULT_FABRICATION
VOLUME_REL = 1e-6
GEOM_TOL_M = 1e-4
EMPTY_M3 = 1e-12
FLAT_STATION = 0.30  # the middle of the flat foam kit's wing stations (test_flat_foam_blocks.PLACES)


@dataclass(frozen=True)
class FlatEpp:
    """g1_epp_hand's foam kit on its flat pod (module docstring): what the round pusher's case gave these tests."""

    sizing: Any
    bom: Any
    layout: Any
    placed: tuple
    kit: Kit


@pytest.fixture(scope="module")
def flat() -> FlatEpp:
    built = _foam_kit(FLAT_STATION)
    return FlatEpp(built.sizing, contents_design(CASE)[1], built.layout, built.components, built.kit)


@pytest.fixture(scope="module")
def tractor(catalog: Path) -> EppCase:
    """The tractor example: sized and placed; no kit (a hand-launched design's pod is round)."""
    return epp_case(catalog, "pod_boom_tractor", SETTINGS)


@pytest.fixture(scope="module")
def pusher(catalog: Path) -> EppCase:
    """The reference pusher, sized and placed on the round pod (`round_pods`): no kit on a round pod. Since
    2026-12-31 the app gives it a flat pod (`test_the_app_now_gives_the_pusher_a_flat_pod`); this round one stays for
    its spar plan, as the round tractor does."""
    with round_pods():
        case = epp_case(catalog, "single_boom_vtail_pusher", SETTINGS, gust_rating_ms=RAPTOR_EPP_PUSHER_RATING_MS)
    assert case.kit is None and case.refusal is not None and case.refusal.startswith(NO_ROUND_KIT), case.refusal
    return case


# A lighter flight of the pusher (0.6 h at 9.6 m/s, RAPTOR_EPP_LIGHT_PUSHER_RATING_MS): its spar seats at sizing's own
# pod, so its spar notes are tested at that pod. Not a reference mission; no kit (a round pod).
LIGHT_EPP_ENDURANCE_H = 0.6


@pytest.fixture(scope="module")
def light_pusher(catalog: Path) -> EppCase:
    with round_pods():  # as `pusher`
        case = epp_case(catalog, "single_boom_vtail_pusher", SETTINGS, endurance_hours=LIGHT_EPP_ENDURANCE_H,
                        gust_rating_ms=RAPTOR_EPP_LIGHT_PUSHER_RATING_MS)
    assert case.kit is None and case.refusal is not None and case.refusal.startswith(NO_ROUND_KIT), case.refusal
    return case


@dataclass(frozen=True)
class TractorSurfaces:
    """The tractor's EPP surfaces without a kit: the spar plan, the surface parts and tail spar tubes `build_kit`
    plans, and the foam panels cut from them (no kit parts or tubes to relieve them for: the cutting at the hinge line,
    the panel split and the mirrors do not depend on them)."""

    spar: Any
    parts: tuple
    tail_tubes: tuple
    edges: tuple
    covering: tuple
    panels: tuple


@pytest.fixture(scope="module")
def tractor_surfaces(tractor: EppCase) -> TractorSurfaces:
    sizing, layout = tractor.sizing, tractor.layout
    airfoil, tail = load_airfoil(layout.airfoil), load_airfoil(TAIL_AIRFOIL_NAME)
    spar = epp_kit.epp_spar_plan(sizing, layout, SETTINGS)
    surfaces = build_kit_module.kit_surfaces(sizing, layout, airfoil, tail, spar, SETTINGS)
    panels = foam_panels(layout, airfoil, tail, spar, surfaces.tail_members, (), (), sizing.epp_panel_density_kg_m3,
                         SETTINGS)
    return TractorSurfaces(spar, surfaces.parts, surfaces.tail_tubes, surfaces.edges, surfaces.covering, panels)


def _accept(nose: FoamPart) -> Optional[str]:
    """A nose check that holds for any block: `foam_blocks` then builds the minimum length (geometry tests)."""
    return None


def _runners(layout: Any) -> tuple[float, float]:
    """Where the flat pod's runners stand: their length back from 0.8 of the pod."""
    end = 0.8 * layout.pod.length_m
    return end - RUNNER_M, end


def _flat_blocks(layout: Any, placed: Sequence) -> tuple[FoamPart, ...]:
    """The flat pod's nose block, strip and runners from `foam_blocks` at the minimum sizes, cut clear of the placed
    components only."""
    return foam_blocks(layout, placed, (), (), 60.0, SETTINGS, SETTINGS.epp_belly_pad_thickness_m, _accept,
                       _runners(layout))


def _foam(kit: Kit, kind: str) -> list[FoamPart]:
    return [f for f in kit.foam if f.kind == kind]


def _by_label(kit: Kit) -> dict[str, FoamPart]:
    return {f.label: f for f in kit.foam}


def _bbox(shape: bd.Shape) -> bd.BoundBox:
    return shape.bounding_box()


def _common_m3(a: bd.Shape, b: bd.Shape) -> float:
    common = a.intersect(b)
    pieces = common if isinstance(common, list) else ([] if common is None else [common])
    return sum(piece.volume for piece in pieces)


def _wing_panels(kit: Kit, side: str = "R") -> list[FoamPart]:
    return [f for f in _foam(kit, "panel") if f.label.startswith(f"FP-W{side}")]


def test_the_app_now_gives_the_pusher_a_flat_pod(pusher: EppCase) -> None:
    """Task 1 of the hand-launched flat pod plan (2026-12-31): the app gives the hand-launched EPP boom-end pusher a
    flat pod. Sized on a round pod all the same, it is refused a kit in the round pod's words."""
    assert round_pod_reason(epp_requirements("single_boom_vtail_pusher")) is None
    assert pusher.layout.pod.is_round and str(pusher.refusal).startswith(NO_ROUND_KIT)


# ------------------------------------------------------------------------------------------ panels ---
def test_panels_split_into_equal_segments_no_longer_than_limit(flat: FlatEpp) -> None:
    assert [s for span in panel_spans(0.0, 1.4, 1.0) for s in span] == pytest.approx([0.0, 0.7, 0.7, 1.4])
    assert [s for span in panel_spans(0.1, 1.1, 1.0) for s in span] == pytest.approx([0.1, 1.1])  # exactly the limit
    wing = _wing_panels(flat.kit)
    lengths = [f.span_m for f in wing]
    assert len(wing) == 2 and lengths == pytest.approx([lengths[0]] * len(lengths))
    assert all(length <= SETTINGS.epp_max_panel_length_m for length in lengths)
    root_face = flat.kit.spar.joint_y_m + SETTINGS.sheet_for("doubler").thickness_m  # bonded to the root rib
    assert sum(lengths) == pytest.approx(flat.layout.wing.semi_span_m - root_face)
    assert _bbox(wing[0].solid).min.Y == pytest.approx(root_face, abs=1e-6)
    assert {f.label for f in _wing_panels(flat.kit, "L")} == {f.label.replace("FP-WR", "FP-WL") for f in wing}


def test_left_wing_panels_mirror_the_right(flat: FlatEpp) -> None:
    parts = _by_label(flat.kit)
    right, left = parts["FP-WR1"], parts["FP-WL1"]
    a, b = _bbox(right.solid), _bbox(left.solid)
    assert left.solid.volume == pytest.approx(right.solid.volume, rel=VOLUME_REL)
    assert (b.min.Y, b.max.Y) == pytest.approx((-a.max.Y, -a.min.Y), abs=1e-9)


def _hole_widths(face: bd.Face) -> list[float]:
    """Chordwise width of each hole in a section profile (local x along the chord)."""
    return [w.bounding_box().size.X for w in face.inner_wires()]


def test_spar_channel_matches_tube_od_plus_clearance(flat: FlatEpp) -> None:
    spar = flat.kit.spar
    assert channel_diameter_m(0.010, SETTINGS) == pytest.approx(0.010 + SETTINGS.fit_clearance_m)
    for panel in _wing_panels(flat.kit):
        root_y = _bbox(panel.solid).min.Y
        expected = channel_diameter_m(spar_member_at(spar, root_y + GEOM_TOL_M).od_m, SETTINGS)
        assert panel.channel_od_m == pytest.approx(expected)
        assert panel.root_profile is not None and panel.tip_profile is not None
        # the channel follows the stepped tube: a hole of the member's OD + clearance in each end profile (the spar
        # axis leans a little with dihedral and taper, so the cut is a slightly longer ellipse)
        widths = _hole_widths(panel.root_profile)
        assert any(expected - 1e-6 <= w <= expected * 1.02 for w in widths), (widths, expected)
    tails = [f for f in _foam(flat.kit, "panel") if not f.label.startswith(("FP-WR", "FP-WL"))]
    assert tails and all(f.channel_od_m > 0.0 and _hole_widths(f.root_profile) for f in tails)


def _slice(part: FoamPart, at_y: float, z_m: float = -5.0, height_m: float = 10.0) -> bd.Shape:
    """The part's solid in a thin slice at span station y (aircraft frame), between z and z + height."""
    box = bd.Solid.make_box(10.0, 1e-3, height_m, bd.Plane(origin=(-5.0, at_y - 5e-4, z_m)))
    return bd.Compound(part.solid.intersect(box))


def _cube(centre: tuple[float, float, float], side_m: float = 4e-4) -> bd.Solid:
    x, y, z = centre
    return bd.Solid.make_box(side_m, side_m, side_m, bd.Plane(origin=(x - side_m / 2, y - side_m / 2, z - side_m / 2)))


def test_control_surfaces_cut_at_hinge_line(flat: FlatEpp) -> None:
    wing, kit = flat.layout.wing, flat.kit
    ailerons = [f for f in _foam(kit, "control_surface") if f.label.startswith("FC-WR")]
    assert ailerons and {f.hinge_fraction for f in ailerons} == {AILERON_HINGE_FRACTION}
    y0, y1 = min(_bbox(f.solid).min.Y for f in ailerons), max(_bbox(f.solid).max.Y for f in ailerons)
    assert (y0, y1) == pytest.approx((AILERON_ETA[0] * wing.semi_span_m, AILERON_ETA[1] * wing.semi_span_m),
                                     abs=GEOM_TOL_M)
    mid = 0.5 * (y0 + y1)
    hinge_x = wing.x_le_root_m + AILERON_HINGE_FRACTION * wing.chord_at(mid)
    aileron = next(f for f in ailerons if _bbox(f.solid).min.Y <= mid <= _bbox(f.solid).max.Y)
    assert _bbox(_slice(aileron, mid)).min.X == pytest.approx(hinge_x, abs=GEOM_TOL_M)
    core = _by_label(kit)[aileron.label.replace("FC-", "FP-")]
    assert _common_m3(core.solid, aileron.solid) < EMPTY_M3  # cut from the core, not overlapping it
    assert _bbox(_slice(core, mid)).max.X == pytest.approx(hinge_x, abs=GEOM_TOL_M)
    # bevelled underneath (tape hinge on top): just aft of the hinge the mean line is clear of the aileron, while
    # just under its top surface the aileron reaches forward to the hinge line
    _, camber = camber_point(load_airfoil(flat.layout.airfoil), wing.chord_at(mid), AILERON_HINGE_FRACTION)
    assert _common_m3(aileron.solid, _cube((hinge_x + 1e-3, mid, wing.z_at(mid) + camber))) < EMPTY_M3
    assert _common_m3(core.solid, _cube((hinge_x + 1e-3, mid, wing.z_at(mid) + camber))) < EMPTY_M3
    top = _bbox(_slice(aileron, mid)).max.Z
    assert _common_m3(aileron.solid, _cube((hinge_x + 1e-3, mid, top - 1e-3))) > 0.0
    ruddervators = [f for f in _foam(kit, "control_surface") if f.label.startswith(("FC-VR", "FC-VL"))]
    assert ruddervators and {f.hinge_fraction for f in ruddervators} == {TAIL_HINGE_FRACTION}


def test_tractor_tail_control_surfaces_cut_at_hinge_line(tractor: EppCase, tractor_surfaces: TractorSurfaces) -> None:
    htail = tractor.layout.htail
    controls = [f for f in tractor_surfaces.panels if f.kind == "control_surface"]
    elevator = next(f for f in controls if f.label.startswith("FC-HR"))
    assert elevator.hinge_fraction == TAIL_HINGE_FRACTION
    s = 0.5 * htail.semi_span_m
    assert _bbox(_slice(elevator, s)).min.X == pytest.approx(
        htail.x_le_root_m + TAIL_HINGE_FRACTION * htail.chord_at(s), abs=GEOM_TOL_M)
    assert _bbox(elevator.solid).max.Y == pytest.approx(TAIL_CONTROL_ETA[1] * htail.semi_span_m, abs=GEOM_TOL_M)
    assert any(f.label.startswith("FC-V") for f in controls)  # the rudder


def test_pusher_ruddervator_cut_at_hinge_line(flat: FlatEpp) -> None:
    """The hinge line runs at TAIL_HINGE_FRACTION of the local chord; its most forward point is at one end of the
    ruddervator's span. (Task 16, rewritten: the round pusher's V-tail had a straight leading edge, so that end was the
    outboard one; the flat kit's record sweeps its V-tail back 14 degrees, so it is the inboard one.)"""
    (surface,) = flat.layout.tail_surfaces
    plan = panel_planform(surface)
    ruddervator = _by_label(flat.kit)["FC-VR1"]
    ends = (TAIL_CONTROL_ETA[0] * plan.semi_span_m, TAIL_CONTROL_ETA[1] * plan.semi_span_m)
    start = max(ends[0], panel_start_m(flat.layout, surface, SETTINGS))
    assert _bbox(ruddervator.solid).min.X == pytest.approx(
        min(plan.x_le_at(s) + TAIL_HINGE_FRACTION * plan.chord_at(s) for s in (start, ends[1])), abs=GEOM_TOL_M)
    core = _by_label(flat.kit)["FP-VR1"]
    assert _common_m3(core.solid, ruddervator.solid) < EMPTY_M3  # cut from the core, not overlapping it


def test_servo_pocket_is_cut_in_the_aileron_panel(flat: FlatEpp) -> None:
    wing = flat.layout.wing
    servo_y = 0.5 * sum(AILERON_ETA) * wing.semi_span_m
    panel = next(f for f in _wing_panels(flat.kit) if _bbox(f.solid).min.Y <= servo_y <= _bbox(f.solid).max.Y)
    x = wing.x_le_root_m + SERVO_CHORD_FRACTION * wing.chord_at(servo_y)
    probe = bd.Solid.make_box(2e-3, 2e-3, 0.2, bd.Plane(origin=(x - 1e-3, servo_y - 1e-3, wing.z_at(servo_y) - 0.1)))
    assert _common_m3(panel.solid, probe) < EMPTY_M3
    beside = bd.Solid.make_box(2e-3, 2e-3, 0.2, bd.Plane(origin=(x - 1e-3, servo_y + 0.05, wing.z_at(servo_y) - 0.1)))
    assert _common_m3(panel.solid, beside) > 0.0


# --------------------------------------------------------------------------------- what is not there ---
def test_tractor_surfaces_have_no_ribs_edges_film_or_dbox(tractor_surfaces: TractorSurfaces) -> None:
    labels = {p.label for p in tractor_surfaces.parts}
    ribs = {label for label in labels if label.startswith(("WR-", "WL-", "HR-", "HL-", "V-"))}
    assert ribs <= {"WR-01", "WL-01", "WR-PD", "WL-PD"}, ribs
    assert not {"WR-SV", "WL-SV"} & labels
    assert tractor_surfaces.edges == ()
    assert [c.kind for c in tractor_surfaces.covering] == ["fuselage"]
    assert not tractor_surfaces.spar.dbox
    parts = {p.label: p for p in tractor_surfaces.parts}
    assert parts["WR-01"].family == "doubler" and parts["WL-01"].family == "doubler"  # the root rib kept
    assert {"NP-R", "NP-L"} <= set(parts)  # R36 wing bolt nut plates on the root rib


def test_no_ribs_stringers_film_or_dbox_on_epp_surfaces(flat: FlatEpp) -> None:
    labels = {p.label for p in flat.kit.parts}
    ribs = {label for label in labels if label.startswith(("WR-", "WL-", "HR-", "HL-", "V-", "VR-", "VL-"))
            and label != "VR-1"}  # VR-1: the V-tail root block, not a rib
    assert ribs <= {"WR-01", "WL-01", "WR-PD", "WL-PD"}, ribs  # the root rib (and its pin boss) only
    assert not {"WR-SV", "WL-SV"} & labels  # the servo sits in a foam pocket, not on a ply plate
    assert {s.kind for s in flat.kit.linear} == {"stringer"}  # fuselage stringers only: no LE/TE stock
    assert all(s.label.startswith("ST-") for s in flat.kit.linear)
    assert [c.kind for c in flat.kit.covering] == ["fuselage"]  # no film, no D-box
    assert not flat.kit.spar.dbox


def test_root_rib_and_vtail_root_block_kept(flat: FlatEpp) -> None:
    parts = {p.label: p for p in flat.kit.parts}
    assert parts["WR-01"].family == "doubler" and parts["WL-01"].family == "doubler"
    assert {"NP-R", "NP-L"} <= set(parts)  # R36 wing bolt nut plates on the root rib
    assert {"PN-R", "PN-L"} <= {t.label for t in flat.kit.tubes}  # R31 pins
    root = _by_label(flat.kit)["FP-WR1"].solid  # relieved for the nut plate, the pin and the spar
    assert _common_m3(root, part_solid(parts["NP-R"], SETTINGS)) < EMPTY_M3
    for tube in (t for t in flat.kit.tubes if t.label in ("PN-R", "SP-R1")):
        assert _common_m3(root, tube_solid(tube)) < EMPTY_M3
    assert "VR-1" in parts
    assert {"TS-VR", "TS-VL"} <= {t.label for t in flat.kit.tubes}


def _placed_members(tubes: Sequence, panel: str) -> list:
    """The tail spar members of one panel (`TS-<panel>`, then `TS-<panel>2`…) in order."""
    names = [f"TS-{panel}", *(f"TS-{panel}{k}" for k in range(2, 10))]
    by_label = {t.label: t for t in tubes if t.role == "tail_spar"}
    return [by_label[n] for n in names if n in by_label]


def test_epp_tail_spars_are_what_sizing_booked(tractor: EppCase, tractor_surfaces: TractorSurfaces,
                                              flat: FlatEpp) -> None:
    for case, tubes, panels in ((tractor, tractor_surfaces.tail_tubes, {"htail": "HR", "vtail": "V"}),
                                (flat, flat.kit.tubes, {"vtail_pair": "VR"})):
        booked = epp_kit.epp_tail_spars(case.sizing, SETTINGS)
        for surface in case.layout.tail_surfaces:
            start = panel_start_m(case.layout, surface, SETTINGS)
            reaching = [m.tube for m in booked[surface.name] if m.y_end_m > start]
            assert [t.tube for t in _placed_members(tubes, panels[surface.name])] == reaching


# -------------------------------------------------------------------------------------------- mass ---
def test_foam_mass_is_solid_volume_times_density(flat: FlatEpp) -> None:
    kit, sizing = flat.kit, flat.sizing
    items = {i.name: i for i in kit_mass_items(kit, SETTINGS)}
    for part in kit.foam:
        block = part.kind in ("nose_block", "belly_pad")
        density = sizing.epp_block_density_kg_m3 if block else sizing.epp_panel_density_kg_m3
        assert part.density_kg_m3 == density
        assert items[part.label].mass_kg == pytest.approx(part.solid.volume * density, rel=VOLUME_REL)
        assert part.mass_kg == pytest.approx(part.solid.volume * density, rel=VOLUME_REL)
    assert {p.kind for p in kit.foam} == {"panel", "control_surface", "nose_block", "belly_pad"}


EPP_TUBE_ROLES = ("spar", "socket", "pin", "tail_spar")
EPP_PLY_PREFIXES = ("WR-", "WL-", "NP-", "TM-", "VR-")  # root rib, pin boss, nut plates, fin mount, V-tail root block
EPP_SIZING_ITEMS = ("wing", "tail", "foam_blocks")


def _epp_structure_kg(kit: Kit) -> float:
    """What the kit builds of the items sizing books as wing, tail and foam blocks: every foam part, the wing and
    tail spar tubes, sockets and pins, the root rib with its fittings, the fin mount and the V-tail root block, and
    their glue share."""
    labels = {t.label for t in kit.tubes if t.role in EPP_TUBE_ROLES}
    labels |= {p.label for p in kit.parts if p.label.startswith(EPP_PLY_PREFIXES)}
    items = kit_mass_items(kit, SETTINGS)
    glued = sum(i.mass_kg for i in items if i.name in labels)
    return sum(f.mass_kg for f in kit.foam) + glued * (1.0 + SETTINGS.glue_fraction)


def test_kit_mass_agrees_with_sizing_within_tolerance(flat: FlatEpp) -> None:
    """The EPP surfaces as built (foam solids x density, the spar the kit cuts) agree with what sizing booked for
    them within the as-built vs sizing tolerance, as a fraction of MTOW. (The full as-built mass also carries the
    matched BOM parts and the kit's ply pod, which are not EPP's; see the task report.)"""
    booked = sum(flat.sizing.empty_mass_breakdown[k] for k in EPP_SIZING_ITEMS)
    deviation = abs(_epp_structure_kg(flat.kit) - booked) / flat.sizing.mtow_kg
    assert deviation <= MASS_CONVERGENCE_TOLERANCE, (_epp_structure_kg(flat.kit), booked, flat.sizing.mtow_kg)


# ----------------------------------------------------------------------------------- interference ---
INTERFERENCE_M3 = 1e-9  # 1 mm^3: below this two solids only touch


def test_foam_never_interferes_with_the_kit(flat: FlatEpp) -> None:
    """Every foam part against every kit part, tube, placed component and other foam part: no common volume (the
    kit fits together, and nothing is counted twice in its mass)."""
    others = [(p.label, part_solid(p, SETTINGS)) for p in flat.kit.parts]
    others += [(t.label, tube_solid(t)) for t in flat.kit.tubes]
    others += [(c.name, c.solid()) for c in flat.placed] + [(f.label, f.solid) for f in flat.kit.foam]
    hits = [(f.label, label, volume) for f in flat.kit.foam for label, solid in others
            if label != f.label and _bbox_overlap(f.solid, solid)
            and (volume := _common_m3(f.solid, solid)) > INTERFERENCE_M3]
    assert not hits


def _bbox_overlap(a: bd.Shape, b: bd.Shape) -> bool:
    ba, bb = _bbox(a), _bbox(b)
    return all(lo_a < hi_b and lo_b < hi_a for lo_a, hi_a, lo_b, hi_b in zip(ba.min, ba.max, bb.min, bb.max))


def test_epp_tail_spar_ending_inboard_of_its_panel_root_is_a_readable_no_kit(
        flat: FlatEpp, monkeypatch: pytest.MonkeyPatch) -> None:
    short = {name: tuple(SparSegment(m.tube, 0.0, 1e-3) for m in members[:1])
             for name, members in epp_kit.epp_tail_spars(flat.sizing, SETTINGS).items()}
    monkeypatch.setattr(epp_kit, "epp_tail_spars", lambda *_: short)
    with pytest.raises(KitUnavailable, match=r"EPP tail \(vtail_pair\): its spar ends inboard of the panel root"):
        build_kit(flat.sizing, flat.layout, load_airfoil(flat.layout.airfoil), flat.placed, SETTINGS)


def test_build_sheet_notes_the_tightest_belly_landing_margin(flat: FlatEpp) -> None:
    (note,) = [n for n in flat.kit.notes if n.startswith("EPP belly pad FB-BELLY")]
    assert re.fullmatch(r"EPP belly pad FB-BELLY [\d.]+ mm thick: the [\w-]+ clears by [\d.]+ mm with the pad crushed "
                        r"by its [\d.]+ mm stroke at 5° nose-up \(the tightest belly-landing margin\)", note), note


# ----------------------------------------------------------------------------------------- spar notes ---
def test_spar_note_when_the_kit_moved_the_spar_joint(flat: FlatEpp) -> None:
    """A kit pod wider than sizing's moves the spar's joint: the build sheet says the spar differs from sizing's; at
    sizing's own pod it says nothing. (Task 16: the flat kit is built at sizing's own joint, so the moved joint is a
    pod 20 mm wider; it was the round light pusher's kit pod.)"""
    assert epp_kit.spar_note(flat.sizing, flat.kit.spar, SETTINGS) == ()
    (note,) = epp_kit.spar_note(flat.sizing, _wider_spar(flat), SETTINGS)
    assert "kit pod's joint" in note and "sizing booked" in note


def _wider_spar(flat: FlatEpp) -> Any:
    """The EPP spar planned at the joint of a pod 20 mm wider than the flat kit's: a kit pod that moved the joint."""
    pod = flat.layout.pod
    wider = dataclasses.replace(flat.layout, pod=PodShape.flat(pod.width_m + 0.020, pod.height_m, pod.length_m))
    return epp_kit.epp_spar_plan(flat.sizing, wider, SETTINGS)


def test_reference_pusher_spar_does_not_seat_in_its_sized_pod(pusher: EppCase) -> None:
    """Step 1 re-baseline (kit-fix spec §5.1), recorded: the reference's 18 mm root spar needs 54 mm of insertion and
    its sized pod gives 52 mm."""
    with pytest.raises(KitUnavailable, match=r"spar insertion 52 mm .* 54 mm needed for the 18 mm spar tube"):
        epp_kit.epp_spar_plan(pusher.sizing, layout_from_sizing(pusher.sizing), SETTINGS)


HEAVY_TIP_TUBE = TubeStock(od_m=0.008, id_m=0.005)  # a thicker wall than the default 8 mm stock's


def _heavier_tip_stock() -> Any:
    """Fabrication settings whose 8 mm tube (the spar's tip member) is heavier than the default stock's."""
    tubes = tuple(HEAVY_TIP_TUBE if (t.od_m, t.id_m) == (0.008, 0.006) else t for t in SETTINGS.tubes)
    return SETTINGS.model_copy(update={"tubes": tubes})


def test_spar_note_when_the_kit_settings_reselect_the_spar(light_pusher: EppCase) -> None:
    """Sizing books the spar with the default fabrication settings: at sizing's own pod (the same joint) a kit built
    with other stock still gets a note naming the settings and the mass against what sizing booked."""
    settings = _heavier_tip_stock()
    plain = layout_from_sizing(light_pusher.sizing)
    spar = epp_kit.epp_spar_plan(light_pusher.sizing, plain, settings)
    assert spar.segments[-1].tube == HEAVY_TIP_TUBE
    (note,) = epp_kit.spar_note(light_pusher.sizing, spar, settings)
    assert "kit's fabrication settings" in note and "kit pod's joint" not in note
    assert re.search(r"the spar as cut is \+\d+ g against what sizing booked", note), note


def test_spar_note_when_the_default_stock_cannot_build_a_spar_at_the_kit_joint(
        flat: FlatEpp, monkeypatch: pytest.MonkeyPatch) -> None:
    """Custom stock may build a spar at a kit pod's joint where the default stock cannot: the note says so instead of
    the selection's error escaping `build_kit`. (Task 16: the flat kit is built at sizing's own joint, where sizing's
    booking would fail too; the kit's joint here is that of a pod 20 mm wider.)"""
    spar = _wider_spar(flat)
    real = epp_kit.epp_wing_spar

    def no_default_spar_at_the_kit_joint(wing: Any, settings: Any, **kwargs: Any) -> Any:
        if settings == DEFAULT_FABRICATION and abs(wing.joint_y_m - spar.joint_y_m) < 1e-9:
            raise SparTubeError("no stock tube fits")
        return real(wing, settings, **kwargs)

    monkeypatch.setattr(epp_kit, "epp_wing_spar", no_default_spar_at_the_kit_joint)
    (note,) = epp_kit.spar_note(flat.sizing, spar, SETTINGS)
    assert "the default stock builds no spar at this joint" in note and "sizing booked" in note


def test_spar_note_when_the_insertion_reselects_the_root(flat: FlatEpp, monkeypatch: pytest.MonkeyPatch) -> None:
    """Review M6: at the kit's joint, the root sizing's rule (no insertion check) would take fails R14 there, so the kit
    takes another; the note says why instead of staying silent."""
    spar = flat.kit.spar
    real = epp_kit.epp_wing_spar
    other_socket = TubeStock(od_m=spar.socket.od_m + 0.002, id_m=spar.socket.id_m)

    def unchecked_differs(wing: Any, settings: Any, *, insertion: bool = False, **kwargs: Any) -> Any:
        chosen = real(wing, settings, insertion=insertion, **kwargs)
        if insertion or abs(wing.joint_y_m - spar.joint_y_m) > 1e-9:
            return chosen
        return dataclasses.replace(chosen, plan=dataclasses.replace(chosen.plan, socket=other_socket))

    monkeypatch.setattr(epp_kit, "epp_wing_spar", unchecked_differs)
    (note,) = epp_kit.spar_note(flat.sizing, spar, SETTINGS)
    assert "R14 insertion" in note and "sizing booked" in note


def test_block_note_when_the_built_blocks_differ_from_what_sizing_booked(flat: FlatEpp) -> None:
    """The kit's blocks as built equal sizing's booked ones (no note); a kit whose settings step the belly pad up names
    both sizes and the settings. (Task 16: on the flat kit, whose blocks are what sizing booked; the round kit's
    differed, `test_flat_foam_blocks.test_sizing_and_the_kit_book_the_same_blocks_on_a_flat_pod`.)"""
    booked = epp_kit.booked_block_sizes(flat.sizing)
    assert epp_kit.block_note(flat.sizing, booked.pad_thickness_m, booked.nose_length_m, SETTINGS) == ()
    thick = SETTINGS.model_copy(update={"epp_belly_pad_thickness_m": 0.030})
    (note,) = epp_kit.block_note(flat.sizing, 0.030, booked.nose_length_m, thick)
    assert "kit's block settings" in note and "30.0 mm" in note and "sizing booked" in note
    assert not [n for n in flat.kit.notes if n.startswith("EPP foam blocks")]


def test_servo_pocket_keeps_a_web_to_the_spar_channel(flat: FlatEpp) -> None:
    wing = flat.layout.wing
    y = 0.5 * sum(AILERON_ETA) * wing.semi_span_m
    od = spar_member_at(flat.kit.spar, y).od_m
    assert servo_pocket_web_m(wing.chord_at(y), channel_diameter_m(od, SETTINGS)) >= FOAM_CHANNEL_WALL_M
    with pytest.raises(KitUnavailable, match="servo pocket would break into the spar channel"):
        check_servo_pocket("FP-WR2", 0.05, 0.010)  # a 50 mm chord leaves no foam between them


# ------------------------------------------------------- nose bay (payload placement Phase A, Task 7) ---
# Task 16: on the flat pod (`test_flat_foam_blocks._with_window`: the Multispectral 5-band camera inside the pod, at a
# width a test sets, with its view column). The flat belly's foam is a thin strip from the nose bay to the runners,
# which a view cuts, and the two runners, which nothing cuts. The round belly pad (to the wing's trailing edge) went
# with the round kit.
WIDE_WINDOW_M = 0.090  # wider than the strip (half the pod's width): it splits it
NARROW_WINDOW_M = 0.040  # narrower: the strip keeps one piece round it


def _column(placed: Sequence) -> Any:
    return next(c for c in placed if c.name.endswith("_view"))


def _pieces(shape: bd.Shape) -> list[bd.Solid]:
    return list(shape.solids())


def test_internal_payload_leaves_the_blocks_at_the_nose_bay() -> None:
    layout, placed = _with_window(NARROW_WINDOW_M)
    bay = 0.04 * layout.pod.length_m
    assert nose_bay_m(placed, layout) == pytest.approx((bay, bay), abs=1e-12)
    nose, strip, *_ = _flat_blocks(layout, placed)
    assert _bbox(nose.solid).max.X == pytest.approx(bay, abs=GEOM_TOL_M)
    assert _bbox(strip.solid).min.X == pytest.approx(bay, abs=GEOM_TOL_M)
    assert _bbox(strip.solid).max.X == pytest.approx(_runners(layout)[0], abs=GEOM_TOL_M)


def test_belly_pad_has_the_window_hole() -> None:
    """A window wider than the strip: its view column cuts the strip in two, fore and aft of the window, one part."""
    layout, placed = _with_window(WIDE_WINDOW_M)
    column = _column(placed)
    _, strip, *_ = _flat_blocks(layout, placed)
    assert _common_m3(strip.solid, column.solid()) <= EMPTY_M3
    fore, aft = sorted(_pieces(strip.solid), key=lambda s: s.bounding_box().min.X)
    assert fore.bounding_box().max.X == pytest.approx(column.x_min, abs=GEOM_TOL_M)
    assert aft.bounding_box().min.X == pytest.approx(column.x_max, abs=GEOM_TOL_M)
    assert strip.volume_m3 == pytest.approx(fore.volume + aft.volume, rel=VOLUME_REL)


def test_a_window_narrower_than_the_pad_leaves_one_ringed_pad() -> None:
    layout, placed = _with_window(NARROW_WINDOW_M)
    _, strip, *_ = _flat_blocks(layout, placed)
    _, whole, *_ = _flat_blocks(layout, placed[:-1])  # without the view column
    assert len(_pieces(strip.solid)) == 1
    assert _common_m3(strip.solid, _column(placed).solid()) <= EMPTY_M3
    assert strip.volume_m3 < whole.volume_m3


def test_a_window_across_the_pad_end_stops_the_pad_short_of_it() -> None:
    """A full-width window over the strip's aft end leaves no foam aft of it: the strip ends at the window."""
    layout, probe = _with_window(WIDE_WINDOW_M)
    half = 0.5 * _column(probe).size_m[0]
    layout, placed = _with_window(WIDE_WINDOW_M, _runners(layout)[0] - 0.5 * half)
    column = _column(placed)
    assert column.x_min < _runners(layout)[0] < column.x_max
    _, strip, *_ = _flat_blocks(layout, placed)
    assert len(_pieces(strip.solid)) == 1 and _bbox(strip.solid).max.X == pytest.approx(column.x_min, abs=GEOM_TOL_M)


def test_no_payload_keeps_the_readable_no_kit(flat: FlatEpp) -> None:
    with pytest.raises(KitUnavailable, match="no gimbal payload placed to fit the nose block and belly pad to"):
        nose_bay_m([c for c in flat.placed if c.name != "payload"], flat.layout)


# ------------------------------------------------------------------------------------- Task 7 fix round 1 ---
def test_a_split_pad_is_listed_piece_by_piece_on_the_build_sheet() -> None:
    """Review I1: a strip the window splits must not read as one block over the window: the table gives no single
    span for it, a note gives each piece's x range and length, and the assembly step names the pieces and the
    window."""
    layout, placed = _with_window(WIDE_WINDOW_M)
    blocks = _flat_blocks(layout, placed)
    strip = blocks[1]
    sections = dict(foam_sections(SimpleNamespace(foam=blocks, windows=belly_windows(placed), notes=()), SETTINGS))
    table, steps = "\n".join(sections["Foam parts"]), "\n".join(sections["Foam assembly"])
    (row,) = [line for line in table.splitlines() if line.startswith("| FB-BELLY |")]
    assert f"| {_bbox(strip.solid).size.X * 1000:.1f} |" not in row  # no one span across the window
    fore, aft = sorted(_pieces(strip.solid), key=lambda s: s.bounding_box().min.X)
    for k, piece in enumerate((fore, aft), start=1):
        box = piece.bounding_box()
        assert (f"piece {k}: x = {box.min.X * 1000:.1f}-{box.max.X * 1000:.1f} mm, "
                f"{box.size.X * 1000:.1f} mm long") in table
    assert "`FB-BELLY` (2 pieces, fore and aft of BW-1)" in steps


def test_a_one_piece_pad_keeps_its_single_span_row(flat: FlatEpp) -> None:
    blocks = tuple(f for f in flat.kit.foam if f.kind in ("nose_block", "belly_pad"))
    strip = next(f for f in blocks if f.label == "FB-BELLY")
    sections = dict(foam_sections(SimpleNamespace(foam=blocks, windows=(), notes=()), SETTINGS))
    assert f"| {strip.span_m * 1000:.1f} |" in "\n".join(sections["Foam parts"])
    assert "pieces" not in "\n".join(sections["Foam assembly"])


def test_a_full_width_window_at_the_nose_bay_leaves_a_gap_to_the_nose_block() -> None:
    """Review minor 4: a full-width window starting right at the nose bay pushes the strip's start aft of it, so
    FB-NOSE and FB-BELLY have the window's length between them."""
    layout, probe = _with_window(WIDE_WINDOW_M)
    bay = 0.04 * layout.pod.length_m
    layout, placed = _with_window(WIDE_WINDOW_M, bay + 0.5 * _column(probe).size_m[0])  # the window starts at the bay
    column = _column(placed)
    assert column.x_min == pytest.approx(bay, abs=1e-12)
    nose, strip, *_ = _flat_blocks(layout, placed)
    assert _bbox(nose.solid).max.X == pytest.approx(bay, abs=GEOM_TOL_M)
    assert _bbox(strip.solid).min.X == pytest.approx(column.x_max, abs=GEOM_TOL_M)
