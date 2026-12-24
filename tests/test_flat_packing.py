"""Packing the battery, the avionics, the camera and the GPS mast in a flat-sided pod round the wing's tubes (pod and
boom plan, Task 11a). The neutral point and the outer shape are synthetic (`cad_helpers`); no design uses a flat pod
before Task 13."""

import dataclasses
import itertools
import random
from functools import lru_cache
from pathlib import Path
from tempfile import mkdtemp
from typing import Final, Optional

import numpy as np
import pytest

pytest.importorskip("build123d")
from src.schemas.components import Payload, SelectedBOM  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import camera_fit, components, placed  # noqa: E402
from src.tools.aero_cad import mass_properties as mp  # noqa: E402
from src.tools.aero_cad.cad_packer import PackingResult, pack_layout  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout  # noqa: E402
from src.tools.aero_cad.placed import PlacedComponent, chin_payload  # noqa: E402
from src.tools.electrical.placement import AvionicsPlacementError, gps_parts  # noqa: E402
from src.tools.fabrication import kit_structure  # noqa: E402
from src.tools.fabrication.hatch import hatches  # noqa: E402
from src.tools.fabrication.joint_scene import CLASH_M3, common_m3  # noqa: E402
from src.tools.fabrication.kit import KitUnavailable, part_solid  # noqa: E402
from src.tools.fabrication.kit_structure import battery_keepouts, clear_of_structure, structure_boxes  # noqa: E402
from src.tools.fabrication.slider_fit import seat_low  # noqa: E402
from src.tools.fabrication.wing_parts import socket_axis_m  # noqa: E402
from src.tools.gear import GearGeometry  # noqa: E402
from src.tools.sizing.pod_contents import pod_for  # noqa: E402
from src.tools.sizing.pod_record import sized_pod  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.cad_helpers import _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.pod_fixtures import (FLAT_CASES, S, FlatKit, contents_design, flat_design, flat_layout,  # noqa: E402
                                solids)

SEED: Final[int] = 11
RANDOM_CASES: Final[int] = 300
STATIONS: Final[dict[str, float]] = {"g1": 0.40, "g1_vtail": 0.44, "g1_epp_hand": 0.30, "g1_hand": 0.38}
CASES: Final[tuple[str, ...]] = tuple(STATIONS)
RUNWAY: Final[tuple[str, ...]] = ("g1", "g1_vtail")


@dataclasses.dataclass(frozen=True)
class Packed:
    sizing: SizingOutput
    bom: SelectedBOM
    layout: AircraftLayout
    result: PackingResult

    def part(self, name: str) -> PlacedComponent:
        return next(c for c in self.result.components if c.name == name)

    @property
    def battery_x_m(self) -> tuple[float, float]:
        parts = [c for c in self.result.components if c.name in ("battery", "power_module")]
        return min(c.x_min for c in parts), max(c.x_max for c in parts)


def _packed(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape, station: float, np_offset: float = 0.25) -> Packed:
    design = flat_design(sizing, bom, pod, station)
    layout = flat_layout(design, bom, station)
    step = _synthetic_oml(layout, Path(mkdtemp()) / "oml.step")
    return Packed(design, bom, layout, pack_layout(design, bom, _synthetic_aero(layout, np_offset), layout, step, S))


@lru_cache(maxsize=None)
def packed(case: str, station: Optional[float] = None) -> Packed:
    """The reference with its contents arranged as sizing will hand them over, on the fixtures' pod. Packed once."""
    return _packed(*contents_design(case), _pod(case), STATIONS[case] if station is None else station)


def _pod(case: str) -> PodShape:
    """The fixtures' pod, whose sizes are rounded, and at least the one its contents need."""
    return FLAT_CASES[case].pod.grown_to(sized_pod(contents_design(case)[0]))


def _with_arm(sizing: SizingOutput, chords: float) -> SizingOutput:
    arm = chords * sizing.mean_chord_m
    tails = tuple(t.model_copy(update={"arm_m": arm}) for t in sizing.tail_surfaces)
    return sizing.model_copy(update={"tail_arm_m": arm, "tail_surfaces": tails})


# -------------------------------------------------------------------------------------------- the four designs ---
@pytest.mark.parametrize("case", CASES)
def test_a_flat_reference_packs_without_collisions(case: str) -> None:
    """Nothing overlaps, nothing pokes through the skin, and the kit is built round what was packed. Its only faults are
    the nose and the boom's end, which Task 11b builds."""
    result = packed(case).result
    assert result.interference_count == 0 and result.kit is not None, result.kit_warning
    report = result.kit.side_plates
    assert report is not None and report.worst is not None and report.worst.ratio <= 1.0
    assert report.fault == report.mount_fault and result.kit.mounts is not None
    assert result.kit.mounts.fault is None, result.kit.mounts.fault


