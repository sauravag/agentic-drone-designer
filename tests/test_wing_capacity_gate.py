"""Task 6g: the wing-capacity gate and its critic levers (user's lever order 2026-12-17, ruling 2026-12-18).

Levers: bonded inserts (automatic in the spar code) -> a thicker root (`root_thickness_scale`, rule-only, to 1.15) ->
a wider pod (automatic for the overwrap; the rule-only EPP minimum pod width) -> aspect ratio down -> refuse with the
cause (and, for strength, the bending multiplier). A root step is kept only when it reduces the pod growth the
overwrap drove or the capacity shortfall; otherwise it is undone and the next lever runs."""

import pytest

from src.agent import critic, nodes
from src.agent.agent_schemas import Adjustment
from src.agent.wing_levers import CapacityReading, plan_capacity, reading_from_cad
from src.schemas.fabrication import DEFAULT_FABRICATION as DEFAULT_SETTINGS, TubeStock
from src.schemas.knobs import MIN_POD_DIAMETER_KEY, OVERRIDE_BOUNDS, ROOT_THICKNESS_CAP, ROOT_THICKNESS_SCALE_KEY
from src.schemas.state import CADArtifacts, OverwrapPodGrowth
from src.tools.aero_cad import cad_packer
from src.tools.fabrication.kit import KitUnavailable
from src.tools.fabrication.overwrap import OverwrapGap
from src.tools.fabrication.spar_insert_plan import (MAX_INSERTS_PER_MEMBER, CapacityRecord, WingCapacityRefusal,
                                                    refusal_capacity)
from src.tools.fabrication.tubes import all_refused
from src.tools.sizing.errors import NeitherPowertrainError, SparTubeError
from src.tools.sizing.layouts import StaticMarginBand
from src.ui.agent_service import AgentRunView
from src.ui.gate_text import gate_sentence
from tests.gate_fixtures import cad_artifacts
from tests.reference_designs import saved_kit_design

BAND = StaticMarginBand(0.05, 0.10, 0.15)
SM_KNOB = critic.TAILED_SM_KNOB
REASON = ("no stock tube fits the wing at y = 0.072 m (the 14 mm tube with 2 bonded inserts needs ×1.12 its bending "
          "capacity)")
STRENGTH = dict(kit_warning=f"No laser kit: {REASON}", wing_capacity_multiplier=1.12, wing_capacity_cause="strength")
AR_MIN = OVERRIDE_BOUNDS["aspect_ratio"][0]


@pytest.fixture(scope="module")
def g1():
    return saved_kit_design("g1")[1]


def _growth(mm: float) -> OverwrapPodGrowth:
    return OverwrapPodGrowth(pod_without_m=0.1659, pod_m=0.1659 + mm * 1e-3, mass_kg=0.043, cd0_delta=0.002)


def _fixes(cad: CADArtifacts, sizing):
    return critic._rule_fixes([critic.wing_capacity_gate(cad)], cad, None, BAND, SM_KNOB, sizing)


# ------------------------------------------------------------------------------------------------- the gate ---
def test_no_refusal_no_gate() -> None:
    gate = critic.wing_capacity_gate(cad_artifacts())
    assert gate.name == "wing_capacity" and gate.passed and not gate.gated
    assert critic.gate_status(gate) == "not gated"


def test_a_strength_refusal_fails_the_gate_with_its_multiplier() -> None:
    gate = critic.wing_capacity_gate(cad_artifacts(**STRENGTH))
    assert not gate.passed and gate.gated
    assert gate.detail == (f"the wing spar needs ×1.12 its bending capacity after {MAX_INSERTS_PER_MEMBER} bonded "
                           f"inserts ({REASON})")


@pytest.mark.parametrize("cause", ["overlap_reach", "sleeve_reach", "bond_length", "socket", "overwrap_gap"])
def test_a_geometric_refusal_fails_the_gate_and_never_quotes_a_multiplier(cause: str) -> None:
    gate = critic.wing_capacity_gate(cad_artifacts(kit_warning="No laser kit: refused", wing_capacity_cause=cause))
    assert not gate.passed and gate.gated
    assert "×" not in gate.detail and gate.detail.endswith("(refused)")


def test_the_gate_names_include_the_capacity_gate() -> None:
    assert "wing_capacity" in critic.GateName.__args__  # type: ignore[attr-defined]


def test_pod_growth_fails_the_gate_while_the_root_can_still_step_and_warns_after() -> None:
    open_gate = critic.wing_capacity_gate(cad_artifacts(), _growth(16.8))
    spent = critic.wing_capacity_gate(cad_artifacts(), _growth(16.8), growth_blocks=False)
    assert not open_gate.passed and "16.8 mm" in open_gate.detail
    assert spent.passed and spent.gated and spent.warned and "16.8 mm" in spent.detail


# ---------------------------------------------------------------------------------------- the rule levers ---
def test_the_first_fix_is_the_root_thickness_step(g1) -> None:
    fixes = _fixes(cad_artifacts(**STRENGTH), g1)
    assert [(f.knob, f.direction) for f in fixes] == [(ROOT_THICKNESS_SCALE_KEY, "increase")]
    assert fixes[0].reason == "a thicker root admits a deeper spar tube"


def test_at_the_cap_the_fix_lowers_the_aspect_ratio(g1) -> None:
    capped = g1.model_copy(update={"root_thickness_scale": ROOT_THICKNESS_CAP})
    fixes = _fixes(cad_artifacts(**STRENGTH), capped)
    assert [(f.knob, f.direction) for f in fixes] == [("aspect_ratio", "decrease")]
    assert fixes[0].reason == "a lower aspect ratio cuts the root moment and deepens the root"


def test_an_epp_wing_takes_the_thickness_step_too(g1) -> None:
    epp = g1.model_copy(update={"wing_material": "epp"})
    fixes = _fixes(cad_artifacts(kit_warning="No laser kit: x", wing_capacity_cause="sleeve_reach"), epp)
    assert [(f.knob, f.direction) for f in fixes] == [(ROOT_THICKNESS_SCALE_KEY, "increase")]


def test_at_both_bounds_the_gate_is_unfixable_and_keeps_its_multiplier(g1) -> None:
    stuck = g1.model_copy(update={"root_thickness_scale": ROOT_THICKNESS_CAP, "aspect_ratio": AR_MIN})
    cad = cad_artifacts(**STRENGTH)
    gate = critic.wing_capacity_gate(cad)
    assert _fixes(cad, stuck) == []
    assert critic.unfixable([gate], cad, None, band=BAND, sm_knob=SM_KNOB, sizing=stuck) == ["wing_capacity"]
    assert "×1.12" in gate.detail


