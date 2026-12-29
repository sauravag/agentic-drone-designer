"""What holds a flat pod's tail on its boom, checked on the kit as cut (pod and boom plan, Task 11c, fix round 1): each
panel's spar and pin through the boom, the tail's angle, the checks by hand, and what the build sheet says."""

import dataclasses
import math
from typing import Any, Final

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.tools.aero_cad import tail_trim  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME, layout_from_sizing  # noqa: E402
from src.tools.as_built.ledger import _part, _tube  # noqa: E402
from src.tools.fabrication import boom_mounts, flat_wing_box, kit_gate, tail_hold  # noqa: E402
from src.tools.fabrication import tail_joint, tail_loads, tail_measure  # noqa: E402
from src.tools.fabrication import tail_words  # noqa: E402
from src.tools.fabrication.kit import Kit, KitPart, TubePart, part_solid, tube_solid  # noqa: E402
from src.tools.fabrication.servo_fit import least_pin_m  # noqa: E402
from src.tools.fabrication.tail_spars import tail_spar_tubes  # noqa: E402
from src.tools.fabrication.tail_measure import PanelHold, tail_holds  # noqa: E402
from src.tools.fabrication.tubes import plate_loads  # noqa: E402
from src.tools.flight_control import flight_model  # noqa: E402
from src.tools.sizing.aero_model import airfoil_cm0, airfoil_zero_lift_deg  # noqa: E402
from tests.pod_fixtures import FLAT_CASES, FlatKit, S, closed_design, flat_kit  # noqa: E402
from tests.test_nose_mount import packed  # noqa: E402

# Task 13g: g1 alone. A V-tail pusher has no wheels, so no flat pod: g1_vtail's V-tail on a flat pod is retired.
CASES: Final[tuple[str, ...]] = ("g1",)
PANELS: Final[dict[str, tuple[str, ...]]] = {"g1": ("HR", "HL", "V")}
EVERY: Final[list[tuple[str, str]]] = [(case, name) for case in CASES for name in PANELS[case]]
R: Final[float] = 0.0125  # both booms are 25 x 23 mm


def _tube_of(kit: Kit, label: str) -> TubePart:
    return next(t for t in kit.tubes if t.label == label)


def _hold(case: str, name: str) -> PanelHold:
    built = flat_kit(case)
    holds, loose = tail_holds(built.kit, built.layout, S)
    assert loose == ()
    return next(at for at in holds if at.name == name)


def _ratio(case: str, name: str, start: str) -> float:
    built = flat_kit(case)
    found = tail_hold.panel_checks(built.kit, _hold(case, name), built.sizing, built.layout, S)
    (check,) = [c for c in found if c.name.startswith(start)]
    return check.ratio


def _changed(kit: Kit, label: str, **changes: Any) -> Kit:
    def swap(items: tuple[Any, ...]) -> tuple[Any, ...]:
        return tuple(dataclasses.replace(i, **changes) if i.label == label else i for i in items)
    return dataclasses.replace(kit, parts=swap(kit.parts), tubes=swap(kit.tubes))


def _box_inputs(built: FlatKit) -> tuple[Any, ...]:
    loads = plate_loads(built.sizing, S)
    chosen = flat_wing_box.choose_box(built.sizing, built.layout, built.kit.spar, built.components, S, loads)
    return chosen, built.components, loads, S


# ---------------------------------------------------------------------------------------------- what is not enough ---
def test_a_kit_whose_tail_nobody_looked_at_is_not_ready() -> None:
    built = flat_kit("g1")
    bare = dataclasses.replace(built.kit, tail=None)
    report, _, _ = flat_wing_box._checked(bare, built.layout, *_box_inputs(built))
    assert not report.is_ready and flat_wing_box.UNSEEN_TAIL in str(report.fault)


