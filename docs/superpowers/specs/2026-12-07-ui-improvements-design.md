# UI improvements: asked-vs-got results, a single start path, edit-and-compare

Date: 2026-12-07 · Branch `feat/ui-improvements` (from master `2620393`) · Status: draft for approval. The user's
answers and the controller's calls are folded in, and each is marked "user's decision" or "controller's call".

Three changes to the Streamlit UI (`src/ui/`). They are built in this order, and each one ships on its own:
**Step 1** asked-vs-got summary → **Step 3** single start path and readable progress → **Step 2** edit and compare
runs. (The numbers follow the original UI review, and the build order is the user's.) Line references are to `2620393`.

## Intent and why

The page shows the engine's work but hides the answer to the designer's real question: *did I get what I asked
for, and what did the tool decide for me?* The six headline tiles (`app.py:319-326`: MTOW, DoD group, critic
iterations, L/D, static margin, SITL) leave out endurance, range, span and cost, and none of them shows a choice the
tool made. At 8 h on "auto", the tool switched to a petrol hybrid, and the only trace was the Propulsion row of the Sizing table.
A refusal is shown three times in engine wording: `STATUS_TEXT["not_converged"]` (`app.py:66`), the `NON-CONVERGENCE: …`
warning (`nodes.py:292`), and the "Sizing did not converge" error (`app.py:462`). Getting started means
reading past jargon checkboxes and expanders, and the progress box prints tool-call log lines. Trying one change
needs an option card or the chat, and history rows look the same apart from their ids.

## Goals, non-goals, anti-goals

Goals
- The first thing under the mission name is one plain sentence saying whether it works, then a small Asked / Got table.
- Every choice the tool made for an "auto" input is shown as a choice: Asked "auto", Got the value, marked "chosen", with the reason why.
- One path down the page: example → requirements → Advanced (collapsed) → Design. Every number field gets a tooltip.
- Progress reads "Step 2 of 6: picking parts · 0:04". It is never a raw log line.
- Any input can be changed and re-run from the results. The history becomes a table that compares runs, and Open restores a run's inputs.

Non-goals
- No change to the physics, the critic's gates, the explorer or the report. No FPV UI (FPV step 1 stays out of the UI).
- No new run outputs, except two structured fields that Step 1 adds to the run state: the propulsion choice reason
  (B2) and the failure kind (B3). Step 1 therefore touches `src/agent/nodes.py`, `src/agent/critic.py`,
  `src/schemas/state.py` and `src/tools/sizing/mission_solver.py`, as well as `src/ui/`.
- No redesign of the design tabs, the option cards' content, the chat, or the Laser kit and Design assumptions panels.

Anti-goals (a review must reject any of these)
- Never hide a failure, a warning or a choice the tool made. A shorter wording always comes with the raw detail one click away
  (in the Critic tab or the "Technical detail" expander).
- Never show a figure the run did not compute. A missing value reads **"not computed"**, or "not run (quick check)" when a
  stage was skipped. It is never a guess, an echo of the request presented as a result, or a number derived in the UI.
- Never claim more than the tool checked. For example, a refusal reads "found no battery-electric fixed-wing that…", never "no design can…".
- Never parse a message string to recover a fact. Reasons and failure kinds come from structured fields.

## Constraints

- Streamlit, with the existing structure: `app.py` lays out, pure helpers in `presenters.py` and its siblings are unit-tested
  without Streamlit, and `design_loop.py` owns the session keys `runs`, `last_run` and `pending_change`.
- Tests: pytest plus `streamlit.testing.v1.AppTest` (`tests/test_ui.py`, `tests/test_ui_requirements.py`). Every new text
  builder is a pure function with unit tests, and the AppTest tests assert on the visible text and widget keys. TDD, as in CLAUDE.md.
- All shown text from LLM output or the designer goes through `defang` / `inline`, as it does today.
- Run times measured on the host: about 1–3 s for a quick pass, about 20 s for a refused run (the explorer), and minutes for a full run.

---

## Step 1: "Asked vs got" at the top of the results

### Approaches
- **A. A verdict line plus an Asked / Got table, with the tiles removed (recommended).** This answers the question directly, and the
  engine numbers stay in the tabs.
- B. Keep the tiles and add a verdict line above them. Cheaper, but the "not run" tiles and the jargon stay at the top.
- C. Keep the tiles but swap their contents (endurance, span, cost…). There is still no place to show Asked vs Got or the choices made.

### Screen (converged, quick check on the host; figures illustrative, limits from `GROUP_UPPER_KG`)
```
G1 electric fixed-wing
✅ Works: 1 kg for 2 h on station, 15 km radius. Electric, runway take-off.
                   Asked              Got
  Time on station  2.0 h              2.0 h + 23% reserve
  Total flight time                   2.6 h (climb, transit there and back, on station)
  Range            15 km radius       sized for it
  Payload          Custom 1 kg, 15 W  sized for 1 kg, 15 W
  Stall speed      ≤ 13.0 m/s         12.6 m/s
  Propulsion       auto               electric · chosen
  Airframe         auto               fixed-wing (pod-and-boom tractor) · chosen
  Size class       auto               Group 1 (US DoD, under 9.07 kg) · chosen
  Weight / span                       7.9 kg / 2.75 m
  Parts cost                          $x – $y (excl. airframe)
Checks: 2 passed · 3 not run (quick check) · simulated flight: not run (quick check)
Payload: … · Avionics: …                      (the existing captions stay)
```
When the run switched propulsion, the Propulsion row reads `auto | series hybrid (petrol generator) · chosen: <reason>`,
where the reason is one of two sentences taken from the recorded `propulsion_choice` (B2 below): "battery-electric could
not close this mission", or "battery-electric closes at {m} kg but is outside the electric envelope (over {max_mtow} kg
or {max_h} h)". The thresholds come from `topology.ELECTRIC_MAX_MTOW_KG` / `ELECTRIC_MAX_ENDURANCE_H` (15 kg, 3 h today) and are never written into the UI by hand.

Refusal (`not_converged` with `sizing is None`):
```
❌ ISR-Forge found no battery-electric fixed-wing that does 8 h with 2 kg: its weight kept growing.
   Closest fixes: Endurance 8 → 7.3 h, or Propulsion electric → series hybrid.   (the option cards follow, unchanged)
   ▸ Technical detail   (the raw NON-CONVERGENCE text and the failed gates' details)
```
The sentence comes from the run's `failure_kind` (B3). "Closest fixes" names the top two closing options inline, in the
explorer's ranked order (user's decision). If the explorer found no closing option, the line reads "No single change
closes it", and an explorer note (`view.explorer_note`) is shown as it is today. Other states: `not_converged` with a sizing
result shows "❌ Does not pass every check:", then one bullet per failed gate from the map below, then the table.
`converged_sitl_failed` shows "⚠️ Sizes and passes the checks, but the simulated flight failed: <sentence>". The Group 3
experimental banner stays above the verdict.

