"""The option and explore copy lives outside Streamlit so the web UI words options the same way."""
from pathlib import Path

import pytest

from src.agent.report import inline
from src.ui import design_loop, option_text
from src.ui.agent_service import AgentRunView
from src.ui.option_text import card_detail, card_title, other_line, tried_text
from tests.reference_designs import G1_ELECTRIC_FW


@pytest.fixture()
def run_view(tmp_path: Path) -> AgentRunView:
    return AgentRunView("converged", run_id="r1", out_dir=tmp_path, requirements=G1_ELECTRIC_FW)


def _change(**req: object) -> dict[str, object]:
    return {"label": "x", "requirements": req, "assumptions": {}, "knobs": {}}


def test_card_title_joins_the_change_and_its_savings() -> None:
    option = {"mtow_saved_kg": 0.61, "kit_closed_saved_kg": 0.31, "group_drop": True}
    assert card_title(option, "Endurance (h) 2 → 1.5", saving=True) == (
        "Endurance (h) 2 → 1.5: model estimate: MTOW − 0.6 kg; kit-closed: MTOW − 0.3 kg, drops a DoD group")
    assert card_title(option, "Endurance (h) 2 → 1.5", saving=False) == "Endurance (h) 2 → 1.5"


def test_card_title_has_no_savings_when_the_option_carries_none() -> None:
    assert card_title({}, "Endurance (h) 2 → 1.5", saving=True) == "Endurance (h) 2 → 1.5"


def test_card_detail_joins_the_outcome_and_how_it_was_checked() -> None:
    option = {"result": {"mtow_kg": 16.6, "dod_group": 2}, "basis": "model estimate"}
    assert card_detail(option) == (f"{option_text.outcome_text(option['result'])} — "
                                   f"{option_text.checked_text(option)}")
    assert card_detail(option).endswith("checked with sizing + catalog only (model estimate)")


def test_other_line_is_plain_by_default_and_escaped_for_streamlit(run_view: AgentRunView) -> None:
    option = {"closes": False, "change": _change(endurance_hours=1.0), "result": {"reason": "# a\n  b"}}
    plain = other_line(option, run_view)
    assert plain.endswith(" — # a\n  b") and not plain.startswith("- ")
    assert other_line(option, run_view, escape=inline).endswith(" — a b")


def test_other_line_for_an_unchecked_option_says_it_ran_out_of_time(run_view: AgentRunView) -> None:
    from src.agent.explorer import TIME_BUDGET_REASON
    option = {"closes": False, "change": _change(endurance_hours=1.0), "result": {"reason": TIME_BUDGET_REASON}}
    assert other_line(option, run_view).endswith(option_text.NOT_CHECKED_TEXT)


def test_tried_text_escapes_only_the_label_fallback(run_view: AgentRunView) -> None:
    from src.schemas.changes import ChangeSet
    empty = ChangeSet.model_validate({"label": "# a\n b", "requirements": {}, "assumptions": {}, "knobs": {}})
    assert tried_text(empty, run_view) == "# a\n b"
    assert tried_text(empty, run_view, escape=inline) == "a b"


def test_the_inline_literals_have_names() -> None:
    assert option_text.EXPLORE_LABEL == "Explore alternatives"
    assert option_text.EXPLORE_BUSY_TEXT == "Checking alternatives with sizing + catalog…"
    assert option_text.ALTERNATIVES_HEADING == "Alternatives"
    assert option_text.SELECT_LABEL == "Select"
    assert option_text.GROUP_DROP_TEXT == ", drops a DoD group"
    assert option_text.NO_ALTERNATIVES == "No alternative within the explored ranges makes this design lighter."
    assert option_text.OTHERS_HEADING == "Other options (checked and not closing, or not checked):"
    assert option_text.EXPLORE_HELP == "What would make this design lighter (sizing + catalog checks, no full run)"


def test_streamlit_keeps_its_own_names_for_the_moved_text() -> None:
    assert design_loop._outcome_text is option_text.outcome_text
