"""Kit-fix Task 15: the CAD re-run trigger at the balanced wing station (`closure.needs_rerun` / `size_from_cad`,
`pipeline.closed_aero_cad`, the CAD ledger and the pod anchor handed to the balance search)."""

import inspect
import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping, Optional

import pytest

pytest.importorskip("build123d")

from src import pipeline  # noqa: E402
from src.agent import evaluator, explorer, nodes  # noqa: E402
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.schemas.knobs import ROOT_THICKNESS_SCALE_KEY  # noqa: E402
from src.schemas.state import CADArtifacts, SizingOutput  # noqa: E402
from src.tools.aero_cad import build, cad_packer  # noqa: E402
from src.tools.as_built import closure  # noqa: E402
from src.tools.as_built.closure import (CAD_CAP_FLAG, CAD_FAILED_FLAG, CAD_KEPT_FLAG, CAD_POD_RERUN_TOL_M, CAD_RERUN_TOL,  # noqa: E402
                                        CYCLE_SKIP_FLAG, MAX_CAD_RERUNS, AS_BUILT_LEDGER_SOURCE, ClosedDesign,
                                        needs_rerun, size_as_built, size_from_cad)
from src.tools.cost.wiring_runs import estimate_wire_runs  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.electrical.placement import WIRING_ITEM  # noqa: E402
from src.tools.electrical.wiring import WIRING_ITEM_PREFIX  # noqa: E402
from src.tools.fabrication.kit_mass import GEAR_NAME  # noqa: E402
from src.tools.fabrication.kit_pod import KitPod  # noqa: E402
from src.tools.sizing.built_mass import BuiltMass  # noqa: E402
from src.tools.sizing.errors import SizingDivergenceError  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from src.tools.sizing.topology import GROUP2_UPPER_KG  # noqa: E402
from src.tools.sizing.pod_record import cad_pod  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.cad_helpers import _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.reference_designs import G1_ELECTRIC_FW, G1_VTAIL_PUSHER_FW  # noqa: E402

A = DEFAULT_ASSUMPTIONS
S = DEFAULT_FABRICATION
MTOW_KG = 5.0
HOST = BuiltMass({"wing": 0.52, "tail": 0.11, "fuselage": 0.31, "glue_hardware": 0.04, "landing_gear": 0.09,
                  "wiring": 0.21}, PodShape.round_pod(0.16, 0.89), 0.137)
HOST_POD = (HOST.pod.width_m, HOST.pod.length_m)
# Gust-flutter Task 17 re-base (notes, Re-baseline record): under the V_C wing gust (Task 6) g1 builds no kit at the
# default knobs (the closure keeps the model estimate) and g1_vtail resolves a kit/no-kit cycle (K-60 skips its CAD
# re-run). Both close plainly on their kit at root x1.06, g1's lever end (task6-logs/lever-walk-g1.log), so the
# closure, CAD and re-run paths stay under test there.
ROOT_AT_THE_LEVERS_END: dict[str, float] = {ROOT_THICKNESS_SCALE_KEY: 1.06}
WIRING_STEP_KG = 0.1  # a routed wiring heavier than the estimate, for the re-sizing tests
# A routed wiring step small enough that g1_vtail at root x1.06 keeps its 4S set when re-sized on it: from +0.05 kg it
# switches to the 2S set (diag-logs/set-hold-probe.log), whose own wiring is booked instead (diagnosis 2026-12-21).
# The routed-wiring (K7) rows need the set held; at WIRING_STEP_KG the set changed and they read the bug.
HELD_SET_WIRING_STEP_KG = 0.02
RESIZED_STEP_KG = 0.2  # the stub re-sizing's MTOW step


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seed_database(tmp_path_factory.mktemp("db") / "catalog.db")


@pytest.fixture(scope="module")
def closed_g1(db: Path) -> ClosedDesign:
    return size_as_built(G1_ELECTRIC_FW, ROOT_AT_THE_LEVERS_END, A, S, db)


@pytest.fixture(scope="module")
def vtail_closed(db: Path) -> ClosedDesign:
    return size_as_built(G1_VTAIL_PUSHER_FW, ROOT_AT_THE_LEVERS_END, A, S, db)


# ------------------------------------------------------------------------------------- the trigger ---
def test_no_rerun_within_tolerance() -> None:
    assert not needs_rerun(HOST, {k: v * (1 + CAD_RERUN_TOL / 2) for k, v in HOST.items.items()}, HOST_POD, MTOW_KG)


def test_rerun_when_routed_wiring_moves_beyond_tolerance() -> None:
    moved = {**HOST.items, "wiring": HOST.items["wiring"] + 2 * CAD_RERUN_TOL * MTOW_KG}
    assert needs_rerun(HOST, moved, HOST_POD, MTOW_KG)


def test_rerun_when_a_kit_item_moves_beyond_tolerance() -> None:
    moved = {**HOST.items, "fuselage": HOST.items["fuselage"] - 2 * CAD_RERUN_TOL * MTOW_KG}
    assert needs_rerun(HOST, moved, HOST_POD, MTOW_KG)


