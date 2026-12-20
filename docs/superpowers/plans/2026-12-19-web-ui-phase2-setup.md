# Web UI Phase 2 (front-end shell + Setup) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The React front end under `web/`: the shell (left rail, top bar, thread, mission sheet; light and dark themes) and the Setup moment: reference gallery, a mission sheet rendered from `/api/schema` with bounds and per-field origins, a chat composer that parses a description into chips and sheet values, hand-edit notes with Undo, the depth choice and "Design aircraft" (`POST /api/runs`).

**Architecture:** One pure mission store (a reducer) holds every sheet value with its origin (`chat`, `user`, `reference`, `default`), the thread entries and the parse notes; it drives both the sheet and the thread. The sheet's structure is built at run time from `/api/schema` (a small additive `layout` key places fields in sections; anything unplaced falls into "More"), so a new schema field appears without front-end changes. Components take plain props and callbacks; the three data hooks (`useBootstrap`, `useMissionChat`, `useStartRun`) are the only code that calls the API. Two additive API changes come first: `layout` and the mission-name cap in `/api/schema`, and `note_fields` in `/api/parse` (which field each "assumed …" note is about, so the client can apply the Phase 1 ruling on notes).

**Tech Stack:** React 18.3.1, TypeScript 6.0.3, Vite 8.4.1 (`@vitejs/plugin-react` 6.3.1), plain CSS custom properties, Vitest 5.1.2 + jsdom 31.0.1 + Testing Library (react 16.3.3, dom 10.4.2, user-event 14.6.14, jest-dom 8.0.0), `@vitest/coverage-v8` 5.1.2, fonts from `@fontsource-variable/*` 5.3.0 (bundled). Back end: the Phase 1 FastAPI app (Python 3.12, pytest).

**Spec:** `docs/superpowers/specs/2026-12-15-web-ui-design.md` (approved 2026-12-15). Binding here: Goals 1 and 5, Architecture → Front end, decisions 1, 4, 6, 9 and 12. Phase 1 plan (the API this consumes): `docs/superpowers/plans/2026-12-15-web-ui-phase1-api.md`, including its "Controller rulings".

## Global Constraints

