"""The foam aircraft's crushable belly pad and nose block on a flat-sided pod (pod and boom plan, Task 10): the impact
rules on a flat belly, and the blocks of the real g1_epp_hand kit on the pod the search finds for it. No design uses a
flat pod before Task 13."""

import dataclasses
import itertools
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
from src.tools.as_built import closure  # noqa: E402
from src.tools.as_built.ledger import kit_ledger  # noqa: E402
from src.tools.fabrication import epp_kit, foam_checks, foam_parts, kit_gate  # noqa: E402
from src.tools.fabrication.belly_window import belly_windows, view_columns  # noqa: E402
from src.tools.fabrication.build_kit import build_kit  # noqa: E402
from src.tools.fabrication.closure_kit import ClosureKit  # noqa: E402
from src.tools.fabrication.foam_export import foam_sections  # noqa: E402
from src.tools.fabrication.kit import FoamPart, Kit, KitUnavailable, part_solid  # noqa: E402
from src.tools.fabrication.kit_mass import part_item  # noqa: E402
from src.tools.fabrication.kit_pod import kit_pod  # noqa: E402
from src.tools.fabrication.skin import pod_solid  # noqa: E402
from src.tools.sizing.epp_mass import epp_block_mass_kg, epp_block_sizes  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.tools.structures import flat_landing, foam_impact  # noqa: E402
from src.tools.structures.foam_impact import (nose_frontal_area_m2, pad_width_m, sizing_nose_length_m,  # noqa: E402
                                              sizing_pad_thickness_m)
from tests.pod_fixtures import (S, FlatKit, common_m3, contents, contents_design, flat_design,  # noqa: E402
                                flat_layout, solids)

SEED: Final[int] = 10
RANDOM_CASES: Final[int] = 300
CLASH_M3: Final[float] = 1e-10
CASE: Final[str] = "g1_epp_hand"
# (wing station, tail arm in wing chords; None: the design's own 2.07): front, middle, and further back with its battery
# and avionics in, with a shorter arm for the ground. Rewritten (battery model): the front station 0.17 -> 0.19, the
# first in steps of 0.01 where the wing box stands on the full section of the pod the search finds for the record on
# the sourced battery model (6aedc512; at 0.17 and 0.18 its box would start on the nose taper).
# 0.41, where it should balance, went in Task 13e fix round 2: the wing bolt's hatch clearance (`bolt_hatch`) puts
# the wing box off the full section there, and hand launch on a flat balsa pod is no product path (the belly and
# foam-block mechanics are product on the foam-pod branch).
PLACES: Final[tuple[tuple[float, Optional[float]], ...]] = ((0.19, None), (0.30, None), (0.38, 1.9))
LOADED: Final[float] = 0.38
LOADED_ARM: Final[float] = 1.9
PLAN_POD: Final[PodShape] = PodShape.flat(0.1107, 0.1021, 0.643)
ALLOW_PA: Final[float] = 3e5
# The runners' length on the pinned record (`flat_landing.runner_length_m`): re-pinned (battery model) 60 -> 45 mm, the
# record on the sourced battery model is 3.067 kg, not 3.796 kg (6aedc512), so a shorter runner stops its landing
RUNNER_M: Final[float] = 0.045


# --------------------------------------------------------------------------------------------- the impact rules ---
def _by_strips(stroke_m: float, length_m: float, attitude_deg: float) -> tuple[float, float]:
    """(volume, area) that two runners 15 mm wide lose at this crush, added up strip by strip."""
    n, sine = 4000, math.sin(math.radians(attitude_deg))
    deep = [stroke_m - (k + 0.5) / n * length_m * sine for k in range(n)]
    share = 0.030 * length_m / n
    return sum(d for d in deep if d > 0.0) * share, sum(share for d in deep if d > 0.0)


def test_random_runners_lose_what_their_strips_do() -> None:
    """The volume they lose, and the stop that absorbs an energy: both ways round, from level to 9 degrees."""
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        stroke, length = rnd.uniform(0.002, 0.020), rnd.uniform(0.04, 0.12)
        angle = rnd.choice((0.0, rnd.uniform(0.1, 9.0)))
        volume, area = _by_strips(stroke, length, angle)
        assert flat_landing.crushed_volume_m3(stroke, length, angle) == pytest.approx(volume, rel=3e-3)
        assert flat_landing.stop_m(volume * 3e5, 3e5, length, angle) == pytest.approx(stroke, rel=3e-3)
        assert flat_landing.peak_force_n(volume * 475e3, length, angle) == pytest.approx(475e3 * area, rel=3e-3)


