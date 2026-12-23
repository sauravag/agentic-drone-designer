"""Lineage and change copy shared by Streamlit's history and the web run list (no Streamlit)."""
from dataclasses import replace
from pathlib import Path

import pytest

from src.schemas.changes import ChangeSet
from src.schemas.state import RunLineage
from src.ui.agent_service import AgentRunView
from src.ui.change_format import approved_knobs, change_text
from src.ui.run_folder import OriginRecord
from src.ui.run_lineage import (FORM_FROM_RUN, FROM_EXAMPLE, INPUTS_NOT_RECORDED, KIT_CHANGED, RERUN_FROM_RUN,
                                detail_change_text, form_diff, form_text, lineage_label_text, lineage_text,
                                listing_change_text, parent_run_id_of, run_ref)
from tests.reference_designs import G1_ELECTRIC_FW

PARENT = "20261213T035849Z-a"
CHILD = "20261214T115305Z-b"
QUICK_STAGES = {"aero_cad": False, "sitl": False}
ENDURANCE = ChangeSet.model_validate({"label": "Endurance (h) 2 → 8", "requirements": {"endurance_hours": 8.0},
                                      "assumptions": {}, "knobs": {}})


@pytest.fixture()
def run_view(tmp_path: Path) -> AgentRunView:
    return AgentRunView("converged", run_id=PARENT, out_dir=tmp_path, requirements=G1_ELECTRIC_FW,
                        run_stages=QUICK_STAGES)


def _child(view: AgentRunView, **kwargs: object) -> AgentRunView:
    return AgentRunView("converged", run_id=CHILD, out_dir=view.out_dir,
                        requirements=G1_ELECTRIC_FW.model_copy(update={"endurance_hours": 8.0}),
                        run_stages=QUICK_STAGES, **kwargs)


def test_run_ref_names_the_run() -> None:
    assert run_ref(PARENT) == f"run {PARENT}"


def test_lineage_label_text_names_the_run_and_the_source() -> None:
    assert lineage_label_text("Longer   wing", PARENT, "manual") == f"Longer wing (from run {PARENT}, edited)"
    assert lineage_label_text("x", PARENT, "mystery") == f"x (from run {PARENT})"
    assert lineage_label_text("x", PARENT, None) == f"x (from run {PARENT})"


def test_listing_change_text_covers_each_origin() -> None:
    assert listing_change_text(None, OriginRecord(kind="description")) == "from description"
    assert listing_change_text(None, OriginRecord(kind="form", parent_run_id=PARENT)) == f"form (from run {PARENT})"
    assert listing_change_text(None, OriginRecord(kind="rerun", parent_run_id=PARENT)) == f"re-run (from run {PARENT})"
    assert listing_change_text(None, OriginRecord(kind="form")) is None
    assert listing_change_text(None, OriginRecord(kind="rerun")) is None
    assert listing_change_text(None, None) is None
    assert FORM_FROM_RUN.format(run_id="x") == "form (from run x)" and RERUN_FROM_RUN.format(run_id="x") == "re-run (from run x)"


def test_a_summary_lineage_wins_over_the_origin() -> None:
    lineage = {"parent_run_id": PARENT, "change_source": "chat", "change_set": {"label": "Longer"}}
    assert listing_change_text(lineage, OriginRecord(kind="description")) == f"Longer (from run {PARENT}, chat)"


@pytest.mark.parametrize("lineage", [{"parent_run_id": 3, "change_set": {"label": "x"}},
                                     {"parent_run_id": PARENT, "change_set": {"label": 4}},
                                     {"parent_run_id": PARENT}, {}])
def test_a_malformed_summary_lineage_falls_through_to_the_origin(lineage: dict) -> None:
    assert listing_change_text(lineage, OriginRecord(kind="description")) == "from description"
    assert listing_change_text(lineage, None) is None


def test_lineage_text_words_the_change_against_the_parent(run_view: AgentRunView) -> None:
    lineage = RunLineage(parent_run_id=PARENT, change_set=ENDURANCE, change_source="manual")
    assert lineage_text(lineage, run_view, "#1") == f"{change_text(ENDURANCE, run_view, plain=True)} (from #1, edited)"
    assert lineage_text(lineage, None, "#1") == lineage_label_text(ENDURANCE.label, PARENT, "manual")


