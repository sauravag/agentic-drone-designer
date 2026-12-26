"""Task 12b and final review I1: a design without a kit closure flies and weighs the pod it needs, the larger of the
pod its internal payload needs and the pod its other parts need (spec decision 4); an internal payload that grows no
pod says which pod it fits, by its true size, and what sizing flies."""

from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("build123d")

from src.agent import report  # noqa: E402
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.tools.aero_cad.payload_fit import (is_flown, needed_pod_m, no_growth_row_text, no_growth_text,  # noqa: E402
                                            parts_pod_m, payload_fits_without_growth, payload_pod_growth, sized_pod_m)
from src.tools.as_built.closure import (BUILT_LOOP_TOL, MAX_BUILT_PASSES, POD_FLIGHT_PASSES,  # noqa: E402
                                        size_as_built)
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.fabrication.kit_pod import POD_DIAMETER_TOLERANCE_M  # noqa: E402
from src.tools.sizing.mass_model import pod_shell_kg  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from src.tools.sizing.pod_record import built_pod  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.reference_designs import (DESIGN_KNOBS, G1_ELECTRIC_FW, G1_EPP_HAND, G2_ELECTRIC_VTOL,  # noqa: E402
                                     G3_HYBRID_VTOL)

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
    assert sizing.built_pod_diameter_m == pytest.approx(needed_pod_m(sizing, bom).width_m, abs=POD_DIAMETER_TOLERANCE_M)
    assert sizing.built_pod_length_m == pytest.approx(needed_pod_m(sizing, bom).length_m, abs=POD_DIAMETER_TOLERANCE_M)


def test_g3_sizing_books_the_pod_drag_and_shell_mass(g3_closed) -> None:
    sizing = g3_closed.sizing
    model = size_aircraft(G3_HYBRID_VTOL)
    shell = pod_shell_kg(sizing.mtow_kg, built_pod(sizing), kit_built=False)
    assert sizing.empty_mass_breakdown["fuselage"] == pytest.approx(shell, rel=BUILT_LOOP_TOL)  # booked at the last pass's MTOW
    assert sizing.empty_mass_breakdown["fuselage"] > model.empty_mass_breakdown["fuselage"]
    assert sizing.mtow_kg > model.mtow_kg  # more shell mass and more pod drag
    assert sizing.assumed_ld_cruise < model.assumed_ld_cruise


def test_g3_growth_is_stated_for_the_flown_pod(g3_closed) -> None:
    growth = payload_pod_growth(g3_closed.sizing, g3_closed.bom, G3_HYBRID_VTOL)
    assert growth is not None and growth.with_payload_m == built_pod(g3_closed.sizing)


def test_closure_stays_inside_its_pass_budget(g3_closed) -> None:
    assert 1 < g3_closed.passes <= MAX_BUILT_PASSES + POD_FLIGHT_PASSES
    assert f"+ {POD_FLIGHT_PASSES} pod-flight passes" in g3_closed.notes[0]  # the stated budget names them (M1)


def test_a_kit_design_is_untouched(db: Path) -> None:
    # master merge: under the V_C wing gust (gust-flutter Task 6) the Raptor g1 builds no kit at the default knobs, so
    # the kit design here was the Raptor g1_vtail, which settled on its kit there (merge-logs/probe-refs.log). Task 13g:
    # g1_vtail is retired, and no round reference settles on a plain kit; g1_epp_hand at its gust rating closes on its
    # kit, cycle-resolved
    closed = size_as_built(G1_EPP_HAND, DESIGN_KNOBS["g1_epp_hand"], A, S, db)
    # "kit (cycle-resolved; model breakdown)": g1_epp_hand closes cycle-resolved, so not the plain "kit"
    assert closed.sizing.structure_source.startswith("kit")  # a kit: the kit closure flies its pod, as before
    assert closed.sizing.kit_pod_anchor_m is not None and "pod-flight" not in closed.notes[0]


def _g2_parts_pod_text(sizing, bom) -> str:
    pod = parts_pod_m(sizing, bom)
    return f"{pod.width_m * 1e3:.0f} × {pod.length_m * 1e3:.0f} mm"


