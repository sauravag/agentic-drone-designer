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


# ------------------------------------------------------------------ Task 13q: the drag note compares like with like


def _drag(lift_booms: float):  # type: ignore[no-untyped-def]
    from src.tools.sizing.aero_model import ParasiteDrag
    return ParasiteDrag(lifting=0.0115, fuselage=0.0040, nose=0.0005, booms=0.0030, rotors=0.0010, camera=0.0004,
                        gear=0.0, lift_booms=lift_booms, root_delta=0.0006)


@pytest.mark.parametrize("surface_factor, lift_booms", [(1.0, 0.0), (1.15, 0.0), (1.0, 0.0022), (1.15, 0.0022)])
def test_an_aerobuildup_equal_to_sizing_s_modelled_parts_gives_sizing_s_own_drag(surface_factor: float,
                                                                                lift_booms: float) -> None:
    """Every term AeroBuildup does not model (the lift booms, the bare-foam factor, rotors, camera, gear, the misc
    factor) stays on sizing's side of both figures: an AeroBuildup that gives exactly what sizing books for the parts it
    models (bare wing and tails, the pod less its blunt nose, the centre tail boom) gives sizing's own CD."""
    from src.tools.sizing.aero_cross_check import modelled_cd0, unmodelled_cd0
    # Arrange
    drag = _drag(lift_booms)
    cd0, induced, q_s = drag.cd0, 0.0123, 1.0
    out = {"CD": modelled_cd0(drag, surface_factor) + induced, "D_induced": induced * q_s}
    # Act
    from src.tools.sizing.aero_cross_check import cd_with_sizing_terms
    cd_asb = cd_with_sizing_terms(out, cd0, drag, surface_factor, q_s)
    # Assert
    assert cd_asb == pytest.approx(cd0 + induced, rel=1e-12)
    assert unmodelled_cd0(drag, cd0, surface_factor) >= 0.0


def test_lift_booms_and_the_foam_finish_are_not_among_the_parts_compared() -> None:
    from src.tools.sizing.aero_cross_check import modelled_cd0
    plain, with_both = modelled_cd0(_drag(0.0), 1.0), modelled_cd0(_drag(0.0022), 1.15)
    assert with_both == pytest.approx((0.0115 - 0.0006) / 1.15 + 0.0040 - 0.0005 + 0.0030 - 0.0022)
    assert plain == pytest.approx(0.0115 - 0.0006 + 0.0040 - 0.0005 + 0.0030)


def test_the_note_s_basis_names_the_terms_compared() -> None:
    note = drag_note("cruise", CD_SIZING, 1.2 * CD_SIZING)
    assert note is not None
    for term in ("lift booms", "bare-foam", "blended root", "misc"):
        assert term in note


def test_the_cl_max_sweep_runs_untripped_as_sizing_s_stall_polar_does(monkeypatch: pytest.MonkeyPatch) -> None:
    """Review of Task 13r, M2: sizing's CL_max comes from the free-transition stall polar, so AeroBuildup's wing-alone
    sweep runs untripped too, even on a hand-launched design whose drag points are tripped."""
    from src.tools.sizing import aero_cross_check as check
    # Arrange
    trips: list = []

    def run(_plane, _speed, _altitude, alpha_deg, laminar):  # type: ignore[no-untyped-def]
        trips.append(laminar)
        return {"CL": 1.0 - (alpha_deg - 12.0) ** 2 / 100.0}
    monkeypatch.setattr(check, "_run", run)

    class _Inputs:
        laminar_fraction, v_stall_ms = 0.3, 9.0
    class _Plane:
        wings, fuselages = ["wing", "tail"], ["pod"]

        def deepcopy(self):  # type: ignore[no-untyped-def]
            return _Plane()
    plane = _Plane()
    # Act
    check._wing_cl_max(plane, _Inputs())
    # Assert
    assert trips and all(t is None for t in trips)
