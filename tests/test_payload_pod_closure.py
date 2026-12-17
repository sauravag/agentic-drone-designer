"""Task 12b: a design without a kit closure flies and weighs the pod its internal payload needs (spec decision 4),
and an internal payload that fits the sized pod says so (no growth)."""

from pathlib import Path

import pytest

pytest.importorskip("build123d")

from src.agent import report  # noqa: E402
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.tools.aero_cad.payload_fit import (is_flown, no_growth_text, payload_fits_without_growth,  # noqa: E402
                                            payload_pod_growth, payload_pod_needed_m)
from src.tools.as_built.closure import BUILT_LOOP_TOL, MAX_BUILT_PASSES, size_as_built  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.fabrication.kit_pod import POD_DIAMETER_TOLERANCE_M  # noqa: E402
from src.tools.sizing.mass_model import pod_shell_kg  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from tests.reference_designs import G1_ELECTRIC_FW, G2_ELECTRIC_VTOL, G3_HYBRID_VTOL  # noqa: E402

A = DEFAULT_ASSUMPTIONS
S = DEFAULT_FABRICATION


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seed_database(tmp_path_factory.mktemp("db") / "catalog.db")


@pytest.fixture(scope="module")
def g3_closed(db: Path):
    return size_as_built(G3_HYBRID_VTOL, None, A, S, db)


def test_g3_flies_the_pod_its_payload_needs(g3_closed) -> None:
    """The closed g3 (no kit: Group 3) is sized on the pod the payload needs, not on the model's pod."""
    sizing, bom = g3_closed.sizing, g3_closed.bom
    model = size_aircraft(G3_HYBRID_VTOL)
    assert g3_closed.built is None and sizing.structure_source == "model estimate"
    assert is_flown(sizing) and sizing.kit_pod_anchor_m is None
    assert sizing.built_pod_diameter_m > model.fuselage_diameter_m
    assert sizing.built_pod_diameter_m == pytest.approx(payload_pod_needed_m(sizing, bom)[0],
                                                        abs=POD_DIAMETER_TOLERANCE_M)
    assert sizing.built_pod_length_m == pytest.approx(payload_pod_needed_m(sizing, bom)[1],
                                                      abs=POD_DIAMETER_TOLERANCE_M)


def test_g3_sizing_books_the_pod_drag_and_shell_mass(g3_closed) -> None:
    sizing = g3_closed.sizing
    model = size_aircraft(G3_HYBRID_VTOL)
    shell = pod_shell_kg(sizing.mtow_kg, sizing.built_pod_diameter_m, sizing.built_pod_length_m, kit_built=False)
    assert sizing.empty_mass_breakdown["fuselage"] == pytest.approx(shell, rel=BUILT_LOOP_TOL)  # booked at the last pass's MTOW
    assert sizing.empty_mass_breakdown["fuselage"] > model.empty_mass_breakdown["fuselage"]
    assert sizing.mtow_kg > model.mtow_kg  # more shell mass and more pod drag
    assert sizing.assumed_ld_cruise < model.assumed_ld_cruise


def test_g3_growth_is_stated_for_the_flown_pod(g3_closed) -> None:
    growth = payload_pod_growth(g3_closed.sizing, g3_closed.bom, G3_HYBRID_VTOL)
    assert growth is not None and growth.with_payload_m == (g3_closed.sizing.built_pod_diameter_m,
                                                            g3_closed.sizing.built_pod_length_m)


def test_closure_stays_inside_its_pass_budget(g3_closed) -> None:
    assert 1 < g3_closed.passes <= MAX_BUILT_PASSES


def test_a_design_with_an_external_payload_is_untouched(db: Path) -> None:
    closed = size_as_built(G1_ELECTRIC_FW, None, A, S, db)
    assert closed.sizing.structure_source == "kit"  # g1 builds a kit: the kit closure flies its pod, as before
    assert payload_pod_needed_m(closed.sizing, closed.bom) is None


def test_payload_that_fits_the_sized_pod_says_so(db: Path) -> None:
    sizing = size_aircraft(G2_ELECTRIC_VTOL)
    bom = select_bom(db, component_needs(sizing, G2_ELECTRIC_VTOL))
    assert payload_pod_growth(sizing, bom, G2_ELECTRIC_VTOL) is None
    assert payload_fits_without_growth(sizing, bom, G2_ELECTRIC_VTOL)
    assert no_growth_text(G2_ELECTRIC_VTOL).startswith("payload pod: ") and "no growth" in no_growth_text(
        G2_ELECTRIC_VTOL)


def test_external_payload_has_no_fit_statement(db: Path) -> None:
    sizing = size_aircraft(G1_ELECTRIC_FW)
    bom = select_bom(db, component_needs(sizing, G1_ELECTRIC_FW))
    assert not payload_fits_without_growth(sizing, bom, G1_ELECTRIC_FW)


def test_report_states_no_growth(db: Path, tmp_path: Path) -> None:
    sizing = size_aircraft(G2_ELECTRIC_VTOL).model_copy(update={"structure_source": "model estimate"})
    bom = select_bom(db, component_needs(sizing, G2_ELECTRIC_VTOL))
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G2_ELECTRIC_VTOL, sizing=sizing, bom=bom,
                                 aero=None, cad=None, fcs=None, converged=True, iterations=1)
    assert any("payload pod: " in line and "no growth" in line for line in report.as_built_section(inputs))


def test_results_row_states_no_growth(db: Path) -> None:
    from src.ui.agent_service import AgentRunView
    from src.ui.results_summary import asked_got_rows

    sizing = size_aircraft(G2_ELECTRIC_VTOL)
    bom = select_bom(db, component_needs(sizing, G2_ELECTRIC_VTOL))
    view = AgentRunView("converged", run_id="r", requirements=G2_ELECTRIC_VTOL, sizing=sizing, bom=bom)
    got = {r["Row"]: r for r in asked_got_rows(view)}["Payload"]["Got"]
    assert "inside the pod, belly window; fits the sized pod (no growth)" in got