def test_the_capacity_ar_decrease_beats_the_ld_increase(g1) -> None:
    capped = g1.model_copy(update={"root_thickness_scale": ROOT_THICKNESS_CAP})
    cad = cad_artifacts(**STRENGTH)
    ld = critic.GateResult("lift_to_drag", False, "low", "low", "induced")
    overrides, changes = critic.apply_adjustments({"aspect_ratio": 12.0}, "electric", [],
                                                  [ld, critic.wing_capacity_gate(cad)], cad, band=BAND,
                                                  sm_knob=SM_KNOB, sizing=capped)
    assert overrides["aspect_ratio"] < 12.0
    assert [(c.knob, c.direction, c.source) for c in changes] == [("aspect_ratio", "decrease", "rule")]


def test_the_llm_cannot_move_the_root_thickness() -> None:
    llm = [Adjustment(knob=ROOT_THICKNESS_SCALE_KEY, direction="increase", reason="thicker")]
    overrides, changes = critic.apply_adjustments({}, "electric", llm, [critic.GateResult("reserve", False, "low")],
                                                  None, band=None, sm_knob=SM_KNOB)
    assert ROOT_THICKNESS_SCALE_KEY not in overrides
    assert all(c.knob != ROOT_THICKNESS_SCALE_KEY for c in changes)


# ------------------------------------------------------------------------------- keep or undo a root step ---
def _reading(scale: float, **kw) -> CapacityReading:
    return CapacityReading(root_scale=scale, aspect_ratio=12.0, **kw)


def _entry(reading: CapacityReading, lever: str) -> dict:
    return {"wing_capacity": plan_capacity(reading, []).record() | {"lever": lever}}


def test_a_root_step_that_does_not_reduce_the_growth_is_undone_and_the_growth_accepted() -> None:
    """g1_hand at n 6.3: its overwrap growth does not move with the root (task6g-logs/probe-readings-g1_hand.log)."""
    before = _reading(1.0, growth_m=0.047, mtow_kg=6.9846, cd0=0.021113)
    after = _reading(1.03, growth_m=0.047, mtow_kg=6.9864, cd0=0.021135)
    plan = plan_capacity(after, [_entry(before, "root")])
    assert plan.verdict == "undone" and plan.lever == "undo_root" and plan.blocks
    settled = plan_capacity(_reading(1.0, growth_m=0.047), [_entry(before, "root"), {"wing_capacity": plan.record()}])
    assert settled.lever == "" and not settled.blocks  # growth accepted: lever 3 is the pod search's own


def test_a_root_step_that_clears_the_refusal_is_kept_and_its_cost_names_the_basis_change() -> None:
    """g1 at n 6.3: the socket refusal at 1.00 and 1.03 clears at 1.06 (task6g-logs/probe-readings-g1.log). Review I3:
    at x1.03 sizing booked the no-kit model's analytic pod, at x1.06 the built kit pod, so the +14 % CD0 between them
    is the basis, not the root's cost: no before -> after figure is given."""
    before = _reading(1.03, refused=True, cause="socket", mtow_kg=4.2779, cd0=0.018926)
    after = _reading(1.06, mtow_kg=4.1058, cd0=0.021632)
    plan = plan_capacity(after, [_entry(before, "root")])
    assert plan.verdict == "kept" and plan.lever == "" and not plan.blocks
    assert plan.cost.startswith("basis changed (kit now builds)")
    assert "→" not in plan.cost and "%" not in plan.cost and "0.01893" not in plan.cost
    assert "MTOW 4.106 kg, CD0 0.02163" in plan.cost


def test_a_step_on_the_same_basis_reports_its_cost() -> None:
    before = _reading(1.03, mtow_kg=4.9720, cd0=0.020000, growth_m=0.0183)
    after = _reading(1.06, mtow_kg=4.9150, cd0=0.020320)
    plan = plan_capacity(after, [_entry(before, "root")])
    assert plan.cost == "MTOW 4.972 → 4.915 kg (-1.1 %), CD0 0.02000 → 0.02032 (+1.6 %)"


def test_a_step_that_refuses_a_kit_that_built_names_the_basis_change() -> None:
    before = _reading(1.0, mtow_kg=4.10, cd0=0.0216, growth_m=0.0183)
    after = _reading(1.03, refused=True, cause="socket", mtow_kg=4.28, cd0=0.0189)
    plan = plan_capacity(after, [_entry(before, "root")])
    assert plan.verdict == "undone" and plan.cost.startswith("basis changed (kit now refused)")
    assert "→" not in plan.cost


def test_a_persisting_refusal_with_no_measure_keeps_stepping_toward_the_cap() -> None:
    before = _reading(1.0, refused=True, cause="socket")
    plan = plan_capacity(_reading(1.03, refused=True, cause="socket"), [_entry(before, "root")])
    assert plan.verdict == "kept" and plan.lever == "root"


def test_a_root_step_that_raises_the_same_shortfall_is_undone_and_the_next_lever_runs() -> None:
    """EPP at the x1.425 stand-in: the sleeve bond shortfall 61.3/49.3 at 1.00 falls to 60.4/57.9 at 1.03 and the
    insert bond's rises to 73.1/60.0 at 1.06 (task6g-logs/probe-readings-g1_epp_hand.log); the pod is next."""
    at_100 = _reading(1.0, refused=True, cause="bond_length", shortfall=61.3 / 49.3, epp=True, pod_m=0.12)
    at_103 = _reading(1.03, refused=True, cause="bond_length", shortfall=60.4 / 57.9, epp=True, pod_m=0.12)
    at_106 = _reading(1.06, refused=True, cause="bond_length", shortfall=73.1 / 60.0, epp=True, pod_m=0.12)
    kept = plan_capacity(at_103, [_entry(at_100, "root")])
    assert kept.verdict == "kept" and kept.lever == "root"
    undone = plan_capacity(at_106, [_entry(at_103, "root")])
    assert undone.verdict == "undone" and undone.lever == "undo_root+pod_width"
    assert undone.pod_width_m == pytest.approx(0.12 * 1.15)


def test_a_built_up_wing_with_a_spent_root_lowers_the_aspect_ratio() -> None:
    before = _reading(1.0, refused=True, cause="strength", multiplier=1.20)
    plan = plan_capacity(_reading(1.03, refused=True, cause="strength", multiplier=1.21), [_entry(before, "root")])
    assert plan.verdict == "undone" and plan.lever == "undo_root+aspect_ratio"