def test_the_peak_is_the_same_level_or_nose_up() -> None:
    """3.80 kg at 2.13 m/s, 8.64 J: runners of 2 x 15 x 60 mm push with 475 kPa on 18 cm2, 855 N, 23 g. A pad 55 mm
    wide under the whole belly would stop a level landing with 180 g and more."""
    energy = 0.5 * 3.796 * 2.1336**2
    for angle in (0.0, 1.0, 3.0, 5.0, 7.0):
        assert flat_landing.peak_force_n(energy, 0.060, angle) == pytest.approx(475e3 * 0.030 * 0.060, rel=1e-9)
    assert flat_landing.greatest_force_n(energy, 0.060) / 3.796 / 9.80665 == pytest.approx(22.97, abs=0.01)
    assert 0.0554 * 0.36 * 300e3 / 3.796 / 9.80665 > 160.0


def test_the_runners_are_the_shortest_that_stop_it() -> None:
    """60 mm need 19.7 mm of the 20 mm that a 40 mm pad may crush, at 7 degrees; 55 mm need 21.0."""
    energy = 0.5 * 3.796 * 2.1336**2
    assert flat_landing.runner_length_m(energy, 3e5, 0.020) == pytest.approx(0.060)
    assert flat_landing.longest_stop_m(energy, 3e5, 0.060) == pytest.approx(
        energy / 3e5 / 0.030 / 0.060 + 0.030 * math.sin(math.radians(7.0)))
    assert flat_landing.longest_stop_m(energy, 3e5, 0.060) < 0.020 < flat_landing.longest_stop_m(energy, 3e5, 0.055)
    assert flat_landing.runner_length_m(12.0 * energy, 3e5, 0.020) is None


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
    assert pad_width_m(PodShape(0.116, 0.107, 0.050, 0.7)) == pytest.approx(0.116 - 0.100)  # hardly any flat left
    assert pad_width_m(PodShape.round_pod(0.178, 0.858)) == 0.5 * 0.178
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


def test_the_profiles_breaks_have_one_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    """Move the breaks in `PodShape`, and the belly's skin and the pod's solids turn there. (Task 16: the round belly
    pad's line, which turned there too, went with the round kit.)"""
    pod = PLAN_POD
    assert pod.breaks == tuple((f * 0.643, s) for f, s in ((0.15, 0.90), (0.25, 1.00), (0.80, 1.00), (0.95, 0.50)))
    assert pod.stations(0.1, 0.45) == (0.1, 0.25 * 0.643, 0.45)
    moved = ((0.10, 0.90), (0.20, 1.00), (0.40, 1.00), (0.60, 0.50))
    monkeypatch.setattr(PodShape, "breaks", property(lambda _: moved))
    assert [x for x, _ in foam_impact.pod_bottom(pod)] == [0.10, 0.20, 0.40, 0.60]
    for shape in (pod, PodShape.round_pod(0.1, 0.643)):
        turns = {round(v.X, 6) for v in pod_solid(shape).vertices()}
        assert {0.10, 0.20, 0.40, 0.60} <= turns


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


def _blocks(kit: Kit) -> tuple[FoamPart, FoamPart, FoamPart, FoamPart]:
    nose, strip, right, left = (next(p for p in kit.foam if p.label == label)
                                for label in ("FB-NOSE", "FB-BELLY", "FB-RUN-R", "FB-RUN-L"))
    return nose, strip, right, left


def _box(shape: bd.Shape) -> bd.BoundBox:
    return shape.bounding_box()


def test_the_search_finds_the_same_pod_and_hands_the_reasons_on() -> None:
    """Neither the runners nor their backing changes the pod. What no pod cures comes with it, as for a motor."""
    pod, refusal = _found().pod, _found().refusal
    # re-pinned (battery model): 110.7 -> 110.1 mm wide, the record on the sourced battery model (3.796 -> 3.067 kg,
    # 6aedc512; tests/data/flat_kit_inputs) carries a smaller pack
    assert [round(v * 1e3, 1) for v in (pod.width_m, pod.height_m, pod.length_m)] == [110.1, 102.1, 642.9]
    assert refusal is not None and "nothing has checked that its tail boom" in refusal
    assert "what is behind the foam" not in refusal  # the backing passes


