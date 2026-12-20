# Web UI Phase 3 (Designing: live progress over SSE) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Phase 2's `DesigningPlaceholder` with the Designing moment. It streams a run's events from `GET /api/jobs/{job_id}/events` and shows the step plan, the current step and its elapsed time, one card per stage with the engine's numbers (including honest failures: a design check that failed and was retuned, a flight-test attempt that missed a limit), and the agent's raw lines in a technical log. It survives dropped streams, reloads and a server that goes away, and it ends in a typed `RunOutcome` that Phase 4 (results) consumes.

**Architecture:** The server does all the formatting. Each `stage` event carries a snapshot card of display strings built by the existing presenters at the moment the file lands, so every critic pass keeps its own numbers. The browser has five layers:
- a pure SSE parser;
- `watchJob`, which owns one fetch-based connection at a time and reconnects, de-duplicates by `seq`, detects stalls and aborts through the mission scope;
- a pure `progressReducer`, idempotent under replay, that turns events into a `ProgressState` and finally a `RunOutcome`;
- plain-props components rendering text nodes only;
- one hook (`useJobProgress`) joining the layers. The shell's moment becomes `setup | designing | ended`.

Four additive back-end changes come first:
- stage cards;
- the step plan, log lines and the verdict label in the job events;
- a `clock` reading on the stream;
- `GET /api/jobs` for the unfinished jobs.

**Tech Stack:** React 18.3.1, TypeScript 6.0.3, Vite 8.4.1, Vitest 5.1.2 + jsdom 31.0.1 + Testing Library (as pinned in Phase 2). `fetch` + `ReadableStream` + `TextDecoder` for SSE, with no SSE library and no `EventSource` (see decision 1). Back end: the Phase 1 FastAPI app (Python 3.12, pytest).

**Spec:** `docs/superpowers/specs/2026-12-15-web-ui-design.md` (approved 2026-12-15). Binding here:
- Goal 2;
- Goal 5;
- the Phase 3 line;
- Non-goals (no Stop/cancel);
- Architecture → `GET /api/jobs/{job_id}/events`;
- decisions 2, 5 and 12.

Also binding:
- the Phase 2 plan, `docs/superpowers/plans/2026-12-19-web-ui-phase2-setup.md`, and its Global Constraints, which carry over unchanged unless restated below;
- the Phase 2 ledger, `.superpowers/sdd/2026-12-19-web-ui-phase2-setup/progress.md`, and its rulings.

## Open questions for the user (resolved 2026-12-19)

The spec is silent on each of these, or this plan departs from its letter. Each has the answer this plan builds.

**User decisions (2026-12-19):**
- Q1: the server sends a card.
- Q2 and Q3: a "Running now" list plus auto-resume.
- Q4: the technical log, folded away.
- Plan approved, with "Start now".

Q5–Q7 are the planner's calls, built as recommended.

1. **Live numbers: a card inside the `stage` event, or a fetch of the run JSON per stage?** Decision 2 says "the client then fetches that stage's rows". The run JSON is rebuilt whole on every call, so a fetch per stage costs a full rebuild. It also shows only the *latest* `sizing.json` and `critic_log.json`, which loses earlier critic passes. Those passes are the honest failures Goal 2 asks for. **Recommendation:** the server snapshots a small card of presenter strings into each `stage` event (Task 1), which also makes a replay show exactly what was seen live. The run JSON stays as it is for Phase 4.
2. **A page reloaded mid-run: reopen the run automatically?** Decision 5 promises a reload "reconnects and replays", but the client loses the job id on reload. **Recommendation:** add `GET /api/jobs`, which lists unfinished jobs (Task 3). On load, if the page has not been touched yet, open the running job (or the first queued one) in the Designing moment. The sheet stays collapsed, with "This view follows a run started earlier; the sheet holds your current draft."
3. **Returning to a run left by New design.** The Phase 2 ruling says the run keeps running and appears in history, but the rail is read-only until Phase 5. **Recommendation:** add a "Running now" list in the rail, built from `GET /api/jobs`. Each unfinished job there is a button that returns to its progress (Task 11). Finished runs stay read-only until Phase 5.
4. **The agent's raw lines.** Today only lines that change the step reach the stream (`step.raw`). Streamlit's opt-in technical log shows every line. **Recommendation:** add a `log` event for every other progress line, shown in a closed "Technical log" disclosure (Tasks 2 and 9). This gives parity with Streamlit without cluttering the main view.
5. **A ticking elapsed clock.** Steps can be minutes apart (OpenVSP), and `elapsed_s` arrives only on step events. **Recommendation:** the stream sends a `clock` reading after its replay and with every heartbeat (Task 3). The browser shows the last reading plus wall-clock seconds since it arrived, formatted as `m:ss`. This is time, not an engineering number, so Goal 5 holds.
6. **The screen after a run ends, before Phase 4 exists.** **Recommendation:** a "Design finished: Works" panel (or "Design failed" / "Design not started" / "Lost track of this run"). It shows the run id, the server's message, the step list and the cards as they ended, and a "Back to the mission sheet" button that keeps the sheet's values. Phase 4 replaces only the finished branch.
7. **The flight-test card.** Decision 2 wants every attempt "with the limit missed and the gain change", and no presenter for it exists. **Recommendation:** add a new server presenter of display strings (`sitl_attempt_lines`, Task 1), reading `sitl_report.json`'s attempts and thresholds.

## Global Constraints

- Phase 2's Global Constraints apply unchanged:
  - pins and toolchain;
  - text nodes only, with no `dangerouslySetInnerHTML`, `innerHTML`, `insertAdjacentHTML` or markdown (the guard test stays);
  - numbers only from the API;
  - accessibility basics;
  - files under 800 lines;
  - the Python test command;
  - the commit trailer.
- No new npm dependency. SSE is `fetch` with `Accept: text/event-stream`, `credentials: "same-origin"`, `cache: "no-store"`, read through `response.body` and `TextDecoder` in stream mode.
- Every number on a card comes from the server as a display string. The browser formats only:
  - elapsed seconds as `m:ss` (`formatElapsed`, mirroring `progress.format_elapsed`);
  - integer step positions ("Step 2 of 6").

  The live clock adds wall-clock seconds to the server's last `clock` reading. That is the only arithmetic on a displayed value (open question 5).
- No Stop or cancel control (spec Non-goals). New design stops *watching* (it aborts the stream through the mission scope), and the run keeps going on the server (Phase 2 ruling). The Designing view says so in words: "Starting a new design does not stop this run; it keeps going on the server."
- **Mission scope lifecycle** (Phase 2 ruling): the stream's `AbortSignal` is the one `scope.renew()` returned for the start (or for Watch). New design, Watch and unmount renew or abort the scope. No handler runs after an abort, and a late event is never applied to another mission.
- The Designing moment locks the composer and the sheet (Phase 2 ruling I3). The ended panel keeps them locked until "Back to the mission sheet".
- Focus (Phase 2 ruling I4): on entering the Designing moment, the `h2` "Designing" (`tabIndex={-1}`) takes focus. On the outcome, the ended panel's `h2` takes focus only when focus was inside the Designing view or on `<body>`, so it never pulls focus out of the rail or the sheet.
- Screen readers get one visually hidden `role="status"` region per view. Ordinary announcements are spaced at least `ANNOUNCE_MIN_GAP_MS = 10_000` apart; only the latest held one is spoken. The outcome and a connection given up are spoken at once. Information cards, log lines and clock ticks are never announced.
- Guards tolerate a newer or older server:
  - unknown event kinds and unknown keys are dropped;
  - a missing new key takes its default (`steps: []`, `card: null`, `status_label: status`, `elapsed_s: null`);
  - a malformed terminal event becomes an `error` outcome with `BAD_RESPONSE_MESSAGE`, so the view never waits forever;
  - a list or object where a string is expected drops that one line or card, never the stream.

  The follow-up the Phase 2 ledger logged is closed here: reference requirements and `/api/parse` fields accept list and object values (`defaultValue`).
- `Last-Event-ID` is not sent: the server ignores it on purpose (decision 5, `sse.py`). Every connection replays from `seq` 0, and the client drops `seq <= lastSeq`.
- Web test files that need a stream use `fakeFetch` routes with `sse` bodies or `ControlledSse` (Task 5). Timers are `vi.useFakeTimers()`.
- Out of scope: results (Phase 4); chat, explore, rerun and opening finished runs (Phase 5); packaging and browser E2E (Phase 6).

## Review Focus

1. **The stream drops mid-run** (laptop sleep, proxy timeout, server restart), **or goes silent without closing.** The view says "Lost the connection to the server. Reconnecting (attempt n)…". It retries at 1, 2, 4, 8, then every 15 s, and drops a connection with no bytes for 45 s. A replay never duplicates a step, card or log line. After 20 failed attempts it stops with a Reconnect button. A restarted server answers 404, and the view then reads the run JSON: "Lost track of this run" or the run's real outcome. Tests:
   - Task 6: `a dropped stream reconnects and skips the events it already has`, `a silent connection is dropped after 45 s and reopened`, `gives up after 20 failed attempts and reconnectNow starts over`, `a 404 is final with the server's message`;
   - Task 10: `a job the server forgot falls back to the run's own status`.
2. **Duplicate or out-of-order events** (the full replay on every connect, a proxy that re-sends, a `seq` gap): replaying the whole log twice gives the same state, and a gap forces a fresh replay instead of a hole. Tests:
   - Task 6: `an event that skips a seq forces a fresh replay`;
   - Task 7: `replaying the whole log twice gives the same state`, `events after the outcome are ignored`.
3. **A very long run** (OpenVSP for minutes, nine critic passes, an hour on the clock): the clock keeps moving between steps and reads `75:00`, not `1:15:00`. The technical log keeps the newest 500 lines and says how many it hid. Every critic pass keeps its own card, and screen readers hear at most one update per 10 s. Tests:
   - Task 8: `formats past an hour the way the server does`, `holds a burst and speaks only the latest after the gap`;
   - Task 7: `keeps the newest 500 log lines and counts the rest`, `a critic loop back to sizing reopens the later steps`.
4. **The tab in the background** (timers throttled to once a minute, the stream possibly frozen): the clock is computed from timestamps, not tick counts, so it is right the moment the tab returns. A visible tab whose connection is retrying or given up reconnects at once. Tests:
   - Task 8: `the clock is right after a long gap between ticks`;
   - Task 10: `returning to the tab reconnects a stream that was retrying`.
