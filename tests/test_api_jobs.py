"""The job manager: one design worker, replayable step/stage events, a surviving worker; SSE formatting and streaming.

Deterministic by construction: every wait is an Event / join / `wait_finished` with a timeout, never a sleep.
"""
import asyncio
import logging
import threading
from typing import Any, Final, Optional

import pytest

from src import pipeline
from src.agent import providers
from src.api.errors import INTERNAL_MESSAGE
from src.api.jobs import (LOG_EVENTS_MAX, LOG_LINE_MAX_CHARS, LOG_OMITTED_TEXT, MAX_QUEUED_JOBS, SERVER_STOPPED_MESSAGE, Job, JobEvent, JobManager, JobQueueFull, RunHooks)
from src.api.sse import HEARTBEAT, format_clock, format_sse, job_stream
from src.ui.agent_service import AgentRunView
from src.ui.progress import StepTracker, plan_steps

QUICK: Final = plan_steps(False, False, False)  # ("size", "parts", "check", "report")
VIEW: Final = AgentRunView("converged", run_id="r1")
TIMEOUT_S: Final[float] = 10.0
MAX_WATCHED_CHUNKS: Final[int] = 500  # at 0.02 s a heartbeat, 10 s: far past the worker taking its next job


def _wait(job: Job, timeout: float = TIMEOUT_S) -> tuple[JobEvent, ...]:
    """Block until the job's terminal event (bounded); return all its events."""
    assert job.wait_finished(timeout), "job did not finish in time"
    return job.events_after(-1)


def _exact_error(event: JobEvent) -> dict:
    """An error event's data without its elapsed time, which must be a number for a job that started."""
    assert event.data["elapsed_s"] >= 0.0
    return {k: v for k, v in event.data.items() if k != "elapsed_s"}


def test_step_events_come_from_the_step_tracker():
    jobs = JobManager()
    def work(h: RunHooks) -> AgentRunView:
        h.progress("run_sizing (iteration 0, overrides none)")
        h.progress("unmapped line")
        return VIEW
    events = _wait(jobs.get(jobs.submit(work, QUICK)))
    assert [e.kind for e in events] == ["queued", "started", "step", "log", "done"]  # the unmapped line is a log
    assert dict(events[3].data)["text"] == "unmapped line"
    step = events[2].data
    assert (step["step_id"], step["index"], step["total"]) == ("size", 1, 4)
    assert step["label"].startswith("Step 1 of 4: sizing the aircraft · 0:0")
    assert step["text"] == "sizing the aircraft" and step["raw"] == "run_sizing (iteration 0, overrides none)"
    assert [e.seq for e in events] == [0, 1, 2, 3, 4]
    assert dict(events[0].data) == {"position": 0}
    done = dict(events[4].data)
    assert done.pop("elapsed_s") >= 0.0
    assert done == {"run_id": "r1", "status": "converged", "message": None, "status_label": "Works"}
    jobs.shutdown(wait=True)


def test_events_replay_identically():
    jobs = JobManager()
    job = jobs.get(jobs.submit(lambda h: VIEW, QUICK))
    _wait(job)
    assert job.events_after(-1) == job.events_after(-1) and job.events_after(1) == job.events_after(-1)[2:]
    jobs.shutdown(wait=True)


def test_second_job_waits_in_queue():  # Review Focus 5
    gate, entered, lock = threading.Event(), threading.Event(), threading.Lock()
    running, peak = [0], [0]
    def blocking(h: RunHooks) -> AgentRunView:
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        entered.set()
        gate.wait(TIMEOUT_S)
        with lock:
            running[0] -= 1
        return VIEW
    jobs = JobManager()
    first, second = jobs.get(jobs.submit(blocking, QUICK)), jobs.get(jobs.submit(blocking, QUICK))
    assert entered.wait(TIMEOUT_S)
    assert [(e.kind, dict(e.data)) for e in second.events_after(-1)] == [("queued", {"position": 1})]
    assert (first.state, second.state) == ("running", "queued")
    gate.set()
    _wait(first)
    _wait(second)
    assert peak[0] == 1 and (first.state, second.state) == ("done", "done")
    jobs.shutdown(wait=True)


def test_stage_events_set_the_run_and_call_back_once():
    folders: list[str] = []
    def work(h: RunHooks) -> AgentRunView:
        h.on_artifact("r1", "requirements.json")
        h.on_artifact("r1", "sizing.json")
        return VIEW
    jobs = JobManager()
    job = jobs.get(jobs.submit(work, QUICK, on_run_folder=folders.append))
    events = _wait(job)
    assert [e.data["name"] for e in events if e.kind == "stage"] == ["requirements.json", "sizing.json"]
    assert folders == ["r1"] and job.run_id == "r1"
    jobs.shutdown(wait=True)


