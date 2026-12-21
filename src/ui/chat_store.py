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
from src.ui.run_folder import CHAT_FILE, read_json, warn_once

SKIPPED_MESSAGES: Final[str] = "%s in %s has chat messages that do not parse; skipping message(s) %s"


def message_json(message: ChatMessage) -> dict[str, object]:
    """role, text and what-if results (change, solver facts or error), plus the cost and audit fields."""
    return {**message.to_json(), "rounds": message.rounds, "stray_numbers": list(message.stray_numbers),
            "proposal": None if message.proposal is None else message.proposal.model_dump(mode="json")}


def write_chat(run_dir: Path, run_id: str, history: Sequence[ChatMessage]) -> None:
    """Rewrite the run folder's design_chat.json (temp file + rename, so a reader never sees half a file)."""
    payload = {"run_id": run_id, "messages": [message_json(m) for m in history]}
    write_text_atomic(run_dir / CHAT_FILE, json.dumps(payload, indent=2))


def read_chat_history(run_dir: Path) -> tuple[ChatMessage, ...]:
    """The saved messages, oldest first. A message that does not parse is skipped; one warning per file version
    names the run folder and the skipped positions in the file's messages array (non-object entries keep their
    position), so a reopened run does not refill the log on every read."""
    path = run_dir / CHAT_FILE
    data = read_json(path)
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
