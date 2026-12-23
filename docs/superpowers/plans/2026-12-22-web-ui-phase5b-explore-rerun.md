# Web UI Phase 5b (Explore, follow-ups, edit-and-rerun and the kit editor) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From a finished run, live or reopened, the user can explore lighter alternatives, click a follow-up built from what the run found, and edit any input and re-run it after reviewing every change as old → new. The mission sheet gains the laser kit settings.

**Architecture:** The option, edit and kit copy moves out of Streamlit modules into three Streamlit-free modules that both UIs import. The API gains an explore route, which saves `explore.json`, and three re-run routes. `draft` fills the sheet, `review` turns the sheet into a `ChangeSet` plus old → new rows, and `rerun` runs exactly that `ChangeSet` on the design worker. On the web, a re-run is a new moment with its own copy of the sheet, so the user's unsent draft is untouched.

**Tech Stack:** As in Phase 5a: React 18.3.1, TypeScript 6.0.3, Vite 8.4.1, Vitest 5.1.2, Testing Library; FastAPI, pydantic 2, pytest. No new npm or Python dependency.

**Spec:** `docs/superpowers/specs/2026-12-15-web-ui-design.md` (approved 2026-12-15). Binding here:
- Goals 4 and 5, and the parts of the Phase 5 line that 5a left;
- Acceptance: "A follow-up (chat, explore, rerun) on a reopened run matches the same follow-up on the live run";
- decisions 2 (stage events), 3 (reopened = live), 5 (explore on the side pool, re-runs on the design worker), 6 (no LLM), 7 (shared modules), 8 (`origin.json`), 9 (display strings, kit section on the sheet) and 12 (text nodes).

**User decisions (2026-12-21), binding:**
1. Follow-ups are clickable chips built from what the run found, with no LLM and no invented numbers. Chips that go to chat are off, with the reason, when there is no LLM.
2. "Edit and re-run" reuses the mission sheet, filled with the run's values. Changes are marked against the original run, and a review lists old → new before anything runs. Chat proposals and explore options land in the same review.
3. The kit settings editor is a section of the mission sheet, sent with new runs and re-runs. A re-run inherits the parent's kit settings.

**Branch:** `feat/web-ui-phase5b`, cut from `c122790`. Worktree: `.worktrees/web5b`.

## Decided: four inputs a re-run cannot change

(a) was chosen, as the tasks build it. A re-run is recorded as a `ChangeSet`, which is also the list of fields the LLM may alter. It has no mission name, custom payload sensor type or EPP foam densities, and it cannot set the size class back to "auto". Streamlit's edit panel has the same gaps.
- **(a) Chosen:** these fields show the run's value, are off, and say "Can be changed only in a new design." Choosing size class "auto" is refused at the review with the same reason.
- (b) Not done: extend `ChangeSet`. The LLM could then propose these fields too, unless a second, wider change type is added.

Only `LOCKED_FIELDS` and its tests (Tasks 2 and 6) depend on this choice, so it can still be changed.

## Decisions made in this plan (check these)

1. **The server words the review; the browser never converts or composes a change.** The sheet's values go to `review`, which returns the rows and the `ChangeSet`. The client sends that `ChangeSet` back unchanged to run it, as the spec's "`rerun` (ChangeSet + source)" says.
2. **What the sheet shows is what runs.** `ChangeSet` applies implied values: a new payload model brings its datasheet mass, and leaving the ARK stack keeps a Jetson. Where the sheet disagrees with an implied value, the change states the sheet's value explicitly. One exception, as on a new run: sizing always books a named payload at its datasheet mass and power, so the review adds the engine's own note (`payload_booking_note`) when the sheet states others.
3. **A kit-only re-run is allowed.** `agent_service.rerun` refuses only when neither the change nor the kit settings differ. Streamlit always sends the parent's kit, so it behaves as before.
4. **A re-run keeps its parent's depth**, as in Streamlit. The sheet's depth picker is replaced by the depth in words. A run that does not record its depth shows the live picker and Streamlit's caption. If this machine cannot run the parent's depth, the review says why and Re-run is off.
5. **Solver knobs** (aspect ratio, tail volumes, fuselage length) are not sheet fields. They appear as number boxes in the main area, only when the proposal sets them or the user approved them on the parent.
   - **Kept:** the knobs in the parent's own change set, for a manual or kit-only edit and for the alternative that explore closed on its kit with the run's knobs. The new change set states them, so a chain of re-runs keeps them. They are not listed as changes.
   - **Back to the default, and listed as a change:** the same knobs for a closure option, a chat proposal or a model-estimate alternative, because those were checked at the default knobs. The user can set the approved value again.
   - **Always start again:** what the critic moved by itself. The review's caption names all three.
   - Streamlit's own re-run is unchanged.
6. **Kit values travel in the panel's units** (mm, MPa) both ways, and a re-run always sends the kit its review returned; a missing one is refused. The server converts and validates them with the code Streamlit uses.
7. **One explore at a time for the whole server.** It can hold a side worker for minutes (up to about 7 for an EPP design), and the pool has two that chat and parsing also need.
8. **Explore keeps going if the page leaves**, and still saves. Exploring again replaces the saved result.
9. **`explore.json` is the web's.** Streamlit's session-only alternatives stay as they are.
10. **Leaving a re-run drops its edits** (Cancel, New design, opening another run), as Streamlit does. A re-run that fails to start keeps them.
11. **Re-runs go through the same job queue and runner** (`RunSpec.rerun`), so progress, stage cards, reload and the dev runners work unchanged.
12. **Edit and re-run is offered for finished designs only**, as in Streamlit. Interrupted and failed runs keep their ended panel.

## Global Constraints

- The Phase 2, 3, 4 and 5a Global Constraints apply unchanged: exact pins, text nodes only (the source guards stay), numbers only from the API, the accessibility basics, StrictMode-safe Effects with a local `AbortController`, and TDD with a red run first. Tasks 7 and 13 are exempt from the red run, as 5a's Tasks 6 and 12 were.
- **Python 3.11:** the Docker image runs 3.11 and the host 3.12. No 3.12-only syntax (`type X =`, PEP 695 generics, reused quotes inside f-strings).
- **Sizes:** every file under 800 lines; every `src/ui` module under 400 (`test_every_ui_module_is_under_the_ui_line_limit`).
- **Display strings come from the server:** options, savings, review rows, captions, chips, reasons, kit labels and help. The browser may format a sheet value with the schema's `format`, and compare a field with the run's value to mark it; nothing more.
- **User and LLM text is verbatim** in JSON and rendered as text nodes. Streamlit keeps its own markdown escaping through an `escape` argument.
- **Moved copy is not retyped.** A Streamlit module re-imports each moved name under the name its tests use, underscore included. `tests/test_ui.py`, `test_edit_panel.py`, `test_fabrication_ui.py`, `test_final_fix_wave.py`, `test_kit_fix_rereview_minors.py` and `test_payload_catalog.py` pass **unedited**. Web constants that mirror Streamlit are pinned by `tests/test_web_rerun_constants.py`.
- **Accessibility:**
  - every step is reachable by keyboard; a control that is off for a reason uses `aria-disabled` and `aria-describedby`, as `DesignButton` does;
  - the re-run screen has exactly one `role="status"`; the results screen adds none and reuses the heading's region;
  - focus never drops to `<body>`: each task that swaps a view names where it goes.
- **Pod branch:** `feat/pod-boom-shape` is changing `src/tools/**`, `src/schemas/state.py`, `src/schemas/knobs.py`, `src/agent/{report,critic,prompts,wing_levers}.py`, `src/ui/{presenters,electrical_presenters,field_help}.py` and `src/api/scene_payload.py`. No task here edits them. Read knob bounds from `OVERRIDE_BOUNDS` and kit fields from `FabricationSettings.model_fields`, never from a copied list.
- **Commands:** `pytest` means `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables /Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`, from the worktree root. `python -m` uses the same interpreter. Web commands run from `web/`; run `npm ci` there once before Task 8. `vitest` means `npx vitest run <files>`.
- **Every commit message ends with:**
  ```
  Co-Authored-By: WOZCODE <contact@withwoz.com>
  Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G
  ```
- **Out of scope:** Stop/cancel, changing depth on a re-run, re-running interrupted runs, responsive layout below 1280 px, committed browser E2E tests (Phase 6), Streamlit reading `explore.json`.

## Review Focus

1. **The run differs from the sheet because of an implied value.** Pick a new payload model and type the old mass back, or leave the ARK stack without a Jetson. Expected: the review and the new run's requirements hold what the sheet shows (sizing still books a named payload at its datasheet, and the review says so). Task 2, `test_the_sheet_wins_over_implied_values`.
2. **A phantom kit change.** The parent's settings have more digits than the panel shows, or an old run has no `fabrication.json`. Expected: an untouched kit section is never a change, and a run without a record says it uses the defaults. Task 3, `test_untouched_settings_are_the_parents_exactly`; Task 6, `test_a_run_without_kit_settings_says_so`.
3. **Leaving, reloading or pressing twice during a long explore.** Expected: one check runs, a second press is refused in words, and the result is there when the run is reopened. Task 4, `test_a_second_explore_is_409_while_one_runs` and `test_a_dropped_request_still_saves`; Task 10, `a second press sends nothing`.
4. **A damaged `explore.json` or `options.json`.** Expected: the run still opens, and each bad option is skipped with one warning. Task 4, `test_a_damaged_option_is_skipped_and_the_run_opens`.
5. **A full-depth Docker run reopened on a host without OpenVSP, or an old run with no recorded depth.** Expected: the review says why it cannot re-run here, or asks for the depth; no job is queued to fail. Task 6, `test_a_depth_this_machine_lacks_blocks_the_rerun` and `test_an_unknown_depth_must_be_chosen`; Task 12, `Re-run is off with the depth's reason`.

