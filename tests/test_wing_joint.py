"""The wing's joint settled on a flat pod (pod and boom plan, Task 8a), on the four Group 1 references as closed on
2026-12-23 (tests/data/closed_designs/README.txt), each on the pod its contents need. No design is flat yet, so the pods
are explicit. Expected wood is worked out here from the load cases, and measured on the plates the wing box gives."""

import dataclasses
from typing import Any, Final

import pytest

pytest.importorskip("build123d")
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings, TubeStock  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing  # noqa: E402
from src.tools.fabrication import wing_joint  # noqa: E402
from src.tools.fabrication.fuselage_parts import wing_box_mount, wing_box_plate_gap_m  # noqa: E402
from src.tools.fabrication.flat_box import boss_top_m  # noqa: E402
from src.tools.fabrication.spar_choice import wing_spar_choice  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable, SparPlan, plate_loads  # noqa: E402
from src.tools.fabrication.wing_joint import seated_layout, settled_joint  # noqa: E402
from src.tools.fabrication.wing_joint_loads import joint_cases  # noqa: E402
from src.tools.sizing.pod_record import record_of  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.tools.sizing.wing_seat import HOLE_ALLOWANCE_M, WingJoint, least_pod_width_m, tube_depth_m  # noqa: E402
from tests.pod_fixtures import closed_design  # noqa: E402
from tests.test_wing_seat import FLAT_PODS  # noqa: E402

S: Final[FabricationSettings] = DEFAULT_FABRICATION
STATIONS: Final[dict[str, float]] = {"g1": 0.36, "g1_epp_hand": 0.30, "g1_hand": 0.30}


@dataclasses.dataclass(frozen=True)
class Flat:
    sizing: SizingOutput
    layout: AircraftLayout


def closed_on(case: str, pod: PodShape, station: float) -> Flat:
    """The closed design `case` on a flat pod, without a joint of its own."""
    closed, bom = closed_design(case)  # Task 17a: the hand-launched cases' pinned flat-kit inputs (pod_fixtures)
    sizing = closed.model_copy(update={
        "pod": record_of(pod), "fuselage_diameter_m": pod.equivalent_diameter_m, "fuselage_length_m": pod.length_m})
    return Flat(sizing, layout_from_sizing(sizing, station, None, bom.cruise_propeller.diameter_m))


def _flat(case: str) -> Flat:
    return closed_on(case, FLAT_PODS[case], STATIONS[case])


def _kits_spar(flat: Flat, layout: AircraftLayout, settings: FabricationSettings = S) -> SparPlan:
    return wing_spar_choice(flat.sizing, layout, load_airfoil(layout.airfoil), settings, strict_pin=False,
                            fit_overwrap=False)


# ---------------------------------------------------------------------------------------------- the loop ---
# Task 17b re-pin: g1 14 -> 16 mm, 112.2 -> 102.0 mm (closed design regenerated 2026-12-29, gust cap); the pinned
# hand-launched inputs g1_epp_hand 20 -> 18 mm, 110.7 -> 99.2 mm and g1_hand 24 -> 22 mm, 123.8 -> 113.7 mm (gust cap:
# the wing's gust load capped, manoeuvre n = 4 governs)
@pytest.mark.parametrize(("case", "sleeve_mm", "width_mm"), [("g1", 16, 102.26), ("g1_epp_hand", 18, 99.2),
                                                              ("g1_hand", 22, 113.7)])
