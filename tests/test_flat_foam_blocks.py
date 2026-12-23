"""The foam aircraft's crushable belly pad and nose block on a flat-sided pod (pod and boom plan, Task 10): the impact
rules on a flat belly, and the blocks of the real g1_epp_hand kit on the pod the search finds for it. No design uses a
flat pod before Task 13."""

import dataclasses
import inspect
import math
import random
from functools import lru_cache
from typing import Final, Optional
from unittest import mock

import build123d as bd
import pytest

pytest.importorskip("build123d")
from src.schemas.payload_catalog import payload_spec  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.belly_landing import pad_crushed_volume_m3  # noqa: E402
from src.tools.aero_cad.components import PlacedComponent, cruise_motor  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout  # noqa: E402
from src.tools.aero_cad.placed import chin_payload, internal_payload_box  # noqa: E402
from src.tools.fabrication import epp_kit, foam_checks, foam_parts, kit_gate, skin  # noqa: E402
from src.tools.fabrication.belly_window import belly_windows, view_columns  # noqa: E402
from src.tools.fabrication.build_kit import build_kit  # noqa: E402
from src.tools.fabrication.foam_export import foam_sections  # noqa: E402
from src.tools.fabrication.kit import FoamPart, Kit, KitUnavailable, part_solid  # noqa: E402
from src.tools.fabrication.kit_pod import kit_pod  # noqa: E402
from src.tools.fabrication.skin import pod_solid  # noqa: E402
from src.tools.sizing.epp_mass import epp_block_mass_kg, epp_block_sizes  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.tools.structures.foam_impact import (nose_frontal_area_m2, pad_width_m, sizing_nose_length_m,  # noqa: E402
                                              sizing_pad_thickness_m)
from tests.pod_fixtures import (S, FlatKit, common_m3, contents, contents_design, flat_design,  # noqa: E402
                                flat_layout, solids)

SEED: Final[int] = 10
RANDOM_CASES: Final[int] = 300
CLASH_M3: Final[float] = 1e-10
CASE: Final[str] = "g1_epp_hand"
# (wing station, tail arm in wing chords; None: the design's own 2.07): front, middle, as far back as the tail lets it
# with its battery and avionics in, and where it should balance, which takes a shorter arm.
PLACES: Final[tuple[tuple[float, Optional[float]], ...]] = ((0.17, None), (0.30, None), (0.38, None), (0.41, 2.0))
LOADED: Final[float] = 0.38
PLAN_POD: Final[PodShape] = PodShape.flat(0.1107, 0.1021, 0.643)
ALLOW_PA: Final[float] = 3e5


# --------------------------------------------------------------------------------------------- the impact rules ---
def test_a_flat_pad_touches_over_its_whole_width_at_once() -> None:
    """58 mm wide and 0.30 m long, level, crushed by 10 mm: a plain slab of foam. A round belly touches along a line
    first, so it crushes less."""
    line = ((0.10, -0.071), (0.40, -0.071))
    section = PodShape.flat(0.116, 0.107, 0.7).full_section
    flat = pad_crushed_volume_m3(line, 0.058, 0.010, attitude_deg=0.0, section=section)
    assert flat == pytest.approx(0.30 * 0.058 * 0.010, rel=1e-9)
    assert pad_crushed_volume_m3(line, 0.058, 0.010, attitude_deg=0.0) < 0.95 * flat


def test_a_flat_pad_nose_up_crushes_a_wedge() -> None:
    """At 5 degrees the pad's back end touches first: the crushed foam is a wedge, width x stroke^2 / (2 sin 5)."""
    line = ((0.10, -0.071), (0.40, -0.071))
    section = PodShape.flat(0.116, 0.107, 0.7).full_section
    wedge = 0.058 * 0.010**2 / (2.0 * math.sin(math.radians(5.0)))
    assert pad_crushed_volume_m3(line, 0.058, 0.010, section=section) == pytest.approx(wedge, rel=2e-3)


