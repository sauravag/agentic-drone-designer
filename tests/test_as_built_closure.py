"""Kit-fix Task 14: the host kit/mass closure at the default wing station (`as_built.closure`)."""

import dataclasses
from pathlib import Path
from typing import Iterator, Optional

import pytest

pytest.importorskip("build123d")

from src import pipeline  # noqa: E402
from src.agent import nodes  # noqa: E402
from src.agent.evaluator import evaluate  # noqa: E402
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.schemas.knobs import ROOT_THICKNESS_SCALE_KEY  # noqa: E402
from src.schemas.requirements import OperationalRequirements  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components  # noqa: E402
from src.tools.as_built import closure  # noqa: E402
from src.tools.as_built.closure import (CYCLE_RESOLVED_KIT_SOURCE, MAX_BUILT_PASSES, ClosedDesign,  # noqa: E402
                                        ClosureState, resolve_cycle, size_as_built)
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.fabrication.kit_pod import MAX_POD_GROWTH  # noqa: E402
from src.tools.sizing.built_mass import BuiltMass  # noqa: E402
from src.tools.sizing.errors import SizingDivergenceError, SparTubeError  # noqa: E402
from src.tools.sizing.mission_solver import EPP_STRUCTURE_KEYS, component_needs, size_aircraft  # noqa: E402
from src.tools.sizing.pod_record import built_pod, sized_pod  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.tools.sizing.topology import GROUP2_UPPER_KG  # noqa: E402
from tests.reference_designs import (G1_ELECTRIC_FW, G1_EPP_HAND, G1_EPP_HAND_GUST_RATING_MS,  # noqa: E402
                                     G1_KIT_REFUSED, G3_HYBRID_VTOL, RAPTOR_EPP_HAND,
                                     RAPTOR_EPP_PUSHER_RATING_MS, REQ_FAILED, rated)

A = DEFAULT_ASSUMPTIONS
S = DEFAULT_FABRICATION
# Task 14: K-54 keeps the kit cap at the Group 2 line; the brief's 29.8 / 30.2 kg pair was drawn against the 30 kg cap
# Task 11 would have set, so the fake cycle straddles the Group 2 line the same way.
UNDER_CAP_KG = GROUP2_UPPER_KG - 0.15
OVER_CAP_KG = GROUP2_UPPER_KG + 0.25


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seed_database(tmp_path_factory.mktemp("db") / "catalog.db")


def _model(db: Path, req: OperationalRequirements,
           knobs: Optional[dict[str, float]] = None) -> tuple[SizingOutput, SelectedBOM]:
    sizing = size_aircraft(req, knobs)
    return sizing, select_bom(db, component_needs(sizing, req))


# The user's start, the default knobs (pod and boom plan Task 13b, E4): on flat pods g1 settles READY on its kit with
# the root its closure stepped to (x1.03, `root_step`). Task 13g: g1 took over the tests of the retired g1_vtail.
DEFAULT_ROOT: dict[str, float] = {}


@pytest.fixture(scope="module")
def g1_closed(db: Path) -> ClosedDesign:
    return size_as_built(G1_ELECTRIC_FW, DEFAULT_ROOT, A, S, db)


@pytest.fixture(scope="module")
def g1_model(db: Path) -> tuple[SizingOutput, SelectedBOM]:
    return _model(db, G1_ELECTRIC_FW)


# ---------------------------------------------------------------------------------------------- the loop ---
def test_closure_converges_with_kit_mass_booked(g1_closed: ClosedDesign) -> None:
    assert g1_closed.sizing.structure_source == "kit" and g1_closed.passes <= MAX_BUILT_PASSES
    assert g1_closed.sizing.empty_mass_breakdown["glue_hardware"] > 0.0
    assert g1_closed.sizing.built_mass_passes == g1_closed.passes >= 2  # sized without, then on, its kit


