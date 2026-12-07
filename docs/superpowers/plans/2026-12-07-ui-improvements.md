# UI Improvements (Asked vs Got, Single Start Path, Edit and Compare) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Streamlit results page answer "did I get what I asked for, and what did the tool decide for me?".
Give the input page one start path with readable progress. Let the designer change any input, re-run it, and compare
the runs.

**Architecture:** The agent records two new structured run facts: `SizingOutput.propulsion_choice` (B2) and
`GateResult.failure_kind` (B3), plus a `warned` flag on the kit-agreement gate. Pure, Streamlit-free helpers turn an
`AgentRunView` into a verdict, an Asked / Got table, gate sentences, progress labels and history rows. These live in
`results_summary.py`, `gate_text.py`, `progress.py`, `run_depth.py`, `history.py` and `edit_panel.py`. `app.py` only
lays out widgets. It is split into `results_panel.py`, `requirements_form.py` and `start_panel.py`, so no file grows
past 400 lines. The build order is the spec's: Step 1 (Tasks 1–5), then Step 3 (Tasks 6–9), then Step 2 (Tasks
10–13), then the final verification (Task 14).

**Tech Stack:** Python 3.11, Streamlit (`st.fragment`, `st.status`, `st.tabs`, `streamlit.testing.v1.AppTest`),
pydantic v2 frozen models, frozen dataclasses, pytest.

**Spec:** `docs/superpowers/specs/2026-12-07-ui-improvements-design.md` (approved; the binding authority). Executors read
it alongside this plan. Its line references are to master `2620393`, and line numbers in this worktree differ
slightly. "Spec conflicts resolved" at the end lists where this plan settles something the spec left open or
contradicted.

## Global Constraints

- Worktree `/Users/sauravagarwal/Engineering/agentic-drone-designer-ui`, branch `feat/ui-improvements`. Do not push.
- Test commands, run from the worktree root:
  - `$PY` = `/Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python`.
  - `$PYTEST <paths>` =
    `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables $PY -m pytest -q -p no:cacheprovider <paths>`.
    The variable's name is `prop_tables.CACHE_DIR_ENV`.
  - Docker: `docker run --rm -v "$PWD":/app -w /app isr-forge:latest python -m pytest -q -p no:cacheprovider`.
- The full host suite takes about 65 min and Docker about 2.5 h. Tasks 1–13 run only the focused files they name.
  Task 14 runs both full suites.
- Every commit message has the form `<type>: <description>`, a body when useful, and ends with exactly these two lines:
  `Co-Authored-By: WOZCODE <contact@withwoz.com>`
  `Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G`
- TDD: every step that adds behaviour writes its failing test first and runs it red.
- Code style:
  - type hints on every function and module constant;
  - frozen pydantic models (`ConfigDict(frozen=True, extra="forbid")`) or `@dataclass(frozen=True)`. The only
    mutable object is `progress.StepTracker`: the spec gives it a stateful `on_message`;
  - named `Final` constants, no magic numbers;
  - functions under 50 lines;
  - files of 800 lines or fewer, and new UI modules under 400. Split modules rather than grow `app.py`;
  - `pathlib`, f-strings.
- **Never invent a figure.** A value the run did not compute reads `"not computed"`, or `"not run (quick check)"` when
  the stage was skipped. It is never a guess, never an echo of the request shown as a result, and never a number derived
  in the UI. The single allowed echo is "E h + R % reserve", where R is `installed_reserve(s, view.bom)` (spec B1).
- **Never parse a message string to recover a fact.** Reasons, failure kinds, warnings and the non-convergence note come
  from structured fields.
- **Thresholds come from their source constants and are never retyped:**
  - `topology.ELECTRIC_MAX_MTOW_KG`, `ELECTRIC_MAX_ENDURANCE_H` and `GROUP3_UPPER_KG`, carried on `PropulsionChoice`;
  - `critic.GROUP_UPPER_KG`;
  - `reserve.RESERVE_MIN`;
  - `stability.LD_DEVIATION_TOLERANCE`;
  - `layouts.static_margin_band(layout)`;
  - `nodes.MAX_ITERATIONS`;
  - `requirements.HAND_LAUNCH_DEFAULTS`;
  - `presenters.HAND_LIMIT_FORM_TOLERANCE`.
- No internal ruling or decision IDs (K-xx, R37, B2, M3, …) in any user-facing text. Code comments may cite them.
- The LLM provider and model are set only in `.env`. No widget may change them: keep
  `test_app_designs_from_a_description_when_claude_is_configured`'s `llm_model` assertion green.
- No secrets in code, tests or screenshots.
- All shown text that comes from an LLM or the designer goes through `defang` / `inline` (`src/agent/report.py`). Text
  shown verbatim in `st.dataframe` uses the `plain=True` path of `change_text`.
- Never hide a failure, a warning or a choice. A shorter wording always comes with the raw detail one click away (the
  Critic tab or the "Technical detail" expander).
- Never claim more than the tool checked: "found no battery-electric fixed-wing that …", never "no design can …".
- Golden snapshots under `tests/data/**` are never edited.
- Do NOT update README screenshots. The user will do that separately.

## Review Focus

1. **Legacy and partial views.** A run saved before this work has no `propulsion_choice` and gate dicts without
   `failure_kind` / `warned`. A quick or failed run has `bom`, `cost`, `cad` or `fcs` as `None`. Every row and sentence
   must read "not computed" or show no reason, and must never raise. This is pinned in Task 4 by
   `test_a_legacy_view_without_run_facts_reads_not_computed`.
2. **A refusal with nothing to point at.** A view that is `not_converged`, has `sizing is None`, has no `pipeline` gate,
   and has no options (or only an `explorer_note`) still gets a plain sentence (the `other` kind), "No single change
   closes it", and the Technical detail. Task 4 pins this with
   `test_a_refusal_without_a_failure_kind_or_options_still_reads_plainly`.
3. **Progress messages out of order.** A stage error jumps from step 1 to step 4. A critic loop goes back to step 1
   after step 4. Lines arrive that no step maps. In each case the tracker never raises, the step number never exceeds
   the total, and the attempt count never exceeds `MAX_ITERATIONS + 1`. Task 6 pins this with
   `test_tracker_survives_skips_loops_and_unknown_lines`.
4. **Edit and re-run on awkward runs.** This covers a run whose size class is `auto` or whose hand-launch limits are
   unedited (`None`), and a submit with nothing edited. Neither case may produce a spurious change: the first is pinned
   by `test_manual_change_ignores_unedited_hand_limits_and_auto_group`, and a no-op submit shows the "does not change
   anything" error without running. Task 12 owns both.
5. **History and form loading after odd runs.** A lineage parent may be missing from `runs`. An error or clarification
   view must never overwrite the form. A form run may follow an example pick, with no run's inputs on screen. Each
   reads plainly and never raises. Tasks 11 and 13 own this, pinned by `test_an_error_view_never_overwrites_the_form`
   and `test_history_rows_read_plainly_for_odd_runs`.

## File map

| File | Status | Responsibility |
|---|---|---|
| `src/schemas/state.py` | modify | `PropulsionChoice`; `SizingOutput.propulsion_choice` |
| `src/tools/sizing/errors.py` | modify | `NeitherPowertrainError`, `BeyondGroup3Error` |
| `src/tools/propulsion/match_types.py` | modify | `NeitherPowertrainMatchError` |
| `src/tools/sizing/mission_solver.py` | modify | sets `propulsion_choice` (`_size_booked`); typed errors in `_group`, `_neither_closes` |
| `src/agent/critic.py` | modify | `FailureKind`; `GateResult.failure_kind`, `GateResult.warned`; `pipeline_gate(..., failure_kind)` |
| `src/agent/nodes.py` | modify | `failure_kind_of(exc)`; the kind stored in `stage_error`; `non_convergence_note`; node/step message constants; `design_critic` message at the node start |
| `src/pipeline.py` | modify | progress message constants (same text) |
| `src/ui/agent_service.py` | modify | `AgentRunView.non_convergence` |
| `src/ui/change_format.py` | create | `change_text` (moved from `design_loop.py`, which re-imports it) |
| `src/ui/gate_text.py` | create | `gate_sentence`, `failure_sentence`, `run_failure_kind` |
| `src/ui/results_summary.py` | create | `Verdict`, `verdict`, `asked_got_rows`, `checks_line`, `time_on_station_text`, `run_number`, `run_caption` |
| `src/ui/results_panel.py` | create | results rendering moved out of `app.py` (summary, tabs, panels) |
| `src/ui/progress.py` | create | `plan_steps`, `step_of`, `StepTracker`, `format_elapsed`, `finished_label`, `status_progress` |
| `src/ui/run_depth.py` | create | `RunDepth`, the depth widget keys and labels, `stage_flags`, `apply_depth`, `run_depth_of`, `depth_widget_values` |
| `src/ui/field_help.py` | create | `FIELD_HELP` (tooltips) |
| `src/ui/requirements_form.py` | create | the requirements box (moved from `app.py`) with tooltips |
| `src/ui/start_panel.py` | create | example picker, tabs, run-depth radio, Advanced expander, Design button |
| `src/ui/form_sync.py` | create | `load_inputs`, `apply_pending_inputs`, `inputs_caption`, `INPUTS_OF_KEY` |
| `src/ui/edit_panel.py` | create | `open_edit`, `manual_change`, `render_edit_rows` |
| `src/ui/history.py` | create | `RunOrigin`, `requirements_diff`, `history_rows`, `render_history` |
| `src/ui/design_loop.py` | modify | re-run uses the parent's depth and kit settings; manual source; `_open` / `record_run` call `load_inputs`; history moved out |
| `src/ui/presenters.py` | modify | label renames; `COMPANION_CUBE_KEY`, `form_widget_values` |
| `src/ui/assumptions_panel.py`, `src/ui/fabrication_panel.py` | modify | draw without their own expander (inside Advanced); `assumptions_panel.restore` |
| `src/ui/chat_panel.py` | modify | no-LLM caption |
| `src/ui/app.py` | modify | orchestration only |
| `tests/golden.py` | modify | the fresh sizing dump leaves out `propulsion_choice` (a run record, not physics) |
| `tests/test_run_facts.py` | create | B2, B3 |
| `tests/test_gate_text.py`, `tests/test_results_summary.py`, `tests/test_progress.py`, `tests/test_run_depth.py`, `tests/test_history.py`, `tests/test_edit_panel.py` | create | pure-helper unit tests |
| `tests/test_ui.py`, `tests/test_ui_requirements.py`, `tests/test_fabrication_ui.py`, `tests/test_agent_service.py` | modify | AppTest and service updates (each assigned below) |

---

# STEP 1: "Asked vs got" at the top of the results (Tasks 1–5)

### Task 1: B2, the recorded propulsion choice

**Files:**
- Modify: `src/schemas/state.py` (after `TailSurface`, and in `SizingOutput`)
- Modify: `src/tools/sizing/mission_solver.py:637-662` (`_size_booked`)
- Modify: `tests/golden.py:163-165` (`_sizing_text`)
- Test: `tests/test_run_facts.py` (new)

