# Web UI Phase 4 (Results: Mission Control and every tab) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the `finished` branch of Phase 3's ended panel with the Results moment. When a design finishes, the page shows Mission Control's overview and every existing tab:
- the overview: the verdict in words, a KPI strip, a built-in 3D view of the aircraft, the design checks with their plain sentences, the flight-test traces, the mass budget, cost by group, the Asked / Got table and every stage card;
- the tabs: Sizing, Components, Aero & CAD, 3D, Flight test, Critic, Report and Files, with the report, every file and the whole run as one zip.

Every figure on it is a display string the server wrote.

**Architecture:** The server does all the formatting. Additive back-end changes close the gaps between `GET /api/runs/{id}` and Streamlit's results page:
- the KPI tiles;
- a sentence per gate;
- the stage cards of the run folder;
- the electrical tables;
- the critic iterations;
- display text for the chart arrays;
- the zip and viewer.html downloads;
- a new scene endpoint that serves the aircraft's mesh and its flight replay as JSON data.

The browser has five layers:
- tolerant guards (`asRunDetail`, `asSceneData`) that turn server JSON into typed values. Missing keys take defaults, and a broken part drops only itself;
- pure helpers: the report's markdown subset, chart scaling, frame conversion, the replay clock and keyboard orbit steps;
- an imperative three.js scene engine (`createSceneEngine`) with an injectable renderer, so it can be tested without WebGL. It is lazy-loaded in its own chunk;
- plain-props components that render text nodes only;
- one hook (`useRunDetail`) and one screen (`ResultsScreen`), which the shell shows for a `finished` `RunOutcome`.

**Tech Stack:**
- React 18.3.1, TypeScript 6.0.3, Vite 8.4.1, Vitest 5.1.2 + jsdom 31.0.1 + Testing Library (as pinned in Phase 2);
- **new: `three` 0.187.0** and `@types/three` 0.187.0 (dev);
- SVG and CSS for the charts, and a hand-written markdown subset for the report;
- back end: the Phase 1 FastAPI app (Python 3.12, pytest).

**Spec:** `docs/superpowers/specs/2026-12-15-web-ui-design.md` (approved 2026-12-15). Binding here:
- Goal 2 (honest failures), Goal 3 (results) and Goal 5 (no browser-made numbers);
- the Phase 4 line: "Mission Control overview and every tab, 3D iframe, downloads";
- Architecture → 3D: theme, zoom, Shape/X-ray, replay and camera;
- decisions 3 (a reopened run rebuilds from its folder), 9 (display strings, raw arrays only for drawing), 10 (nothing loads from a CDN at run time) and 12 (text nodes; `report_markdown` as markdown with raw HTML disabled).

**User ruling (2026-12-20):** the 3D view is rebuilt inside the page with three.js. This replaces the spec's "run's own `viewer.html` in an iframe" and its postMessage add-on. `viewer.html` stays a downloadable file, unchanged, so Streamlit is unaffected.

Also binding:
- the Phase 3 plan, `docs/superpowers/plans/2026-12-19-web-ui-phase3-designing.md`, and its Global Constraints, which carry over unless restated below;
- the Phase 3 ledger, `.superpowers/sdd/2026-12-19-web-ui-phase3-designing/progress.md`;
- the Phase 2 ledger, `/Users/sauravagarwal/Engineering/agentic-drone-designer/.worktrees/web2/.superpowers/sdd/2026-12-19-web-ui-phase2-setup/progress.md`.

The rulings that bind this phase:
- `RunOutcome` and `EndedRun` are the hand-off. Only `RunEnded`'s `finished` branch is replaced; `question`, `failed` and `lost` keep the Phase 3 panel.
- The outcome is said once. The ended heading takes focus only when `shouldTakeFocus` is true. Otherwise the panel's own status region speaks it.
- The composer and the sheet stay locked until "Back to the mission sheet", and Back focuses the sheet's first field.
- An unknown run status never reads as a verdict.
- Effects create a local `AbortController` (StrictMode-safe, ruling F6).
- Carry to Phase 6: verify the empty-mount-then-speak announcement with a real screen reader. This phase's manual check does it once too, and the carry stays.