def test_an_unflown_g2_never_claims_the_sized_pod(db: Path) -> None:
    """G2 sized without the closure: its 12S20P pack needs a pod wider than the sized one, so the fit line names the
    parts' pod by its size and says sizing flies only the smaller sized pod (final review I1)."""
    sizing = size_aircraft(G2_ELECTRIC_VTOL)
    bom = select_bom(db, component_needs(sizing, G2_ELECTRIC_VTOL))
    assert parts_pod_m(sizing, bom).width_m > sizing.fuselage_diameter_m + POD_DIAMETER_TOLERANCE_M
    assert payload_pod_growth(sizing, bom, G2_ELECTRIC_VTOL) is None
    assert payload_fits_without_growth(sizing, bom, G2_ELECTRIC_VTOL)
    text = no_growth_text(sizing, bom, G2_ELECTRIC_VTOL)
    assert text.startswith(f"payload pod: the Custom payload fits inside the {_g2_parts_pod_text(sizing, bom)} pod "
                           "the other parts need; sizing flies only the sized ")
    assert "inside the sized pod" not in text
    assert no_growth_row_text(sizing, bom) == (f"fits the {_g2_parts_pod_text(sizing, bom)} pod the other parts need "
                                               "(no growth)")


def test_external_payload_has_no_fit_statement(db: Path) -> None:
    sizing = size_aircraft(G1_ELECTRIC_FW)
    bom = select_bom(db, component_needs(sizing, G1_ELECTRIC_FW))
    assert not payload_fits_without_growth(sizing, bom, G1_ELECTRIC_FW)


# ------------------------------------------------------ final review I1: the parts' pod is flown too ---
G2_HYPERSPECTRAL = G2_ELECTRIC_VTOL.model_validate({**G2_ELECTRIC_VTOL.model_dump(), "mission_name": "G2 hyperspectral",
                                                    "payload_model": "custom", "payload_sensor_type": "hyperspectral"})


@pytest.fixture(scope="module")
def g2h_closed(db: Path):
    return size_as_built(G2_HYPERSPECTRAL, None, A, S, db)


def test_g2_flies_the_pod_its_parts_need(db: Path) -> None:
    """G2 (no kit: Group 3): sizing's pod is narrower than the pod its pack needs, so the closure flies that pod."""
    closed = size_as_built(G2_ELECTRIC_VTOL, None, A, S, db)
    sizing, bom = closed.sizing, closed.bom
    assert closed.built is None and sizing.structure_source == "model estimate" and is_flown(sizing)
    assert sizing.kit_pod_anchor_m is None
    assert sizing.built_pod_diameter_m > sizing.fuselage_diameter_m + POD_DIAMETER_TOLERANCE_M
    flown, parts = (sizing.built_pod_diameter_m, sizing.built_pod_length_m), parts_pod_m(sizing, bom)
    assert flown == pytest.approx((parts.width_m, parts.length_m), abs=POD_DIAMETER_TOLERANCE_M)


def test_g2_hyperspectral_report_line_states_true_sizes(g2h_closed, tmp_path: Path) -> None:
    """The G2 hyperspectral boundary: the imager fits the pod the 12S20P pack needs, which sizing now flies."""
    sizing, bom = g2h_closed.sizing, g2h_closed.bom
    assert payload_pod_growth(sizing, bom, G2_HYPERSPECTRAL) is None
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G2_HYPERSPECTRAL, sizing=sizing, bom=bom,
                                 aero=None, cad=None, fcs=None, converged=True, iterations=1)
    lines = report.as_built_section(inputs)[1]
    expected = (f"payload pod: the Custom payload fits inside the {_g2_parts_pod_text(sizing, bom)} pod the other "
                "parts need; sizing flies that pod")
    assert expected in lines and "the sized pod" not in lines
    assert "flown pod (D × L): " in lines and "(the pod the other parts need)" in lines


def test_g2_hyperspectral_results_row_states_true_sizes(g2h_closed) -> None:
    from src.api import run_detail
    from src.ui.agent_service import AgentRunView
    from src.ui.results_summary import asked_got_rows

    sizing, bom = g2h_closed.sizing, g2h_closed.bom
    view = AgentRunView("converged", run_id="r", requirements=G2_HYPERSPECTRAL, sizing=sizing, bom=bom)
    got = {r["Row"]: r for r in asked_got_rows(view)}["Payload"]["Got"]
    expected = f"inside the pod, belly window; fits the {_g2_parts_pod_text(sizing, bom)} pod the other parts need"
    assert expected in got and "sized pod" not in got
    asked_got = run_detail._summary(view)["asked_got"]  # the API returns the row text verbatim
    row = next(r for r in asked_got["rows"] if r[0] == "Payload")
    assert row[asked_got["columns"].index("Got")] == got