def test_pod_cap_anchored_on_first_pass(g1_closed: ClosedDesign, db: Path) -> None:
    assert g1_closed.built is not None and g1_closed.pod_cap_m is not None
    anchor = g1_closed.built.pod_anchor_m
    # Task 14 fix round (M1): the effective cap is max(this pass's COTS-fit base, anchor) x MAX_POD_GROWTH
    base = components.required_fuselage_diameter_m(g1_closed.sizing, g1_closed.bom)
    assert g1_closed.pod_cap_m == pytest.approx(max(base, anchor) * MAX_POD_GROWTH, rel=1e-12)
    assert g1_closed.built.pod.width_m <= g1_closed.pod_cap_m + 1e-9
    assert f"= {g1_closed.pod_cap_m * 1e3:.1f} mm" in g1_closed.notes[0]
    assert g1_closed.sizing.kit_pod_anchor_m == anchor
    # pass 1 is the model sizing at the root the closure stepped to (`root_step`), sized again at the width its wing
    # joint needs (`closure._at_joint_width`, Task 13b): that flat pod's own width is the anchor
    root = {ROOT_THICKNESS_SCALE_KEY: g1_closed.sizing.root_thickness_scale}
    inputs = closure._Inputs(G1_ELECTRIC_FW, root, A, S, db)
    first = closure._sized(inputs, None)
    at_joint = closure._at_joint_width(inputs, *first)
    assert at_joint is not None and sized_pod(at_joint[0]).width_m > sized_pod(first[0]).width_m
    assert g1_closed.built.pod_anchor_m == sized_pod(at_joint[0]).width_m


def test_gear_and_wiring_stay_sizing_own(g1_closed: ClosedDesign) -> None:
    """Review M4 / K7: the ledger's gear and wiring are sizing's own (never the 0.0 kit_ledger would book)."""
    assert g1_closed.built is not None
    breakdown = g1_closed.sizing.empty_mass_breakdown
    assert g1_closed.built.items["landing_gear"] == breakdown["landing_gear"] > 0.0
    assert g1_closed.built.items["wiring"] == breakdown["wiring"] == g1_closed.sizing.estimated_wiring_kg > 0.0


def test_g1_books_the_ledger_it_was_sized_on(g1_closed: ClosedDesign) -> None:
    """Task 13b fix round 1, item 5: g1 settles through a held tube's check afresh (`closure._close`); the closed design
    reports the ledger its sizing booked, not the afresh kit's (225ac0d8). It was g1_vtail's guard; Task 13g retired
    that copy."""
    assert g1_closed.built is not None and g1_closed.sizing.structure_source == "kit"
    breakdown = g1_closed.sizing.empty_mass_breakdown
    assert all(breakdown[key] == pytest.approx(mass, rel=1e-12) for key, mass in g1_closed.built.items.items())
    assert built_pod(g1_closed.sizing) == g1_closed.built.pod


def test_closed_design_is_a_fixed_point(g1_closed: ClosedDesign) -> None:
    """Sized again on its own ledger, the closed design moves less than BUILT_LOOP_TOL."""
    assert g1_closed.built is not None
    again = size_aircraft(G1_ELECTRIC_FW, DEFAULT_ROOT, A, g1_closed.built)
    assert again.mtow_kg == pytest.approx(g1_closed.sizing.mtow_kg, rel=closure.BUILT_LOOP_TOL)


def test_notes_give_the_margins_to_both_lines(g1_closed: ClosedDesign) -> None:
    margins = next(n for n in g1_closed.notes if n.startswith("margins:"))
    assert f"{GROUP2_UPPER_KG - g1_closed.sizing.mtow_kg:+.3f} kg to the Group 2 line (24.95 kg" in margins
    assert f"{30.0 - g1_closed.sizing.mtow_kg:+.3f} kg to the 30 kg line" in margins
    assert g1_closed.notes[0].startswith("structure: kit built at the default wing station")