@pytest.mark.parametrize(("station", "arm"), PLACES)
def test_the_flat_epp_kit_builds_its_blocks(station: float, arm: Optional[float]) -> None:
    """Each block is one solid, clear of the pod, of each other and of everything else in the kit."""
    built = _foam_kit(station, arm)
    blocks = _blocks(built.kit)
    pod, everything = pod_solid(built.layout.pod), {**solids(built), **{c.name: c.solid() for c in built.components}}
    assert {"LID-1", "CD-R1", "WM-R", "WM-L", "SK-R", "HN-1a", "payload"} <= set(everything)
    others = {**everything, "pod": pod, **{p.label: p.solid for p in built.kit.foam if p not in blocks}}
    for block in blocks:
        assert len(block.solid.solids()) == 1 and block.solid.is_valid
        assert [label for label, shape in others.items() if common_m3(block.solid, shape) > CLASH_M3] == []
    assert all(common_m3(a.solid, b.solid) <= CLASH_M3 for a, b in itertools.combinations(blocks, 2))


@pytest.mark.parametrize(("station", "arm"), PLACES)
def test_the_runners_stand_at_the_lowest_place_and_the_strip_ahead_of_them(station: float, arm: Optional[float]) -> None:
    """Two blocks of 45 x 15 x 40 mm (RUNNER_M) at the back end of the full section, on the outermost flat; from the
    camera to them
    a strip half the pod wide and 10 mm thick, which the runners' stroke of 20 mm never brings to the ground."""
    built = _foam_kit(station, arm)
    pod, (_, strip, right, left) = built.layout.pod, _blocks(built.kit)
    camera, half = next(c for c in built.components if c.name == "payload"), 0.5 * pod.height_m
    flat = 0.5 * pod.width_m - pod.corner_radius_m
    for side, block in ((1, right), (-1, left)):
        box = _box(block.solid)
        assert (box.min.X, box.max.X) == (pytest.approx(0.8 * pod.length_m - RUNNER_M),
                                          pytest.approx(0.8 * pod.length_m))
        assert sorted((side * box.min.Y, side * box.max.Y)) == pytest.approx([flat - 0.015, flat])
        assert (box.min.Z, box.max.Z) == (pytest.approx(-half - 0.040), pytest.approx(-half))
    box = _box(strip.solid)
    assert (box.min.X, box.max.X) == (pytest.approx(camera.x_max, abs=1e-6),
                                      pytest.approx(0.8 * pod.length_m - RUNNER_M))
    assert box.size.Y == pytest.approx(0.5 * pod.width_m, abs=1e-6)
    assert box.min.Z == pytest.approx(-half - 0.010, abs=1e-6)
    assert common_m3(strip.solid.moved(bd.Location((0.0, 0.0, 1e-4))), pod_solid(pod)) == pytest.approx(
        1e-4 * box.size.X * box.size.Y, rel=0.02)  # it lies on the skin


@pytest.mark.parametrize(("station", "arm"), PLACES)
def test_the_nose_block_ends_where_the_camera_starts(station: float, arm: Optional[float]) -> None:
    built = _foam_kit(station, arm)
    pod, (nose, *_) = built.layout.pod, _blocks(built.kit)
    box, camera = _box(nose.solid), next(c for c in built.components if c.name == "payload")
    t = 0.015  # so that a level landing comes down on the runners, 25 mm lower
    assert box.max.X == pytest.approx(camera.x_min, abs=1e-6) and box.min.X < 0.0
    assert (box.size.Y, box.size.Z) == (pytest.approx(pod.width_m + 2 * t, abs=1e-6),
                                        pytest.approx(pod.height_m + 2 * t, abs=1e-6))
    ahead = nose.solid.intersect(bd.Solid.make_box(-box.min.X, 1.0, 1.0, bd.Plane(origin=(box.min.X, -0.5, -0.5))))
    volume = sum(s.volume for s in (ahead if isinstance(ahead, list) else [ahead]))
    assert volume == pytest.approx(-box.min.X * nose_frontal_area_m2(pod, t, True), rel=1e-9)


def test_sizing_and_the_kit_book_the_same_blocks_on_a_flat_pod() -> None:
    """40 mm of pad and 40 mm of nose block, booked and built (re-pinned, battery model: the nose was 50 mm on the
    3.796 kg record; the pinned 3.067 kg one needs 40 mm). The sheet gives the grams apart, the plywood behind the
    foam included, which sizing does not book."""
    for place in PLACES:
        built = _foam_kit(*place)
        nose, strip, right, left = _blocks(built.kit)
        booked = epp_kit.booked_block_sizes(built.sizing)
        assert (booked.pad_thickness_m, booked.nose_length_m) == pytest.approx((0.040, 0.040))
        assert (_box(right.solid).size.Z, _box(nose.solid).size.X) == pytest.approx((0.040, 0.040), abs=1e-6)
        assert not any(note.startswith("EPP foam blocks sized with") for note in built.kit.notes)
        foam = sum(p.mass_kg for p in (nose, strip, right, left))
        wood = sum(part_item(p, S).mass_kg for p in built.kit.parts if p.label.startswith(("BK-", "BP-", "BC-")))
        sized = epp_kit.booked_blocks_kg(built.sizing)
        # re-pinned (battery model): the boards behind the 45 mm runners weigh 49.9 g at the front station (the range
        # was 50-85 g behind the 60 mm runners of the 3.796 kg record)
        assert abs(foam - sized) < 0.004 and 0.049 < wood < 0.085
        note = next(n for n in built.kit.notes if n.startswith("Weight for the belly landing"))
        assert f"foam blocks {foam * 1e3:.0f} g, for which sizing booked {sized * 1e3:.0f} g" in note
        assert f"{wood * 1e3:.0f} g, which sizing does not book: {(foam + wood - sized) * 1e3:+.0f} g in all" in note


