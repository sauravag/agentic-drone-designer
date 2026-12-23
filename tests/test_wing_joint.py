"""The wing's joint settled on a flat pod (pod and boom plan, Task 8a), on the four Group 1 references as closed on
2026-12-23 (tests/data/closed_designs/README.txt), each on the pod its contents need. No design is flat yet, so the pods
are explicit. Expected wood is worked out here from the load cases, and measured on the plates the wing box gives."""

import dataclasses
import json
import random
from pathlib import Path
from typing import Any, Final

import pytest

pytest.importorskip("build123d")
from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings, TubeStock  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing  # noqa: E402
from src.tools.fabrication import wing_joint  # noqa: E402
from src.tools.fabrication.fuselage_parts import wing_box_mount, wing_box_plate_gap_m  # noqa: E402
from src.tools.fabrication.side_plate_tabs import (GluePatch, SidePlate, TabGeometry,  # noqa: E402
                                                   least_wood_over_sleeve_m, plate_checks)
from src.tools.fabrication.spar_choice import wing_spar_choice  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable, SparPlan, plate_loads  # noqa: E402
from src.tools.fabrication.wing_joint import seated_layout, settled_joint  # noqa: E402
from src.tools.fabrication.wing_joint_loads import JointCase, joint_cases  # noqa: E402
from src.tools.sizing.pod_record import record_of  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.tools.sizing.wing_seat import HOLE_ALLOWANCE_M, WingJoint, least_pod_width_m, tube_depth_m  # noqa: E402
from tests.test_wing_seat import FLAT_PODS  # noqa: E402

S: Final[FabricationSettings] = DEFAULT_FABRICATION
CLOSED_DIR: Final[Path] = Path(__file__).parent / "data" / "closed_designs"
STATIONS: Final[dict[str, float]] = {"g1": 0.36, "g1_vtail": 0.43, "g1_epp_hand": 0.30, "g1_hand": 0.30}
SEED: Final[int] = 81
RANDOM_CASES: Final[int] = 300


@dataclasses.dataclass(frozen=True)
class Flat:
    sizing: SizingOutput
    layout: AircraftLayout


def closed_on(case: str, pod: PodShape, station: float) -> Flat:
    """The closed design `case` on a flat pod, without a joint of its own."""
    def read(name: str) -> dict[str, Any]:
        return json.loads((CLOSED_DIR / f"{case}_{name}.json").read_text(encoding="utf-8"))
    sizing = SizingOutput.model_validate(read("sizing")).model_copy(update={
        "pod": record_of(pod), "fuselage_diameter_m": pod.equivalent_diameter_m, "fuselage_length_m": pod.length_m})
    bom = SelectedBOM.model_validate(read("bom"))
    return Flat(sizing, layout_from_sizing(sizing, station, None, bom.cruise_propeller.diameter_m))


def _flat(case: str) -> Flat:
    return closed_on(case, FLAT_PODS[case], STATIONS[case])


def _kits_spar(flat: Flat, layout: AircraftLayout, settings: FabricationSettings = S) -> SparPlan:
    return wing_spar_choice(flat.sizing, layout, load_airfoil(layout.airfoil), settings, strict_pin=False,
                            fit_overwrap=False)


# ---------------------------------------------------------------------------------------------- the loop ---
@pytest.mark.parametrize(("case", "sleeve_mm", "width_mm"), [("g1", 14, 111.2), ("g1_vtail", 16, 110.35),
                                                              ("g1_epp_hand", 20, 109.7), ("g1_hand", 24, 122.8)])