**Branch:** `feat/web-ui-phase4`, cut from `feat/web-ui-phase3` at `ef55a11` (PR #4 open). If PR #4 changes under review, rebase onto it.

## Open questions for the user

### Resolved (2026-12-20)

- **Q1 (report):** a built-in renderer for the report's markdown subset, as recommended (Task 7).
- **Q2 (3D):** a new built-in 3D view with three.js (Tasks 5, 10–12). The earlier iframe and theme-bridge task is withdrawn.
- **Q3 and Q4 (downloads):** in-page downloads, plus the zip endpoint, as recommended (Tasks 4 and 15).
- **Q5–Q9:** the coordinator's calls, built as recommended:
  - Q5: history reopening stays in Phase 5;
  - Q6: the thread is docked with the summary and steps; chat comes in Phase 5;
  - Q7: no Phase 5 buttons yet;
  - Q8: six KPI tiles;
  - Q9: the server lists the stage cards.

### New, raised by the 3D ruling

Each has the recommendation the plan is written to.

- **N1. Engine data.** Does any spec control need new engine data? **No.**
  - The spec's controls are theme, zoom, Shape/X-ray, replay and camera. They use only `viewer_model.json`, which the CAD stage writes, and the replayed SITL attempt's `jsbsim_truth.json`, which `sitl_report.json` names. `viewer.html` is built from those same two files today.
  - Two limits stay as they are today:
    - a run whose trace lacks `heading_deg`, `north_m` and `east_m` replays attitude in place, with the existing note;
    - quick and full-no-flight runs have no replay.
- **N2. Very large meshes: cap, not decimate.** **Recommendation:** the scene endpoint refuses a model over `MAX_SCENE_TRIANGLES = 400_000` triangles. It returns 409 `too_large` with a sentence pointing to `viewer.html` and the STEP files in the Files tab.
  - The largest model the Docker runs saved in `outputs/` has 141,334 triangles (3.6 MB), so the cap is about 3× the real maximum.
  - The alternative is server-side vertex-clustering decimation, a display-only step written with numpy. It would show something for any size, but it adds an algorithm to test and can make thin ribs vanish.
- **N3. Replay readouts are not interpolated.** `viewer.html` interpolates time, altitude, airspeed, roll, pitch and heading between samples. That derives numbers in the browser (Goal 5). **Recommendation:**
  - the readouts show the **recorded sample at or before** the slider time;
  - each readout is formatted with a printf format and unit that the server sends (`%.1f`, `m`), through Phase 2's `formatNumber`;
  - the aircraft's drawn pose still interpolates between samples, for smooth motion. That is drawing, not a shown number.
- **N4. Frame conversion counts as drawing.** The CAD → body → NED → scene transforms and the pose slerp are ported unchanged from `src/viewer/viewer.js` into `viewer3d/frames.ts`. **Recommendation:** treat them as drawing, like the chart scaling. Moving the vertex transform to the server is possible, but the pose maths must run per frame in the browser anyway.
- **N5. Camera presets.** The spec says "camera", and `viewer.html` has Orbit/Chase. **Recommendation:** keep Orbit/Chase for the replay, and add four presets: Three-quarter, Front, Side and Top. They are drawing only and need no engine data. They also give keyboard and screen-reader users a predictable way to see each side.
- **N6. Hover tooltip dropped.** `viewer.html` shows a part's name and mass on hover. That is mouse-only. **Recommendation:** drop it. The X-ray legend lists every part's name and mass as text for everyone, and the server writes the mass text.
- **N7. `@types/three` brings dev-time dependencies.** It pulls six: `fflate`, `meshoptimizer`, `@types/webxr`, `@types/stats.js`, `@tweenjs/tween.js` and `@dimforge/rapier3d-compat`. They are for types only and never bundled. **Recommendation:** accept, pinned exactly in the lockfile.
- **N8. Two three.js versions.** `viewer.html` keeps its vendored three r170. The page uses r187. They never meet, because the file is only downloaded. **Recommendation:** leave the vendored copy alone; Streamlit is unchanged.

## Global Constraints

- The Phase 2 and Phase 3 Global Constraints apply unchanged:
  - pins and toolchain;
  - text nodes only (the source guard stays);
  - files under 800 lines;
  - the accessibility basics;
  - the Python test command;
  - the commit trailer.

  The only change is in how `report_markdown` is rendered. It goes through `parseReport` → `ReportView`, which emits React elements: no HTML, no `<a>`, no `<img>` (decision 12).
- **One new runtime dependency: `three` 0.187.0, exact.**
  - **Published:** 2026-10-30. That is more than two weeks before 2026-12-20, checked with `npm view three time`; 0.187.0 is the newest release.
  - **License:** MIT.
  - **Install size:** 21.0 MB unpacked, 1,277 files.
  - **What we import:** `WebGLRenderer`, the core scene, geometry, material, light and math classes, and `OrbitControls` from `three/examples/jsm/controls/OrbitControls.js` (part of the same package). That measures **555 KB minified, 138 KB gzip**, bundled with esbuild 0.25.0. three tree-shakes poorly below this.
  - **No loaders:** no GLTFLoader or other loader is used. Geometry arrives as base64 float32/uint32 arrays.
  - **Types:** three 0.187.0 ships no TypeScript types (its `package.json` has no `types` field), so `@types/three` 0.187.0 (MIT, 1.9 MB unpacked, published 2026-10-30) is a pinned devDependency.

  No other new npm dependency. Charts are SVG and CSS; the report is the subset parser.
- **three stays in its own chunk:**
  - only files under `web/src/viewer3d/` may import from `three` (a source-guard test);
  - the page reaches them only through `React.lazy(() => import("../viewer3d/AircraftView"))`;
  - `npm run build` must emit a separate `AircraftView-*.js` chunk, and no `index-*.js` chunk may contain `WebGLRenderer` (Task 16, step 4).
- **Numbers only from the server.** The browser shows only server display strings and server-formatted readouts (N3). Its arithmetic on engineering data is drawing only:
  - chart scaling (`linearScale`, `decimateTrace`, CSS `flex-grow`, `barPercent`);
  - the 3D frame conversion, pose interpolation and camera maths (N4).

  Charts and the 3D view draw no numeric labels. The readouts are server formats applied to recorded samples. Elapsed time uses Phase 3's `formatElapsed`. File sizes arrive as `size_text`.
- **Tables are generic.** A table renders whatever `columns` and `rows` the server sends. Named keys only decide where a table goes and under which heading. An unknown `tables` key is shown under "More results" on the Overview.
- **Forward compatibility** with `feat/gust-flutter` and `feat/payload-placement`, and with older run folders:
  - every key added since Phase 1 is optional in the guards;
  - `tables.structure`, `tables.gust_flight`, `texts.structure_estimates` and `texts.gust_characterisation` render by name when present and are absent otherwise;
  - an unknown gate name shows the server's title (`GATE_TITLES` already names `wing_capacity`, `flutter` and `flight_gust`);
  - an unknown verdict kind reads neutral with its label;
  - payload-placement's longer rows flow through the generic tables;
  - a run without `viewer_model.json` has `scene_url: null`.
- **The 3D view:**
  - it is a `<canvas>` inside the page. Its data comes only from `GET /api/runs/{id}/scene` (JSON, same origin) and is never parsed as markup. Part names reach the DOM only as text nodes;
  - colours come from the page's tokens (`--viewer-*`, in light and dark), read with `getComputedStyle` and re-applied when `data-theme` changes. No postMessage is used;
  - nothing auto-rotates and the replay never autoplays. With `prefers-reduced-motion: reduce`, camera moves (presets, chase) snap instead of easing;
  - on unmount, every geometry and material, the controls and the renderer are disposed, and the animation loop is stopped.
- **Downloads:**
  - `fetch(url, {credentials: "same-origin", cache: "no-store", signal})`;
  - a non-2xx answer becomes `errorFromResponse(status, body)`;
  - every object URL is revoked after its click;
  - a failure is shown beside the file in words and spoken once;
  - `viewer.html` stays downloadable (Files tab and 3D tab).
- **Focus and announcement** (Phase 3 rulings):
  - `ResultsScreen`'s `h2` is `endedHeading(outcome)` ("Design finished: Works"), rendered at once from the outcome. It takes focus or is spoken through `useOutcomeFocusOrAnnouncement` (moved to `progress/outcomeFocus.ts`);
  - loading is `aria-busy` and not announced;
  - a failed load is announced once;
  - tab changes and replay readouts are not announced.
- **Tabs** follow the WAI-ARIA tabs pattern with **manual activation**:
  - arrows, Home and End move focus;
  - Enter or Space selects;
  - only the selected panel is mounted, so at most one 3D view, and one WebGL context, exists.
- **Python:** every new or touched API module stays Streamlit-free (`tests/test_streamlit_free.py`). A helper moved out of a Streamlit module is re-imported there with unchanged behaviour (decision 7).
- **Out of scope:**
  - chat, follow-ups, "ask about this design", explore, edit-and-rerun and opening runs from history (Phase 5);
  - packaging, static serving and browser E2E (Phase 6);
  - Stop/cancel (spec Non-goals).

## Review Focus

1. **A huge or long result.** Examples: a BOM or cost detail of hundreds of rows, a seven-column cost table, a SITL trace of 20,000 samples, a kit with forty DXF sheets, a 300 KB report. Expected behaviour:
   - a table shows 100 rows with "Show all N rows";
   - every table scrolls in its own keyboard-reachable, named region, with no horizontal page scroll;
   - a chart trace keeps its extremes within 1,000 points;
   - the report keeps every line.

   Tests:
   - Task 8: `a long table shows 100 rows and Show all`, `the scroll region is keyboard reachable and named`;
   - Task 9: `decimateTrace keeps the ends and every extreme within the point budget`;
   - Task 7: `a long report keeps every line`.
2. **A run missing stages.** Examples: a quick run, a refusal with no sizing, an `ok` run with no gates. Expected behaviour: every tab says why it is empty, tiles appear only for values that exist, and the Overview drops the 3D, flight and cost panels with a reason. Tests:
   - Task 14: `a tab whose stage did not run says why`;
   - Task 13: `a quick run's overview has no 3D, flight or cost panels and says why`;
   - Task 2: `a refusal without sizing has no tiles`.
3. **An old record, or a server older or newer than this page.** Examples: a folder from before cost, electrical, stages or gust; the running placeholder; an unknown table, gate or verdict kind; a malformed table. Expected behaviour: the page renders what it has, a broken table drops only itself, and unknown tables show under "More results". Tests:
   - Task 6: `a record without the Phase 4 keys reads with empty defaults`, `a malformed table drops only that table`, `unknown table keys are kept; gust keys read by name when present`, `the running placeholder reads as a run with nothing loaded`;
   - Task 13: `an unknown verdict kind reads neutral with its label`, `unknown tables appear under More results`.
4. **A download or the results load fails.** Expected behaviour: the server's words with "Try again"; Back stays available; a failed file says which file and why, and the others still work. Tests:
   - Task 16: `a failed load reports the server's words and retry fetches again`, `a failed results load offers Try again and keeps Back`;
   - Task 15: `a failed download says which file and why, and the others still work`, `a 404 rejects with the server's message`;
   - Task 4: `an unknown or unzippable run is 404`.
5. **Hostile strings** in mission names, the report's LLM narrative, gate details, cost warnings, table cells, file names and part names. Examples: `<img src=x onerror=alert(1)>`, `[x](javascript:alert(1))`, `&lt;script&gt;`, `|` in cells. Expected behaviour: everything renders literally, no link or image is ever created, and file URLs are the server's, already percent-encoded. Tests:
   - Task 7: `escapes and entities read as the characters they stand for`, `renders the report as elements, never as HTML`;
   - Task 8: `renders columns and rows as text with a caption`;
   - Task 3: `hostile text in a cost warning comes back verbatim`;
   - Task 2: `an unknown gate keeps its name and raw detail`;
   - Task 12: `part names in the legend render as text`.
6. **A huge mesh** (over 400,000 triangles, or a model file of tens of MB). Expected behaviour:
   - the server refuses it before sending any geometry, and counts triangles from the base64 lengths without decoding;
   - the 3D panel says so in words and offers the Files tab, where `viewer.html` and the STEP files are.

   Tests:
   - Task 5: `a model over the triangle cap is refused and says where the files are`;
   - Task 12: `a model too large to draw says why and offers the Files tab`.
7. **A missing or unreadable geometry file** (`viewer_model.json` absent, deleted after the page loaded, a symlink or malformed). Expected behaviour:
   - `scene_url` is null when the file is absent;
   - a later 404 reads "This run has no 3D model.";
   - a malformed or linked file is a 404 with words, never a 500 or a blank canvas.

   Tests:
   - Task 5: `a run without a model is 404 with words`, `a linked model file is never read`, `a malformed model is 404 not 500`;
   - Task 12: `a missing model or a load failure says why, with Try again`.
8. **No WebGL** (disabled by policy, a headless browser, a lost GPU process). Expected behaviour:
   - the renderer cannot start, and the view says "This browser cannot show the 3D view (WebGL is off or unavailable)." with a button that opens the Files tab;
   - the rest of the results page works.

   Tests:
   - Task 11: `a renderer that cannot start raises WebGLUnavailableError`;
   - Task 12: `no WebGL says so in words and offers the Files tab`.
9. **A long replay trace** (a 20-minute flight at 50 Hz is 60,000 samples). Expected behaviour:
   - the server thins it to at most 5,000 samples, keeping the first and last, and says so in a note;
   - the slider and readouts use the recorded samples that were kept;
   - seeking is a binary search, so it stays instant.

   Tests:
   - Task 5: `a long replay is thinned for display and says so`;
   - Task 10: `readouts show the recorded sample at or before the time, formatted by the server's formats`.

## Decisions made in this plan (check these)

1. **The results JSON stays one call.** The binary downloads (zip, viewer.html, files) and the scene, which is too large to inline, are separate endpoints.
2. **Missing back-end pieces become additive keys:**
   - `summary.kpis`, `summary.gates`, `summary.assumptions_used`, `summary.verdict.technical`, `summary.verdict.fixes_note`;
   - `stages`, `archive_url`, `viewer_download_url`, `scene_url`;
   - `tables.critic_iterations`, `link_budget`, `power_budget`, `wiring_pod`;
   - `texts.avionics_notes`, `rc_loss`, `cost_warnings`, `critic_note`;
   - display text on `charts.mass_budget`, `charts.cost_by_group` and `files`.

   `tables.sizing` now passes the booked CD0 correction, as Streamlit does.
3. **Copy that only Streamlit has is moved, not retyped** (Task 1). Pure static captions are web constants, written out verbatim in Task 13.
4. **Manual activation for tabs.** Only one WebGL context exists at a time.
5. **A dev runner `replay_run`** copies a saved full-depth run folder as a new run. The manual check can then see the 3D model, the replay and the kit on the host.
6. **Merge carries.**
   - At the `feat/gust-flutter` merge:
     - replace `results_rows.critic_iteration_rows` with `presenters.critic_rows(log, with_summary=True)`;
     - keep both sets of `_tables` / `_texts` additions;
     - add the four gust keys to `web/src/test/fixtures/run_detail.json` (Task 6's shape test is the drift guard).
   - `feat/payload-placement`: nothing beyond generic rows.

---

## File Structure

Back end:

| File | Responsibility |
|---|---|
| `src/ui/results_summary.py` | gains `NONE_CLOSE`, `technical_line_texts`, `fixes_note`, `assumptions_used_text`, `critic_note` |
| `src/ui/results_panel.py`, `src/ui/design_loop.py` | import the moved helpers (behaviour unchanged) |
| `src/ui/cost_presenters.py` | `group_priced_range` |
| `src/api/stage_cards.py` | `critic_pass_cards`, `results_stage_cards` |
| `src/api/results_rows.py` (new) | KPI tiles, gate lines, critic iterations, electrical tables, mass labels, file size text |
| `src/api/scene_payload.py` (new) | the scene JSON: mesh parts, CG, description, replay, caps |
| `src/viewer/build.py` | `_check_model` / `_check_trace` become public `check_model` / `check_trace` (callers updated) |
| `src/api/run_detail.py` | the new keys; `running_placeholder` gains them |
| `src/api/routes_runs.py` | `GET /api/runs/{id}/archive`, `GET /api/runs/{id}/scene`, `?download=true` on `/viewer` |
| `scripts/dev_runners.py` | `replay_run` |
| `tests/conftest.py` | `quick_run` moved here from `tests/test_api_run_detail.py` (unchanged) |
| `tests/test_results_text.py`, `test_api_results_rows.py`, `test_api_results_tables.py`, `test_api_run_downloads.py`, `test_api_scene.py`, `test_web_run_detail.py`, `test_web_scene_fixture.py`, `test_web_results_constants.py`, `test_dev_runners.py`, `test_streamlit_free.py` | tests |

Front end (`web/`):

| File | Responsibility |
|---|---|
| `package.json`, `package-lock.json` | `three` 0.187.0; `@types/three` 0.187.0 (dev) |
| `src/api/types.ts`, `src/api/runDetailGuards.ts` (new), `src/api/jobEventGuards.ts` | `RunDetail`; `asRunDetail`; `stageCardOrNull` exported |
| `src/test/fixtures/run_detail.json`, `scene.json` (new), `index.ts` | fixtures and their exports |
| `src/results/markdownBlocks.ts`, `ReportView.tsx` | the report subset |
| `src/results/DataTableView.tsx` | generic tables and text lists |
| `src/results/chartScale.ts`, `FlightTraceChart.tsx`, `MassBudgetChart.tsx`, `CostByGroupChart.tsx` | charts |
| `src/viewer3d/sceneTypes.ts`, `sceneGuards.ts`, `decode.ts`, `frames.ts`, `replayClock.ts`, `orbit.ts` (new) | scene data and pure 3D helpers |
| `src/viewer3d/sceneEngine.ts` (new) | the imperative three.js scene, with an injectable renderer |
| `src/viewer3d/AircraftView.tsx`, `viewerCopy.ts`, `Viewer3d.css` (new); `src/results/LazyAircraftView.tsx` (new) | the 3D view component, its copy, its lazy entry |
| `src/results/resultsCopy.ts`, `VerdictBlock.tsx`, `KpiStrip.tsx`, `GatesPanel.tsx`, `StagesList.tsx`, `OverviewPanel.tsx`; `src/theme/useDocumentTheme.ts` (new) | the Overview |
| `src/results/ResultsTabs.tsx`, `designPanels.tsx` | the tabs and the six design tabs |
| `src/results/download.ts`, `useDownloads.ts`, `FilesPanel.tsx`, `ReportPanel.tsx` | downloads, Files and Report |
| `src/results/useRunDetail.ts`, `RunDock.tsx`, `ResultsScreen.tsx`, `Results.css` | the screen |
| `src/progress/outcomeFocus.ts` (new), `progress/RunEnded.tsx`, `app/Shell.tsx`, `thread/Thread.tsx`, `styles/tokens.css`, `test/sourceGuards.test.ts` | wiring, tokens, guards |

---

### Task 1: Move Streamlit-only result text into Streamlit-free modules; one card per critic pass

**Files:**
- Modify: `src/ui/results_summary.py`, `src/ui/results_panel.py`, `src/ui/design_loop.py`, `src/ui/cost_presenters.py`, `src/api/stage_cards.py`, `tests/conftest.py`, `tests/test_api_run_detail.py` (its `quick_run` fixture moves to `conftest.py`, unchanged)
- Test: `tests/test_results_text.py` (new), `tests/test_stage_cards.py`

**Interfaces:**
- Consumes:
  - `results_panel.technical_lines`, `NONE_CLOSE` and the critic caption;
  - `design_loop.render_assumptions_used`;
  - `plain_labels.CHANGE_LABELS`;
  - `cost_presenters._range_text`;
  - `stage_cards._critic_card`.
- Produces in `src/ui/results_summary.py`:
  - `NONE_CLOSE: Final[str] = "No single change closes it"`.
  - `technical_line_texts(view: AgentRunView) -> list[str]`: the `results_panel.technical_lines` rule, unescaped. That is the critic note, then each failed gate's `detail` not covered by `validation_errors` when the note is shown. `results_panel.technical_lines(view)` becomes `[inline(t) for t in technical_line_texts(view)]`.
  - `fixes_note(view: AgentRunView) -> Optional[str]`: `NONE_CLOSE` when `verdict(view).kind == "does_not_close"`, `verdict(view).fixes` is empty and `view.sizing is None`; otherwise `None`. `results_panel._closest_fixes` uses it.
  - `ASSUMPTIONS_DEFAULT_TEXT: Final[str] = "Assumptions used: defaults"`. `assumptions_used_text(view: AgentRunView) -> str` gives `ASSUMPTIONS_DEFAULT_TEXT`, or `"Assumptions used: " + ", ".join(f"{CHANGE_LABELS.get(name, name)} {value:g} (default {default:g})" ...)` over `view.design_assumptions.non_default()`. `design_loop.render_assumptions_used` captions it.
  - `CRITIC_NOTE_LLM: Final[str] = "the LLM proposes knob changes; "`; `CRITIC_NOTE_RULES: Final[str] = "bounded rule-table steps are applied and always win on failed gates."`
  - `critic_note(view) -> str` gives `"Critic: " + (CRITIC_NOTE_LLM if view.used_llm else "") + CRITIC_NOTE_RULES`. `results_panel` captions it.
- Produces in `src/ui/cost_presenters.py`: `group_priced_range(lines: Sequence[CostLine]) -> tuple[Optional[float], Optional[float]]`. It gives the sums of `cost_low_usd` and `cost_high_usd` over the priced lines, or `(None, None)` when none is priced. `_range_text` calls it.
- Produces in `src/api/stage_cards.py`:
  - `critic_pass_cards(run_dir: Path) -> list[StageCard]`: one card per `critic_log.json` entry, built as `_critic_card` builds the last one. A non-object entry is skipped with a `logger.warning`. `_critic_card` becomes the last of these, or `None`.
  - `RESULT_STAGE_FILES: Final[tuple[str, ...]] = ("sizing.json", "bom.json", "aero.json", "cad.json")`.
  - `results_stage_cards(run_dir: Path) -> list[StageCard]` returns the existing cards of `RESULT_STAGE_FILES`, then `critic_pass_cards`, then the `sitl_report.json` card, then the `cost.json` card. It never raises.

- [ ] **Step 1: Write the failing tests** (`quick_view = load_run_view(run_dir)` from `quick_run`)

```python
def test_technical_line_texts_are_verbatim_and_streamlit_keeps_its_defanged_form(quick_view):
    view = replace(quick_view, non_convergence="spar [x](http://e) <b>", validation_errors=(),
                   gates=({"name": "reserve", "passed": False, "status": "fail", "detail": "needs 20 %"},))
    assert technical_line_texts(view) == ["spar [x](http://e) <b>", "needs 20 %"]
    assert results_panel.technical_lines(view) == [inline(t) for t in technical_line_texts(view)]

def test_fixes_note_only_for_a_refusal_without_fixes(quick_view):
    assert fixes_note(replace(quick_view, status="not_converged", sizing=None, options=())) == "No single change closes it"
    assert fixes_note(quick_view) is None

def test_assumptions_used_text_lists_changed_assumptions(quick_view):
    assert assumptions_used_text(quick_view) == "Assumptions used: defaults"
    changed = replace(quick_view, design_assumptions=quick_view.design_assumptions.model_copy(
        update={"liion_specific_energy_wh_kg": 250.0}))
    assert assumptions_used_text(changed) == (
        f"Assumptions used: {CHANGE_LABELS['liion_specific_energy_wh_kg']} 250 (default 200)")

def test_critic_note_names_the_llm_only_when_used(quick_view):
    assert critic_note(quick_view) == "Critic: bounded rule-table steps are applied and always win on failed gates."
    assert critic_note(replace(quick_view, used_llm=True)).startswith("Critic: the LLM proposes knob changes; ")

def test_group_priced_range_sums_only_priced_lines(quick_view):
    lines = list(quick_view.cost.lines)
    priced = [ln for ln in lines if ln.is_priced]
    assert group_priced_range(lines) == (sum(ln.cost_low_usd for ln in priced), sum(ln.cost_high_usd for ln in priced))
    assert group_priced_range([]) == (None, None)
```
```python
# tests/test_stage_cards.py (appended)
def test_every_critic_pass_gets_its_own_card(tmp_path): ...
    # two entries (Endurance failed, then all passed) → titles ["Design check 1", "Design check 2"], tones ["fail", "ok"];
    # stage_card(tmp_path, "critic_log.json") == critic_pass_cards(tmp_path)[-1]
def test_results_stage_cards_follow_the_pipeline_order(quick_run): ...
    # titles == ["Sizing", "Parts", *(f"Design check {i + 1}" for i in range(len(log))), "Parts cost"]
def test_a_non_object_critic_entry_is_skipped_with_a_warning(tmp_path, caplog): ...
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_results_text.py tests/test_stage_cards.py`
Expected: `ImportError: cannot import name 'technical_line_texts'`; an `ImportError` on `critic_pass_cards`.

- [ ] **Step 3: Implement** the moves (no wording changes), `group_priced_range` and the two card functions.

- [ ] **Step 4: Run the tests to verify they pass, with the Streamlit suites as the regression proof**

Run: `pytest tests/test_results_text.py tests/test_stage_cards.py tests/test_results_summary.py tests/test_api_run_detail.py tests/test_streamlit_free.py`, plus every existing `tests/test_*panel*.py`, `tests/test_design_loop*.py` and `tests/test_cost*.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/ui/results_summary.py src/ui/results_panel.py src/ui/design_loop.py src/ui/cost_presenters.py src/api/stage_cards.py tests/conftest.py tests/test_api_run_detail.py tests/test_results_text.py tests/test_stage_cards.py
git commit -m "refactor: result texts Streamlit-free; one stage card per critic pass" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 2: The run JSON's summary: KPI tiles, gates in plain sentences, verdict detail, stages

**Files:**
- Create: `src/api/results_rows.py`
- Modify: `src/api/run_detail.py` (`_verdict`, `_summary`, `run_detail`, `running_placeholder`)
- Test: `tests/test_api_results_rows.py` (new), `tests/test_streamlit_free.py` (append `"src.api.results_rows"`)

**Interfaces:**
- Consumes:
  - `presenters.sizing_summary`, `aero_rows`, `gate_rows`;
  - `results_summary.time_on_station_text`, `parts_cost_text`, `technical_line_texts`, `fixes_note`, `assumptions_used_text`;
  - `gate_text.gate_sentence`;
  - `stage_cards.results_stage_cards`.
- Produces in `src/api/results_rows.py`:
  - `KpiTile = dict[str, Optional[str]]` with keys `label`, `value` and `detail`. `NO_VSPAERO_DETAIL: Final[str] = "sized (no VSPAERO run)"`.
  - `kpi_tiles(view) -> list[KpiTile]` gives `[]` without sizing. Otherwise it gives the tiles below in this order, leaving out any whose value is `None`. `S` is `dict(sizing_summary(view.sizing))`.

    | label | value | detail |
    |---|---|---|
    | `Take-off mass` | `S["MTOW"]` | `f"as built {cad.as_built_mass_kg:.2f} kg"` when `view.cad` and `cad.kit_mass_kg is not None`, else `None` |
    | `Wingspan` | `S["Wingspan"]` | `f"AR {S['Aspect ratio']} · {S['Wing area']}"` |
    | `On station` | `time_on_station_text(view)` | `None` |
    | `Loiter speed` | `S["Loiter speed"]` | `f"stall {S['Stall speed (SL)']}"` |
    | `Cruise L/D` | `aero_rows`' `L/D` `Value` when `view.aero`; else `S["Cruise L/D"]` | `f"sized {S['Cruise L/D']}"` with aero, else `NO_VSPAERO_DETAIL` |
    | `Parts cost` | `parts_cost_text(view)` | `None` |

  - `GATE_TITLES: Final[dict[str, str]]`:
    - `static_margin`: "Static margin";
    - `lift_to_drag`: "Lift-to-drag vs VSPAERO";
    - `collisions_and_group`: "Collisions and size class";
    - `reserve`: "Energy reserve";
    - `as_built_agreement`: "As-built mass agreement";
    - `pipeline`: "Design run";
    - `wing_capacity`: "Wing spar capacity";
    - `flutter`: "Flutter margin";
    - `flight_gust`: "Gust and crosswind flight".
  - `gate_title(name) -> str` gives `GATE_TITLES.get(name, name.replace("_", " ").capitalize())`.
  - `gate_lines(view) -> list[dict[str, str]]` gives `{"name", "title", "status", "sentence", "detail"}` per gate, in order. `status` and `detail` come from `gate_rows`; `sentence` is `gate_sentence(gate, view)`.
- Produces in the run JSON:
  - `summary.kpis`, `summary.gates` and `summary.assumptions_used`;
  - `summary.verdict.technical` and `summary.verdict.fixes_note`. `"ok"` runs have `[]` and `null`;
  - top-level `stages` (each card's `to_json()`);
  - `running_placeholder` adds `"stages": []`.

- [ ] **Step 1: Write the failing tests**

```python
def test_kpi_tiles_come_from_the_presenters(quick_view):
    s = dict(sizing_summary(quick_view.sizing))
    tiles = kpi_tiles(quick_view)
    assert [t["label"] for t in tiles] == ["Take-off mass", "Wingspan", "On station", "Loiter speed", "Cruise L/D",
                                          "Parts cost"]
    assert tiles[0] == {"label": "Take-off mass", "value": s["MTOW"], "detail": None}
    assert tiles[1]["detail"] == f"AR {s['Aspect ratio']} · {s['Wing area']}"
    assert tiles[4] == {"label": "Cruise L/D", "value": s["Cruise L/D"], "detail": "sized (no VSPAERO run)"}
    assert tiles[5]["value"] == parts_cost_text(quick_view)

def test_a_refusal_without_sizing_has_no_tiles(quick_view):
    assert kpi_tiles(replace(quick_view, sizing=None, cost=None)) == []

def test_gate_lines_pair_each_gate_with_its_plain_sentence(quick_view):
    lines = gate_lines(quick_view)
    assert [line["name"] for line in lines] == [g["name"] for g in quick_view.gates]
    assert all(line["sentence"] == gate_sentence(g, quick_view) for line, g in zip(lines, quick_view.gates))

def test_an_unknown_gate_keeps_its_name_and_raw_detail(quick_view):
    view = replace(quick_view, gates=({"name": "flight_gust_v2", "passed": False, "status": "fail",
                                       "detail": "<img src=x onerror=alert(1)>"},))
    assert gate_lines(view) == [{"name": "flight_gust_v2", "title": "Flight gust v2", "status": "fail",
                                 "sentence": "<img src=x onerror=alert(1)> (technical)",
                                 "detail": "<img src=x onerror=alert(1)>"}]

def test_the_run_json_summary_carries_the_new_keys(quick_run):
    client, run_id, _ = quick_run
    summary = client.get(f"/api/runs/{run_id}").json()["summary"]
    assert summary["assumptions_used"] == "Assumptions used: defaults" and summary["kpis"] and summary["gates"]
    assert summary["verdict"]["technical"] == [] and summary["verdict"]["fixes_note"] is None

def test_stages_list_every_final_stage_and_each_critic_pass(quick_run):
    client, run_id, run_dir = quick_run
    titles = [card["title"] for card in client.get(f"/api/runs/{run_id}").json()["stages"]]
    log = json.loads((run_dir / "critic_log.json").read_text())
    assert titles == ["Sizing", "Parts", *(f"Design check {i + 1}" for i in range(len(log))), "Parts cost"]

def test_the_running_placeholder_lists_no_stages():
    assert running_placeholder("20261220T000000Z-x")["stages"] == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_api_results_rows.py`
Expected: `ModuleNotFoundError: No module named 'src.api.results_rows'`.

- [ ] **Step 3: Implement** `results_rows.py` and the `run_detail.py` additions.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_api_results_rows.py tests/test_api_run_detail.py tests/test_streamlit_free.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/api/results_rows.py src/api/run_detail.py tests/test_api_results_rows.py tests/test_streamlit_free.py
git commit -m "feat: run JSON summary gains KPI tiles, gate sentences, verdict detail and stage cards" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 3: The run JSON reaches Streamlit's tabs: CD0 correction, critic iterations, electrical, cost warnings, chart text

**Files:**
- Modify: `src/api/results_rows.py`, `src/api/run_detail.py` (`_tables`, `_texts`, `_charts`, `_files`)
- Test: `tests/test_api_results_tables.py` (new)

**Interfaces:**
- Consumes:
  - `electrical_presenters.avionics_note_lines`, `power_module_gap_of`, `rc_loss_text`, `link_budget_rows`, `power_budget_rows`, `wiring_rows`, `pod_rows`;
  - `presenters.correction_area_m2`, `booked_payload_power_w`;
  - `cost_presenters.cost_summary_rows`, `group_priced_range`, `SUMMARY_ITEM`, `COST_COLUMN`;
  - `results_summary.critic_note`.
- Produces in `results_rows.py`:
  - `CRITIC_COLUMNS: Final = ("Iteration", "Failed gates", "Changes", "Summary")`. `critic_iteration_rows(log) -> list[dict[str, str]]` gives, per entry: `str(entry.get("iteration", ""))`, `", ".join(failed) or "-"`, `"; ".join(changes) or "-"` and `str(entry.get("summary", ""))`.
  - `QUANTITY_COLUMNS: Final = ("Quantity", "Value")`.
  - `electrical_tables(view) -> dict[str, Optional[dict]]` gives keys `link_budget`, `power_budget` and `wiring_pod`. They are built only when `bom`, `requirements`, `sizing` and `sizing.avionics_set` all exist; otherwise all three are `None`:
    - `link_budget` = `pairs(link_budget_rows(req, aset), QUANTITY_COLUMNS)`;
    - `power_budget` = `table(power_budget_rows(aset, booked_payload_power_w(req), sizing.avionics_power_w))`;
    - `wiring_pod` = `pairs([*wiring_rows(sizing, cad), *pod_rows(sizing, cad)], QUANTITY_COLUMNS)`.
  - `avionics_notes(view) -> Optional[list[str]]`: `avionics_note_lines(bom, sizing.regulated_rails, cost, power_module_gap=power_module_gap_of(sizing))` under the same rule, else `None`.
  - `mass_item_label(item) -> str` gives `item.replace("_", " ").capitalize()`. `mass_text(mass_kg) -> str` gives `f"{mass_kg:.2f} kg"`.
  - `file_size_text(n: int) -> str` gives `f"{n} B"` under 1024, `f"{n / 1024:.1f} kB"` under 1024², else `f"{n / 1024**2:.1f} MB"`.
- Produces in the run JSON:
  - `tables.sizing` = `pairs(sizing_summary(sizing, correction_area_m2(view.sizing_overrides)))`;
  - `tables.critic_iterations`, `tables.link_budget`, `tables.power_budget` and `tables.wiring_pod`;
  - `texts.avionics_notes`;
  - `texts.rc_loss` = `rc_loss_text(view.fcs.rc_loss_script_path if view.fcs else None)`;
  - `texts.cost_warnings` = `list(view.cost.warnings) if view.cost else []`;
  - `texts.critic_note`;
  - each `charts.mass_budget` item gains `label` and `mass_text`;
  - each `charts.cost_by_group` group gains `cost_text`, its `cost_summary_rows` row's `COST_COLUMN`, and `priced_low_usd` / `priced_high_usd`;
  - each `files` entry gains `size_text`.

- [ ] **Step 1: Write the failing tests** (`_copy_run` and `_edit_summary` as in `test_api_run_detail.py`)

```python
def test_the_sizing_table_shows_a_booked_cd0_correction(quick_run):
    client, run_id, run_dir = quick_run
    copy = _copy_run(run_dir, f"{run_id}-cd0")
    _edit_summary(copy, final_overrides={CD0_CORRECTION_KEY: 0.01})
    view, body = load_run_view(copy), client.get(f"/api/runs/{copy.name}").json()
    assert body["tables"]["sizing"] == pairs(sizing_summary(view.sizing, 0.01)) != pairs(sizing_summary(view.sizing))

def test_critic_iterations_match_streamlits_table(quick_run):
    client, run_id, run_dir = quick_run
    log = json.loads((run_dir / "critic_log.json").read_text())
    critic = client.get(f"/api/runs/{run_id}").json()["tables"]["critic_iterations"]
    assert critic["columns"] == ["Iteration", "Failed gates", "Changes", "Summary"]
    assert critic["rows"] == [[str(e["iteration"]), ", ".join(e["failed"]) or "-", "; ".join(e["changes"]) or "-",
                               e.get("summary", "")] for e in log]

def test_the_electrical_tables_follow_the_streamlit_panel(quick_run):
    client, run_id, run_dir = quick_run
    view, body = load_run_view(run_dir), client.get(f"/api/runs/{run_id}").json()
    assert body["tables"]["link_budget"] == pairs(link_budget_rows(view.requirements, view.sizing.avionics_set),
                                                  ("Quantity", "Value"))
    assert body["texts"]["avionics_notes"] == avionics_note_lines(
        view.bom, view.sizing.regulated_rails, view.cost, power_module_gap=power_module_gap_of(view.sizing))

def test_a_run_without_a_parts_list_has_no_electrical_tables(quick_view):
    assert set(electrical_tables(replace(quick_view, bom=None)).values()) == {None}
    assert avionics_notes(replace(quick_view, bom=None)) is None

def test_chart_items_carry_display_text(quick_run):
    client, run_id, _ = quick_run
    body = client.get(f"/api/runs/{run_id}").json()
    assert all(i["mass_text"] == f"{i['mass_kg']:.2f} kg" and i["label"] for i in body["charts"]["mass_budget"])
    rows = {row[0]: row[1] for row in body["tables"]["cost_summary"]["rows"]}
    assert all(g["cost_text"] == rows[g["label"]] for g in body["charts"]["cost_by_group"])

def test_texts_carry_cost_warnings_and_the_critic_note(quick_run): ...
def test_hostile_text_in_a_cost_warning_comes_back_verbatim(quick_view): ...  # "<img src=x onerror=alert(1)>" round-trips
def test_file_size_text_reads_like_a_file_manager():
    assert [file_size_text(n) for n in (512, 1536, 5 * 1024**2)] == ["512 B", "1.5 kB", "5.0 MB"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_api_results_tables.py`
Expected: `ImportError: cannot import name 'electrical_tables'`.

- [ ] **Step 3: Implement** the helpers and the `run_detail.py` additions.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_api_results_tables.py tests/test_api_results_rows.py tests/test_api_run_detail.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/api/results_rows.py src/api/run_detail.py tests/test_api_results_tables.py
git commit -m "feat: run JSON reaches Streamlit's tabs: CD0 correction, critic iterations, electrical, chart text" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 4: Download the whole run as a zip, and viewer.html as a file

**Files:**
- Modify: `src/api/routes_runs.py`, `src/api/run_detail.py`
- Test: `tests/test_api_run_downloads.py` (new)

**Interfaces:**
- Consumes:
  - `design_archive.build_zip`, `zip_name`, `ZIP_MIME`, `OutsideRunFolderError`;
  - `run_folder.load_run_view`, `UnsupportedRunError`;
  - the existing `_attachment`, `NOSNIFF`, `VIEWER_HEADERS`, `_run_dir` and `_stream`.
- Produces:
  - `ARCHIVE_UNAVAILABLE_MESSAGE: Final[str] = "This run's files cannot be zipped."`; `RUN_STILL_WRITING_MESSAGE: Final[str] = "This run is still being written; download it when it finishes."`
  - `GET /api/runs/{run_id}/archive`:
    - an unknown run is 404 `not_found`;
    - the active job's run is 409 `busy` with `RUN_STILL_WRITING_MESSAGE`;
    - `UnsupportedRunError`, or a `ValueError` from `build_zip`, is 404 with `ARCHIVE_UNAVAILABLE_MESSAGE`, plus a warning;
    - otherwise 200 with `build_zip(view)`, `ZIP_MIME`, `Content-Disposition: _attachment(zip_name(view))`, `NOSNIFF` and `Cache-Control: no-store`.
  - `GET /api/runs/{run_id}/viewer?download=true`: the same file and `VIEWER_HEADERS`, plus `Content-Disposition: attachment; filename="viewer.html"`.
  - Run JSON:
    - `archive_url` = `f"{run_url(run_id)}/archive"`;
    - `viewer_download_url` = `f"{run_url(run_id)}/viewer?download=true"` when `viewer_url` is set, else `None`;
    - `running_placeholder` sets both to `None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_archive_is_the_streamlit_zip(quick_run):
    client, run_id, run_dir = quick_run
    response, view = client.get(f"/api/runs/{run_id}/archive"), load_run_view(run_dir)
    assert response.status_code == 200 and response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == f'attachment; filename="{zip_name(view)}"'
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert names == zipfile.ZipFile(io.BytesIO(build_zip(view))).namelist() and "design.json" in names

def test_the_archive_of_the_active_run_is_409(quick_run, monkeypatch):
    client, run_id, _ = quick_run
    monkeypatch.setattr(JobManager, "active_run_id", lambda self: run_id)
    assert client.get(f"/api/runs/{run_id}/archive").json()["error"] == "busy"

def test_an_unknown_or_unzippable_run_is_404(quick_run, monkeypatch):
    client, run_id, _ = quick_run
    assert client.get("/api/runs/20000101T000000Z-nope/archive").status_code == 404
    monkeypatch.setattr(routes_runs, "build_zip", _raise(OutsideRunFolderError("x")))
    response = client.get(f"/api/runs/{run_id}/archive")
    assert (response.status_code, response.json()["message"]) == (404, "This run's files cannot be zipped.")

def test_the_viewer_downloads_as_an_attachment(quick_run): ...   # planted viewer.html; same CSP; no disposition without the flag
def test_the_run_json_links_the_downloads(quick_run): ...
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_api_run_downloads.py`
Expected: 404 for `/archive`; `KeyError: 'archive_url'`.

- [ ] **Step 3: Implement** the route, the query flag and the keys. `routes_runs.py` imports `build_zip` by name.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_api_run_downloads.py tests/test_api_run_detail.py tests/test_design_archive.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/api/routes_runs.py src/api/run_detail.py tests/test_api_run_downloads.py
git commit -m "feat: download a run as one zip and its viewer.html as a file" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 5: The scene endpoint: the aircraft's mesh and flight replay as drawable JSON

**Files:**
- Create: `src/api/scene_payload.py`
- Modify:
  - `src/viewer/build.py`: rename `_check_model` → `check_model` and `_check_trace` → `check_trace`, and update callers;
  - `src/api/routes_runs.py`;
  - `src/api/run_detail.py` (`scene_url`; `running_placeholder`);
  - `tests/test_streamlit_free.py` (append `"src.api.scene_payload"`).
- Test: `tests/test_api_scene.py` (new)

**Interfaces:**
- Consumes:
  - `viewer.build.VIEWER_MODEL_FILE`, `SITL_REPORT_FILE`, `SITL_DIR`, `ATTEMPT_DIR_PREFIX`, `TRUTH_FILE`, `TRACE_KEYS`, `check_model`, `check_trace`, `ViewerError`;
  - `run_files.open_run_file` (every read goes through it: no links, regular files only);
  - `presenters.sizing_summary`, `cad_rows`.
- Produces in `src/api/scene_payload.py`:
  - Limits and copy:
    - `SCENE_FORMAT_VERSION: Final[int] = 1`;
    - `MAX_SCENE_TRIANGLES: Final[int] = 400_000`;
    - `MAX_REPLAY_SAMPLES: Final[int] = 5_000`;
    - `NO_SCENE_MESSAGE: Final[str] = "This run has no 3D model."`;
    - `SCENE_UNREADABLE_MESSAGE: Final[str] = "This run's 3D model cannot be read."`;
    - `SCENE_TOO_LARGE_TEMPLATE: Final[str] = "This model has {triangles:,} triangles, more than the {limit:,} the page draws. Download viewer.html or the STEP files from the Files tab."`;
    - `REPLAY_THINNED_TEMPLATE: Final[str] = "The replay shows {shown:,} of {recorded:,} recorded samples."`;
    - `NO_POSE_NOTE: Final[str] = "Heading and position were not recorded for this run."` (the `viewer.html` wording).
  - `POSE_KEYS: Final = ("heading_deg", "north_m", "east_m")`.
  - `READOUTS: Final[tuple[tuple[str, str, str, str], ...]]` lists (key, label, format, unit):
    - `t_s`: "Time", `%.1f`, `s`;
    - `agl_m`: "Altitude", `%.1f`, `m`;
    - `airspeed_ms`: "Airspeed", `%.1f`, `m/s`;
    - `roll_deg`: "Roll", `%.1f`, `°`;
    - `pitch_deg`: "Pitch", `%.1f`, `°`;
    - `heading_deg`: "Heading", `%.0f`, `°`, listed only with pose.
  - `class SceneUnavailable(Exception)` with `code: Literal["not_found", "too_large"]` and `message: str`.
  - `triangle_count(indices_b64: str) -> int` counts triangles from the base64 length (decoded bytes / 12), without decoding.
  - `thin_samples(samples: Sequence[T], limit: int) -> list[T]` takes a uniform stride and always keeps the first and last. A list at or under `limit` comes back unchanged.
  - `scene_description(view: AgentRunView, part_count: int) -> str` gives `f"{S['Layout']}, wingspan {S['Wingspan']}, fuselage {S['Fuselage (L × D)']}; {part_count} parts shown."` from `sizing_summary`, or `f"{part_count} parts shown."` without sizing.
  - `scene_payload(run_dir: Path, view: AgentRunView) -> dict[str, Any]`. It raises `SceneUnavailable` in three cases:
    - the model is absent or a link: `not_found`, `NO_SCENE_MESSAGE`;
    - the model fails `check_model`: `not_found`, `SCENE_UNREADABLE_MESSAGE`, plus a warning;
    - the triangle total is over the cap: `too_large`.

    It returns:
    ```
    {"format_version": 1, "frame": "x_aft_y_right_z_up",
     "cg_m": [x, y, z],                                   # drawn as the CG marker's position
     "cg_text": "CG x 0.386 (aft of nose), y -0.001, z -0.007 m · 4.87 kg",   # f"{v:.3f}", mass f"{m:.2f} kg"
     "description": scene_description(...),
     "chips": [{"label": "Static margin", "value": <cad_rows value>}],        # [] without CAD
     "triangles": <total>,
     "parts": [{"name", "group", "mass_text": "0.12 kg" | null, "positions_b64", "indices_b64", "triangles"}],
     "replay": null | {"samples": [...], "has_pose": bool, "sitl_passed": bool | null,
                       "readouts": [{"key", "label", "format", "unit"}], "notes": [str, ...]}}
    ```
    About the replay:
    - each sample keeps `TRACE_KEYS`, plus `POSE_KEYS` only when every sample has all three;
    - `notes` holds `NO_POSE_NOTE` without pose, and `REPLAY_THINNED_TEMPLATE` when thinned;
    - a trace that is missing or fails `check_trace` gives `replay: null` with a warning. The model still shows.
- Route `GET /api/runs/{run_id}/scene`:
  - an unknown run is 404;
  - the active run is 409 `busy` (`RUN_STILL_WRITING_MESSAGE`);
  - `SceneUnavailable` is 404 `not_found` or 409 `too_large` with its message;
  - otherwise 200 JSON with `Cache-Control: no-store`.
- Run JSON: `scene_url` = `f"{run_url(run_id)}/scene"` when `viewer_model.json` is a regular file, else `None`. The placeholder gives `None`.

- [ ] **Step 1: Write the failing tests** (`_planted(quick_run, parts, trace=None)` copies the quick run and writes a tiny `viewer_model.json`: a two-triangle skin and one component with `mass_kg`. With `trace`, it also writes `sitl_report.json` with `replay_attempt: 1` and `sitl/attempt_1/jsbsim_truth.json`.)

```python
def test_the_scene_carries_the_model_as_drawn_data_and_display_text(quick_run):
    client, run_id = _planted(quick_run, parts=TWO_PARTS, trace=_trace(20, pose=True))
    scene = client.get(f"/api/runs/{run_id}/scene").json()
    assert scene["format_version"] == 1 and scene["triangles"] == 3 and len(scene["parts"]) == 2
    assert scene["parts"][1]["mass_text"] == "0.12 kg" and scene["parts"][0]["mass_text"] is None
    assert scene["cg_text"].startswith("CG x ") and scene["description"].endswith("; 2 parts shown.")
    assert [r["key"] for r in scene["replay"]["readouts"]] == ["t_s", "agl_m", "airspeed_ms", "roll_deg", "pitch_deg",
                                                              "heading_deg"]
    assert scene["replay"]["notes"] == [] and scene["replay"]["has_pose"] is True

def test_a_run_without_a_model_is_404_with_words(quick_run):
    client, run_id, _ = quick_run
    response = client.get(f"/api/runs/{run_id}/scene")
    assert (response.status_code, response.json()["message"]) == (404, "This run has no 3D model.")

def test_a_model_over_the_triangle_cap_is_refused_and_says_where_the_files_are(quick_run, monkeypatch):
    monkeypatch.setattr(scene_payload, "MAX_SCENE_TRIANGLES", 2)
    client, run_id = _planted(quick_run, parts=TWO_PARTS)
    response = client.get(f"/api/runs/{run_id}/scene")
    assert response.status_code == 409 and response.json()["error"] == "too_large"
    assert response.json()["message"] == ("This model has 3 triangles, more than the 2 the page draws. "
                                          "Download viewer.html or the STEP files from the Files tab.")

def test_a_long_replay_is_thinned_for_display_and_says_so(quick_run, monkeypatch):
    monkeypatch.setattr(scene_payload, "MAX_REPLAY_SAMPLES", 10)
    client, run_id = _planted(quick_run, parts=TWO_PARTS, trace=_trace(100, pose=True))
    replay = client.get(f"/api/runs/{run_id}/scene").json()["replay"]
    assert len(replay["samples"]) <= 10 and replay["samples"][0]["t_s"] == 0.0 and replay["samples"][-1]["t_s"] == 9.9
    assert replay["notes"] == ["The replay shows 10 of 100 recorded samples."]

def test_a_replay_without_pose_drops_heading_and_notes_it(quick_run): ...
def test_a_linked_model_file_is_never_read(quick_run): ...          # viewer_model.json → symlink to a real model → 404
def test_a_malformed_model_is_404_not_500(quick_run): ...           # '{"parts": 3}' → 404 "This run's 3D model cannot be read."
def test_a_broken_trace_still_shows_the_model(quick_run): ...       # truth file "{" → replay null, 200
def test_the_run_json_links_the_scene(quick_run): ...               # scene_url null on a quick run; set once planted
def test_triangle_count_reads_the_base64_length_only():
    assert triangle_count(base64.b64encode(struct.pack("<6I", *range(6))).decode()) == 2
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_api_scene.py`
Expected: `ModuleNotFoundError: No module named 'src.api.scene_payload'`.

- [ ] **Step 3: Implement** the module, the rename in `build.py`, the route and `scene_url`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_api_scene.py tests/test_viewer.py tests/test_api_run_detail.py tests/test_streamlit_free.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/api/scene_payload.py src/viewer/build.py src/api/routes_runs.py src/api/run_detail.py tests/test_api_scene.py tests/test_streamlit_free.py
git commit -m "feat: GET /api/runs/{id}/scene serves the mesh and replay as drawable JSON" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 6: `RunDetail` types, the tolerant guard and the run JSON fixture

**Files:**
- Create: `web/src/api/runDetailGuards.ts`, `web/src/test/fixtures/run_detail.json`, `tests/test_web_run_detail.py`
- Modify: `web/src/api/types.ts`, `web/src/api/jobEventGuards.ts` (export `stageCardOrNull`, formerly `cardOrNull`), `web/src/test/fixtures/index.ts`
- Test: `web/src/api/runDetailGuards.test.ts`

**Interfaces:**
- Produces (`types.ts`):
  - `DataTable {columns: string[]; rows: string[][]}`;
  - `KpiTile {label; value; detail: string | null}`;
  - `GateLine {name; title; status; sentence; detail}`;
  - `RunVerdict {kind; label; sentence; bullets: string[]; fixes: string[]; technical: string[]; fixes_note: string | null}`;
  - `RunSummary {verdict: RunVerdict; checks: string; parts_cost: string | null; asked_got: DataTable | null; kpis: KpiTile[]; gates: GateLine[]; assumptions_used: string | null}`;
  - `RunFileLink {path; name; url; size_text}`;
  - `TraceSample {t_s; roll_deg; pitch_deg}`;
  - `MassItem {item; label; mass_kg: number; mass_text}`;
  - `CostGroupBar {group; label; cost_text; priced_high_usd: number | null}`;
  - `RunCharts {flight_trace: TraceSample[] | null; mass_budget: MassItem[] | null; cost_by_group: CostGroupBar[] | null}`;
  - `RunTexts`: `experimental_banner`, `kit_summary`, `cost_footnote`, `payload_summary`, `avionics_summary`, `non_convergence`, `rc_loss`, `critic_note` and `gust_characterisation` are `string | null`; `warnings`, `assumptions` and `cost_warnings` are `string[]`; `avionics_notes` and `structure_estimates` are `string[] | null`;
  - `RunDetail {run_id; status; message: string | null; summary: RunSummary | null; tables: Record<string, DataTable>; texts: RunTexts; report_markdown: string | null; files: RunFileLink[]; viewer_download_url: string | null; scene_url: string | null; archive_url: string | null; charts: RunCharts; stages: StageCard[]}`.

  The guard drops `record`, `origin`, `chat`, `depth`, `viewer_url`, `sitl_attempts`, `mtow_kg` and each cost group's `lines` and `priced_low_usd`.
- Produces (`runDetailGuards.ts`):
  - `EMPTY_TEXTS: RunTexts`; `NO_CHARTS: RunCharts`; `asRunDetail(raw: unknown): RunDetail`.

  Its rules:
  - **Required** (else `ApiRequestError(0, "bad_response", BAD_RESPONSE_MESSAGE)`): `run_id` and `status`, and `summary.verdict.{kind,label,sentence}` when `summary` is an object.
  - A **missing or null** container takes its default: `tables` becomes `{}`, `texts` `EMPTY_TEXTS`, `charts` `NO_CHARTS`, `files` and `stages` `[]`, each URL `null`, `kpis` and `gates` `[]`, `technical`, `bullets` and `fixes` `[]`, `fixes_note`, `assumptions_used` and `parts_cost` `null`.
  - **One bad part drops only itself:**
    - a table with non-string columns, or rows not of `columns.length` strings, is left out, and so is a null table;
    - a bad tile, gate, file or card is dropped;
    - a chart with a non-finite number or a wrong type becomes `null`;
    - a wrong-typed text takes its default.
  - Unknown keys inside `tables` are kept. Unknown keys elsewhere are dropped.
- The fixture `run_detail.json` is hand-written. `run_id` is `"20261219T101500Z-g1-demo"` (the `done` run in `job_events.json`), and `status` is `"converged"`. It holds:
  - a works verdict, six tiles and five gates, one with `<img src=x onerror=alert(1)>` in its detail;
  - every server table key, with a hostile `bom` cell;
  - a `report_markdown` with a heading, a pipe table, a list, a quote, `&lt;img src=x onerror=alert(1)&gt;` and `\[x\](javascript:alert(1))`;
  - files `design_report.md`, `design_report.pdf`, `oml.step`, `kit/sheets/rib 1.dxf` (URL `…/rib%201.dxf`) and `electrical/connections.md`;
  - `viewer_download_url`, `scene_url` (`/api/runs/20261219T101500Z-g1-demo/scene`) and `archive_url`;
  - a 60-sample flight trace, eight mass items, and four cost groups, one unpriced;
  - seven stages, including "Design check 1" (fail), "Design check 2" (ok) and "Simulated flight test".
- `fixtures/index.ts`: `RAW_RUN_DETAIL`, `RUN_DETAIL = asRunDetail(RAW_RUN_DETAIL)` and `rawRunDetail(): Record<string, any>` (a `structuredClone`).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_web_run_detail.py: the hand-written fixture keeps the server's shapes (a quick run's real JSON)
def test_the_web_fixture_has_the_servers_keys(quick_run):
    client, run_id, _ = quick_run
    real, fixture = client.get(f"/api/runs/{run_id}").json(), json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(fixture) == set(real)
    for section in ("summary", "texts", "charts", "tables"):
        assert set(fixture[section]) == set(real[section]), section
    assert set(fixture["summary"]["verdict"]) == set(real["summary"]["verdict"])
    for key in ("kpis", "gates"):
        assert {frozenset(x) for x in fixture["summary"][key]} == {frozenset(real["summary"][key][0])}
    assert {frozenset(f) for f in fixture["files"]} == {frozenset(real["files"][0])}
    assert all(frozenset(c) == frozenset(real["stages"][0]) for c in fixture["stages"])

def test_the_web_fixture_has_what_the_client_tests_need():
    fixture, events = (json.loads(p.read_text(encoding="utf-8")) for p in (FIXTURE, JOB_EVENTS))
    assert fixture["run_id"] == events[-1]["data"]["run_id"]
    assert any("<img src=x onerror=alert(1)>" in cell for row in fixture["tables"]["bom"]["rows"] for cell in row)
    assert "&lt;img" in fixture["report_markdown"] and "|---" in fixture["report_markdown"]
    assert [c["tone"] for c in fixture["stages"] if c["stage"] == "check"] == ["fail", "ok"]
```
```ts
test("reads the fixture with every section", () => {
  expect(RUN_DETAIL.summary!.kpis.map((t) => t.label)).toEqual(["Take-off mass", "Wingspan", "On station",
    "Loiter speed", "Cruise L/D", "Parts cost"]);
  expect(RUN_DETAIL.stages).toHaveLength(7);
  expect(RUN_DETAIL.scene_url).toBe("/api/runs/20261219T101500Z-g1-demo/scene");
  expect(RUN_DETAIL.files.find((f) => f.name === "rib 1.dxf")!.url).toMatch(/rib%201\.dxf$/);
});
test("a record without the Phase 4 keys reads with empty defaults", () => {
  const raw = rawRunDetail();
  for (const key of ["stages", "archive_url", "viewer_download_url", "scene_url"]) delete raw[key];
  for (const key of ["kpis", "gates", "assumptions_used"]) delete raw.summary[key];
  delete raw.summary.verdict.technical; delete raw.summary.verdict.fixes_note; delete raw.texts.cost_warnings;
  expect(asRunDetail(raw)).toMatchObject({ stages: [], archive_url: null, scene_url: null,
    summary: { kpis: [], gates: [], assumptions_used: null, verdict: { technical: [], fixes_note: null } },
    texts: { cost_warnings: [] } });
});
test("the running placeholder reads as a run with nothing loaded", ...);   // tables/texts/charts null → {}/EMPTY_TEXTS/NO_CHARTS
test("a malformed table drops only that table", ...);
test("unknown table keys are kept; gust keys read by name when present", ...);
test("a bad stage card, tile or file drops only itself", ...);
test("non-finite chart numbers drop the chart", ...);
test("a missing run_id or a verdict without a sentence is a bad response", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_web_run_detail.py`, then `npx vitest run src/api/runDetailGuards.test.ts`
Expected: `FileNotFoundError`; `Failed to resolve import "./runDetailGuards"`.

- [ ] **Step 3: Implement** the types, the guard, the fixture and its exports.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_web_run_detail.py tests/test_web_job_events.py`, then `npx vitest run src/api && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/api web/src/test/fixtures tests/test_web_run_detail.py
git commit -m "feat: RunDetail types, a tolerant run JSON guard and its fixture" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 7: The report's markdown subset, rendered as elements

**Files:**
- Create: `web/src/results/markdownBlocks.ts`, `web/src/results/ReportView.tsx`
- Test: `web/src/results/markdownBlocks.test.ts`, `web/src/results/ReportView.test.tsx`

**Interfaces:**
- Produces (`markdownBlocks.ts`):
  - `Inline = {kind: "text" | "strong" | "em" | "code"; text: string}`.
  - `Block`, a union:
    - `{kind: "heading"; level: 1 | 2 | 3 | 4; inlines}`;
    - `{kind: "paragraph"; inlines}`;
    - `{kind: "list"; items: Inline[][]}`;
    - `{kind: "quote"; inlines}`;
    - `{kind: "table"; header: Inline[][]; rows: Inline[][][]}`.
  - `decodeEntities(text)` decodes `&lt; &gt; &amp; &quot; &#39;` only.
  - `parseInlines(text): Inline[]`:
    - `\` before ASCII punctuation yields that character literally;
    - `` `…` `` is code, with no processing inside;
    - `**…**` is strong;
    - `_…_` or `*…*` is em;
    - an unclosed marker stays literal;
    - entities are decoded;
    - adjacent text runs merge.
  - `parseReport(markdown): Block[]`:
    - a blank line ends a block;
    - `#{1,4} ` is a heading, and deeper levels clamp to 4;
    - consecutive `- ` lines make a list;
    - consecutive `> ` lines make one quote;
    - a `|`-led line followed by a `|---`-only separator starts a table. Its rows are the following `|`-led lines. Cells split on unescaped `|`, and `\|` becomes `|`. A row is fitted to the header's width;
    - any other run of lines is one paragraph, joined by single spaces.
- Produces (`ReportView.tsx`): `ReportView({markdown})` renders the blocks:
  - headings: 1 → `h3`, 2 → `h4`, 3 and 4 → `h5`;
  - `p`, `ul` and `blockquote`;
  - tables with `<th scope="col">`, each inside a `role="region"` with `tabIndex={0}` and `aria-label="Report table <n>"`;
  - `strong`, `em` and `code`.

  It never creates `a`, `img` or `script`.

- [ ] **Step 1: Write the failing tests**

```ts
test("headings, paragraphs, lists, quotes and tables become blocks", () => {
  expect(parseReport("# Design report: X\n\nRun `id` · **converged**\nafter 2\n\n- one\n- two\n\n> **Experimental**\n\n| A | B |\n|---|---|\n| 1 \\| 2 | y |\n"))
    .toEqual([
      { kind: "heading", level: 1, inlines: [{ kind: "text", text: "Design report: X" }] },
      { kind: "paragraph", inlines: [{ kind: "text", text: "Run " }, { kind: "code", text: "id" }, { kind: "text", text: " · " },
        { kind: "strong", text: "converged" }, { kind: "text", text: " after 2" }] },
      { kind: "list", items: [[{ kind: "text", text: "one" }], [{ kind: "text", text: "two" }]] },
      { kind: "quote", inlines: [{ kind: "strong", text: "Experimental" }] },
      { kind: "table", header: [[{ kind: "text", text: "A" }], [{ kind: "text", text: "B" }]],
        rows: [[[{ kind: "text", text: "1 | 2" }], [{ kind: "text", text: "y" }]]] },
    ]);
});
test("escapes and entities read as the characters they stand for", () => {
  expect(parseInlines("\\[x\\](javascript:alert(1)) &lt;img src=x onerror=alert(1)&gt; \\\\ _none_")).toEqual([
    { kind: "text", text: "[x](javascript:alert(1)) <img src=x onerror=alert(1)> \\ " }, { kind: "em", text: "none" }]);
});
test("an unclosed marker stays literal text", ...);
test("a table row is fitted to the header's width", ...);
test("a separator line without a header is a paragraph", ...);
test("a long report keeps every line", ...);                  // 3,000 "- item n" → one list of 3,000 items
test("renders the report as elements, never as HTML", () => {
  const { container } = render(<ReportView markdown={RUN_DETAIL.report_markdown!} />);
  expect(container.querySelector("a, img, script")).toBeNull();
  expect(screen.getByText(/<img src=x onerror=alert\(1\)>/)).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Report table 1" })).toHaveAttribute("tabindex", "0");
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/results/markdownBlocks.test.ts src/results/ReportView.test.tsx`
Expected: FAIL with `Failed to resolve import`.

- [ ] **Step 3: Implement** the parser and the view.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/results src/test/sourceGuards.test.ts && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/results/markdownBlocks.ts web/src/results/markdownBlocks.test.ts web/src/results/ReportView.tsx web/src/results/ReportView.test.tsx
git commit -m "feat: the design report's markdown subset rendered as elements, never HTML" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 8: Generic tables and text lists

**Files:**
- Create: `web/src/results/DataTableView.tsx`, `web/src/results/Results.css`
- Test: `web/src/results/DataTableView.test.tsx`

**Interfaces:**
- Produces:
  - `TABLE_PAGE_ROWS = 100`; `EMPTY_TABLE_TEXT = "Nothing to list."`; `showAllLabel(count)` gives `` `Show all ${count} rows` ``.
  - `DataTableView({table, caption, rowHeaders = false})` is a `<div role="region" aria-label={caption} tabIndex={0} className="table-scroll">` holding a `<table>` with a visible `<caption>`:
    - header cells are `<th scope="col">`;
    - with `rowHeaders`, the first cell of each row is `<th scope="row">`;
    - it shows the first 100 rows and a "Show all N rows" button. The click shows all rows, removes the button and focuses the region;
    - with no rows it shows `EMPTY_TABLE_TEXT`.
  - `TextList({items, label})` is `<ul aria-label>`, or nothing when empty.
  - `Results.css`: `.table-scroll { overflow-x: auto; max-width: 100%; }`, `overflow-wrap: anywhere` in cells, and the Phase 2 focus ring.

- [ ] **Step 1: Write the failing tests**

```tsx
test("renders columns and rows as text with a caption", () => {
  render(<DataTableView table={RUN_DETAIL.tables.bom} caption="Parts" />);
  const table = screen.getByRole("table", { name: "Parts" });
  expect(within(table).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(RUN_DETAIL.tables.bom.columns);
  expect(within(table).getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
});
test("key-value tables use row headers", ...);
test("a long table shows 100 rows and Show all", async () => {
  render(<DataTableView table={{ columns: ["Part", "Item"], rows: Array.from({ length: 250 }, (_, i) => [`p${i}`, "x"]) }} caption="Parts" />);
  expect(screen.getAllByRole("row")).toHaveLength(101);
  await user.click(screen.getByRole("button", { name: "Show all 250 rows" }));
  expect(screen.getAllByRole("row")).toHaveLength(251);
  expect(screen.getByRole("region", { name: "Parts" })).toHaveFocus();
});
test("the scroll region is keyboard reachable and named", ...);
test("an empty table says so", ...);
test("a text list renders nothing when empty", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/results/DataTableView.test.tsx`
Expected: FAIL with `Failed to resolve import "./DataTableView"`.

- [ ] **Step 3: Implement** the components and the CSS.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/results && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/results/DataTableView.tsx web/src/results/DataTableView.test.tsx web/src/results/Results.css
git commit -m "feat: generic results tables with a row cap and keyboard scrolling" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 9: Charts: flight traces, mass budget, cost by group (SVG and CSS, no numbers drawn)

**Files:**
- Create: `web/src/results/chartScale.ts`, `FlightTraceChart.tsx`, `MassBudgetChart.tsx`, `CostByGroupChart.tsx`
- Modify: `web/src/styles/tokens.css` (`--chart-1` … `--chart-8`, light and dark), `web/src/results/Results.css`
- Test: `web/src/results/chartScale.test.ts`, `web/src/results/charts.test.tsx`

**Interfaces:**
- Produces (`chartScale.ts`), all pure:
  - `linearScale(dMin, dMax, rMin, rMax): (v: number) => number`. A flat domain maps to the middle of the range.
  - `MAX_TRACE_POINTS = 1000`. `decimateTrace(samples, key: "roll_deg" | "pitch_deg", maxPoints = MAX_TRACE_POINTS): {t: number; v: number}[]`:
    - a trace at or under `maxPoints` comes back unchanged;
    - otherwise it is cut into `maxPoints / 2` buckets, keeping each bucket's minimum and maximum in time order, and always the first and last samples.
  - `barPercent(value: number | null, max: number): number | null` gives `value / max * 100`, or `null` when `value` is `null` or `max <= 0`.
- Produces (components):
  - `FlightTraceChart({samples, series, title})` is a `<figure>` with a `<figcaption>`, holding `<svg viewBox="0 0 320 120" aria-hidden="true">` with one `<polyline>` and a zero line when 0 lies in the domain. It draws no text. `FLIGHT_CHART_NOTE = "Drawn from the simulated flight's telemetry; the measured values are in the flight test table."` sits under it.
  - `MassBudgetChart({items})` holds:
    - a `.mass-bar` (`aria-hidden`) with one span per item, styled `{flexGrow: mass_kg, background: var(--chart-<i mod 8 + 1>)}`;
    - a `<dl aria-label="Mass budget">` of `label` / `mass_text` with matching swatches.
  - `CostByGroupChart({groups})` is `<ul aria-label="Cost by group">`. Each item shows `label` and `cost_text`, and a bar whose width is `barPercent(priced_high_usd, max)`%. There is no bar when the width is `null`.

- [ ] **Step 1: Write the failing tests**

```ts
test("linearScale maps the domain onto the range; a flat domain maps to the middle", () => {
  expect(linearScale(0, 10, 0, 100)(2.5)).toBe(25);
  expect(linearScale(5, 5, 0, 100)(5)).toBe(50);
});
test("decimateTrace keeps the ends and every extreme within the point budget", () => {
  const samples = Array.from({ length: 20_000 }, (_, i) => ({ t_s: i / 100, roll_deg: i === 12_345 ? 40 : Math.sin(i / 50), pitch_deg: 0 }));
  const points = decimateTrace(samples, "roll_deg");
  expect(points.length).toBeLessThanOrEqual(1000);
  expect([points[0].t, points.at(-1)!.t]).toEqual([0, 199.99]);
  expect(Math.max(...points.map((p) => p.v))).toBe(40);
});
test("decimateTrace returns short traces unchanged", ...);
test("barPercent is null without a value or a positive maximum", ...);
test("the flight chart draws one line with no numbers on it", () => {
  const { container } = render(<FlightTraceChart samples={RUN_DETAIL.charts.flight_trace!} series="roll_deg" title="Roll" />);
  expect(container.querySelectorAll("polyline")).toHaveLength(1);
  expect(container.querySelector("svg")!.textContent).toBe("");
});
test("the mass budget lists every item with the server's text and sizes the bar by flex-grow", ...);
test("cost bars are relative to the largest group; an unpriced group has no bar", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/results/chartScale.test.ts src/results/charts.test.tsx`
Expected: FAIL with `Failed to resolve import`.

- [ ] **Step 3: Implement** the helpers, the charts and the tokens. `tokens.test.ts` must still pass.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/results src/styles && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/results web/src/styles/tokens.css
git commit -m "feat: flight trace, mass budget and cost charts drawn from server arrays" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 10: three.js pinned, the scene data contract and the pure 3D helpers

**Files:**
- Modify: `web/package.json`, `web/package-lock.json`, `web/src/test/sourceGuards.test.ts`, `web/src/test/fixtures/index.ts`
- Create: `web/src/viewer3d/sceneTypes.ts`, `sceneGuards.ts`, `decode.ts`, `frames.ts`, `replayClock.ts`, `orbit.ts`; `web/src/test/fixtures/scene.json`; `tests/test_web_scene_fixture.py`
- Test: `web/src/viewer3d/sceneGuards.test.ts`, `frames.test.ts`, `replayClock.test.ts`, `orbit.test.ts`

**Interfaces:**
- Install with `npm install --save-exact three@0.187.0` and `npm install --save-exact --save-dev @types/three@0.187.0`.
- Produces (`sceneTypes.ts`), mirroring Task 5:
  - `ScenePart {name: string; group: "skin" | "structure" | "component"; mass_text: string | null; positions_b64: string; indices_b64: string; triangles: number}`;
  - `ReplaySample {t_s; agl_m; roll_deg; pitch_deg; airspeed_ms; heading_deg?; north_m?; east_m?}` (all numbers);
  - `ReadoutSpec {key: keyof ReplaySample; label: string; format: string; unit: string}`;
  - `ReplayData {samples: ReplaySample[]; has_pose: boolean; sitl_passed: boolean | null; readouts: ReadoutSpec[]; notes: string[]}`;
  - `SceneChip {label; value}`;
  - `SceneData {cg_m: [number, number, number]; cg_text: string; description: string; chips: SceneChip[]; parts: ScenePart[]; replay: ReplayData | null}`.
- Produces (`sceneGuards.ts`): `asSceneData(raw: unknown): SceneData`:
  - it requires `format_version === 1`, three finite `cg_m`, and string `cg_text` and `description`. Otherwise it throws `ApiRequestError(0, "bad_response", …)`;
  - a part with an unknown group or non-string b64 is dropped;
  - a replay with any non-finite sample value, or fewer than 2 samples, becomes `null`;
  - a readout whose `key` is not a sample key is dropped.
- Produces (`decode.ts`): `decodeBase64(b64: string, ArrayType: Float32ArrayConstructor | Uint32ArrayConstructor)`. It throws `Error("mesh payload has a partial element")` as `viewer.js` does.
- Produces (`frames.ts`), ported from `src/viewer/viewer.js` with the same conventions and comments:
  - `cadToBody(cad: Float32Array, cg: readonly number[]): Float32Array` (a new array);
  - `attitudeToScene(rollDeg, pitchDeg, headingDeg): Quaternion`;
  - `nedToScene(northM, eastM, altitudeM): Vector3`;
  - `headingForward(headingDeg): Vector3`.
- Produces (`replayClock.ts`):
  - `sampleIndex(samples: readonly ReplaySample[], t: number): number`, a binary search for the last sample with `t_s <= t`;
  - `PreparedReplay {start; end; positions: Vector3[]; quaternions: Quaternion[]}` and `prepareReplay(replay: ReplayData): PreparedReplay`;
  - `poseAt(prepared, samples, t): {index; position: Vector3; quaternion: Quaternion; heading: number}`, interpolated, for drawing only (open question N4);
  - `readoutsAt(replay: ReplayData, t: number): {label: string; text: string}[]`. Each `text` is `` `${formatNumber(sample[key], format)} ${unit}` `` from the **recorded** sample at `sampleIndex(t)`, never interpolated (N3). A degree unit has no space: `"12.3°"`.
- Produces (`orbit.ts`):
  - `ORBIT_STEP_DEG = 15`; `ZOOM_FACTOR = 1.25`; `MIN_POLAR_DEG = 5`; `MAX_POLAR_DEG = 175`; `MIN_DISTANCE_RADII = 1.2`; `MAX_DISTANCE_RADII = 60`;
  - `OrbitAction = "left" | "right" | "up" | "down" | "zoomIn" | "zoomOut" | "reset"`;
  - `orbitKeyAction(key: string): OrbitAction | null` maps `ArrowLeft`/`ArrowRight`/`ArrowUp`/`ArrowDown`, `+`/`=`/`PageUp` (zoomIn), `-`/`PageDown` (zoomOut) and `Home` (reset);
  - `applyOrbit(view: {distance: number; azimuthDeg: number; polarDeg: number}, action: Exclude<OrbitAction, "reset">, radius: number): {distance; azimuthDeg; polarDeg}` gives a new object, with azimuth wrapped to [0, 360) and polar and distance clamped;
  - `VIEW_PRESETS: Record<"three_quarter" | "front" | "side" | "top", {azimuthDeg: number; polarDeg: number}>` = `{three_quarter: {azimuthDeg: 140, polarDeg: 60}, front: {0, 90}, side: {90, 90}, top: {0, MIN_POLAR_DEG}}`. Azimuth 0 looks from ahead of the nose.
- The fixture `scene.json` is hand-written: a one-triangle skin, a one-triangle component named `<img src=x onerror=alert(1)>` with `mass_text`, and a 20-sample replay with pose. `fixtures/index.ts` exports `SCENE = asSceneData(...)`.
- `tests/test_web_scene_fixture.py`: the fixture's key sets (top level, part, replay, sample, readout) equal those of `scene_payload` on a planted model (Task 5's `_planted`).
- `sourceGuards.test.ts` adds `test("only viewer3d imports three", …)`: every file outside `src/viewer3d/` must not match `/from\s+["']three(\/|["'])/`.

- [ ] **Step 1: Write the failing tests**

```ts
test("reads the fixture; a bad part drops only itself; a broken replay becomes null", ...);
test("a scene without three finite CG numbers is a bad response", ...);
test("cadToBody turns the CAD frame into body axes about the CG", () => {
  expect(Array.from(cadToBody(new Float32Array([1, 2, 3]), [0.5, 0, 1]))).toEqual([-0.5, 2, -2]);
});
test("level flight heading north points the nose along scene -Z; heading east along +X", () => {
  const nose = new Vector3(1, 0, 0);
  expect(nose.clone().applyQuaternion(attitudeToScene(0, 0, 0)).toArray().map((v) => Math.round(v))).toEqual([0, 0, -1]);
  expect(nose.clone().applyQuaternion(attitudeToScene(0, 0, 90)).toArray().map((v) => Math.round(v))).toEqual([1, 0, 0]);
});
test("readouts show the recorded sample at or before the time, formatted by the server's formats", () => {
  // samples t 0, 1, 2 with agl 10, 20, 30; t = 1.9 → "Altitude" "20.0 m", not 29.0
  expect(readoutsAt(replay, 1.9)).toContainEqual({ label: "Altitude", text: "20.0 m" });
  expect(readoutsAt(replay, 1.9)).toContainEqual({ label: "Roll", text: "5.0°" });
});
test("sampleIndex is a binary search that clamps at both ends", ...);
test("orbit keys map to actions; other keys do nothing", ...);
test("applyOrbit steps 15°, wraps azimuth, clamps polar and distance", () => {
  expect(applyOrbit({ distance: 5, azimuthDeg: 350, polarDeg: 60 }, "right", 1)).toEqual({ distance: 5, azimuthDeg: 5, polarDeg: 60 });
  expect(applyOrbit({ distance: 5, azimuthDeg: 0, polarDeg: 10 }, "up", 1).polarDeg).toBe(5);
  expect(applyOrbit({ distance: 1.3, azimuthDeg: 0, polarDeg: 90 }, "zoomIn", 1).distance).toBe(1.2);
});
test("only viewer3d imports three", ...);
```
```python
def test_the_scene_fixture_has_the_servers_keys(quick_run): ...
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/viewer3d src/test/sourceGuards.test.ts`, then `pytest tests/test_web_scene_fixture.py`
Expected: FAIL with `Failed to resolve import "three"` (before install), then on the missing modules; `FileNotFoundError` for `scene.json`.

- [ ] **Step 3: Install the pins** (and commit `package-lock.json`). **Implement** the types, guard, fixture and pure modules.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/viewer3d src/test && npx tsc --noEmit`, then `pytest tests/test_web_scene_fixture.py`
Expected: all passed. `npm ls three @types/three` prints exactly `0.187.0` for both.

- [ ] **Step 5: Commit**

```bash
git add web/package.json web/package-lock.json web/src/viewer3d web/src/test tests/test_web_scene_fixture.py
git commit -m "feat: pin three 0.187.0; scene data guard, frames, replay clock and keyboard orbit" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 11: The scene engine: three.js drawing behind an injectable renderer

**Files:**
- Create: `web/src/viewer3d/sceneEngine.ts`
- Test: `web/src/viewer3d/sceneEngine.test.ts`

**Interfaces:**
- Consumes:
  - `SceneData` and `decodeBase64`;
  - `cadToBody`, `attitudeToScene`, `nedToScene`, `headingForward`;
  - `prepareReplay`, `poseAt`, `readoutsAt`, `sampleIndex`;
  - `applyOrbit`, `VIEW_PRESETS` (Task 10);
  - `OrbitControls` from `three/examples/jsm/controls/OrbitControls.js`.
- Produces:
  - `RendererLike {domElement: HTMLCanvasElement; setPixelRatio(r: number): void; setSize(w: number, h: number, updateStyle?: boolean): void; setAnimationLoop(cb: ((t: number) => void) | null): void; render(scene: Scene, camera: Camera): void; dispose(): void}`.
  - `CreateRenderer = () => RendererLike`. The default is `() => new WebGLRenderer({antialias: true})`.
  - `class WebGLUnavailableError extends Error`.
  - `SceneColors {background; gridFine; gridCoarse; skin; structure; trail; cg: string}`.
  - `ViewMode = "shape" | "xray"`; `CameraMode = "orbit" | "chase"`; `ViewPreset = keyof typeof VIEW_PRESETS`.
  - `ReplayState {t: number; playing: boolean; readouts: {label: string; text: string}[]}`.
  - `SceneEngine` has these methods:
    - `setMode(mode)`, `setColors(colors)`, `setPreset(preset)`, `orbit(action: OrbitAction)`;
    - `setCameraMode(mode)`, `seek(t)`, `play()`, `pause()`, `setSpeed(speed: number)`;
    - `resize(width: number, height: number)`;
    - `dispose()`;
    - `readonly replayRange: {start: number; end: number} | null`.
  - `createSceneEngine(container: HTMLElement, data: SceneData, options: {colors: SceneColors; reducedMotion: boolean; createRenderer?: CreateRenderer; onReplay?: (state: ReplayState) => void}): SceneEngine`:
    - it builds the parts as in `viewer.js`: the skin colour, kit structure colours by name, and the component palette in order;
    - it adds the CG marker, the ground grids and the scale bar, and the replay trail when there is a replay;
    - it appends the renderer's canvas to `container`;
    - when `createRenderer()` throws, it wraps the error in `WebGLUnavailableError` and leaves the container empty;
    - X-ray makes the skin translucent (`XRAY_SKIN_OPACITY = 0.2`) and shows the components and the CG marker;
    - `play()` advances `t` by frame time × speed (frame time clamped at `MAX_FRAME_DT_S = 0.1`) and stops at the end. Nothing plays until `play()` is called, and `controls.autoRotate` is always `false`;
    - `onReplay` fires on every seek, play and pause with `readoutsAt`;
    - with `reducedMotion`, presets and chase set the camera at once; otherwise they ease over `PRESET_EASE_MS = 400`;
    - `orbit("reset")` applies `three_quarter`;
    - `dispose()` makes no WebGL calls after it. It calls `setAnimationLoop(null)`, `controls.dispose()`, each geometry's and material's `dispose()` (traversing the scene) and `renderer.dispose()`, then removes the canvas. Calling it twice does nothing the second time.
  - Big meshes never reach here: the server caps them (Task 5).

- [ ] **Step 1: Write the failing tests** (`FakeRenderer` implements `RendererLike` with `vi.fn()` methods and a real `document.createElement("canvas")`)

```ts
test("builds one mesh per part, a CG marker and a trail for the replay", () => {
  const engine = createSceneEngine(host, SCENE, { colors: COLORS, reducedMotion: false, createRenderer: () => fake });
  expect(host.querySelector("canvas")).toBe(fake.domElement);
  expect(engine.replayRange).toEqual({ start: 0, end: 1.9 });
});
test("dispose frees every geometry, material, the controls and the renderer, and stops the loop", () => {
  const geometryDispose = vi.spyOn(BufferGeometry.prototype, "dispose");
  const materialDispose = vi.spyOn(Material.prototype, "dispose");
  const engine = createSceneEngine(host, SCENE, { colors: COLORS, reducedMotion: false, createRenderer: () => fake });
  engine.dispose(); engine.dispose();
  expect(geometryDispose.mock.calls.length).toBeGreaterThanOrEqual(SCENE.parts.length + 1);
  expect(materialDispose.mock.calls.length).toBeGreaterThanOrEqual(SCENE.parts.length + 1);
  expect(fake.setAnimationLoop).toHaveBeenLastCalledWith(null);
  expect(fake.dispose).toHaveBeenCalledTimes(1);
  expect(host.querySelector("canvas")).toBeNull();
});
test("a renderer that cannot start raises WebGLUnavailableError", () => {
  expect(() => createSceneEngine(host, SCENE, { colors: COLORS, reducedMotion: false,
    createRenderer: () => { throw new Error("no context"); } })).toThrow(WebGLUnavailableError);
  expect(host.childElementCount).toBe(0);
});
test("X-ray makes the skin translucent and shows the components", ...);
test("seek reports the recorded readouts; play advances by speed and stops at the end", ...); // drive the loop callback
test("nothing plays or rotates until asked", ...);           // fire the loop 100 frames → onReplay never playing; autoRotate false
test("reduced motion snaps presets; otherwise they ease", ...);
test("setColors repaints the background and grids", ...);
test("a model without a replay has no replay range and ignores play", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/viewer3d/sceneEngine.test.ts`
Expected: FAIL with `Failed to resolve import "./sceneEngine"`.

- [ ] **Step 3: Implement** `sceneEngine.ts`. If it would pass 400 lines, split the replay wiring into `viewer3d/sceneReplay.ts`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/viewer3d && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/viewer3d
git commit -m "feat: three.js scene engine with replay, X-ray, presets and full disposal" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 12: The 3D view component: controls, keyboard, text alternative, failures, theme, lazy chunk

**Files:**
- Create: `web/src/viewer3d/AircraftView.tsx` (default export), `web/src/viewer3d/viewerCopy.ts`, `web/src/viewer3d/Viewer3d.css`, `web/src/results/LazyAircraftView.tsx`, `web/src/theme/useDocumentTheme.ts`
- Modify: `web/src/styles/tokens.css` (`--viewer-bg`, `--viewer-grid-fine`, `--viewer-grid-coarse`, `--viewer-skin`, `--viewer-structure`, `--viewer-trail`, `--viewer-cg`, light and dark, from `viewer.js` / `template.html`'s values)
- Test: `web/src/viewer3d/AircraftView.test.tsx` (mocks `./sceneEngine`), `web/src/results/LazyAircraftView.test.tsx`, `web/src/theme/useDocumentTheme.test.ts`

**Interfaces:**
- Consumes:
  - `createSceneEngine`, `WebGLUnavailableError` (Task 11);
  - `asSceneData` and `orbitKeyAction` (Task 10);
  - `getJson`, `readableMessage`, `ApiRequestError` (Phase 2);
  - `nameOrUntitled`.
- Produces:
  - `useDocumentTheme(): Theme` reads `data-theme` on `<html>`, defaulting to `"light"`, and follows changes through a `MutationObserver`.
  - `viewerCopy.ts`:
    - `LOADING_3D_TEXT = "Loading the 3D view…"`;
    - `NO_WEBGL_TEXT = "This browser cannot show the 3D view (WebGL is off or unavailable). viewer.html and the STEP files are in the Files tab."`;
    - `SCENE_FAILED_PREFIX = "The 3D view could not load:"`;
    - `OPEN_FILES_LABEL = "Open the Files tab"`;
    - `KEY_HELP = "Arrow keys rotate, + and − zoom, Home resets the view."`;
    - `SITL_FAILED_BADGE = "Simulated flight: failed"`;
    - `viewerLabel(name)` gives `` `3D model: ${nameOrUntitled(name)}` ``.
  - `AircraftView({sceneUrl, missionName, size, onOpenFiles}: {sceneUrl: string; missionName: string; size: "compact" | "tall"; onOpenFiles: () => void})`, the default export.
    - **Loading:** it gets `getJson(sceneUrl, asSceneData, local.signal)` with a local `AbortController` per effect run. While waiting it shows `LOADING_3D_TEXT` in an `aria-busy` box of the final size.
    - **Failures, in words:**
      - an `ApiRequestError` with code `not_found` or `too_large` shows the server's message and an `OPEN_FILES_LABEL` button that calls `onOpenFiles`;
      - any other failure shows `` `${SCENE_FAILED_PREFIX} ${readableMessage(error)}` ``, a "Try again" button and `OPEN_FILES_LABEL`;
      - a `WebGLUnavailableError` shows `NO_WEBGL_TEXT` and `OPEN_FILES_LABEL`.
    - **The stage:** `<div role="application" aria-roledescription="3D view" aria-label={viewerLabel(name)} aria-describedby={descId} tabIndex={0} className="viewer-stage viewer-<size>">`. It is 420 px tall when compact and 640 px when tall, with a visible `:focus-visible` ring. On it, `keydown` → `orbitKeyAction`; a matched key calls `engine.orbit(action)` and `preventDefault`.
    - **Text alternative:** under the stage, `<p id={descId}>` holds `description`, then `cg_text`, then each chip as `"label value"`, then `KEY_HELP`.
    - **Toolbar** (native controls only):
      - Shape / X-ray as two `aria-pressed` buttons;
      - a "View" group: Three-quarter, Front, Side, Top;
      - Rotate left, Rotate right, Rotate up, Rotate down, Zoom in, Zoom out and Reset view, each calling `engine.orbit`.
    - **Replay group** (only with a replay):
      - Play / Pause (`aria-pressed`);
      - `<select>` "Speed" with 0.5×, 1×, 2× and 4×;
      - `<input type="range">` "Flight time", stepping through the recorded samples' `t_s` (`min`/`max` from `replayRange`, `step="any"`), with `aria-valuetext` set to the time readout's text;
      - `<select>` "Camera" with Orbit and Chase;
      - a `<dl aria-label="Flight readouts">` with no `aria-live`;
      - each of `replay.notes`;
      - `SITL_FAILED_BADGE` when `sitl_passed === false`.
    - **Legend:** in X-ray, `<ul aria-label="Components">` lists each non-skin part's name and `mass_text`, with a swatch.
    - **Theme:** colours are read from the `--viewer-*` tokens through `getComputedStyle(document.documentElement)` and passed to `createSceneEngine`. `setColors` runs again when `useDocumentTheme()` changes.
    - **Reduced motion:** `reducedMotion` is `matchMedia("(prefers-reduced-motion: reduce)")`, guarded when `matchMedia` is absent.
    - **Size:** a `ResizeObserver`, when present, calls `engine.resize`.
    - **Unmount:** it aborts the load and calls `engine.dispose()`.
  - `LazyAircraftView(props)` is `<Suspense fallback={<p>{LOADING_3D_TEXT}</p>}>` around `lazy(() => import("../viewer3d/AircraftView"))`. It is the only route from `results/` to `viewer3d/AircraftView`.

- [ ] **Step 1: Write the failing tests** (`vi.mock("./sceneEngine", …)` returns a fake engine whose methods are `vi.fn()`; `fakeFetch` routes `GET /api/runs/r/scene`)

```tsx
test("loads the scene and wires every control to the engine", async () => {
  render(<AircraftView sceneUrl="/api/runs/r/scene" missionName="M" size="tall" onOpenFiles={vi.fn()} />);
  await user.click(await screen.findByRole("button", { name: "X-ray" }));
  expect(engine.setMode).toHaveBeenCalledWith("xray");
  await user.click(screen.getByRole("button", { name: "Top" }));
  expect(engine.setPreset).toHaveBeenCalledWith("top");
  await user.click(screen.getByRole("button", { name: "Play" }));
  expect(engine.play).toHaveBeenCalled();
  await user.selectOptions(screen.getByRole("combobox", { name: "Camera" }), "chase");
  expect(engine.setCameraMode).toHaveBeenCalledWith("chase");
});
test("keyboard on the 3D view rotates, zooms and resets", async () => {
  const stage = await screen.findByRole("application", { name: "3D model: M" });
  stage.focus();
  await user.keyboard("{ArrowLeft}{+}{Home}");
  expect(engine.orbit.mock.calls.map((c) => c[0])).toEqual(["left", "zoomIn", "reset"]);
});
test("every control is a native button, select or range with a name", ...);
test("the text alternative describes the aircraft from server strings", ...);    // description, cg_text, chips, KEY_HELP
test("part names in the legend render as text", ...);                          // "<img src=x onerror=alert(1)>" literal
test("no WebGL says so in words and offers the Files tab", ...);               // createSceneEngine throws WebGLUnavailableError
test("a model too large to draw says why and offers the Files tab", ...);      // 409 too_large → message + button → onOpenFiles
test("a missing model or a load failure says why, with Try again", ...);      // 404 not_found; then network failure → Try again refetches
test("unmount disposes the engine and aborts the load", ...);
test("follows the page theme", ...);                                           // data-theme → dark: setColors with the dark tokens
test("reduced motion is passed to the engine", ...);
// LazyAircraftView.test.tsx
test("shows Loading the 3D view while the chunk loads, then the view", ...);
// useDocumentTheme.test.ts
test("follows data-theme changes on html", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/viewer3d/AircraftView.test.tsx src/results/LazyAircraftView.test.tsx src/theme`
Expected: FAIL with `Failed to resolve import`.

- [ ] **Step 3: Implement** the component, copy, CSS, tokens, the hook and the lazy wrapper.

- [ ] **Step 4: Run the tests and the build split check**

Run: `npx vitest run src/viewer3d src/results src/theme src/styles src/test && npx tsc --noEmit && npm run build`
Expected: all passed. The build lists a separate `assets/AircraftView-*.js` chunk.

- [ ] **Step 5: Commit**

```bash
git add web/src/viewer3d web/src/results/LazyAircraftView.tsx web/src/results/LazyAircraftView.test.tsx web/src/theme web/src/styles/tokens.css
git commit -m "feat: built-in 3D view: controls, keyboard orbit, text alternative, failures in words, lazy chunk" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 13: The Overview: verdict, KPI strip, 3D, design checks, flight, mass, cost, Asked / Got, stages

**Files:**
- Create: `web/src/results/resultsCopy.ts`, `VerdictBlock.tsx`, `KpiStrip.tsx`, `GatesPanel.tsx`, `StagesList.tsx`, `OverviewPanel.tsx`
- Test: `web/src/results/OverviewPanel.test.tsx`

**Interfaces:**
- Consumes:
  - `RunDetail`;
  - `DataTableView`, `TextList`;
  - the charts;
  - `LazyAircraftView` (Task 12);
  - `StageCardView` (Phase 3; each card is passed as `{...card, seq: index}`).
- Produces (`resultsCopy.ts`, all exact strings used by Tasks 13–14):
  - `SIZING_NOT_RUN_TEXT = "Sizing did not produce a design for this run."`
  - `PARTS_NOT_RUN_TEXT = "No parts list: the catalog step did not complete for the final iteration."`
  - `BOM_CAPTION = "Catalog parts are representative; verify against manufacturer datasheets."`
  - `COST_DETAIL_SUMMARY = "Cost detail: sources and flags per line"`
  - `AERO_NOT_RUN_TEXT = "OpenVSP aerodynamics and CAD were not run for this design."`
  - `NO_VIEWER_TEXT = "No 3D model for this run. The model is built by the aero/CAD stage, which runs at full depth in the Docker image; runs made before the 3D viewer existed do not have one."`
  - `VIEWER_CAPTION = "viewer.html is the same aircraft as a self-contained page: open it offline in any browser or share it as is."`
  - `VIEWER_DOWNLOAD_LABEL = "Download viewer.html"`
  - `FLIGHT_NOT_RUN_TEXT = "The ArduPilot SITL flight test was not run for this design."`
  - `FLIGHT_CAPTION = "ardupilot.param was flown in arduplane + JSBSim: take-off (VTOL climb and transition for a quadplane), then +15° roll and +10° pitch steps in FBWA. Details in sitl_report.json."`
  - `MORE_RESULTS = "More results"`
  - `TECHNICAL_DETAIL = "Technical detail"`; `CLOSEST_FIXES = "Closest fixes"`; `WARNINGS_HEADING = "Warnings"`.
- Produces (components):
  - `VERDICT_TONES: Record<string, "good" | "warn" | "bad" | "neutral">`: `works` good, `flight_test_failed` warn, `does_not_close` bad, `error` bad, `ok` and `needs_info` neutral. Any other kind is neutral.
  - `VerdictBlock({summary, texts})` shows, in order:
    - `experimental_banner`;
    - the label in a pill (`tone-<tone>`), then `sentence`;
    - `bullets`;
    - "Closest fixes" (`h3`) with `fixes`, or `fixes_note`;
    - a closed `<details>` "Technical detail";
    - "Warnings".
  - `KpiStrip({tiles})` is `<dl className="kpi-strip" aria-label="Key numbers">` of label / value / detail. Nothing renders when empty.
  - `GATE_STATUS_WORDS = {pass: "Passed", fail: "Failed", "not gated": "Not applicable"}`; `gateStatusWord(status)` returns the mapped word, or `status` as is.
  - `GatesPanel({gates, checks})` is an `h3` "Design checks", then `checks`, then one item per gate: the status word, `title`, `sentence` and `detail`.
  - `stagesSummaryText(n)` gives `` `How the design was reached (${n} stages)` ``. `StagesList({stages})` is a closed `<details>`, or nothing when empty.
  - `KNOWN_TABLE_KEYS: ReadonlySet<string>` holds the keys placed here and in Task 14:
    - `sizing`, `phases`, `propulsion`, `bom`, `aero`, `cad`, `gates`, `fcs`;
    - `cost_summary`, `cost_detail`, `critic_iterations`;
    - `link_budget`, `power_budget`, `wiring_pod`;
    - `structure`, `gust_flight`.
  - `OverviewPanel({detail, missionName, onOpenFiles})` shows, in order:
    1. `VerdictBlock`;
    2. `KpiStrip`;
    3. a two-column row: `LazyAircraftView` (compact) when `scene_url`, else `NO_VIEWER_TEXT`; and `GatesPanel`;
    4. "Simulated flight test", "Mass budget" and "Cost by group" (with `cost_footnote`):
       - the flight panel shows the flight stage card's `headline`, the Roll and Pitch charts and `tables.fcs`, or `FLIGHT_NOT_RUN_TEXT`;
       - the mass and cost panels are left out when their data is null;
    5. "What you asked for and what you got", then `checks`, `payload_summary`, `avionics_summary` and `assumptions_used`;
    6. `<details>` "Assumptions made while reading the request";
    7. `StagesList`;
    8. "More results": each unknown table key, captioned with underscores replaced by spaces.

    The layout is one column under 900 px, with no horizontal page scroll.

- [ ] **Step 1: Write the failing tests** (`LazyAircraftView` mocked to a stub showing its `sceneUrl`)

```tsx
test("the verdict, its tone in words, bullets, fixes and technical detail", ...);
test("an unknown verdict kind reads neutral with its label", ...);
test("KPI tiles show the server's strings in order", ...);
test("each gate shows its status in words, its title and its plain sentence", ...);
test("the 3D view is the built-in one, given the scene URL", ...);   // stub shows "/api/runs/20261219T101500Z-g1-demo/scene"; no iframe
test("a quick run's overview has no 3D, flight or cost panels and says why", () => {
  const raw = rawRunDetail();
  raw.scene_url = null; raw.charts.flight_trace = null; raw.charts.cost_by_group = null; delete raw.tables.fcs;
  render(<OverviewPanel detail={asRunDetail(raw)} missionName="Demo" onOpenFiles={vi.fn()} />);
  expect(screen.getByText(NO_VIEWER_TEXT)).toBeInTheDocument();
  expect(screen.getByText(FLIGHT_NOT_RUN_TEXT)).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Cost by group" })).toBeNull();
});
test("stages fold away and list every critic pass, failures in words", ...);
test("unknown tables appear under More results", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/results/OverviewPanel.test.tsx`
Expected: FAIL with `Failed to resolve import`.

- [ ] **Step 3: Implement** the copy module and the components.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/results && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/results
git commit -m "feat: the results Overview: verdict, KPI strip, 3D, checks, flight, mass, cost, stages" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 14: The tabs and the six design tabs (Sizing, Components, Aero & CAD, 3D, Flight test, Critic)

**Files:**
- Create: `web/src/results/ResultsTabs.tsx`, `web/src/results/designPanels.tsx`
- Test: `web/src/results/ResultsTabs.test.tsx`, `web/src/results/designPanels.test.tsx`

**Interfaces:**
- Consumes:
  - `resultsCopy.ts`;
  - `DataTableView`, `TextList`;
  - `FlightTraceChart`;
  - `LazyAircraftView`;
  - `GatesPanel`;
  - `StageCardView`.
- Produces (`ResultsTabs.tsx`):
  - `ResultsTabId = "overview" | "sizing" | "components" | "aero" | "viewer" | "flight" | "critic" | "report" | "files"`.
  - `RESULTS_TABS`, in order: Overview, Sizing, Components, Aero & CAD, 3D, Flight test, Critic, Report, Files.
  - `ResultsTabs({active, onSelect, renderPanel})`:
    - a `role="tablist"` labelled "Results", with `role="tab"` buttons carrying `aria-selected`, `aria-controls` and a roving `tabIndex`;
    - arrows wrap, and with Home and End they move focus only; Enter and Space select;
    - only the active `role="tabpanel"` (`tabIndex={0}`, labelled by its tab) is rendered.
- Produces (`designPanels.tsx`), each `({detail, missionName, onOpenFiles}: PanelProps)`; each heading is an `h3`:
  - `SizingPanel`:
    - `sizing` (row headers), "Mission phases" and "Propulsion match";
    - `SIZING_NOT_RUN_TEXT` without sizing.
  - `ComponentsPanel`:
    - "Parts" (`bom`) with `BOM_CAPTION`, or `PARTS_NOT_RUN_TEXT`;
    - "Cost estimate": `cost_warnings`, `cost_summary`, `<details>` `COST_DETAIL_SUMMARY` with `cost_detail`, and `cost_footnote`. Without `cost_summary`, it shows `summary.parts_cost`;
    - "Avionics and electrical": "Avionics notes", `rc_loss`, "Link budget", "Power budget", "Wiring and pod".
  - `AeroCadPanel`:
    - "Aerodynamics (VSPAERO)";
    - "CAD, mass properties and packaging" (row headers) with `kit_summary`;
    - "Gust loads and flutter" (`structure`) with `structure_estimates`, when present;
    - `AERO_NOT_RUN_TEXT` when both `aero` and `cad` are absent.
  - `ViewerPanel`:
    - `LazyAircraftView` (tall) when `scene_url`, else `NO_VIEWER_TEXT`;
    - then, when `viewer_download_url`, a `VIEWER_DOWNLOAD_LABEL` button (Task 15's `useDownloads`) and `VIEWER_CAPTION`.
  - `FlightTestPanel`:
    - `fcs` with `FLIGHT_CAPTION`;
    - the two trace charts;
    - the flight stage card;
    - "Gust and crosswind cases (AUTO leg)" with `gust_characterisation`, when present;
    - or `FLIGHT_NOT_RUN_TEXT`.
  - `CriticPanel`:
    - "Final critic gates": `GatesPanel` and `tables.gates`;
    - "Critic iterations";
    - `critic_note`.

- [ ] **Step 1: Write the failing tests**

```tsx
test("tabs follow the WAI-ARIA pattern with manual activation", async () => {
  render(<Harness />);
  const overview = screen.getByRole("tab", { name: "Overview" });
  overview.focus();
  await user.keyboard("{ArrowRight}");
  expect(screen.getByRole("tab", { name: "Sizing" })).toHaveFocus();
  expect(overview).toHaveAttribute("aria-selected", "true");
  await user.keyboard("{Enter}");
  expect(screen.getAllByRole("tabpanel")).toHaveLength(1);
  await user.keyboard("{End}{ArrowRight}");
  expect(overview).toHaveFocus();
});
test("each design tab shows the server tables under their headings", ...);
test.each([
  ["sizing", SizingPanel, SIZING_NOT_RUN_TEXT], ["bom", ComponentsPanel, PARTS_NOT_RUN_TEXT],
  ["aero+cad", AeroCadPanel, AERO_NOT_RUN_TEXT], ["scene", ViewerPanel, NO_VIEWER_TEXT], ["fcs", FlightTestPanel, FLIGHT_NOT_RUN_TEXT],
])("a tab whose stage did not run says why (%s)", ...);
test("the 3D tab offers viewer.html for download beside the built-in view", ...);
test("the gust keys render by name when present and are absent otherwise", ...);
test("without a cost estimate the parts cost line says it was not priced", ...);
test("the critic tab lists every gate sentence and every critic pass", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/results/ResultsTabs.test.tsx src/results/designPanels.test.tsx`
Expected: FAIL with `Failed to resolve import`.

- [ ] **Step 3: Implement** the tabs and the panels. The download button may be wired in Task 15.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/results && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/results
git commit -m "feat: results tabs (manual activation) and the six design tabs at Streamlit parity" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 15: Downloads, the Files tab and the Report tab

**Files:**
- Create: `web/src/results/download.ts`, `useDownloads.ts`, `FilesPanel.tsx`, `ReportPanel.tsx`; `tests/test_web_results_constants.py`
- Modify: `web/src/results/designPanels.tsx` (`ViewerPanel` uses `useDownloads`)
- Test: `web/src/results/download.test.ts`, `FilesPanel.test.tsx`, `ReportPanel.test.tsx`

**Interfaces:**
- Consumes:
  - `errorFromResponse`, `readJson`, `readableMessage` (Phase 2);
  - `ReportView` (Task 7).
- Produces:
  - `downloadFile(url, fileName, signal?): Promise<void>`:
    - it fetches `{credentials: "same-origin", cache: "no-store", signal}`;
    - a non-2xx answer throws `errorFromResponse(status, await readJson(response))`;
    - otherwise it takes the blob, makes an object URL, clicks a detached `<a download>` and revokes the URL in `finally`.
  - `DownloadState`, a union: `{kind: "idle"}`, `{kind: "downloading"}`, `{kind: "failed"; message}`.
  - `useDownloads(): {stateOf(url): DownloadState; start(url, fileName): void; spoken: string}`:
    - a local `AbortController`, aborted on unmount;
    - a repeat `start` for a URL already downloading does nothing;
    - a failure gives `` `Could not download ${fileName}: ${readableMessage(error)}` ``, also in `spoken`.
  - `ARCHIVE_LABEL = "Download all files (.zip)"`; `DOWNLOADING_TEXT = "Downloading…"`; `NO_FILES_TEXT = "This run has no files to download."`; `NO_REPORT_TEXT = "No report is available for this run."`
  - `FILE_GROUPS`: `kit/` → "Laser-cut kit", `electrical/` → "Electrical", and the rest → "Run folder". Only non-empty groups are listed.
  - `FilesPanel({detail})`:
    - the `ARCHIVE_LABEL` button (save name `` `${run_id}.zip` ``);
    - one `h3` per group, with rows of a `` `Download ${name}` `` button, `size_text` and the row's state text;
    - one visually hidden `role="status"` (`spoken`);
    - `NO_FILES_TEXT` when there are no files and no archive.
  - `ReportPanel({detail})`: buttons for `design_report.md` and `design_report.pdf` when listed, then `ReportView`, or `NO_REPORT_TEXT`.
  - `tests/test_web_results_constants.py`: `ARCHIVE_LABEL` equals `design_archive.ZIP_LABEL`.

- [ ] **Step 1: Write the failing tests** (`URL.createObjectURL` and `revokeObjectURL` stubbed; the anchor `click` spied)

```ts
test("downloads the body under the file's name and revokes the object URL", ...);
test("a 404 rejects with the server's message", async () => {
  fakeFetch({ "GET /x": { status: 404, json: { error: "not_found", message: "No such file in this run.", field_errors: [] } } });
  await expect(downloadFile("/x", "x")).rejects.toMatchObject({ message: "No such file in this run." });
});
test("a network failure rejects with the network message", ...);
test("lists every file with its size text, grouped run folder / kit / electrical", ...);
test("a failed download says which file and why, and the others still work", async () => {
  await user.click(screen.getByRole("button", { name: "Download oml.step" }));
  expect(await screen.findByText("Could not download oml.step: No such file in this run.")).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Could not download oml.step: No such file in this run.");
  await user.click(screen.getByRole("button", { name: "Download design_report.md" }));
  await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
});
test("Download all fetches the archive", ...);
test("a second click while downloading is ignored", ...);
test("shows the report and offers its markdown and PDF files", ...);
test("no report says so", ...);
```
```python
def test_the_archive_label_matches_streamlit():
    assert re.search(r'ARCHIVE_LABEL = "([^"]+)"', (WEB / "results" / "download.ts").read_text()).group(1) == ZIP_LABEL
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/results/download.test.ts src/results/FilesPanel.test.tsx src/results/ReportPanel.test.tsx`
Expected: FAIL with `Failed to resolve import`.

- [ ] **Step 3: Implement** them, including `ViewerPanel`'s button.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/results && npx tsc --noEmit`, then `pytest tests/test_web_results_constants.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/results tests/test_web_results_constants.py
git commit -m "feat: downloads with in-page failures; the Files and Report tabs" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 16: The Results moment wired end to end: load, layout, focus, Shell, replay runner, build split, docs, manual check

**Files:**
- Create: `web/src/results/useRunDetail.ts`, `RunDock.tsx`, `ResultsScreen.tsx`; `web/src/progress/outcomeFocus.ts`
- Modify:
  - `web/src/progress/RunEnded.tsx`: the focus hook moves out; the `finished` branch keeps only the run id line; `RESULTS_PENDING_TEXT` is deleted;
  - `web/src/app/Shell.tsx`;
  - `web/src/thread/Thread.tsx`: `showWelcome?: boolean`, default `true`;
  - `web/src/results/Results.css`;
  - `scripts/dev_runners.py`;
  - `README.md`.
- Test: `web/src/results/useRunDetail.test.tsx`, `ResultsScreen.test.tsx`, `web/src/app/Shell.test.tsx`, `web/src/progress/RunEnded.test.tsx`, `tests/test_dev_runners.py`

**Interfaces:**
- Consumes:
  - `asRunDetail`;
  - `ResultsTabs` and the panels;
  - `EndedRun`, `endedHeading`, `ProgressDetails`, `formatElapsed`;
  - `getJson`;
  - `load_run_view`, `RunHooks`, `ArtifactCallback(run_id, name)`.
- Produces:
  - `useOutcomeFocusOrAnnouncement(shouldTakeFocus, heading)`, moved unchanged.
  - `RunDetailState`, a union: `{kind: "loading"}`, `{kind: "loaded"; detail}`, `{kind: "running"}`, `{kind: "failed"; message}`.
  - `useRunDetail(runId): {state; retry}`:
    - it does `getJson(` `` `/api/runs/${encodeURIComponent(runId)}` `` `, asRunDetail, local.signal)` with a local controller per effect run;
    - a `status` of `"running"` gives `running`;
    - nothing is set after unmount.
  - `RESULTS_LOADING_TEXT = "Loading the results…"`; `RESULTS_FAILED_PREFIX = "The results could not be loaded:"`; `RESULTS_STILL_WRITING_TEXT = "The run's files are still being written. Try again in a moment."`; `TRY_AGAIN = "Try again"`; `designedInText(s)` gives `` `Designed in ${formatElapsed(s)}` ``.
  - `RunDock({ended, thread})` is `<aside aria-label="Design thread">`. It holds `thread`, then `designedInText(elapsedS)` when it is not null, then a closed `<details>` "Steps and stage cards" with `ProgressDetails`.
  - `ResultsScreen({ended, missionName, thread, onBackToSheet})` is a `.results-layout` with `RunDock` and a `<section>` holding:
    - the `h2` `endedHeading(outcome)`, with the focus-or-announce hook;
    - the verdict sentence once loaded;
    - `ARCHIVE_LABEL` and `BACK_TO_SHEET`;
    - the body. For `loading` it is `aria-busy` (not announced). For `failed` it is the message plus `TRY_AGAIN`, spoken once. For `running` it is `RESULTS_STILL_WRITING_TEXT` plus `TRY_AGAIN`. For `loaded` it is `ResultsTabs` on Overview.

    `onOpenFiles` selects the Files tab and focuses that tab. The dock stacks under 900 px.
  - `Shell`'s `MomentView`: an ended `finished` outcome renders `<ResultsScreen key={runId} …>` with `<Thread … showWelcome={false} />`. Other outcomes keep `RunEnded`.
  - `scripts/dev_runners.py`:
    - `REPLAY_RUN_DIR_ENV = "ISR_FORGE_REPLAY_RUN_DIR"`;
    - `REPLAY_STAGE_FILES = ("sizing.json", "bom.json", "aero.json", "cad.json", "viewer_model.json", "viewer.html", "critic_log.json", "sitl_report.json", "cost.json", "design_report.md")`;
    - `replay_run(spec, settings, hooks) -> AgentRunView` copies the folder (a `ValueError` naming the env when it is unset or not a folder) to `outputs_root / f"{utc:%Y%m%dT%H%M%SZ}-replay"`. It calls `hooks.on_artifact(run_id, name)` per present file, in order, and returns `load_run_view(copy)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_replay_run_copies_the_folder_and_reports_each_stage(tmp_path, monkeypatch): ...
    # saved folder with sizing.json, cad.json, viewer_model.json → on_artifact names in that order; copy exists; id matches
    # RUN_ID_PATTERN and ends "-replay"
def test_replay_run_without_a_folder_names_the_setting(tmp_path, monkeypatch): ...
```
```tsx
test("loads the run and reports loaded", ...);
test("a failed load reports the server's words and retry fetches again", ...);
test("a run still being written reads running", ...);
test("unmount aborts the request", ...);
test("the heading takes focus when the run view had it; otherwise it is spoken once", ...);
test("loading is not announced; a failed load is, once", ...);
test("Open the Files tab from the 3D view selects and focuses Files", ...);
test("the dock shows the thread, Designed in 12:34 and the steps folded away", ...);
test("a finished run lands on its results with the heading focused", async () => {   // Shell.test.tsx
  expect(await screen.findByRole("heading", { name: "Design finished: Works" })).toHaveFocus();
  expect(await screen.findByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByText("Take-off mass")).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: /describe/i })).toBeDisabled();
});
test("a failed results load offers Try again and keeps Back", ...);
test("New design from the results returns to setup", ...);
test("a run that fails mid-way still lands on Design failed", ...);
test("a finished outcome given to RunEnded shows its run id and no pending text", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_dev_runners.py`, then `npx vitest run src/results src/app src/progress/RunEnded.test.tsx`
Expected: `ImportError: cannot import name 'replay_run'`; `Failed to resolve import`.

- [ ] **Step 3: Implement** the hook, the dock, the screen, the moved focus hook, the Shell, Thread and RunEnded changes, and `replay_run`.

- [ ] **Step 4: Run the whole web suite, coverage, type check, build and the chunk check**

Run: `npx vitest run && npm run coverage && npx tsc --noEmit && npm run build && ls dist/assets | grep -E '^AircraftView-.*\.js$' && ! grep -l WebGLRenderer dist/assets/index-*.js`
Expected:
- every test passes;
- coverage is at 80 % or more on all four measures;
- `tsc` prints nothing, and `✓ built`;
- one `AircraftView-*.js` file is listed;
- the final `grep` finds no index chunk containing `WebGLRenderer`.

Record the two chunk sizes (gzip) that Vite prints in the commit message.

- [ ] **Step 5: Run the Python suites this phase touched, plus the API suites**

Run: `pytest tests/test_results_text.py tests/test_stage_cards.py tests/test_api_results_rows.py tests/test_api_results_tables.py tests/test_api_run_downloads.py tests/test_api_scene.py tests/test_viewer.py tests/test_web_run_detail.py tests/test_web_scene_fixture.py tests/test_web_results_constants.py tests/test_dev_runners.py tests/test_api_run_detail.py tests/test_api_runs.py tests/test_api_jobs.py tests/test_web_job_events.py tests/test_web_fixtures.py tests/test_streamlit_free.py tests/test_results_summary.py tests/test_design_archive.py`
Expected: all passed.

- [ ] **Step 6: Manual check.**

  Setup:
  1. Start the API in one of two ways:
     - quick: `.venv/bin/python -m src.api.server`;
     - full-depth replay: `ISR_FORGE_REPLAY_RUN_DIR=../../outputs/20261214T115305Z-mapping-drone-2-h-endurance .venv/bin/python -m src.api.server --design-runner scripts.dev_runners:replay_run`.
  2. Run `npm run dev`.

  **Playwright pass**, for the real render (jsdom has no WebGL) and resizes. Take screenshots into the worktree's `.superpowers/sdd/<phase4>/screens/`:
  - the Overview's 3D, light and dark: the aircraft is drawn and the background follows the theme toggle at once;
  - X-ray: the skin is translucent, the components are coloured, and the legend is listed;
  - Front / Side / Top presets;
  - the replay at its start, middle and end: the trail is drawn and the readouts change;
  - Chase camera;
  - at 375 px wide: no horizontal page scroll, and the dock stacks;
  - launched with `--disable-webgl`: `NO_WEBGL_TEXT` and "Open the Files tab", which lands on Files;
  - the DevTools memory panel, or `performance.memory` where available: switching between the 3D and Overview tabs ten times leaves one canvas in the DOM. A console check confirms `document.querySelectorAll('canvas').length === 1`.

  **Keyboard and VoiceOver** (Safari and Chrome):
  - "Design finished: Works" is focused and read once. With focus parked on a rail row, it is spoken once (the Phase 6 carry).
  - Tab order: heading → Download all → Back → tablist (one stop) → panel → 3D toolbar → stage (VoiceOver reads the label and the description) → replay controls → dock → composer (disabled, with its reason).
  - On the stage, the arrows rotate, + and − zoom, and Home resets. The focus ring is visible in both themes. Every toolbar button has an accessible name.
  - With macOS "Reduce motion" on, presets snap and nothing moves until Play.
  - Files: Download all gives a zip with `design.json`. Delete one file and click it: the failure is shown and spoken, and the next file still downloads. Download viewer.html opens offline.
  - Report: tables read as tables, and `document.querySelectorAll('[role=tabpanel] a, [role=tabpanel] img').length === 0`.
  - Stop the API and press Try again: the message is spoken once. Restart the API: it loads.
  - Back focuses the sheet's first field with the values kept. New design returns to setup.

  Record findings and fixes in the commit message.

- [ ] **Step 7: Update `README.md`.**
  - In "Web UI (development)", replace "results and packaging come in later phases" with: "When a design finishes, the Results screen shows the overview (verdict, key numbers, a built-in 3D view with X-ray and flight replay, design checks, flight test, mass and cost) and the Sizing, Components, Aero & CAD, 3D, Flight test, Critic, Report and Files tabs, with every file and the whole run as a zip. Chat, explore and rerun come in Phase 5; packaging in Phase 6."
  - Add one line on `replay_run`.

- [ ] **Step 8: Commit**

```bash
git add web/src scripts/dev_runners.py tests/test_dev_runners.py README.md
git commit -m "feat: Results moment wired end to end: load, layout, focus, tabs, 3D and downloads" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

## Self-review

**1. Spec coverage:**

| Requirement | Task |
|---|---|
| Phase 4: Mission Control overview | 2, 9, 13 |
| Phase 4: every tab (Sizing, Components, Aero & CAD, 3D, Flight test, Critic, Report, Files) | 3, 14, 15 |
| Phase 4: 3D (rebuilt in the page by the user's ruling) | 5 (scene endpoint), 10–12 (data, engine, view), 13–14 (placed) |
| 3D controls: theme, zoom, Shape/X-ray, replay, camera | 11, 12 (theme from tokens; zoom by keys and buttons; Shape/X-ray; Play, speed and time; Orbit/Chase plus presets) |
| Phase 4: downloads | 4, 15 (viewer.html stays downloadable) |
| Goal 2: honest failures | 1, 2 (`stages`), 13 (verdict, failed checks in words), 12 (SITL failed badge in words) |
| Goal 3: KPI strip, 3D, five gates, traces, mass budget, cost by group; the thread docked | 2, 9, 12, 13, 16 |
| Goal 5 / decision 9: display strings; arrays only for drawing | 2, 3, 5 (`cg_text`, `mass_text`, description, readout formats), 9, 10 (readouts never interpolated) |
| Decision 10: nothing from a CDN at run time | three is bundled (Task 10); the lazy chunk is same-origin |
| Decision 12: text nodes; markdown without HTML | 7, 8, 12 (part names as text) |
| Decision 3: identical live and reopened | 2, 5, 6, 16 (a run id is the only input) |
| Phase 3 hand-off and rulings | 16 |
| Forward compatibility | 2, 6, 13, 14; decision 6 |

**Gaps found and filled:**
- Streamlit-only content was missing from the run JSON (Tasks 1 and 3).
- There was no zip endpoint (Task 4).
- There was no geometry or replay endpoint for an in-page view (Task 5).
- Chart arrays had no text (Task 3).
- `viewer.js`'s readouts interpolated numbers in the browser; now they show recorded samples (N3).
- The hover tooltip was mouse-only; the legend replaces it (N6).
- There was no full-depth run on the host (`replay_run`).

**2. Step scan:**
- Every code step names its file, signatures and exact strings or values: the caps, the readout formats, the presets, the orbit step and the copy.
- Every test step lists its names and assertions.
- The stated algorithms are:
  - the markdown rules;
  - min/max decimation;
  - the uniform stride with ends kept;
  - the replay binary search;
  - the orbit clamps and wrap;
  - the disposal order.
- No function body is written out.

**3. Type consistency:**
- `SceneData` and its parts mirror Task 5's JSON, pinned by `test_web_scene_fixture.py`.
- `RunDetail` mirrors Tasks 2–5, pinned by `test_web_run_detail.py`.
- `OrbitAction`, `VIEW_PRESETS` and `readoutsAt` are defined in Task 10 and used by Tasks 11–12.
- `createSceneEngine` and `WebGLUnavailableError` are defined in Task 11 and used by Task 12.
- `LazyAircraftView` is defined in Task 12 and used by Tasks 13–14.
- `resultsCopy.ts` is created in Task 13 and used by Task 14.
- `ARCHIVE_LABEL` is defined in Task 15 and used by Task 16.
- The THEME_MESSAGE_TYPE bridge from the earlier draft is gone everywhere.

**4. Review Focus:** nine lines. The five general ones are kept, and the four the coordinator asked for are added: a huge mesh, a missing geometry file, no WebGL and a long replay. Each is pinned to tests in its owning task.

**5. Proportion:** the code blocks are test assertions, the JSON shape and exact values. No engine, component, guard or route body is written out. Sixteen tasks replace thirteen because the 3D view is now three real units: data and pure helpers, the engine, and the component.