def test_a_failing_run_folder_callback_is_swallowed():
    def boom(run_id: str) -> None:
        raise OSError("disk full")
    def work(h: RunHooks) -> AgentRunView:
        h.on_artifact("r1", "requirements.json")
        return VIEW
    jobs = JobManager()
    events = _wait(jobs.get(jobs.submit(work, QUICK, on_run_folder=boom)))
    assert [e.kind for e in events] == ["queued", "started", "stage", "done"]
    jobs.shutdown(wait=True)


def test_active_run_id_is_the_running_jobs_run():
    stage_seen, gate = threading.Event(), threading.Event()
    def work(h: RunHooks) -> AgentRunView:
        h.on_artifact("r7", "requirements.json")
        stage_seen.set()
        gate.wait(TIMEOUT_S)
        return VIEW
    jobs = JobManager()
    assert jobs.active_run_id() is None
    job = jobs.get(jobs.submit(work, QUICK))
    assert stage_seen.wait(TIMEOUT_S)
    assert jobs.active_run_id() == "r7"
    gate.set()
    _wait(job)
    jobs.shutdown(wait=True)  # joins the worker, so it has cleared the running job
    assert jobs.active_run_id() is None


def test_a_pipeline_error_is_not_started():
    def work(h: RunHooks) -> AgentRunView:
        raise pipeline.PipelineError("aero/CAD needs <OpenVSP>")
    jobs = JobManager()
    job = jobs.get(jobs.submit(work, QUICK))
    last = _wait(job)[-1]
    assert last.kind == "error" and last.data["error"] == "not_started"
    assert last.data["message"] == "aero/CAD needs <OpenVSP>"
    assert job.state == "error"
    jobs.shutdown(wait=True)


def test_an_llm_config_error_is_not_started():
    def work(h: RunHooks) -> AgentRunView:
        raise providers.LLMConfigError("bad model [x](http://evil)")
    jobs = JobManager()
    last = _wait(jobs.get(jobs.submit(work, QUICK)))[-1]
    assert last.data["error"] == "not_started" and last.data["message"] == "bad model [x](http://evil)"
    jobs.shutdown(wait=True)


def test_unexpected_exception_is_generic_and_the_worker_survives():  # Review Focus 3
    def bad(h: RunHooks) -> AgentRunView:
        raise KeyError("/secret/path")
    jobs = JobManager()
    first, second = jobs.get(jobs.submit(bad, QUICK)), jobs.get(jobs.submit(lambda h: VIEW, QUICK))
    assert _exact_error(_wait(first)[-1]) == {"error": "internal", "message": INTERNAL_MESSAGE}
    assert _wait(second)[-1].kind == "done"
    jobs.shutdown(wait=True)


def test_done_message_comes_back_verbatim():
    view = AgentRunView("clarification", message="Which [x](http://evil)\nrange?")
    jobs = JobManager()
    last = _wait(jobs.get(jobs.submit(lambda h: view, QUICK)))[-1]
    assert last.data["elapsed_s"] >= 0.0
    assert {k: v for k, v in last.data.items() if k != "elapsed_s"} == {
        "run_id": None, "status": "clarification", "message": "Which [x](http://evil)\nrange?",
        "status_label": "Needs more information"}
    jobs.shutdown(wait=True)


def test_finished_jobs_are_bounded():
    jobs = JobManager(max_finished=2)
    ids = [jobs.submit(lambda h: VIEW, QUICK) for _ in range(3)]
    _wait(jobs.get(ids[2]))
    assert jobs.get(ids[0]) is None and jobs.get(ids[1]) is not None and jobs.get(ids[2]) is not None
    jobs.shutdown(wait=True)


def test_side_pool_runs_while_the_design_worker_is_busy():
    gate, entered = threading.Event(), threading.Event()
    def blocking(h: RunHooks) -> AgentRunView:
        entered.set()
        gate.wait(TIMEOUT_S)
        return VIEW
    jobs = JobManager()
    job = jobs.get(jobs.submit(blocking, QUICK))
    assert entered.wait(TIMEOUT_S)
    assert jobs.run_side(lambda: 42).result(timeout=TIMEOUT_S) == 42
    assert job.state == "running"
    gate.set()
    _wait(job)
    jobs.shutdown(wait=True)


