"""The search for the smallest flat pod whose kit really builds (pod and boom plan, Task 9), on the four Group 1
references with their contents arranged as sizing will hand them over. No design uses a flat pod before Task 13."""

import dataclasses
import math
import random
from typing import Any, Final, Optional
from unittest import mock

import build123d as bd
import pytest

pytest.importorskip("build123d")
from src.schemas.components import Payload, SelectedBOM  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components, payload_fit  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import AILERON_ETA, DEFAULT_WING_STATION, layout_from_sizing  # noqa: E402
from src.tools.aero_cad.structure import RIB_PITCH_M  # noqa: E402
from src.tools.as_built import closure, pod_growth  # noqa: E402
from src.tools.as_built.ledger import kit_ledger  # noqa: E402
from src.tools.fabrication import (boom_mounts, closure_kit, crutch, crutch_rails, fuselage_parts, hatch,  # noqa: E402
                                   kit_gate, kit_pod, wing_parts)
from src.tools.fabrication.build_kit import stiffened_spar_plan  # noqa: E402
from src.tools.fabrication.flat_box import WingBoxOffSection  # noqa: E402
from src.tools.fabrication.flat_wing_box import choose_box  # noqa: E402
from src.tools.fabrication.kit import Kit, KitUnavailable, part_solid  # noqa: E402
from src.tools.fabrication.kit_structure import STRUCTURE_CLEARANCE_M  # noqa: E402
from src.tools.fabrication.rib_outline import rect_face  # noqa: E402
from src.tools.fabrication.side_plate_tabs import TabCheck, TabReport  # noqa: E402
from src.tools.fabrication.spar_choice import wing_spar_choice  # noqa: E402
from src.tools.fabrication.tubes import TubeStock, all_refused, plate_loads  # noqa: E402
from src.tools.sizing.built_mass import BuiltMass  # noqa: E402
from src.tools.sizing.pod_contents import PodContents, best_pod, pod_for  # noqa: E402
from src.tools.sizing.pod_record import joint_record_of, sized_pod  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.tools.sizing.wing_seat import WingJoint, least_pod_width_m  # noqa: E402
from tests.pod_fixtures import FLAT_CASES, S, closed_design, contents_design, flat_kit, on_pod  # noqa: E402
from tests.reference_designs import CASES as REQUIREMENTS  # noqa: E402

# Task 13f, Fix 1: a flat pod on wheels is at least as high as its nose leg inside it (`pod_contents.pod_for`)
LEAST_HEIGHT_M: Final[float] = 0.112

CASES: Final[tuple[str, ...]] = tuple(FLAT_CASES)
POINTED_WITH_A_MOTOR: Final[tuple[str, ...]] = ("g1_hand",)
RUNWAY: Final[tuple[str, ...]] = ("g1",)  # a camera under the nose and wheels: a blunt nose
SEED: Final[int] = 9
RANDOM_CASES: Final[int] = 300
JOINT: Final[WingJoint] = WingJoint(socket_od_m=0.014, wrap_length_m=0.080, boss_m=0.003, wood_over_m=0.011)


@dataclasses.dataclass(frozen=True)
class Found:
    sizing: SizingOutput
    bom: SelectedBOM
    start: PodShape
    kit_pod: Any
    builds: int  # of a whole kit
    kit: Kit


def _on_wheels(sizing: SizingOutput, bom: SelectedBOM) -> PodShape:
    """The pod as the search starts from it on wheels: its contents' own, with the nose camera's blunt nose and the nose
    leg's height (`pod_contents.pod_for`), never smaller than sizing's. Task 17b: the fixtures' sizing gives a pointed
    pod, and this was that pod made 38 mm longer; the contents' pod now carries its blunt nose itself, 84 mm longer
    than the pointed one for g1, and the nose leg's 112 mm height."""
    return pod_for(components.pod_contents(sizing, bom), True).grown_to(sized_pod(sizing))


class _Searched(dict):
    """Each reference searched when a test first asks for it (Task 17b: one reference that cannot be searched no longer
    takes the other references' tests down with it)."""

    def __missing__(self, case: str) -> Found:
        kit_gate._refusal.cache_clear()  # its cache of refusals outlives a test: an earlier search's would count as none
        sizing, bom = contents_design(case)
        with mock.patch.object(kit_gate, "build_kit", wraps=kit_gate.build_kit) as build:
            pod = kit_pod.kit_pod(sizing, bom, S)
            builds = build.call_count
        kit = kit_gate.default_station_kit(sizing, bom, pod.pod, S)
        self[case] = Found(sizing, bom, _on_wheels(sizing, bom) if case in RUNWAY else sized_pod(sizing), pod,
                           builds, kit)
        return self[case]

    def items(self) -> Any:
        return [(case, self[case]) for case in CASES]


@pytest.fixture(scope="module")
def found() -> dict[str, Found]:
    """Each reference searched once, its whole kits counted."""
    return _Searched()


def _refused(grows: Optional[str], text: str = "a check") -> Any:
    return kit_gate.PodRefusal(text, grows)


# ------------------------------------------------------------------------------------------- the four designs ---
@pytest.mark.parametrize("case", CASES)
def test_every_kit_found_is_ready_but_for_what_no_pod_cures(found: dict[str, Found], case: str) -> None:
    """The one on wheels (g1) is ready. On the hand-launched pair the tail boom's mounts do not hold; g1_hand's motor also
    stands ahead of a firewall too small for it, and nothing checks the foam aircraft's boom in a belly landing. They
    pass every other check and say why they are not ready; the search carries the reason with the pod and builds no more
    kits for it. The GPS mast, whose place follows the lids, is the packer's question."""
    f = found[case]
    report, refusal = f.kit.side_plates, f.kit_pod.refusal
    assert report is not None and report.worst is not None and report.worst.ratio <= 1.0
    assert f.builds == 1
    assert (f.kit.nose is not None) is (case in RUNWAY) is f.kit_pod.pod.has_blunt_nose
    assert not f.kit_pod.pod.is_round and f.kit_pod.pod.length_m == f.start.length_m
    if case in RUNWAY:
        assert report.is_ready and refusal is None
        return
    assert report.fault == report.mount_fault is not None
    assert (refusal.text, refusal.grows) == (report.fault, None) and "gps" not in report.fault
    assert "the nose wheel" not in report.fault and "its nose is too weak" not in report.fault
    assert "what holds its tail boom is too weak or loose" in report.fault
    assert ("its nose does not hold the motor" in report.fault) is (case in POINTED_WITH_A_MOTOR)


