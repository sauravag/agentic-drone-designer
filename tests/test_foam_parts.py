"""EPP kit (spec 6.5): foam panels split into equal segments on the continuous spar, spar channels sized to the tube
OD plus the fit clearance, control surfaces cut from the core at the hinge line, servo pockets, nose block and belly
pad; no ribs, LE/TE stock, film or D-box on foam surfaces; the plywood root rib and the V-tail root block kept; foam
mass from solid volume x density, and the as-built mass agreeing with sizing (`MASS_CONVERGENCE_TOLERANCE`)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import build123d as bd
import pytest

from src.pipeline import MASS_CONVERGENCE_TOLERANCE
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.tools.aero_cad import cad_packer, components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import AILERON_ETA, TAIL_CONTROL_ETA, layout_from_sizing
from src.tools.database.matcher import select_bom
from src.tools.fabrication import epp_kit, foam_checks
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.fittings import CRUISE_MOTOR_NAME
from src.tools.fabrication.foam_parts import (FoamPart, channel_diameter_m, check_servo_pocket, foam_blocks,
                                              panel_spans, servo_pocket_web_m)
from src.tools.fabrication.fuselage_parts import socket_axis_m
from src.tools.fabrication.kit import Kit, KitUnavailable, part_solid, tube_solid
from src.tools.fabrication.tubes import FOAM_CHANNEL_WALL_M, SparSegment
from src.tools.fabrication.kit_mass import kit_mass_items
from src.tools.fabrication.rib_outline import camber_point
from src.tools.fabrication.wing_parts import (AILERON_HINGE_FRACTION, SERVO_CHORD_FRACTION, TAIL_HINGE_FRACTION,
                                              panel_start_m, spar_member_at)
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.ui.examples import G1_HAND_LAUNCH
from tests.cad_helpers import _fitted_layout, _synthetic_aero, _synthetic_oml
from tests.test_fabrication_fuselage import _test_battery

SETTINGS = DEFAULT_FABRICATION
# The EPP example mission (user decision 2026-11-26; Task 7 names it): the G1 hand launch with 0.5 kg for 1 h.
LIGHT = {"payload_mass_kg": 0.5, "endurance_hours": 1.0}
VOLUME_REL = 1e-6
GEOM_TOL_M = 1e-4
EMPTY_M3 = 1e-12


@dataclass(frozen=True)
class EppCase:
    sizing: Any
    bom: Any
    layout: Any
    placed: tuple
    kit: Kit


def _epp_req(layout: str) -> OperationalRequirements:
    return OperationalRequirements.model_validate({**G1_HAND_LAUNCH.model_dump(), "wing_material": EPP_WING,
                                                   "airframe_layout": layout, **LIGHT})


def _case(catalog: Path, layout_name: str, with_foam_checks: bool = False) -> EppCase:
    """The EPP example's kit. These are geometry tests, so by default the foam checks (spec 6.6, `foam_checks`,
    tested in tests/test_foam_checks.py) are skipped: the tractor example's nose block fails its nose-in check
    (Task 5 report), which would otherwise refuse the kit whose geometry is under test here."""
    req = _epp_req(layout_name)
    sizing = size_aircraft(req)
    bom = select_bom(catalog, component_needs(sizing, req))
    layout = _fitted_layout(sizing, bom, with_propeller=True)  # the pod as built (widened for the components)
    battery = _test_battery(layout).at_x(socket_axis_m(layout, 0.0)[0])
    placed = (components.payload(bom, layout), components.cruise_motor(bom, layout), battery)
    with pytest.MonkeyPatch.context() as patch:
        if not with_foam_checks:
            patch.setattr(foam_checks, "check_foam", lambda *args, **kwargs: None)
        kit = build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, SETTINGS)
    return EppCase(sizing, bom, layout, placed, kit)


@pytest.fixture(scope="module")
def tractor(catalog: Path) -> EppCase:
    return _case(catalog, "pod_boom_tractor")


@pytest.fixture(scope="module")
def pusher(catalog: Path) -> EppCase:
    return _case(catalog, "single_boom_vtail_pusher")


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
def test_panels_split_into_equal_segments_no_longer_than_limit(tractor: EppCase) -> None:
    assert [s for span in panel_spans(0.0, 1.4, 1.0) for s in span] == pytest.approx([0.0, 0.7, 0.7, 1.4])
    assert [s for span in panel_spans(0.1, 1.1, 1.0) for s in span] == pytest.approx([0.1, 1.1])  # exactly the limit
    wing = _wing_panels(tractor.kit)
    lengths = [f.span_m for f in wing]
    assert len(wing) == 2 and lengths == pytest.approx([lengths[0]] * len(lengths))
    assert all(length <= SETTINGS.epp_max_panel_length_m for length in lengths)
    root_face = tractor.kit.spar.joint_y_m + SETTINGS.sheet_for("doubler").thickness_m  # bonded to the root rib
    assert sum(lengths) == pytest.approx(tractor.layout.wing.semi_span_m - root_face)
    assert _bbox(wing[0].solid).min.Y == pytest.approx(root_face, abs=1e-6)
    assert {f.label for f in _wing_panels(tractor.kit, "L")} == {f.label.replace("FP-WR", "FP-WL") for f in wing}


def test_left_wing_panels_mirror_the_right(tractor: EppCase) -> None:
    parts = _by_label(tractor.kit)
    right, left = parts["FP-WR1"], parts["FP-WL1"]
    a, b = _bbox(right.solid), _bbox(left.solid)
    assert left.solid.volume == pytest.approx(right.solid.volume, rel=VOLUME_REL)
    assert (b.min.Y, b.max.Y) == pytest.approx((-a.max.Y, -a.min.Y), abs=1e-9)


def _hole_widths(face: bd.Face) -> list[float]:
    """Chordwise width of each hole in a section profile (local x along the chord)."""
    return [w.bounding_box().size.X for w in face.inner_wires()]


def test_spar_channel_matches_tube_od_plus_clearance(tractor: EppCase) -> None:
    spar = tractor.kit.spar
    assert channel_diameter_m(0.010, SETTINGS) == pytest.approx(0.010 + SETTINGS.fit_clearance_m)
    for panel in _wing_panels(tractor.kit):
        root_y = _bbox(panel.solid).min.Y
        expected = channel_diameter_m(spar_member_at(spar, root_y + GEOM_TOL_M).od_m, SETTINGS)
        assert panel.channel_od_m == pytest.approx(expected)
        assert panel.root_profile is not None and panel.tip_profile is not None
        # the channel follows the stepped tube: a hole of the member's OD + clearance in each end profile (the spar
        # axis leans a little with dihedral and taper, so the cut is a slightly longer ellipse)
        widths = _hole_widths(panel.root_profile)
        assert any(expected - 1e-6 <= w <= expected * 1.02 for w in widths), (widths, expected)
    tails = [f for f in _foam(tractor.kit, "panel") if not f.label.startswith(("FP-WR", "FP-WL"))]
    assert tails and all(f.channel_od_m > 0.0 and _hole_widths(f.root_profile) for f in tails)


def _slice(part: FoamPart, at_y: float, z_m: float = -5.0, height_m: float = 10.0) -> bd.Shape:
    """The part's solid in a thin slice at span station y (aircraft frame), between z and z + height."""
    box = bd.Solid.make_box(10.0, 1e-3, height_m, bd.Plane(origin=(-5.0, at_y - 5e-4, z_m)))
    return bd.Compound(part.solid.intersect(box))


