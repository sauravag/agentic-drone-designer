"""EPP kit (spec 6.5): foam panels split into equal segments on the continuous spar, spar channels sized to the tube
OD plus the fit clearance, control surfaces cut from the core at the hinge line, servo pocket, nose block and belly
pad; no ribs, LE/TE stock, film or D-box on foam surfaces; the plywood root rib and the V-tail root block kept; foam
mass from solid volume x density, and the as-built mass agreeing with sizing (`MASS_CONVERGENCE_TOLERANCE`).

Every kit here is built with the foam checks live (spec 6.6). The pusher example's kit builds; the tractor example's
is refused at its nose block (Task 5: no chin bumper that fits under the motor mount absorbs a nose-in at the stall
speed, `test_foam_checks.test_epp_kits_run_the_foam_checks`), so the tractor's blocks are tested through
`foam_blocks` itself and its kit-level geometry through the pusher's (the same panel code)."""

import dataclasses
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Sequence

import build123d as bd
import pytest

from src.pipeline import MASS_CONVERGENCE_TOLERANCE
from src.schemas.fabrication import DEFAULT_FABRICATION, TubeStock
from src.tools.aero_cad import cad_packer, components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import AILERON_ETA, TAIL_AIRFOIL_NAME, TAIL_CONTROL_ETA, layout_from_sizing
from src.tools.electrical.placement import SYSTEMS_ITEM, WIRING_ITEM  # noqa: E402
from src.tools.electrical.wiring import WIRING_ITEM_PREFIX  # noqa: E402
from src.tools.fabrication import build_kit as build_kit_module
from src.tools.fabrication import epp_kit
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.fittings import CRUISE_MOTOR_NAME
from src.tools.fabrication.foam_parts import (FoamPart, channel_diameter_m, check_servo_pocket, foam_blocks,
                                              foam_panels, nose_length_cap_m, panel_spans, servo_pocket_web_m)
from src.tools.fabrication.kit import Kit, KitUnavailable, part_solid, tube_solid
from src.tools.fabrication.tubes import FOAM_CHANNEL_WALL_M, SparSegment
from src.tools.fabrication.kit_mass import kit_mass_items
from src.tools.fabrication.rib_outline import camber_point
from src.tools.sizing.errors import SparTubeError
from src.tools.fabrication.wing_parts import (AILERON_HINGE_FRACTION, SERVO_CHORD_FRACTION, TAIL_HINGE_FRACTION,
                                              panel_planform, panel_start_m, spar_member_at)
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.cad_helpers import (RAPTOR_EPP_LIGHT_PUSHER_RATING_MS, RAPTOR_EPP_PUSHER_RATING_MS, EppCase, _synthetic_aero,
                               _synthetic_oml, epp_case)

SETTINGS = DEFAULT_FABRICATION
VOLUME_REL = 1e-6
GEOM_TOL_M = 1e-4
EMPTY_M3 = 1e-12


@pytest.fixture(scope="module")
def tractor(catalog: Path) -> EppCase:
    """The tractor example: sized and placed; its kit is refused (module docstring)."""
    return epp_case(catalog, "pod_boom_tractor", SETTINGS)


@pytest.fixture(scope="module")
def pusher(catalog: Path) -> EppCase:
    case = epp_case(catalog, "single_boom_vtail_pusher", SETTINGS, gust_rating_ms=RAPTOR_EPP_PUSHER_RATING_MS)
    assert case.kit is not None, case.refusal
    return case


# Step 1 re-baseline (kit-fix spec §5.1; the example then flew the Raptor, swapped for the NightHawk2-UZ in later-queue
# Task 13): with the Raptor booked at its 0.64 kg datasheet mass the pusher example sized
# to 3.55 kg and an 18 mm root spar that its own sized pod cannot seat (insertion 52 mm < 54 mm; the kit builds at the
# widened kit pod), and its kit pod sizes a shorter nose block than sizing booked. The note tests that need sizing's
# own pod to build a spar, and the kit's blocks to equal the booked ones, run on this lighter flight (2.97 kg, 16 mm
# root spar). Not a reference mission.
# K-35 lightest stock, K-37, K-38 matched at own mass: at 0.75 h the design sizes 3.2712 kg on 4S4P and an 18 mm root
# that its pod cannot seat (51 < 54 mm). The 2.9744 kg 4S3P design the OD-first tail order once gave was stale (sized
# with operating points matched at 2.65 kg); matched at its own mass that order sizes 3.2938 kg (kit-fix rebaseline
# notes, "K-38"). The variant flies 0.6 h: 2.965 kg, 16 mm root that seats, no block note.
# Task 17 (gust cases): built at RAPTOR_EPP_LIGHT_PUSHER_RATING_MS (9.6 m/s), where its spar seats at sizing's pod
# (3.0184 kg); it now carries the reference's block note (see the block-note test).
LIGHT_EPP_ENDURANCE_H = 0.6


@pytest.fixture(scope="module")
def light_pusher(catalog: Path) -> EppCase:
    case = epp_case(catalog, "single_boom_vtail_pusher", SETTINGS, endurance_hours=LIGHT_EPP_ENDURANCE_H,
                    gust_rating_ms=RAPTOR_EPP_LIGHT_PUSHER_RATING_MS)
    assert case.kit is not None, case.refusal
    return case


@dataclass(frozen=True)
class TractorSurfaces:
    """The tractor's EPP surfaces without a kit (its kit is refused at the nose block): the spar plan, the surface
    parts and tail spar tubes `build_kit` plans, and the foam panels cut from them (no kit parts or tubes to relieve
    them for: the cutting at the hinge line, the panel split and the mirrors do not depend on them)."""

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