@pytest.mark.parametrize("case,name", EVERY)
def test_a_spar_that_only_butts_on_the_boom_is_refused(case: str, name: str) -> None:
    """As every panel's did: its end 2 mm outside the boom, on a plate threaded on it or on nothing."""
    built, label = flat_kit(case), f"TS-{name}"
    spar = _tube_of(built.kit, label)
    # the spar's start: flush with the inner face of the other half's root rib since the tail fix (b61cd1da), 12.5 mm
    # on g1 (it stood 1 mm past the boom's far wall, 13.5 mm)
    far = abs(spar.start_m[1]) if name.startswith("H") else 0.0135  # the fin's rod: past the far wall, as before
    out = (R + 0.002 + far) * math.hypot(1.0, _hold(case, name).lean)
    start = tuple(p + out * a for p, a in zip(spar.start_m, spar.axis))
    kit = tail_hold.with_tail(_changed(built.kit, label, start_m=start), built.sizing, built.layout, built.components, S)
    assert kit.tail.fault is not None and f"the spar {label} ends 1.9 mm outside" in kit.tail.fault.replace("2.0", "1.9")
    report, _, _ = flat_wing_box._checked(kit, built.layout, *_box_inputs(built)) if name in ("HR", "VR") else (None,) * 3
    if report is not None:
        assert not report.is_ready and kit.tail.fault in str(report.mount_fault)


@pytest.mark.parametrize("label,said", [
    ("TP-H", "no pin behind the spar TS-HL"), ("HR-RP", "HR-RP, which the kit does not have"),
    ("HR-01", "HR-01, which the kit does not have"), ("TJ-V", "TS-V is hollow where the boom's walls press it"),
    ("TS-V", "TS-V, which the kit does not have"), ("TB-1", "TB-1, which the kit does not have")])
def test_a_missing_part_is_named(label: str, said: str) -> None:
    built = flat_kit("g1")
    kit = dataclasses.replace(built.kit, parts=tuple(p for p in built.kit.parts if p.label != label),
                              tubes=tuple(t for t in built.kit.tubes if t.label != label))
    assert said in tail_hold.with_tail(kit, built.sizing, built.layout, built.components, S).tail.fault


def test_a_hole_that_is_off_or_too_wide_is_not_a_hold() -> None:
    built = flat_kit("g1")  # Task 13g: g1's fin, for the retired g1_vtail's right panel
    pin, plate = _tube_of(built.kit, "TP-V"), next(p for p in built.kit.parts if p.label == "V-RP")
    off = _changed(built.kit, "TP-V", start_m=(pin.start_m[0] + 0.001, *pin.start_m[1:]))
    assert "V-01 has no hole that fits TP-V" in str(tail_holds(off, built.layout, S)[1])
    thin = _changed(built.kit, "TP-V", tube=pin.tube.model_copy(update={"od_m": 0.002}))
    assert "V-RP has no hole that fits TP-V" in str(tail_holds(thin, built.layout, S)[1])
    away = _changed(built.kit, "V-RP", location=bd.Location((0.0, 0.004, 0.004)) * plate.location)
    assert tail_holds(away, built.layout, S)[1]
    beside = _tube_of(flat_kit("g1").kit, "TS-V")
    assert tail_measure.goes_through(beside, _tube_of(flat_kit("g1").kit, "TB-1"))
    beside = dataclasses.replace(beside, start_m=(beside.start_m[0], 0.003, beside.start_m[2]))
    assert not tail_measure.goes_through(beside, _tube_of(flat_kit("g1").kit, "TB-1"))


@pytest.mark.parametrize("case", ("g1_epp_hand",))
def test_a_foam_tail_still_butts_and_is_refused(case: str) -> None:
    kit = flat_kit(case).kit
    assert kit.tail is not None and "does not go through both its walls" in str(kit.tail.fault)
    assert kit.tail.fault in str(kit.side_plates.fault) and kit_gate.not_ready(kit).grows is None


