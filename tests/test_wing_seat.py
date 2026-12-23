"""Where the wing meets the pod (pod and boom plan, Task 6): one rule for its height and for the spar's joint. A round
pod keeps today's figures to the last bit; a flat-sided pod carries the wing on its top. No design is flat yet, so the
flat pods here are explicit, and the expected heights are worked out from the pod, the stock and the wing's planform."""

import copy
import math
import pickle
import random
from pathlib import Path
from typing import Final

import pytest

from src.agent import nodes
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.state import SizingOutput
from src.tools import clearances
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import WING_STATION_SCAN, AircraftLayout, layout_from_sizing
from src.tools.aero_cad.root_blend import scaled_section
from src.tools.sizing.epp_mass import wing_spar_inputs
from src.tools.sizing.errors import NeitherPowertrainError, SparTubeError
from src.tools.sizing.pod_record import record_of
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.wing_seat import SADDLE_BASE_M, SOCKET_OD_STEP_MAX_M, wing_joint_y_m, wing_z_root_m
from tests.reference_designs import CASES

SEED: Final[int] = 6
RANDOM_CASES: Final[int] = 300
G1_POD: Final[PodShape] = PodShape.flat(0.111, 0.106, 0.687)
# Task 5's pods from the contents, W x H x L; g3's is a shell pod
FLAT_PODS: Final[dict[str, PodShape]] = {
    "g1": G1_POD, "g1_vtail": PodShape.flat(0.116, 0.110, 0.707), "g1_hand": PodShape.flat(0.122, 0.117, 0.687),
    "g1_epp_hand": PodShape.flat(0.110, 0.105, 0.643), "g2": PodShape.flat(0.167, 0.215, 1.494),
    "g2_vtail": PodShape.flat(0.167, 0.219, 1.581), "g3": PodShape.flat(0.422, 0.683, 4.751)}


def _on(sizing: SizingOutput, pod: PodShape) -> SizingOutput:
    return sizing.model_copy(update={"pod": record_of(pod), "fuselage_diameter_m": pod.equivalent_diameter_m,
                                     "fuselage_length_m": pod.length_m})


def _root_chord_m(sizing: SizingOutput) -> float:
    return 2.0 * sizing.wing_area_m2 / (sizing.wingspan_m * 1.5)  # a taper of 0.5


# ------------------------------------------------------------------------------------------ round pods ---
def test_a_round_pod_keeps_todays_wing_height_and_joint() -> None:
    pod = PodShape.round_pod(0.2, 1.0)
    assert wing_z_root_m(pod, 0.018, 0.005) == 0.25 * 0.2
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
        assert wing_z_root_m(pod, rnd.uniform(0.01, 0.1), rnd.uniform(0.0, 0.03)) == z
        assert wing_joint_y_m(section, pod) == math.sqrt(max(section.half_width_m**2 - z**2, 0.0))


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_round_layouts_wing_height_is_exactly_todays(designs: dict, case: str) -> None:
    layout = layout_from_sizing(designs[case][0], 0.30)
    assert layout.pod.is_round and layout.wing.z_root_m == 0.25 * layout.pod.width_m


# ------------------------------------------------------------------------------------------- flat pods ---
def test_a_flat_pod_carries_the_socket_above_its_top() -> None:
    pod = PodShape.flat(0.116, 0.097, 0.68)
    # axis = top 48.5 + base 3 + web 2 + half of (18 + 4) = 64.5 mm; the chord line is 5 mm of camber below it
    assert wing_z_root_m(pod, 0.018, 0.005) == pytest.approx(0.0595)
    assert wing_joint_y_m(pod.section_at(0.3), pod) == pytest.approx(0.058)


def test_the_socket_stands_clear_of_the_base_on_random_flat_pods() -> None:
    """The fattest socket's underside is the base and the web above the pod's top; the joint is the pod's side there."""
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        pod = PodShape.flat(rnd.uniform(0.08, 0.5), rnd.uniform(0.07, 0.7), rnd.uniform(0.4, 5.0))
        thickness, camber, fraction = rnd.uniform(0.01, 0.14), rnd.uniform(-0.005, 0.03), rnd.uniform(0.25, 0.80)
        axis = wing_z_root_m(pod, thickness, camber) + camber
        assert axis - (thickness + 0.004) / 2 - pod.height_m / 2 == pytest.approx(0.005, abs=1e-12)
        assert wing_joint_y_m(pod.section_at(fraction * pod.length_m), pod) == pytest.approx(pod.width_m / 2)


