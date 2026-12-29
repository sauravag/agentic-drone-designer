"""What stands behind the foam of a flat pod's belly (pod and boom plan, Task 10): the plywood that leads a belly
landing into the pod, on real g1_epp_hand kits, and the checks of every step. The loads and stresses are worked out
again here from the parts as cut. N, mm and MPa where it says so."""

import dataclasses
import math
import random
from typing import Final, Optional, Sequence
from unittest import mock

import build123d as bd
import pytest

pytest.importorskip("build123d")
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.components import PlacedComponent  # noqa: E402
from src.tools.fabrication import belly_backing, kit_gate, landing_checks  # noqa: E402
from src.tools.fabrication.build_kit import build_kit  # noqa: E402
from src.tools.fabrication.flat_box_checks import flat_checks  # noqa: E402
from src.tools.fabrication.kit import Kit, KitPart, part_solid  # noqa: E402
from src.tools.fabrication.wing_joint_loads import joint_cases, wing_shares  # noqa: E402
from src.tools.structures.foam_impact import flat_peak_ms2  # noqa: E402
from tests.pod_fixtures import S, FlatKit, common_m3, contents_design, solids  # noqa: E402
from tests.test_flat_foam_blocks import LOADED, LOADED_ARM, PLACES, RUNNER_M, _foam_kit, _found  # noqa: E402

SEED: Final[int] = 101
CLASH_M3: Final[float] = 1e-10
G: Final[float] = 9.80665
# The foam's upper stress on both runners, over the aircraft's weight. Re-pinned (battery model): the pinned record is
# the one on the sourced battery model (6aedc512), 3.0670 kg on 45 mm runners; it was 3.796 kg on 60 mm (22.97 g)
MTOW_KG: Final[float] = 3.0670229560207067  # tests/data/flat_kit_inputs/g1_epp_hand_sizing.json
PEAK_G: Final[float] = 475e3 * 0.030 * RUNNER_M / MTOW_KG / G
BACKING: Final[tuple[str, ...]] = ("BK-", "BP-", "BC-")
# The runners on the found pod, 0.8 of its 642.9 mm length back (re-pinned, battery model: 454.3-514.3 mm before)
RUNNERS_M: Final[tuple[float, float]] = (0.8 * 0.6429 - RUNNER_M, 0.8 * 0.6429)


def _own(kit: Kit, *prefixes: str) -> list[KitPart]:
    return [p for p in kit.parts if p.label.startswith(prefixes or BACKING)]


def _box(part: KitPart) -> bd.BoundBox:
    return part_solid(part, S).bounding_box()


def _ratio(kit: Kit, name: str) -> float:
    assert kit.landing is not None
    return next(check.ratio for check in kit.landing.checks if check.name.startswith(name))


# ------------------------------------------------------------------------------------------------------ the parts ---
@pytest.mark.parametrize(("station", "arm"), PLACES)
def test_the_backing_is_in_nobodys_way(station: float, arm: Optional[float]) -> None:
    """Clear of every part, tube, stringer, the battery, the avionics and their trays, and of itself. It leaves more than
    0.5 mm under the trays."""
    built = _foam_kit(station, arm)
    own, everything = _own(built.kit), {**solids(built), **{c.name: c.solid() for c in built.components}}
    assert {"BK-R", "BK-L", "BP-1a", "BP-1b", "BC-R1a", "BC-R1b", "BC-L1a", "BC-L1b"} <= {p.label for p in own}
    for part in own:
        solid = part_solid(part, S)
        assert [k for k, shape in everything.items() if k != part.label and common_m3(solid, shape) > CLASH_M3] == []
    top = max(_box(p).max.Z for p in _own(built.kit, "BP-"))
    for tray in (p for p in built.kit.parts if p.label.startswith("P-")):
        assert _box(tray).min.Z - top > 0.0005
    if station == LOADED:
        assert any(p.label == "P-avionics_bay" for p in built.kit.parts)


