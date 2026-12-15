"""Serve the API with uvicorn so that Ctrl-C (or SIGTERM) also ends open job streams.

uvicorn runs the lifespan's shutdown (which closes the job manager) only after every open response has finished, and
an event stream for a running design never finishes on its own: Ctrl-C would hang until the design ended. This
server sets the job manager's `closed` event in uvicorn's signal handler, the moment shutdown begins, so each open
stream sends its final "server stopped" error at its next poll and returns; uvicorn then runs the lifespan shutdown.

    python -m src.api.server --host 127.0.0.1 --port 8000
"""
import argparse
from types import FrameType
from typing import Final, Optional, Sequence

import uvicorn
from fastapi import FastAPI

from src.api.jobs import JobManager

DEFAULT_HOST: Final[str] = "127.0.0.1"
DEFAULT_PORT: Final[int] = 8000


class StreamClosingServer(uvicorn.Server):
    def __init__(self, config: uvicorn.Config, application: FastAPI) -> None:
        super().__init__(config)
        self._application: FastAPI = application

    def handle_exit(self, sig: int, frame: Optional[FrameType]) -> None:
        # Only sets a threading.Event: safe inside a signal handler (no lock the interrupted code could hold).
        jobs: Optional[JobManager] = getattr(self._application.state, "jobs", None)  # None before start-up
        if jobs is not None:
            jobs.closed.set()
        super().handle_exit(sig, frame)


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="ISR-Forge web API (one process, one design worker).")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    from src.api.app import app  # here, not at import: building the app reads the settings from the environment
    StreamClosingServer(uvicorn.Config(app, host=args.host, port=args.port), app).run()


if __name__ == "__main__":
    main()
