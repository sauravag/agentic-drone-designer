"""Task 8: the V-tail pusher kit (`build_kit` on the boom-end pusher), split out of test_fabrication_kit.py (Task 17
review, 800-line rule); shared builders are in tests/cad_helpers.py and tests/kit_helpers.py, the shared kit fixtures
in tests/conftest.py."""

import dataclasses
import json
import math
import re

import pytest

from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.clearance import prop_clearance
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.kit import (BOOM_MOTOR_WIRING_NOTE, FOLDING_PROP_NOTE,
                                       TAIL_CONE_SLOT_NOTE, Kit, KitPart, KitUnavailable,
                                       with_clearance_notes)
from src.tools.fabrication.kit_export import build_sheet_text
from src.tools.gear import GearGeometry
from tests.cad_helpers import _fitted_layout, hole_diameters, part_solid, tube_solid
from tests.cad_helpers import _placed_with_battery
from tests.kit_helpers import SETTINGS, G2_VTAIL_SOCKET_REFUSAL, USABLE_LONG_M, USABLE_SHORT_M, _assert_kit_clear


# ------------------------------------------------------------------------------ V-tail pusher kit (Task 8) ---
VTAIL_WING_STATIONS: dict[str, float] = {"g1_epp_hand": 0.45, "g2": 0.35}
ANGLE_TOL_DEG = 0.5
TOUCH_M = 1e-6  # glued faces: solids meet within this distance


@dataclasses.dataclass(frozen=True)
class VTailCase:
    sizing: object
    bom: object
    layout: object
    placed: tuple
    kit: Kit


def _vtail_placed(sizing, bom, layout, settings) -> tuple:
    return (*_placed_with_battery(sizing, bom, layout, settings), *components.vtol_motors(bom, layout))


# Before Task 6 (kit-fix) the heavier G2 V-tail (21.5 kg) failed two wing rules (the R31 pin on a 5 mm rod; reversal
# with the 1.5 mm D-box); Task 6's 6 mm rod and D-box ladder built it, on a pin hole at e/d 1.04 / 1.69 (M5). Task 7's
# sourced edge distance and pin station refuse it again; since Task 6 the gust refuses it at its socket
# (`test_g2_vtail_kit_refuses_at_its_socket`).
VTAIL_SETTINGS = {"g1_epp_hand": SETTINGS, "g2": SETTINGS}


def _vtail_layout(design, case: str):
    return _fitted_layout(*design, VTAIL_WING_STATIONS[case], with_propeller=True)


def _vtail_case(design, case: str) -> VTailCase:
    sizing, bom = design
    layout = _vtail_layout(design, case)
    placed = _vtail_placed(sizing, bom, layout, VTAIL_SETTINGS[case])
    kit = build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, VTAIL_SETTINGS[case])
    return VTailCase(sizing, bom, layout, placed, kit)


# Task 7: the G2 V-tail's kit refuses (`test_g2_vtail_kit_refuses_at_its_socket`). Task 13g: the hand-launched
# g1_epp_hand keeps the V-tail pusher kit covered (the wheeled g1_vtail is retired). Its panels are foam on a spar, so
# the built-up panels' own parts (ribs VR-01..., edge strips, film) have no kit left that builds them: no surviving
# design builds a built-up V-tail kit (g2_vtail refuses at its socket; a hand-launched built-up G1 V-tail at the
# overwrap, probe 2026-12-26). Fix round 1: those panel parts are tested on saved g2_vtail's tail parts, built by the
# tail-part builders themselves (tests/test_fabrication_vtail_panels.py).
VTAIL_CASES: list[str] = ["g1_epp_hand"]


@pytest.fixture(scope="module")
def vtail_kits(vtail_hand) -> dict[str, VTailCase]:
    return {"g1_epp_hand": _vtail_case(vtail_hand, "g1_epp_hand")}


def test_g2_vtail_kit_refuses_at_its_socket(vtail_g2):
    """Task 7 (M5; was "builds with the default rod stock" on a 6 mm pin at e/d 1.04 / 1.69): the kit refused naming
    the root doubler. Task 6 / Task 17 (was `test_g2_vtail_kit_refuses_at_its_root_doubler`): the V_C gust's
    centreline moment now refuses it earlier, at the fuselage socket of every insert root."""
    layout = _vtail_layout(vtail_g2, "g2")
    with pytest.raises(KitUnavailable) as err:
        build_kit(vtail_g2[0], layout, load_airfoil(layout.airfoil), _vtail_placed(*vtail_g2, layout, SETTINGS),
                  SETTINGS)
    assert str(err.value) == G2_VTAIL_SOCKET_REFUSAL