def _cube(centre: tuple[float, float, float], side_m: float = 4e-4) -> bd.Solid:
    x, y, z = centre
    return bd.Solid.make_box(side_m, side_m, side_m, bd.Plane(origin=(x - side_m / 2, y - side_m / 2, z - side_m / 2)))


def test_control_surfaces_cut_at_hinge_line(tractor: EppCase) -> None:
    wing, kit = tractor.layout.wing, tractor.kit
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
    _, camber = camber_point(load_airfoil(tractor.layout.airfoil), wing.chord_at(mid), AILERON_HINGE_FRACTION)
    assert _common_m3(aileron.solid, _cube((hinge_x + 1e-3, mid, wing.z_at(mid) + camber))) < EMPTY_M3
    assert _common_m3(core.solid, _cube((hinge_x + 1e-3, mid, wing.z_at(mid) + camber))) < EMPTY_M3
    top = _bbox(_slice(aileron, mid)).max.Z
    assert _common_m3(aileron.solid, _cube((hinge_x + 1e-3, mid, top - 1e-3))) > 0.0
    htail = tractor.layout.htail
    elevator = next(f for f in _foam(kit, "control_surface") if f.label.startswith("FC-HR"))
    assert elevator.hinge_fraction == TAIL_HINGE_FRACTION
    s = 0.5 * htail.semi_span_m
    assert _bbox(_slice(elevator, s)).min.X == pytest.approx(
        htail.x_le_root_m + TAIL_HINGE_FRACTION * htail.chord_at(s), abs=GEOM_TOL_M)
    assert _bbox(elevator.solid).max.Y == pytest.approx(TAIL_CONTROL_ETA[1] * htail.semi_span_m, abs=GEOM_TOL_M)
    assert any(f.label.startswith("FC-V") for f in _foam(kit, "control_surface"))  # the rudder


