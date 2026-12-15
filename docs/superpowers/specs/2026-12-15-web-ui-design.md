# ISR-Forge web UI ("Concept 4"): design

Status: draft for approval (2026-12-15). Branch: `feat/web-ui`. Visual reference (approved by the user):
`../agentic-drone-designer-ui-concepts/concept-4/` (prototype and screens), from the comparison in that folder's
README.

## Intent

The current Streamlit app "feels like a 90s style front end". The user wants a modern 2026 interface. They chose a
merge of three concepts (2026-12-15):

- **Copilot's** conversation-first layout: describe the mission, watch the agent's work stream in, ask follow-ups.
- **Studio's** mission design: the reference-design gallery and the mission sheet (property inspector).
- **Mission Control's** results page: the dense dashboard.

Their constraint: although conversation-first, **manually editing the form, or picking a reference design, must be
easy**. Later feedback: the prototype's moment switcher belongs bottom-centre; in the real app the screen moves
through setup → designing → results by itself.

## Goals

1. **Setup:** chat, reference gallery and an always-visible mission sheet, in two-way sync. Typing fills fields
   (chips show what was understood); a hand edit posts a note in the thread with Undo; picking a reference fills
   every field. Each field shows its origin: from chat, edited by you, reference/default.
2. **Designing:** the run streams in as steps with real numbers, including honest failures (e.g. a flight-test
   attempt that missed a limit and was retuned).
3. **Results:** Mission Control's page as the main view (KPI strip, 3D, five gates, flight-test traces, mass budget,
   cost by group) with every existing tab (Sizing, Components, Aero & CAD, 3D, Flight test, Critic, Report, Files);
   the chat docks as a side rail with the summary, follow-ups and "ask about this design".
4. **After results:** design chat, explore alternatives, edit-and-rerun (with the review step) and history, at
   parity with today's app.
5. Every number shown comes from the engine; nothing is computed in the browser except formatting.

## Non-goals (this project)

- Hosting for other users: no accounts, auth or multi-tenant isolation. Local, single-user, like today (localhost
  only).
- Cancelling a run mid-way (the engine has no cancellation hook). The "Stop" control is out of scope.
- Retiring Streamlit: it stays as the "classic" UI until the new one matches it.
- FPV quads (the agent rejects them today).

## Anti-goals

- A front end that invents or recomputes engineering numbers.
- Breaking the existing Streamlit app or the engine's tests.
- Running two OpenVSP or SITL jobs at once (process-wide singletons and fixed UDP ports).

## Approaches considered

