"""The cd0 drag-area correction override: inert by default, booked as area / S_wing, validated, never an LLM knob."""

import dataclasses
import typing

import pytest

from src.agent import critic
from src.agent.agent_schemas import Adjustment, Knob
from src.agent.drag_correction import DragCorrection, measure_drag_correction
from src.schemas.changes import KnobChanges
from src.schemas.knobs import CD0_CORRECTION_KEY, cd0_buildup
from src.schemas.state import AeroStabilityOutput, SizingOutput
from src.tools.sizing import mission_solver
from src.tools.sizing.mission_solver import size_aircraft
from tests.agent_fakes import TAILED_BAND, TAILED_KNOB
from tests.reference_designs import G1_ELECTRIC_FW
from tests.test_flight_control import load_design

CORRECTION_M2: float = 0.01


def test_default_correction_leaves_sizing_identical() -> None:
    base = size_aircraft(G1_ELECTRIC_FW, {})
    zero = size_aircraft(G1_ELECTRIC_FW, {CD0_CORRECTION_KEY: 0.0})
    assert base.model_dump() == zero.model_dump()


def test_aero_state_adds_correction_over_wing_area_at_fixed_mtow(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[float, mission_solver._Design]] = []
    real = mission_solver._aero_state

    def spy(mtow: float, design: mission_solver._Design):  # records the last design sizing evaluated
        seen.append((mtow, design))
        return real(mtow, design)

    monkeypatch.setattr(mission_solver, "_aero_state", spy)
    size_aircraft(G1_ELECTRIC_FW, {})
    mtow, design = seen[-1]
    without = real(mtow, design)[0]
    booked = dataclasses.replace(design, params={**design.params, CD0_CORRECTION_KEY: CORRECTION_M2})
    with_correction = real(mtow, booked)[0]
    assert with_correction.geom.wing_area_m2 == pytest.approx(without.geom.wing_area_m2)
    assert with_correction.cd0 - without.cd0 == pytest.approx(CORRECTION_M2 / without.geom.wing_area_m2)


def test_correction_raises_mtow() -> None:
    base = size_aircraft(G1_ELECTRIC_FW, {})
    corrected = size_aircraft(G1_ELECTRIC_FW, {CD0_CORRECTION_KEY: CORRECTION_M2})
    assert corrected.mtow_kg > base.mtow_kg
    assert corrected.cd0 > base.cd0


def test_correction_override_is_validated() -> None:
    with pytest.raises(ValueError):
        size_aircraft(G1_ELECTRIC_FW, {CD0_CORRECTION_KEY: 9.0})


def test_correction_is_not_an_llm_knob() -> None:
    assert CD0_CORRECTION_KEY not in typing.get_args(Knob)
    assert CD0_CORRECTION_KEY not in KnobChanges.model_fields


@pytest.mark.parametrize("value", [0.0, 5.0])
def test_correction_bounds_accept_edges(value: float) -> None:
    mission_solver._validate_overrides({CD0_CORRECTION_KEY: value})


@pytest.mark.parametrize("value", [-0.01, 5.01])
def test_correction_bounds_reject_outside(value: float) -> None:
    with pytest.raises(ValueError):
        mission_solver._validate_overrides({CD0_CORRECTION_KEY: value})


# --- the measured rule: VSPAERO's parasite-drag gap booked as a drag-area correction ---------------------------

WING_AREA_M2: float = 0.6
BUILDUP_CD0: float = 0.0165


def _scenario(aero_cd0: float, correction: float = 0.0, buildup: float = BUILDUP_CD0,
              wing_area: float = WING_AREA_M2) -> tuple[SizingOutput, AeroStabilityOutput, dict[str, float]]:
    """A synthetic design: sizing's CD0 is its build-up plus the booked correction over S; VSPAERO's is `aero_cd0`."""
    _, sizing, _, aero, _ = load_design("g2")
    sized = sizing.model_copy(update={"wing_area_m2": wing_area, "cd0": buildup + correction / wing_area})
    return sized, aero.model_copy(update={"cd0": aero_cd0}), ({CD0_CORRECTION_KEY: correction} if correction else {})


def _ld_gate_for(sizing: SizingOutput, aero: AeroStabilityOutput, correction: float = 0.0) -> critic.GateResult:
    """The real L/D gate for a synthetic design (it may pass; callers that need a failure assert it)."""
    return critic._ld_gate(sizing, aero, correction)


