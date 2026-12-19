"""Server-sent events for a job: every connection replays the job's log from seq 0, then follows it live.

`Last-Event-ID` is ignored on purpose (spec decision 5): a refreshed page rebuilds its state from the whole log.
"""
import asyncio
import json
from typing import AsyncIterator, Awaitable, Callable, Final

from src.api.jobs import SERVER_STOPPED_MESSAGE, TERMINAL_KINDS, Job, JobEvent

HEARTBEAT: Final[str] = ": keep-alive\n\n"
POLL_S: Final[float] = 0.25
HEARTBEAT_S: Final[float] = 15.0


def format_clock(elapsed_s: float) -> str:
    """A reading of the job's elapsed time. No `id:` line: a clock takes no seq, so a replay never skips an event."""
    return f"event: clock\ndata: {json.dumps({'elapsed_s': round(elapsed_s, 1)})}\n\n"


def format_sse(event: JobEvent) -> str:
    return f"id: {event.seq}\nevent: {event.kind}\ndata: {json.dumps(dict(event.data))}\n\n"


async def job_stream(job: Job, is_disconnected: Callable[[], Awaitable[bool]], poll_s: float = POLL_S,
                     heartbeat_s: float = HEARTBEAT_S) -> AsyncIterator[str]:
    """Every event from the start, then new ones as they arrive.

    A `clock` reading follows the replay and replaces each heartbeat once the job runs.
    Ends after a terminal event, on disconnect, or when the job manager shuts down; in the last case a job that has
    not finished gets a final `error` event here (not in its log), so the page never waits on a stopped server.
    """
    last_seq = -1
    idle_s = 0.0
    is_first_batch = True
    while True:
        # Read the stop flag before the events, so everything appended before the stop is still delivered.
        stopped = job.server_stopped
        events = job.events_after(last_seq)
        for event in events:
            yield format_sse(event)
            last_seq = event.seq
            if event.kind in TERMINAL_KINDS:
                return
        if stopped:
            yield format_sse(JobEvent(last_seq + 1, "error", {"error": "internal", "message": SERVER_STOPPED_MESSAGE}))
            return
        if events:
            idle_s = 0.0
        if is_first_batch:
            is_first_batch = False
            elapsed_s = job.elapsed_s()
            if elapsed_s is not None:  # a queued job has no clock yet
                yield format_clock(elapsed_s)
        if await is_disconnected():
            return
        if idle_s >= heartbeat_s:
            elapsed_s = job.elapsed_s()
            yield HEARTBEAT if elapsed_s is None else format_clock(elapsed_s)
            idle_s = 0.0
        await asyncio.sleep(poll_s)
        idle_s += poll_s
