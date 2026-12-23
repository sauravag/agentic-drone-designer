"""The web's explore and re-run copy is Streamlit's, so the two UIs cannot drift apart silently."""
import re
from pathlib import Path
from typing import Final

import pytest

from src.ui import chat_text, edit_change, option_text

RESULTS_DIR: Final[Path] = Path(__file__).resolve().parent.parent / "web" / "src" / "results"

# (web file, constant name) -> the Python string it mirrors.
PINNED: Final[dict[tuple[str, str], str]] = {
    ("optionsCopy.ts", "EXPLORE_LABEL"): option_text.EXPLORE_LABEL,
    ("optionsCopy.ts", "EXPLORE_HELP"): option_text.EXPLORE_HELP,
    ("optionsCopy.ts", "EXPLORE_BUSY_TEXT"): option_text.EXPLORE_BUSY_TEXT,
    ("optionsCopy.ts", "ALTERNATIVES_HEADING"): option_text.ALTERNATIVES_HEADING,
    ("optionsCopy.ts", "SELECT_LABEL"): option_text.SELECT_LABEL,
    ("optionsCopy.ts", "EDIT_LABEL"): edit_change.EDIT_LABEL,
    ("chatCopy.ts", "REVIEW_CHANGE"): chat_text.REVIEW_CHANGE,
}


@pytest.mark.parametrize(("file_name", "name"), list(PINNED))
def test_the_web_copy_matches_the_shared_words(file_name: str, name: str) -> None:
    source = (RESULTS_DIR / file_name).read_text(encoding="utf-8")
    match = re.search(rf'^export const {name} =\s*"([^"]+)";', source, re.MULTILINE)
    assert match, f"{file_name} must declare {name}"
    assert match.group(1) == PINNED[(file_name, name)]