def _blocks(case: EppCase, layout=None, placed=None) -> tuple[FoamPart, FoamPart]:
    """The case's nose block and belly pad from `foam_blocks` at the minimum sizes, cut clear of the placed
    components only (no kit parts: the tractor has no kit)."""
    return foam_blocks(layout or case.layout, placed or case.placed, (), (), 60.0, SETTINGS,
                       SETTINGS.epp_belly_pad_thickness_m, _accept)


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


# ------------------------------------------------------------------------------------------ panels ---
def test_panels_split_into_equal_segments_no_longer_than_limit(pusher: EppCase) -> None:
    assert [s for span in panel_spans(0.0, 1.4, 1.0) for s in span] == pytest.approx([0.0, 0.7, 0.7, 1.4])
    assert [s for span in panel_spans(0.1, 1.1, 1.0) for s in span] == pytest.approx([0.1, 1.1])  # exactly the limit
    wing = _wing_panels(pusher.kit)
    lengths = [f.span_m for f in wing]
    assert len(wing) == 2 and lengths == pytest.approx([lengths[0]] * len(lengths))
    assert all(length <= SETTINGS.epp_max_panel_length_m for length in lengths)
    root_face = pusher.kit.spar.joint_y_m + SETTINGS.sheet_for("doubler").thickness_m  # bonded to the root rib
    assert sum(lengths) == pytest.approx(pusher.layout.wing.semi_span_m - root_face)
    assert _bbox(wing[0].solid).min.Y == pytest.approx(root_face, abs=1e-6)
    assert {f.label for f in _wing_panels(pusher.kit, "L")} == {f.label.replace("FP-WR", "FP-WL") for f in wing}


def test_left_wing_panels_mirror_the_right(pusher: EppCase) -> None:
    parts = _by_label(pusher.kit)
    right, left = parts["FP-WR1"], parts["FP-WL1"]
    a, b = _bbox(right.solid), _bbox(left.solid)
    assert left.solid.volume == pytest.approx(right.solid.volume, rel=VOLUME_REL)
    assert (b.min.Y, b.max.Y) == pytest.approx((-a.max.Y, -a.min.Y), abs=1e-9)


def _hole_widths(face: bd.Face) -> list[float]:
    """Chordwise width of each hole in a section profile (local x along the chord)."""
    return [w.bounding_box().size.X for w in face.inner_wires()]


def test_spar_channel_matches_tube_od_plus_clearance(pusher: EppCase) -> None:
    spar = pusher.kit.spar
    assert channel_diameter_m(0.010, SETTINGS) == pytest.approx(0.010 + SETTINGS.fit_clearance_m)
    for panel in _wing_panels(pusher.kit):
        root_y = _bbox(panel.solid).min.Y
        expected = channel_diameter_m(spar_member_at(spar, root_y + GEOM_TOL_M).od_m, SETTINGS)
        assert panel.channel_od_m == pytest.approx(expected)
        assert panel.root_profile is not None and panel.tip_profile is not None
        # the channel follows the stepped tube: a hole of the member's OD + clearance in each end profile (the spar
        # axis leans a little with dihedral and taper, so the cut is a slightly longer ellipse)
        widths = _hole_widths(panel.root_profile)
        assert any(expected - 1e-6 <= w <= expected * 1.02 for w in widths), (widths, expected)
    tails = [f for f in _foam(pusher.kit, "panel") if not f.label.startswith(("FP-WR", "FP-WL"))]
    assert tails and all(f.channel_od_m > 0.0 and _hole_widths(f.root_profile) for f in tails)


def _slice(part: FoamPart, at_y: float, z_m: float = -5.0, height_m: float = 10.0) -> bd.Shape:
    """The part's solid in a thin slice at span station y (aircraft frame), between z and z + height."""
    box = bd.Solid.make_box(10.0, 1e-3, height_m, bd.Plane(origin=(-5.0, at_y - 5e-4, z_m)))
    return bd.Compound(part.solid.intersect(box))


def _cube(centre: tuple[float, float, float], side_m: float = 4e-4) -> bd.Solid:
    x, y, z = centre
    return bd.Solid.make_box(side_m, side_m, side_m, bd.Plane(origin=(x - side_m / 2, y - side_m / 2, z - side_m / 2)))


def test_control_surfaces_cut_at_hinge_line(pusher: EppCase) -> None:
    wing, kit = pusher.layout.wing, pusher.kit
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
    _, camber = camber_point(load_airfoil(pusher.layout.airfoil), wing.chord_at(mid), AILERON_HINGE_FRACTION)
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


def test_pusher_ruddervator_cut_at_hinge_line(pusher: EppCase) -> None:
    """The hinge line runs at TAIL_HINGE_FRACTION of the local chord; the chord shrinks outboard on a straight leading
    edge, so the ruddervator's most forward point is the hinge at the outboard end of its span."""
    (surface,) = pusher.layout.tail_surfaces
    plan = panel_planform(surface)
    ruddervator = _by_label(pusher.kit)["FC-VR1"]
    outboard = TAIL_CONTROL_ETA[1] * plan.semi_span_m
    assert _bbox(ruddervator.solid).min.X == pytest.approx(
        plan.x_le_root_m + TAIL_HINGE_FRACTION * plan.chord_at(outboard), abs=GEOM_TOL_M)
    core = _by_label(pusher.kit)["FP-VR1"]
    assert _common_m3(core.solid, ruddervator.solid) < EMPTY_M3  # cut from the core, not overlapping it