def test_an_epp_wing_at_the_cap_widens_the_pod_up_to_the_pod_growth_limit() -> None:
    first = _reading(1.15, refused=True, cause="insertion", epp=True, pod_m=0.140)
    assert plan_capacity(first, []).pod_width_m == pytest.approx(0.140 * 1.15)
    history = [{"wing_capacity": plan_capacity(first, []).record()}]
    near = _reading(1.15, refused=True, cause="insertion", epp=True, pod_m=0.200, pod_width_m=0.200)
    assert plan_capacity(near, history).pod_width_m == pytest.approx(0.140 * 1.5)  # kit_pod.MAX_POD_GROWTH
    at_limit = _reading(1.15, refused=True, cause="insertion", epp=True, pod_m=0.210, pod_width_m=0.210)
    assert plan_capacity(at_limit, history).lever == "aspect_ratio"


def test_a_strength_refusal_on_an_epp_wing_skips_the_pod() -> None:
    plan = plan_capacity(_reading(1.15, refused=True, cause="strength", multiplier=1.3, epp=True, pod_m=0.14), [])
    assert plan.lever == "aspect_ratio"


def test_the_pod_width_is_applied_as_a_rule_change() -> None:
    plan = plan_capacity(_reading(1.15, refused=True, cause="socket", epp=True, pod_m=0.14), [])
    gate = critic.pipeline_gate("sizing", "no spar", "wing_capacity")
    overrides, changes = critic.apply_adjustments({ROOT_THICKNESS_SCALE_KEY: 1.15}, "electric", [], [gate], None,
                                                  "sizing", band=None, sm_knob=SM_KNOB, capacity=plan)
    assert overrides[MIN_POD_DIAMETER_KEY] == pytest.approx(0.161)
    assert [(c.knob, c.source) for c in changes] == [(MIN_POD_DIAMETER_KEY, "rule")]
    assert critic.unfixable([gate], None, "sizing", band=None, sm_knob=SM_KNOB, capacity=plan) == []


def test_reading_from_a_buildable_design_carries_the_growth_and_its_cost(g1) -> None:
    grown = g1.model_copy(update={"overwrap_pod_growth": _growth(16.8)})
    reading = reading_from_cad(grown, cad_artifacts(), {})
    assert not reading.refused and reading.growth_m == pytest.approx(0.0168)
    assert (reading.mtow_kg, reading.cd0) == (grown.mtow_kg, grown.cd0)


# --------------------------------------------------------------------------- the packer and the failures ---
def test_the_packer_records_the_multiplier(monkeypatch: pytest.MonkeyPatch) -> None:
    refusal = WingCapacityRefusal(REASON, y_m=0.072, cause="strength", od_m=0.014, multiplier=1.12)

    def refuse(*_args, **_kwargs):
        raise refusal

    monkeypatch.setattr(cad_packer, "_kit_airframe", refuse)
    monkeypatch.setattr(cad_packer, "_shell_airframe", lambda *args: cad_packer._Airframe((), kit_warning=args[-1]))
    monkeypatch.setattr(cad_packer, "kit_eligible", lambda _sizing: True)
    airframe = cad_packer._airframe(None, None, None, None, (), None, None)  # type: ignore[arg-type]
    assert airframe.kit_warning == f"No laser kit: {REASON}"  # unchanged
    assert airframe.capacity == refusal_capacity(refusal)
    assert (airframe.capacity.multiplier, airframe.capacity.cause) == (1.12, "strength")


def test_any_root_refused_by_the_overwrap_gap_is_a_capacity_refusal() -> None:
    """Review M-4 (6f2): a refused kit's lead may be a plain refusal while another root's is the overwrap gap."""
    gap = OverwrapGap("the centreline overwrap (106 mm long) does not fit", needed_m=0.106, available_m=0.092)
    combined = all_refused([(TubeStock(od_m=0.012, id_m=0.010), KitUnavailable("no stock tube fits")),
                            (TubeStock(od_m=0.014, id_m=0.012), gap)])
    assert refusal_capacity(combined).cause == "overwrap_gap"
    assert refusal_capacity(KitUnavailable("wing bolt e/d")) is None


def test_an_epp_spar_sizing_failure_is_kind_wing_capacity() -> None:
    def wrapped(spar: SparTubeError) -> NeitherPowertrainError:
        try:
            raise NeitherPowertrainError("neither closes") from spar
        except NeitherPowertrainError as exc:
            return exc

    assert nodes.failure_kind_of(wrapped(SparTubeError("x", bending_multiplier=1.3))) == "wing_capacity"
    assert nodes.failure_kind_of(wrapped(SparTubeError("x", cause="bond_length"))) == "wing_capacity"
    assert nodes.failure_kind_of(wrapped(SparTubeError("tail spar"))) == "neither_powertrain"


def test_old_cad_records_load_without_the_multiplier() -> None:
    cad = cad_artifacts()
    assert cad.wing_capacity_multiplier is None and cad.wing_capacity_cause is None
    assert "wing_capacity_multiplier" not in cad.model_dump() and "wing_capacity_cause" not in cad.model_dump()
    assert CADArtifacts.model_validate(cad.model_dump()) == cad


# ---------------------------------------------------------------------------------------- the gate text ---
def test_the_gate_sentence() -> None:
    cad = cad_artifacts(**STRENGTH)
    view = AgentRunView("not_converged", cad=cad)
    gate = critic.gates_as_dicts([critic.wing_capacity_gate(cad)])[0]
    text = gate_sentence(gate, view)
    assert text.startswith("The wing spar cannot carry the gust at the root even with bonded inserts: ")
    assert "×1.12" in text


