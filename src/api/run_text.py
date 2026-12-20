"""Reading a run's JSON files safely for the API (the scene endpoint and the run JSON's flight chart): only through
`open_run_file` (no link, no FIFO, nothing outside the run folder), under a byte cap checked before reading, with one
tuple of the errors that mean "this file cannot be read". Kept free of Streamlit.

Under the caps a request still holds the file's text and its parsed JSON in memory (a few times the file's size, per
threadpool worker). Planting a file that large needs local write access to the outputs folder, the same trust boundary
as Task 4's TOCTOU note, so the caps bound the cost rather than make it small.
"""
import os
from pathlib import Path
from typing import Final, Optional

from src.ui.run_files import open_run_file
from src.viewer.build import TextReader, ViewerError

# ViewerError: unreadable or malformed; ValueError: not JSON, or an integer past Python's digit limit;
# RecursionError: arrays nested too deep; ArithmeticError: an integer too large for a float (OverflowError).
UNREADABLE: Final[tuple[type[Exception], ...]] = (ViewerError, ValueError, RecursionError, ArithmeticError)


class RunFileTooLarge(Exception):
    """A run file larger than the cap it was opened under; it was not read."""

    def __init__(self, relative: str, size: int, limit: int) -> None:
        super().__init__(f"{relative} is {size} bytes, over the {limit}-byte cap")
        self.size: int = size
        self.limit: int = limit


def read_run_text(run_dir: Path, relative: str, max_bytes: int) -> Optional[str]:
    """The run file's UTF-8 text through `open_run_file` (None when it is missing, is or passes through a link, or
    is not a regular file). Raises RunFileTooLarge (unread) over `max_bytes`, and ViewerError when it is there but
    cannot be read."""
    try:
        opened = open_run_file(run_dir, relative)
        if opened is None:
            return None
        with os.fdopen(opened.fd, "rb") as handle:
            if opened.size > max_bytes:
                raise RunFileTooLarge(relative, opened.size, max_bytes)
            return handle.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ViewerError(f"cannot read {relative}: {exc}") from exc


def run_text_reader(run_dir: Path, max_bytes: int) -> TextReader:
    """A `load_trace` reader that reads only through `open_run_file`, refusing files over `max_bytes`."""
    return lambda relative: read_run_text(run_dir, relative, max_bytes)
