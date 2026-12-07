# UI improvements: asked-vs-got results, a single start path, edit-and-compare

Date: 2026-12-07 · Branch `feat/ui-improvements` (from master `2620393`) · Status: draft for approval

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
- Every choice the tool made for an "auto" input is shown as a choice: Asked "auto", Got the value, marked "chosen".
- One path down the page: example → requirements → Advanced (collapsed) → Design. Every number field gets a tooltip.
- Progress reads "Step 2 of 6: picking parts · 0:04". It is never a raw log line.
- Any input can be changed and re-run from the results. The history becomes a table that compares runs, and Open restores a run's inputs.

Non-goals
- No change to the physics, the critic, the explorer or the report. No FPV UI (FPV step 1 stays out of the UI).
- No new run outputs, except the two small agent changes named in Step 1 and Step 3. Both are optional.
- No redesign of the design tabs, the option cards' content, the chat, or the Laser kit and Design assumptions panels.

Anti-goals (a review must reject any of these)
- Never hide a failure, a warning or a choice the tool made. A shorter wording always comes with the raw detail one click away
  (in the Critic tab or the "Technical detail" expander).
- Never show a figure the run did not compute. A missing value reads **"not computed"**, or "not run (quick check)" when a
  stage was skipped. It is never a guess, an echo of the request presented as a result, or a number derived in the UI.
- Never claim more than the tool checked. For example, a refusal reads "found no battery-electric fixed-wing that…", never "no design can…".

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
✅ Works: 1 kg for 2 h, 15 km radius. Electric, runway take-off.
                 Asked              Got
  Endurance      2.0 h              2.0 h simulated · 23% energy left at landing
  Range          15 km radius       sized for it
  Payload        Custom 1 kg, 15 W  sized for 1 kg, 15 W
  Stall speed    ≤ 13.0 m/s         12.6 m/s
  Propulsion     auto               electric  · chosen
  Airframe       auto               fixed-wing (pod-and-boom tractor) · chosen
  Size class     auto               Group 1 (US DoD, under 9.07 kg) · chosen
  Weight / span                     7.9 kg / 2.75 m
  Parts cost                        $x – $y (excl. airframe)
