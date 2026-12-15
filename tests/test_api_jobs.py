"""The job manager: one design worker, replayable step/stage events, a surviving worker; SSE formatting and streaming.

Deterministic by construction: every wait is an Event / join / `wait_finished` with a timeout, never a sleep.
"""
import asyncio
import logging
import threading
from typing import Final

import pytest

from src import pipeline
from src.agent import providers
from src.api.errors import INTERNAL_MESSAGE
from src.api.jobs import MAX_QUEUED_JOBS, SERVER_STOPPED_MESSAGE, Job, JobEvent, JobManager, JobQueueFull, RunHooks
from src.api.sse import HEARTBEAT, format_sse, job_stream
from src.ui.agent_service import AgentRunView
from src.ui.progress import StepTracker, plan_steps

QUICK: Final = plan_steps(False, False, False)  # ("size", "parts", "check", "report")
VIEW: Final = AgentRunView("converged", run_id="r1")
TIMEOUT_S: Final[float] = 10.0


def _wait(job: Job, timeout: float = TIMEOUT_S) -> tuple[JobEvent, ...]:
    """Block until the job's terminal event (bounded); return all its events."""
    assert job.wait_finished(timeout), "job did not finish in time"
    return job.events_after(-1)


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
    assert step["text"] == "sizing the aircraft" and step["raw"] == "run_sizing (iteration 0, overrides none)"
    assert [e.seq for e in events] == [0, 1, 2, 3]
    assert dict(events[0].data) == {"position": 0}
    assert dict(events[3].data) == {"run_id": "r1", "status": "converged", "message": None}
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
    assert dict(_wait(first)[-1].data) == {"error": "internal", "message": INTERNAL_MESSAGE}
    assert _wait(second)[-1].kind == "done"
    jobs.shutdown(wait=True)


def test_done_message_comes_back_verbatim():
    view = AgentRunView("clarification", message="Which [x](http://evil)\nrange?")
    jobs = JobManager()
    last = _wait(jobs.get(jobs.submit(lambda h: view, QUICK)))[-1]
    assert dict(last.data) == {"run_id": None, "status": "clarification", "message": "Which [x](http://evil)\nrange?"}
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
    assert HEARTBEAT in chunks[2:] and all(c == HEARTBEAT for c in chunks[2:])
    gate.set()
    _wait(job)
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
        assert dict(queued.events_after(-1)[-1].data) == {"error": "internal", "message": SERVER_STOPPED_MESSAGE}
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
    assert dict(last.data) == {"error": "internal", "message": INTERNAL_MESSAGE}
    assert exc_type.__name__ in caplog.text
