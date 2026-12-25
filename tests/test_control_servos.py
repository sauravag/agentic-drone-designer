"""Every moving half of a flat pod's aircraft has its own servo (pod and boom plan, Task 11c, fix round 2): from the run
set through the wiring, the masses and the shopping list to the flight controller's outputs; and a kit with a half that
nothing moves is not ready."""

import dataclasses
import math
import re
from types import SimpleNamespace
from typing import Any, Final

import pytest

pytest.importorskip("build123d")

from src.tools.aero_cad import components  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import layout_from_sizing  # noqa: E402
from src.tools.electrical import run_set, wiring  # noqa: E402
from src.tools.electrical.servo_masses import SERVO_PREFIX  # noqa: E402
from src.tools.fabrication import control_servos, flat_wing_box, servo_fit, tail_measure  # noqa: E402
from src.tools.fabrication.build_kit import build_kit  # noqa: E402
from src.tools.fabrication.kit_export import build_sheet_text  # noqa: E402
from src.tools.fabrication.nesting import nest  # noqa: E402
from src.tools.fabrication.tail_measure import tail_holds  # noqa: E402
from src.tools.flight_control import param_generator as pg  # noqa: E402
from src.tools.flight_control.control_channels import servo_outputs  # noqa: E402
from src.tools.flight_control.flight_model import build_flight_model  # noqa: E402
from tests.pod_fixtures import (FLAT_CASES, S, closed_design, contents_design, flat_design, flat_kit,  # noqa: E402
                                flat_layout)
from tests.test_flight_control import load_design  # noqa: E402
from tests.test_nose_mount import PODS, packed  # noqa: E402

CASES: Final[tuple[str, ...]] = ("g1", "g1_vtail")
FOAM: Final[tuple[Any, ...]] = tuple(SimpleNamespace(label=f"FC-{half}") for half in ("WR1", "WR2", "WL1", "VR", "VL2"))
HALVES: Final[dict[str, tuple[str, ...]]] = {"g1": ("WR", "WL", "HR", "HL", "V"), "g1_vtail": ("WR", "WL", "VR", "VL")}
OUTPUTS: Final[dict[str, dict[str, int]]] = {
    "g1": {"WR": 1, "WL": 5, "HR": 2, "HL": 6, "V": 4, "nose": 7},
    "g1_vtail": {"WR": 1, "WL": 6, "VL": 2, "VR": 4, "nose": 5}}


def test_an_elevator_has_a_servo_for_each_half_on_a_flat_pod_only() -> None:
    assert run_set.servo_names("htail", "elevator", True) == ("htail_servo",)
    assert run_set.servo_names("htail", "elevator", True, each_half=True) == ("htail_servo_left", "htail_servo_right")
    assert run_set.servo_names("vtail", "rudder", False, each_half=True) == ("vtail_servo",)
    assert "htail_servo" in wiring.servo_stations(layout_from_sizing(closed_design("g1")[0], 0.36))
    assert "htail_servo_right" in wiring.servo_stations(packed("g1").layout)


@pytest.mark.parametrize("case", CASES)
def test_each_half_s_servo_has_a_lead_a_weight_and_a_line_on_the_shopping_list(case: str) -> None:
    p = packed(case)
    leads = {run.to_part: run for run in p.result.wiring if run.to_part.endswith(("_servo", "_left", "_right"))}
    weights = {i.name.removeprefix(SERVO_PREFIX): i for i in p.result.mass_items if i.name.startswith(SERVO_PREFIX)}
    bought = {e.label: e.words for e in p.kit.extras if e.label.startswith("servo ")}
    assert set(bought) == {f"servo {name}" for name in HALVES[case]}
    assert len(weights) == len(HALVES[case]) and set(weights) == set(leads) - {"nose_servo"}
    for name, item in weights.items():
        assert item.mass_kg == pytest.approx(0.012)
        assert item.cg_m[1] * {"right": 1, "left": -1}.get(name.rsplit("_", 1)[-1], 0) >= 0.0
        output = OUTPUTS[case][control_servos.half_of(name, p.layout)]
        assert leads[name].note.startswith(f"output {output};")
    assert leads["nose_servo"].note.startswith(f"output {OUTPUTS[case]['nose']};")


