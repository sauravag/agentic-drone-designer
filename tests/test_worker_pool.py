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


# ------------------------------------------------------------------ I2: one warm, bounded pool per process


def _square(n: int) -> int:
    return n * n


@pytest.mark.parametrize("text,cpus", [("200000 100000\n", 2), ("150000 100000\n", 2), ("50000 100000\n", 1),
                                       ("max 100000\n", None), ("garbage\n", None)])
def test_a_cgroup_v2_cpu_quota_is_read(tmp_path: Path, text: str, cpus: int) -> None:
    from src.tools import parallel

    (tmp_path / "cpu.max").write_text(text)
    assert parallel.cgroup_cpu_limit(tmp_path) == cpus


@pytest.mark.parametrize("quota,period,cpus", [("300000", "100000", 3), ("-1", "100000", None)])
def test_a_cgroup_v1_cpu_quota_is_read(tmp_path: Path, quota: str, period: str, cpus: int) -> None:
    from src.tools import parallel

    (tmp_path / "cpu").mkdir()
    (tmp_path / "cpu" / "cpu.cfs_quota_us").write_text(quota)
    (tmp_path / "cpu" / "cpu.cfs_period_us").write_text(period)
    assert parallel.cgroup_cpu_limit(tmp_path) == cpus


def test_no_cgroup_files_mean_no_quota(tmp_path: Path) -> None:
    from src.tools import parallel

    assert parallel.cgroup_cpu_limit(tmp_path) is None


def test_the_default_worker_count_is_the_usable_cpus_capped(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    monkeypatch.delenv(parallel.WORKERS_ENV)
    monkeypatch.setattr(parallel, "cgroup_cpu_limit", lambda root=parallel.CGROUP_ROOT: 2)
    assert parallel.usable_cpus() <= 2 and parallel.worker_count() == parallel.usable_cpus()
    monkeypatch.setattr(parallel, "cgroup_cpu_limit", lambda root=parallel.CGROUP_ROOT: None)
    assert parallel.worker_count() == min(parallel.usable_cpus(), parallel.MAX_DEFAULT_WORKERS)
    if hasattr(os, "sched_getaffinity"):
        assert parallel.usable_cpus() <= len(os.sched_getaffinity(0))


def test_every_closure_in_a_process_shares_one_warm_pool(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    monkeypatch.setenv(parallel.WORKERS_ENV, "2")
    with parallel.pool_scope():
        assert [o.value for o in parallel.outcomes_in_order(_square, range(4))] == [0, 1, 4, 9]
        first = parallel.shared_pool()
    with parallel.pool_scope():  # the next closure: the same pool, still running
        assert [o.value for o in parallel.outcomes_in_order(_square, range(3))] == [0, 1, 4]
        assert parallel.shared_pool() is first
    assert parallel.shared_pool() is first


def test_closures_at_once_queue_on_the_one_pool(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import threading

    from src.tools import parallel

    monkeypatch.setenv(parallel.WORKERS_ENV, "2")
    pools: list[object] = []
    results: list[list[int]] = []

    def closure() -> None:
        with parallel.pool_scope():
            results.append([o.value for o in parallel.outcomes_in_order(_square, range(6))])
            pools.append(parallel.shared_pool())

    threads = [threading.Thread(target=closure) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [[0, 1, 4, 9, 16, 25]] * 3
    assert len({id(pool) for pool in pools}) == 1


def test_with_one_worker_nothing_is_spawned(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    parallel.shut_down_pool()
    monkeypatch.setenv(parallel.WORKERS_ENV, "1")
    with parallel.pool_scope():
        assert [o.value for o in parallel.outcomes_in_order(_square, range(4))] == [0, 1, 4, 9]
    assert parallel.shared_pool() is None


def test_the_pool_is_shut_down_at_exit_and_started_again_when_needed(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    monkeypatch.setenv(parallel.WORKERS_ENV, "2")
    with parallel.pool_scope():
        parallel.outcomes_in_order(_square, range(2))
    first = parallel.shared_pool()
    parallel.shut_down_pool()  # what the process's exit runs (atexit)
    assert parallel.shared_pool() is None and first._shutdown_thread  # type: ignore[union-attr]
    with parallel.pool_scope():
        assert [o.value for o in parallel.outcomes_in_order(_square, range(2))] == [0, 1]
    assert parallel.shared_pool() not in (None, first)
