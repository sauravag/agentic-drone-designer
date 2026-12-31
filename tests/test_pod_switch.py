"""Sizing designs aircraft that land on wheels with a flat-sided pod (pod and boom plan, Task 13a). Aircraft that land on
their belly keep the round one."""

import dataclasses
import inspect
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Optional

import pytest

pytest.importorskip("build123d")

from src.agent import wing_levers  # noqa: E402
from src.pipeline import DESIGN_ERRORS  # noqa: E402
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS as A  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.schemas.knobs import DEFAULT_TAIL_ARM_CHORDS, MIN_POD_DIAMETER_KEY, TAIL_ARM_CHORDS_KEY  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components, payload_fit  # noqa: E402
from src.tools.aero_cad.camera_fit import camera_open_m2  # noqa: E402
from src.tools.aero_cad.layout import layout_from_sizing  # noqa: E402
from src.tools.aero_cad.nose_gear import SERVO_NAME  # noqa: E402
from src.tools.as_built import closure, pod_growth  # noqa: E402
from src.tools.as_built.closure import ClosedDesign, ClosureState, size_as_built, size_from_cad  # noqa: E402
from src.tools.as_built.gust_rating import NOT_CLOSING_ERRORS  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.fabrication import closure_kit  # noqa: E402
from src.tools.fabrication.boom_choice import TailBoomRefusal  # noqa: E402
from src.tools.fabrication.control_servos import controller_servos  # noqa: E402
from src.tools.fabrication.kit_pod import KitPod, PodRefusal  # noqa: E402
from src.tools.sizing import mission_solver, pod_pass  # noqa: E402
from src.tools.sizing.built_mass import BuiltMass  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from src.tools.sizing.pack_loop import MAX_PACK_PASSES  # noqa: E402
from src.tools.sizing.pod_contents import NoPackArrangementError  # noqa: E402
from src.tools.sizing.pod_record import built_pod, sized_pod, wing_joint_of  # noqa: E402
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, PodShape  # noqa: E402
from src.tools.sizing.topology import GROUP1_UPPER_KG  # noqa: E402
from src.tools.sizing.wing_seat import WingJoint, least_pod_width_m  # noqa: E402
from tests.reference_designs import CASES, DESIGN_KNOBS, G1_CUSTOM_PAYLOAD, LEVER_END_KNOBS  # noqa: E402
from tests.round_pods import round_pods  # noqa: E402

WHEELED: Final[tuple[str, ...]] = ("g1",)  # Task 13g: a V-tail pusher has no wheels (g1_vtail is retired)
# The belly landers that keep the round pod: g1_epp_hand, the EPP boom-end pusher, is flat since the owner's decision
# of 2026-12-31 (test_hand_launched_flat_pod)
BELLY: Final[tuple[str, ...]] = ("g1_hand",)
FLAT_BELLY: Final[tuple[str, ...]] = ("g1_epp_hand",)
NEW_FIELDS: Final[tuple[str, ...]] = ("pod", "built_pod", "battery_box_m", "avionics_lanes", "wing_joint",
                                      "tail_arm_chords", "tail_boom_od_m", "tail_boom_id_m", "contents_pod_width_m")
ROOT: Final[dict[str, float]] = LEVER_END_KNOBS["g1"]
PIN_RAISED: Final[str] = "raised to 6S6P"
JOINT: Final[WingJoint] = WingJoint(0.024, 0.112, 0.003, 0.010)
FLAT: Final[PodShape] = PodShape.flat(0.112, 0.103, 0.725, NOSE_LENGTH_M)


@lru_cache(maxsize=None)
def sized(case: str) -> SizingOutput:
    return size_aircraft(CASES[case], DESIGN_KNOBS.get(case))


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    from src.tools.database.seed_data import seed_database
    path = tmp_path_factory.mktemp("switch") / "catalog.db"
    seed_database(path)
    return path


@pytest.fixture(scope="module")
def closed(db: Path) -> dict[str, ClosedDesign]:
    """Where the critic's capacity levers end, on a root 6 % thicker (g1's kit: `test_g1s_kit_is_ready_...`)."""
    return {case: size_as_built(CASES[case], ROOT, A, S, db) for case in WHEELED}


@pytest.fixture(scope="module")
def settled(closed: dict[str, ClosedDesign], db: Path) -> dict[str, ClosedDesign]:
    """On the user's path: g1 at the levers' end."""
    return {"g1": closed["g1"]}


