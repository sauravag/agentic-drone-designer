# VSPAERO Drag Correction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When VSPAERO finds more zero-lift drag than sizing assumed, the critic books the measured gap as a drag-area
correction, sizing re-sizes the aircraft with it, and every surface (critic table, sizing results, report, warnings)
shows it.

**Architecture:** A new sizing override `cd0_correction_area_m2` (m² of drag area) is added to the build-up CD0 as
`area / S_wing`. A measured critic rule (not an LLM knob) sets it from `(VSPAERO CD0 − sizing CD0) × S_wing`, within a
trust region and a 2× refusal, before the rule table's knob moves. The agent pins an "auto" powertrain once a
correction is applied.

**Tech Stack:** Python 3.11, pydantic, pytest; the existing agent (`src/agent`), sizing (`src/tools/sizing`) and
Streamlit UI (`src/ui`).

**Spec:** `docs/superpowers/specs/2026-12-15-vspaero-drag-correction-design.md` (approved 2026-12-15).

## Global Constraints

- Zero LLM maths: the correction is `(aero.cd0 − sizing.cd0) × sizing.wing_area_m2`, nothing else; the LLM can never
  choose or move it (not in `Knob`, `KnobChanges`, `FIELD_LABELS`, `CHANGE_LABELS`).
- Override name `cd0_correction_area_m2`, default 0.0, bounds [-1.0, 5.0] (m² drag area).
- Refusal: `target / S_wing > 2.0 × cd0_buildup` → nothing applied, gate unfixable, detail
  "VSPAERO's zero-lift drag is N× sizing's; check the geometry before trusting either".
- Trust region: change per iteration at most `1.0 × cd0_buildup × S_wing`, either direction.
- Floor: a correction never goes below 0.0.
- `cd0_buildup` is derived (`sizing.cd0 − correction / sizing.wing_area_m2`), never stored on `SizingOutput`.
- No change to any design whose L/D gate passes today: goldens, digests and pins stay byte-identical.
- Change source for the measured move: `"measured"`.
- Never invent a figure: integration numbers come from runs, recorded with the run id.
- Host tests: `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables .venv/bin/python -m pytest -q -p no:cacheprovider <files>`; Docker: `docker run --rm -v "$PWD":/app -w /app isr-forge:latest python -m pytest -q -p no:cacheprovider <files>`. Pass file lists as separate arguments; never an unbounded wait loop.
- Commit messages end with `Co-Authored-By: WOZCODE <contact@withwoz.com>` and
  `Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G`.

## Review Focus

1. **A correction makes sizing diverge** (more drag, no closure): the run must end on a normal, reported sizing
   failure, not a crash. Test in Task 3.
2. **No aero this iteration** (CAD or VSPAERO failed): the measured rule must not fire and must not raise. Test in
   Task 2.
3. **Oscillation** (corrections alternately over- and under-shooting): bounded by the trust region and the critic
   cap; a synthetic gap sequence must converge or stop within 8 iterations. Test in Task 2.
4. **Old runs and reloads**: saved `final_overrides` with or without the new key load and re-run; validation accepts
   the key. Test in Task 3.