5. **A run that fails mid-way** (an internal error after three steps, a `not_started` toolchain error, a design that does not converge, a flight test that misses its limits on every attempt): it ends on a named panel with the server's message and the cards so far, never a spinner. Every failure is in words, never colour alone. Tests:
   - Task 7: `an error event ends the run as failed with the server's message`;
   - Task 1: `a flight test that missed every attempt is a failed card with each miss`;
   - Task 9: `a failed card says so in words`;
   - Task 12: `a run that fails mid-way lands on Design failed with Back to the mission sheet`.

## Decisions made in this plan (check these)

1. **`fetch` streaming, not `EventSource`.** `EventSource` cannot report the HTTP status (a 404 for a forgotten job looks the same as a dropped network), cannot take an `AbortSignal`, and reconnects on its own with `Last-Event-ID`, which the server ignores. jsdom also has no `EventSource`. A fetch reader gives the status, the scope's signal and testable reconnects.
2. **The parser keeps `id` per message**, unlike the WHATWG "last event id" buffer. A `clock` block has no `id` and must not inherit the previous event's `seq`.
3. **A `seq` gap reconnects** (a fresh replay from 0) rather than rendering around the hole. The server guarantees gap-free logs, so a gap means a broken intermediary.
4. **The ended panel keeps the sheet's values**: "Back to the mission sheet" is not New design. Edit-and-rerun with the review step stays in Phase 5.
5. **Queued runs say "Waiting for the current run to finish."** with no position number. `queued.position` is fixed at submit and goes stale as jobs ahead finish.
6. **Dev-only design runners** (`scripts/dev_runners.py`) slow a real quick run down, or fail it after its third step, through the existing hidden `--design-runner` flag. They exist so the manual check can watch a long run and a failing run on the host without Docker.

---

## File Structure

Back end:

| File | Responsibility |
|---|---|
| `src/api/stage_cards.py` (new) | `StageCard`, `stage_card(run_dir, name)`, `sitl_attempt_lines(report)` |
| `src/ui/run_folder.py` | `_load_stage` becomes public `load_stage` (callers updated) |
| `src/api/jobs.py` | `started.steps`, `log` events, `stage.card`, `done.status_label`/`elapsed_s`, `error.elapsed_s`, `Job.elapsed_s()`, `Job.mission_name`, `JobManager.unfinished()` |
| `src/api/sse.py` | `format_clock`; a `clock` after the replay and with each heartbeat |
| `src/api/routes_runs.py` | `GET /api/jobs`; `post_run` passes `describe_stage` and `mission_name` |
| `scripts/dev_runners.py` (new) | `slow_run`, `failing_run` (manual checks only) |
| `tests/test_stage_cards.py` (new), `tests/test_api_jobs.py`, `tests/test_api_runs.py`, `tests/test_web_job_events.py` (new), `tests/test_dev_runners.py` (new), `tests/test_streamlit_free.py` | tests |

Front end (`web/src/`):

| File | Responsibility |
|---|---|
| `api/types.ts`, `api/jobEventGuards.ts` (new), `api/guards.ts` | job event, active job and run-status types and guards; list values tolerated in references and parse |
| `progress/sseParser.ts` (new) | `createSseParser`, `readEventStream` |
| `progress/jobStream.ts` (new) | `watchJob`: one connection at a time, reconnect, de-duplication, stall, give-up |
| `run/runOutcome.ts` (new) | `RunOutcome` (the Phase 4 hand-off), `outcomeFromTerminal`, `outcomeFromRunStatus`, `endedHeading` |
| `progress/progressState.ts` (new) | `ProgressState`, `progressReducer`, `initProgress` |
| `format/time.ts` (new), `progress/useElapsed.ts` (new), `progress/announce.ts` (new) | clock text, ticking clock, throttled announcements |
| `progress/DesigningView.tsx`, `ProgressDetails.tsx`, `StageCardView.tsx`, `TechnicalLog.tsx`, `ConnectionNotice.tsx`, `Progress.css` (new) | the Designing view |
| `progress/useJobProgress.ts`, `progress/RunScreen.tsx`, `progress/RunEnded.tsx` (new) | wiring a job to the view; the ended panel |
| `run/useActiveJobs.ts` (new), `rail/useRunHistory.ts`, `rail/LeftRail.tsx` | unfinished jobs, history refresh, "Running now" |
| `app/useRunMoment.ts` (new), `app/Shell.tsx`, `app/TopBar.tsx`; `app/DesigningPlaceholder.tsx` (deleted) | the three moments wired |
| `test/fakeFetch.ts`, `test/fakeStream.ts` (new), `test/fixtures/job_events.json` (new), `test/fixtures/index.ts` | streaming fakes and the event fixture |

---

### Task 1: Stage cards: the engine's numbers as display strings, per stage file

**Files:**
- Create: `src/api/stage_cards.py`
- Modify: `src/ui/run_folder.py` (rename `_load_stage` → `load_stage`; update its callers in that file)
- Test: `tests/test_stage_cards.py`, `tests/test_streamlit_free.py` (append `"src.api.stage_cards"`)

**Interfaces:**
- Consumes:
  - `presenters.sizing_summary`, `bom_rows`, `aero_rows`, `cad_rows`, `gate_rows`;
  - `cost_presenters.cost_summary_rows`, `SUMMARY_ITEM`, `COST_COLUMN`, `AIR_TOTAL_LABEL`;
  - `tables.cell_text`;
  - `run_folder.load_stage`, `read_json`;
  - `progress.StepId`;
  - `flight_control.runtime.MAX_OVERSHOOT`, `MAX_SETTLING_S`, `MAX_STEADY_STATE_ERROR`, `MAX_TRANSITION_ALT_LOSS_M`.
- Produces:
  - `load_stage(run_dir: Path, name: str, model: type[_Model], path_fields: tuple[str, ...] = ()) -> Optional[_Model]` (the old body, now public).
  - `CardTone = Literal["ok", "fail", "info"]`.
  - `@dataclass(frozen=True) class StageCard`, with fields `stage: StepId`, `title: str`, `tone: CardTone`, `headline: str`, `lines: tuple[tuple[str, str], ...]` and `notes: tuple[str, ...]`. Its `to_json() -> dict[str, Any]` returns `{"stage", "title", "tone", "headline", "lines": [{"label", "value"}], "notes": [...]}`.
  - `SIZING_CARD_LABELS: Final = ("MTOW", "Wingspan", "Wing area", "Battery mass", "Fuel mass", "Cruise power", "Stall speed (SL)")`; `AERO_CARD_SYMBOLS: Final = ("L/D", "CD0", "Cmα", "Cnβ", "X_np")`.
  - `stage_card(run_dir: Path, name: str) -> Optional[StageCard]`. It never raises: a file this table does not list, or one that is missing, unreadable or invalid, gives `None` (with a `logger.warning`, or `logger.exception` for anything unexpected). The cards, by file:

    | File | stage | title | tone | headline | lines | notes |
    |---|---|---|---|---|---|---|
    | `sizing.json` | `size` | `Sizing` | info | `MTOW <v>, wingspan <v>` | `sizing_summary` pairs whose label is in `SIZING_CARD_LABELS`, in that order | — |
    | `bom.json` | `parts` | `Parts` | info | `<n> parts, <mass> kg of hardware` | each part row `(Part, Item)`, then `("Hardware mass", "<cell_text(Total Mass)> kg")` | — |
    | `aero.json` | `aero_cad` | `Aerodynamics (VSPAERO)` | info | `Cruise L/D <v>` | `("<Quantity> (<Symbol>)", "<Value> <Unit>".strip())` for `AERO_CARD_SYMBOLS` | — |
    | `cad.json` | `aero_cad` | `3D model and kit` | info | `Static margin <v>, as-built mass <v>` | `cad_rows(cad, fabrication)`, with `fabrication.json` loaded when present | — |
    | `critic_log.json` (last entry) | `check` | `Design check <iteration+1>` | ok if `failed` is empty, else fail | `Every check passed`, or `<k> of <n> checks failed: <names, comma-separated>` | `(Gate, Status)` or `(Gate, "<Status>: <Detail>")` when the detail is non-empty | the entry's `changes`, then its `summary` when non-empty |
    | `sitl_report.json` | `flight` | `Simulated flight test` | ok if `passed`, else fail | `Passed on attempt <i> of <n>`, `Missed the limits on all <n> attempts`, or `No flight attempts were recorded` | `sitl_attempt_lines(report)` | — |
    | `cost.json` | `report` | `Parts cost` | info | `<AIR_TOTAL_LABEL>: <its cost text>` | `cost_summary_rows` as `(SUMMARY_ITEM, COST_COLUMN)` | — |

  - `sitl_attempt_lines(report: Mapping[str, Any]) -> list[tuple[str, str]]` gives one `("Attempt <i>", text)` per entry of `report["attempts"]`, where `g = f"{gain_scale:.3f}"`:
    - passed: `rate gains ×<g>: passed`;
    - with an `error`: `rate gains ×<g>: did not fly (<error>)`;
    - otherwise: `rate gains ×<g>: missed <misses joined by "; ">`. Each miss is `<name> <value> (limit < <limit>)`, for the checks at or over their limit, in this order: roll overshoot, roll settling time, roll steady offset, pitch overshoot, pitch settling time, pitch steady offset, transition altitude loss. Fractions print as `f"{v:.0%}"`; seconds and metres print as `f"{v:.2f} s"` / `f"{v:.2f} m"`, like `presenters._fmt`.

    Limits come from `report["thresholds"]` (keys `max_overshoot`, `max_settling_s`, `max_steady_state_error`, `max_transition_alt_loss_m`), or from the runtime constants when that key is absent.

- [ ] **Step 1: Write the failing tests** (`tests/test_stage_cards.py`; the folder fixture reuses one quick G1 run through `agent_service.run`, like `test_api_run_detail.quick_run`)