def test_g3_built_pod_line_names_the_payload_pod(g3_closed, tmp_path: Path) -> None:
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G3_HYBRID_VTOL, sizing=g3_closed.sizing,
                                 bom=g3_closed.bom, aero=None, cad=None, fcs=None, converged=True, iterations=1)
    lines = report.as_built_section(inputs)[1]
    assert "built pod: none (no kit); flown pod (D × L): " in lines and "(the pod the payload needs)" in lines
    assert "where the other parts need " in lines and "sized pod" not in lines.split("payload pod:")[1]


# ------------------------------------------------- the needed-pod loop: settles, budgets (I1, M1) ---
from src.tools.aero_cad import payload_fit  # noqa: E402
from src.tools.as_built import closure  # noqa: E402
from src.tools.sizing.errors import SizingDivergenceError  # noqa: E402


@pytest.fixture(scope="module")
def g1_closed(db: Path):
    return size_as_built(G1_ELECTRIC_FW, None, A, S, db)


def test_a_kit_refused_lever_iteration_reports_no_kit_and_its_flown_pod(g1_closed, tmp_path: Path) -> None:
    """Master merge (checklist 4): under the V_C wing gust (gust-flutter Task 6) the Raptor g1 at the default knobs is
    the state the critic's capacity levers start from: its kit is refused at the wing spar, and with no kit the
    closure flies the pod its other parts need (`_fly_needed_pod`). Its report says no kit, names the flown pod as the
    parts' (the Raptor is external), never a built kit pod, and the structure note keeps the kit's refusal."""
    assert g1_closed.built is None and g1_closed.sizing.kit_pod_anchor_m is None
    assert g1_closed.notes[0].startswith("structure: model estimate (no kit: no stock tube fits the wing")
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=g1_closed.sizing,
                                 bom=g1_closed.bom, aero=None, cad=None, fcs=None, converged=False, iterations=1)
    lines = report.as_built_section(inputs)[1]
    assert "built pod: none (no kit); flown pod (D × L): " in lines and "(the pod the other parts need)" in lines
    assert "(sizing closure)" not in lines and "payload pod:" not in lines  # an external payload grows no pod


def _wider(pod: PodShape, times: float) -> PodShape:
    return PodShape.round_pod(pod.width_m * times, pod.length_m)


def _fake_needs(monkeypatch: pytest.MonkeyPatch, first, pods: list) -> list:
    """The closure sees `first` as the pod to fly, then `pods` call by call (the last repeats); returns the pods flown."""
    calls = iter(pods)
    last: dict = {}
    flown: list = []

    def needed(sizing, bom):
        last["v"] = next(calls, last.get("v"))
        return last["v"]

    real_built = closure._pod_built
    monkeypatch.setattr(closure, "flown_pod_needed_m", lambda sizing, bom: first)
    monkeypatch.setattr(closure, "needed_pod_m", needed)
    monkeypatch.setattr(closure, "_pod_built", lambda sizing, pod: flown.append(pod) or real_built(sizing, pod))
    return flown


def _inputs(db: Path):
    return closure._Inputs(G1_ELECTRIC_FW, {}, A, S, db)


def test_a_larger_needed_pod_is_flown_and_checked_before_settling(g1_closed, db: Path, monkeypatch) -> None:
    """M1: a re-size that lifts the needed pod is flown on the new pod and checked again: the design settles only
    when the pod it was sized on is the pod it needs."""
    base = sized_pod_m(g1_closed.sizing)
    small, large = _wider(base, 1.2), _wider(base, 1.4)
    flown = _fake_needs(monkeypatch, small, [large, large])
    closed = closure._fly_needed_pod(_inputs(db), g1_closed, "no kit")
    assert flown[0] == small and flown[-1] == large  # the lifted pod was flown, not just noted
    assert built_pod(closed.sizing) == large
    assert closed.passes == g1_closed.passes + len(flown) and closed.built is None  # every re-size is a counted pass
    assert closed.sizing.structure_source == "model estimate"


def test_the_pod_flight_runs_when_the_closure_used_its_whole_budget(g1_closed, db: Path, monkeypatch) -> None:
    """M1: the pod flight has its own budget, so a closure that took all MAX_BUILT_PASSES still flies its pod."""
    base = sized_pod_m(g1_closed.sizing)
    pod = _wider(base, 1.2)
    _fake_needs(monkeypatch, pod, [pod])
    spent = replace(g1_closed, passes=MAX_BUILT_PASSES)
    closed = closure._fly_needed_pod(_inputs(db), spent, "no kit")
    assert MAX_BUILT_PASSES < closed.passes <= MAX_BUILT_PASSES + POD_FLIGHT_PASSES


