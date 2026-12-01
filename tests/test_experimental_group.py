"""Group 3 designs are labelled experimental (user decision 2026-12-01); Groups 1 and 2 are supported."""

from pathlib import Path

import pytest

from src.agent import report, report_pdf
from src.tools.sizing.topology import EXPERIMENTAL_GROUP_NOTE, is_experimental_group
from src.ui import presenters
from src.ui.examples import EXAMPLE_MISSIONS, G3_HYBRID_VTOL
from tests.test_flight_control import load_design

EXPERIMENTAL_TAG: str = "(experimental)"


@pytest.mark.parametrize(("group", "expected"), [(1, False), (2, False), (3, True), (4, True)])
def test_only_group_3_and_above_is_experimental(group: int, expected: bool) -> None:
    assert is_experimental_group(group) is expected


def test_an_unknown_group_is_not_experimental() -> None:
    assert is_experimental_group(None) is False


def _inputs(tmp_path: Path, group: int) -> report.ReportInputs:
    req, sizing, bom, aero, cad = load_design("g1")
    return report.ReportInputs(run_id="r1", out_dir=tmp_path, requirements=req,
                               sizing=sizing.model_copy(update={"dod_group": group}), bom=bom, aero=aero, cad=cad,
                               fcs=None, converged=True, iterations=1)


def _markdown(inputs: report.ReportInputs) -> str:
    return report.render(inputs, report.fallback_narrative(inputs, "no LLM configured"))


def test_the_report_carries_the_note_near_the_top_for_group_3(tmp_path: Path) -> None:
    text = _markdown(_inputs(tmp_path, 3))
    assert EXPERIMENTAL_GROUP_NOTE in text
    assert text.index(EXPERIMENTAL_GROUP_NOTE) < text.index("## Executive summary")


@pytest.mark.parametrize("group", [1, 2])
def test_the_report_has_no_note_for_supported_groups(tmp_path: Path, group: int) -> None:
    assert EXPERIMENTAL_GROUP_NOTE not in _markdown(_inputs(tmp_path, group))


def test_the_pdf_typesets_for_a_group_3_design(tmp_path: Path) -> None:
    inputs = _inputs(tmp_path, 3)
    md = report.write_report(inputs, report.fallback_narrative(inputs, "no LLM configured"))
    assert EXPERIMENTAL_GROUP_NOTE in md.read_text(encoding="utf-8")
    assert report_pdf.write_pdf_report(inputs, md) is not None


def test_the_results_banner_is_emitted_for_group_3_only() -> None:
    _, sizing, *_ = load_design("g1")
    assert presenters.experimental_banner(sizing.model_copy(update={"dod_group": 3})) == EXPERIMENTAL_GROUP_NOTE
    assert presenters.experimental_banner(sizing) is None


def test_the_group_3_preset_is_labelled_experimental() -> None:
    labels = [k for k, v in EXAMPLE_MISSIONS.items() if v is G3_HYBRID_VTOL]
    assert len(labels) == 1 and EXPERIMENTAL_TAG in labels[0]
    assert not any(EXPERIMENTAL_TAG in k for k, v in EXAMPLE_MISSIONS.items() if v is not G3_HYBRID_VTOL)