def test_items_that_shuffle_with_the_total_held_do_not_rerun() -> None:
    """K-61: the total as-built mass is compared, not each key (routed wiring vs the estimate always differs)."""
    shift = 2 * CAD_RERUN_TOL * MTOW_KG
    shuffled = {**HOST.items, "wiring": HOST.items["wiring"] + shift, "fuselage": HOST.items["fuselage"] - shift}
    assert not needs_rerun(HOST, shuffled, HOST_POD, MTOW_KG)


def test_a_key_only_one_side_books_counts_as_zero_on_the_other() -> None:
    added = {**HOST.items, "foam_blocks": 2 * CAD_RERUN_TOL * MTOW_KG}
    dropped = {k: v for k, v in HOST.items.items() if k != "glue_hardware"}
    assert needs_rerun(HOST, added, HOST_POD, MTOW_KG) and needs_rerun(HOST, dropped, HOST_POD, MTOW_KG)


@pytest.mark.parametrize("pod", [(HOST_POD[0] + 2 * CAD_POD_RERUN_TOL_M, HOST_POD[1]),
                                 (HOST_POD[0], HOST_POD[1] - 2 * CAD_POD_RERUN_TOL_M)])
def test_rerun_when_the_pod_moves_beyond_tolerance(pod: tuple[float, float]) -> None:
    assert needs_rerun(HOST, dict(HOST.items), pod, MTOW_KG)


def test_a_pod_within_tolerance_does_not_rerun() -> None:
    pod = (HOST_POD[0] + CAD_POD_RERUN_TOL_M / 2, HOST_POD[1] - CAD_POD_RERUN_TOL_M / 2)
    assert not needs_rerun(HOST, dict(HOST.items), pod, MTOW_KG)


def test_the_landing_gear_never_triggers_a_rerun() -> None:
    """K7: the gear is sizing's own model at its own MTOW, in the host and in the CAD-seeded sizing alike."""
    moved = {**HOST.items, GEAR_NAME: HOST.items[GEAR_NAME] * 3}
    assert not needs_rerun(HOST, moved, HOST_POD, MTOW_KG)


def test_the_tolerances_carry_their_basis() -> None:
    assert CAD_RERUN_TOL == 0.005  # K-61: 0.5 % of MTOW on the total, a controller's call
    assert CAD_POD_RERUN_TOL_M == closure.POD_DIAMETER_TOLERANCE_M
    assert MAX_CAD_RERUNS == 1


# --------------------------------------------------------------------------------- CAD inputs/outputs ---
def _search(closed: ClosedDesign) -> build._Search:
    return build._Search(closed.sizing, closed.bom, lambda layout: None)  # type: ignore[arg-type, return-value]