def test_servo_pocket_is_cut_in_the_aileron_panel(pusher: EppCase) -> None:
    wing = pusher.layout.wing
    servo_y = 0.5 * sum(AILERON_ETA) * wing.semi_span_m
    panel = next(f for f in _wing_panels(pusher.kit) if _bbox(f.solid).min.Y <= servo_y <= _bbox(f.solid).max.Y)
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


def test_no_ribs_stringers_film_or_dbox_on_epp_surfaces(pusher: EppCase) -> None:
    for case in (pusher,):
        labels = {p.label for p in case.kit.parts}
        ribs = {label for label in labels if label.startswith(("WR-", "WL-", "HR-", "HL-", "V-", "VR-", "VL-"))
                and label != "VR-1"}  # VR-1: the V-tail root block, not a rib
        assert ribs <= {"WR-01", "WL-01", "WR-PD", "WL-PD"}, ribs  # the root rib (and its pin boss) only
        assert not {"WR-SV", "WL-SV"} & labels  # the servo sits in a foam pocket, not on a ply plate
        assert {s.kind for s in case.kit.linear} == {"stringer"}  # fuselage stringers only: no LE/TE stock
        assert all(s.label.startswith("ST-") for s in case.kit.linear)
        assert [c.kind for c in case.kit.covering] == ["fuselage"]  # no film, no D-box
        assert not case.kit.spar.dbox


def test_root_rib_and_vtail_root_block_kept(pusher: EppCase) -> None:
    for case in (pusher,):
        parts = {p.label: p for p in case.kit.parts}
        assert parts["WR-01"].family == "doubler" and parts["WL-01"].family == "doubler"
        assert {"NP-R", "NP-L"} <= set(parts)  # R36 wing bolt nut plates on the root rib
        assert {"PN-R", "PN-L"} <= {t.label for t in case.kit.tubes}  # R31 pins
        root = _by_label(case.kit)["FP-WR1"].solid  # relieved for the nut plate, the pin and the spar
        assert _common_m3(root, part_solid(parts["NP-R"], SETTINGS)) < EMPTY_M3
        for tube in (t for t in case.kit.tubes if t.label in ("PN-R", "SP-R1")):
            assert _common_m3(root, tube_solid(tube)) < EMPTY_M3
    assert "VR-1" in {p.label for p in pusher.kit.parts}
    assert {"TS-VR", "TS-VL"} <= {t.label for t in pusher.kit.tubes}


def _placed_members(tubes: Sequence, panel: str) -> list:
    """The tail spar members of one panel (`TS-<panel>`, then `TS-<panel>2`…) in order."""
    names = [f"TS-{panel}", *(f"TS-{panel}{k}" for k in range(2, 10))]
    by_label = {t.label: t for t in tubes if t.role == "tail_spar"}
    return [by_label[n] for n in names if n in by_label]


def test_epp_tail_spars_are_what_sizing_booked(tractor: EppCase, tractor_surfaces: TractorSurfaces,
                                              pusher: EppCase) -> None:
    for case, tubes, panels in ((tractor, tractor_surfaces.tail_tubes, {"htail": "HR", "vtail": "V"}),
                                (pusher, pusher.kit.tubes, {"vtail_pair": "VR"})):
        booked = epp_kit.epp_tail_spars(case.sizing, SETTINGS)
        for surface in case.layout.tail_surfaces:
            start = panel_start_m(case.layout, surface, SETTINGS)
            reaching = [m.tube for m in booked[surface.name] if m.y_end_m > start]
            assert [t.tube for t in _placed_members(tubes, panels[surface.name])] == reaching


# -------------------------------------------------------------------------------------------- mass ---
def test_foam_mass_is_solid_volume_times_density(pusher: EppCase) -> None:
    kit, sizing = pusher.kit, pusher.sizing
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


@pytest.mark.parametrize("case_name", ["pusher"])
def test_kit_mass_agrees_with_sizing_within_tolerance(case_name: str, request: pytest.FixtureRequest) -> None:
    """The EPP surfaces as built (foam solids x density, the spar the kit cuts) agree with what sizing booked for
    them within the as-built vs sizing tolerance, as a fraction of MTOW. (The full as-built mass also carries the
    matched BOM parts and the kit's ply pod, which are not EPP's; see the task report.)"""
    case: EppCase = request.getfixturevalue(case_name)
    booked = sum(case.sizing.empty_mass_breakdown[k] for k in EPP_SIZING_ITEMS)
    deviation = abs(_epp_structure_kg(case.kit) - booked) / case.sizing.mtow_kg
    assert deviation <= MASS_CONVERGENCE_TOLERANCE, (_epp_structure_kg(case.kit), booked, case.sizing.mtow_kg)


# Task 8: K-50 -- the crutch C-1 splits in two (one joint, a doubler on each side rail of the opening it crosses)
K50_PACKED_EPP_C1_PARTS = ["C-1-D1a", "C-1-D1b", "C-1a", "C-1b"]


def test_packed_epp_kit_carries_the_foam_in_its_mass(pusher: EppCase, tmp_path: Path) -> None:
    """The packer's kit runs the foam checks (no patch here): the pusher example passes them (the tractor's nose block
    does not, `test_foam_checks.test_epp_kits_run_the_foam_checks`).

    Task 8: K-50 -- the K-29 refusal ("C-1 cannot be split to fit the 600 x 400 mm bed") came from the joint search
    looking only SPLIT_SEARCH_M round the equal-pitch cuts; the whole-piece fallback splits C-1 and the kit builds."""
    sizing, bom, layout = pusher.sizing, pusher.bom, pusher.layout
    packed = cad_packer.pack_layout(sizing, bom, _synthetic_aero(layout), layout,
                                    _synthetic_oml(layout, tmp_path / "oml.step"))
    # Task 8: K-50 -- the packed kit builds again, exactly
    assert packed.kit is not None and packed.kit.foam and packed.kit_warning is None, packed.kit_warning
    assert sorted(p.label for p in packed.kit.parts if p.label.startswith("C-1")) == K50_PACKED_EPP_C1_PARTS
    _assert_foam_in_mass(packed)