def test_a_flat_pad_is_no_wider_than_the_flat_between_the_corners() -> None:
    line = ((0.10, -0.071), (0.40, -0.071))
    square = PodShape.flat(0.116, 0.107, 0.7).full_section
    flat_m = 2.0 * (square.half_width_m - square.corner_radius_m)
    wide = pad_crushed_volume_m3(line, 0.5, 0.010, attitude_deg=0.0, section=square)
    assert wide == pytest.approx(0.30 * flat_m * 0.010, rel=1e-9)
    assert pad_width_m(PodShape.flat(0.116, 0.107, 0.7)) == pytest.approx(0.058)
    assert pad_width_m(PodShape(0.116, 0.107, 0.050, 0.7)) == pytest.approx(0.116 - 0.100)  # hardly any flat left
    assert pad_width_m(PodShape.round_pod(0.178, 0.858)) == 0.5 * 0.178


def test_random_flat_pads_crush_what_their_solids_lose() -> None:
    """Random pads over the pod's breaks, windows in them: the volume by hand, strip by strip along the pad."""
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        pod = PodShape.flat(rnd.uniform(0.08, 0.3), rnd.uniform(0.08, 0.3), rnd.uniform(0.5, 1.5))
        t, pitch = rnd.uniform(0.015, 0.04), math.radians(rnd.uniform(1.0, 9.0))
        x0, x1 = rnd.uniform(0.15, 0.3) * pod.length_m, rnd.uniform(0.5, 0.79) * pod.length_m
        stations = [x0, *(f * pod.length_m for f in (0.15, 0.25, 0.80) if x0 < f * pod.length_m < x1), x1]
        line = tuple((x, -(pod.section_at(x).half_height_m + t)) for x in stations)
        w = 0.5 * pod.width_m
        hole = (x1 - 0.05, x1 - 0.02, rnd.uniform(-0.2, 0.2) * w, rnd.uniform(0.1, 0.3) * w)

        holes = (hole,) if rnd.random() < 0.5 else ()

        def height(x: float) -> float:
            return -(pod.section_at(x).half_height_m + t) * math.cos(pitch) - x * math.sin(pitch)
        n = 4000
        xs = [x0 + (k + 0.5) / n * (x1 - x0) for k in range(n)]
        low = height(x1) if height(x1) < height(x0) else height(x0)
        cut = [w - (2 * hole[3] if holes and hole[0] <= x <= hole[1] else 0.0) for x in xs]
        # the crush is measured upright; a strip is as long as its stretch of the pod's axis
        by_hand = sum(max(0.0, low + 0.5 * t - height(x)) * c for x, c in zip(xs, cut)) * (x1 - x0) / n
        got = pad_crushed_volume_m3(line, w, 0.5 * t, math.degrees(pitch), holes, section=pod.full_section)
        # the code takes 40 strips to a stretch of the pad, and a window's ends fall between two of them
        assert got == pytest.approx(by_hand, rel=0.12 if holes else 0.05), (pod, t, pitch, holes)


def test_a_round_pad_is_unchanged() -> None:
    """Pinned on f4483432, before the flat pad: to the last bit."""
    assert pad_crushed_volume_m3(((0.14, -0.095), (0.52, -0.095)), 0.095, 0.0075) == 1.2883439865484336e-05
    assert pad_crushed_volume_m3(((0.03, -0.06), (0.12, -0.1), (0.52, -0.105)), 0.08, 0.01,
                                 holes=((0.4, 0.5, 0.0, 0.03),)) == 1.0742007595493035e-05
    for mass, length, d, pad_end, pad, pusher, tractor in ((3.8, 0.858, 0.178, 0.55, 0.025, 0.040, 0.095),
                                                           (2.0, 0.8, 0.114, 0.55, 0.0175, 0.040, 0.115),
                                                           (4.4, 0.7, 0.13, 0.5, 0.025, 0.045, 0.150)):
        pod = PodShape.round_pod(d, length)
        t = sizing_pad_thickness_m(mass, pod, pad_end, 0.015, ALLOW_PA)
        assert t == pytest.approx(pad, abs=1e-12)
        assert sizing_nose_length_m(mass, 8.5, pod, t, True, 0.040, ALLOW_PA) == pytest.approx(pusher, abs=1e-12)
        assert sizing_nose_length_m(mass, 8.5, pod, t, False, 0.040, ALLOW_PA) == pytest.approx(tractor, abs=1e-12)