# ----------------------------------------------------------------------------------------------------- the parts cut ---
@pytest.mark.parametrize("case,name", EVERY)
def test_spar_and_pin_go_through_both_walls_and_the_root_rib(case: str, name: str) -> None:
    built, at = flat_kit(case), _hold(case, name)
    for rod in (at.spar, at.pin):
        far = [math.hypot(*(rod.start_m[k] + s * rod.length_m * rod.axis[k] for k in (1, 2))) for s in (0.0, 1.0)]
        middle = tail_measure.crossing_m(rod, at.boom)
        # one pin for both halves goes through both root plates; a tailplane spar starts flush with the boom's far wall,
        # on the other half's root rib (tail fix b61cd1da / 2b546259; it stood 1 mm past it), the others 1 mm past it
        reach = R + (0.0064 if rod.label == "TP-H" else 0.0 if rod.label in ("TS-HR", "TS-HL") else 0.001)
        assert middle[1] < 1e-6 and far[0] == pytest.approx(reach, abs=1e-4) and far[1] > R + 0.004
    assert at.has_rod and at.sheet_m == pytest.approx(0.0045) and at.web_m >= 0.0015
    assert (at.plug is None) == (at.spar.tube.id_m == 0.0)
    rods = [t for t in built.kit.tubes if t.label.endswith(f"-{name}") and t.role == "tail_spar"]
    wood = [part_solid(p, S) for p in built.kit.parts if p.label.startswith(f"{name}-")]
    for rod in (r for r in rods if not r.label.startswith("TJ-")):
        assert max(w.intersect(tube_solid(rod)).volume if w.intersect(tube_solid(rod)) else 0.0 for w in wood) < 2e-11


@pytest.mark.parametrize("case", CASES)
def test_no_two_rods_touch_in_the_boom(case: str) -> None:
    rods = {r.label: r for name in PANELS[case] for r in (_hold(case, name).spar, _hold(case, name).pin)}.values()
    solids = [(r.label, tube_solid(r)) for r in rods]
    gaps = [a.distance_to(b) for k, (_, a) in enumerate(solids) for _, b in solids[k + 1:]]
    assert min(gaps) >= 0.0008


def test_rods_that_want_one_place_share_the_way_and_the_others_stay() -> None:
    placed = tail_joint._spread([0.10, 0.10, 0.20], [0.002, 0.002, 0.003], [0.0] * 3, R)
    assert placed == pytest.approx([0.0975, 0.1025, 0.20])
    assert tail_joint._spread([0.2, 0.1], [0.002] * 2, [0.0] * 2, R) == pytest.approx([0.2, 0.1])
    tight = tail_joint._spread([0.100, 0.100, 0.101], [0.002] * 3, [0.06] * 3, R)
    apart = 0.005 + 2 * 0.06 * R
    assert [b - a for a, b in zip(tight, tight[1:])] == pytest.approx([apart, apart])
    assert sum(tight) == pytest.approx(0.301)


@pytest.mark.parametrize("case,name", EVERY)
def test_ribs_stand_close_and_the_last_still_holds_the_spar(case: str, name: str) -> None:
    built, at = flat_kit(case), _hold(case, name)
    ribs = [p for p in built.kit.parts if p.label.startswith(f"{name}-") and p.label[-2:].isdigit()]
    assert [p.label for p in ribs] == [f"{name}-{k + 1:02d}" for k in range(len(ribs))] and len(ribs) >= 3
    # Task 17b (rewritten: the tail's ribs run to a tip rib, 2b546259): the spar's hole is in every rib up to the spar's
    # last one; the ribs beyond it carry no spar and end in the tip rib (it was: every rib has the spar's hole)
    holed = [tail_measure._hole(rib, at.spar, 0.0015) is not None for rib in ribs]
    last = holed.index(False) if False in holed else len(holed)
    assert last >= 1 and all(holed[:last]) and not any(holed[last:]), holed
    ends = [math.hypot(p.location.position.Y, p.location.position.Z) for p in ribs]
    assert max(b - a for a, b in zip(ends, ends[1:])) <= 0.1025
    assert ends[-1] == max(ends)  # the tip rib is the outermost
    reach = at.spar.length_m - math.hypot(at.spar.start_m[1], at.spar.start_m[2])
    assert reach >= ends[last - 1] - 0.002


def test_the_parts_are_booked_to_the_tail() -> None:
    for name in ("HR", "HL", "V", "VR", "VL"):
        assert _part("plate", f"{name}-RP") == "tail" and _tube("tail_spar", f"TP-{name}") == "tail"
    assert _part("plate", "P-battery") == "fuselage"
    labels = {p.label for p in flat_kit("g1").kit.parts}
    assert not labels & {"VR-1", "TM-1"}