5. **A designer change after a corrected run** drops the correction (only the change's knobs become overrides).
   Test in Task 3.

## File Structure

- `src/schemas/knobs.py`: the override's bound and default, and `cd0_buildup`.
- `src/tools/sizing/mission_solver.py`: `_aero_state` adds `area / S_wing`.
- `src/agent/drag_correction.py` (new): the measured rule (pure functions, no I/O).
- `src/agent/critic.py`: `AppliedChange.source` gains "measured"; `apply_adjustments` and `unfixable` take the measured
  result; `evaluate_gates` / `_ld_gate` mention a non-zero correction in the detail.
- `src/agent/nodes.py`: wires the rule into `_adjust`, pins the powertrain, adds the warning in `run_warnings`.
- `src/agent/prompts.py`: one sentence in `CRITIC_SYSTEM`.
- `src/ui/presenters.py`, `src/agent/report.py`: the CD0 breakdown row.

---

### Task 1: The override and sizing's use of it

**Files:**
- Modify: `src/schemas/knobs.py` (`OVERRIDE_BOUNDS`, `OVERRIDE_DEFAULTS`)
- Modify: `src/tools/sizing/mission_solver.py` (`_aero_state`, after the `parasite_drag_coefficient` call)
- Test: `tests/test_drag_correction.py` (new)

**Interfaces:**
- Produces: `CD0_CORRECTION_KEY: Final[str] = "cd0_correction_area_m2"` in `src/schemas/knobs.py`;
  `cd0_buildup(sizing: SizingOutput, overrides: Mapping[str, float]) -> float` in `src/schemas/knobs.py`
  (`sizing.cd0 − overrides.get(CD0_CORRECTION_KEY, 0.0) / sizing.wing_area_m2`; import `SizingOutput` only under
  `TYPE_CHECKING`, so the module stays a leaf).

- [ ] **Step 1: Write the failing tests** (use the g1 requirements and the public sizing entry the existing sizing
  tests use, from `tests/sizing_helpers.py`):

```python
def test_default_correction_leaves_sizing_identical(): ...
    # size(g1, {}) and size(g1, {CD0_CORRECTION_KEY: 0.0}) dump identically

def test_correction_adds_area_over_wing_area(): ...
    # with 0.01 m²: corrected.cd0 == buildup(corrected) + 0.01 / corrected.wing_area_m2, and corrected.mtow_kg > base.mtow_kg

def test_correction_override_is_validated(): ...
    # {CD0_CORRECTION_KEY: 9.0} raises ValueError

def test_correction_is_not_an_llm_knob(): ...
    # CD0_CORRECTION_KEY not in typing.get_args(Knob) and not in KnobChanges.model_fields
```

- [ ] **Step 2: Run, expect FAIL** (`ImportError: CD0_CORRECTION_KEY`).
- [ ] **Step 3: Implement**: bound `(-1.0, 5.0)`, default `0.0`; in `_aero_state`,
  `cd0 += p[CD0_CORRECTION_KEY] / geom.wing_area_m2` after `parasite_drag_coefficient(...)`.
- [ ] **Step 4: Run** Task 1 tests plus `tests/test_sizing.py tests/test_layout_golden.py`, expect PASS (an unchanged
  golden proves the default is inert).
- [ ] **Step 5: Commit** `feat: sizing books a VSPAERO drag-area correction override`.

### Task 2: The measured rule

**Files:**
- Create: `src/agent/drag_correction.py`
- Modify: `src/agent/critic.py` (`AppliedChange.source` Literal adds `"measured"`; `apply_adjustments(...,
  measured: Optional[DragCorrection] = None)`; `unfixable(..., measured: Optional[DragCorrection] = None)`;
  `evaluate_gates(..., correction_area_m2: float = 0.0)` passes it to `_ld_gate`)
- Test: `tests/test_drag_correction.py`

**Interfaces:**
- Consumes: `CD0_CORRECTION_KEY`, `cd0_buildup` (Task 1).
- Produces:
  ```python
  @dataclass(frozen=True)
  class DragCorrection:
      old_area_m2: float
      new_area_m2: float      # equals old_area_m2 when refused
      refused: bool
      reason: str             # "VSPAERO CD0 x.xxxx vs sizing y.yyyy" or the refusal sentence

  def measure_drag_correction(gate: GateResult, sizing: SizingOutput, aero: Optional[AeroStabilityOutput],
                              overrides: Mapping[str, float]) -> Optional[DragCorrection]
  ```
  Returns None unless the L/D gate failed AND (its driver is "parasite" OR the current correction is non-zero) AND
  aero is not None. Algorithm: `gap = (aero.cd0 − sizing.cd0) × S`; `target = max(0.0, current + gap)`; refuse when
  `target / S > 2.0 × buildup`; otherwise clamp `target − current` to `±1.0 × buildup × S`.
- `apply_adjustments` applies a non-refused `measured` first, as `AppliedChange(CD0_CORRECTION_KEY, "increase" or
  "decrease", old, new, "measured", reason)`, then the rule table and LLM moves as today. `unfixable` treats the L/D
  gate as fixed when `measured` is not None and not refused.
- `_ld_gate` detail gains `" (sizing includes a VSPAERO drag correction of +{area:.3f} m² drag area, +{area/S:.4f}
  CD0)"` when `correction_area_m2 != 0`.

- [ ] **Step 1: Write the failing tests** (synthetic `SizingOutput` / `AeroStabilityOutput` via
  `model_copy(update=...)` from the fixtures in `tests/agent_fakes.py`):

```python
def test_sets_the_measured_gap_as_a_drag_area(): ...
    # S=0.6, sizing.cd0=0.0165, aero.cd0=0.0266, no correction -> new_area ≈ 0.0101 * 0.6, source "measured"
def test_step_is_capped_by_the_trust_region(): ...
    # a gap just under the refusal limit -> change == 1.0 * buildup * S
def test_overshoot_is_taken_back_and_floored_at_zero(): ...
    # current > 0 and aero.cd0 < sizing.cd0 -> decreases; a larger negative gap stops at 0.0
def test_refuses_beyond_twice_the_buildup(): ...
    # target / S > 2 * buildup -> refused, new == old, reason contains "check the geometry"
def test_no_aero_means_no_correction(): ...                     # Review Focus 2
def test_induced_gap_without_correction_is_left_to_aspect_ratio(): ...
    # driver "induced", current 0 -> None; the rule table still proposes aspect_ratio
def test_measured_move_is_applied_first_and_other_gates_still_move(): ...
    # reserve also failing -> two changes; the first is the measured one
def test_refused_correction_leaves_lift_to_drag_unfixable(): ...
def test_gate_detail_names_a_nonzero_correction(): ...
def test_synthetic_gap_sequence_converges_within_the_cap(): ...  # Review Focus 3
    # iterate measure -> apply against a fixed aero.cd0; |gap| < 1e-6 or stopped by iteration 8
```

- [ ] **Step 2: Run, expect FAIL** (module missing).
- [ ] **Step 3: Implement** `src/agent/drag_correction.py` and the critic signature changes above.
- [ ] **Step 4: Run** `tests/test_drag_correction.py tests/test_agent.py tests/test_as_built_gate.py`, expect PASS.
- [ ] **Step 5: Commit** `feat: the critic books VSPAERO's parasite-drag gap as a measured correction`.

### Task 3: Agent wiring, powertrain pin, prompt, warning

**Files:**
- Modify: `src/agent/nodes.py` (`_adjust`, the gate evaluation that calls `critic.evaluate_gates`, `run_sizing`,
  `_host_closed`, `_cad_resize`, `run_warnings`)
- Modify: `src/schemas/state.py` (`DesignState.propulsion_pinned: Optional[str]`)
- Modify: `src/agent/prompts.py` (`CRITIC_SYSTEM`)
- Test: `tests/test_drag_correction_agent.py` (new, uses `tests/agent_fakes.py`)

**Interfaces:**
- Consumes: Task 2's `measure_drag_correction`, `DragCorrection` and the new `apply_adjustments` / `unfixable` /
  `evaluate_gates` parameters.
- Produces: `_sizing_requirements(state: DesignState) -> OperationalRequirements` in `nodes.py`: the user's
  requirements, with `propulsion_type` replaced by `state["propulsion_pinned"]` when set (via `model_copy`).
  `run_sizing`, `_host_closed` and `_cad_resize` size with it; `state["requirements"]` never changes.
- `_adjust`: finds the L/D gate, calls `measure_drag_correction(...)`, and passes the result to `apply_adjustments`
  and `unfixable`. When a non-zero correction is applied and the user's `propulsion_type` is "auto", it also returns
  `propulsion_pinned = sizing.propulsion_type`.
- The gate evaluation passes `correction_area_m2=overrides.get(CD0_CORRECTION_KEY, 0.0)`.
- `run_warnings` appends, when the final overrides carry a non-zero correction:
  `"Re-sized on VSPAERO's parasite drag: sizing's CD0 {buildup:.4f} plus a measured correction of {area/S:.4f}
  ({area:.3f} m² drag area)."`
- `CRITIC_SYSTEM` gains: `"cd0_correction_area_m2 in the current overrides is measured from VSPAERO by the tools;
  never propose it."`

- [ ] **Step 1: Write the failing tests**:
  - a scripted run (agent_fakes) whose first VSPAERO CD0 exceeds sizing's by a parasite gap applies a "measured"
    change, re-sizes, and logs it in the critic log's `applied` entries with source "measured";
  - the run's warnings contain "Re-sized on VSPAERO's parasite drag";
  - an "auto" run that applies a correction sizes later iterations with the pinned powertrain, while
    `state["requirements"].propulsion_type` is still "auto";
  - a correction that makes sizing diverge ends with a sizing `stage_error`, not an exception (Review Focus 1);
  - a design-chat rerun of a corrected run carries no `cd0_correction_area_m2` (Review Focus 5);
  - re-running a saved run whose `final_overrides` include the key works (Review Focus 4).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** the wiring above.
- [ ] **Step 4: Run** `tests/test_drag_correction_agent.py tests/test_agent.py tests/test_agent_propulsion.py
  tests/test_agent_outputs.py tests/test_cad_rerun.py`, expect PASS.
- [ ] **Step 5: Commit** `feat: the agent applies the measured drag correction and pins an auto powertrain`.

### Task 4: Show the correction in the results and the report

**Files:**
- Modify: `src/ui/presenters.py` (`sizing_summary(s, correction_area_m2: float = 0.0)`, and its caller in
  `src/ui/results_panel.py`, which passes the view's final overrides)
- Modify: `src/agent/report.py` (the sizing table builder; same parameter)
- Test: `tests/test_drag_correction.py`

**Interfaces:**
- Consumes: `cd0_buildup`, `CD0_CORRECTION_KEY` (Task 1).
- Produces: a row `("Zero-lift drag CD0", "build-up {b:.4f} + VSPAERO correction {c:.4f} = {t:.4f}")`, only when the
  correction is non-zero; without a correction the output is unchanged.

- [ ] **Step 1: Write the failing tests:** `sizing_summary(s)` is unchanged without a correction; with 0.006 m² on
  S = 0.6 it contains `"VSPAERO correction 0.0100"`; the report's sizing table shows the same row.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_drag_correction.py tests/test_ui.py tests/test_report_pdf.py`, expect PASS.
- [ ] **Step 5: Commit** `feat: results and report show the VSPAERO drag correction`.

### Task 5: Integration, regression and notes

**Files:**
- Create: `docs/superpowers/plans/2026-12-15-vspaero-drag-correction-notes.md` (results table)

- [ ] **Step 1: Host full suite**, expect 0 failed. Any changed golden or pin is a bug in this branch (anti-goal),
  not a re-baseline.
- [ ] **Step 2: Docker full suite** (file shards are fine), expect 0 failed.
- [ ] **Step 3: Docker `--spec` with SITL** for g1, g1_vtail and g2_vtail (expect them unchanged: no correction
  applied) and for the G1 4 h auto hybrid. Record, for the hybrid: the iterations, each correction (area and CD0),
  the final MTOW, the gates and the run status. Acceptance: it passes the L/D gate with a reported correction, or ends
  on another honestly reported gate, never on "parasite gap, no fix".
- [ ] **Step 4: Write the notes** with the run ids and the table; commit
  `docs: drag-correction integration results`.