**Interfaces:**
- Produces:
  ```python
  class PropulsionChoice(_Frozen):
      chosen: Literal["electric", "series_hybrid"]
      reason: Optional[Literal["electric_did_not_close", "outside_electric_envelope"]] = None  # None: auto kept electric
      electric_mtow_kg: Optional[Positive] = None   # the electric design's MTOW when it closed
      max_mtow_kg: Positive                         # = topology.ELECTRIC_MAX_MTOW_KG at sizing time
      max_endurance_h: Positive                     # = topology.ELECTRIC_MAX_ENDURANCE_H
  SizingOutput.propulsion_choice: Optional[PropulsionChoice] = None  # None: propulsion was not "auto", or an old record
  ```

- [ ] **Step 1: Write the failing tests** in `tests/test_run_facts.py`.

```python
def test_auto_that_keeps_electric_records_the_choice_without_a_reason() -> None:
    s = size_aircraft(G1_ELECTRIC_FW)  # propulsion "auto"
    assert s.propulsion_choice == PropulsionChoice(chosen="electric", electric_mtow_kg=s.mtow_kg,
                                                   max_mtow_kg=ELECTRIC_MAX_MTOW_KG,
                                                   max_endurance_h=ELECTRIC_MAX_ENDURANCE_H)

def test_a_fixed_propulsion_records_no_choice() -> None:
    assert size_aircraft(G2_ELECTRIC_VTOL).propulsion_choice is None  # propulsion "electric"

def test_electric_outside_the_envelope_records_its_mtow(monkeypatch) -> None:
    monkeypatch.setattr(mission_solver, "select_propulsion", lambda req, mtow: "series_hybrid")
    s = size_aircraft(G2_ELECTRIC_VTOL.model_copy(update={"propulsion_type": "auto"}))
    c = s.propulsion_choice
    assert (s.propulsion_type, c.chosen, c.reason) == ("series_hybrid", "series_hybrid", "outside_electric_envelope")
    assert c.electric_mtow_kg is not None and c.electric_mtow_kg > 0

def test_electric_that_diverges_records_did_not_close(monkeypatch) -> None:
    real = mission_solver._size_powertrain
    def electric_fails(req, airframe, propulsion, *a, **k):
        if propulsion == "electric":
            raise SizingDivergenceError("mass spiral")
        return real(req, airframe, propulsion, *a, **k)
    monkeypatch.setattr(mission_solver, "_size_powertrain", electric_fails)
    c = size_aircraft(G2_ELECTRIC_VTOL.model_copy(update={"propulsion_type": "auto"})).propulsion_choice
    assert (c.chosen, c.reason, c.electric_mtow_kg) == ("series_hybrid", "electric_did_not_close", None)

def test_a_record_saved_before_the_choice_loads_as_none() -> None:
    dump = size_aircraft(G1_ELECTRIC_FW).model_dump(mode="json")
    dump.pop("propulsion_choice")
    assert SizingOutput.model_validate(dump).propulsion_choice is None
```

- [ ] **Step 2: Run them and see them fail.** Run `$PYTEST tests/test_run_facts.py`. Expected: FAIL, with an
  ImportError naming `PropulsionChoice`.
- [ ] **Step 3: Implement.** Add `PropulsionChoice` and the field. In `_size_booked`, add
  `_choice(chosen: Propulsion, reason: Optional[str], electric_mtow_kg: Optional[float]) -> PropulsionChoice`, which
  reads both limits from `topology`. Attach it with `sizing.model_copy(update={"propulsion_choice": ...})` on three
  branches:
  - auto keeps electric (`reason=None`, the electric MTOW);
  - `select_propulsion(...) != "electric"` (`"outside_electric_envelope"`, the electric MTOW);
  - the `SizingDivergenceError` branch (`"electric_did_not_close"`, `None`).

  A fixed propulsion attaches nothing. Keep `_size_booked` under 50 lines.

  In `tests/golden.py`, add `RUN_RECORD_KEYS: Final[frozenset[str]] = frozenset({"propulsion_choice"})`, with a
  comment that these are recorded decisions and not physics. `_sizing_text` drops these keys from the fresh dump
  before `canonical`. The stored snapshots are not touched.
- [ ] **Step 4: Run the tests and see them pass.** Run
  `$PYTEST tests/test_run_facts.py tests/test_sizing.py tests/test_layout_golden.py -k "sizing or run_facts or propulsion"`.
  Expected: PASS. The golden `*-sizing` cases are unchanged.
- [ ] **Step 5: Commit.** `feat: record why auto propulsion chose its powertrain`

### Task 2: B3, the failure kind, and the agreement-gate warning flag

**Files:**
- Modify: `src/tools/sizing/errors.py`, `src/tools/propulsion/match_types.py`
- Modify: `src/tools/sizing/mission_solver.py:594-598` (`_group`) and `:665-672` (`_neither_closes`)
- Modify: `src/agent/critic.py:45-61` (`GateResult`), `:92-99` (`agreement_gate`), `:156-160` (`pipeline_gate`)
- Modify: `src/agent/nodes.py:108-139, 156-167, 190-193`
- Test: `tests/test_run_facts.py`

**Interfaces:**
- Produces:
  - `errors.NeitherPowertrainError(SizingDivergenceError)` and `errors.BeyondGroup3Error(SizingDivergenceError)`;
  - `match_types.NeitherPowertrainMatchError(PropulsionMatchError, NeitherPowertrainError)`;
  - `critic.FailureKind = Literal["mass_spiral", "beyond_group3", "neither_powertrain", "no_propulsion_match", "avionics_wiring", "other"]`;
  - `GateResult.failure_kind: FailureKind | Literal[""] = ""` and `GateResult.warned: bool = False`. Both are carried
    by `gates_as_dicts`;
  - `critic.pipeline_gate(stage: str, message: str, failure_kind: FailureKind | Literal[""] = "") -> GateResult`;
  - `nodes.failure_kind_of(exc: Exception) -> FailureKind`;
  - `stage_error` becomes `{"stage", "message", "failure_kind"}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_run_facts.py`.

```python
@pytest.mark.parametrize("exc, kind", [
    (NeitherPowertrainMatchError("x"), "neither_powertrain"), (NeitherPowertrainError("x"), "neither_powertrain"),
    (BeyondGroup3Error("x"), "beyond_group3"), (GroupClassificationError("x"), "beyond_group3"),
    (PropulsionMatchError("x"), "no_propulsion_match"), (WiringError("x"), "avionics_wiring"),
    (LinkError("x"), "avionics_wiring"), (PowerModuleError("x"), "avionics_wiring"),
    (IncompleteAvionicsError("x"), "avionics_wiring"), (SizingDivergenceError("x"), "mass_spiral"),
    (ComponentNotFoundError("x"), "other"), (CADPackingError("x"), "other")])
def test_failure_kind_comes_from_the_exception_type(exc, kind) -> None:
    assert nodes.failure_kind_of(exc) == kind

def test_beyond_group3_is_typed() -> None:
    with pytest.raises(BeyondGroup3Error):
        mission_solver._group(GROUP3_UPPER_KG + 1.0)

def test_neither_powertrain_is_typed_and_keeps_the_propulsion_stage(monkeypatch, tmp_path, db) -> None:
    # Same catalogue trim as test_auto_propulsion_matching_failure_reaches_the_propulsion_stage
    update = nodes.run_sizing({"requirements": G1_ELECTRIC_FW, "out_dir": str(tmp_path)}, agent_context(tmp_path, db, None))
    assert update["stage_error"]["stage"] == critic.PROPULSION_STAGE
    assert update["stage_error"]["failure_kind"] == "neither_powertrain"

def test_the_pipeline_gate_carries_the_kind_into_the_gate_dicts() -> None:
    (gate,) = critic.gates_as_dicts([critic.pipeline_gate("sizing", "spiral", "mass_spiral")])
    assert gate["failure_kind"] == "mass_spiral" and gate["warned"] is False

def test_a_cycle_resolved_gap_is_flagged_warned() -> None:
    # Build the agreement inputs as tests/test_as_built_gate.py does for a cycle-resolved, non-blocking gap
    gate = critic.agreement_gate(sizing, cad, req, bom)
    assert gate.passed and gate.warned
```

  The last test reuses the fixture builders in `tests/test_as_built_gate.py`. Import that file's helper for a
  cycle-resolved kit outside tolerance.
- [ ] **Step 2: Run them and see them fail.** Run `$PYTEST tests/test_run_facts.py`. Expected: FAIL, ImportError.
- [ ] **Step 3: Implement.**
  - `_group` raises `BeyondGroup3Error` from a `GroupClassificationError` and keeps `SizingDivergenceError` for the
    non-physical-mass `ValueError`.
  - `_neither_closes` raises `NeitherPowertrainError` or `NeitherPowertrainMatchError`, with the same message text.
  - `failure_kind_of` checks, in this order:
    1. `NeitherPowertrainError` gives `neither_powertrain`;
    2. `BeyondGroup3Error` or `GroupClassificationError` gives `beyond_group3`;
    3. `PropulsionMatchError` gives `no_propulsion_match`;
    4. `AVIONICS_ERRORS: Final = (WiringError, LinkError, PowerModuleError, IncompleteAvionicsError)` gives
       `avionics_wiring`;
    5. `SizingDivergenceError` gives `mass_spiral`;
    6. anything else gives `other`.
  - `run_sizing`, `match_cots` and `build_aero_cad` store `failure_kind_of(exc)` in `stage_error`.
  - `_gates` passes `stage_error.get("failure_kind", "")` to `pipeline_gate`.
  - `agreement_gate` sets `warned=agreement.warning is not None`.
- [ ] **Step 4: Run the tests and see them pass.** Run
  `$PYTEST tests/test_run_facts.py tests/test_agent.py tests/test_agent_propulsion.py tests/test_as_built_gate.py tests/test_sizing.py`.
  Expected: PASS. The existing message assertions, such as "Neither powertrain closes", are unchanged.
- [ ] **Step 5: Commit.** `feat: record the failure kind of a failed stage as a structured field`

### Task 3: Plain sentences for gates and failure kinds

**Files:**
- Create: `src/ui/gate_text.py`
- Test: `tests/test_gate_text.py`

**Interfaces:**
- Consumes: `critic.GateName`, `critic.FailureKind`, `critic.GROUP_UPPER_KG`, the gate dict keys `failure_kind`,
  `warned`, `side`, `driver`, `status` (Task 2), and `PropulsionChoice` (Task 1).
- Produces:
  - `gate_sentence(gate: Mapping[str, Any], view: AgentRunView) -> str`;
  - `failure_sentence(kind: str, view: AgentRunView) -> str`;
  - `run_failure_kind(view: AgentRunView) -> FailureKind`: the first `pipeline` gate's `failure_kind`, else `"other"`;
  - `sitl_sentence(view: AgentRunView) -> Optional[str]`;
  - `TECHNICAL_LABEL: Final = "(technical)"`.