def test_replay_is_consistent_while_events_append():
    """A reader replaying mid-run always sees a gap-free prefix: seq equals position."""
    count, done_reading = 300, threading.Event()
    bad_snapshots: list[tuple[JobEvent, ...]] = []
    reads = [0]
    def work(h: RunHooks) -> AgentRunView:
        for _ in range(count):
            h.on_artifact("r1", "f.json")
        return VIEW
    jobs = JobManager()
    job = jobs.get(jobs.submit(work, QUICK))
    def reader() -> None:
        while not done_reading.is_set():
            snap = job.events_after(-1)
            reads[0] += 1
            if [e.seq for e in snap] != list(range(len(snap))):
                bad_snapshots.append(snap)
    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    try:
        _wait(job)
    finally:
        done_reading.set()  # the reader stops even if the job timed out
        thread.join(TIMEOUT_S)
    assert not thread.is_alive() and reads[0] > 0 and bad_snapshots == []
    assert len(job.events_after(-1)) == count + 3
    jobs.shutdown(wait=True)


def test_format_sse_is_one_event_block():
    assert format_sse(JobEvent(3, "stage", {"run_id": "r", "name": "bom.json"})) == \
        'id: 3\nevent: stage\ndata: {"run_id": "r", "name": "bom.json"}\n\n'


def test_step_update_matches_on_message():
    a, b = StepTracker(QUICK, clock=lambda: 0.0), StepTracker(QUICK, clock=lambda: 0.0)
    line = "match_cots: selecting catalog components"
    update = a.step_update(line)
    assert update.label == b.on_message(line) and update.step_id == "parts"
    assert (update.index, update.total, update.text, update.elapsed_s) == (2, 4, "picking parts", 0.0)
    assert a.step_update("unmapped line") is None


async def _collect(job: Job, disconnect_after: int = -1, heartbeat_s: float = 15.0) -> list[str]:
    calls = [0]
    async def is_disconnected() -> bool:
        calls[0] += 1
        return 0 <= disconnect_after < calls[0]
    return [chunk async for chunk in job_stream(job, is_disconnected, poll_s=0.0, heartbeat_s=heartbeat_s)]


def test_stream_replays_from_the_start_and_ends_after_the_terminal_event():
    jobs = JobManager()
    job = jobs.get(jobs.submit(lambda h: VIEW, QUICK))
    events = _wait(job)
    chunks = asyncio.run(_collect(job))
    assert chunks == [format_sse(e) for e in events]
    assert asyncio.run(_collect(job)) == chunks  # a second connection replays the same events
    jobs.shutdown(wait=True)


def test_stream_sends_live_events_and_heartbeats_and_stops_on_disconnect():
    gate, entered = threading.Event(), threading.Event()
    def blocking(h: RunHooks) -> AgentRunView:
        entered.set()
        gate.wait(TIMEOUT_S)
        return VIEW
    jobs = JobManager()
    job = jobs.get(jobs.submit(blocking, QUICK))
    assert entered.wait(TIMEOUT_S)
    chunks = asyncio.run(_collect(job, disconnect_after=3, heartbeat_s=0.0))
    assert chunks[:2] == [format_sse(e) for e in job.events_after(-1)[:2]]  # queued, started
    assert chunks[2:] and all(_is_clock(c) for c in chunks[2:])  # a running job's heartbeat is a clock reading
    gate.set()
    _wait(job)
    jobs.shutdown(wait=True)


def _is_clock(chunk: str) -> bool:
    return chunk.startswith("event: clock\ndata: {\"elapsed_s\": ") and "id:" not in chunk


def test_format_clock_is_one_block_without_an_id():
    assert format_clock(12.34) == 'event: clock\ndata: {"elapsed_s": 12.3}\n\n'


def test_a_connection_gets_the_clock_after_the_replay():
    gate, stepped = threading.Event(), threading.Event()
    def blocking(h: RunHooks) -> AgentRunView:
        h.progress("match_cots: selecting catalog components")
        stepped.set()
        gate.wait(TIMEOUT_S)
        return VIEW
    jobs = JobManager()
    job = jobs.get(jobs.submit(blocking, QUICK))
    assert stepped.wait(TIMEOUT_S)
    chunks = asyncio.run(_collect(job, disconnect_after=1))
    first_blocks = [c.split("\n")[0] for c in chunks]
    assert first_blocks == ["id: 0", "id: 1", "id: 2", "event: clock"]
    assert [c.split("\n")[1] for c in chunks[:3]] == ["event: queued", "event: started", "event: step"]
    assert _is_clock(chunks[3])
    gate.set()
    _wait(job)
    jobs.shutdown(wait=True)