def test_the_closure_weighs_the_kits_own_blocks_and_backing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its next built mass is the kit's ledger, not what sizing booked."""
    design, bom = contents_design(CASE)
    kit = _foam_kit(0.30).kit
    tube = next(t.tube for t in kit.tubes if t.role == "tail_boom")
    monkeypatch.setattr(closure, "flat_closure_kit", lambda *_: ClosureKit(_found().pod, None, tube, kit))
    built, refusal = closure._kit_built(design, bom, 0.1107, S)
    assert refusal is None and built is not None
    ledger = kit_ledger(kit, 0.0, 0.0, S)
    assert ledger["foam_blocks"] == pytest.approx(sum(p.mass_kg for p in _blocks(kit)))
    assert {key: built.items[key] for key in ("foam_blocks", "fuselage")} == pytest.approx(
        {key: ledger[key] for key in ("foam_blocks", "fuselage")})


def test_the_blocks_mass_on_a_flat_pod_is_their_own_shapes() -> None:
    sizing = _foam_kit(0.30).sizing
    foam, pod, end = epp_kit.kit_epp_foam(sizing), _found().pod, 0.45
    sizes = epp_block_sizes(sizing.mtow_kg, pod, end, foam)
    pad = 0.5 * pod.length_m * 0.5 * pod.width_m * 0.010 + 2 * 0.015 * RUNNER_M * sizes.pad_thickness_m
    nose = nose_frontal_area_m2(pod, 0.015, True) * sizes.nose_length_m
    assert epp_block_mass_kg(sizing.mtow_kg, pod, end, foam) == pytest.approx((pad + nose) * 60.0, rel=1e-12)


def test_the_blocks_leave_the_hatches_and_the_battery_free() -> None:
    """The lids lift off and the battery comes out past the foam, every 5 mm of the way; the blocks stay below the lids'
    plane or ahead of the first lid."""
    built = _foam_kit(LOADED, LOADED_ARM)
    blocks = _blocks(built.kit)
    battery = next(c for c in built.components if c.name == "battery").solid()
    lids = [part_solid(p, S) for p in built.kit.parts if p.label.startswith("LID-")]
    assert len(lids) == 2
    for k in range(40):
        up = bd.Location((0.0, 0.0, 0.005 * k))
        for moved in (battery.moved(up), *(lid.moved(up) for lid in lids)):
            assert all(common_m3(moved, block.solid) <= CLASH_M3 for block in blocks)
    assert _box(blocks[0].solid).max.X < min(_box(lid).min.X for lid in lids) - 0.05
    assert all(_box(block.solid).max.Z < 0.0 for block in blocks[1:])


# ---------------------------------------------------------------------------- a camera that looks through the belly ---
RUNNERS: Final[tuple[float, float]] = (0.4543, 0.5143)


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
    nose, pad, *_ = foam_parts.foam_blocks(layout, placed, (), (), 60.0, S, 0.040, lambda _: None, RUNNERS)
    view = next(c for c in placed if c.name.endswith("_view"))
    assert len(pad.solid.solids()) == pieces
    assert common_m3(pad.solid, view.solid()) <= CLASH_M3 and common_m3(nose.solid, view.solid()) <= CLASH_M3
    assert view.solid().bounding_box().min.Z < _box(pad.solid).min.Z  # it sees out past the foam
    assert len(belly_windows(placed)) == 1


def test_a_pad_that_starts_on_the_nose_taper_is_no_wider_than_the_belly_there() -> None:
    """With the camera inside, the pad starts 26 mm from the nose, where the belly's flat is narrower than the pad."""
    layout, placed = _with_window(0.040)
    _, pad, *_ = foam_parts.foam_blocks(layout, placed, (), (), 60.0, S, 0.040, lambda _: None, RUNNERS)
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
        foam_parts.foam_blocks(layout, placed, (), (), 60.0, S, 0.040, lambda _: None, RUNNERS)