def _measure(aero_cd0: float, correction: float = 0.0) -> tuple[DragCorrection | None, SizingOutput]:
    sizing, aero, overrides = _scenario(aero_cd0, correction)
    return measure_drag_correction(_ld_gate_for(sizing, aero, correction), sizing, aero, overrides), sizing


def test_sets_the_measured_gap_as_a_drag_area() -> None:
    gap = 0.0266 - BUILDUP_CD0
    sizing, aero, overrides = _scenario(0.0266)
    gate = _ld_gate_for(sizing, aero)
    measured = measure_drag_correction(gate, sizing, aero, overrides)
    assert (gate.passed, gate.driver) == (False, "parasite")
    assert measured is not None and not measured.refused
    assert (measured.old_area_m2, measured.new_area_m2) == (0.0, pytest.approx(gap * WING_AREA_M2))
    assert measured.reason == "VSPAERO CD0 0.0266 vs sizing 0.0165"
    _, changes = critic.apply_adjustments({}, "electric", [], [gate], None, band=None, sm_knob=TAILED_KNOB,
                                          measured=measured)
    assert [(c.knob, c.direction, c.source) for c in changes] == [(CD0_CORRECTION_KEY, "increase", "measured")]
    assert changes[0].new == pytest.approx(gap * WING_AREA_M2)


def test_step_is_capped_by_the_trust_region() -> None:
    # An increase is at most one build-up (the refusal stops VSPAERO above two), so only a take-back of a correction
    # larger than the build-up meets the cap: 1.5 build-ups x S booked, VSPAERO at half the build-up.
    booked = 1.5 * BUILDUP_CD0 * WING_AREA_M2
    sizing, aero, overrides = _scenario(0.5 * BUILDUP_CD0, correction=booked)
    gate = _ld_gate_for(sizing, aero, booked)
    assert (gate.passed, gate.side) == (False, "high")
    measured = measure_drag_correction(gate, sizing, aero, overrides)
    assert measured is not None and not measured.refused and measured.moves
    assert measured.new_area_m2 - measured.old_area_m2 == pytest.approx(-cd0_buildup(sizing, overrides) * WING_AREA_M2)


def test_overshoot_is_taken_back_and_floored_at_zero() -> None:
    sizing, aero, overrides = _scenario(0.0200, correction=0.0060)  # sizing carries +0.01 CD0; VSPAERO is 0.0065 under
    high = critic.GateResult("lift_to_drag", False, "", "high")
    back = measure_drag_correction(high, sizing, aero, overrides)
    assert back is not None and back.new_area_m2 == pytest.approx(0.0060 + (0.0200 - sizing.cd0) * WING_AREA_M2)
    assert 0.0 < back.new_area_m2 < 0.0060
    far = aero.model_copy(update={"cd0": 0.001})  # a gap bigger than the correction: stop at zero, not below
    floored = measure_drag_correction(high, sizing, far, overrides)
    assert floored is not None and floored.new_area_m2 == 0.0
    _, changes = critic.apply_adjustments(overrides, "electric", [], [high], None, band=None, sm_knob=TAILED_KNOB,
                                          measured=floored)
    assert [(c.knob, c.direction, c.new) for c in changes] == [(CD0_CORRECTION_KEY, "decrease", 0.0)]


@pytest.mark.parametrize("ratio", [2.5, 3.2])  # VSPAERO CD0 in build-ups: clearly above the 2x limit
def test_refuses_when_vspaero_cd0_is_above_twice_the_buildup(ratio: float) -> None:
    measured, _ = _measure(BUILDUP_CD0 * ratio)
    assert measured is not None and measured.refused
    assert measured.new_area_m2 == measured.old_area_m2 == 0.0
    assert f"VSPAERO's zero-lift drag is {ratio:.1f}× sizing's" in measured.reason
    assert "check the geometry" in measured.reason


def test_does_not_refuse_below_twice_the_buildup() -> None:
    measured, _ = _measure(BUILDUP_CD0 * 1.5)  # clearly under the 2x limit
    assert measured is not None and not measured.refused and measured.moves