# ------------------------------------------------------------------- the plain EPP refusal at a blended root ---
def test_the_plain_epp_refusal_at_a_blended_root_names_the_station_that_binds() -> None:
    """At root x1.06 under the x1.425 stand-in the 20x16 root fits the joint but no tube steps down at y = 0.245 m,
    inside the blend's fade (task6g-logs/probe-tip-text.log); the old text blamed the 7.9 mm depth at the tip.
    Task 17: on g1_epp_hand at its gust rating, with the gust cases the selection loads, x1.425 now builds (a 20x16
    root, 24x20 socket); x1.5 is the first stand-in probed that refuses, and it refuses as described, at y = 0.246 m
    (task17-logs/c/epp-refusal-probe.log)."""
    import dataclasses

    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.fabrication import epp_kit
    from src.tools.fabrication.tubes import load_cases, tube_ratio
    from src.tools.sizing.mission_solver import size_aircraft
    from src.tools.structures import spar_tube
    from src.ui.examples import G1_EPP_HAND
    from tests.reference_designs import G1_EPP_HAND_GUST_RATING_MS, rated

    s, at_rating = DEFAULT_FABRICATION, rated(G1_EPP_HAND_GUST_RATING_MS)
    wing0 = dataclasses.replace(epp_kit.kit_wing_spar_inputs(size_aircraft(G1_EPP_HAND, at_rating), s), joint_y_m=0.055)
    cases = load_cases(wing0.mtow_kg, wing0.semi_span_m, wing0.joint_y_m, None, spar_tube._wing_torsion(wing0, s), s)
    need = s.model_copy(update={"n_limit": s.n_limit * 1.5 / tube_ratio(TubeStock(od_m=0.018, id_m=0.016),
                                                                          cases, s)})
    sized = size_aircraft(G1_EPP_HAND, {ROOT_THICKNESS_SCALE_KEY: 1.06, **at_rating})
    wing = dataclasses.replace(epp_kit.kit_wing_spar_inputs(sized, need), root_thickness_scale=1.06)
    with pytest.raises(SparTubeError) as refused:
        spar_tube.epp_wing_spar(wing, need)
    plain = str(refused.value).split("; with bonded inserts")[0]
    assert plain == ("no telescoping stock spar steps down through the foam to the tip (the 20x16 mm root: no stock "
                     "tube fits the wing at y = 0.246 m)")
    assert refused.value.joint_y_m == wing.joint_y_m and refused.value.cause == "bond_length"


# ------------------------------------------------------------------------ the critic loop over several passes ---
STEPS_SEEN = "root_thickness_scale"


def _install_design(monkeypatch: pytest.MonkeyPatch, cad_at, growth_at) -> None:
    """Fake tool nodes: sizing is the saved g1 at the run's root scale with `growth_at(scale)`; the CAD is the saved
    g1's with `cad_at(scale)`'s capacity fields. Only the capacity gate is evaluated; the report is skipped."""
    from tests.test_flight_control import load_design

    req, sizing, bom, aero, cad = load_design("g1")

    def run_sizing(state, ctx):
        scale = (state.get("sizing_overrides") or {}).get(ROOT_THICKNESS_SCALE_KEY, 1.0)
        aspect = (state.get("sizing_overrides") or {}).get("aspect_ratio", sizing.aspect_ratio)
        sized = sizing.model_copy(update={"root_thickness_scale": scale, "aspect_ratio": aspect,
                                          "overwrap_pod_growth": growth_at(scale), "mtow_kg": 4.0 + scale})
        return {"sizing_results": sized, "stage_error": None, "cad_artifacts": None, "aero_stability": None}

    def build_aero_cad(state, ctx):
        scale = state["sizing_results"].root_thickness_scale
        return {"aero_stability": aero, "cad_artifacts": cad.model_copy(update=cad_at(scale))}

    real = critic.evaluate_gates
    monkeypatch.setattr(nodes, "run_sizing", run_sizing)
    monkeypatch.setattr(nodes, "match_cots", lambda state, ctx: {"selected_bom": bom})
    monkeypatch.setattr(nodes, "build_aero_cad", build_aero_cad)
    monkeypatch.setattr(nodes, "compile_report", lambda state, ctx: {})
    monkeypatch.setattr(critic, "evaluate_gates",
                        lambda *a, **k: [g for g in real(*a, **k) if g.name == critic.CAPACITY_GATE])


def _run(tmp_path, monkeypatch, cad_at, growth_at):
    from src.agent.graph import run_agent
    from tests.agent_fakes import ScriptedLLM, agent_context
    from tests.test_flight_control import load_design

    _install_design(monkeypatch, cad_at, growth_at)
    return run_agent(agent_context(tmp_path, tmp_path / "unused.db", ScriptedLLM()), requirements=load_design("g1")[0])


def _levers(state) -> list[tuple[str, str]]:
    return [(e["wing_capacity"]["verdict"], e["wing_capacity"]["lever"]) for e in state["critic_log"]
            if "wing_capacity" in e]


def test_the_loop_takes_no_root_step_the_pod_search_forecasts_will_not_shrink_the_growth(tmp_path, monkeypatch):
    """g1_hand (ruling on 6g concern 1): the overwrap growth (47 mm at n 6.3, 16.7 mm at the default loads) does not
    move with the root, and the kit pod search at the next scale says so before any step: the gate passes as a
    warning at iteration 0 and the run converges with no extra pass."""
    forecasts = []

    def forecast(sizing, bom, settings, scale):
        forecasts.append(scale)
        return (0.047, 0.047)

    monkeypatch.setattr(nodes, "forecast_overwrap_growth", forecast)
    state = _run(tmp_path, monkeypatch, lambda s: {}, lambda s: _growth(47.0))
    assert len(state["critic_log"]) == 1 and state["converged"]
    assert forecasts == [pytest.approx(1.03)]
    assert ROOT_THICKNESS_SCALE_KEY not in state["sizing_overrides"]
    gate = state["gate_results"][0]
    assert (gate["status"], gate["warned"]) == ("pass", True)
    assert state["critic_log"][0]["wing_capacity"]["forecast_m"] == [0.047, 0.047]


def test_the_loop_steps_the_root_when_the_pod_search_forecasts_the_growth_shrinking(tmp_path, monkeypatch):
    """A growth the root shrinks (18.3 mm, then 9 mm, then none): each forecast shows it shrinking, so the root steps
    and each step is kept."""
    def growth_mm(scale: float) -> float:
        return 18.3 if scale < 1.02 else (9.0 if scale < 1.05 else 0.0)

    monkeypatch.setattr(nodes, "forecast_overwrap_growth", lambda sizing, bom, settings, scale: (
        growth_mm(sizing.root_thickness_scale) * 1e-3, growth_mm(scale) * 1e-3))
    state = _run(tmp_path, monkeypatch, lambda s: {}, lambda s: _growth(growth_mm(s)) if growth_mm(s) else None)
    assert state["converged"] and state["sizing_overrides"][ROOT_THICKNESS_SCALE_KEY] == pytest.approx(1.06)
    assert _levers(state) == [("", "root"), ("kept", "root"), ("kept", "")]


def test_a_forecast_that_the_growth_stays_moves_the_lever_on_at_once() -> None:
    reading = _reading(1.0, growth_m=0.0167)
    stays = plan_capacity(reading, [], growth_forecast=(0.0167, 0.0167))
    assert stays.lever == "" and not stays.blocks
    shrinks = plan_capacity(reading, [], growth_forecast=(0.0167, 0.004))
    assert shrinks.lever == "root" and shrinks.blocks
    refused = plan_capacity(_reading(1.0, refused=True, cause="socket", growth_m=0.0167), [],
                            growth_forecast=(0.0167, 0.0167))
    assert refused.lever == "root"  # a refusal keeps the try-and-compare


