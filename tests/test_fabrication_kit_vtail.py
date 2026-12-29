"""Task 8: the V-tail pusher kit (`build_kit` on the boom-end pusher), split out of test_fabrication_kit.py (Task 17
review, 800-line rule); shared builders are in tests/cad_helpers.py and tests/kit_helpers.py, the shared kit fixtures
in tests/conftest.py."""

import dataclasses
import json
import math
import re
from unittest import mock

import pytest

from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.clearance import prop_clearance
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.kit import (BOOM_MOTOR_WIRING_NOTE, FOLDING_PROP_NOTE,
                                       TAIL_CONE_SLOT_NOTE, Kit, KitPart, KitUnavailable,
                                       with_clearance_notes)
from src.tools.fabrication.kit_export import build_sheet_text
from src.tools.gear import GearGeometry
from src.tools.fabrication import epp_kit
from tests.cad_helpers import hole_diameters, part_solid, tube_solid
from tests.kit_helpers import SETTINGS, USABLE_LONG_M, USABLE_SHORT_M, _assert_kit_clear


# ------------------------------------------------------------------------------ V-tail pusher kit (Task 8) ---
ANGLE_TOL_DEG = 0.5
TOUCH_M = 1e-6  # glued faces: solids meet within this distance


@dataclasses.dataclass(frozen=True)
class VTailCase:
    sizing: object
    bom: object
    layout: object
    placed: tuple
    kit: Kit


# Task 13g: the hand-launched g1_epp_hand keeps the V-tail pusher kit covered (the wheeled g1_vtail is retired). Its
# panels are foam on a spar; the built-up panels' own parts were tested on the tail-part builders, on saved g2_vtail's
# round record (tests/test_fabrication_vtail_panels.py, gone with the round kit: every V-tail pusher keeps a round pod
# and gets no kit). Task 16: a hand-launched design keeps a round pod and gets no kit, so the
# V-tail pusher kit is g1_epp_hand's on its flat test pod (`pod_fixtures.flat_kit`: at its balanced station 0.40, with
# its motor, battery and avionics bay; its foam blocks left out, as in every flat fixture). Its root block stands aft
# of that pod. The G2 V-tail (lift booms) keeps a round pod and gets no kit before its socket is looked at
# (`test_g2_vtail_kit_refuses_at_its_socket` went; the refusal: test_round_pod_no_kit.py).
VTAIL_CASES: list[str] = ["g1_epp_hand"]


@pytest.fixture(scope="module")
def vtail_kits() -> dict[str, VTailCase]:
    from tests.pod_fixtures import closed_design, flat_kit  # noqa: PLC0415

    built = flat_kit("g1_epp_hand", None, True)
    return {"g1_epp_hand": VTailCase(built.sizing, closed_design("g1_epp_hand")[1], built.layout, built.components,
                                     built.kit)}


def _vtail_surface(layout):
    return next(t for t in layout.tail_surfaces if t.name == "vtail_pair")


def test_tractor_kit_unchanged_after_generalisation():
    """The tractor kit (parts, positions, labels, tubes) still matches its golden snapshot after the tail
    generalisation (the same gate as tests/test_layout_golden.py). Kit-fix Task 12 re-baseline: the g1 reference
    carries the tractor kit geometry again and g2 is Group 3, so its snapshot is the readable reason. Later-queue
    Task 7 (K-36, ruling L-2): g1_kit (1.75 h) builds a full kit on the 14x12 root (it refused at its wing bolt)."""
    from tests.golden import GOLDEN_DIR, _kit_text

    # Task 16 re-pin (flat kit): g1 closes with a flat kit that is ready, and carries the tractor kit geometry itself;
    # the g1_kit variant's snapshot is retired with the stored references' regeneration; g2 (lift booms) keeps a round
    # pod, so its snapshot is the round pod's refusal (was: g1 refused at its wing spar, g1_kit a full kit)
    for case in ("g1", "g2"):
        assert _kit_text(case) == (GOLDEN_DIR / case / "kit.json").read_text(), case
    assert set(json.loads(_kit_text("g1"))) == {"parts", "ready", "tubes"}
    assert set(json.loads(_kit_text("g2"))) == {"no_kit"}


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
    with mock.patch.object(epp_kit, "epp_foam", lambda *_: ((), ())), \
            pytest.raises(KitUnavailable, match="MP-B: the cruise motor reaches back into its mount plate"):
        build_kit(c.sizing, c.layout, load_airfoil(c.layout.airfoil), placed, SETTINGS)


def test_boom_end_pusher_notes_the_motor_wiring(vtail_kits, g1_kit):
    assert BOOM_MOTOR_WIRING_NOTE in vtail_kits["g1_epp_hand"].kit.notes
    # the tractor's build sheet has no motor wiring note (Task 16: on g1's flat kit, whose notes are its flat kit's;
    # was the round saved g1's, its side plates' note and its insert's bond note, compared whole)
    assert BOOM_MOTOR_WIRING_NOTE not in g1_kit.notes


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
    # Task 16: on g1's flat kit, the note added last to its own notes (was the round saved g1's notes, written out)
    assert with_clearance_notes(g1_kit, True).notes == (*g1_kit.notes, FOLDING_PROP_NOTE)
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


# Task 16: a V-tail root block inside the round pod's tail cone (and the slot in its covering) went with the round
# kit: on the flat test pod the root block stands aft of the pod at every station it builds at (0.30 and 0.40); kept:
# test_no_tail_cone_slot_note_when_the_root_block_is_aft_of_the_pod, test_vtail_kit_parts_and_tubes_do_not_intersect,
# test_tail_root_clashing_with_a_fuselage_part_refuses_the_kit


def test_no_tail_cone_slot_note_when_the_root_block_is_aft_of_the_pod(vtail_kits):
    c = vtail_kits["g1_epp_hand"]  # Task 16: the flat test pod at 0.40 (was the round pod at 0.45): behind the pod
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