def test_heartbeats_become_clock_readings_once_the_job_runs():
    jobs, running, gate = _blocked_manager()
    queued = jobs.get(jobs.submit(lambda h: VIEW, QUICK))
    waiting = asyncio.run(_collect(queued, disconnect_after=3, heartbeat_s=0.0))
    assert waiting[1:] == [HEARTBEAT] * (len(waiting) - 1) and len(waiting) > 1  # queued: no clock, only comments
    live = asyncio.run(_collect(running, disconnect_after=3, heartbeat_s=0.0))
    assert HEARTBEAT not in live and sum(_is_clock(c) for c in live) >= 2
    gate.set()
    _wait(running)
    jobs.shutdown(wait=True)


# --- fix round 1: shutdown, bounds, logging -------------------------------------------------------------------

def _blocked_manager() -> tuple[JobManager, Job, threading.Event]:
    """A manager whose design worker is busy on a job that runs until `gate` is set."""
    gate, entered = threading.Event(), threading.Event()
    def blocking(h: RunHooks) -> AgentRunView:
        entered.set()
        gate.wait(TIMEOUT_S)
        return VIEW
    jobs = JobManager()
    running = jobs.get(jobs.submit(blocking, QUICK))
    assert entered.wait(TIMEOUT_S)
    return jobs, running, gate


def test_an_open_stream_ends_when_the_manager_shuts_down():  # M1
    jobs, running, gate = _blocked_manager()
    async def shut_down_on_first_poll() -> bool:
        jobs.shutdown(wait=False)
        return False  # the client never disconnects; only the shutdown can end the stream
    async def collect() -> list[str]:
        return [c async for c in job_stream(running, shut_down_on_first_poll, poll_s=0.0)]
    try:
        chunks = asyncio.run(asyncio.wait_for(collect(), TIMEOUT_S))
    finally:
        gate.set()
    last = chunks[-1]
    assert last.startswith("id: 2\nevent: error\n") and SERVER_STOPPED_MESSAGE in last and '"internal"' in last
    jobs.shutdown(wait=True)
    assert running.state == "done"  # the running design is not interrupted (no-cancel non-goal)


def test_queued_jobs_cancelled_at_shutdown_end_with_an_error():  # M2
    jobs, running, gate = _blocked_manager()
    queued = jobs.get(jobs.submit(lambda h: VIEW, QUICK))
    jobs.shutdown(wait=False)
    try:
        assert queued.wait_finished(TIMEOUT_S) and queued.state == "error"
        assert [e.kind for e in queued.events_after(-1)] == ["queued", "error"]
        assert dict(queued.events_after(-1)[-1].data) == {"error": "internal", "message": SERVER_STOPPED_MESSAGE,
                                                          "elapsed_s": None}
    finally:
        gate.set()
    jobs.shutdown(wait=True)
    assert _wait(running)[-1].kind == "done" and jobs.active_run_id() is None


def test_max_finished_must_keep_at_least_one_job():  # M3
    with pytest.raises(ValueError):
        JobManager(max_finished=0)


def test_the_design_queue_is_capped():  # M4
    jobs, running, gate = _blocked_manager()
    try:
        waiting = [jobs.submit(lambda h: VIEW, QUICK) for _ in range(MAX_QUEUED_JOBS)]
        with pytest.raises(JobQueueFull):
            jobs.submit(lambda h: VIEW, QUICK)
    finally:
        gate.set()
    assert all(_wait(jobs.get(job_id))[-1].kind == "done" for job_id in waiting)
    jobs.submit(lambda h: VIEW, QUICK)  # room again once the queue drains
    jobs.shutdown(wait=True)


@pytest.mark.parametrize("exc_type", [SystemExit, KeyboardInterrupt])
def test_a_base_exception_in_a_job_is_logged_and_ends_the_job(exc_type, caplog):  # M6
    def work(h: RunHooks) -> AgentRunView:
        raise exc_type()
    jobs = JobManager()
    with caplog.at_level(logging.ERROR, logger="src.api.jobs"):
        job = jobs.get(jobs.submit(work, QUICK))
        last = _wait(job)[-1]
        jobs.shutdown(wait=True)
    assert _exact_error(last) == {"error": "internal", "message": INTERNAL_MESSAGE}
    assert exc_type.__name__ in caplog.text