def test_an_unsettled_pod_flight_raises_a_named_divergence(g1_closed, db: Path, monkeypatch) -> None:
    base = sized_pod_m(g1_closed.sizing)
    flown = _fake_needs(monkeypatch, _wider(base, 1.2),
                        [_wider(base, 1.3 + 0.1 * n) for n in range(POD_FLIGHT_PASSES + 2)])
    with pytest.raises(SizingDivergenceError, match=f"did not settle in {POD_FLIGHT_PASSES} pod-flight passes"):
        closure._fly_needed_pod(_inputs(db), g1_closed, "no kit")
    assert len(flown) == POD_FLIGHT_PASSES


def test_a_pack_driven_pod_cycle_settles_on_the_larger_pod(g1_closed, db: Path, monkeypatch) -> None:
    """G2 V-tail: the pack is chosen on the pod's drag, so a smaller pod can bring back a pack that needs the larger
    one. Once a smaller pod was flown and the need grew back (a cycle), the larger pod is held, so the cycle settles
    on it (with a note naming the smaller need), never a divergence (the Task 12b ruling: settle on the larger pod)."""
    base = sized_pod_m(g1_closed.sizing)
    large, small = _wider(base, 1.3), _wider(base, 1.1)
    flown = _fake_needs(monkeypatch, large, [small, large] + [small] * POD_FLIGHT_PASSES)
    closed = closure._fly_needed_pod(_inputs(db), g1_closed, "no kit")
    assert flown[:3] == [large, small, large]  # shrank, the need grew back: a cycle
    assert all(pod == large for pod in flown[2:])  # held from then on
    assert built_pod(closed.sizing) == large
    assert closed.passes <= g1_closed.passes + POD_FLIGHT_PASSES
    assert any(n.startswith("payload pod: sizing flies the larger pod") for n in closed.notes)


def test_without_a_cycle_the_pod_shrinks_to_the_settled_need(g1_closed, db: Path, monkeypatch) -> None:
    """Re-review follow-up 3: the larger pod is held only after a cycle; a need that only falls is flown as it is."""
    base = sized_pod_m(g1_closed.sizing)
    large, small = _wider(base, 1.3), _wider(base, 1.1)
    flown = _fake_needs(monkeypatch, large, [small] * (POD_FLIGHT_PASSES + 1))
    closed = closure._fly_needed_pod(_inputs(db), g1_closed, "no kit")
    assert flown[0] == large and flown[-1] == small
    assert built_pod(closed.sizing) == small
    assert not any(n.startswith("payload pod: sizing flies the larger pod") for n in closed.notes)


def test_nothing_is_flown_when_the_sized_pod_houses_everything(g1_closed, db: Path, monkeypatch) -> None:
    flown = _fake_needs(monkeypatch, None, [])
    assert closure._fly_needed_pod(_inputs(db), g1_closed, "no kit") is g1_closed and flown == []


@pytest.mark.parametrize("kit_model_pod_m, expected_calls", [(0.2, 0), (None, 1)],
                         ids=["EPP first pass sized on the kit-structure model: skipped", "plain: closed"])
def test_epp_kit_model_designs_skip_the_pod_flight(g1_closed, db: Path, monkeypatch, kit_model_pod_m,
                                                   expected_calls) -> None:
    """M2 (Task 12b): a no-kit design whose first pass was re-sized on the kit-structure model (EPP) is left alone:
    its sizing carries the kit model's structure, which the pod-only built mass would replace (follow-up M8)."""
    state = closure.ClosureState(g1_closed.sizing, g1_closed.bom, None, None, None, "no kit", None, kit_model_pod_m)
    monkeypatch.setattr(closure, "_pass", lambda *a, **k: state)
    seen: list = []
    monkeypatch.setattr(closure, "_fly_needed_pod", lambda inputs, closed, refusal: seen.append(1) or closed)
    closure._close(_inputs(db))
    assert len(seen) == expected_calls


def test_budget_note_states_the_pod_flight_passes() -> None:
    from src.tools.sizing.pack_loop import SIZING_BUDGET

    whole = (MAX_BUILT_PASSES + POD_FLIGHT_PASSES + closure.MAX_CAD_RERUNS) * SIZING_BUDGET
    assert closure.budget_note(pod_flight=True) == (
        f"closure budget ({MAX_BUILT_PASSES} closure passes + {POD_FLIGHT_PASSES} pod-flight passes + 1 CAD re-size) "
        f"x {SIZING_BUDGET} sizings each = {whole} sizings")


