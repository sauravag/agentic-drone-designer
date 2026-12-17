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


# ------------------------------------------------------------------------- fix round 1 (I1, M1-M5) ---
from dataclasses import replace  # noqa: E402

from src.tools.aero_cad import payload_fit  # noqa: E402
from src.tools.as_built import closure  # noqa: E402
from src.tools.sizing.errors import SizingDivergenceError  # noqa: E402


@pytest.fixture(scope="module")
def g1_closed(db: Path):
    return size_as_built(G1_ELECTRIC_FW, None, A, S, db)


def _fake_pods(monkeypatch: pytest.MonkeyPatch, pods: list):
    """`payload_pod_needed_m` returns `pods` call by call (the last one repeats), as the closure sees it."""
    calls = iter(pods)
    last = {}

    def fake(sizing, bom):
        last["v"] = next(calls, last.get("v"))
        return last["v"]

    monkeypatch.setattr(closure, "payload_pod_needed_m", fake)


@pytest.mark.parametrize("scale", [1.3, 0.5], ids=["parts catch up with the payload", "payload pod below the parts"])
def test_parts_pod_reaching_the_payload_pod_settles_on_the_larger(g1_closed, db: Path, monkeypatch, scale) -> None:
    """I1: the re-size lifts the parts pod to meet or pass the payload's need: settle on the larger of the two pods
    with a plain note, never fail the run."""
    base = payload_fit.parts_pod_m(g1_closed.sizing, g1_closed.bom)
    payload_pod = (base[0] * scale, base[1])
    _fake_pods(monkeypatch, [payload_pod, None])
    closed = closure._fly_payload_pod(closure._Inputs(G1_ELECTRIC_FW, {}, A, S, db), g1_closed, "no kit")
    flown = (closed.sizing.built_pod_diameter_m, closed.sizing.built_pod_length_m)
    assert flown[0] >= payload_pod[0] - 1e-9 and flown[1] >= payload_pod[1] - 1e-9  # never below the payload's pod
    if scale < 1.0:  # the parts' pod is the larger: that is the pod flown
        assert flown[0] > payload_pod[0]
    else:  # the payload's pod is the larger: it stays
        assert flown[0] == pytest.approx(payload_pod[0], rel=1e-9)
    assert closed.sizing.structure_source == "model estimate" and closed.built is None
    assert any(n.startswith("payload pod: the parts' pod") for n in closed.notes)


def test_pass_cap_raises_a_named_divergence(g1_closed, db: Path, monkeypatch) -> None:
    base = payload_fit.parts_pod_m(g1_closed.sizing, g1_closed.bom)
    _fake_pods(monkeypatch, [(base[0] * (1.3 + 0.1 * n), base[1]) for n in range(10)])
    monkeypatch.setattr(closure, "MAX_BUILT_PASSES", 3)
    with pytest.raises(SizingDivergenceError, match="payload pod closure did not settle in 3 passes"):
        closure._fly_payload_pod(closure._Inputs(G1_ELECTRIC_FW, {}, A, S, db), g1_closed, "no kit")


def test_payload_pod_passes_stay_inside_the_closure_budget(g1_closed, db: Path, monkeypatch) -> None:
    """M1: the closure's own passes plus the pod passes never exceed the stated budget (MAX_BUILT_PASSES)."""
    base = payload_fit.parts_pod_m(g1_closed.sizing, g1_closed.bom)
    _fake_pods(monkeypatch, [(base[0] * 1.3, base[1])] * 20)
    cap = g1_closed.passes + 2
    monkeypatch.setattr(closure, "MAX_BUILT_PASSES", cap)
    try:
        closed = closure._fly_payload_pod(closure._Inputs(G1_ELECTRIC_FW, {}, A, S, db), g1_closed, "no kit")
        assert closed.passes <= cap
    except SizingDivergenceError:
        pass  # a pod that never repeats exhausts the budget rather than exceeding it


@pytest.mark.parametrize("kit_model_pod_m, expected_calls", [(0.2, 0), (None, 1)],
                         ids=["EPP first pass sized on the kit-structure model: skipped", "plain: closed"])
def test_epp_kit_model_designs_skip_the_payload_pod_closure(g1_closed, db: Path, monkeypatch, kit_model_pod_m,
                                                            expected_calls) -> None:
    """M2: a no-kit design whose first pass was re-sized on the kit-structure model (EPP) is left alone: its sizing
    carries the kit model's structure, which the pod-only built mass would replace."""
    state = ClosureStateFor(g1_closed, kit_model_pod_m)
    monkeypatch.setattr(closure, "_pass", lambda *a, **k: state)
    seen: list = []
    monkeypatch.setattr(closure, "_fly_payload_pod", lambda inputs, closed, refusal: seen.append(1) or closed)
    closure._close(closure._Inputs(G1_ELECTRIC_FW, {}, A, S, db))
    assert len(seen) == expected_calls


def ClosureStateFor(closed, kit_model_pod_m):
    return closure.ClosureState(closed.sizing, closed.bom, None, None, None, "no kit", None, kit_model_pod_m)


def test_no_kit_texts(g3_closed, tmp_path: Path) -> None:
    """M3: the no-kit wording: 'needs' (not 'is built at'), the no-kit basis, and the report's flown-pod line."""
    growth = payload_pod_growth(g3_closed.sizing, g3_closed.bom, G3_HYBRID_VTOL)
    text = payload_fit.pod_growth_text(growth, True, kit_built=False)
    assert payload_fit.NO_KIT_FLOWN_BASIS in text and " needs " in text and "is built at" not in text
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G3_HYBRID_VTOL, sizing=g3_closed.sizing,
                                 bom=g3_closed.bom, aero=None, cad=None, fcs=None, converged=True, iterations=1)
    assert any("built pod: none (no kit); flown pod (D × L): " in line for line in report.as_built_section(inputs))


def test_api_returns_the_no_growth_row_verbatim(db: Path) -> None:
    from src.api import run_detail
    from src.ui.agent_service import AgentRunView

    sizing = size_aircraft(G2_ELECTRIC_VTOL)
    bom = select_bom(db, component_needs(sizing, G2_ELECTRIC_VTOL))
    view = AgentRunView("converged", run_id="r", requirements=G2_ELECTRIC_VTOL, sizing=sizing, bom=bom)
    asked_got = run_detail._summary(view)["asked_got"]
    row = next(r for r in asked_got["rows"] if r[0] == "Payload")
    assert "inside the pod, belly window; fits the sized pod (no growth)" in row[asked_got["columns"].index("Got")]