def test_servo_pocket_is_cut_in_the_aileron_panel(tractor: EppCase) -> None:
    wing = tractor.layout.wing
    servo_y = 0.5 * sum(AILERON_ETA) * wing.semi_span_m
    panel = next(f for f in _wing_panels(tractor.kit) if _bbox(f.solid).min.Y <= servo_y <= _bbox(f.solid).max.Y)
    x = wing.x_le_root_m + SERVO_CHORD_FRACTION * wing.chord_at(servo_y)
    probe = bd.Solid.make_box(2e-3, 2e-3, 0.2, bd.Plane(origin=(x - 1e-3, servo_y - 1e-3, wing.z_at(servo_y) - 0.1)))
    assert _common_m3(panel.solid, probe) < EMPTY_M3
    beside = bd.Solid.make_box(2e-3, 2e-3, 0.2, bd.Plane(origin=(x - 1e-3, servo_y + 0.05, wing.z_at(servo_y) - 0.1)))
    assert _common_m3(panel.solid, beside) > 0.0


# --------------------------------------------------------------------------------- what is not there ---
def test_no_ribs_stringers_film_or_dbox_on_epp_surfaces(tractor: EppCase, pusher: EppCase) -> None:
    for case in (tractor, pusher):
        labels = {p.label for p in case.kit.parts}
        ribs = {label for label in labels if label.startswith(("WR-", "WL-", "HR-", "HL-", "V-", "VR-", "VL-"))
                and label != "VR-1"}  # VR-1: the V-tail root block, not a rib
        assert ribs <= {"WR-01", "WL-01", "WR-PD", "WL-PD"}, ribs  # the root rib (and its pin boss) only
        assert not {"WR-SV", "WL-SV"} & labels  # the servo sits in a foam pocket, not on a ply plate
        assert {s.kind for s in case.kit.linear} == {"stringer"}  # fuselage stringers only: no LE/TE stock
        assert all(s.label.startswith("ST-") for s in case.kit.linear)
        assert [c.kind for c in case.kit.covering] == ["fuselage"]  # no film, no D-box
        assert not case.kit.spar.dbox


def test_root_rib_and_vtail_root_block_kept(tractor: EppCase, pusher: EppCase) -> None:
    for case in (tractor, pusher):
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


