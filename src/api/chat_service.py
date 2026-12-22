"""One design-chat exchange (runs on the side pool) and the gate that allows one question per run at a time.

`agent_service.chat` is called through its module and `append_chat` through this module's globals so a test can replace
either. Kept free of Streamlit.
"""
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from src.agent.design_chat import ChatMessage
from src.api.chat_payload import chat_closed_reason
from src.ui import agent_service
from src.ui.agent_service import AgentRunView
from src.ui.chat_store import ChatTooLong, append_chat, read_chat_history
from src.ui.run_folder import load_run_view

logger: Final[logging.Logger] = logging.getLogger(__name__)
DESIGNER_ROLE: Final[str] = "designer"


class ChatClosed(Exception):
    """The run cannot take a question (no finished design); `message` says why."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message: str = message


@dataclass(frozen=True)
class ChatTurn:
    view: AgentRunView
    history: tuple[ChatMessage, ...]
    saved: bool


class ChatGate:
    """The runs with a question in flight: `claim` is False when the run already has one."""

    def __init__(self) -> None:
        self._lock: threading.Lock = threading.Lock()
        self._claimed: set[str] = set()

    def claim(self, run_id: str) -> bool:
        with self._lock:
            if run_id in self._claimed:
                return False
            self._claimed.add(run_id)
            return True

    def release(self, run_id: str) -> None:
        with self._lock:
            self._claimed.discard(run_id)


def ask(run_dir: Path, message: str, db_path: Path) -> ChatTurn:
    """Answer `message` about the run in `run_dir` and save the exchange.

    Raises ChatClosed when the run has no finished design; whatever `agent_service.chat` raises propagates and
    nothing is written. The exchange is added to what is on disk after the answer, not before it: an answer can take
    minutes, and Streamlit may save a turn meanwhile. A failed save is logged and reported as `saved=False`: the answer
    is still returned."""
    view: AgentRunView = load_run_view(run_dir)
    reason = chat_closed_reason(view)
    if reason is not None:
        raise ChatClosed(reason)
    earlier = read_chat_history(run_dir)
    reply = agent_service.chat(view, earlier, message, db_path)
    exchange = (ChatMessage(role=DESIGNER_ROLE, text=message), reply)
    try:
        return ChatTurn(view=view, history=append_chat(run_dir, view.run_id, exchange), saved=True)
    except (OSError, ChatTooLong):
        logger.exception("could not save the design chat of run %s", view.run_id)
        return ChatTurn(view=view, history=(*earlier, *exchange), saved=False)