def test_no_aero_means_no_correction() -> None:
    sizing, _, overrides = _scenario(0.0266)
    parasite = critic.GateResult("lift_to_drag", False, "", "low", "parasite")
    assert measure_drag_correction(parasite, sizing, None, overrides) is None


def test_induced_gap_without_correction_is_left_to_aspect_ratio() -> None:
    _, sizing, _, aero, cad = load_design("g2")
    gate = critic._ld_gate(sizing, aero.model_copy(update={"induced_drag_factor": 2.0 * aero.induced_drag_factor}))
    assert gate.driver == "induced"
    assert measure_drag_correction(gate, sizing, aero, {}) is None
    _, changes = critic.apply_adjustments({}, "electric", [], [gate], cad, band=TAILED_BAND, sm_knob=TAILED_KNOB)
    assert [(c.knob, c.source) for c in changes] == [("aspect_ratio", "rule")]


def test_measured_move_is_applied_first_and_other_gates_still_move() -> None:
    sizing, aero, overrides = _scenario(0.0266)
    gates = [critic.GateResult("reserve", False, ""), _ld_gate_for(sizing, aero)]
    measured = measure_drag_correction(gates[1], sizing, aero, overrides)
    updated, changes = critic.apply_adjustments(overrides, "electric", [], gates, None, band=None,
                                                sm_knob=TAILED_KNOB, measured=measured)
    assert [(c.knob, c.source) for c in changes] == [(CD0_CORRECTION_KEY, "measured"), ("reserve_fraction", "rule")]
    assert updated[CD0_CORRECTION_KEY] == pytest.approx(measured.new_area_m2) and "reserve_fraction" in updated


def test_refused_correction_leaves_lift_to_drag_unfixable() -> None:
    measured, sizing = _measure(BUILDUP_CD0 * 3.2)
    gate = critic.GateResult("lift_to_drag", False, "", "low", "parasite")
    _, changes = critic.apply_adjustments({}, "electric", [], [gate], None, band=None, sm_knob=TAILED_KNOB,
                                          measured=measured)
    assert changes == []
    assert critic.unfixable([gate], None, None, band=None, sm_knob=TAILED_KNOB, measured=measured) == ["lift_to_drag"]
    ok, _ = _measure(0.0266)
    assert critic.unfixable([gate], None, None, band=None, sm_knob=TAILED_KNOB, measured=ok) == []


def test_gate_detail_names_a_nonzero_correction() -> None:
    sizing, aero, _ = _scenario(0.0266, correction=0.006)
    detail = critic._ld_gate(sizing, aero, 0.006).detail
    expected = f"sizing includes a VSPAERO drag correction of +0.006 m\u00b2 drag area, +{0.006 / WING_AREA_M2:.4f} CD0"
    assert expected in detail
    assert "drag correction" not in _ld_gate_for(*_scenario(0.0266)[:2]).detail


def test_synthetic_gap_sequence_converges_within_the_cap() -> None:
    for aero_cd0 in (0.0266, BUILDUP_CD0 * 1.9):  # one step each (an increase never meets the trust region)
        correction = 0.0
        for _ in range(8):
            sizing, aero, overrides = _scenario(aero_cd0, correction)
            if abs(aero_cd0 - sizing.cd0) <= 1e-6:
                break
            measured = measure_drag_correction(_ld_gate_for(sizing, aero, correction), sizing, aero, overrides)
            if measured is None:
                break
            assert not measured.refused
            correction = measured.new_area_m2
        sizing, aero, _ = _scenario(aero_cd0, correction)
        assert abs(aero_cd0 - sizing.cd0) < 1e-6


def test_a_converged_correction_is_not_a_fix() -> None:
    sizing, aero, overrides = _scenario(BUILDUP_CD0 + 0.006 / WING_AREA_M2, correction=0.006)  # aero.cd0 == sizing.cd0
    high = critic.GateResult("lift_to_drag", False, "", "high")
    measured = measure_drag_correction(high, sizing, aero, overrides)
    assert measured is None or not measured.moves
    updated, changes = critic.apply_adjustments(overrides, "electric", [], [high], None, band=None,
                                                sm_knob=TAILED_KNOB, measured=measured)
    assert changes == [] and updated == overrides
    assert critic.unfixable([high], None, None, band=None, sm_knob=TAILED_KNOB, measured=measured) == ["lift_to_drag"]


