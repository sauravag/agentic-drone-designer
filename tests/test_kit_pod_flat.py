"""The search for the smallest flat pod whose kit really builds (pod and boom plan, Task 9), on the four Group 1
references with their contents arranged as sizing will hand them over. No design uses a flat pod before Task 13."""

import dataclasses
import random
from typing import Any, Final, Iterator, Optional
from unittest import mock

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
from src.tools.fabrication import (crutch_rails, epp_kit, fuselage_parts, hatch, kit_gate, kit_pod,  # noqa: E402
                                   wing_parts)
from src.tools.fabrication.flat_box import WingBoxOffSection  # noqa: E402
from src.tools.fabrication.flat_wing_box import choose_box  # noqa: E402
from src.tools.fabrication.kit import Kit, KitUnavailable, part_solid  # noqa: E402
from src.tools.fabrication.kit_structure import STRUCTURE_CLEARANCE_M  # noqa: E402
from src.tools.fabrication.side_plate_tabs import TabCheck, TabReport  # noqa: E402
from src.tools.fabrication.spar_choice import wing_spar_choice  # noqa: E402
from src.tools.fabrication.tubes import TubeStock, all_refused, plate_loads  # noqa: E402
from src.tools.sizing.built_mass import BuiltMass  # noqa: E402
from src.tools.sizing.pod_contents import PodContents, best_pod, pod_for  # noqa: E402
from src.tools.sizing.pod_record import joint_record_of, sized_pod  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.tools.sizing.wing_seat import WingJoint, least_pod_width_m  # noqa: E402
from tests.pod_fixtures import FLAT_CASES, S, closed_design, contents_design, on_pod  # noqa: E402
from tests.reference_designs import CASES as REQUIREMENTS  # noqa: E402

CASES: Final[tuple[str, ...]] = tuple(FLAT_CASES)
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


@pytest.fixture(scope="module", autouse=True)
def no_foam_blocks() -> Iterator[None]:
    """The foam nose block and belly pad cannot be cut for a flat pod before Task 10; nothing else is left out."""
    with mock.patch.object(epp_kit, "epp_foam", lambda *_: ((), ())):
        yield


@pytest.fixture(scope="module")
def found() -> dict[str, Found]:
    """Each reference searched once, its whole kits counted."""
    results = {}
    for case in CASES:
        sizing, bom = contents_design(case)
        with mock.patch.object(kit_gate, "build_kit", wraps=kit_gate.build_kit) as build:
            pod = kit_pod.kit_pod(sizing, bom, S)
            builds = build.call_count
        kit = kit_gate.default_station_kit(sizing, bom, pod.pod, S)
        results[case] = Found(sizing, bom, sized_pod(sizing), pod, builds, kit)
    return results


def _refused(grows: str, text: str = "a check") -> Any:
    return kit_gate.PodRefusal(text, grows)


# ------------------------------------------------------------------------------------------- the four designs ---
@pytest.mark.parametrize("case", CASES)
def test_every_kit_found_is_ready_and_took_few_builds(found: dict[str, Found], case: str) -> None:
    f = found[case]
    assert f.kit.side_plates is not None and f.kit.side_plates.is_ready, f.kit.side_plates
    assert f.builds <= 3
    assert not f.kit_pod.pod.is_round and f.kit_pod.pod.length_m == f.start.length_m


@pytest.mark.parametrize("case", ["g1_vtail"])
def test_the_search_keeps_the_contents_pod_when_the_kit_builds(found: dict[str, Found], case: str) -> None:
    f = found[case]
    assert f.kit_pod.pod == f.start and f.builds == 1
    assert (f.start.width_m, f.start.height_m) == (pytest.approx(0.1161, abs=1e-4), pytest.approx(0.1073, abs=1e-4))
    assert f.kit_pod.joint.socket_od_m == pytest.approx(0.016)