def test_the_pusher_nose_block_is_the_pods_rounded_rectangle() -> None:
    """The section grown by the pad all round, its corners too; a tractor's bumper goes down to the pad's line."""
    t, pod = 0.020, PLAN_POD
    corner = 0.125 * 0.1021 + t
    area = (0.1107 + 2 * t) * (0.1021 + 2 * t) - (4 - math.pi) * corner**2
    assert nose_frontal_area_m2(pod, t, is_pusher=True) == pytest.approx(area, rel=1e-12)
    assert nose_frontal_area_m2(pod, t, is_pusher=False) == pytest.approx(0.05535 * (0.05105 + t), rel=1e-12)


def test_a_round_pods_nose_block_is_unchanged() -> None:
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        d, t = rnd.uniform(0.06, 0.9), rnd.uniform(0.01, 0.05)
        reach = d / 2.0 + t
        assert nose_frontal_area_m2(PodShape.round_pod(d, 1.0), t, True) == math.pi * reach**2
        assert nose_frontal_area_m2(PodShape.round_pod(d, 1.0), t, False) == 0.5 * d * reach


def test_the_profiles_breaks_have_one_owner() -> None:
    """The pad, sizing's belly line and the pod's skin all ask `PodShape` where the skin turns."""
    pod = PLAN_POD
    assert pod.breaks == tuple((f * 0.643, s) for f, s in ((0.15, 0.90), (0.25, 1.00), (0.80, 1.00), (0.95, 0.50)))
    assert pod.stations(0.1, 0.45) == (0.1, 0.25 * 0.643, 0.45)
    assert pod.stations(0.0, 0.643) == (0.0, *(x for x, _ in pod.breaks), 0.643)
    for module in (foam_parts, foam_checks, skin):
        assert "PROFILE" not in inspect.getsource(module), module.__name__


# --------------------------------------------------------------------------------------------------- the real kit ---
@dataclasses.dataclass(frozen=True)
class Found:
    pod: PodShape
    refusal: Optional[str]


@lru_cache(maxsize=None)
def _found() -> Found:
    sizing, bom = contents_design(CASE)
    result = kit_pod(sizing, bom, S)
    return Found(result.pod, None if result.refusal is None else result.refusal.text)


def _with_arm(sizing: SizingOutput, chords: float) -> SizingOutput:
    arm = chords * sizing.mean_chord_m
    tails = tuple(t.model_copy(update={"arm_m": arm}) for t in sizing.tail_surfaces)
    return sizing.model_copy(update={"tail_arm_m": arm, "tail_surfaces": tails})


@lru_cache(maxsize=None)
def _foam_kit(station: float, arm: Optional[float] = None) -> FlatKit:
    """g1_epp_hand on the pod the search finds, its foam blocks included, with its camera and motor; at LOADED with its
    battery and avionics too."""
    design, bom = contents_design(CASE)
    sizing = flat_design(design if arm is None else _with_arm(design, arm), bom, _found().pod, station)
    layout = flat_layout(sizing, bom, station)
    placed: tuple[PlacedComponent, ...] = (cruise_motor(bom, layout), chin_payload(bom, layout))
    if station == LOADED:
        placed = (*placed, *contents(CASE, sizing, bom, layout)[1:])
    return FlatKit(sizing, layout, placed, build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, S))


def _blocks(kit: Kit) -> tuple[FoamPart, FoamPart]:
    nose, pad = (next(p for p in kit.foam if p.label == label) for label in ("FB-NOSE", "FB-BELLY"))
    return nose, pad


def _box(shape: bd.Shape) -> bd.BoundBox:
    return shape.bounding_box()