| | Approach | Trade-off | Decision |
|---|---|---|---|
| A | Restyle Streamlit (theme, CSS, custom components) | 1–2 weeks, about 60 % of Mission Control's look; cannot do the two-way chat/sheet sync or streaming cards cleanly; CSS depends on Streamlit internals | Rejected |
| B | New React front end over a thin FastAPI layer that reuses the engine | 8–10 weeks; the design as approved; two UIs during the overlap | **Chosen** (design agent's and my recommendation; the user approved the design and asked to build it) |
| C | Svelte instead of React | Similar cost; smaller ecosystem for the 3D/chart pieces we need | Not chosen |

## Architecture

### Back end: `src/api/` (FastAPI)

- **One process, one design worker.** Full runs are queued and executed one at a time on a worker thread (OpenVSP
  and SITL locks are per process; SITL ports are fixed). Quick checks, parsing, chat and explore run on a small
  separate pool. uvicorn runs with a single worker.
- **Reuse, don't rewrite:** `agent_service.run / rerun / chat / explore`, `presenters`, `results_summary`,
  `examples.EXAMPLE_MISSIONS`, `run_files`, `design_archive.design_record` and `progress.StepTracker` are called
  directly. Modules that import Streamlit are not imported; anything needed from them moves into a Streamlit-free
  module first (behaviour unchanged, Streamlit tests still pass).
- **Endpoints** (JSON unless stated):
  - `GET /api/meta`: LLM label/availability, whether full depth (OpenVSP) and SITL are available.
  - `GET /api/schema`: mission fields with labels, units, bounds and choices (from `presenters.NUMBER_FIELDS`,
    `FIELD_LABELS`, the form's choice lists, `LAYOUT_LABELS`); default assumptions and fabrication.
  - `GET /api/references`: the seven references (name, requirements, render image URL).
  - `POST /api/parse`: description → requirements draft, chips and per-field origins, or a clarification question
    (wraps the LLM parse plus `to_requirements`; no run folder).
  - `POST /api/runs`: start a run from requirements or a prompt, with depth (quick, full, full-no-flight),
    assumptions and fabrication → `{job_id}`.
  - `GET /api/jobs/{job_id}/events`: Server-Sent Events: step events `{step_id, index, total, label, elapsed_s,
    raw}` built with `StepTracker`, then a final `done` with the run id (or `error`).
  - `GET /api/runs`: history, newest first, from the run folders (see "Reloading runs").
  - `GET /api/runs/{run_id}`: the run as JSON (`DesignRecord` plus the presenter rows the results page needs).
  - `GET /api/runs/{run_id}/files/{path}` and `/viewer`: safe file serving via `run_files` rules (no symlinks, must
    resolve inside the run folder, whitelisted types); `viewer.html` for the 3D iframe.
  - `POST /api/runs/{run_id}/chat`, `POST /api/runs/{run_id}/explore`, `POST /api/runs/{run_id}/rerun` (ChangeSet
    + source) → job id for a rerun.
- **Reloading runs:** a new Streamlit-free reader rebuilds a run view from a run folder (the per-stage JSONs,
  `run_summary.json`, lineage, `design_chat.json`), so history survives restarts. Folders with the CAD re-run
  suffixes are skipped; old runs missing newer files still load (fields absent).
- **Errors:** `PipelineError` / `LLMConfigError` → 409 "not started"; `NoChangeError`, `ValueError`,
  `ValidationError` → 422 with field errors; anything else → 500 with a generic message, details in the log. User
  and LLM text: the API returns text verbatim; every client renders strings as text nodes; only report_markdown is
  rendered as markdown with raw HTML disabled (see decision 12).

### Front end: `web/` (React)

- React 18 + TypeScript + Vite; plain CSS with the launch design tokens (palette, Space Grotesk / Inter /
  JetBrains Mono) as CSS variables; light and dark. No component framework dependency beyond what a piece needs
  (charts: a small library or SVG).
- **Three moments, one screen:** setup → designing → results, driven by app state, not a switcher. The left rail
  lists designs and history; the thread is the spine; the mission sheet docks right during setup and collapses to a
  rail while designing; results take the main area with the thread docked left.
- **Two-way sync:** a single mission state object holds each field's value and origin (chat, user, reference,
  default) and drives both the sheet and the thread notes. Parsing on send (and an explicit "preview" while typing,
  debounced) calls `/api/parse`; it never runs a design.
- **3D:** the run's own `viewer.html` in an iframe (as today), with the small postMessage add-on the prototype used
  for theme, zoom, Shape/X-ray, replay and camera, moved into the viewer generator.
- Served as static files by FastAPI in production; Vite dev server proxies `/api` in development.

### Packaging

- `pyproject`: an `api` extra (fastapi, uvicorn, an SSE helper).
- Dockerfile: a Node build stage builds `web/` once; the runtime image carries the built assets (no Node at run
  time).
- docker-compose: a new `web` service on `127.0.0.1:8090` (port 8000 is taken by OrbStack on the development Mac), same image, same volumes, single worker. The `ui`
  (Streamlit) service stays.

## Phases (each ships working, tested software)

1. **API foundation:** meta, schema, references, parse, runs + SSE progress, run JSON, safe files and viewer, run
   reader for history; single design worker. Tests with FastAPI's TestClient (quick-depth runs on the host; full
   depth in Docker).
2. **Front-end shell + Setup:** layout, design tokens, left rail, reference gallery, mission sheet with bounds and
   origins, chat composer with parse chips and hand-edit notes with Undo, depth choice, "Design aircraft".
3. **Designing:** streaming step cards from SSE, honest failure cards, live numbers as each stage lands.
4. **Results:** Mission Control overview and every tab, 3D iframe, downloads.
5. **After results:** chat, follow-up suggestions, explore alternatives, review-and-edit then rerun, history and
   lineage, reopening past runs.
6. **Packaging and parity:** Docker build stage, compose service, end-to-end browser tests of the three moments,
   README screenshots; a parity checklist against the Streamlit app.

## Acceptance

- Each phase: its unit/API tests pass; the existing engine and Streamlit suites still pass.
- End to end (Docker): from a fresh start, pick a reference, edit a field by hand, describe a change in chat, run at
  full depth, watch the steps stream, land on the results page with numbers identical to the run folder's JSON, ask
  a follow-up, explore alternatives, rerun an edit, and reopen the earlier run from history after a restart.
- No numbers computed in the browser (reviewed).
- A follow-up (chat, explore, rerun) on a reopened run matches the same follow-up on the live run.

## Calls made without asking (check these)