def _assert_foam_in_mass(packed: cad_packer.PackingResult) -> None:
    """The packed kit's foam parts are mass items and its mass is the kit's plus the components' (restored by Task 8:
    K-50; see `test_packed_epp_kit_carries_the_foam_in_its_mass`)."""
    assert packed.kit is not None
    names = {i.name for i in packed.mass_items}
    assert {f.label for f in packed.kit.foam} <= names
    at_bay = sum(i.mass_kg for i in packed.mass_items  # no solids (Task 4); the routed wiring (Task 5)
                 if i.name in (SYSTEMS_ITEM, WIRING_ITEM) or i.name.startswith(WIRING_ITEM_PREFIX))
    expected = (sum(i.mass_kg for i in kit_mass_items(packed.kit, SETTINGS)) + sum(c.mass_kg for c in packed.components)
                + at_bay)
    assert packed.mass.mass_kg == pytest.approx(expected, rel=1e-9)  # hand launch: no gear


# ------------------------------------------------------------------------------------------ blocks ---
def _payload(case: EppCase) -> components.PlacedComponent:
    return next(c for c in case.placed if c.name == "payload")


def test_pusher_and_tractor_nose_block_placement(tractor: EppCase, pusher: EppCase) -> None:
    (cap_block,) = _foam(pusher.kit, "nose_block")  # the kit's, sized by its nose-in check
    chin, _ = _blocks(tractor)  # the tractor's at the minimum length (its kit is refused)
    for case, nose in ((pusher, cap_block), (tractor, chin)):
        box, gimbal = _bbox(nose.solid), _payload(case)
        assert box.max.X == pytest.approx(gimbal.x_min, abs=GEOM_TOL_M)  # ahead of the gimbal bay
        assert box.min.X <= min(gimbal.x_min - SETTINGS.epp_nose_block_length_m, 0.0) + GEOM_TOL_M  # at least the min
        assert box.min.Z < gimbal.center_m[2] - gimbal.size_m[2] / 2  # reaches below the turret's bottom
        assert box.center().Y == pytest.approx(0.0, abs=1e-9)
    assert _bbox(chin.solid).max.Z <= 1e-6  # tractor chin bumper: under the motor mount, below the axis
    motor = next(c for c in tractor.placed if c.name == CRUISE_MOTOR_NAME)
    assert _common_m3(chin.solid, motor.solid()) < EMPTY_M3
    assert nose_length_cap_m(tractor.layout, (_payload(tractor).x_min, _payload(tractor).x_max),
                             tractor.placed) == pytest.approx(
        _payload(tractor).x_min - motor.x_min)  # the bumper may reach forward to the motor's front face
    cap = _bbox(cap_block.solid)
    assert cap.center().Z == pytest.approx(0.0, abs=1e-6) and cap.max.Z > 0.0  # pusher: on the pod nose


def test_belly_pad_runs_from_the_gimbal_bay_to_the_wing_trailing_edge(tractor: EppCase, pusher: EppCase) -> None:
    for case, pad in ((pusher, _foam(pusher.kit, "belly_pad")[0]), (tractor, _blocks(tractor)[1])):
        box, layout = _bbox(pad.solid), case.layout
        assert box.min.X == pytest.approx(_payload(case).x_max, abs=GEOM_TOL_M)
        assert box.max.X == pytest.approx(layout.wing.x_le_root_m + layout.wing.root_chord_m, abs=GEOM_TOL_M)
        assert box.max.Z < 0.0 and box.center().Y == pytest.approx(0.0, abs=1e-9)
        assert box.min.Z < -layout.fuselage_diameter_m / 2 * 0.9 - 0.9 * SETTINGS.epp_belly_pad_thickness_m


# ----------------------------------------------------------------------------------- interference ---
INTERFERENCE_M3 = 1e-9  # 1 mm^3: below this two solids only touch


@pytest.mark.parametrize("case_name", ["pusher"])
def test_foam_never_interferes_with_the_kit(case_name: str, request: pytest.FixtureRequest) -> None:
    """Every foam part against every kit part, tube, placed component and other foam part: no common volume (the
    kit fits together, and nothing is counted twice in its mass)."""
    case: EppCase = request.getfixturevalue(case_name)
    others = [(p.label, part_solid(p, SETTINGS)) for p in case.kit.parts]
    others += [(t.label, tube_solid(t)) for t in case.kit.tubes]
    others += [(c.name, c.solid()) for c in case.placed] + [(f.label, f.solid) for f in case.kit.foam]
    hits = [(f.label, label, volume) for f in case.kit.foam for label, solid in others
            if label != f.label and _bbox_overlap(f.solid, solid)
            and (volume := _common_m3(f.solid, solid)) > INTERFERENCE_M3]
    assert not hits


def _bbox_overlap(a: bd.Shape, b: bd.Shape) -> bool:
    ba, bb = _bbox(a), _bbox(b)
    return all(lo_a < hi_b and lo_b < hi_a for lo_a, hi_a, lo_b, hi_b in zip(ba.min, ba.max, bb.min, bb.max))


