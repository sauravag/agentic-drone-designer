"""EPP bare-foam drag in the real OpenVSP ParasiteDrag build-up (Docker only: skipped where openvsp is absent).

Pins the result keys the factor relies on (`Comp_ID`, `Comp_CD`, `Total_CD_Total`), verified on the G1 model."""

from pathlib import Path

import pytest

from src.schemas.requirements import EPP_WING
from src.tools.aero_cad.layout import layout_from_sizing
from src.tools.sizing.mission_solver import size_aircraft
from tests.reference_designs import G1_ELECTRIC_FW

pytest.importorskip("openvsp")
from src.tools.aero_cad import openvsp_builder as ob  # noqa: E402  (imports openvsp: only after the skip check)


@pytest.fixture(scope="module")
def parasite(tmp_path_factory: pytest.TempPathFactory):
    sizing = size_aircraft(G1_ELECTRIC_FW)
    layout = layout_from_sizing(sizing)
    work: Path = tmp_path_factory.mktemp("vsp")
    model = ob.build_model(layout, work, 0.3)
    ob.vsp.SetVSP3FileName(str(work / "model.vsp3"))
    cond = ob.flight_condition(layout, sizing, G1_ELECTRIC_FW.service_ceiling_m)
    return model, cond


def _latest_rows(model) -> dict[str, float]:
    """Comp_CD by Comp_ID of the latest ParasiteDrag result, with the keys asserted present."""
    vsp = ob.vsp
    rid = vsp.FindLatestResultsID("Parasite_Drag")
    assert {"Comp_ID", "Comp_CD", "Total_CD_Total"} <= set(vsp.GetAllDataNames(rid))
    rows = dict(zip(vsp.GetStringResults(rid, "Comp_ID"), vsp.GetDoubleResults(rid, "Comp_CD")))
    total = vsp.GetDoubleResults(rid, "Total_CD_Total")[0]
    assert sum(rows.values()) == pytest.approx(total, rel=ob.COMPONENT_SUM_TOLERANCE)
    return rows


def test_parasite_rows_are_keyed_by_the_model_geom_ids(parasite) -> None:
    model, cond = parasite
    ob.parasite_cd0(model, cond)
    rows = _latest_rows(model)
    assert {model.wing, *model.tail_ids} <= set(rows)
    assert len(rows) > len(model.tail_ids) + 1  # the pod and boom rows are there too


def test_epp_factor_adds_15_percent_of_the_wing_and_tail_rows_only(parasite) -> None:
    model, cond = parasite
    base = ob.parasite_cd0(model, cond)
    surfaces = sum(_latest_rows(model)[g] for g in (model.wing, *model.tail_ids))
    foam = ob.parasite_cd0(model, cond, EPP_WING)
    assert foam - base == pytest.approx(0.15 * surfaces, rel=1e-6)