def test_the_search_still_finds_the_same_pod_now_that_the_blocks_are_built() -> None:
    pod, refusal = _found().pod, _found().refusal
    assert refusal is None
    assert [round(v * 1e3, 1) for v in (pod.width_m, pod.height_m, pod.length_m)] == [110.7, 102.1, 642.9]


@pytest.mark.parametrize(("station", "arm"), PLACES)
def test_the_flat_epp_kit_builds_its_blocks(station: float, arm: Optional[float]) -> None:
    """Each block is one solid, clear of the pod, of each other and of everything else in the kit."""
    built = _foam_kit(station, arm)
    nose, pad = _blocks(built.kit)
    assert built.kit.side_plates is not None and built.kit.side_plates.is_ready, built.kit.side_plates
    pod, everything = pod_solid(built.layout.pod), {**solids(built), **{c.name: c.solid() for c in built.components}}
    assert {"LID-1", "CD-R1", "WM-R", "WM-L", "SK-R", "HN-1a", "payload"} <= set(everything)
    others = {**everything, "pod": pod, **{p.label: p.solid for p in built.kit.foam if p not in (nose, pad)}}
    for block in (nose, pad):
        assert len(block.solid.solids()) == 1 and block.solid.is_valid
        assert [label for label, shape in others.items() if common_m3(block.solid, shape) > CLASH_M3] == []
    assert common_m3(nose.solid, pad.solid) <= CLASH_M3


@pytest.mark.parametrize(("station", "arm"), PLACES)
def test_the_pad_is_a_slab_under_the_flat_belly(station: float, arm: Optional[float]) -> None:
    """Half the pod wide, on the belly's skin from the camera to the wing root's trailing edge, equally thick all along,
    its corners square. Only where the pod's tail is slimmer is it as wide as the flat there."""
    built = _foam_kit(station, arm)
    layout, (_, pad) = built.layout, _blocks(built.kit)
    box, camera = _box(pad.solid), next(c for c in built.components if c.name == "payload")
    t = foam_checks.pad_thickness_m(built.sizing, layout, built.components, S)
    assert box.size.Y == pytest.approx(0.5 * layout.pod.width_m, abs=1e-9)
    assert (box.min.X, box.max.X) == (pytest.approx(camera.x_max, abs=1e-9),
                                      pytest.approx(layout.wing.x_le_root_m + layout.wing.root_chord_m, abs=1e-9))
    assert box.min.Z == pytest.approx(-(0.5 * layout.pod.height_m + t), abs=1e-9)
    pod, n = layout.pod, 2000
    sections = [pod.section_at(box.min.X + (k + 0.5) / n * box.size.X) for k in range(n)]
    plan = sum(min(box.size.Y, 2 * (s.half_width_m - s.corner_radius_m)) for s in sections) * box.size.X / n
    assert pad.solid.volume == pytest.approx(plan * t, rel=1e-5)
    assert common_m3(pad.solid.moved(bd.Location((0.0, 0.0, 1e-4))), pod_solid(layout.pod)) == pytest.approx(
        1e-4 * plan, rel=0.02)  # it lies on the skin


@pytest.mark.parametrize(("station", "arm"), PLACES)
def test_the_nose_block_ends_where_the_camera_starts(station: float, arm: Optional[float]) -> None:
    built = _foam_kit(station, arm)
    pod, (nose, pad) = built.layout.pod, _blocks(built.kit)
    box, camera = _box(nose.solid), next(c for c in built.components if c.name == "payload")
    t = -_box(pad.solid).min.Z - 0.5 * pod.height_m
    assert box.max.X == pytest.approx(camera.x_min, abs=1e-6) and box.min.X < 0.0
    assert (box.size.Y, box.size.Z) == (pytest.approx(pod.width_m + 2 * t, abs=1e-6),
                                        pytest.approx(pod.height_m + 2 * t, abs=1e-6))
    ahead = nose.solid.intersect(bd.Solid.make_box(-box.min.X, 1.0, 1.0, bd.Plane(origin=(box.min.X, -0.5, -0.5))))
    volume = sum(s.volume for s in (ahead if isinstance(ahead, list) else [ahead]))
    assert volume == pytest.approx(-box.min.X * nose_frontal_area_m2(pod, t, True), rel=1e-9)