- [ ] **Step 1: Write the failing tests.** Build views with `AgentRunView(...)`. Take the sizing and BOM from a
  module-scoped `pipeline.run_design(G1_ELECTRIC_FW, ..., with_aero_cad=False)` fixture (as `tests/test_ui.py:65`
  does). Build CAD views with `CADArtifacts(...)` and `sizing.model_copy`.

```python
def test_every_gate_name_and_failure_kind_has_a_sentence(run_view) -> None:
    for name in get_args(GateName):
        for passed in (True, False):
            text = gate_sentence({"name": name, "passed": passed, "status": "pass" if passed else "fail",
                                  "detail": "raw"}, run_view)
            assert text and TECHNICAL_LABEL not in text, name
    for kind in get_args(FailureKind):
        assert failure_sentence(kind, run_view) and "raw" not in failure_sentence(kind, run_view)

def test_an_unknown_gate_falls_back_to_its_detail_labelled_technical(run_view) -> None:
    assert gate_sentence({"name": "new_gate", "passed": False, "detail": "SM 0.01"}, run_view) == "SM 0.01 (technical)"

def test_static_margin_sentence_uses_the_cad_and_the_layout_band(cad_view) -> None:
    band = layouts.static_margin_band(cad_view.sizing.airframe_layout)
    text = gate_sentence({"name": "static_margin", "passed": True, "status": "pass", "detail": ""}, cad_view)
    assert f"{cad_view.cad.static_margin:.0%}" in text and f"{band.minimum}" in text

def test_group_sentence_without_cad_says_fit_not_checked(run_view) -> None:
    text = gate_sentence({"name": "collisions_and_group", "passed": True, "status": "pass", "detail": ""}, run_view)
    assert "fit not checked (quick check)" in text and f"{GROUP_UPPER_KG[1]}" in text

def test_reserve_sentence_names_battery_or_fuel_and_the_minimum(run_view) -> None:
    text = gate_sentence({"name": "reserve", "passed": True, "status": "pass", "detail": ""}, run_view)
    assert "battery" in text and f"{RESERVE_MIN:.0%}" in text

def test_ld_low_sentences_follow_the_driver(cad_view) -> None:
    induced = gate_sentence({"name": "lift_to_drag", "passed": False, "side": "low", "driver": "induced"}, cad_view)
    parasite = gate_sentence({"name": "lift_to_drag", "passed": False, "side": "low", "driver": "parasite"}, cad_view)
    assert "longer, slimmer wing" in induced and "no wing change fixes it" in parasite

def test_agreement_not_gated_and_warned_read_differently(cad_view) -> None:
    base = {"name": "as_built_agreement", "passed": True}
    assert "not applicable" in gate_sentence({**base, "status": "not gated", "gated": False}, cad_view)
    assert "warning, not a failure" in gate_sentence({**base, "status": "pass", "warned": True}, cad_view)

def test_failure_sentences_use_the_requirements_and_source_limits(refused_view) -> None:
    assert failure_sentence("mass_spiral", refused_view).startswith("ISR-Forge found no battery-electric")
    assert f"{GROUP3_UPPER_KG:g}" in failure_sentence("beyond_group3", refused_view)

def test_run_failure_kind_reads_the_pipeline_gate_or_other(refused_view) -> None:
    assert run_failure_kind(refused_view) == "mass_spiral"
    assert run_failure_kind(replace(refused_view, gates=())) == "other"
```

  `refused_view` is `AgentRunView("not_converged", run_id="r1", requirements=REQ_FAILED, gates=({"name": "pipeline",
  "passed": False, "status": "fail", "detail": "sizing failed: spiral", "failure_kind": "mass_spiral"},))`.
  `REQ_FAILED` is electric quadplane, 6 h, 5 kg.
- [ ] **Step 2: Run them and see them fail.** Run `$PYTEST tests/test_gate_text.py`. Expected: FAIL,
  ModuleNotFoundError.
- [ ] **Step 3: Implement.** Use the spec's sentence tables verbatim. A missing input never raises. If the static
  margin gate passes but `view.cad is None`, read the gate's `status` and say "not run (quick check)".
  `failure_sentence` gets its `{propulsion}` and `{airframe}` words as follows:
  - propulsion: `req.propulsion_type` mapped through `POWERTRAIN_WORDS = {"electric": "battery-electric",
    "series_hybrid": "series hybrid"}`;
  - airframe: `topology.select_airframe(req)` mapped through `AIRFRAME_WORDS = {"fixed_wing": "fixed-wing",
    "quadplane_vtol": "quadplane"}`;
  - `{E}` and `{P}` are `req.endurance_hours` and the booked payload mass (`booked_mass_power`).

  These words describe what was asked, so they invent no figure.
- [ ] **Step 4: Run the tests and see them pass.** Run `$PYTEST tests/test_gate_text.py`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat: plain-language sentences for critic gates and failure kinds`

### Task 4: The verdict, the Asked / Got rows and the checks line

**Files:**
- Create: `src/ui/change_format.py`. Move `change_text` here from `src/ui/design_loop.py:102-107`, and have
  `design_loop` import it.
- Create: `src/ui/results_summary.py`
- Test: `tests/test_results_summary.py`

**Interfaces:**
- Consumes: Task 3's `gate_sentence`, `failure_sentence`, `run_failure_kind` and `sitl_sentence`.
- Produces:
  ```python
  VerdictKind = Literal["works", "flight_test_failed", "does_not_close", "error"]
  VERDICT_LABELS: Final[dict[VerdictKind, str]] = {"works": "Works", "flight_test_failed": "Flight test failed",
                                                   "does_not_close": "Does not close", "error": "Error"}
  @dataclass(frozen=True)
  class Verdict:
      kind: VerdictKind
      sentence: str                  # the headline line, emoji included
      bullets: tuple[str, ...] = ()  # failed-gate sentences (not_converged with a sizing)
      fixes: tuple[str, ...] = ()    # at most TOP_FIXES closing options, explorer order, plain text
  TOP_FIXES: Final[int] = 2
  NOT_COMPUTED: Final[str] = "not computed"
  QUICK_NOT_RUN: Final[str] = "not run (quick check)"
  def verdict(view: AgentRunView) -> Verdict
  def asked_got_rows(view: AgentRunView) -> list[dict[str, str]]   # keys "Row", "Asked", "Got"
  def checks_line(view: AgentRunView) -> str
  def time_on_station_text(view: AgentRunView) -> Optional[str]    # "2.0 h + 23% reserve"; None when not computed
  def run_number(runs: Sequence[AgentRunView], run_id: Optional[str]) -> Optional[int]  # 1-based position
  def run_caption(view: AgentRunView, number: Optional[int]) -> str  # "Run #3 · `<run_id>`"
  change_format.change_text(change: ChangeSet, view: AgentRunView, plain: bool = False) -> str  # unchanged behaviour
  ```

- [ ] **Step 1: Write the failing tests.** Use the same fixtures as Task 3. The hybrid case uses
  `size_aircraft(G2_ELECTRIC_VTOL.model_copy(update={"propulsion_type": "auto", "endurance_hours": 8.0}))`, as in
  `tests/test_sizing.py:243`.

```python
def test_converged_verdict_reads_works_with_payload_endurance_and_radius(run_view) -> None:
    v = verdict(run_view)
    assert v.kind == "works" and v.sentence.startswith("✅ Works: 1 kg for 2 h on station, 15 km radius.")
    assert "Electric" in v.sentence and "runway take-off" in v.sentence

def test_refusal_verdict_names_the_failure_and_the_two_closest_fixes(refused_view_with_options) -> None:
    v = verdict(refused_view_with_options)
    assert v.kind == "does_not_close" and v.sentence.startswith("❌ ISR-Forge found no battery-electric quadplane")
    assert len(v.fixes) == TOP_FIXES and v.fixes[0] == change_text(first_closing_change, refused_view_with_options, plain=True)

def test_not_converged_with_a_sizing_lists_each_failed_gate(run_view) -> None:
    gates = ({"name": "reserve", "passed": False, "status": "fail", "detail": "x"},)
    v = verdict(replace(run_view, status="not_converged", gates=gates))
    assert v.sentence == "❌ Does not pass every check:" and v.bullets == (gate_sentence(gates[0], run_view),)

def test_sitl_failed_verdict_is_a_warning_with_the_flight_sentence(run_view) -> None:
    assert verdict(replace(run_view, status="converged_sitl_failed")).sentence.startswith(
        "⚠️ Sizes and passes the checks, but the simulated flight failed:")

def test_time_on_station_needs_the_computed_reserve(run_view) -> None:
    r = installed_reserve(run_view.sizing, run_view.bom)
    assert time_on_station_text(run_view) == f"2.0 h + {r:.0%} reserve"
    assert time_on_station_text(replace(run_view, bom=None)) is None

def test_rows_mark_auto_choices_and_hide_fixed_ones(run_view) -> None:
    rows = {r["Row"]: r for r in asked_got_rows(run_view)}
    assert rows["Propulsion"]["Asked"] == "auto" and rows["Propulsion"]["Got"] == "electric · chosen"
    assert rows["Airframe"]["Got"].endswith("· chosen") and "Size class" in rows and "Launch" in rows
    assert rows["Range"]["Got"] == "sized for it" and rows["Total flight time"]["Got"].endswith(" h")

def test_hybrid_switch_row_gives_the_reason_with_the_source_limits(hybrid_view) -> None:
    got = {r["Row"]: r for r in asked_got_rows(hybrid_view)}["Propulsion"]["Got"]
    assert got.startswith("series hybrid (petrol generator) · chosen: ")
    assert f"{ELECTRIC_MAX_MTOW_KG:g} kg" in got or "could not close" in got

def test_payload_row_names_the_parts_list_class_for_a_custom_payload(run_view) -> None:
    got = {r["Row"]: r for r in asked_got_rows(run_view)}["Payload"]["Got"]
    assert got.startswith("sized for 1 kg, 15 W")
    assert ("as a size reference" in got) == (run_view.bom.payload_booked is not None)

def test_checks_line_counts_statuses_and_quick_check_gaps(run_view) -> None:
    assert checks_line(run_view) == ("Checks: 2 passed · 3 not run (quick check) · "
                                     "simulated flight: not run (quick check)")

def test_a_legacy_view_without_run_facts_reads_not_computed(run_view) -> None:  # Review Focus 1
    legacy = replace(run_view, sizing=run_view.sizing.model_copy(update={"propulsion_choice": None}), bom=None,
                     cost=None, gates=({"name": "pipeline", "passed": False, "detail": "x"},))
    rows = {r["Row"]: r for r in asked_got_rows(legacy)}
    assert rows["Time on station"]["Got"] == NOT_COMPUTED and rows["Propulsion"]["Got"] == "electric · chosen"
    assert rows["Parts cost"]["Got"] == NOT_PRICED_TEXT and verdict(legacy)

def test_a_refusal_without_a_failure_kind_or_options_still_reads_plainly(refused_view) -> None:  # Review Focus 2
    v = verdict(replace(refused_view, gates=(), options=(), explorer_note="closes unchanged"))
    assert v.sentence == "❌ " + failure_sentence("other", refused_view) and v.fixes == ()