@pytest.mark.parametrize("case", CASES)
def test_nothing_in_the_pod_shares_wood_with_the_kit(case: str) -> None:
    """Every packed part against every solid of the kit, the strap and the plywood behind a foam aircraft's belly among
    them."""
    p = packed(case)
    kit = p.result.kit
    assert kit is not None
    wood = solids(FlatKit(p.sizing, p.layout, (), kit))
    inside = [c for c in p.result.components if c.is_internal or c.name == "payload"]
    assert {c.name for c in inside} >= {"battery", "flight_controller", "payload"}
    clashes = [(c.name, label) for c in inside for label, solid in wood.items()
               if common_m3(c.solid(), solid) > CLASH_M3]
    assert clashes == []
    trays = [label for label in wood if label.startswith(("P-", "TR-"))]
    backing = [label for label in wood if label.startswith(("BP-", "BK-", "BC-"))]
    assert bool(backing) == (case == "g1_epp_hand")
    assert [(a, b) for a in trays for b in wood if b not in trays and common_m3(wood[a], wood[b]) > CLASH_M3] == []
    assert [(a, b) for a, b in itertools.combinations(trays, 2) if common_m3(wood[a], wood[b]) > CLASH_M3] == []


@pytest.mark.parametrize("case", CASES)
def test_the_battery_stands_ahead_of_or_behind_the_tubes_never_under(case: str) -> None:
    """Off the solids: 5 mm clear along the pod of the sleeve, its wrap, which leans a little, and every sheet of the
    fore former."""
    p = packed(case)
    kit, (x0, x1) = p.result.kit, p.battery_x_m
    assert kit is not None
    wood = solids(FlatKit(p.sizing, p.layout, (), kit), ("SK-", "OW-", "F-"))
    fore = kit.tabs.fore_former
    kept_off = [shape.bounding_box() for label, shape in wood.items() if label.startswith(("SK-", "OW-", fore))]
    assert len(kept_off) >= 4
    assert all(x1 + 0.005 <= box.min.X + 2e-5 or x0 >= box.max.X + 0.005 - 2e-5 for box in kept_off)


def test_the_battery_may_stand_across_the_pin_former() -> None:
    """On g1 it is the only place that balances it: the former behind the pin is cut open over it."""
    p = packed("g1")
    kit, (x0, x1) = p.result.kit, p.battery_x_m
    pin_former = next(q for q in kit.parts if q.label.startswith("F-") and q.label.endswith("Ua")
                      and abs(q.location.position.X - max(part_solid(w, S).bounding_box().max.X for w in kit.parts
                                                          if w.label == "WM-R") + 0.003) < 1e-6)
    assert x0 < pin_former.location.position.X < x1


def test_the_avionics_pass_under_the_tubes() -> None:
    """g1_hand's bay reaches under the sleeve's fore former or further on at one station at least; there it keeps 5 mm
    below the box."""
    met = []
    for case in CASES:
        p = packed(case)
        kit = p.result.kit
        bay = [c for c in p.result.components if c.name in ("flight_controller", "rc_receiver", "telemetry")]
        box = [part_solid(q, S).bounding_box() for q in kit.parts if q.label in ("WM-R", "WM-L", "WM-RT", "WM-LT")]
        low = min(b.min.Z for b in box)
        x0, x1 = min(b.min.X for b in box), max(b.max.X for b in box)
        under = [c for c in bay if c.x_max > x0 and c.x_min < x1]
        met += [case] if under else []
        assert all(c.center_m[2] + c.size_m[2] / 2 + 0.005 <= low + 1e-9 for c in under)
    assert met


def test_both_orders_are_tried() -> None:
    """A pod long enough for the battery on either side of the tubes: a neutral point far aft wants it behind them, one
    far forward ahead of them. Each time the avionics take the other place."""
    sizing, bom = contents_design("g1")
    pod, spar_x = PodShape.flat(0.1140, 0.1034, 0.900), 0.0
    found = {}
    for offset in (0.9, -0.6):
        p = _packed(sizing, bom, pod, 0.46, offset)
        assert p.result.interference_count == 0 and p.result.kit is not None, p.result.kit_warning
        spar_x = socket_axis_m(p.layout, 0.0)[0]
        found[offset] = p
    behind, ahead = found[0.9], found[-0.6]
    assert behind.battery_x_m[0] > spar_x > ahead.battery_x_m[1]
    assert behind.part("flight_controller").x_max < behind.battery_x_m[0]
    assert ahead.part("flight_controller").x_min > ahead.battery_x_m[1]