```python
def test_sizing_card_shows_the_presenters_strings(quick_folder):
    card = stage_card(quick_folder, "sizing.json")
    summary = dict(sizing_summary(SizingOutput.model_validate_json((quick_folder / "sizing.json").read_text())))
    assert (card.stage, card.title, card.tone) == ("size", "Sizing", "info")
    assert card.headline == f"MTOW {summary['MTOW']}, wingspan {summary['Wingspan']}"
    assert [label for label, _ in card.lines] == [l for l in SIZING_CARD_LABELS if l in summary]

def test_parts_card_lists_items_and_hardware_mass(quick_folder):
    card = stage_card(quick_folder, "bom.json")
    assert card.lines[-1][0] == "Hardware mass" and card.lines[-1][1].endswith(" kg")
    assert card.headline.startswith(f"{len(card.lines) - 1} parts, ")

def test_a_failed_design_check_is_an_honest_failure_card(tmp_path):
    (tmp_path / "critic_log.json").write_text(json.dumps([{"iteration": 0, "failed": ["Endurance"],
        "gates": [{"name": "Endurance", "passed": False, "status": "fail", "detail": "4.1 h < 6.0 h"},
                  {"name": "Stall", "passed": True, "status": "pass", "detail": ""}],
        "changes": ["wing_loading 80 -> 72 (rule: endurance short)"], "summary": "raise span"}]))
    card = stage_card(tmp_path, "critic_log.json")
    assert (card.title, card.tone, card.headline) == ("Design check 1", "fail", "1 of 2 checks failed: Endurance")
    assert card.lines == (("Endurance", "fail: 4.1 h < 6.0 h"), ("Stall", "pass"))
    assert card.notes == ("wing_loading 80 -> 72 (rule: endurance short)", "raise span")

def test_a_flight_test_that_missed_every_attempt_is_a_failed_card_with_each_miss(tmp_path):
    report = {"passed": False, "thresholds": {"max_overshoot": 0.2, "max_settling_s": 3.0,
              "max_steady_state_error": 0.1, "max_transition_alt_loss_m": 15.0},
              "attempts": [_attempt(1.0, roll_overshoot=0.32), _attempt(0.7, pitch_settling_s=3.4),
                           _attempt(0.5, error="nominal: crashed on take-off")]}
    (tmp_path / "sitl_report.json").write_text(json.dumps(report))
    card = stage_card(tmp_path, "sitl_report.json")
    assert (card.tone, card.headline) == ("fail", "Missed the limits on all 3 attempts")
    assert card.lines == (("Attempt 1", "rate gains ×1.000: missed roll overshoot 32% (limit < 20%)"),
                          ("Attempt 2", "rate gains ×0.700: missed pitch settling time 3.40 s (limit < 3.00 s)"),
                          ("Attempt 3", "rate gains ×0.500: did not fly (nominal: crashed on take-off)"))

def test_a_flight_test_that_passed_on_a_retune_says_which_attempt(tmp_path): ...  # 2 attempts, 2nd passes → ok, "Passed on attempt 2 of 2"
def test_files_without_a_card_and_broken_files_give_none(tmp_path, caplog):
    # "requirements.json", "viewer.html", "run_summary.json" → None; sizing.json containing "{" → None and a warning
def test_hostile_text_in_a_gate_detail_comes_back_verbatim(tmp_path): ...  # detail "<img src=x onerror=1>" in the line
```

`_attempt(gain, *, roll_overshoot=0.05, pitch_settling_s=1.0, error=None, ...)` builds `asdict(AttemptResult(...))` with passing values for every check except the one named.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_stage_cards.py`
Expected: `ModuleNotFoundError: No module named 'src.api.stage_cards'`.

- [ ] **Step 3: Implement** `load_stage` (rename) and `src/api/stage_cards.py`. `CARD_BUILDERS: Final[Mapping[str, Callable[[Path], Optional[StageCard]]]]` is keyed by file name; `stage_card` looks the builder up and guards it.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_stage_cards.py tests/test_streamlit_free.py tests/test_api_run_detail.py tests/test_run_folder.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/api/stage_cards.py src/ui/run_folder.py tests/test_stage_cards.py tests/test_streamlit_free.py
git commit -m "feat: stage cards of presenter strings for each run file" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 2: Job events carry the step plan, log lines, stage cards and the verdict label

**Files:**
- Modify: `src/api/jobs.py`
- Test: `tests/test_api_jobs.py`

**Interfaces:**
- Consumes: `progress.STEP_LABELS`; `run_folder.STATUS_LABELS`; `agent_service.STATUS_CLARIFY`.
- Produces:
  - `EventKind` gains `"log"`. `_STATE_OF_KIND["log"] = "running"`.
  - `StageDescriber = Callable[[str, str], Optional[Mapping[str, Any]]]`, called as `(run_id, file_name)` and returning card JSON or `None`. `NEEDS_INFO_LABEL: Final = "Needs more information"`.
  - `JobManager.submit(work, steps, on_run_folder=_noop, describe_stage: StageDescriber = _no_card, mission_name: str = "") -> str`.
  - Event data, all additive:
    - `started`: `{"steps": [{"step_id": s, "text": STEP_LABELS[s]} for s in steps]}`;
    - a progress line that is not a step change becomes `log`: `{"text": message, "elapsed_s": tracker.elapsed_s()}`;
    - `stage` gains `"card"`: `describe_stage(run_id, name)`, or `None` when it raises (logged with `logger.exception`; the run goes on);
    - `done` gains `"status_label"` (`STATUS_LABELS` for the status, `NEEDS_INFO_LABEL` for `STATUS_CLARIFY`, otherwise the status itself) and `"elapsed_s"` (the tracker's at finish);
    - `error` gains `"elapsed_s"` (`None` when the job never started).
  - `Job.mission_name: str`. `Job.elapsed_s() -> Optional[float]` is `None` before `started`, live while running, and frozen at the terminal event. `Job(job_id, closed=None, mission_name="", clock=time.monotonic)`.
  - `JobManager.unfinished() -> tuple[Job, ...]`: queued and running jobs, in submit order.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_api_jobs.py`)

```python
def test_started_carries_the_step_plan():
    job = _run_to_end(steps=("size", "parts", "check", "report"))
    started = next(e for e in job.events_after(-1) if e.kind == "started")
    assert started.data["steps"][1] == {"step_id": "parts", "text": "picking parts"}

def test_lines_that_do_not_change_the_step_become_log_events():
    # work calls hooks.progress("run_sizing (iteration 0, overrides none)") then hooks.progress("Estimating the BOM cost from the price list")
    assert [(e.kind, e.data.get("text")) for e in events if e.kind in ("step", "log")][-1] == \
        ("log", "Estimating the BOM cost from the price list")

def test_stage_events_carry_the_card_and_a_failing_describer_never_stops_the_run(caplog):
    # describe_stage returns {"title": "Sizing"} for sizing.json and raises for bom.json
    assert stage("sizing.json")["card"] == {"title": "Sizing"} and stage("bom.json")["card"] is None
    assert events[-1].kind == "done" and "describe" in caplog.text.lower()

def test_done_carries_the_verdict_label_and_the_elapsed_time():
    assert done.data["status_label"] == "Works" and done.data["elapsed_s"] >= 0.0
def test_a_clarification_done_reads_needs_more_information(): ...
def test_elapsed_is_none_before_start_and_frozen_after_the_end(): ...   # injected clock: None while queued; 5.0 at the end; still 5.0 later
def test_unfinished_lists_queued_and_running_jobs_in_submit_order(): ...  # blocked worker: (running, queued); after release: ()
def test_the_mission_name_travels_on_the_job(): ...
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_api_jobs.py`
Expected: 8 failed (`KeyError: 'steps'`, `TypeError: submit() got an unexpected keyword argument 'describe_stage'`, …); the existing tests pass.

- [ ] **Step 3: Implement** the changes in `src/api/jobs.py` (it stays under 800 lines).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_api_jobs.py tests/test_api_runs.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/api/jobs.py tests/test_api_jobs.py
git commit -m "feat: job events carry the step plan, log lines, stage cards and the verdict label" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 3: The stream's clock, `GET /api/jobs`, and the web event fixture

**Files:**
- Modify: `src/api/sse.py`, `src/api/routes_runs.py`
- Create: `web/src/test/fixtures/job_events.json`
- Test: `tests/test_api_jobs.py`, `tests/test_api_runs.py`, `tests/test_web_job_events.py` (new)

**Interfaces:**
- Consumes: `Job.elapsed_s`, `Job.mission_name`, `JobManager.unfinished` and `submit(..., describe_stage, mission_name)` (Task 2); `stage_card` (Task 1).
- Produces:
  - `format_clock(elapsed_s: float) -> str`: `"event: clock\ndata: {\"elapsed_s\": <round(elapsed_s, 1)>}\n\n"`, with no `id:` line.
  - `job_stream` sends one `clock` after the first batch of events of each connection. At each heartbeat interval it sends a `clock` instead of the `: keep-alive` comment, while `job.elapsed_s()` is not `None`; before the job starts it keeps the comment.
  - `GET /api/jobs` returns `{"jobs": [{"job_id": str, "state": "queued" | "running", "run_id": str | null, "mission_name": str}]}` from `unfinished()`.
  - `post_run` passes `describe_stage=partial(stage_card_json, settings.outputs_root)` (`stage_card_json(outputs_root, run_id, name) -> Optional[dict]`, defined in `routes_runs.py`) and `mission_name=spec.requirements.mission_name`.
  - `web/src/test/fixtures/job_events.json`: `[{"seq", "kind", "data"}]` in server shapes, for one full-depth run (`steps`: size, parts, aero_cad, check, flight, report). It must contain:
    - `queued` (0) and `started` (1);
    - a `log` whose text is `<img src=x onerror=alert(1)>`;
    - a sizing card; a `critic_log.json` card titled "Design check 1" with tone `fail` and one note;
    - a second `size` step whose text ends "(attempt 2 of up to 9)", a second sizing card, and "Design check 2" with tone `ok`;
    - a `sitl_report.json` card with tone `ok` and two attempt lines, the first a miss;
    - a `stage` for `viewer.html` with `card: null`;
    - last, `done` with `run_id` `"20261219T101500Z-g1-demo"`, `status` `"converged"`, `status_label` `"Works"`, `message` `null` and `elapsed_s` `754.2`.

    `seq` runs 0..N with no gaps.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_api_jobs.py
def test_a_connection_gets_the_clock_after_the_replay():
    # a running job (blocked worker) with 3 events; read the stream until the first clock
    assert [kind for kind, _ in first_blocks] == ["queued", "started", "step", "clock"]
    assert "id:" not in clock_block
def test_heartbeats_become_clock_readings_once_the_job_runs(): ...   # heartbeat_s=0.01: a queued job sends ": keep-alive"; running → "event: clock"

