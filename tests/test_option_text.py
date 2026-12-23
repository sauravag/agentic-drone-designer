"""The option and explore copy lives outside Streamlit so the web UI words options the same way."""
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.agent.report import inline
from src.ui import design_loop, option_text
from src.ui.agent_service import AgentRunView
from src.ui.option_text import (card_detail, card_title, is_no_lighter, other_line, saving_text, savings_first,
                                savings_suffix, savings_text, tried_text)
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


def test_savings_suffix_is_empty_without_a_saving_to_show() -> None:
    assert savings_suffix({"mtow_saved_kg": 0.61}, saving=True) == ": model estimate: MTOW − 0.6 kg"
    assert savings_suffix({"mtow_saved_kg": 0.61}, saving=False) == ""
    assert savings_suffix({}, saving=True) == ""


@pytest.mark.parametrize(("saved_kg", "words"), [
    (0.61, "MTOW − 0.6 kg"), (0.06, "MTOW − 0.1 kg"), (0.04, "about the same weight"), (0.0, "about the same weight"),
    (-0.04, "about the same weight"), (-0.06, "0.1 kg heavier"), (-1.24, "1.2 kg heavier")])
def test_a_saving_that_rounds_to_nothing_and_a_heavier_design_are_said_in_words(saved_kg: float, words: str) -> None:
    assert saving_text(saved_kg) == words
    assert is_no_lighter({"mtow_saved_kg": saved_kg}) is not words.startswith("MTOW")


def test_the_kit_closed_saving_decides_when_a_card_has_both() -> None:
    lost_on_the_kit = {"mtow_saved_kg": 0.6, "kit_closed_saved_kg": -0.12}
    won_on_the_kit = {"mtow_saved_kg": 0.0, "kit_closed_saved_kg": 0.3}
    assert savings_text(lost_on_the_kit) == "model estimate: MTOW − 0.6 kg; kit-closed: 0.1 kg heavier"
    assert is_no_lighter(lost_on_the_kit) and not is_no_lighter(won_on_the_kit)


def test_the_real_savings_come_first_and_the_solvers_order_stays_otherwise() -> None:
    saved = {"same": 0.01, "a": 0.3, "heavier": -0.5, "b": 0.9, "unknown": None, "same_too": -0.02}
    options = [{"id": name, "closes": True, "mtow_saved_kg": kg} for name, kg in saved.items()]
    tried = {"id": "tried", "closes": False, "mtow_saved_kg": -0.5}  # not a card: stays where it was
    assert [o["id"] for o in savings_first([tried, *options])] == [
        "tried", "a", "b", "unknown", "same", "heavier", "same_too"]


@pytest.mark.parametrize("damaged", [3, {}, {"mtow_saved_kg": "0.6"}, {"mtow_saved_kg": 10 ** 400},
                                     {"mtow_saved_kg": float("nan")}, {"kit_closed_saved_kg": [1]}])
def test_ordering_leaves_a_damaged_option_for_the_check_to_skip(damaged: object) -> None:
    good = {"closes": True, "mtow_saved_kg": 0.5}
    assert savings_first([damaged, good]) == (damaged, good)


def test_streamlit_shows_the_alternatives_in_the_same_order(run_view: AgentRunView,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    page = MagicMock()
    page.button.return_value = False
    result = {"mtow_kg": 2.5, "dod_group": 1}
    explored = tuple({"closes": True, "change": _change(endurance_hours=hours), "mtow_saved_kg": saved,
                      "result": result} for hours, saved in ((1.8, 0.0), (1.5, 0.61)))
    page.session_state = {design_loop.EXPLORED_KEY: {"r1": explored}}
    monkeypatch.setattr(design_loop, "st", page)
    design_loop.render_options(run_view, Path("unused"))
    assert [call.args[0] for call in page.markdown.call_args_list] == [
        "**Endurance (h) 2 → 1.5**: model estimate: MTOW − 0.6 kg",
        "**Endurance (h) 2 → 1.8**: model estimate: about the same weight"]
    selects = [call.kwargs for call in page.button.call_args_list if call.args[0] == "Select"]
    assert [(kwargs["key"], kwargs["args"][0].requirements.endurance_hours) for kwargs in selects] == [
        ("select_option_0", 1.5), ("select_option_1", 1.8)]


def test_only_the_change_is_bold_on_a_streamlit_card(run_view: AgentRunView, monkeypatch: pytest.MonkeyPatch) -> None:
    page = MagicMock()
    monkeypatch.setattr(design_loop, "st", page)
    option = {"change": _change(endurance_hours=1.5), "mtow_saved_kg": 0.61, "group_drop": True,
              "result": {"mtow_kg": 2.5, "dod_group": 1}}
    design_loop._closing_card(0, option, run_view, saving=True)
    page.markdown.assert_called_once_with(
        "**Endurance (h) 2 → 1.5**: model estimate: MTOW − 0.6 kg, drops a DoD group")


def test_card_detail_joins_the_outcome_and_how_it_was_checked() -> None:
    option = {"result": {"mtow_kg": 16.6, "dod_group": 2}, "basis": "model estimate"}
    assert card_detail(option) == "MTOW 16.6 kg · Group 2 — checked with sizing + catalog only (model estimate)"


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
