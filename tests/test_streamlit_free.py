"""The API and the modules it shares with the Streamlit app never import streamlit."""
import subprocess
import sys
from pathlib import Path
from typing import Final

import pytest

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
STREAMLIT_FREE: list[str] = ["src.api.app"]  # each later task appends its new modules here

STREAMLIT_FREE += ["src.agent.parse_preview", "src.api.limits", "src.api.schema_payload", "src.ui.form_choices",
                   "src.ui.depth_rules", "src.ui.requirements_text", "src.ui.assumption_fields", "src.ui.plain_labels", "src.ui.run_folder"]
STREAMLIT_FREE += ["src.api.jobs", "src.api.sse"]
STREAMLIT_FREE += ["src.api.run_service", "src.api.routes_runs", "src.api.server", "src.api.request_guard",
                    "src.ui.run_index"]
STREAMLIT_FREE += ["src.api.run_detail", "src.api.tables"]
STREAMLIT_FREE += ["src.api.stage_cards"]
STREAMLIT_FREE += ["src.agent.parse_note_fields"]
STREAMLIT_FREE += ["src.api.results_rows"]
STREAMLIT_FREE += ["src.api.scene_payload", "src.api.run_text"]
STREAMLIT_FREE += ["src.ui.chat_store", "src.ui.chat_text", "src.ui.run_lineage"]
STREAMLIT_FREE += ["src.ui.fcs_rows", "src.ui.results_notes"]
STREAMLIT_FREE += ["src.api.chat_payload", "src.api.chat_service", "src.api.routes_chat"]
STREAMLIT_FREE += ["src.ui.payload_form"]
STREAMLIT_FREE += ["src.ui.option_text"]
STREAMLIT_FREE += ["src.ui.edit_change"]
STREAMLIT_FREE += ["src.ui.kit_form", "src.ui.kit_labels", "src.ui.kit_errors", "src.ui.kit_diff",
                   "src.ui.number_text"]
STREAMLIT_FREE += ["src.ui.option_guard"]
STREAMLIT_FREE += ["src.ui.explore_store", "src.api.run_gate", "src.api.finished_run", "src.api.options_payload",
                   "src.api.routes_explore"]
STREAMLIT_FREE += ["src.api.suggestions"]
STREAMLIT_FREE += ["src.api.rerun_service", "src.api.routes_rerun", "src.api.rerun_knobs", "src.api.rule_words"]


@pytest.mark.parametrize("module", STREAMLIT_FREE)
def test_module_never_imports_streamlit(module: str) -> None:
    code = f"import sys, {module}; assert 'streamlit' not in sys.modules"
    assert subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT).returncode == 0


def test_streamlit_modules_reuse_the_moved_names() -> None:
    from src.ui import (assumption_fields, assumptions_panel, depth_rules, form_choices, history, plain_labels,
                        requirements_form, requirements_text, review_widgets, run_depth)
    from src.ui import chat_panel, chat_text
    assert requirements_form.LAYOUTS is form_choices.LAYOUTS and requirements_form.GROUPS is form_choices.GROUPS
    assert review_widgets.choice_label is plain_labels.choice_label
    assert run_depth.stage_flags is depth_rules.stage_flags and run_depth.run_depth_of is depth_rules.run_depth_of
    assert history.requirements_diff is requirements_text.requirements_diff
    from src.ui import run_lineage
    assert history.RunOrigin is run_lineage.RunOrigin and history.FIRST_RUN is run_lineage.FIRST_RUN
    assert assumptions_panel.GROUPS is assumption_fields.ASSUMPTION_GROUPS
    assert chat_panel.PLACEHOLDER is chat_text.PLACEHOLDER and chat_panel.SAVE_FAILURE is chat_text.SAVE_FAILURE
    from src.ui import design_loop, option_text
    assert design_loop.checked_text is option_text.checked_text
    from src.ui import edit_change, edit_panel, results_panel
    assert edit_panel.manual_change is edit_change.manual_change and edit_panel._old_text is edit_change.old_text
    assert design_loop.RERUN_FAILURE is edit_change.RERUN_FAILURE and results_panel.EDIT_LABEL is edit_change.EDIT_LABEL
    assert chat_panel.REVIEW_CHANGE is chat_text.REVIEW_CHANGE and chat_text.REVIEW_CHANGE == "Review this change"
    assert chat_panel.NO_LLM_CAPTION == "The design chat needs an LLM (see Describe it in words)"


def test_depth_options_follow_the_toolchain() -> None:
    from src.ui import depth_rules
    from src.ui.depth_rules import DOCKER_HINT, NO_SITL_HINT
    host = depth_rules.depth_options(False, False)
    assert [(o["id"], o["available"], o["hint"]) for o in host] == [
        ("quick", True, None), ("full_no_flight", False, DOCKER_HINT), ("full", False, DOCKER_HINT)]
    no_sitl = depth_rules.depth_options(True, False)
    assert [(o["available"], o["hint"]) for o in no_sitl[1:]] == [(True, None), (False, NO_SITL_HINT)]
    assert all(o["available"] for o in depth_rules.depth_options(True, True))


def test_depth_of_stages_reads_the_stamp() -> None:
    from src.ui import depth_rules
    assert depth_rules.depth_of_stages({"aero_cad": True, "sitl": False}) == "full_no_flight"
    assert depth_rules.depth_of_stages(None) is None

