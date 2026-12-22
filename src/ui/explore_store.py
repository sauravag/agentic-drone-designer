"""The web UI's saved alternatives, `explore.json`: `{"run_id", "options": [ExploreOption.to_json(), ...]}`.

Exploring again replaces the file. Streamlit keeps its alternatives in the session and never writes this file. Reading
is tolerant, writing is atomic. Kept free of Streamlit.
"""
import json
from pathlib import Path
from typing import Any, Final, Mapping, Optional, Sequence

from src.fs_atomic import write_text_atomic
from src.ui.run_folder import read_json, warn_once

EXPLORE_FILE: Final[str] = "explore.json"
EXPLORE_MAX_BYTES: Final[int] = 1024 * 1024  # about ten options of 2 KB each: anything near this is not one of ours


def write_explored(run_dir: Path, run_id: str, options: Sequence[Mapping[str, Any]]) -> None:
    """Rewrite explore.json (temp file + rename). Raises OSError, or ValueError for a NaN or infinity (not JSON)."""
    payload = {"run_id": run_id, "options": [dict(option) for option in options]}
    write_text_atomic(run_dir / EXPLORE_FILE, json.dumps(payload, indent=2, allow_nan=False))


def read_explored(run_dir: Path) -> Optional[tuple[dict[str, Any], ...]]:
    """The saved options: None when the run was never explored or the file cannot be read, () when nothing was found.

    An entry that is not an object reads as {}: the option builder skips it by position, and a file holding only
    damaged entries is never mistaken for "nothing found"."""
    path = run_dir / EXPLORE_FILE
    data = read_json(path, EXPLORE_MAX_BYTES)
    if data is None:
        return None
    options = data.get("options") if isinstance(data, dict) else None
    if not isinstance(options, list):
        warn_once(path, "%s in %s has no options list; ignoring it", EXPLORE_FILE, run_dir, kind="no-options")
        return None
    return tuple(option if isinstance(option, dict) else {} for option in options)
