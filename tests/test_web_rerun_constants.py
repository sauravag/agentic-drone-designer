"""The web's explore and re-run copy is Streamlit's, so the two UIs cannot drift apart silently."""
import re
from pathlib import Path
from typing import Final

import pytest

from src.api.rerun_service import NOT_RECORDED
from src.ui import chat_text, edit_change, option_text

WEB_SRC: Final[Path] = Path(__file__).resolve().parent.parent / "web" / "src"

# (web file, constant name) -> the Python string it mirrors.
PINNED: Final[dict[tuple[str, str], str]] = {
    ("results/optionsCopy.ts", "EXPLORE_LABEL"): option_text.EXPLORE_LABEL,
    ("results/optionsCopy.ts", "EXPLORE_HELP"): option_text.EXPLORE_HELP,
    ("results/optionsCopy.ts", "EXPLORE_BUSY_TEXT"): option_text.EXPLORE_BUSY_TEXT,
    ("results/optionsCopy.ts", "SELECT_LABEL"): option_text.SELECT_LABEL,
    ("results/optionsCopy.ts", "EDIT_LABEL"): edit_change.EDIT_LABEL,
    ("results/chatCopy.ts", "REVIEW_CHANGE"): chat_text.REVIEW_CHANGE,
    ("rerun/rerunCopy.ts", "REVIEW_HEADING"): edit_change.REVIEW_HEADING,
    ("rerun/rerunCopy.ts", "RERUN_LABEL"): edit_change.RERUN_LABEL,
    ("rerun/rerunCopy.ts", "CANCEL_LABEL"): edit_change.CANCEL_LABEL,
    ("rerun/rerunCopy.ts", "RERUN_NOT_STARTED"): edit_change.RERUN_NOT_STARTED,
}


@pytest.mark.parametrize(("file_name", "name"), list(PINNED))
def test_the_web_copy_matches_the_shared_words(file_name: str, name: str) -> None:
    source = (WEB_SRC / file_name).read_text(encoding="utf-8")
    match = re.search(rf'^export const {name} =\s*"([^"]+)";', source, re.MULTILINE)
    assert match, f"{file_name} must declare {name}"
    assert match.group(1) == PINNED[(file_name, name)]


def test_the_sheet_and_the_review_call_an_unrecorded_value_the_same() -> None:
    source = (WEB_SRC / "sheet/rowMarks.ts").read_text(encoding="utf-8")
    match = re.search(r'UNRECORDED_WORDS: SectionWords = {\s*same: "([^"]+)"', source)
    assert match and NOT_RECORDED == f"{{value}} ({match.group(1)})"
