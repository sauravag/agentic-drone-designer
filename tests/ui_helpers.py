"""Helpers shared by the AppTest-driven UI test modules."""
import functools
import tempfile
from pathlib import Path
from typing import Any


def quick(at: Any) -> None:
    """Pick the quick check (sizing + parts only) when the depth radio is live; on the host it already is."""
    depth = at.radio(key="run_depth")
    if not depth.disabled:
        depth.set_value("quick")


@functools.lru_cache(maxsize=1)
def _catalog_folder() -> tempfile.TemporaryDirectory:
    """Held for the session; removed at interpreter exit by its finalizer."""
    return tempfile.TemporaryDirectory(prefix="ui-catalog-")


def shared_catalog() -> Path:
    """One catalogue path for the UI tests that design through the form (Task 13p, brief item 11): the closure caches on
    the catalogue's path (`closure._cache_key`), so a mission one test has closed is served to the next from the cache
    and the module runs g1's default closure once, not once a test. The app seeds the file on first use."""
    return Path(_catalog_folder().name) / "catalog.db"
