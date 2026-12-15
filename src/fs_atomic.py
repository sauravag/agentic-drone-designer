"""Write a file so a concurrent reader sees either the old content or the new, never half a file."""
import os
import tempfile
from pathlib import Path
from typing import Final


def _process_umask() -> int:
    """The process umask. Reading it means setting it, which races other threads; so it is read once, at import
    (imports run before the API starts any worker)."""
    mask = os.umask(0)
    os.umask(mask)
    return mask


# mkstemp creates 0600; a run file gets the mode a plain `write_text` would have given it.
FILE_MODE: Final[int] = 0o666 & ~_process_umask()


def write_text_atomic(path: Path, text: str) -> None:
    """A uniquely named temp file in the same folder (so the rename stays on one filesystem and two concurrent
    writers never share a temp file), then `os.replace`. The temp file is removed when anything fails, and the old
    file is left untouched."""
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temp = Path(temp_name)
    try:
        os.fchmod(fd, FILE_MODE)
        handle = os.fdopen(fd, "w", encoding="utf-8")
    except BaseException:
        os.close(fd)
        temp.unlink(missing_ok=True)
        raise
    try:
        with handle:
            handle.write(text)
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
