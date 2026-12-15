"""Write a file so a concurrent reader sees either the old content or the new, never half a file."""
import os
from pathlib import Path


def write_text_atomic(path: Path, text: str) -> None:
    """Temp file in the same folder (so the rename stays on one filesystem), then `os.replace`. The temp file is
    removed when anything fails, and the old file is left untouched."""
    temp = path.with_name(f".{path.name}.tmp")
    try:
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