def _flown_larger(sizing, bom, scale: float = 1.1):
    """`sizing` flown (no kit) on a pod larger than the design needs, as the pack-driven settle can leave it."""
    needed = needed_pod_m(sizing, bom)
    return sizing.model_copy(update={"built_pod_diameter_m": needed.width_m * scale,
                                     "built_pod_length_m": needed.length_m,
                                     "kit_pod_anchor_m": None})


def test_a_larger_flown_pod_is_not_called_the_payloads_need(g3_closed) -> None:
    """G2 V-tail: a no-kit design settled on a pod larger than it needs. The growth is the payload's own need; the
    larger flown pod is named as such, never as what the payload needs."""
    sizing = _flown_larger(g3_closed.sizing, g3_closed.bom)
    growth = payload_pod_growth(sizing, g3_closed.bom, G3_HYBRID_VTOL)
    needed = needed_pod_m(sizing, g3_closed.bom)
    assert growth.with_payload_m == needed
    text = payload_fit.growth_text(growth, sizing)
    flown_mm = f"{sizing.built_pod_diameter_m * 1e3:.0f} × {sizing.built_pod_length_m * 1e3:.0f} mm"
    assert f"needs {needed.width_m * 1e3:.0f} × {needed.length_m * 1e3:.0f} mm" in text
    assert f"sizing flies and weighs the larger {flown_mm} pod" in text


def test_a_larger_flown_pod_is_named_in_the_fit_line_and_built_pod_line(g2h_closed, tmp_path: Path) -> None:
    sizing = _flown_larger(g2h_closed.sizing, g2h_closed.bom)
    text = no_growth_text(sizing, g2h_closed.bom, G2_HYPERSPECTRAL)
    flown_mm = f"{sizing.built_pod_diameter_m * 1e3:.0f} × {sizing.built_pod_length_m * 1e3:.0f} mm"
    assert text.endswith(f"; sizing flies the larger {flown_mm} pod")
    assert "larger than the pod the design needs" in payload_fit.flown_pod_name(sizing, g2h_closed.bom)


# ------------------------------------------------------------------------- texts (M2, M3) ---
def test_no_kit_texts(g3_closed) -> None:
    """Task 12b M3: the no-kit wording: 'needs' (not 'is built at') and the no-kit basis."""
    growth = payload_pod_growth(g3_closed.sizing, g3_closed.bom, G3_HYBRID_VTOL)
    text = payload_fit.growth_text(growth, g3_closed.sizing)
    assert payload_fit.NO_KIT_FLOWN_BASIS in text and " needs " in text and "is built at" not in text


def test_cap_path_growth_is_not_called_unflown(g3_closed) -> None:
    """M2: a design re-sized on the CAD ledger past the kit cap (K-71) was sized on the CAD's pod: its growth line
    names that pod, never 'not in sizing's drag or mass'."""
    capped = g3_closed.sizing.model_copy(update={"structure_source": closure.AS_BUILT_LEDGER_SOURCE,
                                                 "built_pod_diameter_m": None, "built_pod_length_m": None})
    growth = payload_pod_growth(capped, g3_closed.bom, G3_HYBRID_VTOL)
    text = payload_fit.growth_text(growth, capped)
    assert payload_fit.CAD_FLOWN_BASIS in text and payload_fit.NOT_FLOWN_BASIS not in text
    assert "not in sizing's drag or mass" not in text


def test_past_cap_growth_appears_once_in_the_report(g3_closed, tmp_path: Path) -> None:
    """M3: the past-cap sentence is a run warning and an as-built line; the report prints it once."""
    sizing, bom = g3_closed.sizing, g3_closed.bom
    base = parts_pod_m(sizing, bom)
    grown = sizing.model_copy(update={"built_pod_diameter_m": base.width_m * 1.6, "built_pod_length_m": base.length_m,
                                      "kit_pod_anchor_m": base.width_m})  # a kit's built pod past the growth cap
    from src.pipeline import payload_warnings

    warnings = payload_warnings(G3_HYBRID_VTOL, bom, sizing=grown)
    (pod_line,) = [w for w in warnings if w.startswith("payload pod: ")]
    assert "kit pod-growth cap" in pod_line
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G3_HYBRID_VTOL, sizing=grown, bom=bom,
                                 aero=None, cad=None, fcs=None, converged=True, iterations=1, warnings=warnings)
    text = report.render(inputs, report.fallback_narrative(inputs, "no LLM"))
    assert text.count(pod_line) == 1
