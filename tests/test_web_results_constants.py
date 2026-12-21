"""The web's archive button label is Streamlit's, so the two UIs cannot drift apart silently."""
import re
from pathlib import Path
from typing import Final

from src.ui.design_archive import ZIP_LABEL

DOWNLOAD_TS: Final[Path] = Path(__file__).resolve().parent.parent / "web" / "src" / "results" / "download.ts"


def test_the_archive_label_matches_streamlit() -> None:
    match = re.search(r'ARCHIVE_LABEL = "([^"]+)"', DOWNLOAD_TS.read_text(encoding="utf-8"))
    assert match, "download.ts must declare ARCHIVE_LABEL"
    assert match.group(1) == ZIP_LABEL