def test_the_loop_steps_the_root_until_the_refusal_clears(tmp_path, monkeypatch):
    """g1's path at n 6.3: refused (socket) at 1.00 and 1.03, builds at 1.06; the kept step's cost is logged."""
    refused = {"kit_warning": "No laser kit: no socket", "wing_capacity_cause": "socket"}
    state = _run(tmp_path, monkeypatch, lambda s: refused if s < 1.06 else {}, lambda s: None)
    assert _levers(state) == [("", "root"), ("kept", "root"), ("kept", "")]
    assert state["converged"] and state["sizing_overrides"][ROOT_THICKNESS_SCALE_KEY] == pytest.approx(1.06)
    assert state["critic_log"][-1]["wing_capacity"]["cost"].startswith("basis changed (kit now builds)")
    assert "MTOW 5.000 → 5.030 kg" in state["critic_log"][-2]["wing_capacity"]["cost"]  # both refused: same basis
    assert "was kept" in state["critic_log"][-1]["summary"]


def test_the_loop_undoes_a_step_that_raises_the_multiplier_and_lowers_the_aspect_ratio(tmp_path, monkeypatch):
    def cad_at(scale):
        return {"kit_warning": "No laser kit: weak", "wing_capacity_cause": "strength",
                "wing_capacity_multiplier": 1.20 if scale < 1.01 else 1.25}

    state = _run(tmp_path, monkeypatch, cad_at, lambda s: None)
    first, second = state["critic_log"][:2]
    assert (first["wing_capacity"]["lever"], second["wing_capacity"]["lever"]) == ("root", "undo_root+aspect_ratio")
    assert {c["knob"]: c["direction"] for c in second["applied"]} == {ROOT_THICKNESS_SCALE_KEY: "decrease",
                                                                      "aspect_ratio": "decrease"}
    assert not state["converged"]


def test_a_design_with_neither_growth_nor_refusal_logs_nothing(tmp_path, monkeypatch):
    state = _run(tmp_path, monkeypatch, lambda s: {}, lambda s: None)
    assert state["converged"] and _levers(state) == []
    assert state["critic_log"][0]["gates"][0]["status"] == "not gated"


def test_a_sizing_failure_records_the_spar_refusal_and_the_pod_from_its_joint() -> None:
    from src.tools.fabrication.tubes import joint_y_m
    from src.tools.sizing.epp_mass import POD_WIDEST_RADIUS_FRACTION
    from src.tools.sizing.layouts import WING_Z_FRACTION

    spar = SparTubeError("no spar", cause="insertion", shortfall=84 / 61, joint_y_m=0.061)
    try:
        raise NeitherPowertrainError("neither closes") from spar
    except NeitherPowertrainError as exc:
        failure = nodes.stage_failure("sizing", exc)
    assert failure["failure_kind"] == "wing_capacity"
    record = failure["wing_capacity"]
    assert (record["cause"], record["shortfall"], record["multiplier"]) == ("insertion", 84 / 61, None)
    pod = 0.2
    assert record["pod_m"] == pytest.approx(0.061 / joint_y_m(POD_WIDEST_RADIUS_FRACTION * pod, WING_Z_FRACTION * pod)
                                            * pod)
    assert "wing_capacity" not in nodes.stage_failure("sizing", NeitherPowertrainError("x"))


def test_an_insertion_refusal_survives_the_roots_roll_up_with_its_cause() -> None:
    """The R14 insertion refusal (cause "insertion", a wider pod relieves it) leads `all_refused` like any plain
    refusal; rebuilt with the longer text, it keeps its needed vs available insertion."""
    from src.tools.fabrication.tubes import InsertionRefusal

    short = InsertionRefusal("spar insertion 61 mm is shorter than the 84 mm needed", needed_m=0.084,
                             available_m=0.061)
    combined = all_refused([(TubeStock(od_m=0.028, id_m=0.026), short),
                            (TubeStock(od_m=0.024, id_m=0.022), KitUnavailable("no stock tube fits"))])
    assert isinstance(combined, InsertionRefusal) and str(combined).startswith(str(short))
    assert refusal_capacity(combined) == refusal_capacity(short)
    assert refusal_capacity(short).shortfall == pytest.approx(84 / 61)


@pytest.mark.parametrize("lead", [
    WingCapacityRefusal("socket", y_m=0.07, cause="socket", od_m=0.014),
    OverwrapGap("the overwrap does not fit", needed_m=0.106, available_m=0.092),
    KitUnavailable("no stock tube fits"),
], ids=["capacity", "overwrap_gap", "plain"])
def test_the_other_roots_causes_survive_pickle_and_copy(lead: KitUnavailable) -> None:
    """Ruling (6g concern 2): `root_causes` rides along when a refusal is pickled or copied (a cache or a worker)."""
    import copy
    import pickle

    from src.tools.fabrication.tubes import InsertionRefusal

    gap = OverwrapGap("gap", needed_m=0.106, available_m=0.092)
    short = InsertionRefusal("short", needed_m=0.084, available_m=0.061)
    combined = all_refused([(TubeStock(od_m=0.014, id_m=0.012), lead), (TubeStock(od_m=0.012, id_m=0.010), gap),
                            (TubeStock(od_m=0.016, id_m=0.014), short)])
    for clone in (pickle.loads(pickle.dumps(combined)), copy.copy(combined), copy.deepcopy(combined)):
        assert type(clone) is type(combined) and str(clone) == str(combined)
        assert clone.root_causes == combined.root_causes
        assert refusal_capacity(clone) == refusal_capacity(combined)


# ----------------------------------------------- ruling on concern 3: a plain socket refusal; the levers' end ---
def test_a_plain_socket_refusal_is_a_capacity_refusal_with_no_multiplier() -> None:
    """A root with no insert whose fuselage socket cannot carry the centreline moment (`tubes.pick_socket`): cause
    'socket', no multiplier; it still ranks as a plain refusal in `all_refused` (rank 0)."""
    from src.tools.fabrication.tubes import pick_socket, refusal_rank

    with pytest.raises(KitUnavailable) as refused:
        pick_socket(TubeStock(od_m=0.040, id_m=0.036), 595.0, DEFAULT_SETTINGS)
    assert refusal_capacity(refused.value) == CapacityRecord("socket")
    assert refusal_rank(refused.value) == 0
    assert nodes.failure_kind_of(_wrapped(SparTubeError("x", cause="socket"))) == "wing_capacity"