def test_refusal_rows_never_show_a_sizing_figure(refused_view) -> None:
    rows = {r["Row"]: r for r in asked_got_rows(refused_view)}
    assert rows["Weight / span"]["Got"] == NOT_COMPUTED and rows["Range"]["Got"] == "not met"

def test_run_number_and_caption() -> None:
    views = [AgentRunView("converged", run_id="a"), AgentRunView("converged", run_id="b")]
    assert run_number(views, "b") == 2 and run_number(views, "zz") is None
    assert run_caption(views[1], 2) == "Run #2 · `b`"
```

- [ ] **Step 2: Run them and see them fail.** Run `$PYTEST tests/test_results_summary.py`. Expected: FAIL,
  ModuleNotFoundError.
- [ ] **Step 3: Implement**, following the spec's "Data for each row" table exactly.
  - Show the Propulsion, Airframe, Launch and Size class rows when Asked is `auto` or differs from Got. Always show
    Propulsion.
  - Words for the propulsion choice reason, from `PropulsionChoice`:
    - `electric_did_not_close`: "battery-electric could not close this mission";
    - `outside_electric_envelope`: "battery-electric closes at {m:.1f} kg but is outside the electric envelope (over
      {max_mtow_kg:g} kg or {max_endurance_h:g} h)".
  - Launch words: `LAUNCH_WORDS = {"runway": "runway take-off", "hand": "hand launch", "vertical": "vertical
    take-off"}`.
  - Stall: Asked is `topology.effective_max_stall_speed_ms(req)`, marked "hand-launch cap" when that is lower than
    `req.max_stall_speed_ms`. Got is `s.v_stall_takeoff_ms`, or `s.v_stall_ms` labelled "sea level".
  - Weight / span adds "· {cad.as_built_mass_kg:.2f} kg as built" when there is CAD.
  - The checks line counts only the gates present. The "not run (quick check)" count is the `GateName` values other
    than `pipeline` that are absent from `view.gates`, and only when `view.cad is None` and `view.sizing` is set.
  - Every function stays under 50 lines. Split into one row-builder per row.
- [ ] **Step 4: Run the tests and see them pass.** Run
  `$PYTEST tests/test_results_summary.py tests/test_gate_text.py tests/test_ui.py -k "not app and not chat and not 3d"`.
  Expected: PASS, including the `change_text` callers.
- [ ] **Step 5: Commit.** `feat: verdict, asked-vs-got rows and checks line for a run`

### Task 5: Render the summary at the top of the results; drop the tiles

**Files:**
- Create: `src/ui/results_panel.py`. Move these out of `app.py`: `_render`, `_table`, `_electrical_panel`,
  `_cost_panel`, `_design_tabs`, `_zip_download`, `_agent_tabs`. The entry point is `render_results(view)`.
- Modify: `src/ui/app.py`. Delete `HEADLINE_COLUMNS`, `STATUS_TEXT` and `_headline`; `main()` calls
  `results_panel.render_results`.
- Modify: `src/agent/nodes.py:280-300` (`run_warnings`), `src/ui/agent_service.py:38-115`
- Modify: `src/ui/presenters.py:32-57, 176-181` (label renames)
- Test: `tests/test_ui.py`, `tests/test_agent_service.py`

**Interfaces:**
- Consumes: Task 4 (`verdict`, `asked_got_rows`, `checks_line`, `run_number`, `run_caption`) and Task 3.
- Produces:
  - `nodes.non_convergence_note(state: DesignState) -> Optional[str]`;
  - `nodes.run_warnings(state: DesignState, include_non_convergence: bool = True) -> list[str]`;
  - `AgentRunView.non_convergence: Optional[str] = None`. `to_view` fills it, and `warnings` no longer contains it;
  - `results_panel.render_results(view: AgentRunView, outputs_root: Path, db_path: Path) -> None`;
  - `results_panel.render_summary(view: AgentRunView, number: Optional[int]) -> None`. Task 12 adds the Edit button
    beside the verdict here.

- [ ] **Step 1: Write the failing tests.**
  - In `tests/test_agent_service.py`, add `test_the_non_convergence_note_is_a_field_not_a_warning`. It uses the
    existing state builder of `test_a_final_sizing_failure_yields_a_view_without_a_design`, and asserts that
    `view.non_convergence.startswith("NON-CONVERGENCE")` and that `not any(w.startswith("NON-CONVERGENCE") for w in
    view.warnings)`.
  - In `tests/test_ui.py`, add these tests, which use `_show`:
    - `test_a_converged_run_opens_with_the_verdict_and_the_asked_got_table`. The view is `_viewer_view(run,
      tmp_path)` with `bom=run.bom`. Assert that a `success` element's value starts with `"✅ Works:"`; that a
      dataframe has the columns `["Row", "Asked", "Got"]`; that a caption starts with `"Checks: "`; that a caption
      is `"Run #1 · \`r1\`"`; and that `not at.metric`.
    - `test_a_refused_run_shows_the_sentence_fixes_and_technical_detail`. Build the same view as
      `_two_closing_options_app`, add a pipeline gate whose `failure_kind="mass_spiral"` and
      `non_convergence="NON-CONVERGENCE: sizing failed: spiral"`, and render it with `_show`. Assert that an error value starts with `"❌ ISR-Forge found no battery-electric quadplane"`; that a
      markdown contains `"Closest fixes: "`; that an expander is labelled `"Technical detail"`; and that no warning
      value starts with `"NON-CONVERGENCE"`.
    - `test_an_auto_to_hybrid_run_shows_the_chosen_marker_and_its_reason`. Build a view from `hybrid_sizing` (the
      Task 4 fixture) and assert `"series hybrid (petrol generator) · chosen: "` in the Got column.
  - Update the existing AppTest assertions this task breaks:
    - `test_app_runs_a_sizing_only_design_headlessly` (`tests/test_ui.py:163-164`): replace the two `at.metric`
      asserts with `any(s.value.startswith("✅ Works:") for s in at.success)` and `any(c.value.startswith("Checks:")
      for c in at.caption)`;
    - `test_app_designs_from_a_description_when_claude_is_configured` (`:189`): use the same "Works" or
      `"Does not pass"` verdict assertion in place of the MTOW metric;
    - `test_a_run_whose_final_sizing_failed_renders_without_design_tabs` (`:242-243`): the view moves its note to
      `non_convergence=` and adds a pipeline gate with `failure_kind="mass_spiral"`. Assert an error that starts
      with `"❌ ISR-Forge found no"`, assert that no error contains `"Sizing did not converge"`, and assert `not
      at.metric`;
    - `test_sizing_summary_has_headline_numbers` (`:73`): the key becomes `"Size class (US DoD group)"`.
- [ ] **Step 2: Run them and see them fail.** Run
  `$PYTEST tests/test_ui.py tests/test_agent_service.py -k "verdict or refused or hybrid or headlessly or final_sizing or headline or non_convergence or description_when"`.
  Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `render_summary` draws these in order:
    1. the Group 3 banner (`presenters.experimental_banner`);
    2. the verdict, with `st.success`, `st.warning` or `st.error` by kind;
    3. the bullets;
    4. the "Closest fixes: A, or B." markdown via `inline`, or `NONE_CLOSE` = "No single change closes it" when a
       refusal has no closing option;
    5. a "Technical detail" expander, holding `view.non_convergence` and each failed gate's raw `detail` (defanged);
    6. the Asked / Got `st.dataframe` with `hide_index=True`;
    7. the checks caption;
    8. the existing Payload / Avionics captions;
    9. `run_caption`.
  - The folder path moves to the top of the Files tab, as a caption `Files in \`{out_dir}\``.
  - Rename in `FIELD_LABELS`: `combat_radius_km` becomes "Range: radius from base (km)" and `group_constraint`
    becomes "Size class (US DoD group)". The Sizing table row "DoD group" becomes "Size class (US DoD group)".
  - `src/schemas/changes.FIELD_LABELS` and the report are not changed (non-goal).
  - The number comes from `run_number(st.session_state.get("runs", []), view.run_id)`.
- [ ] **Step 4: Run the tests and see them pass.** Run
  `$PYTEST tests/test_ui.py tests/test_ui_requirements.py tests/test_fabrication_ui.py tests/test_agent_service.py tests/test_agent.py`.
  Expected: PASS.
- [ ] **Step 5: Check the sizes.** Run `wc -l src/ui/app.py src/ui/results_panel.py`. Expected: both under 400.
- [ ] **Step 6: Commit.** `feat: open the results with a verdict and an asked-vs-got table`

> **STEP 1 BOUNDARY: shippable.** The page opens with the verdict and the Asked / Got table. Run
> `$PYTEST tests/test_run_facts.py tests/test_gate_text.py tests/test_results_summary.py tests/test_ui.py tests/test_ui_requirements.py tests/test_fabrication_ui.py tests/test_agent_service.py tests/test_agent.py tests/test_agent_propulsion.py tests/test_sizing.py tests/test_layout_golden.py`
> and confirm it is all green before starting Task 6.

---

# STEP 3: A single start path and readable progress (Tasks 6–9)

### Task 6: The step tracker and its wiring into the status box

**Files:**
- Create: `src/ui/progress.py`
- Modify: `src/pipeline.py:256, 259, 340, 395`. Move each string into a `Final` constant with the same text.
- Modify: `src/agent/nodes.py`
  - add `EXPLORING_MESSAGE`, `REPORT_MESSAGE` and `PDF_MESSAGE` constants;
  - move the `design_critic` `_tool` call to the first line of the node, with the message
    `f"design_critic: checking iteration {iteration}"`;
  - send the failed-gates list to `logger.info`.
- Modify: `src/ui/app.py` (`_execute`), `src/ui/design_loop.py` (`_rerun`)
- Test: `tests/test_progress.py`

**Interfaces:**
- Consumes: `pipeline.OPENVSP_WAIT_MESSAGE`, `AERO_CAD_MESSAGE`, `CAD_RESIZE_MESSAGE` and `SITL_MESSAGE`; the node
  names via `nodes.run_sizing.__name__` (and the same for the other nodes); `nodes.EXPLORING_MESSAGE`;
  `nodes.MAX_ITERATIONS`; Task 4's `VERDICT_LABELS`.
- Produces:
  ```python
  StepId = Literal["read", "size", "parts", "aero_cad", "check", "flight", "report"]
  STEP_LABELS: Final[dict[StepId, str]]   # spec table labels; "report": "finding fixes and writing the report"
  FIXES_LABEL: Final[str] = "finding the closest fixes"
  def plan_steps(described: bool, aero_cad: bool, sitl: bool) -> tuple[StepId, ...]
  def step_of(message: str) -> Optional[StepId]
  def format_elapsed(seconds: float) -> str                  # 4.2 -> "0:04", 75 -> "1:15"
  class StepTracker:                                         # the one mutable object (spec signature)
      def __init__(self, steps: tuple[StepId, ...], clock: Callable[[], float] = time.monotonic) -> None
      def on_message(self, message: str) -> Optional[str]    # the new label, or None to keep the current one
      def elapsed_s(self) -> float
  def finished_label(number: Optional[int], result: str, elapsed_s: float) -> str  # "Run #3: works · 0:02"
  def status_progress(status: Any, tracker: StepTracker, show_log: bool) -> Callable[[str], None]
  ```

- [ ] **Step 1: Write the failing tests.**

```python
def test_plan_totals_are_fixed_by_depth_and_input() -> None:
    assert len(plan_steps(False, False, False)) == 4 and len(plan_steps(False, True, True)) == 6
    assert len(plan_steps(False, True, False)) == 5 and len(plan_steps(True, False, False)) == 5

def test_labels_read_step_n_of_total_with_elapsed_time() -> None:
    times = iter([0.0, 4.2])
    t = StepTracker(plan_steps(False, False, False), clock=lambda: next(times))
    assert t.on_message("match_cots: selecting catalog components") == "Step 2 of 4: picking parts · 0:04"

def test_a_critic_loop_returns_to_sizing_with_the_attempt_count() -> None:
    t = StepTracker(plan_steps(False, False, False), clock=lambda: 9.0)
    for m in ("run_sizing (iteration 0, overrides none)", "match_cots: x", "design_critic: checking iteration 0"):
        t.on_message(m)
    assert t.on_message("run_sizing (iteration 1, overrides {...})") == (
        f"Step 1 of 4: sizing the aircraft (attempt 2 of up to {MAX_ITERATIONS + 1}) · 0:09")

def test_the_exploring_variant_is_labelled_closest_fixes() -> None:
    t = StepTracker(plan_steps(False, False, False), clock=lambda: 0.0)
    assert FIXES_LABEL in t.on_message(EXPLORING_MESSAGE)

def test_a_long_step_says_how_long_it_usually_takes() -> None:
    t = StepTracker(plan_steps(False, True, True), clock=lambda: 12.0)
    assert t.on_message(AERO_CAD_MESSAGE) == ("Step 3 of 6: building the 3D model and checking aerodynamics "
                                              "(usually a few minutes) · 0:12")

def test_tracker_survives_skips_loops_and_unknown_lines() -> None:  # Review Focus 3
    t = StepTracker(plan_steps(False, False, False), clock=lambda: 0.0)
    assert t.on_message("something new") is None
    assert t.on_message("design_critic: checking iteration 0").startswith("Step 3 of 4")  # skipped 1 and 2
    assert t.on_message(SITL_MESSAGE) is None                                          # not in a quick plan
    for _ in range(MAX_ITERATIONS + 5):
        label = t.on_message("run_sizing (iteration 9, overrides x)")
    assert f"attempt {MAX_ITERATIONS + 1} of up to {MAX_ITERATIONS + 1}" in label

@pytest.mark.parametrize("req", [G1_ELECTRIC_FW, REQ_FAILED], ids=["converges", "refused"])
def test_every_message_of_a_real_quick_run_maps_to_a_step(req, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(agent_service, "llm_problem", lambda: "no LLM")
    messages: list[str] = []
    agent_service.run(tmp_path / "o", tmp_path / "c.db", with_aero_cad=False, with_sitl=False,
                      progress=messages.append, requirements=req)
    assert messages and [m for m in messages if step_of(m) is None] == []

def test_full_run_messages_map_to_their_steps() -> None:
    assert [step_of(m) for m in (OPENVSP_WAIT_MESSAGE, AERO_CAD_MESSAGE, CAD_RESIZE_MESSAGE, SITL_MESSAGE)] == [
        "aero_cad", "aero_cad", "aero_cad", "flight"]

def test_finished_label_and_the_status_writer() -> None:
    assert finished_label(3, "works", 2.4) == "Run #3: works · 0:02"
    status = SimpleNamespace(labels=[], lines=[])
    status.update = lambda **kw: status.labels.append(kw["label"])
    status.write = status.lines.append
    write = status_progress(status, StepTracker(plan_steps(False, False, False), clock=lambda: 0.0), show_log=False)
    write("match_cots: x"); write("unmapped raw line")
    assert status.lines == ["Step 2 of 4: picking parts · 0:00"] and status.labels == status.lines
```

- [ ] **Step 2: Run them and see them fail.** Run `$PYTEST tests/test_progress.py`. Expected: FAIL,
  ModuleNotFoundError.
- [ ] **Step 3: Implement.**
  - `step_of` uses `STEP_PREFIXES: Final[tuple[tuple[str, StepId], ...]]`, built from the node `__name__`s and the
    pipeline constants. It never holds retyped literals.
  - Every `run_sizing` message after the first adds one attempt, capped at `MAX_ITERATIONS + 1`. The "(attempt n of
    up to …)" suffix shows only from attempt 2 on.
  - A message whose step is not in the plan returns None.
  - `status_progress` logs every raw line at debug level. It writes the raw line to the box only when `show_log` is on.
    On a new label, it calls `status.update(label=...)` and then `status.write(label)`.
  - In `_execute`, build the tracker from `plan_steps(bool(prompt), do_aero, do_sitl)`. On completion the status
    label is `finished_label(number, VERDICT_LABELS[verdict(view).kind].lower(), tracker.elapsed_s())`.
  - `_rerun` does the same, with `described=False`.
  - Until Task 8 adds the "show technical log" checkbox, read `show_log` with `st.session_state.get("show_log",
    False)`.