@pytest.mark.parametrize(("case", "contents_mm", "width_mm"), [("g1", 111.3, 112.2), ("g1_hand", 121.9, 123.8)])
def test_the_wraps_least_width_is_taken_in_one_step(found: dict[str, Found], case: str, contents_mm: float,
                                                    width_mm: float) -> None:
    """By hand for g1: a wrap of 92.2 mm, 1 mm to spare, and twice plate 3, boss 3, cover 1.5 and web 2."""
    f = found[case]
    assert f.start.width_m == pytest.approx(contents_mm / 1e3, abs=1e-4)
    assert f.kit_pod.pod.width_m == pytest.approx(width_mm / 1e3, abs=1e-4)
    assert f.kit_pod.pod.width_m == pytest.approx(least_pod_width_m(f.kit_pod.joint), abs=1e-6)
    inner = [part_solid(p, S).bounding_box() for p in f.kit.parts if p.label in ("WM-RT", "WM-LT")]
    gap = max(b.min.Y for b in inner) - min(b.max.Y for b in inner)
    assert gap - 2 * f.kit.overwrap.lap_m == pytest.approx(0.001, abs=1e-5)  # on the parts as cut


@pytest.mark.parametrize("case", CASES)
def test_sizing_given_the_joint_finds_the_same_pod_as_the_kit(found: dict[str, Found], case: str) -> None:
    f = found[case]
    battery, bay = (item.size_m for item in components.sliders(f.sizing, f.bom))
    held = (PodContents(battery, bay, None, None, 0.0),)
    _, pod = best_pod(held, held, True, 1.0, least_pod_width_m(f.kit_pod.joint), 1.2e6, 1.5, 1.0)
    assert pod.width_m == pytest.approx(f.kit_pod.pod.width_m, abs=1e-6)


def test_only_the_wood_under_g1_hands_sleeve_makes_a_pod_taller(found: dict[str, Found]) -> None:
    for case, f in found.items():
        grew = f.kit_pod.pod.height_m - f.start.height_m
        assert (0.0004 < grew < 0.0012) if case == "g1_hand" else grew == pytest.approx(0.0, abs=1e-6), (case, grew)


@pytest.mark.parametrize("case", CASES)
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


@pytest.mark.parametrize(("station", "is_ahead"), [(0.30, False), (0.50, True)])
def test_the_stand_in_battery_takes_the_first_place_a_hatch_can_open_over(found: dict[str, Found], station: float,
                                                                          is_ahead: bool) -> None:
    """Ahead of the wing box where that is long enough, else behind it. By hand at the back: the wrap's half, 5 mm, and
    half the battery behind the spar."""
    f = found["g1"]
    held = on_pod(f.sizing, f.kit_pod.pod).model_copy(update={"wing_joint": joint_record_of(f.kit_pod.joint)})
    layout = layout_from_sizing(held, station, None, f.bom.cruise_propeller.diameter_m)
    battery = kit_gate.stand_in_battery(held, f.bom, layout, S)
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


def test_the_growth_for_the_wrap_is_a_flat_pods_width_and_costs_skin(found: dict[str, Found]) -> None:
    """g1_hand, by hand: 1.89 mm of width is 3.78 mm of outline, less what the corners round off, over 687 mm at the
    model's 0.75 and 1.54 kg/m2."""
    f = found["g1_hand"]
    pod = f.kit_pod.pod
    built = BuiltMass({}, pod, pod.width_m)
    growth = pod_growth.overwrap_pod_growth(f.sizing, f.bom, REQUIREMENTS["g1_hand"], S, built)
    assert growth is not None
    assert (growth.pod_without_m, growth.pod_m) == (f.start.width_m, pod.width_m)
    assert growth.mass_kg == pytest.approx(2 * (pod.width_m - f.start.width_m) * pod.length_m * 0.75 * 1.54, rel=0.01)
    assert 0.0 < growth.cd0_delta < 5e-4
    v = found["g1_vtail"]
    built = BuiltMass({}, v.kit_pod.pod, v.kit_pod.pod.width_m)
    assert pod_growth.overwrap_pod_growth(v.sizing, v.bom, REQUIREMENTS["g1_vtail"], S, built) is None


@pytest.mark.parametrize("fit", [True, False])
def test_a_pod_as_the_contents_leave_it_fits_the_kit_unless_the_wrap_does_not(fit: bool) -> None:
    sizing, bom = contents_design("g1")
    assert kit_pod.pod_fits_kit(sizing, bom, sized_pod(sizing), S, fit_overwrap=fit) is not fit
    assert kit_pod.pod_fits_kit(sizing, bom, sized_pod(sizing).widened_to(0.1123), S, fit_overwrap=fit)