def test_epp_tail_spar_ending_inboard_of_its_panel_root_is_a_readable_no_kit(
        tractor: EppCase, monkeypatch: pytest.MonkeyPatch) -> None:
    short = {name: tuple(SparSegment(m.tube, 0.0, 1e-3) for m in members[:1])
             for name, members in epp_kit.epp_tail_spars(tractor.sizing, SETTINGS).items()}
    monkeypatch.setattr(epp_kit, "epp_tail_spars", lambda *_: short)
    with pytest.raises(KitUnavailable, match=r"EPP tail \(htail\): its spar ends inboard of the panel root"):
        build_kit(tractor.sizing, tractor.layout, load_airfoil(tractor.layout.airfoil), tractor.placed, SETTINGS)


def test_build_sheet_notes_the_tightest_belly_landing_margin(pusher: EppCase) -> None:
    (note,) = [n for n in pusher.kit.notes if n.startswith("EPP belly pad FB-BELLY")]
    assert re.fullmatch(r"EPP belly pad FB-BELLY [\d.]+ mm thick: the pod skin aft of the belly pad clears by "
                        r"[\d.]+ mm with the pad crushed by its [\d.]+ mm stroke at 5° nose-up \(the tightest "
                        r"belly-landing margin\)", note), note


def test_spar_note_when_the_kit_moved_the_spar_joint(light_pusher: EppCase) -> None:
    """The kit widened the example's pod: the build sheet says the spar differs from sizing's; at sizing's own pod
    it says nothing."""
    # the first note is the side plates' (pod-boom plan, Task 7b)
    (note,) = [n for n in light_pusher.kit.notes[1:] if "spar" in n]
    assert "kit pod's joint" in note and "sizing booked" in note
    plain = layout_from_sizing(light_pusher.sizing)
    spar = epp_kit.epp_spar_plan(light_pusher.sizing, plain, SETTINGS)
    assert epp_kit.spar_note(light_pusher.sizing, spar, SETTINGS) == ()


def test_reference_pusher_spar_does_not_seat_in_its_sized_pod(pusher: EppCase) -> None:
    """Step 1 re-baseline (kit-fix spec §5.1), recorded: the reference's 18 mm root spar needs 54 mm of insertion and
    its sized pod gives 52 mm; the kit builds only because the kit pod is wider (Step 3 feeds the pod into sizing)."""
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
        pusher: EppCase, monkeypatch: pytest.MonkeyPatch) -> None:
    """Custom stock may build a spar at a widened pod's joint where the default stock cannot: the note says so
    instead of the selection's error escaping `build_kit`."""
    spar = pusher.kit.spar
    real = epp_kit.epp_wing_spar

    def no_default_spar_at_the_kit_joint(wing: Any, settings: Any, **kwargs: Any) -> Any:
        if settings == DEFAULT_FABRICATION and abs(wing.joint_y_m - spar.joint_y_m) < 1e-9:
            raise SparTubeError("no stock tube fits")
        return real(wing, settings, **kwargs)

    monkeypatch.setattr(epp_kit, "epp_wing_spar", no_default_spar_at_the_kit_joint)
    (note,) = epp_kit.spar_note(pusher.sizing, spar, SETTINGS)
    assert "the default stock builds no spar at this joint" in note and "sizing booked" in note


def test_spar_note_when_the_insertion_reselects_the_root(pusher: EppCase, monkeypatch: pytest.MonkeyPatch) -> None:
    """Review M6: at the kit's joint, the root sizing's rule (no insertion check) would take fails R14 there, so the kit
    takes another; the note says why instead of staying silent."""
    spar = pusher.kit.spar
    real = epp_kit.epp_wing_spar
    other_socket = TubeStock(od_m=spar.socket.od_m + 0.002, id_m=spar.socket.id_m)

    def unchecked_differs(wing: Any, settings: Any, *, insertion: bool = False) -> Any:
        chosen = real(wing, settings, insertion=insertion)
        if insertion or abs(wing.joint_y_m - spar.joint_y_m) > 1e-9:
            return chosen
        return dataclasses.replace(chosen, plan=dataclasses.replace(chosen.plan, socket=other_socket))

    monkeypatch.setattr(epp_kit, "epp_wing_spar", unchecked_differs)
    (note,) = epp_kit.spar_note(pusher.sizing, spar, SETTINGS)
    assert "R14 insertion" in note and "sizing booked" in note


def test_block_note_when_the_built_blocks_differ_from_what_sizing_booked(light_pusher: EppCase,
                                                                         pusher: EppCase) -> None:
    """The kit's blocks as built equal sizing's booked ones for the lighter example (no note); a kit whose settings
    step the belly pad up names both sizes and the settings. Step 1 re-baseline (kit-fix spec §5.1), recorded: the
    reference pusher's kit pod builds a 40 mm nose block against the 45 mm sizing booked; its build sheet says so."""
    booked = epp_kit.booked_block_sizes(light_pusher.sizing)
    assert epp_kit.block_note(light_pusher.sizing, booked.pad_thickness_m, booked.nose_length_m, SETTINGS) == ()
    thick = SETTINGS.model_copy(update={"epp_belly_pad_thickness_m": 0.030})
    (note,) = epp_kit.block_note(light_pusher.sizing, 0.030, booked.nose_length_m, thick)
    assert "kit's block settings" in note and "30.0 mm" in note and "sizing booked" in note
    # Task 17: the lighter example no longer builds the blocks sizing booked. At every rating probed (7.6-9.6 m/s,
    # task17-logs/b3/light-spar-only.log) it sizes 3.0184 kg (was 2.965 kg before the gust cases) and books the
    # reference's 22.5 mm pad, against the 20 mm its kit pod builds, so its build sheet carries the same note.
    (light,) = [n for n in light_pusher.kit.notes if n.startswith("EPP foam blocks")]
    assert "belly pad 20.0 mm, nose block 40 mm as built, against 22.5 mm and 40 mm" in light, light
    (reference,) = [n for n in pusher.kit.notes if n.startswith("EPP foam blocks")]
    # K-26 sourced belly sink: sizing now books a 22.5 mm pad and a 40 mm nose (was 17.5 / 45 mm); the kit pod builds
    # a 20 mm pad and a 40 mm nose
    assert "belly pad 20.0 mm, nose block 40 mm as built, against 22.5 mm and 40 mm" in reference, reference