@pytest.mark.parametrize(("case", "contents_mm", "width_mm"), [("g1", 111.3, 111.3), ("g1_hand", 121.9, 121.9)])
def test_the_wraps_least_width_is_taken_in_one_step(found: dict[str, Found], case: str, contents_mm: float,
                                                    width_mm: float) -> None:
    """The pod is as wide as its contents or as the wrap round the wing's joint needs, whichever is more. By hand for
    g1 (Task 17b: its joint is now a 16 mm socket with an 82.0 mm wrap): 82.0 mm, 1 mm to spare, and twice plate 3,
    boss 3, cover 1.5 and web 2 is 102.0 mm, less than its contents' 111.3 mm, so the pod keeps the contents' width and
    the wrap has more than 1 mm to spare. Task 17b re-pin (gust cap): g1_hand's wrap (22 mm socket, 93.7 mm) no longer
    sets its width either: 123.8 -> 121.9 mm, its contents'. The 1 mm at the least width itself:
    test_flat_wing_box::test_the_least_width_is_the_narrowest_that_builds."""
    f = found[case]
    assert f.start.width_m == pytest.approx(contents_mm / 1e3, abs=1e-4)
    assert f.kit_pod.pod.width_m == pytest.approx(width_mm / 1e3, abs=1e-4)
    least_m = least_pod_width_m(f.kit_pod.joint)
    assert f.kit_pod.pod.width_m == pytest.approx(max(least_m, f.start.width_m), abs=1e-6)
    inner = [part_solid(p, S).bounding_box() for p in f.kit.parts if p.label in ("WM-RT", "WM-LT")]
    gap = max(b.min.Y for b in inner) - min(b.max.Y for b in inner)
    spare_m = gap - 2 * f.kit.overwrap.lap_m  # on the parts as cut
    if least_m >= f.start.width_m:
        assert spare_m == pytest.approx(0.001, abs=1e-5)
    else:  # the 1 mm at the least width itself: test_flat_wing_box::test_the_least_width_is_the_narrowest_that_builds
        assert spare_m >= 0.001 + f.kit_pod.pod.width_m - least_m - 1e-5


@pytest.mark.parametrize("case", CASES)
def test_sizing_given_the_joint_finds_the_same_pod_as_the_kit(found: dict[str, Found], case: str) -> None:
    f = found[case]
    battery, bay = (item.size_m for item in components.sliders(f.sizing, f.bom))
    held = (PodContents(battery, bay, None, None, 0.0),)
    _, pod = best_pod(held, held, True, 1.0, least_pod_width_m(f.kit_pod.joint), 1.2e6, 1.5, 1.0)
    assert pod.width_m == pytest.approx(f.kit_pod.pod.width_m, abs=1e-6)


def test_the_least_height_on_wheels_is_the_nose_legs() -> None:
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.gear import NOSE_INSIDE_M
    assert NOSE_INSIDE_M + 2.0 * DEFAULT_FABRICATION.fuselage_cover_thickness_m == pytest.approx(LEAST_HEIGHT_M)


def test_no_pod_grows_taller_but_for_the_nose_leg_on_wheels(found: dict[str, Found]) -> None:
    """g1 (on wheels) stands at the least height its nose leg asks for; the others, by hand and with no wheels, do not
    grow. Task 17b (gust cap): g1_hand's 22 mm sleeve needs no wood under it beyond its contents' pod any more (it grew
    0.4 to 1.2 mm for it on its 24 mm sleeve); a pod too low for that wood says by how much:
    test_flat_wing_box::test_a_pod_too_low_for_the_wood_under_the_sleeve_says_by_how_much."""
    for case, f in found.items():
        grew = f.kit_pod.pod.height_m - f.start.height_m
        if f.sizing.launch_method == "runway":
            assert f.kit_pod.pod.height_m == pytest.approx(max(f.start.height_m, LEAST_HEIGHT_M), abs=1e-6), case
        else:
            assert grew == pytest.approx(0.0, abs=1e-6), (case, grew)


# g1_hand left out (Task 13e fix round 2): hand launch on a flat balsa pod is no product path
@pytest.mark.parametrize("case", [case for case in CASES if case != "g1_hand"])
def test_the_avionics_pass_under_the_tubes_at_every_station_that_builds(found: dict[str, Found], case: str) -> None:
    """Front, middle and back of the stations its box stands at: the floor is the same but for the wood under a pin
    that had to move."""
    f = found[case]
    held = on_pod(f.sizing, f.kit_pod.pod).model_copy(update={"wing_joint": joint_record_of(f.kit_pod.joint)})
    bay = kit_pod.seat_low(components.sliders(f.sizing, f.bom)[1], f.kit_pod.pod, S)
    built = 0
    for station in (0.25, 0.30, 0.35, 0.45):
        layout = layout_from_sizing(held, station, None, f.bom.cruise_propeller.diameter_m)
        try:
            spar = wing_spar_choice(held, layout, load_airfoil(layout.airfoil), S)
            box = choose_box(held, layout, spar, (), S, plate_loads(held, S)).box
        except KitUnavailable:
            continue
        floor = fuselage_parts.wing_box_floor_m(layout, spar, S, plate_loads(held, S), box=box)
        assert floor - (bay.center_m[2] + bay.size_m[2] / 2) >= STRUCTURE_CLEARANCE_M - 1e-9, station
        built += 1
    assert built >= 3


@pytest.mark.parametrize("case", CASES)
def test_the_battery_needs_a_place_beside_the_tubes_not_under_them(found: dict[str, Found], case: str) -> None:
    """It is far too tall to pass under the box, and no height is added for that: it stands behind the tubes."""
    f = found[case]
    layout = kit_gate.default_station_layout(f.sizing, f.bom, f.kit_pod.pod, S)
    battery = kit_gate.stand_in_battery(f.sizing, f.bom, layout, S)
    boxes = [part_solid(p, S).bounding_box() for p in f.kit.parts if p.label.startswith("WM-")]
    assert battery.center_m[2] + battery.size_m[2] / 2 > min(b.min.Z for b in boxes)
    for half in f.kit.overwrap_halves():
        assert not battery.x_min - 0.005 < half.start_m[0] + half.tube.od_m / 2 < battery.x_max
    start, end = layout.pod.constant_section_m
    assert start < battery.x_min and battery.x_max < end


def _mount_fault(nose: Any, kit: Kit, **changes: Any) -> Optional[str]:
    parts = {p.label: p for p in kit.parts}
    return nose.mount_fault([changes.get(label.replace("-", "_"), part) for label, part in parts.items()], S)


@pytest.mark.parametrize(("case", "firewall_mm", "gap_mm"), [("g1_hand", "9.2 x 8.5", "100")])  # Task 17b re-pin (gust cap): 9.4 x 8.6 -> 9.2 x 8.5 mm, its pod 1.9 mm narrower
def test_a_motor_the_firewall_cannot_hold_is_said_in_plain_words(found: dict[str, Found], case: str,
                                                                 firewall_mm: str, gap_mm: str) -> None:
    fault = found[case].kit.side_plates.fault
    assert fault.startswith("Do not build or fly this kit: ")
    # Task 17b re-pin (battery model): the plate MP-C 32.2 -> 39.0 mm across. It is the motor's diameter and a 2 mm rim
    # each side, at least the bolt slots' 32.2 mm (`boom_parts.motor_plate_diameter_m`): g1_hand's record on the battery
    # model (6aedc512, pinned in bf9992b0) carries a QX-MOTOR QAA2814-600KV, 35 mm, where the pin's had a 28 mm 2212
    assert f"the firewall is only {firewall_mm} mm, and the plate MP-C that holds the motor is 39.0 mm across" in fault
    assert f"the crutch starts {gap_mm} mm behind the firewall, so nothing carries the motor's pull" in fault
    assert "the motor stands 18.5 mm ahead of its plate" in fault
    assert found[case].kit.notes[0].startswith(fault)


