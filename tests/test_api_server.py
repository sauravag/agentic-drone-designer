"""Ctrl-C under uvicorn: an open job stream ends with the "server stopped" error and the server exits, even while a
design is still running (uvicorn waits for open responses before it runs the lifespan's shutdown)."""
import signal
import socket
import threading
import time
from typing import Final

import httpx
import uvicorn

from src.api.app import create_app
from src.api.jobs import SERVER_STOPPED_MESSAGE, RunHooks
from src.api.run_service import RunSpec
from src.api.server import StreamClosingServer
from src.api.settings import ApiSettings
from src.ui.agent_service import AgentRunView
from src.ui.examples import G1_ELECTRIC_FW
from src.ui.presenters import form_defaults
from tests.api_helpers import parse_sse

TIMEOUT_S: Final[float] = 10.0
START_POLL_S: Final[float] = 0.02


def _wait_started(server: uvicorn.Server) -> None:
    deadline = time.monotonic() + TIMEOUT_S
    while not server.started:
        assert time.monotonic() < deadline, "uvicorn did not start in time"
        time.sleep(START_POLL_S)


def test_ctrl_c_ends_an_open_stream_while_a_design_runs(tmp_path, catalog):
    entered, gate = threading.Event(), threading.Event()
    def runner(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
        entered.set()
        gate.wait(TIMEOUT_S)
        return AgentRunView("converged", run_id=None)
    application = create_app(ApiSettings(outputs_root=tmp_path / "outputs", db_path=catalog), runner)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = StreamClosingServer(uvicorn.Config(application, log_level="warning"), application)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    release = threading.Timer(TIMEOUT_S, gate.set)  # without the fix the stream would end only when the job does
    thread.start()
    release.start()
    try:
        _wait_started(server)
        job_id = httpx.post(f"{base}/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW),
                                                      "depth": "quick"}).json()["job_id"]
        assert entered.wait(TIMEOUT_S)
        with httpx.stream("GET", f"{base}/api/jobs/{job_id}/events", timeout=2 * TIMEOUT_S) as response:
            events = parse_sse(response.iter_lines())
            assert [next(events)[0], next(events)[0]] == ["queued", "started"]
            server.handle_exit(signal.SIGINT, None)  # what Ctrl-C calls
            rest = list(events)
        assert rest == [("error", {"error": "internal", "message": SERVER_STOPPED_MESSAGE})]
        assert not gate.is_set(), "the stream ended only because the design finished"
        thread.join(TIMEOUT_S)
        assert not thread.is_alive(), "uvicorn did not exit"
    finally:
        gate.set()
        release.cancel()
        server.should_exit = True
        thread.join(TIMEOUT_S)