@pytest.mark.parametrize("case", CASES)
def test_the_flight_controller_has_an_output_for_every_servo(case: str) -> None:
    p = packed(case)
    as_round = build_flight_model(*load_design(case))
    functions = pg.fw_servo_functions(dataclasses.replace(as_round, pod=p.layout.pod))
    assert len(pg.fw_servo_functions(as_round)) == {"g1": 4, "g1_vtail": 5}[case]  # as before
    want = {"g1": {1: 4, 2: 19, 3: 70, 4: 21, 5: 4, 6: 19, 7: 26},
            "g1_vtail": {1: 4, 2: 79, 3: 70, 4: 80, 5: 26, 6: 4}}[case]
    assert functions == {f"SERVO{n}_FUNCTION": f for n, f in want.items()}
    leads = sum(run.note.startswith("output ") for run in p.result.wiring)
    assert leads == len(want) - 1  # all but the motor's


def test_the_outputs_leave_the_lift_motors_theirs() -> None:
    found = servo_outputs(("aileron", "elevator", "rudder"), quad_motors=True, steers=True)
    assert [n for n, _ in found.values()] == [1, 2, 4, 9, 10, 11] and not {3, 5, 6, 7, 8} & {n for n, _ in found.values()}
    assert "steering" not in servo_outputs(("aileron", "elevator", "rudder"), quad_motors=False, steers=False)


@pytest.mark.parametrize("case", tuple(FLAT_CASES))
def test_every_moving_half_of_a_flat_kit_has_its_servo(case: str) -> None:
    kit = flat_kit(case).kit
    if case == "g1_epp_hand":  # these fixtures leave its foam out, and its moving parts are of foam
        kit = dataclasses.replace(kit, foam=FOAM)
    assert kit.controls is not None and kit.controls.fault is None
    moving = control_servos.moving_halves(kit)
    assert {"WR", "WL"} < moving and moving == {e.label.removeprefix("servo ") for e in kit.extras
                                               if e.label.startswith("servo ")}


@pytest.mark.parametrize("case,half,what", [("g1", "HL", "elevator"), ("g1", "V", "rudder"), ("g1", "WR", "aileron"),
                                            ("g1_vtail", "VR", "ruddervator"), ("g1_epp_hand", "WL", "aileron")])
def test_a_half_that_nothing_moves_makes_the_kit_not_ready(case: str, half: str, what: str) -> None:
    built = flat_kit(case)
    bare = dataclasses.replace(built.kit, extras=tuple(e for e in built.kit.extras if e.label != f"servo {half}"),
                               foam=FOAM if case == "g1_epp_hand" else ())
    said = control_servos.fault(bare, built.layout, S)
    assert said is not None and f"nothing moves the {what} half {half}" in said
    assert said.startswith("Do not build or fly this kit: ")


def test_g1_with_one_elevator_servo_as_it_was_is_not_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    real = run_set.servo_names
    monkeypatch.setattr(wiring, "servo_names", lambda name, control, symmetric, each_half=False: real(
        name, control, symmetric))
    kit = flat_kit.__wrapped__("g1").kit
    assert not kit.side_plates.is_ready
    assert "nothing moves the elevator half HR" in kit.side_plates.fault
    assert "nothing moves the elevator half HL" in kit.side_plates.fault


def test_a_kit_whose_servos_nobody_counted_is_not_ready() -> None:
    from src.tools.fabrication.tubes import plate_loads
    built = flat_kit("g1")
    loads = plate_loads(built.sizing, S)
    chosen = flat_wing_box.choose_box(built.sizing, built.layout, built.kit.spar, built.components, S, loads)
    bare = dataclasses.replace(built.kit, controls=None)
    report, _, _ = flat_wing_box._checked(bare, built.layout, chosen, built.components, loads, S)
    assert flat_wing_box.UNSEEN_CONTROLS in str(report.fault)


@pytest.mark.parametrize("case", CASES)
def test_the_tail_s_servo_has_room_and_a_way_for_its_lead(case: str) -> None:
    """On the root plate between the spar and the pin; its lead goes through a hole in the root rib ahead of the spar."""
    built = flat_kit(case)
    holds, _ = tail_holds(built.kit, built.layout, S)
    for at in holds:
        rib = next(p for p in built.kit.parts if p.label == f"{at.name}-01")
        boxes = [w.bounding_box() for w in rib.outline.inner_wires()]
        spar = tail_measure._hole(rib, at.spar, 0.0015)[0].X
        (hole,) = [b for b in boxes if abs(b.size.X - 0.004) < 1e-4 and b.max.X < spar - 0.004]
        plate = next(p for p in built.kit.parts if p.label == f"{at.name}-RP")
        further = plate.location.position.X - rib.location.position.X  # each has its own leading edge
        assert hole.max.X < plate.outline.bounding_box().min.X + further
        assert hole.min.X > 0.005  # behind the leading edge's strip
    if case == "g1":  # far forward the tail's root is short and its spars thin: the pin makes way for the servo
        front, _ = tail_holds(flat_kit("g1", 0.22).kit, flat_kit("g1", 0.22).layout, S)
        assert min(control_servos.room_m(at) for at in front) >= 0.0
    for at in holds:
        assert control_servos.room_m(at) >= 0.0, at.name
    crowded = dataclasses.replace(built.kit, tubes=tuple(
        dataclasses.replace(t, start_m=(t.start_m[0] - 0.014, *t.start_m[1:])) if t.label.startswith("TP-") else t
        for t in built.kit.tubes))
    assert control_servos.fault(crowded, built.layout, S) is None  # its ribs' holes no longer fit: `tail_hold` says so
    assert "1.5 mm short" in str(control_servos.room_fault(-0.0015)) and control_servos.room_fault(0.0) is None