# ------------------------------------------------------------------------------------------------ the tail's angle ---
@pytest.mark.parametrize("case", CASES)
def test_the_tail_s_angle_balances_the_cruise_by_hand(case: str) -> None:
    """About the wing's quarter chord: lift 1/2 rho v2 S CL on the balance point's arm, the section's moment, the pod
    and the tail at (wing's angle - downwash - turn) sum to nothing."""
    built = flat_kit(case)
    s, layout = built.sizing, built.layout
    trim = tail_trim.tail_trim(s, layout)
    tail = tail_trim.lifting_tail(layout).planform
    q = 0.5 * 1.225 * s.v_cruise_ms**2
    lift = s.mtow_kg * 9.80665 / (q * s.wing_area_m2)

    def slope(ratio: float) -> float:
        return 2 * math.pi * ratio / (2 + math.sqrt(ratio**2 + 4))
    a = math.radians(trim.wing_deg)
    zero = math.radians(airfoil_zero_lift_deg(s.airfoil, 1.9e5))
    on_wing = slope(s.aspect_ratio) * (a - zero)
    seen = a - 2 * on_wing / (math.pi * s.aspect_ratio) - math.radians(trim.nose_down_deg)
    on_tail = (0.9 * tail.area_m2 / s.wing_area_m2 * slope((2 * tail.semi_span_m) ** 2 / tail.area_m2)
               * math.cos(math.radians(tail.dihedral_deg)) ** 2 * seen)
    assert on_wing + on_tail == pytest.approx(lift, rel=0.02)
    assert on_tail / lift == pytest.approx(trim.tail_share, abs=0.004)
    assert 2.0 < trim.nose_down_deg < 2.6 and abs(trim.tail_share) < 0.03
    assert trim.panel_deg(60.0) == pytest.approx(0.5 * trim.nose_down_deg)


def test_the_flight_model_s_tail_is_the_one_that_is_built() -> None:
    assert tail_trim.TAIL_EFFICIENCY == flight_model.TAIL_EFFICIENCY
    assert airfoil_cm0("naca0010", 2e5) == pytest.approx(0.0, abs=0.003)
    assert airfoil_zero_lift_deg("naca0010", 2e5) == pytest.approx(0.0, abs=0.1)
    assert airfoil_zero_lift_deg("sd7037", 2e5) == pytest.approx(-2.8, abs=0.4)


@pytest.mark.parametrize("case,name", EVERY)
def test_each_lifting_panel_is_cut_and_drawn_leading_edge_down(case: str, name: str) -> None:
    built = flat_kit(case)
    trim = tail_trim.tail_trim(built.sizing, built.layout)
    at = _hold(case, name)
    plan = at.surface.planform
    want = trim.panel_deg(plan.dihedral_deg) if plan.is_symmetric else 0.0
    rib = next(p for p in built.kit.parts if p.label == f"{name}-01")
    chord = (rib.location * bd.Location((1.0, 0.0, 0.0))).position - rib.location.position
    g = math.radians(plan.dihedral_deg)
    side = 1.0 if name.endswith("R") else -1.0
    up = (0.0, -side * math.sin(g), math.cos(g)) if plan.is_symmetric else (0.0, 1.0, 0.0)
    rise = sum(v * w for v, w in zip(chord, up))
    assert math.degrees(math.asin(rise)) == pytest.approx(want, abs=0.02)  # the trailing edge high
    pin, spar = (tail_measure._hole(rib, rod, 0.0015)[0] for rod in (at.pin, at.spar))
    assert math.degrees(math.atan2(spar.Y - pin.Y, pin.X - spar.X)) == pytest.approx(want, abs=0.1)
    strip = next(e for e in built.kit.linear if e.label == f"TE-{name}")
    assert sum(v * w for v, w in zip(strip.start_m, up)) == pytest.approx(
        (plan.x_le_root_m + plan.chord_at(at.face_m) - at.spar.start_m[0]) * math.sin(math.radians(want)), abs=0.0015)


def test_a_record_without_a_cruise_speed_gets_a_level_tail() -> None:
    built = flat_kit("g1")
    assert tail_trim.tail_trim(built.sizing.model_copy(update={"v_cruise_ms": None}), built.layout) is None