---

## File Structure

| File | Responsibility |
|---|---|
| `src/ui/option_text.py` (new) | option, savings and outcome texts, explore copy; from `design_loop.py` |
| `src/ui/edit_change.py` (new) | edited fields → `ChangeSet`, inheritance text, review copy; from `edit_panel.py` and `design_loop.py`; the web's `sheet_change` |
| `src/ui/kit_form.py`, `kit_labels.py`, `kit_errors.py` (new) | kit settings ↔ display units, bounds and validation; labels and limits; error words; from `fabrication_panel.py` |
| `src/ui/kit_diff.py` (new) | the old → new rows of two kits |
| `src/ui/number_text.py` (new) | a number to 12 significant digits, as text |
| `src/ui/explore_store.py` (new) | read and write `explore.json` |
| `src/ui/agent_service.py`, `run_lineage.py`, `src/schemas/changes.py` | `rerun(on_artifact)`, kit-only re-runs, kit words in lineage, a public merge helper |
| `src/api/run_gate.py`, `finished_run.py` (new) | one-at-a-time gate and its side-pool submit; loading a finished run or its error |
| `src/api/options_payload.py`, `suggestions.py`, `routes_explore.py` (new) | option JSON, follow-up chips, `POST …/explore` |
| `src/api/rerun_service.py`, `routes_rerun.py` (new) | draft, review and re-run |
| `src/api/run_service.py`, `routes_runs.py`, `run_detail.py`, `schema_payload.py`, `app.py`, `chat_service.py`, `routes_chat.py` | wiring |
| `web/src/api/` `types.ts`, `guards.ts`, `optionGuards.ts` (new), `rerunGuards.ts` (new), `runDetailGuards.ts` | JSON shapes |
| `web/src/sheet/` `kitModel.ts`, `KitSection.tsx`, `KitTable.tsx`, `rowMarks.ts` (new), and the existing sheet components | the kit section; marks against a run |
| `web/src/results/` `useExplore.ts`, `OptionsPanel.tsx`, `FollowUps.tsx`, `optionsCopy.ts` (new), and the existing chat and results files | explore, chips, "Review this change" |
| `web/src/rerun/` `rerunState.ts`, `useOpenRerun.ts`, `useRerun.ts`, `RerunScreen.tsx`, `rerunCopy.ts`, `Rerun.css` (new) | the re-run moment |
| `web/src/app/` `Shell.tsx`, `useRunMoment.ts` | the `rerun` moment and wiring |

---

### Task 1: Option copy moves to a Streamlit-free module

**Files:**
- Create: `src/ui/option_text.py`
- Modify: `src/ui/design_loop.py` (constants at lines 38-54; `_as_number` to `_options_heading`; literals in `_option_cards`, `_explore`, `render_options`)
- Test: `tests/test_option_text.py` (new), `tests/test_streamlit_free.py`

**Interfaces:**
- Consumes: `change_rows`, `change_text`, `fact_text`, `floor_note`, `TIME_BUDGET_REASON`, `ChangeSet`.
- Produces in `src/ui/option_text.py`:
  - Moved verbatim: `CLOSURE_MODE`, `CLOSING_HEADING`, `NONE_CLOSE_HEADING`, `NOT_CHECKED_TEXT`, `NONE_EVALUATED_HEADING`, `CHECKED_NOTE`, `KIT_CLOSED_MARK`, `KIT_CHECKED_NOTE`, `MINUS`, `MODEL_SAVING_LABEL`, `KIT_SAVING_LABEL`, `EXPLORE_FAILURE`, `saving_text`, `basis_suffix`, `checked_text`, `savings_text`.
  - Names for literals that were inline, same strings: `EXPLORE_LABEL = "Explore alternatives"`, `EXPLORE_HELP`, `EXPLORE_BUSY_TEXT = "Checking alternatives with sizing + catalog…"`, `ALTERNATIVES_HEADING = "Alternatives"`, `NO_ALTERNATIVES`, `OTHERS_HEADING`, `SELECT_LABEL = "Select"`, `GROUP_DROP_TEXT = ", drops a DoD group"`.
  - `Escape = Callable[[str], str]`. The default is identity; Streamlit passes `inline`.
  - `unevaluated(option) -> bool`, `outcome_text(result) -> str`, `options_heading(options) -> str`, unchanged.
  - `tried_text(change, view, escape=...)`, `not_checked_text(change, view, escape=...)`, `other_line(option, view, escape=...) -> str`. `other_line` has no leading `"- "`; Streamlit adds it.
  - `card_title(option, change_words: str, saving: bool) -> str`: `change_words`, plus `": {savings}{drop}"` when `saving` and the option has `mtow_saved_kg`.
  - A saving that rounds to 0.0 kg reads "about the same weight", and an option that adds weight "0.1 kg heavier", in both UIs. Both sort after the real savings. The kit-closed saving counts when there is one, else the model estimate.
  - `card_detail(option) -> str`: `"{outcome} — {checked}"`.
- `design_loop` re-imports every name its tests use, including `outcome_text as _outcome_text`. `_tried_text(change, view)` stays there as `tried_text(change, view, inline)`.

- [ ] **Step 1: Write the failing tests** (`run_view` is a local fixture, copied from `tests/test_edit_panel.py`; it is not in `conftest.py`)

```python
def test_card_title_joins_the_change_and_its_savings():
    option = {"mtow_saved_kg": 0.61, "kit_closed_saved_kg": 0.31, "group_drop": True}
    assert card_title(option, "Endurance (h) 2 → 1.5", saving=True) == (
        "Endurance (h) 2 → 1.5: model estimate: MTOW − 0.6 kg; kit-closed: MTOW − 0.3 kg, drops a DoD group")
    assert card_title(option, "Endurance (h) 2 → 1.5", saving=False) == "Endurance (h) 2 → 1.5"

def test_other_line_is_plain_by_default_and_escaped_for_streamlit(run_view): ...
    # a non-closing option whose reason is "a*b": the default ends " — a*b"; escape=inline gives inline("a*b"); no leading "- "
```
Append `"src.ui.option_text"` to `STREAMLIT_FREE`, and assert `design_loop.checked_text is option_text.checked_text` in `test_streamlit_modules_reuse_the_moved_names`.

- [ ] **Step 2: Run** `pytest tests/test_option_text.py tests/test_streamlit_free.py`. Expected: `ModuleNotFoundError: No module named 'src.ui.option_text'`.
- [ ] **Step 3: Implement** the move, with no wording changes.
- [ ] **Step 4: Run** `pytest tests/test_option_text.py tests/test_streamlit_free.py tests/test_final_fix_wave.py tests/test_kit_fix_rereview_minors.py tests/test_ui.py -k "option or explor or cut or card or saving or heading or streamlit or line_limit or closing or basis"`. Expected: all passed.
- [ ] **Step 5: Commit** `refactor: option and explore copy Streamlit-free`

---

### Task 2: Edit and review logic moves to a Streamlit-free module; the web's sheet becomes a ChangeSet

**Files:**
- Create: `src/ui/edit_change.py`
- Modify: `src/ui/edit_panel.py`, `src/ui/design_loop.py` (`EDITED_SUFFIX` and the label rule in `_edited_change`; `RERUN_FAILURE`), `src/ui/chat_panel.py` and `chat_text.py` (`REVIEW_CHANGE = "Review this change"`), `src/ui/run_lineage.py`, `src/schemas/changes.py` (`_requirement_values` → public `merged_requirement_values`; same body)
- Test: `tests/test_edit_change.py` (new), `tests/test_run_lineage.py`, `tests/test_streamlit_free.py`

