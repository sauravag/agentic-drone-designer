"""Serve the API with uvicorn so that Ctrl-C (or SIGTERM) also ends open job streams.

uvicorn runs the lifespan's shutdown (which closes the job manager) only after every open response has finished, and
an event stream for a running design never finishes on its own, so without this server uvicorn would keep waiting.
This server sets the job manager's `closed` event in uvicorn's signal handler, the moment shutdown begins: each open
stream sends its final "server stopped" error at its next poll and returns, then uvicorn stops serving and runs the
lifespan shutdown (queued designs end with the same error).

What happens to a design that is running at that moment (OpenVSP and SITL cannot be interrupted):
- Ctrl-C (SIGINT): the server stops answering at once, but the process waits for the running design to finish,
  because the design worker is a non-daemon thread that Python joins at exit. A second Ctrl-C exits without waiting
  (the run folder is left without `run_summary.json` and is listed as interrupted).
- SIGTERM (`docker stop`): after the same graceful shutdown uvicorn re-raises SIGTERM with its default action, which
  ends the process at once, without waiting for the design (its folder is listed as interrupted).

    python -m src.api.server --host 127.0.0.1 --port 8000
"""
import argparse
import importlib
from types import FrameType
from typing import TYPE_CHECKING, Final, Optional, Sequence

import uvicorn
from fastapi import FastAPI

from src.api.jobs import JobManager

if TYPE_CHECKING:
    from src.api.app import DesignRunner

DEFAULT_HOST: Final[str] = "127.0.0.1"
DEFAULT_PORT: Final[int] = 8000


class StreamClosingServer(uvicorn.Server):
    """uvicorn's server with one addition to its signal handler (pyproject pins uvicorn below 1.0 for this hook)."""

    def __init__(self, config: uvicorn.Config, application: FastAPI) -> None:
        super().__init__(config)
        self._application: FastAPI = application

    def handle_exit(self, sig: int, frame: Optional[FrameType]) -> None:
        jobs: Optional[JobManager] = getattr(self._application.state, "jobs", None)  # None before start-up
        # Event.set takes the event's own (non-reentrant) lock, and a second signal can land while the main thread
        # is inside that very set() during jobs.shutdown(). Once the event is set, setting it again is skipped, so
        # a second Ctrl-C never re-enters that lock.
        if jobs is not None and not jobs.closed.is_set():
            jobs.closed.set()
        super().handle_exit(sig, frame)


def load_runner(target: str) -> "DesignRunner":
    """`package.module:function` → the function (a design runner that stands in for the engine, e.g. in tests)."""
    module_name, _, attribute = target.partition(":")
    if not module_name or not attribute:
        raise ValueError(f"--design-runner must look like package.module:function, got {target!r}")
    runner = getattr(importlib.import_module(module_name), attribute)
    if not callable(runner):
        raise TypeError(f"{target!r} is not callable")
    return runner


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="ISR-Forge web API (one process, one design worker).")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--design-runner", default=None,
                        help=argparse.SUPPRESS)  # tests only: package.module:function stands in for the engine
    args = parser.parse_args(argv)
    from src.api.app import create_app  # here, not at import: building the app reads the settings from the environment
    try:
        runner = None if args.design_runner is None else load_runner(args.design_runner)
    except Exception as exc:  # whatever importing the target raises: a one-line message and a non-zero exit, no traceback
        raise SystemExit(f"--design-runner {args.design_runner!r} cannot be loaded: {type(exc).__name__}: {exc}".splitlines()[0]) from None
    application = create_app(runner=runner)
    try:
        StreamClosingServer(uvicorn.Config(application, host=args.host, port=args.port), application).run()
    except KeyboardInterrupt:  # uvicorn re-raises the Ctrl-C after its graceful shutdown; that is a normal exit
        pass


if __name__ == "__main__":
    main()
