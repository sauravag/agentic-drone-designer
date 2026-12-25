"""Where the wing meets the pod (pod and boom plan, Tasks 6 and 8a): one rule for its height, for the spar's joint and
for the least width. A round pod keeps today's figures to the last bit; a flat-sided pod carries the wing's tubes
inside, under its rounded corners. No design is flat yet, so the flat pods here are explicit, and the expected heights
are worked out from the pod, the parts and the wing's planform."""

import copy
import dataclasses
import math
import pickle
import random
import subprocess
import sys
from pathlib import Path
from typing import Final

import pytest

from src.agent import nodes
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.state import SizingOutput
from src.tools import clearances
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import WING_STATION_SCAN, AircraftLayout, layout_from_sizing
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.epp_mass import wing_spar_inputs
from src.tools.sizing.errors import NeitherPowertrainError, SparTubeError
from src.tools.sizing.pod_record import joint_record_of, record_of, wing_joint_of
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.wing_seat import (HOLE_ALLOWANCE_M, SOCKET_OD_STEP_MAX_M, WingJoint, least_pod_width_m,
                                        tube_depth_m, wing_joint_y_m, wing_z_root_m)
from tests.reference_designs import CASES

SEED: Final[int] = 6
RANDOM_CASES: Final[int] = 300
G1_POD: Final[PodShape] = PodShape.flat(0.1113, 0.1032, 0.687)
# The pods from the contents, W x H x L, g1_hand's as wide as its joint's wrap needs; g3's is a shell pod
FLAT_PODS: Final[dict[str, PodShape]] = {
    "g1": G1_POD, "g1_vtail": PodShape.flat(0.1161, 0.1073, 0.707), "g1_hand": PodShape.flat(0.1228, 0.1145, 0.687),
    "g1_epp_hand": PodShape.flat(0.1101, 0.1021, 0.643), "g2": PodShape.flat(0.167, 0.2125, 1.494),
    "g2_vtail": PodShape.flat(0.167, 0.2165, 1.581), "g3": PodShape.flat(0.422, 0.683, 4.751)}
COVER_M, WEB_M, PLATE_M = 0.0015, 0.002, 0.003  # the kit's cover, web of wood and plywood sheet
LEAN: Final[float] = math.tan(math.radians(3.0))  # the wing's dihedral


def _on(sizing: SizingOutput, pod: PodShape) -> SizingOutput:
    return sizing.model_copy(update={"pod": record_of(pod), "fuselage_diameter_m": pod.equivalent_diameter_m,
                                     "fuselage_length_m": pod.length_m})


def _root_chord_m(sizing: SizingOutput) -> float:
    return 2.0 * sizing.wing_area_m2 / (sizing.wingspan_m * 1.5)  # a taper of 0.5


# ------------------------------------------------------------------------------------------ round pods ---
def test_a_round_pod_keeps_todays_wing_height_and_joint() -> None:
    pod = PodShape.round_pod(0.2, 1.0)
    assert wing_z_root_m(pod, 0.018, 0.005, 3.0) == 0.25 * 0.2
    assert wing_joint_y_m(pod.section_at(0.5), pod) == math.sqrt(0.1**2 - 0.05**2)


def test_a_round_pods_height_and_joint_are_exactly_todays_on_random_pods() -> None:
    """The skin's radius at the station against the wing's height; 0 where the pod is slimmer than that, as at its
    ends."""
    rnd = random.Random(SEED)
    for fraction in (0.0, 1.0, *(rnd.random() for _ in range(RANDOM_CASES))):
        diameter = rnd.uniform(0.06, 0.8)
        pod = PodShape.round_pod(diameter, rnd.uniform(3.0, 9.0) * diameter)
        section = pod.section_at(fraction * pod.length_m)
        z = 0.25 * diameter
        assert wing_z_root_m(pod, rnd.uniform(0.01, 0.1), rnd.uniform(0.0, 0.03), rnd.uniform(0.0, 6.0)) == z
        assert wing_joint_y_m(section, pod) == math.sqrt(max(section.half_width_m**2 - z**2, 0.0))


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_round_layouts_wing_height_is_exactly_todays(round_designs: dict, case: str) -> None:
    layout = layout_from_sizing(round_designs[case][0], 0.30)
    assert layout.pod.is_round and layout.wing.z_root_m == 0.25 * layout.pod.width_m


