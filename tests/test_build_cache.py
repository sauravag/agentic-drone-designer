"""The closures' disk cache (tests/build_cache.py): what it keys on, when it reads, and when it must not."""

import dataclasses
import json
import logging
import os
import sqlite3
import subprocess
import sys
import types
import warnings
from pathlib import Path
from typing import Optional

import pytest
from pydantic import BaseModel, ConfigDict

from src.tools.sizing import mission_solver
from tests import build_cache
from tests.build_cache import CACHE_ENV, ClosureDiskCache, PatchGuard, cache_from_env, source_digest
from tests.round_pods import round_pods


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True)
    mass_kg: float
    name: str


@dataclasses.dataclass(frozen=True)
class _Closed:
    """The shape of `closure.ClosedDesign`: two models and the rest."""
    sizing: _Model
    bom: _Model
    built: Optional[types.MappingProxyType]
    passes: int


@dataclasses.dataclass(frozen=True)
class _Inputs:
    req: _Model
    overrides: dict
    db_path: Path


def _tree(root: Path) -> Path:
    (root / "src" / "pkg").mkdir(parents=True)
    (root / "src" / "pkg" / "solver.py").write_text("SAFETY_FACTOR = 1.5\n")
    (root / "data").mkdir()
    (root / "data" / "airfoil.dat").write_text("0.0 0.0\n")
    (root / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    return root


class _Closure:
    """A stand-in closure that counts the times it really closes."""

    def __init__(self) -> None:
        self.runs = 0

    def __call__(self, inputs: types.SimpleNamespace, version: int) -> _Closed:
        self.runs += 1
        req = inputs.value.req
        return _Closed(_Model(mass_kg=req.mass_kg * 2, name=req.name), _Model(mass_kg=0.1, name="bom"),
                       types.MappingProxyType({"fuselage": 0.6}), 3)


def _cache(store: Path, root: Path, reads: bool = True) -> ClosureDiskCache:
    cache = ClosureDiskCache(store, reads=reads, root=root)
    cache._guard = PatchGuard(ignored=build_cache.GUARD_IGNORES)  # what `install` takes after collection
    cache._memo = types.SimpleNamespace(cache_clear=lambda: None)
    return cache


def _keyed(mass_kg: float = 3.0, db_path: Path = Path("/nowhere.db")) -> types.SimpleNamespace:
    return types.SimpleNamespace(value=_Inputs(_Model(mass_kg=mass_kg, name="g1"), {"aspect_ratio": 12.0}, db_path))


def test_the_source_digest_follows_every_file_s_content(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    first = source_digest(root)
    assert source_digest(root) == first
    (root / "src" / "pkg" / "__pycache__").mkdir()
    (root / "src" / "pkg" / "__pycache__" / "solver.cpython-311.pyc").write_bytes(b"bytecode")
    assert source_digest(root) == first  # bytecode is not source
    (root / "data" / "airfoil.dat").write_text("0.0 0.1\n")
    after_data = source_digest(root)
    assert after_data != first
    (root / "src" / "pkg" / "new.py").write_text("")
    assert source_digest(root) != after_data


def test_a_closure_is_read_back_until_a_source_file_changes(tmp_path: Path) -> None:
    root, store, closure = _tree(tmp_path / "repo"), tmp_path / "store", _Closure()
    first = _cache(store, root)._through_disk(closure, _keyed(), 1)
    again = _cache(store, root)._through_disk(closure, _keyed(), 1)  # another session, same code
    assert closure.runs == 1 and again == first and again is not first
    (root / "src" / "pkg" / "solver.py").write_text("SAFETY_FACTOR = 1.4\n")  # the code changed
    _cache(store, root)._through_disk(closure, _keyed(), 1)
    assert closure.runs == 2


def test_other_inputs_or_another_catalogue_close_afresh(tmp_path: Path) -> None:
    root, store, closure = _tree(tmp_path / "repo"), tmp_path / "store", _Closure()
    cache = _cache(store, root)
    cache._through_disk(closure, _keyed(3.0), 1)
    cache._through_disk(closure, _keyed(3.5), 1)
    cache._through_disk(closure, _keyed(3.0), 2)  # the code's catalogue version
    db = tmp_path / "catalog.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE motors (name TEXT)")
    cache._through_disk(closure, _keyed(3.0, db), 1)
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO motors VALUES ('another')")
    cache._through_disk(closure, _keyed(3.0, db), 1)
    assert closure.runs == 5


def test_a_cold_run_closes_afresh_and_stores(tmp_path: Path) -> None:
    root, store, closure = _tree(tmp_path / "repo"), tmp_path / "store", _Closure()
    _cache(store, root)._through_disk(closure, _keyed(), 1)
    cold = _cache(store, root, reads=False)
    cold._through_disk(closure, _keyed(), 1)
    assert closure.runs == 2 and cold.writes == 1 and cold.hits == 0


def test_a_test_that_clears_the_closure_cache_gets_a_fresh_closure(tmp_path: Path) -> None:
    root, store, closure = _tree(tmp_path / "repo"), tmp_path / "store", _Closure()
    _cache(store, root)._through_disk(closure, _keyed(), 1)
    cache = _cache(store, root)
    cache.call_started()
    cache.cache_clear()
    cache._through_disk(closure, _keyed(), 1)
    assert closure.runs == 2
    cache.call_ended()
    cache._through_disk(closure, _keyed(), 1)
    assert closure.runs == 2


def test_a_fixture_s_own_clear_does_not_stop_reads(tmp_path: Path) -> None:
    """`round_pods_for` clears the closure cache in a module fixture's setup: that is housekeeping, not a test."""
    root, store, closure = _tree(tmp_path / "repo"), tmp_path / "store", _Closure()
    _cache(store, root)._through_disk(closure, _keyed(), 1)
    cache = _cache(store, root)
    cache.cache_clear()
    cache._through_disk(closure, _keyed(), 1)
    assert closure.runs == 1


def test_nothing_is_read_or_stored_while_the_app_is_patched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, store, closure = _tree(tmp_path / "repo"), tmp_path / "store", _Closure()
    cache = _cache(store, root)
    monkeypatch.setattr(mission_solver, "size_aircraft", lambda *_: None)
    cache._through_disk(closure, _keyed(), 1)
    cache._through_disk(closure, _keyed(), 1)
    assert closure.runs == 2 and cache.bypassed == 2 and not store.exists()


def test_the_round_pod_switch_is_part_of_the_key() -> None:
    guard = PatchGuard()
    assert guard.state() == "plain"
    with round_pods():
        assert guard.state() == "round"
    assert guard.state() == "plain"


def test_a_module_loaded_after_the_snapshot_stops_the_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    guard = PatchGuard()
    monkeypatch.setitem(sys.modules, "src.not_seen_at_collection", types.ModuleType("src.not_seen_at_collection"))
    assert guard.state() is None


def test_the_cache_is_off_unless_opted_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(CACHE_ENV, raising=False)
    assert cache_from_env(cold=False) is None
    monkeypatch.setenv(CACHE_ENV, "0")
    assert cache_from_env(cold=False) is None
    monkeypatch.setenv(CACHE_ENV, "1")
    assert cache_from_env(cold=False).reads is True
    assert cache_from_env(cold=True).reads is False


def test_a_default_session_takes_no_digest() -> None:
    env = {k: v for k, v in os.environ.items() if k != CACHE_ENV}
    done = subprocess.run([sys.executable, "-c", "from tests import build_cache as b; print(b.START_DIGEST, b.START_MTIMES)"],
                          cwd=build_cache.REPO_ROOT, env=env, capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "None None"


def test_a_closure_s_log_is_replayed_on_a_hit(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root, store = _tree(tmp_path / "repo"), tmp_path / "store"

    def noisy(inputs: types.SimpleNamespace, version: int) -> _Closed:
        build_cache.log.warning("the pod search ends at %s mm", 719)
        return _Closure()(inputs, version)
    _cache(store, root)._through_disk(noisy, _keyed(), 1)
    caplog.clear()
    _cache(store, root)._through_disk(lambda *_: pytest.fail("read, not closed"), _keyed(), 1)
    assert [r.getMessage() for r in caplog.records] == ["the pod search ends at 719 mm"]


def test_a_closure_that_warns_is_not_stored(tmp_path: Path) -> None:
    root, store = _tree(tmp_path / "repo"), tmp_path / "store"

    def warns(inputs: types.SimpleNamespace, version: int) -> _Closed:
        warnings.warn("a kit weighed without its bay", UserWarning)
        return _Closure()(inputs, version)
    with pytest.warns(UserWarning, match="without its bay"):
        _cache(store, root)._through_disk(warns, _keyed(), 1)
    assert not store.exists()


def _importing(name: str, closure: _Closure):
    """A closure that loads an app module on the way, as the real one loads parts of the kit's code."""
    def run(inputs: types.SimpleNamespace, version: int) -> _Closed:
        sys.modules[name] = types.ModuleType(name)
        return closure(inputs, version)
    return run


def test_a_module_the_closure_loads_itself_keeps_the_cache_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, store, closure = _tree(tmp_path / "repo"), tmp_path / "store", _Closure()
    monkeypatch.delitem(sys.modules, "src.loaded_by_the_closure", raising=False)
    cache = _cache(store, root)
    cache._through_disk(_importing("src.loaded_by_the_closure", closure), _keyed(3.0), 1)
    assert cache._guard.state() == "plain"
    monkeypatch.delitem(sys.modules, "src.loaded_by_the_closure")


def test_a_module_loaded_under_the_round_pod_switch_keeps_the_cache_off(tmp_path: Path,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    root, store, closure = _tree(tmp_path / "repo"), tmp_path / "store", _Closure()
    monkeypatch.delitem(sys.modules, "src.loaded_under_round_pods", raising=False)
    cache = _cache(store, root)
    with round_pods():
        cache._through_disk(_importing("src.loaded_under_round_pods", closure), _keyed(3.0), 1)
    assert cache._guard.state() is None
    monkeypatch.delitem(sys.modules, "src.loaded_under_round_pods")


# ------------------------------------------------------------------------- the code changing under a session (review 1) ---
def _named(name: str):
    def run(inputs: types.SimpleNamespace, version: int) -> _Closed:
        return _Closed(_Model(mass_kg=1.0, name=name), _Model(mass_kg=0.1, name="bom"), None, 3)
    return run


def test_a_closure_by_code_edited_mid_session_is_not_stored(tmp_path: Path) -> None:
    """The session imported the old code; the files are new by the time it closes. Its closure must not be stored
    under the new files' digest, or the next session, on the new code, would read the old code's answer."""
    root, store = _tree(tmp_path / "repo"), tmp_path / "store"
    session = _cache(store, root)
    (root / "src" / "pkg" / "solver.py").write_text("SAFETY_FACTOR = 1.4\n")
    session._through_disk(_named("old"), _keyed(), 1)
    assert session.writes == 0 and not store.exists()
    assert _cache(store, root)._through_disk(_named("new"), _keyed(), 1).sizing.name == "new"


def test_a_session_whose_code_changed_reads_nothing_more(tmp_path: Path) -> None:
    root, store = _tree(tmp_path / "repo"), tmp_path / "store"
    _cache(store, root)._through_disk(_named("stored"), _keyed(), 1)
    session = _cache(store, root)
    (root / "src" / "pkg" / "solver.py").write_text("SAFETY_FACTOR = 1.4\n")
    assert session._through_disk(_named("live"), _keyed(), 1).sizing.name == "live"
    (root / "src" / "pkg" / "solver.py").write_text("SAFETY_FACTOR = 1.5\n")  # back as it was: still not trusted
    assert session._through_disk(_named("live"), _keyed(), 1).sizing.name == "live"
    assert session.hits == 0 and session.writes == 0


def _touch_later(path: Path, text: str) -> None:
    """Write `text` and give the file a later mtime than any it had (a filesystem's clock may not tick between two
    quick writes)."""
    before = path.stat().st_mtime_ns
    path.write_text(text)
    os.utime(path, ns=(before + 10**9, before + 10**9))


def test_a_file_edited_and_put_back_still_stops_the_cache(tmp_path: Path) -> None:
    """Edit, a module imported while edited, revert: the digest matches again but the session ran edited code."""
    root, store = _tree(tmp_path / "repo"), tmp_path / "store"
    solver = root / "src" / "pkg" / "solver.py"
    original = solver.read_text()
    session = _cache(store, root)
    session._through_disk(_named("first"), _keyed(9.0), 1)
    _touch_later(solver, "SAFETY_FACTOR = 1.4\n")
    _touch_later(solver, original)  # same bytes as at the start, a newer mtime
    assert source_digest(root) == session._source
    assert session._through_disk(_named("edited-code"), _keyed(), 1).sizing.name == "edited-code"
    assert session.writes == 1 and session.hits == 0  # only the first closure was stored
    assert _cache(store, root)._through_disk(_named("fresh"), _keyed(), 1).sizing.name == "fresh"


def test_a_file_edited_and_put_back_during_a_closure_is_not_stored(tmp_path: Path) -> None:
    root, store = _tree(tmp_path / "repo"), tmp_path / "store"
    solver = root / "src" / "pkg" / "solver.py"
    original = solver.read_text()
    session = _cache(store, root)

    def closure(inputs: types.SimpleNamespace, version: int) -> _Closed:
        _touch_later(solver, "SAFETY_FACTOR = 1.4\n")  # a lazy import here would load the edit
        out = _named("edited-code")(inputs, version)
        _touch_later(solver, original)
        return out

    session._through_disk(closure, _keyed(), 1)
    assert session.writes == 0 and not store.exists()


@pytest.mark.parametrize("change", ["added", "removed"])
def test_a_file_added_or_removed_stops_the_cache(tmp_path: Path, change: str) -> None:
    root, store = _tree(tmp_path / "repo"), tmp_path / "store"
    extra = root / "src" / "pkg" / "extra.py"
    if change == "removed":
        extra.write_text("X = 1\n")
    session = _cache(store, root)
    if change == "added":
        extra.write_text("X = 1\n")
    else:
        extra.unlink()
    session._through_disk(_named("live"), _keyed(), 1)
    assert session.writes == 0 and session.code_moved_live == 1


_FRESH_PROCESS = """
import json, sys
from pathlib import Path
from tests.test_build_cache import _cache, _keyed, _named, _tree
tmp = Path(sys.argv[1])
root, store = _tree(tmp / "repo"), tmp / "store"
first = _cache(store, root)
states = [first._guard.state()]
first.key(_keyed(), 1, "plain")
states.append(first._guard.state())
for mass in (3.0, 4.0):
    first._through_disk(_named("m%s" % mass), _keyed(mass), 1)
second = _cache(store, root)
for mass in (3.0, 4.0):
    second._through_disk(_named("live"), _keyed(mass), 1)
print(json.dumps({"states": states, "writes": first.writes, "bypassed": first.bypassed,
                  "hits": second.hits, "second_bypassed": second.bypassed}))
"""


def test_the_cache_does_not_trip_its_own_guard_in_a_fresh_process(tmp_path: Path) -> None:
    """Reading the loggers' levels must not create loggers (it re-parents the app's): every closure, not only the
    first of a process, reaches the disk and is read back."""
    done = subprocess.run([sys.executable, "-c", _FRESH_PROCESS, str(tmp_path)], cwd=build_cache.REPO_ROOT,
                          capture_output=True, text=True, check=True)
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result == {"states": ["plain", "plain"], "writes": 2, "bypassed": 0, "hits": 2, "second_bypassed": 0}


def test_the_digest_is_taken_before_the_app_is_imported() -> None:
    assert build_cache.APP_LOADED_AT_START == ()


def test_app_code_loaded_before_the_digest_turns_the_cache_off(monkeypatch: pytest.MonkeyPatch,
                                                              caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setenv(CACHE_ENV, "1")
    monkeypatch.setattr(build_cache, "APP_LOADED_AT_START", ("src", "src.tools"))
    with caplog.at_level(logging.WARNING, logger=build_cache.log.name):
        cache = cache_from_env(cold=False)
    assert cache is not None and cache.off_reason is not None and cache.install() is False
    assert [r.getMessage() for r in caplog.records if "imported before" in r.getMessage()]
    assert "OFF for this run" in (cache.summary() or "") and "imported before the digest" in cache.summary()


def test_the_summary_says_apart_that_the_code_moved(tmp_path: Path) -> None:
    root, store = _tree(tmp_path / "repo"), tmp_path / "store"
    session = _cache(store, root)
    session._through_disk(_named("stored"), _keyed(9.0), 1)
    assert session.summary().startswith("closure cache: 0 read, 1 stored, 0 closed live under a patch")
    assert "OFF" not in session.summary()
    _touch_later(root / "src" / "pkg" / "solver.py", "SAFETY_FACTOR = 1.4\n")
    session._through_disk(_named("live"), _keyed(), 1)
    assert "0 closed live under a patch" in session.summary()
    assert session.summary().endswith("OFF from the moment src/ or data/ changed: 1 closed live because the code moved")


def _counters(**changes: object) -> dict:
    return {"hits": 0, "writes": 0, "bypassed": 0, "code_moved_live": 0, "code_moved": False, "off_reason": None,
            "directory": "/store", **changes}


def test_the_workers_counters_are_summed_into_one_line() -> None:
    line = build_cache.summarise([_counters(hits=2, writes=1, bypassed=3), _counters(hits=1, bypassed=1),
                                  _counters()])
    assert line == "closure cache: 3 read, 1 stored, 4 closed live under a patch (/store)"


def test_a_worker_that_went_off_is_named_in_the_summed_line() -> None:
    line = build_cache.summarise([_counters(hits=2), _counters(off_reason="app code was imported early"),
                                  _counters(code_moved=True, code_moved_live=4, hits=1)])
    assert line is not None and line.startswith("closure cache: 3 read, 0 stored, 0 closed live under a patch")
    assert "OFF from the moment src/ or data/ changed: 4 closed live because the code moved" in line
    assert "OFF for the whole run in 1 of 3 workers (app code was imported early)" in line


def test_every_worker_off_gives_the_off_line_and_no_workers_gives_none() -> None:
    line = build_cache.summarise([_counters(off_reason="early"), _counters(off_reason="early")])
    assert line == "closure cache: OFF for this run (early); every closure was closed live"
    assert build_cache.summarise([]) is None and build_cache.summarise([_counters()]) is None


def test_a_cache_that_did_nothing_says_nothing(tmp_path: Path) -> None:
    assert _cache(tmp_path / "store", _tree(tmp_path / "repo")).summary() is None


@pytest.mark.parametrize("name", [".DS_Store", "cat.db-journal", "cat.db-wal", "cat.db-shm"])
def test_files_that_are_not_code_are_not_watched(tmp_path: Path, name: str) -> None:
    root, store = _tree(tmp_path / "repo"), tmp_path / "store"
    session = _cache(store, root)
    before = (source_digest(root), build_cache.source_mtimes(root))
    (root / "data" / name).write_text("noise")
    (root / "src" / "pkg" / name).write_text("noise")
    assert (source_digest(root), build_cache.source_mtimes(root)) == before
    session._through_disk(_named("closed"), _keyed(), 1)
    assert session.writes == 1 and session.summary() is not None and "OFF" not in session.summary()


# -------------------------------------------------------------------- what the guard sees in place (review 2) ---
@pytest.fixture()
def app_module(monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    module = types.ModuleType("src.guarded_for_the_test")
    module.TABLE, module.ORDER, module.NAMES = {"a": 1}, [1, 2], {"x"}
    module.SETTINGS = types.SimpleNamespace(margin=0.1)
    module._PLAN_CACHE = {}
    monkeypatch.setitem(sys.modules, module.__name__, module)
    return module


@pytest.mark.parametrize("change", [
    lambda m: m.TABLE.__setitem__("b", 2), lambda m: m.TABLE.__setitem__("a", 3), lambda m: m.ORDER.append(3),
    lambda m: m.NAMES.add("y"), lambda m: setattr(m.SETTINGS, "margin", 0.2)])
def test_an_app_object_changed_in_place_stops_the_cache(app_module: types.ModuleType, change) -> None:
    guard = PatchGuard()
    change(app_module)
    assert guard.state() is None


def test_an_app_dict_patched_by_a_test_stops_the_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.tools.sizing import layouts
    guard = PatchGuard()
    spec = layouts.layout_spec("pod_boom_tractor")
    monkeypatch.setitem(layouts._SPECS, "pod_boom_tractor", dataclasses.replace(spec, static_margin_knob="wing_sweep_deg"))
    assert guard.state() is None


def test_an_app_s_own_memo_filling_up_keeps_the_cache_on(app_module: types.ModuleType) -> None:
    guard = PatchGuard()
    app_module._PLAN_CACHE["g1"] = "a plan"
    assert guard.state() == "plain"


# ---------------------------------------------------------------------------------------- the folder (review 4) ---
def test_a_crashed_write_s_leftovers_go_but_not_a_write_in_flight(tmp_path: Path) -> None:
    import os
    import time
    store = tmp_path / "store"
    store.mkdir()
    old, fresh, kept = store / "tmpab12.tmp", store / "tmpcd34.tmp", store / "closure-0.pickle"
    for path in (old, fresh, kept):
        path.write_bytes(b"x")
    long_ago = time.time() - 2 * build_cache.STALE_TEMPORARY_S
    os.utime(old, (long_ago, long_ago))
    os.utime(kept, (long_ago, long_ago))
    ClosureDiskCache(store, reads=True, root=_tree(tmp_path / "repo")).remove_stale_temporaries()
    assert sorted(p.name for p in store.iterdir()) == ["closure-0.pickle", "tmpcd34.tmp"]