# -------------------------------------------------------------------------------------------------------- the checks ---
def test_the_two_halves_share_one_pin_and_leave_the_wall_between_their_spars() -> None:
    """Two pins stood 4 mm apart in one line of the wall, with 1 mm of carbon between hand-drilled holes."""
    kit, right, left = flat_kit("g1").kit, _hold("g1", "HR"), _hold("g1", "HL")
    assert right.pin is left.pin and right.pin.label == "TP-H"
    assert [t.label for t in kit.tubes if t.label.startswith("TP-")] == ["TP-H", "TP-V"]
    for case in CASES:
        for at in (_hold(case, name) for name in PANELS[case]):  # what the choice of the spars allows for
            along, _ = tail_measure.crossing_m(at.spar, at.boom)
            line = at.surface.planform.x_le_root_m + 0.25 * at.surface.planform.root_chord_m
            assert abs(at.spar.start_m[0] + along * at.spar.axis[0] - line) <= tail_loads.OFF_LINE_M
    ends = [right.pin.start_m[1], right.pin.start_m[1] + right.pin.length_m]
    assert min(-ends[0], ends[1]) > 0.0134 + 0.0045
    for y in (R, -R):  # at both walls, between the holes' edges
        at = [rod.start_m[0] + (y - rod.start_m[1]) / rod.axis[1] * rod.axis[0] for rod in (right.spar, left.spar)]
        assert abs(at[1] - at[0]) - 0.004 >= 0.0038
    alone = dataclasses.replace(right, pin=dataclasses.replace(right.pin, label="TP-HR"))
    built = flat_kit("g1")
    pressed = [next(c.ratio for c in tail_hold.panel_checks(built.kit, at, built.sizing, built.layout, S)
                    if c.name.startswith("the boom's wall pressed by TP")) for at in (alone, right)]
    assert pressed[0] < pressed[1] < 2.0 * pressed[0]


@pytest.mark.parametrize("case,near,far", [("g1", 189, 192)])
def test_the_leads_leave_the_boom_well_ahead_of_the_tail(case: str, near: int, far: int) -> None:
    """On the packed aircraft: 30 mm of whole wall to the tail's foremost hole, and clear of the pod's end."""
    p = packed(case)
    note = next(n for n in p.kit.notes if n.startswith("The tail on the boom:"))
    holds, _ = tail_holds(p.kit, p.layout, S)
    first, last = tail_words.lead_holes_mm(holds, p.layout)
    assert f"its middle {first:.0f} to {last:.0f} mm from the boom's rear end" in note and last - first > 3.0
    boom = holds[0].boom
    x = boom.start_m[0] + boom.length_m - first / 1e3
    foremost = min(at.spar.start_m[0] + s * at.spar.axis[0] - at.spar.tube.od_m / 2 for at in holds
                   for s in (0.0, 0.027))
    assert foremost - (x + 0.003) >= 0.0295 and x - 0.003 > p.layout.pod.length_m + 0.004
    assert (round(first), round(last)) == (near, far)
    rib = next(q for q in p.kit.parts if q.label.endswith("-01") and q.label[0] in "HV")
    ribs_own = min(w.bounding_box().center().X for w in rib.outline.inner_wires())
    assert abs(rib.location.position.X + ribs_own - x) < 0.06  # a short way along the boom to the root rib's own hole


def test_without_room_ahead_of_the_tail_the_leads_come_out_at_the_boom_s_end() -> None:
    kit, layout = flat_kit("g1", 0.22).kit, flat_kit("g1", 0.22).layout
    holds, _ = tail_holds(kit, layout, S)
    near, far = tail_words.lead_holes_mm(holds, layout)
    note = next(n for n in kit.notes if n.startswith("The tail on the boom:"))
    assert far < near and "leave the boom at its rear end" in note and "from the boom's rear end, so that" not in note
    assert "for the leads" not in str(kit.tail.fault)


@pytest.mark.parametrize("case", CASES)
def test_the_tail_is_tested_with_the_cone_s_cover_on(case: str) -> None:
    """Before that nothing holds BM-1: the boom would lever its glue out of the collar."""
    note = next(n for n in packed(case).kit.notes if n.startswith("The tail on the boom:"))
    test = note.split(" Test every joint", 1)[1]
    assert test.index("cover of the tail cone is on and dry") < test.index("First each panel")
    assert "BM-1" in test.split("First each panel", 1)[0]