def test_when_the_levers_run_out_the_stage_gate_says_where_they_ended() -> None:
    """EPP at the x1.425 stand-in (task6g-logs/lever-walk-g1_epp_hand.log): the closure spirals to 7.4 kg. At the
    levers' end the gate stays refused and names the root, the pod and the aspect ratio, not "neither powertrain"."""
    spar = SparTubeError("at 7.4 kg no stock spar works", cause="socket", joint_y_m=0.07, mtow_kg=7.4)
    exc = _wrapped(spar, divergence=True)
    failure = nodes.stage_failure("sizing", exc)
    assert failure["failure_kind"] == "wing_capacity" and failure["wing_capacity"]["diverged"]
    overrides = {ROOT_THICKNESS_SCALE_KEY: 1.03, MIN_POD_DIAMETER_KEY: 0.163, "aspect_ratio": AR_MIN}
    state = {"stage_error": failure, "sizing_overrides": overrides, "critic_log": [],
             "requirements": saved_kit_design("g1")[0].model_copy(update={"wing_material": "epp"})}
    first_pod = {"wing_capacity": {"reading": {"root_scale": 1.0, "aspect_ratio": 12.0, "pod_m": 0.10},
                                   "verdict": "undone"}}  # the root lever was spent at x1.06 -> x1.03
    state["critic_log"] = [first_pod]
    plan = nodes._capacity_plan(state)
    assert plan.lever == "" and plan.blocks
    gate = nodes._with_capacity(state, [critic.pipeline_gate("sizing", str(exc), "wing_capacity")], plan)[0]
    assert not gate.passed and gate.failure_kind == "wing_capacity"
    assert gate.detail.startswith("mass spiral after root ×1.03, pod 163 mm, AR 4.00 (the spar is refused at 7.4 kg): ")


def _wrapped(spar: SparTubeError, divergence: bool = False) -> NeitherPowertrainError:
    from src.tools.sizing.errors import SizingDivergenceError

    try:
        try:
            raise SizingDivergenceError("does not close") from spar
        except SizingDivergenceError as inner:
            raise NeitherPowertrainError("neither closes") from (inner if divergence else spar)
    except NeitherPowertrainError as exc:
        return exc


def test_the_kit_pod_search_forecasts_g1_hands_growth_unchanged_by_a_root_step() -> None:
    """The real forecast (ruling on concern 1), saved g1_hand at the default loads: unchanged by a root step, so its
    run takes no root step and converges at pass 0. Was 16.7 mm now and at x1.03 (task6g-logs/probe-forecast-g1_hand.log);
    Task 6 (Task 17 re-pin): under the V_C gust the socket's overwrap grows, 59.7 mm now and at x1.03
    (task17-logs/d/g1-hand-forecast-probe.log). Master merge: on the old saved g1_hand record (g1_hand_custom since
    payload placement Task 11c) the forecast starts, like the search, from a pod that houses the payload: 31.0 mm now and
    at x1.03 (234.0 - 203.0 mm, merge-logs/undriven-probe.log)."""
    from src.tools.as_built.pod_growth import forecast_overwrap_growth

    _, sizing, bom = saved_kit_design("g1_hand_custom")
    now, then = forecast_overwrap_growth(sizing, bom, DEFAULT_SETTINGS, 1.03)
    assert now == pytest.approx(0.0310, abs=0.15e-3) and then == pytest.approx(now, abs=1e-6)
    assert not plan_capacity(CapacityReading(1.0, sizing.aspect_ratio, growth_m=now), [], (now, then)).blocks


# ---------------------------------------------- review I2: no aspect-ratio increase while the capacity fails ---
LD_INDUCED = critic.GateResult("lift_to_drag", False, "low", "low", "induced")


@pytest.mark.parametrize("capacity_gate", [
    critic.wing_capacity_gate(cad_artifacts(**STRENGTH)),
    critic.wing_capacity_gate(cad_artifacts(), _growth(16.8)),
], ids=["refused", "pod_growth"])
def test_the_root_step_and_the_ld_ar_increase_never_land_in_the_same_pass(g1, capacity_gate) -> None:
    """Ruling (6g review I2): while the wing capacity fails, the L/D gate's AR increase is dropped; the root steps
    alone (a higher AR raises the root moment the root step is trying to carry)."""
    refused = capacity_gate.detail.startswith("the wing spar")
    cad = cad_artifacts(**STRENGTH) if refused else cad_artifacts()
    sized = g1 if refused else g1.model_copy(update={"overwrap_pod_growth": _growth(16.8)})
    overrides, changes = critic.apply_adjustments({"aspect_ratio": 12.0}, "electric", [], [LD_INDUCED, capacity_gate],
                                                  cad, band=BAND, sm_knob=SM_KNOB, sizing=sized)
    assert [(c.knob, c.direction) for c in changes] == [(ROOT_THICKNESS_SCALE_KEY, "increase")]
    assert overrides["aspect_ratio"] == 12.0


@pytest.mark.parametrize("capacity_gate", [
    critic.wing_capacity_gate(cad_artifacts(**STRENGTH)),
    critic.pipeline_gate("sizing", "no stock spar works", "wing_capacity"),
], ids=["kit_refused", "sizing_refused"])
def test_the_llm_cannot_raise_the_aspect_ratio_while_the_wing_capacity_fails(g1, capacity_gate) -> None:
    """Review minor 6: the LLM path of I2 (`critic._refused`)."""
    llm = [Adjustment(knob="aspect_ratio", direction="increase", reason="cut induced drag")]
    sized = None if capacity_gate.name == "pipeline" else g1
    cad = None if capacity_gate.name == "pipeline" else cad_artifacts(**STRENGTH)
    overrides, changes = critic.apply_adjustments({"aspect_ratio": 12.0}, "electric", llm, [capacity_gate], cad,
                                                  band=BAND, sm_knob=SM_KNOB, sizing=sized)
    assert overrides["aspect_ratio"] == 12.0
    assert all(c.knob != "aspect_ratio" for c in changes)


# ---------------------------------------------------------------- review I5: one growth predicate for both ---
@pytest.mark.parametrize("mm", [0.3, 0.5])
def test_a_growth_within_the_pod_search_resolution_fails_nothing(g1, mm: float) -> None:
    """A growth in (0, 0.5] mm (the pod search's own resolution) is no growth to the gate or to the reading, so it never
    fails the gate with no lever to move."""
    gate = critic.wing_capacity_gate(cad_artifacts(), _growth(mm))
    assert gate.passed and not gate.gated
    reading = reading_from_cad(g1.model_copy(update={"overwrap_pod_growth": _growth(mm)}), cad_artifacts(), {})
    assert reading.clean and not reading.grew