- [ ] **Step 4: Run the tests and see them pass.** Run
  `$PYTEST tests/test_progress.py tests/test_agent.py tests/test_ui.py -k "progress or app_runs or critic or rerun"`.
  Expected: PASS.
- [ ] **Step 5: Commit.** `feat: readable step-by-step progress with elapsed time`

### Task 7: Examples load exactly (the Jetson fix)

**Files:**
- Modify: `src/ui/presenters.py:61-63`
  - delete `NEW_DESIGN_HARDWARE`;
  - keep `HARDWARE_KEYS`, which `tests/test_ui.py:396` uses;
  - add `COMPANION_CUBE_KEY` (moved from `app.py:56`) and `form_widget_values`.
- Modify: `src/ui/app.py:70-84` (`_load_preset`, `_init_state`)
- Test: `tests/test_ui.py`, `tests/test_ui_requirements.py`

**Interfaces:**
- Produces: `presenters.form_widget_values(req: OperationalRequirements) -> dict[str, Any]`. It returns
  `form_defaults(req)` plus `{COMPANION_CUBE_KEY: req.companion_computer}`. Task 11 reuses it.

- [ ] **Step 1: Write the failing tests and update the ones this task breaks.**
  - In `tests/test_ui.py`, replace `test_preset_change_keeps_avionics_choice` (`:888`) with
    `test_preset_loads_the_examples_own_avionics`. It ticks the Jetson, picks `list(EXAMPLE_MISSIONS)[1]`, and asserts
    that `session_state["companion_computer"] is False`, that `checkbox(key="companion_computer_cube").value is
    False`, and that `selectbox(key="flight_controller").value == EXAMPLE_MISSIONS[...].flight_controller`.
  - Replace `test_avionics_inputs_default_to_cube_with_jetson` (`:864`) with
    `test_avionics_inputs_start_from_the_first_example`. The box value is
    `next(iter(EXAMPLE_MISSIONS.values())).companion_computer` (False), and the box is not disabled.
  - Add to `tests/test_ui_requirements.py`:

```python
G1_VTAIL_REFERENCE_MTOW_KG: Final[float] = 4.857  # the G1 V-tail example as sized by size_as_built (no Jetson)

def test_vtail_example_from_the_picker_sizes_to_its_reference_mtow(tmp_path, monkeypatch) -> None:
    at = _app(tmp_path, monkeypatch)
    at.selectbox(key="preset").set_value(VTAIL_PRESET)
    at.run()
    at.button(key="submit").click()
    at.run()
    assert not at.exception
    view = at.session_state["last_run"]
    assert view.requirements == EXAMPLE_MISSIONS[VTAIL_PRESET]
    assert view.sizing.mtow_kg == pytest.approx(G1_VTAIL_REFERENCE_MTOW_KG, abs=1e-3)
```

- [ ] **Step 2: Run them and see them fail.** Run
  `$PYTEST tests/test_ui_requirements.py::test_vtail_example_from_the_picker_sizes_to_its_reference_mtow tests/test_ui.py -k "preset or avionics_inputs"`.
  Expected: FAIL. The MTOW is about 7.04 kg, and the Jetson stays ticked.
- [ ] **Step 3: Implement.** `_load_preset` writes every `form_widget_values` item. `_init_state` drops the
  `NEW_DESIGN_HARDWARE` loop.
- [ ] **Step 4: Run the tests and see them pass.** Run the same command. Expected: PASS.
- [ ] **Step 5: Commit.** `fix: an example loads every input, its avionics included`

### Task 8: One start path: example, tabs, run depth, Advanced

**Files:**
- Create: `src/ui/run_depth.py`, `src/ui/requirements_form.py` (moved from `app.py:119-228`), `src/ui/start_panel.py`
- Modify: `src/ui/app.py`. `main()` becomes: `_init_state`, `start_panel.render_start()`, the pending run, the
  history, the results.
- Modify: `src/ui/assumptions_panel.py:96-110` and `src/ui/fabrication_panel.py:347-359`. Each `render_*` draws into
  the current container without its own `st.expander`.
- Modify: `src/ui/chat_panel.py:39` (`NO_LLM_CAPTION`)
- Test: `tests/test_run_depth.py`, `tests/test_ui.py`, `tests/test_ui_requirements.py`, `tests/test_fabrication_ui.py`