def test_the_closure_books_a_flat_kit_with_its_joint(found: dict[str, Found]) -> None:
    f = found["g1"]
    built, refusal = closure._kit_built(f.sizing, f.bom, f.start.width_m, S)
    assert refusal is None and built is not None
    assert (built.pod, built.wing_joint) == (f.kit_pod.pod, f.kit_pod.joint)
    ledger = kit_ledger(f.kit, 0.0, 0.0, S)
    assert built.items["fuselage"] == pytest.approx(ledger["fuselage"], abs=1e-9)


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
        short = getattr(result.pod, side) - wanted * getattr(start, side)
        assert 0.0 <= short <= kit_pod.POD_DIAMETER_TOLERANCE_M
        other = "height_m" if side == "width_m" else "width_m"
        contents = PodContents(*(i.size_m for i in components.sliders(*contents_design("g1"))), None, None, 0.0)
        by_hand = pod_for(contents, True, min_width_m=result.pod.width_m)
        least = max(getattr(by_hand, other), getattr(start, other))  # never lower than the pod sizing gave it
        assert getattr(result.pod, other) == pytest.approx(least, abs=1e-9)
        assert len(asked) <= 14


start_pod: Final[PodShape] = sized_pod(contents_design("g1")[0])


def test_a_shallow_tail_cone_refusal_makes_the_pod_taller(monkeypatch: pytest.MonkeyPatch) -> None:
    """The kit's own refusal of a real pod whose cone is too thin for its boom, then the search on that text."""
    sizing, bom = contents_design("g1")
    shallow = PodShape.flat(0.160, 0.050, 0.687)
    layout = layout_from_sizing(on_pod(sizing, shallow), DEFAULT_WING_STATION, None, 0.28)
    with pytest.raises(KitUnavailable, match="BM-1: the tail cone is too thin") as refused:
        fuselage_parts._boom_mount_stations(layout, S)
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
    assert result.pod.height_m == pytest.approx(start.height_m * 1.05, abs=6e-4)
    assert result.pod.width_m == pytest.approx(start.width_m * 1.10, abs=6e-4)


def test_a_wing_box_off_the_section_never_widens_the_pod(monkeypatch: pytest.MonkeyPatch) -> None:
    """A longer pod is the balance search's to try (Task 13b): here the pod comes back as it is, after one look."""
    start, result, asked = _search(monkeypatch, lambda pod: _refused("length", "off the section"))
    assert result.pod == start and len(asked) == 1
    off = WingBoxOffSection("off", aft_m=0.6, section_end_m=0.5)
    assert off.grows == "length" == off.with_message("longer text").grows


@pytest.mark.parametrize(("grows", "side"), [("width", "width_m"), ("height", "height_m")])
def test_growth_stops_at_the_cap_with_the_kits_own_reason(monkeypatch: pytest.MonkeyPatch, caplog: Any, grows: str,
                                                          side: str) -> None:
    """A check that no pod up to MAX_POD_GROWTH cures leaves the pod as it was, in a handful of looks."""
    with caplog.at_level("WARNING"):
        start, result, asked = _search(monkeypatch, lambda pod: _refused(grows, "342 N overloads the pin"))
    assert result.pod == start
    assert max(getattr(pod, side) for pod in asked) == pytest.approx(kit_pod.MAX_POD_GROWTH * getattr(start, side))
    assert len(asked) <= 7 and "342 N overloads the pin" in caplog.text


def test_avionics_too_tall_for_the_room_under_the_box_make_the_pod_taller(monkeypatch: pytest.MonkeyPatch) -> None:
    """g1_epp_hand has 5.15 mm there and needs 5. A bay 3 mm taller stands on the same floor, so it lacks 2.85 mm, and
    each millimetre of pod gives nearly one of room. The whole kit, which has no bay in it, is not asked."""
    sizing, bom = contents_design("g1_epp_hand")
    monkeypatch.setattr(kit_pod, "_CHECKS", kit_pod._CHECKS[:-1])
    plain, real = kit_pod.kit_pod(sizing, bom, S).pod, components.sliders

    def taller(*design: Any) -> tuple[Any, Any]:
        battery, bay = real(*design)
        return battery, dataclasses.replace(bay, size_m=(*bay.size_m[:2], bay.size_m[2] + 0.003))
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
    assert kit_pod.kit_pod(sizing, bom, S).pod == sized_pod(sizing)