@pytest.mark.parametrize("case", CASES)
def test_the_sheet_says_where_the_servos_go_and_which_output_they_have(case: str) -> None:
    p = packed(case)
    note = next(n for n in p.kit.notes if n.startswith("Servos:"))
    for half in HALVES[case]:
        assert re.search(rf"\b{half} \(output {OUTPUTS[case][half]}\)", note), half
    for words in ("root plate, between the spar and the pin", "shaft pointing outwards", "trailing edges rise",
                  "WR-SV", "WL-SV", f"SERVO{OUTPUTS[case]['WL']}_REVERSED"):
        assert words in note, words
    text = build_sheet_text(p.kit, S, nest(p.kit.parts, S))
    assert text.count("1 micro servo, 9 g, about") == len(HALVES[case])


@pytest.mark.parametrize("case", CASES)
def test_the_servo_s_body_and_both_ears_have_a_millimetre_on_each_side(case: str) -> None:
    """By solids: the body from the plate outwards, its two ears 16 to 18.5 mm up it, against the spar, which runs on past
    the plate and slants, and the pin, which ends a millimetre outside it."""
    built = flat_kit(case)
    holds, _ = tail_holds(built.kit, built.layout, S)
    for at in holds:
        out = at.face_m + at.sheet_m
        lean = at.spar.axis[0] / math.hypot(*at.spar.axis[1:])
        along, _ = tail_measure.crossing_m(at.spar, at.boom)
        spar_x = at.spar.start_m[0] + along * at.spar.axis[0]
        pin_x = at.pin.start_m[0]
        back = pin_x - 0.0015 - 0.001  # the body's rear end
        for up, front in ((0.0, back - 0.023), (0.024, back - 0.023), (0.016, back - 0.023 - 0.0047),
                          (0.0185, back - 0.023 - 0.0047)):
            edge = spar_x + lean * (out + up) + 0.5 * at.spar.tube.od_m * math.hypot(1.0, lean)
            assert front - edge >= 0.001 - 1e-6, (at.name, up)
        assert back + 0.0047 + 0.001 < at.surface.planform.x_le_root_m + 0.65 * at.surface.planform.root_chord_m
    assert "ears" in servo_fit.SERVO_BASIS


@pytest.mark.parametrize("case", CASES)
def test_the_ground_check_finds_a_reversed_or_swapped_tail(case: str) -> None:
    """Right rudder turns the nose right, so the air pushes the tail to the left. A fin does that with its trailing edge
    to the right. A V's right panel leans out to the right: more lift on it pushes up and left, so its edge goes down;
    the left one's goes up. Swapped leads look right in pitch, where both edges move alike."""
    note = next(n for n in packed(case).kit.notes if n.startswith("Servos:"))
    assert "right rudder stick" in note and "the nose wheel turns right" in note
    if case == "g1":
        assert "the fin's trailing edge goes right" in note and "V-tail" not in note
    else:
        assert "the right panel's trailing edge goes down and the left one's up" in note
        assert "outputs 2 and 4" in note and "swap" in note


def test_the_v_tail_s_ground_check_by_forces() -> None:
    layout = packed("g1_vtail").layout
    (tail,) = layout.tail_surfaces
    g = math.radians(tail.planform.dihedral_deg)
    normals = {1.0: (-math.sin(g), math.cos(g)), -1.0: (math.sin(g), math.cos(g))}  # (y to the right, z up) of more lift
    push = {side: -1.0 * n[0] for side, n in normals.items()}  # what each gives to the left with its edge down
    assert push[1.0] > 0.0 > push[-1.0]  # to push the tail left: the right edge down, the left one up