def test_a_firewall_wide_enough_and_on_the_crutch_holds_the_motor() -> None:
    """The fixtures' g1 has a pointed nose and no camera: its firewall stands a tenth of the way back, on the crutch.
    Each half of the rule is then broken by itself. Its motor stands ahead of the nose, off the plate, and the kit says
    so."""
    from src.tools.fabrication import motor_mount  # noqa: PLC0415
    kit = flat_kit("g1", None, True).kit
    assert _mount_fault(motor_mount, kit) is None
    assert "In this kit the motor stands 75.7 mm ahead of its plate" in kit.side_plates.fault
    parts = {p.label: p for p in kit.parts}
    small = [dataclasses.replace(parts[label], outline=rect_face(-0.015, -0.015, 0.015, 0.015))
             for label in ("FW-1a", "FW-1b")]
    said = _mount_fault(motor_mount, kit, FW_1a=small[0], FW_1b=small[1]) or ""
    assert "the firewall is only 30.0 x 30.0 mm" in said and "the crutch starts" not in said
    label = next(name for name in ("C-1", "C-1a") if name in parts)
    back = dataclasses.replace(parts[label], location=bd.Location((0.004, 0.0, 0.0)) * parts[label].location)
    said = _mount_fault(motor_mount, kit, **{label.replace("-", "_"): back}) or ""
    assert "the crutch starts 4 mm behind the firewall" in said and "the firewall is only" not in said
    without = [p for p in kit.parts if p.label != "MP-C"]
    assert motor_mount.mount_fault(without, S) is None  # a motor on the tail boom


@pytest.mark.parametrize("case", CASES)
def test_the_bulkheads_step_says_what_can_be_built(found: dict[str, Found], case: str) -> None:
    note = next(n for n in found[case].kit.notes if n.startswith("Order of assembly"))
    assert "bulkheads to its ends" not in note
    box = {p.label: part_solid(p, S).bounding_box() for p in found[case].kit.parts}
    ahead = box["C-1"].min.X - box["FW-1b"].max.X
    said = f"FW-1a and FW-1b, glued face to face, stand {ahead * 1e3:.0f} mm ahead of the crutch"
    # Task 17b re-pin (closed design regenerated, 2026-12-29): g1's firewall is three sheets, FW-1a to FW-1c
    assert ("glue FW-1a, FW-1b and FW-1c together and from ahead onto the tabs" if case in RUNWAY else said) in note
    assert "The tail boom's come after the upper formers" in note
    assert "from behind push BM-2 onto the two fingers of the crutch and glue it" in note
    fixture = next(n for n in flat_kit(case).kit.notes if n.startswith("Order of assembly"))
    assert "glue FW-1a and FW-1b together and onto the crutch's front end" in fixture


# ----------------------------------------------------------------------------------- what the search hands on ---
@pytest.mark.parametrize("seed", range(12))
def test_a_battery_that_fits_its_pod_exactly_is_not_refused_for_a_rounding(monkeypatch: pytest.MonkeyPatch,
                                                                           seed: int) -> None:
    """Sizing's pod is smaller than the contents, whose own pod then holds the battery to the last digit."""
    rng = random.Random(SEED + seed)
    sizing, bom = contents_design("g1")  # Task 13g: g1, for the retired g1_vtail
    small = on_pod(sizing, PodShape.flat(0.09, 0.08, 0.5))
    sizes = {side: getattr(bom.battery, side) + rng.uniform(-0.003, 0.003)
             for side in ("length_m", "width_m", "height_m")}
    changed = bom.model_copy(update={"battery": bom.battery.model_copy(update=sizes)})
    ready = mock.Mock(side_plates=TabReport(None, None))
    monkeypatch.setattr(kit_gate, "build_kit", lambda *_, **__: ready)
    result = kit_pod.kit_pod(small, changed, S)
    assert result.refusal is None, result.refusal