**Interfaces:**
- Produces in `src/ui/edit_change.py`:
  - Moved unchanged: `EDITABLE_FIELDS`, `NO_EDIT_LABEL`, `edit_values(view)`, `edited_fields(view, values)`, `manual_change(view, values)`, `old_text(view, name, value)`.
  - `inheritance_text(view, based_on: str, kit_edited: bool = False) -> str`. `edit_panel.inheritance_text(view, number)` keeps its signature and passes `#N` or the backticked id; the web passes `run_ref(view.run_id)`. With `kit_edited`, the ending is "and with the kit settings you edited." instead of "and with its kit settings."
  - `edited_label(label: str) -> str`: the `EDITED_SUFFIX` rule, cut to `LABEL_MAX_LEN`.
  - Literals named, same strings: `EDIT_LABEL = "Edit and re-run"`, `REVIEW_HEADING = "Review the change"`, `RERUN_LABEL = "Re-run"`, `CANCEL_LABEL = "Cancel"`, `RERUN_NOT_STARTED = "Re-run not started"`, `RERUN_FAILURE`.
  - `LOCKED_FIELDS: Final[tuple[str, ...]]`: `mission_name`, `payload_sensor_type`, `epp_panel_density_kg_m3`, `epp_block_density_kg_m3`. `LOCKED_REASON = "Can be changed only in a new design."`
  - `locked_errors(view, requirements, assumptions) -> list[str]`: `"{label}: {LOCKED_REASON}"` for each locked field that differs from the run, and for size class `"auto"` on a run with a fixed one. Labels come from `FIELD_LABELS` and the assumption groups.
  - `sheet_change(view, requirements: Mapping, assumptions: Mapping, knobs: Mapping[str, float]) -> ChangeSet`, labelled `NO_EDIT_LABEL`. It takes the edited fields (as `manual_change` does) and the assumptions that differ. It then adds every requirement whose value in `sheet_values(view, change)` still differs from the sheet's (decision 2), with the hand-limit tolerance. It never states size class `"auto"`, nor the companion computer when the sheet's controller is ARK. Raises pydantic `ValidationError` for wrong types.
  - `sheet_values(view, change: ChangeSet) -> dict`: the run's `form_defaults` with only the fields the change moves laid on top.
  - `same_effect(view, a: ChangeSet, b: ChangeSet) -> bool`: equal `sheet_values`, equal merged assumptions, equal knobs.
  - `reviewed_change(view, source, original: Optional[ChangeSet], change: ChangeSet, kit_words: Sequence[str]) -> ChangeSet`:
    - no `original`: the label is the change text; with kit words as well, plus `"; kit settings changed"`; with only kit words, `"Kit settings: " + "; ".join(kit_words)`. Cut to `LABEL_MAX_LEN`, keeping the kit suffix. An empty change with no kit words keeps `NO_EDIT_LABEL`;
    - an `original` with the same effect and no kit words: `original` itself;
    - kit words and `not change_rows(change, view)` (the edits undid the proposal; a knob set back to its default still counts): the kit label, as above;
    - otherwise `change` labelled `original.label` + `" (edited)"` + `"; kit settings changed"` when there are kit words, cut to `LABEL_MAX_LEN` keeping both suffixes.
  - `sheet_change` leaves out a knob set to its default (a re-run starts every knob at its default), unless another value was approved on the parent; `same_effect` compares the knobs a run would start with.
- Produces in `run_lineage`: `KIT_CHANGED = "kit settings changed"`, used by `other_input_changes`. `lineage_text` with a loaded parent appends `"; kit settings changed"` when `lineage.fabrication_changes` is set and the change itself moves a field.

- [ ] **Step 1: Write the failing tests** (`run_view` as in `test_edit_panel.py`)

```python
def _sheet(view, **edits): return {**form_defaults(view.requirements), **edits}
ASSUMED = DEFAULT_ASSUMPTIONS.model_dump()

def test_a_sheet_edit_is_only_what_differs(run_view):
    change = sheet_change(run_view, _sheet(run_view, endurance_hours=8.0),
                          {**ASSUMED, "battery_reserve_fraction": 0.25}, {})
    assert change.requirements.model_dump(exclude_none=True) == {"endurance_hours": 8.0}
    assert change.assumptions.model_dump(exclude_none=True) == {"battery_reserve_fraction": 0.25}
    assert sheet_change(run_view, _sheet(run_view), ASSUMED, {}).is_empty()

def test_the_sheet_wins_over_implied_values(run_view): ...   # Review Focus 1
    # a named model picked, its mass set back to the run's: payload_mass_kg is stated, and apply_changes gives that mass
    # an ARK run moved to the Cube with companion_computer False: apply_changes(...)[0].companion_computer is False

def test_locked_fields_and_auto_size_are_refused_in_words(run_view): ...
    # renamed → ["Mission name: Can be changed only in a new design."]; a Group 2 run set to "auto" names the size class

def test_an_unedited_proposal_keeps_its_own_change_and_label(run_view): ...
    # original {payload_model: X}; the sheet also holds X's datasheet mass → reviewed_change(...) is original
def test_an_edited_proposal_is_labelled_edited(run_view): ...
def test_labels_for_manual_and_kit_changes(run_view):
    kit = ["Bed width (mm) 600 → 500"]
    empty = sheet_change(run_view, _sheet(run_view), ASSUMED, {})
    longer = sheet_change(run_view, _sheet(run_view, endurance_hours=8.0), ASSUMED, {})
    assert reviewed_change(run_view, "manual", None, empty, kit).label == "Kit settings: Bed width (mm) 600 → 500"
    assert reviewed_change(run_view, "manual", None, longer, kit).label == "Endurance (h) 2 → 8; kit settings changed"
def test_lineage_says_the_kit_changed(run_view): ...   # tests/test_run_lineage.py; and not twice for a kit-only change
```

- [ ] **Step 2: Run** `pytest tests/test_edit_change.py tests/test_run_lineage.py`. Expected: `ModuleNotFoundError: No module named 'src.ui.edit_change'`.
- [ ] **Step 3: Implement.** `edit_panel` re-imports `old_text as _old_text` and `edited_fields as _edited_fields`.
- [ ] **Step 4: Run** `pytest tests/test_edit_change.py tests/test_run_lineage.py tests/test_edit_panel.py tests/test_final_fix_wave.py tests/test_history.py tests/test_streamlit_free.py tests/test_design_chat.py tests/test_ui.py -k "not explore_improvements"`. Expected: all passed.
- [ ] **Step 5: Commit** `refactor: edit and review logic Streamlit-free; a mission sheet becomes a change set`

---

### Task 3: Kit settings form, Streamlit-free, in the schema and on new runs

**Files:**
- Create: `src/ui/kit_form.py`
- Modify: `src/ui/fabrication_panel.py` (everything above the `state` section, plus `_step` and `_bounds`), `src/api/schema_payload.py`, `src/api/run_service.py`, `web/src/test/fixtures/schema.json` (regenerated)
- Test: `tests/test_kit_form.py` (new), `tests/test_api_runs.py`, `tests/test_api_schema.py`, `tests/test_streamlit_free.py`

**Interfaces:**
- Produces in `src/ui/kit_form.py`:
  - Moved unchanged, re-imported by `fabrication_panel`: the unit conversions, `CORE_LABELS`, `TABLE_FIELDS`, `SCALAR_FIELDS`, `field_label`, `display_values`, `sheet_rows`, `tube_rows`, `rods_text`, `dbox_text`, `build_settings`, `as_shown`, `bounds`, `step`, the four help strings, and the advanced caption (`ADVANCED_CAPTION`).
  - `KIT_CAPTION`: the panel caption up to "birch ply". Streamlit adds "; they apply to both forms.", the web adds ".".
  - `class KitForm(BaseModel)`, frozen, `extra="forbid"`: `values: dict[str, Optional[FiniteFloat]]`; `sheets: list[SheetRow]`, `tubes: list[TubeRow]`, at most 100 rows each; `rods: str` and `dbox: str`, at most 500 characters. `SheetRow` and `TubeRow` use the table's column names as aliases, and their number cells are `Optional[FiniteFloat]`.
  - `kit_form(settings) -> KitForm`.
  - `settings_from_form(form, base: FabricationSettings) -> tuple[Optional[FabricationSettings], list[str]]`. It validates through `build_settings`. A field that looks the same as `base` in the panel keeps `base`'s exact value, so untouched settings equal `base`. A kit nobody edited gives back `base` unchecked, even with a stock name the form now refuses.
  - `fitting_form(settings) -> Optional[KitForm]`: `None` for a kit over the form's limits. A re-run then inherits it as it is, and the page says so instead of showing it. A fraction in a whole-number field is `"Laser kit: {label}: enter a whole number"`; `build_settings` alone would cut 12.5 to 12.
  - `overwrap_max_layers` is at most 1000 (`OVERWRAP_MAX_LAYERS_LIMIT` in `src/schemas/fabrication.py`): a sanity limit on input, because the layer search loops over it.
- Produces in `src/ui/kit_diff.py`:
  - `kit_diff(old, new) -> list[tuple[str, str, str]]`, in field order: scalars as `(label, old, new)` in display units with 12 significant digits; tables as `("Sheets", "2 entries", "3 entries: added …; removed …")`, leaving out an empty part. Entries read `"Birch ply 3 mm (3 mm, 680 kg/m3: former, crutch)"`, `"20 × 18 mm"` or `"3 mm"`, so a changed density or family list shows.
- `GET /api/schema`: `fabrication` gains `"form"`:
  - `caption`, `advanced_title` ("Structural allowables (advanced)"), `advanced_caption`;
  - `core` and `advanced`: lists of `{key, label, help, min, max, min_exclusive, whole}`;
  - `tables`: `[{key: "sheets"|"tubes", title, help, columns: [{name, kind: "text"|"number"}]}]`;
  - `lists`: `[{key: "rods"|"dbox", label, help}]`;
  - `defaults`: the default `KitForm`, by alias.
