"""Server-sent events for a job: every connection replays the job's log from seq 0, then follows it live.

`Last-Event-ID` is ignored on purpose (spec decision 5): a refreshed page rebuilds its state from the whole log.
"""
import asyncio
import json
from typing import AsyncIterator, Awaitable, Callable, Final

from src.api.jobs import TERMINAL_KINDS, Job, JobEvent

HEARTBEAT: Final[str] = ": keep-alive\n\n"
POLL_S: Final[float] = 0.25
HEARTBEAT_S: Final[float] = 15.0


def format_sse(event: JobEvent) -> str:
    return f"id: {event.seq}\nevent: {event.kind}\ndata: {json.dumps(dict(event.data))}\n\n"


async def job_stream(job: Job, is_disconnected: Callable[[], Awaitable[bool]], poll_s: float = POLL_S,
                     heartbeat_s: float = HEARTBEAT_S) -> AsyncIterator[str]:
    """Every event from the start, then new ones as they arrive; ends after a terminal event or on disconnect."""
    last_seq = -1
    idle_s = 0.0
    while True:
        events = job.events_after(last_seq)
        for event in events:
            yield format_sse(event)
            last_seq = event.seq
            if event.kind in TERMINAL_KINDS:
                return
        if events:
            idle_s = 0.0
        if await is_disconnected():
            return
        if idle_s >= heartbeat_s:
            yield HEARTBEAT
            idle_s = 0.0
        await asyncio.sleep(poll_s)
        idle_s += poll_s