- Every number shown comes from the API. The browser only formats: printf `%.Nf` from the schema's `format`, option labels, "yes"/"no". It never derives an engineering value (spec Goal 5).
- API text (names, labels, chips, notes, clarifications, error messages) renders as React text nodes only. No `dangerouslySetInnerHTML`, `innerHTML`, `insertAdjacentHTML` or markdown. Task 3's guard test enforces this (decision 12).
- The sheet renders whatever `/api/schema` returns: no client list of mission fields. The only named keys in client code are the payload datasheet link (`payload_model` → `payload_mass_kg`, `payload_power_w`, mirroring `requirements_form._fill_payload`). Each is skipped when the schema lacks it.
- Starting a run sends the sheet's current values as `requirements`, never a re-parse. "Design aircraft" is enabled only when every sheet field and assumption is valid and a depth is available (decision 4).
- Parse notes sent with a run follow the Phase 1 ruling. A note about specific fields goes only while every one of those fields still has origin `chat` from the same parse that wrote the note. A general note (no fields) goes only while some field from its parse still has origin `chat`. At most 20 notes (the API caps them at 20 × 500 characters).
- When there is no LLM (`meta.llm.available === false`), the composer is disabled and shows `meta.llm.problem` plus "See “Choosing the LLM” in the README." The sheet, the references and Design aircraft still work (decision 6).
- The composer caps text at `schema.limits.description_max_chars` (2,000). Parsing happens only on Send or an explicit Preview, never on a typing timer ("Calls made without asking": debounced and on demand).
- Development servers: Vite on `127.0.0.1:5173` (`strictPort`) and the API on `127.0.0.1:8090` (`python -m src.api.server`). Vite proxies `/api` to `process.env.ISR_FORGE_API ?? "http://127.0.0.1:8090"` with `changeOrigin: false`, so the API sees the browser's own Host and the same-origin guard passes.
- **Serving decision:** FastAPI static serving of `web/dist` and the Docker Node build stage are deferred to Phase 6 (packaging). In Phase 2 the app runs on the two dev servers above.
- No component framework and no CDN at run time: fonts come from the bundled `@fontsource-variable/inter`, `…/space-grotesk` and `…/jetbrains-mono` (decision 10).
- Exact pins: each was published at least two weeks before 2026-12-19, checked on the npm registry. `react` and `react-dom` 18.3.1; `@types/react` 18.3.32; `@types/react-dom` 18.3.7; `@types/node` 24.19.4; `typescript` 6.0.3; `vite` 8.4.1; `@vitejs/plugin-react` 6.3.1; `vitest` and `@vitest/coverage-v8` 5.1.2; `jsdom` 31.0.1; `@testing-library/react` 16.3.3; `@testing-library/dom` 10.4.2; `@testing-library/user-event` 14.6.14; `@testing-library/jest-dom` 8.0.0; the three `@fontsource-variable/*` packages 5.3.0. `web/.npmrc` sets `save-exact=true`, and `web/package-lock.json` is committed.
- Host toolchain: Node v26, npm 11. Web commands run from `web/`, and every `vitest` below means `npx vitest run <files>`.
- Themes: light and dark use the same token names. `data-theme` on `<html>` is always set by `theme.ts`: from the system preference by default, or from an explicit choice saved in `localStorage` (every access wrapped in try/catch).
- Accessibility basics: every input has a `<label>`; every control is a native button, input, select or `<details>`, reachable by Tab; `:focus-visible` shows a 2 px `var(--focus)` ring in both themes; origin is spelled out in words, never shown by colour alone; the thread is `role="log"` with `aria-live="polite"`.
- Every file under `web/src` stays under 800 lines (enforced by Task 3's guard test), and so does every Python file this plan touches.
- Phase 1 contract notes: a run status can be `"error"` (the history rail renders it; any unknown status renders neutral, with the API's `status_label` as its text). A gate verdict kind can be `"ok"`; verdicts are first consumed in Phase 4.
- Python tests: `pytest` means `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables /Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`, run from the worktree root.
- Every commit message ends with:
  ```
  Co-Authored-By: WOZCODE <contact@withwoz.com>
  Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G
  ```
- Out of scope: SSE progress and step cards (Phase 3; Phase 2 stops at a "designing" placeholder holding the job id), results (Phase 4), chat/explore/rerun and opening history items (Phase 5), packaging, static serving and browser E2E (Phase 6), the Fabrication editor (see decision 3 below).

## Review Focus

1. **Choice values that are not strings** (`group_constraint` 1/2/3 next to `"auto"`), **and values outside the option list** (a parse or an older reference carrying a layout the schema no longer offers): the number comes back as a number, and an unknown value stays visible, flagged "Pick one of the options." It is never silently swapped for the first option. Tests: Task 7 `keeps a numeric choice value as a number`, `flags a value that is not among the options`.
2. **Notes that no longer describe the sheet**: "assumed 18 m/s" for a field the parse never filled, a field later edited by hand, a field a later parse restated, or every chat field replaced by a reference. None of these is sent with the run; Undo brings a note back. Tests: Task 6 `drops a note whose field the parse did not fill`, `drops a note once its field is edited by hand and restores it on Undo`, `drops an earlier parse's note when a later parse restates its field`, `sends general notes only while a field from their parse is still from chat`.
3. **Half-typed or junk numbers** (`""`, `"-"`, `"12abc"`, `"Infinity"`, 9999 for endurance): the field shows an error and Design aircraft is disabled with "Fix 1 field on the sheet first." The run never carries NaN or null, and Escape restores the shown value. Tests: Task 5 `parseNumberText`, Task 7 `junk text commits null and shows the error`, `Escape restores the shown value`, Task 13 `an invalid field disables Design aircraft with the reason`.
4. **Hostile or odd text from the API or the LLM** (mission name `<img src=x onerror=alert(1)>`, a chip `<b>6</b>`, a note with markdown): it shows literally, and no element is created from it. Tests: Task 7 `hostile text renders literally`, Task 9 `chips and notes render as text, never HTML`, Task 3 `no file renders HTML from strings`.
5. **The server is down or says no** (network error, a 500 with an HTML body, 409 `busy`/`not_started`, 422 with `field_errors`, 429, 502): a readable message lands in the thread with any field errors listed. The composer keeps its text and nothing crashes. Tests: Task 4 client tests, Task 10 `a rate-limited send posts the server message and keeps the text`, Task 11 `409 and 422 come back as failed with details`, Task 13 `a 422 on start lists the field errors in the thread`.

## Decisions made in this plan (check these)

1. **Two small additive API changes** (Tasks 1 and 2). The first is `layout` and `limits.mission_name_max_chars` in `/api/schema`. Phase 1's `sections` cover numbers only, so the sheet would otherwise need a client-side placement list. The second is `note_fields` in `/api/parse`, because the notes are plain strings and the Phase 1 ruling ("send only notes whose field is still from chat") cannot be applied without knowing their fields. Both keys are additive: Phase 1 tests and clients are unaffected.
2. **Static serving deferred to Phase 6.** Phase 2 runs on the Vite dev server with the `/api` proxy.
3. **Fabrication editing deferred** (decision 9 asks for it on the sheet). The assumptions (16 fields) are editable here. The laser-kit settings are a table editor with unit conversions (`fabrication_panel.py`), so they are shown as one line, "Laser kit: default settings (editable in a later version)", and runs omit `fabrication` (the server's default). Proposed home: Phase 5, whose edit-and-rerun needs the same editor.
4. **Preview is a button**, not a typing timer. Send reuses the preview's response when the text is unchanged (one LLM call, not two).
5. **The default depth is the most thorough available one**, as the approved prototype shows: `full` in Docker and `quick` on the host. The Streamlit app defaults to quick.
6. **The Streamlit greying rules are not reproduced:** hand-launch limits greyed unless launching by hand, an EPP wing only for hand launch with kit layouts, the Jetson box when the ARK stack is chosen. Those are business rules. Here every field stays editable, and an invalid combination comes back as the server's 422 field errors, listed in the thread. Worth a later "dependencies" key in the schema if parity needs it.
7. **TypeScript 6.0.3**, not 7.x: 7.1.2 is two days old, and 7.0 is the native port.
8. **The history rail is read-only** until Phase 5 (opening runs). It lists the newest 50 runs with their status words.
9. **Only hand edits get Undo**, as the spec says. Picking a reference, "Start from defaults" and "New design" post a note without Undo. Assumption edits post no note; the section has "Reset to defaults".
10. **Picking a catalogue payload counts as one hand edit:** model, mass and power from `schema.payloads`, as one note with one Undo.

---

## File Structure

Back end (modified or new):

| File | Responsibility |
|---|---|
| `src/api/schema_payload.py` | gains `SHEET_PLACEMENT`, `sheet_layout`, `layout` and `limits.mission_name_max_chars` |
| `src/agent/parse_note_fields.py` | new: which sheet fields a parse note is about (pattern table) |
| `src/api/routes_parse.py` | `_response` gains `note_fields` |
| `scripts/dump_web_fixtures.py` | new: writes the schema and references fixtures for the web tests |
| `tests/test_api_schema.py`, `tests/test_parse_note_fields.py`, `tests/test_api_parse.py`, `tests/test_streamlit_free.py`, `tests/test_web_fixtures.py` | tests |
| `.gitignore`, `.dockerignore` | ignore `web/node_modules/`, `web/dist/`, `web/coverage/` |
| `README.md` | "Web UI (development)" lines in the Web API section |

Front end (`web/`, all new):

| File | Responsibility |
|---|---|
| `package.json`, `package-lock.json`, `.npmrc`, `tsconfig.json`, `vite.config.ts`, `index.html` | toolchain, pins, proxy, test config |
| `src/main.tsx` | mounts `<App/>`, imports fonts and global CSS |
| `src/styles/tokens.css`, `src/styles/base.css` | colour tokens (dark and light), fonts, reset, focus ring, `.visually-hidden` |
| `src/api/types.ts`, `src/api/guards.ts`, `src/api/client.ts` | API types, runtime shape checks, `getJson`/`postJson` with the error envelope |
| `src/format/number.ts` | `formatNumber`, `formatFieldValue`, `parseNumberText`, `boundText` |
| `src/sheet/sheetModel.ts`, `src/sheet/validate.ts`, `src/sheet/payloadFill.ts`, `src/sheet/assumptionModel.ts` | pure sheet structure, validation, datasheet fill, assumption bounds |
| `src/mission/missionState.ts`, `src/mission/selectors.ts` | the reducer (values, origins, thread, notes, assumptions) and derived values |
| `src/sheet/MissionSheet.tsx`, `src/sheet/SheetField.tsx`, `src/sheet/NumberInput.tsx`, `src/sheet/AssumptionsSection.tsx`, `src/sheet/MissionSheet.css` | the sheet |
| `src/references/ReferenceGallery.tsx`, `src/references/ReferenceGallery.css` | reference cards |
| `src/thread/Thread.tsx`, `src/thread/EditNote.tsx`, `src/thread/UnderstoodCard.tsx`, `src/thread/Thread.css` | the conversation |
| `src/composer/Composer.tsx`, `src/composer/useMissionChat.ts`, `src/composer/Composer.css` | description box, Preview/Send, parse calls |
| `src/run/DepthPicker.tsx`, `src/run/DesignButton.tsx`, `src/run/designRules.ts`, `src/run/useStartRun.ts` | depth choice, Design aircraft, `POST /api/runs` |
| `src/app/App.tsx`, `src/app/useBootstrap.ts`, `src/app/Shell.tsx`, `src/app/TopBar.tsx`, `src/app/DesigningPlaceholder.tsx`, `src/app/Shell.css` | bootstrap, layout, wiring |
| `src/rail/LeftRail.tsx`, `src/rail/useRunHistory.ts`, `src/rail/LeftRail.css` | brand, New design, history, toolchain status |
| `src/theme/theme.ts`, `src/theme/ThemeToggle.tsx` | theme choice and application |
| `src/test/setup.ts`, `src/test/fakeFetch.ts`, `src/test/fixtures/` (`schema.json`, `references.json`, `index.ts`) | test setup, fetch fake, fixtures |

Tests sit next to their modules as `*.test.ts(x)`.

---

### Task 1: `/api/schema` gains the sheet layout and the mission-name cap

**Files:**
- Modify: `src/api/schema_payload.py`
- Test: `tests/test_api_schema.py`

**Interfaces:**
- Produces:
  - `FALLBACK_SECTION: Final[str] = "More"`
  - `SHEET_PLACEMENT: Final[tuple[tuple[str, tuple[str, ...]], ...]]`, in order:
    - `("Name", ("mission_name",))`
    - `("Payload", ("payload_model", *<NUMBER_FIELDS["Payload"] keys>))`
    - `("Mission", <NUMBER_FIELDS["Mission"] keys>)`
    - `("Envelope", <NUMBER_FIELDS["Envelope"] keys>)`
    - `("Configuration", ("airframe_topology", "airframe_layout", "launch_method", "propulsion_type", "group_constraint", "runway_available", "wing_material", *<NUMBER_FIELDS["Hand launch"] keys>))`
    - `("Avionics", ("flight_controller", "companion_computer", "airspeed_sensor_fitted"))`

    The number keys are read from `presenters.NUMBER_FIELDS`, never retyped.
  - `sheet_layout(field_keys: Sequence[str]) -> list[dict[str, Any]]`: `[{"title": str, "keys": [str, ...]}]`. Each placed section keeps only the keys present in `field_keys`, in placement order, and a section left empty is dropped. Keys in `field_keys` that no section places are appended, in `field_keys` order, as one `{"title": FALLBACK_SECTION, "keys": [...]}`, present only when there are any.
  - `build_schema()` adds `"layout": sheet_layout(list(defaults))` (`defaults` is `presenters.form_defaults(first)`, already computed there), and `"limits"` becomes `{"description_max_chars": PARSE_MAX_CHARS, "mission_name_max_chars": MISSION_NAME_MAX_CHARS}` (from `src.schemas.requirements`, 200).

- [ ] **Step 1: Write the failing tests** (append to `tests/test_api_schema.py`)

```python
def test_layout_places_every_sheet_field_exactly_once(client):
    body = client.get("/api/schema").json()
    placed = [key for section in body["layout"] for key in section["keys"]]
    assert sorted(placed) == sorted(body["defaults"]) and len(placed) == len(set(placed))
    assert [s["title"] for s in body["layout"]] == ["Name", "Payload", "Mission", "Envelope", "Configuration",
                                                   "Avionics"]
    assert body["layout"][1]["keys"][0] == "payload_model"


def test_an_unplaced_field_lands_in_the_fallback_section():
    layout = schema_payload.sheet_layout(["mission_name", "payload_sensor_type", "endurance_hours"])
    assert layout == [{"title": "Name", "keys": ["mission_name"]}, {"title": "Mission", "keys": ["endurance_hours"]},
                      {"title": "More", "keys": ["payload_sensor_type"]}]


def test_limits_carry_the_mission_name_cap(client):
    assert client.get("/api/schema").json()["limits"] == {"description_max_chars": 2000,
                                                          "mission_name_max_chars": 200}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_api_schema.py`
Expected: 3 failed (`KeyError: 'layout'`, `AttributeError: ... has no attribute 'sheet_layout'`, a limits mismatch).

- [ ] **Step 3: Implement** `FALLBACK_SECTION`, `SHEET_PLACEMENT`, `sheet_layout` and the two `build_schema` keys in `src/api/schema_payload.py`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_api_schema.py tests/test_streamlit_free.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/api/schema_payload.py tests/test_api_schema.py
git commit -m "feat: sheet layout and mission-name cap in /api/schema" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

When `feat/payload-placement` (PR #2) merges, `payload_sensor_type` lands in "More" until a line places it in "Payload". The first test's title list then needs that decision; that is the merge's job, not this task's.

---

### Task 2: `/api/parse` says which fields each note is about

**Files:**
- Create: `src/agent/parse_note_fields.py`
- Modify: `src/api/routes_parse.py` (`_response`)
- Test: `tests/test_parse_note_fields.py` (new), `tests/test_api_parse.py`, `tests/test_streamlit_free.py` (append `"src.agent.parse_note_fields"` to `STREAMLIT_FREE`)

**Interfaces:**
- Produces:
  - `NOTE_FIELD_PATTERNS: Final[tuple[tuple[re.Pattern[str], tuple[str, ...]], ...]]`. The first match wins, in this order (each pattern matches the start of a note written in `src/agent/parsing.py`):

    | Pattern | Fields |
    |---|---|
    | `^Mission radius ` | `("combat_radius_km",)` |
    | `^Payload power not stated` | `("payload_power_w",)` |
    | `^Payload sensor '` | `("payload_model",)` |
    | `^Payload '` | `("payload_model",)` |
    | `^Payload .+: unstated ` | `("payload_model", "payload_mass_kg", "payload_power_w")` |
    | `^Cruise speed not stated` | `("cruise_speed_ms",)` |
    | `^Both a (hand\|runway) launch and VTOL` | `("launch_method",)` |
    | `^VTOL not required and runway` | `("airframe_topology", "runway_available")` |
    | `^Runway availability not stated` | `("runway_available",)` |
    | `^Flight controller not stated` | `("flight_controller",)` |
    | `^Companion computer not stated` | `("companion_computer",)` |

  - `note_fields(note: str) -> tuple[str, ...]`: the fields of the first matching pattern, or `()` for a note about the whole description ("Read from the request: …", "Ambiguity noted by the parser: …", or anything unmatched).
  - `/api/parse` responses gain `"note_fields": [list(note_fields(n)) for n in result.notes]` (same length and order as `notes`; `[]` on a clarification).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_parse_note_fields.py
from src.agent import parsing
from src.agent.parse_note_fields import note_fields
from tests.agent_fakes import SRS_DRAFT


def test_each_engine_note_maps_to_its_fields():
    assert note_fields("Mission radius not stated: assumed 25 km.") == ("combat_radius_km",)
    assert note_fields("Payload SIYI ZT6: unstated mass and power taken from its datasheet (0.197 kg, 6.5 W).") == (
        "payload_model", "payload_mass_kg", "payload_power_w")
    assert note_fields("Payload sensor 'sar' ignored: SIYI ZT6 is an EO/IR payload.") == ("payload_model",)
    assert note_fields("VTOL not required and runway availability not stated: assumed a runway (fixed-wing).") == (
        "airframe_topology", "runway_available")


def test_general_notes_have_no_fields():
    assert note_fields("Read from the request: payload mass, endurance.") == ()
    assert note_fields("Ambiguity noted by the parser: 'long' range") == ()


def test_the_srs_parse_notes_map_in_order(catalog):
    outcome = parsing.to_requirements(SRS_DRAFT, catalog)
    assert [note_fields(n) for n in outcome.assumptions] == [
        (), ("payload_power_w",), ("cruise_speed_ms",), ("flight_controller",), ("companion_computer",)]
```

```python
# tests/test_api_parse.py (append)
def test_parse_returns_the_fields_each_note_is_about(llm_client):
    body = llm_client.post("/api/parse", json={"text": SRS_PROMPT}).json()
    assert len(body["note_fields"]) == len(body["notes"])
    assert body["note_fields"][0] == [] and ["cruise_speed_ms"] in body["note_fields"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_parse_note_fields.py tests/test_api_parse.py`
Expected: FAIL: `ModuleNotFoundError: No module named 'src.agent.parse_note_fields'`, then `KeyError: 'note_fields'`.

- [ ] **Step 3: Implement** `NOTE_FIELD_PATTERNS` and `note_fields` in `src/agent/parse_note_fields.py`, and the `note_fields` key in `routes_parse._response`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_parse_note_fields.py tests/test_api_parse.py tests/test_parse_preview.py tests/test_streamlit_free.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/agent/parse_note_fields.py src/api/routes_parse.py tests/test_parse_note_fields.py tests/test_api_parse.py tests/test_streamlit_free.py
git commit -m "feat: /api/parse names the fields each assumed-note is about" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 3: `web/` scaffold: pins, Vite proxy, tokens, themes' CSS, guard tests

**Files:**
- Create: `web/package.json`, `web/package-lock.json` (by `npm install`), `web/.npmrc`, `web/tsconfig.json`, `web/vite.config.ts`, `web/index.html`, `web/src/main.tsx`, `web/src/app/App.tsx` (placeholder, replaced in Task 13), `web/src/vite-env.d.ts`, `web/src/styles/tokens.css`, `web/src/styles/base.css`, `web/src/test/setup.ts`
- Modify: `.gitignore`, `.dockerignore` (add `web/node_modules/`, `web/dist/`, `web/coverage/`)
- Test: `web/src/test/viteConfig.test.ts`, `web/src/styles/tokens.test.ts`, `web/src/test/sourceGuards.test.ts`

**Interfaces:**
- Produces:
  - `web/package.json`: `"private": true`, `"type": "module"`, `"engines": {"node": ">=22.12"}`. Scripts: `dev: "vite"`, `build: "tsc --noEmit && vite build"`, `typecheck: "tsc --noEmit"`, `test: "vitest run"`, `coverage: "vitest run --coverage"`. Dependencies: `react`, `react-dom`, the three fonts. devDependencies: everything else in the Global Constraints pin list, exact versions only.
  - `web/.npmrc`: `save-exact=true`.
  - `web/tsconfig.json`: `strict`, `noUncheckedIndexedAccess`, `noUnusedLocals`, `noUnusedParameters`, `jsx: "react-jsx"`, `module: "ESNext"`, `moduleResolution: "bundler"`, `target: "ES2022"`, `lib: ["ES2022", "DOM", "DOM.Iterable"]`, `resolveJsonModule`, `types: ["node", "vite/client"]`, `include: ["src", "vite.config.ts"]`, `noEmit`.
  - `web/vite.config.ts` (via `defineConfig` from `vitest/config`):
    - `export const API_TARGET_DEFAULT = "http://127.0.0.1:8090"`
    - `server: {host: "127.0.0.1", port: 5173, strictPort: true, proxy: {"/api": {target: process.env.ISR_FORGE_API ?? API_TARGET_DEFAULT, changeOrigin: false}}}`
    - `test: {environment: "jsdom", setupFiles: ["src/test/setup.ts"], include: ["src/**/*.test.{ts,tsx}"], coverage: {provider: "v8", include: ["src/**/*.{ts,tsx}"], exclude: ["src/test/**", "src/main.tsx"], thresholds: {lines: 80, functions: 80, branches: 80, statements: 80}}}`
  - `src/test/setup.ts`: imports `@testing-library/jest-dom/vitest`; `afterEach(cleanup)` (no Vitest globals).
  - `tokens.css`:
    - `:root, :root[data-theme="dark"]` holds the dark colours, taken from concept 4: `--bg #0d1117`, `--side #0a0d12`, `--card #141a22`, `--card2 #1a212b`, `--line #232c38`, `--line2 #2e3846`, `--text #e8ecf1`, `--muted #9aa5b3`, `--dim #64707f`, `--accent #f97316`, `--accent-text #1a0b02`, `--blue #60a5fa`, `--green #4ade80`, `--red #f87171`, `--amber #fbbf24`, `--focus #60a5fa`, `--origin-chat var(--accent)`, `--origin-user var(--blue)`, `--origin-reference var(--dim)`, and `color-scheme: dark`.
    - `:root[data-theme="light"]` holds the same names with light values, from concept 2's palette: `--bg #f6f7f9`, `--side #eceef2`, `--card #ffffff`, `--card2 #f6f7f9`, `--line #e4e7ec`, `--line2 #d7dce3`, `--text #0f172a`, `--muted #5b6676`, `--dim #98a2b3`, `--accent #f97316`, `--accent-text #1a0b02`, `--blue #2563eb`, `--green #16a34a`, `--red #dc2626`, `--amber #b45309`, `--focus #2563eb`, the same three origin aliases, and `color-scheme: light`.
    - A separate `:root` block holds `--font-display: "Space Grotesk Variable", sans-serif`, `--font-body: "Inter Variable", sans-serif` and `--font-mono: "JetBrains Mono Variable", monospace`.
    - `--dim` is for decoration and large text only; body text uses `--muted` or `--text`.
  - `base.css`: `body` background and `font: 14px/1.5 var(--font-body)`; `.mono` (tabular numerals); `:focus-visible {outline: 2px solid var(--focus); outline-offset: 2px}`; `.visually-hidden`; and button, input and select inheriting the font.
  - `main.tsx` imports the three fonts, `tokens.css` and `base.css`, and renders `<App/>` into `#root` under `React.StrictMode`.

- [ ] **Step 1: Create `package.json` and `.npmrc`, then install**

Run (from `web/`): `npm install`
Expected: `added N packages`; `npm ls --depth=0` lists each pin at exactly the version above, and there is no `^` or `~` in `package.json`.

- [ ] **Step 2: Write the failing tests**

```ts
// src/test/viteConfig.test.ts
import { expect, test } from "vitest";
import config from "../../vite.config";

test("the /api proxy keeps the browser's Host so Origin equals Host at the API", () => {
  expect(config.server?.proxy?.["/api"]).toMatchObject({ target: "http://127.0.0.1:8090", changeOrigin: false });
  expect(config.server).toMatchObject({ host: "127.0.0.1", port: 5173, strictPort: true });
});
```

```ts
// src/styles/tokens.test.ts
import { expect, test } from "vitest";
import tokens from "./tokens.css?raw";
import base from "./base.css?raw";

const REQUIRED = ["--bg", "--side", "--card", "--card2", "--line", "--line2", "--text", "--muted", "--dim", "--accent",
  "--accent-text", "--blue", "--green", "--red", "--amber", "--focus", "--origin-chat", "--origin-user",
  "--origin-reference"];
const namesIn = (selector: string): string[] => {
  const start = tokens.indexOf(selector);
  const block = tokens.slice(tokens.indexOf("{", start) + 1, tokens.indexOf("}", start));
  return [...block.matchAll(/(--[a-z0-9-]+)\s*:/g)].map((m) => m[1]!).sort();
};

test("light and dark define the same colour tokens, all of the required ones", () => {
  const dark = namesIn(':root[data-theme="dark"]');
  expect(namesIn(':root[data-theme="light"]')).toEqual(dark);
  expect(dark).toEqual(expect.arrayContaining(REQUIRED));
});

test("focus is visible in every theme", () => {
  expect(base).toMatch(/:focus-visible\s*{[^}]*outline:\s*2px solid var\(--focus\)/);
});
```

```ts
// src/test/sourceGuards.test.ts
import { expect, test } from "vitest";

const sources = import.meta.glob("../**/*.{ts,tsx,css}", { query: "?raw", import: "default", eager: true }) as
  Record<string, string>;
const MAX_LINES = 800;

test("no file renders HTML from strings", () => {
  for (const [path, text] of Object.entries(sources)) {
    if (path.endsWith("sourceGuards.test.ts")) continue;
    expect(text, path).not.toMatch(/dangerouslySetInnerHTML|\.innerHTML\s*=|insertAdjacentHTML|outerHTML\s*=/);
  }
});

test("every source file stays under 800 lines", () => {
  for (const [path, text] of Object.entries(sources)) expect(text.split("\n").length, path).toBeLessThan(MAX_LINES);
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `npx vitest run src/test/viteConfig.test.ts src/styles/tokens.test.ts src/test/sourceGuards.test.ts`
Expected: FAIL: `Failed to resolve import "../../vite.config"` and `"./tokens.css?raw"`.

- [ ] **Step 4: Implement** `tsconfig.json`, `vite.config.ts`, `index.html` (`<html lang="en">`, `<div id="root">`, title "ISR-Forge"), `vite-env.d.ts`, `tokens.css`, `base.css`, `setup.ts`, `main.tsx`, a placeholder `app/App.tsx` (`<main>ISR-Forge</main>`), and the ignore lines.

- [ ] **Step 5: Run the tests, the type check and the build**

Run: `npx vitest run && npx tsc --noEmit && npm run build`
Expected: `Test Files  3 passed (3)`; `tsc` prints nothing; `vite build` ends with `✓ built in …`, writing `dist/index.html`.

- [ ] **Step 6: Smoke the proxy against the real API** (two terminals, worktree root and `web/`)

Run: `/Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m src.api.server` and `npm run dev`, then
`curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:5173/api/parse -H 'Origin: http://127.0.0.1:5173' -H 'Content-Type: application/json' -d '{"text":"a mapping drone"}'`
Expected: `409` on a host without an LLM key, or `200`/`502` with one. Never `403`, which would mean the Origin and Host do not match. Stop both servers.

- [ ] **Step 7: Commit**

```bash
git add web/package.json web/package-lock.json web/.npmrc web/tsconfig.json web/vite.config.ts web/index.html web/src .gitignore .dockerignore
git commit -m "feat: web/ scaffold with pinned toolchain, /api proxy, design tokens and guard tests" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 4: API types, runtime guards, client and fixtures

**Files:**
- Create: `web/src/api/types.ts`, `web/src/api/guards.ts`, `web/src/api/client.ts`, `web/src/test/fakeFetch.ts`, `web/src/test/fixtures/index.ts`, `web/src/test/fixtures/schema.json` and `references.json` (generated), `scripts/dump_web_fixtures.py`
- Test: `web/src/api/client.test.ts`, `web/src/api/guards.test.ts`, `tests/test_web_fixtures.py`

**Interfaces:**
- Produces (`types.ts`, mirroring the Phase 1 JSON exactly):
  - `type Origin = "chat" | "user" | "reference" | "default"`; `type FieldValue = string | number | boolean | null`; `type RunDepth = "quick" | "full_no_flight" | "full"`
  - `NumberFieldSpec {key; label; min: number; max: number; step: number; format: string}`; `SchemaSection {title; fields: NumberFieldSpec[]}`; `LayoutSection {title; keys: string[]}`; `ChoiceOption {value: string | number; label: string}`; `PayloadSpec {value; label; mass_kg: number | null; power_w: number | null}`
  - `AssumptionFieldSpec {key; label; default: number}`; `AssumptionGroup {title; help: string; fields: AssumptionFieldSpec[]}`; `JsonSchemaNumber {minimum?; maximum?; exclusiveMinimum?; exclusiveMaximum?; description?}`
  - `Schema {sections; layout: LayoutSection[]; choices: Record<string, ChoiceOption[]>; payloads: PayloadSpec[]; labels: Record<string, string>; defaults: Record<string, FieldValue>; assumptions: {groups: AssumptionGroup[]; json_schema: {properties: Record<string, JsonSchemaNumber>}}; fabrication: {defaults: Record<string, unknown>}; limits: {description_max_chars: number; mission_name_max_chars: number | null}}`
  - `DepthOption {id: RunDepth; label; available: boolean; hint: string | null}`; `Meta {llm: {available; label: string | null; problem: string | null}; toolchain: {aero_cad: boolean; sitl: boolean}; depths: DepthOption[]}`
  - `Reference {id; name; requirements: Record<string, FieldValue>; image_url: string | null}`
  - `ParseChip {field; label; text}`; `ParseResponse {status: "ok" | "clarification"; fields: Record<string, FieldValue>; chips: ParseChip[]; notes: string[]; note_fields: string[][]; clarification: string | null}`
  - `RunRequestBody {requirements: Record<string, FieldValue>; depth: RunDepth; parse_notes: string[]; source: "form" | "description"; design_assumptions?: Record<string, number>}`; `RunStartResponse {job_id: string | null; clarification: string | null}`
  - `RunListItem {run_id; mission_name; created_utc: string | null; status: string; status_label: string; depth: RunDepth | null; iterations: number | null; parent_run_id: string | null; change_label: string | null}`; `RunPage {items: RunListItem[]; page; page_size; total; has_more: boolean}`
  - `ErrorBody {error: string; message: string; field_errors: string[]}`
- Produces (`client.ts`):
  - `class ApiRequestError extends Error {readonly status: number; readonly code: string; readonly fieldErrors: readonly string[]}`
  - `NETWORK_ERROR_MESSAGE = "Can't reach the ISR-Forge server. Start it with: python -m src.api.server"`; `BAD_RESPONSE_MESSAGE = "The server sent something this page can't read."`
  - `getJson<T>(path: string, guard: (raw: unknown) => T, signal?: AbortSignal): Promise<T>`; `postJson<T>(path: string, body: unknown, guard: (raw: unknown) => T, signal?: AbortSignal): Promise<T>`.
    - Requests go out with `credentials: "same-origin"`, `Accept: application/json`, and for POST `Content-Type: application/json`.
    - Success is any 2xx. A non-2xx answer with a valid envelope becomes `ApiRequestError(status, error, message, field_errors)`. Any other non-2xx becomes `ApiRequestError(status, "http", "The server answered <status>.")`.
    - A rejected fetch becomes code `"network"` with `NETWORK_ERROR_MESSAGE`, except an `AbortError`, which is rethrown as is.
- Produces (`guards.ts`): `asMeta`, `asSchema`, `asReferences`, `asParseResponse`, `asRunStart`, `asRunPage`, each `(raw: unknown) => T`, throwing `ApiRequestError(0, "bad_response", BAD_RESPONSE_MESSAGE)` when a required key is missing or has the wrong JSON type. `asParseResponse` fills `note_fields` with one `[]` per note when an older server omits it; `asSchema` fills `limits.mission_name_max_chars` with `null` when absent.
- Produces (tests): `fakeFetch(routes: Record<string, FakeRoute | ((body: unknown) => FakeRoute)>): {calls: {method: string; path: string; body: unknown; init: RequestInit}[]}`, keyed `"GET /api/meta"`, where `FakeRoute = {status: number; json?: unknown; text?: string}`. It stubs `fetch` with `vi.stubGlobal`, and an unrouted request rejects with `TypeError("unrouted")`. Fixtures (`fixtures/index.ts`):
  - `SCHEMA: Schema = asSchema(schemaJson)` and `REFERENCES: Reference[] = asReferences(referencesJson)`.
  - `META_HOST`: no LLM (problem text "No LLM key is set."); toolchain false and false; depths are quick (available, label "Quick check (seconds)"), full_no_flight (not available, "Full design (minutes)", hint "Needs the Docker image: docker compose up ui") and full (not available, "Full design with simulated flight (minutes)", same hint).
  - `META_DOCKER`: LLM available with label "OpenRouter · test-model"; all depths available.
  - `RUN_PAGE`: three items with statuses `"converged"`, `"error"` and `"mystery"`; `status_label` values "Works", "Error" and "Mystery".
  - `withExtraChoiceField(schema: Schema, placeIn?: string): Schema` adds `payload_sensor_type` (choices `[{value: "unstated", label: "Not stated"}, {value: "eo", label: "EO camera"}]`, label "Sensor type (Custom payload)", default "unstated"), placed in that layout section after its first key when `placeIn` is given.
  - `parseResponse(overrides: Partial<ParseResponse>): ParseResponse`.
- Produces (Python): `scripts/dump_web_fixtures.py` with `WEB_FIXTURES_DIR = <repo>/web/src/test/fixtures` and `FIXTURES: dict[str, Callable[[], Any]] = {"schema.json": build_schema, "references.json": build_references}`; `main() -> None` writes each as `json.dumps(value, indent=2, ensure_ascii=False) + "\n"`. Run it as `python -m scripts.dump_web_fixtures` from the worktree root.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_web_fixtures.py
import json

from scripts.dump_web_fixtures import FIXTURES, WEB_FIXTURES_DIR


def test_web_fixtures_match_the_api():
    for name, build in FIXTURES.items():
        on_disk = json.loads((WEB_FIXTURES_DIR / name).read_text(encoding="utf-8"))
        assert on_disk == json.loads(json.dumps(build())), f"{name} is stale: run python -m scripts.dump_web_fixtures"
```

```ts
// src/api/client.test.ts (assertions; each test calls fakeFetch first)
test("returns the guarded body on 200 and 202", ...)        // postJson("/api/runs", …, asRunStart) → {job_id: "j1", clarification: null}
test("turns the error envelope into ApiRequestError with field errors", async () => {
  fakeFetch({ "POST /api/runs": { status: 422, json: { error: "invalid", message: "The mission sheet has invalid values.",
    field_errors: ["Endurance (h): Input should be greater than or equal to 0.2"] } } });
  await expect(postJson("/api/runs", {}, asRunStart)).rejects.toMatchObject({ status: 422, code: "invalid",
    message: "The mission sheet has invalid values.",
    fieldErrors: ["Endurance (h): Input should be greater than or equal to 0.2"] });
});
test("a non-JSON error body becomes a generic message", ...) // 500 text "<h1>oops</h1>" → {status: 500, code: "http", message: "The server answered 500."}
test("a network failure says how to start the server", ...)  // unrouted → {status: 0, code: "network", message: NETWORK_ERROR_MESSAGE}
test("posts JSON with same-origin credentials", ...)         // calls[0].init: method "POST", credentials "same-origin", Content-Type header, body JSON.stringify(payload)
test("an unreadable success body is a bad_response error", ...) // 200 {"nope": 1} with asMeta → code "bad_response"
```

```ts
// src/api/guards.test.ts
test("asSchema accepts the real schema fixture", () => {
  expect(SCHEMA.layout[0]).toEqual({ title: "Name", keys: ["mission_name"] });
  expect(SCHEMA.limits.mission_name_max_chars).toBe(200);
});
test("asParseResponse gives each note no fields when an older server omits note_fields", () => {
  const { note_fields, ...old } = parseResponse({ notes: ["a", "b"] });
  expect(asParseResponse(old).note_fields).toEqual([[], []]);
});
test("asSchema rejects a body without sections", () => {
  expect(() => asSchema({ ...SCHEMA, sections: undefined })).toThrow(BAD_RESPONSE_MESSAGE);
});
test("asRunPage accepts the error status and an unknown one", () => {
  expect(asRunPage(RUN_PAGE).items.map((i) => i.status)).toEqual(["converged", "error", "mystery"]);
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_web_fixtures.py`, then `npx vitest run src/api`
Expected: `ModuleNotFoundError: No module named 'scripts.dump_web_fixtures'`; `Failed to resolve import "./client"`.

- [ ] **Step 3: Implement** `dump_web_fixtures.py` and run it (`python -m scripts.dump_web_fixtures`, which writes the two JSON files). Then implement `types.ts`, `guards.ts`, `client.ts`, `fakeFetch.ts` and `fixtures/index.ts`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_web_fixtures.py` and `npx vitest run src/api && npx tsc --noEmit`
Expected: `1 passed`; `Test Files  2 passed (2)`; no `tsc` output.

- [ ] **Step 5: Commit**

```bash
git add scripts/dump_web_fixtures.py tests/test_web_fixtures.py web/src/api web/src/test
git commit -m "feat: typed API client with runtime guards and API-generated fixtures" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 5: Formatting, the sheet model and validation (pure)

**Files:**
- Create: `web/src/format/number.ts`, `web/src/sheet/sheetModel.ts`, `web/src/sheet/validate.ts`
- Test: `web/src/format/number.test.ts`, `web/src/sheet/sheetModel.test.ts`, `web/src/sheet/validate.test.ts`

**Interfaces:**
- Consumes: `Schema`, `FieldValue`, `ChoiceOption` (Task 4).
- Produces:
  - `formatNumber(value: number, format: string | null): string`: `%.Nf` → `toFixed(N)`; anything else, or `null` → `String(value)`.
  - `boundText(value: number): string`: `String(value)`, the shortest form ("0.01", "200").
  - `parseNumberText(text: string): number | null`: the trimmed text through `Number()`; `null` for empty text, NaN or a non-finite result.
  - `formatFieldValue(field: SheetField | undefined, value: FieldValue): string`. A choice shows its option label, or `String(value)` when the value is not an option. A boolean shows "yes" or "no". A number goes through `formatNumber(value, field.format)`. `null` shows "—". Text shows as is.
  - `type SheetField = {kind: "number"; key; label; min: number | null; max: number | null; format: string | null} | {kind: "choice"; key; label; options: ChoiceOption[]} | {kind: "boolean"; key; label} | {kind: "text"; key; label; maxLength: number | null}`
  - `SheetSectionModel {title: string; fields: SheetField[]}`; `SheetModel {sections: SheetSectionModel[]; byKey: ReadonlyMap<string, SheetField>}`; `FALLBACK_SECTION = "More"`.
  - `buildSheetModel(schema: Schema): SheetModel`.
    - Field keys are the union of `layout` keys, `choices` keys, number-section keys and `defaults` keys. A key with no label (`schema.labels[key] ?? key`) and no default is dropped.
    - The kind comes from the first rule that applies: the key is in `choices` → choice; it is in a number section → number with those bounds and that format; its default is a boolean → boolean; a string → text, with `maxLength = limits.mission_name_max_chars` for `mission_name` and `null` otherwise; a number → number with null bounds. Anything else is not rendered (its default still travels in the run's values).
    - Sections follow `layout`. Kept keys that no section places go into a "More" section at the end, appended to one the server already sent if there is one, in `labels` order and then the order they were found.
  - `fieldError(field: SheetField, value: FieldValue): string | null`, with exact messages:
    - a number that is null or not finite → "Enter a number."
    - a number below min or above max → `Enter a value from ${boundText(min)} to ${boundText(max)}.`
    - a choice whose value is not an option → "Pick one of the options."
    - a boolean that is not a boolean → "Pick yes or no."
    - text that is not a string or is blank once trimmed → "This can't be empty."
    - text longer than `maxLength` → `Keep it to ${maxLength} characters or fewer.`
  - `sheetErrors(model: SheetModel, values: Record<string, FieldValue>): ReadonlyMap<string, string>`.

- [ ] **Step 1: Write the failing tests**

```ts
// src/format/number.test.ts
test("formats with the schema's printf format", () => {
  expect(formatNumber(1, "%.4f")).toBe("1.0000");
  expect(formatNumber(8.333333, "%.2f")).toBe("8.33");
  expect(formatNumber(15, "%.0f")).toBe("15");
  expect(formatNumber(0.5335, null)).toBe("0.5335");
});
test("parseNumberText refuses half-typed and junk text", () => {
  for (const junk of ["", "  ", "-", "12abc", "Infinity", "NaN"]) expect(parseNumberText(junk)).toBeNull();
  expect(parseNumberText(" 3.5 ")).toBe(3.5);
});
test("formatFieldValue uses option labels, yes/no and a dash for empty", () => {
  const model = buildSheetModel(SCHEMA);
  expect(formatFieldValue(model.byKey.get("group_constraint"), 2)).toBe("Group 2");
  expect(formatFieldValue(model.byKey.get("runway_available"), true)).toBe("yes");
  expect(formatFieldValue(model.byKey.get("endurance_hours"), null)).toBe("—");
  expect(formatFieldValue(model.byKey.get("airframe_layout"), "flying_wing")).toBe("flying_wing");
});
```

```ts
// src/sheet/sheetModel.test.ts
test("follows the schema's layout and gives each field its kind", () => {
  const model = buildSheetModel(SCHEMA);
  expect(model.sections.map((s) => s.title)).toEqual(["Name", "Payload", "Mission", "Envelope", "Configuration", "Avionics"]);
  expect(model.byKey.get("mission_name")).toMatchObject({ kind: "text", maxLength: 200 });
  expect(model.byKey.get("payload_mass_kg")).toMatchObject({ kind: "number", min: 0.01, max: 200, format: "%.4f" });
  expect(model.byKey.get("group_constraint")).toMatchObject({ kind: "choice" });
  expect((model.byKey.get("group_constraint") as { options: unknown[] }).options[1]).toEqual({ value: 1, label: "Group 1" });
  expect(model.byKey.get("runway_available")).toMatchObject({ kind: "boolean" });
});
test("an extra choice field the layout does not place appears in More with its options", () => {
  const more = buildSheetModel(withExtraChoiceField(SCHEMA)).sections.at(-1)!;
  expect(more.title).toBe("More");
  expect(more.fields).toEqual([{ kind: "choice", key: "payload_sensor_type", label: "Sensor type (Custom payload)",
    options: [{ value: "unstated", label: "Not stated" }, { value: "eo", label: "EO camera" }] }]);
});
test("an extra choice field the layout places appears where the layout says", () => {
  const payload = buildSheetModel(withExtraChoiceField(SCHEMA, "Payload")).sections[1]!;
  expect(payload.fields.map((f) => f.key).slice(0, 2)).toEqual(["payload_model", "payload_sensor_type"]);
});
test("a layout key the schema does not describe is skipped", () => {
  const ghost = { ...SCHEMA, layout: [...SCHEMA.layout, { title: "Ghost", keys: ["ghost"] }] };
  expect(buildSheetModel(ghost).byKey.has("ghost")).toBe(false);
});
```

```ts
// src/sheet/validate.test.ts
test("the schema defaults are a valid sheet", () => {
  expect(sheetErrors(buildSheetModel(SCHEMA), SCHEMA.defaults).size).toBe(0);
});
test("each kind explains what is wrong", () => {
  const m = buildSheetModel(SCHEMA);
  expect(fieldError(m.byKey.get("endurance_hours")!, null)).toBe("Enter a number.");
  expect(fieldError(m.byKey.get("payload_mass_kg")!, 0.001)).toBe("Enter a value from 0.01 to 200.");
  expect(fieldError(m.byKey.get("airframe_layout")!, "flying_wing")).toBe("Pick one of the options.");
  expect(fieldError(m.byKey.get("mission_name")!, "   ")).toBe("This can't be empty.");
  expect(fieldError(m.byKey.get("mission_name")!, "x".repeat(201))).toBe("Keep it to 200 characters or fewer.");
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/format src/sheet`
Expected: FAIL: `Failed to resolve import "./number"` / `"./sheetModel"` / `"./validate"`.

- [ ] **Step 3: Implement** the three modules with the signatures above.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/format src/sheet && npx tsc --noEmit`
Expected: `Test Files  3 passed (3)`; no `tsc` output.

- [ ] **Step 5: Commit**

```bash
git add web/src/format web/src/sheet
git commit -m "feat: schema-driven sheet model, number formatting and field validation" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 6: The mission store: values, origins, thread, notes, Undo

**Files:**
- Create: `web/src/mission/missionState.ts`, `web/src/mission/selectors.ts`, `web/src/sheet/payloadFill.ts`
- Test: `web/src/mission/missionState.test.ts`, `web/src/mission/selectors.test.ts`, `web/src/sheet/payloadFill.test.ts`

**Interfaces:**
- Consumes: `Schema`, `Reference`, `ParseResponse`, `ParseChip`, `RunDepth`, `RunRequestBody`, `PayloadSpec` (Task 4).
- Produces (`missionState.ts`):
  - `EditChange {key: string; from: FieldValue; to: FieldValue; fromOrigin: Origin}`
  - `type ThreadEntry = {id: number; kind: "user"; text: string} | {id; kind: "understood"; chips: ParseChip[]; notes: string[]} | {id; kind: "agent"; text: string} | {id; kind: "edit"; changes: EditChange[]; undone: boolean} | {id; kind: "reference"; name: string} | {id; kind: "defaults"} | {id; kind: "error"; message: string; details: string[]}`
  - `ParseNote {text: string; fields: string[]; parseId: number}`
  - `MissionState {defaults: Record<string, FieldValue>; values: Record<string, FieldValue>; origins: Record<string, Origin>; chatParse: Record<string, number>; thread: ThreadEntry[]; parseNotes: ParseNote[]; assumptions: Record<string, number | null>; assumptionDefaults: Record<string, number>; nextId: number}`. `chatParse` records which parse gave a field its chat value; `nextId` numbers both thread entries and parses.
  - `type MissionAction =`
    - `{type: "newDesign"}`: back to the defaults, with the thread, notes and assumptions reset.
    - `{type: "applyDefaults"}`: values become the defaults with origin `default`, plus a `defaults` note.
    - `{type: "applyReference"; reference: Reference}`: each key in `reference.requirements` takes its value with origin `reference`, plus a `reference` note.
    - `{type: "userMessage"; text: string}`
    - `{type: "applyParse"; response: ParseResponse; knownKeys: ReadonlySet<string>}`: only keys in `knownKeys` are applied, with origin `chat` and `chatParse = this parse's id`. One `understood` entry is posted when there are chips or notes, then an `agent` entry with the clarification when there is one. The notes are appended to `parseNotes`, zipped with `note_fields`.
    - `{type: "edit"; changes: Record<string, FieldValue>}`: keys whose value is unchanged (`Object.is`) are dropped. If none are left, the state is returned unchanged. Otherwise the changed keys get origin `user` and one `edit` entry is posted.
    - `{type: "undo"; entryId: number}`: applied only when `canUndo`. It restores each change's `from` and `fromOrigin` and marks the entry `undone`.
    - `{type: "agentMessage"; text: string}`
    - `{type: "error"; message: string; details?: string[]}`
    - `{type: "setAssumption"; key: string; value: number | null}`
    - `{type: "resetAssumptions"}`
  - `initMission(schema: Schema): MissionState`; `missionReducer(state: MissionState, action: MissionAction): MissionState`. The reducer never mutates its input.
  - `canUndo(state: MissionState, entryId: number): boolean`: true for an `edit` entry that is not undone and whose every change's key still holds `to` with origin `user`.
- Produces (`selectors.ts`):
  - `PARSE_NOTES_MAX = 20`, which mirrors the API's `PARSE_NOTES_MAX`.
  - `notesToSend(state: MissionState): string[]`. A note with fields goes when every one of them has origin `chat` and `chatParse[f] === note.parseId`. A note without fields goes when some key has origin `chat` with `chatParse === note.parseId`. The result is de-duplicated, keeps its order, and is cut to the first 20.
  - `runSource(state): "description" | "form"`: `"description"` when any origin is `chat`.
  - `fieldsSetCount(state): number`: the number of keys whose origin is not `default`.
  - `changedAssumptions(state): Record<string, number> | null`: `null` when every value equals its default. Otherwise the full object with every assumption key (call it only when the values are valid).
  - `buildRunRequest(state, depth: RunDepth): RunRequestBody`: `{requirements: state.values, depth, parse_notes: notesToSend(state), source: runSource(state)}`, plus `design_assumptions` only when `changedAssumptions` is not null.
- Produces (`payloadFill.ts`): `PAYLOAD_MODEL_KEY = "payload_model"`, `PAYLOAD_MASS_KEY = "payload_mass_kg"`, `PAYLOAD_POWER_KEY = "payload_power_w"`; `editsFor(key: string, value: FieldValue, payloads: PayloadSpec[], knownKeys: ReadonlySet<string>): Record<string, FieldValue>`. A catalogue model with non-null datasheet values brings `payload_mass_kg` and `payload_power_w` too (only the keys in `knownKeys`). Every other case is `{[key]: value}`.

- [ ] **Step 1: Write the failing tests** (`const keys = new Set(buildSheetModel(SCHEMA).byKey.keys())`; `run(...actions)` folds `missionReducer` from `initMission(SCHEMA)`)

```ts
// src/mission/missionState.test.ts
test("starts from the schema defaults with every origin default", () => {
  const s = initMission(SCHEMA);
  expect(s.values).toEqual(SCHEMA.defaults);
  expect(new Set(Object.values(s.origins))).toEqual(new Set(["default"]));
  expect(Object.keys(s.assumptions)).toHaveLength(16);
});
test("a hand edit sets origin user and posts a note with the old value", () => {
  const s = run({ type: "edit", changes: { endurance_hours: 3 } });
  expect(s.values.endurance_hours).toBe(3);
  expect(s.origins.endurance_hours).toBe("user");
  expect(s.thread.at(-1)).toMatchObject({ kind: "edit", undone: false,
    changes: [{ key: "endurance_hours", from: 2, to: 3, fromOrigin: "default" }] });
});
test("an edit to the same value posts nothing", () => {
  const s0 = initMission(SCHEMA);
  expect(missionReducer(s0, { type: "edit", changes: { endurance_hours: 2 } })).toBe(s0);
});
test("Undo restores the value and origin and marks the note undone", ...);   // values.endurance_hours 2, origin "default", entry.undone true
test("Undo is refused once the field changed again", ...);                   // edit 3, edit 4, undo(first) → canUndo false and the state is unchanged
test("picking a reference fills every field with origin reference", ...);    // values ⊇ REFERENCES[1].requirements; every origin of those keys "reference"; last entry {kind: "reference", name}
test("a parse fills only the stated, known fields with origin chat", ...);   // fields {endurance_hours: 6, ghost: 1} → endurance 6 chat, "ghost" absent, cruise_speed_ms unchanged "default"; an understood entry with the chips
test("a clarification posts the question and still fills the stated fields", ...); // status "clarification", fields {mission_name: "Recon"} → mission_name chat, last entry {kind: "agent", text: clarification}
test("New design clears the thread, the notes and the assumptions", ...);
```

```ts
// src/mission/selectors.test.ts
const parsed = (fields: Record<string, FieldValue>, notes: string[], note_fields: string[][]) =>
  ({ type: "applyParse", response: parseResponse({ fields, notes, note_fields }), knownKeys: keys }) as const;

test("drops a note whose field the parse did not fill", () => {
  const s = run(parsed({ endurance_hours: 6 }, ["Read from the request: endurance.", "Cruise speed not stated: assumed 18 m/s."],
    [[], ["cruise_speed_ms"]]));
  expect(notesToSend(s)).toEqual(["Read from the request: endurance."]);
});
test("drops a note once its field is edited by hand and restores it on Undo", ...);
  // parse {combat_radius_km: 40} with note "Mission radius taken as half …" [["combat_radius_km"]] → sent; edit radius 50 → not sent; undo → sent again
test("drops an earlier parse's note when a later parse restates its field", ...);
  // parse A {combat_radius_km: 40} with a radius note; parse B {combat_radius_km: 60} with no notes → []
test("sends general notes only while a field from their parse is still from chat", ...);
  // parse {endurance_hours: 6} with the general note → sent; applyReference → []
test("sends at most 20 notes", ...);  // 25 general notes → length 20
test("runSource and buildRunRequest describe the sheet as it stands", () => {
  const s = run(parsed({ endurance_hours: 6 }, [], []), { type: "setAssumption", key: "liion_max_c_rate", value: 4 });
  const body = buildRunRequest(s, "quick");
  expect(body).toMatchObject({ requirements: s.values, depth: "quick", source: "description", parse_notes: [] });
  expect(body.design_assumptions).toMatchObject({ liion_max_c_rate: 4, liion_specific_energy_wh_kg: 200 });
  expect(buildRunRequest(initMission(SCHEMA), "quick")).not.toHaveProperty("design_assumptions");
});
```

```ts
// src/sheet/payloadFill.test.ts
test("a catalogue payload brings its datasheet mass and power", () => {
  expect(editsFor("payload_model", "SIYI ZT6", SCHEMA.payloads, keys)).toEqual(
    { payload_model: "SIYI ZT6", payload_mass_kg: 0.197, payload_power_w: 6.5 });
});
test("Custom keeps the current numbers, and other fields pass through", () => {
  expect(editsFor("payload_model", "custom", SCHEMA.payloads, keys)).toEqual({ payload_model: "custom" });
  expect(editsFor("endurance_hours", 3, SCHEMA.payloads, keys)).toEqual({ endurance_hours: 3 });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/mission src/sheet/payloadFill.test.ts`
Expected: FAIL: `Failed to resolve import "./missionState"` (and `"./selectors"`, `"./payloadFill"`).

- [ ] **Step 3: Implement** `missionState.ts`, `selectors.ts` and `payloadFill.ts` with the signatures above, returning new objects on every change.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/mission src/sheet && npx tsc --noEmit`
Expected: `Test Files  6 passed (6)`; no `tsc` output.

- [ ] **Step 5: Commit**

```bash
git add web/src/mission web/src/sheet/payloadFill.ts web/src/sheet/payloadFill.test.ts
git commit -m "feat: mission store with origins, edit notes, Undo and the parse-notes rule" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 7: The mission sheet component

**Files:**
- Create: `web/src/sheet/MissionSheet.tsx`, `web/src/sheet/SheetField.tsx`, `web/src/sheet/NumberInput.tsx`, `web/src/sheet/MissionSheet.css`
- Test: `web/src/sheet/MissionSheet.test.tsx`

**Interfaces:**
- Consumes: `SheetModel`, `SheetField`, `fieldError` output (Task 5); `Origin`, `FieldValue` (Task 4); `formatNumber`, `parseNumberText`, `boundText` (Task 5).
- Produces:
  - `ORIGIN_WORDS: Record<Origin, string> = {chat: "from chat", user: "edited", reference: "reference", default: "default"}`.
  - `MissionSheet(props: {model: SheetModel; values: Record<string, FieldValue>; origins: Record<string, Origin>; errors: ReadonlyMap<string, string>; onEdit: (key: string, value: FieldValue) => void; collapsed: boolean; onToggleCollapsed: () => void; children?: ReactNode; footer?: ReactNode})`.
    - It renders an `<aside aria-label="Mission sheet">` containing:
      - the header: "Mission sheet", "`<n>` inputs · bounds shown", and a collapse button with `aria-expanded` and `aria-controls`;
      - a legend that names the three origins in words;
      - one `<section aria-labelledby>` per `model.sections` entry;
      - `children` (the assumptions, Task 8);
      - `footer` (depth and Design, Task 11).
    - When collapsed, only the header and the collapse button render.
  - `SheetField(props: {field: SheetField; value: FieldValue; origin: Origin; error: string | null; onCommit: (value: FieldValue) => void})`.
    - It renders a row with `data-origin={origin}` (the CSS colour bar), a `<label htmlFor>`, the origin in words, and for numbers the bounds as `${boundText(min)}–${boundText(max)}` (id `${key}-bounds`).
    - The error (id `${key}-error`) sits in a `<p>` beside the input. The input gets `aria-invalid` and an `aria-describedby` naming both ids.
    - The control depends on the kind:
      - Choice: a `<select>` whose option values are array indexes, and whose `onChange` commits `options[i].value` (the original type). When the current value is not an option, a first `disabled` option reading `${String(value)} (not in the list)` is selected.
      - Boolean: `<input type="checkbox" role="switch">`, committing on change.
      - Text: `<input type="text" maxLength>`, committing on blur or Enter when changed.
      - Number: `NumberInput`.
  - `NumberInput(props: {id: string; value: number | null; format: string | null; invalid: boolean; describedBy: string; onCommit: (value: number | null) => void})`.
    - It is `<input type="text" inputMode="decimal">` and keeps its draft text locally.
    - On blur or Enter, it commits `parseNumberText(draft)` when that differs from `value`; junk commits `null`.
    - Escape puts back `formatNumber(value, format)` and commits nothing.
    - The draft is re-seeded whenever `value` changes from outside.

- [ ] **Step 1: Write the failing tests** (`renderSheet(overrides?)` renders `MissionSheet` with `buildSheetModel(SCHEMA)`, `SCHEMA.defaults`, all origins `default`, no errors and `onEdit = vi.fn()`)

```tsx
test("every field has a label and shows its origin and bounds in words", () => {
  renderSheet();
  const row = screen.getByLabelText("Endurance (h)").closest("[data-origin]") as HTMLElement;
  expect(within(row).getByText("default")).toBeInTheDocument();
  expect(within(row).getByText("0.2–48")).toBeInTheDocument();
});
test("typing a number and leaving the field commits it once", async () => {
  const { onEdit, user } = renderSheet();
  await user.clear(screen.getByLabelText("Endurance (h)"));
  await user.type(screen.getByLabelText("Endurance (h)"), "3");
  await user.tab();
  expect(onEdit).toHaveBeenCalledExactlyOnceWith("endurance_hours", 3);
});
test("junk text commits null and shows the error", async () => {
  // type "12abc", Enter → onEdit("endurance_hours", null); rerender with errors {endurance_hours: "Enter a number."}
  // → getByText("Enter a number.") and the input has aria-invalid="true"
});
test("Escape restores the shown value without committing", ...);      // type "9", Escape → value "2.0", onEdit not called
test("keeps a numeric choice value as a number", async () => {
  const { onEdit, user } = renderSheet();
  await user.selectOptions(screen.getByLabelText("Size class (US DoD group)"), "Group 2");
  expect(onEdit).toHaveBeenCalledWith("group_constraint", 2);
});
test("flags a value that is not among the options", ...);
  // values.airframe_layout "flying_wing", errors {airframe_layout: "Pick one of the options."} → the select's displayed option "flying_wing (not in the list)" and the error text
test("an extra choice field from the schema renders as a select under More", () => {
  render(<MissionSheet {...props(withExtraChoiceField(SCHEMA))} />);
  const more = screen.getByRole("region", { name: "More" });
  expect(within(more).getByRole("combobox", { name: "Sensor type (Custom payload)" })).toBeInTheDocument();
});
test("hostile text renders literally", ...);
  // mission_name "<img src=x onerror=alert(1)>" → the input's value is that exact string and container.querySelector("img") is null
test("the collapse button reports and toggles its state", ...);       // aria-expanded "true"; click → onToggleCollapsed
test("origins show in words, not colour alone", ...);                 // origins.endurance_hours "chat" → "from chat" inside that row
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/sheet/MissionSheet.test.tsx`
Expected: FAIL: `Failed to resolve import "./MissionSheet"`.

- [ ] **Step 3: Implement** the three components and `MissionSheet.css`. The CSS follows concept 4's sheet: dense rows, mono right-aligned numbers, a 3 px left bar coloured by `data-origin` (chat `--origin-chat`, user `--origin-user`, the rest transparent), the error in `--red`, and only tokens (no literal colours).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/sheet && npx tsc --noEmit`
Expected: `Test Files  4 passed (4)`; no `tsc` output.

- [ ] **Step 5: Commit**

```bash
git add web/src/sheet
git commit -m "feat: mission sheet rendered from the schema with origins, bounds and errors" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 8: Design assumptions on the sheet

**Files:**
- Create: `web/src/sheet/assumptionModel.ts`, `web/src/sheet/AssumptionsSection.tsx`
- Test: `web/src/sheet/assumptionModel.test.ts`, `web/src/sheet/AssumptionsSection.test.tsx`

**Interfaces:**
- Consumes: `Schema` (Task 4); `NumberInput`, `boundText` (Tasks 5 and 7); the assumption actions (Task 6).
- Produces:
  - `AssumptionField {key; label; min: number | null; max: number | null; minExclusive: boolean; maxExclusive: boolean}` and `AssumptionGroupModel {title; help; fields: AssumptionField[]}`.
  - `buildAssumptionGroups(schema: Schema): AssumptionGroupModel[]`, with bounds from `json_schema.properties[key]`: `minimum`/`maximum`, or `exclusiveMinimum`/`exclusiveMaximum` with the matching flag set.
  - `assumptionError(field: AssumptionField, value: number | null): string | null`. A null value → "Enter a number." An inclusive pair of bounds missed → `Enter a value from ${min} to ${max}.` An exclusive bound missed → `Enter a value above ${min}.` or `Enter a value below ${max}.`
  - `assumptionErrors(groups, values): ReadonlyMap<string, string>`.
  - `AssumptionsSection(props: {groups: AssumptionGroupModel[]; values: Record<string, number | null>; defaults: Record<string, number>; errors: ReadonlyMap<string, string>; onChange: (key: string, value: number | null) => void; onReset: () => void})`.
    - It is a `<details>` whose `<summary>` reads `Design assumptions · 16 at default` or `Design assumptions · <n> changed`.
    - It holds one `<fieldset><legend>` per group, with the group's help as a `<p>`, one labelled `NumberInput` per field, and a "Reset to defaults" button.
    - Below it a line reads "Laser kit: default settings (editable in a later version)".

- [ ] **Step 1: Write the failing tests**

```ts
test("bounds come from the model's JSON schema", () => {
  const field = buildAssumptionGroups(SCHEMA)[0]!.fields[0]!;
  expect(field).toMatchObject({ key: "liion_specific_energy_wh_kg", min: 100, max: 500 });
  expect(assumptionError(field, 50)).toBe("Enter a value from 100 to 500.");
});
test("an exclusive bound says above, not from", ...);  // a field built with exclusiveMinimum 0 → value 0 → "Enter a value above 0."
```

```tsx
test("shows the 16 assumptions in their groups, all at default", ...);  // summary "Design assumptions · 16 at default"; 6 groups (getAllByRole("group"))
test("one change is counted and Reset to defaults calls onReset", ...); // values with liion_max_c_rate 4 → "Design assumptions · 1 changed"; click "Reset to defaults" → onReset
test("an edit commits the number through onChange", ...);               // open details, clear and type 4 in "Li-ion max discharge rate (C)", tab → onChange("liion_max_c_rate", 4)
test("says the laser-kit settings are the defaults", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/sheet/assumptionModel.test.ts src/sheet/AssumptionsSection.test.tsx`
Expected: FAIL: `Failed to resolve import "./assumptionModel"`.

- [ ] **Step 3: Implement** `assumptionModel.ts` and `AssumptionsSection.tsx`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/sheet && npx tsc --noEmit`
Expected: `Test Files  6 passed (6)`.

- [ ] **Step 5: Commit**

```bash
git add web/src/sheet
git commit -m "feat: design assumptions on the mission sheet with schema bounds" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 9: Reference gallery and the thread

**Files:**
- Create: `web/src/references/ReferenceGallery.tsx`, `web/src/references/ReferenceGallery.css`, `web/src/thread/Thread.tsx`, `web/src/thread/EditNote.tsx`, `web/src/thread/UnderstoodCard.tsx`, `web/src/thread/Thread.css`
- Test: `web/src/references/ReferenceGallery.test.tsx`, `web/src/thread/Thread.test.tsx`

**Interfaces:**
- Consumes: `Reference` (Task 4); `ThreadEntry` (Task 6); `SheetModel`, `formatFieldValue` (Task 5).
- Produces:
  - `ReferenceGallery(props: {references: Reference[]; onPick: (reference: Reference) => void; onStartBlank: () => void})`. It is a `<ul aria-label="Reference designs">`. Each card is a `<button>` whose accessible name is the reference's `name`, holding `<img src={image_url} alt="" loading="lazy">` or a placeholder `<div aria-hidden>` when `image_url` is null. One last card, "Start from defaults", calls `onStartBlank`. No numbers appear on the cards.
  - `Thread(props: {entries: ThreadEntry[]; model: SheetModel; canUndo: (entryId: number) => boolean; onUndo: (entryId: number) => void; welcome: ReactNode})`. It is a `<div role="log" aria-label="Conversation" aria-live="polite">`. The welcome comes first: the agent line "Three ways to start: describe the mission below, pick a reference design, or fill in the mission sheet on the right. They stay in sync, so mix them freely." followed by the `welcome` node (the gallery). Then each entry, by kind:
    - `user`: a right-aligned bubble.
    - `agent`: a paragraph.
    - `understood`: `UnderstoodCard`.
    - `edit`: `EditNote`.
    - `reference`: "Started from `<name>`. Every field now holds its values."
    - `defaults`: "Started from the defaults."
    - `error`: the message, then its `details` as a `<ul>`.
  - `UnderstoodCard(props: {chips: ParseChip[]; notes: string[]})`: a heading "Understood · filled in on the sheet", one cell per chip (label over text), then "Notes from reading the description" and the notes as a `<ul>` when there are any.
  - `EditNote(props: {entry: Extract<ThreadEntry, {kind: "edit"}>; model: SheetModel; canUndo: boolean; onUndo: () => void})`.
    - The text reads "You set " followed by the changes joined with "; ". Each change reads `<label> to <formatFieldValue(to)> (was <formatFieldValue(from)>)`, with the label from `model.byKey`, falling back to the key.
    - Next to it is a `<button>` "Undo" with `aria-label` `Undo: put back <first label>`, disabled when `!canUndo`. When `entry.undone`, "Undone" shows instead of the button.

- [ ] **Step 1: Write the failing tests**

```tsx
// ReferenceGallery.test.tsx
test("a reference card can be picked from the keyboard", async () => {
  const onPick = vi.fn(); const user = userEvent.setup();
  render(<ReferenceGallery references={REFERENCES} onPick={onPick} onStartBlank={vi.fn()} />);
  await user.tab();
  await user.keyboard("{Enter}");
  expect(onPick).toHaveBeenCalledWith(REFERENCES[0]);
});
test("a reference without an image shows a placeholder, not a broken image", ...); // image_url null → no <img> in that card
test("Start from defaults calls onStartBlank", ...);
```

```tsx
// Thread.test.tsx
test("an edit note names the field, both values and offers Undo", async () => {
  // entry {id: 7, kind: "edit", undone: false, changes: [{key: "endurance_hours", from: 2, to: 3, fromOrigin: "default"}]}
  expect(screen.getByText("You set Endurance (h) to 3.0 (was 2.0)")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Undo: put back Endurance (h)" }));
  expect(onUndo).toHaveBeenCalledWith(7);
});
test("Undo is disabled once the field changed again", ...);   // canUndo → false: the button is disabled
test("an undone note says so and has no Undo button", ...);
test("chips and notes render as text, never HTML", () => {
  // understood {chips: [{field: "endurance_hours", label: "Endurance (h)", text: "<b>6</b>"}], notes: ["**bold** [x](http://evil)"]}
  expect(screen.getByText("<b>6</b>")).toBeInTheDocument();
  expect(screen.getByText("**bold** [x](http://evil)")).toBeInTheDocument();
  expect(document.querySelector(".thread b, .thread a")).toBeNull();
});
test("the thread is a polite live log", ...);                 // getByRole("log") has aria-live "polite"
test("an error entry lists its field errors", ...);           // {kind: "error", message: "The mission sheet has invalid values.", details: ["Endurance (h): …"]} → both texts present
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/references src/thread`
Expected: FAIL: `Failed to resolve import "./ReferenceGallery"` / `"./Thread"`.

- [ ] **Step 3: Implement** the components and CSS: gallery in a four-column grid of cards with the renders on a light card background in both themes (the images are white-background renders); thread bubbles and the pill-shaped edit note from concept 4.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/references src/thread && npx tsc --noEmit`
Expected: `Test Files  2 passed (2)`.

- [ ] **Step 5: Commit**

```bash
git add web/src/references web/src/thread
git commit -m "feat: reference gallery and conversation thread with edit notes and Undo" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 10: The composer and parsing

**Files:**
- Create: `web/src/composer/Composer.tsx`, `web/src/composer/useMissionChat.ts`, `web/src/composer/Composer.css`
- Test: `web/src/composer/Composer.test.tsx`, `web/src/composer/useMissionChat.test.ts`

**Interfaces:**
- Consumes: `postJson`, `asParseResponse`, `ApiRequestError` (Task 4); `MissionAction` (Task 6); `Meta` (Task 4).
- Produces:
  - `LLM_DOCS_POINTER = "See “Choosing the LLM” in the README."`
  - `useMissionChat(dispatch: Dispatch<MissionAction>, knownKeys: ReadonlySet<string>): {busy: boolean; preview: {text: string; response: ParseResponse} | null; previewError: string | null; runPreview: (text: string) => Promise<void>; send: (text: string) => Promise<boolean>}`.
    - `send(text)` dispatches `userMessage`. It then uses the preview's response when `preview.text === text`, and otherwise calls `POST /api/parse {text}`. It dispatches `applyParse`, clears the preview, and returns `true`.
    - When the call fails, `send` dispatches `{type: "error", message: err.message, details: err.fieldErrors}` and returns `false`.
    - `runPreview` calls the API and stores `{text, response}`; on failure it sets `previewError` to the message.
    - `busy` is true while either call is in flight; a second call while busy is ignored.
  - `Composer(props: {maxChars: number; llm: Meta["llm"]; busy: boolean; preview: ParseResponse | null; previewError: string | null; onPreview: (text: string) => void; onSend: (text: string) => Promise<boolean>})`.
    - It renders a `<form>` holding a `<textarea>` labelled "Describe the mission" (the label is visually hidden), with `maxLength={maxChars}` and the placeholder "Describe the mission, e.g. carry 1 kg for 2 hours, 15 km out, runway take-off…".
    - Below the textarea sit a counter (`<n> / <maxChars>`) and the buttons "Preview" and "Send".
    - Enter submits and Shift+Enter inserts a newline. Send is disabled for blank text or while `busy`. The trimmed text is sent, and the box is cleared only when `onSend` resolves `true`.
    - With `!llm.available`, the textarea and both buttons are disabled, and a line reads `${llm.problem ?? "No LLM is configured."} ${LLM_DOCS_POINTER}`.
    - With a `preview`, a row "Preview: " shows each chip as `<label>: <text>`, with the hint "Send to fill the sheet." `previewError` shows as text with `role="status"`.

- [ ] **Step 1: Write the failing tests**

```tsx
// Composer.test.tsx
test("Enter sends the trimmed text and clears the box on success", async () => {
  const onSend = vi.fn().mockResolvedValue(true);
  // render with META_DOCKER.llm, maxChars 2000; type "  carry 1 kg for 2 h  {Enter}"
  expect(onSend).toHaveBeenCalledWith("carry 1 kg for 2 h");
  expect(screen.getByLabelText("Describe the mission")).toHaveValue("");
});
test("Shift+Enter adds a new line", ...);
test("a failed send keeps the text", ...);                                  // onSend → false: the value stays
test("no LLM: the box is disabled with the reason and the README pointer", () => {
  // render with META_HOST.llm
  expect(screen.getByLabelText("Describe the mission")).toBeDisabled();
  expect(screen.getByText("No LLM key is set. See “Choosing the LLM” in the README.")).toBeInTheDocument();
});
test("caps the description at the schema limit", ...);                      // textarea has maxLength 2000
test("Preview shows what would be filled without sending", ...);            // click Preview → onPreview(text); with the preview prop → "Endurance (h): 6"
```

```ts
// useMissionChat.test.ts (renderHook; dispatch = vi.fn())
test("send posts the text and applies the parse", async () => {
  const { calls } = fakeFetch({ "POST /api/parse": { status: 200, json: parseResponse({ fields: { endurance_hours: 6 } }) } });
  // await act(() => result.current.send("2 hours"))
  expect(calls[0]!.body).toEqual({ text: "2 hours" });
  expect(dispatch.mock.calls.map(([a]) => a.type)).toEqual(["userMessage", "applyParse"]);
});
test("send after a preview of the same text reuses it", ...);               // runPreview("x"), send("x") → one fetch call
test("a rate-limited send posts the server message and keeps the text", async () => {
  fakeFetch({ "POST /api/parse": { status: 429, json: { error: "rate_limited",
    message: "Too many descriptions in a minute. Wait a moment and try again.", field_errors: [] } } });
  // await expect(send("x")).resolves.toBe(false)
  expect(dispatch).toHaveBeenLastCalledWith({ type: "error",
    message: "Too many descriptions in a minute. Wait a moment and try again.", details: [] });
});
test("an LLM failure and a network failure each post a readable error", ...); // 502 {error: "llm_failed", message: "The LLM call failed."} → that message; unrouted → NETWORK_ERROR_MESSAGE
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/composer`
Expected: FAIL: `Failed to resolve import "./Composer"` / `"./useMissionChat"`.

- [ ] **Step 3: Implement** `useMissionChat.ts`, `Composer.tsx` and `Composer.css`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/composer && npx tsc --noEmit`
Expected: `Test Files  2 passed (2)`.

- [ ] **Step 5: Commit**

```bash
git add web/src/composer
git commit -m "feat: chat composer with Preview, Send, parse chips and readable errors" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 11: Depth choice and "Design aircraft"

**Files:**
- Create: `web/src/run/designRules.ts`, `web/src/run/DepthPicker.tsx`, `web/src/run/DesignButton.tsx`, `web/src/run/useStartRun.ts`
- Test: `web/src/run/designRules.test.ts`, `web/src/run/DepthPicker.test.tsx`, `web/src/run/DesignButton.test.tsx`, `web/src/run/useStartRun.test.ts`

**Interfaces:**
- Consumes: `DepthOption`, `RunDepth`, `RunRequestBody`, `postJson`, `asRunStart`, `ApiRequestError` (Task 4).
- Produces:
  - `defaultDepth(depths: DepthOption[]): RunDepth | null`: the last available depth in the API's order, or `null`.
  - `designBlocker(invalidCount: number, depth: RunDepth | null): string | null`. With invalid fields it returns `Fix ${n} field${n === 1 ? "" : "s"} on the sheet first.` With no depth it returns "No depth can run on this machine." Otherwise `null`.
  - `DepthPicker(props: {depths: DepthOption[]; value: RunDepth | null; onChange: (depth: RunDepth) => void})`. It is a `<fieldset>` with the legend "How thorough?" and one radio per depth, labelled with `label`. An unavailable depth's radio is `disabled`, and its `hint` is a `<span id>` linked by `aria-describedby`.
  - `DesignButton(props: {blocker: string | null; busy: boolean; onStart: () => void})`. It is a primary `<button>` "Design aircraft", disabled when `blocker` is set or `busy` is true, and reads "Starting…" while busy. When there is a blocker, its text sits in a `<p id>` referenced by `aria-describedby`.
  - `type StartOutcome = {kind: "started"; jobId: string} | {kind: "clarification"; text: string} | {kind: "failed"; message: string; details: string[]}`
  - `useStartRun(): {busy: boolean; start: (body: RunRequestBody) => Promise<StartOutcome>}`. It posts to `/api/runs`. A `job_id` means started, a `clarification` means clarification, and an `ApiRequestError` means failed.

- [ ] **Step 1: Write the failing tests**

```ts
test("the default depth is the most thorough one this machine can run", () => {
  expect(defaultDepth(META_HOST.depths)).toBe("quick");
  expect(defaultDepth(META_DOCKER.depths)).toBe("full");
  expect(defaultDepth(META_HOST.depths.map((d) => ({ ...d, available: false })))).toBeNull();
});
test("the blocker counts invalid fields", () => {
  expect(designBlocker(1, "quick")).toBe("Fix 1 field on the sheet first.");
  expect(designBlocker(2, "quick")).toBe("Fix 2 fields on the sheet first.");
  expect(designBlocker(0, null)).toBe("No depth can run on this machine.");
  expect(designBlocker(0, "quick")).toBeNull();
});
```

```tsx
test("unavailable depths are disabled and say why", ...);  // META_HOST: radio "Full design (minutes)" disabled, with an accessible description of "Needs the Docker image: docker compose up ui"
test("choosing a depth calls onChange", ...);              // META_DOCKER: click "Full design (minutes)" → onChange("full_no_flight")
test("Design aircraft is disabled with the reason in words", ...); // blocker "Fix 2 fields on the sheet first." → disabled, with an accessible description of that text
```

```ts
test("posts the sheet and returns the job id", ...);       // 202 {job_id: "j1", clarification: null} → {kind: "started", jobId: "j1"}; calls[0].body equals the body passed in
test("an FPV clarification comes back as a question", ...); // 200 {job_id: null, clarification: "FPV quadcopters are not designed here yet. …"} → {kind: "clarification", text}
test("409 and 422 come back as failed with details", ...);  // 409 busy message → {kind: "failed", message, details: []}; 422 with field_errors → details equal them
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/run`
Expected: FAIL: `Failed to resolve import "./designRules"` (and the others).

- [ ] **Step 3: Implement** the four modules.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/run && npx tsc --noEmit`
Expected: `Test Files  4 passed (4)`.

- [ ] **Step 5: Commit**

```bash
git add web/src/run
git commit -m "feat: depth choice and Design aircraft starting a run" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 12: Bootstrap, theme and the left rail

**Files:**
- Create: `web/src/app/useBootstrap.ts`, `web/src/theme/theme.ts`, `web/src/theme/ThemeToggle.tsx`, `web/src/rail/LeftRail.tsx`, `web/src/rail/useRunHistory.ts`, `web/src/rail/LeftRail.css`
- Test: `web/src/app/useBootstrap.test.ts`, `web/src/theme/theme.test.ts`, `web/src/rail/LeftRail.test.tsx`

**Interfaces:**
- Consumes: `getJson`, guards, `Meta`, `Schema`, `Reference`, `RunListItem`, `RunPage` (Task 4).
- Produces:
  - `type Bootstrap = {state: "loading"} | {state: "error"; message: string; retry: () => void} | {state: "ready"; meta: Meta; schema: Schema; references: Reference[]}`
  - `useBootstrap(): Bootstrap`: loads `/api/meta`, `/api/schema` and `/api/references` in parallel with one `AbortController`, aborted on unmount.
  - `type ThemeChoice = "system" | "light" | "dark"`; `THEME_STORAGE_KEY = "isr-forge.theme"`; `loadThemeChoice(): ThemeChoice` (`"system"` when storage throws or holds anything else); `saveThemeChoice(choice: ThemeChoice): void` (a storage failure is ignored, since the choice is a per-viewer convenience); `resolveTheme(choice: ThemeChoice, prefersDark: boolean): "light" | "dark"`; `applyTheme(theme: "light" | "dark"): void` (sets `document.documentElement.dataset.theme`); `useTheme(): {choice: ThemeChoice; setChoice: (c: ThemeChoice) => void}` (applies on change and follows `prefers-color-scheme` while `system` is chosen).
  - `ThemeToggle()`: a button labelled `Theme: System|Light|Dark` that cycles system → light → dark.
  - `useRunHistory(): {items: RunListItem[]; error: string | null}`: `GET /api/runs?page=1`, loaded once.
  - `STATUS_TONES: Record<string, "good" | "warn" | "bad" | "neutral">`: `converged` and `ok` → good; `converged_sitl_failed`, `not_converged` and `interrupted` → warn; `error` → bad; `running` → neutral. Any other status → neutral.
  - `LeftRail(props: {draftName: string; history: RunListItem[]; historyError: string | null; meta: Meta; onNewDesign: () => void})`. It is a `<nav aria-label="Designs">` containing:
    - the brand "ISR-Forge" with "An agentic drone designer";
    - the "New design" button;
    - a "Designs" list holding the draft's name;
    - an "Earlier" `<ul>` of `mission_name` plus `status_label`, the dot carrying `data-tone` (`aria-hidden`); these items are not interactive in Phase 2;
    - "History unavailable: `<error>`" when the history failed to load;
    - a footer with "OpenVSP · VSPAERO", "ArduPilot SITL" and the LLM line, each followed by "available" or "not available here" (LLM: `label` or "none").

- [ ] **Step 1: Write the failing tests**

```ts
test("loads meta, schema and references together", ...);      // fakeFetch the three GETs → the state becomes "ready" with SCHEMA's layout
test("a failure shows a retryable message", ...);              // first meta unrouted → "error" with NETWORK_ERROR_MESSAGE; route it; retry() → "ready"
test("theme: system follows the OS, explicit choices win", () => {
  expect(resolveTheme("system", true)).toBe("dark");
  expect(resolveTheme("light", true)).toBe("light");
});
test("theme: unreadable storage falls back to system", ...);   // vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("denied"); }) → "system"
test("theme toggle cycles and sets data-theme", ...);          // click "Theme: System" → "Theme: Light", and document.documentElement.dataset.theme === "light"
```

```tsx
test("lists earlier runs with their status words, the error status included", ...); // RUN_PAGE: "Error" shown; that dot has data-tone "bad"
test("an unknown status renders neutral with the API's label", ...);               // "mystery" → "Mystery", data-tone "neutral"
test("the footer says what this machine can run", ...);                            // META_HOST → "OpenVSP · VSPAERO not available here", "LLM none"
test("New design calls onNewDesign", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/app/useBootstrap.test.ts src/theme src/rail`
Expected: FAIL: unresolved imports.

- [ ] **Step 3: Implement** the modules and `LeftRail.css`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/app src/theme src/rail && npx tsc --noEmit`
Expected: `Test Files  3 passed (3)`.

- [ ] **Step 5: Commit**

```bash
git add web/src/app/useBootstrap.ts web/src/app/useBootstrap.test.ts web/src/theme web/src/rail
git commit -m "feat: bootstrap loading, light/dark theme choice and the left rail with history" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 13: The shell: wiring Setup end to end, docs, full verification

**Files:**
- Create: `web/src/app/Shell.tsx`, `web/src/app/TopBar.tsx`, `web/src/app/DesigningPlaceholder.tsx`, `web/src/app/Shell.css`
- Modify: `web/src/app/App.tsx` (replace the placeholder), `README.md` (Web API section)
- Test: `web/src/app/Shell.test.tsx`, `web/src/app/App.test.tsx`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `App()`: `useBootstrap`. While loading it shows "Loading ISR-Forge…" (`role="status"`). On error it shows the message and a "Try again" button calling `retry`. When ready it renders `<Shell meta schema references/>`.
  - `type Moment = {kind: "setup"} | {kind: "designing"; jobId: string}`
  - `Shell(props: {meta: Meta; schema: Schema; references: Reference[]})` owns the state:
    - `useReducer(missionReducer, schema, initMission)`;
    - `model = useMemo(buildSheetModel(schema))` and `assumptionGroups = useMemo(buildAssumptionGroups(schema))`;
    - `errors = sheetErrors(...)` and `assumptionErrors(...)`, and `blocker = designBlocker(errors.size + assumptionErrors.size, depth)`;
    - `depth`, initialised from `defaultDepth(meta.depths)`;
    - `moment`, and `sheetCollapsed`, which becomes `true` when a run starts.

    The grid is `LeftRail | main (TopBar, then Thread or DesigningPlaceholder, then Composer) | MissionSheet` (`Shell.css`: rail 240 px, sheet 360 px or 52 px collapsed; laid out for 1280 px and wider). The wiring:
    - `onEdit` dispatches `{type: "edit", changes: editsFor(key, value, schema.payloads, keys)}`.
    - `onPick` dispatches `applyReference`, and `onStartBlank` dispatches `applyDefaults`.
    - `onUndo` dispatches `undo`.
    - Design calls `start(buildRunRequest(state, depth))`:
      - started → `moment = designing`;
      - clarification → `agentMessage`;
      - failed → `error` with `details`.
    - New design dispatches `newDesign`, sets `moment = setup` and expands the sheet.
  - `TopBar(props: {missionName: string; draft: boolean; design: ReactNode})`: the mission name (verbatim text, ellipsis on overflow), a "Draft" pill while in setup, `ThemeToggle`, and the Design button.
  - `DesigningPlaceholder(props: {jobId: string})`: "Design started (job `<jobId>`). Live progress arrives in the next update.", `role="status"`. Phase 3 replaces it.
  - The sheet footer is `DepthPicker` + `<span>` `<fieldsSetCount> fields set` (or "all at default") + `DesignButton`.

- [ ] **Step 1: Write the failing tests** (`Shell.test.tsx` renders `<Shell meta={…} schema={SCHEMA} references={REFERENCES}/>` with `fakeFetch`)

```tsx
test("pick a reference, edit by hand, undo, then design: the run carries the sheet values", async () => {
  const { calls } = fakeFetch({ "GET /api/runs?page=1": { status: 200, json: RUN_PAGE },
    "POST /api/runs": { status: 202, json: { job_id: "j1", clarification: null } } });
  // click the REFERENCES[1] card; set Endurance (h) to 9 (+ tab); click Undo; click the Design aircraft in the sheet footer
  const body = calls.find((c) => c.method === "POST")!.body as RunRequestBody;
  expect(body).toMatchObject({ depth: "quick", source: "form", parse_notes: [] });
  expect(body.requirements).toMatchObject(REFERENCES[1]!.requirements);
  expect(screen.getByRole("status")).toHaveTextContent("Design started (job j1)");
  expect(screen.getByRole("button", { name: /mission sheet/i })).toHaveAttribute("aria-expanded", "false");
});
test("describe, then edit a chat field by hand: the run sends only the notes that still hold", async () => {
  // META_DOCKER; parse → fields {combat_radius_km: 40, endurance_hours: 6},
  //   notes ["Read from the request: radius, endurance.", "Mission radius taken as half the stated total range (80 km).",
  //          "Cruise speed not stated: assumed 18 m/s."], note_fields [[], ["combat_radius_km"], ["cruise_speed_ms"]]
  // type the description + Enter; the sheet shows "from chat" on Range…; set Range to 50 + tab; Design aircraft
  expect(body.parse_notes).toEqual(["Read from the request: radius, endurance."]);
  expect(body.source).toBe("description");
  expect(body.depth).toBe("full");
});
test("no LLM: the sheet and Design aircraft still work", ...);              // META_HOST: the composer is disabled; Design posts the defaults
test("an invalid field disables Design aircraft with the reason", ...);    // Endurance (h) "999" + tab → both Design buttons disabled; "Fix 1 field on the sheet first."
test("a 422 on start lists the field errors in the thread", ...);          // POST /api/runs 422 with field_errors → the message and each error inside the log
test("an FPV clarification on start lands in the thread as a question", ...);
test("New design clears the thread and puts the defaults back", ...);
```

```tsx
// App.test.tsx
test("shows loading, then the shell", ...);                                // routes the three GETs → "Mission sheet" region present
test("a server that is down shows a message and Try again", ...);          // unrouted → NETWORK_ERROR_MESSAGE, a "Try again" button; route; click → shell
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/app`
Expected: FAIL: `Failed to resolve import "./Shell"`.

- [ ] **Step 3: Implement** `Shell.tsx`, `TopBar.tsx`, `DesigningPlaceholder.tsx`, `Shell.css` and the real `App.tsx`.

- [ ] **Step 4: Run the whole web suite, coverage, type check and build**

Run: `npx vitest run && npm run coverage && npx tsc --noEmit && npm run build`
Expected: every test file passed; coverage `All files` at 80 % or more on lines, branches, functions and statements (the thresholds fail the command otherwise); no `tsc` output; `✓ built in …`.

- [ ] **Step 5: Run the Python suites this phase touched, plus the API suites**

Run: `pytest tests/test_api_schema.py tests/test_api_parse.py tests/test_parse_note_fields.py tests/test_web_fixtures.py tests/test_streamlit_free.py tests/test_api_app.py tests/test_api_guard.py tests/test_api_runs.py tests/test_parse_preview.py`
Expected: all passed.

- [ ] **Step 6: Manual check against the real API** (`python -m src.api.server` and `npm run dev`; open http://127.0.0.1:5173). Expected, in both themes and with the keyboard only:
  - Tab reaches the rail, the gallery, the composer, every sheet field and Design aircraft, each with a visible focus ring.
  - Picking G1 hand-launched fills the sheet with "reference" origins.
  - Editing Endurance posts a note, and Undo restores it.
  - Without an LLM key the composer says why.
  - Design aircraft at quick depth returns the placeholder with a job id, and the history rail shows the new run after a reload.

- [ ] **Step 7: Update `README.md`**: under "Web API (new UI, in progress)", add a "Web UI (development)" paragraph:

```bash
.venv/bin/python -m src.api.server     # API on http://127.0.0.1:8090
cd web && npm ci && npm run dev        # UI on http://127.0.0.1:5173 (proxies /api; ISR_FORGE_API to change)
```

Add one sentence: the Setup screen works (references, mission sheet, description parsing, Design aircraft); progress, results and packaging come in later phases; `cd web && npm test` runs the front-end tests.

- [ ] **Step 8: Commit**

```bash
git add web/src/app README.md
git commit -m "feat: Setup screen wired end to end in the web shell" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

## Self-review

**1. Spec coverage** (Phase 2 line and the binding parts):

| Requirement | Task |
|---|---|
| Layout and the three-column shell; the sheet docks right in setup and collapses while designing | 13 (and 7 for the collapse) |
| Design tokens: palette, Space Grotesk / Inter / JetBrains Mono, light and dark | 3, 12 |
| Left rail: designs and history | 12 |
| Reference gallery; a pick fills every field | 9, 6 |
| Mission sheet with bounds and origins, rendered from `/api/schema` (extra choice field test) | 1, 5, 7 |
| Chat composer with parse chips | 10, 9 |
| Hand-edit notes with Undo | 6, 9 |
| Depth choice and "Design aircraft" | 11, 13 |
| Goal 1: two-way sync and the three origins | 6, 7, 13 |
| Goal 5: no numbers computed in the browser | Global Constraints; Task 5 formatting only |
| Decision 1: only stated fields fill; a clarification is the agent's reply | 6 |
| Decision 4: the sheet is what is sent; Design only when valid; unset fields from the defaults; parse notes travel | 6, 11, 13 |
| Decision 6: no LLM key | 10, 13 |
| Decision 9: Assumptions on the sheet | 8 (Fabrication deferred, decision 3) |
| Decision 12: text nodes only; 2,000-character cap | 3, 9, 10 |
| Front end: parse on send plus an explicit preview | 10 (decision 4) |
| Front end: Vite proxies `/api` in development | 3 |
| Front end: FastAPI static serving | deferred to Phase 6 |

**Gaps found in the spec and Phase 1:**
- Parse notes carry no field, so the Phase 1 ruling could not be applied; closed by Task 2.
- `sections` cover numbers only, so the sheet had no placement for choices and booleans; closed by Task 1.
- The spec's "a link to the setup docs" has no served URL; the app points to the README section by name.
- Decision 9's Fabrication editor is deferred (decision 3).

**2. Step scan:** every code step names its files and signatures; every test step lists its assertions with the API's real strings (the depth labels, the Docker hint, the 429 message, the validation messages); no step says "handle edge cases" or "add validation". Component bodies, CSS and hook bodies are left to the implementer; the tests and props pin their behaviour.

**3. Type consistency:**
- `MissionAction` names (`edit`, `undo`, `applyReference`, `applyDefaults`, `applyParse`, `newDesign`, `userMessage`, `agentMessage`, `error`, `setAssumption`, `resetAssumptions`) are defined in Task 6 and used unchanged in 10 and 13.
- `buildRunRequest(state, depth)`, `editsFor(key, value, payloads, knownKeys)`, `designBlocker(invalidCount, depth)` and `defaultDepth(depths)` keep the same signatures everywhere.
- `FALLBACK_SECTION = "More"` appears both in Python (Task 1) and in TS (Task 5).
- `note_fields` is defined in Task 2 and consumed in Tasks 4 and 6.

**4. Review Focus:** five lines, each pinned to a test in its owning task (Tasks 3, 4, 5, 6, 7, 9, 10, 11, 13).

**5. Proportion:** the code blocks are test assertions and the few exact values (pins, tokens, patterns, messages); no component or reducer body is written out.