def _assert_no_measured_fix(gate: critic.GateResult, aero_cd0: float, correction: float) -> None:
    """`gate` fails, yet the rule books no measured change and the L/D gate stays unfixable."""
    sizing, aero, overrides = _scenario(aero_cd0, correction=correction)
    measured = measure_drag_correction(gate, sizing, aero, overrides)
    assert measured is None or not measured.moves
    updated, changes = critic.apply_adjustments(overrides, "electric", [], [gate], None, band=None,
                                                sm_knob=TAILED_KNOB, measured=measured)
    assert [c for c in changes if c.source == "measured"] == [] and updated == overrides
    assert critic.unfixable([gate], None, None, band=None, sm_knob=TAILED_KNOB, measured=measured) == ["lift_to_drag"]


def test_a_high_failure_with_vspaero_cd0_above_sizings_is_not_a_measured_fix() -> None:
    # sizing 0.0165 + 0.006 / 0.6 = 0.0265 against VSPAERO 0.0266: the CD0 gap points up while L/D fails high
    _assert_no_measured_fix(critic.GateResult("lift_to_drag", False, "", "high"), 0.0266, 0.006)


def test_a_take_back_below_the_move_tolerance_is_not_a_fix() -> None:
    # VSPAERO 0.0001 under sizing's 0.0265: a 6e-5 m^2 take-back, under 1 % of build-up x S (9.9e-5 m^2)
    _assert_no_measured_fix(critic.GateResult("lift_to_drag", False, "", "high"), 0.0264, 0.006)


@pytest.mark.parametrize("driver", ["induced", ""])
def test_a_low_failure_that_is_not_parasite_makes_no_measured_move(driver: str) -> None:
    gate = critic.GateResult("lift_to_drag", False, "", "low", driver)  # type: ignore[arg-type]
    sizing, aero, overrides = _scenario(0.0300, correction=0.006)  # a booked correction, VSPAERO above sizing
    assert measure_drag_correction(gate, sizing, aero, overrides) is None


def test_gap_sequence_converges_when_vspaero_cd0_moves_with_the_wing() -> None:
    """VSPAERO's CD0 is a fixed drag area over the wing it measures; the wing grows as the correction is booked."""
    def wing_area(correction: float) -> float:
        return WING_AREA_M2 * (1.0 + 20.0 * correction)

    def aero_cd0(area: float) -> float:
        return 0.0200 + 0.003 / area

    correction, first_gap, gap = 0.0, None, 0.0
    for _ in range(8):
        area = wing_area(correction)
        sizing, aero, overrides = _scenario(aero_cd0(area), correction, wing_area=area)
        gap = abs(aero.cd0 - sizing.cd0)
        first_gap = gap if first_gap is None else first_gap
        if gap <= 1e-6:
            break
        gate = _ld_gate_for(sizing, aero, correction)
        measured = measure_drag_correction(gate, sizing, aero, overrides)
        if measured is None:  # the rule stops once the L/D gate passes
            assert gate.passed
            break
        assert not measured.refused
        correction = measured.new_area_m2
    assert gap < 0.01 * first_gap or gate.passed


CD0_LABEL: str = "Zero-lift drag CD0"


def _sizing_with_cd0_and_area(wing_area_m2: float = 0.6, total_cd0: float = 0.04) -> SizingOutput:
    """G1's sizing with `cd0` and `wing_area_m2` overridden (the rest is unchanged)."""
    return size_aircraft(G1_ELECTRIC_FW, {}).model_copy(update={"wing_area_m2": wing_area_m2, "cd0": total_cd0})


def test_sizing_summary_without_a_correction_has_no_cd0_row() -> None:
    from src.ui import presenters
    sizing = _sizing_with_cd0_and_area()
    assert presenters.sizing_summary(sizing) == presenters.sizing_summary(sizing, 0.0)
    assert CD0_LABEL not in dict(presenters.sizing_summary(sizing))


def test_sizing_summary_shows_build_up_plus_correction() -> None:
    from src.ui import presenters
    row = dict(presenters.sizing_summary(_sizing_with_cd0_and_area(), 0.006))[CD0_LABEL]
    assert row == "build-up 0.0300 + VSPAERO correction 0.0100 = 0.0400"