def test_a_flat_pods_joint_follows_its_width_on_the_tapers() -> None:
    assert wing_joint_y_m(G1_POD.section_at(0.15 * 0.687), G1_POD) == pytest.approx(0.9 * 0.0555)


def test_the_base_is_the_kits_plywood_and_the_web_the_kits() -> None:
    assert SADDLE_BASE_M == DEFAULT_FABRICATION.sheet_for("plate").thickness_m
    flush = wing_z_root_m(G1_POD, 0.018, 0.0) - 0.5 * (0.018 + SOCKET_OD_STEP_MAX_M)
    assert flush == pytest.approx(0.053 + SADDLE_BASE_M + clearances.MIN_WEB_M, abs=1e-12)


@pytest.mark.parametrize("bad", [(0.0, 0.005), (-0.018, 0.005), (math.nan, 0.005), (0.018, math.inf)])
def test_a_non_physical_root_section_is_refused(bad: tuple[float, float]) -> None:
    with pytest.raises(ValueError, match="wing root"):
        wing_z_root_m(G1_POD, *bad)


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


def lowest_root_point_m(layout: AircraftLayout) -> float:
    """Height of the lowest point of the wing's root section, blended root included. The dihedral lifts the rest."""
    section = scaled_section(load_airfoil(layout.airfoil), layout.root_thickness_scale)
    return layout.wing.z_root_m + layout.wing.root_chord_m * min(z for _, z in section.coordinates)


@pytest.mark.parametrize("scale", [1.0, 1.15])
@pytest.mark.parametrize("case", sorted(CASES))
def test_a_references_wing_seats_on_its_flat_pod(designs: dict, case: str, scale: float) -> None:
    """The spar's axis stands over the pod's top by the base, the web and half the thickest socket the root could take;
    so a socket never meets the base, and the wing's lowest point is clear of the pod's cover."""
    pod = FLAT_PODS[case]
    layout = layout_from_sizing(_on(designs[case][0], pod).model_copy(update={"root_thickness_scale": scale}), 0.30)
    base, chord = load_airfoil(layout.airfoil), _root_chord_m(designs[case][0])
    top, thickness = pod.height_m / 2, scale * base.thickness_ratio * chord
    axis = layout.wing.z_root_m + float(base.to_asb().local_camber(0.25)) * chord
    assert axis - top == pytest.approx(0.003 + 0.002 + (thickness + 0.004) / 2, abs=1e-9)
    assert lowest_root_point_m(layout) - top >= 0.005  # the base plate and the web fit under the wing's skin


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
        assert z == pytest.approx(layout.wing.z_at(y)) and z > pod.height_m / 2


# --------------------------------------------------------------------------- every reader of the joint ---
def test_sizing_and_both_kits_put_the_spar_joint_at_the_flat_side(designs: dict) -> None:
    pytest.importorskip("build123d")
    from src.tools.fabrication import epp_kit, spar_choice  # noqa: PLC0415

    epp = _on(designs["g1_epp_hand"][0], FLAT_PODS["g1_epp_hand"])
    assert epp_kit.kit_wing_spar_inputs(epp, DEFAULT_FABRICATION).joint_y_m == pytest.approx(0.055, abs=1e-12)
    assert epp_kit.layout_joint_y_m(layout_from_sizing(epp, 0.30)) == pytest.approx(0.055, abs=1e-12)
    g1 = _on(designs["g1"][0], G1_POD)
    layout = layout_from_sizing(g1, 0.30)
    inputs = spar_choice._spar_inputs(g1, layout, load_airfoil(layout.airfoil), DEFAULT_FABRICATION)
    assert inputs.joint_m == pytest.approx(0.0555, abs=1e-12)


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
