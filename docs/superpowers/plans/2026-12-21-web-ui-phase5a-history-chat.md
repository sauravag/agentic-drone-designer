# Web UI Phase 5a (History, reopening and the design chat) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A finished run can be opened from the left rail and behaves exactly like a live one. The rail lists every run, page by page, with where each came from. The results dock holds the run's own design chat, which answers follow-ups with the solver's what-ifs and saves them in Streamlit's format.

**Architecture:** The back end is additive.
- **Streamlit-free modules:**
  - a chat store (`ChatMessage.from_json`, plus reading and writing `design_chat.json`);
  - the chat copy and its row builders;
  - the lineage copy from Streamlit's history.

  Streamlit imports all three, so its tests are the regression proof (spec decision 7).
- **The run JSON** gains the full chat messages, a `chat_info` block and a `lineage` line.
- **A new route**, `POST /api/runs/{id}/chat`, runs the engine's `agent_service.chat` on the side pool. It holds one question per run at a time.

On the web:
- An opened run is the existing `ended` moment. It carries a `ShownRun` whose `progress` is null and whose outcome has a null `jobId`.
- The rail's Earlier rows become buttons, with paging and change lines.
- The results dock shows `RunChat` in place of the draft's thread.

**Tech Stack:**
- React 18.3.1, TypeScript 6.0.3, Vite 8.4.1, Vitest 5.1.2 + jsdom 31.0.1 + Testing Library, `three` 0.187.0 (all as pinned in Phases 2 and 4). **No new npm dependency.**
- Back end: FastAPI (the Phase 1 app), Python 3.12, pytest.

**Spec:** `docs/superpowers/specs/2026-12-15-web-ui-design.md` (approved 2026-12-15). Binding here:
- Goal 4 (chat and history at parity) and Goal 5 (no browser-made numbers);
- the Phase 5 line, for the parts this PR carries: chat, history and lineage, reopening past runs;
- Acceptance: "A follow-up (chat …) on a reopened run matches the same follow-up on the live run", and "reopen the earlier run from history after a restart";
- decisions:
  - 3: a reopened run supports chat exactly like a live run, with chat read from `design_chat.json` in the same format;
  - 5: chat runs on the side pool;
  - 6: with no LLM, the chat input is disabled with a one-line explanation;
  - 7: Streamlit coupling;
  - 8: history is 50 per page, and `origin.json` makes "changed from run X" survive restarts;
  - 9: display strings;
  - 12: text nodes; `/chat` caps input at 2,000 characters and limits calls per minute.

**User decisions (2026-12-21), binding:** Phase 5 ships as two PRs.
- This plan is **5a**: reopen past runs; history with paging and lineage; the run's own chat in the dock; design chat.
- **5b** comes after 5a merges: explore, follow-up suggestion chips, edit-and-rerun with review, the kit editor and `POST /api/runs/{id}/rerun`.

Decisions 1–3 (chips built from the run; one mission-sheet editor for edit-and-rerun, chat proposals and explore options; the kit editor) are 5b's. This plan only shapes the API so 5b fits (decision 8 below).

Also binding: the Phase 4 plan, `docs/superpowers/plans/2026-12-20-web-ui-phase4-results.md`, and its Global Constraints and rulings, which carry over unless restated here.

**Branch:** `feat/web-ui-phase5`, cut from master `3b86e52` (Phases 1–4 merged). Worktree: `.worktrees/web5`.

## Decisions made in this plan (check these)

1. **An opened run is the `ended` moment, not a new kind.**
   - `EndedRun` stays what a live run ends with.
   - A new `ShownRun {outcome; progress: ProgressState | null; shouldTakeFocus}` is what `ResultsScreen`, `RunDock` and `RunEnded` take. `EndedRun` is assignable to it.
   - `RunOutcome.jobId` becomes `string | null`; it is null for a run opened from history.
   - The outcome comes from the rail row's `status` and `status_label` (`outcomeOfListedRun`), so opening costs no extra request. `ResultsScreen` still loads the run JSON by id, as in Phase 4.
2. **Interrupted and failed runs open on the Phase 3 ended panel, with honest words.**
   - An interrupted run reads "Design interrupted" with "The server stopped before this run finished."
   - An error run reads "Design failed" with `DESIGN_FAILED_MESSAGE`.
   - An unknown status reads "Lost track of this run" and names the raw status (Phase 3 rule).
   - A `running` row is not a button; its job is under "Running now", with Watch.
3. **The dock shows the run's own chat, never the draft's thread.**
   - While a run is still designing there is no dock: the Designing view fills the main area, as in Phase 3. The server refuses chat on the active run with 409.
   - The chat appears in the dock once results show, whether the run was live, watched, resumed after a reload or opened from history. That closes both carries:
     - a watched run shows its own chat;
     - a reload mid-run no longer ends on an empty dock.
   - The draft's thread is still there after Back to the mission sheet.
   - While results show, the main "Describe the mission" composer is not rendered. The dock's "Ask about this design" box is the only composer, so two inputs never compete.
4. **The chat is always open in the dock.** Streamlit opens its expander by itself for `closure` and `airframe`. In the web dock the chat is the dock's main content, so it is always shown, which covers that rule. The airframe opening message shows while the chat is empty (Streamlit's rule).
5. **A chat proposal shows its text, with no button.**
   - Under the answer: "Proposed: Endurance (h) 6 → 3", then "Reviewing and re-running a proposed change comes in a later version."
   - Why not omit it: the answer's text usually refers to the proposal, and hiding it would lose information.
   - Why not a disabled button: it is a dead control a keyboard user tabs onto.
   - The proposal travels as data (`proposal.change`, the `ChangeSet` JSON), so 5b's review consumes it unchanged.
6. **What the chat accepts.**
   - The route takes a chat only for a finished design (`FINISHED_DESIGN_STATUSES`), as Streamlit shows the chat only for designs.
   - It refuses with 409 for:
     - the active run (`busy`);
     - interrupted or error runs (`not_started`, with a sentence);
     - a second question while one is being answered on the same run (`busy`).
   - The limit is `CHAT_CALLS_PER_MINUTE = 20`, a bucket separate from `/parse`'s (controller call: "as for `/parse`").
7. **Errors keep Streamlit's words.**
   - LLM failure: 502 `llm_failed`, "The design assistant could not answer: {error}".
   - Anything unexpected: 500 `internal`, "The design chat failed unexpectedly; details are in the server log."
   - A save failure still answers, with 200 and `warning`: "The chat could not be saved to the run folder; details are in the server log." Streamlit also shows the answer and warns.
   - The no-LLM line is Streamlit's first clause ("The design chat needs an LLM") plus the web's README pointer. Streamlit's "(see Describe it in words)" names a tab the web does not have.
8. **Shaped for 5b without breaking:**
   - `proposal.change` and `proposal.source` ("chat");
   - `lineage.parent_run_id` and the list item's `parent_run_id`;
   - `OriginRecord.kind == "rerun"` already has lineage text (`RERUN_FROM_RUN`);
   - `chat_info` is an object, so 5b's suggestion chips can add keys;
   - the guards drop unknown run-JSON keys, so 5b's saved `explore` key needs no 5a change.
9. **Lineage text on the web names runs by id.**
   - Streamlit numbers runs per session ("from #1"); the web lists every run on disk, so it says "from run <id>". Both come from one function with a `parent_ref` argument.
   - The rail row uses only the summary's lineage and `origin.json` (decision 8: no full load per row). For example: "Longer endurance (from run 20261218T080000Z-ridge, edited)", "from description", or "form (from run …)" for a form run whose parent is not loaded.
   - The opened run's line loads the parent from disk and words the change like Streamlit: "Endurance (h) 2 → 8 (from run …, edited)".
   - Runs with no record (no lineage, no origin) and fresh form runs show no line. Streamlit's "change not recorded" would be noise on every older run.