def test_report_sizing_table_shows_the_correction_row(tmp_path) -> None:
    from src.agent import report
    sizing = _sizing_with_cd0_and_area()
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=sizing, bom=None,
                                 aero=None, cad=None, fcs=None, converged=True, iterations=1,
                                 sizing_overrides={CD0_CORRECTION_KEY: 0.006})
    assert "VSPAERO correction 0.0100" in "\n".join(report._sections(inputs))


def test_report_facts_sizing_includes_the_cd0_row_when_corrected(tmp_path) -> None:
    import json
    from src.agent import report
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G1_ELECTRIC_FW,
                                 sizing=_sizing_with_cd0_and_area(), bom=None, aero=None, cad=None, fcs=None,
                                 converged=True, iterations=1, sizing_overrides={CD0_CORRECTION_KEY: 0.006})
    assert json.loads(report.facts(inputs))["sizing"][CD0_LABEL] == "build-up 0.0300 + VSPAERO correction 0.0100 = 0.0400"


def test_the_agent_report_inputs_carry_the_sizing_overrides(tmp_path) -> None:
    from src.agent import nodes
    state = {"requirements": G1_ELECTRIC_FW, "run_id": "r1", "out_dir": str(tmp_path),
             "sizing_overrides": {CD0_CORRECTION_KEY: 0.006}}
    assert nodes._report_inputs(state).sizing_overrides == {CD0_CORRECTION_KEY: 0.006}


def test_correction_area_reads_the_booked_override_and_defaults_to_zero() -> None:
    from src.ui import presenters
    assert presenters.correction_area_m2({CD0_CORRECTION_KEY: 0.006, "other": 1.0}) == 0.006
    assert presenters.correction_area_m2({}) == 0.0


def test_the_closure_explorers_powertrain_flip_drops_the_correction(monkeypatch: pytest.MonkeyPatch,
                                                                    tmp_path) -> None:
    """The correction holds only on the powertrain it was measured on: the propulsion lever's option is evaluated
    without it, every other option keeps it."""
    from src.agent import explorer
    from src.agent.evaluator import Evaluation
    from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
    from src.schemas.fabrication import DEFAULT_FABRICATION
    seen: list[tuple[str, dict[str, float]]] = []

    def spy(req, assumptions, knobs, db_path, settings=None) -> Evaluation:  # every probe fails: all levers searched
        seen.append((req.propulsion_type, dict(knobs)))
        return Evaluation(False, None, None, None, None, None, "fails")

    monkeypatch.setattr(explorer, "evaluate", spy)
    pinned = G1_ELECTRIC_FW.model_copy(update={"propulsion_type": "electric"})
    explorer.explore_closure(pinned, DEFAULT_ASSUMPTIONS, tmp_path / "db", DEFAULT_FABRICATION,
                             knobs={CD0_CORRECTION_KEY: 0.006})
    flipped = [knobs for propulsion, knobs in seen if propulsion == "series_hybrid"]
    kept = [knobs for propulsion, knobs in seen if propulsion == "electric"]
    assert len(flipped) == 1 and CD0_CORRECTION_KEY not in flipped[0]
    assert len(kept) > 1 and all(knobs.get(CD0_CORRECTION_KEY) == 0.006 for knobs in kept)


# Task 18 (coordinator ruling): the correction is measured on the design the iteration built, so the reason names the
# pod it was packed on (g1's full run measured it on a 197.8 mm kit-less pod; task18-logs/runs/g1_podfix).
G1_ITERATION_1_POD_M = 0.19777197148326867


def test_the_reason_names_the_pod_the_drag_was_measured_on() -> None:
    sizing, aero, overrides = _scenario(0.0266)
    measured = measure_drag_correction(_ld_gate_for(sizing, aero), sizing, aero, overrides, pod_m=G1_ITERATION_1_POD_M)
    assert measured is not None and measured.reason == "VSPAERO CD0 0.0266 vs sizing 0.0165 on the 197.8 mm pod as packed"


def test_the_critic_reads_the_pod_as_packed() -> None:
    from src.agent import critic_node  # noqa: PLC0415
    cad = typing.cast(typing.Any, dataclasses.make_dataclass("Cad", ["fuselage_diameter_m"])(G1_ITERATION_1_POD_M))
    assert critic_node.packed_pod_m({"cad_artifacts": cad}) == G1_ITERATION_1_POD_M
    assert critic_node.packed_pod_m({}) is None