# tests/test_api_runs.py
def test_unfinished_jobs_are_listed_with_their_mission_name(tmp_path, catalog):  # a blocking fake runner
    assert client.get("/api/jobs").json() == {"jobs": [{"job_id": job_id, "state": "running", "run_id": None,
                                                        "mission_name": G1_ELECTRIC_FW.mission_name}]}
def test_a_quick_runs_stage_events_carry_cards(tmp_path, catalog):
    cards = {d["name"]: d["card"] for k, d in events if k == "stage"}
    assert cards["sizing.json"]["title"] == "Sizing" and cards["requirements.json"] is None

# tests/test_web_job_events.py
def test_the_web_fixture_has_the_servers_event_shapes(tmp_path, catalog):
    # one quick run through the API; for each kind the run emitted, every fixture event of that kind
    # has exactly the server's data keys, and every non-null fixture card has exactly StageCard.to_json()'s keys
def test_the_web_fixture_is_gap_free_and_ends_with_done():
    events = json.loads(FIXTURE.read_text())
    assert [e["seq"] for e in events] == list(range(len(events))) and events[-1]["kind"] == "done"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_api_jobs.py tests/test_api_runs.py tests/test_web_job_events.py`
Expected: the new tests fail (no clock block; 404 on `/api/jobs`; fixture missing).

- [ ] **Step 3: Implement** `format_clock` and the stream change; `GET /api/jobs` and `stage_card_json`; write the fixture JSON by hand.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_api_jobs.py tests/test_api_runs.py tests/test_web_job_events.py tests/test_api_guard.py tests/test_streamlit_free.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/api/sse.py src/api/routes_runs.py tests/test_api_jobs.py tests/test_api_runs.py tests/test_web_job_events.py web/src/test/fixtures/job_events.json
git commit -m "feat: clock readings on the job stream and GET /api/jobs" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 4: Job event types and guards (and list values in references and parse)

**Files:**
- Modify: `web/src/api/types.ts`, `web/src/api/guards.ts`, `web/src/test/fixtures/index.ts`
- Create: `web/src/api/jobEventGuards.ts`
- Test: `web/src/api/jobEventGuards.test.ts`, `web/src/api/guards.test.ts`

**Interfaces:**
- Consumes: `ApiRequestError`, `BAD_RESPONSE_MESSAGE` (Phase 2); `SseMessage` (Task 5 defines it; this task declares it in `types.ts` so the guard does not import the parser).
- Produces (`types.ts`):
  - `SseMessage {id: string | null; event: string; data: string}`;
  - `PlannedStep {step_id: string; text: string}`;
  - `CardTone = "ok" | "fail" | "info"`;
  - `StageCardLine {label: string; value: string}`;
  - `StageCard {stage: string; title: string; tone: CardTone; headline: string; lines: StageCardLine[]; notes: string[]}`.
  - `JobEvent`, a union discriminated on `kind`, each member `{seq: number; kind; data}`:
    - `"queued"`: `{position: number}`;
    - `"started"`: `{steps: PlannedStep[]}`;
    - `"step"`: `{step_id: string; index: number; total: number; text: string; label: string; elapsed_s: number; raw: string}`;
    - `"log"`: `{text: string; elapsed_s: number | null}`;
    - `"stage"`: `{run_id: string; name: string; card: StageCard | null}`;
    - `"done"`: `{run_id: string | null; status: string; status_label: string; message: string | null; elapsed_s: number | null}`;
    - `"error"`: `{error: string; message: string; elapsed_s: number | null}`.
  - `TerminalEvent = Extract<JobEvent, {kind: "done" | "error"}>`;
  - `ClockReading {kind: "clock"; elapsed_s: number}`;
  - `ActiveJob {job_id: string; state: "queued" | "running"; run_id: string | null; mission_name: string}`;
  - `RunStatusBody {run_id: string; status: string; status_label: string | null; message: string | null}`, read from `GET /api/runs/{id}`, with `status_label` taken from `summary.verdict.label` when present.
- Produces (`jobEventGuards.ts`):
  - `toStreamItem(message: SseMessage): JobEvent | ClockReading | null`:
    - an unknown `event` gives `null` (`console.warn` once per kind);
    - a non-terminal event whose `id` is not a non-negative integer, or whose JSON or shape is bad, gives `null` (`console.warn`);
    - a terminal kind that is malformed gives `{seq, kind: "error", data: {error: "bad_response", message: BAD_RESPONSE_MESSAGE, elapsed_s: null}}`, with `seq = Number.MAX_SAFE_INTEGER` when its id is bad;
    - a card with any non-string line value, or a malformed card, gives `card: null`;
    - absent new keys take their defaults (`steps: []`, `card: null`, `status_label: status`, `elapsed_s: null`).
  - `asActiveJobs(raw: unknown): ActiveJob[]` drops jobs with an unknown `state`. `asRunStatus(raw: unknown): RunStatusBody`.
- Modifies `guards.ts`: `asReferences` (requirements) and `asParseResponse` (fields) use `defaultValue`, so a list or object value passes through as `OpaqueValue` (ledger follow-up).
- Produces (`fixtures/index.ts`): `RAW_JOB_EVENTS` (the JSON); `JOB_EVENTS: JobEvent[]`, each guarded through `toStreamItem`; `sseBody(events: readonly {seq: number; kind: string; data: unknown}[], tail?: string): string`, formatted exactly as `format_sse` does (`id`, `event`, `data` lines, then a blank line).

- [ ] **Step 1: Write the failing tests**

```ts
test("reads every event of the fixture", () => {
  expect(JOB_EVENTS).toHaveLength(RAW_JOB_EVENTS.length);
  expect(JOB_EVENTS.at(-1)).toMatchObject({ kind: "done", data: { status_label: "Works", elapsed_s: 754.2 } });
});
test("a clock block has no seq", () => {
  expect(toStreamItem({ id: null, event: "clock", data: '{"elapsed_s": 12.5}' })).toEqual({ kind: "clock", elapsed_s: 12.5 });
});
test("an unknown kind is skipped, not fatal", ...);            // {id: "3", event: "progress_v2", data: "{}"} → null
test("an older server's events take the defaults", () => {
  expect(toStreamItem({ id: "1", event: "started", data: "{}" })).toEqual({ seq: 1, kind: "started", data: { steps: [] } });
  expect(toStreamItem({ id: "9", event: "done", data: '{"run_id": "r", "status": "converged", "message": null}' }))
    .toMatchObject({ data: { status_label: "converged", elapsed_s: null } });
});
test("a malformed done becomes a bad_response error so the view never waits", () => {
  expect(toStreamItem({ id: "x", event: "done", data: "{" }))
    .toEqual({ seq: Number.MAX_SAFE_INTEGER, kind: "error", data: { error: "bad_response", message: BAD_RESPONSE_MESSAGE, elapsed_s: null } });
});
test("a card with a list where a string belongs is dropped, the event kept", ...); // lines [{label: "MTOW", value: [1]}] → card null
test("active jobs: an unknown state is left out", ...);
test("run status reads the verdict label when the run has one", ...);
// guards.test.ts
test("a reference or parse field holding a list passes through", () => {
  const raw = { ...REFERENCES[0], requirements: { ...REFERENCES[0]!.requirements, waypoints: [[1, 2]] } };
  expect(asReferences([raw])[0]!.requirements.waypoints).toEqual([[1, 2]]);
  expect(asParseResponse(parseResponse({ fields: { tags: ["a"] } })).fields.tags).toEqual(["a"]);
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/api`
Expected: FAIL with `Failed to resolve import "./jobEventGuards"`, and the list-value test fails with `BAD_RESPONSE_MESSAGE`.

- [ ] **Step 3: Implement** the types, `jobEventGuards.ts`, the `guards.ts` change and the fixture helpers.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/api && npx tsc --noEmit`
Expected: all passed; no `tsc` output.

- [ ] **Step 5: Commit**

```bash
git add web/src/api web/src/test/fixtures/index.ts
git commit -m "feat: typed job events with tolerant guards; list values in references and parse" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 5: The SSE parser and the stream fakes

**Files:**
- Create: `web/src/progress/sseParser.ts`, `web/src/test/fakeStream.ts`
- Modify: `web/src/test/fakeFetch.ts`
- Test: `web/src/progress/sseParser.test.ts`

**Interfaces:**
- Consumes: `SseMessage` (Task 4).
- Produces:
  - `createSseParser(): {push(text: string): SseMessage[]}`. It follows the WHATWG field rules:
    - lines end in `\r\n`, `\n` or `\r`, and a CR at the end of one chunk followed by LF at the start of the next counts once;
    - `:` lines are comments;
    - `data` lines join with `\n`;
    - one leading space after the colon is stripped;
    - a block with no `data` is not dispatched;
    - `event` defaults to `"message"`.

    `id` belongs to its block only (decision 2).
  - `readEventStream(body: ReadableStream<Uint8Array>, onMessage: (message: SseMessage) => void, onBytes: () => void): Promise<void>` decodes UTF-8 in stream mode. It calls `onBytes` for every chunk (heartbeats included), resolves when the stream ends, and rejects when a read rejects.
  - `fakeFetch` routes gain `{status: number; sse: string}` (a `text/event-stream` body) and `{response: () => Response}`.
  - `ControlledSse`:
    - `response(status = 200): Response` returns a `text/event-stream` response whose body this object drives;
    - `push(text: string): void`;
    - `close(): void` ends the body;
    - `fail(): void` errors the body with `TypeError("network")`;
    - `readonly cancelled: boolean` is true once the reader cancelled the body.

- [ ] **Step 1: Write the failing tests**

```ts
test("splits blocks across arbitrary chunk boundaries", () => {
  const parser = createSseParser();
  const text = sseBody(RAW_JOB_EVENTS.slice(0, 3));
  const got = [...text].flatMap((ch) => parser.push(ch));   // one character at a time
  expect(got.map((m) => [m.id, m.event])).toEqual([["0", "queued"], ["1", "started"], ["2", RAW_JOB_EVENTS[2]!.kind]]);
});
test("a CRLF split across two chunks ends one line", ...);
test("comments are skipped and a clock keeps no id from the event before it", () => {
  const got = createSseParser().push('id: 4\nevent: step\ndata: {}\n\n: keep-alive\n\nevent: clock\ndata: {"elapsed_s": 1}\n\n');
  expect(got.map((m) => m.id)).toEqual(["4", null]);
});
test("multi-line data joins with a newline", ...);
test("decodes a multi-byte character split across chunks", ...);  // "é" bytes split over two Uint8Array chunks via ControlledSse
test("reports bytes for heartbeats and rejects when the read fails", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/progress/sseParser.test.ts`
Expected: FAIL with `Failed to resolve import "./sseParser"`.

- [ ] **Step 3: Implement** `sseParser.ts`, `fakeStream.ts` and the `fakeFetch` additions.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/progress src/api && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/progress/sseParser.ts web/src/progress/sseParser.test.ts web/src/test
git commit -m "feat: SSE parser over a fetch body, and streaming test fakes" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 6: `watchJob`: one connection at a time, reconnect, de-duplication, stall, give-up

**Files:**
- Create: `web/src/progress/jobStream.ts`
- Test: `web/src/progress/jobStream.test.ts`

**Interfaces:**
- Consumes: `readEventStream`, `createSseParser` (Task 5); `toStreamItem` (Task 4); `ApiRequestError` envelope reading (factor `errorFromResponse` out of `client.ts` as an export if needed, keeping its behaviour).
- Produces:
  - `ConnectionState`, a union:
    - `{kind: "connecting"; attempt: number}`;
    - `{kind: "live"}`;
    - `{kind: "retrying"; attempt: number; delayMs: number}`;
    - `{kind: "gave_up"}`;
    - `{kind: "gone"; status: number; message: string}`;
    - `{kind: "closed"}`.
  - `RECONNECT_DELAYS_MS = [1_000, 2_000, 4_000, 8_000, 15_000] as const` (the last repeats); `STALL_MS = 45_000`; `MAX_RECONNECT_ATTEMPTS = 20`.
  - `CONNECTION_LOST_MESSAGE = "Lost the connection to the server. Reconnecting…"`; `GAVE_UP_MESSAGE = "Can't reach the server. The run may still be going on it: press Reconnect, or check that the server is running."`
  - `jobEventsPath(jobId: string): string`, which gives `` `/api/jobs/${encodeURIComponent(jobId)}/events` ``.
  - `WatchHandlers {onEvent(event: JobEvent): void; onClock(elapsedS: number): void; onConnection(state: ConnectionState): void}`.
  - `WatchOptions {signal: AbortSignal; delaysMs?: readonly number[]; stallMs?: number; maxAttempts?: number}`.
  - `watchJob(jobId: string, handlers: WatchHandlers, options: WatchOptions): {reconnectNow(): void}`. Its rules:
    - **Connection:** each one uses `AbortSignal.any([options.signal, perConnection.signal])`.
    - **Answers:** a 2xx means `live`. A 404, 400, 403 or other 4xx (except 408 and 429) means `gone`, with the envelope's message or "The server answered <status>.", and no retry. A 408, 429, 5xx, network failure, read failure or stream end without a terminal event means a retry.
    - **Retries:** attempt `n` waits `delaysMs[min(n-1, len-1)]`. After `maxAttempts` consecutive failures the state becomes `gave_up`. The attempt count resets when a new event (`seq > lastSeq`) or a clock arrives.
    - **De-duplication:** an event with `seq <= lastSeq` is dropped. A `seq > lastSeq + 1` aborts this connection and retries (a fresh replay; decision 3).
    - **Terminal:** a terminal event is delivered, then the state becomes `closed` and the body is cancelled.
    - **Stall:** no bytes for `stallMs` aborts the connection and retries. The check compares timestamps, so a late timer never misfires.
    - **Abort:** `options.signal` aborted means no handler is called again and the body is cancelled.
    - **`reconnectNow()`:** in `retrying` or `gave_up`, it resets the count and connects at once. Otherwise it does nothing.

- [ ] **Step 1: Write the failing tests** (`vi.useFakeTimers()`; `fakeFetch` with `response` routes backed by `ControlledSse`)

```ts
test("replays, follows live, and stops after done", ...);  // whole fixture in one body → onEvent seqs 0..N; states connecting → live → closed; one fetch
test("a dropped stream reconnects and skips the events it already has", async () => {
  // 1st body: events 0..4 then close(); 2nd body: events 0..N
  expect(seen).toEqual(RAW_JOB_EVENTS.map((e) => e.seq));          // each once, in order
  expect(states).toContainEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
});
test("a network failure retries with backoff 1 s, 2 s, 4 s", ...);  // unrouted ×3 → delays [1000, 2000, 4000]; fetch not called before each delay elapses
test("a 404 is final with the server's message", async () => {
  // 404 {error: "not_found", message: "No such job (the server may have restarted since it was started)."}
  expect(states.at(-1)).toEqual({ kind: "gone", status: 404, message: "No such job (the server may have restarted since it was started)." });
  // advance 60 s: still one fetch
});
test("a silent connection is dropped after 45 s and reopened", ...); // push 2 events, then nothing; at 44 s no abort; at 45 s the 1st body is cancelled and a 2nd fetch follows the 1 s delay
test("heartbeats keep a quiet connection alive", ...);             // push ": keep-alive\n\n" every 15 s for 3 min → one fetch
test("an event that skips a seq forces a fresh replay", ...);      // body: 0, 1, 3 → only 0, 1 delivered; reconnect; replay delivers 2, 3
test("aborting the mission signal closes the stream and never retries", ...); // abort mid-stream: body cancelled; no further handler calls; no fetch after 60 s
test("gives up after 20 failed attempts and reconnectNow starts over", ...);   // all unrouted → state gave_up after the 20th; reconnectNow → connecting attempt 1, at once
test("the server's stopped error ends the stream", ...);           // synthetic error block {error: "internal", message: "The server stopped before this run finished."} → delivered; closed
test("clock readings reach onClock and reset the attempt count", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/progress/jobStream.test.ts`
Expected: FAIL with `Failed to resolve import "./jobStream"`.

- [ ] **Step 3: Implement** `jobStream.ts`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/progress src/api && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/progress/jobStream.ts web/src/progress/jobStream.test.ts web/src/api/client.ts
git commit -m "feat: watchJob reconnects, de-duplicates by seq and detects stalled streams" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 7: The progress reducer and the `RunOutcome` hand-off

**Files:**
- Create: `web/src/progress/progressState.ts`, `web/src/run/runOutcome.ts`
- Test: `web/src/progress/progressState.test.ts`, `web/src/run/runOutcome.test.ts`

**Interfaces:**
- Consumes: `JobEvent`, `TerminalEvent`, `StageCard`, `RunStatusBody` (Task 4); `ConnectionState` (Task 6).
- Produces (`runOutcome.ts`, **the Phase 4 contract**):
  - `RunOutcome`, a union:
    - `{kind: "finished"; jobId: string; runId: string; status: string; statusLabel: string; message: string | null; elapsedS: number | null}`;
    - `{kind: "question"; jobId: string; runId: string | null; message: string}`;
    - `{kind: "failed"; jobId: string; runId: string | null; code: string; message: string; elapsedS: number | null}`;
    - `{kind: "lost"; jobId: string; runId: string | null; message: string}`.
  - `DESIGN_FAILED_MESSAGE = "The design stopped before it finished; details are in the server log."`; `QUESTION_FALLBACK = "The agent needs more information to design this."`; `INTERRUPTED_MESSAGE = "The server stopped before this run finished."`
  - `outcomeFromTerminal(jobId: string, event: TerminalEvent): RunOutcome`:
    - an `error` event gives `failed` (`code = data.error`, `message = data.message`, `runId: null`);
    - `done` with status `"clarification"` gives `question` (`message ?? QUESTION_FALLBACK`);
    - `done` with status `"error"` or `run_id === null` gives `failed` (`code: "design_failed"`, `message ?? DESIGN_FAILED_MESSAGE`);
    - any other `done` gives `finished`.
  - `outcomeFromRunStatus(jobId: string, run: RunStatusBody): RunOutcome | null`:
    - `"running"` gives `null`;
    - `"interrupted"` gives `lost` with `INTERRUPTED_MESSAGE`;
    - `"error"` gives `failed` (`code: "design_failed"`, `message ?? DESIGN_FAILED_MESSAGE`);
    - anything else gives `finished` (`statusLabel = status_label ?? status`, `elapsedS: null`).
  - `endedHeading(outcome: RunOutcome): string`:
    - `finished` → `Design finished: <statusLabel>`;
    - `question` → `The design needs more information`;
    - `failed` → `Design not started` when `code === "not_started"`, else `Design failed`;
    - `lost` → `Lost track of this run`.
- Produces (`progressState.ts`):
  - `StepStatus = "done" | "current" | "pending"`; `StepView {stepId: string; text: string; status: StepStatus}`.
  - `CardView = StageCard & {seq: number}`; `LogLine {seq: number; text: string}`; `ElapsedAnchor {serverS: number; receivedAt: number}`.
  - `ProgressState {jobId: string; phase: "waiting" | "queued" | "running" | "ended"; steps: StepView[]; current: {index: number; total: number; text: string} | null; cards: CardView[]; log: LogLine[]; logDropped: number; runId: string | null; elapsed: ElapsedAnchor | null; connection: ConnectionState; lastSeq: number; outcome: RunOutcome | null}`.
  - `ProgressAction`, a union:
    - `{type: "event"; event: JobEvent; at: number}`;
    - `{type: "clock"; elapsedS: number; at: number}`;
    - `{type: "connection"; state: ConnectionState}`;
    - `{type: "outcome"; outcome: RunOutcome}`.
  - `MAX_LOG_LINES = 500`. `initProgress(jobId: string): ProgressState` starts in phase `waiting`, connection `{kind: "connecting", attempt: 1}`, `lastSeq: -1`.
  - `progressReducer(state: ProgressState, action: ProgressAction): ProgressState` is pure and returns a new object every time. Its rules:
    - an event with `seq <= lastSeq`, and every event or clock once `phase === "ended"`, returns `state` unchanged;
    - `queued` sets phase `queued`;
    - `started` sets phase `running` and the steps, all pending;
    - `step` sets `current`. Plan steps before `index` become `done`, the one at `index` becomes `current` with the event's `text`, later ones become `pending`. With an empty plan, `index` and `total` alone drive `current`;
    - `step.raw` and `log.text` append to `log`, keeping the newest `MAX_LOG_LINES`, and `logDropped` counts the rest;
    - a `stage` sets `runId`, and appends `{...card, seq}` when the card is not `null`;
    - any event with `elapsed_s`, and any clock, sets `elapsed = {serverS, receivedAt: at}`;
    - a terminal event sets phase `ended` and `outcome = outcomeFromTerminal`, keeps `runId` (a `done` sets it from `data.run_id` when not null) and marks the current step `done` for a `finished` outcome;
    - `outcome` sets phase `ended` (used by Task 10's fallback).

- [ ] **Step 1: Write the failing tests**

```ts
const run = (events = JOB_EVENTS) => events.reduce((s, event, i) => progressReducer(s, { type: "event", event, at: i }), initProgress("j1"));

test("the fixture ends finished with every card in order", () => {
  const state = run();
  expect(state.outcome).toEqual({ kind: "finished", jobId: "j1", runId: "20261219T101500Z-g1-demo", status: "converged",
    statusLabel: "Works", message: null, elapsedS: 754.2 });
  expect(state.cards.map((c) => c.title)).toEqual(expect.arrayContaining(["Design check 1", "Design check 2", "Simulated flight test"]));
  expect(state.cards.find((c) => c.title === "Design check 1")!.tone).toBe("fail");
});
test("replaying the whole log twice gives the same state", () => {
  const once = run();
  expect(run([...JOB_EVENTS, ...JOB_EVENTS])).toEqual(once);
});
test("a critic loop back to sizing reopens the later steps", ...);   // after the 2nd "size" step: steps[0] current with "(attempt 2 of up to 9)", steps[1..] pending
test("keeps the newest 500 log lines and counts the rest", ...);    // 600 log events → log.length 500, logDropped 100, log[0].seq === 100
test("an error event ends the run as failed with the server's message", () => {
  const state = run([...JOB_EVENTS.slice(0, 6), { seq: 6, kind: "error", data: { error: "internal",
    message: "The design failed unexpectedly; details are in the server log.", elapsed_s: 41 } }]);
  expect(state.outcome).toMatchObject({ kind: "failed", code: "internal", message: "The design failed unexpectedly; details are in the server log." });
  expect(endedHeading(state.outcome!)).toBe("Design failed");
});
test("events after the outcome are ignored", ...);
test("the reducer never mutates its input", ...);                    // Object.freeze(deeply) the state before each call
// runOutcome.test.ts
test("not_started reads Design not started", ...);
test("a clarification done is a question with the agent's words", ...);
test("a run that is still running gives no outcome; interrupted is lost", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/progress/progressState.test.ts src/run/runOutcome.test.ts`
Expected: FAIL with `Failed to resolve import`.

- [ ] **Step 3: Implement** `runOutcome.ts` and `progressState.ts`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/progress src/run && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/progress/progressState.ts web/src/progress/progressState.test.ts web/src/run/runOutcome.ts web/src/run/runOutcome.test.ts
git commit -m "feat: progress reducer and the RunOutcome hand-off for results" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 8: The elapsed clock and throttled announcements

**Files:**
- Create: `web/src/format/time.ts`, `web/src/progress/useElapsed.ts`, `web/src/progress/announce.ts`
- Test: `web/src/format/time.test.ts`, `web/src/progress/useElapsed.test.tsx`, `web/src/progress/announce.test.tsx`

**Interfaces:**
- Consumes: `ProgressState`, `ElapsedAnchor` (Task 7); `endedHeading` (Task 7); `CONNECTION_LOST_MESSAGE`, `GAVE_UP_MESSAGE` (Task 6).
- Produces:
  - `formatElapsed(seconds: number): string` mirrors `progress.format_elapsed`: whole seconds, rounded down, `m:ss`; minutes are not wrapped into hours.
  - `TICK_MS = 1_000`. `useElapsedSeconds(anchor: ElapsedAnchor | null, isTicking: boolean, now?: () => number): number | null` returns `anchor.serverS + (now() - anchor.receivedAt) / 1000` while ticking, and `anchor.serverS` when not ticking. It re-renders every `TICK_MS` and on `visibilitychange`. `now` defaults to `performance.now`.
  - `ANNOUNCE_MIN_GAP_MS = 10_000`; `Announcement {text: string; isUrgent: boolean}`.
  - `announcementFor(prev: ProgressState, next: ProgressState): Announcement | null`. Its rules, in priority order:
    - a newly set outcome gives an urgent `` `${endedHeading(o)}.` ``;
    - a new `gave_up` gives an urgent `GAVE_UP_MESSAGE`;
    - `live` → `retrying` gives `CONNECTION_LOST_MESSAGE`;
    - `retrying` → `live` gives `"Reconnected."`;
    - a newly added card with tone `fail` gives `` `${title}: ${headline}` ``;
    - a changed `current` gives `` `Step ${index} of ${total}: ${text}` ``;
    - a `queued` phase newly entered gives `"Waiting for the current run to finish."`;
    - anything else gives `null`.
  - `useThrottledAnnouncer(next: Announcement | null, now?: () => number): string` returns the live region's text:
    - an urgent announcement shows at once;
    - another shows at once if `ANNOUNCE_MIN_GAP_MS` has passed since the last shown, else it is held;
    - when the gap ends, only the latest held text shows;
    - a text equal to the one showing is skipped.

- [ ] **Step 1: Write the failing tests**

```ts
test("formats like the server", () => {
  expect([0, 4.2, 59.9, 75, 754.2].map(formatElapsed)).toEqual(["0:00", "0:04", "0:59", "1:15", "12:34"]);
});
test("formats past an hour the way the server does", () => expect(formatElapsed(4500)).toBe("75:00"));
test("the clock is right after a long gap between ticks", ...); // anchor {serverS: 30, receivedAt: 0}; fake now 120_000 with no ticks in between; dispatch visibilitychange → 150
test("the clock stops at the server's last reading when the run ends", ...);
test("holds a burst and speaks only the latest after the gap", () => {
  // t=0 step 1 → shown; t=1 s step 2, t=2 s step 3 → held; t=10 s → "Step 3 of 6: …" shown; step 2 never shown
});
test("an outcome is spoken at once even inside the gap", ...);
test("information cards and log lines are never announced", ...);   // announcementFor across a sizing card and 5 log lines → null
test("a failed design check is announced with its headline", ...);   // → "Design check 1: 1 of 5 checks failed: Endurance"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/format/time.test.ts src/progress/useElapsed.test.tsx src/progress/announce.test.tsx`
Expected: FAIL with `Failed to resolve import`.

- [ ] **Step 3: Implement** the three modules.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/format src/progress && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/format/time.ts web/src/format/time.test.ts web/src/progress/useElapsed.ts web/src/progress/useElapsed.test.tsx web/src/progress/announce.ts web/src/progress/announce.test.tsx
git commit -m "feat: server-anchored elapsed clock and throttled progress announcements" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 9: The Designing view components

**Files:**
- Create: `web/src/progress/DesigningView.tsx`, `ProgressDetails.tsx`, `StageCardView.tsx`, `TechnicalLog.tsx`, `ConnectionNotice.tsx`, `Progress.css`
- Test: `web/src/progress/DesigningView.test.tsx`, `web/src/progress/StageCardView.test.tsx`

**Interfaces:**
- Consumes: `ProgressState`, `CardView`, `LogLine`, `initProgress`, `progressReducer` (Task 7); `useElapsedSeconds`, `formatElapsed`, `useThrottledAnnouncer`, `announcementFor` (Task 8); `ConnectionState`, `GAVE_UP_MESSAGE` (Task 6); `nameOrUntitled` (Phase 2).
- Produces:
  - Copy constants: `QUEUED_TEXT = "Waiting for the current run to finish."`; `CONNECTING_TEXT = "Connecting to the run…"`; `KEEPS_RUNNING_NOTE = "Starting a new design does not stop this run; it keeps going on the server."`; `STEP_STATUS_WORDS = {done: "done", current: "in progress", pending: "to do"}`; `TONE_WORDS = {ok: "Passed", fail: "Did not pass", info: null}`.
  - `StageCardView(props: {card: CardView})` is an `<article aria-labelledby>` holding:
    - an `<h3>` with the title;
    - the tone word (when not null) as text;
    - a `<p>` with the headline;
    - a `<dl>` of lines;
    - a `<ul aria-label="What changed">` of notes, when there are any.
  - `TechnicalLog(props: {lines: LogLine[]; dropped: number})` is a closed `<details>`, summary `` `Technical log (${lines.length} lines)` ``, with an `<ol className="mono">` and, when `dropped > 0`, `` `${dropped} earlier lines not shown.` ``.
  - `ConnectionNotice(props: {state: ConnectionState; onReconnect: () => void})`:
    - `retrying` renders `` `Lost the connection to the server. Reconnecting (attempt ${attempt})…` ``;
    - `gave_up` renders `GAVE_UP_MESSAGE` and a "Reconnect" button;
    - other states render nothing. No live role here: the announcer speaks for it.
  - `ProgressDetails(props: {progress: ProgressState})` holds:
    - an `<ol aria-label="Steps">`, where each item is the step text plus its status word (visually hidden for done and pending), and the current item has `aria-current="step"`;
    - a list of `StageCardView`, keyed by `seq`;
    - `TechnicalLog`.
  - `DesigningView(props: {progress: ProgressState; missionName: string; onReconnect: () => void})` holds:
    - an `h2` "Designing" with `tabIndex={-1}`, focused on mount;
    - the mission name, verbatim, via `nameOrUntitled`;
    - `QUEUED_TEXT` in phase `queued`, or `CONNECTING_TEXT` in phase `waiting`;
    - the current line `` `Step ${index} of ${total}: ${text}` `` with `formatElapsed` of `useElapsedSeconds` in a `.mono` span;
    - `ConnectionNotice`, `ProgressDetails` and `KEEPS_RUNNING_NOTE`;
    - one `<p className="visually-hidden" role="status">` holding the throttled announcement.

    The root is `<section aria-labelledby={headingId} className="designing">`.

- [ ] **Step 1: Write the failing tests**

```tsx
test("the Designing heading takes the focus", ...);
test("shows the current step with the server's words and the clock", () => {
  // progress after JOB_EVENTS up to the 2nd step event, elapsed anchor {serverS: 63, receivedAt: now}
  expect(screen.getByText(/^Step 2 of 6: picking parts/)).toBeInTheDocument();
  expect(screen.getByText("1:03")).toBeInTheDocument();
  expect(screen.getByRole("listitem", { current: "step" })).toHaveTextContent("picking parts");
});
test("a failed card says so in words", ...);           // "Design check 1" article contains "Did not pass" and its note
test("hostile text from the server renders literally", () => {
  // full fixture: the log line "<img src=x onerror=alert(1)>" is text inside the technical log; container.querySelector("img") is null
});
test("queued and connecting say what they wait for", ...);
test("a given-up connection offers Reconnect", ...);    // click → onReconnect called once
test("the technical log is closed and counts its lines", ...);
test("only one status region speaks for the view", ...); // getAllByRole("status") has length 1
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/progress/DesigningView.test.tsx src/progress/StageCardView.test.tsx`
Expected: FAIL with `Failed to resolve import`.

- [ ] **Step 3: Implement** the components and `Progress.css`. Use the existing tokens: `--green` for `ok`, `--red` for `fail` and `--line2` for `info` on the tone edge (always next to the tone word), and `--focus` for the focus ring.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/progress src/test/sourceGuards.test.ts && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/progress
git commit -m "feat: Designing view with steps, stage cards, technical log and connection notice" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 10: `useJobProgress`, the run screen and the ended panel

**Files:**
- Create: `web/src/progress/useJobProgress.ts`, `web/src/progress/RunScreen.tsx`, `web/src/progress/RunEnded.tsx`
- Test: `web/src/progress/useJobProgress.test.tsx`, `web/src/progress/RunEnded.test.tsx`

**Interfaces:**
- Consumes: `watchJob` (Task 6); `progressReducer`, `initProgress` (Task 7); `outcomeFromRunStatus`, `endedHeading`, `RunOutcome` (Task 7); `asRunStatus` (Task 4); `getJson`, `readableMessage` (Phase 2); `DesigningView`, `ProgressDetails` (Task 9).
- Produces:
  - `useJobProgress(jobId: string, signal: AbortSignal): {progress: ProgressState; reconnectNow: () => void}`. It starts `watchJob` in an effect, dispatching `event`, `clock` (with `at = performance.now()`) and `connection` actions.
    - On a `gone` connection with a known `runId`, it does `getJson(` `` `/api/runs/${encodeURIComponent(runId)}` `` `, asRunStatus, signal)`. `outcomeFromRunStatus` then gives the outcome; if that is `null` or the request fails, the outcome is `lost` with the `gone` message, or with `readableMessage(error)`.
    - On `gone` without a `runId`, the outcome is `lost` with the `gone` message.
    - When `visibilitychange` makes the document visible while the connection is `retrying` or `gave_up`, it calls `reconnectNow()`.
    - Nothing dispatches after `signal` aborts.
  - `EndedRun {outcome: RunOutcome; progress: ProgressState; shouldTakeFocus: boolean}`.
  - `RunScreen(props: {jobId: string; missionName: string; signal: AbortSignal; onEnded: (ended: EndedRun) => void})` renders `DesigningView`. When `progress.outcome` becomes non-null, it calls `onEnded` once. `shouldTakeFocus` is true when `document.activeElement` is `<body>` or inside the screen's root.
  - `RESULTS_PENDING_TEXT = "Results open here in the next update."`; `BACK_TO_SHEET = "Back to the mission sheet"`.
  - `RunEnded(props: {ended: EndedRun; onBackToSheet: () => void})` is a `<section aria-labelledby>` holding:
    - an `h2` with `endedHeading` (`tabIndex={-1}`, focused on mount only when `shouldTakeFocus`);
    - the outcome's message when present;
    - for `finished`: `RESULTS_PENDING_TEXT` and the run id in `<code>`;
    - for `failed` and `lost`: the run id when known;
    - the `BACK_TO_SHEET` button;
    - `ProgressDetails` of the ended progress.

  **Phase 4 replaces the `finished` branch of `RunEnded` with the results view; `EndedRun` and `RunOutcome` are its inputs.**

- [ ] **Step 1: Write the failing tests**

```tsx
test("streams the fixture to a finished outcome", ...);   // fakeFetch sse: sseBody(RAW_JOB_EVENTS) → progress.outcome.kind "finished"
test("a job the server forgot falls back to the run's own status", async () => {
  // 1st body: events 0..6 (run_id known) then fail(); reconnect → 404 not_found;
  // GET /api/runs/20261219T101500Z-g1-demo → {run_id, status: "not_converged", message: "…", summary: {verdict: {label: "Does not close"}}, ...}
  expect(result.current.progress.outcome).toMatchObject({ kind: "finished", status: "not_converged", statusLabel: "Does not close" });
});
test("a forgotten job without a run is lost with the server's words", ...);
test("returning to the tab reconnects a stream that was retrying", ...); // state retrying with a 15 s delay; set document.visibilityState "visible" + dispatch → fetch at once
test("aborting the signal stops every update", ...);
// RunEnded.test.tsx
test("finished: the verdict in the heading, results pending, Back to the mission sheet", ...);
test("the ended heading takes focus only when focus was in the run view", ...); // shouldTakeFocus false → focus stays on a rail button
test("a not_started error reads Design not started with the server's hint", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/progress/useJobProgress.test.tsx src/progress/RunEnded.test.tsx`
Expected: FAIL with `Failed to resolve import`.

- [ ] **Step 3: Implement** the hook and the two components.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/progress && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/progress
git commit -m "feat: run screen streaming a job to its outcome, and the ended panel" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 11: Unfinished jobs, history refresh and "Running now" in the rail

**Files:**
- Create: `web/src/run/useActiveJobs.ts`
- Modify: `web/src/rail/useRunHistory.ts`, `web/src/rail/LeftRail.tsx`, `web/src/rail/LeftRail.css`
- Test: `web/src/run/useActiveJobs.test.ts`, `web/src/rail/LeftRail.test.tsx`

**Interfaces:**
- Consumes: `asActiveJobs`, `ActiveJob` (Task 4); `getJson`, `readableMessage` (Phase 2).
- Produces:
  - `useActiveJobs(): {jobs: ActiveJob[]; isLoaded: boolean; error: string | null; refresh: () => void}`. It gets `GET /api/jobs` on mount and on every `refresh()`, aborting the previous request.
  - `RunHistory` gains `refresh: () => void` (refetches page 1, aborting the previous request).
  - `LeftRailProps` gains `activeJobs: ActiveJob[]`, `watchingJobId: string | null` and `onWatch: (job: ActiveJob) => void`. Under "Designs" there is an `<h2>` "Running now" with a list, shown only when `activeJobs` is non-empty:
    - each job reads `` `${nameOrUntitled(mission_name)} · ${state === "running" ? "Running" : "Queued"}` ``;
    - the watched job is plain text with `aria-current="true"`;
    - every other job is a `<button>` with the accessible name `` `Watch ${name}` ``.

- [ ] **Step 1: Write the failing tests**

```ts
test("loads the unfinished jobs and refreshes on demand", ...); // two GETs after refresh(); jobs from the 2nd
test("a failed load keeps the rail usable with the reason", ...);
```
```tsx
test("lists running and queued jobs, and Watch opens one", async () => {
  // activeJobs [{j1 running "Coastal patrol"}, {j2 queued ""}], watchingJobId "j1"
  expect(screen.getByText("Coastal patrol · Running").closest("[aria-current]")).not.toBeNull();
  await user.click(screen.getByRole("button", { name: "Watch Untitled mission" }));
  expect(onWatch).toHaveBeenCalledWith(expect.objectContaining({ job_id: "j2" }));
});
test("no unfinished jobs, no Running now heading", ...);
test("a hostile mission name renders literally", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/run/useActiveJobs.test.ts src/rail`
Expected: FAIL with `Failed to resolve import "./useActiveJobs"`; the rail tests fail on the missing heading.

- [ ] **Step 3: Implement** the hook, `refresh` and the rail section.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/run src/rail && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/run/useActiveJobs.ts web/src/run/useActiveJobs.test.ts web/src/rail
git commit -m "feat: Running now in the rail from GET /api/jobs; history refresh" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 12: The shell: three moments wired end to end, dev runners, docs, full verification

**Files:**
- Create: `web/src/app/useRunMoment.ts`, `scripts/dev_runners.py`, `tests/test_dev_runners.py`
- Modify: `web/src/app/Shell.tsx`, `web/src/app/TopBar.tsx`, `web/src/app/Shell.css`, `README.md`
- Delete: `web/src/app/DesigningPlaceholder.tsx`
- Test: `web/src/app/Shell.test.tsx`, `web/src/app/useRunMoment.test.tsx`

**Interfaces:**
- Consumes: `RunScreen`, `RunEnded`, `EndedRun` (Task 10); `useActiveJobs` (Task 11); `useRunHistory().refresh` (Task 11); `useMissionScope` (Phase 2); `run_design`, `RunHooks`, `RunSpec`, `ApiSettings` (Phase 1).
- Produces:
  - `Moment`, a union:
    - `{kind: "setup"}`;
    - `{kind: "designing"; jobId: string; missionName: string; signal: AbortSignal; isResumed: boolean}`;
    - `{kind: "ended"; ended: EndedRun}`.
  - Copy constants: `ENDED_COMPOSER_REASON = "This design has ended. Back to the mission sheet to change it, or New design to start over."`; `RESUMED_SHEET_REASON = "This view follows a run started earlier; the sheet holds your current draft."`; `ENDED_SHEET_REASON = "Read-only while this run's outcome is shown. Back to the mission sheet to edit it."`
  - `useRunMoment(input)` takes over Phase 2's `useDesignStart`, plus `onWatch`, `onEnded`, `backToSheet` and auto-resume. It keeps `Shell.tsx` well under 800 lines. The transitions:

    | Trigger | Scope | Moment | Sheet | Also |
    |---|---|---|---|---|
    | Design aircraft, started | the start's `scope.renew()` signal travels into the moment | designing, `isResumed: false`, the draft's name | collapsed | `activeJobs.refresh()` |
    | Watch (rail) | `scope.renew()` | designing, `isResumed: true`, the job's `mission_name` | collapsed | — |
    | Auto-resume | `scope.renew()` | designing, as Watch | collapsed | once per page load, on the first `activeJobs` load, only while the moment is setup, the thread is empty and `fieldsSetCount(state) === 0`; prefers the running job, then the first queued |
    | `onEnded` | — | ended | stays collapsed | `history.refresh()`, `activeJobs.refresh()` |
    | Back to the mission sheet | — | setup | expanded | values kept |
    | New design (any moment) | `scope.renew()` | setup | expanded | the Phase 2 reset, then `history.refresh()` and `activeJobs.refresh()` |

    The composer is locked by `DESIGNING_COMPOSER_REASON` while designing and `ENDED_COMPOSER_REASON` once ended. The sheet is read-only by `DESIGNING_SHEET_REASON`, by `RESUMED_SHEET_REASON` when `isResumed`, and by `ENDED_SHEET_REASON` once ended.
  - `TopBar` shows the moment's `missionName` while designing (the draft's name otherwise), and the "Draft" pill only in setup.
  - `scripts/dev_runners.py` (dev only, through `python -m src.api.server --design-runner scripts.dev_runners:slow_run`):
    - `SLOW_RUN_DELAY_S_ENV = "ISR_FORGE_SLOW_RUN_DELAY_S"`, default `20.0`;
    - `slow_run(spec, settings, hooks) -> AgentRunView` calls `run_design` with a `progress` that sleeps the delay before forwarding each line;
    - `failing_run(spec, settings, hooks) -> AgentRunView` forwards lines and raises `RuntimeError("dev: failing after the third step")` on the third step-changing line (`step_of(line) is not None`).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_dev_runners.py
def test_slow_run_delays_every_progress_line(monkeypatch): ...   # monkeypatch run_design and time.sleep; delay env "0.5" → sleep(0.5) per line, lines forwarded in order
def test_failing_run_raises_after_the_third_step(monkeypatch): ...
```
```tsx
// Shell.test.tsx (fakeFetch; GET /api/jobs routed to {jobs: []} unless stated)
test("design streams its steps and lands on Design finished", async () => {
  // POST /api/runs → j1; GET /api/jobs/j1/events → sse: sseBody(RAW_JOB_EVENTS)
  expect(await screen.findByRole("heading", { name: "Designing" })).toHaveFocus();
  expect(await screen.findByRole("heading", { name: "Design finished: Works" })).toHaveFocus();
  expect(calls.filter((c) => c.path === "/api/runs?page=1")).toHaveLength(2);
  expect(screen.getByRole("textbox", { name: /describe/i })).toBeDisabled(); // ENDED_COMPOSER_REASON shown
});
test("a run that fails mid-way lands on Design failed with Back to the mission sheet", async () => {
  // events 0..5 then error {error: "internal", message: "The design failed unexpectedly; details are in the server log."}
  // click Back to the mission sheet → the sheet is editable and Endurance still holds the value set before Design
});
test("New design while a run streams stops watching and lists it under Running now", async () => {
  // ControlledSse for j1; click New design → sse.cancelled true; GET /api/jobs now [{j1 running}] → "Watch <name>" button;
  // click it → heading "Designing" again and a second GET /api/jobs/j1/events
});
test("a reload during a run reconnects to it", async () => {
  // mount with GET /api/jobs → [{job_id: "j9", state: "running", run_id: null, mission_name: "Coastal patrol"}]
  expect(await screen.findByRole("heading", { name: "Designing" })).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  expect(screen.getByText(RESUMED_SHEET_REASON)).toBeInTheDocument();
});
test("a touched draft is not replaced by auto-resume", ...);      // edit a field before GET /api/jobs resolves → stays in setup; Running now lists the job
test("composer and sheet stay locked until Back to the mission sheet", ...);
test("a late event after New design changes nothing", ...);       // push an event into the cancelled ControlledSse → setup screen unchanged
```
Phase 2's test that asserted `"Design started (job j1)"` changes to the `Designing` heading and the stream route.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_dev_runners.py`, then `npx vitest run src/app`
Expected: `ModuleNotFoundError: No module named 'scripts.dev_runners'`; `Failed to resolve import "./useRunMoment"`.

- [ ] **Step 3: Implement** `useRunMoment.ts`, the Shell and TopBar changes, the deletion of `DesigningPlaceholder.tsx` and its CSS, and `scripts/dev_runners.py`.

- [ ] **Step 4: Run the whole web suite, coverage, type check and build**

Run: `npx vitest run && npm run coverage && npx tsc --noEmit && npm run build`
Expected: every file passes; coverage `All files` at 80 % or more on all four measures; no `tsc` output; `✓ built in …`.

- [ ] **Step 5: Run the Python suites this phase touched, plus the API suites**

Run: `pytest tests/test_stage_cards.py tests/test_api_jobs.py tests/test_api_runs.py tests/test_web_job_events.py tests/test_dev_runners.py tests/test_api_run_detail.py tests/test_run_folder.py tests/test_streamlit_free.py tests/test_web_fixtures.py tests/test_api_app.py tests/test_api_guard.py`
Expected: all passed.

- [ ] **Step 6: Manual keyboard and screen-reader check.** Start `ISR_FORGE_SLOW_RUN_DELAY_S=15 .venv/bin/python -m src.api.server --design-runner scripts.dev_runners:slow_run` and `npm run dev`, then open http://127.0.0.1:5173 with VoiceOver on (macOS, Safari and Chrome). Use the keyboard only, and check both themes:
  - Design aircraft moves focus to "Designing", and VoiceOver reads it.
  - Tab order runs rail → Designing heading → Reconnect (when shown) → Technical log summary → composer (disabled, with its reason) → sheet toggle.
  - Step changes are spoken, never more than one per 10 s. Sizing cards are not spoken; a failed design check is.
  - The clock moves every second. Hide the tab for 2 minutes; on return the clock is right at once.
  - Ctrl-C the API mid-run: "Lost the connection… Reconnecting (attempt n)" shows and is spoken once. Start the API again: the stream reconnects, gets 404, and lands on "Lost track of this run" or the run's own outcome. The rail's history lists the folder as Interrupted.
  - New design mid-run: the setup screen comes back, and "Running now" lists the run. Its Watch button returns to the progress with no duplicate cards.
  - Reload mid-run: the page opens on Designing for that run.
  - Restart with `--design-runner scripts.dev_runners:failing_run`: the page lands on "Design failed" with the server's message, and the Back to the mission sheet button keeps the values.

  Record anything found and fixed in the commit message.

- [ ] **Step 7: Update `README.md`.** In "Web UI (development)", replace "progress … come in later phases" with: the Designing screen streams the run (steps, stage cards, technical log), survives reloads and dropped connections, and lists unfinished runs under "Running now"; results and packaging come in later phases. Remove the Phase 2 "Known limitation" paragraph, which "Running now" replaces. Add one line on the dev runners for trying a slow or failing run.

- [ ] **Step 8: Commit**

```bash
git add web/src/app scripts/dev_runners.py tests/test_dev_runners.py README.md
git commit -m "feat: Designing moment wired end to end: stream, outcome, resume and Running now" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

## Self-review

**1. Spec coverage:**

| Requirement | Task |
|---|---|
| Phase 3: streaming step cards from SSE | 5, 6, 7, 9, 12 |
| Phase 3: honest failure cards (a design check that failed and was retuned; a flight-test attempt that missed a limit, with the gain change) | 1 (cards, attempt lines), 9 (tone in words) |
| Phase 3: live numbers as each stage lands | 1, 2 (card in the `stage` event; open question 1) |
| Goal 2: the run streams in as steps with real numbers | 1, 2, 7, 9 |
| Goal 5: no numbers computed in the browser | Global Constraints; Task 8 formats only, and adds wall-clock seconds to the server's reading (open question 5) |
| Decision 2: the flight-test card shows every attempt when the flight stage lands, not live per attempt | 1 (`sitl_report.json` card) |
| Decision 5: a refreshed page reconnects and replays from the start; a queued run shows "waiting for the current run"; a restart mid-run leaves an interrupted folder | 3 (`GET /api/jobs`), 6 (replay with de-duplication), 9 (`QUEUED_TEXT`), 10 (404 fallback), 12 (auto-resume) |
| Decision 12: text nodes only | Global Constraints; Task 9 hostile-text test; the Phase 2 source guard still runs |
| Non-goal: no Stop/cancel | Global Constraints; `KEEPS_RUNNING_NOTE` |
| Architecture: the sheet collapses to a rail while designing | 12 (Phase 2's collapse kept) |
| Streamlit parity: step labels, the technical log, the final verdict label with elapsed time, the error message | 2 (`log`, `status_label`, `elapsed_s`), 9, 10 |
| Phase 2 rulings: an accepted run keeps running after New design; missionScope lifecycle; the moment locks composer and sheet; focus to "Designing"; list values in reference and parse | 12; 6 and 10 (abort); 12; 9 and 10; 4 |
| Phase 4 hand-off | 7 (`RunOutcome`), 10 (`EndedRun`, `RunEnded`'s finished branch) |

**Gaps found:**
- The `stage` event carried only a file name, so the card snapshot was added (open question 1).
- There was no way to find a job after a reload (open question 2).
- Streamlit's technical log had no stream counterpart (open question 4).
- There was no elapsed reading between steps (open question 5).
- There was no attempt presenter (open question 7).

Cancel is a spec non-goal, so no task builds it. `Last-Event-ID` is deliberately unsupported by the server (decision 5), so the client replays and de-duplicates instead.

**2. Step scan:** every code step names its file, its signatures and the exact strings it must produce: the card headlines, the attempt lines, the connection messages, the reasons and the headings. Every test step lists its assertions, using the fixture's real values. Bodies are left to the implementer, except the stated algorithms: the reconnect rules, the reducer rules and the throttle rule.

**3. Type consistency:**
- `JobEvent`, `TerminalEvent`, `StageCard`, `ActiveJob` and `RunStatusBody` are defined in Task 4 and used unchanged in Tasks 6, 7, 10 and 11.
- `ConnectionState` comes from Task 6 and is used in Tasks 7, 8 and 9.
- `ProgressState`, `RunOutcome`, `endedHeading` and `outcomeFromRunStatus` come from Task 7 and are used in Tasks 8, 9, 10 and 12.
- `EndedRun` comes from Task 10 and is used in Task 12.
- The Python `StageCard.to_json()` keys (`stage`, `title`, `tone`, `headline`, `lines[{label, value}]`, `notes`) match the TypeScript `StageCard`, and Task 3's fixture test pins them.
- `submit(..., describe_stage, mission_name)` is defined in Task 2 and called in Task 3.

**4. Review Focus:** five lines, each pinned to tests in the owning tasks (1, 6, 7, 8, 9, 10, 12).

**5. Proportion:** the code blocks are test assertions and the exact values (the card table, the messages, the constants); no component, hook or reducer body is written out.