@pytest.mark.parametrize(("station", "arm"), PLACES)
def test_the_panel_is_over_all_of_the_runners(station: float, arm: Optional[float]) -> None:
    """Two sheets, from side to side, for all of the runners' length but the formers in it. The boards stand on the pod's
    side from the crutch down to the panel, and the blocks sit in the corner of the two."""
    built = _foam_kit(station, arm)
    pod, panels = built.layout.pod, _own(built.kit, "BP-")
    x1, inside = 0.8 * pod.length_m, 0.5 * pod.width_m - 0.0015
    formers = [p.location.position.X for p in built.kit.parts
               if p.label == "BM-2" or p.label.startswith("F-") and p.label.endswith("L")]  # the boom's mount is the last
    covered = sum(_box(p).size.X for p in panels if p.label.endswith("a"))
    walls = sum(0.003 for x in formers if x1 - RUNNER_M < x < x1)
    assert max(formers) == pytest.approx(x1 - 0.003)
    assert covered == pytest.approx(RUNNER_M - walls, abs=1e-6)
    for panel in panels:
        assert _box(panel).max.Y == pytest.approx(-_box(panel).min.Y) and _box(panel).max.Y > 0.0425 + 0.0015
    for name, side in (("R", 1.0), ("L", -1.0)):
        board = _box(next(p for p in built.kit.parts if p.label == f"BK-{name}"))
        assert max(side * board.min.Y, side * board.max.Y) == pytest.approx(inside, abs=1e-6)
        assert (board.max.Z, board.min.Z) == (pytest.approx(-0.0015), pytest.approx(max(_box(p).max.Z for p in panels)))
        assert board.max.X == pytest.approx(x1) and board.min.X < x1 - RUNNER_M - 0.030


def test_the_formers_give_way_to_the_boards_and_keep_their_tabs() -> None:
    built = _foam_kit(LOADED, LOADED_ARM)
    board = _box(next(p for p in built.kit.parts if p.label == "BK-R"))
    passed = [p for p in built.kit.parts if p.label.startswith("F-") and "L" in p.label
              and board.min.X <= p.location.position.X < board.max.X]
    # rewritten (battery model): the 45 mm runners' boards pass one former (F-05L); the 60 mm ones passed two
    assert len(passed) >= 1
    for former in passed:
        assert len(former.outline.faces()) == 1
        for side in (1.0, -1.0):
            assert former.outline.is_inside(bd.Vector(side * 0.048, -0.0007, 0.0))  # the tab in the crutch
            assert former.outline.is_inside(bd.Vector(side * 0.048, -0.010, 0.0))  # the leg under it
            assert not former.outline.is_inside(bd.Vector(side * 0.0523, -0.010, 0.0))
    ahead = next(p for p in built.kit.parts if p.label == "F-02L")
    assert ahead.outline.is_inside(bd.Vector(0.0523, -0.010, 0.0))


def test_the_stringers_end_at_the_backing() -> None:
    built = _foam_kit(LOADED, LOADED_ARM)
    own = [part_solid(p, S) for p in _own(built.kit)]
    strips = solids(built, ("ST-",))
    assert strips and all(common_m3(strip, solid) <= CLASH_M3 for strip in strips.values() for solid in own)
    # re-pinned (battery model): the runners start at x = 469.3 mm, was 454.3 mm (RUNNER_M)
    assert any(b.bounding_box().max.X < 0.4694 and b.bounding_box().max.Z < -0.04 for b in strips.values())


# ----------------------------------------------------------------------------------------------------- the checks ---
@pytest.mark.parametrize(("station", "arm"), PLACES)
def test_every_step_from_the_foam_to_the_pod_holds(station: float, arm: Optional[float]) -> None:
    built = _foam_kit(station, arm)
    report = built.kit.landing
    assert report is not None and len(report.checks) == 9
    assert all(check.ratio <= 1.0 for check in report.checks), [c for c in report.checks if c.ratio > 1.0]
    assert dict(report.peaks_g) == {a: pytest.approx(PEAK_G) for a in (0.0, 1.0, 3.0, 5.0, 7.0)}
    assert not any("what is behind the foam" in fault for fault in report.faults)