# --------------------------------------------------------------------------------------------- the refusals' sides ---
def test_a_refusal_names_the_width_unless_it_says_otherwise() -> None:
    assert KitUnavailable("no").grows == "width"
    small, large = TubeStock(od_m=0.012, id_m=0.010), TubeStock(od_m=0.014, id_m=0.012)
    both = all_refused([(small, KitUnavailable("too low", grows="height")), (large, KitUnavailable("no"))])
    assert both.grows == "height" and "other roots" in str(both)


def test_a_pod_too_low_for_its_wing_box_asks_for_height() -> None:
    sizing, bom = contents_design("g1_hand")
    pod = sized_pod(sizing)
    low = PodShape.flat(0.1238, pod.height_m, pod.length_m)
    refusal = kit_gate.pod_refusal(sizing, bom, low, S)
    assert refusal is not None and refusal.grows == "height" and "down to the crutch" in refusal.text
    assert kit_gate.kit_refusal(sizing, bom, low, S) == refusal.text


def test_a_battery_without_a_place_beside_the_tubes_asks_for_length() -> None:
    sizing, bom = contents_design("g1")
    long = bom.model_copy(update={"battery": bom.battery.model_copy(update={"length_m": 0.30})})
    refusal = kit_gate.pod_refusal(sizing, long, sized_pod(sizing), S)
    assert refusal is not None and refusal.grows == "length" and "beside the wing's tubes" in refusal.text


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
    round_sizing, round_bom = closed_design("g1")  # today's round kits are delivered with their fault on the sheet
    assert kit_gate.pod_refusal(round_sizing, round_bom, PodShape.round_pod(0.1299, 0.8111), S) is None


# ----------------------------------------------------------------------- the servo, the camera and a slim pod ---
@pytest.mark.parametrize("case", ["g1", "g1_vtail", "g1_hand"])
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


def test_a_round_kits_servo_stays_where_it_was() -> None:
    sizing, bom = closed_design("g1")
    kit = kit_gate.default_station_kit(sizing, bom, PodShape.round_pod(sizing.built_pod_diameter_m,
                                                                      sizing.built_pod_length_m), S)
    plate = next(p for p in kit.parts if p.label == "WR-SV")
    assert plate.location.position.Y == pytest.approx(0.5 * sum(AILERON_ETA) * sizing.wingspan_m / 2, abs=1e-9)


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


@pytest.mark.parametrize("case", ["g1", "g1_vtail"])
def test_the_crutch_as_cut_starts_right_behind_the_camera(found: dict[str, Found], case: str) -> None:
    f = found[case]
    layout = kit_gate.default_station_layout(f.sizing, f.bom, f.kit_pod.pod, S)
    camera = components.payload(f.bom, layout)
    crutch = [part_solid(p, S).bounding_box() for p in f.kit.parts if p.label in ("C-1", "C-1a")]
    first = min(part_solid(p, S).bounding_box().min.X for p in f.kit.parts if p.label == "F-01U")
    assert camera.x_max < min(b.min.X for b in crutch) <= camera.x_max + 0.0051 < first


# ------------------------------------------------------------------------------------------------- round pods ---
# `kit_fuselage_diameter_m` of the closed designs at 07f2ada9 (task9-logs/round_base.log)
ROUND_M: Final[dict[str, float]] = {"g1": 0.16241021341621567, "g1_vtail": 0.16512392025611705}


@pytest.mark.parametrize("case", sorted(ROUND_M))
def test_a_round_sizing_still_searches_a_round_pod(case: str) -> None:
    sizing, bom = closed_design(case)
    result = kit_pod.kit_pod(sizing, bom, S, anchor_m=sizing.kit_pod_anchor_m)
    assert result.pod.is_round and result.joint is None
    assert result.pod.width_m == pytest.approx(ROUND_M[case], abs=1e-9)
    assert result.pod.length_m == components.required_fuselage_length_m(sizing, bom, result.pod.width_m)