def test_cad_uses_the_closure_pod_anchor(closed_g1: ClosedDesign, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[Optional[float]] = []

    def spy(sizing: Any, bom: Any, settings: Any = S, anchor_m: Optional[float] = None) -> KitPod:
        captured.append(anchor_m)
        return KitPod(closed_g1.built.pod)  # type: ignore[union-attr]

    monkeypatch.setattr(build, "kit_pod", spy)
    _search(closed_g1)
    assert captured == [closed_g1.sizing.kit_pod_anchor_m] and captured[0] is not None


def test_the_cad_pod_matches_the_closure_pod(closed_g1: ClosedDesign) -> None:
    assert closed_g1.built is not None
    assert _search(closed_g1).min_pod.width_m == pytest.approx(closed_g1.built.pod.width_m, abs=CAD_POD_RERUN_TOL_M)


@pytest.fixture(scope="module")
def packed_g1(closed_g1: ClosedDesign, tmp_path_factory: pytest.TempPathFactory) -> cad_packer.PackingResult:
    sizing, bom = closed_g1.sizing, closed_g1.bom
    search = _search(closed_g1)
    layout = build.layout_from_sizing(sizing, build.DEFAULT_WING_STATION, search.min_pod,
                                      propeller_diameter_m=bom.cruise_propeller.diameter_m)
    oml = _synthetic_oml(layout, tmp_path_factory.mktemp("oml") / "oml.step")
    return cad_packer.pack_layout(sizing, bom, _synthetic_aero(layout), layout, oml)


def test_the_cad_ledger_books_the_final_mass_items(packed_g1: cad_packer.PackingResult) -> None:
    ledger = packed_g1.as_built_ledger
    assert packed_g1.kit is not None and ledger is not None
    gear = math.fsum(i.mass_kg for i in packed_g1.mass_items if i.name == GEAR_NAME)
    wiring = math.fsum(i.mass_kg for i in packed_g1.mass_items
                       if i.name == WIRING_ITEM or i.name.startswith(WIRING_ITEM_PREFIX))
    kit = math.fsum(i.mass_kg for i in packed_g1.kit_items)
    assert math.fsum(ledger.values()) == pytest.approx(kit + gear + wiring, rel=1e-12)
    assert ledger[GEAR_NAME] == pytest.approx(gear) and ledger["wiring"] == pytest.approx(wiring)
    assert packed_g1.wiring and wiring == pytest.approx(math.fsum(r.mass_kg for r in packed_g1.wiring))


def test_the_cad_artifacts_carry_the_ledger_and_pod(packed_g1: cad_packer.PackingResult, tmp_path: Path) -> None:
    art = cad_packer.export_artifacts(packed_g1, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert art.as_built_ledger == pytest.approx(dict(packed_g1.as_built_ledger))  # type: ignore[arg-type]
    pod = packed_g1.pod
    assert art.built_pod_m == (pod.equivalent_diameter_m, pod.length_m)
    assert art.built_pod_m == (art.fuselage_diameter_m, art.fuselage_length_m)
    assert art.cad_reruns == 0
    assert "pod" not in art.model_dump(mode="json")  # a round pod's record keeps its old form


def test_the_cad_artifacts_carry_a_flat_pods_shape(packed_g1: cad_packer.PackingResult, tmp_path: Path) -> None:
    """The old fields hold one diameter, which would read back as a round pod."""
    flat = PodShape.flat(0.150, 0.110, packed_g1.pod.length_m)
    result = replace(packed_g1, pod=flat)
    art = cad_packer.export_artifacts(result, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert cad_pod(art) == flat
    assert art.fuselage_diameter_m == flat.equivalent_diameter_m


def test_a_shell_model_packing_has_no_ledger(closed_g1: ClosedDesign, tmp_path: Path,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(*_args: object, **_kwargs: object) -> None:
        raise cad_packer.KitUnavailable("forced by the test")

    monkeypatch.setattr(cad_packer, "build_kit", unavailable)
    sizing, bom, built = closed_g1.sizing, closed_g1.bom, closed_g1.built
    assert built is not None
    layout = build.layout_from_sizing(sizing, build.DEFAULT_WING_STATION,
                                      built.pod,
                                      propeller_diameter_m=bom.cruise_propeller.diameter_m)
    packed = cad_packer.pack_layout(sizing, bom, _synthetic_aero(layout), layout,
                                    _synthetic_oml(layout, tmp_path / "oml.step"))
    assert packed.kit is None and packed.as_built_ledger is None


# ------------------------------------------------------------------------------------- re-sizing ---
def _moved_ledger(closed: ClosedDesign, step_kg: float = WIRING_STEP_KG) -> dict[str, float]:
    assert closed.built is not None
    return {**closed.built.items, "wiring": closed.built.items["wiring"] + step_kg}


def test_size_from_cad_sizes_on_the_cad_ledger_with_routed_wiring(vtail_closed: ClosedDesign, db: Path) -> None:
    host = vtail_closed.built
    assert host is not None
    ledger = _moved_ledger(vtail_closed, HELD_SET_WIRING_STEP_KG)
    pod = (host.pod.width_m + 0.004, host.pod.length_m + 0.01)
    rerun = size_from_cad(G1_VTAIL_PUSHER_FW, ROOT_AT_THE_LEVERS_END, A, S, db, ledger, pod)
    assert rerun.built is not None and rerun.sizing.propulsion_match is not None
    assert vtail_closed.sizing.propulsion_match is not None  # the set the wiring was routed for holds
    assert rerun.sizing.propulsion_match.set_key == vtail_closed.sizing.propulsion_match.set_key
    assert rerun.sizing.estimated_wiring_kg == pytest.approx(ledger["wiring"])  # K7: the routed wiring is booked
    assert rerun.built.items["wiring"] == pytest.approx(ledger["wiring"])
    assert rerun.built.items[GEAR_NAME] == rerun.sizing.empty_mass_breakdown[GEAR_NAME]  # sizing's own gear (K7)
    for key in ("wing", "tail", "fuselage", "glue_hardware"):
        assert rerun.sizing.empty_mass_breakdown[key] == pytest.approx(ledger[key])
    assert (rerun.sizing.built_pod_diameter_m, rerun.sizing.built_pod_length_m) == pod
    assert rerun.sizing.kit_pod_anchor_m == vtail_closed.sizing.kit_pod_anchor_m  # frozen from pass 1
    assert rerun.sizing.mtow_kg > vtail_closed.sizing.mtow_kg  # heavier wiring, heavier aircraft
    assert rerun.sizing.structure_source == vtail_closed.sizing.structure_source
    assert rerun.passes == vtail_closed.passes + 1 and rerun.sizing.built_mass_passes == rerun.passes
    assert "CAD re-run" in rerun.notes[-1] and rerun.pod_cap_m == vtail_closed.pod_cap_m
    assert rerun.built.wiring_set == rerun.sizing.propulsion_match.set_key  # review minor 4: the set is carried


# Gust-flutter diagnosis (2026-12-21, `.superpowers/.../diag-logs/g1_vtail-resize-probe.log`): the merged-tree
# acceptance run's g1_vtail re-sized on its first CAD's ledger and switched sets (4S -> 2S), yet kept the 4S routed
# wiring (0.2366 kg) where its own 2S set needs 0.318 kg (an 8 AWG motor feed at 41 A). The ledger below is that run's
# (merge-logs/runs/g1_vtail, cad.json `as_built_ledger` at wing station 0.400) with the first CAD's routed wiring, the
# item the re-size booked; the pod is the one its re-run note names (165.1 x 856.1 mm).
G1_VTAIL_FIRST_CAD_LEDGER: dict[str, float] = {
    "wing": 0.23580145866703306, "tail": 0.048655281358208236, "fuselage": 0.4863398924704859,
    "tail_boom": 0.12231712575781804, "landing_gear": 0.2901332665468668, "glue_hardware": 0.07210299724466329,
    "wiring": 0.23661866108785032}
G1_VTAIL_FIRST_CAD_POD: tuple[float, float] = (0.16512392025611705, 0.8561062495543311)
NO_SUCH_SET = (2, "a motor no catalogue lists", "a propeller no catalogue lists", None, None)


def _own_wiring_kg(sizing: SizingOutput, db: Path) -> float:
    """Sizing's wiring estimate for the set `sizing` matched, rebuilt from the record (the cost estimate's rebuild)."""
    bom = select_bom(db, component_needs(sizing, G1_VTAIL_PUSHER_FW), A)
    return math.fsum(run.mass_kg for run in estimate_wire_runs(sizing, G1_VTAIL_PUSHER_FW, bom.battery))


def test_a_resize_that_changes_the_set_books_that_sets_own_wiring(db: Path) -> None:
    host = size_as_built(G1_VTAIL_PUSHER_FW, {}, A, S, db)
    assert host.sizing.propulsion_match is not None
    rerun = size_from_cad(G1_VTAIL_PUSHER_FW, {}, A, S, db, G1_VTAIL_FIRST_CAD_LEDGER, G1_VTAIL_FIRST_CAD_POD)
    match = rerun.sizing.propulsion_match
    assert match is not None
    if match.set_key == host.sizing.propulsion_match.set_key:  # the set it was routed for: the routed wiring (K7)
        assert rerun.sizing.estimated_wiring_kg == pytest.approx(G1_VTAIL_FIRST_CAD_LEDGER["wiring"])
    else:  # another set: its own estimate, never the other set's routed wiring
        assert rerun.sizing.estimated_wiring_kg == pytest.approx(_own_wiring_kg(rerun.sizing, db))
    assert rerun.built is not None
    assert rerun.built.items["wiring"] == pytest.approx(rerun.sizing.estimated_wiring_kg)
    assert rerun.built.wiring_set == match.set_key  # review minor 4: the booked wiring stands for this set


def _routed_for(closed: ClosedDesign, wiring_set: Any) -> BuiltMass:
    """`closed`'s kit ledger (no gear), its routed wiring HELD_SET_WIRING_STEP_KG over the estimate (`wiring_set`'s)."""
    assert closed.built is not None
    items = {key: mass for key, mass in closed.built.items.items() if key != GEAR_NAME}
    return BuiltMass({**items, "wiring": items["wiring"] + HELD_SET_WIRING_STEP_KG}, closed.built.pod,
                     closed.built.pod_anchor_m, wiring_set=wiring_set)


def test_sizing_books_a_routed_wiring_only_for_the_set_it_was_routed_for(vtail_closed: ClosedDesign,
                                                                         db: Path) -> None:
    match = vtail_closed.sizing.propulsion_match
    assert match is not None
    own = _routed_for(vtail_closed, match.set_key)
    same = size_aircraft(G1_VTAIL_PUSHER_FW, ROOT_AT_THE_LEVERS_END, A, own)
    assert same.propulsion_match is not None and same.propulsion_match.set_key == match.set_key
    assert same.estimated_wiring_kg == pytest.approx(own.items["wiring"])
    other = size_aircraft(G1_VTAIL_PUSHER_FW, ROOT_AT_THE_LEVERS_END, A, _routed_for(vtail_closed, NO_SUCH_SET))
    assert other.estimated_wiring_kg == pytest.approx(_own_wiring_kg(other, db))
    assert other.estimated_wiring_kg != pytest.approx(own.items["wiring"])


def _cycle_resolved(closed: ClosedDesign) -> ClosedDesign:
    """`closed` labelled cycle-resolved. Task 7 (K-36, rulings L-2/L-8): the live g1 settles on its kit, so no live
    reference resolves a cycle any more; the K-60 / M2 cycle behaviours stay under test on g1's closure so
    labelled."""
    return replace(closed, sizing=closed.sizing.model_copy(
        update={"structure_source": closure.CYCLE_RESOLVED_KIT_SOURCE}))


def test_size_from_cad_keeps_a_cycle_resolved_label(closed_g1: ClosedDesign, db: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """M2: a cycle-resolved kit keeps its label (its sizing is still not the kit's own fixed point)."""
    real_closed = closure._closed
    monkeypatch.setattr(closure, "_closed", lambda *args: _cycle_resolved(real_closed(*args)))
    built = closed_g1.built
    assert built is not None
    rerun = size_from_cad(G1_ELECTRIC_FW, ROOT_AT_THE_LEVERS_END, A, S, db, dict(built.items),
                          (built.pod.width_m, built.pod.length_m))
    assert rerun.sizing.structure_source == closure.CYCLE_RESOLVED_KIT_SOURCE


def test_size_from_cad_refuses_a_design_whose_host_closure_built_no_kit(db: Path) -> None:
    from tests.reference_designs import G3_HYBRID_VTOL

    with pytest.raises(ValueError, match="built no kit"):
        size_from_cad(G3_HYBRID_VTOL, None, A, S, db, dict(HOST.items), HOST_POD)


def test_size_from_cad_reports_the_resized_design_without_a_kit_past_the_group_2_cap(
        vtail_closed: ClosedDesign, db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Final review I2 / K-71: a re-size past the Group 2 kit cap is the honest design: it is reported as re-sized
    (its own group), with no kit (structure: model estimate), never as the first design with its kit."""
    over = vtail_closed.sizing.model_copy(update={"mtow_kg": GROUP2_UPPER_KG + 0.25, "dod_group": 3})
    monkeypatch.setattr(closure, "size_aircraft", lambda *_: over)
    assert vtail_closed.built is not None
    resized = size_from_cad(G1_VTAIL_PUSHER_FW, ROOT_AT_THE_LEVERS_END, A, S, db, _moved_ledger(vtail_closed),
                            _host_pod(vtail_closed))
    assert resized.sizing.mtow_kg == over.mtow_kg and resized.sizing.dod_group == 3
    assert resized.built is None and resized.sizing.structure_source == AS_BUILT_LEDGER_SOURCE  # re-review N1
    assert resized.sizing.built_pod_diameter_m is None and resized.sizing.kit_pod_anchor_m is None
    assert any(f"Group 2 ends at {GROUP2_UPPER_KG:g} kg" in note and "no kit" in note for note in resized.notes)


# ------------------------------------------------------------------------------------- orchestration ---
def _cad(ledger: Optional[Mapping[str, float]], pod: Optional[tuple[float, float]],
         kit_warning: Optional[str] = None) -> CADArtifacts:
    return CADArtifacts(oml_vsp3_path="a", oml_step_path="b", assembly_step_path="c", x_cg_m=0.3, static_margin=0.11,
                        collision_count=0, as_built_mass_kg=MTOW_KG, ixx_kgm2=1.0, iyy_kgm2=1.0, izz_kgm2=1.0,
                        ixz_kgm2=0.0, as_built_ledger=None if ledger is None else dict(ledger), built_pod_m=pod,
                        kit_warning=kit_warning)


def _scripted_cad(monkeypatch: pytest.MonkeyPatch, cads: list[CADArtifacts | BaseException],
                  with_aero: bool = True) -> list[float]:
    """`pipeline.run_aero_cad` returning (or raising) `cads` in order; returns the MTOWs it was called with. Each run
    writes assembly.step, and viewer_model.json when its CAD names a viewer model. The aero is a JSON-writable stand-in,
    or None (`with_aero=False`) where the run's warnings read it."""
    seen: list[float] = []

    def fake(sizing: Any, bom: Any, req: Any, out_dir: Path, progress: Any, settings: Any) -> Any:
        seen.append(sizing.mtow_kg)
        (out_dir / "assembly.step").write_text(f"run {len(seen)}")  # what each CAD run leaves in the run folder
        outcome = cads[len(seen) - 1]
        if isinstance(outcome, BaseException):
            raise outcome
        if outcome.viewer_model_path:
            (out_dir / "viewer_model.json").write_text(f"run {len(seen)}")
        return ({"name": f"aero{len(seen)}"} if with_aero else None), outcome

    monkeypatch.setattr(pipeline, "run_aero_cad", fake)
    return seen


def _resized(closed: ClosedDesign) -> ClosedDesign:
    return replace(closed, sizing=closed.sizing.model_copy(update={"mtow_kg": closed.sizing.mtow_kg + RESIZED_STEP_KG}))


def _host_pod(closed: ClosedDesign) -> tuple[float, float]:
    assert closed.built is not None
    return closed.built.pod.width_m, closed.built.pod.length_m


def test_closed_aero_cad_reruns_once_and_never_twice(vtail_closed: ClosedDesign, monkeypatch: pytest.MonkeyPatch,
                                                     tmp_path: Path) -> None:
    moved = _cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed))
    seen = _scripted_cad(monkeypatch, [moved, moved])
    calls: list[tuple[Mapping[str, float], tuple[float, float]]] = []

    def resize(ledger: Mapping[str, float], pod: tuple[float, float]) -> ClosedDesign:
        calls.append((ledger, pod))
        return _resized(vtail_closed)

    closed, aero, cad = pipeline.closed_aero_cad(G1_VTAIL_PUSHER_FW, vtail_closed, tmp_path, lambda _: None, S, resize)
    assert calls == [(moved.as_built_ledger, moved.built_pod_m)]  # the second CAD still moved: not re-run again
    assert seen == [vtail_closed.sizing.mtow_kg, vtail_closed.sizing.mtow_kg + RESIZED_STEP_KG]
    assert closed.sizing.mtow_kg == seen[-1] and aero == {"name": "aero2"}  # type: ignore[comparison-overlap]
    assert cad.cad_reruns == MAX_CAD_RERUNS


def test_no_rerun_when_the_cad_agrees_or_built_no_kit(vtail_closed: ClosedDesign, monkeypatch: pytest.MonkeyPatch,
                                                      tmp_path: Path) -> None:
    assert vtail_closed.built is not None
    agrees = _cad(dict(vtail_closed.built.items), _host_pod(vtail_closed))
    shell = _cad(None, _host_pod(vtail_closed))

    def resize(*_: object) -> ClosedDesign:
        raise AssertionError("no re-run expected")

    for cad in (agrees, shell):
        _scripted_cad(monkeypatch, [cad])
        closed, _, out = pipeline.closed_aero_cad(G1_VTAIL_PUSHER_FW, vtail_closed, tmp_path, lambda _: None, S,
                                                  resize)
        assert closed is vtail_closed and out.cad_reruns == 0


def test_cycle_resolved_designs_skip_the_rerun(closed_g1: ClosedDesign, monkeypatch: pytest.MonkeyPatch,
                                               tmp_path: Path) -> None:
    """K-60 (a): a cycle-resolved kit has no kit fixed point; a re-run re-enters its cycle."""
    cycle_g1 = _cycle_resolved(closed_g1)
    seen = _scripted_cad(monkeypatch, [_cad(_moved_ledger(cycle_g1), _host_pod(cycle_g1))])

    def resize(*_: object) -> ClosedDesign:
        raise AssertionError("no re-run expected")

    closed, _, cad = pipeline.closed_aero_cad(G1_ELECTRIC_FW, cycle_g1, tmp_path, lambda _: None, S, resize)
    assert closed is cycle_g1 and len(seen) == 1
    assert cad is not None and cad.cad_reruns == 0 and cad.cad_rerun_flag == CYCLE_SKIP_FLAG


def test_a_rerun_that_loses_the_kit_keeps_the_first_design_and_cad(vtail_closed: ClosedDesign, tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """K-60 (b): never trade a kit the first CAD built for the re-run's shell model; the first CAD's files stay."""
    first = _cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed))
    seen = _scripted_cad(monkeypatch, [first, _cad(None, _host_pod(vtail_closed), "no kit: overwrap too long")])
    closed, aero, cad = pipeline.closed_aero_cad(G1_VTAIL_PUSHER_FW, vtail_closed, tmp_path, lambda _: None, S,
                                                 lambda *_: _resized(vtail_closed))
    assert len(seen) == 2 and closed is vtail_closed and aero == {"name": "aero1"}
    assert cad is not None and cad.as_built_ledger == first.as_built_ledger and cad.cad_reruns == 1
    assert cad.cad_rerun_flag is not None and cad.cad_rerun_flag.startswith(CAD_KEPT_FLAG)
    assert "overwrap too long" in cad.cad_rerun_flag
    assert (tmp_path / "assembly.step").read_text() == "run 1"


def test_a_resize_past_the_group_2_cap_reports_the_resized_design_without_a_kit(
        vtail_closed: ClosedDesign, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Final review I2 / K-71: the re-sized design and its kitless CAD are kept; the flag says what is delivered."""
    first = _cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed))
    shell = _cad(None, _host_pod(vtail_closed), "No laser kit: laser-cut construction covers Group 1–2 designs only")
    seen = _scripted_cad(monkeypatch, [first, shell])
    over = vtail_closed.sizing.model_copy(update={"mtow_kg": GROUP2_UPPER_KG + 0.25, "dod_group": 3,
                                                  "structure_source": AS_BUILT_LEDGER_SOURCE})
    resized = replace(vtail_closed, sizing=over, built=None)

    closed, aero, cad = pipeline.closed_aero_cad(G1_VTAIL_PUSHER_FW, vtail_closed, tmp_path, lambda _: None, S,
                                                 lambda *_: resized)
    assert len(seen) == 2 and closed is resized and aero == {"name": "aero2"}  # type: ignore[comparison-overlap]
    assert cad is not None and cad.as_built_ledger is None and cad.cad_reruns == 1
    assert cad.cad_rerun_flag is not None and cad.cad_rerun_flag.startswith(CAD_CAP_FLAG)
    assert "without a kit" in CAD_CAP_FLAG and "first CAD kept" not in cad.cad_rerun_flag
    assert (tmp_path / "assembly.step").read_text() == "run 2" and _no_backup(tmp_path)


def _no_backup(tmp_path: Path) -> bool:
    return not tmp_path.with_name(tmp_path.name + pipeline.FIRST_CAD_SUFFIX).exists()


def _run(closed: ClosedDesign, tmp_path: Path, resize: Any = None) -> pipeline.AeroCad:
    return pipeline.closed_aero_cad(G1_VTAIL_PUSHER_FW, closed, tmp_path, lambda _: None, S,
                                    resize or (lambda *_: _resized(closed)))


def test_a_rerun_cad_design_error_keeps_the_first_design_and_cad(vtail_closed: ClosedDesign, tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """K-63: a design error from the re-run CAD (the stand-in raises on its second call) keeps the first result."""
    first = _cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed))
    _scripted_cad(monkeypatch, [first, cad_packer.CADPackingError("no wing station packs")])
    closed, aero, cad = _run(vtail_closed, tmp_path)
    assert closed is vtail_closed and aero == {"name": "aero1"} and cad is not None
    assert cad.cad_rerun_flag == f"{CAD_FAILED_FLAG} (no wing station packs)" and cad.cad_reruns == 1
    assert (tmp_path / "assembly.step").read_text() == "run 1" and _no_backup(tmp_path)


def test_a_resize_design_error_keeps_the_first_design_and_cad(vtail_closed: ClosedDesign, tmp_path: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _scripted_cad(monkeypatch, [_cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed))])

    def diverge(*_: object) -> ClosedDesign:
        raise SizingDivergenceError("mass spiral")

    closed, _, cad = _run(vtail_closed, tmp_path, diverge)
    assert len(seen) == 1 and closed is vtail_closed and cad is not None
    assert cad.cad_rerun_flag == f"{CAD_FAILED_FLAG} (mass spiral)" and _no_backup(tmp_path)


def test_an_unexpected_rerun_error_restores_the_first_files_and_is_raised(vtail_closed: ClosedDesign, tmp_path: Path,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """K-63: a bug is not swallowed, but the run folder holds the first CAD's files again."""
    _scripted_cad(monkeypatch, [_cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed)), RuntimeError("bug")])
    with pytest.raises(RuntimeError, match="bug"):
        _run(vtail_closed, tmp_path)
    assert (tmp_path / "assembly.step").read_text() == "run 1" and _no_backup(tmp_path)


def test_a_failed_snapshot_keeps_the_first_design_and_cad(vtail_closed: ClosedDesign, tmp_path: Path,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _scripted_cad(monkeypatch, [_cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed))])

    def disk_full(src: Path, dst: Path) -> None:
        Path(dst).mkdir()
        (Path(dst) / "partial").write_text("x")
        raise OSError("No space left on device")

    monkeypatch.setattr(pipeline.shutil, "copytree", disk_full)
    closed, _, cad = _run(vtail_closed, tmp_path)
    assert len(seen) == 1 and closed is vtail_closed and cad is not None
    assert cad.cad_rerun_flag == f"{CAD_FAILED_FLAG} (No space left on device)" and _no_backup(tmp_path)
    assert (tmp_path / "assembly.step").read_text() == "run 1"


def test_the_restore_swaps_atomically_and_leaves_no_trash(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    (run / "assembly.step").write_text("run 1")
    backup = pipeline._snapshot(run)
    (run / "assembly.step").write_text("run 2")
    (run / "extra.json").write_text("run 2")
    pipeline._restore(run, backup)
    assert (run / "assembly.step").read_text() == "run 1" and not (run / "extra.json").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["run"]


def _backup(tmp_path: Path) -> Path:
    return tmp_path.with_name(tmp_path.name + pipeline.FIRST_CAD_SUFFIX)


def _refuse_restore(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(out_dir: Path, backup: Path) -> None:
        raise OSError("rename refused")

    monkeypatch.setattr(pipeline, "_restore", refuse)


def test_a_failed_restore_on_keep_first_keeps_the_backup_and_names_it(vtail_closed: ClosedDesign, tmp_path: Path,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """Re-review minor 1: the backup is then the only copy of the first CAD's files."""
    _scripted_cad(monkeypatch, [_cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed)),
                                _cad(None, _host_pod(vtail_closed), "no kit: overwrap")])
    _refuse_restore(monkeypatch)
    closed, _, cad = _run(vtail_closed, tmp_path)
    assert closed is vtail_closed and cad is not None and cad.cad_rerun_flag is not None
    assert cad.cad_rerun_flag.startswith(CAD_FAILED_FLAG) and str(_backup(tmp_path)) in cad.cad_rerun_flag
    assert (_backup(tmp_path) / "assembly.step").read_text() == "run 1"


def test_an_unexpected_error_is_raised_as_is_when_the_restore_fails(vtail_closed: ClosedDesign, tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """Re-review minor 2: the original error is raised, the restore failure attached to it, the backup kept."""
    _scripted_cad(monkeypatch, [_cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed)), RuntimeError("bug")])
    _refuse_restore(monkeypatch)
    with pytest.raises(RuntimeError, match="bug") as raised:
        _run(vtail_closed, tmp_path)
    notes = getattr(raised.value, "__notes__", [])
    assert any("rename refused" in n and str(_backup(tmp_path)) in n for n in notes)
    assert (_backup(tmp_path) / "assembly.step").read_text() == "run 1"


def test_an_interrupt_restores_the_first_files(vtail_closed: ClosedDesign, tmp_path: Path,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    _scripted_cad(monkeypatch, [_cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed)), KeyboardInterrupt()])
    with pytest.raises(KeyboardInterrupt):
        _run(vtail_closed, tmp_path)
    assert (tmp_path / "assembly.step").read_text() == "run 1" and _no_backup(tmp_path)