def test_g1_settles_on_its_kit(g1_closed: ClosedDesign) -> None:
    """Task 7 (K-36, rulings L-2/L-8): g1 used to resolve a kit/no-kit cycle (its lighter kit pass refused the OD-first
    12x10 root at WR-01, e/d 2.43 < 2.5). The wing-root selector now builds the lighter 14x12 root that passes, so g1
    settled on its own kit (4 passes, 4.0618 kg, pod 163.8 mm, sized = as built; Task 6c2: 4.0614 -> 4.0618, the
    overwrap lap grew 32.0 -> 33.8 mm); the cycle rule itself is pinned on synthetic states
    (test_a_cycle_resolves_to_the_building_state_closest_to_its_as_built_mass). Payload placement Phase A: 4.0686 kg
    (the LiDAR inside the pod); Task 11c: G1 carries the NextVision Raptor, settling at 3.2408 kg on a 154.5 mm pod.
    Gust-flutter Task 17: under the V_C wing gust (Task 6) g1 builds no kit at the default knobs; at its lever end,
    root x1.06, it settled on its kit (4 passes, 4.0919 kg, pod 164.7 mm, before the merge). Master merge: the Raptor g1
    at root x1.06 resolves a kit/no-kit cycle to its kit in 4 passes, 3.18116 kg (model breakdown) on a 162.4 mm pod
    (merge-logs/probe-refs.log); its default knobs end on the 3.20832 kg model estimate (no kit). Task 13b (E4), on its
    flat pod at the default knobs: the closure steps the root to x1.03 and settles on its ready kit in 5 passes,
    3.60696 kg on 21700 4S4P, pod 110.8 mm wide (Task 13e)."""
    assert g1_closed.built is not None and g1_closed.sizing.structure_source == "kit"
    assert g1_closed.passes == 5 and g1_closed.sizing.root_thickness_scale == 1.03
    assert g1_closed.sizing.mtow_kg == pytest.approx(3.60696, abs=5e-6)
    assert g1_closed.built.pod.width_m == pytest.approx(0.1108, abs=5e-5)
    assert not any("cycle resolved" in note for note in g1_closed.notes)


def test_epp_hand_resolves_to_its_kit_at_its_gust_rating(epp_closed: ClosedDesign) -> None:
    """Later-queue Tasks 12-13 (rulings L-13, L-14): on the NightHawk2-UZ, sized first on the kit-structure model,
    g1_epp_hand settled on its own kit in 11 passes at 3.86136 kg (pod 166.7 mm). Gust-flutter Task 17: under the full
    V_C wing gust (Task 6) it does not size; at its 9.1 m/s gust rating (decision A; Task 10's stiffer V-tail spars) it
    resolved a kit/no-kit cycle to its kit: 5 passes, 3.6938 kg on a 176.0 mm pod (task17-logs/b-epp-closure-probe.log).
    With the kit pod density re-derived to its fixed point (1.54 kg/m2) the rating is 9.0 m/s: 3 passes, 3.79623 kg
    on a 177.8 mm pod, as built 3.909 kg (+3.0 %; pass 2 at 3.998 kg is refused on the centreline overwrap;
    task17-logs/density/epp-closed-probe.log)."""
    assert epp_closed.built is not None and epp_closed.sizing.structure_source == CYCLE_RESOLVED_KIT_SOURCE
    assert epp_closed.passes == 3 <= MAX_BUILT_PASSES
    assert epp_closed.sizing.gust_rating_ms == G1_EPP_HAND_GUST_RATING_MS
    assert epp_closed.sizing.mtow_kg == pytest.approx(3.79623, abs=5e-6)
    assert epp_closed.built.pod.width_m == pytest.approx(0.1778, abs=5e-5)


def as_built_kg_of(closed: ClosedDesign) -> float:
    assert closed.built is not None
    breakdown = closed.sizing.empty_mass_breakdown
    return closed.sizing.mtow_kg + sum(mass - breakdown.get(key, 0.0) for key, mass in closed.built.items.items())


def test_g3_is_model_estimate(db: Path) -> None:
    closed = size_as_built(G3_HYBRID_VTOL, None, A, S, db)
    assert closed.sizing.structure_source == "model estimate"
    # Task 12b: g3's 20 kg untyped Custom rides inside and grows the pod, so with no kit its closure re-sizes on the
    # pod the payload needs (test_payload_pod_closure): more than one pass, a flown pod, still no kit anchor
    assert closed.built is None and closed.passes > 1 and closed.sizing.kit_pod_anchor_m is None
    assert closed.sizing.built_pod_diameter_m is not None