def _placed_members(kit: Kit, panel: str) -> list:
    """The tail spar members of one panel (`TS-<panel>`, then `TS-<panel>2`…) in order."""
    names = [f"TS-{panel}", *(f"TS-{panel}{k}" for k in range(2, 10))]
    tubes = {t.label: t for t in kit.tubes if t.role == "tail_spar"}
    return [tubes[n] for n in names if n in tubes]


def test_epp_tail_spars_are_what_sizing_booked(tractor: EppCase, pusher: EppCase) -> None:
    for case, panels in ((tractor, {"htail": "HR", "vtail": "V"}), (pusher, {"vtail_pair": "VR"})):
        booked = epp_kit.epp_tail_spars(case.sizing, SETTINGS)
        for surface in case.layout.tail_surfaces:
            start = panel_start_m(case.layout, surface, SETTINGS)
            reaching = [m.tube for m in booked[surface.name] if m.y_end_m > start]
            assert [t.tube for t in _placed_members(case.kit, panels[surface.name])] == reaching


# -------------------------------------------------------------------------------------------- mass ---
def test_foam_mass_is_solid_volume_times_density(tractor: EppCase) -> None:
    kit, sizing = tractor.kit, tractor.sizing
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


@pytest.mark.parametrize("case_name", ["tractor", "pusher"])
def test_kit_mass_agrees_with_sizing_within_tolerance(case_name: str, request: pytest.FixtureRequest) -> None:
    """The EPP surfaces as built (foam solids x density, the spar the kit cuts) agree with what sizing booked for
    them within the as-built vs sizing tolerance, as a fraction of MTOW. (The full as-built mass also carries the
    matched BOM parts and the kit's ply pod, which are not EPP's; see the task report.)"""
    case: EppCase = request.getfixturevalue(case_name)
    booked = sum(case.sizing.empty_mass_breakdown[k] for k in EPP_SIZING_ITEMS)
    deviation = abs(_epp_structure_kg(case.kit) - booked) / case.sizing.mtow_kg
    assert deviation <= MASS_CONVERGENCE_TOLERANCE, (_epp_structure_kg(case.kit), booked, case.sizing.mtow_kg)


def test_packed_epp_kit_carries_the_foam_in_its_mass(pusher: EppCase, tmp_path: Path) -> None:
    """The packer's kit runs the foam checks (no patch here): the pusher example passes them (the tractor's nose block
    does not, `test_foam_checks.test_epp_kits_run_the_foam_checks`)."""
    sizing, bom, layout = pusher.sizing, pusher.bom, pusher.layout
    packed = cad_packer.pack_layout(sizing, bom, _synthetic_aero(layout), layout,
                                    _synthetic_oml(layout, tmp_path / "oml.step"))
    assert packed.kit is not None and packed.kit.foam, packed.kit_warning
    names = {i.name for i in packed.mass_items}
    assert {f.label for f in packed.kit.foam} <= names
    expected = sum(i.mass_kg for i in kit_mass_items(packed.kit, SETTINGS)) + sum(c.mass_kg for c in packed.components)
    assert packed.mass.mass_kg == pytest.approx(expected, rel=1e-9)  # hand launch: no gear


# ------------------------------------------------------------------------------------------ blocks ---
def _payload(case: EppCase) -> components.PlacedComponent:
    return next(c for c in case.placed if c.name == "payload")


def test_pusher_and_tractor_nose_block_placement(tractor: EppCase, pusher: EppCase) -> None:
    for case in (tractor, pusher):
        (nose,) = _foam(case.kit, "nose_block")
        box, gimbal = _bbox(nose.solid), _payload(case)
        assert box.max.X == pytest.approx(gimbal.x_min, abs=GEOM_TOL_M)  # ahead of the gimbal bay
        assert box.min.X == pytest.approx(min(gimbal.x_min - SETTINGS.epp_nose_block_length_m, 0.0), abs=GEOM_TOL_M)
        assert box.min.Z < gimbal.center_m[2] - gimbal.size_m[2] / 2  # reaches below the turret's bottom
        assert box.center().Y == pytest.approx(0.0, abs=1e-9)
    chin = _foam(tractor.kit, "nose_block")[0]
    assert _bbox(chin.solid).max.Z <= 1e-6  # tractor chin bumper: under the motor mount, below the axis
    motor = next(c for c in tractor.placed if c.name == CRUISE_MOTOR_NAME)
    assert _common_m3(chin.solid, motor.solid()) < EMPTY_M3
    cap = _bbox(_foam(pusher.kit, "nose_block")[0].solid)
    assert cap.center().Z == pytest.approx(0.0, abs=1e-6) and cap.max.Z > 0.0  # pusher: on the pod nose