**Interfaces:**
- Produces:
  ```python
  # run_depth.py
  RunDepth = Literal["quick", "full_no_flight", "full"]
  RUN_DEPTH_KEY: Final = "run_depth"; SKIP_FLIGHT_KEY: Final = "skip_flight"; SHOW_LOG_KEY: Final = "show_log"
  DEPTH_CHOICES: Final[tuple[str, ...]] = ("quick", "full")
  DEPTH_LABELS: Final[dict[str, str]] = {"quick": "Quick check (seconds)",
                                         "full": "Full design with simulated flight (minutes)"}
  RESULT_DEPTH_LABELS: Final[dict[RunDepth, str]] = {"quick": "Quick", "full_no_flight": "Full, no flight", "full": "Full"}
  def stage_flags(depth: str, skip_flight: bool, aero_available: bool, sitl_available: bool) -> tuple[bool, bool]
  def apply_depth() -> None   # on_change: writes the with_aero_cad / with_sitl session keys from the two controls
  # start_panel.py
  PENDING_DESCRIPTION_KEY: Final = "pending_description"
  def render_start() -> None
  # requirements_form.py
  def requirements_box() -> None   # the @st.fragment box (no Design button inside any more)
  ```

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_run_depth.py`:
    - `test_stage_flags_map_depth_and_skip`. `("quick", False, True, True)` gives `(False, False)`;
      `("full", False, True, True)` gives `(True, True)`; `("full", True, True, True)` gives `(True, False)`; and
      `("full", False, False, False)` gives `(False, False)`.
  - `tests/test_ui_requirements.py`: replace `test_requirements_box_is_not_a_form` with
    `test_the_page_offers_one_start_path`. It asserts:
    - `at.selectbox(key="preset").label == "Start from an example"`;
    - `[t.label for t in at.tabs][:2] == ["Fill in the requirements", "Describe it in words"]`;
    - `at.radio(key="run_depth").options == ["Quick check (seconds)", "Full design with simulated flight (minutes)"]`;
    - an expander labelled `"Advanced"` exists;
    - the checkboxes `skip_flight` and `show_log` exist;
    - `{"Payload", "Mission", "Envelope", "Avionics"} <= set(subheaders)`.
  - Add `test_the_depth_radio_is_greyed_on_the_host_with_the_docker_hint`. When `not pipeline.aero_cad_available()`,
    `at.radio(key="run_depth").disabled` and `"docker compose up ui" in at.radio(key="run_depth").help`.
  - Add `test_the_no_llm_note_shows_once_and_the_chat_points_to_it`. Use `_form_app_with(..., REQ_FAILED, llm=None)`.
    Exactly one element across `at.caption` and `at.info` contains `NO_LLM_PROBLEM`. A caption equals
    `"The design chat needs an LLM (see Describe it in words)"`.
  - Update every assertion this task breaks. Replace each
    `if not at.checkbox(key="with_aero_cad").disabled: at.checkbox(key="with_aero_cad").uncheck()` with a helper
    `_quick(at)`, which sets `at.radio(key="run_depth").set_value("quick")` when the radio is enabled (`at.radio`
    takes the option value). The places are:
    - `tests/test_ui.py:155-160`. The `with_sitl` assert becomes
      `at.radio(key="run_depth").disabled == (not pipeline.aero_cad_available())`;
    - `tests/test_ui.py:183-184, 300-301, 393-394`;
    - `tests/test_ui_requirements.py:96-97, 123-124`;
    - `tests/test_fabrication_ui.py:62-66`, renamed `test_kit_settings_tab_sits_after_design_assumptions`. Inside
      the "Advanced" expander, the tab labels are `["Design assumptions", "Laser kit settings", "Run options"]`.
- [ ] **Step 2: Run them and see them fail.** Run
  `$PYTEST tests/test_run_depth.py tests/test_ui_requirements.py -k "start_path or greyed or depth" tests/test_ui.py -k "no_llm_note"`.
  Expected: FAIL.
- [ ] **Step 3: Implement.** `render_start` draws, in order:
  1. the title and the caption "Design a Group 1–3 ISR drone from what the mission needs.";
  2. the preset selectbox, labelled "Start from an example";
  3. `st.tabs(["Fill in the requirements", "Describe it in words"])`. The first tab holds `requirements_box()`. The
     second holds the text area, the `_llm_info` caption, the no-LLM caption (once), and a "Design from description"
     button (`key="submit_prompt"`) that sets `PENDING_DESCRIPTION_KEY`;
  4. the `st.radio("How thorough?", DEPTH_CHOICES, key=RUN_DEPTH_KEY, format_func=DEPTH_LABELS.get, on_change=apply_depth, disabled=not aero, help=...)`;
  5. `st.expander("Advanced", expanded=False)` around three tabs: "Design assumptions", "Laser kit settings", and
     "Run options". Run options holds the `skip_flight` checkbox ("skip the simulated flight", `on_change=apply_depth`,
     disabled unless SITL is available) and the `show_log` checkbox ("show technical log");
  6. `st.button("Design aircraft", type="primary", key="submit", help=...)`, which sets `PENDING_DESIGN_KEY`.

  `main()` runs a pending description or a pending form after `render_start()`. `_init_state` sets
  `run_depth="full"` when OpenVSP is available and `"quick"` otherwise, sets `skip_flight` to `not sitl_available()`,
  then calls `apply_depth()`. `NO_LLM_CAPTION` becomes "The design chat needs an LLM (see Describe it in words)".
- [ ] **Step 4: Run the tests and see them pass.** Run
  `$PYTEST tests/test_run_depth.py tests/test_ui.py tests/test_ui_requirements.py tests/test_fabrication_ui.py`.
  Expected: PASS.
- [ ] **Step 5: Check the sizes.** Run `wc -l src/ui/*.py`. Expected: every new module under 400 and `app.py` under 250.
- [ ] **Step 6: Commit.** `feat: one start path with a run-depth choice and an Advanced section`

### Task 9: Tooltips on every input, and plain wording for unchecked options

**Files:**
- Create: `src/ui/field_help.py`. It holds `FIELD_HELP`, absorbing `app.HAND_LAUNCH_HELP` and the inline `help=`
  strings of `requirements_form.py`.
- Modify: `src/ui/requirements_form.py` (every `number_input` and `selectbox` takes `help=FIELD_HELP[key]`),
  `src/ui/presenters.py` (the ISA label)
- Modify: `src/ui/design_loop.py:117-199` (`_tried_row`, `checked_text`, `_option_cards`)
- Test: `tests/test_ui.py`

**Interfaces:**
- Produces:
  - `field_help.FIELD_HELP: Final[dict[str, str]]`;
  - `field_help.SELECT_FIELDS: Final[tuple[str, ...]] = ("payload_model", "airframe_topology", "airframe_layout",
    "launch_method", "propulsion_type", "group_constraint", "wing_material", "flight_controller")`;
  - `design_loop.NOT_CHECKED_TEXT: Final = "not checked (ran out of time)"`.

- [ ] **Step 1: Write the failing tests.**

```python
def test_every_number_field_and_select_has_help() -> None:
    keys = {key for fields in presenters.NUMBER_FIELDS.values() for key, *_ in fields} | set(SELECT_FIELDS)
    assert {k for k in keys if not FIELD_HELP.get(k, "").strip()} == set()
    assert presenters.FIELD_LABELS["isa_temperature_offset_c"] == "Day temperature vs standard (°C)"
    assert "15 °C at sea level" in FIELD_HELP["isa_temperature_offset_c"]

def test_the_drawn_inputs_carry_their_help(tmp_path, monkeypatch) -> None:
    at = _llm_app(tmp_path, monkeypatch)
    assert at.number_input(key="endurance_hours").help == FIELD_HELP["endurance_hours"]
    assert at.selectbox(key="propulsion_type").help == FIELD_HELP["propulsion_type"]

def test_an_option_the_explorer_never_evaluated_reads_not_checked(tmp_path, monkeypatch) -> None:
    result = {"closes": False, "mtow_kg": None, "dod_group": None, "reason": TIME_BUDGET_REASON}
    options = ({"lever": "endurance", "change": _change_json("endurance", endurance_hours=5.0), "result": result,
                "relative_change": 0.0, "closes": False, "mtow_saved_kg": None, "group_drop": False},)
    view = agent_service.AgentRunView("not_converged", run_id="r1", out_dir=tmp_path, requirements=REQ_FAILED,
                                      explorer_mode="closure", options=options)
    texts = [m.value for m in _show(tmp_path, monkeypatch, view).markdown]
    assert any(NOT_CHECKED_TEXT in t and "tried" not in t for t in texts)
    assert not any(TIME_BUDGET_REASON in t for t in texts)
```

- [ ] **Step 2: Run them and see them fail.** Run `$PYTEST tests/test_ui.py -k "help or not_checked"`. Expected: FAIL.
- [ ] **Step 3: Implement.** Write one line per field, with values the examples use. Two examples are pinned by the
  spec:
  - endurance: "Hours on station. Examples: 1–3 h electric, 12 h hybrid.";
  - ISA offset: "0 = standard day (15 °C at sea level); +20 = a hot day.".

  An unevaluated option renders as `f"{label} {new}: {NOT_CHECKED_TEXT}"` for each describe row, and `checked_text`
  returns `NOT_CHECKED_TEXT`.
- [ ] **Step 4: Run the tests and see them pass.** Run `$PYTEST tests/test_ui.py tests/test_ui_requirements.py`.
  Expected: PASS.
- [ ] **Step 5: Commit.** `feat: tooltips on every requirement and plain wording for unchecked options`

> **STEP 3 BOUNDARY: shippable.** There is one start path, every input has a tooltip, progress reads "Step n of N",
> and the examples load exactly. Run
> `$PYTEST tests/test_progress.py tests/test_run_depth.py tests/test_ui.py tests/test_ui_requirements.py tests/test_fabrication_ui.py tests/test_agent.py tests/test_agent_service.py`
> and confirm it is all green before starting Task 10.

---

# STEP 2: Change one thing and compare runs (Tasks 10–13)

### Task 10: A re-run inherits the parent's depth and kit settings

**Files:**
- Modify: `src/ui/run_depth.py` (add `run_depth_of`, `depth_widget_values`)
- Modify: `src/ui/design_loop.py:308-343`. Delete `_kit_settings_or_stop`. `_rerun` passes the parent's depth flags
  and `fabrication=view.fabrication`.
- Test: `tests/test_run_depth.py`, `tests/test_ui.py`, `tests/test_fabrication_ui.py`

**Interfaces:**
- Produces:
  - `run_depth.run_depth_of(view: AgentRunView) -> RunDepth`. `view.cad is None` gives quick; CAD without `fcs` gives
    full_no_flight; both give full;
  - `run_depth.depth_flags(depth: RunDepth) -> tuple[bool, bool]`;
  - `run_depth.depth_widget_values(depth: RunDepth) -> dict[str, Any]`. quick gives `{run_depth: "quick",
    skip_flight: False}`, full_no_flight gives `{"full", True}`, and full gives `{"full", False}`.

- [ ] **Step 1: Write the failing tests and update the ones this task breaks.**
  - `tests/test_run_depth.py`: add `test_run_depth_of_reads_cad_and_flight` and `test_depth_widget_values_round_trip`.
    The second asserts that `stage_flags(**...)` of each `depth_widget_values(d)` equals `depth_flags(d)` when both
    tools are available.
  - `tests/test_ui.py:518`: rename `test_rerun_uses_the_stage_checkboxes_at_click_time` to
    `test_rerun_uses_the_parents_depth_not_the_controls`. Set `at.session_state["run_depth"] = "full"`, click Re-run,
    and assert that `seen["with_aero_cad"] is False`, `seen["with_sitl"] is False`, and `seen["fabrication"] ==
    at.session_state["last_run"].fabrication`.
  - `tests/test_fabrication_ui.py:442`: rename `test_a_rerun_uses_the_panels_edited_settings` to
    `test_a_rerun_uses_the_parents_kit_settings_not_the_panels`, and assert `calls[0]["fabrication"] ==
    DEFAULT_FABRICATION`.
  - `tests/test_fabrication_ui.py:451`: rename `test_invalid_panel_settings_block_a_rerun` to
    `test_invalid_panel_settings_do_not_block_a_rerun`, and assert `len(calls) == 1`.
  - `test_a_rerun_with_edited_settings_says_so` stays: older lineage records still carry `fabrication_changes`.
- [ ] **Step 2: Run them and see them fail.** Run
  `$PYTEST tests/test_run_depth.py tests/test_ui.py -k "parents_depth" tests/test_fabrication_ui.py -k rerun`.
  Expected: FAIL.
- [ ] **Step 3: Implement.** `_rerun` calls `agent_service.rerun(..., with_aero_cad=a, with_sitl=s,
  fabrication=view.fabrication)`, where `a, s = depth_flags(run_depth_of(view))`.
- [ ] **Step 4: Run the tests and see them pass.** Same command. Expected: PASS.
- [ ] **Step 5: Commit.** `feat: a re-run keeps its parent's run depth and kit settings`

### Task 11: The form always shows the inputs of the run on screen

**Files:**
- Create: `src/ui/form_sync.py`
- Modify: `src/ui/assumptions_panel.py` (add `restore`)
- Modify: `src/ui/design_loop.py:55-98` (`record_run`, `_open` call `form_sync.load_inputs`)
- Modify: `src/ui/app.py` (call `form_sync.apply_pending_inputs()` first in `main()`, before any widget)
- Modify: `src/ui/requirements_form.py` (show the `inputs_caption()` at the top of the box)
- Test: `tests/test_ui.py`

**Interfaces:**
- Consumes: `presenters.form_widget_values` (Task 7), `run_depth.depth_widget_values` and `run_depth_of` (Task 10),
  `fabrication_panel.restore`, `results_summary.run_number`.
- Produces:
  - `assumptions_panel.restore(assumptions: DesignAssumptions) -> None`. It sets every `assume_<field>` key, and is
    called only before widgets are drawn;
  - `form_sync.INPUTS_OF_KEY: Final = "inputs_of_run"`: the run id whose inputs the form shows, or None after an
    example pick;
  - `form_sync.PENDING_INPUTS_KEY: Final = "pending_inputs"`;
  - `form_sync.load_inputs(view: AgentRunView) -> bool`. It queues the view's inputs and returns True when it
    queued them. It does nothing (returns False) for a view without `has_design` or without `requirements`;
  - `form_sync.apply_pending_inputs() -> None`. It writes the form keys, the depth keys, `apply_depth()`, the
    assumptions and `INPUTS_OF_KEY`;
  - `form_sync.inputs_caption() -> Optional[str]`, for example "Inputs of run #3".

- [ ] **Step 1: Write the failing tests and update the one this task breaks.**
  - `test_open_fills_the_form_and_the_depth_controls`. Run G1 via `_form_app_with`. Set `endurance_hours` to 1.0 and
    run again. Click `open_run_<first>`. Assert that `number_input(key="endurance_hours").value == 2.0`, that
    `radio(key="run_depth").value == "quick"`, and that a caption equals `"Inputs of run #1"`.
  - `test_a_finished_description_run_fills_the_form`. Use `_show` with a converged view whose requirements are
    `G1_VTAIL_PUSHER_FW`. Assert that `selectbox(key="airframe_layout").value == VTAIL` and that
    `text_input(key="mission_name").value == G1_VTAIL_PUSHER_FW.mission_name`.
  - `test_an_error_view_never_overwrites_the_form` (Review Focus 5). Type a mission name, `_show` an `"error"` view,
    and assert the typed name is kept and no "Inputs of run" caption shows.
  - Update `test_reopening_a_run_shows_its_own_assumptions` (`tests/test_ui.py:422`). After Open, the panel shows the
    opened run's 200, not the designer's 300, because the spec says Open loads its design assumptions. Rename it
    `test_reopening_a_run_loads_its_own_assumptions`.
  - Picking an example clears `INPUTS_OF_KEY`: add that assertion to `test_preset_loads_the_examples_own_avionics`.
- [ ] **Step 2: Run them and see them fail.** Run
  `$PYTEST tests/test_ui.py -k "fills_the_form or overwrites or reopening or preset_loads"`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `record_run` calls `load_inputs(view)` and `st.rerun()` when that, or the kit restore, queued anything. It keeps
    the existing rerun comment.
  - `_open` calls `load_inputs`. It is an on_click callback, so the rerun that follows applies the queued inputs.
  - `_load_preset` sets `INPUTS_OF_KEY` to None.
- [ ] **Step 4: Run the tests and see them pass.** Run
  `$PYTEST tests/test_ui.py tests/test_ui_requirements.py tests/test_fabrication_ui.py`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat: the form follows the run on screen (open, finish, description)`

### Task 12: Edit and re-run

**Files:**
- Create: `src/ui/edit_panel.py`
- Modify: `src/ui/design_loop.py:319-360`. For `source == "manual"`, `render_review_panel` delegates the title,
  caption and rows to `edit_panel.render_edit_rows`, and `_rerun` builds the change with `edit_panel.manual_change`.
- Modify: `src/ui/results_panel.py` (`render_summary`: a `st.button("Edit and re-run", key="edit_rerun",
  on_click=edit_panel.open_edit, args=(view,))` beside the verdict, when `view.requirements` and `view.run_id` are set)
- Test: `tests/test_edit_panel.py`, `tests/test_ui.py`

**Interfaces:**
- Consumes: `design_loop.REVIEW_PREFIX`, `PENDING_KEY`, `_review_key`, and `_fill_review_payload` (which keeps
  working because the payload keys exist); `run_depth.run_depth_of` and `RESULT_DEPTH_LABELS`;
  `results_summary.run_number`.
- Produces:
  - `edit_panel.EDITABLE_FIELDS: Final[tuple[str, ...]] = tuple(RequirementChanges.model_fields)`;
  - `edit_panel.edit_values(view: AgentRunView) -> dict[str, Any]`. It holds each editable field's run value. Hand
    limits that are None take `HAND_LAUNCH_DEFAULTS`. `group_constraint` is left out when it is None;
  - `edit_panel.manual_change(view: AgentRunView, values: Mapping[str, Any]) -> ChangeSet`. It keeps only the fields
    that differ from the run (hand limits within `HAND_LIMIT_FORM_TOLERANCE` of the default count as unchanged). Its
    label is `"; ".join(f"{l} {o} → {n}" ...)` from `ChangeSet.describe`, cut to `LABEL_MAX_LEN`. `_rerun` passes
    it to `agent_service.rerun` with `source="manual"`;
  - `edit_panel.open_edit(view: AgentRunView) -> None`, an on_click callback. It clears the `review_` keys, seeds
    `review_requirements_<field>` from `edit_values`, and sets `PENDING_KEY` to `(template, "manual")`;
  - `edit_panel.render_edit_rows(view: AgentRunView) -> None`.

- [ ] **Step 1: Write the failing tests.**

```python
def test_edit_values_cover_every_requirement_field(run_view) -> None:
    values = edit_values(run_view)
    assert set(EDITABLE_FIELDS) - set(values) == {"group_constraint"}  # G1 runs with an auto size class
    assert values["endurance_hours"] == 2.0

def test_manual_change_keeps_only_the_edited_fields(run_view) -> None:
    change = manual_change(run_view, {**edit_values(run_view), "endurance_hours": 8.0})
    assert change.requirements.model_dump(exclude_none=True) == {"endurance_hours": 8.0}
    assert change.label == "Endurance (h) 2 → 8"

def test_manual_change_ignores_unedited_hand_limits_and_auto_group(run_view) -> None:  # Review Focus 4
    assert manual_change(run_view, edit_values(run_view)).is_empty()
```

  AppTest round trip in `tests/test_ui.py`:

```python
def test_edit_and_rerun_round_trip(tmp_path, monkeypatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.button(key="edit_rerun").click(); at.run()
    assert any(s.value == "Edit run #1 and re-run" for s in at.subheader)
    assert any("at its depth (Quick)" in c.value and "with its kit settings" in c.value for c in at.caption)
    at.number_input(key="review_requirements_endurance_hours").set_value(1.5); at.run()
    at.button(key="rerun").click(); at.run()
    assert not at.exception
    view = at.session_state["last_run"]
    assert view.lineage.change_source == "manual" and view.requirements.endurance_hours == 1.5
    assert at.number_input(key="endurance_hours").value == 1.5      # the form follows (Task 11)

def test_an_edit_that_changes_nothing_is_refused(tmp_path, monkeypatch) -> None:
    at = _form_app_with(tmp_path, monkeypatch, G1_ELECTRIC_FW)
    at.button(key="edit_rerun").click(); at.run()
    at.button(key="rerun").click(); at.run()
    assert any("does not change anything" in e.value for e in at.error)
    assert len(list((tmp_path / "outputs").glob("*/run_summary.json"))) == 1