def test_a_knob_kept_from_the_parent_is_not_worded_as_a_change(run_view: AgentRunView) -> None:
    def rerun(label: str, knobs: dict, **requirements: float) -> RunLineage:
        return RunLineage(parent_run_id=PARENT, change_source="manual", change_set=ChangeSet.model_validate(
            {"label": label, "requirements": requirements, "assumptions": {}, "knobs": knobs}))

    parent = replace(run_view, lineage=rerun("Slimmer", {"aspect_ratio": 14.0}))
    kept = rerun("x", {"aspect_ratio": 14.0}, endurance_hours=8.0)
    ref, start = run_ref(PARENT), approved_knobs(parent)
    assert lineage_text(kept, parent, ref, start) == f"Endurance (h) 2 → 8 (from {ref}, edited)"
    back = rerun("x", {"aspect_ratio": 12.0})
    assert lineage_text(back, parent, ref, start) == f"Aspect ratio 14 → 12 (from {ref}, edited)"
    assert detail_change_text(_child(parent, lineage=back), None, parent) == lineage_text(back, parent, ref, start)
    kit_only = rerun("Kit settings: bed", {"aspect_ratio": 14.0}).model_copy(
        update={"fabrication_changes": ("bed_width_m",)})
    assert lineage_text(kit_only, parent, ref, start) == f"Kit settings: bed (from {ref}, edited)"


def test_lineage_says_the_kit_changed(run_view: AgentRunView) -> None:
    both = RunLineage(parent_run_id=PARENT, change_set=ENDURANCE, change_source="manual",
                      fabrication_changes=("bed_width_m",))
    assert KIT_CHANGED == "kit settings changed"
    assert lineage_text(both, run_view, "#1") == "Endurance (h) 2 → 8; kit settings changed (from #1, edited)"


def test_a_kit_only_change_is_said_once(run_view: AgentRunView) -> None:
    kit_only = ChangeSet.model_validate({"label": "Kit settings: Bed width (mm) 600 → 500", "requirements": {},
                                         "assumptions": {}, "knobs": {}})
    lineage = RunLineage(parent_run_id=PARENT, change_set=kit_only, change_source="manual",
                         fabrication_changes=("bed_width_m",))
    assert lineage_text(lineage, run_view, "#1") == "Kit settings: Bed width (mm) 600 → 500 (from #1, edited)"


def test_form_text_words_each_case(run_view: AgentRunView) -> None:
    child = _child(run_view)
    assert form_text(child, None, "#1") == FROM_EXAMPLE
    assert form_text(child, run_view, "#1") == f"form: {form_diff(run_view, child)} (from #1)"
    assert form_diff(run_view, child) == "Endurance (h) 2 → 8"
    bare = AgentRunView("converged", run_id=CHILD, out_dir=run_view.out_dir)  # no requirements recorded
    assert form_text(bare, run_view, "#1") == f"form: {INPUTS_NOT_RECORDED} (from #1)"


def test_parent_run_id_of_prefers_the_lineage(run_view: AgentRunView) -> None:
    lineage = RunLineage(parent_run_id=PARENT, change_set=ENDURANCE, change_source="manual")
    origin = OriginRecord(kind="form", parent_run_id="20260101T000000Z-z")
    assert parent_run_id_of(_child(run_view, lineage=lineage), origin) == PARENT
    assert parent_run_id_of(_child(run_view), origin) == "20260101T000000Z-z"
    assert parent_run_id_of(_child(run_view), None) is None


def test_detail_change_text_words_the_change_against_the_parent(run_view: AgentRunView) -> None:
    lineage = RunLineage(parent_run_id=PARENT, change_set=ENDURANCE, change_source="manual")
    child = _child(run_view, lineage=lineage)
    assert detail_change_text(child, None, run_view) == \
        f"{change_text(ENDURANCE, run_view, plain=True)} (from run {PARENT}, edited)"
    assert detail_change_text(child, None, None) == lineage_label_text(ENDURANCE.label, PARENT, "manual")


def test_detail_change_text_for_a_form_run(run_view: AgentRunView) -> None:
    child = _child(run_view)
    origin = OriginRecord(kind="form", parent_run_id=PARENT)
    assert detail_change_text(child, origin, run_view) == f"form: Endurance (h) 2 → 8 (from run {PARENT})"
    assert detail_change_text(child, origin, None) == f"form (from run {PARENT})"
    assert detail_change_text(child, OriginRecord(kind="description"), None) == "from description"
    assert detail_change_text(child, None, None) is None