def test_belly_pad_runs_from_the_gimbal_bay_to_the_wing_trailing_edge(tractor: EppCase) -> None:
    (pad,) = _foam(tractor.kit, "belly_pad")
    box, layout = _bbox(pad.solid), tractor.layout
    assert box.min.X == pytest.approx(_payload(tractor).x_max, abs=GEOM_TOL_M)
    assert box.max.X == pytest.approx(layout.wing.x_le_root_m + layout.wing.root_chord_m, abs=GEOM_TOL_M)
    assert box.max.Z < 0.0 and box.center().Y == pytest.approx(0.0, abs=1e-9)
    assert box.min.Z < -layout.fuselage_diameter_m / 2 * 0.9 - 0.9 * SETTINGS.epp_belly_pad_thickness_m


# ----------------------------------------------------------------------------------- interference ---
INTERFERENCE_M3 = 1e-9  # 1 mm^3: below this two solids only touch


@pytest.mark.parametrize("case_name", ["tractor", "pusher"])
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


def test_spar_note_when_the_kit_moved_the_spar_joint(tractor: EppCase) -> None:
    """The kit widened the example's pod: the build sheet says the spar differs from sizing's; at sizing's own pod
    it says nothing."""
    (note,) = [n for n in tractor.kit.notes if "spar" in n]
    assert "kit pod's joint" in note and "sizing booked" in note
    plain = layout_from_sizing(tractor.sizing)
    spar = epp_kit.epp_spar_plan(tractor.sizing, plain, SETTINGS)
    assert epp_kit.spar_note(tractor.sizing, spar, SETTINGS) == ()


LONG_POD_M = 1.1  # the gimbal bay (4 % of the length aft of the tip) then starts aft of a 40 mm block


def test_nose_block_covers_the_nose_tip_of_a_long_pod(tractor: EppCase, pusher: EppCase) -> None:
    for case in (tractor, pusher):
        sizing = case.sizing
        long = layout_from_sizing(sizing, 0.30, case.layout.fuselage_diameter_m, LONG_POD_M,
                                  propeller_diameter_m=case.bom.cruise_propeller.diameter_m)
        gimbal = components.payload(case.bom, long)
        assert gimbal.x_min > SETTINGS.epp_nose_block_length_m  # the bay starts aft of a block-length from the tip
        nose, _ = foam_blocks(long, (gimbal, components.cruise_motor(case.bom, long)), (), (), 60.0, SETTINGS)
        box = _bbox(nose.solid)
        assert box.min.X <= 1e-6 and box.max.X == pytest.approx(gimbal.x_min, abs=GEOM_TOL_M)


def test_servo_pocket_keeps_a_web_to_the_spar_channel(tractor: EppCase) -> None:
    wing = tractor.layout.wing
    y = 0.5 * sum(AILERON_ETA) * wing.semi_span_m
    od = spar_member_at(tractor.kit.spar, y).od_m
    assert servo_pocket_web_m(wing.chord_at(y), channel_diameter_m(od, SETTINGS)) >= FOAM_CHANNEL_WALL_M
    with pytest.raises(KitUnavailable, match="servo pocket would break into the spar channel"):
        check_servo_pocket("FP-WR2", 0.05, 0.010)  # a 50 mm chord leaves no foam between them