def test_a_failed_swap_rolls_the_run_folder_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M1: when the backup cannot be renamed in, the re-run's folder is put back (never no folder), and the backup
    stays intact."""
    run = tmp_path / "run"
    run.mkdir()
    (run / "assembly.step").write_text("run 1")
    backup = pipeline._snapshot(run)
    (run / "assembly.step").write_text("run 2")
    real_rename = Path.rename

    def rename(self: Path, target: Any) -> Path:
        if self == backup:
            raise OSError("forced rename failure")
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(OSError, match="forced rename failure"):
        pipeline._restore(run, backup)
    assert (run / "assembly.step").read_text() == "run 2" and (backup / "assembly.step").read_text() == "run 1"
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(["run", backup.name])


def test_the_agent_node_keeps_the_first_design_when_the_rerun_loses_the_kit(vtail_closed: ClosedDesign, db: Path,
                                                                            monkeypatch: pytest.MonkeyPatch,
                                                                            tmp_path: Path) -> None:
    first = _cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed))
    _scripted_cad(monkeypatch, [first, _cad(None, _host_pod(vtail_closed), "no kit: overwrap")], with_aero=False)
    monkeypatch.setattr(pipeline, "size_from_cad", lambda *_: _resized(vtail_closed))
    state: dict[str, Any] = {"requirements": G1_VTAIL_PUSHER_FW, "sizing_results": vtail_closed.sizing,
                             "selected_bom": vtail_closed.bom, "out_dir": str(tmp_path),
                             "sizing_overrides": dict(ROOT_AT_THE_LEVERS_END)}
    update = nodes.build_aero_cad(state, nodes.AgentContext(llm=None, outputs_root=tmp_path, db_path=db))  # type: ignore[arg-type]
    assert update["sizing_results"] == vtail_closed.sizing and update["cad_artifacts"].as_built_ledger == first.as_built_ledger
    flag = update["cad_artifacts"].cad_rerun_flag
    assert flag.startswith(CAD_KEPT_FLAG) and json.loads((tmp_path / "cad.json").read_text())["cad_rerun_flag"] == flag
    assert json.loads((tmp_path / "sizing.json").read_text())["mtow_kg"] == vtail_closed.sizing.mtow_kg
    assert any(flag in w for w in nodes.run_warnings({**state, **update}))  # type: ignore[arg-type]


def test_execute_writes_the_resized_design_and_ignores_the_first_cads_leftovers(
        vtail_closed: ClosedDesign, db: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A kept re-run: sizing.json and bom.json are the re-sized design's; the first CAD's viewer mesh is left in the
    folder but the re-run's CAD names none, so no viewer is built from it."""
    first = _cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed)).model_copy(
        update={"viewer_model_path": "viewer_model.json"})
    rerun = _cad(dict(vtail_closed.built.items), _host_pod(vtail_closed))  # type: ignore[union-attr]
    _scripted_cad(monkeypatch, [first, rerun], with_aero=False)
    resized = _resized(vtail_closed)
    resized = replace(resized, notes=(*resized.notes, "CAD re-run: sized on the CAD ledger (test)"))
    monkeypatch.setattr(pipeline, "size_from_cad", lambda *_: resized)
    monkeypatch.setattr(pipeline, "size_as_built", lambda *_: vtail_closed)  # run_design sizes at the defaults
    monkeypatch.setattr(pipeline, "aero_cad_available", lambda: True)
    monkeypatch.setattr(pipeline, "price_run", lambda *_: (None, None))
    run = pipeline.run_design(G1_VTAIL_PUSHER_FW, outputs_root=tmp_path / "o", db_path=db, with_aero_cad=True,
                              with_sitl=False)
    assert json.loads((run.out_dir / "sizing.json").read_text())["mtow_kg"] == resized.sizing.mtow_kg
    assert run.sizing.mtow_kg == resized.sizing.mtow_kg and (run.out_dir / "bom.json").is_file()
    assert run.cad is not None and run.cad.cad_reruns == 1 and run.cad.cad_rerun_flag is None
    assert (run.out_dir / "viewer_model.json").read_text() == "run 1" and not (run.out_dir / "viewer.html").exists()
    assert any("3D viewer mesh could not be exported" in w for w in run.warnings)
    assert "CAD re-run: sized on the CAD ledger (test)" in run.warnings  # M3: the closure's notes reach the run