def _thickness_m(built: FlatKit) -> float:
    return -_box(_blocks(built.kit)[1].solid).min.Z - 0.5 * built.layout.pod.height_m


def test_sizing_and_the_kit_book_the_same_blocks_on_a_flat_pod() -> None:
    """Where the landing sets the pad, with a tail arm of 1.75 chords: 20 mm of pad and 45 mm of nose block, booked and
    built. With the design's own arm the boom's end is lower, and the kit's pad thicker than sizing knows; the sheet
    says by how much."""
    short, own = _foam_kit(0.30, 1.75), _foam_kit(0.30)
    booked = epp_kit.booked_block_sizes(short.sizing)
    assert (booked.pad_thickness_m, booked.nose_length_m) == pytest.approx((0.020, 0.045))
    built = _thickness_m(short), _box(_blocks(short.kit)[0].solid).size.X
    assert built == pytest.approx((booked.pad_thickness_m, booked.nose_length_m), abs=1e-6)
    assert epp_kit.block_note(short.sizing, *built, S) == ()
    assert not any(note.startswith("EPP foam blocks sized with") for note in short.kit.notes)
    assert _thickness_m(own) == pytest.approx(0.030, abs=1e-6)
    assert any("belly pad 30.0 mm, nose block 40 mm as built, against 20.0 mm and 45 mm" in n for n in own.kit.notes)
    assert any("the tail boom clears by 0.5 mm with the pad crushed" in note for note in own.kit.notes)


def test_the_blocks_mass_on_a_flat_pod_is_their_own_shapes() -> None:
    sizing = _foam_kit(0.30).sizing
    foam, pod, end = epp_kit.kit_epp_foam(sizing), _found().pod, 0.45
    sizes = epp_block_sizes(sizing.mtow_kg, pod, end, foam)
    pad = 0.5 * pod.length_m * 0.5 * pod.width_m * sizes.pad_thickness_m
    nose = nose_frontal_area_m2(pod, sizes.pad_thickness_m, True) * sizes.nose_length_m
    assert epp_block_mass_kg(sizing.mtow_kg, pod, end, foam) == pytest.approx((pad + nose) * 60.0, rel=1e-12)


def test_the_blocks_leave_the_hatches_and_the_battery_free() -> None:
    """The lids lift off and the battery comes out past the foam, every 5 mm of the way; the blocks stay below the lids'
    plane or ahead of the first lid."""
    built = _foam_kit(LOADED)
    nose, pad = _blocks(built.kit)
    battery = next(c for c in built.components if c.name == "battery").solid()
    lids = [part_solid(p, S) for p in built.kit.parts if p.label.startswith("LID-")]
    assert len(lids) == 2
    for k in range(40):
        up = bd.Location((0.0, 0.0, 0.005 * k))
        for moved in (battery.moved(up), *(lid.moved(up) for lid in lids)):
            assert common_m3(moved, nose.solid) <= CLASH_M3 and common_m3(moved, pad.solid) <= CLASH_M3
    assert _box(nose.solid).max.X < min(_box(lid).min.X for lid in lids) - 0.05
    assert _box(pad.solid).max.Z < 0.0


# ---------------------------------------------------------------------------- a camera that looks through the belly ---
def _with_window(width_m: float, x_m: float = 0.25, station: float = 0.30) -> tuple[AircraftLayout, tuple]:
    """The kit's layout with a camera inside the pod, looking down through a window in the belly."""
    built = _foam_kit(station)
    _, bom = contents_design(CASE)
    camera = internal_payload_box(bom.model_copy(update={"payload": payload_spec("Multispectral 5-band camera"),
                                                         "payload_booked": None}))
    assert camera is not None and camera.has_window
    camera = dataclasses.replace(camera, size_m=(camera.size_m[0], width_m, camera.size_m[2]))
    placed = (camera.at_x(x_m), built.components[0])
    return built.layout, (*placed, *view_columns(placed, built.layout))