def test_the_gate_builds_on_the_pod_it_is_asked_about(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[PodShape] = []
    monkeypatch.setattr(kit_gate, "default_station_kit", lambda _s, _b, pod, *_, **__: seen.append(pod) or mock.Mock(
        side_plates=TabReport(None, None)))
    sizing, bom = contents_design("g1")
    pods = [PodShape.flat(0.1234567891 + k * 1e-9, 0.1098765432, 0.7123456789) for k in range(2)]
    assert [kit_gate.pod_refusal(sizing, bom, pod, S) for pod in pods] == [None, None] and seen == pods


@pytest.mark.parametrize("grows", ["length", "width", "height", None])
def test_the_search_and_the_closure_hand_on_why_no_kit_builds(monkeypatch: pytest.MonkeyPatch,
                                                              grows: Optional[str]) -> None:
    """Whatever the kind, where no kit is cut at all. (One that is cut and not ready is booked: `test_pod_switch.py`.)"""
    refusal = _refused(grows, "the kit's own reason")
    _, result, asked = _search(monkeypatch, lambda _pod: refusal)
    assert result.refusal == refusal
    assert grows is not None or len(asked) == 1  # nothing grows for what no pod cures
    def none_is_cut(*_: object) -> None:
        raise KitUnavailable("the wood is too thin")
    monkeypatch.setattr(closure_kit, "tail_boom_choice", none_is_cut)
    sizing, bom = contents_design("g1")
    assert closure._kit_built(sizing, bom, 0.1113, S) == (None, "the kit's own reason")


@pytest.mark.parametrize(("check", "said"), [(0, "no room for its rails"), (2, "the avionics have")])
def test_sliders_that_never_fit_reach_the_closure(monkeypatch: pytest.MonkeyPatch, check: int, said: str) -> None:
    sizing, bom = contents_design("g1")
    monkeypatch.setattr(kit_pod, "_CHECKS", (kit_pod._CHECKS[check], kit_pod._CHECKS[-1]))
    if check == 0:
        monkeypatch.setattr(kit_pod, "side_too_small", lambda *_: "width")
    else:
        monkeypatch.setattr(kit_pod, "wing_box_floor_m", lambda *_, **__: -0.050)
    built, refusal = closure._kit_built(sizing, bom, 0.1113, S)
    assert built is None and said in (refusal or "")


def test_a_refusal_after_the_last_cure_is_not_lost(monkeypatch: pytest.MonkeyPatch) -> None:
    """A new check refuses every pod a little wider: the search stops after MAX_CURES, a few millimetres on, with what
    refuses the pod it ends on."""
    def refusal(pod: PodShape) -> Any:
        letters = "".join(chr(ord("a") + int(digit)) for digit in str(int(pod.width_m / 1e-4)))
        return _refused("width", f"check {letters}")
    start, result, _ = _search(monkeypatch, refusal)
    assert result.refusal == refusal(result.pod)
    grown = result.pod.width_m - start.width_m
    assert 0.0 < grown <= kit_pod.MAX_CURES * (kit_pod.POD_DIAMETER_TOLERANCE_M + 1e-4)


@pytest.mark.parametrize("case", CASES)
def test_the_battery_and_the_bay_fit_end_to_end(found: dict[str, Found], case: str) -> None:
    """The battery at the aft end of the full section, the bay a gap ahead of it: both pass the kit's own fit check. A
    pod 5 mm shorter is refused, and asks for length."""
    f = found[case]
    pod, layout = f.kit_pod.pod, kit_gate.default_station_layout(f.sizing, f.bom, f.kit_pod.pod, S)
    battery, bay = (kit_pod.seat_low(item, pod, S) for item in components.sliders(f.sizing, f.bom))
    last = battery.at_x(pod.constant_section_m[1] - 0.012 - battery.size_m[0] / 2)
    first = bay.at_x(last.x_min - 0.010 - bay.size_m[0] / 2)
    assert kit_pod.fits_kit(last, layout, S) and kit_pod.fits_kit(first, layout, S)
    bare = on_pod(f.sizing, PodShape.flat(0.09, 0.08, 0.5))
    design = kit_pod._FlatDesign(bare, f.bom, S, True)
    assert kit_pod._slider_refusal(design, pod) is None
    shorter = kit_pod._slider_refusal(design, PodShape.flat(pod.width_m, pod.height_m, pod.length_m - 0.005))
    assert shorter is not None and shorter.grows == "length" and "end to end" in shorter.text


@pytest.mark.parametrize(("side", "more_m", "grows"), [("width_m", 0.010, "width"), ("height_m", 0.012, "height"),
                                                       ("length_m", 0.130, "length")])
def test_a_battery_without_a_place_names_the_side_that_fails(side: str, more_m: float, grows: str) -> None:
    sizing, bom = contents_design("g1")
    layout = kit_gate.default_station_layout(sizing, bom, sized_pod(sizing), S)
    larger = bom.battery.model_copy(update={side: getattr(bom.battery, side) + more_m})
    with pytest.raises(KitUnavailable, match="no place beside the wing's tubes") as refused:
        kit_gate.stand_in_battery(sizing, bom.model_copy(update={"battery": larger}), layout, S)
    assert refused.value.grows == grows
    box = kit_pod.seat_low(components.sliders(sizing, bom.model_copy(update={"battery": larger}))[0], layout.pod, S)
    axis, word = {"width": (1, "wide"), "height": (2, "high"), "length": (0, "long")}[grows]
    pod_mm = 1e3 * (layout.pod.length_m, layout.pod.width_m, layout.pod.height_m)[axis]
    assert str(refused.value) == (f"the battery, {1e3 * box.size_m[axis]:.0f} mm {word}, has no place beside the wing's "
                                  f"tubes in a pod {pod_mm:.0f} mm {word}")


def test_two_flat_pods_of_one_width_are_two_states_of_the_closure() -> None:
    sizing, bom = contents_design("g1")

    def key(pod: PodShape) -> Any:
        return closure.ClosureState(sizing, bom, None, BuiltMass({}, pod, 0.11)).key
    pod = PodShape.flat(0.112, 0.103, 0.687)
    assert key(pod) == key(PodShape.flat(0.112, 0.103, 0.687))
    assert len({key(pod), key(PodShape.flat(0.112, 0.105, 0.687)), key(PodShape.flat(0.112, 0.103, 0.70))}) == 3


@pytest.mark.parametrize("is_internal", [True, False])
def test_only_the_nose_cameras_opening_may_take_the_crutchs_front(monkeypatch: pytest.MonkeyPatch,
                                                                  is_internal: bool) -> None:
    f_sizing, bom = contents_design("g1")
    pod = sized_pod(f_sizing).widened_to(0.1123)
    layout = kit_gate.default_station_layout(f_sizing, bom, pod, S)
    camera = dataclasses.replace(components.payload(bom, layout, hand_launched=True), is_internal=is_internal)
    asked: dict[str, bool] = {}
    real = crutch.plan_rails

    def record(name: str, *args: Any, may_start_behind: bool = False) -> Any:
        asked[name] = may_start_behind
        return real(name, *args, may_start_behind=True)
    monkeypatch.setattr(crutch, "plan_rails", record)
    spar = wing_spar_choice(f_sizing, layout, load_airfoil(layout.airfoil), S)
    fuselage_parts.fuselage_parts(layout, spar, (camera,), S, loads=plate_loads(f_sizing, S))
    assert asked == {"payload": not is_internal}


@pytest.mark.parametrize(("station", "is_ahead"), [(0.30, False), (0.50, True)])
def test_the_stand_in_battery_takes_the_first_place_a_hatch_can_open_over(found: dict[str, Found], station: float,
                                                                          is_ahead: bool) -> None:
    """Ahead of the wing box where that is long enough, else behind it. By hand at the back: the wrap's half, 5 mm, and
    half the battery behind the spar."""
    f = found["g1"]
    held = on_pod(f.sizing, f.kit_pod.pod).model_copy(update={"wing_joint": joint_record_of(f.kit_pod.joint)})
    layout = layout_from_sizing(held, station, None, f.bom.cruise_propeller.diameter_m)
    battery = kit_gate.stand_in_battery(held, f.bom, layout, S, [components.payload(f.bom, layout)])
    spar_x = layout.wing.x_le_root_m + 0.25 * layout.wing.root_chord_m
    assert (battery.x_max < spar_x) is is_ahead
    if not is_ahead:
        assert battery.x_min == pytest.approx(spar_x + f.kit.overwrap.od_m / 2 + 0.005, abs=5e-4)
    spar = wing_spar_choice(held, layout, load_airfoil(layout.airfoil), S)
    opened = hatch.hatches(layout, spar, (battery,), S)
    assert any(h.x0_m <= battery.x_min and battery.x_max <= h.x1_m for h in opened)
    with pytest.raises(KitUnavailable, match="no place beside the wing's tubes"):
        in_the_way = dataclasses.replace(battery, name="payload")
        there = [in_the_way.at_x(x) for x in (0.10, 0.20, 0.30, 0.40, 0.50, 0.60)]
        kit_gate.stand_in_battery(held, f.bom, layout, S, there)


@pytest.mark.parametrize("case", CASES)
def test_the_closures_kit_books_the_hatches(found: dict[str, Found], case: str) -> None:
    """The lid over the battery is in the ledger before the packer has placed a battery."""
    f = found[case]
    lid = next(p for p in f.kit.parts if p.label == "LID-1")
    assert "battery" in f.kit.hatches[0].over
    without = dataclasses.replace(f.kit, parts=tuple(p for p in f.kit.parts if p is not lid))
    with_lid, less = (kit_ledger(k, 0.0, 0.0, S)["fuselage"] for k in (f.kit, without))
    assert with_lid - less == pytest.approx(lid.area_m2 * 0.0015 * S.sheet_for("rib").density_kg_m3, rel=0.2)


def test_the_growth_for_the_wrap_is_a_flat_pods_width_and_costs_skin(monkeypatch: pytest.MonkeyPatch,
                                                                    found: dict[str, Found]) -> None:
    """g1_hand, by hand: 1.89 mm of width is 3.78 mm of outline, less what the corners round off, over the pod's length
    at the model's 0.75 and 1.54 kg/m2. Task 17b (gust cap): g1_hand's own wrap no longer widens its pod, and no
    reference's does; its joint is replaced by one whose wrap needs 1.89 mm more than its contents' width, as its own
    did."""
    f = found["g1_hand"]
    beside_m = least_pod_width_m(JOINT) - JOINT.wrap_length_m  # what stands beside the wrap
    wide = dataclasses.replace(JOINT, wrap_length_m=f.start.width_m + 0.00189 - beside_m)
    monkeypatch.setattr(kit_pod, "settled_on", lambda *_: wide)
    pod = kit_pod.kit_pod(f.sizing, f.bom, S).pod
    assert pod.width_m == pytest.approx(f.start.width_m + 0.00189, abs=kit_pod.POD_DIAMETER_TOLERANCE_M)
    built = BuiltMass({}, pod, pod.width_m)
    growth = pod_growth.overwrap_pod_growth(f.sizing, f.bom, REQUIREMENTS["g1_hand"], S, built)
    assert growth is not None
    assert (growth.pod_without_m, growth.pod_m) == (f.start.width_m, pod.width_m)
    assert growth.mass_kg == pytest.approx(2 * (pod.width_m - f.start.width_m) * pod.length_m * 0.75 * 1.54, rel=0.01)
    assert 0.0 < growth.cd0_delta < 5e-4


@pytest.mark.parametrize("fit", [True, False])
def test_a_pod_as_the_contents_leave_it_fits_the_kit_unless_the_wrap_does_not(monkeypatch: pytest.MonkeyPatch,
                                                                              fit: bool) -> None:
    """Task 17b: g1's own wrap (82 mm) now fits its contents' pod with room to spare, so the joint settled on it is
    replaced by one whose wrap needs a pod 1.1 mm wider than the contents' (on the 14 mm socket)."""
    sizing, bom = contents_design("g1")
    pod = _on_wheels(sizing, bom)
    beside_m = least_pod_width_m(JOINT) - JOINT.wrap_length_m  # what stands beside the wrap
    wide = dataclasses.replace(JOINT, wrap_length_m=pod.width_m + 0.0011 - beside_m)
    monkeypatch.setattr(kit_pod, "settled_on", lambda *_: wide)
    assert least_pod_width_m(wide) == pytest.approx(pod.width_m + 0.0011, abs=1e-9)
    assert kit_pod.pod_fits_kit(sizing, bom, pod, S, fit_overwrap=fit) is not fit
    assert kit_pod.pod_fits_kit(sizing, bom, pod.widened_to(least_pod_width_m(wide)), S, fit_overwrap=fit)


def test_the_closure_books_a_flat_kit_with_its_joint() -> None:
    """Task 17b: on g1 as the closure closed it (tests/data/closed_designs, its anchor), whose kit the app builds; the
    contents' g1 of these fixtures carries a pack arranged 174 mm long, whose tray cuts its crutch in two."""
    sizing, bom = closed_design("g1")
    anchor_m = sizing.kit_pod_anchor_m
    found_pod = kit_pod.kit_pod(sizing, bom, S, anchor_m=anchor_m)
    built, refusal = closure._kit_built(sizing, bom, anchor_m, S)
    assert refusal is None and built is not None
    assert (built.pod, built.wing_joint) == (found_pod.pod, found_pod.joint)
    booked = closure_kit.flat_closure_kit(sizing, bom, S, anchor_m).kit  # with its bay's tray
    bare_kit = kit_gate.default_station_kit(sizing, bom, found_pod.pod, S)
    ledger, bare = kit_ledger(booked, 0.0, 0.0, S), kit_ledger(bare_kit, 0.0, 0.0, S)
    assert built.items["fuselage"] == pytest.approx(ledger["fuselage"], abs=1e-9)
    assert ledger["fuselage"] > bare["fuselage"]


# ------------------------------------------------------------------------------------------- an internal payload ---
def test_a_flat_pod_is_read_as_flat_by_the_payloads_line() -> None:
    """A payload 120 mm wide and 60 long: the pod is as wide as it and its openings (35 mm), and longer by it and two
    gaps over the constant section's 0.55."""
    sizing, bom = contents_design("g1")
    camera = Payload(name="Wide", mass_kg=0.3, sensor_type="hyperspectral", mount="internal_window", power_w=5.0,
                            length_m=0.060, width_m=0.120, height_m=0.040)
    inside = bom.model_copy(update={"payload": camera, "payload_booked": None})
    base, needed = payload_fit.parts_pod_m(sizing, inside), payload_fit.needed_pod_m(sizing, inside)
    assert base == sized_pod(sizing)
    assert needed.width_m == pytest.approx(0.155) and needed.height_m >= base.height_m
    assert needed.length_m - base.length_m == pytest.approx(0.080 / 0.55, abs=1e-9)
    growth = payload_fit.payload_pod_growth(sizing, inside, REQUIREMENTS["g1"])
    assert growth is not None and growth.with_payload_m == needed
    assert growth.wetted_area_ratio == pytest.approx(needed.wetted_area_m2 / base.wetted_area_m2)
    text = payload_fit.pod_growth_text(growth, flown_by_closure=False)
    assert "inside needs 155 × 103 × 832 mm where the other parts fit the sized 111 × 103 × 687 mm pod" in text
    assert "(width ×1.39, height ×1.00, length ×1.21)" in text
    assert payload_fit.pod_growth_row_text(growth).startswith("pod ×1.39 W, ×1.21 L for it")
    assert payload_fit.payload_pod_growth(sizing, bom, REQUIREMENTS["g1"]) is None  # today's camera hangs outside


def test_a_round_pod_is_never_measured_against_a_flat_one() -> None:
    with pytest.raises(ValueError, match="no common sides"):
        payload_fit.exceeds(PodShape.round_pod(0.16, 0.8), PodShape.flat(0.11, 0.10, 0.7))


# --------------------------------------------------------------------------------- what the kit names is what grows ---
def _search(monkeypatch: pytest.MonkeyPatch, refusal: Any) -> tuple[PodShape, Any, list]:
    """g1's search with the whole kit's answer replaced by `refusal(pod)`: (start, result, pods asked)."""
    sizing, bom = contents_design("g1")
    asked: list[PodShape] = []
    monkeypatch.setattr(kit_pod, "_CHECKS", kit_pod._CHECKS[-1:])
    monkeypatch.setattr(kit_pod, "settled_on", lambda *_: JOINT)

    def answer(_sizing: Any, _bom: Any, pod: PodShape, _settings: Any, **_: Any) -> Optional[Any]:
        asked.append(pod)
        return refusal(pod)
    monkeypatch.setattr(kit_pod, "pod_refusal", answer)
    return sized_pod(sizing), kit_pod.kit_pod(sizing, bom, S), asked


@pytest.mark.parametrize(("grows", "side"), [("width", "width_m"), ("height", "height_m")])
def test_only_the_named_side_grows_and_no_further_than_it_must(monkeypatch: pytest.MonkeyPatch, grows: str,
                                                               side: str) -> None:
    rng = random.Random(SEED)
    for _ in range(RANDOM_CASES // 5):
        wanted = rng.uniform(1.0005, 1.49)
        start, result, asked = _search(monkeypatch, lambda pod: _refused(grows, f"{getattr(pod, side):.4f} m is short")
                                       if getattr(pod, side) < wanted * getattr(start_pod, side) else None)
        floor = LEAST_HEIGHT_M if side == "height_m" else 0.0  # g1 is on wheels
        short = getattr(result.pod, side) - max(wanted * getattr(start, side), floor)
        assert 0.0 <= short <= kit_pod.POD_DIAMETER_TOLERANCE_M
        other = "height_m" if side == "width_m" else "width_m"
        contents = PodContents(*(i.size_m for i in components.sliders(*contents_design("g1"))), None, None, 0.0)
        by_hand = pod_for(contents, True, min_width_m=result.pod.width_m)
        # never lower than the pod sizing gave it, nor than its nose leg on wheels
        least = max(getattr(by_hand, other), getattr(start, other), LEAST_HEIGHT_M if other == "height_m" else 0.0)
        assert getattr(result.pod, other) == pytest.approx(least, abs=1e-9)
        assert len(asked) <= 14


start_pod: Final[PodShape] = sized_pod(contents_design("g1")[0])


def test_a_shallow_tail_cone_refusal_makes_the_pod_taller(monkeypatch: pytest.MonkeyPatch) -> None:
    """The kit's own refusal of a real pod whose cone is too thin for its boom, then the search on that text."""
    sizing, bom = contents_design("g1")
    shallow = PodShape.flat(0.160, 0.040, 0.687)
    layout = layout_from_sizing(on_pod(sizing, shallow), DEFAULT_WING_STATION, None, 0.28)
    at = boom_mounts.boom_places(layout, S)
    with pytest.raises(KitUnavailable, match="BM-1: the tail cone is too thin") as refused:
        boom_mounts._cone_mount(layout, at, S)
    assert refused.value.grows == "height"
    start, result, _ = _search(monkeypatch, lambda pod: _refused(refused.value.grows, str(refused.value))
                               if pod.height_m < start_pod.height_m + 0.004 else None)
    assert result.pod.height_m > start.height_m + 0.003 and result.pod.width_m == start.width_m


def test_two_checks_that_name_different_sides_are_both_cured(monkeypatch: pytest.MonkeyPatch) -> None:
    def refusal(pod: PodShape) -> Optional[Any]:
        if pod.height_m < start_pod.height_m * 1.05:
            return _refused("height", "BM-1: too thin")
        return _refused("width", "C-1: a rail") if pod.width_m < start_pod.width_m * 1.10 else None
    start, result, _ = _search(monkeypatch, refusal)
    assert result.pod.height_m == pytest.approx(max(start.height_m * 1.05, LEAST_HEIGHT_M), abs=6e-4)
    assert result.pod.width_m == pytest.approx(start.width_m * 1.10, abs=6e-4)


def test_a_wing_box_off_the_section_never_widens_the_pod(monkeypatch: pytest.MonkeyPatch) -> None:
    """A longer pod is the balance search's to try (Task 13b): here the pod comes back as it is, after one look."""
    _, result, asked = _search(monkeypatch, lambda pod: _refused("length", "off the section"))
    assert result.pod == _on_wheels(*contents_design("g1")) and len(asked) == 1
    off = WingBoxOffSection("off", aft_m=0.6, section_end_m=0.5)
    assert off.grows == "length" == off.with_message("longer text").grows


def test_a_length_refusal_that_knows_its_length_gets_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """Task 13p: the nose's cheeks too short beside a wing box that stands with the wing at the pod's default station
    say the length at which they would reach (`nose_mount.nose_places`); the search grows the pod to it at once,
    within MAX_POD_GROWTH, and the other sides stay."""
    plain = _search(monkeypatch, lambda _pod: None)[1].pod
    wanted = plain.length_m + 0.045

    def refusal(pod: PodShape) -> Optional[Any]:
        if pod.length_m < wanted - 1e-9:
            return kit_gate.PodRefusal("the nose's side plates reach only 27 mm", "length", wanted)
        return None
    start, result, asked = _search(monkeypatch, refusal)
    assert result.refusal is None
    # asked to the whole millimetre above: a lap cured to its last micrometre was refused again by the next pass's
    # sizing, 0.01 mm short (Task 13p)
    assert result.pod.length_m == pytest.approx(math.ceil(wanted * 1e3) / 1e3, abs=1e-12)
    assert (result.pod.width_m, result.pod.height_m) == (plain.width_m, plain.height_m)
    assert len(asked) == 2  # the pod refused, then the pod cured


def test_a_length_refusal_past_the_cap_ends_the_search(monkeypatch: pytest.MonkeyPatch) -> None:
    plain = _search(monkeypatch, lambda _pod: None)[1].pod
    too_long = kit_pod.MAX_POD_GROWTH * plain.length_m + 0.01
    _, result, asked = _search(monkeypatch, lambda pod: kit_gate.PodRefusal("short", "length", too_long))
    assert result.pod == plain and len(asked) == 1 and result.refusal is not None


@pytest.mark.parametrize(("grows", "side"), [("width", "width_m"), ("height", "height_m")])
def test_growth_stops_at_the_cap_with_the_kits_own_reason(monkeypatch: pytest.MonkeyPatch, caplog: Any, grows: str,
                                                          side: str) -> None:
    """A check that no pod up to MAX_POD_GROWTH cures leaves the pod as it was, in a handful of looks."""
    with caplog.at_level("WARNING"):
        _, result, asked = _search(monkeypatch, lambda pod: _refused(grows, "342 N overloads the pin"))
    on_wheels = _on_wheels(*contents_design("g1"))
    assert result.pod == on_wheels
    assert max(getattr(pod, side) for pod in asked) == pytest.approx(kit_pod.MAX_POD_GROWTH * getattr(on_wheels, side))
    assert len(asked) <= 7 and "342 N overloads the pin" in caplog.text


def _room_under_the_box_m(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape) -> float:
    """What `kit_pod`'s bay check measures: from the bay's top to the wing box's floor at the default station."""
    layout = kit_gate.default_station_layout(sizing, bom, pod, S)
    spar = stiffened_spar_plan(sizing, layout, load_airfoil(layout.airfoil), S)
    box = choose_box(sizing, layout, spar, (), S, plate_loads(sizing, S)).box
    floor_m = fuselage_parts.wing_box_floor_m(layout, spar, S, plate_loads(sizing, S), box=box)
    bay = kit_pod.seat_low(components.sliders(sizing, bom)[1], pod, S)
    return floor_m - bay.center_m[2] - bay.size_m[2] / 2


def test_avionics_too_tall_for_the_room_under_the_box_make_the_pod_taller(monkeypatch: pytest.MonkeyPatch) -> None:
    """A bay taller by so much that it lacks 2.85 mm of the 5 mm it needs stands on the same floor, and each millimetre
    of pod gives nearly one of room. The whole kit, which has no bay in it, is not asked. Task 17b: g1_epp_hand has
    11.3 mm there now (it had 5.15 mm, and the bay was made 3 mm taller); the bay is made taller by what it has over
    5 mm, and 2.85 mm."""
    sizing, bom = contents_design("g1_epp_hand")
    monkeypatch.setattr(kit_pod, "_CHECKS", kit_pod._CHECKS[:-1])
    plain, real = kit_pod.kit_pod(sizing, bom, S).pod, components.sliders
    more_m = _room_under_the_box_m(sizing, bom, plain) - STRUCTURE_CLEARANCE_M + 0.00285
    assert more_m > 0.00285

    def taller(*design: Any) -> tuple[Any, Any]:
        battery, bay = real(*design)
        return battery, dataclasses.replace(bay, size_m=(*bay.size_m[:2], bay.size_m[2] + more_m))
    monkeypatch.setattr(components, "sliders", taller)
    pod = kit_pod.kit_pod(sizing, bom, S).pod
    assert pod.width_m == pytest.approx(plain.width_m, abs=1e-4)
    assert 0.0027 <= pod.height_m - plain.height_m <= 0.0042


def test_wider_rails_than_the_contents_pod_has_are_made_up_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """The contents' pod keeps the default stock's 11 mm beside an opening; 14 mm rails take 6 mm more pod."""
    sizing, bom = contents_design("g1")
    monkeypatch.setattr(kit_pod, "_CHECKS", kit_pod._CHECKS[:1])
    monkeypatch.setattr(kit_pod, "settled_on", lambda *_: JOINT)
    result = kit_pod.kit_pod(sizing, bom, S.model_copy(update={"crutch_rail_min_m": 0.014}))
    assert 0.0 <= result.pod.width_m - sized_pod(sizing).width_m - 0.006 <= kit_pod.POD_DIAMETER_TOLERANCE_M


def test_the_cap_follows_the_closures_anchor(monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, bom = contents_design("g1")
    seen: list[float] = []
    monkeypatch.setattr(kit_pod, "settled_on", lambda *_: JOINT)
    monkeypatch.setattr(kit_pod, "_CHECKS", kit_pod._CHECKS[-1:])
    monkeypatch.setattr(kit_pod, "pod_refusal", lambda _s, _b, pod, *_, **__: seen.append(pod.width_m)
                        or _refused("width"))
    kit_pod.kit_pod(sizing, bom, S, anchor_m=0.120)
    assert max(seen) == pytest.approx(0.180)


def test_a_wrap_wider_than_the_cap_leaves_the_pod(monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, bom = contents_design("g1")
    huge = dataclasses.replace(JOINT, wrap_length_m=0.30)
    monkeypatch.setattr(kit_pod, "settled_on", lambda *_: huge)
    assert kit_pod.kit_pod(sizing, bom, S).pod == _on_wheels(sizing, bom)


# --------------------------------------------------------------------------------------------- the refusals' sides ---
def test_a_refusal_names_the_width_unless_it_says_otherwise() -> None:
    assert KitUnavailable("no").grows == "width"
    small, large = TubeStock(od_m=0.012, id_m=0.010), TubeStock(od_m=0.014, id_m=0.012)
    both = all_refused([(small, KitUnavailable("too low", grows="height")), (large, KitUnavailable("no"))])
    assert both.grows == "height" and "other roots" in str(both)


def test_a_pod_too_low_for_its_wing_box_asks_for_height() -> None:
    """Task 17b (gust cap): g1_hand's 22 mm sleeve fits its contents' 114.7 mm height (it did not on its 24 mm one), and
    the gate never builds below sizing's own pod; the low pod is 102.0 mm high, sizing put on it, as in
    test_flat_wing_box::test_a_pod_too_low_for_the_wood_under_the_sleeve_says_by_how_much."""
    contents_sizing, bom = contents_design("g1_hand")
    low = PodShape.flat(0.1238, 0.1020, sized_pod(contents_sizing).length_m)
    sizing = on_pod(contents_sizing, low)
    refusal = kit_gate.pod_refusal(sizing, bom, low, S)
    assert refusal is not None and refusal.grows == "height" and "down to the crutch" in refusal.text
    assert kit_gate.kit_refusal(sizing, bom, low, S) == refusal.text


def test_a_battery_without_a_place_beside_the_tubes_asks_for_length() -> None:
    sizing, bom = contents_design("g1")
    long = bom.model_copy(update={"battery": bom.battery.model_copy(update={"length_m": 0.30})})
    refusal = kit_gate.pod_refusal(sizing, long, sized_pod(sizing), S)
    assert refusal is not None and refusal.grows == "length" and "beside the wing's tubes" in refusal.text


@pytest.mark.parametrize(("wanted", "is_cured"), [(1.05, True), (1.30, False)])
def test_a_part_out_of_reach_widens_the_pod_a_little_or_not_at_all(monkeypatch: pytest.MonkeyPatch, wanted: float,
                                                                   is_cured: bool) -> None:
    """On a g1 a little heavier than the reference no width lets a key turn on the wing bolts. Trying them all, a whole
    kit each, took 100 s in every pass."""
    start = sized_pod(contents_design("g1")[0])
    stuck = dataclasses.replace(_refused("width", "a key cannot turn"), most_growth=kit_gate.REACH_GROWTH)
    _, result, asked = _search(monkeypatch, lambda pod: stuck if pod.width_m < wanted * start.width_m else None)
    if is_cured:
        assert result.refusal is None and len(asked) <= 7
        assert 0.0 <= result.pod.width_m - wanted * start.width_m <= kit_pod.REACH_TOLERANCE_M
    else:
        assert result.refusal == stuck and result.pod.width_m == start.width_m and len(asked) == 2
    assert "stand-in" in kit_gate.REACH_GROWTH_BASIS and 1.0 < kit_gate.REACH_GROWTH <= 1.1


def test_parts_out_of_reach_one_after_the_other_do_not_widen_the_pod_each(monkeypatch: pytest.MonkeyPatch) -> None:
    """A heavy g1 grew from 175 to 192 mm so, and its closure took more than an hour."""
    start = sized_pod(contents_design("g1")[0])

    def next_one(pod: PodShape) -> Any:
        letter = "abcdefghijklmnopqrstuvwxyz"[int(20.0 * (pod.width_m / start.width_m - 1.0) + 1e-6)]
        return dataclasses.replace(_refused("width", f"part {letter} is stuck"), most_growth=kit_gate.REACH_GROWTH)
    _, result, asked = _search(monkeypatch, next_one)
    assert result.refusal == next_one(start) and result.pod.width_m == start.width_m and len(asked) == 2


def test_a_whole_kit_too_weak_at_any_height_is_asked_twice_not_stepped_through(monkeypatch: pytest.MonkeyPatch) -> None:
    """g1_vtail's wing bolt at 1.00 of its limit cured at no height; stepping through the heights, a whole kit each,
    took 190 s of its first pass (Task 13a fix round 2). The cap is asked first."""
    weak = dataclasses.replace(_refused("height", "the wing box is too weak"), cap_first=True)
    _, result, asked = _search(monkeypatch, lambda _pod: weak)
    assert result.refusal == weak and len(asked) == 2


def test_what_is_out_of_reach_may_widen_a_pod_a_little_and_what_is_weak_as_it_needs() -> None:
    stuck = mock.Mock(side_plates=TabReport(None, "a key cannot turn"))
    assert kit_gate.not_ready(stuck).most_growth == kit_gate.REACH_GROWTH
    weak = mock.Mock(side_plates=TabReport(TabCheck("a tab", 1.2, "a case", 1.0), "too weak"))
    assert (kit_gate.not_ready(weak).grows, kit_gate.not_ready(weak).most_growth) == ("height", None)
    assert kit_gate.not_ready(weak).cap_first and not kit_gate.not_ready(stuck).cap_first


@pytest.mark.parametrize(("ratio", "grows"), [(1.2, "height"), (0.9, "width"), (None, "width")])
def test_a_flat_kit_that_is_not_ready_counts_as_refused(monkeypatch: pytest.MonkeyPatch, ratio: Optional[float],
                                                         grows: str) -> None:
    """Too weak: a deeper wing box. Every check passes, but something is stuck: more room beside it."""
    kit = mock.Mock()
    worst = None if ratio is None else TabCheck("pin tab bearing", ratio, "lift", 95.0)
    kit.side_plates = TabReport(worst, "Do not build this kit")
    monkeypatch.setattr(kit_gate, "default_station_kit", lambda *_, **__: kit)
    sizing, bom = contents_design("g1")
    pod = PodShape.flat(0.1299, 0.1111, 0.7 + (ratio or 0.0) / 1e3)  # its own pod: the gate's answers are cached
    refusal = kit_gate.pod_refusal(sizing, bom, pod, S)
    assert refusal is not None and (refusal.text, refusal.grows) == ("Do not build this kit", grows)


# ----------------------------------------------------------------------- the servo, the camera and a slim pod ---
@pytest.mark.parametrize("case", ["g1", "g1_hand"])
def test_no_rib_of_a_flat_kit_stands_in_the_ailerons_servo(found: dict[str, Found], case: str) -> None:
    """Closed g1's servo stood on rib WR-04, which then needed a hole for its lead and is too thin for one."""
    f = found[case]
    plate = next(p for p in f.kit.parts if p.label == "WR-SV")
    box = part_solid(plate, S).bounding_box()
    ribs = [part_solid(p, S).bounding_box() for p in f.kit.parts
            if p.label.startswith("WR-0") and not p.label.endswith("A")]
    assert len(ribs) >= 4
    assert not [r for r in ribs if r.max.Y > box.min.Y and r.min.Y < box.max.Y]
    semi = f.sizing.wingspan_m / 2
    assert AILERON_ETA[0] * semi <= box.min.Y and box.max.Y <= AILERON_ETA[1] * semi


def test_the_servo_keeps_off_every_rib_whatever_the_span() -> None:
    rng = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        semi, joint = rng.uniform(0.6, 2.0), rng.uniform(0.05, 0.12)
        stations = wing_parts.panel_rib_stations(joint, semi)
        wing = mock.Mock(semi_span_m=semi)
        y = wing_parts.clear_servo_y(stations, wing, S)
        assert min(abs(y - s) for s in stations) >= 0.025 + 0.00075 - 1e-12, (semi, joint)
        assert AILERON_ETA[0] * semi <= y <= AILERON_ETA[1] * semi
        assert abs(y - wing_parts._servo_bay_y(stations, wing)) <= RIB_PITCH_M / 2


OUTLINE: Final[tuple[tuple[float, float], ...]] = ((0.018, 0.007), (0.103, 0.048), (0.172, 0.054), (0.560, 0.054))
CAMERA: Final[tuple[float, float, float, float]] = (0.022, -0.0475, 0.1175, 0.0475)


def test_a_flat_pods_crutch_may_start_behind_the_camera() -> None:
    """Beside an 85 mm camera in the nose the rails reach 8 mm only at 124 mm of pod, for 1 mm of their length. The
    crutch starts behind it instead, as it already does wherever the nose is narrower than the camera."""
    with pytest.raises(KitUnavailable, match="side rail beside the payload"):
        crutch_rails.plan_rails("payload", CAMERA, OUTLINE, 0.008, 0.005)
    plan = crutch_rails.plan_rails("payload", CAMERA, OUTLINE, 0.008, 0.005, may_start_behind=True)
    assert plan.opening == CAMERA
    assert {(round(t[0], 6), round(t[2], 6)) for t in plan.trims} == {(0.022, 0.1175)} and len(plan.trims) == 2


def test_only_the_crutchs_front_end_may_be_dropped() -> None:
    inside = (0.200, -0.0500, 0.300, 0.0500)  # rails of 4 mm, and crutch on both sides of it
    with pytest.raises(KitUnavailable, match="side rail beside the battery is 4.0 mm"):
        crutch_rails.plan_rails("battery", inside, OUTLINE, 0.008, 0.005, may_start_behind=True)


@pytest.mark.parametrize("case", ["g1"])
def test_the_crutch_as_cut_starts_right_behind_the_camera(found: dict[str, Found], case: str) -> None:
    f = found[case]
    layout = kit_gate.default_station_layout(f.sizing, f.bom, f.kit_pod.pod, S)
    camera = components.payload(f.bom, layout)
    crutch = [part_solid(p, S).bounding_box() for p in f.kit.parts if p.label in ("C-1", "C-1a")]
    first = min(part_solid(p, S).bounding_box().min.X for p in f.kit.parts if p.label == "F-01U")
    assert camera.x_max < min(b.min.X for b in crutch) <= camera.x_max + 0.0051 < first