def _vtail_surface(layout):
    return next(t for t in layout.tail_surfaces if t.name == "vtail_pair")


def test_tractor_kit_unchanged_after_generalisation():
    """The tractor kit (parts, positions, labels, tubes) still matches its golden snapshot after the tail
    generalisation (the same gate as tests/test_layout_golden.py). Kit-fix Task 12 re-baseline: the g1 reference
    carries the tractor kit geometry again and g2 is Group 3, so its snapshot is the readable reason. Later-queue
    Task 7 (K-36, ruling L-2): g1_kit (1.75 h) builds a full kit on the 14x12 root (it refused at its wing bolt)."""
    from tests.golden import GOLDEN_DIR, _kit_text

    for case in ("g1_kit", "g1", "g2"):
        assert _kit_text(case) == (GOLDEN_DIR / case / "kit.json").read_text(), case
    # Task 6 (Task 17 re-pin): at the default knobs the V_C gust refuses g1's kit (no socket sleeves its insert roots
    # at 56 N·m), so its snapshot is the readable reason; g1_kit carries the tractor kit geometry, with root inserts.
    # Master merge: on the Raptor g1 is refused at its wing spar (y = 0.150 m) and g1_kit builds at root x1.09
    # (`reference_designs.KIT_VARIANT_KNOBS`)
    assert set(json.loads(_kit_text("g1"))) == {"no_kit"}
    assert set(json.loads(_kit_text("g1_kit"))) == {"parts", "tubes"}  # Task 7: a full kit (was {"no_kit"})


@pytest.mark.parametrize("case", VTAIL_CASES)
def test_vtail_kit_has_two_panels_at_dihedral(case, vtail_kits):
    c = vtail_kits[case]
    spars = [t for t in c.kit.tubes if t.role == "tail_spar"]
    assert sorted(t.label for t in spars) == ["TS-VL", "TS-VR"]
    gamma = _vtail_surface(c.layout).dihedral_deg
    for t in spars:
        assert math.degrees(math.atan2(abs(t.axis[2]), abs(t.axis[1]))) == pytest.approx(gamma, abs=ANGLE_TOL_DEG)
    by = {t.label: t for t in spars}
    right, left = by["TS-VR"], by["TS-VL"]
    assert right.axis[1] > 0 > left.axis[1] and right.axis[2] > 0 and left.axis[2] > 0
    assert left.start_m == pytest.approx((right.start_m[0], -right.start_m[1], right.start_m[2]), abs=1e-9)
    assert left.tube == right.tube and left.length_m == pytest.approx(right.length_m, abs=1e-9)
    labels = {p.label for p in c.kit.parts}
    assert "VR-1" in labels  # Task 13g: foam panels have no ribs (VR-01, VL-01 were the built-up g1_vtail's)
    assert not labels & {"HR-01", "HL-01", "V-01", "TM-1"}


@pytest.mark.parametrize("case", VTAIL_CASES)
def test_vtail_kit_parts_and_tubes_do_not_intersect(case, vtail_kits):
    c = vtail_kits[case]
    motor = next(p for p in c.placed if p.name == "cruise_motor")
    _assert_kit_clear(c.kit, (("cruise_motor", motor.solid()),))


def test_vtail_kit_parts_fit_the_bed(vtail_kits):
    for c in vtail_kits.values():
        for part in c.kit.parts:
            size = part.outline.bounding_box().size
            long, short = max(size.X, size.Y), min(size.X, size.Y)
            assert long <= USABLE_LONG_M + 1e-9 and short <= USABLE_SHORT_M + 1e-9, part.label


@pytest.mark.parametrize("case", VTAIL_CASES)
def test_boom_end_motor_plate_replaces_nose_plate(case, vtail_kits):
    labels = {p.label for p in vtail_kits[case].kit.parts}
    assert "MP-B" in labels and "MC-B" in labels and "MP-C" not in labels


