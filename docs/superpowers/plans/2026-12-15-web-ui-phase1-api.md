# Web UI Phase 1 (API foundation) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A localhost FastAPI back end (`src/api/`) that exposes the existing engine to the coming React UI: meta, schema, references, parse, queued design runs with SSE progress, run history from the run folders, run JSON with presenter rows, and safe file/viewer serving.

**Architecture:** One uvicorn process. A `JobManager` owns one design worker thread (every run, quick ones included, never two OpenVSP/SITL jobs) and a small side pool (parse). Jobs keep their event log in memory and replay it from the start on every SSE connect. The engine gets two behaviour-neutral hooks (an artifact callback on `AgentContext`, a parse-notes parameter on the run service) and a few more keys in `run_summary.json`; a new Streamlit-free reader rebuilds an `AgentRunView` from a run folder so history survives restarts. Everything the browser shows is a number from the engine, formatted server-side by the existing presenters.

**Tech Stack:** Python 3.12, FastAPI (>=0.115), uvicorn (>=0.30), httpx (>=0.27, tests: `fastapi.testclient.TestClient`), pydantic 2, the existing LangGraph engine. SSE is a plain `StreamingResponse` (`text/event-stream`) with a 10-line formatter: no SSE library.

**Spec:** `docs/superpowers/specs/2026-12-15-web-ui-design.md` (approved: "Yes approved"). Decisions 1-12 under "Decisions from the builder check" bind this plan.

## Global Constraints

- Zero numbers computed in the browser or the API beyond formatting by existing presenters.
- Streamlit app and all existing tests keep passing.
- One design worker (never two OpenVSP/SITL jobs).
- Localhost single-user.
- Never invent a figure.
- Host tests: in every "Run:" line below, `pytest` means
  `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables /Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`.
- Docker tests: `docker run --rm -v "$PWD":/app -w /app isr-forge:latest python -m pytest -q -p no:cacheprovider <files>` (Phase 1 only: install the API packages first, see Task 8 Step 5, because the image gets the `api` extra in Phase 6; the image's venv is root-owned, so the install runs as root and pytest as the image user `forge`).
- Every commit message ends with:
  ```
  Co-Authored-By: WOZCODE <contact@withwoz.com>
  Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G
  ```
- Modules under `src/api/` and every new `src/ui/*.py` / `src/agent/*.py` module never import `streamlit` (pinned by a subprocess test in Task 1, extended in each task).
- User and LLM text (length-capped where the API caps it): the API returns text verbatim; every client renders strings as text nodes; only report_markdown is rendered as markdown with raw HTML disabled. `report.inline` / `report.defang` stay in the Streamlit app and the markdown report only; no API output passes through them. (Final-review ruling, 2026-12-15: this supersedes every "through `report.inline`" / "defanged" mention in the tasks below.)
- Out of scope here: chat / explore / rerun endpoints (Phase 5), Docker/compose changes (Phase 6), the viewer postMessage add-on (Phase 4), any front-end code.

## Review Focus

1. **Hostile file paths** (`..`, `%2e%2e`, absolute paths, a symlink planted in a run folder, a run id that is a sibling folder like `x.first-cad`): every one is a 404, never a file outside the run folder. Test: Task 10 `test_file_paths_outside_the_whitelist_are_404`.
2. **Old run folders** (no `cost.json`, a `run_summary.json` without the new keys, Docker-absolute artifact paths `/app/outputs/<id>/...`, corrupt JSON in one stage file): open with those fields absent, paths rebased into the folder, never a 500. Tests: Task 5 `test_an_old_folder_without_new_files_still_loads`, `test_docker_absolute_paths_are_rebased`; Task 9 `test_a_corrupt_folder_is_skipped_not_fatal`.
3. **A run that raises a non-design exception mid-way**: the job ends with a generic `error` event (no traceback text), and the worker runs the next queued job. Test: Task 7 `test_unexpected_exception_is_generic_and_the_worker_survives`.
4. **LLM or user text with markdown links / HTML** (mission name `"[x](http://evil)"`, `Recon [north] <A> \\ *x*`, a change label with `<b>`): the API returns text verbatim; every client renders strings as text nodes; only report_markdown is rendered as markdown with raw HTML disabled. The exact text comes back from parse, the runs list and the run JSON. Tests: Task 6 `test_parse_text_comes_back_verbatim`, Task 9 `test_lineage_and_mission_names_come_back_verbatim`, `test_api_runs.py::test_hostile_text_round_trips_verbatim_through_parse_run_list_and_detail`.
5. **A page refreshed mid-run / a second run started while one is running**: the stream replays every event from seq 0, and the second job shows `queued` (position 1) until the first finishes. Tests: Task 7 `test_second_job_waits_in_queue`, Task 8 `test_reconnect_replays_from_the_start`.


## Controller rulings (2026-12-15, before execution)

- **Parse notes vs hand edits:** the client sends only the "assumed …" notes whose field still has origin "chat";
  a note for a field the user edited by hand is dropped (Phase 2 implements the client side; the API cap of 20 notes
  × 500 characters stands).
- **Reference images:** all seven references get an image. Copy the seven white-background renders from
  `/Users/sauravagarwal/Engineering/marketing/launch/carousel/assets/wide_<key>.png` into the repo (Task 3, under the
  folder Task 3 serves images from) and map each `EXAMPLE_MISSIONS` entry to its render: G1 electric → wide_g1_tractor,
  G2 electric quadplane → wide_g2_quad, G3 hybrid → wide_g3_hybrid, G1 V-tail pusher → wide_g1_vtail, G2 V-tail pusher
  quadplane → wide_g2_vtail_quad, G1 hand-launched → wide_g1_hand, G1 hand-launched EPP → wide_g1_epp. No
  `image_url: null` remains.

---

## File Structure

New (API, all Streamlit-free):

| File | Responsibility |
|---|---|
| `src/api/__init__.py` | package marker, docstring with the run command |
| `src/api/settings.py` | `ApiSettings` (outputs root, catalog path, allowed hosts) from the environment |
| `src/api/errors.py` | the error envelope and exception handlers (409 / 422 / 429 / 502 / 404 / 500) |
| `src/api/app.py` | `create_app`, lifespan (catalog seeding, `JobManager`), `app` for uvicorn |
| `src/api/routes_meta.py` | `GET /api/meta`, `/api/schema`, `/api/references`, `/api/references/{ref_id}/image` |
| `src/api/schema_payload.py` | pure builders for the schema and references JSON |
| `src/api/limits.py` | `RateLimiter` (sliding window, injectable clock) |
| `src/api/routes_parse.py` | `POST /api/parse` |
| `src/api/jobs.py` | `JobManager`, `Job`, `JobEvent`, `RunHooks` |
| `src/api/sse.py` | `format_sse`, `job_stream` |
| `src/api/run_service.py` | `RunRequest`, `RunSpec`, `build_spec`, `run_design` |
| `src/api/routes_runs.py` | `POST /api/runs`, `GET /api/jobs/{id}/events`, `GET /api/runs`, `GET /api/runs/{id}`, files, viewer |
| `src/api/run_detail.py` | the run JSON: record, presenter rows, texts, files, charts |
| `src/api/tables.py` | presenter rows → `{"columns", "rows"}` of display strings |

New (Streamlit-free extractions and readers):

| File | Responsibility |
|---|---|
| `src/ui/form_choices.py` | the form's choice tuples (moved from `requirements_form`) |
| `src/ui/assumption_fields.py` | the assumptions groups/labels/help (moved from `assumptions_panel`) |
| `src/ui/depth_rules.py` | depth names, labels, hints and mappings (moved from `run_depth`) |
| `src/ui/requirements_text.py` | `value_text`, `requirements_diff` (moved from `history`) |
| `src/ui/run_folder.py` | run folder → `AgentRunView`; chat and origin files; run-id/folder checks |
| `src/ui/run_index.py` | the history listing from `run_summary.json` + `requirements.json` |
| `src/agent/parse_preview.py` | description → stated fields, notes or clarification (no run folder) |

Modified: `pyproject.toml`; `src/ui/plain_labels.py` (gains `choice_label`); `src/ui/review_widgets.py`, `src/ui/requirements_form.py`, `src/ui/assumptions_panel.py`, `src/ui/run_depth.py`, `src/ui/history.py`, `src/ui/chat_panel.py` (re-import moved names); `src/ui/progress.py` (`StepUpdate`); `src/ui/run_files.py` (`resolve_download`); `src/agent/nodes.py`, `src/agent/graph.py`, `src/ui/agent_service.py` (hooks, parse notes, summary keys).

Tests (flat, like the repo): `tests/api_helpers.py`, `tests/test_api_app.py`, `tests/test_streamlit_free.py`, `tests/test_api_schema.py`, `tests/test_agent_hooks.py`, `tests/test_run_folder.py`, `tests/test_parse_preview.py`, `tests/test_api_parse.py`, `tests/test_api_jobs.py`, `tests/test_api_runs.py`, `tests/test_api_runs_docker.py`, `tests/test_run_index.py`, `tests/test_api_run_detail.py`.

---

### Task 1: API skeleton, settings, error envelope, meta

**Files:**
- Modify: `pyproject.toml` (`[project.optional-dependencies]`)
- Create: `src/api/__init__.py`, `src/api/settings.py`, `src/api/errors.py`, `src/api/app.py`, `src/api/routes_meta.py` (meta only here)
- Test: `tests/api_helpers.py`, `tests/test_api_app.py`, `tests/test_streamlit_free.py`

**Interfaces:**
- Produces:
  - `pyproject`: `api = ["fastapi>=0.115", "uvicorn>=0.30"]`; `dev` gains `"httpx>=0.27"`.
  - `settings.DEFAULT_ALLOWED_HOSTS: Final[tuple[str, ...]] = ("127.0.0.1", "localhost")`
  - `@dataclass(frozen=True) class ApiSettings: outputs_root: Path; db_path: Path; allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS`, with `@classmethod from_env(cls, env: Mapping[str, str] = os.environ) -> ApiSettings` reading `ISR_FORGE_OUTPUTS` (default `pipeline.DEFAULT_OUTPUTS_ROOT`), `ISR_FORGE_DB` (default `seed_data.DEFAULT_DB_PATH`), `ISR_FORGE_ALLOWED_HOSTS` (comma list, items stripped) — the same variable names the Streamlit app reads.
  - `errors.ErrorCode = Literal["not_started", "invalid", "rate_limited", "llm_failed", "not_found", "internal"]`
  - `errors.ErrorBody(BaseModel): error: ErrorCode; message: str; field_errors: list[str] = []`
  - `errors.ApiError(Exception)`: `__init__(self, status: int, code: ErrorCode, message: str, field_errors: Sequence[str] = ())`
  - `errors.INTERNAL_MESSAGE: Final[str] = "Something went wrong on the server; details are in the server log."`
  - `errors.install_handlers(app: FastAPI) -> None`: `ApiError` → its status; `pipeline.PipelineError`, `providers.LLMConfigError` → 409 `not_started`; `agent_service.NoChangeError`, `ValueError`, `pydantic.ValidationError` → 422 `invalid`; `RequestValidationError` → 422 `invalid` with `field_errors` as `"<FIELD_LABELS label or field name>: <msg>"` from each error's last string `loc` element; `llm.LLMError` → 502 `llm_failed`; any other `Exception` → 500 `internal` with `INTERNAL_MESSAGE` and `logger.exception`. Every message passes through `report.defang`. (Starlette picks the handler by the exception's MRO, so `LLMConfigError`, a `ValueError`, still gets 409.)
  - `app.create_app(settings: Optional[ApiSettings] = None, runner: Optional[DesignRunner] = None) -> FastAPI` (`runner` is wired in Task 8; until then it is accepted and unused). Lifespan: `pipeline.ensure_catalog(settings.db_path)` first, then stores `app.state.settings` (Task 7 adds `app.state.jobs`). Adds `TrustedHostMiddleware(allowed_hosts=list(settings.allowed_hosts))`; no CORS (same origin; Vite proxies `/api` in development).
  - `app.app: FastAPI = create_app()` (settings from the environment, resolved in the lifespan, not at import). Run command in the `src/api/__init__.py` docstring: `python -m uvicorn src.api.app:app --host 127.0.0.1 --port 8090 --workers 1` (superseded in Task 8 by `python -m src.api.server --port 8090`, which ends open job streams on Ctrl-C; `app` is built on first access, not at import).
  - `GET /api/meta` →
    ```
    {"llm": {"available": bool, "label": str | None, "problem": str | None},
     "toolchain": {"aero_cad": bool, "sitl": bool},
     "depths": [{"id": "quick" | "full_no_flight" | "full", "label": str, "available": bool, "hint": str | None}]}
    ```
    `available`/`problem` from `agent_service.llm_problem()`; `label` from `agent_service.llm_label()` (an `LLMConfigError` there → `available: false`, `problem` = its defanged text). `depths` comes from Task 2's `depth_rules.depth_options`; in Task 1 build the same three rows from `run_depth`'s current constants inside `routes_meta` and switch to `depth_options` in Task 2 Step 3.