# ------------------------------------------------------------------ review I4: the forecast's pod search anchor ---
@pytest.mark.parametrize("anchor", [0.1371, None])
def test_the_forecast_searches_from_the_closures_anchor(monkeypatch: pytest.MonkeyPatch, g1, anchor) -> None:
    """The forecast is the closure's own search: it starts at `sizing.kit_pod_anchor_m` (the closure's first-pass
    pod), and only without one at max(COTS-fit pod, sizing's pod), at both root scales."""
    from src.tools.aero_cad import components
    from src.tools.as_built import pod_growth
    from src.tools.fabrication import kit_pod

    seen: list[tuple[str, float, float]] = []
    monkeypatch.setattr(kit_pod, "kit_fuselage_diameter_m", lambda sizing, bom, settings, anchor_m=None: (
        seen.append(("built", sizing.root_thickness_scale, anchor_m)) or 0.170))
    monkeypatch.setattr(kit_pod, "overwrap_free_pod_m", lambda sizing, bom, settings, built_m, anchor_m=None: (
        seen.append(("free", sizing.root_thickness_scale, anchor_m)) or 0.160))
    monkeypatch.setattr(components, "required_fuselage_diameter_m", lambda sizing, bom: 0.090)
    sizing = g1.model_copy(update={"kit_pod_anchor_m": anchor, "fuselage_diameter_m": 0.120})
    assert pod_growth.forecast_overwrap_growth(sizing, None, DEFAULT_SETTINGS, 1.03) == pytest.approx((0.010, 0.010))
    want = 0.120 if anchor is None else anchor
    assert seen == [("built", 1.0, want), ("free", 1.0, want), ("built", 1.03, want), ("free", 1.03, want)]


# ------------------------------------------------------------------------------------- review minors 1 to 4 ---
def test_no_forecast_runs_once_the_root_lever_is_spent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Minor 1: the ~70 s kit pod search forecast decides only a root step; once a step was undone it is skipped."""
    from tests.test_flight_control import load_design

    req, sizing, bom, _, cad = load_design("g1")
    grown = sizing.model_copy(update={"overwrap_pod_growth": _growth(16.8)})
    monkeypatch.setattr(nodes, "forecast_overwrap_growth", lambda *a: pytest.fail("the forecast ran"))
    spent = {"wing_capacity": {"reading": {"root_scale": 1.03, "aspect_ratio": 12.0}, "verdict": "undone",
                               "lever": "undo_root"}}
    state = {"requirements": req, "sizing_results": grown, "selected_bom": bom, "cad_artifacts": cad,
             "critic_log": [spent], "sizing_overrides": {}}
    plan = nodes._capacity_plan(state)
    assert plan is not None and plan.lever == "" and plan.forecast_m is None


@pytest.mark.parametrize("stage, kind", [("sizing", "mass_spiral"), ("aero_cad", "other")])
def test_a_root_step_followed_by_another_stage_failure_is_undone(stage: str, kind: str) -> None:
    """Minor 2: the step is judged, not lost: the design no longer sizes or packs for another reason, so the step is
    undone (logged as undone) and the next pass runs the levers from there."""
    previous = {"wing_capacity": {"reading": {"root_scale": 1.0, "aspect_ratio": 12.0, "refused": True,
                                              "cause": "socket"}, "verdict": "", "lever": "root"}}
    state = {"stage_error": {"stage": stage, "message": "failed", "failure_kind": kind}, "critic_log": [previous],
             "sizing_overrides": {ROOT_THICKNESS_SCALE_KEY: 1.03}}
    plan = nodes._capacity_plan(state)
    assert plan is not None and (plan.verdict, plan.lever) == ("undone", "undo_root")
    assert f"the {stage} stage failed ({kind}) at root ×1.03" in plan.cost
    gate = critic.pipeline_gate(stage, "failed", kind)
    overrides, changes = critic.apply_adjustments(state["sizing_overrides"], "electric", [], [gate], None, stage,
                                                  band=None, sm_knob=SM_KNOB, capacity=plan)
    assert (ROOT_THICKNESS_SCALE_KEY, "decrease") in [(c.knob, c.direction) for c in changes]
    assert overrides[ROOT_THICKNESS_SCALE_KEY] == pytest.approx(1.0)
    assert critic.unfixable([gate], None, stage, band=None, sm_knob=SM_KNOB, capacity=plan) == []
    assert nodes._capacity_plan({**state, "critic_log": []}) is None  # no step to judge: unchanged


@pytest.mark.parametrize("stage, kind", [("sizing", "mass_spiral"), ("aero_cad", "other")])
def test_a_stage_failure_undo_names_the_stage_failure_in_the_summary(stage: str, kind: str) -> None:
    """6g re-review Minor (carried to Task 6): the summary gives the undo's real reason. A stage that failed after
    the root step is not a step that "did not reduce the pod growth or the shortfall"."""
    previous = {"wing_capacity": {"reading": {"root_scale": 1.0, "aspect_ratio": 12.0, "refused": True,
                                              "cause": "socket"}, "verdict": "", "lever": "root"}}
    state = {"stage_error": {"stage": stage, "message": "failed", "failure_kind": kind}, "critic_log": [previous],
             "sizing_overrides": {ROOT_THICKNESS_SCALE_KEY: 1.03}}
    summary = nodes._capacity_plan(state).summary()
    assert f"the root step to ×1.03 was undone: the {stage} stage then failed ({kind})" in summary
    assert "did not reduce" not in summary


def test_a_compared_undo_still_says_the_step_did_not_reduce_the_shortfall() -> None:
    before = CapacityReading(root_scale=1.0, aspect_ratio=12.0, refused=True, cause="strength", multiplier=1.10)
    after = CapacityReading(root_scale=1.03, aspect_ratio=12.0, refused=True, cause="strength", multiplier=1.12)
    plan = plan_capacity(after, [{"wing_capacity": plan_capacity(before, []).record()}])
    assert plan.verdict == "undone"
    assert "was undone: it did not reduce the pod growth or the shortfall" in plan.summary()


def _capacity_view(record: dict, gates: tuple = ()) -> AgentRunView:
    return AgentRunView("not_converged", gates=gates, critic_log=({"wing_capacity": record},))


def test_the_pipeline_sentence_names_the_cause_and_where_the_levers_ended() -> None:
    """Minor 3: a stage refused on the wing spar reads its cause and the levers' end (from the critic log)."""
    reading = {"root_scale": 1.03, "aspect_ratio": 9.07, "refused": True, "cause": "socket", "pod_m": 0.163,
               "pod_width_m": 0.171, "refused_at_kg": 7.7, "diverged": True}
    gate = critic.gates_as_dicts([critic.pipeline_gate("sizing", "x", "wing_capacity")])[0]
    ended = gate_sentence(gate, _capacity_view({"reading": reading, "lever": ""}))
    assert ended == ("The wing spar cannot carry the gust at the root even with bonded inserts: no fuselage socket "
                     "carries the centreline moment; mass spiral after root ×1.03, pod 171 mm, AR 9.07 (the spar is "
                     "refused at 7.7 kg).")
    running = gate_sentence(gate, _capacity_view({"reading": reading, "lever": "aspect_ratio"}))
    assert running == ("The wing spar cannot carry the gust at the root even with bonded inserts: no fuselage socket "
                       "carries the centreline moment.")
    assert gate_sentence(gate, AgentRunView("not_converged")) == (
        "The wing spar cannot carry the gust at the root even with bonded inserts.")