- `RunRequest` gains `kit: Optional[KitForm]`. Sending `kit` with `fabrication` is a 422. `build_spec` turns it into `spec.fabrication` over `DEFAULT_FABRICATION`; its errors join the sheet's in one `INVALID_SHEET_MESSAGE` 422.

- [ ] **Step 1: Write the failing tests**

```python
def _edit(settings, **values):
    form = kit_form(settings)
    return form.model_copy(update={"values": {**form.values, **values}})

def test_untouched_settings_are_the_parents_exactly():   # Review Focus 2
    parent = DEFAULT_FABRICATION.model_copy(update={"kerf_m": 0.0001234567890123456, "rods_m": (0.0031234567, 0.004)})
    assert settings_from_form(kit_form(parent), parent) == (parent, [])
    edited, errors = settings_from_form(_edit(parent, bed_width_m=500.0), parent)
    assert errors == [] and changed_fields(parent, edited) == ("bed_width_m",)

def test_a_fraction_of_a_layer_is_refused_not_cut(): ...     # overwrap_max_layers 12.5 → one "enter a whole number" error
def test_diff_rows_use_the_panels_words_and_units():
    new = DEFAULT_FABRICATION.model_copy(update={"bed_width_m": 0.5, "rods_m": (0.003, 0.004, 0.005, 0.006)})
    assert kit_diff(DEFAULT_FABRICATION, new) == [("Bed width (mm)", "600", "500"),
                                                  ("Rods", "5 entries", "4 entries: removed 8 mm")]
def test_every_setting_is_in_the_schema_form(): ...          # core + advanced keys == SCALAR_FIELDS; two tables, two lists
# tests/test_api_runs.py
def test_kit_settings_reach_the_run(tmp_path, catalog): ...  # kit bed 500 mm → fabrication.json has bed_width_m 0.5
def test_kit_errors_are_422_in_the_panels_words(tmp_path, catalog): ...
    # no sheet for "rib" → field_errors holds "Laser kit: part family 'rib' must be on exactly one sheet, found 0"
@pytest.mark.parametrize("bad", ["1e999", '"abc"'])
def test_a_non_finite_or_text_kit_number_is_422(tmp_path, catalog, bad): ...    # posted as raw JSON
```

- [ ] **Step 2: Run** `pytest tests/test_kit_form.py tests/test_api_runs.py`. Expected: `ModuleNotFoundError: No module named 'src.ui.kit_form'`.
- [ ] **Step 3: Implement**, then run `python -m scripts.dump_web_fixtures`. Only `schema.json` should change.
- [ ] **Step 4: Run** `pytest tests/test_kit_form.py tests/test_fabrication_ui.py tests/test_fabrication_settings.py tests/test_api_runs.py tests/test_api_schema.py tests/test_web_fixtures.py tests/test_streamlit_free.py tests/test_final_fix_wave.py`. Expected: all passed.
- [ ] **Step 5: Commit** `feat: laser kit settings form in the schema and on new web runs`

---

### Task 4: Explore from the API, saved to the run folder, with the run's options in its JSON

**Files:**
- Create: `src/ui/explore_store.py`, `src/api/run_gate.py`, `src/api/finished_run.py`, `src/api/options_payload.py`, `src/api/routes_explore.py`
- Modify: `src/api/chat_service.py` and `routes_chat.py` (use `run_gate`), `src/api/run_detail.py`, `src/api/routes_runs.py` (`get_run`), `src/api/app.py`, `src/ui/option_text.py`, `src/ui/results_summary.py` (`closing_fix_texts`), `tests/test_api_chat.py` (the import only)
- Test: `tests/test_api_explore.py`, `tests/test_explore_store.py` (new), `tests/test_api_run_detail.py`, `tests/test_streamlit_free.py`

**Interfaces:**
- `explore_store`: `EXPLORE_FILE = "explore.json"`, `EXPLORE_MAX_BYTES = 1 MiB`, `write_explored(run_dir, run_id, options: Sequence[Mapping]) -> None` (atomic; `{"run_id", "options"}`), `read_explored(run_dir) -> Optional[tuple[dict, ...]]`. `None` means never explored or unreadable; `()` means explored with nothing found.
- `run_gate`: `ChatGate` moves here as `RunGate` (same methods). `submit_gated(jobs, gate, key, fn) -> Future` is `routes_chat._submit` made general: the claim is released when the pool's work ends, not when the request does.
- `finished_run.load_finished_run(request, run_id, active_message, needs_design_message) -> tuple[Path, AgentRunView]`: 404 unknown or unsupported; 409 `busy` for the active run; 409 `not_started` when the status is not in `FINISHED_DESIGN_STATUSES`; 500 for a record that does not validate, as `get_run`.
- `options_payload`:
  - `option_cards(options, view, saving: bool) -> dict`: `{"heading", "cards": [{"title", "detail", "label", "source": "option", "change"}], "others_heading": str|None, "others": [str], "empty": str|None}`. Closing options are cards; the rest are lines. An option whose `change` or `result` does not read is skipped with `warn_once`.
  - `options_json(view, explored) -> dict`: `{"note": view.explorer_note, "explanation": view.options_explanation, "closure": option_cards(...)|None, "alternatives": option_cards(...)|None, "can_explore": bool}`. `closure` needs `CLOSURE_MODE` and options; `can_explore` needs status `converged` and a sizing.
- The run JSON gains `"options"`. `running_placeholder` gives `None`, and the active-run branch sets `can_explore` false.
- `option_text.readable_change(option: Mapping) -> Optional[ChangeSet]` gives `None` for a `change` that does not validate. `option_cards` and `results_summary.closing_fix_texts` both use it, so a damaged `options.json` cannot fail the run JSON in either place. `results_summary.py` has 394 lines and must stay under 400: change that function in place and add no more than the import. `option_text` must not import `run_folder`, which imports `results_summary` (a cycle), so the `warn_once` call stays in `options_payload`.
- `POST /api/runs/{run_id}/explore`, no body → `{"options": options_json, "warning": str|None, "spoken": str}`. `spoken` is `"Alternatives checked: {n} that close, {m} that do not."` (`1 that closes`, `1 that does not`), with `, {k} not checked` before the full stop when the time budget cut `k` options (they are not counted in `m`), or `NO_ALTERNATIVES`. When options were found but every one is damaged it is `"Alternatives were found but cannot be shown; details are in the server log."`
  - It calls `agent_service.explore` through its module, on the side pool, behind `app.state.explore_gate` with one constant key. The pool's work writes the file.
  - 409 `busy`: `EXPLORE_RUN_ACTIVE = "This run is still being designed; explore it once it finishes."` or `EXPLORE_BUSY = "Alternatives are already being checked. Try again when that finishes."`
  - 409 `not_started` when it cannot explore: `EXPLORE_NEEDS_CONVERGED = "Alternatives need a design that works."`
  - 500 `internal`: `EXPLORE_FAILURE`, logged. An `OSError` on save still answers, with `warning` `"The alternatives could not be saved to the run folder; details are in the server log."`

- [ ] **Step 1: Write the failing tests** (`tests/test_api_explore.py` copies `quick_run` per test, as `chat_client` does, and fakes `agent_service.explore` except in the last test)

```python
def test_explore_answers_saves_and_shows_in_the_run_json(explore_client): ...
    # cards and others in explorer order; explore.json exists; GET's options.alternatives == the POST's
def test_it_runs_on_the_side_pool(explore_client, monkeypatch): ...
def test_a_second_explore_is_409_while_one_runs(explore_client): ...        # also for another run id; free again after
def test_a_dropped_request_still_saves(explore_client): ...
    # hold the fake on an Event, cancel the request, release it: explore.json is written and the gate is free
@pytest.mark.parametrize("case", ["unknown", "active", "interrupted", "not_converged"])
def test_runs_that_cannot_be_explored(explore_client, case): ...            # 404, 409 busy, 409, 409, each in words
def test_an_unexpected_failure_is_500_in_streamlits_words(explore_client, monkeypatch): ...  # nothing written, gate freed
def test_a_save_failure_still_answers_with_a_warning(explore_client, monkeypatch): ...
def test_a_damaged_option_is_skipped_and_the_run_opens(explore_client): ...  # Review Focus 4; explore.json and options.json
def test_hostile_labels_come_back_verbatim(explore_client): ...
def test_a_failed_design_lists_its_closure_options(explore_client): ...      # note, explanation, closure; can_explore False
def test_nothing_found_says_so(explore_client): ...                          # () → empty == NO_ALTERNATIVES
def test_a_real_explore_on_the_quick_run(explore_client): ...                # unfaked, time_budget_s=inf as in test_ui
```

- [ ] **Step 2: Run** `pytest tests/test_api_explore.py tests/test_explore_store.py`. Expected: `ModuleNotFoundError`.
- [ ] **Step 3: Implement.** Add `options` to `web/src/test/fixtures/run_detail.json` in the same step, so the key-parity test stays green: `closure` null, one alternatives card and one other line, `can_explore` true. Extend the parity test to compare the option and card keys with a real copy that has an `explore.json`.
- [ ] **Step 4: Run** `pytest tests/test_api_explore.py tests/test_explore_store.py tests/test_api_chat.py tests/test_api_run_chat_detail.py tests/test_api_run_detail.py tests/test_results_summary.py tests/test_run_folder.py tests/test_streamlit_free.py tests/test_final_fix_wave.py`. Expected: all passed.
- [ ] **Step 5: Commit** `feat: explore alternatives from the web API, saved to the run folder`