@pytest.mark.parametrize("case", VTAIL_CASES)
def test_boom_end_motor_plate_sits_on_the_boom_end_ahead_of_the_motor(case, vtail_kits):
    """`MP-B` covers the boom's end face, on the boom axis; the `MC-B` ring clamps it on the boom just ahead."""
    c = vtail_kits[case]
    parts, boom = {p.label: p for p in c.kit.parts}, c.layout.tail_boom
    t = SETTINGS.sheet_for("plate").thickness_m
    plate, clamp = parts["MP-B"], parts["MC-B"]
    assert plate.location.position.X == pytest.approx(boom.x_end_m, abs=1e-9)
    assert clamp.location.position.X == pytest.approx(boom.x_end_m - SETTINGS.sheet_for("clamp").thickness_m,
                                                     abs=1e-9)
    for part in (plate, clamp):
        centre = part_solid(part, SETTINGS).bounding_box().center()
        assert (centre.Y, centre.Z) == pytest.approx((boom.y_m, boom.z_m), abs=1e-6), part.label
    od = next(tb for tb in c.kit.tubes if tb.label == "TB-1").tube.od_m
    assert hole_diameters(clamp.outline) == pytest.approx([od + SETTINGS.fit_clearance_m], abs=1e-9)
    motor = next(p for p in c.placed if p.name == "cruise_motor")
    assert motor.x_min >= boom.x_end_m + t - 1e-9


def test_boom_end_motor_reaching_back_into_its_plate_is_unavailable(vtail_kits):
    c = vtail_kits["g1_epp_hand"]
    motor = next(p for p in c.placed if p.name == "cruise_motor")
    forward = dataclasses.replace(motor, center_m=(c.layout.tail_boom.x_end_m, *motor.center_m[1:]))
    placed = tuple(forward if p is motor else p for p in c.placed)
    with pytest.raises(KitUnavailable, match="MP-B: the cruise motor reaches back into its mount plate"):
        build_kit(c.sizing, c.layout, load_airfoil(c.layout.airfoil), placed, SETTINGS)


# Task 6 (Task 17 re-pin): under the V_C gust saved g1's 12x10 root member and its 10x8 step take bonded inserts, so
# its build sheet carries their two bond notes (was none; task17-logs/d/saved-g1-kit-probe.log)
# Master merge: saved g1 on the Raptor at root x1.06 (conftest `kit_designs`) takes one insert pair, at its first step
# (merge-logs/g1-kits-probe.log); was the old saved g1's root and step pairs (12x10 to 148 mm, 10x8 to 96 mm)
SAVED_G1_INSERT_NOTES = (
    "Bond the 8x6 mm inserts SP-L2-I1 / SP-R2-I1 inside SP-L2 / SP-R2 from the root end to 72 mm (full-length "
    "epoxy) before the member goes in; they carry part of the bending at the step at y = 176 mm.",)


def test_boom_end_pusher_notes_the_motor_wiring(vtail_kits, g1_kit):
    assert BOOM_MOTOR_WIRING_NOTE in vtail_kits["g1_epp_hand"].kit.notes
    # the tractor's build sheet has no motor wiring note; its first is the side plates' (pod-boom plan, Task 7b)
    assert g1_kit.notes[1:] == SAVED_G1_INSERT_NOTES


def test_folding_prop_note_for_hand_launched_pusher(vtail_kits):
    c = vtail_kits["g1_epp_hand"]
    belly = prop_clearance(c.layout, GearGeometry(kind="none", contacts=(), leg_height_m=0.0), "hand")
    assert belly.needs_folding_prop
    text = build_sheet_text(with_clearance_notes(c.kit, belly.needs_folding_prop), SETTINGS, {})
    assert "Folding propeller required (belly landing)" in text
    assert BOOM_MOTOR_WIRING_NOTE in text
    assert FOLDING_PROP_NOTE not in build_sheet_text(with_clearance_notes(c.kit, False), SETTINGS, {})


def test_folding_prop_note_follows_the_flag_for_a_tractor_too(g1_kit):
    """Controller ruling (Task 6): any hand-launched aircraft whose tip is below the belly line folds its prop."""
    assert with_clearance_notes(g1_kit, True).notes[1:] == (*SAVED_G1_INSERT_NOTES, FOLDING_PROP_NOTE)
    assert with_clearance_notes(g1_kit, False) == g1_kit


@pytest.mark.parametrize("change", [{"booms": "twin"}, {"propeller": "pusher_pod"}, {"tail": "inverted_v"},
                                    {"propeller": "pusher_boom_end"}, {"tail": "v"}])