def test_the_joint_settles_and_only_ever_grows(case: str, sleeve_mm: float, width_mm: float,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """Sleeves and widths as found by hand-set wing heights on 2026-12-23 (the plan's table for option B)."""
    flat, asked, real = _flat(case), [], wing_joint.seated_layout

    def record(sizing: SizingOutput, layout: AircraftLayout, joint: WingJoint) -> AircraftLayout:
        asked.append(joint)
        return real(sizing, layout, joint)
    monkeypatch.setattr(wing_joint, "seated_layout", record)
    joint = settled_joint(flat.sizing, flat.layout, S)
    assert 1 <= len(asked) <= 3 and asked[-1] == joint
    for before, after in zip(asked, asked[1:]):
        assert all(b <= a for b, a in zip(dataclasses.astuple(before), dataclasses.astuple(after)))
    assert joint.socket_od_m == pytest.approx(sleeve_mm / 1e3) and joint.boss_m == pytest.approx(0.003)
    assert least_pod_width_m(joint) == pytest.approx(width_mm / 1e3, abs=1e-4)
    seated = real(flat.sizing, flat.layout, joint)
    assert _kits_spar(flat, seated).socket.od_m == joint.socket_od_m  # the kit's own spar at that height


def test_a_pod_too_narrow_for_the_wrap_still_learns_its_least_width() -> None:
    """g1_hand's contents alone give 121.9 mm, where the wrap does not fit: the joint has to say how wide it must be."""
    narrow = closed_on("g1_hand", PodShape.flat(0.1219, 0.1145, 0.687), STATIONS["g1_hand"])
    assert least_pod_width_m(settled_joint(narrow.sizing, narrow.layout, S)) == pytest.approx(0.1228, abs=1e-4)


def test_a_joint_keeps_the_largest_sizes_seen_but_the_last_rounds_boss(monkeypatch: pytest.MonkeyPatch) -> None:
    """A lower wing may take a slimmer sleeve again; keeping the fatter one is what ends the loop. A boss raises the
    tubes by the wood it adds, so one that the last round's plates do not have may not count."""
    flat = _flat("g1")
    found = iter([WingJoint(0.020, 0.080, 0.003, 0.004), WingJoint(0.016, 0.095, 0.0, 0.012),
                  WingJoint(0.014, 0.090, 0.0, 0.004)])
    monkeypatch.setattr(wing_joint, "_kit_joint", lambda *_: next(found))
    joint = settled_joint(flat.sizing, flat.layout, S)
    assert joint == WingJoint(0.020, 0.095, 0.0, 0.012)
    pod = flat.layout.pod  # so the plate alone has the 12 mm: the hole's top is that far under the plate's
    plate_top = 0.0035 + pod.corner_radius_m - 0.0035
    assert tube_depth_m(pod, 0.020, 0.0, joint.wood_over_m, joint.boss_m) == pytest.approx(plate_top + 0.012 + 0.01025)


def test_a_joint_that_never_settles_is_refused_in_words(monkeypatch: pytest.MonkeyPatch) -> None:
    flat, wood = _flat("g1"), iter(range(5, 1000))
    monkeypatch.setattr(wing_joint, "_kit_joint", lambda *_: WingJoint(0.020, 0.080, 0.003, 1e-3 * next(wood)))
    with pytest.raises(KitUnavailable, match="does not settle"):
        settled_joint(flat.sizing, flat.layout, S)


# ------------------------------------------------------------------------------------ the wood over the sleeve ---
def _wood_by_hand_m(cases: tuple[JointCase, ...], span_m: float, lever_m: float) -> float:
    """Two planes 3 mm thick at 7 MPa over 1.5: the heavier wing's lift and the pin's share of the torque."""
    load = max(abs(c.lift_n) / 2 + abs(c.roll_nm) / span_m + abs(c.torque_nm) / 2 / lever_m for c in cases)
    return load * 1.5 / (2 * 0.003 * 7e6)


def _geometry(span_m: float, lever_m: float, plate_over_m: float, boss_over_m: float) -> TabGeometry:
    plate = SidePlate(depth_m=0.03, hole_m=0.02, sleeve_od_m=0.02, over_m=plate_over_m, under_m=1.0,
                      boss_over_m=boss_over_m, boss_under_m=1.0, boss_glue_m2=1e-3,
                      lap=GluePatch(1e-3, 1e-9, 0.01, 0.0), pin_from_pin_tab_m=0.01, bolt_from_pin_tab_m=0.02, holes=())
    return TabGeometry(tab_sheets=1, former_sheets=1, tab_height_m=0.01, wood_over_m=0.02, posts_m=0.02,
                       gap_m=0.02 + lever_m + 0.01, socket_m=0.02, plate_span_m=span_m, plate=plate)


def _over_the_sleeve(geometry: TabGeometry, cases: tuple[JointCase, ...]) -> float:
    return next(c.ratio for c in plate_checks(geometry, cases, S) if c.name == "plate over the sleeve")


def test_the_wood_asked_for_is_the_checks_own_limit() -> None:
    """300 random joints: with that wood over the sleeve, the check the kit reports is at 1, by hand too."""
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        cases = tuple(JointCase(str(k), rnd.uniform(-900.0, 900.0), rnd.uniform(-20.0, 20.0), rnd.uniform(-60.0, 60.0))
                      for k in range(3))
        span, lever, share = rnd.uniform(0.06, 0.3), rnd.uniform(0.02, 0.3), rnd.uniform(0.1, 0.9)
        wood = least_wood_over_sleeve_m(cases, span, lever, S)
        assert wood == pytest.approx(_wood_by_hand_m(cases, span, lever), rel=1e-12)
        assert _over_the_sleeve(_geometry(span, lever, share * wood, (1 - share) * wood), cases) == pytest.approx(1.0)


@pytest.mark.parametrize("case", sorted(STATIONS))
def test_the_plates_find_the_wood_the_check_asks_for(case: str) -> None:
    """Measured on the wing box as the kit's own code places it in the seated wing's pod: the plate under its web, and
    a boss on its inner face that goes up to the same web."""
    flat = _flat(case)
    joint = settled_joint(flat.sizing, flat.layout, S)
    layout = seated_layout(flat.sizing, flat.layout, joint)
    spar = _kits_spar(flat, layout)
    mount, cases = wing_box_mount(layout, spar, S), joint_cases(flat.sizing, layout, spar, S)
    socket = mount.holes.socket
    span, lever = mount.y_inner_m + mount.y_outer_m, mount.holes.pin.x_m - socket.x_m
    assert joint.wood_over_m == pytest.approx(_wood_by_hand_m(cases, span, lever), rel=1e-9)
    assert socket.diameter_m - spar.socket.od_m <= HOLE_ALLOWANCE_M
    hole_top = socket.y_m + 0.5 * socket.diameter_m
    plate_over = mount.z_m[1] - hole_top
    boss_over = layout.pod.full_section.inset(0.0035).half_height_at(mount.y_inner_m) - hole_top
    assert plate_over >= 0.002
    assert _over_the_sleeve(_geometry(span, lever, plate_over, boss_over), cases) <= 1.0
    assert wing_box_plate_gap_m(layout, spar, S, plate_loads(flat.sizing, S)) >= joint.wrap_length_m - 1e-6


def test_only_the_heaviest_joint_moves_the_tubes_down() -> None:
    """The corner that sets the plate's top leaves the boss 7 mm more. On g1_hand that is not enough."""
    lower = {}
    for case, pod in FLAT_PODS.items():
        if case in STATIONS:
            flat = _flat(case)
            joint = settled_joint(flat.sizing, flat.layout, S)
            own = tube_depth_m(pod, joint.socket_od_m, 3.0, joint.wood_over_m, joint.boss_m)
            lower[case] = 1e3 * (own - tube_depth_m(pod, joint.socket_od_m, 3.0))
    assert lower == {"g1": 0.0, "g1_vtail": 0.0, "g1_epp_hand": 0.0, "g1_hand": pytest.approx(2.18, abs=0.05)}


# ----------------------------------------------------------------------------------------------- other stock ---
def _with_fat_sleeve() -> FabricationSettings:
    """The default stock with a 4 mm wall on the tube that sleeves g1's 12 mm root: 20 mm outside instead of 14."""
    tubes: list[Any] = [t for t in S.tubes if t.od_m != 0.014]
    return S.model_copy(update={"tubes": tuple(sorted((*tubes, TubeStock(od_m=0.020, id_m=0.012)),
                                                      key=lambda t: t.od_m))})


def test_a_fatter_sleeve_lowers_the_tubes_or_is_refused_by_the_crutch() -> None:
    """Review Focus 5: a sleeve 8 mm over its root tube. It sits lower by half of what it gained; in a low pod the
    plates would come down to the crutch, and that is said in words."""
    fat, flat = _with_fat_sleeve(), _flat("g1")
    slim_joint, joint = settled_joint(flat.sizing, flat.layout, S), settled_joint(flat.sizing, flat.layout, fat)
    assert slim_joint.socket_od_m == pytest.approx(0.014) and joint.socket_od_m == pytest.approx(0.020)
    slim, lowered = (seated_layout(flat.sizing, flat.layout, j) for j in (slim_joint, joint))
    assert slim.wing.z_root_m - lowered.wing.z_root_m == pytest.approx(0.003, abs=1e-9)
    pod = FLAT_PODS["g1"]
    low = closed_on("g1", PodShape.flat(pod.width_m, 0.066, pod.length_m), STATIONS["g1"])
    assert settled_joint(low.sizing, low.layout, S).socket_od_m == pytest.approx(0.014)
    with pytest.raises(KitUnavailable, match="reach down to the crutch: .* 20 mm sleeve"):
        settled_joint(low.sizing, low.layout, fat)


def test_the_bosss_skirt_reaches_the_crutch_before_the_plate_does() -> None:
    """The plate keeps 2 mm under the hole, the boss at least 6: a pod between the two is refused for the boss."""
    pod = FLAT_PODS["g1"]
    joint = settled_joint(_flat("g1").sizing, _flat("g1").layout, S)
    hole_bottom = tube_depth_m(pod, joint.socket_od_m, 0.0, joint.wood_over_m, joint.boss_m) + 0.00725
    for under, is_refused in ((0.0059, True), (0.0061, False)):
        # both halves of the pod count: the corner's radius follows its height, so the height is worked out by steps
        height = 2.0 * (hole_bottom + under + 0.0015)
        for _ in range(20):
            low = PodShape.flat(pod.width_m, height, pod.length_m)
            seat = tube_depth_m(low, joint.socket_od_m, 0.0, joint.wood_over_m, joint.boss_m) + 0.00725
            height = 2.0 * (seat + under + 0.0015)
        flat = closed_on("g1", PodShape.flat(pod.width_m, height, pod.length_m), STATIONS["g1"])
        if is_refused:
            with pytest.raises(KitUnavailable, match="boss.* reach down to the crutch"):
                wing_joint._check_above_crutch(flat.layout, joint, S)
            wing_joint._check_above_crutch(flat.layout, dataclasses.replace(joint, boss_m=0.0, wood_over_m=0.0), S)
        else:
            wing_joint._check_above_crutch(flat.layout, joint, S)


def test_a_loose_fit_that_the_tubes_height_does_not_know_is_refused_in_words() -> None:
    """The tubes' height counts 0.5 mm for the sleeve's hole over its tube. With a 0.3 mm fit it is more."""
    flat = _flat("g1_hand")
    loose = S.model_copy(update={"fit_clearance_m": 0.0003})
    with pytest.raises(KitUnavailable, match="fit clearance of 0.3 mm drills the sleeve's hole 0.53 mm over"):
        settled_joint(flat.sizing, flat.layout, loose)


def test_a_wing_no_stock_carries_is_refused_in_words() -> None:
    flat = _flat("g1")
    heavy = flat.sizing.model_construct(**{**dict(flat.sizing), "mtow_kg": 40.0})
    with pytest.raises(KitUnavailable, match="no stock tube"):
        settled_joint(heavy, flat.layout, S)