LONG_POD_M = 1.1  # the gimbal bay (4 % of the length aft of the tip) then starts aft of a 40 mm block


def test_nose_block_covers_the_nose_tip_of_a_long_pod(tractor: EppCase, pusher: EppCase) -> None:
    for case in (tractor, pusher):
        sizing = case.sizing
        long = layout_from_sizing(sizing, 0.30, PodShape.round_pod(case.layout.fuselage_diameter_m, LONG_POD_M),
                                  propeller_diameter_m=case.bom.cruise_propeller.diameter_m)
        gimbal = components.payload(case.bom, long)
        assert gimbal.x_min > SETTINGS.epp_nose_block_length_m  # the bay starts aft of a block-length from the tip
        nose, _ = _blocks(case, long, (gimbal, components.cruise_motor(case.bom, long)))
        box = _bbox(nose.solid)
        assert box.min.X <= 1e-6 and box.max.X == pytest.approx(gimbal.x_min, abs=GEOM_TOL_M)


def test_servo_pocket_keeps_a_web_to_the_spar_channel(pusher: EppCase) -> None:
    wing = pusher.layout.wing
    y = 0.5 * sum(AILERON_ETA) * wing.semi_span_m
    od = spar_member_at(pusher.kit.spar, y).od_m
    assert servo_pocket_web_m(wing.chord_at(y), channel_diameter_m(od, SETTINGS)) >= FOAM_CHANNEL_WALL_M
    with pytest.raises(KitUnavailable, match="servo pocket would break into the spar channel"):
        check_servo_pocket("FP-WR2", 0.05, 0.010)  # a 50 mm chord leaves no foam between them


# ------------------------------------------------------- nose bay (payload placement Phase A, Task 7) ---
# Pre-change block volumes of the G1_EPP_HAND fixture below (NightHawk2-UZ, an external chin gimbal), at the minimum
# pad thickness and nose length, measured with the gimbal-anchored blocks at 058a746 (before the nose bay existed).
# Regenerate (only if G1_EPP_HAND's sizing moves for an unrelated reason): check out 058a746 and run, from the repo
# root, `python -c` on: size_aircraft(G1_EPP_HAND) -> select_bom -> cad_helpers._fitted_layout(..., with_propeller=True)
# -> _placed_with_battery -> foam_parts.foam_blocks(layout, placed, (), (), 60.0, DEFAULT_FABRICATION,
# epp_belly_pad_thickness_m, lambda n: None) and print each block's solid.volume. The bbox anchors asserted with them
# say whether a drift is the anchoring (this task) or the sizing.
# Master merge: the gust-flutter branch's V_C gust cases move G1_EPP_HAND's sizing (Task 6: spar and mass), an
# unrelated reason, so the volumes are re-taken; 058a746 lacks the gust code, so they are measured by the same recipe on
# the merged tree (merge-logs/probe_epp_blocks.py, epp-blocks-probe.log): nose 0.000822 -> 0.000712 m3, pad 0.000398 ->
# 0.000376 m3. The gimbal-anchored bbox assertions above them still hold the anchoring itself.
G1_EPP_NOSE_M3 = 0.0007119026360631321
G1_EPP_PAD_M3 = 0.0003761718851242944
# The window payload these tests place: the Multispectral 5-band camera (internal_window, 0.09 m long) stands in for the
# LiDAR, removed from the catalogue 2026-12-17. No catalogue window payload is as wide as the LiDAR was (0.10 m): the
# camera is 0.06 m, narrower than g1_epp's pad (half the fitted 132.5 mm pod), the Hyperspectral imager 0.15 m, wider
# than the pod. So it is placed at the LiDAR's width, WIDE_PAYLOAD_WIDTH_M, whose window (96 mm) is wider than the pad.
WINDOW_MODEL = "Multispectral 5-band camera"
WIDE_PAYLOAD_WIDTH_M = 0.10
NARROW_PAYLOAD_WIDTH_M = 0.04  # a window narrower than the pad: the pad keeps one piece round it


@dataclass(frozen=True)
class NoseBayCase:
    """G1_EPP_HAND's pod and placed parts (payload, cruise motor, test battery), no kit."""

    sizing: Any
    bom: Any
    layout: Any
    placed: tuple


@pytest.fixture(scope="module")
def g1_epp(catalog: Path) -> NoseBayCase:
    from src.tools.database.matcher import select_bom  # noqa: PLC0415
    from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: PLC0415
    from src.ui.examples import G1_EPP_HAND  # noqa: PLC0415
    from tests.cad_helpers import _fitted_layout, _placed_with_battery  # noqa: PLC0415

    sizing = size_aircraft(G1_EPP_HAND)
    bom = select_bom(catalog, component_needs(sizing, G1_EPP_HAND))
    layout = _fitted_layout(sizing, bom, with_propeller=True)
    return NoseBayCase(sizing, bom, layout, _placed_with_battery(sizing, bom, layout, SETTINGS))


