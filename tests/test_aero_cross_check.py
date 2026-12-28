"""Task 13r: AeroSandbox's two cross-check notes beside sizing's figures, both sides of each threshold. They inform;
sizing's own drag and CL_max are not changed."""

import pytest

from src.tools.sizing.aero_cross_check import (CL_MAX_ABOVE_NOTE_REL, DRAG_NOTE_REL, cl_max_note, drag_note)

CD_SIZING = 0.0500
CL_MAX_SIZING = 1.20


@pytest.mark.parametrize("ratio", [1.0 - 0.9 * DRAG_NOTE_REL, 1.0 + 0.9 * DRAG_NOTE_REL])
def test_drag_within_the_band_raises_no_note(ratio: float) -> None:
    assert drag_note("cruise", CD_SIZING, ratio * CD_SIZING) is None


@pytest.mark.parametrize("ratio", [1.0 - 1.1 * DRAG_NOTE_REL, 1.0 + 1.1 * DRAG_NOTE_REL])
def test_drag_outside_the_band_raises_a_note_with_both_figures(ratio: float) -> None:
    note = drag_note("loiter", CD_SIZING, ratio * CD_SIZING)
    assert note is not None and "loiter" in note
    assert f"{CD_SIZING:.4f}" in note and f"{ratio * CD_SIZING:.4f}" in note


def test_a_cl_max_below_sizing_s_raises_a_note() -> None:
    note = cl_max_note(CL_MAX_SIZING, 0.99 * CL_MAX_SIZING)
    assert note is not None and "below" in note and f"{CL_MAX_SIZING:.3f}" in note


@pytest.mark.parametrize("ratio", [1.0, 1.0 + 0.9 * CL_MAX_ABOVE_NOTE_REL])
def test_a_cl_max_at_or_a_little_above_sizing_s_raises_no_note(ratio: float) -> None:
    assert cl_max_note(CL_MAX_SIZING, ratio * CL_MAX_SIZING) is None


def test_a_cl_max_far_above_sizing_s_raises_a_note() -> None:
    note = cl_max_note(CL_MAX_SIZING, (1.0 + 1.1 * CL_MAX_ABOVE_NOTE_REL) * CL_MAX_SIZING)
    assert note is not None and "above" in note