@pytest.mark.parametrize(("width_m", "pieces"), [(0.040, 1), (0.090, 2)])
def test_the_pad_keeps_out_of_a_belly_cameras_view(width_m: float, pieces: int) -> None:
    """A window narrower than the pad goes through it; a wider one splits it."""
    layout, placed = _with_window(width_m)
    sizing = _foam_kit(0.30).sizing
    t = foam_checks.pad_thickness_m(sizing, layout, placed, S)
    nose, pad = foam_parts.foam_blocks(layout, placed, (), (), 60.0, S, t, lambda _: None)
    view = next(c for c in placed if c.name.endswith("_view"))
    assert len(pad.solid.solids()) == pieces
    assert common_m3(pad.solid, view.solid()) <= CLASH_M3 and common_m3(nose.solid, view.solid()) <= CLASH_M3
    assert view.solid().bounding_box().min.Z < _box(pad.solid).min.Z  # it sees out past the foam
    assert len(belly_windows(placed)) == 1


def test_the_crush_check_leaves_the_window_out() -> None:
    """A window where the pad touches, 36 mm of its 55 mm: at 5 degrees the crushed foam is a wedge, less the window's
    share of it."""
    layout, placed = _with_window(0.040, 0.38, 0.17)
    sizing, t, sine = _foam_kit(0.17).sizing, 0.030, math.sin(math.radians(5.0))
    (window,) = belly_windows(placed)
    end, long, n = layout.wing.x_le_root_m + layout.wing.root_chord_m, 0.5 * t / sine, 20000
    assert layout.pod.constant_section_m[1] > end  # the pad's back end is on the full section
    whole = left = 0.0
    for k in range(n):  # from the pad's back end forward, to where the crush runs out
        ahead = (k + 0.5) / n * long
        slice_m2 = (0.5 * t - ahead * sine) * long / n
        is_open = window.x0_m <= end - ahead <= window.x1_m
        whole += slice_m2 * 0.5 * layout.pod.width_m
        left += slice_m2 * (0.5 * layout.pod.width_m - (2 * window.half_width_m if is_open else 0.0))
    assert left < 0.75 * whole
    stress = foam_checks.pad_result(sizing, layout, placed, t, S).energy.value_pa
    assert stress == pytest.approx(0.5 * sizing.mtow_kg * 2.1336**2 / left, rel=0.05)


def test_a_pad_that_starts_on_the_nose_taper_is_no_wider_than_the_belly_there() -> None:
    """With the camera inside, the pad starts 26 mm from the nose, where the belly's flat is narrower than the pad."""
    layout, placed = _with_window(0.040)
    _, pad = foam_parts.foam_blocks(layout, placed, (), (), 60.0, S, 0.020, lambda _: None)
    start = _box(pad.solid).min.X
    assert start == pytest.approx(0.04 * layout.pod.length_m, abs=1e-9)
    for x in (start + 1e-5, 0.05, 0.08, 0.15, 0.30):
        slab = bd.Solid.make_box(1e-6, 1.0, 1.0, bd.Plane(origin=(x, -0.5, -0.5)))
        cut, section = pad.solid.intersect(slab), layout.pod.section_at(x)
        half = max(_box(s).max.Y for s in (cut if isinstance(cut, list) else [cut]))
        flat = section.half_width_m - section.corner_radius_m
        assert half == pytest.approx(min(flat, 0.25 * layout.pod.width_m), abs=2e-5), x


def test_a_window_over_the_nose_block_is_refused_in_words() -> None:
    layout, placed = _with_window(0.040, 0.05)
    with pytest.raises(KitUnavailable, match="the belly window BW-1 .* reaches into the nose block"):
        foam_parts.foam_blocks(layout, placed, (), (), 60.0, S, 0.020, lambda _: None)


