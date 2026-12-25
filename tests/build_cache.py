"""An on-disk cache of the as-built closures the tests run (`closure.size_as_built`, 100-1,200 s each), so a second run
of the same code does not close the same design again. Test-side only: the app is unchanged. See docs/testing.md.

A stored closure is used only when all of these are the same as when it was stored:
- the content of every file under src/ and data/ and of pyproject.toml, the Python version and every installed
  package's version (`source_digest`);
- the closure's inputs, field by field, with the catalogue's content in place of its file's path (`inputs_digest`);
- the environment variables the app reads (`APP_ENV_PREFIXES`) and the levels of the app's loggers.
It is not used, read or written, while anything in a `src` module (or `os` / `tempfile`) differs from what it was
when the tests were collected, but for the round-pod switch of `tests.round_pods`, which is part of the key
(`PatchGuard`); nor, until the test's call ends, after a test cleared the closure cache itself (a determinism test
wants a fresh closure); nor when the closure warned or logged an exception. Every write is read back and compared
with the closure it stores; a stored closure's log records are replayed on a hit.

It is OFF unless ISR_FORGE_TEST_BUILD_CACHE=1 (it showed no gain on the files measured); with it on,
`pytest --cold-builds` closes everything afresh and stores the results."""

import functools
import hashlib
import importlib.metadata
import io
import json
import logging
import os
import pickle
import sqlite3
import sys
import tempfile
import threading
import time
import types
import warnings
from contextlib import closing
from dataclasses import fields, is_dataclass, replace
from pathlib import Path
from typing import Any, Callable, Final, Optional

from pydantic import BaseModel

# What of the app was loaded before this module (conftest imports it first): the digest below must see the code the
# session runs, so it is taken before any of it is imported.
APP_LOADED_AT_START: Final[tuple[str, ...]] = tuple(n for n in sys.modules if n == "src" or n.startswith("src."))

CACHE_ENV: Final[str] = "ISR_FORGE_TEST_BUILD_CACHE"  # "1": on; anything else (the default): off
CACHE_DIR_ENV: Final[str] = "ISR_FORGE_TEST_BUILD_CACHE_DIR"  # default <repo>/.cache/test-builds
COLD_OPTION: Final[str] = "--cold-builds"
FORMAT: Final[int] = 1  # bump when the stored record's layout changes
SOURCE_PARTS: Final[tuple[str, ...]] = ("src", "data", "pyproject.toml")
SKIPPED_SUFFIXES: Final[tuple[str, ...]] = (".pyc", ".db")  # bytecode; the generated catalogue (hashed by content)
SKIPPED_NAMES: Final[tuple[str, ...]] = (".DS_Store",)  # not code: the Finder's
SKIPPED_ENDINGS: Final[tuple[str, ...]] = ("-journal", "-wal", "-shm")  # a catalogue's sqlite journal and WAL files
APP_ENV_PREFIXES: Final[tuple[str, ...]] = ("ISR_FORGE_", "PROP_TABLE_", "OPENAI_", "OPENROUTER_", "ANTHROPIC_")
GUARDED_MODULES: Final[tuple[str, ...]] = ("os", "tempfile")  # stdlib modules tests patch besides src
CLOSURE_MODULE: Final[str] = "src.tools.as_built.closure"
ROUND_POD_MODULE: Final[str] = "src.tools.sizing.mission_solver"
ROUND_POD_ATTR: Final[str] = "round_pod_reason"
ROUND_POD_PATCH_MODULE: Final[str] = "tests.round_pods"
REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
STALE_TEMPORARY_S: Final[float] = 3600.0  # a .tmp this old is a crashed write, not one in flight on another worker
# What the cache itself changes in a guarded module: the closure's stand-in, and the names `tempfile` makes for a write
# (created on the first one of a process).
GUARD_IGNORES: Final[tuple[tuple[str, str], ...]] = ((CLOSURE_MODULE, "_closed"), ("tempfile", "_name_sequence"))
MEMO_SUFFIX: Final[str] = "_CACHE"  # an app module's own memo (pin_station._STATION_CACHE ...): filled by design
log = logging.getLogger(__name__)


# ------------------------------------------------------------------------------------------------- the key ---
def _is_code(path: Path) -> bool:
    return not ("__pycache__" in path.parts or path.suffix in SKIPPED_SUFFIXES or path.name in SKIPPED_NAMES
                or path.name.endswith(SKIPPED_ENDINGS))


def _source_files(root: Path) -> list[Path]:
    found: list[Path] = []
    for part in SOURCE_PARTS:
        path = root / part
        candidates = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
        found += [p for p in candidates if _is_code(p)]
    return found