def test_the_panel_and_the_blocks_by_hand() -> None:
    """In mm and N. A runner pushes 0.475 x 15 = 7.125 N on each mm. Its middle is 35.09 mm from the pod's middle and the
    blocks' middle 47.85, so the panel bends by 7.125 x 12.76 = 90.9 N mm a mm, on 6 mm of plywood."""
    kit = _foam_kit(0.30).kit
    line = 0.475 * 15.0
    pod = _found().pod
    middle = 1e3 * (0.5 * pod.width_m - pod.corner_radius_m) - 7.5
    block = 1e3 * 0.5 * pod.width_m - 1.5 - 3.0 - 3.0
    bent = 6.0 * line * (block - middle) / 6.0**2
    assert _ratio(kit, "belly panel bent") == pytest.approx(1.5 * bent / 50.9, rel=1e-6)
    assert _ratio(kit, "belly panel sheared") == pytest.approx(1.5 * 1.5 * line / 6.0 / 3.20, rel=1e-6)
    glue = line / 12.0 + 6.0 * line * 3.0 / 12.0**2
    assert _ratio(kit, "corner blocks' glue") == pytest.approx(1.5 * glue / 3.20, rel=1e-6)
    upper = max(1e3 * _box(p).max.Y for p in _own(kit, "BP-"))
    assert _ratio(kit, "corner blocks crushed") == pytest.approx(1.5 * line / (upper - (block - 3.0)) / 4.1, rel=1e-6)


def _rigid(built: FlatKit) -> tuple[list[tuple[float, float]], float, float]:
    """((x, N) of every mass's push in the landing, the runners' force, where it acts), worked out from the kit's own
    masses: a stiff body pushed up behind its middle also turns."""
    motion = landing_checks._Motion(landing_checks._masses(built.kit, built.sizing, built.layout, built.components, S),
                                    PEAK_G * built.sizing.mtow_kg * G, _runners(built))
    return [(m.x_m, m.kg * motion.at_ms2(m.x_m)) for m in motion.masses], motion.force_n, sum(_runners(built)) / 2


def _runners(built: FlatKit) -> tuple[float, float]:
    end = 0.8 * built.layout.pod.length_m
    return end - RUNNER_M, end


@pytest.mark.parametrize(("station", "arm"), PLACES)
def test_the_loads_are_in_balance(station: float, arm: Optional[float]) -> None:
    """All the masses' inertia together is the push of the ground, and it turns them as the push does: behind the
    aircraft nothing is left in the pod."""
    built = _foam_kit(station, arm)
    masses = landing_checks._masses(built.kit, built.sizing, built.layout, built.components, S)
    assert sum(m.kg for m in masses) == pytest.approx(built.sizing.mtow_kg)
    pushes, force, _ = _rigid(built)
    assert sum(n for _, n in pushes) == pytest.approx(force)
    motion = landing_checks._Motion(tuple(dataclasses.replace(m, own_kgm2=0.0) for m in masses), force, _runners(built))
    shear, turning = motion.carried(2.0)
    assert (shear, turning) == (pytest.approx(0.0, abs=1e-6), pytest.approx(0.0, abs=1e-6))


