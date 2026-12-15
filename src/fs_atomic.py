"""Write a file so a concurrent reader sees either the old content or the new, never half a file."""
import os
import tempfile
from pathlib import Path
from typing import Final

# mkstemp creates 0600; a run file is read by other processes (e.g. the host reading a Docker run's folder), so it
# gets the mode `write_text` gave it under the usual 022 umask.
FILE_MODE: Final[int] = 0o644


def write_text_atomic(path: Path, text: str) -> None:
    """A uniquely named temp file in the same folder (so the rename stays on one filesystem and two concurrent
    writers never share a temp file), then `os.replace`. The temp file is removed when anything fails, and the old
    file is left untouched."""
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(temp, FILE_MODE)
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