# --- Phase 3 task 2: the plan, log lines, stage cards, the verdict label and the clock --------------------------

def _run_to_end(work=lambda h: VIEW, steps=QUICK, **kwargs) -> Job:
    jobs = JobManager()
    job = jobs.get(jobs.submit(work, steps, **kwargs))
    _wait(job)
    jobs.shutdown(wait=True)
    return job


def test_started_carries_the_step_plan():
    job = _run_to_end(steps=("size", "parts", "check", "report"))
    started = next(e for e in job.events_after(-1) if e.kind == "started")
    assert started.data["steps"][1] == {"step_id": "parts", "text": "picking parts"}
    assert [s["step_id"] for s in started.data["steps"]] == ["size", "parts", "check", "report"]


def test_lines_that_do_not_change_the_step_become_log_events():
    def work(h: RunHooks) -> AgentRunView:
        h.progress("run_sizing (iteration 0, overrides none)")
        h.progress("Estimating the BOM cost from the price list")
        return VIEW
    events = _run_to_end(work).events_after(-1)
    tail = [(e.kind, e.data.get("text")) for e in events if e.kind in ("step", "log")][-1]
    assert tail == ("log", "Estimating the BOM cost from the price list")
    log = next(e for e in events if e.kind == "log")
    assert log.data["elapsed_s"] >= 0.0 and set(log.data) == {"text", "elapsed_s"}


def test_stage_events_carry_the_card_and_a_failing_describer_never_stops_the_run(caplog):
    def describe(run_id: str, name: str) -> Optional[dict[str, Any]]:
        if name == "bom.json":
            raise ValueError("bad file")
        return {"title": "Sizing"}
    def work(h: RunHooks) -> AgentRunView:
        h.on_artifact("r1", "sizing.json")
        h.on_artifact("r1", "bom.json")
        return VIEW
    with caplog.at_level(logging.ERROR, logger="src.api.jobs"):
        events = _run_to_end(work, describe_stage=describe).events_after(-1)
    stage = {e.data["name"]: e.data for e in events if e.kind == "stage"}
    assert stage["sizing.json"]["card"] == {"title": "Sizing"} and stage["bom.json"]["card"] is None
    assert events[-1].kind == "done" and "describe" in caplog.text.lower()


def test_a_stage_without_a_describer_has_no_card():
    def work(h: RunHooks) -> AgentRunView:
        h.on_artifact("r1", "sizing.json")
        return VIEW
    stage = next(e for e in _run_to_end(work).events_after(-1) if e.kind == "stage")
    assert stage.data["card"] is None


def test_done_carries_the_verdict_label_and_the_elapsed_time():
    done = _run_to_end().events_after(-1)[-1]
    assert done.data["status_label"] == "Works" and done.data["elapsed_s"] >= 0.0


def test_a_clarification_done_reads_needs_more_information():
    done = _run_to_end(lambda h: AgentRunView("clarification", message="Which range?")).events_after(-1)[-1]
    assert done.data["status_label"] == "Needs more information"


def test_an_unlisted_status_is_its_own_label():
    done = _run_to_end(lambda h: AgentRunView("odd_status")).events_after(-1)[-1]
    assert done.data["status_label"] == "odd_status"


def test_elapsed_is_none_before_start_and_frozen_after_the_end():
    now = [100.0]
    job = Job("j", clock=lambda: now[0])
    assert job.elapsed_s() is None
    job.start(QUICK)
    now[0] = 103.0
    assert job.elapsed_s() == 3.0  # live while running
    now[0] = 105.0
    assert job.finish("done", {"run_id": None, "status": "converged", "message": None}) == 5.0
    now[0] = 500.0
    assert job.elapsed_s() == 5.0
    assert job.events_after(-1)[-1].data["elapsed_s"] == 5.0


def test_unfinished_lists_queued_and_running_jobs_in_submit_order():
    jobs, running, gate = _blocked_manager()
    queued = jobs.get(jobs.submit(lambda h: VIEW, QUICK))
    try:
        assert jobs.unfinished() == (running, queued)
    finally:
        gate.set()
    _wait(queued)
    jobs.shutdown(wait=True)
    assert jobs.unfinished() == ()


def test_the_mission_name_travels_on_the_job():
    jobs = JobManager()
    job = jobs.get(jobs.submit(lambda h: VIEW, QUICK, mission_name="Survey drone"))
    assert job.mission_name == "Survey drone"
    assert jobs.get(jobs.submit(lambda h: VIEW, QUICK)).mission_name == ""
    jobs.shutdown(wait=True)