def test_the_pods_section_and_its_glue_by_hand() -> None:
    """The pod closed, without boards: a tube of 1.5 mm balsa round 110.1 x 102.1 mm (re-pinned, battery model: 110.7 mm
    wide before), its corners an eighth of its height. And the boards' glue: half the push on a patch as long as the
    board and as high as the side is flat under the crutch, off its middle."""
    built = _foam_kit(0.30)
    kit = built.kit
    far = belly_backing.Backing((), (0.9, 0.95), RUNNERS_M, (), (0.0, 0.0), (-0.043, -0.0015), (0.0, 0.0), 0.0)
    section = landing_checks._section(built.layout, (), far, 0.30, S)
    w, h, t = 1e3 * _found().pod.width_m, 1e3 * _found().pod.height_m, 1.5
    r = 0.125 * h
    mid, half = r - t / 2, h / 2 - r
    corner = math.pi / 2 * mid * t
    by_hand = (2 * t * (2 * half)**3 / 12 + 2 * (w - 2 * r) * t * (h / 2 - t / 2)**2
               + 4 * corner * (half + 2 * mid / math.pi)**2 + 4 * t * mid**3 * (math.pi / 4 - 2 / math.pi))
    assert section.second_m4 * 1e12 == pytest.approx(by_hand, rel=0.01)
    assert section.furthest_m * 1e3 == pytest.approx(h / 2, rel=0.01)
    board = _box(next(p for p in kit.parts if p.label == "BK-R"))
    long, high, n = board.size.X, half / 1e3 - 0.0015, PEAK_G * built.sizing.mtow_kg * G / 2
    arm = (0.5 * sum(RUNNERS_M) - 0.5 * (board.min.X + board.max.X))
    twist = n * arm * math.hypot(long, high) / 2 / (long * high * (long**2 + high**2) / 12)
    assert _ratio(kit, "boards' glue") == pytest.approx(1.5 * (n / (long * high) + twist) / 0.378e6, rel=2e-3)


def test_an_open_top_bends_the_pod_harder() -> None:
    built = _foam_kit(LOADED, LOADED_ARM)
    masses = landing_checks._masses(built.kit, built.sizing, built.layout, built.components, S)
    motion = landing_checks._Motion(masses, 855.0, _runners(built))
    assert built.kit.landing is not None
    backing = belly_backing.plan(built.layout, [p for p in built.kit.parts if not p.label.startswith(BACKING)],
                                 mock.Mock(body_x_m=(0.3086, 0.4697)), _runners(built), S)

    def ratio(hatches: Sequence) -> float:
        rows = landing_checks._pod_checks(motion, built.layout, hatches, backing, S)
        return next(row.ratio for row in rows if row.name.startswith("pod bent"))
    assert ratio(built.kit.hatches) > 1.2 * ratio(())


# --------------------------------------------------------------------------------------------- not ready, and why ---
def _kit_with(placed: Sequence[PlacedComponent], built: FlatKit) -> Kit:
    return build_kit(built.sizing, built.layout, load_airfoil(built.layout.airfoil), placed, S)


def test_the_unchecked_boom_keeps_the_kit_from_being_ready() -> None:
    """By hand: the masses behind the pod, each at its own deceleration."""
    for place in PLACES:
        built = _foam_kit(*place)
        report, landing = built.kit.side_plates, built.kit.landing
        assert report is not None and landing is not None and not report.is_ready
        behind = [(x - built.layout.pod.length_m, n) for x, n in _rigid(built)[0] if x > built.layout.pod.length_m]
        assert landing.boom_n == pytest.approx(sum(n for _, n in behind), rel=1e-6)
        assert landing.boom_nm == pytest.approx(sum(arm * n for arm, n in behind), rel=1e-6)
        assert 150.0 < landing.boom_n < 300.0
        said = f"about {landing.boom_n:.0f} N, {landing.boom_nm:.0f} N m where the boom leaves the pod"
        assert said in str(report.fault) and report.fault == report.mount_fault
        assert "Do not build or fly this kit: nothing has checked that its tail boom" in built.kit.notes[0]


def test_a_kit_without_room_for_the_backing_is_not_ready() -> None:
    built = _foam_kit(0.30)
    with mock.patch.object(belly_backing, "LEAST_AHEAD_M", 0.2):
        kit = _kit_with(built.components, built)
    assert kit.side_plates is not None and not kit.side_plates.is_ready
    assert "nothing can stand behind the foam of its belly: the boards behind it can only start at x = 289 mm" in str(
        kit.side_plates.fault)
    assert _own(kit) == []