def test_both_notes_give_the_leads_one_hole() -> None:
    for case in CASES:
        boom, tail = (next(n for n in packed(case).kit.notes if n.startswith(start)) for start in
                      ("The tail boom:", "The tail on the boom:"))
        assert f"{boom_mounts.WIRE_HOLE_M * 1e3:.0f} mm across at most" in boom
        assert f"one hole of {boom_mounts.WIRE_HOLE_M * 1e3:.0f} mm at most" in tail and "8 mm across" not in boom


def test_ribs_far_apart_break_the_edge_strips() -> None:
    """As g1's horizontal tail was cut: one rib at the root, and a spar that touched nothing beyond it."""
    built = flat_kit("g1")
    bare = dataclasses.replace(built.kit, parts=tuple(p for p in built.kit.parts
                                                      if p.label[:5] not in ("HR-02", "HR-03", "HR-04")))
    found = tail_hold.with_tail(bare, built.sizing, built.layout, built.components, S).tail
    assert found.fault is not None and "the edge strips of the tail panel HR between its ribs" in found.fault
    assert _ratio("g1", "HR", "the edge strips") < 0.5


@pytest.mark.parametrize("case", CASES)
def test_every_check_passes_and_a_boom_with_thinner_wood_does_not(case: str) -> None:
    built = flat_kit(case)
    tail = built.kit.tail
    assert tail.fault is None and 0.3 < max(c.ratio for c in tail.checks) <= 1.0
    assert len(tail.checks) == 8 * len(PANELS[case]) + 1
    at = _hold(case, PANELS[case][0])
    weak = dataclasses.replace(at, sheet_m=0.0015)
    failing = [c for c in tail_hold.panel_checks(built.kit, weak, built.sizing, built.layout, S) if c.ratio > 1.0]
    assert [c.name.split(" ")[0] for c in failing] == ["glue"]


@pytest.mark.parametrize("case,station", [("g1", 0.22), ("g1", 0.40)])
def test_the_spar_is_chosen_for_its_joint_too(case: str, station: float) -> None:
    """Far forward the tail stands on the pod's cone, where g1's fin spar was chosen for the bending at the skin alone:
    4 mm, too thin for its glue (1.25 times its limit)."""
    built = flat_kit(case, station)
    holds, loose = tail_holds(built.kit, built.layout, S)
    assert loose == () and all(at.has_rod for at in holds)
    for at in holds:
        found = tail_hold.panel_checks(built.kit, at, built.sizing, built.layout, S)
        assert max(c.ratio for c in found if at.spar.label in c.name and not c.name.startswith("the boom")) <= 1.0


def test_a_smaller_tail_on_a_longer_arm_gets_its_own_joint() -> None:
    """Task 12's direction: the same code, no design by name (Task 13g: on g1, for the retired g1_vtail)."""
    built = flat_kit("g1")
    s = built.sizing
    arm, scale = 1.3 * s.tail_arm_m, 1 / 1.3
    tails = tuple(t.model_copy(update={"arm_m": arm, "area_m2": t.area_m2 * scale, "span_m": t.span_m * math.sqrt(scale)})
                  for t in s.tail_surfaces)
    longer = s.model_copy(update={"tail_arm_m": arm, "tail_surfaces": tails})
    layout = layout_from_sizing(longer, FLAT_CASES["g1"].balanced, built.layout.pod, built.layout.propeller.diameter_m)
    from src.tools.aero_cad.airfoil_geometry import load_airfoil
    from src.tools.fabrication.tail_spars import tail_spar_tubes
    tail = load_airfoil(TAIL_AIRFOIL_NAME)
    seats = tail_joint.seats(longer, layout, tail, tail_spar_tubes(longer, layout, tail, S), S)
    parts, rods = tail_joint.joined_ribs(layout, tail, seats, S), tail_joint.joined_rods(layout, seats, S)
    boom = dataclasses.replace(_tube_of(built.kit, "TB-1"), start_m=(layout.tail_boom.x_start_m, 0.0, 0.0),
                               length_m=layout.tail_boom.length_m)
    kit = dataclasses.replace(built.kit, parts=parts, tubes=(boom, *rods))
    holds, loose = tail_holds(kit, layout, S)
    assert loose == () and len(holds) == len(PANELS["g1"])
    assert max(c.ratio for at in holds for c in tail_hold.panel_checks(kit, at, longer, layout, S)) <= 1.0