---

### Task 5: Follow-up suggestions built from the run

**Files:**
- Create: `src/api/suggestions.py`
- Modify: `src/api/run_detail.py`, `src/api/routes_explore.py`, `web/src/test/fixtures/run_detail.json`
- Test: `tests/test_api_suggestions.py` (new), `tests/test_api_run_detail.py`, `tests/test_streamlit_free.py`

**Interfaces:**
- Consumes: `failed_gates`, `gate_title`, `FINISHED_DESIGN_STATUSES`, Task 4's `options_json` and card shape.
- Produces `suggestions(view, options: Mapping) -> list[dict]`, in this order:
  1. for each failed gate, at most `MAX_GATE_CHIPS = 3`: `{"kind": "chat", "text": T, "message": T}` with `T = "What would close {title}?"`. The gate named `pipeline` reads "What would close this design?", because its title is "Design run";
  2. when `can_explore` and there are no saved alternatives: `{"kind": "explore", "text": "Explore lighter alternatives"}`;
  3. for each card in `closure`, then in `alternatives`, at most `MAX_REVIEW_CHIPS = 2` in all (the cards list the rest), and none for an alternative that is not lighter: `{"kind": "review", "text": f"Review: {change text}", "source": "option", "change": ...}`.

  The change text is `change_text(change, view, plain=True)`, so every number is the solver's. An unfinished or active run gives `[]`.
- The run JSON and the explore response gain `"suggestions"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_failed_gate_asks_what_would_close_it(quick_view): ...
    # gate reserve failed → {"kind": "chat", "text": "What would close Energy reserve?", "message": <the same text>}
def test_at_most_three_gate_questions_and_malformed_gates_are_skipped(quick_view): ...
def test_a_converged_run_offers_explore_until_it_is_explored(quick_view): ...
def test_each_closing_option_can_be_reviewed(quick_view): ...    # text == "Review: " + change_text(...); change is the option's
def test_no_llm_is_ever_called(quick_view, monkeypatch): ...      # agent_service.make_llm raises if touched
def test_an_unfinished_run_has_none(quick_view): ...
```

- [ ] **Step 2: Run** `pytest tests/test_api_suggestions.py`. Expected: `ModuleNotFoundError: No module named 'src.api.suggestions'`.
- [ ] **Step 3: Implement**, and add one chip of each kind to the `run_detail.json` fixture and the parity test.
- [ ] **Step 4: Run** `pytest tests/test_api_suggestions.py tests/test_api_explore.py tests/test_api_run_detail.py tests/test_streamlit_free.py`. Expected: all passed.
- [ ] **Step 5: Commit** `feat: follow-up suggestions built from what the run found`

---

### Task 6: Draft, review and re-run routes

**Files:**
- Create: `src/api/rerun_service.py`, `src/api/routes_rerun.py`
- Modify: `src/ui/agent_service.py` (`rerun`, `NoChangeError`), `src/api/run_service.py` (`RunSpec.rerun`, `run_design`), `src/api/routes_runs.py` (public `submit_design`), `src/api/app.py`
- Test: `tests/test_api_rerun.py` (new), `tests/test_agent_service.py`, `tests/test_dev_runners.py`, `tests/test_streamlit_free.py`

**Interfaces:**
- `agent_service.rerun(..., fabrication=None, on_artifact: Optional[ArtifactCallback] = None)` passes `on_artifact` to `_context_args`. It raises `NoChangeError` only when the change moves nothing **and** `changed_fields(view.fabrication, settings)` is empty. `NO_CHANGE = "'{label}' does not change anything in this design"` words it.
- `run_service`: `RerunPlan(view, change, source)`, a frozen dataclass. `RunSpec` gains `rerun: Optional[RerunPlan] = None`, and `run_design` calls `agent_service.rerun` with `hooks.on_artifact` when it is set.
- `routes_runs.submit_design(request, spec) -> str`: `post_run`'s submit block; a full queue is 409 `busy`.
- `rerun_service`:
  - `Source = Literal["option", "chat", "manual"]`.
  - `DraftRequest {source, change: Optional[ChangeSet]}`: a change is required for `option` and `chat`, and refused for `manual`.
  - `ReviewRequest {source, original: Optional[ChangeSet], requirements: dict, design_assumptions: dict, knobs: dict[str, Optional[FiniteFloat]], kit: KitForm}`.
  - `RerunRequest {source, change: ChangeSet, kit: KitForm, depth: Optional[RunDepth]}`. A missing `kit` is 422 "The kit settings are missing: send the ones the review returned.", except for a run whose kit the form cannot hold: its review returns none. A change that leaves out a knob approved on the parent is 422 too.
  - `draft_json(view, request) -> dict`:
    - `run_id`, `source`, `change`;
    - `run` and `sheet`, each `{"requirements", "design_assumptions", "kit"}`: the run's own values, and the same with the change applied. Requirements are `form_defaults` with `merged_requirement_values` on top, so an out-of-range proposal still fills the sheet;
    - `knobs`: `[{"key", "label", "min", "max", "run_value", "value"}]` for the knobs the change sets and those approved on the parent (manual drafts too), with bounds from `OVERRIDE_BOUNDS`. `run_value` is the approved value, else the default. `change` states every approved knob (decision 5);
    - `locked`: `{field: LOCKED_REASON}`;
    - `assumptions_note`: `"This run does not record its design assumptions, so the defaults are shown."` when `assumptions_recorded` is false, else `None`;
    - `kit_note`: `"This run does not record its kit settings, so the defaults are shown."` when `fabrication_recorded` is false, why the kit cannot be edited when the form cannot hold it (`run.kit` and `sheet.kit` are then `None`), else `None`;
    - `depth`: `{"recorded": RunDepth|None, "text": str, "problem": str|None}`. `text` is `RESULT_DEPTH_LABELS[...]` or `UNKNOWN_DEPTH_CAPTION`; `problem` is `DOCKER_HINT` or `NO_SITL_HINT` when the depth cannot run here;
    - `review`: the review for a change that validates, else `None`; `problems`: its field errors.
  - `review(view, request) -> dict`: `{"rows": table with columns ("Input", "This run", "New run"), "caption", "change", "kit"}`; `kit` is the reviewed form, to send back. Rows are `change_rows` then `kit_diff`. The caption is plain sentences, each only when it applies: `This starts a new design from "{mission name}".`; who proposed the change ("You picked this from the options the app found." or "The design chat proposed this."); the depth; the design assumptions, when the run does not record them; which kit settings are used; a named payload's datasheet mass and power; and the solver settings kept, reset or started again. `inheritance_text` stays Streamlit's. Where the run records no assumptions or no kit, the "This run" cells read "200 (default, not recorded)". Errors are `ApiError` 422 with every problem at once: locked fields, types and bounds in form labels, a blank knob (`"{label}: enter a number"`), a knob outside its range, kit errors. A change of nothing is 422 with `NO_CHANGE`, the plain label and no field errors.
  - `rerun_spec(view, request, aero_available, sitl_available) -> RunSpec`: validates again, and uses the recorded depth. A missing depth on a run that records none is 422 `"Choose how thorough the re-run should be."`. A missing toolchain is `PipelineError` (409). The origin is `OriginRecord(kind="rerun", parent_run_id=view.run_id)`.
- Routes: `POST /api/runs/{run_id}/rerun/draft`, `/rerun/review`, and `/rerun` → 202 `{"job_id", "clarification": null}`, the shape `asRunStart` already reads. All use `load_finished_run` with `RERUN_RUN_ACTIVE = "This run is still being designed; edit it once it finishes."` and `RERUN_NEEDS_DESIGN = "Only a finished design can be edited and re-run."`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_agent_service.py
def test_rerun_reports_each_artifact(tmp_path, no_key): ...      # on_artifact sees requirements.json first, then sizing.json
def test_a_kit_only_rerun_runs_and_no_change_at_all_is_refused(tmp_path, no_key): ...
# tests/test_api_rerun.py
def test_a_manual_draft_holds_the_runs_own_values(rerun_client): ...        # sheet == run; review None; mission_name locked
def test_a_proposal_draft_comes_with_its_review(rerun_client): ...          # rows == [["Endurance (h)", "2", "1.5"]]
def test_a_knob_proposal_lists_its_knobs_with_bounds(rerun_client): ...
def test_an_out_of_range_proposal_opens_the_sheet_with_its_problem(rerun_client): ...   # review None, one problem
def test_review_lists_requirements_assumptions_knobs_and_kit(rerun_client): ...
def test_review_reports_every_problem_at_once(rerun_client): ...
def test_no_change_is_422_in_streamlits_words(rerun_client):
    client, run_id = rerun_client
    body = _review(client, run_id).json()  # _review posts the draft's own sheet back, with any edits given
    assert body["message"] == "'No edits' does not change anything in this design" and body["field_errors"] == []