# ------------------------------------------------------------------------------------------------------ refusals ---
def test_a_flat_kit_no_pad_can_save_is_refused_in_words() -> None:
    """At 40 kg no pad up to 40 mm absorbs the landing: a refusal that names the block, not a traceback."""
    built = _foam_kit(0.30)
    heavy = built.sizing.model_copy(update={"mtow_kg": 40.0})
    with pytest.raises(KitUnavailable, match="crush of its runners exceeds 0.3 MPa .* no belly pad FB-BELLY up to"):
        foam_checks.pad_thickness_m(heavy, built.layout, built.components, S)
    fast = built.sizing.model_copy(update={"v_stall_takeoff_ms": 40.0})
    with pytest.raises(KitUnavailable, match="nose-in crush .* no nose block up to the 150 mm cap"):
        foam_parts.foam_blocks(built.layout, built.components, (), (), 60.0, S, 0.040,
                               foam_checks.nose_failure(fast, S), RUNNERS)


def test_everything_behind_the_pod_counts_not_only_the_boom() -> None:
    """The motor's plates are wider than the boom and hang 4 mm lower at its end. At station 0.38 with an arm
    of 2.8 chords the plate lands first, so the kit is refused (rewritten, battery model: it was 2.4 chords on the
    3.796 kg record's 60 mm runners; on the pinned record's 45 mm runners 2.4 and 2.6 chords build, 2.8 strikes). By
    hand: the plate's lowest corner against the runners' back end, crushed by 20 mm, both turned 5 degrees nose-up."""
    with pytest.raises(foam_checks.BellyTailStrike, match="MP-B strikes before the belly pad") as no:
        _foam_kit(0.38, 2.8)
    assert no.value.grows is None
    for place in PLACES:
        built = _foam_kit(*place)
        plate = _box(part_solid(next(p for p in built.kit.parts if p.label == "MP-B"), S))
        sine, cosine, pod = math.sin(math.radians(5.0)), math.cos(math.radians(5.0)), built.layout.pod
        ground = -(0.5 * pod.height_m + 0.040) * cosine - 0.8 * pod.length_m * sine + 0.020
        gap = min(plate.min.Z * cosine - x * sine for x in (plate.min.X, plate.max.X)) - ground
        assert gap > 0.0
        note = next(n for n in built.kit.notes if n.startswith("EPP belly pad"))
        assert f"the MP-B clears by {gap * 1e3:.1f} mm" in note


def test_the_search_does_not_grow_the_pod_for_a_long_tail() -> None:
    """With the plan's arm of 4.5 chords the boom lands first on every pod the search may try. It keeps the slim pod and
    hands on the reason, so that the arm can be shortened."""
    design, bom = contents_design(CASE)
    with mock.patch.object(kit_gate, "build_kit", wraps=kit_gate.build_kit) as build:
        result = kit_pod(_with_arm(design, 4.5), bom, S)
    assert result.refusal is not None and result.refusal.grows is None
    assert "strikes before the belly pad" in result.refusal.text
    assert (result.pod.width_m, result.pod.height_m) == pytest.approx((_found().pod.width_m, _found().pod.height_m))
    assert build.call_count <= 2


# -------------------------------------------------------------------------------------------------- the build sheet ---
def test_the_sheet_puts_the_sandbag_test_before_the_foam_blocks() -> None:
    """Upside down, FB-BELLY lies between the ballast's board and the formers. So the test comes first."""
    built = _foam_kit(LOADED, LOADED_ARM)
    (note,) = [n for n in built.kit.notes if n.startswith("Load test, the stand")]
    assert "Do this test before FB-BELLY, FB-NOSE, FB-RUN-L and FB-RUN-R are glued on" in note
    glue = next(line for line in dict(foam_sections(built.kit, S))["Foam assembly"] if "FB-BELLY" in line)
    assert "after the sandbag test" in glue and "`FB-RUN-R` and `FB-RUN-L`" in glue
    pad, board = _box(_blocks(built.kit)[1].solid), [p for p in built.kit.parts if p.label in ("F-03L", "F-04L")]
    assert len(board) == 2 and all(pad.min.X < _box(part_solid(p, S)).min.X < pad.max.X for p in board)
    block_x = min(_box(part_solid(p, S)).min.X for p in built.kit.parts if p.label == "F-03U")
    assert _box(_blocks(built.kit)[0].solid).max.X < block_x and pad.max.Z < 0.0  # the hardwood block's place is free
