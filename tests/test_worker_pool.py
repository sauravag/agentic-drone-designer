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


def test_a_closure_asking_another_count_never_takes_the_pool_from_one_that_holds_it(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Review of the 13n fix round, N1: a second closure asking for another worker count shut the shared pool down, and
    the first closure's next job raised "cannot schedule new futures after shutdown". The pool a closure holds stays
    until no closure holds it; then the new count applies."""
    from src.tools import parallel

    parallel.shut_down_pool()
    monkeypatch.setenv(parallel.WORKERS_ENV, "2")
    with parallel.pool_scope():
        assert [o.value for o in parallel.outcomes_in_order(_square, range(2))] == [0, 1]
        held = parallel.shared_pool()
        monkeypatch.setenv(parallel.WORKERS_ENV, "3")
        with parallel.pool_scope():  # another closure, with another count
            assert [o.value for o in parallel.outcomes_in_order(_square, range(3))] == [0, 1, 4]
            assert parallel.shared_pool() is held
        assert [o.value for o in parallel.outcomes_in_order(_square, range(4))] == [0, 1, 4, 9]
    with parallel.pool_scope():  # nobody holds the two-worker pool now: the three-worker one replaces it
        assert [o.value for o in parallel.outcomes_in_order(_square, range(2))] == [0, 1]
        assert parallel.shared_pool() is not held
    parallel.shut_down_pool()


def test_a_job_the_pool_cannot_take_runs_here(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """And whatever shut the pool down, a job that cannot be scheduled runs in the parent, in order."""
    from src.tools import parallel

    parallel.shut_down_pool()
    monkeypatch.setenv(parallel.WORKERS_ENV, "2")
    with parallel.pool_scope():
        assert [o.value for o in parallel.outcomes_in_order(_square, range(2))] == [0, 1]
        parallel.shared_pool().shutdown(wait=True)  # type: ignore[union-attr]
        assert [o.value for o in parallel.outcomes_in_order(_square, range(3))] == [0, 1, 4]
    parallel.shut_down_pool()


# ------------------------------------------------------------------ M6: no waiting for jobs the walk no longer needs

SLOW_S: Final[float] = 4.0  # a speculative job the walk never reaches


def _passes_first_only(d: float) -> bool:
    """Step 0.25 passes at once; every other step is slow (and fails)."""
    if d < 0.2501:
        return True
    time.sleep(SLOW_S)
    return False


def _warm(monkeypatch, workers: str) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    monkeypatch.setenv(parallel.WORKERS_ENV, workers)
    with parallel.pool_scope():  # the workers' imports, out of the timing
        parallel.outcomes_in_order(_square, range(int(workers) * 2))


def test_the_walk_does_not_wait_for_steps_after_the_first_that_passes(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel
    from src.tools.fabrication import search_ahead

    _warm(monkeypatch, "4")
    started = time.monotonic()
    with parallel.pool_scope() as scope:
        assert search_ahead.first_passing(_passes_first_only, [0.25, 0.26, 0.27, 0.28]) == 0
    took = time.monotonic() - started
    assert took < SLOW_S / 2, f"the closure waited {took:.1f} s for steps its walk never reached"
    assert scope.futures == []


def _passes_from_0_5_slow_off_path(d: float) -> bool:
    """Passes from 0.5; the midpoints the sequential walk visits from (0, 1) answer at once, the others are slow."""
    if d not in (0.5, 0.25, 0.375):
        time.sleep(SLOW_S)
    return d >= 0.5


def test_the_bisection_reads_only_the_midpoints_on_its_path(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel
    from src.tools.fabrication import search_ahead
    from src.tools.fabrication.kit_pod import _bisect

    _warm(monkeypatch, "8")
    started = time.monotonic()
    with parallel.pool_scope():
        found = search_ahead.bisect(_passes_from_0_5_slow_off_path, 0.0, 1.0, 0.2)
    took = time.monotonic() - started
    assert found == 0.5
    assert took < SLOW_S / 2, f"the bisection waited {took:.1f} s for midpoints off its path"
    monkeypatch.setenv(parallel.WORKERS_ENV, "1")
    assert _bisect(_passes_from_0_5_slow_off_path, 0.0, 1.0, 0.2) == found


# ------------------------------------------------------------------ M1: worker logs reach the parent, visited jobs only


def _logs_and_passes_from_2(n: int) -> bool:
    import logging

    logging.getLogger("src.tools.fabrication.probe").warning("checked candidate %d", n)
    return n >= 2


def test_worker_logs_reach_the_parent_only_for_the_jobs_the_walk_visits(monkeypatch, caplog) -> None:  # type: ignore[no-untyped-def]
    import logging

    from src.tools import parallel
    from src.tools.fabrication import search_ahead

    _warm(monkeypatch, "4")
    with caplog.at_level(logging.INFO), parallel.pool_scope():
        assert search_ahead.first_passing(_logs_and_passes_from_2, [0, 1, 2, 3]) == 2
    seen = [r.getMessage() for r in caplog.records if r.name == "src.tools.fabrication.probe"]
    assert seen == ["checked candidate 0", "checked candidate 1", "checked candidate 2"]  # not 3: never visited


# ------------------------------------------------------------------ M2: a worker's exception keeps its cause chain


def _refused_with_a_cause(n: int) -> int:
    from src.tools.sizing.errors import SizingDivergenceError, SparTubeError

    if n == 1:
        try:
            try:
                raise ValueError("the deepest tube is 2 % short")
            except ValueError as inner:
                raise SparTubeError("no spar tube passes", bending_multiplier=1.02, cause="insertion") from inner
        except SparTubeError as spar:
            raise SizingDivergenceError("the closure did not settle") from spar
    return n


def test_a_worker_refusal_keeps_its_cause_chain(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.agent.nodes import _wing_spar_refusal
    from src.tools import parallel
    from src.tools.sizing.errors import SizingDivergenceError, SparTubeError

    sequential = parallel.outcomes_in_order(_refused_with_a_cause, range(3))[1].error
    _warm(monkeypatch, "2")
    with parallel.pool_scope():
        outcomes = parallel.outcomes_in_order(_refused_with_a_cause, range(3))
        with pytest.raises(SizingDivergenceError) as raised:
            outcomes[1].result()
    error = raised.value
    spar = error.__cause__
    assert isinstance(spar, SparTubeError) and spar.bending_multiplier == 1.02 and spar.cause == "insertion"
    assert isinstance(spar.__cause__, ValueError) and str(spar.__cause__) == "the deepest tube is 2 % short"
    assert error.__context__ is spar and error.__suppress_context__
    assert _wing_spar_refusal(error) is spar  # what the agent's failure kind walks
    assert sequential is not None and _wing_spar_refusal(sequential) is not None
    assert any("Traceback" in note for note in getattr(error, "__notes__", ()))  # the worker's traceback, as text


# ------------------------------------------------------------------ M7: a price list is kept under the state it was read at


def test_a_price_list_read_mid_closure_is_kept_under_the_file_state_it_was_read_at(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import shutil

    from src.tools.cost import price_list

    folder = tmp_path / "prices"
    shutil.copytree(price_list.DEFAULT_PRICE_DIR, folder)
    monkeypatch.setattr(price_list, "DEFAULT_PRICE_DIR", folder)
    price_list._cached_list.cache_clear()
    edited = folder / "payloads.csv"
    original, stat = edited.read_text(), edited.stat()
    assert "259.44,USD,259.44" in original
    before = price_list._file_state(folder)
    with price_list.frozen_file_state():
        first = price_list.default_price_list()
        edited.write_text(original.replace("259.44,USD,259.44", "259.45,USD,259.45"))  # same size
        price_list._cached_list.cache_clear()  # its cached list evicted mid-closure
        changed = price_list.default_price_list()
    assert changed != first  # the new content was read
    edited.write_text(original)
    os.utime(edited, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert price_list._file_state(folder) == before
    assert price_list.default_price_list() == first  # not the new content cached under the old state
    price_list._cached_list.cache_clear()


def test_the_memos_a_test_may_patch_are_all_emptied() -> None:
    """Review of the 13n fix round, M3: conftest clears them before and after each test with one helper."""
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.aero_cad.airfoil_geometry import load_airfoil
    from src.tools.fabrication import rib_outline, wing_parts
    from tests.conftest import clear_memos

    rib_outline.notched_profile(load_airfoil("sd7037"), 0.2, DEFAULT_FABRICATION)
    assert rib_outline.outline_cache_info()["notched_profile"].currsize > 0
    clear_memos()
    assert all(info.currsize == 0 for info in rib_outline.outline_cache_info().values())
    assert wing_parts._fit_profile.cache_info().currsize == 0 == wing_parts._wing_ribs_of.cache_info().currsize


# ------------------------------------------------------------ the parent's main script, which spawn re-runs in a worker

def test_a_worker_that_imports_the_form_does_not_run_it(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """`streamlit run` makes src/ui/app.py the process's main module, and each spawned worker runs that file again as
    `__mp_main__`: unguarded, every worker drew the whole form first (2.8 s and 1 300 log lines, 2027-01-01)."""
    import runpy

    import streamlit as st

    drawn: list[object] = []
    monkeypatch.setattr(st, "set_page_config", lambda **_: drawn.append("the form"))
    runpy.run_path(str(REPO_ROOT / "src" / "ui" / "app.py"), run_name="__mp_main__")
    assert drawn == []


def test_a_form_test_gives_the_main_module_back() -> None:
    """AppTest leaves its temporary script as `__main__`; workers a later test starts then died on that script."""
    import types

    from tests.conftest import main_module_kept

    before = sys.modules["__main__"]
    with main_module_kept():
        sys.modules["__main__"] = types.ModuleType("__main__")
    assert sys.modules["__main__"] is before
