"""Ctrl-C under uvicorn: an open job stream ends with the "server stopped" error and the server exits, even while a
design is still running (uvicorn waits for open responses before it runs the lifespan's shutdown)."""
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Final

import httpx
import uvicorn
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.jobs import SERVER_STOPPED_MESSAGE, RunHooks
from src.api.run_service import RunSpec
from src.api.server import StreamClosingServer
from src.api.settings import DB_ENV, OUTPUTS_ENV, ApiSettings
from src.ui.agent_service import AgentRunView
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.presenters import form_defaults
from tests.api_helpers import parse_sse
from tests.slow_design_runner import RELEASE_ENV

TIMEOUT_S: Final[float] = 10.0
REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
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
            rest = [event for event in events if event[0] != "clock"]  # a running job's stream carries clocks
        assert rest == [("error", {"error": "internal", "message": SERVER_STOPPED_MESSAGE})]
        assert not gate.is_set(), "the stream ended only because the design finished"
        thread.join(TIMEOUT_S)
        assert not thread.is_alive(), "uvicorn did not exit"
    finally:
        gate.set()
        release.cancel()
        server.should_exit = True
        thread.join(TIMEOUT_S)


def test_a_second_exit_signal_leaves_the_closed_event_alone(tmp_path, catalog):
    # Event.set takes the event's own lock: a second Ctrl-C must not re-enter it while shutdown is setting it.
    application = create_app(ApiSettings(outputs_root=tmp_path / "outputs", db_path=catalog))
    server = StreamClosingServer(uvicorn.Config(application), application)
    with TestClient(application):  # runs the lifespan, so app.state.jobs exists
        jobs = application.state.jobs
        server.handle_exit(signal.SIGINT, None)
        assert jobs.closed.is_set()
        jobs.closed.set = _must_not_be_called
        try:
            server.handle_exit(signal.SIGINT, None)
        finally:
            del jobs.closed.set  # the lifespan's own shutdown sets it again, legitimately
    assert server.force_exit  # uvicorn's own second-Ctrl-C behaviour still happens


def _must_not_be_called() -> None:
    raise AssertionError("closed.set() called again")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _wait_ready(base: str, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + TIMEOUT_S
    while time.monotonic() < deadline:
        assert process.poll() is None, "the server exited during start-up"
        try:
            if httpx.get(f"{base}/api/meta").status_code == 200:
                return
        except httpx.TransportError:
            time.sleep(START_POLL_S)
    raise AssertionError("the server did not start in time")


def test_sigint_to_the_entry_point_ends_the_stream_then_waits_for_the_design(tmp_path, catalog):
    port, release, log = _free_port(), tmp_path / "release", tmp_path / "server.log"
    env = {**os.environ, OUTPUTS_ENV: str(tmp_path / "outputs"), DB_ENV: str(catalog), RELEASE_ENV: str(release)}
    base = f"http://127.0.0.1:{port}"
    with log.open("w") as log_file:
        process = subprocess.Popen([sys.executable, "-m", "src.api.server", "--port", str(port),
                                    "--design-runner", "tests.slow_design_runner:run"],
                                   cwd=REPO_ROOT, env=env, stdout=log_file, stderr=subprocess.STDOUT)
    try:
        _wait_ready(base, process)
        job_id = httpx.post(f"{base}/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW),
                                                      "depth": "quick"}).json()["job_id"]
        with httpx.stream("GET", f"{base}/api/jobs/{job_id}/events", timeout=2 * TIMEOUT_S) as response:
            events = parse_sse(response.iter_lines())
            assert [next(events)[0], next(events)[0]] == ["queued", "started"]
            process.send_signal(signal.SIGINT)  # a real Ctrl-C, through uvicorn's signal handler
            rest = [event for event in events if event[0] != "clock"]  # a running job's stream carries clocks
        assert rest == [("error", {"error": "internal", "message": SERVER_STOPPED_MESSAGE})]
        assert process.poll() is None, "the running design is not interrupted: the process waits for it"
        release.touch()
        assert process.wait(TIMEOUT_S) == 0, log.read_text()
    finally:
        release.touch()
        if process.poll() is None:
            process.kill()
        process.wait(TIMEOUT_S)


def _run_server_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "src.api.server", *args], cwd=REPO_ROOT, capture_output=True,
                          text=True, timeout=TIMEOUT_S)


def test_the_test_only_runner_flag_is_hidden_from_help():
    help_text = _run_server_cli("--help").stdout
    assert "--port" in help_text and "design-runner" not in help_text


def test_a_bad_design_runner_is_a_one_line_error_not_a_traceback():
    for target in ("no_such_module_xyz:run", "tests.slow_design_runner:missing", "no-colon"):
        done = _run_server_cli("--design-runner", target)
        assert done.returncode != 0 and "Traceback" not in done.stderr, done.stderr
        assert len(done.stderr.strip().splitlines()) <= 2 and "--design-runner" in done.stderr


def test_any_failure_loading_the_runner_or_a_non_callable_is_a_one_line_error():
    for target in ("tests.api_helpers:TEST_HOSTS", "tests.fpv_fixtures:no_such_thing", "os:path:x"):
        done = _run_server_cli("--design-runner", target)
        assert done.returncode != 0 and "Traceback" not in done.stderr, done.stderr
        assert len(done.stderr.strip().splitlines()) == 1


def test_a_runner_module_that_raises_on_import_is_a_one_line_error(tmp_path):
    (tmp_path / "boom_runner.py").write_text("raise RuntimeError('boom at import')\n")
    done = subprocess.run([sys.executable, "-m", "src.api.server", "--design-runner", "boom_runner:run"], cwd=REPO_ROOT,
                          env={**os.environ, "PYTHONPATH": str(tmp_path)}, capture_output=True, text=True,
                          timeout=TIMEOUT_S)
    assert done.returncode != 0 and "Traceback" not in done.stderr and len(done.stderr.strip().splitlines()) == 1


def test_the_server_listens_on_port_8090_by_default() -> None:
    """Port 8000 is taken on the developer's Mac (OrbStack); the app's default is 8090."""
    from src.api.server import DEFAULT_PORT

    assert DEFAULT_PORT == 8090


# Counts ApiSettings.from_env calls (one per app built from the environment) in a fresh interpreter.
_COUNT_APPS: Final[str] = """
import src.api.settings as settings
CALLS = []
_real = settings.ApiSettings.from_env.__func__
settings.ApiSettings.from_env = classmethod(lambda cls, *a, **k: (CALLS.append(1), _real(cls, *a, **k))[1])
"""


def _run_python(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", _COUNT_APPS + code], cwd=REPO_ROOT, capture_output=True, text=True,
                          timeout=TIMEOUT_S)


def test_importing_the_app_module_builds_no_app_until_uvicorn_reads_app():
    done = _run_python("import src.api.app as m\nassert CALLS == [], CALLS\n"
                       "first, second = m.app, m.app\nassert first is second and len(CALLS) == 1, CALLS\n"
                       "from fastapi import FastAPI\nassert isinstance(first, FastAPI)\nprint('ok')")
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr


def test_the_entry_point_builds_exactly_one_app():
    done = _run_python("import src.api.server as server\n"
                       "server.StreamClosingServer.run = lambda self, sockets=None: None\n"
                       "server.main([])\nassert len(CALLS) == 1, CALLS\nprint('ok')")
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr
