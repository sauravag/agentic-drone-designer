"""The web UI's saved alternatives, `explore.json`: `{"run_id", "options": [ExploreOption.to_json(), ...]}`.

Exploring again replaces the file. Streamlit keeps its alternatives in the session and never writes this file. Reading
is tolerant, writing is atomic. Kept free of Streamlit.
"""
import json
from pathlib import Path
from typing import Any, Final, Mapping, Optional, Sequence

from src.fs_atomic import write_text_atomic
from src.ui.option_guard import OPTIONS_MAX_BYTES
from src.ui.run_folder import read_json, readable_options, warn_once

EXPLORE_FILE: Final[str] = "explore.json"
EXPLORE_MAX_BYTES: Final[int] = OPTIONS_MAX_BYTES


def write_explored(run_dir: Path, run_id: str, options: Sequence[Mapping[str, Any]]) -> None:
    """Rewrite explore.json (temp file + rename). Raises OSError, or ValueError for a NaN or infinity (not JSON)."""
    payload = {"run_id": run_id, "options": [dict(option) for option in options]}
    write_text_atomic(run_dir / EXPLORE_FILE, json.dumps(payload, indent=2, allow_nan=False))


def read_explored(run_dir: Path) -> Optional[tuple[dict[str, Any], ...]]:
    """The saved options that can be used: () when nothing was found, None when the run was never explored, the file
    cannot be read or every option in it is damaged (which must not read as "nothing found")."""
    path = run_dir / EXPLORE_FILE
    data = read_json(path, EXPLORE_MAX_BYTES)
    if data is None:
        return None
    raw = data.get("options") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        warn_once(path, "%s in %s has no options list; ignoring it", EXPLORE_FILE, run_dir, kind="no-options")
        return None
    options = readable_options(path, raw)
    return options if options or not raw else None