def test_the_growth_sentence_says_would_not_when_the_root_was_never_tried(g1) -> None:
    """Minor 4: the forecast kept the root where it was, so "would not"; a step taken and undone, "did not"."""
    grown = g1.model_copy(update={"overwrap_pod_growth": _growth(16.7)})
    gate = critic.gates_as_dicts([critic.wing_capacity_gate(cad_artifacts(), _growth(16.7), growth_blocks=False)])[0]
    forecast = {"reading": {"root_scale": 1.0, "aspect_ratio": 12.0, "growth_m": 0.0167}, "lever": "",
                "forecast_m": [0.0167, 0.0167]}
    never = replace_view(_capacity_view(forecast), grown)
    assert gate_sentence(gate, never) == "The pod grew 16.7 mm for the centreline overwrap; a thicker wing root would " \
                                         "not reduce it."
    tried = AgentRunView("converged", sizing=grown, critic_log=({"wing_capacity": {"lever": "root"}},
                                                                 {"wing_capacity": {"lever": "undo_root"}}))
    assert gate_sentence(gate, tried).endswith("a thicker wing root did not reduce it.")


def replace_view(view: AgentRunView, sizing) -> AgentRunView:
    import dataclasses

    return dataclasses.replace(view, sizing=sizing)


# ------------------------------------------------------------ Task 6 fix round 1, ruling B1: the overwrap gap ---
GAP = 0.163 - 0.120  # g1_hand under the gust: the 163 mm overwrap against 120 mm between the plates


def test_an_overwrap_gap_refusal_is_measured_by_its_gap() -> None:
    gap = OverwrapGap("the centreline overwrap (163 mm long) does not fit", needed_m=0.163, available_m=0.120)
    assert gap.shortfall == pytest.approx(GAP)
    assert all_refused([(TubeStock(od_m=0.024, id_m=0.020), gap),
                        (TubeStock(od_m=0.028, id_m=0.024), KitUnavailable("x"))]).shortfall == pytest.approx(GAP)


def test_a_root_step_is_kept_only_if_the_gap_shrinks() -> None:
    before = _reading(1.0, refused=True, cause="overwrap_gap", shortfall=GAP)
    same = plan_capacity(_reading(1.03, refused=True, cause="overwrap_gap", shortfall=GAP), [_entry(before, "root")])
    assert same.verdict == "undone"
    less = plan_capacity(_reading(1.03, refused=True, cause="overwrap_gap", shortfall=GAP - 0.010),
                         [_entry(before, "root")])
    assert less.verdict == "kept"


def test_a_gap_the_forecast_says_a_root_step_leaves_skips_the_root() -> None:
    """g1_hand no longer pays for root steps that do nothing: the forecast decides before the step."""
    reading = _reading(1.0, refused=True, cause="overwrap_gap", shortfall=GAP)
    assert plan_capacity(reading, [], growth_forecast=(GAP, GAP)).lever == "aspect_ratio"
    assert plan_capacity(reading, [], growth_forecast=(GAP, GAP - 0.010)).lever == "root"


def test_the_node_forecasts_the_gap_of_a_refused_overwrap(monkeypatch) -> None:
    from tests.test_flight_control import load_design

    req, sizing, bom, _, cad = load_design("g1")
    refused = cad.model_copy(update={"wing_capacity_cause": "overwrap_gap", "wing_capacity_shortfall": GAP})
    asked = []

    def forecast(sizing, bom, settings, scale):
        asked.append(scale)
        return (GAP, GAP)

    monkeypatch.setattr(nodes, "forecast_overwrap_gap", forecast)
    state = {"requirements": req, "sizing_results": sizing, "selected_bom": bom, "cad_artifacts": refused,
             "critic_log": [], "sizing_overrides": {}}
    plan = nodes._capacity_plan(state)
    assert asked == [pytest.approx(1.03)]
    assert plan.lever == "aspect_ratio" and plan.forecast_m == (GAP, GAP)
    assert "forecasts the overwrap gap 43.0 → 43.0 mm at the next root step, so the root stays" in plan.summary()


def test_an_aspect_ratio_step_re_opens_the_root_lever() -> None:
    """Ruling (Task 6 fix round 1, g1_hand): after every AR step the root lever re-opens, still gated by the forecast
    at the new AR; an undone root step spends the root only until the next AR step."""
    from src.agent.wing_levers import root_spent

    undone = {"wing_capacity": {"reading": {"root_scale": 1.03, "aspect_ratio": 12.0}, "verdict": "undone",
                                "lever": "undo_root+aspect_ratio"}}
    assert not root_spent([undone])  # the AR step in the same pass re-opens it
    spent = {"wing_capacity": {"reading": {"root_scale": 1.03, "aspect_ratio": 10.43}, "verdict": "undone",
                               "lever": "undo_root"}}
    assert root_spent([undone, spent])
    ar = {"wing_capacity": {"reading": {"root_scale": 1.0, "aspect_ratio": 10.43}, "verdict": "",
                            "lever": "aspect_ratio"}}
    assert not root_spent([undone, spent, ar])
    reading = CapacityReading(1.0, 9.07, refused=True, cause="overwrap_gap", shortfall=GAP)
    assert plan_capacity(reading, [undone, spent, ar], growth_forecast=(GAP, GAP - 0.010)).lever == "root"