def test_a_run_without_kit_settings_says_so(rerun_client): ...              # Review Focus 2; an untouched kit is no change
def test_the_reviewed_change_runs_with_live_stages(rerun_client): ...
    # 202 → queued, started, step, stage (cards), done; origin.json == {"kind": "rerun", "parent_run_id": parent};
    # the summary's lineage has the change, the source and fabrication_changes; the new run's GET has the lineage line
def test_the_parents_kit_settings_are_inherited(rerun_client): ...          # the untouched kit → the parent's fabrication.json, every digit
def test_a_depth_this_machine_lacks_blocks_the_rerun(rerun_client): ...     # Review Focus 5: draft problem; POST 409; no job
def test_an_unknown_depth_must_be_chosen(rerun_client): ...
@pytest.mark.parametrize("case", ["unknown", "active", "interrupted", "queue_full", "bad_source", "extra_key"])
def test_refusals(rerun_client, case): ...                                  # 404, 409, 409, 409, 422, 422
def test_a_rerun_waits_for_the_design_in_progress(rerun_client): ...        # queued event with position 1
# tests/test_dev_runners.py
def test_slow_run_paces_a_rerun(monkeypatch): ...   # a spec with .rerun reaches agent_service.rerun through slow_run
```

- [ ] **Step 2: Run** `pytest tests/test_api_rerun.py tests/test_agent_service.py -k "rerun or kit_only"`. Expected: `ModuleNotFoundError`, and `TypeError: rerun() got an unexpected keyword argument 'on_artifact'`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest tests/test_api_rerun.py tests/test_agent_service.py tests/test_api_runs.py tests/test_api_jobs.py tests/test_dev_runners.py tests/test_streamlit_free.py tests/test_ui.py -k "not explore_improvements"`. Expected: all passed.
- [ ] **Step 5: Commit** `feat: edit-and-rerun routes: draft, review, and the reviewed change on the design worker`

---

### Task 7: Acceptance: explore and re-run on a reopened run match the live run

**Files:**
- Test: `tests/test_api_reopened_followup.py`

A failure here is a bug in the reader or in Tasks 4-6. Fix it there, with its own failing test first.

- [ ] **Step 1: Write the tests** (a live `agent_service.run`, then a fresh server that has only the folder)

```python
def test_explore_on_a_reopened_run_matches_the_live_run(tmp_path, catalog, monkeypatch): ...
    # explore_improvement with time_budget_s=math.inf, so both searches complete
    # live = option_cards([o.to_json() for o in agent_service.explore(view, catalog)], view, saving=True)
    # POST …/explore on the fresh server gives options.alternatives == live; a third server's GET still does

@pytest.mark.parametrize("case", ["manual", "kit", "chat_knob"])
def test_a_rerun_of_a_reopened_run_matches_the_live_run(tmp_path, catalog, case): ...
    # live child: agent_service.rerun(view, change, source, ..., fabrication=kit)
    # reopened child: draft → review → rerun through the API
    # equal JSON in requirements, assumptions, fabrication, sizing, bom, cost and critic_log; equal status and lineage
```

- [ ] **Step 2: Run** `pytest tests/test_api_reopened_followup.py`. Expected: all passed. A failure names the file or key that differs.
- [ ] **Step 3: Commit** `test: explore and re-run on a reopened run match the live run`

---

### Task 8: Web types, guards and fixtures

**Files:**
- Create: `web/src/api/optionGuards.ts`, `web/src/api/rerunGuards.ts`, their tests, `web/src/test/fixtures/rerun_draft.json`
- Modify: `web/src/api/types.ts`, `guards.ts` (schema `fabrication.form`), `runDetailGuards.ts`, `web/src/test/fixtures/index.ts`
- Test: also `web/src/api/runDetailGuards.test.ts`, `guards.test.ts`, `tests/test_api_rerun.py` (fixture parity)

**Interfaces** (field names as in Tasks 3-6):
- `KitForm {values: Record<string, number | null>; sheets: KitRow[]; tubes: KitRow[]; rods: string; dbox: string}`, `KitRow = Record<string, string | number | null>`.
- `KitFormSchema`, on `Schema.fabrication.form: KitFormSchema | null`; null for an older server, whose sheet then has no kit section.
- `OptionCard`, `OptionCards`, `RunOptions`; `Suggestion = {kind: "chat", text, message} | {kind: "explore", text} | {kind: "review", text, source, change}`.
- `RunDetail` gains `options: RunOptions` and `suggestions: Suggestion[]`. `ExploreResponse {options, suggestions, warning, spoken}`.
- `ChangeJson = Record<string, unknown>` and `RerunSource`. `RerunDraft`, `RerunReview {rows: DataTable; caption: string; change: ChangeJson; kit: KitForm}` and `KnobField` mirror Task 6. `ReviewBody` and `RerunBody` are the request types.
- `RunRequestBody` gains `kit?: KitForm`.
- `options`, `suggestions` and unknown chip kinds are tolerant: a bad part drops only itself, and a missing block reads as nothing to show. `asRerunDraft` and `asRerunReview` are strict (`bad_response`), because a half-read draft must never be run. `change` is opaque and carried untouched.

- [ ] **Step 1: Write the failing tests**

```ts
test("the fixture's options and suggestions read through the guard", ...);
test("a bad card or chip drops only itself; an unknown chip kind is dropped", ...);
test("a record from before 5b reads with no options and no suggestions", ...);
test("a draft missing its sheet, or a review without a change, is bad_response", ...);
test("a schema without the kit form reads as null", ...);
```
```python
def test_the_web_draft_fixture_has_the_servers_keys(rerun_client): ...   # top level, run, sheet, kit, knobs[0], depth, review
```

- [ ] **Step 2: Run** `vitest src/api`. Expected: failures on missing modules.
- [ ] **Step 3: Implement.** `rerun_draft.json` is the coast run with a chat proposal: endurance 2 → 3 and aspect ratio 12 → 14, a review of both, and a label holding `<img src=x onerror=alert(1)>`.
- [ ] **Step 4: Run** `vitest && npm run typecheck`, then `pytest tests/test_api_rerun.py tests/test_api_run_detail.py`. Expected: all passed.
- [ ] **Step 5: Commit** `feat: web types and guards for options, suggestions, the kit form and re-runs`

---

### Task 9: The kit settings section on the mission sheet, sent with new runs

**Files:**
- Create: `web/src/sheet/kitModel.ts`, `KitSection.tsx`, `KitTable.tsx`, `kitModel.test.ts`, `KitSection.test.tsx`
- Modify: `web/src/mission/missionState.ts`, `selectors.ts`, `web/src/run/useDesignGate.ts`, `designRules.ts`, `web/src/app/useRunMoment.ts` (`isUntouched`), `Shell.tsx`, `web/src/sheet/AssumptionsSection.tsx` and its test (the "Laser kit … later version" note goes), `MissionSheet.css`

**Interfaces:**
- `kitModel.ts`: `kitFields(form: KitFormSchema): AssumptionField[]`, so the assumptions' bound checks and wording apply; `kitErrors(form, kit): ReadonlyMap<string, string>` (blank, out of bounds, `ENTER_A_WHOLE_NUMBER = "Enter a whole number."`); `isKitChanged(a, b): boolean`; `kitInputId(key) = "kit-" + key`. Table and list problems are the server's to report.
- `KitSection({form, kit, base, errors, words, onChange, onReset})`:
  - a `<details>` with summary "Laser kit settings · default" or "Laser kit settings · N changed", which opens itself when an error appears, as the assumptions do;
  - the core fields, the two tables, the two lists, then a nested `<details>` for the advanced fields, and "Reset to defaults";
  - `words: {same, changed, reset}` and `base` let Task 11 mark against a run instead of the defaults.
- `KitTable({table, rows, onChange})`: a native `<table>`. Each input is named `"{noun} {row number} {column}"`. "Add row" focuses the new row's first cell. Remove is named `"Remove {noun} {row number}"` and focuses the next row's Remove, else Add row.
- `MissionState` gains `kit: KitForm | null` and `kitDefaults: KitForm | null`; actions `setKit {kit}` and `resetKit`. `newDesign` resets the kit; picking a reference leaves it, as in Streamlit. `buildRunRequest` sends `kit` only when it differs from the defaults. A changed kit makes the page "touched", so auto-resume never discards it.
- `useDesignGate` takes `kitForm` and `kit`, and returns `kitErrors`. They count in `designBlocker` and come last in `firstInvalidFieldId`.

- [ ] **Step 1: Write the failing tests**

```tsx
test("the section shows the schema's fields, units and help, collapsed, with its count", ...);
test("a changed bed width is sent with the run; an untouched kit is not sent", ...);          // through the Shell
test("a blank or fractional whole-number field blocks Design and Design takes you to it", ...);
test("rows are added and removed by keyboard and focus follows", ...);
test("the server's Laser kit errors are listed in the thread", ...);                          // 422 field_errors
test("New design resets the kit; a reference keeps it", ...);
test("a schema without the kit form shows no kit section", ...);
```

- [ ] **Step 2: Run** `vitest src/sheet src/mission src/run src/app`. Expected: the new tests fail on missing modules.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `vitest && npm run typecheck`. Expected: all passed.
- [ ] **Step 5: Commit** `feat: laser kit settings on the mission sheet`