def test_the_sheet_and_the_parameter_file_number_a_pointed_pod_alike() -> None:
    """A pointed V-tail pod on wheels has no servo of the kit's at its nose wheel, but the controller steers one."""
    built = flat_kit("g1_vtail")
    assert not built.layout.pod.has_blunt_nose
    note = next(n for n in built.kit.notes if n.startswith("Servos:"))
    model = dataclasses.replace(build_flight_model(*load_design("g1_vtail")), pod=built.layout.pod)
    functions = pg.fw_servo_functions(model)
    left = int(re.search(r"WL \(output (\d+)\)", note).group(1))
    assert functions[f"SERVO{left}_FUNCTION"] == 4 and left == 6 and functions["SERVO5_FUNCTION"] == 26
    runs = wiring.output_numbers(built.layout, tuple(wiring.servo_stations(built.layout)), False, True)
    assert runs["aileron_servo_left"] == left
    by_hand = flat_kit("g1_epp_hand")
    assert "WL (output 5)" in next(n for n in by_hand.kit.notes if n.startswith("Servos:"))  # no wheels at all


@pytest.mark.parametrize("case", CASES)
def test_a_kit_that_lost_its_moving_parts_is_not_ready(case: str) -> None:
    built = flat_kit(case)
    bare = dataclasses.replace(built.kit, parts=tuple(p for p in built.kit.parts if not p.label.endswith("A")))
    said = control_servos.fault(bare, built.layout, S)
    assert said is not None
    for half in HALVES[case]:
        assert f"half {half}: the kit has no moving part for it" in said


# ------------------------------------------------------------------------------------- names on the sheets ---
NAME: Final[re.Pattern[str]] = re.compile(r"(?<![A-Za-z0-9])[A-Z]{1,3}-[A-Za-z0-9_]+")
NOT_PARTS: Final[frozenset[str]] = frozenset({
    "D-box", "DS-009", "JST-GH", "L-shaped", "V-tail", "CFA-005", "OW-1"})  # words, and the wrap, which is no cut part
BUSHING: Final[re.Pattern[str]] = re.compile(r"^GFM-\d{4}$")  # the maker's number


def _is_there(name: str, labels: set[str]) -> bool:
    """A part, or the parts that share its name: a former in halves (`F-01`) or in pieces (`F-04U`)."""
    pieces = re.compile(rf"^{re.escape(name)}[ab]$" if name[-1] in "UL" else rf"^{re.escape(name)}[UL][ab]?$")
    return name in labels or any(pieces.match(label) for label in labels)


@pytest.mark.parametrize("case,contents", [(case, full) for case in FLAT_CASES for full in (False, True)]
                         + [("packed g1", True), ("packed g1_vtail", True)])
def test_every_part_a_sheet_names_is_in_its_kit(case: str, contents: bool) -> None:
    """`TR-batteryF` was not."""
    if case.startswith("packed "):
        p = packed(case.removeprefix("packed "))
        kit, electrical = p.kit, wiring.electrical_section(p.result.wiring)
    else:
        kit, electrical = flat_kit(case, has_contents=contents).kit, ()
    text = build_sheet_text(kit, S, nest(kit.parts, S), electrical=electrical)
    labels = {p.label for p in (*kit.parts, *kit.tubes, *kit.linear, *kit.straps, *kit.foam, *kit.extras, *kit.hatches)}
    named = {n for n in NAME.findall(text) if n not in NOT_PARTS and not BUSHING.match(n)}
    assert len(named) > 40 and sorted(n for n in named if not _is_there(n, labels)) == []


def test_a_rib_too_thin_for_a_servos_plug_gets_a_hole_for_its_bare_wires() -> None:
    """g1 as sizing closes it with a flat pod has a wing 5 % larger than the fixtures'. Its servo stands past WR-04 then,
    which has no room for the 8 mm that a plug needs. A pod 147 mm wide used to be the search's cure."""
    base, bom = contents_design("g1")
    larger = base.model_copy(update={"wing_area_m2": base.wing_area_m2 * 1.05**2, "wingspan_m": base.wingspan_m * 1.05,
                                     "mean_chord_m": base.mean_chord_m * 1.05, "root_thickness_scale": 1.09})
    sizing = flat_design(larger, bom, PODS["g1"], 0.36)
    layout = flat_layout(sizing, bom, 0.36)
    held = (components.cruise_motor(bom, layout), components.chin_payload(bom, layout))
    kit = build_kit(sizing, layout, load_airfoil(layout.airfoil), held, S)
    ribs = {p.label: [round(1e3 * w.bounding_box().size.X, 3) for w in p.outline.inner_wires()] for p in kit.parts}
    assert 4.0 in ribs["WR-04"] and 8.0 in ribs["WR-02"] and 4.0 not in ribs["WR-02"]
    (note,) = [n for n in kit.notes if n.startswith("Servos:")]
    assert "4 mm hole in WL-04" in note and "WR-04" in note and "take the pins out of its plug" in note
    assert "4 mm hole in W" not in next(n for n in packed("g1").kit.notes if n.startswith("Servos:"))