def test_something_in_the_backings_place_is_named() -> None:
    """A box on the belly between the boards, where the panel goes."""
    built = _foam_kit(0.30)
    box = PlacedComponent("ballast", "box", 0.1, (0.030, 0.030, 0.010), (0.480, 0.0, -0.0445), is_internal=False)
    fault = str(_kit_with((*built.components, box), built).side_plates.fault)
    assert "does not carry a landing" in fault and "ballast" in fault


def test_a_weak_step_is_named_with_its_ratio() -> None:
    built = _foam_kit(0.30)
    with mock.patch.object(landing_checks, "BIRCH_PLY_BENDING_PA", 10e6):
        fault = str(_kit_with(built.components, built).side_plates.fault)
    assert "does not carry a landing: belly panel bent across the pod, 2.27 times its limit" in fault


def test_the_gate_asks_for_no_other_pod() -> None:
    sizing, bom = contents_design("g1_epp_hand")
    refusal = kit_gate.pod_refusal(sizing, bom, _found().pod, S)
    assert refusal is not None and refusal.grows is None and "its tail boom" in refusal.text


# --------------------------------------------------------------------------------------------- the wing and the words ---
def test_the_wings_joint_gets_half_the_peak() -> None:
    """A flat pod's joint at half the runners' peak, and gravity; within its limits. Re-pinned (battery model): its
    worst check is at 0.612 of its limit on the pinned record's smaller pod (it was below 0.6 on the 3.796 kg one)."""
    built = _foam_kit(0.30)
    sizing, layout, kit = built.sizing, built.layout, built.kit
    cases = joint_cases(sizing, layout, kit.spar, S)
    case = next(c for c in cases if c.name == "belly landing")
    assert flat_peak_ms2(sizing.mtow_kg, 3e5) / G == pytest.approx(PEAK_G)
    wings = wing_shares(sizing, layout)[0] * sizing.mtow_kg
    assert -case.lift_n == pytest.approx(wings * (0.5 * PEAK_G + 1.0) * G)
    assert kit.tabs is not None
    worst = max(check.ratio for check in flat_checks(kit.tabs, (case,), S))
    assert worst == pytest.approx(0.6124, abs=5e-4) and worst < 1.0


def test_the_sheet_says_how_to_build_and_how_to_land() -> None:
    notes = _foam_kit(LOADED, LOADED_ARM).kit.notes
    build = next(n for n in notes if n.startswith("Belly backing"))
    assert "The grain of the outer plies of every BP sheet must run ACROSS the pod" in build
    assert "Every check of the way from the foam to the pod passes, the tightest at 0." in build
    land = next(n for n in notes if n.startswith("Belly landing"))
    for words in ("come down level to 5° nose-up", "x = 469 to 514 mm", "about 21 g at any of these attitudes",
                  "a sideways skid", "the camera's mount", "half the peak", "trays have a note of their own"):
        assert words in land
    assert "tray and strap" not in land  # `slider_mounts` checks them
    order = next(n for n in notes if n.startswith("Order of assembly"))
    assert order.index("BK-R") < order.index("BC-R1a") < order.index("BP-1a") < order.index("once the stringers")


def test_boards_can_slide_in_where_the_order_says() -> None:
    """No part of the backing is among what cannot get to its place."""
    for place in PLACES:
        fault = str(_foam_kit(*place).kit.side_plates.fault)
        assert "cannot get to its place" not in fault


def test_random_masses_stay_in_balance() -> None:
    rnd = random.Random(SEED)
    for _ in range(300):
        masses = tuple(landing_checks._Mass(rnd.uniform(-0.05, 1.2), rnd.uniform(0.01, 1.0), 0.0) for _ in range(9))
        x0 = rnd.uniform(0.2, 0.5)
        motion = landing_checks._Motion(masses, rnd.uniform(100.0, 3000.0), (x0, x0 + rnd.uniform(0.04, 0.12)))
        assert motion.carried(3.0) == (pytest.approx(0.0, abs=1e-6), pytest.approx(0.0, abs=1e-6))