def source_mtimes(root: Path) -> dict[str, int]:
    """Every watched file's `st_mtime_ns` by relative path: the set of files and when each was last written. A digest
    cannot see an edit that was put back; a write's mtime can."""
    return {p.relative_to(root).as_posix(): p.stat().st_mtime_ns for p in _source_files(root)}


def source_digest(root: Path) -> str:
    """A digest of the code and data a closure can read: every file's path and bytes, the Python version and the
    installed packages' versions."""
    digest = hashlib.sha256(sys.version.encode())
    for path in _source_files(root):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    packages = sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions())
    digest.update("\n".join(packages).encode())
    return digest.hexdigest()


def catalog_digest(db_path: Path) -> str:
    """The catalogue's content (every row and its version), not its file's path or bytes."""
    if not db_path.is_file():
        return "missing"
    with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        digest = hashlib.sha256(str(conn.execute("PRAGMA user_version").fetchone()[0]).encode())
        for line in conn.iterdump():
            digest.update(line.encode() + b"\n")
    return digest.hexdigest()


def _encode(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, Path):
        return {"catalog": catalog_digest(value)}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "items"):
        return sorted((str(k), _encode(v)) for k, v in value.items())
    return repr(value)  # an unknown type: a repr that changes from run to run only costs a miss


def inputs_digest(inputs: Any, code_catalog_version: int) -> str:
    """The closure's inputs (`closure._Inputs`), every field, by content."""
    encoded = ({f.name: _encode(getattr(inputs, f.name)) for f in fields(inputs)} if is_dataclass(inputs)
               else repr(inputs))
    return json.dumps({"inputs": encoded, "code_catalog_version": code_catalog_version}, sort_keys=True)


def _environment() -> list[tuple[str, str]]:
    return sorted((k, v) for k, v in os.environ.items()
                  if k.startswith(APP_ENV_PREFIXES) and k not in (CACHE_ENV, CACHE_DIR_ENV))


def _logger_levels() -> list[tuple[str, int]]:
    # Only loggers that exist: `getLogger` on a parent name still a placeholder creates it and re-parents the app's
    # loggers, which the patch guard reads as a change.
    found = [(n, v) for n, v in list(logging.root.manager.loggerDict.items())
             if (n == "src" or n.startswith("src.")) and isinstance(v, logging.Logger)]
    return [("", logging.root.level)] + sorted((n, v.getEffectiveLevel()) for n, v in found)


# ---------------------------------------------------------------------------------------- the patch guard ---
_NO_CONTENTS: Final = (types.ModuleType, type, types.FunctionType, types.BuiltinFunctionType, types.MethodType)


def _contents(value: Any) -> Optional[int]:
    """What a mutable value holds, by the id() of each item: a dict's keys and values, a list's or set's items, an
    object's attributes. None for what has no contents to change in place."""
    if isinstance(value, dict):
        return hash(tuple((id(k), id(v)) for k, v in list(value.items())))
    if isinstance(value, (list, set)):
        return hash(tuple(id(item) for item in list(value)))
    if isinstance(value, _NO_CONTENTS) or not hasattr(value, "__dict__"):
        return None
    try:
        return hash(tuple((k, id(v)) for k, v in list(vars(value).items())))
    except TypeError:  # a __dict__ that is not a mapping
        return None


def _seen(name: str, value: Any) -> tuple[int, Optional[int]]:
    return id(value), (None if name.endswith(MEMO_SUFFIX) else _contents(value))


def _attributes(module: types.ModuleType) -> dict[str, tuple[int, Optional[int]]]:
    """Each of the module's globals and each attribute of the classes it defines: its id() and its contents' (one
    level down: a dict item replaced or added is seen, a change inside that item is not)."""
    found: dict[str, tuple[int, Optional[int]]] = {}
    for name, value in list(vars(module).items()):
        found[name] = _seen(name, value)
        if isinstance(value, type) and value.__module__ == module.__name__:
            found.update({f"{name}.{k}": _seen(k, v) for k, v in list(vars(value).items())})
    return found


def _guarded() -> dict[str, types.ModuleType]:
    return {n: m for n, m in list(sys.modules.items())
            if m is not None and (n == "src" or n.startswith("src.") or n in GUARDED_MODULES)}