- `tests/api_helpers.py`: `TEST_HOSTS = ("testserver",)`; `api_settings(tmp_path: Path, db_path: Path) -> ApiSettings` (outputs `tmp_path / "outputs"`, `allowed_hosts=TEST_HOSTS`); `api_client(settings: ApiSettings, runner: Optional[DesignRunner] = None) -> TestClient` (always used as a context manager so the lifespan runs).

- [ ] **Step 1: Install the API packages into the host venv by name** (not `pip install -e .`: the venv's editable `isr-forge` points at the main checkout and must keep doing so)

Run: `/Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m pip install "fastapi>=0.115" "uvicorn>=0.30" "httpx>=0.27"`
Expected: `Successfully installed ...` (or "Requirement already satisfied"); `.venv/bin/python -m pip show isr-forge` still prints `Editable project location: /Users/sauravagarwal/Engineering/agentic-drone-designer`.

- [ ] **Step 2: Write the failing tests** (`tests/test_api_app.py`, `tests/test_streamlit_free.py`)

```python
def test_meta_without_a_key_says_the_llm_is_unavailable(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        body = client.get("/api/meta").json()
    assert body["llm"]["available"] is False
    assert body["llm"]["problem"] == agent_service.llm_problem()
    assert body["toolchain"] == {"aero_cad": pipeline.aero_cad_available(), "sitl": pipeline.sitl_available()}
    assert [d["id"] for d in body["depths"]] == ["quick", "full_no_flight", "full"]
    assert body["depths"][0]["available"] is True

def test_meta_with_a_key_reports_the_label(tmp_path, catalog, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    with api_client(api_settings(tmp_path, catalog)) as client:
        llm = client.get("/api/meta").json()["llm"]
    assert llm == {"available": True, "label": agent_service.llm_label(), "problem": None}

def test_an_invalid_model_setting_is_reported_not_raised(tmp_path, catalog, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setenv("ISR_FORGE_MODEL", "gpt; rm -rf /")
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.get("/api/meta")
    assert response.status_code == 200 and response.json()["llm"]["available"] is False

def test_the_catalog_is_seeded_at_start_up(tmp_path):
    db = tmp_path / "fresh.db"
    with api_client(api_settings(tmp_path, db)):
        assert db.is_file()

def test_a_foreign_host_header_is_rejected(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        assert client.get("/api/meta", headers={"host": "evil.example"}).status_code == 400

@pytest.mark.parametrize("exc, status, code", [
    (pipeline.PipelineError("no OpenVSP"), 409, "not_started"),
    (providers.LLMConfigError("bad model"), 409, "not_started"),
    (agent_service.NoChangeError("nothing"), 422, "invalid"),
    (ValueError("bad <b>value</b>"), 422, "invalid"),
    (LLMError("timeout"), 502, "llm_failed"),
    (RuntimeError("secret /etc/path"), 500, "internal")])
def test_errors_map_to_the_envelope(tmp_path, catalog, exc, status, code):
    app = create_app(api_settings(tmp_path, catalog))
    def boom() -> None:
        raise exc
    app.add_api_route("/boom", boom)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom")
    assert response.status_code == status and response.json()["error"] == code
    assert "<b>" not in response.json()["message"]
    if code == "internal":
        assert response.json()["message"] == INTERNAL_MESSAGE

def test_settings_read_the_streamlit_environment_names():
    s = ApiSettings.from_env({"ISR_FORGE_OUTPUTS": "/x/out", "ISR_FORGE_DB": "/x/c.db",
                              "ISR_FORGE_ALLOWED_HOSTS": "127.0.0.1, localhost ,box"})
    assert (s.outputs_root, s.db_path, s.allowed_hosts) == (Path("/x/out"), Path("/x/c.db"),
                                                             ("127.0.0.1", "localhost", "box"))

# tests/test_streamlit_free.py
STREAMLIT_FREE = ["src.api.app"]  # each later task appends its new modules here

@pytest.mark.parametrize("module", STREAMLIT_FREE)
def test_module_never_imports_streamlit(module):
    code = f"import sys, {module}; assert 'streamlit' not in sys.modules"
    assert subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT).returncode == 0
```

- [ ] **Step 3: Run them to verify they fail**

Run: `pytest tests/test_api_app.py tests/test_streamlit_free.py`
Expected: FAIL / ERROR with `ModuleNotFoundError: No module named 'src.api'`.

- [ ] **Step 4: Implement** the `pyproject.toml` extras, `settings.py`, `errors.py`, `app.py` and `routes_meta.py` (`/api/meta`) per the interfaces above.

- [ ] **Step 5: Run them to verify they pass**

Run: `pytest tests/test_api_app.py tests/test_streamlit_free.py`
Expected: all PASS.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml src/api tests/api_helpers.py tests/test_api_app.py tests/test_streamlit_free.py
git commit -m "feat: FastAPI skeleton with settings, error envelope and /api/meta" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 2: Streamlit-free extractions (choices, depth rules, requirements diff, assumption fields)

Behaviour unchanged: each Streamlit module re-imports the moved names under the same names, so every existing test and caller keeps working (decision 7).

**Files:**
- Create: `src/ui/form_choices.py`, `src/ui/depth_rules.py`, `src/ui/requirements_text.py`, `src/ui/assumption_fields.py`
- Modify: `src/ui/plain_labels.py` (add `choice_label`), `src/ui/review_widgets.py:57-61`, `src/ui/requirements_form.py:17-23`, `src/ui/run_depth.py:14-68`, `src/ui/history.py:48-63`, `src/ui/assumptions_panel.py` (`GROUPS`, `GROUP_HELP`), `src/api/routes_meta.py` (depth rows)
- Test: `tests/test_streamlit_free.py` (extend); regression: `tests/test_run_depth.py`, `tests/test_history.py`, `tests/test_ui_requirements.py`, `tests/test_ui.py`, `tests/test_edit_panel.py`, `tests/test_results_summary.py`, `tests/test_assumptions.py`

**Interfaces:**
- Produces:
  - `form_choices`: `AIRFRAMES`, `LAUNCHES`, `LAYOUTS`, `PROPULSION`, `GROUPS` — moved verbatim from `requirements_form.py:17-23`.
  - `plain_labels.choice_label(field: str, value: Any) -> str` — moved verbatim from `review_widgets.py:57-61` (`plain_labels` already owns `AUTO` and `CHOICE_LABELS`).
  - `assumption_fields.ASSUMPTION_GROUPS: Final[dict[str, tuple[tuple[str, str], ...]]]` and `ASSUMPTION_GROUP_HELP: Final[dict[str, str]]` — moved verbatim; `assumptions_panel.GROUPS` / `GROUP_HELP` become these objects.
  - `depth_rules`: `RunDepth`, `QUICK`, `FULL`, `DEPTH_CHOICES`, `DEPTH_LABELS`, `FULL_NO_FLIGHT_LABEL`, `DOCKER_HINT`, `NO_SITL_HINT`, `RESULT_DEPTH_LABELS`, `UNKNOWN_DEPTH_CAPTION`, `stage_flags`, `depth_labels`, `skip_flight_hint`, `depth_flags`, `run_depth_of` — moved verbatim; plus
    - `depth_of_stages(stages: Optional[Mapping[str, bool]]) -> Optional[RunDepth]` (today's `run_depth_of` body; `run_depth_of(view)` returns `depth_of_stages(view.run_stages)`).
    - `DEPTH_IDS: Final[tuple[RunDepth, ...]] = ("quick", "full_no_flight", "full")`
    - `depth_options(aero_available: bool, sitl_available: bool) -> tuple[dict[str, Any], ...]`: one `{"id", "label", "available", "hint"}` per `DEPTH_IDS`; labels `DEPTH_LABELS[QUICK]`, `FULL_NO_FLIGHT_LABEL`, `DEPTH_LABELS[FULL]`; `full_no_flight` available iff aero; `full` iff aero and sitl; hint `DOCKER_HINT` on both full rows when aero is missing, `NO_SITL_HINT` on `full` when only SITL is missing, else `None`.
  - `run_depth.py` keeps the keys and the session-state functions (`depth_widget_values`, `current_stages`, `technical_log_on`, `apply_depth`, `init_depth`) and re-exports every moved name (`# noqa: F401 (re-exported)`).
  - `requirements_text.value_text(field: str, value: Any) -> str` (today's `history._value_text`) and `requirements_diff(old: OperationalRequirements, new: OperationalRequirements) -> tuple[tuple[str, str, str], ...]`; `history` imports both.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_streamlit_free.py`)

```python
STREAMLIT_FREE += ["src.ui.form_choices", "src.ui.depth_rules", "src.ui.requirements_text",
                   "src.ui.assumption_fields", "src.ui.plain_labels"]

def test_streamlit_modules_reuse_the_moved_names():
    from src.ui import (assumption_fields, assumptions_panel, depth_rules, form_choices, history, plain_labels,
                        requirements_form, requirements_text, review_widgets, run_depth)
    assert requirements_form.LAYOUTS is form_choices.LAYOUTS and requirements_form.GROUPS is form_choices.GROUPS
    assert review_widgets.choice_label is plain_labels.choice_label
    assert run_depth.stage_flags is depth_rules.stage_flags and run_depth.run_depth_of is depth_rules.run_depth_of
    assert history.requirements_diff is requirements_text.requirements_diff
    assert assumptions_panel.GROUPS is assumption_fields.ASSUMPTION_GROUPS

def test_depth_options_follow_the_toolchain():
    host = depth_rules.depth_options(False, False)
    assert [(o["id"], o["available"], o["hint"]) for o in host] == [
        ("quick", True, None), ("full_no_flight", False, DOCKER_HINT), ("full", False, DOCKER_HINT)]
    no_sitl = depth_rules.depth_options(True, False)
    assert [(o["available"], o["hint"]) for o in no_sitl[1:]] == [(True, None), (False, NO_SITL_HINT)]
    assert all(o["available"] for o in depth_rules.depth_options(True, True))

def test_depth_of_stages_reads_the_stamp():
    assert depth_rules.depth_of_stages({"aero_cad": True, "sitl": False}) == "full_no_flight"
    assert depth_rules.depth_of_stages(None) is None
```

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_streamlit_free.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.ui.form_choices'`.

- [ ] **Step 3: Move the names** as listed (cut from the Streamlit module, paste into the new module, import back), then switch `routes_meta` to `depth_rules.depth_options(pipeline.aero_cad_available(), pipeline.sitl_available())`.

- [ ] **Step 4: Run the new and the regression tests**

Run: `pytest tests/test_streamlit_free.py tests/test_run_depth.py tests/test_history.py tests/test_ui_requirements.py tests/test_ui.py tests/test_edit_panel.py tests/test_results_summary.py tests/test_assumptions.py tests/test_api_app.py`
Expected: all PASS, with no existing test edited (they are the regression proof).

- [ ] **Step 5: Commit**

```bash
git add src/ui/form_choices.py src/ui/depth_rules.py src/ui/requirements_text.py src/ui/assumption_fields.py \
  src/ui/plain_labels.py src/ui/review_widgets.py src/ui/requirements_form.py src/ui/run_depth.py src/ui/history.py \
  src/ui/assumptions_panel.py src/api/routes_meta.py tests/test_streamlit_free.py
git commit -m "refactor: move form choices, depth rules and requirements diff into Streamlit-free modules" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 3: `/api/schema` and `/api/references`

**Files:**
- Create: `src/api/schema_payload.py`
- Modify: `src/api/routes_meta.py`
- Test: `tests/test_api_schema.py`

**Interfaces:**
- Consumes: `form_choices.*`, `plain_labels.choice_label`, `assumption_fields.*` (Task 2); `presenters.NUMBER_FIELDS`, `FIELD_LABELS`, `FLIGHT_CONTROLLER_NAMES`, `form_defaults`; `requirements.LAYOUT_LABELS`, `WING_MATERIAL_LABELS`; `payload_catalog.payload_choices`, `payload_label`, `payload_spec`; `examples.EXAMPLE_MISSIONS`.
- Produces:
  - `schema_payload.PARSE_MAX_CHARS: Final[int] = 2000` (decision 12; Task 6 imports it).
  - `schema_payload.IMAGES_DIR: Final[Path] = <repo root>/docs/images`.
  - `schema_payload.REFERENCE_IMAGES: Final[dict[str, str]]` — example name → file in `IMAGES_DIR`: `"G1 electric fixed-wing (reference)": "design-g1-electric-tractor-three-view.png"`, `"G1 V-tail pusher fixed-wing (reference)": "design-g1-vtail-pusher-three-view.png"`, `"G2 V-tail pusher quadplane (reference)": "design-g2-vtail-pusher-quadplane-three-view.png"`, `"G1 hand-launched fixed-wing (reference)": "design-g1-hand-launched-three-view.png"`. The other three references have no image (`image_url: null`); none is generated.
  - `schema_payload.reference_id(name: str) -> str`: lowercase, runs of non-`[a-z0-9]` → `-`, stripped of `-` (`"G1 electric fixed-wing (reference)"` → `"g1-electric-fixed-wing-reference"`).
  - `schema_payload.build_schema() -> dict[str, Any]`:
    ```
    {"sections": [{"title": str, "fields": [{"key", "label", "min", "max", "step", "format"}]}],   # NUMBER_FIELDS order
     "choices": {"airframe_topology" | "airframe_layout" | "launch_method" | "propulsion_type" | "group_constraint"
                 | "wing_material" | "flight_controller" | "payload_model": [{"value", "label"}]},
     "payloads": [{"value", "label", "mass_kg", "power_w"}],   # payload_spec datasheet values; null for Custom
     "labels": FIELD_LABELS,
     "defaults": presenters.form_defaults(<first EXAMPLE_MISSIONS value>),
     "assumptions": {"groups": [{"title", "help", "fields": [{"key", "label", "default"}]}],
                     "json_schema": DesignAssumptions.model_json_schema()},
     "fabrication": {"defaults": DEFAULT_FABRICATION.model_dump(mode="json"),
                     "json_schema": FabricationSettings.model_json_schema()},
     "limits": {"description_max_chars": PARSE_MAX_CHARS}}
    ```
    Choice labels: layouts `LAYOUT_LABELS`, wing `WING_MATERIAL_LABELS`, controller `FLIGHT_CONTROLLER_NAMES`, payload `payload_label`, the rest `choice_label(field, value)`. Assumption defaults from `DEFAULT_ASSUMPTIONS`.
  - `schema_payload.build_references() -> list[dict[str, Any]]`: per `EXAMPLE_MISSIONS` item, in order: `{"id", "name", "requirements": presenters.form_defaults(req), "image_url": "/api/references/{id}/image" | None}` (None also when the mapped file is absent on disk).
  - Routes: `GET /api/schema`, `GET /api/references`, `GET /api/references/{ref_id}/image` (`FileResponse`, `image/png`; unknown id or no image → 404 `not_found`; the file comes only from `REFERENCE_IMAGES`, never from the URL).

- [ ] **Step 1: Write the failing tests** (`client`: module fixture `with api_client(api_settings(tmp_path_factory.mktemp("api"), catalog)) as c: yield c`)

```python
def test_schema_sections_mirror_the_form_bounds(client):
    body = client.get("/api/schema").json()
    payload = next(s for s in body["sections"] if s["title"] == "Payload")
    assert payload["fields"][0] == {"key": "payload_mass_kg", "label": FIELD_LABELS["payload_mass_kg"],
                                    "min": 0.01, "max": 200.0, "step": 0.1, "format": "%.4f"}
    assert [s["title"] for s in body["sections"]] == list(NUMBER_FIELDS)

def test_schema_choices_use_the_form_lists_and_words(client):
    choices = client.get("/api/schema").json()["choices"]
    assert [c["value"] for c in choices["airframe_layout"]] == list(form_choices.LAYOUTS)
    assert choices["group_constraint"][1] == {"value": 1, "label": "Group 1"}
    assert [c["value"] for c in choices["propulsion_type"]] == list(form_choices.PROPULSION)

def test_schema_defaults_are_the_forms_first_example(client):
    body = client.get("/api/schema").json()
    first = next(iter(EXAMPLE_MISSIONS.values()))
    assert body["defaults"] == json.loads(json.dumps(presenters.form_defaults(first)))
    assert body["defaults"]["group_constraint"] == "auto"
    assert body["limits"]["description_max_chars"] == 2000

def test_schema_carries_sixteen_assumptions_and_the_kit_defaults(client):
    body = client.get("/api/schema").json()
    keys = [f["key"] for g in body["assumptions"]["groups"] for f in g["fields"]]
    assert len(keys) == 16 and keys[0] == "liion_specific_energy_wh_kg"
    assert body["fabrication"]["defaults"] == DEFAULT_FABRICATION.model_dump(mode="json")

def test_references_are_the_seven_examples(client):
    refs = client.get("/api/references").json()
    assert [r["name"] for r in refs] == list(EXAMPLE_MISSIONS)
    assert refs[0]["id"] == "g1-electric-fixed-wing-reference"
    assert refs[0]["image_url"] == "/api/references/g1-electric-fixed-wing-reference/image"
    assert next(r for r in refs if r["name"].startswith("G3"))["image_url"] is None

def test_reference_image_is_served_and_unknown_is_404(client):
    response = client.get("/api/references/g1-electric-fixed-wing-reference/image")
    assert response.status_code == 200 and response.headers["content-type"] == "image/png"
    assert client.get("/api/references/..%2F..%2Fetc/image").status_code == 404
    assert client.get("/api/references/nope/image").json()["error"] == "not_found"
```

Add `"src.api.schema_payload"` to `STREAMLIT_FREE`.

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_api_schema.py`
Expected: FAIL (404 on `/api/schema`).

- [ ] **Step 3: Implement** `schema_payload.py` and the three routes.

- [ ] **Step 4: Run them to verify they pass**

Run: `pytest tests/test_api_schema.py tests/test_streamlit_free.py`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/api/schema_payload.py src/api/routes_meta.py tests/test_api_schema.py tests/test_streamlit_free.py
git commit -m "feat: /api/schema and /api/references from the form's own lists and examples" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 4: Engine hooks — artifact callback, parse-notes passthrough, fuller `run_summary.json`

All three are behaviour-neutral for the Streamlit app: the defaults keep today's behaviour and the new summary keys are additive.

**Files:**
- Modify: `src/agent/nodes.py` (`AgentContext` :56-64, every `_write` caller, `generate_and_verify_fcs` :208-217, `compile_report` :398-445, `parse_requirements` :87-111)
- Modify: `src/agent/graph.py` (`initial_state`, `run_agent`)
- Modify: `src/ui/agent_service.py` (`_context_args`, `_run_agent`, `run`)
- Test: `tests/test_agent_hooks.py`

**Interfaces:**
- Produces:
  - `nodes.ArtifactCallback = Callable[[str, str], None]` — `(run_id, file_name)`.
  - `AgentContext.on_artifact: Optional[ArtifactCallback] = None` (new last field).
  - `nodes._notify(ctx: AgentContext, state: DesignState, name: str) -> None`: calls `ctx.on_artifact(state["run_id"], name)` when both are set; an exception from the callback is logged (`logger.exception`) and swallowed — a UI hook never fails a run.
  - `nodes._save(ctx: AgentContext, state: DesignState, name: str, payload: BaseModel | list | dict) -> None`: `_write` then `_notify`. Every `_write(...)` in a node becomes `_save(ctx, ...)` (requirements/assumptions/fabrication, sizing, bom, aero, cad, fcs, critic_log, options, run_summary).
  - Files not written by `_write` are announced where they land, only when the file exists: `sitl_report.json` after `pipeline.run_sitl` returns or raises; `viewer.html` after `_build_viewer`; `cost.json` after `_price`.
  - `graph.initial_state(..., assumptions: Sequence[str] = ())` and `graph.run_agent(..., assumptions: Sequence[str] = ())`: the state's `assumptions` starts as `list(assumptions)`.
  - `parse_requirements`, structured path (`req` given): `assumptions = tuple(state.get("assumptions") or ())` instead of `()`, so the notes reach the report and the view.
  - `agent_service.run(..., parse_notes: Sequence[str] = (), on_artifact: Optional[ArtifactCallback] = None) -> AgentRunView` (new trailing parameters); `_context_args(..., on_artifact: Optional[ArtifactCallback] = None)`; `rerun` passes `None`. Non-empty `parse_notes` with a `prompt` raises `ValueError("parse notes go with structured requirements")`.
  - `run_summary.json` gains (decision 3): `"explorer_mode": mode`, `"options_explanation"` (the same string the update returns, or null), `"warnings": run_warnings(state, include_non_convergence=False)`, `"non_convergence": non_convergence_note(state)`, `"validation_errors": state.get("validation_errors", [])`, `"assumption_notes": state.get("assumptions", [])`, `"used_llm": ctx.llm is not None`.

- [ ] **Step 1: Write the failing tests** (`tests/test_agent_hooks.py`; quick depth, no LLM, `catalog` fixture)

```python
def _quick_ctx(root: Path, catalog: Path, **kw) -> AgentContext:
    return AgentContext(llm=None, outputs_root=root, db_path=catalog, with_aero_cad=False, with_sitl=False, **kw)

def test_every_stage_file_is_announced_once_written(tmp_path, catalog):
    seen: list[tuple[str, str]] = []
    state = run_agent(_quick_ctx(tmp_path, catalog, on_artifact=lambda rid, name: seen.append((rid, name))),
                      requirements=G1_ELECTRIC_FW)
    names = [name for _, name in seen]
    assert names[:3] == ["requirements.json", "assumptions.json", "fabrication.json"]
    assert {"sizing.json", "bom.json", "critic_log.json", "run_summary.json"} <= set(names)
    assert {rid for rid, _ in seen} == {state["run_id"]}
    assert all((Path(state["out_dir"]) / name).is_file() for name in names)

def test_a_failing_callback_never_changes_the_run(tmp_path, catalog):
    def boom(run_id: str, name: str) -> None:
        raise RuntimeError("ui hook broke")
    quiet = run_agent(_quick_ctx(tmp_path / "a", catalog), requirements=G1_ELECTRIC_FW)
    loud = run_agent(_quick_ctx(tmp_path / "b", catalog, on_artifact=boom), requirements=G1_ELECTRIC_FW)
    assert run_status(loud) == run_status(quiet) and loud["sizing_results"] == quiet["sizing_results"]

def test_parse_notes_travel_with_a_structured_run(tmp_path, catalog):
    note = "Cruise speed not stated: assumed 22 m/s."
    view = agent_service.run(tmp_path / "o", catalog, False, False, lambda m: None,
                             requirements=G1_ELECTRIC_FW, parse_notes=(note,))
    assert view.assumptions == (note,)
    assert note in (view.out_dir / "design_report.md").read_text()
    assert json.loads((view.out_dir / "run_summary.json").read_text())["assumption_notes"] == [note]

def test_parse_notes_without_requirements_are_refused(tmp_path, catalog):
    with pytest.raises(ValueError, match="parse notes"):
        agent_service.run(tmp_path, catalog, False, False, lambda m: None, prompt="a drone", parse_notes=("x",))

def test_run_summary_carries_what_a_reopened_run_needs(tmp_path, catalog):
    view = agent_service.run(tmp_path / "o", catalog, False, False, lambda m: None, requirements=G1_ELECTRIC_FW)
    summary = json.loads((view.out_dir / "run_summary.json").read_text())
    assert summary["explorer_mode"] == view.explorer_mode
    assert summary["warnings"] == list(view.warnings)
    assert summary["non_convergence"] == view.non_convergence
    assert summary["validation_errors"] == list(view.validation_errors)
    assert summary["options_explanation"] == view.options_explanation and summary["used_llm"] is False
```

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_agent_hooks.py`
Expected: FAIL with `TypeError: AgentContext.__init__() got an unexpected keyword argument 'on_artifact'`.

- [ ] **Step 3: Implement** the hook, the `_save` swap, the parse-notes path and the summary keys as specified.

- [ ] **Step 4: Run the new tests and the engine suites that cover these paths**

Run: `pytest tests/test_agent_hooks.py tests/test_agent.py tests/test_agent_service.py tests/test_agent_outputs.py tests/test_pipeline.py tests/test_ui.py`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agent/nodes.py src/agent/graph.py src/ui/agent_service.py tests/test_agent_hooks.py
git commit -m "feat: artifact callback, parse-notes passthrough and reopen fields in run_summary.json" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 5: Run folder reader (`src/ui/run_folder.py`)

**Files:**
- Create: `src/ui/run_folder.py`
- Modify: `src/ui/chat_panel.py:35` (`CHAT_FILE` imported from `run_folder`)
- Test: `tests/test_run_folder.py`

**Interfaces:**
- Consumes: Task 4's summary keys (absent keys → the `AgentRunView` defaults).
- Produces:
  - `CHAT_FILE: Final[str] = "design_chat.json"` (moved), `ORIGIN_FILE = "origin.json"`, `SUMMARY_FILE = "run_summary.json"`, `REQUIREMENTS_FILE = "requirements.json"`.
  - `RUN_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d{8}T\d{6}Z-[a-z0-9]+(?:-[a-z0-9]+)*$")` (matches `pipeline.new_run_id` plus `create_run_dir`'s `-n`; never a `.first-cad` / `.discarded-cad` sibling).
  - `STATUS_INTERRUPTED: Final[str] = "interrupted"`; `STATUS_RUNNING: Final[str] = "running"`.
  - `FAILED_RUN_MESSAGE: Final[str] = "This run stopped with an internal error; details are in the server log."`
  - `class OriginRecord(BaseModel)` (frozen, `extra="forbid"`): `kind: Literal["form", "description", "rerun"]`; `parent_run_id: Optional[str] = None`.
  - `class UnsupportedRunError(ValueError)` — no readable `requirements.json`, or an FPV record.
  - `run_dir_for(outputs_root: Path, run_id: str) -> Optional[Path]`: the folder iff `RUN_ID_PATTERN` matches, it is a real directory (not a symlink) and its resolved parent is `outputs_root.resolve()`.
  - `rebase_artifact_path(value: str, run_dir: Path) -> str`: relative → `run_dir / value`; absolute containing `run_dir.name` as a component → `run_dir` joined with the parts after its last occurrence; otherwise `run_dir / Path(value).name`.
  - `load_run_view(run_dir: Path) -> AgentRunView`: requirements via `fpv_requirements.load_requirements` (FPV → `UnsupportedRunError`); `assumptions.json`, `fabrication.json`, `sizing.json`, `bom.json`, `aero.json`, `cad.json`, `fcs.json` (path fields rebased), `critic_log.json` (gates = last entry's `"gates"`), `options.json`, `cost.json`; from `run_summary.json`: `status`, `iterations`, `final_overrides` → `sizing_overrides`, `run_stages`, `explorer_note`, `lineage`, `report` → `report_path = run_dir / name`, and Task 4's keys (`explorer_mode`, `options_explanation`, `warnings`, `non_convergence`, `validation_errors`, `assumption_notes` → `assumptions`, `used_llm`). `out_dir = run_dir` as given. No `run_summary.json` → `status = STATUS_INTERRUPTED`; summary status `"failed"` → `STATUS_ERROR` with `message = FAILED_RUN_MESSAGE` (the stored exception text is never shown). An optional file that is missing or fails to parse/validate → that field's default plus `logger.warning`.
  - `read_chat(run_dir: Path) -> tuple[dict[str, Any], ...]`: the `messages` list of `design_chat.json` (the format `chat_panel._save` writes), `()` when absent or unreadable.
  - `read_origin(run_dir: Path) -> Optional[OriginRecord]`; `write_origin(run_dir: Path, origin: OriginRecord) -> None` (temp file + `replace`, like `chat_panel._save`).

- [ ] **Step 1: Write the failing tests** (`_folder(path, requirements=<G1 json>, summary=None) -> Path` is a local helper that writes those two files)

```python
def _normalised(view):  # a JSON round-trip turns tuples inside gate/log/option dicts into lists
    return replace(view, gates=json.loads(json.dumps(view.gates)), critic_log=json.loads(json.dumps(view.critic_log)),
                   options=json.loads(json.dumps(view.options)))

def test_a_reopened_quick_run_equals_the_live_view(tmp_path, catalog):
    live = agent_service.run(tmp_path / "o", catalog, False, False, lambda m: None, requirements=G1_ELECTRIC_FW,
                             parse_notes=("note one",))
    assert _normalised(load_run_view(live.out_dir)) == _normalised(live)

def test_a_folder_without_a_summary_is_interrupted(tmp_path, catalog):
    live = agent_service.run(tmp_path / "o", catalog, False, False, lambda m: None, requirements=G1_ELECTRIC_FW)
    (live.out_dir / "run_summary.json").unlink()
    view = load_run_view(live.out_dir)
    assert view.status == STATUS_INTERRUPTED and view.requirements == G1_ELECTRIC_FW and view.sizing == live.sizing

def test_an_old_folder_without_new_files_still_loads(tmp_path, catalog):
    live = agent_service.run(tmp_path / "o", catalog, False, False, lambda m: None, requirements=G1_ELECTRIC_FW)
    (live.out_dir / "cost.json").unlink()
    summary = json.loads((live.out_dir / "run_summary.json").read_text())
    for key in ("explorer_mode", "warnings", "assumption_notes", "used_llm", "run_stages"):
        summary.pop(key)
    (live.out_dir / "run_summary.json").write_text(json.dumps(summary))
    (live.out_dir / "bom.json").write_text("{not json")
    view = load_run_view(live.out_dir)
    assert (view.cost, view.bom, view.run_stages, view.explorer_mode) == (None, None, None, "none")

def test_a_failed_summary_hides_the_exception_text(tmp_path):
    view = load_run_view(_folder(tmp_path, summary={"run_id": "x", "status": "failed", "error": "KeyError: /secret"}))
    assert (view.status, view.message) == (STATUS_ERROR, FAILED_RUN_MESSAGE)

def test_docker_absolute_paths_are_rebased(tmp_path):
    run = tmp_path / "20261214T115305Z-demo"
    assert rebase_artifact_path("/app/outputs/20261214T115305Z-demo/kit/build_sheet.md", run) == \
        str(run / "kit" / "build_sheet.md")
    assert rebase_artifact_path("sizing.json", run) == str(run / "sizing.json")
    assert rebase_artifact_path("/elsewhere/oml.step", run) == str(run / "oml.step")

def test_fpv_and_empty_folders_are_unsupported(tmp_path):
    with pytest.raises(UnsupportedRunError):
        load_run_view(_folder(tmp_path / "f", requirements=FPV7_SCOUT.model_dump(mode="json")))
    (tmp_path / "e").mkdir()
    with pytest.raises(UnsupportedRunError):
        load_run_view(tmp_path / "e")

def test_run_dir_for_rejects_anything_but_a_run_folder(tmp_path):
    root = tmp_path / "o"
    (root / "20261214T115305Z-demo").mkdir(parents=True)
    (root / "20261214T115305Z-demo.first-cad").mkdir()
    (root / "20261214T115306Z-link").symlink_to(tmp_path)
    assert run_dir_for(root, "20261214T115305Z-demo") == root / "20261214T115305Z-demo"
    for bad in ("20261214T115305Z-demo.first-cad", "20261214T115306Z-link", "..", "debug-roll", "../o/x"):
        assert run_dir_for(root, bad) is None

def test_origin_and_chat_round_trip(tmp_path):
    write_origin(tmp_path, OriginRecord(kind="form", parent_run_id="20261214T115305Z-demo"))
    assert read_origin(tmp_path) == OriginRecord(kind="form", parent_run_id="20261214T115305Z-demo")
    (tmp_path / CHAT_FILE).write_text(json.dumps({"run_id": "r", "messages": [{"role": "designer", "text": "hi"}]}))
    assert read_chat(tmp_path) == ({"role": "designer", "text": "hi"},)
    assert read_origin(tmp_path / "missing") is None and read_chat(tmp_path / "missing") == ()
```

Add `"src.ui.run_folder"` to `STREAMLIT_FREE`.

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_run_folder.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.ui.run_folder'`.

- [ ] **Step 3: Implement** `run_folder.py`; switch `chat_panel` to `from src.ui.run_folder import CHAT_FILE`.

- [ ] **Step 4: Run them, plus the chat tests**

Run: `pytest tests/test_run_folder.py tests/test_design_chat.py tests/test_streamlit_free.py`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/ui/run_folder.py src/ui/chat_panel.py tests/test_run_folder.py tests/test_streamlit_free.py
git commit -m "feat: Streamlit-free run folder reader with origin and chat files" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 6: Parse preview and `POST /api/parse`

**Files:**
- Create: `src/agent/parse_preview.py`, `src/api/limits.py`, `src/api/routes_parse.py`
- Modify: `src/api/app.py` (router, `app.state.parse_limiter`)
- Test: `tests/test_parse_preview.py`, `tests/test_api_parse.py`

**Interfaces:**
- Consumes: `parsing.to_requirements`, `parsing.kg/hours/km/ms/metres/watts`, `prompts.PARSER_SYSTEM`, `requirements_text.value_text` (Task 2), `schema_payload.PARSE_MAX_CHARS` (Task 3); `agent_service.llm_problem()` / `agent_service.make_llm()` called through the module (tests monkeypatch it, as `tests/test_agent_service.py` does).
- Produces:
  - `parse_preview.FPV_PATTERN: Final[re.Pattern[str]] = re.compile(r"\b(fpv|quad ?copters?|multi ?rotors?|cinewhoops?)\b", re.IGNORECASE)` (`quadplane` does not match).
  - `parse_preview.FPV_CLARIFICATION: Final[str] = "FPV quadcopters are not designed here yet. Describe a fixed-wing or VTOL quadplane ISR mission instead."` (decision 12: a clarification, not an error).
  - `@dataclass(frozen=True) class ParsePreview: status: Literal["ok", "clarification"]; fields: Mapping[str, Any]; notes: tuple[str, ...] = (); clarification: Optional[str] = None`.
  - `parse_preview.preview(llm: StructuredLLM, text: str, db_path: Path) -> ParsePreview`: FPV text → clarification without calling the LLM; else `pipeline.ensure_catalog(db_path)`, `llm.parse(PARSER_SYSTEM, text, RequirementsDraft)` (an `LLMError` propagates), `to_requirements(draft, db_path)`. `fields` holds only what the text stated (decision 1):

    | draft field (non-null; `propulsion` only when not `"auto"`) | parse ok: value read from the validated requirements | clarification: value |
    |---|---|---|
    | `mission_name` | `mission_name` | as drafted |
    | `payload_mass` / `payload_power` | `payload_mass_kg` / `payload_power_w` | `kg()` / `watts()` |
    | `payload_model` | `payload_model`, `payload_mass_kg`, `payload_power_w` | omitted |
    | `endurance` | `endurance_hours` | `hours()` |
    | `radius` / `total_range` | `combat_radius_km` | `km(radius)`; `total_range` omitted |
    | `cruise_speed`, `max_stall_speed`, `design_wind` | `cruise_speed_ms`, `max_stall_speed_ms`, `design_wind_ms` | `ms()` |
    | `service_ceiling`, `takeoff_altitude` | `service_ceiling_m`, `takeoff_altitude_m` | `metres()` |
    | `isa_temperature_offset` / `takeoff_air_temperature` | `isa_temperature_offset_c` | offset as drafted; air temperature omitted |
    | `vtol_required` | `airframe_topology`, `runway_available` | omitted |
    | `launch_method` | `launch_method`, `runway_available` | as drafted |
    | `runway_available`, `wing_material`, `airframe_layout`, `flight_controller`, `companion_computer` | same names | as drafted |
    | `propulsion`, `dod_group` | `propulsion_type`, `group_constraint` | as drafted |

    `notes` = `ParseOutcome.assumptions` on success, `()` on clarification. Derived values (radius from a total range, topology from VTOL, ISA offset from an air temperature) appear only when the engine's own conversion ran.
  - `limits.RateLimiter(limit: int, window_s: float, clock: Callable[[], float] = time.monotonic)` with `allow(self) -> bool` (thread-safe sliding window; one global bucket for a single-user app).
  - `limits.PARSE_CALLS_PER_MINUTE: Final[int] = 20`; `limits.MINUTE_S: Final[float] = 60.0`.
  - `POST /api/parse`, body `ParseRequest(text: str = Field(min_length=1, max_length=PARSE_MAX_CHARS))` (extra forbid; blank after strip → 422). Order: rate limit (429 `rate_limited`) → no LLM (409 `not_started`, message `llm_problem()`) → `preview` off the event loop (Task 7 moves it onto the side pool) → `LLMError` → 502.
  - Response `{"status", "fields": {...}, "origins": {field: "chat"}, "chips": [{"field", "label", "text"}], "notes": [str], "clarification": str | None}`: chips in `FIELD_LABELS` order, `label = FIELD_LABELS[field]`, `text = value_text(field, value)`; `fields["mission_name"]`, every note and the clarification pass through `report.inline`.

- [ ] **Step 1: Write the failing tests** (`llm_client`: module fixture with `OPENROUTER_API_KEY` set and `agent_service.make_llm` patched to `lambda: ScriptedLLM(draft=SRS_DRAFT)`)

```python
# tests/test_parse_preview.py
def test_a_full_request_fills_only_the_stated_fields(catalog):
    result = preview(ScriptedLLM(draft=SRS_DRAFT), SRS_PROMPT, catalog)
    assert result.status == "ok"
    assert dict(result.fields) == {"mission_name": "Group 2 VTOL ISR", "payload_mass_kg": 3.5, "endurance_hours": 6.0,
                                   "combat_radius_km": 80.0, "runway_available": False,
                                   "airframe_topology": "quadplane_vtol", "group_constraint": 2}
    assert result.notes[0].startswith("Read from the request:")

def test_a_missing_fact_returns_the_question_and_the_partial_fields(catalog):
    result = preview(ScriptedLLM(draft=SRS_DRAFT.model_copy(update={"endurance": None})), "x", catalog)
    assert result.status == "clarification"
    assert result.clarification == "Please specify the endurance (time on station) for this mission."
    assert dict(result.fields) == {"mission_name": "Group 2 VTOL ISR", "payload_mass_kg": 3.5,
                                   "combat_radius_km": 80.0, "runway_available": False, "group_constraint": 2}
    assert result.notes == ()

def test_an_fpv_request_is_a_clarification_without_an_llm_call(catalog):
    llm = ScriptedLLM()
    result = preview(llm, "Design a 7-inch FPV quad for scouting", catalog)
    assert (result.status, result.clarification, llm.calls) == ("clarification", FPV_CLARIFICATION, [])
    assert preview(ScriptedLLM(draft=SRS_DRAFT), "a VTOL quadplane", catalog).status == "ok"

def test_rate_limiter_allows_limit_per_window():
    now = [0.0]
    limiter = RateLimiter(2, 60.0, clock=lambda: now[0])
    assert [limiter.allow(), limiter.allow(), limiter.allow()] == [True, True, False]
    now[0] = 60.1
    assert limiter.allow() is True

# tests/test_api_parse.py
def test_parse_returns_chips_origins_and_notes(llm_client):
    body = llm_client.post("/api/parse", json={"text": SRS_PROMPT}).json()
    assert body["status"] == "ok" and body["origins"]["endurance_hours"] == "chat"
    assert {"field": "endurance_hours", "label": FIELD_LABELS["endurance_hours"], "text": "6"} in body["chips"]
    assert body["clarification"] is None and body["notes"]

def test_parse_without_an_llm_is_409(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/parse", json={"text": "a drone"})
    assert response.status_code == 409 and response.json()["message"] == agent_service.llm_problem()

def test_parse_caps_the_text_at_2000_characters(llm_client):
    assert llm_client.post("/api/parse", json={"text": "x" * 2001}).status_code == 422
    assert llm_client.post("/api/parse", json={"text": "   "}).status_code == 422

def test_parse_is_rate_limited(llm_client):
    llm_client.app.state.parse_limiter = RateLimiter(1, 60.0)
    assert llm_client.post("/api/parse", json={"text": SRS_PROMPT}).status_code == 200
    assert llm_client.post("/api/parse", json={"text": SRS_PROMPT}).json()["error"] == "rate_limited"

def test_parse_text_is_defanged(llm_client, monkeypatch):
    draft = SRS_DRAFT.model_copy(update={"mission_name": "[x](http://evil) <img src=x>", "endurance": None})
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(draft=draft))
    name = llm_client.post("/api/parse", json={"text": "x"}).json()["fields"]["mission_name"]
    assert name == report.inline("[x](http://evil) <img src=x>") and "<img" not in name

def test_an_llm_failure_is_502(llm_client, monkeypatch):
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(fail_on=(RequirementsDraft,)))
    assert llm_client.post("/api/parse", json={"text": "x"}).json()["error"] == "llm_failed"
```

Add `"src.agent.parse_preview"`, `"src.api.limits"` to `STREAMLIT_FREE`. (Reset the limiter in the `llm_client` fixture per test, or build the client per test, so the rate-limit test does not starve the others.)

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_parse_preview.py tests/test_api_parse.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.agent.parse_preview'`.

- [ ] **Step 3: Implement** `parse_preview.py`, `limits.py`, `routes_parse.py`; register the router and `app.state.parse_limiter = RateLimiter(PARSE_CALLS_PER_MINUTE, MINUTE_S)` in `create_app`.

- [ ] **Step 4: Run them to verify they pass**

Run: `pytest tests/test_parse_preview.py tests/test_api_parse.py tests/test_agent.py tests/test_streamlit_free.py`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agent/parse_preview.py src/api/limits.py src/api/routes_parse.py src/api/app.py \
  tests/test_parse_preview.py tests/test_api_parse.py tests/test_streamlit_free.py
git commit -m "feat: /api/parse fills only stated fields, with caps, rate limit and FPV clarification" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 7: Job manager, step events, SSE formatting

**Files:**
- Create: `src/api/jobs.py`, `src/api/sse.py`
- Modify: `src/ui/progress.py` (`StepUpdate`, `StepTracker.step_update`), `src/api/app.py` (lifespan creates and shuts down the `JobManager`), `src/api/routes_parse.py` (side pool)
- Test: `tests/test_api_jobs.py`; regression `tests/test_progress.py`

**Interfaces:**
- Consumes: `progress.plan_steps`, `StepTracker`; `nodes.ArtifactCallback` (Task 4); `errors.INTERNAL_MESSAGE` (Task 1).
- Produces:
  - `progress.StepUpdate` (frozen dataclass): `step_id: StepId; index: int; total: int; text: str; elapsed_s: float; label: str`, where `label` is exactly today's `on_message` string. `StepTracker.step_update(self, message: str) -> Optional[StepUpdate]`; `on_message` returns `update.label` or `None` (unchanged behaviour).
  - `jobs.EventKind = Literal["queued", "started", "step", "stage", "done", "error"]`; `TERMINAL_KINDS: Final[frozenset[str]] = frozenset({"done", "error"})`.
  - `@dataclass(frozen=True) class JobEvent: seq: int; kind: EventKind; data: Mapping[str, Any]`.
  - `@dataclass(frozen=True) class RunHooks: progress: Callable[[str], None]; on_artifact: ArtifactCallback`.
  - `DesignWork = Callable[[RunHooks], AgentRunView]`.
  - `class Job`: `job_id: str`; `state` property → `Literal["queued", "running", "done", "error"]`; `run_id` property → `Optional[str]`; `events_after(self, seq: int) -> tuple[JobEvent, ...]` (events with `seq > seq`; `-1` gives all); thread-safe.
  - `SIDE_POOL_WORKERS: Final[int] = 2`; `MAX_FINISHED_JOBS: Final[int] = 20`.
  - `class JobManager(side_workers: int = SIDE_POOL_WORKERS, max_finished: int = MAX_FINISHED_JOBS)`:
    - `submit(self, work: DesignWork, steps: tuple[StepId, ...], on_run_folder: Callable[[str], None] = _noop) -> str` — appends `queued {"position": <jobs ahead; 0 when idle>}` and queues the job on the single design worker (`ThreadPoolExecutor(max_workers=1)`).
    - When the worker picks it up: `started {}`, then `StepTracker(steps)` (the clock starts now, not at submit), then `work(hooks)`:
      - `hooks.progress(message)`: `step_update` → `step {"step_id", "index", "total", "label", "text", "elapsed_s", "raw": inline(message)}`; `None` → no event.
      - `hooks.on_artifact(run_id, name)`: sets `job.run_id`; calls `on_run_folder(run_id)` once per job (its exceptions logged and swallowed); emits `stage {"run_id", "name"}`.
      - Return → `done {"run_id": view.run_id, "status": view.status, "message": inline(view.message) or None}`.
      - `PipelineError` / `LLMConfigError` → `error {"error": "not_started", "message": defang(str(exc))}`; any other exception → `logger.exception` and `error {"error": "internal", "message": INTERNAL_MESSAGE}`. The worker goes on to the next job.
    - `get(self, job_id: str) -> Optional[Job]`; finished jobs beyond `max_finished` are dropped oldest first.
    - `active_run_id(self) -> Optional[str]` — the running job's `run_id` (None between jobs).
    - `run_side(self, fn: Callable[[], T]) -> concurrent.futures.Future[T]`.
    - `shutdown(self, wait: bool = False) -> None` (lifespan exit; a running OpenVSP job cannot be cancelled — spec non-goal).
  - `sse.format_sse(event: JobEvent) -> str` → `f"id: {seq}\nevent: {kind}\ndata: {json.dumps(data)}\n\n"`.
  - `sse.HEARTBEAT: Final[str] = ": keep-alive\n\n"`; `POLL_S: Final[float] = 0.25`; `HEARTBEAT_S: Final[float] = 15.0`.
  - `async def sse.job_stream(job: Job, is_disconnected: Callable[[], Awaitable[bool]], poll_s: float = POLL_S, heartbeat_s: float = HEARTBEAT_S) -> AsyncIterator[str]`: yields every event from seq 0 (replay from the start on every connect, decision 5; `Last-Event-ID` is ignored), then new events as they arrive (polling `events_after` every `poll_s`), a heartbeat after `heartbeat_s` idle, and returns right after a terminal event or on disconnect.

- [ ] **Step 1: Write the failing tests** (`tests/test_api_jobs.py`; fake work functions, no engine)

```python
QUICK = plan_steps(False, False, False)  # ("size", "parts", "check", "report")
VIEW = AgentRunView("converged", run_id="r1")

def _wait(job: Job, timeout: float = 10.0) -> tuple[JobEvent, ...]:
    """Poll job.events_after(-1) until a terminal event or the timeout; return all events."""

def test_step_events_come_from_the_step_tracker():
    jobs = JobManager()
    def work(h: RunHooks) -> AgentRunView:
        h.progress("run_sizing (iteration 0, overrides none)")
        h.progress("unmapped line")
        return VIEW
    events = _wait(jobs.get(jobs.submit(work, QUICK)))
    assert [e.kind for e in events] == ["queued", "started", "step", "done"]
    step = events[2].data
    assert (step["step_id"], step["index"], step["total"]) == ("size", 1, 4)
    assert step["label"].startswith("Step 1 of 4: sizing the aircraft · 0:0")
    assert [e.seq for e in events] == [0, 1, 2, 3]

def test_events_replay_identically():
    jobs = JobManager()
    job = jobs.get(jobs.submit(lambda h: VIEW, QUICK))
    _wait(job)
    assert job.events_after(-1) == job.events_after(-1) and job.events_after(1) == job.events_after(-1)[2:]

def test_second_job_waits_in_queue():
    gate, running, peak = threading.Event(), [0], [0]
    def blocking(h: RunHooks) -> AgentRunView:
        running[0] += 1; peak[0] = max(peak[0], running[0]); gate.wait(10); running[0] -= 1
        return VIEW
    jobs = JobManager()
    first, second = jobs.get(jobs.submit(blocking, QUICK)), jobs.get(jobs.submit(blocking, QUICK))
    time.sleep(0.2)
    assert [(e.kind, dict(e.data)) for e in second.events_after(-1)] == [("queued", {"position": 1})]
    assert (first.state, second.state) == ("running", "queued")
    gate.set(); _wait(first); _wait(second)
    assert peak[0] == 1

def test_stage_events_set_the_run_and_call_back_once():
    folders: list[str] = []
    def work(h: RunHooks) -> AgentRunView:
        h.on_artifact("r1", "requirements.json"); h.on_artifact("r1", "sizing.json")
        return VIEW
    jobs = JobManager()
    job = jobs.get(jobs.submit(work, QUICK, on_run_folder=folders.append))
    events = _wait(job)
    assert [e.data["name"] for e in events if e.kind == "stage"] == ["requirements.json", "sizing.json"]
    assert folders == ["r1"] and job.run_id == "r1"

def test_a_pipeline_error_is_not_started():
    def work(h: RunHooks) -> AgentRunView:
        raise pipeline.PipelineError("aero/CAD needs <OpenVSP>")
    jobs = JobManager()
    last = _wait(jobs.get(jobs.submit(work, QUICK)))[-1]
    assert last.kind == "error" and last.data["error"] == "not_started" and "<OpenVSP>" not in last.data["message"]

def test_unexpected_exception_is_generic_and_the_worker_survives():
    def bad(h: RunHooks) -> AgentRunView:
        raise KeyError("/secret/path")
    jobs = JobManager()
    first, second = jobs.get(jobs.submit(bad, QUICK)), jobs.get(jobs.submit(lambda h: VIEW, QUICK))
    assert dict(_wait(first)[-1].data) == {"error": "internal", "message": INTERNAL_MESSAGE}
    assert _wait(second)[-1].kind == "done"

def test_finished_jobs_are_bounded():
    jobs = JobManager(max_finished=2)
    ids = [jobs.submit(lambda h: VIEW, QUICK) for _ in range(3)]
    _wait(jobs.get(ids[2]))
    assert jobs.get(ids[0]) is None and jobs.get(ids[2]) is not None

def test_format_sse_is_one_event_block():
    assert format_sse(JobEvent(3, "stage", {"run_id": "r", "name": "bom.json"})) == \
        'id: 3\nevent: stage\ndata: {"run_id": "r", "name": "bom.json"}\n\n'

def test_step_update_matches_on_message():
    a, b = StepTracker(QUICK, clock=lambda: 0.0), StepTracker(QUICK, clock=lambda: 0.0)
    line = "match_cots: selecting catalog components"
    update = a.step_update(line)
    assert update.label == b.on_message(line) and update.step_id == "parts"
```

Add `"src.api.jobs"`, `"src.api.sse"` to `STREAMLIT_FREE`.

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_api_jobs.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.api.jobs'`.

- [ ] **Step 3: Implement** `StepUpdate`/`step_update`, `jobs.py`, `sse.py`; create `app.state.jobs = JobManager()` in the lifespan after catalog seeding (so no worker starts before the catalog exists), `shutdown()` on exit; run `preview` in `/api/parse` via `await asyncio.wrap_future(app.state.jobs.run_side(...))`.

- [ ] **Step 4: Run them to verify they pass**

Run: `pytest tests/test_api_jobs.py tests/test_progress.py tests/test_api_parse.py tests/test_streamlit_free.py`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/api/jobs.py src/api/sse.py src/ui/progress.py src/api/app.py src/api/routes_parse.py \
  tests/test_api_jobs.py tests/test_streamlit_free.py
git commit -m "feat: single design worker with replayable step and stage events" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 8: Start a run and stream it (`POST /api/runs`, `GET /api/jobs/{id}/events`)

**Files:**
- Create: `src/api/run_service.py`, `src/api/routes_runs.py` (these two routes)
- Modify: `src/api/app.py` (router; `runner` default)
- Test: `tests/test_api_runs.py`, `tests/test_api_runs_docker.py`

**Interfaces:**
- Consumes: `JobManager.submit`, `RunHooks`, `job_stream` (Task 7); `agent_service.run(..., parse_notes, on_artifact)` (Task 4); `run_folder.OriginRecord`, `write_origin`, `RUN_ID_PATTERN` (Task 5); `depth_rules.depth_flags`, `DOCKER_HINT`, `NO_SITL_HINT` (Task 2); `presenters.parse_form`; `parse_preview.FPV_CLARIFICATION` (Task 6); `fpv_requirements.FPV_QUAD`.
- Produces:
  - `run_service.PARSE_NOTES_MAX: Final[int] = 20`; `PARSE_NOTE_MAX_CHARS: Final[int] = 500`.
  - `class RunRequest(BaseModel)` (extra forbid): `requirements: dict[str, Any]` (the sheet's raw values, exactly what the Streamlit form holds: `"auto"` group, filled hand-launch limits); `depth: RunDepth`; `design_assumptions: Optional[DesignAssumptions] = None`; `fabrication: Optional[FabricationSettings] = None`; `parse_notes: list[Annotated[str, StringConstraints(max_length=PARSE_NOTE_MAX_CHARS)]] = Field(default_factory=list, max_length=PARSE_NOTES_MAX)`; `source: Literal["form", "description"] = "form"`; `parent_run_id: Optional[str] = Field(default=None, pattern=RUN_ID_PATTERN.pattern)`.
  - `@dataclass(frozen=True) class RunSpec: requirements: OperationalRequirements; with_aero_cad: bool; with_sitl: bool; design_assumptions: Optional[DesignAssumptions]; fabrication: Optional[FabricationSettings]; parse_notes: tuple[str, ...]; origin: OriginRecord`.
  - `class ClarificationNeeded(Exception)` with `.message: str`.
  - `build_spec(request: RunRequest, aero_available: bool, sitl_available: bool) -> RunSpec`: `requirements.get("airframe_topology") == FPV_QUAD` → `ClarificationNeeded(FPV_CLARIFICATION)`; `parse_form` errors → `ApiError(422, "invalid", "The mission sheet has invalid values.", errors)`; a depth whose `depth_flags` needs a missing toolchain → `PipelineError(DOCKER_HINT)` or `PipelineError(NO_SITL_HINT)` (409, before anything is queued or written); notes through `report.inline`; `origin = OriginRecord(kind=request.source, parent_run_id=request.parent_run_id)`.
  - `run_design(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView`: `agent_service.run(settings.outputs_root, settings.db_path, spec.with_aero_cad, spec.with_sitl, hooks.progress, requirements=..., design_assumptions=..., fabrication=..., parse_notes=spec.parse_notes, on_artifact=hooks.on_artifact)`.
  - `app.DesignRunner = Callable[[RunSpec, ApiSettings, RunHooks], AgentRunView]`; default `run_service.run_design`.
  - `POST /api/runs` → 202 `{"job_id": str, "clarification": null}` (submitted with `steps = plan_steps(False, with_aero_cad, with_sitl)` and `on_run_folder = lambda rid: write_origin(outputs_root / rid, spec.origin)`, so even an interrupted run keeps its origin), or 200 `{"job_id": null, "clarification": FPV_CLARIFICATION}`.
  - `GET /api/jobs/{job_id}/events` → `StreamingResponse(job_stream(job, request.is_disconnected), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})`; unknown job → 404 `not_found`.

- [ ] **Step 1: Write the failing tests** (`tests/test_api_runs.py`; real quick-depth runs on the host)

```python
def _events(client, job_id: str) -> list[tuple[str, dict]]:
    """Read the SSE stream with client.stream("GET", f"/api/jobs/{job_id}/events") until it closes;
    return (event, json data) pairs, skipping heartbeats."""

def _start(client, **extra) -> str:
    return client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick",
                                          **extra}).json()["job_id"]

def test_a_quick_run_streams_steps_stages_and_done(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        start = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick"})
        assert start.status_code == 202
        events = _events(client, start.json()["job_id"])
    kinds = [k for k, _ in events]
    assert kinds[:2] == ["queued", "started"] and kinds[-1] == "done"
    steps = [d for k, d in events if k == "step"]
    assert steps[0]["step_id"] == "size" and {s["total"] for s in steps} == {4}
    stages = [d["name"] for k, d in events if k == "stage"]
    assert stages[0] == "requirements.json" and "sizing.json" in stages
    done = events[-1][1]
    assert done["status"] in ("converged", "not_converged")
    run_dir = tmp_path / "outputs" / done["run_id"]
    assert json.loads((run_dir / "origin.json").read_text()) == {"kind": "form", "parent_run_id": None}

def test_reconnect_replays_from_the_start(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        job_id = _start(client)
        assert _events(client, job_id) == _events(client, job_id)

def test_parse_notes_and_origin_travel_with_the_run(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        job_id = _start(client, parse_notes=["Cruise speed assumed."], source="description")
        run_id = _events(client, job_id)[-1][1]["run_id"]
    run_dir = tmp_path / "outputs" / run_id
    assert json.loads((run_dir / "run_summary.json").read_text())["assumption_notes"] == ["Cruise speed assumed."]
    assert json.loads((run_dir / "origin.json").read_text())["kind"] == "description"

def test_invalid_sheet_values_are_422_with_form_labels(tmp_path, catalog):
    bad = {**form_defaults(G1_ELECTRIC_FW), "endurance_hours": 99.0}
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": bad, "depth": "quick"})
    assert response.status_code == 422
    assert response.json()["field_errors"][0].startswith(FIELD_LABELS["endurance_hours"])

def test_full_depth_without_openvsp_is_409_before_a_folder_exists(tmp_path, catalog, monkeypatch):
    monkeypatch.setattr(pipeline, "aero_cad_available", lambda: False)
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "full"})
    assert (response.status_code, response.json()["error"], response.json()["message"]) == \
        (409, "not_started", DOCKER_HINT)
    assert not any((tmp_path / "outputs").glob("*"))

def test_an_fpv_request_comes_back_as_a_clarification(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": {"airframe_topology": "fpv_quad"}, "depth": "quick"})
    assert response.status_code == 200 and response.json() == {"job_id": None, "clarification": FPV_CLARIFICATION}

def test_too_many_parse_notes_are_422(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick",
                                                  "parse_notes": ["n"] * 21})
    assert response.status_code == 422

def test_unknown_job_is_404(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        assert client.get("/api/jobs/nope/events").status_code == 404
```

```python
# tests/test_api_runs_docker.py (reuses _events from tests/test_api_runs.py via tests/api_helpers.py)
@pytest.mark.docker
@pytest.mark.skipif(not pipeline.aero_cad_available(), reason="needs the Docker image (OpenVSP)")
def test_a_full_run_streams_the_aero_and_flight_stages(tmp_path, catalog):
    depth = "full" if pipeline.sitl_available() else "full_no_flight"
    with api_client(api_settings(tmp_path, catalog)) as client:
        start = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": depth})
        events = _events(client, start.json()["job_id"])
    stages = {d["name"] for k, d in events if k == "stage"}
    assert {"aero.json", "cad.json", "viewer.html"} <= stages
    steps = [d for k, d in events if k == "step"]
    assert {s["total"] for s in steps} == {6 if depth == "full" else 5}
    if depth == "full":
        assert "sitl_report.json" in stages and any(s["step_id"] == "flight" for s in steps)
```

(Move `_events` into `tests/api_helpers.py` so both files share it.)

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_api_runs.py`
Expected: FAIL (404 on `POST /api/runs`).

- [ ] **Step 3: Implement** `run_service.py` and the two routes; default `runner` in `create_app`.

- [ ] **Step 4: Run the host tests**

Run: `pytest tests/test_api_runs.py tests/test_api_jobs.py tests/test_streamlit_free.py tests/test_api_runs_docker.py`
Expected: all PASS; `test_api_runs_docker.py` is SKIPPED on the host.

- [ ] **Step 5: Run the full-depth check in Docker** (the image has no `api` extra until Phase 6, so install the two packages into the throwaway container)

Run: `docker run --rm --user root -v "$PWD":/app -w /app isr-forge:latest sh -c 'pip install -q --root-user-action=ignore "fastapi>=0.115" "httpx>=0.27" && runuser -u forge -- env PATH="$PATH" python -m pytest -q -p no:cacheprovider tests/test_api_runs_docker.py tests/test_api_runs.py'`
Expected: all PASS (the full run takes minutes).

- [ ] **Step 6: Commit**

```bash
git add src/api/run_service.py src/api/routes_runs.py src/api/app.py tests/api_helpers.py \
  tests/test_api_runs.py tests/test_api_runs_docker.py
git commit -m "feat: POST /api/runs queues on the design worker; SSE stream replays steps and stages" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 9: History listing (`GET /api/runs`)

**Files:**
- Create: `src/ui/run_index.py`
- Modify: `src/api/routes_runs.py`
- Test: `tests/test_run_index.py`

**Interfaces:**
- Consumes: `run_folder.RUN_ID_PATTERN`, `SUMMARY_FILE`, `REQUIREMENTS_FILE`, `STATUS_INTERRUPTED`, `STATUS_RUNNING` (Task 5); `depth_rules.depth_of_stages` (Task 2); `pipeline.FIRST_CAD_SUFFIX`, `DISCARDED_CAD_SUFFIX`; `results_summary.VERDICT_LABELS`; `JobManager.active_run_id` (Task 7).
- Produces:
  - `run_index.RUNS_PAGE_SIZE: Final[int] = 50` (decision 8).
  - `run_index.STATUS_LABELS: Final[dict[str, str]] = {"converged": VERDICT_LABELS["works"], "converged_sitl_failed": VERDICT_LABELS["flight_test_failed"], "not_converged": VERDICT_LABELS["does_not_close"], "failed": VERDICT_LABELS["error"], "interrupted": "Interrupted", "running": "Running"}` (the opened run shows the full verdict).
  - `@dataclass(frozen=True) class RunListItem: run_id: str; mission_name: str; created_utc: Optional[str]; status: str; status_label: str; depth: Optional[RunDepth]; iterations: Optional[int]; parent_run_id: Optional[str]; change_label: Optional[str]` with `to_json(self) -> dict[str, Any]`.
  - `@dataclass(frozen=True) class RunPage: items: tuple[RunListItem, ...]; page: int; page_size: int; total: int; has_more: bool`.
  - `list_runs(outputs_root: Path, page: int = 1, page_size: int = RUNS_PAGE_SIZE, active_run_id: Optional[str] = None) -> RunPage`: candidates are real directories whose name matches `RUN_ID_PATTERN` (CAD re-run siblings are also skipped explicitly by suffix) and that hold `requirements.json`, sorted by name descending (the UTC stamp prefix makes that newest first). Reads only `requirements.json` (`mission_name` through `report.inline`; an FPV record is skipped) and `run_summary.json` (`status`, `iterations`, `run_stages` → depth, `lineage.parent_run_id`, `lineage.change_set.label` through `inline`). No summary → `STATUS_RUNNING` when `run_id == active_run_id`, else `STATUS_INTERRUPTED`. `created_utc` is the stamp as ISO 8601 (`"2026-12-14T11:53:05Z"`). Unreadable or invalid JSON → the folder is skipped with `logger.warning`. Pages are 1-based; a page past the end has no items.
  - `GET /api/runs?page=1` → `{"items": [...], "page", "page_size", "total", "has_more"}`; `page < 1` → 422.

- [ ] **Step 1: Write the failing tests** (`_write_run(root, run_id, *, name="Demo", summary={"status": "converged"}, requirements=None) -> Path` writes `requirements.json` (G1 with `mission_name=name` unless given) and, unless `summary is None`, `run_summary.json`)

```python
def test_runs_are_newest_first_from_summary_and_requirements(tmp_path):
    _write_run(tmp_path, "20261213T035849Z-a", summary={"status": "converged", "iterations": 1,
                                                       "run_stages": {"aero_cad": False, "sitl": False}})
    _write_run(tmp_path, "20261214T115305Z-b", summary={"status": "not_converged", "iterations": 8,
                                                       "run_stages": {"aero_cad": True, "sitl": True}})
    page = list_runs(tmp_path)
    assert [i.run_id for i in page.items] == ["20261214T115305Z-b", "20261213T035849Z-a"]
    assert (page.items[0].status_label, page.items[0].depth, page.items[0].iterations) == ("Does not close", "full", 8)
    assert page.items[1].created_utc == "2026-12-13T03:58:49Z" and (page.total, page.has_more) == (2, False)

def test_a_folder_without_summary_is_interrupted_or_running(tmp_path):
    _write_run(tmp_path, "20261214T115305Z-b", summary=None)
    assert list_runs(tmp_path).items[0].status == "interrupted"
    assert list_runs(tmp_path, active_run_id="20261214T115305Z-b").items[0].status == "running"

def test_cad_rerun_siblings_and_non_run_folders_are_skipped(tmp_path):
    _write_run(tmp_path, "20261214T115305Z-b")
    for suffix in (pipeline.FIRST_CAD_SUFFIX, pipeline.DISCARDED_CAD_SUFFIX):
        shutil.copytree(tmp_path / "20261214T115305Z-b", tmp_path / f"20261214T115305Z-b{suffix}")
    (tmp_path / "debug-roll").mkdir()
    (tmp_path / "20261214T115306Z-empty").mkdir()
    _write_run(tmp_path, "20261214T115307Z-fpv", requirements=FPV7_SCOUT.model_dump(mode="json"))
    assert [i.run_id for i in list_runs(tmp_path).items] == ["20261214T115305Z-b"]

def test_a_corrupt_folder_is_skipped_not_fatal(tmp_path):
    _write_run(tmp_path, "20261214T115305Z-b")
    _write_run(tmp_path, "20261214T115306Z-c")
    (tmp_path / "20261214T115306Z-c" / "run_summary.json").write_text("{oops")
    assert [i.run_id for i in list_runs(tmp_path).items] == ["20261214T115305Z-b"]

def test_pages_hold_fifty(tmp_path):
    for n in range(51):
        _write_run(tmp_path, f"20261214T{n:06d}Z-r")
    first, second = list_runs(tmp_path), list_runs(tmp_path, page=2)
    assert (len(first.items), first.has_more, len(second.items), second.has_more, first.total) == (50, True, 1, False, 51)

def test_lineage_and_mission_names_are_inlined(tmp_path):
    _write_run(tmp_path, "20261214T115305Z-b", name="[x](http://evil)\nsecond line",
               summary={"status": "converged", "lineage": {"parent_run_id": "20261213T035849Z-a",
                        "change_source": "chat", "change_set": {"label": "Longer <b>wing</b>"}}})
    item = list_runs(tmp_path).items[0]
    assert item.mission_name == report.inline("[x](http://evil)\nsecond line")
    assert item.parent_run_id == "20261213T035849Z-a" and "<b>" not in item.change_label

def test_the_endpoint_pages_and_validates(tmp_path, catalog):
    settings = api_settings(tmp_path, catalog)
    _write_run(settings.outputs_root, "20261214T115305Z-b")
    with api_client(settings) as client:
        body = client.get("/api/runs").json()
        assert body["items"][0]["run_id"] == "20261214T115305Z-b" and body["page_size"] == 50
        assert client.get("/api/runs?page=0").status_code == 422
```

Add `"src.ui.run_index"` to `STREAMLIT_FREE`.

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_run_index.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.ui.run_index'`.

- [ ] **Step 3: Implement** `run_index.py` and the route (passing `app.state.jobs.active_run_id()`).

- [ ] **Step 4: Run them to verify they pass**

Run: `pytest tests/test_run_index.py tests/test_streamlit_free.py`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/ui/run_index.py src/api/routes_runs.py tests/test_run_index.py tests/test_streamlit_free.py
git commit -m "feat: GET /api/runs lists run folders newest first, 50 per page" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 10: Run JSON, safe files and the viewer

**Files:**
- Create: `src/api/tables.py`, `src/api/run_detail.py`
- Modify: `src/ui/run_files.py` (add `resolve_download`), `src/api/routes_runs.py`
- Test: `tests/test_api_run_detail.py`

**Interfaces:**
- Consumes: `run_folder.load_run_view`, `read_origin`, `read_chat`, `run_dir_for`, `UnsupportedRunError`, `STATUS_RUNNING` (Task 5); `depth_rules.run_depth_of` (Task 2); `JobManager.active_run_id` (Task 7); `design_archive.design_record`; presenters `sizing_summary`, `phase_rows`, `propulsion_match_rows`, `bom_rows`, `aero_rows`, `cad_rows`, `kit_summary`, `gate_rows`, `fcs_rows`, `payload_summary`, `avionics_summary`, `experimental_banner`; `cost_presenters.cost_summary_rows`, `cost_detail_rows`, `cost_footnote`, `GROUP_LABELS`; `results_summary.verdict`, `VERDICT_LABELS`, `weight_text`, `time_on_station_text`, `parts_cost_text`, `checks_line`, `asked_got_rows`; `run_files.downloadable_files`, `read_report`; `viewer.build.VIEWER_FILE`, `SITL_REPORT_FILE`, `load_trace`, `ViewerError`.
- Produces:
  - `tables.cell_text(value: Any) -> str`: `None` → `""`, `bool` → `"yes"`/`"no"`, `int` → `str`, `float` → `format(v, ".15g")` (the presenters already rounded; this only prints), `str` unchanged.
  - `tables.table(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]` → `{"columns": [keys of the first row], "rows": [[cell_text(...)]]}`; `{"columns": [], "rows": []}` for no rows.
  - `tables.pairs(rows: Sequence[tuple[str, str]], columns: tuple[str, str] = ("Item", "Value")) -> dict[str, Any]`.
  - `run_files.resolve_download(out_dir: Path, relative: str) -> Optional[Path]`: the file iff `relative` equals the run-folder-relative POSIX path of one of `downloadable_files(out_dir)` (a whitelist by equality, so `..`, absolute paths, symlinks and unlisted types never resolve).
  - `run_detail.SUMMARY_STATUSES: Final[frozenset[str]] = frozenset({"converged", "not_converged", "converged_sitl_failed"})` — the statuses that get the verdict block.
  - `run_detail.run_detail(view: AgentRunView, origin: Optional[OriginRecord], chat: tuple[dict[str, Any], ...]) -> dict[str, Any]`:
    ```
    {"run_id", "status", "message": inline | None, "depth": RunDepth | None,
     "origin": OriginRecord json | None,
     "chat": [{"role", "text": defang(text)}],                      # full messages stay on disk for Phase 5
     "record": design_record(view).model_dump(mode="json"),          # DesignRecord (decisions 3 and 9)
     "summary": None | {"verdict": {"kind", "label", "sentence", "bullets", "fixes"},
                        "weight", "time_on_station", "parts_cost", "checks", "asked_got": table},
     "tables": {"sizing": pairs, "phases": table, "propulsion": table, "bom": table, "aero": table, "cad": pairs,
                "gates": table, "fcs": table, "cost_summary": table, "cost_detail": table},  # None when the input is None
     "texts": {"experimental_banner", "kit_summary", "cost_footnote", "payload_summary", "avionics_summary",
               "non_convergence", "warnings": [inline], "assumptions": [inline]},
     "report_markdown": read_report(out_dir, report_path) | None,  # the client renders it with raw HTML off
     "files": [{"path": relative POSIX, "name", "size_bytes", "url": "/api/runs/{id}/files/{path}"}],
     "viewer_url": "/api/runs/{id}/viewer" | None,                   # None unless viewer.html is a plain file
     "charts": {"flight_trace": load_trace(out_dir)[0] | None,       # raw arrays only (decision 9)
                "sitl_attempts": the "attempts" list of sitl_report.json | None,
                "mass_budget": [{"item", "mass_kg"}] | None,         # empty_mass_breakdown items, then
                                                                     # "payload", "battery", "fuel" as stored
                "mtow_kg": sizing.mtow_kg | None,
                "cost_by_group": [{"group", "label": GROUP_LABELS[group],
                                   "lines": [{"label", "low_usd", "high_usd"}]}] | None}}   # GROUP_LABELS order
    ```
    Chart values are copied, never summed or derived (no group totals: each group's subtotal text is in `tables.cost_summary`). A `ViewerError` or unreadable `sitl_report.json` → that chart `None` plus `logger.warning`.
  - `GET /api/runs/{run_id}` → `run_detail(...)` with `status` overridden to `STATUS_RUNNING` when the folder is the active job's run; unknown or invalid id, or `UnsupportedRunError` → 404 `not_found`.
  - `GET /api/runs/{run_id}/files/{path:path}` → `FileResponse` with `Content-Disposition: attachment; filename="<name>"`, `X-Content-Type-Options: nosniff`, media type `.json` `application/json`, `.md` `text/markdown; charset=utf-8`, `.pdf` `application/pdf`, else `application/octet-stream`; anything `resolve_download` rejects → 404.
  - `GET /api/runs/{run_id}/viewer` → `viewer.html` as `text/html; charset=utf-8` with `VIEWER_HEADERS = {"Content-Security-Policy": "sandbox allow-scripts; frame-ancestors 'self'", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}` (decision 10: an opaque origin even when opened directly; the iframe's own `sandbox="allow-scripts"` comes in Phase 4); missing or symlinked → 404.

- [ ] **Step 1: Write the failing tests** (`quick_run`: module fixture that starts one quick G1 run through the API, waits for `done`, and yields `(client, run_id, run_dir)` with the client still open)

```python
def test_cell_text_only_prints():
    assert [cell_text(v) for v in (None, True, 3, 0.123, 1234.0, 2.5e-05, "x")] == \
        ["", "yes", "3", "0.123", "1234", "2.5e-05", "x"]

def test_run_json_matches_the_folder(quick_run):
    client, run_id, run_dir = quick_run
    body = client.get(f"/api/runs/{run_id}").json()
    view = load_run_view(run_dir)
    assert body["record"]["sizing"] == json.loads((run_dir / "sizing.json").read_text())
    assert body["tables"]["bom"] == table(bom_rows(view.bom, view.cost))
    assert body["tables"]["sizing"] == pairs(sizing_summary(view.sizing))
    assert body["summary"]["verdict"]["label"] == VERDICT_LABELS[verdict(view).kind]
    assert body["summary"]["weight"] == weight_text(view) and body["depth"] == "quick"
    assert body["tables"]["aero"] is None and body["viewer_url"] is None  # quick: no aero/CAD
    assert body["origin"] == {"kind": "form", "parent_run_id": None}

def test_charts_copy_engine_values(quick_run):
    client, run_id, run_dir = quick_run
    charts = client.get(f"/api/runs/{run_id}").json()["charts"]
    sizing = json.loads((run_dir / "sizing.json").read_text())
    assert charts["mtow_kg"] == sizing["mtow_kg"]
    assert {r["item"]: r["mass_kg"] for r in charts["mass_budget"]} == {
        **sizing["empty_mass_breakdown"], "payload": sizing["payload_mass_kg"],
        "battery": sizing["battery_mass_kg"], "fuel": sizing["fuel_mass_kg"]}
    cost = json.loads((run_dir / "cost.json").read_text())
    lines = [line for group in charts["cost_by_group"] for line in group["lines"]]
    assert [(l["low_usd"], l["high_usd"]) for l in lines] == \
        [(c["cost_low_usd"], c["cost_high_usd"]) for g in GROUP_LABELS for c in cost["lines"] if c["group"] == g]
    assert charts["flight_trace"] is None and charts["sitl_attempts"] is None

def test_files_listed_are_downloadable(quick_run):
    client, run_id, run_dir = quick_run
    files = client.get(f"/api/runs/{run_id}").json()["files"]
    root = run_dir.resolve()
    assert {f["path"] for f in files} == {p.relative_to(root).as_posix() for p in downloadable_files(run_dir)}
    response = client.get(files[0]["url"])
    assert response.status_code == 200 and response.headers["content-disposition"].startswith("attachment")
    assert response.headers["x-content-type-options"] == "nosniff"

def test_file_paths_outside_the_whitelist_are_404(quick_run, tmp_path):
    client, run_id, run_dir = quick_run
    (tmp_path / "secret.json").write_text("{}")
    (run_dir / "planted.json").symlink_to(tmp_path / "secret.json")
    for path in ("../../secret.json", "%2e%2e/%2e%2e/secret.json", "/etc/passwd", "planted.json",
                 "assumptions.json/../requirements.json", "design.zip"):
        assert client.get(f"/api/runs/{run_id}/files/{path}").status_code == 404
    for bad_id in ("..", f"{run_id}.first-cad", "debug-roll"):
        assert client.get(f"/api/runs/{bad_id}").status_code == 404
    (run_dir / "planted.json").unlink()

def test_the_viewer_is_sandboxed(quick_run):
    client, run_id, run_dir = quick_run
    (run_dir / "viewer.html").write_text("<html><script>1</script></html>")
    response = client.get(f"/api/runs/{run_id}/viewer")
    assert response.headers["content-security-policy"] == "sandbox allow-scripts; frame-ancestors 'self'"
    assert response.headers["content-type"].startswith("text/html")
    assert client.get(f"/api/runs/{run_id}").json()["viewer_url"] == f"/api/runs/{run_id}/viewer"
    (run_dir / "viewer.html").unlink()

def test_an_interrupted_run_opens_without_a_verdict(quick_run):
    client, run_id, run_dir = quick_run
    copy = run_dir.parent / "20261214T000000Z-copy"
    shutil.copytree(run_dir, copy)
    (copy / "run_summary.json").unlink()
    body = client.get("/api/runs/20261214T000000Z-copy").json()
    assert body["status"] == "interrupted" and body["summary"] is None and body["tables"]["sizing"] is not None
```

Add `"src.api.run_detail"`, `"src.api.tables"` to `STREAMLIT_FREE`.

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_api_run_detail.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.api.tables'`.

- [ ] **Step 3: Implement** `tables.py`, `resolve_download`, `run_detail.py` and the three routes.

- [ ] **Step 4: Run them to verify they pass**

Run: `pytest tests/test_api_run_detail.py tests/test_ui.py tests/test_streamlit_free.py`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/api/tables.py src/api/run_detail.py src/ui/run_files.py src/api/routes_runs.py \
  tests/test_api_run_detail.py tests/test_streamlit_free.py
git commit -m "feat: run JSON with presenter rows and raw chart arrays; safe file and sandboxed viewer serving" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 11: Phase gate

No new code. Proves the acceptance line "its unit/API tests pass; the existing engine and Streamlit suites still pass".

- [ ] **Step 1: Whole host suite**

Run: `pytest tests`
Expected: no failures (Docker-only tests skipped as before).

- [ ] **Step 2: Whole Docker suite with the API packages**

Run: `docker run --rm --user root -v "$PWD":/app -w /app isr-forge:latest sh -c 'pip install -q --root-user-action=ignore "fastapi>=0.115" "httpx>=0.27" && runuser -u forge -- env PATH="$PATH" python -m pytest -q -p no:cacheprovider tests'`
Expected: no failures.

- [ ] **Step 3: Smoke-start the server**

Run: `/Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m src.api.server --host 127.0.0.1 --port 8090` in the background, then `curl -s http://127.0.0.1:8090/api/meta`, then stop the server with Ctrl-C (SIGINT) and check it exits.
Expected: a JSON body with `"llm"`, `"toolchain"` and three `"depths"`.

- [ ] **Step 4: Commit only if a step forced a fix** (same trailer lines).

---

## Self-review

**1. Spec coverage.** meta (T1); schema with bounds, choices, labels, layout labels, assumptions and fabrication (T3); references (T3); parse with chips, origins and clarification, no run folder (T6, decision 1); runs → job id (T8); SSE step events from `StepTracker` and `stage` events from the artifact callback, queued state, replay (T4, T7, T8, decisions 2 and 5); runs list 50 per page from summary + requirements, interrupted, CAD-suffix skip (T9, decisions 5 and 8); run JSON = DesignRecord + presenter rows + raw chart arrays (T10, decision 9); safe files and sandboxed viewer (T10, decision 10); Streamlit-free extractions with re-imports (T2, decision 7); `origin.json` (T5, T8, decision 8); reopen fields in `run_summary.json` and the reader Phase 5 needs (T4, T5, decision 3); parse-notes passthrough (T4, T8, decision 4); catalog seeded before any worker (T1, T7, decision 12); FPV → clarification (T6, T8, decision 12); 2,000-character cap and per-minute limit on `/parse` (T6, decision 12); no-LLM meta (T1, decision 6); error mapping (T1); single design worker (T7); `api` extra and the uvicorn entry (T1). Deferred by the brief: chat, explore and rerun endpoints and `/chat`'s cap (Phase 5); Docker/compose (Phase 6); the viewer postMessage add-on (Phase 4).

**2. Step scan.** Every code step names files, signatures and pinned values; no step carries a function body. Test helpers (`_events`, `_wait`, `_start`, `_write_run`, `_folder`, the `quick_run`/`llm_client`/`client` fixtures) are named with their contracts.

**3. Type consistency.** `RunHooks` and `DesignWork` (T7) are what `run_service.run_design` (T8) consumes; `ArtifactCallback` (T4) types `RunHooks.on_artifact`; `OriginRecord` (T5) is written in T8 and read in T10; `RUN_ID_PATTERN` (T5) validates `parent_run_id` (T8), the listing (T9) and `run_dir_for` (T10); `depth_of_stages` (T2) backs `run_depth_of` (T5, T10) and the listing (T9); `PARSE_MAX_CHARS` (T3) caps T6; `STATUS_INTERRUPTED`/`STATUS_RUNNING` (T5) are used by T9 and T10; `INTERNAL_MESSAGE` (T1) by T7.

**4. Review Focus.** Five items above, each with its test in the owning task (T5, T6, T7, T8, T9, T10).

**5. Proportion.** Signatures, constants and test assertions only; no function bodies.