def test_the_joint_settles_and_only_ever_grows(case: str, sleeve_mm: float, width_mm: float,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """Sleeves and widths as found by hand-set wing heights on 2026-12-23 (the plan's table for option B),
    1 mm wider for a wrap laid by hand."""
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
    """A pod narrower than g1_hand's wrap needs (110.0 mm; the wrap needs 113.7 mm): the joint has to say how wide it
    must be. Task 17b: the 121.9 mm pod of its contents is no longer too narrow since the gust cap (the wrap needed
    123.8 mm), so the pod here is narrower than the wrap's."""
    narrow = closed_on("g1_hand", PodShape.flat(0.1100, 0.1145, 0.687), STATIONS["g1_hand"])
    assert least_pod_width_m(settled_joint(narrow.sizing, narrow.layout, S)) == pytest.approx(0.1137, abs=1e-4)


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
@pytest.mark.parametrize("case", sorted(STATIONS))
def test_the_plates_find_the_wood_the_check_asks_for(case: str) -> None:
    """Measured on the wing box as the kit's own code places it in the seated wing's pod: the plate under its web, and
    a boss on its inner face that goes up to the same web. The wood just ahead of the sleeve passes on what the fore tab
    holds, on one plane 3 mm thick at 7 MPa over 1.5."""
    flat = _flat(case)
    joint = settled_joint(flat.sizing, flat.layout, S)
    layout = seated_layout(flat.sizing, flat.layout, joint)
    spar = _kits_spar(flat, layout)
    mount, cases = wing_box_mount(layout, spar, S), joint_cases(flat.sizing, layout, spar, S)
    socket = mount.holes.socket
    fore, gap = mount.x_min_m + 0.0015, mount.x_max_m - mount.x_min_m - 0.003
    span = mount.y_inner_m + mount.y_outer_m
    held = max(((c.lift_n / 2 + abs(c.roll_nm) / span) * (gap - socket.x_m + fore) + abs(c.torque_nm) / 2) / gap
               for c in cases)
    assert joint.wood_over_m == pytest.approx(held * 1.5 / (0.003 * 7e6), abs=2e-5)
    assert socket.diameter_m - spar.socket.od_m <= HOLE_ALLOWANCE_M
    hole_top = socket.y_m + 0.5 * socket.diameter_m
    plate_over = mount.z_m[1] - hole_top
    assert plate_over >= 0.002
    assert plate_over + boss_top_m(mount, layout.pod, S) - hole_top >= joint.wood_over_m
    assert wing_box_plate_gap_m(layout, spar, S, plate_loads(flat.sizing, S)) >= joint.wrap_length_m - 1e-6


def test_the_wood_over_the_sleeve_moves_the_tubes_down() -> None:
    """The corner that sets the plate's top leaves the boss 7 mm more. The heavier the wing, the less that is enough."""
    lower = {}
    for case, pod in FLAT_PODS.items():
        if case in STATIONS:
            flat = _flat(case)
            joint = settled_joint(flat.sizing, flat.layout, S)
            own = tube_depth_m(pod, joint.socket_od_m, 3.0, joint.wood_over_m, joint.boss_m)
            lower[case] = 1e3 * (own - tube_depth_m(pod, joint.socket_od_m, 3.0))
    # Task 17b re-pin (closed g1 regenerated; gust cap): g1 0.14 -> 0.00, g1_epp_hand 3.94 -> 1.39, g1_hand 8.59 -> 3.71
    assert lower == pytest.approx({"g1": 0.00, "g1_epp_hand": 1.39, "g1_hand": 3.71}, abs=0.02)


# ----------------------------------------------------------------------------------------------- other stock ---
def _with_fat_sleeve() -> FabricationSettings:
    """The default stock with a 2 mm wall on the tube that sleeves g1's 14 mm root: 18 mm outside instead of 16. Task
    17b: g1's root is 14 mm since its closed design was regenerated (it was 12, sleeved 20 for 14); a sleeve of 20 mm or
    more over it makes the 12 mm root the lighter choice, so the fat sleeve is 18 mm."""
    tubes: list[Any] = [t for t in S.tubes if (t.od_m, t.id_m) != (0.016, 0.014)]
    return S.model_copy(update={"tubes": tuple(sorted((*tubes, TubeStock(od_m=0.018, id_m=0.014)),
                                                      key=lambda t: (t.od_m, t.id_m)))})


# the slim joint fits, the fat one reaches the crutch (71 mm: both refused; 75 mm: both fit). Task 17b: was 81 mm
LOW_POD_M: float = 0.073


def test_a_fatter_sleeve_lowers_the_tubes_or_is_refused_by_the_crutch() -> None:
    """Review Focus 5: a sleeve 4 mm over its root tube. It sits lower by half of what it gained; in a low pod the
    plates would come down to the crutch, and that is said in words."""
    fat, flat = _with_fat_sleeve(), _flat("g1")
    slim_joint, joint = settled_joint(flat.sizing, flat.layout, S), settled_joint(flat.sizing, flat.layout, fat)
    assert slim_joint.socket_od_m == pytest.approx(0.016) and joint.socket_od_m == pytest.approx(0.018)
    slim, lowered = (seated_layout(flat.sizing, flat.layout, j) for j in (slim_joint, joint))
    assert slim.wing.z_root_m - lowered.wing.z_root_m == pytest.approx(0.001, abs=2e-4)
    pod = FLAT_PODS["g1"]
    # 81 mm (Task 13e fix round 2): since the wing bolt keeps its hatch's room (ruling R2) the plates sit deeper, and on
    # the 73 mm pod this used even the slim joint is refused; at 81 mm the slim one fits and the fat one does not
    low = closed_on("g1", PodShape.flat(pod.width_m, LOW_POD_M, pod.length_m), STATIONS["g1"])
    assert settled_joint(low.sizing, low.layout, S).socket_od_m == pytest.approx(0.016)
    with pytest.raises(KitUnavailable, match="reach down to the crutch"):
        settled_joint(low.sizing, low.layout, fat)


def test_the_bosss_skirt_reaches_the_crutch_before_the_plate_does() -> None:
    """The plate keeps 2 mm under the hole, the boss at least 6: a pod between the two is refused for the boss."""
    pod = FLAT_PODS["g1"]
    joint = settled_joint(_flat("g1").sizing, _flat("g1").layout, S)
    half_hole = 0.5 * (joint.socket_od_m + HOLE_ALLOWANCE_M)  # Task 17b: g1's sleeve is 16 mm (was 14: 7.25 mm)
    hole_bottom = tube_depth_m(pod, joint.socket_od_m, 0.0, joint.wood_over_m, joint.boss_m) + half_hole
    for under, is_refused in ((0.0059, True), (0.0061, False)):
        # both halves of the pod count: the corner's radius follows its height, so the height is worked out by steps
        height = 2.0 * (hole_bottom + under + 0.0015)
        for _ in range(20):
            low = PodShape.flat(pod.width_m, height, pod.length_m)
            seat = tube_depth_m(low, joint.socket_od_m, 0.0, joint.wood_over_m, joint.boss_m) + half_hole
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