# ------------------------------------------------------------------------------------------- flat pods ---
def test_a_flat_pod_carries_the_tubes_inside_under_its_corner() -> None:
    pod = PodShape.flat(0.112, 0.103, 0.687)  # corner radius 12.875 mm
    # 1.5 + 2 + (12.875 - 3.5) + 2 + (14 + 0.5) / 2 + tan 3 deg x 56 = 25.06 mm below the top
    assert tube_depth_m(pod, 0.014, 3.0) == pytest.approx(0.02506, abs=1e-5)
    assert wing_z_root_m(pod, 0.014, 0.005, 3.0) == pytest.approx(0.0515 - 0.02506 - 0.005, abs=1e-5)
    assert wing_joint_y_m(pod.section_at(0.3), pod) == pytest.approx(0.056)


def test_the_tubes_go_down_for_the_wood_the_sleeve_needs_over_it() -> None:
    """g1_hand's pod, 24 mm sleeve, 15.8 mm of wood over its hole. By hand: the corner's radius inside cover and web is
    14.3125 - 3.5 = 10.8125 mm. The plate's top is that far under the web, 14.3125 mm below the pod's top. The boss
    stands 3 mm further in, where the corner has come down 10.8125 - sqrt(10.8125^2 - 7.8125^2) = 3.3376 mm only: its
    top can be at 6.8376 mm. The hole's top is then at (15.8 + 14.3125 + 6.8376) / 2 = 18.475 mm."""
    pod = PodShape.flat(0.1228, 0.1145, 0.687)
    side = 0.01225 + LEAN * 0.0614
    assert tube_depth_m(pod, 0.024, 3.0, 0.0158, 0.003) == pytest.approx(0.018475 + side, abs=2e-6)
    assert tube_depth_m(pod, 0.024, 3.0) == pytest.approx(0.0163125 + side, abs=1e-9)  # the plate's web alone
    assert tube_depth_m(pod, 0.024, 3.0, 0.0158) == pytest.approx(0.0143125 + 0.0158 + side, abs=1e-9)  # without a boss
    assert tube_depth_m(pod, 0.024, 3.0, 0.008, 0.003) == tube_depth_m(pod, 0.024, 3.0)  # the web is the least


def _corner_drop_m(radius_m: float, inward_m: float) -> float:
    """How far a corner of `radius_m` comes down from the flat top, `inward_m` in from its side."""
    into = max(radius_m - inward_m, 0.0)
    return radius_m - math.sqrt(radius_m**2 - into**2)


def test_the_plate_and_its_boss_find_their_wood_on_random_flat_pods() -> None:
    """At the pod's side the plate, right at the web's edge, and the boss inside it have the wood asked for over the
    hole, and exactly that unless the plate's own web asks for more."""
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        pod = PodShape.flat(rnd.uniform(0.08, 0.5), rnd.uniform(0.07, 0.7), rnd.uniform(0.4, 5.0))
        sleeve, camber, lean = rnd.uniform(0.008, 0.06), rnd.uniform(-0.005, 0.03), rnd.uniform(0.0, 6.0)
        wood, boss = rnd.uniform(0.0, 0.04), rnd.choice((0.0, PLATE_M))
        axis = wing_z_root_m(pod, sleeve, camber, lean, wood, boss) + camber
        at_side = axis + math.tan(math.radians(lean)) * pod.width_m / 2
        hole_top = pod.height_m / 2 - at_side - (sleeve + HOLE_ALLOWANCE_M) / 2  # below the pod's top
        radius = max(pod.corner_radius_m - COVER_M - WEB_M, 0.0)
        over_plate = hole_top - (COVER_M + WEB_M + _corner_drop_m(radius, 0.0))
        over_boss = hole_top - (COVER_M + WEB_M + _corner_drop_m(radius, PLATE_M)) if boss else 0.0
        assert over_plate >= WEB_M - 1e-9 and over_plate + over_boss >= wood - 1e-9
        assert over_plate == pytest.approx(WEB_M, abs=1e-9) or over_plate + over_boss == pytest.approx(wood, abs=1e-9)