class PatchGuard:
    """Tells whether the app's modules are as they were at the snapshot: `state()` is "plain", "round" (only the
    round-pod switch of `tests.round_pods` is on) or None (anything else differs, or a module came after the
    snapshot)."""

    def __init__(self, ignored: tuple[tuple[str, str], ...] = ()) -> None:
        self._ignored = ignored  # (module, global) the cache itself replaces
        self._snapshot = {name: _attributes(module) for name, module in _guarded().items()}

    def adopt(self, names: set[str]) -> None:
        """Snapshot modules the closure itself has just imported: no test can have patched them yet."""
        guarded = _guarded()
        self._snapshot.update({n: _attributes(guarded[n]) for n in names if n in guarded and n not in self._snapshot})

    def state(self) -> Optional[str]:
        is_round = False
        for name, module in _guarded().items():
            before = self._snapshot.get(name)
            if before is None:
                return None
            now = _attributes(module)
            changed = {k for k in before.keys() | now.keys() if before.get(k) != now.get(k)}
            changed -= {attr for mod, attr in self._ignored if mod == name}
            if not changed:
                continue
            if name != ROUND_POD_MODULE or changed != {ROUND_POD_ATTR}:
                return None
            if getattr(getattr(module, ROUND_POD_ATTR), "__module__", None) != ROUND_POD_PATCH_MODULE:
                return None
            is_round = True
        return "round" if is_round else "plain"


# ------------------------------------------------------------------------------------------------ records ---
def _read_only(items: dict) -> types.MappingProxyType:
    return types.MappingProxyType(items)


def _read_only_type() -> type:
    return types.MappingProxyType


class _Pickler(pickle.Pickler):
    """Pickles the read-only mappings (`types.MappingProxyType`) the closure's dataclasses hold, and their type."""

    def reducer_override(self, obj: Any) -> Any:
        if obj is types.MappingProxyType:
            return _read_only_type, ()
        if type(obj) is types.MappingProxyType:
            return _read_only, (dict(obj),)
        return NotImplemented


def _dumps(value: Any) -> bytes:
    buffer = io.BytesIO()
    _Pickler(buffer, protocol=pickle.HIGHEST_PROTOCOL).dump(value)
    return buffer.getvalue()


def _json(model: BaseModel) -> str:
    return model.model_dump_json(exclude=set(type(model).model_computed_fields))


def handed_out(closed: Any) -> Any:
    """What `size_as_built` hands a caller (`closure._copy`): the closed models through their JSON."""
    return replace(closed, sizing=type(closed.sizing).model_validate_json(_json(closed.sizing)),
                   bom=type(closed.bom).model_validate_json(_json(closed.bom)))


def encode_closed(closed: Any, records: list[logging.LogRecord]) -> bytes:
    """A closed design (`closure.ClosedDesign`): its models as JSON, the rest pickled, and its log records."""
    plain = [(r.name, r.levelno, r.pathname, r.lineno, r.getMessage(), r.funcName) for r in records]
    models = {name: (type(getattr(closed, name)), _json(getattr(closed, name))) for name in ("sizing", "bom")}
    return _dumps({"format": FORMAT, "shell": _dumps(replace(closed, sizing=None, bom=None)), "plain": plain,
                   "models": models})


def decode_closed(blob: bytes) -> tuple[Any, list[tuple]]:
    # Unpickling runs code: the folder holds only what this machine's own test runs wrote (the trust of __pycache__).
    stored = pickle.loads(blob)
    if stored.get("format") != FORMAT:
        raise ValueError(f"stored format {stored.get('format')}, expected {FORMAT}")
    models = {name: kind.model_validate_json(text) for name, (kind, text) in stored["models"].items()}
    return replace(pickle.loads(stored["shell"]), **models), stored["plain"]


def _replay(plain: list[tuple]) -> None:
    for name, level, pathname, lineno, message, func in plain:
        logger = logging.getLogger(name)
        logger.handle(logger.makeRecord(name, level, pathname, lineno, message, None, None, func))


class _Recorder(logging.Handler):
    """The records one thread logs (the API tests close designs in worker threads)."""

    def __init__(self) -> None:
        super().__init__(logging.NOTSET)
        self.thread = threading.get_ident()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.thread == self.thread:
            self.records.append(record)