@pytest.mark.parametrize("case", CASES)
def test_the_hatch_is_over_the_packed_battery(case: str) -> None:
    p = packed(case)
    (x0, x1), hatch = p.battery_x_m, next(h for h in p.result.kit.hatches if "battery" in h.over)
    if len(hatch.over) == 1 or hatch.x1_m - hatch.x0_m < x1 - x0 + 0.005:  # not joined with the wing bolts' opening
        assert (hatch.x0_m, hatch.x1_m) == (pytest.approx(x0 - 0.002, abs=1e-6), pytest.approx(x1 + 0.002, abs=1e-6))
    assert hatch.x0_m <= x0 - 0.002 + 1e-6 and hatch.x1_m >= x1 + 0.002 - 1e-6
    assert 2 * hatch.half_width_m >= p.part("battery").size_m[1] + 0.004 - 1e-9


@pytest.mark.parametrize("case", CASES)
def test_the_gps_mast_stands_on_the_flat_top_off_wing_and_hatches(case: str) -> None:
    """10 mm off the wing's root, the camera and every lid, its foot 5 mm over the pod's top where it stands."""
    p = packed(case)
    gps, mast, wing, pod = p.part("gps"), p.part("gps_mast"), p.layout.wing, p.layout.pod
    camera = p.part("payload")
    bands = [(wing.x_le_root_m, wing.x_le_root_m + wing.root_chord_m), (camera.x_min, camera.x_max),
             *(h.lid_m for h in p.result.kit.hatches)]
    x0, x1 = min(gps.x_min, mast.x_min), max(gps.x_max, mast.x_max)
    assert all(x1 + 0.010 <= a + 1e-6 or x0 >= b + 0.010 - 1e-6 for a, b in bands)
    top = max(pod.section_at(x).half_height_m for x in (mast.x_min, mast.x_max))
    assert mast.center_m[2] - mast.size_m[2] / 2 == pytest.approx(top + 0.005, abs=1e-6)
    assert mast.x_min >= pod.breaks[0][0]


def test_a_mast_without_room_on_the_full_section_stands_on_the_taper_ahead() -> None:
    sizing, bom = contents_design("g1")
    layout = flat_layout(flat_design(sizing, bom, FLAT_CASES["g1"].pod, 0.30), bom, 0.30)
    start, end = layout.pod.constant_section_m
    mast, gps = gps_parts(bom, layout, None, [("hatch LID-1", 0.30, end)])
    assert layout.pod.breaks[0][0] < gps.x_min and gps.x_max < layout.wing.x_le_root_m and mast.center_m[0] < start
    assert mast.center_m[2] < layout.pod.height_m / 2 + 0.005 + 0.050  # lower than on the full section


def test_a_station_without_a_place_for_the_gps_says_so() -> None:
    with pytest.raises(AvionicsPlacementError, match="no clear spot on the pod top for the GPS mast") as refused:
        packed("g1", 0.52)
    assert "hatch LID-1" in str(refused.value) and "wing root" in str(refused.value)


def test_inertia_is_positive_and_iyy_grows_with_a_longer_boom() -> None:
    short, (sizing, bom) = packed("g1"), contents_design("g1")
    long = _packed(_with_arm(sizing, 4.5), bom, _pod("g1"), STATIONS["g1"])
    pitch = []
    for p in (short, long):
        ixx, iyy, izz, ixz = mp.body_inertia(p.result.mass)
        tensor = np.array([[ixx, 0.0, -ixz], [0.0, iyy, 0.0], [-ixz, 0.0, izz]])
        assert np.linalg.eigvalsh(tensor).min() > 0.0
        pitch += [iyy]
    assert long.sizing.tail_arm_m > short.sizing.tail_arm_m + 0.1 and pitch[1] > 1.2 * pitch[0]


# ------------------------------------------------------------------------------------------------- the camera ---
PLAN_POD: Final[PodShape] = PodShape.flat(0.111, 0.103, 0.687)


def _on(case: str, pod: PodShape) -> tuple[SelectedBOM, AircraftLayout]:
    sizing, bom = contents_design(case)
    layout = flat_layout(flat_design(sizing, bom, FLAT_CASES[case].pod, 0.36), bom, 0.36)
    return bom, dataclasses.replace(layout, pod=pod)


