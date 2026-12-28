"""Task 13n fix round 1: the closure's worker pool must not leak or multiply. Its workers end with their parent, however
the parent ends (I1); one warm, bounded pool serves every closure in a process (I2); worker logs, causes and
speculative jobs are handled as the sequential run would handle them (minors)."""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Final

import pytest

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
ORPHAN_GRACE_S: Final[float] = 10.0  # a worker whose parent is gone must be gone within this
START_TIMEOUT_S: Final[float] = 120.0  # the child process's imports and pool start
POLL_S: Final[float] = 0.1

# A child process that starts a pool of two workers, prints their process ids and the resource tracker's, then waits
# to be killed. The job is a module-level function of this test module, which the workers import.
_CHILD: Final[str] = """
import json, os, sys, time
os.environ["ISR_FORGE_WORKERS"] = "2"
from src.tools import parallel
from tests.test_worker_pool import _worker_pid
with parallel.pool_scope():
    pids = {o.result() for o in parallel.outcomes_in_order(_worker_pid, range(8))}
    from multiprocessing import resource_tracker
    tracker = getattr(resource_tracker._resource_tracker, "_pid", None)
    print(json.dumps({"workers": sorted(pids), "tracker": tracker}), flush=True)
    time.sleep(3600)
"""


def _worker_pid(_: int) -> int:
    time.sleep(0.3)  # long enough for both workers to take jobs
    return os.getpid()


def _is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # a reused id owned by someone else: not ours
        return False
    return True


def _start_child() -> tuple[subprocess.Popen, list[int]]:
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    child = subprocess.Popen([sys.executable, "-c", _CHILD], cwd=REPO_ROOT, env=env, stdout=subprocess.PIPE,
                             text=True)
    line = child.stdout.readline() if child.stdout is not None else ""
    if not line:
        child.kill()
        child.wait(START_TIMEOUT_S)
        pytest.fail("the child process did not start its pool")
    started = json.loads(line)
    pids = [*started["workers"], *([started["tracker"]] if started["tracker"] else [])]
    return child, pids


def _survivors(pids: list[int], grace_s: float) -> list[int]:
    deadline = time.monotonic() + grace_s
    while time.monotonic() < deadline:
        alive = [pid for pid in pids if _is_alive(pid)]
        if not alive:
            return []
        time.sleep(POLL_S)
    return [pid for pid in pids if _is_alive(pid)]


@pytest.mark.parametrize("how", [signal.SIGTERM, signal.SIGKILL])
def test_no_worker_outlives_its_killed_parent(how: signal.Signals) -> None:
    child, pids = _start_child()
    try:
        assert len(pids) >= 3, f"expected two workers and the resource tracker, got {pids}"
        child.send_signal(how)
        child.wait(START_TIMEOUT_S)
        left = _survivors(pids, ORPHAN_GRACE_S)
        assert left == [], f"still alive {ORPHAN_GRACE_S:g} s after the parent's {how.name}: {left}"
    finally:
        for pid in pids:  # stop anything left, by its own process id only
            if _is_alive(pid):
                os.kill(pid, signal.SIGKILL)
        if child.poll() is None:
            child.kill()
            child.wait(START_TIMEOUT_S)