---

### Task 10: Options, explore, follow-up chips and "Review this change" on the results screen

**Files:**
- Create: `web/src/results/useExplore.ts`, `OptionsPanel.tsx`, `FollowUps.tsx`, `optionsCopy.ts`, `Options.css`, `web/src/rerun/useOpenRerun.ts`, `OptionsPanel.test.tsx`, `FollowUps.test.tsx`, `tests/test_web_rerun_constants.py`
- Modify: `web/src/results/ResultsScreen.tsx`, `OverviewPanel.tsx`, `designPanels.tsx` (`PanelProps`), `RunChat.tsx`, `ChatEntryView.tsx`, `chatCopy.ts` (`REVIEW_LATER` goes; `REVIEW_CHANGE` comes)

**Interfaces:**
- `useOpenRerun(runId, onOpened: (draft: RerunDraft) => void)` returns `{opening: boolean; error: string | null; open: (source, change: ChangeJson | null) => void}`. It posts `…/rerun/draft`, one at a time, and aborts on unmount.
- `useExplore(runId, options, suggestions)` returns `{options, suggestions, exploring, error, warning, spoken, explore}`, one at a time, aborted on unmount. Its state lives in `ResultsScreen`, so changing tabs keeps it.
- `ResultsScreen` gains `onOpenRerun: (draft: RerunDraft) => void`, an "Edit and re-run" button before the download, and the selected tab lifted out of `LoadedResults`.
- `OptionsPanel` sits after the verdict on Overview: the note, the explanation (text with its line breaks), the closure cards, then "Explore alternatives" with its help text when `can_explore`, and the "Alternatives" cards. It renders nothing when there is nothing to show. A card's button shows "Select" and is named `Select: {title}`.
- `FollowUps` is a list named "Follow-ups" in the dock, between the chat log and the box.
  - A chat chip sends its message through the chat's own `submit`, leaving typed text alone. It is `aria-disabled` while a question is in flight or when the chat is closed, and the group is described by the same one-line reason as the box.
  - An explore chip runs `explore`; a review chip opens the draft. Neither needs an LLM.
- Focus and announcements:
  - while opening, exploring or sending, the pressed control stays focusable and `aria-disabled`;
  - when explore ends and focus is still on the control that started it, or on `<body>`, Overview is selected and the "Alternatives" heading takes focus; otherwise focus stays put;
  - `spoken`, the errors and the warning go through the results heading's status region, and errors and warnings also show beside the control.

- [ ] **Step 1: Write the failing tests**

```tsx
test("closing options are cards with the server's words; the rest are lines", ...);        // hostile label stays text
test("exploring shows the busy text, then the alternatives, and says so once", ...);
test("a second press sends nothing", ...);
test("explore from a chip on the Report tab ends on the Alternatives heading", ...);
test("explore that ends while the user types in the chat leaves focus there", ...);
test("a failed explore says why once and can be pressed again", ...);
test("a chat chip asks its question and keeps the typed text", ...);
test("with no LLM the chat chips are off with the reason; explore and review chips work", ...);
test("a proposal's Review this change opens the draft with source chat and its change", ...);
test("Edit and re-run opens a manual draft; a refusal is shown and spoken once", ...);
```
`tests/test_web_rerun_constants.py` pins `EXPLORE_LABEL`, `EXPLORE_HELP`, `EXPLORE_BUSY_TEXT`, `ALTERNATIVES_HEADING`, `SELECT_LABEL`, `REVIEW_CHANGE` and `EDIT_LABEL` to `option_text`, `chat_text` and `edit_change`.

- [ ] **Step 2: Run** `vitest src/results` and `pytest tests/test_web_rerun_constants.py`. Expected: the new tests fail.
- [ ] **Step 3: Implement.** The Shell passes a no-op `onOpenRerun` until Task 12.
- [ ] **Step 4: Run** `vitest && npm run typecheck`, then `pytest tests/test_web_rerun_constants.py tests/test_web_chat_constants.py`. Expected: all passed.
- [ ] **Step 5: Commit** `feat: explore alternatives, follow-up chips and reviewable proposals on the results screen`

---

### Task 11: The sheet marks changes against a run

**Files:**
- Create: `web/src/sheet/rowMarks.ts`, `web/src/rerun/rerunState.ts`, `rowMarks.test.ts`, `rerunState.test.ts`
- Modify: `web/src/sheet/MissionSheet.tsx`, `SheetField.tsx`, `AssumptionsSection.tsx`, `KitSection.tsx`, `MissionSheet.css`

**Interfaces:**
- `rowMarks.ts`: `RunMarks {values: Record<string, FieldValue>; locked: Record<string, string>}`; `AS_IN_RUN = "as in the run"`; `changedText(was: string) = "changed, was {was}"`, with `was` from `formatFieldValue`.
- `MissionSheet` takes `runMarks?: RunMarks`. With it, the legend reads "changed" / "as in the run", each row's badge comes from the marks instead of its origin, and a locked field is off with its reason in its description. Without it, nothing changes.
- `AssumptionsSection` takes the same `words` prop as `KitSection`, defaulting to today's strings, plus `locked`. For a re-run the reset button reads "Back to the run's values".
- `rerunState.ts`: `RerunState {draft: RerunDraft; values; assumptions; kit; knobs: Record<string, number | null>; depth: RunDepth | null; review: RerunReview | null}`.
  - `initRerun(draft, defaultDepth): RerunState` starts from `draft.sheet` and `draft.review`. `depth` is `null` when the run records its own.
  - `rerunReducer` actions: `edit {changes}`, `setAssumption`, `resetAssumptions`, `setKit`, `resetKit`, `setKnob`, `setDepth`, `reviewed {review}`, `editValues`. Every edit clears `review`, so a stale review can never be run. Locked keys are ignored.
  - `reviewBody(state): ReviewBody` and `rerunBody(state): RerunBody`. `rerunBody` throws without a review, and always sends the review's `kit` untouched.

- [ ] **Step 1: Write the failing tests**

```ts
test("a proposal starts on its review with the sheet already changed", ...);
test("any edit clears the review", ...);
test("the body to run is the reviewed change, untouched", ...);          // toBe, not toEqual
test("the kit to run is the review's, untouched", ...);
test("a locked field cannot be edited", ...);
```
```tsx
test("a changed field says what it was; the rest say as in the run", ...);
test("a locked field is off and described by its reason", ...);
test("without marks the sheet shows origins as before", ...);
```

- [ ] **Step 2: Run** `vitest src/sheet src/rerun`. Expected: the new tests fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `vitest && npm run typecheck`. Expected: all passed, with the existing sheet tests unedited.
- [ ] **Step 5: Commit** `feat: the mission sheet marks changes against the original run`

---

### Task 12: The re-run screen and its wiring

**Files:**
- Create: `web/src/rerun/useRerun.ts`, `RerunScreen.tsx`, `rerunCopy.ts`, `Rerun.css`, `RerunScreen.test.tsx`, `web/src/app/rerun.test.tsx`
- Modify: `web/src/app/useRunMoment.ts`, `Shell.tsx`, `web/src/test/shellHarness.tsx`, `tests/test_web_rerun_constants.py`

**Interfaces:**
- `Moment` gains `{kind: "rerun"; run: ShownRun; missionName: string}`. `useRunMoment` gains `openRerun()`, `cancelRerun()` and `rerunStarted(jobId, signal)`. `sheetReadOnlyReason` gives `"Read-only while you review. Edit the values to change them."` when a review shows, else `null`.
- `useRerun({scope, onStarted})` owns the `RerunState | null` and the two posts. `review()` and `start()` each run one at a time under the mission scope, so New design, Watch and opening a run cancel them. If the scope ends while a start is in flight, the jobs list refreshes, as for a new design.
- `RerunScreen`, one `<h2>` and one status region:
  - **edit step:** heading "Edit and re-run: {mission name}", one line pointing to the sheet, the knob boxes when the draft has knobs, `kit_note`, the server's problems as a list headed "Fix these first", then "Review changes" and "Cancel". "Review changes" also sits in the sheet's footer, where Design aircraft normally is, with `designBlocker`'s reason;
  - **review step:** heading "Review the change", the caption, the rows as a `DataTableView` with row headers, the depth note, then "Re-run", "Edit the values" and "Cancel". Re-run is `aria-disabled` with the reason when `depth.problem` is set.
- The sheet's footer shows "How thorough: {depth.text}" in place of the picker. When the run records no depth, the picker stays, with that caption.
- Server field errors that name a sheet field are also marked on it (`splitFieldErrors`).
- The Shell renders the sheet from the re-run state while this moment shows. The describe box is hidden, and the parent run's rail row stays current. The mission draft, thread and unsent text are untouched.
- Focus: opening → the step's heading. Review succeeds → "Review the change". Review refused → focus stays on the button and the status says why once. "Edit the values" → the first changed field on the sheet, else the heading. Cancel → the results heading (`shouldTakeFocus: true`). Re-run accepted → the Designing heading (its existing rule). Re-run refused → focus stays, the status says "Re-run not started: {message}", and the review stays.
- `DESIGNING_COMPOSER_REASON` becomes "A design is running; ask about it once it finishes. New design starts over."