def test_the_rerun_flag_is_a_design_warning(vtail_closed: ClosedDesign) -> None:
    cad = _cad(None, None).model_copy(update={"cad_rerun_flag": CYCLE_SKIP_FLAG})
    assert any(CYCLE_SKIP_FLAG in w for w in pipeline.design_warnings(vtail_closed.sizing, None, cad))


def test_the_agent_cad_node_reruns_and_hands_on_the_resized_design(vtail_closed: ClosedDesign, db: Path,
                                                                    monkeypatch: pytest.MonkeyPatch,
                                                                    tmp_path: Path) -> None:
    assert vtail_closed.built is not None
    moved = _cad(_moved_ledger(vtail_closed), _host_pod(vtail_closed))
    agrees = _cad(dict(vtail_closed.built.items), _host_pod(vtail_closed))
    _scripted_cad(monkeypatch, [moved, agrees])
    monkeypatch.setattr(pipeline, "size_from_cad", lambda *_: _resized(vtail_closed))
    state: dict[str, Any] = {"requirements": G1_VTAIL_PUSHER_FW, "sizing_results": vtail_closed.sizing,
                             "selected_bom": vtail_closed.bom, "out_dir": str(tmp_path),
                             "sizing_overrides": dict(ROOT_AT_THE_LEVERS_END)}
    ctx = nodes.AgentContext(llm=None, outputs_root=tmp_path, db_path=db, with_aero_cad=True)
    update = nodes.build_aero_cad(state, ctx)  # type: ignore[arg-type]
    assert update["sizing_results"].mtow_kg == vtail_closed.sizing.mtow_kg + RESIZED_STEP_KG
    assert update["cad_artifacts"].cad_reruns == 1 and update["selected_bom"] == vtail_closed.bom
    written = json.loads((tmp_path / "sizing.json").read_text())
    assert written["mtow_kg"] == update["sizing_results"].mtow_kg and (tmp_path / "bom.json").is_file()


def test_cad_reruns_stay_out_of_the_explorer_ranking_path() -> None:
    """K-58/K-59: the explorer ranks and closes on the host closure only; a CAD re-run is a pipeline/agent step."""
    for module in (explorer, evaluator):
        source = inspect.getsource(module)
        assert "size_from_cad" not in source and "closed_aero_cad" not in source