```

- [ ] **Step 2: Run them and see them fail.** Run
  `$PYTEST tests/test_edit_panel.py tests/test_ui.py -k "edit"`. Expected: FAIL.
- [ ] **Step 3: Implement.** The manual panel is drawn as follows:
  - the subheader `f"Edit run #{n} and re-run"`;
  - the caption `f"Applies to a new run based on #{n}, at its depth ({RESULT_DEPTH_LABELS[d]}) and with its kit settings."`.
    When the run's size class is auto, add " Size class is auto; change it in the form.";
  - changed fields first, as "old → new" rows using the `_review_rows` style;
  - then `st.expander("All inputs")`, holding the unchanged fields compactly in a three-column grid;
  - the Re-run and Cancel buttons, unchanged.
- [ ] **Step 4: Run the tests and see them pass.** Run
  `$PYTEST tests/test_edit_panel.py tests/test_ui.py tests/test_fabrication_ui.py`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat: edit any input of a run and re-run it`

### Task 13: The history becomes a comparison table

**Files:**
- Create: `src/ui/history.py`. Move `render_history` and `_change_label` out of `src/ui/design_loop.py:363-380`.
- Modify: `src/ui/app.py` (`_execute` records a `RunOrigin`), `src/ui/design_loop.py` (`record_run` takes an optional
  origin)
- Test: `tests/test_history.py`, `tests/test_ui.py`

**Interfaces:**
- Consumes: `change_format.change_text`, `results_summary.verdict`, `VERDICT_LABELS` and `time_on_station_text`,
  `run_depth.run_depth_of` and `RESULT_DEPTH_LABELS`, `cost_presenters.total_text`, and `form_sync.INPUTS_OF_KEY`.
- Produces:
  ```python
  @dataclass(frozen=True)
  class RunOrigin:
      kind: Literal["form", "description", "rerun"]
      form_parent_run_id: Optional[str] = None   # the run whose inputs the form showed when Design was pressed
  ORIGINS_KEY: Final = "run_origins"              # session: dict[run_id, RunOrigin]
  SOURCE_WORDS: Final[dict[str, str]] = {"option": "option", "chat": "chat", "manual": "edited"}
  EMPTY_CELL: Final = "–"
  def requirements_diff(old: OperationalRequirements, new: OperationalRequirements) -> tuple[tuple[str, str, str], ...]
  def history_rows(runs: Sequence[AgentRunView], origins: Mapping[str, RunOrigin]) -> list[dict[str, str]]
  # columns "#", "Change (from run)", "Depth", "Result", "Weight", "Time on station", "Cost"
  def render_history() -> None   # one row of columns per run, an Open button keyed open_run_{run_id}
  ```

- [ ] **Step 1: Write the failing tests.**