def test_a_tall_camera_hangs_below_a_runway_aircraft() -> None:
    """85 x 85 x 129 mm in a pod 103 mm high. Its middle stands at 0.04 x 687 + 42.5 = 70 mm, where the nose is 0.61 of
    the full section: half of it 31.5 mm, less 1.5 of cover and 2 of web."""
    bom, layout = _on("g1", PLAN_POD)
    camera = chin_payload(bom, layout)
    top, low = (camera.center_m[2] + s * camera.size_m[2] / 2 for s in (1, -1))
    scale = 0.9 * camera.center_m[0] / (0.15 * 0.687)
    assert camera.size_m == pytest.approx((0.085, 0.085, 0.129))
    assert top == pytest.approx(scale * 0.0515 - 0.0035, abs=1e-6) and low < -0.0515
    fit = camera_fit.camera_fit([camera], layout, GearGeometry("tricycle", (), 0.150, 0.1))
    assert fit.over_top_m == 0.0 and fit.under_belly_m == pytest.approx(-low - 0.0515)
    assert fit.ground_m == pytest.approx(0.150 + low)
    note = camera_fit.camera_note(fit)
    assert f"The camera stands {fit.under_belly_m * 1e3:.1f} mm below its belly" in note
    assert "The drag of what stands out is not counted" in note and "above the ground" in note


def test_a_hand_launched_camera_stays_flush_with_the_belly() -> None:
    """g1_hand's 129 mm camera in 115.3 mm of pod: 13.7 mm of it stand out of the top, said in words."""
    bom, layout = _on("g1_hand", PodShape.flat(0.1238, 0.1153, 0.687))
    camera = chin_payload(bom, layout, hand_launched=True)
    assert camera.center_m[2] - camera.size_m[2] / 2 == pytest.approx(-0.1153 / 2)
    note = camera_fit.camera_note(camera_fit.camera_fit([camera], layout))
    assert note.startswith("The camera stands 13.7 mm above the pod's top") and "below its belly" not in note
    for case in ("g1_epp_hand", "g1_hand"):
        p = packed(case)
        assert p.part("payload").center_m[2] - p.part("payload").size_m[2] / 2 == pytest.approx(
            -p.layout.pod.height_m / 2)
        assert p.result.camera.under_belly_m == pytest.approx(0.0, abs=1e-9)
        assert camera_fit.camera_note(p.result.camera) in p.result.kit.notes


@pytest.mark.parametrize("case", RUNWAY)
def test_the_runway_aircraft_say_how_low_their_camera_hangs(case: str) -> None:
    p = packed(case)
    assert p.result.camera.under_belly_m > 0.02 and p.result.camera.ground_m > 0.02
    assert camera_fit.camera_note(p.result.camera) in p.result.kit.notes


def test_a_camera_that_reaches_the_ground_counts_as_a_collision() -> None:
    bom, layout = _on("g1", PLAN_POD)
    fit = camera_fit.camera_fit([chin_payload(bom, layout)], layout, GearGeometry("tricycle", (), 0.080, 0.1))
    assert fit.hits_the_ground and "do not fly this design" in camera_fit.camera_note(fit)


def test_the_answer_on_the_hand_launched_camera_is_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    bom, layout = _on("g1_hand", FLAT_CASES["g1_hand"].pod)
    flush = chin_payload(bom, layout, hand_launched=True)
    monkeypatch.setattr(placed, "HAND_LAUNCHED_CAMERA_HANGS", True)
    assert chin_payload(bom, layout, hand_launched=True) == chin_payload(bom, layout) != flush


def test_a_camera_that_fits_the_nose_and_any_in_a_round_pod_stay_flush() -> None:
    rng = random.Random(SEED)
    bom, layout = _on("g1", PLAN_POD)
    for _ in range(RANDOM_CASES):
        pod = PodShape.flat(rng.uniform(0.08, 0.3), rng.uniform(0.08, 0.3), rng.uniform(0.5, 1.5))
        high = rng.uniform(0.02, 0.3)
        camera = bom.payload.model_copy(update={"height_m": high})
        tall = bom.model_copy(update={"payload": camera, "payload_booked": None})
        flat = chin_payload(tall, dataclasses.replace(layout, pod=pod))
        top, low = (flat.center_m[2] + s * high / 2 for s in (1, -1))
        inside = pod.section_at(flat.center_m[0]).half_height_m - 0.0035
        assert low <= -pod.height_m / 2 + 1e-9
        assert top == pytest.approx(min(inside, high - pod.height_m / 2), abs=1e-9)
        round_pod = PodShape.round_pod(pod.width_m, pod.length_m)
        item = chin_payload(tall, dataclasses.replace(layout, pod=round_pod))
        assert item.center_m[2] - high / 2 == pytest.approx(-round_pod.height_m / 2, abs=1e-12)
        assert camera_fit.camera_fit([item], dataclasses.replace(layout, pod=round_pod)) is None


