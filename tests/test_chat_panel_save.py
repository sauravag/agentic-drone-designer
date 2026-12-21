"""Streamlit's chat panel saves by appending to design_chat.json, so the web's saved turns survive (final review)."""
from pathlib import Path

import pytest

from tests.reference_designs import REQ_FAILED
from tests.test_ui import _form_app_with


def test_a_streamlit_question_keeps_the_web_turns_saved_on_disk(tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """Streamlit's history is session-only, but its save appends to the file: a web turn is never erased and a
    turn already on disk is never written twice."""
    from src.agent.agent_schemas import DesignerTurn
    from src.agent.design_chat import ChatMessage
    from src.ui.chat_store import read_chat_history, write_chat
    from tests.agent_fakes import ScriptedLLM

    turns = [DesignerTurn(message="first answer", what_ifs=[], proposal=None, done=True),
             DesignerTurn(message="second answer", what_ifs=[], proposal=None, done=True)]
    at = _form_app_with(tmp_path, monkeypatch, REQ_FAILED, llm=ScriptedLLM(designer_turns=turns))
    run_dir = next((tmp_path / "outputs").glob("*/requirements.json")).parent
    write_chat(run_dir, run_dir.name, (ChatMessage(role="designer", text="web question"),
                                       ChatMessage(role="agent", text="web answer")))
    at.chat_input(key="design_chat").set_value("Keep electric?").run()
    assert not at.exception
    at.chat_input(key="design_chat").set_value("And lighter?").run()
    assert not at.exception
    assert [m.text for m in read_chat_history(run_dir)] == [
        "web question", "web answer", "Keep electric?", "first answer", "And lighter?", "second answer"]
    shown = [m.markdown[0].value for m in at.chat_message]
    assert not any("web question" in text for text in shown)  # the screen stays session-based (decision 7)