def test_a_flat_pods_joint_follows_its_width_on_the_tapers() -> None:
    assert wing_joint_y_m(G1_POD.section_at(0.15 * 0.687), G1_POD) == pytest.approx(0.9 * 0.05565)


@pytest.mark.parametrize(("wrap_mm", "width_mm"), [(92.2, 112.2), (91.3, 111.3), (90.7, 110.7), (103.8, 123.8)])
def test_the_least_width_is_the_wrap_and_twenty_millimetres(wrap_mm: float, width_mm: float) -> None:
    """Each side: cover 1.5, web 2, plate 3 and boss 3 mm; and 1 mm to spare for a wrap laid by hand."""
    joint = WingJoint(socket_od_m=0.014, wrap_length_m=wrap_mm / 1e3, boss_m=0.003, wood_over_m=0.009)
    assert least_pod_width_m(joint) == pytest.approx(width_mm / 1e3, abs=1e-9)
    assert least_pod_width_m(dataclasses.replace(joint, boss_m=0.0)) == pytest.approx(width_mm / 1e3 - 0.006, abs=1e-9)


def test_the_joints_wood_is_the_kits() -> None:
    assert COVER_M == DEFAULT_FABRICATION.fuselage_cover_thickness_m and WEB_M == clearances.MIN_WEB_M
    assert PLATE_M == DEFAULT_FABRICATION.sheet_for("plate").thickness_m


@pytest.mark.parametrize("bad", [(0.0, 0.005, 3.0), (-0.018, 0.005, 3.0), (math.nan, 0.005, 3.0),
                                 (0.018, math.inf, 3.0), (0.018, 0.005, math.nan), (0.018, 0.005, 3.0, -0.001),
                                 (0.018, 0.005, 3.0, 0.009, math.nan)])
def test_a_non_physical_joint_is_refused(bad: tuple[float, ...]) -> None:
    with pytest.raises(ValueError, match="wing's tubes"):
        wing_z_root_m(G1_POD, *bad)


@pytest.mark.parametrize("bad", [(0.0, 0.09, 0.003, 0.009), (0.014, math.inf, 0.003, 0.009),
                                 (0.014, 0.09, -0.003, 0.009), (0.014, 0.09, 0.003, math.nan)])
def test_a_joint_needs_physical_sizes(bad: tuple[float, ...]) -> None:
    with pytest.raises(ValueError, match="wing joint"):
        WingJoint(*bad)


def test_only_a_flat_pod_has_a_tube_depth() -> None:
    with pytest.raises(ValueError, match="round pod"):
        tube_depth_m(PodShape.round_pod(0.16, 0.8), 0.014, 3.0)


def test_the_socket_step_covers_the_default_stock() -> None:
    """Every tube that sleeves a root (`tubes.pick_socket` takes the lightest that carries the moment, so a heavier
    load may ask for the fattest of them) is at most the step wider, and one is exactly that."""
    pytest.importorskip("build123d")
    from src.tools.fabrication.tubes import KitUnavailable, pick_socket  # noqa: PLC0415

    steps = []
    for root in DEFAULT_FABRICATION.tubes:
        for moment_nm in (0.0, 20.0, 60.0, 200.0, 600.0):
            try:
                steps.append(pick_socket(root, float(moment_nm), DEFAULT_FABRICATION).od_m - root.od_m)
            except KitUnavailable:  # no stock tube sleeves this root, or carries this moment
                break
    assert max(steps) == pytest.approx(SOCKET_OD_STEP_MAX_M, abs=1e-9)


def _axis_z_m(layout: AircraftLayout) -> float:
    """The spar's axis at the centreline: the camber line at a quarter of the root's chord."""
    camber = float(load_airfoil(layout.airfoil).to_asb().local_camber(0.25))
    return layout.wing.z_root_m + camber * layout.wing.root_chord_m


