"""Task 6g review I1: the capacity levers stop at a hard requirement limit.

Ruling (2026-12-18): when a lever step pushes sizing past a hard requirement limit (the hand-launch mass limit, the
group limit, any refusal above the requirement's limit) the capacity levers stop at once, and the gate is unfixable
with that reason. The EPP stand-in walk (task6g-logs/lever-walk-g1_epp_hand.log) is the spiral: root x1.03, pod
131 -> 163 -> 171 mm, AR 12 -> 7.89, where the closure's mass search climbs to 16.8 kg against the 9.07 kg hand-launch
limit, and the levers then went on lowering the aspect ratio to 4.51 at 17-18 kg."""

import pytest

from src.agent import critic, nodes
from src.agent.wing_levers import CapacityReading, MassLimit, hard_mass_limit, levers_end_text, plan_capacity
from src.schemas.knobs import MIN_POD_DIAMETER_KEY, ROOT_THICKNESS_SCALE_KEY
from src.schemas.state import WingCapacityFailure
from src.tools.sizing.topology import GROUP1_UPPER_KG, GROUP2_UPPER_KG, GROUP3_UPPER_KG
from src.ui.examples import G1_EPP_HAND
from tests.reference_designs import saved_kit_design

HAND = MassLimit(GROUP1_UPPER_KG, "hand-launch")
SM_KNOB = critic.TAILED_SM_KNOB
END = ("the levers ended: the wing reached 17.4 kg against the 9.07 kg hand-launch limit after root ×1.03, "
       "pod 171 mm, AR 9.07")


def _refused(scale: float, aspect: float, kg: float, **kw) -> CapacityReading:
    return CapacityReading(root_scale=scale, aspect_ratio=aspect, refused=True, cause="socket", epp=True,
                           refused_at_kg=kg, limit_kg=HAND.kg, limit_name=HAND.name, **kw)


def _history(*steps: tuple[CapacityReading, str]) -> list[dict]:
    """Critic log entries; a lever that undoes the root carries the "undone" verdict that spent it."""
    return [{"wing_capacity": plan_capacity(reading, []).record()
             | {"lever": lever, "verdict": "undone" if lever.startswith("undo_root") else ""}}
            for reading, lever in steps]


# The spiral, as the walk logged it (passes 0, 4, 5, 7; the root step to x1.06 was undone), each lever moved; the next
# pass is over the limit.
SPIRAL = _history((_refused(1.0, 12.0, 3.8, pod_m=0.114), "root"),
                  (_refused(1.06, 10.43, 3.8, pod_m=0.114), "undo_root+pod_width"),
                  (_refused(1.03, 10.43, 7.4, pod_m=0.163, pod_width_m=0.163), "aspect_ratio"),
                  (_refused(1.03, 9.07, 7.7, pod_m=0.163, pod_width_m=0.171), "aspect_ratio"))


def test_the_hard_mass_limit_of_a_hand_launch_a_group_and_neither() -> None:
    assert hard_mass_limit(G1_EPP_HAND) == HAND
    runway = saved_kit_design("g1")[0]
    assert runway.launch_method != "hand"
    assert hard_mass_limit(runway.model_copy(update={"group_constraint": 2})) == MassLimit(GROUP2_UPPER_KG, "Group 2")
    assert hard_mass_limit(runway.model_copy(update={"group_constraint": None})) == MassLimit(GROUP3_UPPER_KG,
                                                                                              "Group 3")
    assert hard_mass_limit(None) is None


def test_a_lever_step_past_the_hand_launch_limit_stops_the_levers_at_once() -> None:
    over = _refused(1.03, 9.07, 17.4, pod_m=0.163, pod_width_m=0.171)
    plan = plan_capacity(over, SPIRAL)
    assert plan.stopped and plan.lever == "" and plan.blocks and not plan.undo_root
    assert levers_end_text(plan.reading) == END
    assert "the levers ended" in plan.summary()


def test_the_levers_run_while_the_mass_stays_within_the_limit() -> None:
    within = _refused(1.03, 9.07, 7.7, pod_m=0.163, pod_width_m=0.171)
    # the spiral's last pass stepped the AR, which re-opens the root lever (ruling, Task 6 fix round 1)
    assert plan_capacity(within, SPIRAL).lever == "root"


def test_a_first_pass_over_the_limit_still_tries_the_levers() -> None:
    """No lever has moved yet: the closure's search went past the limit looking for a root, which a lever may fix."""
    plan = plan_capacity(_refused(1.0, 12.0, 16.8, pod_m=0.114), [])
    assert not plan.stopped and plan.lever == "root"


def _stage_state(kg: float) -> dict:
    failure = WingCapacityFailure(cause="socket", multiplier=None, shortfall=None, pod_m=0.163, refused_at_kg=kg,
                                  diverged=True)
    stage_error = {"stage": "sizing", "message": "EPP foam wing does not close", "failure_kind": "wing_capacity",
                   "wing_capacity": failure}
    overrides = {ROOT_THICKNESS_SCALE_KEY: 1.03, MIN_POD_DIAMETER_KEY: 0.171, "aspect_ratio": 9.07}
    return {"stage_error": stage_error, "sizing_overrides": overrides, "critic_log": SPIRAL,
            "requirements": G1_EPP_HAND}


def test_the_stopped_stage_gate_is_unfixable_and_names_the_limit() -> None:
    state = _stage_state(17.4)
    plan = nodes._capacity_plan(state)
    assert plan is not None and plan.stopped
    gate = nodes._with_capacity(state, [critic.pipeline_gate("sizing", "EPP foam wing does not close",
                                                             "wing_capacity")], plan)[0]
    assert gate.detail.startswith(f"{END}: ")
    overrides, changes = critic.apply_adjustments(state["sizing_overrides"], "electric", [], [gate], None, "sizing",
                                                  band=None, sm_knob=SM_KNOB, capacity=plan)
    assert changes == [] and overrides == state["sizing_overrides"]
    assert critic.unfixable([gate], None, "sizing", band=None, sm_knob=SM_KNOB, capacity=plan) == ["pipeline"]


def test_within_the_limit_the_stage_gate_keeps_its_lever() -> None:
    state = _stage_state(7.7)
    plan = nodes._capacity_plan(state)
    assert not plan.stopped and plan.lever == "root"  # the AR step re-opened the root (Task 6 fix round 1 ruling)


@pytest.mark.parametrize("kg", [9.07, 9.0])
def test_at_or_under_the_limit_is_not_past_it(kg: float) -> None:
    assert not _refused(1.03, 9.07, kg).over_limit