# ------------------------------------------------------------------------------------------------------ refusals ---
def test_a_flat_kit_no_pad_can_save_is_refused_in_words() -> None:
    """At 40 kg no pad up to 40 mm absorbs the landing: a refusal that names the block, not a traceback."""
    built = _foam_kit(0.30)
    heavy = built.sizing.model_copy(update={"mtow_kg": 40.0})
    with pytest.raises(KitUnavailable, match="belly-landing crush exceeds 0.3 MPa .* no belly pad FB-BELLY up to"):
        foam_checks.pad_thickness_m(heavy, built.layout, built.components, S)
    fast = built.sizing.model_copy(update={"v_stall_takeoff_ms": 40.0})
    with pytest.raises(KitUnavailable, match="nose-in crush .* no nose block up to the 150 mm cap"):
        foam_parts.foam_blocks(built.layout, built.components, (), (), 60.0, S, 0.020,
                               foam_checks.nose_failure(fast, S))


def test_a_boom_that_lands_before_the_pad_is_refused_in_words() -> None:
    """At station 0.41 the design's own arm puts the boom's end on the ground first, whatever the pad up to its cap of
    40 mm. A wider pod does not help; PLACES has the shorter arm that does."""
    with pytest.raises(foam_checks.BellyTailStrike, match="tail boom strikes before the belly pad .0.7 mm below") as no:
        _foam_kit(0.41)
    assert no.value.grows is None
    design, bom = contents_design(CASE)
    pod = _found().pod
    wider = PodShape.flat(pod.width_m + 0.020, pod.height_m, pod.length_m)
    layout = flat_layout(flat_design(design, bom, wider, 0.41), bom, 0.41)
    assert foam_checks.pad_result(design, layout, (chin_payload(bom, layout),), 0.040, S).contact.struck == "tail boom"


def test_the_search_does_not_grow_the_pod_for_a_long_tail() -> None:
    """With the plan's arm of 4.5 chords the boom lands first on every pod the search may try. It keeps the slim pod and
    hands on the reason, so that the arm can be shortened."""
    design, bom = contents_design(CASE)
    with mock.patch.object(kit_gate, "build_kit", wraps=kit_gate.build_kit) as build:
        result = kit_pod(_with_arm(design, 4.5), bom, S)
    assert result.refusal is not None and result.refusal.grows is None
    assert "tail boom strikes before the belly pad" in result.refusal.text
    assert (result.pod.width_m, result.pod.height_m) == pytest.approx((_found().pod.width_m, _found().pod.height_m))
    assert build.call_count <= 2


# -------------------------------------------------------------------------------------------------- the build sheet ---
def test_the_sheet_puts_the_sandbag_test_before_the_foam_blocks() -> None:
    """Upside down, FB-BELLY lies between the ballast's board and the formers. So the test comes first."""
    built = _foam_kit(LOADED)
    (note,) = [n for n in built.kit.notes if n.startswith("Load test, the stand")]
    assert "Do this test before FB-BELLY and FB-NOSE are glued on" in note
    glue = next(line for line in dict(foam_sections(built.kit, S))["Foam assembly"] if "FB-BELLY" in line)
    assert "after the sandbag test" in glue
    pad, board = _box(_blocks(built.kit)[1].solid), [p for p in built.kit.parts if p.label in ("F-02L", "F-03L")]
    assert len(board) == 2 and all(pad.min.X < _box(part_solid(p, S)).min.X < pad.max.X for p in board)
    block_x = min(_box(part_solid(p, S)).min.X for p in built.kit.parts if p.label == "F-02U")
    assert _box(_blocks(built.kit)[0].solid).max.X < block_x and pad.max.Z < 0.0  # the hardwood block's place is free


def test_the_sheet_says_what_a_belly_landing_leaves_unchecked() -> None:
    notes = _foam_kit(0.30).kit.notes
    assert any(n.startswith("Belly landing, not checked: whether the balsa belly under FB-BELLY") for n in notes)