Checks: 2 passed · 3 not run (quick check) · simulated flight: not run (quick check)
Payload: … · Avionics: …                      (the existing captions stay)
```
When the run switched propulsion, the Propulsion row reads `auto | series hybrid (petrol generator) · chosen: battery-electric
could not close this mission`. That reason holds by construction: `mission_solver` tries electric first under "auto".

Refusal (`not_converged` with `sizing is None`):
```
❌ ISR-Forge found no battery-electric fixed-wing that does 8 h with 2 kg: its weight kept growing past 1797 kg.
   Closest fixes: Endurance 8 → 7.3 h, or Propulsion auto → series hybrid.   (the option cards follow, unchanged)
   ▸ Technical detail   (the raw NON-CONVERGENCE text and the failed gates' details)
```
Other states: `not_converged` with a sizing result shows "❌ Does not pass every check:", then one bullet per failed gate
from the map below, then the table. `converged_sitl_failed` shows "⚠️ Sizes and passes the checks, but the simulated flight failed:
<sentence>". If the explorer found no closing option, the second line is "No single change closes it", and an explorer note
(`view.explorer_note`) is shown as it is today. The Group 3 experimental banner stays above the verdict.

### Data for each row (from `AgentRunView`; "req" means `view.requirements`, "s" means `view.sizing`)
| Row | Asked | Got |
|---|---|---|
| Verdict | `view.status`, req payload, endurance, radius | `s.propulsion_type`, `s.launch_method`; refusal: failed gate (map) + first 2 closing `view.options` via `change_text` |
| Endurance | `req.endurance_hours` | sum of `s.phases[].duration_s`, plus reserve = `installed_reserve(s, view.bom)` (the reserve gate's own figure); without a BOM: "not computed" |
| Range | `req.combat_radius_km` | "sized for it" when the run converged, else "not met". No distance is computed in the UI |
| Payload | `payload_display(req)` + stated kg / W | booked mass and power (`booked_mass_power`). When `bom.payload` (catalogue class) differs, add "parts list uses the *SIGINT receiver* class (2.5 kg, 40 W) as a size reference". This replaces reading it from the two `payload_warnings` |
| Stall speed | `req.max_stall_speed_ms`, or the hand-launch cap when lower (marked "hand-launch cap") | `s.v_stall_takeoff_ms`, else `s.v_stall_ms` (labelled "sea level") |
| Propulsion / Airframe / Launch / Size class | the req field (`propulsion_type`, `airframe_topology`, `launch_method`, `group_constraint`) | the `s` field (`propulsion_type`, `airframe_topology` + `LAYOUT_LABELS[airframe_layout]`, `launch_method`, `dod_group`). The row is shown when Asked is "auto" or differs from Got. Propulsion is always shown |
| Weight / span | – | `s.mtow_kg` / `s.wingspan_m`; when `view.cad` exists, add "· {cad.as_built_mass_kg} kg as built" |
| Parts cost | – | `cost_presenters.total_text(view.cost)`; `NOT_PRICED_TEXT` when `view.cost is None` |
| Checks | – | count of `view.gates[].status` (pass / fail / not gated). Gates absent on a no-CAD run read "not run (quick check)". SITL: `view.fcs.passed`, or "not run" |

The six tiles, `HEADLINE_COLUMNS` and the `STATUS_TEXT` banner go away. Critic iterations, L/D and static margin stay in the Sizing,
Aero & CAD and Critic tabs. The `NON-CONVERGENCE:` entry of `view.warnings` is no longer shown as a separate box. Its text moves into
"Technical detail", and the other warnings still show as they do today. The "Sizing did not converge…" error (`app.py:462`) is replaced by the verdict.

### Gate name → plain sentence (`src/ui/gate_text.py`, `gate_sentence(gate: dict, view: AgentRunView) -> str`)
Every `GateName` in `src/agent/critic.py:45` and every `pipeline` stage is covered. Numbers come from structured view fields
(`view.cad`, `view.sizing`, `layouts.static_margin_band`). They are never parsed out of `detail`.

| Gate / stage | Pass | Fail |
|---|---|---|
| `static_margin` | "Stable in pitch (static margin {sm:.0%}, band {lo}–{hi})." | "Not stable in pitch: static margin {sm:.0%} is outside {lo}–{hi}." |
| `lift_to_drag` | "The 3D aerodynamic model agrees with the sizing's glide ratio (within ±15%)." | low + induced: "The 3D model finds more wing drag than sizing assumed; a longer, slimmer wing may fix it." · low + parasite: "The 3D model finds more body drag than sizing assumed; no wing change fixes it." · high: "The 3D model finds less drag than sizing assumed, outside the ±15% agreement band." |
| `collisions_and_group` (CAD) | "Parts fit without clashes, and the built weight stays in Group {g} (under {limit} kg)." | clashes: "{n} part clash(es) in the 3D model{; prop strike}." · over: "Too heavy for Group {g}: built {m} kg vs limit {limit} kg." |
| `collisions_and_group` (no CAD) | "Sized weight stays in Group {g} (under {limit} kg); fit not checked (quick check)." | "Too heavy for Group {g}: sized {m} kg vs limit {limit} kg." |
| `reserve` | "{r:.0%} of the {battery/fuel} left at landing (minimum 15%)." | "Not enough {battery/fuel} left at landing: {r:.0%}, needs 15%." |
| `as_built_agreement` | "The laser-cut kit's built weight matches the sizing." · not gated: "Kit weight check: not applicable (no laser-cut kit)." · passed with a warning: "The kit's built weight differs from the sizing; shown as a warning, not a failure." | "The laser-cut kit's built weight disagrees with the sizing beyond tolerance." |
| `pipeline` / `sizing` | – | mass spiral: "Found no {propulsion} {airframe} that does {E} h with {P} kg: its weight kept growing past {N} kg." · beyond Group 3: "Too heavy for any supported size class (over Group 3)." |
| `pipeline` / `cots` | – | "No catalogue part fits this design: {message}." |
| `pipeline` / `propulsion_match` | – | "No motor and propeller in the catalogue match this aircraft; no sizing change can fix that." |
| `pipeline` / `aero_cad` | – | "The 3D model could not be built or balanced: {message}." |
| SITL (`sitl_error`, `fcs.passed` False) | "Simulated flight passed (take-off and roll/pitch steps)." | "Simulated flight failed: the roll/pitch response is outside the limits." · aborted: "Simulated flight could not complete." |

Keeping the map current: an unknown gate or stage falls back to its raw `detail`, labelled "(technical)", and is never dropped.
A unit test iterates `get_args(GateName)` and the stage names (`"sizing"`, `"cots"`, `PROPULSION_STAGE`, `"aero_cad"`) and fails
when one has no entry. Recommended small agent change: add a `stage` field to `GateResult` (default `""`, so old runs load), so
the UI need not split the stage name off the front of `detail` ("{stage} failed:"). Telling the mass spiral apart from beyond-Group-3 needs the
exception type. The recommendation is the same field, set to `sizing_divergence` or `group`. Until it exists, match on the prefixes "mass spiral" and "exceeds the Group 3".

New pure helpers in `presenters.py` or a new `results_summary.py`: `verdict(view) -> Verdict` (kind, sentence, fixes),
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
[ Fill in the requirements | Describe it in words ]      ← tabs; Describe shows the no-LLM note once
  ┌ Mission name … Payload | Mission | Envelope | Avionics | Configuration (every number has a ⓘ) ┐
How thorough?  (•) Quick check (seconds)   ( ) Full design with simulated flight (minutes)
               └ greyed on the host, help: "Needs the Docker image: docker compose up ui"
▸ Advanced: Design assumptions · Laser kit settings · Run depth (skip the simulated flight) · Show technical log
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
| 5 | flying the simulated test | `generate_and_verify_fcs` → `pipeline.run_sitl` | `Generating ArduPilot parameters` | full, with the flight |
| 6 | finding fixes and writing the report | `compile_report` | `compile_report:` (the "exploring options" variant is labelled "finding the closest fixes") | always |

The totals are fixed from the plan at the start: quick 4, full 6, full without the flight 5, and +1 for a description. A critic loop does not change
the total. It goes back to step 1 and shows "attempt n of up to {MAX_ITERATIONS + 1}". A stage error that jumps straight to the checks
simply skips steps. An unmapped message keeps the current label and is logged at debug level. It never raises.
`design_critic` emits its message after it evaluates. The builder may move that `_tool` call to the start of the node (a one-line agent change).
The raw lines still go to the server log (`[Tool]`), and they show in the status box only with "Show technical log" on.

### Other details
- The run depth is one radio, `run_depth` ∈ {`quick`, `full`}, plus an Advanced checkbox `skip_flight`. They are mapped to the existing
  `with_aero_cad` / `with_sitl` session keys, so `agent_service.run` / `rerun` and their tests stay unchanged.
- The tooltips live in `presenters.FIELD_HELP: dict[str, str]`, one line per field with the values the examples use (e.g. endurance:
  "Hours aloft. Examples: 1–3 h electric, 12 h hybrid."; ISA offset, relabelled "Day temperature vs standard (°C)": "0 = standard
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
"All inputs" list, and changed fields jump to the top with "old → new". The caption reads: "Applies to a new run based on #2. The form above
is not changed until you open a run." The Re-run and Cancel buttons are unchanged.
```
Design history
  #  Change (from run)              Result            Weight   Endurance  Cost
  1  first run                      Works             7.9 kg   2.0 h      $x – $y   [Open]
  2  Endurance 2 → 8 h (from #1)    Works             5.7 kg   8.0 h      …         [Open]
  3  Propulsion → electric (#2)     Does not close    –        –          –         [Open]
```
Open shows that run, and also loads its inputs into the form (requirements, the hardware keys, and its design assumptions) and its kit
settings (as today). The form then shows the caption "Inputs of run #3".

### Data
- `#` is the position in `st.session_state["runs"]`, 1-based. It is the same number as in Step 1's "Run #n" caption.
- Change: for a lineage run, `change_text(lineage.change_set, parent_view, plain=True)` where `parent_view` is the run with
  `run_id == lineage.parent_run_id`, followed by "(from #k)" and the source ("option" / "chat" / "edited"). For a form run after the first,
  the diff of the `OperationalRequirements` fields against the previous run, prefixed "form:". A description run reads "from description". The
  first run reads "first run".
- Result: the Step 1 verdict kind (`verdict(view).kind`): Works / Flight test failed / Does not close / Error.
- Weight `s.mtow_kg`, Endurance as in Step 1's Got, Cost `total_text(view.cost)`. Each is "–" when its source is None.
- The manual edit builds a `ChangeSet` with `source="manual"` (already declared at `design_loop.py:51`, unused until now). It holds only the
  fields that differ, and its label comes from `ChangeSet.describe`. `NoChangeError` still blocks a no-op.

New or changed names: `design_loop.open_edit(view)` (on_click, seeds `review_requirements_*` for every field),
`design_loop.history_rows(runs) -> list[dict[str, str]]`, `design_loop._open` (it also calls
`load_inputs(view)` → `presenters.form_defaults` + `assumptions_panel.restore`, a new function), and
`requirements_diff(old, new) -> tuple[tuple[str, str, str], ...]`.

---

## What's left to the builder
- The file split (`results_summary.py` / `gate_text.py` / `progress.py` vs `presenters.py`), keeping files under 400 lines.
- The exact wording of tooltips and sentences within the rules above, the emoji or icon choice, and the column widths.
- Whether to add `GateResult.stage` (recommended) or match on prefixes, and whether to move the `design_critic` progress call.
- How to draw the history table with one Open button per row (`st.dataframe` with on-select, or columns per row).
- Group "auto" in the edit panel: `RequirementChanges.group_constraint` cannot express going back to auto (None means
  "unchanged"). Either add a sentinel or leave that one choice to the form, and say so in the panel.
- Updating the tests that will break. In `tests/test_ui.py`: `at.metric` assertions (lines 163-164, 189, 243) and the `with_aero_cad` /
  `with_sitl` checkbox handling (155-156, 183-184, 300-301, 393-394), which become the `run_depth` radio. Add AppTest coverage for: the
  verdict text for converged and refused runs, the "chosen" marker on an auto→hybrid run, the step labels from a recorded run, the
  Edit and re-run round trip, and Open filling the form.

## Open questions for the user
1. **Should the form always show the inputs of the run on screen?** That would mean loading them on Open, after every re-run, and after a
   description run, so a description fills the form. *Recommended: yes.* The cost is that unsaved typing in the form is replaced when a run
   finishes, and the caption "Inputs of run #n" says so.
2. **Is the history's "Change" column measured against the run it was derived from, or against the row above?** *Recommended: the run it was derived from
   (lineage parent), labelled "(from #k)"*, because a re-run of #1 made after #3 would otherwise show a misleading diff.
3. **Should the refusal headline name the two closest fixes inline, or only point to the option cards?** *Recommended: name the top two
   closing options inline*, with the cards below unchanged.
4. **Where does "Describe it in words" go?** *Recommended: a tab beside "Fill in the requirements", under the example picker.* The
   alternative is a section below the form.
5. **Should the middle run depth (3D model and aerodynamics without the simulated flight) be kept?** *Recommended: keep it as an Advanced checkbox
   "skip the simulated flight"*, so the top choice stays two options.