```python
def test_requirements_diff_uses_form_labels() -> None:
    new = G1_ELECTRIC_FW.model_copy(update={"endurance_hours": 8.0})
    assert requirements_diff(G1_ELECTRIC_FW, new) == (("Endurance (h)", "2", "8"),)

def test_history_rows_compare_each_run_with_its_own_parent(run_view, hybrid_view) -> None:
    change = ChangeSet.model_validate({"label": "x", "requirements": {"endurance_hours": 8.0},
                                       "assumptions": {}, "knobs": {}})
    child = replace(hybrid_view, run_id="b", lineage=RunLineage(parent_run_id="a", change_set=change,
                                                                change_source="manual"))
    rows = history_rows([replace(run_view, run_id="a"), child], {})
    assert rows[0]["Change (from run)"] == "first run" and rows[0]["#"] == "1"
    assert rows[1]["Change (from run)"] == "Endurance (h) 2 → 8 (from #1, edited)"
    assert rows[1]["Depth"] == "Quick" and rows[1]["Result"] == "Works"
    assert rows[1]["Weight"].endswith(" kg") and rows[1]["Time on station"].endswith("reserve")

def test_a_form_run_reads_its_diff_against_the_inputs_it_started_from(run_view) -> None:
    second = replace(run_view, run_id="b", requirements=run_view.requirements.model_copy(
        update={"combat_radius_km": 30.0}))
    rows = history_rows([replace(run_view, run_id="a"), second], {"b": RunOrigin("form", "a")})
    assert rows[1]["Change (from run)"] == "form: Range: radius from base (km) 15 → 30 (from #1)"

def test_history_rows_read_plainly_for_odd_runs(run_view, refused_view) -> None:  # Review Focus 5
    orphan = replace(run_view, run_id="c", lineage=RunLineage(parent_run_id="gone", change_set=EMPTY_CHANGE,
                                                              change_source="option"))
    rows = history_rows([refused_view, orphan], {"r1": RunOrigin("description")})
    assert rows[0]["Change (from run)"] == "from description" and rows[0]["Weight"] == EMPTY_CELL
    assert "gone" in rows[1]["Change (from run)"] and rows[1]["Result"] == "Works"
```

  The AppTest `test_history_table_compares_runs` (`tests/test_ui.py`) works like this. Run G1 with `_form_app_with`,
  set the endurance to 1.5 and Design again. Assert that the labels in the history row of `at.markdown` or
  `at.dataframe` include `"form: Endurance (h) 2 → 1.5 (from #1)"`, and that `len([b for b in at.button if
  b.key.startswith("open_run_")]) == 2`. That button count is also what
  `test_failed_design_offers_cards_and_a_linked_rerun` keeps asserting.
- [ ] **Step 2: Run them and see them fail.** Run
  `$PYTEST tests/test_history.py tests/test_ui.py -k "history"`. Expected: FAIL.
- [ ] **Step 3: Implement.** Map each run to its "Change (from run)" text:
  - the first run: "first run";
  - a lineage run: `change_text(lineage.change_set, parent, plain=True)`, followed by
    `f" (from #{k}, {SOURCE_WORDS[src]})"`. When the parent is missing from `runs`, write
    `f"{label} (from run {parent_id}, {src})"` instead;
  - a form run with a parent: `"form: " + "; ".join(...)` and `f" (from #{k})"`. With no differences it reads
    `"form: no change (from #k)"`. Without a parent it reads "form: example inputs";
  - a description run: "from description".

  Format a diff value with `f"{v:g}"` for numbers, and use `str` otherwise. `render_history` keeps its expander,
  "Design history", with `expanded=len(runs) > 1`. It draws a header row and then one row of `st.columns` per run. The
  text cells use `inline`, and the last cell holds the Open button.
- [ ] **Step 4: Run the tests and see them pass.** Run
  `$PYTEST tests/test_history.py tests/test_ui.py tests/test_fabrication_ui.py`. Expected: PASS.
- [ ] **Step 5: Check the sizes.** Run `wc -l src/ui/*.py`. Expected: `design_loop.py` 400 lines or fewer, and every
  new module under 400.
- [ ] **Step 6: Commit.** `feat: a design history table that compares runs`

> **STEP 2 BOUNDARY: shippable.** Edit and re-run works, the history compares runs, and Open restores a run's inputs.
> Run
> `$PYTEST tests/test_history.py tests/test_edit_panel.py tests/test_run_depth.py tests/test_results_summary.py tests/test_ui.py tests/test_ui_requirements.py tests/test_fabrication_ui.py tests/test_agent_service.py`
> and confirm it is all green before starting Task 14.

---

### Task 14: Final verification: both full suites and a UI walk-through

**Files:**
- No product changes, unless a check below fails. A failure is fixed in its owning task's files and committed as
  `fix: …`.
- Screenshots go to `outputs/ui-walkthrough/`, which is gitignored and never committed.

- [ ] **Step 1: Run the full host suite** in the background (about 65 min). Run `$PYTEST`. Expected: every test
  passes, with the existing Docker-only skips.
- [ ] **Step 2: Run the full Docker suite** (about 2.5 h). Run
  `docker run --rm -v "$PWD":/app -w /app isr-forge:latest python -m pytest -q -p no:cacheprovider`. Expected: every
  test passes, `tests/test_layout_golden.py` included.
- [ ] **Step 3: Start the app in Docker on port 8503.**
  ```bash
  docker run --rm -d --name isr-forge-ui-check -p 127.0.0.1:8503:8501 -v "$PWD":/app -w /app \
    -e ISR_FORGE_OUTPUTS=/app/outputs/ui-walkthrough/runs isr-forge:latest streamlit run src/ui/app.py \
    --server.address=0.0.0.0 --server.port=8501 --server.headless=true --browser.gatherUsageStats=false
  ```
  Wait until `curl -s localhost:8503/_stcore/health` prints `ok`.
- [ ] **Step 4: Walk through the screens with Playwright** (not the Chrome extension). Use a 1440×900 viewport and
  take full-page screenshots. Compare each against the spec mockup named, and note every mismatch in the report.
  1. `01-start.png`. The top of the page. Check against the Step 3 "Screen": the example picker, the two tabs, a ⓘ on
     the number fields, "How thorough?", a collapsed Advanced section, and Design aircraft.
  2. `02-progress-full.png`. Pick the G1 V-tail example, choose Full, and press Design. Take the shot while it runs.
     The label reads "Step n of 6: … · m:ss".
  3. `03-verdict-converged.png`. Check against the Step 1 "Screen" (converged): the ✅ line, the Asked / Got table,
     the Checks line, and "Run #1 · `id`". The MTOW is about 4.857 kg, and no Jetson is listed.
  4. `04-hybrid-chosen.png`. Use the G2 electric quadplane example with Propulsion set to auto, Endurance 8 h, and a
     quick check. The Propulsion row reads "series hybrid (petrol generator) · chosen: …".
  5. `05-refusal.png`. Run the REQ_FAILED inputs (electric quadplane, 5 kg, 6 h, 100 km, 30 m/s, 13 m/s stall) as a
     quick check. Check against the refusal mockup: the ❌ sentence, "Closest fixes", the cards below, and a
     collapsed "Technical detail".
  6. `06-edit-panel.png`. Press Edit and re-run on run #1 and change the endurance. The panel reads "Edit run #1 and
     re-run", with the depth caption and "All inputs".
  7. `07-history.png`. After the re-run, check against the Step 2 history mockup: the columns, "(from #1, edited)",
     and the Open buttons.
  8. `08-open-restores.png`. Press Open on run #1. The form shows run #1's inputs, the caption "Inputs of run #1", and
     its depth.
- [ ] **Step 5: Stop the container.** Run `docker stop isr-forge-ui-check`.
- [ ] **Step 6: Report.** Give the suite totals, the screenshot paths, and each mismatch with the spec, with its fix
  commit or the reason it was left. README screenshots are not updated.

---

## Spec conflicts resolved

1. **Golden snapshots compare every `SizingOutput` key** (`tests/golden.py`). B2 adds `propulsion_choice` to every
   auto-propulsion sizing (g1, g3). The plan leaves `RUN_RECORD_KEYS = {"propulsion_choice"}` out of the fresh dump in
   `_sizing_text`, and does not touch the stored snapshots. Task 1 pins the field itself.
2. **The kit-agreement "passed with a warning" sentence** needs a structured flag. `GateResult` had none, so Task 2
   adds `GateResult.warned`, taken from `Agreement.warning`.
3. **`beyond_group3` was not distinguishable by type.** `mission_solver._group` wraps `GroupClassificationError` in a
   plain `SizingDivergenceError`, so Task 2 adds the typed `BeyondGroup3Error`, alongside the spec's
   `NeitherPowertrainError` (with a `PropulsionMatchError` variant).
4. **B4 versus R37.** The spec says every re-run uses the parent's kit settings. Today the panel's edited settings
   apply (R37). Task 10 follows the spec and updates two `tests/test_fabrication_ui.py` tests that the spec's list of
   broken tests missed. The "edited kit settings" note stays for older lineage records.
5. **AppTest breaks the spec did not list.** Each is assigned to the task that breaks it:
   - `test_requirements_box_is_not_a_form`, `test_kit_settings_expander_sits_under_design_assumptions` and the
     `with_aero_cad` toggles in `tests/test_ui_requirements.py` (Task 8);
   - `test_avionics_inputs_default_to_cube_with_jetson` (Task 7);
   - `test_reopening_a_run_shows_its_own_assumptions` (Task 11);
   - `test_sizing_summary_has_headline_numbers` (Task 5).
6. **Nested expanders.** Advanced holds Design assumptions and Laser kit settings, but Streamlit cannot nest
   expanders. Advanced is therefore one expander with three tabs, and both panels draw without their own expander.
7. **Which tab Design aircraft runs.** A Streamlit app cannot tell which tab is open, so "Design aircraft" runs the
   requirements form. The Describe tab keeps its own "Design from description" button. Both read the depth and
   Advanced controls, and both run below the inputs.
8. **`PropulsionChoice.reason`** is `Optional`. The spec's signature shows a plain `Literal`, but its text says the
   reason is `None` when auto keeps electric.
9. **The run depth radio cannot grey a single option.** On the host the whole radio is disabled with the Docker hint.
   SITL being unavailable disables "skip the simulated flight" and forces it on.
10. **Module placement.** Spec names such as `design_loop.open_edit`, `history_rows`, `run_depth_of` and
    `presenters.FIELD_HELP` live in `edit_panel.py`, `history.py`, `run_depth.py` and `field_help.py`, under the
    spec's "file split is the builder's" clause. `design_loop.py` (399 lines) and `presenters.py` (426) would
    otherwise pass 400.
11. **Label renames.** The renames apply to the form and the Sizing table (`presenters`) only.
    `src/schemas/changes.FIELD_LABELS` feeds the report, and the report is a non-goal. Option cards and history diffs
    of lineage changes therefore still read "Combat radius (km)", while form diffs use the new label.
12. **The Size class cannot go back to auto from the edit panel.** It stays a form-only choice, and the panel says so
    (the spec's own option).