def test_unbuilt_layouts_still_get_no_kit(change, kit_designs, g1_kit_inputs, monkeypatch):
    """The kit cuts exactly two (tail, propeller, booms) combinations, the tractor's and the V-tail pusher's; any
    other, even one mixing their parts (a V-tail tractor, a conventional boom-end pusher), gets a clean refusal naming
    the layout and its parts."""
    from src.tools.fabrication import build_kit as build_kit_module

    real = build_kit_module.layout_spec
    monkeypatch.setattr(build_kit_module, "layout_spec", lambda name: dataclasses.replace(real(name), **change))
    layout, airfoil = g1_kit_inputs[0], g1_kit_inputs[1]
    spec = dataclasses.replace(real("pod_boom_tractor"), **change)
    parts = f"({spec.tail} tail, {spec.propeller} propeller, {spec.booms} booms)"
    with pytest.raises(KitUnavailable, match=re.escape(f"no parts for the Pod-and-boom tractor layout yet {parts}")):
        build_kit(kit_designs["g1"][0], layout, airfoil, (), SETTINGS)


def test_built_layout_parts_are_the_tractor_and_the_vtail_pusher():
    from src.tools.fabrication.build_kit import BUILT_LAYOUT_PARTS
    from src.tools.sizing.layouts import layout_spec

    specs = [layout_spec(name) for name in ("pod_boom_tractor", "single_boom_vtail_pusher")]
    assert BUILT_LAYOUT_PARTS == {(s.tail, s.propeller, s.booms) for s in specs}


# ------------------------------------------------------------ V-tail root inside the tail cone (M5 ruling) ---
# Task 7: the G2 V-tail's kit refuses (`test_g2_vtail_kit_refuses_at_its_socket`); the hand V-tail keeps this covered.
@pytest.mark.parametrize("case,station,in_pod", [("hand", 0.30, True), ("hand", 0.35, False)])
def test_vtail_root_block_in_the_tail_cone_clears_every_part(case, station, in_pod, request):
    """Where the V-tail root chord lies over the pod's tail cone (the skin sets its root station), VR-1, the root ribs
    and the spars clear every former, the crutch and every other kit part. At 0.30 VR-1 itself lies inside the pod (a
    blended root) and the build sheet says to slot the tail-cone covering; at 0.35 it is already aft of the pod."""
    sizing, bom = request.getfixturevalue(f"vtail_{case}")
    layout = _fitted_layout(sizing, bom, station, with_propeller=True)
    placed = _vtail_placed(sizing, bom, layout, SETTINGS)
    kit = build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, SETTINGS)
    block = next(p for p in kit.parts if p.label == "VR-1")
    assert (block.location.position.X < layout.fuselage_length_m) == in_pod
    assert (TAIL_CONE_SLOT_NOTE in kit.notes) == in_pod
    motor = next(p for p in placed if p.name == "cruise_motor")
    _assert_kit_clear(kit, (("cruise_motor", motor.solid()),))


def test_no_tail_cone_slot_note_when_the_root_block_is_aft_of_the_pod(vtail_kits):
    c = vtail_kits["g1_epp_hand"]  # station 0.45: the V-tail root is behind the pod
    block = next(p for p in c.kit.parts if p.label == "VR-1")
    assert block.location.position.X > c.layout.fuselage_length_m
    assert TAIL_CONE_SLOT_NOTE not in c.kit.notes


@pytest.mark.parametrize("label", ["VR-1", "TS-VL"])
def test_tail_root_clashing_with_a_fuselage_part_refuses_the_kit(label, vtail_kits):
    """No relief exists for the V-tail root in a former: a clash of its block, a panel rib or a panel spar makes the
    kit unavailable, naming both parts (constructed former F-9 through the item's middle)."""
    from src.tools.fabrication.build_kit import _check_tail_root_clear
    from src.tools.fabrication.formers import station_location
    from src.tools.fabrication.rib_outline import rect_face

    kit = vtail_kits["g1_epp_hand"].kit
    item = next((p for p in kit.parts if p.label == label), None)
    solid = part_solid(item, SETTINGS) if item is not None else tube_solid(next(t for t in kit.tubes
                                                                                if t.label == label))
    box = solid.bounding_box()
    former = KitPart("F-9", "former", rect_face(-1.0, -1.0, 1.0, 1.0), station_location((box.min.X + box.max.X) / 2.0))
    with pytest.raises(KitUnavailable, match=rf"{re.escape(label)}: the V-tail root inside the tail cone runs into F-9"):
        _check_tail_root_clear(((label, solid),), (former,), SETTINGS)