def _internal(case: NoseBayCase, x_m: float, model: str = WINDOW_MODEL,
              width_m: Optional[float] = WIDE_PAYLOAD_WIDTH_M) -> tuple[components.PlacedComponent, ...]:
    """The case's parts with `model` inside the pod at station `x_m` (at width `width_m`; None: its own) in place of
    its gimbal, plus the view column the kit adds under a windowed payload."""
    from src.schemas.payload_catalog import payload_spec  # noqa: PLC0415
    from src.tools.aero_cad.placed import internal_payload_box  # noqa: PLC0415
    from src.tools.fabrication.belly_window import view_columns  # noqa: PLC0415

    box = internal_payload_box(case.bom.model_copy(update={"payload": payload_spec(model), "payload_booked": None}))
    assert box is not None and box.has_window
    if width_m is not None:
        box = dataclasses.replace(box, size_m=(box.size_m[0], width_m, box.size_m[2]))
    placed = (box.at_x(x_m), *(c for c in case.placed if c.name != "payload"))
    return (*placed, *view_columns(placed, case.layout))


def _column(placed: Sequence[components.PlacedComponent]) -> components.PlacedComponent:
    return next(c for c in placed if c.name.endswith("_view"))


def _wing_te_m(layout: Any) -> float:
    return layout.wing.x_le_root_m + layout.wing.root_chord_m


def _pieces(shape: bd.Shape) -> list[bd.Solid]:
    return list(shape.solids())


def test_internal_payload_leaves_the_blocks_at_the_nose_bay(g1_epp: NoseBayCase) -> None:
    from src.tools.fabrication.foam_parts import nose_bay_m  # noqa: PLC0415

    layout = g1_epp.layout
    placed = _internal(g1_epp, layout.wing.x_le_root_m)
    bay = 0.04 * layout.fuselage_length_m
    assert nose_bay_m(placed, layout) == pytest.approx((bay, bay), abs=1e-12)
    nose, pad = _blocks(g1_epp, layout, placed)  # type: ignore[arg-type]
    assert _bbox(nose.solid).max.X == pytest.approx(bay, abs=GEOM_TOL_M)
    assert _bbox(pad.solid).min.X == pytest.approx(bay, abs=GEOM_TOL_M)
    assert _bbox(pad.solid).max.X == pytest.approx(_wing_te_m(layout), abs=GEOM_TOL_M)


def test_belly_pad_has_the_window_hole(g1_epp: NoseBayCase) -> None:
    """A window payload on the pad: its view column cuts the pad. Its window (96 mm) is wider than the pad (half the
    pod's diameter), so the pad is two pieces, fore and aft of the window, one part FB-BELLY."""
    layout = g1_epp.layout
    placed = _internal(g1_epp, layout.wing.x_le_root_m)
    column = _column(placed)
    _, pad = _blocks(g1_epp, layout, placed)  # type: ignore[arg-type]
    assert _common_m3(pad.solid, column.solid()) <= EMPTY_M3
    assert column.size_m[1] > 0.5 * layout.fuselage_diameter_m  # the window is wider than the pad
    fore, aft = sorted(_pieces(pad.solid), key=lambda s: s.bounding_box().min.X)
    assert fore.bounding_box().max.X == pytest.approx(column.x_min, abs=GEOM_TOL_M)
    assert aft.bounding_box().min.X == pytest.approx(column.x_max, abs=GEOM_TOL_M)
    assert pad.volume_m3 == pytest.approx(fore.volume + aft.volume, rel=VOLUME_REL)


def test_a_window_narrower_than_the_pad_leaves_one_ringed_pad(g1_epp: NoseBayCase) -> None:
    layout = g1_epp.layout
    placed = _internal(g1_epp, layout.wing.x_le_root_m, width_m=NARROW_PAYLOAD_WIDTH_M)
    _, pad = _blocks(g1_epp, layout, placed)  # type: ignore[arg-type]
    _, whole = _blocks(g1_epp, layout, _internal(g1_epp, layout.wing.x_le_root_m, width_m=NARROW_PAYLOAD_WIDTH_M)[:-1])
    assert len(_pieces(pad.solid)) == 1
    assert _common_m3(pad.solid, _column(placed).solid()) <= EMPTY_M3
    assert pad.volume_m3 < whole.volume_m3


def test_internal_payload_aft_of_the_wing_trailing_edge_keeps_the_pad(g1_epp: NoseBayCase) -> None:
    """Carried from Task 6: g1's internal LiDAR (then) sat aft of the wing's trailing edge, where the gimbal-anchored
    pad refused outright. Anchored on the nose bay the pad runs to the trailing edge, clear of the window."""
    layout = g1_epp.layout
    placed = _internal(g1_epp, _wing_te_m(layout) + 0.1)
    _, pad = _blocks(g1_epp, layout, placed)  # type: ignore[arg-type]
    box = _bbox(pad.solid)
    assert box.min.X == pytest.approx(0.04 * layout.fuselage_length_m, abs=GEOM_TOL_M)
    assert box.max.X == pytest.approx(_wing_te_m(layout), abs=GEOM_TOL_M)
    assert len(_pieces(pad.solid)) == 1


def test_a_window_across_the_pad_end_stops_the_pad_short_of_it(g1_epp: NoseBayCase) -> None:
    """A full-width window over the trailing-edge end of the pad leaves no foam aft of it: the pad (and the span its
    crush and clearance checks read) ends at the window."""
    from src.tools.fabrication.belly_window import belly_windows  # noqa: PLC0415
    from src.tools.fabrication.foam_parts import belly_pad_span_m, nose_bay_m  # noqa: PLC0415

    layout = g1_epp.layout
    placed = _internal(g1_epp, _wing_te_m(layout))
    column = _column(placed)
    span = belly_pad_span_m(layout, nose_bay_m(placed, layout), belly_windows(placed))
    assert span[1] == pytest.approx(column.x_min, abs=1e-12)
    _, pad = _blocks(g1_epp, layout, placed)  # type: ignore[arg-type]
    assert len(_pieces(pad.solid)) == 1 and _bbox(pad.solid).max.X == pytest.approx(column.x_min, abs=GEOM_TOL_M)