def _write_atomic(path: Path, blob: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as handle:
        handle.write(blob)
    os.replace(handle.name, path)


# ------------------------------------------------------------------------------------------------- cache ---
class ClosureDiskCache:
    """Stands in for `closure._closed` (the closure's in-process cache): the same in-process cache, with the disk
    under it. Driven by the pytest hooks in tests/conftest.py."""

    def __init__(self, directory: Path, reads: bool, root: Path = REPO_ROOT, source: Optional[str] = None,
                 mtimes: Optional[dict[str, int]] = None) -> None:
        """`source`, `mtimes`: the code's digest and files' mtimes when the session started (`START_DIGEST`,
        `START_MTIMES`); taken now (mtimes first) if not given."""
        self.directory, self.reads, self.root = directory, reads, root
        self.hits = self.writes = self.bypassed = self.code_moved_live = 0
        self.off_reason: Optional[str] = None  # set when the cache is off for the whole session
        self._mtimes: dict[str, int] = dict(mtimes) if mtimes is not None else source_mtimes(root)
        self._source: str = source or source_digest(root)
        self._code_moved = False
        self._in_call = self._reads_paused = False
        self._module: Optional[types.ModuleType] = None
        self._original: Any = None
        self._guard: Optional[PatchGuard] = None
        self._memo: Any = None

    def install(self) -> bool:
        """Stand in for `closure._closed`, if the closure's module is loaded; snapshot the app's modules."""
        module = sys.modules.get(CLOSURE_MODULE)
        if module is None or self._module is not None or self.off_reason is not None:
            return False
        self._module, self._original = module, module._closed
        compute: Callable[..., Any] = self._original.__wrapped__
        self._memo = functools.lru_cache(maxsize=self._original.cache_info().maxsize)(
            lambda inputs, version: self._through_disk(compute, inputs, version))
        module._closed = self
        self._guard = PatchGuard(ignored=GUARD_IGNORES)
        return True

    def uninstall(self) -> None:
        if self._module is not None and self._module._closed is self:
            self._module._closed = self._original
        self._module = None

    def __call__(self, inputs: Any, code_catalog_version: int) -> Any:
        return self._memo(inputs, code_catalog_version)

    def cache_info(self) -> Any:
        return self._memo.cache_info()

    def cache_clear(self) -> None:
        """A test that clears the closure cache in its own body wants a fresh closure: no disk reads until it ends."""
        self._memo.cache_clear()
        self._reads_paused = self._reads_paused or self._in_call

    def call_started(self) -> None:
        self._in_call, self._reads_paused = True, False

    def call_ended(self) -> None:
        self._in_call = self._reads_paused = False

    def remove_stale_temporaries(self) -> None:
        """Delete what writes that crashed left behind (`_write_atomic`'s .tmp files over an hour old)."""
        if not self.directory.is_dir():
            return
        cutoff = time.time() - STALE_TEMPORARY_S
        for leftover in self.directory.glob("*.tmp"):
            try:
                if leftover.stat().st_mtime < cutoff:
                    leftover.unlink()
            except OSError as error:  # another session removed it first, or the folder is read-only
                log.debug("build cache: %s left in place (%s)", leftover.name, error)

    def code_unchanged(self) -> bool:
        """The files are still those the session started on: the same set, each last written when it was, with the
        same content. Once they are not, the session neither reads nor stores again: its modules may be the old code
        or the new, and it cannot tell which. The mtimes catch an edit put back (same bytes, a module imported while
        it was edited)."""
        if not self._code_moved and not self._files_as_at_start():
            self._code_moved = True
            log.warning("build cache: src/ or data/ changed during this session; it reads and stores no closure more")
        return not self._code_moved

    def _files_as_at_start(self) -> bool:
        try:
            return source_mtimes(self.root) == self._mtimes and source_digest(self.root) == self._source
        except OSError:  # a file removed between the listing and the read
            return False

    def counters(self) -> dict[str, Any]:
        """What this session's cache did, as plain data (a worker hands it to the controller)."""
        return {"hits": self.hits, "writes": self.writes, "bypassed": self.bypassed,
                "code_moved_live": self.code_moved_live, "code_moved": self._code_moved,
                "off_reason": self.off_reason, "directory": str(self.directory)}

    def summary(self) -> Optional[str]:
        """The run's closing line (see `summarise`)."""
        return summarise([self.counters()])

    def key(self, inputs: Any, version: int, pods: str) -> str:
        text = json.dumps({"format": FORMAT, "source": self._source, "pods": pods, "env": _environment(),
                           "loggers": _logger_levels(), "inputs": inputs_digest(inputs.value, version)})
        return hashlib.sha256(text.encode()).hexdigest()

    def _through_disk(self, compute: Callable[..., Any], inputs: Any, version: int) -> Any:
        if not self.code_unchanged():
            self.code_moved_live += 1
            return compute(inputs, version)
        pods = self._guard.state() if self._guard is not None else None
        if pods is None:
            self.bypassed += 1
            return compute(inputs, version)
        path = self.directory / f"closure-{self.key(inputs, version, pods)}.pickle"
        if self.reads and not self._reads_paused and path.is_file():
            try:
                closed, plain = decode_closed(path.read_bytes())
            except Exception as error:  # noqa: BLE001 - an unreadable record is a miss, said in the log
                log.warning("build cache: %s unreadable (%s); closing afresh", path.name, error)
            else:
                self.hits += 1
                _replay(plain)
                return closed
        return self._compute_and_store(compute, inputs, version, path, adopt=pods == "plain")

    def _computed(self, compute: Callable[..., Any], inputs: Any, version: int, adopt: bool) -> Any:
        """The live closure. With nothing patched (`adopt`), the app modules it imported on the way join the guard's
        snapshot: what they bound at import is what the app binds. Under the round-pod switch they might have bound
        the switch, so they stay out (and keep the cache off while loaded)."""
        before = set(sys.modules)
        try:
            return compute(inputs, version)
        finally:
            if adopt and self._guard is not None:
                self._guard.adopt(set(sys.modules) - before)

    def _compute_and_store(self, compute: Callable[..., Any], inputs: Any, version: int, path: Path,
                           adopt: bool) -> Any:
        recorder = _Recorder()
        logging.root.addHandler(recorder)
        try:
            with warnings.catch_warnings(record=True) as caught:
                closed = self._computed(compute, inputs, version, adopt)
        finally:
            logging.root.removeHandler(recorder)
        for w in caught:  # handed on to whoever records them, as if never caught
            warnings.warn_explicit(w.message, w.category, w.filename, w.lineno, source=w.source)
        if caught or any(r.exc_info for r in recorder.records):
            return closed
        if not self.code_unchanged():  # edited while it closed: by which code, nobody knows
            self.code_moved_live += 1
            return closed
        blob = encode_closed(closed, recorder.records)
        if decode_closed(blob)[0] != handed_out(closed):
            log.warning("build cache: %s does not read back equal; not stored", path.name)
            return closed
        try:
            _write_atomic(path, blob)
        except OSError as error:  # a read-only or full disk costs the next run a closure, not this test
            log.warning("build cache: could not store %s (%s)", path.name, error)
            return closed
        self.writes += 1
        return closed


def summarise(counters: list[dict[str, Any]]) -> Optional[str]:
    """The closing line for one session's `counters()`, or the sum of every worker's: what the cache did and, said
    apart, when it lost its speed-up (off for the whole run, or from the moment the code changed). None when the
    cache did nothing and lost nothing."""
    off = [c for c in counters if c["off_reason"] is not None]
    reasons = "; ".join(sorted({c["off_reason"] for c in off}))
    if counters and len(off) == len(counters):
        return f"closure cache: OFF for this run ({reasons}); every closure was closed live"
    total = {k: sum(c[k] for c in counters) for k in ("hits", "writes", "bypassed", "code_moved_live")}
    moved = any(c["code_moved"] for c in counters)
    if not (any(total.values()) or moved):
        return None
    line = (f"closure cache: {total['hits']} read, {total['writes']} stored, "
            f"{total['bypassed']} closed live under a patch ({counters[0]['directory']})")
    if moved:
        line += (f"; OFF from the moment src/ or data/ changed: {total['code_moved_live']} closed live "
                 "because the code moved")
    if off:
        line += f"; OFF for the whole run in {len(off)} of {len(counters)} workers ({reasons})"
    return line


def _opted_in() -> bool:
    return os.environ.get(CACHE_ENV) == "1"


def cache_from_env(cold: bool) -> Optional[ClosureDiskCache]:
    """The cache this session uses: None unless ISR_FORGE_TEST_BUILD_CACHE=1; no reads with `--cold-builds`."""
    if not _opted_in():
        return None
    directory = Path(os.environ.get(CACHE_DIR_ENV, str(REPO_ROOT / ".cache" / "test-builds")))
    cache = ClosureDiskCache(directory, reads=not cold, source=START_DIGEST, mtimes=START_MTIMES)
    if APP_LOADED_AT_START:  # the digest was taken after the app was imported: it may not be the code that runs
        cache.off_reason = f"app code was imported before the digest was taken: {APP_LOADED_AT_START[0]} ..."
        log.warning("build cache: off for this session; %s", cache.off_reason)
    return cache


# Taken at import, before conftest imports the app (`APP_LOADED_AT_START`): the code this session runs.
# The mtimes first: a file written between the two reads then differs from them, and so stops the cache.
START_MTIMES: Final[Optional[dict[str, int]]] = source_mtimes(REPO_ROOT) if _opted_in() else None
START_DIGEST: Final[Optional[str]] = source_digest(REPO_ROOT) if _opted_in() else None
