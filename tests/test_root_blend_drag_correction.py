"""Task 6g (carried from 6f's review): the critic's measured VSPAERO drag correction does not double-count the blended
root. Sizing books the blend in its CD0 (`wing_profile_drag_delta`, Task 6e) and the OpenVSP model carries the
thickened root sections (Task 6f), so VSPAERO's CD0 has it too. The correction is ΔCD0 = CD0_vsp − CD0_sizing
(`drag_correction.measure_drag_correction`): a difference of two totals that both carry the blend, so it books only the
two models' disagreement, never the blend a second time."""

from typing import Final

import pytest

from src.agent.critic import GateResult
from src.agent.drag_correction import measure_drag_correction
from src.schemas.knobs import ROOT_THICKNESS_CAP, ROOT_THICKNESS_SCALE_KEY, cd0_buildup
from src.tools.sizing.mission_solver import size_aircraft
from tests.reference_designs import G1_ELECTRIC_FW
from tests.test_flight_control import load_design

PARASITE_GATE: Final[GateResult] = GateResult("lift_to_drag", False, "", "low", "parasite")
GEOMETRY_GAP: Final[float] = 0.004  # a stand-in disagreement VSPAERO has with sizing whatever the root scale


@pytest.fixture(scope="module")
def sized() -> tuple:
    return size_aircraft(G1_ELECTRIC_FW, {}), size_aircraft(G1_ELECTRIC_FW,
                                                            {ROOT_THICKNESS_SCALE_KEY: ROOT_THICKNESS_CAP})


def test_the_correction_books_the_gap_between_totals_that_both_carry_the_blend(sized: tuple) -> None:
    base, blended = sized
    assert blended.cd0 > base.cd0  # sizing books the blended root (Task 6e)
    assert cd0_buildup(blended, {}) == blended.cd0  # with no correction booked, the build-up is sizing's whole CD0
    aero = load_design("g1")[3]
    for sizing in (base, blended):  # VSPAERO carries the blend too: its CD0 is sizing's plus the same geometry gap
        corrected = measure_drag_correction(PARASITE_GATE, sizing, aero.model_copy(
            update={"cd0": sizing.cd0 + GEOMETRY_GAP}), {})
        assert corrected is not None and not corrected.refused
        assert corrected.new_area_m2 / sizing.wing_area_m2 == pytest.approx(GEOMETRY_GAP)
    # the double count it avoids: a VSPAERO CD0 with the blend against a sizing CD0 without it would book the blend
    blend_cd0 = blended.cd0 - base.cd0
    doubled = measure_drag_correction(PARASITE_GATE, base, aero.model_copy(
        update={"cd0": base.cd0 + GEOMETRY_GAP + blend_cd0}), {})
    assert doubled is not None
    assert doubled.new_area_m2 / base.wing_area_m2 == pytest.approx(GEOMETRY_GAP + blend_cd0)


def test_vspaero_sees_the_blended_root_so_the_correction_moves_only_by_the_models_disagreement(
        sized: tuple, tmp_path, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("openvsp")  # Docker
    monkeypatch.chdir(tmp_path)  # ParasiteDrag writes its Unnamed_* result files to the working directory
    from src.tools.aero_cad.layout import layout_from_sizing
    from src.tools.aero_cad.openvsp_builder import build_model, flight_condition, parasite_cd0

    base, blended = sized
    capped = base.model_copy(update={"root_thickness_scale": ROOT_THICKNESS_CAP})  # the same planform, thicker root
    altitude = G1_ELECTRIC_FW.service_ceiling_m

    def vsp_cd0(sizing, folder: str) -> float:
        layout = layout_from_sizing(sizing)
        return parasite_cd0(build_model(layout, tmp_path / folder), flight_condition(layout, sizing, altitude))

    vsp_base, vsp_capped = vsp_cd0(base, "base"), vsp_cd0(capped, "capped")
    vsp_blend, sizing_blend = vsp_capped - vsp_base, blended.cd0 - base.cd0
    with capsys.disabled():
        print(f"\ng1 root x1.00 -> x{ROOT_THICKNESS_CAP}: VSPAERO ParasiteDrag CD0 {vsp_base:.6f} -> {vsp_capped:.6f} "
              f"(blend {vsp_blend:+.6f}); sizing CD0 {base.cd0:.6f} -> {blended.cd0:.6f} (blend {sizing_blend:+.6f})")
    assert vsp_blend > 0.0  # the OpenVSP model carries the thickened root sections
    aero = load_design("g1")[3]
    gaps = []
    for sizing, cd0 in ((base, vsp_base), (blended, vsp_capped)):
        corrected = measure_drag_correction(PARASITE_GATE, sizing, aero.model_copy(update={"cd0": cd0}), {})
        gaps.append(None if corrected is None else corrected.new_area_m2 / sizing.wing_area_m2)
    if None not in gaps:  # both above sizing: the correction's move across the cap is the models' disagreement only
        assert gaps[1] - gaps[0] == pytest.approx(vsp_blend - sizing_blend, abs=1e-9)