### Data for each row (from `AgentRunView`; "req" means `view.requirements`, "s" means `view.sizing`)
| Row | Asked | Got |
|---|---|---|
| Verdict | `view.status`, req payload, endurance, radius | `s.propulsion_type`, `s.launch_method`; refusal: `failure_kind` sentence + top 2 closing `view.options` via `change_text` |
| Time on station (B1, controller's call) | `req.endurance_hours` | the hours **only together with** the computed reserve: "E h + R % reserve", where R = `installed_reserve(s, view.bom)` (the reserve gate's own figure). Without a BOM the row reads "not computed". The echoed hours are never shown on their own as a result |
| Total flight time (B1, controller's call) | – | the sum of `s.phases[].duration_s` (climb, transit there and back, on station), in hours |
| Range | `req.combat_radius_km` | "sized for it" when the run converged, else "not met". No distance is computed in the UI |
| Payload | `payload_display(req)` + stated kg / W | booked mass and power (`booked_mass_power`). When `bom.payload` (catalogue class) differs, add "parts list uses the *SIGINT receiver* class (2.5 kg, 40 W) as a size reference". This replaces reading it from the two `payload_warnings` |
| Stall speed | `req.max_stall_speed_ms`, or the hand-launch cap when lower (marked "hand-launch cap") | `s.v_stall_takeoff_ms`, else `s.v_stall_ms` (labelled "sea level") |
| Propulsion / Airframe / Launch / Size class | the req field (`propulsion_type`, `airframe_topology`, `launch_method`, `group_constraint`) | the `s` field (`propulsion_type`, `airframe_topology` + `LAYOUT_LABELS[airframe_layout]`, `launch_method`, `dod_group`). The row is shown when Asked is "auto" or differs from Got. Propulsion is always shown, and its reason comes from `s.propulsion_choice` (B2) |
| Weight / span | – | `s.mtow_kg` / `s.wingspan_m`; when `view.cad` exists, add "· {cad.as_built_mass_kg} kg as built" |
| Parts cost | – | `cost_presenters.total_text(view.cost)`; `NOT_PRICED_TEXT` when `view.cost is None` |
| Checks | – | count of `view.gates[].status` (pass / fail / not gated). Gates absent on a no-CAD run read "not run (quick check)". SITL: `view.fcs.passed`, or "not run" |

The six tiles, `HEADLINE_COLUMNS` and the `STATUS_TEXT` banner go away. Critic iterations, L/D and static margin stay in the Sizing,
Aero & CAD and Critic tabs. The `NON-CONVERGENCE:` entry of `view.warnings` is no longer shown as a separate box. Its text moves into
"Technical detail", and the other warnings still show as they do today. The "Sizing did not converge…" error (`app.py:462`) is replaced by the verdict.

### Structured run facts the agent records (controller's calls B2, B3)
The UI never parses a message to find these.
- **B2, `propulsion_choice`** (a new optional `SizingOutput` field, so it reaches `AgentRunView.sizing`; `None` when
  propulsion was not "auto", and records saved before it load as `None`, which shows no reason):
  `PropulsionChoice(chosen, reason: Literal["electric_did_not_close", "outside_electric_envelope"],
  electric_mtow_kg: Optional[float], max_mtow_kg: float, max_endurance_h: float)`. It is set in
  `mission_solver._size_booked` on its fallback branches: the `SizingDivergenceError` branch, and the
  `select_propulsion(...) != "electric"` branch. The limits come from `topology.ELECTRIC_MAX_MTOW_KG` /
  `ELECTRIC_MAX_ENDURANCE_H`. When auto keeps electric, `reason` is `None`, and the row reads "electric · chosen".
- **B3, `failure_kind`**: a new `GateResult.failure_kind: FailureKind | ""` (default `""`), so it is carried in
  `gates_as_dicts`. It is set in `nodes.run_sizing` / `match_cots` (`_sizing_stage` grows into a classifier from the exception
  type) and stored in the `stage_error` dict, and `critic.pipeline_gate` passes it on.
  `FailureKind = Literal["mass_spiral", "beyond_group3", "neither_powertrain", "no_propulsion_match",
  "avionics_wiring", "other"]`. To make `neither_powertrain` distinguishable, `mission_solver._neither_closes` raises a typed
  subclass of `SizingDivergenceError` / `PropulsionMatchError` (or one carrying a flag). It is never recognised by its message text.

### Failure kinds → plain sentence (B3, controller's call)
| Kind | Raised by | Sentence |
|---|---|---|
| `mass_spiral` | `SizingDivergenceError` (one powertrain) | "ISR-Forge found no {propulsion} {airframe} that does {E} h with {P} kg: its weight kept growing." |
| `beyond_group3` | `GroupClassificationError` | "The design closes only above Group 3 (over {GROUP3_UPPER_KG} kg), which ISR-Forge does not design." |
| `neither_powertrain` | `_neither_closes` (auto) | "Neither battery-electric nor hybrid closes this mission." |
| `no_propulsion_match` | `PropulsionMatchError` | "No motor and propeller in the catalogue match this aircraft; no sizing change can fix that." |
| `avionics_wiring` | wiring, link-budget, power-module and `IncompleteAvionicsError` failures | "The avionics cannot be wired or powered as specified (wiring, datalink or power module)." |
| `other` | anything else (e.g. `cots`) | "Sizing did not close.", with the raw detail in a collapsed "Technical detail" |

Every kind's raw detail is also in "Technical detail".

### Gate name → plain sentence (`src/ui/gate_text.py`, `gate_sentence(gate: dict, view: AgentRunView) -> str`)
Every `GateName` in `src/agent/critic.py:45` is covered. Numbers come from structured view fields
(`view.cad`, `view.sizing`, `layouts.static_margin_band`). They are never parsed out of `detail`.

| Gate | Pass | Fail |
|---|---|---|
| `static_margin` | "Stable in pitch (static margin {sm:.0%}, band {lo}–{hi})." | "Not stable in pitch: static margin {sm:.0%} is outside {lo}–{hi}." |
| `lift_to_drag` | "The 3D aerodynamic model agrees with the sizing's glide ratio (within ±15%)." | low + induced: "The 3D model finds more wing drag than sizing assumed; a longer, slimmer wing may fix it." · low + parasite: "The 3D model finds more body drag than sizing assumed; no wing change fixes it." · high: "The 3D model finds less drag than sizing assumed, outside the ±15% agreement band." |
| `collisions_and_group` (CAD) | "Parts fit without clashes, and the built weight stays in Group {g} (under {limit} kg)." | clashes: "{n} part clash(es) in the 3D model{; prop strike}." · over: "Too heavy for Group {g}: built {m} kg vs limit {limit} kg." |
| `collisions_and_group` (no CAD) | "Sized weight stays in Group {g} (under {limit} kg); fit not checked (quick check)." | "Too heavy for Group {g}: sized {m} kg vs limit {limit} kg." |
| `reserve` | "{r:.0%} of the {battery/fuel} left at landing (minimum 15%)." | "Not enough {battery/fuel} left at landing: {r:.0%}, needs 15%." |
| `as_built_agreement` | "The laser-cut kit's built weight matches the sizing." · not gated: "Kit weight check: not applicable (no laser-cut kit)." · passed with a warning: "The kit's built weight differs from the sizing; shown as a warning, not a failure." | "The laser-cut kit's built weight disagrees with the sizing beyond tolerance." |
| `pipeline` / `aero_cad` | – | "The 3D model could not be built or balanced." (detail in Technical detail) |
| `pipeline` / any other stage | – | the `failure_kind` sentence (table above) |
| SITL (`sitl_error`, `fcs.passed` False) | "Simulated flight passed (take-off and roll/pitch steps)." | "Simulated flight failed: the roll/pitch response is outside the limits." · aborted: "Simulated flight could not complete." |

Keeping the map current: an unknown gate falls back to its raw `detail`, labelled "(technical)", and is never dropped. A unit test
iterates `get_args(GateName)` and `get_args(FailureKind)` and fails when either has no sentence.

New pure helpers in a new `src/ui/results_summary.py`: `verdict(view) -> Verdict` (kind, sentence, fixes),
`asked_got_rows(view) -> list[dict[str, str]]`, and `checks_line(view) -> str`.

Folded in: the run caption (`app.py:453`) becomes "Run #3 · `<run_id>`", and the folder path moves to the Files tab. The labels change:
"Combat radius" becomes "Range: radius from base", and "DoD group" becomes "Size class (US DoD group)".

---

## Step 3: a single start path and readable progress

### Approaches
- **A. Reorder plus one run-depth choice plus a step tracker on the UI side (recommended).** All changes stay in `src/ui/`, and the
  mapping is pinned by a test.
- B. The same layout, but the agent emits structured stage events (a new `AgentContext.stage` callback). This is more robust, but it touches
  every node and `pipeline.closed_aero_cad` / `run_sitl`.
- C. Keep the layout and only reword the log lines in `nodes.py`. Cheapest, but the step count and the elapsed time are still missing.

### Screen (top of page)
```
ISR-Forge
Design a Group 1–3 ISR drone from what the mission needs.
Start from an example  [G1 electric fixed-wing (reference) ▾]
[ Fill in the requirements | Describe it in words ]      ← tabs (user's decision); Describe shows the no-LLM note once
  ┌ Mission name … Payload | Mission | Envelope | Avionics | Configuration (every number has a ⓘ) ┐
How thorough?  (•) Quick check (seconds)   ( ) Full design with simulated flight (minutes)
               └ greyed on the host, help: "Needs the Docker image: docker compose up ui"
▸ Advanced: Design assumptions · Laser kit settings · ☐ skip the simulated flight · ☐ show technical log
[ Design aircraft ]
```
While running (in the `st.status` label, and one line written per step):
```
Step 2 of 6: picking parts · 0:04
Step 1 of 6: sizing the aircraft (attempt 2 of up to 9) · 0:09     ← the critic looped
Step 3 of 6: building the 3D model and checking aerodynamics (usually a few minutes) · 0:12
```
The elapsed time updates on each progress event. Streamlit cannot tick it during a blocking call, so the long step says how long
it usually takes. When the run ends, the label is the verdict's first words (e.g. "Run #3: works · 0:02").

### Progress step list and how it maps onto the pipeline (`src/ui/progress.py`)
`plan_steps(described: bool, aero_cad: bool, sitl: bool) -> tuple[str, ...]` and
`StepTracker.on_message(message: str) -> Optional[str]` (it returns the label to show, or None to keep the current one).

| # | Step label | Agent node(s) | Progress message prefix that starts it | In plan when |
|---|---|---|---|---|
| – | reading your request | `parse_requirements` | `parse_requirements:` | description runs only |
| 1 | sizing the aircraft | `run_sizing` | `run_sizing` (a repeat after `design_critic` means attempt n+1) | always |
| 2 | picking parts | `match_cots` | `match_cots:` | always |
| 3 | building the 3D model and checking aerodynamics | `build_aero_cad` → `pipeline.closed_aero_cad` | `Waiting for another design run`, `Building the OpenVSP OML`, `The kit or pod at the balanced wing station` | full |
| 4 | checking the design | `design_critic` | `design_critic:` | always |
| 5 | flying the simulated test | `generate_and_verify_fcs` → `pipeline.run_sitl` | `Generating ArduPilot parameters` | full, without "skip" |
| 6 | finding fixes and writing the report | `compile_report` | `compile_report:` (the "exploring options" variant is labelled "finding the closest fixes") | always |

The totals are fixed from the plan at the start: quick 4, full 6, full without the flight 5, and +1 for a description. A critic loop does not change
the total. It goes back to step 1 and shows "attempt n of up to {MAX_ITERATIONS + 1}". A stage error that jumps straight to the checks
simply skips steps. An unmapped message keeps the current label and is logged at debug level. It never raises. A test records the
messages of a real quick run and asserts that each one maps to a step.
The raw lines still go to the server log (`[Tool]`), and they show in the status box only with "show technical log" on.

### Other details
- The run depth is one radio, `run_depth` ∈ {`quick`, `full`}, plus an Advanced checkbox `skip_flight` labelled "skip the simulated
  flight" (controller's call: the middle depth is kept). They are mapped to the existing `with_aero_cad` / `with_sitl`
  session keys, so `agent_service.run` / `rerun` keep their signatures.
- **Examples load exactly (controller's call).** Picking an example loads every input of that example, the hardware keys
  included. Today `_load_preset` (`app.py:70-73`) skips `presenters.HARDWARE_KEYS`, so the form's default ticked Jetson stays on.
  The reference designs carry no Jetson, so the G1 V-tail example sizes to 7.04 kg instead of 4.857 kg, gets no kit and fails
  the flight test. Remove the skip. `test_preset_change_keeps_avionics_choice` flips to assert that the example's own avionics are
  loaded, and a new test runs the G1 V-tail example from the picker and pins its reference MTOW.
- The tooltips live in `presenters.FIELD_HELP: dict[str, str]`, one line per field with the values the examples use (e.g. endurance:
  "Hours on station. Examples: 1–3 h electric, 12 h hybrid."; ISA offset, relabelled "Day temperature vs standard (°C)": "0 = standard
  day (15 °C at sea level); +20 = a hot day."). A test asserts that every `NUMBER_FIELDS` key and every select has help.
- The no-LLM message shows once, in the Describe tab. The chat's caption becomes "The design chat needs an LLM (see Describe it
  in words)" instead of repeating `NO_LLM_TEMPLATE` (`chat_panel.py:179`).
- Options the explorer never evaluated read "Endurance 5 h: not checked (ran out of time)", not "tried down to 5 — not
  evaluated (time budget)" (`design_loop._tried_row` + `TIME_BUDGET_REASON`).

---

## Step 2: change one thing and compare runs

### Approaches
- **A. An "Edit and re-run" button opens the review panel with every requirement editable, and the history becomes a table (recommended,
  as proposed).** It reuses `render_review_panel`, `_edited_change`, `agent_service.rerun` and lineage.
- B. "Edit" loads the run into the main form, and Design aircraft records the diff as lineage. There is one place to edit, but the form sits
  above the results (Streamlit cannot scroll), and lineage would need guessing.
- C. A side-by-side diff of two chosen runs. Richer, but more than the problem needs.

### Screen
Beside the verdict: `[ Edit and re-run ]`. It opens the existing "Review the change" panel, titled "Edit run #2 and re-run",
with every field of `RequirementChanges` pre-filled from `view.requirements`. Unchanged fields are drawn compactly in an inner
"All inputs" list, and changed fields jump to the top with "old → new". The caption reads: "Applies to a new run based on #2, at its
depth ({Quick check | Full design…}) and with its kit settings." The Re-run and Cancel buttons are unchanged.

**The re-run inherits the parent's run depth and kit settings** (controller's call B4), not the controls' current values.
`run_depth_of(view) -> Literal["quick", "full_no_flight", "full"]` derives the depth: `view.cad is None` means quick, CAD
without `view.fcs` means full without the flight, and both mean full. It is passed as `with_aero_cad` / `with_sitl` to
`agent_service.rerun`, with `fabrication=view.fabrication`. Because the form always shows the inputs of the run on screen
(user's decision), the form and the depth controls are reloaded when the re-run finishes. The panel edits a copy, and the form follows the result.
```
Design history
  #  Change (from run)                  Depth   Result          Weight  Time on station  Cost
  1  first run                          Quick   Works           7.9 kg  2.0 h + 23 %     $x – $y  [Open]
  2  Endurance 2 → 8 h (from #1)        Quick   Works           5.7 kg  8.0 h + 31 %     …        [Open]
  3  Propulsion → electric (from #2)    Quick   Does not close  –       –                –        [Open]
```
Open shows that run, and also loads its inputs into the form (requirements, the hardware keys, and its design assumptions), its kit
settings (as today) and its run depth into the depth controls (B4). The form then shows the caption "Inputs of run #3".
The same loading happens whenever a run finishes, a description run included, so a description fills the form
(user's decision: the form always shows the inputs of the run on screen). Unsaved typing in the form is replaced at that
point, and the caption says whose inputs are shown.

### Data
- `#` is the position in `st.session_state["runs"]`, 1-based. It is the same number as in Step 1's "Run #n" caption.
- Change: for a lineage run, `change_text(lineage.change_set, parent_view, plain=True)` where `parent_view` is the run with
  `run_id == lineage.parent_run_id`, followed by "(from #k)" and the source ("option" / "chat" / "edited"). This always compares
  against the parent run, never the row above (user's decision). For a form run after the first, it shows the diff of the
  `OperationalRequirements` fields against the run whose inputs the form showed when Design was pressed, prefixed "form:" and
  labelled "(from #k)". A description run reads "from description". The first run reads "first run".
- Depth: `run_depth_of(view)`, shown as Quick / Full / Full, no flight.
- Result: the Step 1 verdict kind (`verdict(view).kind`): Works / Flight test failed / Does not close / Error.
- Weight `s.mtow_kg`, Time on station as in Step 1 (B1), Cost `total_text(view.cost)`. Each is "–" when its source is None.
- The manual edit builds a `ChangeSet` with `source="manual"` (already declared at `design_loop.py:51`, unused until now). It holds only the
  fields that differ, and its label comes from `ChangeSet.describe`. `NoChangeError` still blocks a no-op.

New or changed names: `design_loop.open_edit(view)` (on_click, seeds `review_requirements_*` for every field),
`design_loop.history_rows(runs) -> list[dict[str, str]]`, `design_loop.run_depth_of(view)`, `design_loop._open` and
`record_run` (both call `load_inputs(view)` → `presenters.form_defaults` + `assumptions_panel.restore`, a new function, + the
depth keys), and `requirements_diff(old, new) -> tuple[tuple[str, str, str], ...]`.

---

## What's left to the builder
- The file split (`results_summary.py` / `gate_text.py` / `progress.py` vs `presenters.py`), keeping files under 400 lines.
- The exact wording of tooltips and sentences within the rules above, the emoji or icon choice, and the column widths.
- Whether to move the `design_critic` progress call to the start of the node (a one-line agent change).
- Which exception types map to `avionics_wiring`: whatever the wiring, link-budget and power-module checks raise today.
- How to draw the history table with one Open button per row (`st.dataframe` with on-select, or columns per row).
- Group "auto" in the edit panel: `RequirementChanges.group_constraint` cannot express going back to auto (None means
  "unchanged"). Either add a sentinel or leave that one choice to the form, and say so in the panel.
- Updating the tests that will break. In `tests/test_ui.py`: `at.metric` assertions (lines 163-164, 189, 243), the `with_aero_cad` /
  `with_sitl` checkbox handling (155-156, 183-184, 300-301, 393-394), which becomes the `run_depth` radio, and
  `test_rerun_uses_the_stage_checkboxes_at_click_time` (518), which now asserts the parent's depth. Add AppTest coverage for: the
  verdict text for converged and refused runs, the "chosen" marker and its reason on an auto→hybrid run, the step labels from
  a recorded run, the Edit and re-run round trip, and Open filling the form and the depth controls.

## Open questions for the user
None. Questions 1–4 were answered by the user, and question 5 was settled by the controller. Each answer is marked in place above.