def test_kit_refusal_is_no_kit_not_an_exception(db: Path) -> None:
    # Task 7: g1_kit builds a full kit since K-36, so this runs on G1_KIT_REFUSED (G1 at 1 h). Task 11c: on the Raptor
    # (2.43 kg) its kit is refused by its wing spar (no stock tube fits the outboard wing), not the wing bolt
    closed = size_as_built(G1_KIT_REFUSED, None, A, S, db)
    assert closed.built is None and closed.sizing.structure_source == "model estimate" and closed.passes == 1
    # Gust-flutter Task 17: under the V_C wing gust (Task 6) its kit is refused at the wing spar before the bolt (the
    # station moves with the design; master merge: on the Raptor it is refused at the wing spar too)
    assert closed.notes[0].startswith("structure: model estimate (no kit: no stock tube fits the wing at y = ")


# ------------------------------------------------------------------------------- K-56: the EPP spar check ---
def _refuse_spar(*_: object, **__: object) -> float:
    raise SparTubeError("no stock spar")


def test_built_epp_structure_skips_sizing_own_spar_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """Review M6 / K-56: with a built mass carrying the EPP wing, tail and blocks, the built kit's spar is the truth:
    sizing's own spar selection (which can refuse a design whose kit built) is not run. On the Raptor mission (the
    pin predates later-queue Task 13's NightHawk2-UZ swap; on the lighter NightHawk the sizing on the frozen items
    settles 1.4 % off the model's, a concern recorded in the Task 12-13 report)."""
    raptor = rated(RAPTOR_EPP_PUSHER_RATING_MS)  # Task 17: the Raptor EPP sizes at its gust rating only
    model = size_aircraft(RAPTOR_EPP_HAND, raptor)
    built = BuiltMass({key: model.empty_mass_breakdown[key] for key in EPP_STRUCTURE_KEYS},
                      sized_pod(model), model.fuselage_diameter_m)
    monkeypatch.setattr("src.tools.sizing.mass_model.epp_wing_spar_mass_kg", _refuse_spar)
    with pytest.raises(SizingDivergenceError, match="no stock spar"):
        size_aircraft(RAPTOR_EPP_HAND, raptor)
    on_kit = size_aircraft(RAPTOR_EPP_HAND, raptor, A, built)
    assert on_kit.mtow_kg == pytest.approx(model.mtow_kg, rel=1e-9)


def test_a_partial_built_mass_still_runs_the_spar_check(monkeypatch: pytest.MonkeyPatch) -> None:
    model = size_aircraft(G1_EPP_HAND)
    built = BuiltMass({"wing": model.empty_mass_breakdown["wing"]}, sized_pod(model), model.fuselage_diameter_m)
    monkeypatch.setattr("src.tools.sizing.mass_model.epp_wing_spar_mass_kg", _refuse_spar)
    with pytest.raises(SizingDivergenceError, match="no stock spar"):
        size_aircraft(G1_EPP_HAND, None, A, built)


# ----------------------------------------------------------------------------- cycles and non-convergence ---
def _state(base: SizingOutput, bom: SelectedBOM, mtow_kg: float, sized_on: Optional[BuiltMass],
           builds: bool, pod_m: float = 0.16) -> ClosureState:
    # on the round pod its round built masses go with: these states are about the loop's rules, at Group 2-3 masses
    # where a flat design would close round anyway (Task 13b, E4)
    sizing = base.model_copy(update={"mtow_kg": mtow_kg, "dod_group": 2 if mtow_kg < GROUP2_UPPER_KG else 3,
                                     "pod": None})
    built = BuiltMass({"wing": 1.0}, PodShape.round_pod(pod_m, 0.9), 0.13) if builds else None
    return ClosureState(sizing, bom, sized_on, built, 0.13, None if builds else "refused")


@pytest.fixture()
def fake_states(g1_model: tuple[SizingOutput, SelectedBOM]) -> list[ClosureState]:
    """UNDER_CAP kit -> OVER_CAP none -> UNDER_CAP: the model design builds its kit, on the kit it is over the cap."""
    sizing, bom = g1_model
    under = _state(sizing, bom, UNDER_CAP_KG, None, builds=True)
    return [under, _state(sizing, bom, OVER_CAP_KG, under.next_built, builds=False)]


@pytest.fixture()
def fake_states_all_over(g1_model: tuple[SizingOutput, SelectedBOM]) -> list[ClosureState]:
    sizing, bom = g1_model
    kit = BuiltMass({"wing": 1.0}, PodShape.round_pod(0.16, 0.9), 0.13)
    return [_state(sizing, bom, OVER_CAP_KG, None, builds=False),
            _state(sizing, bom, OVER_CAP_KG + 0.1, kit, builds=False)]