- [ ] **Step 1: Write the failing tests** (`app/rerun.test.tsx` through the real Shell)

```tsx
test("edit, review and re-run, by keyboard only", ...);
  // Edit and re-run → heading focused; Endurance 2 → 3 marked "changed, was 2.0"; Review changes → rows shown, heading focused;
  // Re-run posts exactly the reviewed change, source manual → Designing
test("a chat proposal, an option card and a review chip all open on the review", ...);
test("Edit the values returns to the sheet at the first changed field, and the old review cannot be run", ...);
test("the sheet is read-only during the review and says why", ...);
test("refused reviews list every problem, mark the sheet fields and are said once", ...);
test("Re-run is off with the depth's reason", ...);                       // Review Focus 5
test("an unknown depth shows the picker and sends the choice", ...);
test("a busy queue keeps the review and says Re-run not started", ...);
test("a double press starts one re-run", ...);
test("Cancel returns to the results heading; the mission draft and typed text are untouched", ...);
test("opening another run or New design leaves the re-run and cancels its requests", ...);
test("the re-run screen has one status region and no describe box", ...);
```
Pin `REVIEW_HEADING`, `RERUN_LABEL`, `CANCEL_LABEL` and `RERUN_NOT_STARTED` in `tests/test_web_rerun_constants.py`.

- [ ] **Step 2: Run** `vitest src/rerun src/app`. Expected: the new tests fail.
- [ ] **Step 3: Implement.** If `Shell.tsx` passes about 300 lines, move the sheet's two forms (draft and re-run) into `web/src/app/ShellSheet.tsx`.
- [ ] **Step 4: Run** `npm run coverage && npm run build`, then `pytest tests/test_web_rerun_constants.py`. Expected: all passed, coverage at least 80 % on every measure, `✓ built` and the chunk check ok.
- [ ] **Step 5: Commit** `feat: edit and re-run with a review step, for edits, chat proposals and options`

---

### Task 13: README, the full suites, and the browser check against Docker

**Files:**
- Modify: `README.md` (lines 65-67, 542-549, the endpoint table, line 584, lines 590-601, the run-files table)

- [ ] **Step 1: Update `README.md`.**
  - Lines 65-67: drop "The new UI does not yet have explore alternatives, edit-and-rerun or the kit settings editor (Phase 5b); use the classic form for those." Keep the `--build` advice.
  - The Phase 5b sentence becomes: "On a design that works, Explore alternatives checks what would make it lighter and saves the answer to the run folder. Edit and re-run reopens the mission sheet with that run's values, marks what you change, and lists old → new before anything runs; chat proposals and explore options open the same review. The laser kit settings are a section of the mission sheet."
  - State what a re-run cannot change, in either UI: the mission name, custom sensor type, EPP densities and going back to size class "auto". Those need a new design.
  - Add endpoint rows for `/chat`, `/explore`, `/rerun/draft`, `/rerun/review` and `/rerun`; remove "Chat, explore and re-run endpoints come with the later phases."
  - Add `explore.json` to the run-files table.
  - `grep -rnE "later version|Phase 5b|yet have" README.md web/src src/api src/ui` finds nothing stale.
- [ ] **Step 2: Full Python suite.** `pytest` over all of `tests`, split into 4 shards run in parallel (5a needed hours in one process). Expected: no failures; Docker-only tests skip.
- [ ] **Step 3: Full web suite.** `npm run coverage && npm run build`. Expected: all passed.
- [ ] **Step 4: Build the `web` service without touching the shared image or port.** `isr-forge:latest` is used by the running classic UI and by other branches, so write a compose override in the session scratchpad:

```yaml
services:
  web:
    image: isr-forge:web5b
    ports: !override ["127.0.0.1:8091:8090"]
    volumes: !override ["<scratchpad>/web5b-outputs:/app/outputs", "./data:/app/data"]
    environment:
      ISR_FORGE_LLM_PROVIDER: custom
      ISR_FORGE_LLM_BASE_URL: http://host.docker.internal:8099/v1
      ISR_FORGE_LLM_API_KEY: local-test-key
      ISR_FORGE_MODEL: scripted
```
  Port 8099 is a small OpenAI-compatible stub in the scratchpad. It answers the chat's structured reply with one what-if and one proposal, so no real key or network is used. Run `docker compose -p web5b --project-directory . -f docker-compose.yml -f <override> up --build -d web`.
- [ ] **Step 5: Python 3.11 check in that image.** `docker run --rm isr-forge:web5b pytest -q -p no:cacheprovider tests/test_option_text.py tests/test_edit_change.py tests/test_kit_form.py tests/test_explore_store.py tests/test_agent_service.py tests/test_api_explore.py tests/test_api_suggestions.py tests/test_api_rerun.py`. Expected: all passed.
- [ ] **Step 6: Browser pass at http://127.0.0.1:8091** (Playwright, keyboard only where the table says so). Screenshots go in `.superpowers/sdd/2026-12-22-web-ui-phase5b-explore-rerun/screens/`.

| Check | Expected |
|---|---|
| Pick the G1 reference, set the kit bed to 500 mm, run at full depth | stage cards stream; `fabrication.json` has 0.5 |
| Explore from the chip | busy text, cards, focus on "Alternatives", `explore.json` written |
| Reload during a second explore, press again, then reopen the run | refused in words while it runs; the new result shows afterwards |
| Ask the chat, then "Review this change" | the review opens with the proposal; the sheet marks it |
| Edit and re-run, keyboard only: one requirement, one assumption, one kit value | every change listed old → new; full-depth stages stream; the kit is inherited or edited as reviewed |
| `docker compose … restart web`, reopen the parent and the child from history | alternatives, chat and lineage are there; a re-run from the reopened parent works |
| Results numbers against the run folder's JSON | identical |
| Restart without the LLM variables | chat chips off with the reason; explore and review chips work |
| Copy an old run (no `run_stages`, no `fabrication.json`) into the outputs folder | the depth picker and the kit note show; the re-run works |
| The classic UI on the same outputs folder (`ui`, port 8502, same override method) | opens; explore and Edit and re-run behave as before |
| Both themes | focus rings visible; no page scroll sideways at 1280 px |

  Fix defects in the task that owns the code, test first. VoiceOver and widths below 1280 px stay with Phase 6.
- [ ] **Step 7: Clean up** the `web5b` compose project, the `isr-forge:web5b` image, the stub and the scratch outputs. Leave `isr-forge:latest` and the running `ui` container alone.
- [ ] **Step 8: Commit** `docs: README for Phase 5b (explore, edit and re-run, kit settings)`

---

## Overlaps with `feat/pod-boom-shape`

No source file under `src/` is edited by both plans. Whichever branch merges second has to handle:
- `README.md`: different sections; expect at most a small text conflict;
- `web/src/test/fixtures/schema.json`, `references.json` and `report.md`: generated. Take either side, then run `python -m scripts.dump_web_fixtures`;
- `web/src/test/fixtures/run_detail.json`: both may change it; keep both;
- new sizing knobs or `FabricationSettings` fields: the review and the kit form read the models, so they appear by themselves. A new kit field needs a description, which the form uses as its label;
- Task 7's results move with the new pod shape, but its tests compare two runs, so no pinned value changes.

## Self-review

**1. Spec coverage**

| Requirement | Task |
|---|---|
| Goal 4: explore, edit-and-rerun with review | 4, 6, 10-12 |
| Follow-up suggestions (user decision 1) | 5, 10 |
| Mission sheet reused, changes marked, one review (user decision 2) | 6, 11, 12 |
| Kit editor on new runs and re-runs, inherited (user decision 3; decision 9) | 3, 6, 9, 11 |
| `on_artifact` on re-runs; `origin.json` `rerun` | 6 |
| No change, invalid values, busy, active, unknown or unavailable depth | 6, 12 |
| Explore saved; a reopened run shows it | 4, 13 |
| Acceptance: reopened = live for explore and re-run | 7 |
| Shared Streamlit-free modules, Streamlit tests as proof | 1, 2, 3 |
| "Review this change" on chat proposals | 10, 12 |
| No LLM: chat chips off, the rest work | 10, 13 |
| Parity wording; README's list of gaps | 1-3, 10, 12 (pins), 13 |
| Focus, one status region, keyboard only | 9-12, 13 |
| Full suites; Docker `web` check | 13 |

**2. Step scan:** code steps name files, signatures, strings and status codes. Bodies are left out unless a rule needs stating (implied values, labels, claim release). Test names with `...` carry their assertions in the comment or the name.

**3. Type consistency:** `option_cards` (4) feeds 5, 7 and 8. `KitForm` (3) feeds 6, 8 and 9. `RerunDraft`, `ReviewBody` and `RerunBody` (6, 8) feed 10-12. `words` on `KitSection` (9) is reused in 11. `useOpenRerun` (10) hands its draft to `initRerun` (11) through `onOpenRerun`, wired in 12.

**4. Review Focus:** five lines, each with a named test in the task that owns the code.

**5. Proportion:** longer than the spec, because it fixes the wording, request shapes and focus rules the spec leaves open, and a little over half the length of the 5a plan. Code blocks are test names, assertions and one compose override.