def test_a_round_pod_keeps_its_tail() -> None:
    sizing, _ = closed_design("g1_epp_hand")  # Task 13g: the round V-tail, for the retired g1_vtail
    layout = layout_from_sizing(sizing, 0.43)
    assert layout.pod.is_round and tail_joint.seats(sizing, layout, None, {}, S) == ()  # type: ignore[arg-type]


# --------------------------------------------------------------------------------------------------- the build sheet ---
def test_the_sheet_gives_the_holes_the_angle_and_the_load_test() -> None:
    notes = {case: next(n for n in flat_kit(case).kit.notes if n.startswith("The tail on the boom:")) for case in CASES}
    for words in ("0.93 kg on HR, 90 mm out", "0.93 kg on HL, 90 mm out", "1.56 kg on V, 108 mm out",
                  "TJ-V into TS-V", "HR-RP, HL-RP, V-RP", "leading edge down against the boom.", "4.6 mm lower"):
        assert words in notes["g1"], words


@pytest.mark.parametrize("case", CASES)
def test_the_last_load_test_twists_the_boom_as_hard_as_its_check(case: str) -> None:
    """g1's horizontal tail does not twist the boom: there the fin does, with both halves loaded."""
    p = packed(case)
    note = next(n for n in p.kit.notes if n.startswith("The tail on the boom:"))
    last = note.split("Then all of it at once", 1)[1].split("Nothing may crack", 1)[0]
    assert "holds the pod, not the boom" in last and "a minute each" in last
    assert "gloves and eye protection" in last and "splinters" in last
    assert "Lay 0.93 kg on HR and on HL at once" in last and "pull the fin sideways" in last and "1.56 kg" in last


def test_the_sheet_says_what_a_repair_takes_and_the_check_what_it_leaves_out() -> None:
    note = next(n for n in packed("g1").kit.notes if n.startswith("The tail on the boom:"))
    for words in ("To repair a broken tail", "cannot be taken off whole", "drill the stubs out", "do not heat them out",
                  "built new"):
        assert words in note, words
    assert "safe side" in tail_hold.ONE_PLACE_BASIS  # its 7.2 mm was measured on the retired g1_vtail


@pytest.mark.parametrize("case", CASES)
def test_the_holes_on_the_sheet_are_where_the_rods_leave_the_boom(case: str) -> None:
    built = flat_kit(case)
    note = next(n for n in built.kit.notes if n.startswith("The tail on the boom:"))
    boom = _tube_of(built.kit, "TB-1")
    for name in PANELS[case]:
        at = _hold(case, name)
        g = math.radians(at.surface.dihedral_deg)
        turn = (math.pi / 2 - g) if name.endswith("R") else (math.tau - (math.pi / 2 - g)) if name.endswith("L") else 0.0
        from_end = boom.start_m[0] + boom.length_m - at.pin.start_m[0]
        turn = math.pi / 2 if at.pin.label == "TP-H" else turn  # listed once, from the right
        assert (f"{at.pin.label} (3 mm) {1e3 * from_end:.1f} and {1e3 * R * turn:.1f}, on the far side {1e3 * from_end:.1f} and "
                f"{1e3 * R * ((turn + math.pi) % math.tau):.1f}") in note


def test_every_figure_says_where_it_comes_from() -> None:
    assert "CFA-005" in tail_hold.CARBON_CROSSWISE_BASIS and "stand-in" in tail_hold.CARBON_CROSSWISE_BASIS
    assert "checked by" in tail_joint.SIZES_BASIS and "NeuralFoil" in tail_trim.TRIM_BASIS
    assert isinstance(next(p for p in flat_kit("g1").kit.parts if p.label == "HR-RP"), KitPart)