# --- task 2 review: bounded log events, card must serialise ------------------------------------------------------

def test_a_long_log_line_is_truncated_with_an_ellipsis():
    def work(h: RunHooks) -> AgentRunView:
        h.progress("x" * (LOG_LINE_MAX_CHARS * 3))
        return VIEW
    text = next(e for e in _run_to_end(work).events_after(-1) if e.kind == "log").data["text"]
    assert len(text) == LOG_LINE_MAX_CHARS and text.endswith("…")


def test_log_events_are_capped_and_the_cap_never_drops_steps_stages_or_the_end():
    def work(h: RunHooks) -> AgentRunView:
        for i in range(LOG_EVENTS_MAX + 5):
            h.progress(f"line {i}")
        h.progress("run_sizing (iteration 0, overrides none)")
        h.on_artifact("r1", "sizing.json")
        return VIEW
    events = _run_to_end(work).events_after(-1)
    logs = [e.data["text"] for e in events if e.kind == "log"]
    assert len(logs) == LOG_EVENTS_MAX + 1 and logs[-1] == LOG_OMITTED_TEXT and logs[-2] == f"line {LOG_EVENTS_MAX - 1}"
    assert [e.kind for e in events][-3:] == ["step", "stage", "done"]


def test_a_card_that_is_not_json_becomes_none_and_the_run_goes_on(caplog):
    def work(h: RunHooks) -> AgentRunView:
        h.on_artifact("r1", "sizing.json")
        return VIEW
    with caplog.at_level(logging.ERROR, logger="src.api.jobs"):
        events = _run_to_end(work, describe_stage=lambda r, n: {"title": {1, 2}}).events_after(-1)
    assert next(e for e in events if e.kind == "stage").data["card"] is None
    assert events[-1].kind == "done" and "describe" in caplog.text.lower()


def test_a_job_summary_is_one_snapshot_and_none_once_the_job_has_finished():
    jobs, running, gate = _blocked_manager()
    queued = jobs.get(jobs.submit(lambda h: VIEW, QUICK, mission_name="Q"))
    assert queued.unfinished_summary() == {"job_id": queued.job_id, "state": "queued", "run_id": None,
                                           "mission_name": "Q"}
    assert running.unfinished_summary()["state"] == "running"
    gate.set()
    _wait(queued)
    assert running.unfinished_summary() is None and queued.unfinished_summary() is None
    jobs.shutdown(wait=True)


def test_no_clock_comes_between_heartbeats_and_only_one_follows_the_replay():
    jobs, running, gate = _blocked_manager()
    chunks = asyncio.run(_collect_timed(running, disconnect_after=3, poll_s=0.01, heartbeat_s=60.0))
    assert [c.split("\n")[1] for c in chunks[:2]] == ["event: queued", "event: started"]
    assert [_is_clock(c) for c in chunks] == [False, False, True] and len(chunks) == 3
    gate.set()
    jobs.shutdown(wait=True)


def test_a_job_that_starts_mid_stream_switches_from_keep_alive_to_clock():
    jobs, running, gate = _blocked_manager()
    own_gate = threading.Event()
    queued = jobs.get(jobs.submit(lambda h: own_gate.wait(TIMEOUT_S) and VIEW, QUICK))
    async def watch() -> list[str]:
        seen: list[str] = []
        async def never() -> bool:
            return False
        async for chunk in job_stream(queued, never, poll_s=0.01, heartbeat_s=0.02):
            seen.append(chunk)
            if chunk == HEARTBEAT and not gate.is_set():
                gate.set()  # the worker moves on to the queued job
            if _is_clock(chunk):
                break
            assert len(seen) < MAX_WATCHED_CHUNKS, "still no clock after the worker was freed: heartbeats never became clocks"
        return seen
    seen = asyncio.run(watch())
    assert seen[-1] != HEARTBEAT and _is_clock(seen[-1]) and HEARTBEAT in seen[1:-1]
    assert not any(_is_clock(c) for c in seen[:-1])
    own_gate.set()
    _wait(queued)
    jobs.shutdown(wait=True)


async def _collect_timed(job: Job, disconnect_after: int, poll_s: float, heartbeat_s: float) -> list[str]:
    calls = [0]
    async def is_disconnected() -> bool:
        calls[0] += 1
        return calls[0] > disconnect_after
    return [c async for c in job_stream(job, is_disconnected, poll_s=poll_s, heartbeat_s=heartbeat_s)]