# --------------------------------------------------------------------------------------------- who switches ---
@pytest.mark.parametrize("case", WHEELED)
def test_an_aircraft_on_wheels_is_sized_with_a_flat_pod_and_the_default_arm(case: str) -> None:
    s = sized(case)
    assert not sized_pod(s).is_round and s.pod is not None
    assert s.tail_arm_chords == DEFAULT_TAIL_ARM_CHORDS == 4.0 and s.tail_arm_note is None
    assert s.tail_arm_m == pytest.approx(4.0 * s.mean_chord_m)
    assert all(t.arm_m == s.tail_arm_m for t in s.tail_surfaces)
    assert (s.fuselage_diameter_m, s.fuselage_length_m) == (sized_pod(s).equivalent_diameter_m, s.pod.length_m)


@pytest.mark.parametrize("case", FLAT_BELLY)
def test_the_epp_boom_end_pusher_lands_on_its_belly_on_a_flat_pointed_pod(case: str) -> None:
    """The hand-launched flat pod plan's Task 1 (2026-12-31): the flat record's invariants, with a pointed nose, no
    gear and no steering servo."""
    s = sized(case)
    pod = sized_pod(s)
    assert not pod.is_round and s.pod is not None and pod.nose_length_m == 0.0 and not pod.has_blunt_nose
    assert s.launch_method == "hand" and s.gear_kind == "none"
    assert s.tail_arm_chords == DEFAULT_TAIL_ARM_CHORDS == 4.0 and s.tail_arm_m == pytest.approx(4.0 * s.mean_chord_m)
    # the flat record's fields that sizing writes alone (the built pod, the joint and the tube come with a kit)
    assert set(NEW_FIELDS) - {"built_pod", "wing_joint", "tail_boom_od_m", "tail_boom_id_m"} <= set(
        json.loads(s.model_dump_json()))
    assert (s.fuselage_diameter_m, s.fuselage_length_m) == (pod.equivalent_diameter_m, s.pod.length_m)
    assert SERVO_NAME not in controller_servos(layout_from_sizing(s), s.launch_method)


@pytest.mark.parametrize("case", BELLY)
def test_an_aircraft_that_lands_on_its_belly_keeps_its_round_pod(case: str) -> None:
    s = sized(case)
    assert sized_pod(s).is_round and s.tail_arm_m == pytest.approx(0.6 * s.fuselage_length_m)
    assert not set(NEW_FIELDS) & set(json.loads(s.model_dump_json()))


def test_the_rule_reads_how_the_aircraft_lands_not_its_name() -> None:
    renamed = CASES["g1"].model_copy(update={"mission_name": "G1 hand"})
    thrown = CASES["g1"].model_copy(update={"launch_method": "hand", "runway_available": False})
    assert pod_pass.round_pod_reason(renamed) is None
    assert "belly" in pod_pass.round_pod_reason(thrown)
    assert pod_pass.round_pod_reason(CASES["g1_epp_hand"]) is None  # a belly lander, but the EPP boom-end pusher
    assert "lift booms" in pod_pass.round_pod_reason(CASES["g2"])
    assert "inside" in pod_pass.round_pod_reason(G1_CUSTOM_PAYLOAD)
    assert pod_pass.round_pod_reason(G1_CUSTOM_PAYLOAD.model_copy(update={"payload_sensor_type": "eo_ir"})) is None
    assert pod_pass.round_pod_reason(CASES["g1"], 9.06) is None
    assert "Group 1" in pod_pass.round_pod_reason(CASES["g1"], 9.07)


def test_a_wheeled_aircraft_past_group_1_is_sized_round_again() -> None:
    heavy = CASES["g1"].model_copy(update={"endurance_hours": 6.0, "propulsion_type": "electric"})
    s = size_aircraft(heavy)
    with round_pods():
        assert s == size_aircraft(heavy)
    assert s.dod_group == 2 and s.pod is None


def test_a_design_that_closes_only_with_a_round_pod_keeps_it_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    real = mission_solver._size_on

    def only_round(*args: object) -> object:
        if inspect.signature(real).bind(*args).arguments["is_flat"]:
            raise mission_solver.SizingDivergenceError("no box holds the pack")
        return real(*args)
    monkeypatch.setattr(mission_solver, "_size_on", only_round)
    s = size_aircraft(CASES["g1"])
    assert s.pod is None and any("round pod kept" in n and "no box holds the pack" in n for n in s.sizing_notes)


def test_another_arm_can_be_asked_for() -> None:
    s = size_aircraft(CASES["g1"], {TAIL_ARM_CHORDS_KEY: 4.5})
    assert s.tail_arm_chords == 4.5 and s.tail_arm_m == pytest.approx(4.5 * s.mean_chord_m)
    assert sum(t.area_m2 for t in s.tail_surfaces) < sum(t.area_m2 for t in sized("g1").tail_surfaces)