# --------------------------------------------------------------------------------------- room for the tail's servos ---
def _on_arm(case: str, chords: float) -> tuple[Any, Any]:
    """The aircraft with wheels and its tail `chords` behind the wing, as small as sizing's volumes ask for."""
    p = packed(case)
    sizing, arm = p.sizing, chords * p.sizing.mean_chord_m
    less = sizing.tail_arm_m / arm
    tails = tuple(t.model_copy(update={"arm_m": arm, "area_m2": less * t.area_m2, "span_m": math.sqrt(less) * t.span_m})
                  for t in sizing.tail_surfaces)
    small = sizing.model_copy(update={
        "tail_arm_m": arm, "tail_surfaces": tails, "horizontal_tail_area_m2": less * sizing.horizontal_tail_area_m2,
        "vertical_tail_area_m2": less * sizing.vertical_tail_area_m2})
    return small, layout_from_sizing(small, p.layout.wing_station, None, p.layout.propeller.diameter_m)


def _rooms_mm(sizing: Any, layout: Any) -> dict[str, float]:
    airfoil = load_airfoil(TAIL_AIRFOIL_NAME)
    sheets = S.sheet_for("rib").thickness_m + S.sheet_for("plate").thickness_m
    found = tail_joint.seats(sizing, layout, airfoil, tail_spar_tubes(sizing, layout, airfoil, S), S)
    return {seat.name: 1e3 * (seat.pin_x_m - seat.spar_x_m - least_pin_m(
        seat.spar.od_m, seat.lean, seat.ribs.stations[0] + sheets, tail_joint.PIN_OD_M)) for seat in found}


@pytest.mark.parametrize("case, chords", [("g1", 4.0), ("g1", 4.5), ("g1", 5.0)])
def test_the_spars_stand_where_every_servo_fits(case: str, chords: float) -> None:
    """The two spars of g1's horizontal tail stand one behind the other and share a pin: at 4.5 chords the rear one's
    servo was 1.6 mm short while the front one's had 6.6 to spare."""
    sizing, layout = _on_arm(case, chords)
    rooms = _rooms_mm(sizing, layout)
    assert len(rooms) == len(PANELS[case]) and min(rooms.values()) >= 1.0 - 1e-6, rooms
    airfoil = load_airfoil(TAIL_AIRFOIL_NAME)
    for seat in tail_joint.seats(sizing, layout, airfoil, tail_spar_tubes(sizing, layout, airfoil, S), S):
        assert abs(seat.ribs.shift_m) <= tail_loads.OFF_LINE_M + 1e-9


def test_spars_with_room_stay_where_they_stood() -> None:
    """Three rods in a line, and what the last places they may take do to them."""
    wanted, radii, leans, boom = (0.10, 0.10, 0.13), (0.003,) * 3, (0.0,) * 3, 0.0125
    free = tail_joint._spread(wanted, radii, leans, boom)
    assert tail_joint._spread(wanted, radii, leans, boom, last=(1.0, 1.0, 1.0)) == free
    held = tail_joint._spread(wanted, radii, leans, boom, last=(1.0, 0.100, 1.0))
    assert held[1] == pytest.approx(0.100) and held[0] == pytest.approx(0.100 - 0.007) and held[2] == free[2]
    tied = tail_joint._spread(wanted, radii, leans, boom, least=(0.095, 0.0, 0.0), last=(1.0, 0.100, 1.0))
    assert tied[0] == pytest.approx(0.095) and tied[1] == pytest.approx(0.102)  # the loads count before the room


def test_a_spar_moves_no_further_than_its_loads_count_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """With less leave to move, the servo stays short, and `control_servos` refuses the kit."""
    monkeypatch.setattr(tail_joint, "OFF_LINE_M", 0.005)
    sizing, layout = _on_arm("g1", 5.0)
    rooms = _rooms_mm(sizing, layout)
    assert -4.0 < min(rooms.values()) < 0.5
    airfoil = load_airfoil(TAIL_AIRFOIL_NAME)
    seats = tail_joint.seats(sizing, layout, airfoil, tail_spar_tubes(sizing, layout, airfoil, S), S)
    assert min(seat.ribs.shift_m for seat in seats) == pytest.approx(-0.005)