- React + TypeScript + Vite, plain CSS tokens; FastAPI; Server-Sent Events for progress.
- Local single-user only; no Stop/cancel; Streamlit kept until parity.
- History rebuilt from run folders (new reader), so it now survives restarts — a small upgrade over today.
- Parsing as you type is debounced and on demand, to keep LLM calls (and cost) low.

## Decisions from the builder check (my calls; check these)

1. **Parsing a description** (`/api/parse`) calls the LLM parse and `to_requirements` directly, not the graph node,
   so no run folder is made. A new Streamlit-free helper also returns the partial `RequirementsDraft`: the sheet
   fills only the fields the text actually stated (those are the "from chat" origins), and a clarification question
   appears in the thread as the agent's reply. Fields the text did not state keep their current value.
2. **Live numbers while designing:** the engine gets one small, behaviour-neutral hook: an optional artifact
   callback on `AgentContext`, called whenever a node writes a stage file (`sizing.json`, `bom.json`, `aero.json`,
   `cad.json`, `critic_log.json`, `fcs.json`, `sitl_report.json`…) with the run id and file name. The SSE stream
   forwards a `stage` event; the client then fetches that stage's rows. The flight-test card shows every attempt
   (including failed ones, with the limit missed and the gain change) when the flight stage lands, from
   `sitl_report.json`; it is not live per attempt.
3. **Reopening a run** must support chat, explore and rerun exactly like a live run. The reader rebuilds the view
   from the run folder: gates from the last `critic_log.json` entry; overrides, stages, lineage and explorer note
   from `run_summary.json`; options from `options.json`; chat from `design_chat.json` (the API reads and writes the
   same format). Anything not yet persisted (e.g. `explorer_mode`) is added to `run_summary.json`. Acceptance adds:
   a follow-up on a reopened run gives the same result as on the live run.
4. **Starting a run:** the sheet's validated state is always what is sent (`requirements`), never a re-parse.
   "Design aircraft" is enabled only when the sheet is complete and valid; unset fields start from the form's
   defaults (as today). The parse's "assumed …" notes travel with the run (a small optional parameter on the run
   service) so the report still lists them, as it does for described runs today.
5. **Jobs:** one design worker for every run, quick ones included (they write run folders). Parse, chat and explore
   use a small side pool. Jobs and their event logs live in memory; a page refreshed mid-run reconnects and replays
   the job's events from the start; a queued run shows "waiting for the current run". A server restart mid-run
   leaves a folder without `run_summary.json`, listed as "interrupted".
6. **No LLM key:** `/api/meta` says so; the sheet, references, design, explore and results all work; the chat input
   is disabled with a one-line explanation and a link to the setup docs.
7. **Streamlit coupling:** Phase 1 moves what the API needs (choice lists and bounds, depth rules,
   `requirements_diff`) into Streamlit-free modules, and the Streamlit modules import from them: one source of
   truth, with the existing Streamlit tests as the regression proof.
8. **History:** built from run folders, newest first, 50 per page, listing from `run_summary.json` and
   `requirements.json` only (full load on open). New runs also write a small `origin.json` (form, description or
   rerun, and the run it came from), so "changed from run X" survives restarts; older runs simply have no such link.
9. **Results data:** the API returns display strings for every table and label (formatted server-side by the
   existing presenters), and raw arrays only for drawing charts (flight-test traces from the SITL telemetry, mass
   budget, cost by group). The browser scales arrays to pixels; it never derives an engineering value. The mission
   sheet also carries the **Assumptions** (16) and **Fabrication** settings as collapsible sections, for parity.
10. **3D viewer:** served from `/api/runs/{id}/viewer` and embedded in an iframe with `sandbox="allow-scripts"` (no
    same-origin access to the app); the postMessage add-on goes into the viewer generator and is inert when no
    message arrives, so the Streamlit viewer is unchanged. Fonts are bundled with the web build; nothing loads from
    a CDN at run time.
11. **Docker:** a pinned Node 20 build stage (amd64 and arm64, like today); the `api` extra installed in the runtime
    image; the `web` service runs uvicorn on 0.0.0.0:8090 inside the container, published on 127.0.0.1:8090.
    End-to-end browser tests (Playwright) run on the host against the compose service.
12. **Smaller points:** the catalog is seeded once at API start-up, before any worker; an FPV request comes back as
    a clarification, not an error; the API returns text verbatim; every client renders strings as text nodes; only
    report_markdown is rendered as markdown with raw HTML disabled (user and LLM text is never escaped for markdown
    in the API); `/parse` and `/chat` cap input at 2,000 characters and limit calls per minute.

## Left to the builder

- File and component names, the chart library, CSS organisation.
- Exact SSE library and job-queue implementation, within "one design worker".
