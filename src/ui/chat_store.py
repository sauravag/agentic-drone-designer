"""The design chat's saved file, `design_chat.json` (spec 7.3), read and written without Streamlit.

The Streamlit chat panel and the web API share this format: `{"run_id", "messages": [...]}`, each message being
`ChatMessage.to_json()` plus `rounds`, `stray_numbers` and `proposal`. Reading is tolerant (a message that does
not parse is skipped, with one warning per file); writing is atomic and lets an `OSError` reach the caller.
"""

import json
from pathlib import Path
from typing import Final, Sequence

from src.agent.design_chat import ChatMessage
from src.fs_atomic import write_text_atomic
from src.ui.run_folder import CHAT_FILE, is_regular_file, read_json, warn_once

# The largest design_chat.json we read. A web exchange is one question (2,000 characters, at most 8 KB in UTF-8) and
# one answer: the LLM's text (a few thousand tokens, under 64 KB), at most MAX_ROUNDS x MAX_WHAT_IFS = 3 x 4 = 12
# what-if results of about 2 KB each (24 KB) and a proposal (about 2 KB): roughly 100 KB. Streamlit lets one run hold
# several exchanges, so the cap is 1 MiB, about ten of them; a larger file is not one of ours.
CHAT_MAX_BYTES: Final[int] = 1024 * 1024
SKIPPED_MESSAGES: Final[str] = "%s in %s has chat messages that do not parse; skipping message(s) %s"
CHAT_TOO_LONG: Final[str] = "This run's chat is too long to continue here."


class ChatTooLong(Exception):
    """design_chat.json is over CHAT_MAX_BYTES: it reads as empty, so writing to it would erase the saved chat."""


def chat_too_long(run_dir: Path) -> bool:
    """True when the run folder holds a design_chat.json we refuse to read for its size."""
    path = run_dir / CHAT_FILE
    if not is_regular_file(path):
        return False
    try:
        return path.stat().st_size > CHAT_MAX_BYTES
    except OSError:
        return False


def message_json(message: ChatMessage) -> dict[str, object]:
    """role, text and what-if results (change, solver facts or error), plus the cost and audit fields."""
    return {**message.to_json(), "rounds": message.rounds, "stray_numbers": list(message.stray_numbers),
            "proposal": None if message.proposal is None else message.proposal.model_dump(mode="json")}


def write_chat(run_dir: Path, run_id: str, history: Sequence[ChatMessage]) -> None:
    """Rewrite the run folder's design_chat.json (temp file + rename, so a reader never sees half a file)."""
    payload = {"run_id": run_id, "messages": [message_json(m) for m in history]}
    write_text_atomic(run_dir / CHAT_FILE, json.dumps(payload, indent=2))


def append_chat(run_dir: Path, run_id: str, new: Sequence[ChatMessage]) -> tuple[ChatMessage, ...]:
    """Add `new` after the messages already on disk and return the saved history.

    Whatever another UI saved meanwhile is kept; only two writers in the same instant can lose a turn (last writer
    wins). Raises ChatTooLong, writing nothing, when the file is over CHAT_MAX_BYTES; an OSError reaches the caller."""
    if chat_too_long(run_dir):
        raise ChatTooLong(CHAT_TOO_LONG)
    history = (*read_chat_history(run_dir), *new)
    write_chat(run_dir, run_id, history)
    return history


def read_chat_history(run_dir: Path) -> tuple[ChatMessage, ...]:
    """The saved messages, oldest first; a file over CHAT_MAX_BYTES (warned once) reads as empty. A message that does
    not parse is skipped; one warning per file version names the run folder and the skipped positions in the file's
    messages array (non-object entries keep their position), so a reopened run does not refill the log on every read."""
    path = run_dir / CHAT_FILE
    data = read_json(path, CHAT_MAX_BYTES)
    raw_messages = data.get("messages") if isinstance(data, dict) else None
    messages: list[ChatMessage] = []
    skipped: list[int] = []
    for index, raw in enumerate(raw_messages if isinstance(raw_messages, list) else ()):
        try:
            messages.append(ChatMessage.from_json(raw))
        except ValueError:  # pydantic's ValidationError is a ValueError
            skipped.append(index)
    if skipped:
        warn_once(path, SKIPPED_MESSAGES, CHAT_FILE, run_dir, ", ".join(map(str, skipped)), kind="skipped-chat")
    return tuple(messages)
