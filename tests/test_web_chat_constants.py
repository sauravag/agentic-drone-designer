"""The web chat's copy is Streamlit's, so the two UIs cannot drift apart silently."""
import re
from pathlib import Path
from typing import Final

from src.ui import chat_text

CHAT_COPY_TS: Final[Path] = Path(__file__).resolve().parent.parent / "web" / "src" / "results" / "chatCopy.ts"

# Web constant name -> the Streamlit string it mirrors.
PINNED: Final[dict[str, str]] = {
    "CHAT_HEADING": chat_text.CHAT_HEADING,
    "CHAT_PLACEHOLDER": chat_text.PLACEHOLDER,
    "CHAT_SENDING": chat_text.SPINNER_TEXT,
    "CHAT_NO_LLM": chat_text.NO_LLM_SHORT,
}


def _web_constant(source: str, name: str) -> str:
    match = re.search(rf'{name} = "([^"]+)"', source)
    assert match, f"chatCopy.ts must declare {name}"
    return match.group(1)


def test_the_chat_copy_matches_streamlit() -> None:
    source = CHAT_COPY_TS.read_text(encoding="utf-8")
    for name, streamlit_text in PINNED.items():
        assert _web_constant(source, name) == streamlit_text, name