@pytest.mark.parametrize("scale", [1.0, 1.15])
@pytest.mark.parametrize("case", ["g1", "g2_vtail", "g3"])
def test_a_design_without_a_joint_takes_its_height_from_the_root(designs: dict, case: str, scale: float) -> None:
    """No kit, so no sleeve is known: the fattest one the root can need, its thickness and the stock's 4 mm step."""
    pod = FLAT_PODS[case]
    sizing = _on(designs[case][0], pod).model_copy(update={"root_thickness_scale": scale})
    assert sizing.wing_joint is None
    layout = layout_from_sizing(sizing, 0.30)
    sleeve = scale * load_airfoil(layout.airfoil).thickness_ratio * _root_chord_m(sizing) + 0.004
    below_top = pod.height_m / 2 - _axis_z_m(layout)
    by_hand = pod.corner_radius_m + WEB_M + (sleeve + 0.0005) / 2 + LEAN * pod.width_m / 2
    assert below_top == pytest.approx(by_hand, abs=1e-9)
    assert below_top < pod.height_m / 2  # above the pod's axis


def test_a_designs_own_joint_sets_the_height(designs: dict) -> None:
    joint = WingJoint(socket_od_m=0.014, wrap_length_m=0.0922, boss_m=0.003, wood_over_m=0.016)
    sizing = _on(designs["g1"][0], G1_POD).model_copy(update={"wing_joint": joint_record_of(joint)})
    layout = layout_from_sizing(sizing, 0.30)
    depth = tube_depth_m(G1_POD, 0.014, 3.0, 0.016, 0.003)
    assert G1_POD.height_m / 2 - _axis_z_m(layout) == pytest.approx(depth, abs=1e-9)


def test_the_joint_is_saved_with_the_design_and_left_out_without_one(designs: dict) -> None:
    sizing = designs["g1"][0]
    assert "wing_joint" not in sizing.model_dump_json() and wing_joint_of(sizing) is None
    joint = WingJoint(socket_od_m=0.014, wrap_length_m=0.0922, boss_m=0.0, wood_over_m=0.0068)
    saved = sizing.model_copy(update={"wing_joint": joint_record_of(joint)}).model_dump_json()
    assert wing_joint_of(SizingOutput.model_validate_json(saved)) == joint


def test_a_built_mass_carries_the_joint() -> None:
    joint = WingJoint(socket_od_m=0.014, wrap_length_m=0.0922, boss_m=0.003, wood_over_m=0.009)
    plain, joined = BuiltMass({}, G1_POD, 0.111), BuiltMass({}, G1_POD, 0.111, wing_joint=joint)
    assert plain.wing_joint is None and joined.wing_joint == joint
    assert plain != joined and hash(joined) == hash(BuiltMass({}, G1_POD, 0.111, wing_joint=joint)) != hash(plain)


def test_the_seat_needs_no_cad_kernel() -> None:
    code = ("import sys, src.tools.sizing.wing_seat, src.tools.sizing.built_mass, src.tools.sizing.pod_record, "
            "src.tools.sizing.mission_solver; sys.exit('build123d' in sys.modules)")
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


@pytest.mark.parametrize("station", [WING_STATION_SCAN[0], WING_STATION_SCAN[-1]])
def test_the_seat_does_not_depend_on_the_wings_station(designs: dict, station: float) -> None:
    sizing = _on(designs["g1"][0], G1_POD)
    assert layout_from_sizing(sizing, station).wing.z_root_m == layout_from_sizing(sizing, 0.30).wing.z_root_m


@pytest.mark.parametrize("case", ["g2", "g2_vtail", "g3"])
def test_lift_rotors_keep_their_clearance_from_the_flat_sides(designs: dict, case: str) -> None:
    """A tenth of the rotor's diameter between each disc and the pod's side, at the wing's new height."""
    pod = FLAT_PODS[case]
    layout = layout_from_sizing(_on(designs[case][0], pod), 0.30)
    assert len(layout.rotor_positions) == 4
    for _, y, z in layout.rotor_positions:
        assert abs(y) - layout.rotor_diameter_m / 2 - pod.width_m / 2 == pytest.approx(0.10 * layout.rotor_diameter_m)
        assert z == pytest.approx(layout.wing.z_at(y))


