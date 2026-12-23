"""The result texts the Streamlit page and the web UI both show, in Streamlit-free modules."""
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from src.ui import results_panel
from src.ui.cost_presenters import group_priced_range
from src.agent.report import inline
from src.ui.plain_labels import CHANGE_LABELS
from src.ui.results_summary import assumptions_used_text, critic_note, fixes_note, technical_line_texts

CONFTEST = Path(__file__).parent / "conftest.py"


def test_technical_line_texts_are_verbatim_and_streamlit_keeps_its_defanged_form(quick_view):
    view = replace(quick_view, non_convergence="spar [x](http://e) <b>", validation_errors=(),
                   gates=({"name": "reserve", "passed": False, "status": "fail", "detail": "needs 20 %"},))
    assert technical_line_texts(view) == ["spar [x](http://e) <b>", "needs 20 %"]
    assert results_panel.technical_lines(view) == [inline(t) for t in technical_line_texts(view)]


def test_technical_line_texts_skip_details_the_note_already_carries(quick_view):
    view = replace(quick_view, non_convergence="note", validation_errors=("needs 20 %",),
                   gates=({"name": "reserve", "passed": False, "status": "fail", "detail": "needs 20 %"},))
    assert technical_line_texts(view) == ["note"]


def test_fixes_note_only_for_a_refusal_without_fixes(quick_view):
    assert fixes_note(replace(quick_view, status="not_converged", sizing=None, options=())) == "No single change closes it"
    assert fixes_note(quick_view) is None


def test_assumptions_used_text_lists_changed_assumptions(quick_view):
    assert assumptions_used_text(quick_view) == "Assumptions used: defaults"
    changed = replace(quick_view, design_assumptions=quick_view.design_assumptions.model_copy(
        update={"liion_specific_energy_wh_kg": 250.0}))
    assert assumptions_used_text(changed) == (
        f"Assumptions used: {CHANGE_LABELS['liion_specific_energy_wh_kg']} 250 (default 200)")
    assert assumptions_used_text(replace(quick_view, assumptions_recorded=False)) == "Assumptions used: not recorded"


def test_critic_note_names_the_llm_only_when_used(quick_view):
    assert critic_note(quick_view) == "Critic: bounded rule-table steps are applied and always win on failed gates."
    assert critic_note(replace(quick_view, used_llm=True)).startswith("Critic: the LLM proposes knob changes; ")


def test_group_priced_range_sums_only_priced_lines(quick_view):
    lines = list(quick_view.cost.lines)
    priced = [ln for ln in lines if ln.is_priced]
    assert group_priced_range(lines) == (sum(ln.cost_low_usd for ln in priced), sum(ln.cost_high_usd for ln in priced))
    assert group_priced_range([]) == (None, None)


def test_conftest_imports_without_fastapi():
    """fastapi is an optional extra the Docker image lacks; with it blocked, conftest must still import."""
    code = ("import sys; sys.modules['fastapi'] = None; sys.modules['starlette'] = None; import tests.conftest")
    result = subprocess.run([sys.executable, "-c", code], cwd=CONFTEST.parent.parent, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