# --------------------------------------------------------------------------------- the pod and what is in it ---
def _design(case: str) -> "mission_solver._Design":
    """The solver's own frozen design of the reference's last pass."""
    seen: list[mission_solver._Evaluation] = []
    real = mission_solver._to_output
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(mission_solver, "_to_output", lambda ev: seen.append(ev) or real(ev))
        size_aircraft(CASES[case])
    return seen[-1].design


def test_the_pod_depends_on_the_contents_not_the_weight() -> None:
    design = _design("g1")
    light, heavy = (mission_solver._evaluate(mtow, design) for mtow in (2.8, 4.2))
    assert design.pack is not None and light.mtow_out != heavy.mtow_out
    assert light.aero.geom.pod == heavy.aero.geom.pod == design.pod_pass.pod
    assert light.aero.geom.tail_arm_m < heavy.aero.geom.tail_arm_m  # by the chord


@pytest.mark.parametrize("case", WHEELED)
def test_every_pass_settles_on_its_pod(case: str, caplog: pytest.LogCaptureFixture,
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """The polars are read at a rounded Reynolds number. Read anew whenever the pod moves, they made g1_vtail's pod swing
    by 0.9 mm for ever."""
    counts, one = [], []
    converge, size = mission_solver._converge, mission_solver._size_airfoil
    monkeypatch.setattr(mission_solver, "_converge", lambda design: one.append(1) or converge(design))

    def counted(*args: object, **more: object) -> object:
        one.clear()
        found = size(*args, **more)
        counts.append(len(one))
        return found
    monkeypatch.setattr(mission_solver, "_size_airfoil", counted)
    size_aircraft(CASES[case], ROOT)
    assert max(counts) <= 4 and "did not settle" not in caplog.text


def test_a_longer_flight_changes_the_pod_only_through_the_battery() -> None:
    longer = size_aircraft(CASES["g1"].model_copy(update={"endurance_hours": 2.4}))
    short, long = sized("g1"), longer
    assert long.battery_pack_name != short.battery_pack_name
    volume = [w * h * n for n, w, h in (short.battery_box_m, long.battery_box_m)]
    assert volume[1] > volume[0] and long.pod.length_m * long.pod.width_m > short.pod.length_m * short.pod.width_m


@pytest.mark.parametrize("case", WHEELED)
def test_the_nose_and_the_camera_in_the_open_are_sizings_too(case: str, closed: dict[str, ClosedDesign]) -> None:
    s, bom = closed[case].sizing, closed[case].bom
    assert s.pod.nose_length_m == NOSE_LENGTH_M == closed[case].built.pod.nose_length_m
    layout = layout_from_sizing(s, 0.40, None, bom.cruise_propeller.diameter_m)
    by_packer = camera_open_m2([components.payload(bom, layout)], layout)
    held = pod_pass._camera_open_m2(CASES[case], sized_pod(s))
    assert held == pytest.approx(by_packer) and held > 0.001
    whole = _design(case)
    bare = dataclasses.replace(whole, pod_pass=dataclasses.replace(whole.pod_pass, camera_open_m2=0.0))
    assert mission_solver._evaluate(3.5, whole).aero.cd0 > mission_solver._evaluate(3.5, bare).aero.cd0


@pytest.mark.parametrize("sensor", [None, "eo_ir", "sar"])
def test_a_custom_payload_gets_the_box_that_the_parts_list_carries(sensor: Optional[str], db: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """A turret hangs outside. An imager or a radio rides inside a pod with a pointed nose: such aircraft are not switched
    yet, but the pod is right for the day they are."""
    monkeypatch.setattr(mission_solver, "round_pod_reason", lambda *_: None)
    req = G1_CUSTOM_PAYLOAD.model_copy(update={"payload_sensor_type": sensor})
    s = size_aircraft(req)
    bom = select_bom(db, component_needs(s, req), A)
    row, part = pod_pass._payload_row(req), bom.built_payload
    assert (row.length_m, row.width_m, row.height_m) == (part.length_m, part.width_m, part.height_m)
    assert sized_pod(s).has_blunt_nose == (sensor == "eo_ir")
    needed = payload_fit.needed_pod_m(s, bom)
    assert not payload_fit.exceeds(needed, sized_pod(s))


def test_a_pack_no_box_can_hold_reaches_the_user_as_a_design_error() -> None:
    assert issubclass(NoPackArrangementError, DESIGN_ERRORS) and issubclass(NoPackArrangementError, NOT_CLOSING_ERRORS)


# ---------------------------------------------------------------------------------------- sizing and the kit ---
@pytest.mark.parametrize("case", WHEELED)
def test_sizing_and_the_kit_agree_on_battery_pod_joint_and_tube(case: str, settled: dict[str, ClosedDesign],
                                                                db: Path) -> None:
    design = settled[case]
    s, pack = design.sizing, design.bom.battery
    assert s.structure_source == "kit", design.notes[0]
    assert (pack.length_m, pack.width_m, pack.height_m) == s.battery_box_m
    assert select_bom(db, component_needs(s, CASES[case]), A).battery == pack
    wanted, built = sized_pod(s), built_pod(s)
    assert built == design.built.pod and not built.is_round
    assert all(abs(a - b) <= 0.5e-3 for a, b in ((wanted.width_m, built.width_m), (wanted.height_m, built.height_m),
                                                 (wanted.length_m, built.length_m)))
    assert wing_joint_of(s) == design.built.wing_joint is not None
    assert s.tail_boom_tube_m == design.built.tail_boom_tube_m is not None
    if case == "g1":
        assert s.empty_mass_breakdown["tail_boom"] == pytest.approx(design.built.items["tail_boom"], rel=0.02)
        assert closure.as_built_kg(ClosureState(s, design.bom, None, design.built)) == pytest.approx(s.mtow_kg, rel=1e-3)


@pytest.mark.xfail(strict=True, reason=(
    "a known fault, not an old shape: the pack's box is chosen to fill the joint's width, so the pod 'without the "
    "wrap' is 141 of 142 mm and the wrap's growth reads 1 mm (fix round 1; a task of its own)"))
def test_the_wraps_width_reaches_sizing_and_stays_the_wraps(closed: dict[str, ClosedDesign]) -> None:
    """A joint that asks for more width than the battery (neither settled design has one: 142 mm here): sizing's pod
    takes it in on the next pass, and the growth is still said to be the wrap's."""
    design, wide = closed["g1"], dataclasses.replace(JOINT, wrap_length_m=0.122)
    built = dataclasses.replace(design.built, wing_joint=wide)
    s = size_aircraft(CASES["g1"], ROOT, A, closure._sizing_input(built))
    # the battery's box is chosen by the joint's width too, so the contents fill it; without the wrap it is narrower
    assert s.pod.width_m == least_pod_width_m(wide)
    assert wing_joint_of(s) == wide
    growth = pod_growth.overwrap_pod_growth(s, design.bom, CASES["g1"], S,
                                            dataclasses.replace(built, pod=sized_pod(s)))
    assert growth.pod_m == s.pod.width_m and growth.pod_without_m < s.pod.width_m - 0.005
    assert growth.mass_kg > 0.0 < growth.cd0_delta


@pytest.mark.parametrize("case", WHEELED)  # at the levers' end
def test_a_design_whose_battery_sets_the_width_has_no_growth(case: str, closed: dict[str, ClosedDesign]) -> None:
    s = closed[case].sizing
    assert s.overwrap_pod_growth is None and s.contents_pod_width_m == pytest.approx(built_pod(s).width_m)


def _is_ready(design: ClosedDesign) -> bool:
    """The kit's own ready state (Task 13i, item 4), not a word in its notes."""
    return design.is_ready


def test_g1s_kit_is_ready_at_the_levers_end(closed: dict[str, ClosedDesign]) -> None:
    assert _is_ready(closed["g1"]), closed["g1"].warning_notes


@pytest.mark.parametrize("case", WHEELED)
def test_both_wheeled_closures_settle_on_their_kits(case: str, settled: dict[str, ClosedDesign]) -> None:
    assert settled[case].sizing.structure_source == "kit", settled[case].notes[0]


def test_g1_is_slimmer_and_shorter_than_before(closed: dict[str, ClosedDesign]) -> None:
    pod = built_pod(closed["g1"].sizing)
    assert pod.width_m < 0.162 and pod.length_m < 0.809


def test_sizing_is_deterministic_and_settles(closed: dict[str, ClosedDesign], db: Path) -> None:
    again = size_aircraft(CASES["g1"])  # Task 13g: g1, for the retired g1_vtail
    assert again == sized("g1") and again.pack_passes <= MAX_PACK_PASSES
    size_as_built.cache_clear()
    twice = size_as_built(CASES["g1"], ROOT, A, S, db)
    assert twice.sizing == closed["g1"].sizing and twice.passes <= 6


def test_the_minimum_width_is_the_levers_width() -> None:
    s = size_aircraft(CASES["g1"], {MIN_POD_DIAMETER_KEY: 0.130})
    assert s.pod.width_m == pytest.approx(0.130) == s.contents_pod_width_m
    assert s.fuselage_diameter_m != pytest.approx(0.130)
    cad = _cad_of(s)
    assert wing_levers.reading_from_cad(s, cad, {}).pod_m == pytest.approx(0.130)


def _cad_of(s: SizingOutput) -> "object":
    from src.tools.aero_cad.cad_packer import _pod_fields
    from tests.as_built_fixtures import cad
    return cad(3.5, **_pod_fields(sized_pod(s)))


# ------------------------------------------------------------------------------- the closure and the CAD re-run ---
def _state(joint: WingJoint = JOINT, tube: tuple[float, float] = (0.025, 0.023), pod: PodShape = FLAT) -> ClosureState:
    built = BuiltMass({"wing": 0.5}, pod, 0.112, wing_joint=joint, tail_boom_tube_m=tube)
    return ClosureState(sized("g1"), None, None, built)


def test_a_new_joint_or_tube_is_a_new_state() -> None:
    same = _state()
    for repeat in (_state(), _state(joint=dataclasses.replace(JOINT, wrap_length_m=0.1121))):
        assert closure._repeats(same, repeat)  # it follows the weight, a tenth of a millimetre a pass
    for other in (_state(joint=dataclasses.replace(JOINT, wrap_length_m=0.115)), _state(tube=(0.028, 0.024)),
                  _state(pod=PodShape.flat(0.112, 0.103, 0.800, NOSE_LENGTH_M))):
        assert not closure._repeats(same, other) and same.key != other.key


def test_what_sizing_is_given_keeps_the_joint_and_the_tube() -> None:
    built = _state().next_built
    for kept in (closure._sizing_input(built), closure._with_model_keys(built, sized("g1"))):
        assert (kept.wing_joint, kept.tail_boom_tube_m) == (built.wing_joint, built.tail_boom_tube_m)


def test_a_flat_designs_rerun_stays_flat_and_keeps_its_joint(closed: dict[str, ClosedDesign], db: Path) -> None:
    from src import pipeline
    host = closed["g1"]  # Task 13g: g1, for the retired g1_vtail
    longer = dataclasses.replace(host.built.pod, length_m=host.built.pod.length_m + 0.040)
    ledger = {**host.built.items, "fuselage": host.built.items["fuselage"] + 0.05}
    from src.tools.aero_cad.cad_packer import _pod_fields
    from tests.as_built_fixtures import cad
    packed = cad(4.0, as_built_ledger=ledger, **_pod_fields(longer))
    assert closure.cad_moved(host, packed)
    assert pipeline._cad_seed(packed) == (ledger, longer)
    rerun = size_from_cad(CASES["g1"], ROOT, A, S, db, *pipeline._cad_seed(packed))
    assert built_pod(rerun.sizing) == longer == rerun.built.pod
    assert wing_joint_of(rerun.sizing) == wing_joint_of(host.sizing)
    assert rerun.sizing.tail_boom_tube_m == host.sizing.tail_boom_tube_m
    assert not closure.cad_moved(rerun, packed.model_copy(update={"as_built_ledger": dict(rerun.built.items)}))


def test_a_pod_that_only_grew_in_height_is_a_moved_pod(closed: dict[str, ClosedDesign]) -> None:
    host = closed["g1"].built  # Task 13g: g1, for the retired g1_vtail
    taller = PodShape.flat(host.pod.width_m, host.pod.height_m + 0.0008, host.pod.length_m, host.pod.nose_length_m)
    assert abs(taller.equivalent_diameter_m - host.pod.equivalent_diameter_m) < closure.CAD_POD_RERUN_TOL_M
    assert closure.needs_rerun(host, host.items, taller, 4.0) and not closure.needs_rerun(host, host.items, host.pod, 4.0)


def test_no_stale_pod_survives_in_a_record(closed: dict[str, ClosedDesign]) -> None:
    """Wherever the old two fields are cleared the pod's own goes too."""
    host = closed["g1"]  # Task 13g: g1, for the retired g1_vtail
    assert host.sizing.built_pod_diameter_m == pytest.approx(built_pod(host.sizing).equivalent_diameter_m)
    capped = closure._cap_result(host, host.sizing, host.bom).sizing
    assert built_pod(capped) is None and capped.built_pod is None and capped.built_pod_diameter_m is None


def test_a_design_whose_pod_holds_no_kit_says_so_to_the_user(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """What the pod itself fails (here the bay under the wing box) leaves no kit, and the design an estimate."""
    fault = "the avionics have 2.0 mm under the wing box and need 5 mm"
    monkeypatch.setattr(closure_kit, "pod_before_kit", lambda *_: KitPod(FLAT, None, PodRefusal(fault, "height")))
    size_as_built.cache_clear()
    design = size_as_built(CASES["g1"], {}, A, S, db)
    size_as_built.cache_clear()
    assert design.built is None and design.sizing.structure_source == "model estimate"
    assert any(note.startswith("No kit:") and fault in note for note in design.warning_notes)


def test_a_kit_that_is_cut_but_not_ready_is_booked_and_says_so(closed: dict[str, ClosedDesign],
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """Its masses are nearer the truth than an estimate; the reason reaches the run's warnings."""
    design, fault = closed["g1"], "Do not build or fly this kit: its nose is too weak"
    monkeypatch.setattr(closure_kit, "not_ready", lambda _: PodRefusal(fault, None))
    built, refusal = closure._kit_built(design.sizing, design.bom, 0.112, S)
    assert built is not None and built.items["fuselage"] > 0.4 and refusal == fault
    state = ClosureState(design.sizing, design.bom, built, built, 0.112, refusal, 0.17)
    told = closure._result(state, built, 3)
    assert told.sizing.structure_source == "kit"
    assert any(note.startswith("Kit not ready") and fault in note for note in told.warning_notes)
    assert not any("not ready" in note for note in design.warning_notes)  # g1's own kit is ready


def test_a_boom_that_no_tube_holds_leaves_the_kit_with_its_own_tube(closed: dict[str, ClosedDesign],
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    def none_holds(*_: object) -> None:
        raise TailBoomRefusal("no stock tube holds a tail 4.00 wing chords behind the wing")
    design = closed["g1"]
    monkeypatch.setattr(closure_kit, "tail_boom_choice", none_holds)
    built, refusal = closure._kit_built(design.sizing, design.bom, 0.112, S)
    assert built.tail_boom_tube_m == design.sizing.tail_boom_tube_m and "no stock tube holds a tail" in refusal


def test_a_height_that_the_kit_had_to_add_is_kept(closed: dict[str, ClosedDesign],
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    """So that sizing chooses the battery's box by it. A width it added is not: pod and kit climbed together by it."""
    design = closed["g1"]
    pod, real = design.built.pod, closure_kit.pod_before_kit
    taller = PodShape.flat(pod.width_m + 0.002, pod.height_m + 0.004, pod.length_m, pod.nose_length_m)
    monkeypatch.setattr(closure_kit, "not_ready", lambda _: None)  # the kit taken where the cheap checks end
    monkeypatch.setattr(closure_kit, "pod_before_kit",
                        lambda *args, **more: dataclasses.replace(real(*args, **more), pod=taller))
    grown, _ = closure._kit_built(design.sizing, design.bom, 0.112, S)
    assert grown.least_pod_height_m == taller.height_m
    monkeypatch.undo()
    again, _ = closure._kit_built(design.sizing, design.bom, 0.112, S, grown)
    assert again.least_pod_height_m == grown.least_pod_height_m
    resized = size_aircraft(CASES["g1"], ROOT, A, closure._sizing_input(grown))
    assert resized.pod.height_m >= taller.height_m and resized.pod.width_m < taller.width_m


# --------------------------------------------------------------------------------------------- the old fields ---
READERS: Final[dict[str, str]] = {
    "src/schemas/state.py": "the fields themselves",
    "src/tools/sizing/pod_record.py": "the one door to an old record's pod",
    "src/tools/sizing/mass_model.py": "Geometry's own property",
    "src/tools/sizing/mission_solver.py": "writes the record",
    "src/tools/sizing/layouts.py": "a function's argument",
    "src/tools/as_built/closure.py": "writes the record",
    "src/tools/aero_cad/layout.py": "AircraftLayout's own property",
    "src/tools/aero_cad/cad_packer.py": "writes the record",
    "src/tools/aero_cad/components.py": "the round pod's rules",
    "src/tools/aero_cad/build.py": "the round pod's search",
    "src/tools/aero_cad/payload_fit.py": "the round pod's rules",
    "src/tools/fabrication/kit_pod.py": "the round pod's search",
    "src/agent/report.py": "words (the plan's Task 15)", "src/agent/critic_node.py": "words (the plan's Task 15)",
    "src/ui/presenters.py": "words (the plan's Task 15)", "src/ui/electrical_presenters.py": "words (the plan's Task 15)"}


def test_no_reader_uses_the_old_diameter() -> None:
    root = Path(__file__).parents[1]
    found = {str(path.relative_to(root)) for path in (root / "src").rglob("*.py")
             if re.search(r"fuselage_diameter_m|built_pod_diameter_m", path.read_text(encoding="utf-8"))}
    assert found <= set(READERS), sorted(found - set(READERS))


def test_a_flat_design_past_group_1_in_its_closure_closes_round_and_stays_round(monkeypatch: pytest.MonkeyPatch,
                                                                               db: Path) -> None:
    """The flat pod's kit was checked in Group 1 only: a closure whose flat design grows past it starts again on the
    round pod, and every pass after is round, whatever it weighs then."""
    flat = sized("g1")
    with round_pods():
        round_g1 = size_aircraft(CASES["g1"], DESIGN_KNOBS.get("g1"))
    heavy = flat.model_copy(update={"mtow_kg": GROUP1_UPPER_KG + 0.5, "dod_group": 2})
    asked: list[bool] = []

    def scripted(inputs: closure._Inputs, sized_on: object, anchor_m: Optional[float]) -> ClosureState:
        asked.append(inputs.round_only)
        bom = select_bom(db, component_needs(round_g1, CASES["g1"]))
        return ClosureState(round_g1 if inputs.round_only else heavy, bom, None, None, anchor_m, "no kit here")
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_spar_refusal", lambda _inputs: None)  # no root step (Task 13i: the probe decides)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, db))
    assert asked[0] is False and len(asked) >= 2 and all(asked[1:])
    assert not sized_pod(heavy).is_round and sized_pod(closed.sizing).is_round
    assert any("past Group 1" in note and "round pod" in note for note in closed.notes)


def test_a_closure_on_the_round_pod_sizes_round() -> None:
    assert sized_pod(size_aircraft(CASES["g1"], DESIGN_KNOBS.get("g1"), A, round_pod=True)).is_round


def test_a_kit_built_without_its_avionics_bay_says_so(monkeypatch: pytest.MonkeyPatch, db: Path,
                                                      caplog: pytest.LogCaptureFixture) -> None:
    """The bay found no place beside the battery: the closure's kit is weighed without it. A warning, and a line in
    the kit's note, for the parts list then lacks a place the packer must find."""
    s = size_aircraft(CASES["g1"], ROOT)
    bom = select_bom(db, component_needs(s, CASES["g1"]), A)
    layout = closure_kit.default_station_layout(s, bom, sized_pod(s), S)
    parts = closure_kit.default_station_parts(s, bom, layout, S)
    monkeypatch.setattr(closure_kit, "fits_kit", lambda *_: False)
    with caplog.at_level("WARNING", logger=closure_kit.logger.name):
        kept, note = closure_kit.with_avionics(s, bom, layout, parts, S)
    assert len(kept) == len(parts) and note.startswith(closure_kit.NO_BAY_NOTE) and "mm behind the battery" in note
    assert any(closure_kit.NO_BAY_NOTE in r.getMessage() for r in caplog.records)


def test_a_kit_without_a_place_for_its_avionics_bay_is_not_ready(monkeypatch: pytest.MonkeyPatch, db: Path) -> None:
    """Task 13i, item 4: the finding is the kit's refusal, not a note: the closure books the kit as cut but not ready,
    with the sentence and the room it measured as the reason, said once."""
    # Arrange: a kit that is otherwise ready, weighed without its bay
    s = size_aircraft(CASES["g1"], ROOT)
    bom = select_bom(db, component_needs(s, CASES["g1"]), A)
    said = closure_kit.no_bay_note((0.080, 0.060, 0.040), 0.031, 0.012, 0.004)
    kit = closure_kit.ClosureKit(FLAT, None, closure_kit.TubeStock(od_m=0.016, id_m=0.014), object(), None,
                                 note=said)  # the kit itself is not read: its ledger is stubbed
    monkeypatch.setattr(closure, "flat_closure_kit", lambda *_a: kit)
    monkeypatch.setattr(closure, "kit_ledger", lambda *_a: {"fuselage": 0.6})
    # Act
    built, refusal = closure._kit_built(s, bom, 0.112, S)
    closed = closure._result(ClosureState(s, bom, None, built, 0.112, refusal, 0.15), built, 1)
    # Assert
    assert built is not None and refusal == said and "88 mm" in refusal and "31 mm behind the battery" in refusal
    assert not closed.is_ready
    assert sum(said in note for note in closed.notes) == 1


def test_the_ready_state_is_the_closures_own(db: Path) -> None:
    """A kit is ready when one is cut and nothing refuses it; a kit cut but not ready, or none, is not."""
    s = size_aircraft(CASES["g1"], ROOT)
    bom = select_bom(db, component_needs(s, CASES["g1"]), A)
    built = BuiltMass({"fuselage": 0.6}, FLAT, 0.11)
    ready = closure._result(ClosureState(s, bom, None, built, 0.11), built, 1)
    cut = closure._result(ClosureState(s, bom, None, built, 0.11, "the nose is too weak"), built, 1)
    none = closure._result(ClosureState(s, bom, None, None, 0.11, "no stock tube fits the wing"), None, 1)
    assert (ready.is_ready, cut.is_ready, none.is_ready) == (True, False, False)


def test_a_closure_whose_packs_take_turns_pins_the_heavier_pack_and_settles(monkeypatch: pytest.MonkeyPatch,
                                                                           db: Path) -> None:
    """g1_vtail took turns between 6S4P at 3.936 kg and 6S5P at 4.033 kg on its own kits. As the pack loop does inside
    one sizing, the closure keeps the heavier pack, which holds the energy at every mass of the cycle, and re-sizes on
    it: a settled design, not a cycle-resolved one."""
    s = size_aircraft(CASES["g1"], ROOT)
    bom = select_bom(db, component_needs(s, CASES["g1"]), A)
    light = bom.battery
    heavy = light.model_copy(update={"name": f"{light.cell_name} {light.series}S{light.parallel + 1}P",
                                     "parallel": light.parallel + 1, "mass_kg": light.mass_kg + 0.05,
                                     "capacity_wh": light.capacity_wh * 1.25})
    seen: list[Any] = []

    def state(pack: Any, sized_on: Optional[BuiltMass]) -> ClosureState:  # a sizing keeps its own masses (validated)
        sizing = s.model_copy(update={"battery_pack_name": pack.name, "battery_peak_power_w": 1.0,
                                      "battery_energy_j": light.capacity_wh * 1.1 * 3600.0})  # the heavy one holds
        return ClosureState(sizing, bom.model_copy(update={"battery": pack}), sized_on,
                            BuiltMass({"fuselage": 0.6}, FLAT, 0.11), 0.11)

    def scripted(inputs: Any, sized_on: Optional[BuiltMass], _anchor: Optional[float]) -> ClosureState:
        seen.append(inputs.pack_pin)
        if inputs.pack_pin is not None:
            return state(heavy, sized_on)
        return state(light, sized_on) if len(seen) % 2 else state(heavy, sized_on)
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_with_overwrap_growth", lambda closed, _inputs: closed)  # a stand-in kit pod
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, db))
    assert closed.sizing.structure_source == "kit" and closed.bom.battery.name == heavy.name
    assert (heavy.cell_name, heavy.series, heavy.parallel) in seen and closed.pack_pin == seen[-1]
    assert any("pinned" in note and heavy.name in note for note in closed.notes)


@pytest.mark.parametrize("pinned_settles", [True, False])
def test_a_pin_that_does_not_settle_says_what_still_takes_turns(monkeypatch: pytest.MonkeyPatch, db: Path,
                                                                pinned_settles: bool) -> None:
    """g1_vtail on its pinned 6S5P went on to a 4S8P state (the pin let the series go; Task 13e holds it). A pinned run
    that still cycles is resolved as any cycle, and the run says what still takes turns under the pin."""
    s = size_aircraft(CASES["g1"], ROOT)
    bom = select_bom(db, component_needs(s, CASES["g1"]), A)
    light = bom.battery
    heavy = light.model_copy(update={"name": f"{light.cell_name} {light.series}S{light.parallel + 1}P",
                                     "parallel": light.parallel + 1, "mass_kg": light.mass_kg + 0.05})
    calls: list[int] = []

    def scripted(inputs: Any, sized_on: Optional[BuiltMass], _anchor: Optional[float]) -> ClosureState:
        calls.append(1)
        is_pinned = inputs.pack_pin is not None
        pack = heavy if (is_pinned and pinned_settles) or len(calls) % 2 == 0 else light
        sizing = s.model_copy(update={"battery_pack_name": pack.name})
        return ClosureState(sizing, bom.model_copy(update={"battery": pack}), sized_on,
                            BuiltMass({"fuselage": 0.6}, FLAT, 0.11), 0.11)
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_with_overwrap_growth", lambda closed, _inputs: closed)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, db))
    source = "kit" if pinned_settles else closure.CYCLE_RESOLVED_KIT_SOURCE
    assert closed.sizing.structure_source == source
    assert any("did not settle the closure" in note and "the strings" in note for note in closed.notes) != pinned_settles


def test_a_flat_cad_rerun_past_group_1_is_closed_round(monkeypatch: pytest.MonkeyPatch, closed: dict[str, ClosedDesign],
                                                       db: Path) -> None:
    """Review of fix round 2: the CAD re-run re-sizes too, and past 9.07 kg a flat pod's kit was never checked."""
    host = closed["g1"]
    heavy = host.sizing.model_copy(update={"mtow_kg": GROUP1_UPPER_KG + 0.5, "dod_group": 2})
    asked: list[bool] = []
    monkeypatch.setattr(closure, "size_as_built", lambda *_: host)
    monkeypatch.setattr(closure, "size_aircraft", lambda *_a, **_k: heavy)
    monkeypatch.setattr(closure, "select_bom", lambda *_a, **_k: host.bom)
    monkeypatch.setattr(closure, "_close", lambda inputs: asked.append(inputs.round_only) or host)
    rerun = closure.size_from_cad(CASES["g1"], ROOT, A, S, db, dict(host.built.items), host.built.pod)
    assert asked == [True]
    assert any("past Group 1" in note and "round pod" in note for note in rerun.notes)