def test_kit_cycle_at_cap_resolves_to_kit_if_any_state_builds(fake_states: list[ClosureState]) -> None:
    resolved = resolve_cycle(fake_states)
    assert resolved.built is not None and resolved.sizing.structure_source == CYCLE_RESOLVED_KIT_SOURCE
    assert resolved.sizing.mtow_kg == UNDER_CAP_KG
    assert any("resolved to the kit" in note for note in resolved.notes)


def _building_state(base: SizingOutput, bom: SelectedBOM, mtow_kg: float, built_wing_kg: float) -> ClosureState:
    """A kit state at `mtow_kg`, sized with a 1.0 kg wing, whose kit builds a `built_wing_kg` wing (exact binary
    fractions, so the as-built gaps compare exactly)."""
    breakdown = {**base.empty_mass_breakdown, "wing": 1.0}
    sizing = base.model_copy(update={"mtow_kg": mtow_kg, "dod_group": 2, "empty_mass_breakdown": breakdown})
    built = BuiltMass({"wing": built_wing_kg}, PodShape.round_pod(0.16, 0.9), 0.13)
    return ClosureState(sizing, bom, None, built, 0.13, None)


def test_a_cycle_resolves_to_the_building_state_closest_to_its_as_built_mass(
        g1_model: tuple[SizingOutput, SelectedBOM]) -> None:
    """Tasks 12-13 review I2 (replaces the g1_epp_hand Raptor cycle pin): of several building states, resolve_cycle
    takes the one whose sized MTOW is closest to its as-built mass, not the heavier or the first."""
    sizing, bom = g1_model
    far = _building_state(sizing, bom, 8.0, built_wing_kg=2.0)  # as built 9.0 kg: +12.5 %
    near = _building_state(sizing, bom, 4.0, built_wing_kg=0.75)  # as built 3.75 kg: -6.25 %
    for states in ([far, near], [near, far]):
        resolved = resolve_cycle(states)
        assert resolved.sizing.mtow_kg == 4.0 and resolved.sizing.structure_source == CYCLE_RESOLVED_KIT_SOURCE
        assert any("as built 3.750 kg (-6.2%)" in note for note in resolved.notes)