10. **Two writers, one file.** Streamlit's screen history stays session-only, but its `_save` appends the new question and reply to what is on disk (`append_chat`: `read_chat_history(out_dir) + (question, reply)`), as the web does, so neither UI erases the other's turns, even in sequential use, and no turn is written twice. Only two writers saving in the same instant can lose a turn: the last writer wins. This is a single-user app (spec non-goals), so that is accepted and noted in the README, not locked across processes. (Final-review fix; the first version rewrote the file from Streamlit's session and erased web turns.)
11. **History paging is "Show more", not numbered pages.**
    - Refresh re-reads page 1 and keeps the later rows already loaded (deduplicated by `run_id`).
    - The next page is `floor(items.length / page_size) + 1`, so runs added meanwhile repeat rather than skip.
    - The rail says "Showing N of TOTAL."

## Global Constraints

- The Phase 2, 3 and 4 Global Constraints apply unchanged:
  - exact pins and the toolchain;
  - text nodes only (no `dangerouslySetInnerHTML`, `innerHTML`, `insertAdjacentHTML` or markdown; the source guard stays);
  - only `report_markdown` goes through `parseReport` → `ReportView`;
  - numbers only from the API;
  - the accessibility basics;
  - every file under `web/src`, and every Python file this plan touches, under 800 lines;
  - Effects create a local `AbortController` (StrictMode-safe, ruling F6).
- **No new npm dependency.**
- **Server-formatted display strings only.** In the chat, these are all server strings:
  - each what-if row (`What-if`, `Change`, `Closes`, `MTOW (kg)`, `Group`, `Note`);
  - the stray-number warning;
  - the rounds line;
  - the proposal line;
  - the opening's gates and knob bounds;
  - the lineage line.

  The browser computes nothing from engineering data. Its only arithmetic is the character count (`charCount`), the paging offset and "Showing N of TOTAL".
- **User and LLM text is verbatim.** The API returns chat text, labels and gate details as written. The web renders them as text nodes, with `white-space: pre-wrap` so paragraphs keep their line breaks. Markdown in an answer shows as its characters (decision 12).
- **Parity copy comes from Streamlit.**
  - Copy that is moved is not retyped: Streamlit imports the Streamlit-free module.
  - Web constants that mirror Streamlit strings are pinned by a Python test (`tests/test_web_chat_constants.py`), as Phase 4 pinned `ARCHIVE_LABEL`.
- **Focus and announcement** (Phase 3 and 4 rulings):
  - Opening a run from the rail never moves focus. The row it was opened from becomes `aria-current="true"`, and the results heading is spoken once through `useOutcomeFocusOrAnnouncement(false, heading)`, as for a run that ends while focus is in the rail.
  - The chat list is `role="log"` with `aria-live="polite"`, as the thread is (Phase 2), so a new answer is read once.
  - "Checking what-ifs with sizing + catalog…" is `aria-busy` and not announced.
  - A failed send is spoken once, in the composer's own `role="status"`.
  - After Send, focus stays in the box. "Show more" moves focus to the first new row.
- **Python:** every new or touched API module and every moved helper stays Streamlit-free (`tests/test_streamlit_free.py`). A helper moved out of a Streamlit module is re-imported there unchanged, and `test_streamlit_modules_reuse_the_moved_names` asserts the identity.
- **Python tests:** `pytest` means `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables /Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`, run from the worktree root. Web commands run from `web/`, and `vitest` means `npx vitest run <files>`.
- **TDD:** each task writes its failing tests first and runs them red before implementing.
- **Every commit message ends with:**
  ```
  Co-Authored-By: WOZCODE <contact@withwoz.com>
  Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G
  ```
- **Out of scope** (5b and later):
  - explore and `POST /api/runs/{id}/explore`;
  - follow-up suggestion chips;
  - edit-and-rerun with review, the "Review this change" button and `POST /api/runs/{id}/rerun`;
  - the kit (fabrication) editor;
  - packaging and browser E2E (Phase 6);
  - Stop/cancel (spec non-goals).

## Review Focus

1. **Two questions at once on one run.** A double press, two tabs, or Streamlit and the web together. Expected:
   - the second request is refused with 409 `busy` while the first is answered, and the gate is released after success or failure;
   - the saved file holds every accepted turn in order, never half a file;
   - in the web, Send is off while a question is in flight.

   Tests:
   - Task 5: `a second question while one is answered is 409`, `the gate is released after a failure`;
   - Task 1: `a failed write leaves the old file whole`;
   - Task 10: `a second send while one is in flight sends nothing`.
2. **An old, hand-edited or corrupt `design_chat.json`.** Examples: only `role` and `text`, a `"user"` role, `what_if_results` not a list, a broken proposal. Expected: the run still opens, each bad message is skipped with one warning, the rest show, and a follow-up still works. Tests:
   - Task 1: `an older message with only role and text reads`, `a malformed message is skipped with a warning`;
   - Task 4: `a malformed saved message is skipped and the rest show`.
3. **Hostile text in a question, an answer, a what-if label, a gate detail or a mission name.** Examples: `<img src=x onerror=alert(1)>`, `[x](javascript:alert(1))`, `**bold**`. Expected: verbatim in the JSON, and literal characters in the page; no link or image is created. Tests:
   - Task 4: `user text in the run JSON comes back verbatim` (updated);
   - Task 5: `hostile text comes back verbatim`;
   - Task 10: `answers render as text with their table, warnings and proposal`.
4. **A chat that cannot be answered.** Examples: no LLM, an LLM error, a bug, a full disk, an unknown id, the active run, an interrupted run, a too-long or blank message, the rate limit. Expected:
   - the right status, with Streamlit's words;
   - nothing is written when there is no answer;
   - the box keeps the text and says why once;
   - with no LLM the box is disabled with the one-line reason.

   Tests: Task 5 (one per case) and Task 10 (`a failed send keeps the text and says why once`, `with no LLM the box is off and says why`, `a run that cannot chat says why`).
5. **Paging while runs come and go.** A run finishes while the user pages, or more than 50 runs exist. Expected:
   - no row twice;
   - nothing already shown disappears on refresh;
   - "Show more" appends and focuses the first new row;
   - a failed "Show more" keeps the list and says so.

   Tests:
   - Task 9: `show more appends the next page without duplicates`, `refresh keeps the later rows`, `a failed show more keeps the list and says so`, `show more focuses the first new row`;
   - Task 3: `pages hold fifty` (existing).
6. **Opening a run while another streams.** Expected:
   - the stream is aborted (its late events are never applied);
   - the run keeps going on the server and stays under "Running now";
   - Back returns to the untouched draft.

   Tests: Task 8 `openRun renews the scope and shows the run`; Task 11 `opening a run while one streams stops watching it`.

---

## File Structure

Back end:

| File | Responsibility |
|---|---|
| `src/agent/design_chat.py` | `WhatIfResult.from_json`, `ChatMessage.from_json` |
| `src/ui/chat_store.py` (new) | `message_json`, `write_chat`, `read_chat_history` |
| `src/ui/chat_text.py` (new) | chat copy constants, what-if rows, stray, rounds and proposal text, opening parts |
| `src/ui/chat_panel.py` | imports the store and the copy (behaviour unchanged) |
| `src/ui/run_lineage.py` (new) | Streamlit's history wording, with a `parent_ref`; listing and detail lineage text |
| `src/ui/history.py` | imports `run_lineage` (behaviour unchanged) |
| `src/ui/run_folder.py` | `_lineage` becomes public `lineage_of` |
| `src/ui/run_index.py` | `RunListItem.change_text`; origin parent fallback |
| `src/api/chat_payload.py` (new) | chat display JSON, `chat_info`, `chat_closed_reason` |
| `src/api/chat_service.py` (new) | `ask`, `ChatTurn`, `ChatClosed`, `ChatGate` |
| `src/api/routes_chat.py` (new) | `POST /api/runs/{run_id}/chat` |
| `src/api/run_detail.py`, `src/api/routes_runs.py` | `chat`, `chat_info`, `lineage`; parent loading; `run_dir_or_404` made public |
| `src/api/app.py`, `src/api/limits.py`, `src/api/schema_payload.py` | the chat router, limiter and gate; `CHAT_CALLS_PER_MINUTE`; `limits.chat_max_chars` |
| `tests/test_chat_store.py`, `test_chat_text.py`, `test_run_lineage.py`, `test_api_run_chat_detail.py`, `test_api_chat.py`, `test_api_reopened_followup.py`, `test_web_chat_constants.py` (new) | tests |
| `tests/test_run_index.py`, `test_api_run_detail.py`, `test_streamlit_free.py` | additions |

Front end (`web/`):

| File | Responsibility |
|---|---|
| `src/api/types.ts`, `guards.ts`, `runDetailGuards.ts`, `chatGuards.ts` (new) | `ChatEntry`, `ChatInfo`, `RunLineageText`, `ChatResponse`; `change_text`; `chat_max_chars` |
| `src/test/fixtures/run_detail.json`, `index.ts`, `schema.json` (regenerated) | fixture shapes; `RUN_PAGE` ids; `RUN_PAGE_2` |
| `src/run/runOutcome.ts`, `src/progress/RunScreen.tsx`, `RunEnded.tsx` | nullable `jobId`, `outcomeOfListedRun`, "Design interrupted", `ShownRun`, the question run id |
| `src/app/useRunMoment.ts` | `openRun` |
| `src/rail/useRunHistory.ts`, `LeftRail.tsx`, `LeftRail.css` | paging; Earlier rows as buttons with `aria-current` and change lines |
| `src/results/chatCopy.ts`, `useRunChat.ts`, `ChatEntryView.tsx`, `RunChat.tsx`, `Chat.css` (new) | the design chat |
| `src/results/RunDock.tsx`, `ResultsScreen.tsx`, `src/app/Shell.tsx` | wiring |
| `src/app/reopen.test.tsx`, `src/rail/useRunHistory.test.ts`, `src/results/RunChat.test.tsx`, `useRunChat.test.ts`, `src/api/chatGuards.test.ts` (new) | tests |

---

### Task 1: The chat store: `ChatMessage.from_json`, and `design_chat.json` read and written in Streamlit's format

**Files:**
- Create: `src/ui/chat_store.py`
- Modify:
  - `src/agent/design_chat.py` (`WhatIfResult`, `ChatMessage`; currently lines 72-98);
  - `src/ui/chat_panel.py` (`_message_json` and `_save`, lines 61-79).
- Test: `tests/test_chat_store.py` (new), `tests/test_streamlit_free.py`

**Interfaces:**
- Consumes:
  - `run_folder.read_chat(run_dir) -> tuple[dict, ...]` and `CHAT_FILE`;
  - `fs_atomic.write_text_atomic`;
  - `evaluator.Evaluation`;
  - `ChangeSet`.
- Produces in `src/agent/design_chat.py`:
  - `WhatIfResult.from_json(data: Mapping[str, Any]) -> WhatIfResult`. It reads what `to_json` wrote: `ChangeSet.model_validate({"label": data["label"], **data["change"]})`, then `Evaluation(**data["result"])` or `None`, then `data["error"]` (a `str` or `None`).
  - `ChatMessage.from_json(data: Mapping[str, Any]) -> ChatMessage`:
    - `role` must be `"designer"` or `"agent"` and `text` must be a `str`;
    - `what_if_results`, `rounds`, `stray_numbers` and `proposal` default to `[]`, `0`, `[]` and `None` when absent, because older files have only `role` and `text`.

    Any wrong type raises `ValueError`; pydantic's `ValidationError` is one too.
  - Round-trip law: `[m.to_json() for m in restored] == [m.to_json() for m in original]`. `round_fact` is idempotent, so the briefing JSON is identical.
- Produces in `src/ui/chat_store.py` (Streamlit-free):
  - `message_json(message: ChatMessage) -> dict[str, object]`: `_message_json` moved unchanged (`to_json()` plus `rounds`, `stray_numbers` and `proposal`).
  - `write_chat(run_dir: Path, run_id: str, history: Sequence[ChatMessage]) -> None` writes `{"run_id", "messages": [message_json(m) ...]}` with `indent=2` through `write_text_atomic`. An `OSError` propagates.
  - `read_chat_history(run_dir: Path) -> tuple[ChatMessage, ...]` builds on `read_chat`. A message whose `from_json` raises `ValueError` is skipped, with one `logger.warning` naming the run folder and the message's index.
- `chat_panel._save` calls `write_chat(Path(view.out_dir), view.run_id, history)` inside its existing `try/except OSError` (log + `st.warning(SAVE_FAILURE)`). `_message_json` becomes `message_json`.

- [ ] **Step 1: Write the failing tests** (`db` as in `test_design_chat.py`; replies from `answer(ScriptedLLM(designer_turns=[...]), _ctx(db), (), "q")`, reusing that file's `_ctx`, `_endurance` and `_final`)

```python
def test_a_message_round_trips_through_json(db):
    turn = DesignerTurn(message="3 h closes", what_ifs=[_endurance(3.0)], proposal=_endurance(3.0), done=True)
    reply = answer(ScriptedLLM(designer_turns=[turn]), _ctx(db), (), "q")
    restored = ChatMessage.from_json(message_json(reply))
    assert message_json(restored) == message_json(reply)
    assert restored.to_json() == reply.to_json() and restored.proposal == reply.proposal
    assert [w.facts() for w in restored.what_ifs] == [w.facts() for w in reply.what_ifs]

def test_write_then_read_gives_the_history_back(tmp_path, db): ...
    # write_chat(tmp_path, "r", (designer, reply)); raw file == {"run_id": "r", "messages": [...]} with each message's keys
    # {"role", "text", "what_if_results", "rounds", "stray_numbers", "proposal"}; read_chat_history(tmp_path) round-trips
def test_an_older_message_with_only_role_and_text_reads(tmp_path):
    (tmp_path / CHAT_FILE).write_text(json.dumps({"messages": [{"role": "designer", "text": "hi"}]}))
    assert read_chat_history(tmp_path) == (ChatMessage(role="designer", text="hi"),)

@pytest.mark.parametrize("bad", [{"role": "user", "text": "x"}, {"role": "agent", "text": 3},
                                 {"role": "agent", "text": "x", "what_if_results": "no"},
                                 {"role": "agent", "text": "x", "rounds": "two"},
                                 {"role": "agent", "text": "x", "proposal": {"label": ""}}])
def test_a_malformed_message_is_skipped_with_a_warning(tmp_path, caplog, bad): ...
    # messages [good, bad, good] → the two good ones; one warning naming index 1
def test_a_failed_write_leaves_the_old_file_whole(tmp_path, monkeypatch): ...
    # monkeypatch os.replace to raise OSError → write_chat raises OSError; the earlier file still reads the same
```
Append `"src.ui.chat_store"` to `STREAMLIT_FREE`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_chat_store.py tests/test_streamlit_free.py`
Expected: `ModuleNotFoundError: No module named 'src.ui.chat_store'`.

- [ ] **Step 3: Implement** `from_json`, `chat_store.py` and the `chat_panel` switch.

- [ ] **Step 4: Run the tests, with the chat and Streamlit suites as the regression proof**

Run: `pytest tests/test_chat_store.py tests/test_design_chat.py tests/test_run_folder.py tests/test_streamlit_free.py tests/test_ui.py -k "chat or store or folder or streamlit"`
Expected: all passed. Among them, `test_chat_tests_a_what_if_and_hands_a_proposal_to_the_review_panel` (`test_ui.py`) still saves `["designer", "agent"]`.

- [ ] **Step 5: Commit**

```bash
git add src/agent/design_chat.py src/ui/chat_store.py src/ui/chat_panel.py tests/test_chat_store.py tests/test_streamlit_free.py
git commit -m "feat: Streamlit-free chat store: ChatMessage.from_json and design_chat.json in Streamlit's format" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 2: Chat copy and rows move to a Streamlit-free module; the airframe opening in parts

**Files:**
- Create: `src/ui/chat_text.py`
- Modify: `src/ui/chat_panel.py` (constants at lines 33-49; `_plain`, `_note`, `_what_if_rows`, `_has_effect`, the caption lines of `_agent_extras`, `opening_message`, the `"Design chat"` expander title and the spinner text)
- Test: `tests/test_chat_text.py` (new), `tests/test_streamlit_free.py`

**Interfaces:**
- Consumes: `fact_text`, `change_text`, `CHANGE_LABELS`, `OVERRIDE_BOUNDS`, `KnobChanges`, `ChatMessage`, `WhatIfResult`, `AgentRunView`.
- Produces in `src/ui/chat_text.py`:
  - Constants moved verbatim: `MAX_MESSAGE_CHARS`, `PLACEHOLDER`, `LLM_FAILURE`, `CHAT_FAILURE`, `SAVE_FAILURE`, `CHECKED_NOTE`, `OPENING_GATES`, `OPENING_KNOBS`, `AIRFRAME_MODE` and `AUTO_OPEN_MODES`.
  - New names for the literals that were inline:
    - `CHAT_HEADING: Final = "Design chat"`;
    - `SPINNER_TEXT: Final = "Checking what-ifs with sizing + catalog…"`;
    - `STRAY_PREFIX: Final = "Warning: numbers in this answer that no solver result backs: "`;
    - `NO_LLM_SHORT: Final = "The design chat needs an LLM"`.
  - `chat_panel.NO_LLM_CAPTION` becomes `f"{NO_LLM_SHORT} (see Describe it in words)"`, which is the same string as before.
  - `WHAT_IF_COLUMNS: Final = ("What-if", "Change", "Closes", "MTOW (kg)", "Group", "Note")`.
  - `plain(text) -> str`, `what_if_note(what_if) -> str` and `what_if_rows(message, view) -> list[dict[str, str]]`, moved unchanged (keys in `WHAT_IF_COLUMNS` order).
  - `has_effect(message, view) -> bool`, moved unchanged.
  - `stray_numbers_text(numbers: Sequence[str], escape: Callable[[str], str] = str) -> Optional[str]` gives `STRAY_PREFIX + ", ".join(escape(n) ...)`, or `None` when there are no numbers. Streamlit passes `inline`.
  - `rounds_text(rounds: int) -> str` gives `f"{rounds} LLM round{'s' if rounds != 1 else ''} · {CHECKED_NOTE}"`.
  - `proposal_text(message, view) -> Optional[str]` gives `f"Proposed: {change_text(message.proposal, view, plain=True)}"` when `has_effect`, else `None`. Streamlit keeps its bold markdown form.
  - `failed_gate_details(view) -> list[tuple[str, str]]` gives `(g["name"], str(g.get("detail", "")))` for each gate with `passed is False`.
  - `knobs_text() -> str` gives `OPENING_KNOBS.format(knobs=...)`, the same join `opening_message` uses today.
  - `chat_panel.opening_message(view)` composes its markdown from `failed_gate_details` and `knobs_text`. Its output is unchanged.

- [ ] **Step 1: Write the failing tests**

```python
def test_what_if_rows_keep_streamlits_columns_and_cells(quick_view): ...
    # one WhatIfResult with an Evaluation (closes, mtow 4.2, group 2) and one with only an error:
    # [list(r) for r in rows] == [list(WHAT_IF_COLUMNS)] * 2; row 0: Closes "yes", "MTOW (kg)" == fact_text(4.2), Group "2",
    # Note "-"; row 1: Closes "-", "MTOW (kg)" "-", Note == the error text on one line
def test_stray_rounds_and_proposal_texts():
    assert stray_numbers_text(("6.5", "12")) == STRAY_PREFIX + "6.5, 12" and stray_numbers_text(()) is None
    assert rounds_text(1) == "1 LLM round · what-ifs checked with sizing + catalog only"
    assert rounds_text(2).startswith("2 LLM rounds · ")
def test_a_proposal_reads_only_when_it_changes_the_design(quick_view): ...
    # endurance moved → f"Proposed: {change_text(p, quick_view, plain=True)}"; same endurance → None
def test_the_opening_is_built_from_the_same_parts_streamlit_shows(quick_view): ...
    # a view with one failed gate {"name": "reserve", "detail": "<b>20 %</b>"} → failed_gate_details == [("reserve", "<b>20 %</b>")];
    # chat_panel.opening_message(view) == "\n".join([OPENING_GATES, f"- **{inline('reserve')}**: {inline('<b>20 %</b>')}", "", knobs_text()])
```
Extend `test_streamlit_modules_reuse_the_moved_names`:
```python
    assert chat_panel.PLACEHOLDER is chat_text.PLACEHOLDER and chat_panel.SAVE_FAILURE is chat_text.SAVE_FAILURE
    assert chat_panel.NO_LLM_CAPTION == "The design chat needs an LLM (see Describe it in words)"
```
Append `"src.ui.chat_text"` to `STREAMLIT_FREE`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_chat_text.py tests/test_streamlit_free.py`
Expected: `ModuleNotFoundError: No module named 'src.ui.chat_text'`.

- [ ] **Step 3: Implement** the move (no wording changes).

- [ ] **Step 4: Run the tests, with Streamlit's chat tests as the regression proof**

Run: `pytest tests/test_chat_text.py tests/test_chat_store.py tests/test_streamlit_free.py tests/test_ui.py -k "chat or streamlit"`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/ui/chat_text.py src/ui/chat_panel.py tests/test_chat_text.py tests/test_streamlit_free.py
git commit -m "refactor: chat copy, what-if rows and the airframe opening Streamlit-free" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 3: Lineage copy moves out of Streamlit's history; history rows carry their change text

**Files:**
- Create: `src/ui/run_lineage.py`
- Modify:
  - `src/ui/history.py` (constants at lines 23-35, `RunOrigin`, `_lineage_text`, `_other_input_changes`, `_form_diff`, `_form_text`);
  - `src/ui/run_folder.py` (`_lineage` → public `lineage_of`; keep the name `_lineage` as an alias only if a test imports it);
  - `src/ui/run_index.py` (`RunListItem`, `_item`).
- Test: `tests/test_run_lineage.py` (new), `tests/test_run_index.py`, `tests/test_history.py` (unchanged, the regression proof), `tests/test_streamlit_free.py`

**Interfaces:**
- Consumes: `change_text`, `requirements_diff`, `depth_rules.run_depth_of`, `RunLineage`, `OriginRecord`, `read_origin`.
- Produces in `src/ui/run_lineage.py` (Streamlit-free):
  - Moved verbatim: `SOURCE_WORDS`, `FIRST_RUN`, `FROM_DESCRIPTION`, `FIRST_FROM_DESCRIPTION`, `FROM_EXAMPLE`, `NO_CHANGE`, `CHANGE_NOT_RECORDED`, `INPUTS_NOT_RECORDED`, `DEPTH_NOT_RECORDED`, `MAX_FORM_CHANGES`, `RunOrigin`.
  - New: `FORM_FROM_RUN: Final = "form (from run {run_id})"`; `RERUN_FROM_RUN: Final = "re-run (from run {run_id})"`.
  - `run_ref(run_id: str) -> str` gives `f"run {run_id}"` (the web's `parent_ref`).
  - `lineage_label_text(label: str, parent_run_id: str, change_source: Optional[str]) -> str` gives `f"{' '.join(label.split())} (from run {parent_run_id}, {SOURCE_WORDS[source]})"`, or `"… (from run {id})"` when the source is not in `SOURCE_WORDS`.
  - `lineage_text(lineage: RunLineage, parent: Optional[AgentRunView], parent_ref: str) -> str`:
    - with no parent: `lineage_label_text(...)`;
    - otherwise: `f"{change_text(lineage.change_set, parent, plain=True)} (from {parent_ref}, {source})"`.
  - `other_input_changes(old, new)` and `form_diff(parent, view)`, moved unchanged.
  - `form_text(view, parent: Optional[AgentRunView], parent_ref: str) -> str`:
    - `FROM_EXAMPLE` when there is no parent;
    - `f"form: {INPUTS_NOT_RECORDED} (from {parent_ref})"` when either side has no requirements, as today;
    - otherwise `f"form: {form_diff(parent, view)} (from {parent_ref})"`.
  - `parent_run_id_of(view: AgentRunView, origin: Optional[OriginRecord]) -> Optional[str]`: the lineage's parent, else the origin's.
  - `listing_change_text(lineage: Optional[Mapping[str, Any]], origin: Optional[OriginRecord]) -> Optional[str]`, in this order:
    1. a raw summary lineage with a string `parent_run_id` and a string `change_set.label` → `lineage_label_text(label, parent, lineage.get("change_source"))`;
    2. origin `description` → `FROM_DESCRIPTION`;
    3. origin `form` with a parent → `FORM_FROM_RUN`;
    4. origin `rerun` with a parent → `RERUN_FROM_RUN`;
    5. otherwise `None`.
  - `detail_change_text(view, origin, parent: Optional[AgentRunView]) -> Optional[str]`:
    1. `view.lineage` → `lineage_text(view.lineage, parent, run_ref(parent_id))`;
    2. origin `form` with a parent and `parent` loaded → `form_text(view, parent, run_ref(id))`;
    3. otherwise the `listing_change_text(None, origin)` rule.
- `history._change_cell` keeps its logic and calls `lineage_text(view.lineage, parent, f"#{number}")` and `form_text(view, parent, f"#{number}")`. When the parent is not in the session it passes `parent=None`, which gives today's "(from run <id>, …)" text.
- `RunListItem` gains `change_text: Optional[str]`, included in `to_json`. `parent_run_id` falls back to `read_origin(run_dir).parent_run_id` when the summary has no lineage. `_item` reads `origin.json` (one small file per row, the file decision 8 added for this).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_run_lineage.py
def test_lineage_label_text_names_the_run_and_the_source():
    assert lineage_label_text("Longer   wing", "20261213T035849Z-a", "manual") == \
        "Longer wing (from run 20261213T035849Z-a, edited)"
    assert lineage_label_text("x", "20261213T035849Z-a", "mystery") == "x (from run 20261213T035849Z-a)"

def test_listing_change_text_covers_each_origin():
    parent = "20261213T035849Z-a"
    assert listing_change_text(None, OriginRecord(kind="description")) == "from description"
    assert listing_change_text(None, OriginRecord(kind="form", parent_run_id=parent)) == f"form (from run {parent})"
    assert listing_change_text(None, OriginRecord(kind="rerun", parent_run_id=parent)) == f"re-run (from run {parent})"
    assert listing_change_text(None, OriginRecord(kind="form")) is None and listing_change_text(None, None) is None
    lineage = {"parent_run_id": parent, "change_source": "chat", "change_set": {"label": "Longer"}}
    assert listing_change_text(lineage, OriginRecord(kind="description")) == f"Longer (from run {parent}, chat)"

def test_detail_change_text_words_the_change_against_the_parent(run_view): ...
    # a child view with RunLineage(parent_run_id="20261213T035849Z-a", change_set=endurance 2 → 8, change_source="manual"):
    #   with parent=run_view → f"{change_text(cs, run_view, plain=True)} (from run 20261213T035849Z-a, edited)";
    #   with parent=None → lineage_label_text(cs.label, ..., "manual")
    # an origin form run with parent run_view and endurance changed → "form: Endurance (h) 2 → 8 (from run …)" via form_diff
```
```python
# tests/test_run_index.py (appended)
def test_each_row_carries_its_change_text(tmp_path): ...
    # the existing lineage example → change_text == "Longer <b>wing</b> (from run 20261213T035849Z-a, chat)"
def test_a_described_run_reads_from_description(tmp_path): ...
    # origin.json {"kind": "description"} → change_text "from description", parent_run_id None
def test_a_form_run_with_a_parent_lists_the_parent(tmp_path): ...
    # origin form + parent → parent_run_id from origin; change_text FORM_FROM_RUN.format(run_id=parent)
```
Extend `test_streamlit_modules_reuse_the_moved_names`: `history.RunOrigin is run_lineage.RunOrigin and history.FIRST_RUN is run_lineage.FIRST_RUN`. Append `"src.ui.run_lineage"` to `STREAMLIT_FREE`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_run_lineage.py tests/test_run_index.py`
Expected: `ModuleNotFoundError: No module named 'src.ui.run_lineage'`; `AttributeError: 'RunListItem' object has no attribute 'change_text'`.

- [ ] **Step 3: Implement** the move, the web functions, `lineage_of`, and the `run_index` additions.

- [ ] **Step 4: Run the tests, with Streamlit's history tests as the regression proof**

Run: `pytest tests/test_run_lineage.py tests/test_run_index.py tests/test_history.py tests/test_run_folder.py tests/test_streamlit_free.py tests/test_api_runs.py`
Expected: all passed, with `test_history.py` unedited.

- [ ] **Step 5: Commit**

```bash
git add src/ui/run_lineage.py src/ui/history.py src/ui/run_folder.py src/ui/run_index.py tests/test_run_lineage.py tests/test_run_index.py tests/test_streamlit_free.py
git commit -m "feat: lineage copy Streamlit-free; history rows carry where each run came from" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 4: The run JSON carries the full chat, `chat_info` and the lineage line; the web fixture's shapes are aligned

**Files:**
- Create: `src/api/chat_payload.py`
- Modify:
  - `src/api/run_detail.py` (`_chat` at lines 188-191; `run_detail`; `running_placeholder`);
  - `src/api/routes_runs.py` (`get_run` at lines 140-162; `_run_dir` → public `run_dir_or_404`);
  - `web/src/test/fixtures/run_detail.json`.
- Test: `tests/test_api_run_chat_detail.py` (new), `tests/test_api_run_detail.py` (lines 255-266 and the parity test at 390-419), `tests/test_streamlit_free.py`

**Interfaces:**
- Consumes:
  - `chat_text` (Task 2);
  - `read_chat_history` and `write_chat` (Task 1);
  - `detail_change_text` and `parent_run_id_of` (Task 3);
  - `api.tables.table`;
  - `FINISHED_DESIGN_STATUSES`.
- Produces in `src/api/chat_payload.py` (Streamlit-free):
  - `CHAT_NEEDS_DESIGN: Final = "The design chat needs a finished design, and this run did not finish one."`
  - `CHAT_RUN_ACTIVE: Final = "This run is still being designed; ask about it once it finishes."`
  - `chat_closed_reason(view) -> Optional[str]` gives `None` when `view.status in FINISHED_DESIGN_STATUSES`, else `CHAT_NEEDS_DESIGN`.
  - `chat_entry(message, view) -> dict[str, Any]`:
    - `role` and `text`: verbatim;
    - `what_ifs`: `table(what_if_rows(message, view))`, or `None` when there are none;
    - `stray_text`: `stray_numbers_text(message.stray_numbers)`;
    - `rounds_text`: `rounds_text(message.rounds)` for an agent message, else `None`;
    - `proposal`: `None` unless `has_effect`; then `{"label": p.label, "text": proposal_text(message, view), "source": "chat", "change": p.model_dump(mode="json")}`.
  - `chat_json(history, view) -> list[dict]`.
  - `opening_json(view) -> Optional[dict]` gives `None` unless `view.explorer_mode == AIRFRAME_MODE`. Then it gives `{"heading": OPENING_GATES, "gates": [{"name", "detail"}, ...], "knobs": knobs_text()}`.
  - `chat_info(view) -> dict` gives `{"opening": opening_json(view), "closed_reason": chat_closed_reason(view)}`.
- Produces in the run JSON:
  - `run_detail(view, origin, chat: tuple[ChatMessage, ...], parent: Optional[AgentRunView] = None)`;
  - `"chat": chat_json(chat, view)`;
  - `"chat_info": chat_info(view)`;
  - `"lineage"`: `{"text": t, "parent_run_id": parent_run_id_of(view, origin)}` when `t := detail_change_text(view, origin, parent)` is not `None`, else `None`.
  - `running_placeholder` adds `"chat": []`, `"chat_info": {"opening": None, "closed_reason": CHAT_RUN_ACTIVE}` and `"lineage": None`.
  - In `get_run`:
    - the chat is read with `read_chat_history(run_dir)`;
    - the parent comes from `_parent_view(outputs_root, view, origin)`. It is `load_run_view(run_dir_for(root, id))`, or `None` when the id is absent, not a run folder, or raises `ValueError`, with a warning;
    - the active-run branch also sets `chat_info.closed_reason = CHAT_RUN_ACTIVE`.
- The web fixture `run_detail.json`:
  - `origin` becomes `{"kind": "form", "parent_run_id": null}`;
  - `chat` becomes a designer question, plus an agent answer whose text holds `<img src=x onerror=alert(1)>` and `[x](javascript:alert(1))`. The answer has a two-row what-if table with `WHAT_IF_COLUMNS`, a `stray_text`, `rounds_text` `"2 LLM rounds · what-ifs checked with sizing + catalog only"`, and a proposal with `label`, `text` (`"Proposed: Endurance (h) 2 → 3"`), `source` and a `change` object;
  - `chat_info` has an `opening` with two gates and `closed_reason: null`;
  - `lineage` is `{"text": "Endurance (h) 2 → 8 (from run 20261218T080000Z-ridge, edited)", "parent_run_id": "20261218T080000Z-ridge"}`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_api_run_chat_detail.py (a copy of quick_run per test; `_answer(view, db)` = agent_service.chat with a
# ScriptedLLM proposing endurance 3 h, monkeypatched behind make_llm)
def test_the_run_json_carries_each_saved_message_for_display(quick_run, catalog, monkeypatch): ...
    # write_chat(copy, id, (designer, reply)); body["chat"] == chat_json((designer, reply), load_run_view(copy))
    # body["chat"][1]["what_ifs"]["columns"] == list(WHAT_IF_COLUMNS); rounds_text startswith "1 LLM round"
    # proposal["change"] == reply.proposal.model_dump(mode="json") and proposal["text"].startswith("Proposed: ")
    # body["chat"][0] == {"role": "designer", "text": ..., "what_ifs": None, "stray_text": None, "rounds_text": None,
    #                     "proposal": None}
def test_a_proposal_that_changes_nothing_is_not_offered(...): ...
def test_a_malformed_saved_message_is_skipped_and_the_rest_show(...): ...
    # messages [{"role": "user", "text": "x"}, good designer] → one entry, the good one
def test_the_airframe_opening_lists_failed_gates_and_knob_bounds(...): ...
    # edit_summary(explorer_mode="airframe"); critic_log.json last entry with a failed gate →
    # opening == {"heading": OPENING_GATES, "gates": [{"name": ..., "detail": ...}], "knobs": knobs_text()}
def test_chat_info_says_why_a_run_cannot_take_a_question(...): ...
    # converged → closed_reason None; summary removed (interrupted) → CHAT_NEEDS_DESIGN;
    # jobs.active_run_id patched to the id → CHAT_RUN_ACTIVE; running_placeholder(...)["chat_info"]["closed_reason"] == CHAT_RUN_ACTIVE
def test_lineage_reads_like_streamlits_history(...): ...
    # child copy with summary lineage (parent = the quick run id, endurance change, "manual") →
    #   text == f"{change_text(cs, load_run_view(parent_dir), plain=True)} (from run {parent_id}, edited)", parent_run_id == parent_id
    # parent folder absent → lineage_label_text(...); origin description → "from description"; fresh form run → lineage None
```
In `tests/test_api_run_detail.py`:
- `test_user_text_in_the_run_json_comes_back_verbatim` writes `{"role": "designer", "text": "![](http://e)"}` and asserts `body["chat"][0]["text"] == "![](http://e)"`.
- The parity test adds:
```python
    assert set(fixture["origin"]) == {"kind", "parent_run_id"}
    assert {m["role"] for m in fixture["chat"]} == {"designer", "agent"}
    assert _key_sets(fixture["chat"]) == {frozenset(_first(real_chat, "chat messages"))}   # real_chat from a copy with a saved chat
    agent = next(m for m in fixture["chat"] if m["role"] == "agent")
    assert agent["what_ifs"]["columns"] == list(WHAT_IF_COLUMNS) and set(agent["proposal"]) == {"label", "text", "source", "change"}
    assert set(fixture["chat_info"]) == set(real["chat_info"]) and set(fixture["chat_info"]["opening"]) == {"heading", "gates", "knobs"}
    assert set(fixture["lineage"]) == {"text", "parent_run_id"}
```
`real_chat` comes from a quick-run copy given an `airframe` summary, a saved two-message chat and an origin. Append `"src.api.chat_payload"` to `STREAMLIT_FREE`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_api_run_chat_detail.py tests/test_api_run_detail.py`
Expected: `ModuleNotFoundError: No module named 'src.api.chat_payload'`; the parity test fails on `chat_info`.

- [ ] **Step 3: Implement** `chat_payload.py`, the `run_detail` and `get_run` changes, and the fixture.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_api_run_chat_detail.py tests/test_api_run_detail.py tests/test_api_results_rows.py tests/test_streamlit_free.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/api/chat_payload.py src/api/run_detail.py src/api/routes_runs.py web/src/test/fixtures/run_detail.json tests/test_api_run_chat_detail.py tests/test_api_run_detail.py tests/test_streamlit_free.py
git commit -m "feat: run JSON carries the full chat, chat_info and lineage; fixture shapes aligned and checked" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 5: `POST /api/runs/{id}/chat` on the side pool, with its cap, limit, gate and errors

**Files:**
- Create: `src/api/chat_service.py`, `src/api/routes_chat.py`
- Modify:
  - `src/api/app.py` (state and router);
  - `src/api/limits.py`;
  - `src/api/schema_payload.py` (`limits`, line 123);
  - `web/src/test/fixtures/schema.json`, regenerated with `python -m scripts.dump_web_fixtures`.
- Test: `tests/test_api_chat.py` (new), `tests/test_api_schema.py`, `tests/test_web_fixtures.py` (unchanged; it proves the regeneration), `tests/test_streamlit_free.py`

**Interfaces:**
- Consumes:
  - `agent_service.chat` and `llm_problem`;
  - `load_run_view`, `read_chat_history`, `write_chat`;
  - `chat_json`, `chat_closed_reason`, `CHAT_RUN_ACTIVE`;
  - `LLM_FAILURE`, `CHAT_FAILURE`, `SAVE_FAILURE`, `MAX_MESSAGE_CHARS`;
  - `JobManager.run_side`, `RateLimiter`, `run_dir_or_404`.
- Produces in `src/api/limits.py`: `CHAT_CALLS_PER_MINUTE: Final[int] = 20`.
- Produces in `src/api/chat_service.py`:
  - `class ChatClosed(Exception)` with `.message`;
  - `@dataclass(frozen=True) class ChatTurn: view: AgentRunView; history: tuple[ChatMessage, ...]; saved: bool`;
  - `class ChatGate` (a lock and a set): `claim(run_id) -> bool` (False when already claimed) and `release(run_id) -> None`;
  - `ask(run_dir: Path, message: str, db_path: Path) -> ChatTurn`:
    1. load the view;
    2. raise `ChatClosed(reason)` when `chat_closed_reason` is set;
    3. read the history and call `agent_service.chat`;
    4. append the designer turn, then the reply;
    5. `write_chat`. An `OSError` is logged with `logger.exception`, and the turn returns with `saved=False`.

    Nothing is written when `chat` raises.
- Produces in `src/api/routes_chat.py`:
  - `RATE_LIMITED_CHAT_MESSAGE: Final = "Too many questions in a minute. Wait a moment and try again."`;
  - `CHAT_BUSY_MESSAGE: Final = "The assistant is still answering the last question about this run."`;
  - `BLANK_QUESTION: Final = "Write a question first."`;
  - `ChatRequest`: `extra="forbid"`; `message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)`, stripped; a blank message raises `BLANK_QUESTION`.
  - `async post_chat(run_id, body, request) -> dict`. The checks run in this order:
    1. `run_dir_or_404`;
    2. the active run → 409 `busy` `CHAT_RUN_ACTIVE`;
    3. `app.state.chat_limiter.allow()` → 429 `rate_limited`;
    4. `llm_problem()` → 409 `not_started` with the problem;
    5. `app.state.chat_gate.claim` → 409 `busy` `CHAT_BUSY_MESSAGE`;
    6. `await asyncio.wrap_future(jobs.run_side(partial(ask, run_dir, body.message, db_path)))`, with the gate released in `finally`.

    The result maps as follows:
    - `ChatClosed` → 409 `not_started` with its message;
    - `UnsupportedRunError` → 404;
    - `LLMError` → 502 `llm_failed` `LLM_FAILURE.format(error=str(exc))`;
    - `LLMConfigError` and any other `ValueError` re-raise to the handlers (409 / 422);
    - any other `Exception` → `logger.exception` and 500 `internal` `CHAT_FAILURE`.

    It returns `{"chat": chat_json(turn.history, turn.view), "warning": None if turn.saved else SAVE_FAILURE}`.
- `create_app` sets `chat_limiter = RateLimiter(CHAT_CALLS_PER_MINUTE, MINUTE_S)` and `chat_gate = ChatGate()`, and includes `routes_chat.router`.
- `/api/schema` `limits` gains `"chat_max_chars": MAX_MESSAGE_CHARS`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.fixture
def chat_client(quick_run, monkeypatch, request):
    """The quick run copied to a fresh id per test, a key set, a scripted LLM, a fresh limiter and gate."""
    client, _run_id, run_dir = quick_run
    copy = copy_run(run_dir, f"20261221T{request.node.nodeid.__hash__() % 1_000_000:06d}Z-chat")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    llm = ScriptedLLM(designer_turns=[TURN, TURN])
    monkeypatch.setattr(agent_service, "make_llm", lambda: llm)
    monkeypatch.setattr(client.app.state, "chat_limiter", RateLimiter(CHAT_CALLS_PER_MINUTE, 60.0))
    monkeypatch.setattr(client.app.state, "chat_gate", ChatGate())
    return client, copy, llm

def test_a_question_gets_an_answer_saved_in_streamlits_format(chat_client): ...
    # 200; body["chat"] roles ["designer", "agent"], body["warning"] is None; design_chat.json has run_id and each message's
    # keys {"role", "text", "what_if_results", "rounds", "stray_numbers", "proposal"}
def test_the_answer_runs_on_the_side_pool(chat_client, monkeypatch): ...   # spy on app.state.jobs.run_side: called once
def test_without_an_llm_it_is_409_and_nothing_is_written(chat_client, monkeypatch): ...  # delenv the key → 409 not_started
def test_the_question_is_capped_at_2000_characters_and_must_not_be_blank(chat_client): ...  # 2001 → 422; "   " → 422
def test_questions_are_rate_limited(chat_client): ...   # RateLimiter(1, 60) → second is 429 rate_limited
def test_an_unknown_run_is_404(chat_client): ...
def test_the_active_run_is_409(chat_client, monkeypatch): ...   # jobs.active_run_id → the copy's id; message == CHAT_RUN_ACTIVE
def test_an_interrupted_run_cannot_chat(chat_client): ...       # summary removed → 409 not_started, CHAT_NEEDS_DESIGN
def test_a_second_question_while_one_is_answered_is_409(chat_client): ...   # chat_gate.claim(id) first → 409 busy
def test_an_llm_failure_is_502_in_streamlits_words_and_history_is_unchanged(chat_client, monkeypatch): ...
    # ScriptedLLM(fail_on=(DesignerTurn,)) → message == LLM_FAILURE.format(error="scripted failure for DesignerTurn"); no file
def test_the_gate_is_released_after_a_failure(chat_client, monkeypatch): ...   # 502, then a working LLM → 200
def test_an_unexpected_failure_is_500_with_streamlits_words(chat_client, monkeypatch): ...   # agent_service.chat raises RuntimeError
def test_a_save_failure_still_answers_with_a_warning(chat_client, monkeypatch): ...  # chat_service.write_chat raises OSError → 200, SAVE_FAILURE
def test_hostile_text_comes_back_verbatim(chat_client, monkeypatch): ...   # answer "<img src=x onerror=alert(1)> [x](javascript:alert(1))"
def test_the_schema_gives_the_chat_cap(...): ...   # /api/schema limits.chat_max_chars == 2000
```
`TURN = DesignerTurn(message="3 h closes", what_ifs=[_endurance(3.0)], proposal=_endurance(3.0), done=True)`, with `_endurance` from `tests.test_design_chat`. Append `"src.api.chat_service"` and `"src.api.routes_chat"` to `STREAMLIT_FREE`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pytest tests/test_api_chat.py`
Expected: `ModuleNotFoundError: No module named 'src.api.chat_service'`.

- [ ] **Step 3: Implement** the service, the route, the app wiring and the schema limit. Then run `.venv/bin/python -m scripts.dump_web_fixtures`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `pytest tests/test_api_chat.py tests/test_api_schema.py tests/test_api_parse.py tests/test_api_app.py tests/test_web_fixtures.py tests/test_streamlit_free.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add src/api/chat_service.py src/api/routes_chat.py src/api/app.py src/api/limits.py src/api/schema_payload.py web/src/test/fixtures/schema.json tests/test_api_chat.py tests/test_api_schema.py tests/test_streamlit_free.py
git commit -m "feat: POST /api/runs/{id}/chat on the side pool, capped, rate-limited, one question per run" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 6: Acceptance: a follow-up on a reopened run matches the live run, and lineage survives a restart

**Files:**
- Test: `tests/test_api_reopened_followup.py` (new)

**Interfaces:**
- Consumes:
  - `agent_service.run` and `agent_service.chat`;
  - `api_client` and `api_settings`;
  - `chat_json` (Task 4) and `ChatMessage`;
  - `ScriptedLLM`;
  - `G1_ELECTRIC_FW` (`src.ui.examples`) and `form_defaults`.
- Produces: no code. This task fixes behaviour if a test finds a gap: any difference between the live and reopened briefing is a bug in Task 1's round trip or in `load_run_view`, and is fixed there.

- [ ] **Step 1: Write the tests**

```python
Q1, Q2 = "What would close it with less mass?", "And at 2.5 h?"

def test_a_follow_up_on_a_reopened_run_matches_the_live_run(tmp_path, catalog, monkeypatch):
    settings = api_settings(tmp_path, catalog)
    live = agent_service.run(settings.outputs_root, catalog, False, False, lambda m: None, requirements=G1_ELECTRIC_FW)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    live_llm, api_llm = (ScriptedLLM(designer_turns=[TURN_1, TURN_2]) for _ in range(2))
    monkeypatch.setattr(agent_service, "make_llm", lambda: live_llm)
    first = agent_service.chat(live, (), Q1, catalog)
    second = agent_service.chat(live, (ChatMessage("designer", Q1), first), Q2, catalog)
    monkeypatch.setattr(agent_service, "make_llm", lambda: api_llm)
    with api_client(settings) as client:      # a fresh server: the run exists only on disk
        client.post(f"/api/runs/{live.run_id}/chat", json={"message": Q1})
    with api_client(settings) as client:      # restarted: the first turn comes back from design_chat.json
        body = client.post(f"/api/runs/{live.run_id}/chat", json={"message": Q2}).json()
    assert api_llm.calls == live_llm.calls     # the same briefing, round for round, for both questions
    history = (ChatMessage("designer", Q1), first, ChatMessage("designer", Q2), second)
    assert body["chat"] == chat_json(history, live)

def test_changed_from_survives_a_restart(tmp_path, catalog): ...
    # start a quick run with source "description" through POST /api/runs; write a child copy with a summary lineage pointing
    # at it; close the client; a new client lists change_text "from description" and the child's
    # "… (from run <parent>, edited)", and GET of the child has the same lineage text and parent_run_id
```
`TURN_1` checks endurance 3 h and proposes it. `TURN_2` checks 2.5 h and proposes nothing (`_final`-style with one what-if).

- [ ] **Step 2: Run the tests**

Run: `pytest tests/test_api_reopened_followup.py`
Expected: both pass on the Tasks 1–5 code. If either fails, the failure names the differing briefing key; fix the round trip or the reader, then rerun.

- [ ] **Step 3: Run the chat and reader suites together**

Run: `pytest tests/test_api_reopened_followup.py tests/test_api_chat.py tests/test_chat_store.py tests/test_run_folder.py`
Expected: all passed.

- [ ] **Step 4: Commit**

```bash
git add tests/test_api_reopened_followup.py
git commit -m "test: a follow-up on a reopened run matches the live run; lineage survives a restart" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 7: Web types, guards and fixtures for chat, lineage, change text and the chat cap

**Files:**
- Create: `web/src/api/chatGuards.ts`, `web/src/api/chatGuards.test.ts`
- Modify:
  - `web/src/api/types.ts` (`RunListItem` at lines 125-137; `Schema.limits` at line 74; `RunDetail`);
  - `web/src/api/guards.ts` (`runListItem` and `limits`);
  - `web/src/api/runDetailGuards.ts` (`asRunDetail`);
  - `web/src/test/fixtures/index.ts` (`RUN_PAGE` at lines 48-87, and a new `RUN_PAGE_2`).
- Test: `web/src/api/runDetailGuards.test.ts` (line 35), `web/src/api/guards.test.ts`

**Interfaces:**
- Produces (`types.ts`):
  - `ChatProposal {label: string; text: string; source: string; change: Record<string, unknown>}`. `change` is opaque: it is carried for 5b and never read.
  - `ChatEntry {role: string; text: string; what_ifs: DataTable | null; stray_text: string | null; rounds_text: string | null; proposal: ChatProposal | null}`.
  - `ChatOpening {heading: string; gates: {name: string; detail: string}[]; knobs: string}`.
  - `ChatInfo {opening: ChatOpening | null; closed_reason: string | null}`.
  - `RunLineageText {text: string; parent_run_id: string | null}`.
  - `RunDetail` gains `chat: ChatEntry[]`, `chat_info: ChatInfo` and `lineage: RunLineageText | null`.
  - `ChatResponse {chat: ChatEntry[]; warning: string | null}`.
  - `RunListItem` gains `change_text: string | null`; `Schema.limits` gains `chat_max_chars: number | null`.
- Produces (`chatGuards.ts`):
  - `chatEntries(raw: unknown): ChatEntry[]`: a non-list reads `[]`. An entry without string `role` and `text` is dropped. A bad `what_ifs` (the `DataTable` rule of Phase 4) or a bad `proposal` becomes `null`, and the entry stays.
  - `chatInfo(raw: unknown): ChatInfo`: missing reads `{opening: null, closed_reason: null}`; a bad opening reads `null`.
  - `lineageText(raw: unknown): RunLineageText | null`.
  - `asChatResponse(raw: unknown): ChatResponse` throws `ApiRequestError(0, "bad_response", BAD_RESPONSE_MESSAGE)` unless `chat` is a list.
- `asRunDetail` reads `chat`, `chat_info` and `lineage` through these. It still drops `record`, `origin`, `depth` and `viewer_url`.
- `RUN_PAGE` ids become `20261218T090000Z-coast`, `20261218T080000Z-ridge` and `20261218T070000Z-odd`, with the odd one's parent `20261218T080000Z-ridge`. `change_text` values: `null`, `"from description"`, `"Longer endurance (from run 20261218T080000Z-ridge, edited)"`.
- `RUN_PAGE_2`: page 2, one item `20261217T090000Z-older` ("Older mission", converged), `total: 4`, `has_more: false`.

- [ ] **Step 1: Write the failing tests**

```ts
const RUN_ID = /^[0-9]{8}T[0-9]{6}Z-[a-z0-9]+(?:-[a-z0-9]+)*$/;   // src/ui/run_folder.py RUN_ID_PATTERN
test("every fixture run id and parent id is a real run id", () => {
  for (const item of [...RUN_PAGE.items, ...RUN_PAGE_2.items]) {
    expect(item.run_id).toMatch(RUN_ID);
    if (item.parent_run_id !== null) expect(item.parent_run_id).toMatch(RUN_ID);
  }
});
test("reads the fixture's chat, opening and lineage", () => {
  expect(RUN_DETAIL.chat.map((m) => m.role)).toEqual(["designer", "agent"]);
  expect(RUN_DETAIL.chat[1]!.what_ifs!.columns).toEqual(["What-if", "Change", "Closes", "MTOW (kg)", "Group", "Note"]);
  expect(RUN_DETAIL.chat[1]!.proposal!.text).toBe("Proposed: Endurance (h) 2 → 3");
  expect(RUN_DETAIL.chat_info.opening!.gates).toHaveLength(2);
  expect(RUN_DETAIL.lineage!.parent_run_id).toBe("20261218T080000Z-ridge");
});
test("a record from before Phase 5 reads with an empty chat and no lineage", ...);  // delete chat, chat_info, lineage
test("a chat entry without text is dropped; a bad what-if table drops only the table", ...);
test("a bad proposal or opening reads null", ...);
test("asChatResponse needs a chat list", ...);
test("list items read change_text, null when missing; schema limits read chat_max_chars, null when missing", ...);
```
`runDetailGuards.test.ts:35` now checks only `["record", "origin", "depth", "viewer_url"]`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/api`
Expected: `Failed to resolve import "./chatGuards"`, and the run-id test fails on `20261218T090000Z_coast`.

- [ ] **Step 3: Implement** the types, the guards and the fixtures. Update every test that named the old underscore ids.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run && npx tsc --noEmit`
Expected: all passed; `tsc` prints nothing.

- [ ] **Step 5: Commit**

```bash
git add web/src/api web/src/test/fixtures web/src
git commit -m "feat: web types and tolerant guards for the run chat, lineage and change text; fixture ids fixed" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 8: Opened runs as outcomes, and the moment that opens them

**Files:**
- Modify:
  - `web/src/run/runOutcome.ts`;
  - `web/src/progress/RunScreen.tsx` (`EndedRun` at lines 9-14);
  - `web/src/progress/RunEnded.tsx`;
  - `web/src/app/useRunMoment.ts`.
- Test: `web/src/run/runOutcome.test.ts`, `web/src/progress/RunEnded.test.tsx`, `web/src/app/useRunMoment.test.tsx`

**Interfaces:**
- Consumes: `RunListItem`, `MissionScope.renew`, `INTERRUPTED_MESSAGE`, `DESIGN_FAILED_MESSAGE`, `unknownStatusMessage`.
- Produces:
  - `RunOutcome`: `jobId` becomes `string | null` in every variant; null means the run was opened from history. `outcomeFromRunStatus(jobId: string | null, run)`.
  - `INTERRUPTED_CODE = "interrupted"`. `endedHeading` gives `"Design interrupted"` for `failed` with that code.
  - `outcomeOfListedRun(run: RunListItem): RunOutcome | null`:
    - `running` → `null`;
    - `interrupted` → `{kind: "failed", jobId: null, runId, code: INTERRUPTED_CODE, message: INTERRUPTED_MESSAGE, elapsedS: null}`;
    - `error` → the existing `designFailed(null, runId, null, null)`;
    - a finished status → `{kind: "finished", jobId: null, runId, status, statusLabel: run.status_label, message: null, elapsedS: null}`;
    - anything else → `lost` with `unknownStatusMessage`.
  - `ShownRun {outcome: RunOutcome; progress: ProgressState | null; shouldTakeFocus: boolean}` in `RunScreen.tsx`, and `EndedRun extends ShownRun {progress: ProgressState}`.
  - `Moment`'s `ended` variant carries `ended: ShownRun`.
  - `RunEnded({ended: ShownRun, ...})` renders `ProgressDetails` only when `progress !== null`. Its `question` branch now shows `RunIdLine` (the Phase 3 carry).
  - `useRunMoment` returns `openRun(run: RunListItem): void`:
    1. `outcomeOfListedRun`; a null return does nothing;
    2. `scope.renew()`, which stops watching a stream;
    3. `setMoment({kind: "ended", ended: {outcome, progress: null, shouldTakeFocus: false}, missionName: run.mission_name})`;
    4. `setSheetCollapsed(true)`.

    `onEnded`'s match on `jobId` is unchanged; a null `jobId` never matches a designing job.

- [ ] **Step 1: Write the failing tests**

```ts
test("an earlier run reads as its outcome, with no job", () => {
  const [coast, ridge, odd] = RUN_PAGE.items;
  expect(outcomeOfListedRun(coast!)).toEqual({ kind: "finished", jobId: null, runId: coast!.run_id, status: "converged",
    statusLabel: "Works", message: null, elapsedS: null });
  expect(endedHeading(outcomeOfListedRun(ridge!)!)).toBe("Design failed");
  expect(outcomeOfListedRun(odd!)).toMatchObject({ kind: "lost", message: "The server reported status mystery." });
  expect(outcomeOfListedRun({ ...coast!, status: "running" })).toBeNull();
});
test("an interrupted run reads Design interrupted with the server-stopped sentence", ...);
test("a question shows its run id", ...);                     // RunEnded.test.tsx
test("an opened run's panel has no steps to unfold", ...);     // progress null → no "Steps" details
test("openRun renews the scope and shows the run", ...);       // useRunMoment.test.tsx: the old signal is aborted;
                                                                // moment.kind "ended", jobId null, missionName from the row
test("openRun ignores a running row", ...);
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/run/runOutcome.test.ts src/progress/RunEnded.test.tsx src/app/useRunMoment.test.tsx`
Expected: `outcomeOfListedRun is not a function`.

- [ ] **Step 3: Implement** the outcome, `ShownRun`, the `RunEnded` change and `openRun`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/run src/progress src/app && npx tsc --noEmit`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/run web/src/progress web/src/app/useRunMoment.ts web/src/app/useRunMoment.test.tsx
git commit -m "feat: open a past run as an outcome with no job; honest words for interrupted and failed runs" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 9: The rail: Earlier rows open runs, show where they came from, and page beyond the first 50

**Files:**
- Modify: `web/src/rail/useRunHistory.ts`, `web/src/rail/LeftRail.tsx` (`EarlierRun` and `Earlier` at lines 63-96; props), `web/src/rail/LeftRail.css`
- Test: `web/src/rail/useRunHistory.test.ts` (new), `web/src/rail/LeftRail.test.tsx`

**Interfaces:**
- Consumes: `asRunPage`, `getJson`, `readableMessage`, `RunListItem.change_text`.
- Produces:
  - `RunHistory`:
    - `items`, `error`, `refresh` (as before);
    - `hasMore: boolean`, now `items.length < total`;
    - `total: number | null`;
    - `isLoadingMore: boolean`;
    - `loadMoreError: string | null`;
    - `loadMore: () => void`.
  - The rules:
    - **Refresh** fetches page 1. `items` becomes page 1's items followed by the earlier items not among them (deduplicated by `run_id`).
    - **`loadMore`** fetches `` `/api/runs?page=${Math.floor(items.length / page_size) + 1}` `` and appends the items not already listed. It is a no-op while one is in flight.
    - **Abort:** each request has its own `AbortController`, aborted on unmount and by the next refresh.
    - **A failed `loadMore`** keeps the items and sets `loadMoreError`.
  - Copy:
    - `SHOW_MORE = "Show more designs"`;
    - `showingText(shown, total)` gives `` `Showing ${shown} of ${total}.` ``;
    - `LOAD_MORE_FAILED_PREFIX = "Couldn't load more designs:"`.
  - `LeftRailProps` gains:
    - `openRunId: string | null`;
    - `onOpenRun: (run: RunListItem) => void`;
    - `historyTotal: number | null`;
    - `isLoadingMore: boolean`;
    - `loadMoreError: string | null`;
    - `onLoadMore: () => void`.
  - `EarlierRun`:
    - **Most statuses:** an `<li>` holding a `<button type="button" className="rail-open">`. The button holds the dot, the name, the status label and, when `change_text` is not null, `<span className="rail-change">{change_text}</span>`.
    - **The open run:** its `<li>` has `aria-current="true"` and `is-current` when `run.run_id === openRunId`.
    - **A `running` row:** plain text, as today.
  - "Show more designs" shows while `hasMore`, with `aria-busy` while loading. After a load, focus moves to the first new row's button.

- [ ] **Step 1: Write the failing tests**

```ts
// useRunHistory.test.ts
test("show more appends the next page without duplicates", ...);   // page 1 RUN_PAGE (total 4) then RUN_PAGE_2 → 4 items, hasMore false
test("refresh keeps the later rows", ...);                         // after page 2, refresh → still 4 items, page-1 order first
test("a failed show more keeps the list and says so", ...);
test("show more asks for the page after the rows already shown", ...);  // 50 items loaded → GET /api/runs?page=2
// LeftRail.test.tsx
test("an earlier run is a button that opens it", ...);   // click "Coast watch" → onOpenRun(RUN_PAGE.items[0])
test("the open run's row is current", ...);              // openRunId = coast → its li aria-current="true"; others not
test("each row shows where it came from", ...);          // "from description"; "Longer endurance (from run …, edited)"
test("a running row is not a button", ...);
test("show more says how many are shown and focuses the first new row", ...);  // "Showing 3 of 4."
```
The existing "Showing the latest N." test changes to `showingText`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/rail`
Expected: `loadMore is not a function`; no button named "Coast watch".

- [ ] **Step 3: Implement** the hook, the rows and the styles: the button fills the row, a 2 px `var(--focus)` ring, `rail-change` in the muted token, wrapping on narrow rails.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/rail src/app && npx tsc --noEmit`
Expected: all passed. The Shell passes the new props as no-ops until Task 11.

- [ ] **Step 5: Commit**

```bash
git add web/src/rail web/src/app/Shell.tsx
git commit -m "feat: rail opens earlier runs, shows where each came from, and pages past fifty" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 10: The design chat for a run: messages, the opening and the composer

**Files:**
- Create: `web/src/results/chatCopy.ts`, `useRunChat.ts`, `ChatEntryView.tsx`, `RunChat.tsx`, `Chat.css`; `tests/test_web_chat_constants.py`
- Test: `web/src/results/useRunChat.test.ts`, `web/src/results/RunChat.test.tsx` (new)

**Interfaces:**
- Consumes: `postJson`, `asChatResponse`, `readableMessage`, `ChatEntry`, `ChatInfo`, `Meta["llm"]`, `DataTableView`, `charCount`, `clipToChars`, `LLM_DOCS_POINTER`.
- Produces (`chatCopy.ts`):
  - `CHAT_HEADING = "Design chat"`;
  - `CHAT_PLACEHOLDER = "Ask about this design, e.g. what would close it while staying electric?"`;
  - `CHAT_SENDING = "Checking what-ifs with sizing + catalog…"`;
  - `CHAT_NO_LLM = "The design chat needs an LLM"`;
  - `CHAT_BOX_LABEL = "Ask about this design"`;
  - `WHAT_IFS_CAPTION = "What-ifs checked"`;
  - `REVIEW_LATER = "Reviewing and re-running a proposed change comes in a later version."`;
  - `noLlmText()` gives `` `${CHAT_NO_LLM}. ${LLM_DOCS_POINTER}` ``.
- `tests/test_web_chat_constants.py` pins the first four strings against `chat_text.CHAT_HEADING`, `PLACEHOLDER`, `SPINNER_TEXT` and `NO_LLM_SHORT`, using the same regex reading as `test_web_results_constants.py`.
- Produces (`useRunChat.ts`): `useRunChat(runId: string, initial: ChatEntry[]): RunChatState`, where `RunChatState` is `{entries; sending: boolean; error: string | null; warning: string | null; send: (text: string) => Promise<boolean>}`.
  - It POSTs `` `/api/runs/${encodeURIComponent(runId)}/chat` `` with `{message: text}`.
  - **Success:** `entries` becomes `response.chat`; `warning` becomes `response.warning`; `error` is cleared; it returns true.
  - **Failure:** `error` becomes the server's words (`readableMessage`); it returns false.
  - **Already sending:** it returns false and sends nothing.
  - **Abort:** one `AbortController` per send, aborted on unmount, and nothing is set afterwards.
- Produces (`ChatEntryView.tsx`): `ChatEntryView({entry})`.
  - A designer entry is `<p className="chat-designer">`.
  - An agent entry has the avatar and the text (`white-space: pre-wrap`). Then:
    - the what-if table through `DataTableView` with `WHAT_IFS_CAPTION`;
    - `stray_text` as `.chat-warning`;
    - `rounds_text` as `.chat-meta`;
    - `proposal.text`, then `REVIEW_LATER`.

    There is no button.
  - Everything renders as text nodes.
- Produces (`RunChat.tsx`): `RunChat({runId, initial, info, llm, maxChars})` is a `<section aria-labelledby>` with the `h3` `CHAT_HEADING`. Then:
  1. **The opening**, while there are no entries and `info.opening` is set: `heading`, a list of `name: detail` lines, then `knobs`.
  2. **The entries**, in `<ol role="log" aria-live="polite">`.
  3. **The latest `warning`**, if any.
  4. **The composer**, a `<form>`:
     - a visually hidden `<label>` `CHAT_BOX_LABEL`;
     - a `<textarea>` with `CHAT_PLACEHOLDER`, clipped to `maxChars` with `clipToChars`;
     - the count `` `${charCount(text)} / ${maxChars}` ``;
     - Send. Enter sends and Shift+Enter adds a line, as in `Composer`.
  - The box is disabled when `!llm.available`, with the note `noLlmText()`, or when `info.closed_reason !== null`, with that reason as the note.
  - Send is off while sending or while the box is blank.
  - While sending: `<p aria-busy="true">{CHAT_SENDING}</p>`, not announced.
  - An error shows in the composer's own `role="status"`, and the text is kept. On success the box is cleared and focus stays in it.

- [ ] **Step 1: Write the failing tests**

```tsx
test("answers render as text with their table, warnings and proposal", () => {   // RUN_DETAIL.chat
  render(<RunChat runId={RUN_ID} initial={RUN_DETAIL.chat} info={RUN_DETAIL.chat_info} llm={META_HOST.llm} maxChars={2000} />);
  const log = screen.getByRole("log");
  expect(within(log).getByText(/<img src=x onerror=alert\(1\)>/)).toBeInTheDocument();
  expect(log.querySelector("img, a")).toBeNull();
  expect(within(log).getByRole("table", { name: "What-ifs checked" })).toBeInTheDocument();
  expect(within(log).getByText("Proposed: Endurance (h) 2 → 3")).toBeInTheDocument();
  expect(within(log).getByText(REVIEW_LATER)).toBeInTheDocument();
  expect(within(log).queryByRole("button", { name: /review/i })).toBeNull();
});
test("the opening shows only while the chat is empty", ...);
test("sending posts the question, shows the check, and replaces the chat with the server's", ...);
test("a failed send keeps the text and says why once", ...);            // 502 envelope → its message in the status region
test("with no LLM the box is off and says why", ...);                   // META_HOST with llm.available false → noLlmText()
test("a run that cannot chat says why", ...);                           // closed_reason → disabled with that sentence
test("the box stops at the cap and counts", ...);                       // maxChars 10 → typing 12 chars leaves 10, "10 / 10"
test("a save warning shows under the answer", ...);
// useRunChat.test.ts
test("a second send while one is in flight sends nothing", ...);
test("unmount aborts the request and sets nothing", ...);
```
```python
def test_the_chat_copy_matches_streamlit() -> None: ...   # the four constants, read from chatCopy.ts
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/results/RunChat.test.tsx src/results/useRunChat.test.ts`, then `pytest tests/test_web_chat_constants.py`
Expected: `Failed to resolve import "./RunChat"`; `FileNotFoundError`.

- [ ] **Step 3: Implement** the copy, the hook, the entry view, the chat and its CSS. Use the dock's tokens, light and dark; the what-if table scrolls in its own region (Phase 4 rule).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/results src/test/sourceGuards.test.ts && npx tsc --noEmit`, then `pytest tests/test_web_chat_constants.py`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add web/src/results/chatCopy.ts web/src/results/useRunChat.ts web/src/results/useRunChat.test.ts web/src/results/ChatEntryView.tsx web/src/results/RunChat.tsx web/src/results/RunChat.test.tsx web/src/results/Chat.css tests/test_web_chat_constants.py
git commit -m "feat: the run's design chat: saved answers as text, the airframe opening, and a capped composer" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 11: Wiring: the dock holds the run's chat, opened runs reach the results, the lineage line

**Files:**
- Modify:
  - `web/src/results/RunDock.tsx`;
  - `web/src/results/ResultsScreen.tsx`;
  - `web/src/app/Shell.tsx` (`MomentView`, `LeftRail` props, `Composer`);
  - `web/src/test/shellHarness.tsx` (a results route for `20261218T090000Z-coast`);
  - `web/src/results/Results.css`.
- Test: `web/src/app/reopen.test.tsx` (new), `web/src/results/ResultsScreen.test.tsx`, `web/src/app/Shell.test.tsx`

**Interfaces:**
- Consumes:
  - `ShownRun` and `openRun` (Task 8);
  - the Task 9 rail props;
  - `RunChat` (Task 10);
  - `RunDetail.chat`, `chat_info` and `lineage`;
  - `meta.llm`;
  - `schema.limits.chat_max_chars ?? schema.limits.description_max_chars`.
- Produces:
  - `RunDock({run: ShownRun, chat: ReactNode})` is `<aside aria-label="Design chat">`. It holds:
    - `chat`;
    - `designedInText` when the outcome has an `elapsedS`;
    - the folded "Steps and stage cards", only when `run.progress !== null`.
  - `ResultsScreen({run: ShownRun, missionName, llm, chatMaxChars, onBackToSheet})`:
    - the dock gets `<RunChat key={detail.run_id} runId initial={detail.chat} info={detail.chat_info} llm maxChars={chatMaxChars} />` once loaded, and `null` before;
    - under the heading, `<p className="results-lineage">{detail.lineage.text}</p>` when loaded and present.
  - `Shell`:
    - `MomentView` no longer takes `renderThread` for results. The thread renders only in setup.
    - The main `Composer` is not rendered while the results screen shows (`moment.kind === "ended" && moment.ended.outcome.kind === "finished"`).
    - `LeftRail` gets:
      - `openRunId`: `moment.kind === "ended" ? moment.ended.outcome.runId : null`;
      - `onOpenRun={design.openRun}`;
      - the paging props from `useRunHistory`.

- [ ] **Step 1: Write the failing tests** (`reopen.test.tsx`, with the `shellHarness` helpers)

```tsx
test("an earlier run opens on its results, its row current, the heading spoken not focused", async () => {
  const { user } = renderShell(META_HOST, COAST_RESULTS);
  await user.click(await screen.findByRole("button", { name: /Coast watch/ }));
  const heading = await finishedHeading();
  expect(heading).not.toHaveFocus();
  expect(screen.getByRole("button", { name: /Coast watch/ })).toHaveFocus();
  expect(screen.getByRole("button", { name: /Coast watch/ }).closest("li")).toHaveAttribute("aria-current", "true");
  expect(await screen.findByText(`${FINISHED}.`)).toBeInTheDocument();      // the status region, once
});
test("an opened run's dock shows its saved chat and asks about this design", ...);
  // dock (complementary "Design chat") has the fixture question; textbox "Ask about this design"; no "Describe the mission" box
test("the lineage line shows under the heading", ...);
test("an interrupted run opens with honest words and Back", ...);   // a row with status interrupted → "Design interrupted"
test("a watched run ends with its own chat in the dock", ...);       // Watch from Running now → done → the dock has the fixture chat
test("a run resumed after a reload ends with its own chat in the dock", ...);  // auto-resume path
test("opening a run while one streams stops watching it", ...);     // stream aborted; "Running now" still lists the job
test("Back from an opened run returns to the draft untouched", ...);
```
In `ResultsScreen.test.tsx` and `Shell.test.tsx`:
- "the dock shows the thread …" becomes "the dock shows the run's chat, Designed in 12:34 and the steps folded away";
- the Phase 4 assertion that the describe box is disabled becomes: it is absent, and the "Ask about this design" box is present.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/app/reopen.test.tsx src/results/ResultsScreen.test.tsx`
Expected: the rail button opens nothing; the dock has no "Ask about this design" box.

- [ ] **Step 3: Implement** the dock, the screen and the Shell wiring. Keep `Shell.tsx` under 800 lines; it is 162 now.

- [ ] **Step 4: Run the whole web suite, coverage, the type check and the build**

Run: `npx vitest run && npm run coverage && npm run build`
Expected:
- every test passes;
- coverage is 80 % or more on all four measures;
- `✓ built`, and `checkChunks.mjs` passes (three stays in its own chunk).

- [ ] **Step 5: Commit**

```bash
git add web/src
git commit -m "feat: the results dock holds the run's own chat; earlier runs open from the rail; lineage under the heading" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

### Task 12: README, the full suites, and the manual Playwright check

**Files:**
- Modify: `README.md` (the "Web UI (development)" paragraph at lines 565-570)

**Interfaces:**
- Consumes: everything above.
- Produces: no code. Fixes found by the manual check go into the task that owns the code, with a regression test, and are listed in this task's commit message.

- [ ] **Step 1: Update `README.md`.**

Replace "Chat, explore and rerun come in Phase 5; packaging in Phase 6." with:

"Earlier runs open from the left rail (every run on disk, 50 at a time, each with where it came from), even after a restart, and behave like the live run. The results dock holds the run's design chat: ask a follow-up and the assistant checks what-ifs with sizing + catalog before it answers; the chat is saved to the run folder in the same `design_chat.json` the Streamlit app writes (each UI adds its turns to what is already saved, so neither erases the other's; only two questions saved in the same instant can lose one, the last writer's). Explore, edit-and-rerun and the kit settings editor come in Phase 5b; packaging in Phase 6."

- [ ] **Step 2: Run the Python suites this phase touched, plus the API and Streamlit suites**

Run: `pytest tests/test_chat_store.py tests/test_chat_text.py tests/test_run_lineage.py tests/test_run_index.py tests/test_history.py tests/test_run_folder.py tests/test_design_chat.py tests/test_api_run_chat_detail.py tests/test_api_run_detail.py tests/test_api_chat.py tests/test_api_reopened_followup.py tests/test_api_runs.py tests/test_api_parse.py tests/test_api_schema.py tests/test_api_app.py tests/test_web_fixtures.py tests/test_web_chat_constants.py tests/test_web_results_constants.py tests/test_streamlit_free.py tests/test_ui.py`
Expected: all passed.

- [ ] **Step 3: Run the whole web suite once more**

Run: `npx vitest run && npm run build`
Expected: all passed; `✓ built`.

- [ ] **Step 4: Manual check.**

  **Setup:**
  1. Copy one quick run 55 times under fresh ids, so paging has more than 50 rows. Use a short `.venv/bin/python` snippet calling `tests.api_helpers.copy_run` into a scratch outputs root, with `ISR_FORGE_OUTPUTS_ROOT` pointing there. Give one copy a lineage summary and one an `origin.json` of kind `description`. Delete `run_summary.json` from one (interrupted).
  2. Start `.venv/bin/python -m src.api.server` and `npm run dev`. If no key is set, check the no-LLM path; with an OpenRouter key in `.env`, check a real answer.

  **Playwright pass.** Take screenshots into the worktree's `.superpowers/sdd/2026-12-21-web-ui-phase5a-history-chat/screens/`:
  - the rail with change lines; "Show more designs" twice, then "Showing 56 of 56." with no duplicates;
  - open a converged run: the results load, the row is current, and the lineage line shows. The dock shows the chat (or its no-LLM line), and there is no "Describe the mission" box;
  - open the interrupted run: "Design interrupted" with the sentence and Back;
  - ask a question (with a key):
    - "Checking what-ifs…" shows;
    - the answer shows with its what-if table, the rounds line and any proposal text with the review-later note;
    - `design_chat.json` in the folder has the two new messages;
  - stop and restart the API, reload, and open the same run: the chat is there. Ask a second question, and it answers with the first in its history;
  - Back returns to the draft; New design clears it;
  - at 375 px wide: no horizontal page scroll, the dock stacks, and the what-if table scrolls in its own region.

  **Keyboard and VoiceOver** (Safari and Chrome):
  - Tab to an Earlier row and press Enter. Focus stays on the row and the outcome is spoken once (the Phase 4 carry, checked again).
  - Tab order in the dock: log → box → Send.
  - A new answer is read once.
  - A failed send (API stopped) is spoken once and the text stays.
  - "Show more designs" moves focus to the first new row.
  - Focus rings show in both themes.

  Record findings and fixes in the commit message.

- [ ] **Step 5: Commit**

```bash
git add README.md
git commit -m "docs: README for Phase 5a (history, reopening, design chat); manual check notes" -m "Co-Authored-By: WOZCODE <contact@withwoz.com>
Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G"
```

---

## Self-review

**1. Spec coverage:**

| Requirement | Task |
|---|---|
| Goal 4 / Phase 5: history and lineage | 3 (copy and rows), 7 (types), 9 (rail), 11 (lineage line) |
| Phase 5: reopening past runs; decision 3 (reopened = live, chat from `design_chat.json`) | 1 (store), 4 (run JSON), 8 (outcome and moment), 11 (wiring), 6 (acceptance) |
| Acceptance: follow-up on a reopened run = live run | 6 (`test_a_follow_up_on_a_reopened_run_matches_the_live_run`) |
| Acceptance: reopen the earlier run after a restart | 6 (`test_changed_from_survives_a_restart`, two server instances); 12 (manual) |
| Phase 5: chat | 1, 2, 4, 5, 10, 11 |
| Decision 5: chat on the side pool | 5 (`test_the_answer_runs_on_the_side_pool`) |
| Decision 6: no LLM disables the input with one line | 5 (409), 10 (`with no LLM the box is off and says why`) |
| Decision 7: moved helpers, Streamlit tests as the proof | 1, 2, 3 (identity asserts; `test_ui.py`, `test_history.py` unedited) |
| Decision 8: 50 per page; `origin.json` lineage survives restarts | 3, 6, 9 |
| Decision 9: display strings | 2, 4 (every chat figure is a server string) |
| Decision 12: text nodes; 2,000-character cap; per-minute limit | 4, 5, 10 |
| Errors: 409 / 422 / 500 (plus 502 for the LLM, as `/parse`) | 5 |
| Carries: a watched run's chat; a reload mid-run; the question's run id; `useRunHistory` paging; README | 11, 8, 9, 12 |
| Fixture alignment and shape-checking parity | 4 (Python), 7 (`RUN_PAGE` ids) |
| Out of scope, and shaped for 5b | decisions 5 and 8; Global Constraints |

**Gaps found and filled:**
- All of `RUN_PAGE`'s ids, not only the parent, broke `RUN_ID_PATTERN` (Task 7).
- `test_api_run_detail.py` asserted a `"user"` chat role verbatim (Task 4).
- `schema.json` is generated, so the new limit needs a regeneration (Task 5).
- Streamlit's no-LLM caption names a tab the web lacks (decision 7).
- Two concurrent questions could lose a turn; that led to the gate (Task 5).

**2. Step scan:**
- Every code step names its file, signatures and exact strings: copy, status codes, limits, paging arithmetic and fixture values.
- Test steps give names and assertions.
- The stated rules are the ones the signatures leave open:
  - the order of the route's checks;
  - the paging merge;
  - the lineage precedence;
  - the skip-with-warning rule.
- No function body is written out.

**3. Type consistency:**
- `ChatMessage.from_json` and `message_json`: Task 1 → Tasks 4, 5, 6.
- `chat_text` names: Task 2 → Tasks 4, 5, 10.
- `run_lineage` names (`detail_change_text`, `parent_run_id_of`, `listing_change_text`, `FORM_FROM_RUN`): Task 3 → Tasks 4, 6.
- `chat_json`, `chat_closed_reason`, `CHAT_RUN_ACTIVE`: Task 4 → Tasks 5, 6.
- The `ChatEntry`, `ChatInfo`, `RunLineageText`, `ChatResponse` shapes: Task 7 mirrors Task 4's JSON, pinned by the parity test.
- `ShownRun`, `outcomeOfListedRun`, `openRun`: Task 8 → Tasks 9, 11.
- `RunChat` props: Task 10 → Task 11.
- `run_dir_or_404`: Task 4 → Task 5.

**4. Review Focus:** six lines. Each is pinned to tests in its owning task. The fifth (paging) and sixth (opening mid-stream) are the web risks; the first four sit on the new route and the saved file.

**5. Proportion:** the code blocks are test assertions, fixture values and exact copy. No route, guard, hook or component body is written out. Twelve tasks: three Streamlit-free moves (1–3), two server features (4–5), one acceptance gate (6), four web units (7–10), wiring (11) and the check (12).