# --------------------------------------------------------------------------- every reader of the joint ---
def test_sizing_and_both_kits_put_the_spar_joint_at_the_flat_side(designs: dict) -> None:
    pytest.importorskip("build123d")
    from src.tools.fabrication import epp_kit, spar_choice  # noqa: PLC0415

    epp = _on(designs["g1_epp_hand"][0], FLAT_PODS["g1_epp_hand"])
    assert epp_kit.kit_wing_spar_inputs(epp, DEFAULT_FABRICATION).joint_y_m == pytest.approx(0.05505, abs=1e-12)
    assert epp_kit.layout_joint_y_m(layout_from_sizing(epp, 0.30)) == pytest.approx(0.05505, abs=1e-12)
    g1 = _on(designs["g1"][0], G1_POD)
    layout = layout_from_sizing(g1, 0.30)
    inputs = spar_choice._spar_inputs(g1, layout, load_airfoil(layout.airfoil), DEFAULT_FABRICATION)
    assert inputs.joint_m == pytest.approx(0.05565, abs=1e-12)


# ------------------------------------------------------------------------ the refusal carries the width ---
def _refused(pod: PodShape) -> SparTubeError:
    """An EPP wing far too heavy for any stock spar, on `pod`."""
    from src.tools.structures.spar_tube import epp_wing_spar  # noqa: PLC0415

    wing = wing_spar_inputs(60.0, 1.5, 4.25, 4.25**2 / 1.5, pod, 18.0, "sd7037", v_stall_ms=8.3, v_loiter_ms=12.0)
    with pytest.raises(SparTubeError) as refused:
        epp_wing_spar(wing, DEFAULT_FABRICATION)
    return refused.value


@pytest.mark.parametrize("pod", [PodShape.round_pod(0.114, 0.8), PodShape.flat(0.150, 0.090, 0.7)],
                         ids=["round", "flat"])
def test_a_spar_refusal_carries_the_width_of_its_pod_to_the_critic(pod: PodShape) -> None:
    """Sizing failed, so nothing else knows the pod (pre-flight H5). It is the width, never the equivalent diameter or a
    figure worked back from the joint by a round pod's rule."""
    pytest.importorskip("build123d")
    refusal = _refused(pod)
    assert refusal.pod_width_m == pod.width_m
    for clone in (pickle.loads(pickle.dumps(refusal)), copy.copy(refusal)):
        assert (clone.pod_width_m, clone.joint_y_m, str(clone)) == (pod.width_m, refusal.joint_y_m, str(refusal))
    try:
        raise NeitherPowertrainError("neither closes") from refusal
    except NeitherPowertrainError as exc:
        assert nodes.stage_failure("sizing", exc)["wing_capacity"]["pod_m"] == pod.width_m


def test_a_kits_spar_refusal_is_at_the_built_pods_width(designs: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("build123d")
    from src.tools.fabrication import epp_kit  # noqa: PLC0415

    asked = []

    def record(wing: object, *_: object, **__: object) -> None:
        asked.append(wing)
        raise SparTubeError("stop here")
    monkeypatch.setattr(epp_kit, "epp_wing_spar", record)
    sizing = _on(designs["g1_epp_hand"][0], FLAT_PODS["g1_epp_hand"])
    layout = layout_from_sizing(sizing, 0.30, PodShape.flat(0.140, 0.105, 0.643))
    with pytest.raises(epp_kit.KitUnavailable, match="stop here"):
        epp_kit.epp_spar_plan(sizing, layout, DEFAULT_FABRICATION)
    assert (asked[0].pod_width_m, asked[0].joint_y_m) == (0.140, pytest.approx(0.070, abs=1e-12))


# -------------------------------------------------------------------------------------------- one rule ---
def test_only_the_seat_reads_the_round_pods_height_fraction() -> None:
    readers = {path.name for path in Path("src").rglob("*.py") if "WING_Z_FRACTION" in path.read_text(encoding="utf-8")}
    assert readers == {"layouts.py", "wing_seat.py"}