def test_a_cycle_tie_on_the_as_built_gap_resolves_to_the_heavier_state(
        g1_model: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, bom = g1_model
    light = _building_state(sizing, bom, 4.0, built_wing_kg=1.5)  # +12.5 %
    heavy = _building_state(sizing, bom, 8.0, built_wing_kg=2.0)  # +12.5 %
    assert resolve_cycle([light, heavy]).sizing.mtow_kg == 8.0
    assert resolve_cycle([heavy, light]).sizing.mtow_kg == 8.0


def test_a_cycle_takes_a_ready_kit_over_one_that_is_not(g1_model: tuple[SizingOutput, SelectedBOM]) -> None:
    """A flat pod's kit that is cut but not ready is booked with its reason; a ready one is the better end of a cycle,
    however far its as-built mass is from its sizing."""
    sizing, bom = g1_model
    stuck = dataclasses.replace(_building_state(sizing, bom, 4.0, built_wing_kg=1.0), refusal="a key cannot turn")
    ready = _building_state(sizing, bom, 8.0, built_wing_kg=2.0)
    for states in ([stuck, ready], [ready, stuck]):
        resolved = resolve_cycle(states)
        assert resolved.sizing.mtow_kg == 8.0
        assert any("resolved to the kit: its kit builds at the sized 8.000 kg" in note for note in resolved.notes)


def test_a_cycle_of_kits_none_ready_says_so(g1_model: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, bom = g1_model
    states = [dataclasses.replace(_building_state(sizing, bom, mtow, built_wing_kg=1.0), refusal=f"fault {mtow:g}")
              for mtow in (4.0, 8.0)]
    note = next(n for n in resolve_cycle(states).notes if "cycle resolved" in n)
    assert "its kit builds" not in note and "its kit is cut but not ready (fault 8) at the sized 8.000 kg" in note


def _packed(state: ClosureState, pack: str) -> ClosureState:
    return dataclasses.replace(state, sizing=state.sizing.model_copy(update={"battery_pack_name": pack}))


def test_a_cycle_resolved_to_a_pass_that_is_no_fixed_point_says_the_closure_did_not_converge(
        g1_model: tuple[SizingOutput, SelectedBOM]) -> None:
    """Review 13q item (5): g1_hand cycles 4.06-4.99 kg on two packs, kit or no kit, and is resolved to one pass; the
    record says plainly that the closure did not converge and which pass the figures are."""
    # Arrange
    sizing, bom = g1_model
    kit = _packed(_building_state(sizing, bom, 4.0, built_wing_kg=1.0), "4S4P")
    none = _packed(_state(sizing, bom, 5.0, kit.next_built, builds=False), "4S5P")
    # Act
    resolved = resolve_cycle([kit, none])
    # Assert
    note = next(n for n in resolved.notes if n.startswith(closure.NOT_CONVERGED_PREFIX))
    assert note == ("The closure did not converge: it cycles between 4.000 and 5.000 kg (packs 4S4P or 4S5P; kit or "
                    "no kit). The figures shown are one pass of that cycle, 4.000 kg.")
    assert note in resolved.warning_notes


def test_a_cycle_whose_resolved_pass_is_not_ready_names_the_reason_after_the_caveat(
        g1_model: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, bom = g1_model
    states = [dataclasses.replace(_building_state(sizing, bom, mtow, built_wing_kg=1.0), refusal=f"fault {mtow:g}")
              for mtow in (4.0, 8.0)]
    note = next(n for n in resolve_cycle(states).notes if n.startswith(closure.NOT_CONVERGED_PREFIX))
    assert note.endswith("The figures shown are one pass of that cycle, 8.000 kg. No kit is ready to build: fault 8.")


def test_a_cycle_resolved_to_no_kit_says_no_kit_is_ready(fake_states_all_over: list[ClosureState]) -> None:
    note = next(n for n in resolve_cycle(fake_states_all_over).notes if n.startswith(closure.NOT_CONVERGED_PREFIX))
    assert "No kit is ready to build: no pass's kit builds at its own sized MTOW within the cap." in note


def test_a_resolved_pass_that_repeats_itself_is_a_fixed_point_and_keeps_the_resolution_wording(
        g1_model: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, bom = g1_model
    resolved = resolve_cycle([_building_state(sizing, bom, 4.0, built_wing_kg=1.0)])
    assert not any(n.startswith(closure.NOT_CONVERGED_PREFIX) for n in resolved.notes)
    assert any("resolved to the kit: its kit builds at the sized 4.000 kg" in n for n in resolved.notes)


def test_kit_cycle_with_no_buildable_state_resolves_to_no_kit(fake_states_all_over: list[ClosureState]) -> None:
    resolved = resolve_cycle(fake_states_all_over)
    assert resolved.built is None and resolved.sizing.structure_source == "model estimate"
    assert any("resolved to no kit" in note for note in resolved.notes)


def _scripted(monkeypatch: pytest.MonkeyPatch, script: list[ClosureState]) -> list[int]:
    calls: list[int] = []
    states: Iterator[ClosureState] = iter(script)

    def scripted_pass(*_: object) -> ClosureState:
        calls.append(1)
        return next(states)

    monkeypatch.setattr(closure, "_pass", scripted_pass)
    return calls


def _inputs(db: Path) -> "closure._Inputs":
    return closure._Inputs(G1_ELECTRIC_FW, {}, A, S, db)


def test_the_loop_resolves_a_kit_cycle(monkeypatch: pytest.MonkeyPatch, fake_states: list[ClosureState],
                                       db: Path) -> None:
    calls = _scripted(monkeypatch, [*fake_states, fake_states[0]])
    resolved = closure._close(_inputs(db))
    assert len(calls) == 3 and resolved.built is not None and resolved.passes == 3


def test_an_unsettled_loop_raises_naming_its_states(monkeypatch: pytest.MonkeyPatch, db: Path,
                                                    g1_model: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, bom = g1_model
    script = [_state(sizing, bom, 4.0 + 0.1 * i, None, builds=True, pod_m=0.15 + 0.01 * (i % 2))
              for i in range(MAX_BUILT_PASSES)]
    _scripted(monkeypatch, script)
    with pytest.raises(SizingDivergenceError, match=f"did not settle in {MAX_BUILT_PASSES} passes") as exc:
        closure._close(_inputs(db))
    assert "pass 1: 4.000 kg, kit yes" in str(exc.value) and f"pass {MAX_BUILT_PASSES}:" in str(exc.value)


# ------------------------------------------------------------------------------------------ entry points ---
def test_evaluate_returns_failure_not_exception_and_caches(db: Path) -> None:
    assert not evaluate(REQ_FAILED, A, {}, db).closes  # a design error is a failed Evaluation, never raised
    refusing_req = G1_KIT_REFUSED  # its kit refuses: no kit, never a KitUnavailable (Task 7: g1_kit now builds one)
    first = evaluate(refusing_req, A, {}, db, S)  # K-73: the kit closure on the given settings
    hits = size_as_built.cache_info().hits
    second = evaluate(refusing_req, A, {}, db, S)
    assert first == second and first.mtow_kg is not None and size_as_built.cache_info().hits >= hits + 1


def test_entry_points_agree_on_mtow(db: Path, tmp_path: Path) -> None:
    run = pipeline.run_design(G1_ELECTRIC_FW, tmp_path / "out", db, with_aero_cad=False, with_sitl=False)
    ctx = nodes.AgentContext(llm=None, outputs_root=tmp_path, db_path=db, with_aero_cad=False, with_sitl=False)
    state = {"requirements": G1_ELECTRIC_FW, "out_dir": str(tmp_path)}
    update = nodes.run_sizing(state, ctx)  # type: ignore[arg-type]
    evaluated = evaluate(G1_ELECTRIC_FW, A, {}, db, S)
    assert run.sizing.mtow_kg == update["sizing_results"].mtow_kg == evaluated.mtow_kg
    # Task 13b (E4): on its flat pod g1 settles on its kit at the default knobs, which every entry point uses here
    assert run.sizing.structure_source == "kit"


# ---------------------------------------------------------------------- Task 14 fix round (M4, M5) ---
def test_the_cache_returns_a_copy(g1_closed: ClosedDesign, db: Path) -> None:
    first = size_as_built(G1_ELECTRIC_FW, DEFAULT_ROOT, A, S, db)
    first.sizing.empty_mass_breakdown["wing"] = 99.0  # a caller mutating its result must not reach the cache
    again = size_as_built(G1_ELECTRIC_FW, DEFAULT_ROOT, A, S, db)
    assert again.sizing is not first.sizing and again.sizing.empty_mass_breakdown["wing"] != 99.0
    assert again.sizing.empty_mass_breakdown == g1_closed.sizing.empty_mass_breakdown


def test_the_cache_key_reads_the_catalogue_version_in_the_db_file(db: Path, tmp_path: Path) -> None:
    import shutil
    import sqlite3

    other = tmp_path / "other.db"
    shutil.copy(db, other)
    with sqlite3.connect(other) as conn:
        conn.execute("PRAGMA user_version = 12345")
    inputs = closure._Inputs(G1_ELECTRIC_FW, {}, A, S, other)
    assert '"catalog_version": 12345' in closure._cache_key(inputs)


def test_a_kit_only_cycle_stops_early_and_resolves(monkeypatch: pytest.MonkeyPatch, db: Path,
                                                   g1_model: tuple[SizingOutput, SelectedBOM]) -> None:
    """M5: a pod (or pack) alternation among kit-yes states repeats a state; the loop stops there (K-57)."""
    sizing, bom = g1_model
    kit = BuiltMass({"wing": 1.0}, PodShape.round_pod(0.15, 0.9), 0.13)
    a = _state(sizing, bom, 4.0, kit, builds=True, pod_m=0.16)
    b = _state(sizing, bom, 4.2, a.next_built, builds=True, pod_m=0.15)
    calls = _scripted(monkeypatch, [a, b, a, b, a, b, a, b])
    resolved = closure._close(_inputs(db))
    assert len(calls) == 3 and resolved.passes == 3 and resolved.built is not None
    assert any(n.startswith("kit-only cycle resolved to the kit") for n in resolved.notes)


# ------------------------------------------------------------- later-queue Task 12: the kit-structure model ---
def _first_pass(db: Path, req: OperationalRequirements, knobs: Optional[dict[str, float]] = None) -> ClosureState:
    return closure._pass(closure._Inputs(req, knobs or {}, A, S, db), None, None)


def _counting_sizer(monkeypatch: pytest.MonkeyPatch, group: Optional[int] = None) -> list[bool]:
    """Wrap the closure's `size_aircraft`, recording whether each call was on the kit-structure model; with `group`,
    a kit-model sizing is reported in that DoD group."""
    calls: list[bool] = []
    real = closure.size_aircraft

    def sizer(*args: object, **kwargs: object) -> SizingOutput:
        on_kit = len(args) > 4 and args[4] is not None
        calls.append(on_kit)
        sizing = real(*args, **kwargs)  # type: ignore[arg-type]
        return sizing.model_copy(update={"dod_group": group}) if on_kit and group is not None else sizing

    monkeypatch.setattr(closure, "size_aircraft", sizer)
    return calls


# Gust-flutter Task 17: under the full V_C wing gust (Task 6) g1_epp_hand does not size; it is built at its gust
# rating (decision A), as the critic builds it (notes, Task 10: 9.1 m/s; Task 17: 9.0 m/s)
EPP_RATED: dict[str, float] = rated(G1_EPP_HAND_GUST_RATING_MS)


@pytest.fixture(scope="module")
def epp_closed(db: Path) -> ClosedDesign:
    return size_as_built(G1_EPP_HAND, EPP_RATED, A, S, db)


def test_first_pass_resizes_kit_designs_on_the_kit_structure_model(db: Path, epp_closed: ClosedDesign) -> None:
    first = _first_pass(db, G1_EPP_HAND, EPP_RATED)
    assert first.kit_model_pod_m is not None and first.sized_on is None
    assert first.sizing.empty_mass_breakdown["glue_hardware"] > 0.0
    assert first.kit_model_pod_m > size_aircraft(G1_EPP_HAND, EPP_RATED).fuselage_diameter_m
    assert first.anchor_m == closure._anchor_m(*_model(db, G1_EPP_HAND, EPP_RATED))  # the plain state's anchor
    assert epp_closed.notes[0].startswith("structure: kit built at the default wing station")
    assert epp_closed.notes[0].endswith(closure.kit_model_note(first.kit_model_pod_m))


def test_built_up_kits_skip_the_kit_structure_resize(monkeypatch: pytest.MonkeyPatch, db: Path) -> None:
    """Ruling L-13: the kit-structure model covers EPP designs only; a built-up kit is sized once, as before."""
    calls = _counting_sizer(monkeypatch)
    first = _first_pass(db, G1_ELECTRIC_FW)
    assert calls == [False] and first.kit_model_pod_m is None
    assert "glue_hardware" not in first.sizing.empty_mass_breakdown


def test_group3_designs_skip_the_kit_structure_resize(monkeypatch: pytest.MonkeyPatch, db: Path) -> None:
    calls = _counting_sizer(monkeypatch)
    first = _first_pass(db, G3_HYBRID_VTOL)
    assert calls == [False] and first.kit_model_pod_m is None
    assert first.sizing.mtow_kg == size_aircraft(G3_HYBRID_VTOL).mtow_kg


def test_kit_model_resize_past_group2_keeps_the_plain_state(monkeypatch: pytest.MonkeyPatch, db: Path) -> None:
    """Review Focus 2: a kit-model sizing past the kit's groups is dropped; the plain state stands."""
    calls = _counting_sizer(monkeypatch, group=3)
    first = _first_pass(db, G1_EPP_HAND, EPP_RATED)
    assert calls == [False, True] and first.kit_model_pod_m is None
    assert first.sizing.mtow_kg == size_aircraft(G1_EPP_HAND, EPP_RATED).mtow_kg
    assert "glue_hardware" not in first.sizing.empty_mass_breakdown


def test_a_kit_model_divergence_raises(db: Path) -> None:
    """Ruling L-13: a kit-structure sizing that does not close raises; the plain state never hides it (the Raptor
    mission, which does not close on the kit's real masses: later-queue findings A)."""
    with pytest.raises(SizingDivergenceError):
        _first_pass(db, RAPTOR_EPP_HAND)