def test_a_camera_inside_a_flat_pod_packs_and_is_held() -> None:
    """60 x 60 x 50 mm and 350 g, looking down through a window: the pod grows for it, everything packs, its tray stands
    on two formers beside the window, and the window goes through belly and former."""
    sizing, bom = contents_design("g1")
    camera = Payload(name="Window camera", mass_kg=0.35, sensor_type="hyperspectral", mount="internal_window",
                     power_w=5.0, length_m=0.060, width_m=0.060, height_m=0.050)
    inside = bom.model_copy(update={"payload": camera, "payload_booked": None})
    pod = pod_for(components.pod_contents(sizing, inside), True, min_width_m=0.114)
    p = _packed(sizing, inside, pod, 0.40)
    kit, item = p.result.kit, p.part("payload")
    assert p.result.interference_count == 0 and kit is not None and item.is_internal
    assert p.result.camera is None  # nothing stands out
    assert kit.mounts.fault is None, kit.mounts.fault
    assert {"P-payload bent along the pod", "glue of P-payload on the formers"} <= {c.name for c in kit.mounts.checks}
    window = kit.windows[0]
    assert window.x0_m == pytest.approx(item.x_min + 0.002) and window.x1_m == pytest.approx(item.x_max - 0.002)
    wood = solids(FlatKit(p.sizing, p.layout, (), kit))
    view = placed.PlacedComponent("view", "box", 0.0, (0.0559, 0.0559, 0.06), (item.center_m[0], 0.0, -0.056))
    assert [label for label, solid in wood.items() if common_m3(view.solid(), solid) > CLASH_M3] == []


# ------------------------------------------------------------------------------------- where the battery may stand ---
@pytest.mark.parametrize("case", ["g1", "g1_hand"])
def test_the_keepouts_are_where_no_hatch_opens(case: str) -> None:
    """Random places against the hatch's own refusal and the wing box's band."""
    p, rng = packed(case), random.Random(SEED)
    battery = seat_low(components.sliders(p.sizing, p.bom)[0], p.layout.pod, S)
    kept = battery_keepouts(p.result.kit, p.layout, battery, S)
    (band,), half = kept.boxes, battery.size_m[0] / 2
    wood = solids(FlatKit(p.sizing, p.layout, (), p.result.kit), ("SK-", "OW-", p.result.kit.tabs.fore_former))
    boxes = [shape.bounding_box() for shape in wood.values()]
    assert band.x1_m == pytest.approx(max(b.max.X for b in boxes) + 0.005, abs=2e-5)
    fore = max(b.max.X for label, b in zip(wood, boxes) if label.startswith("F-"))
    assert band.x0_m == pytest.approx(fore - 3 * 0.003 - 0.005, abs=1e-6)  # as if it had three sheets
    refused = 0
    for _ in range(RANDOM_CASES):
        item = battery.at_x(rng.uniform(half, p.layout.pod.length_m - half))
        if any(abs(item.center_m[0] - e) < 2e-4 for k in kept.middles for e in (k.x0_m, k.x1_m)):
            continue
        try:
            hatches(p.layout, p.result.kit.spar, (item,), S)
            opens = True
        except KitUnavailable:
            opens = False
        is_off_the_box = item.x_max <= band.x0_m or item.x_min >= band.x1_m
        assert kept.allow(item) == (opens and is_off_the_box), item.center_m[0]
        refused += not kept.allow(item)
    assert 30 < refused < 0.95 * RANDOM_CASES


def test_a_round_pod_keeps_the_battery_out_of_nothing() -> None:
    p = packed("g1")
    battery = components.sliders(p.sizing, p.bom)[0]
    layout = dataclasses.replace(p.layout, pod=PodShape.round_pod(0.16, 0.8))
    kept = battery_keepouts(p.result.kit, layout, battery, S)
    assert kept == kit_structure.BatteryKeepouts() and kept.allow(battery.at_x(0.3))


def test_the_battery_clears_the_plates_beside_it_as_ordinary_structure() -> None:
    p = packed("g1")
    battery = seat_low(components.sliders(p.sizing, p.bom)[0], p.layout.pod, S).at_x(sum(p.battery_x_m) / 2)
    assert clear_of_structure(battery, structure_boxes(p.result.kit, S))