def test_external_gimbal_blocks_are_unchanged(g1_epp: NoseBayCase) -> None:
    from src.tools.fabrication.foam_parts import nose_bay_m  # noqa: PLC0415

    gimbal = next(c for c in g1_epp.placed if c.name == "payload")
    assert not gimbal.is_internal
    assert nose_bay_m(g1_epp.placed, g1_epp.layout) == (gimbal.x_min, gimbal.x_max)
    nose, pad = _blocks(g1_epp)  # type: ignore[arg-type]
    assert _bbox(nose.solid).max.X == pytest.approx(gimbal.x_min, abs=GEOM_TOL_M)
    assert _bbox(pad.solid).min.X == pytest.approx(gimbal.x_max, abs=GEOM_TOL_M)
    assert nose.volume_m3 == pytest.approx(G1_EPP_NOSE_M3, rel=VOLUME_REL)
    assert pad.volume_m3 == pytest.approx(G1_EPP_PAD_M3, rel=VOLUME_REL)


def test_no_payload_keeps_the_readable_no_kit(g1_epp: NoseBayCase) -> None:
    from src.tools.fabrication.foam_parts import nose_bay_m  # noqa: PLC0415

    with pytest.raises(KitUnavailable, match="no gimbal payload placed to fit the nose block and belly pad to"):
        nose_bay_m([c for c in g1_epp.placed if c.name != "payload"], g1_epp.layout)


# ------------------------------------------------------------------------------------- Task 7 fix round 1 ---
def _window_half_length_m(placed: Sequence[components.PlacedComponent]) -> float:
    return _column(placed).size_m[0] / 2.0


def test_a_split_pad_is_listed_piece_by_piece_on_the_build_sheet(g1_epp: NoseBayCase) -> None:
    """Review I1: a pad the window splits must not read as one block over the window: the table gives no single
    span for it, a note gives each piece's x range and length, and the assembly step names the pieces and the
    window."""
    from types import SimpleNamespace  # noqa: PLC0415

    from src.tools.fabrication.belly_window import belly_windows  # noqa: PLC0415
    from src.tools.fabrication.foam_export import foam_sections  # noqa: PLC0415

    layout = g1_epp.layout
    placed = _internal(g1_epp, layout.wing.x_le_root_m)
    nose, pad = _blocks(g1_epp, layout, placed)  # type: ignore[arg-type]
    sections = dict(foam_sections(SimpleNamespace(foam=(nose, pad), windows=belly_windows(placed), notes=()), SETTINGS))
    table, steps = "\n".join(sections["Foam parts"]), "\n".join(sections["Foam assembly"])
    (row,) = [line for line in table.splitlines() if line.startswith("| FB-BELLY |")]
    assert f"| {_bbox(pad.solid).size.X * 1000:.1f} |" not in row  # no one span across the window
    fore, aft = sorted(_pieces(pad.solid), key=lambda s: s.bounding_box().min.X)
    for k, piece in enumerate((fore, aft), start=1):
        box = piece.bounding_box()
        assert (f"piece {k}: x = {box.min.X * 1000:.1f}-{box.max.X * 1000:.1f} mm, "
                f"{box.size.X * 1000:.1f} mm long") in table
    assert "`FB-BELLY` (2 pieces, fore and aft of BW-1)" in steps


def test_a_one_piece_pad_keeps_its_single_span_row(g1_epp: NoseBayCase) -> None:
    from types import SimpleNamespace  # noqa: PLC0415

    from src.tools.fabrication.foam_export import foam_sections  # noqa: PLC0415

    nose, pad = _blocks(g1_epp)  # type: ignore[arg-type]
    sections = dict(foam_sections(SimpleNamespace(foam=(nose, pad), windows=(), notes=()), SETTINGS))
    assert f"| {pad.span_m * 1000:.1f} |" in "\n".join(sections["Foam parts"])
    assert "pieces" not in "\n".join(sections["Foam assembly"])


def test_a_full_width_window_at_the_nose_bay_leaves_a_gap_to_the_nose_block(g1_epp: NoseBayCase) -> None:
    """Review minor 4: a full-width window starting right at the nose bay pushes the pad's start aft of it, so FB-NOSE
    and FB-BELLY have the window's length between them."""
    layout = g1_epp.layout
    bay = 0.04 * layout.fuselage_length_m
    probe = _internal(g1_epp, bay)
    placed = _internal(g1_epp, bay + _window_half_length_m(probe))  # the window starts at the bay
    column = _column(placed)
    assert column.x_min == pytest.approx(bay, abs=1e-12)
    nose, pad = _blocks(g1_epp, layout, placed)  # type: ignore[arg-type]
    assert _bbox(nose.solid).max.X == pytest.approx(bay, abs=GEOM_TOL_M)
    assert _bbox(pad.solid).min.X == pytest.approx(column.x_max, abs=GEOM_TOL_M)


def test_a_window_through_the_nose_block_is_a_readable_no_kit(g1_epp: NoseBayCase) -> None:
    """Review minor 5: a view column reaching into the nose block names the window, not a generic split."""
    layout = g1_epp.layout
    placed = _internal(g1_epp, 0.04 * layout.fuselage_length_m)  # the window straddles the nose bay
    with pytest.raises(KitUnavailable, match=r"FB-NOSE.*belly window BW-1 under the payload"):
        _blocks(g1_epp, layout, placed)  # type: ignore[arg-type]
