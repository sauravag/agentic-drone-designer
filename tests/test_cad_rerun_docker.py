"""Kit-fix Task 17: the CAD re-run paths on the real OpenVSP/CAD pipeline (Docker only: skipped where openvsp is absent).

No reference triggers a CAD re-run at Step 3 (K-60 skips the cycle-resolved g1 and g1_epp_hand; g1_vtail and g1_hand
agree within CAD_RERUN_TOL), so each path is forced by perturbing one input, and everything else is the real pipeline
(`pipeline.closed_aero_cad`, the real closure, `size_from_cad` and real CAD runs):

- re-run kept: g1_vtail with its host built ledger lightened by FORCED_TRIGGER_FRACTION of MTOW, so the trigger fires;
  the re-size and the second CAD are real. Its final CAD also carries the K-66 end-to-end check: a real CAD ledger with
  the CAD's own gear, compared without the gear on both sides.
- keep-first (K-60): later-queue Tasks 14-15: g1_epp_hand (NightHawk2-UZ) needs no perturbation. Its first CAD
  balances at wing station 0.50 and its ledger triggers the re-run; the re-sized design balances at 0.55, where the
  spar overwrap does not fit between the wing-box plates, so the second CAD builds no kit and the first is kept
  (the accepted known result, L-20). Until Task 7 (K-36) this ran on g1 relabelled a plain kit, which re-entered its
  K-57 cycle; g1 now settles on its kit and its CAD agrees within CAD_RERUN_TOL.
- over the cap (K-71, which replaced K-62's keep-first): g1 (a plain kit), its host ledger lightened as above so the
  trigger fires, its CAD ledger inflated by FORCED_OVER_CAP_EXTRA_KG before the re-size, so the re-sized design is
  Group 3: it is reported without a kit and its second CAD is the shell model.
"""

import dataclasses
import hashlib
from pathlib import Path
from typing import Final, Mapping

import pytest

pytest.importorskip("openvsp")

from src import pipeline  # noqa: E402
from src.agent.critic import agreement_gate  # noqa: E402
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.schemas.requirements import OperationalRequirements  # noqa: E402
from src.tools.as_built.agreement import AGREEMENT_TOLERANCE, as_built_agreement  # noqa: E402
from src.tools.as_built.closure import (CAD_CAP_FLAG, CAD_KEPT_FLAG, CAD_RERUN_TOL, CYCLE_RESOLVED_KIT_SOURCE,  # noqa: E402
                                        AS_BUILT_LEDGER_SOURCE, GEAR_KEY, KIT_SOURCE, ClosedDesign,
                                        size_as_built)
from src.tools.database.matcher import check_mtow_convergence  # noqa: E402
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.sizing.built_mass import BuiltMass  # noqa: E402
from tests.reference_designs import CASES, DESIGN_KNOBS, LEVER_END_KNOBS  # noqa: E402

A = DEFAULT_ASSUMPTIONS
S = DEFAULT_FABRICATION
# Twice CAD_RERUN_TOL: g1_vtail's real CAD total sits +0.23 % from the host's (Task 15), so a 1 % lighter host ledger
# moves it past the 0.5 % trigger.
FORCED_TRIGGER_FRACTION: Final[float] = 2 * CAD_RERUN_TOL
TRIGGER_KEY: Final[str] = "wiring"
# A host probe of g1's ledger (Task 17): +20 kg on the fuselage re-sizes to 26.6 kg, +24 kg to 31.5 kg (Group 3);
# 24 kg keeps a margin of about 6.5 kg over the Group 2 line whatever the real CAD ledger adds.
FORCED_OVER_CAP_EXTRA_KG: Final[float] = 24.0
INFLATED_KEY: Final[str] = "fuselage"
GROUP2_REFUSAL_MARK: Final[str] = "Group 2 ends at 24.95 kg"
CAD_RERUN_NOTE_MARK: Final[str] = "CAD re-run:"
FIRST_CAD_MARK: Final[str] = "first-cad.txt"  # a file only the first CAD's folder holds
NO_KIT_MARK: Final[str] = "No laser kit"  # the second CAD's kit warning, quoted in the keep-first flag


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seed_database(tmp_path_factory.mktemp("db") / "catalog.db")


# Task 18 (coordinator ruling): under the V_C gust g1 builds its kit only at its capacity levers' end (root x1.06) and
# the EPP sizes only at its 9.0 m/s gust rating; their closures and re-sizes take those knobs.
CASE_KNOBS: dict[str, dict[str, float]] = {"g1": LEVER_END_KNOBS["g1"], "g1_epp_hand": DESIGN_KNOBS["g1_epp_hand"]}


def _closed(case: str, db: Path) -> ClosedDesign:
    return size_as_built(CASES[case], CASE_KNOBS.get(case), A, S, db)


def _resize(case: str, db: Path) -> pipeline.Resize:
    return pipeline.cad_resize(CASES[case], CASE_KNOBS.get(case), A, S, db)


def _lightened(closed: ClosedDesign) -> ClosedDesign:
    """`closed` with its host ledger's TRIGGER_KEY lighter by FORCED_TRIGGER_FRACTION of MTOW (the trigger only)."""
    built = closed.built
    assert built is not None
    shift = FORCED_TRIGGER_FRACTION * closed.sizing.mtow_kg
    items = {**built.items, TRIGGER_KEY: built.items[TRIGGER_KEY] - shift}
    return dataclasses.replace(closed, built=BuiltMass(items, built.pod_diameter_m, built.pod_length_m,
                                                       built.pod_anchor_m))


def _as_plain_kit(closed: ClosedDesign) -> ClosedDesign:
    """`closed` labelled a plain kit, so K-60's cycle skip does not stop the re-run. Later-queue Task 7 (K-36, L-2/L-8;
    found at Task 15): g1 now settles on its kit, so it may already carry the plain label."""
    assert closed.sizing.structure_source in (KIT_SOURCE, CYCLE_RESOLVED_KIT_SOURCE)
    return dataclasses.replace(closed, sizing=closed.sizing.model_copy(update={"structure_source": KIT_SOURCE}))


def _run(req: OperationalRequirements, closed: ClosedDesign, out_dir: Path,
         resize: pipeline.Resize) -> pipeline.AeroCad:
    out_dir.mkdir(parents=True)
    (out_dir / FIRST_CAD_MARK).write_text("written before the first CAD")
    return pipeline.closed_aero_cad(req, closed, out_dir, lambda _: None, S, resize)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def kept_rerun(db: Path, tmp_path_factory: pytest.TempPathFactory) -> tuple[ClosedDesign, pipeline.AeroCad, Path,
                                                                             list[str]]:
    """The forced, kept re-run, with the assembly STEP digest after each CAD run (review I2)."""
    req = CASES["g1_vtail"]
    # Task 18: g1_vtail closes cycle-resolved under the V_C gust (task18-logs/vtail-source-probe.log); relabelled a
    # plain kit (`_as_plain_kit`) so K-60's cycle skip does not stop the forced re-run
    host = _closed("g1_vtail", db)
    out_dir = tmp_path_factory.mktemp("kept") / "run"
    digests: list[str] = []
    real_cad = pipeline.run_aero_cad

    def recorded(*args, **kwargs):  # type: ignore[no-untyped-def]
        aero, cad = real_cad(*args, **kwargs)
        digests.append(_digest(Path(cad.assembly_step_path)))
        return aero, cad

    patch = pytest.MonkeyPatch()
    patch.setattr(pipeline, "run_aero_cad", recorded)
    try:
        outcome = _run(req, _lightened(_as_plain_kit(host)), out_dir, _resize("g1_vtail", db))
    finally:
        patch.undo()
    return host, outcome, out_dir, digests


def test_a_forced_rerun_is_kept_with_the_resized_design(kept_rerun) -> None:
    host, (closed, _, cad), out_dir, digests = kept_rerun

    assert cad.cad_reruns == 1 and cad.cad_rerun_flag is None
    # the second CAD's files are the ones in the run folder (the first CAD's assembly was replaced)
    assert len(digests) == 2 and digests[0] != digests[1]
    assert _digest(Path(cad.assembly_step_path)) == digests[1]
    assert cad.as_built_ledger is not None
    # Task 18: the re-sized g1_vtail closes cycle-resolved under the V_C gust, as its host closure does (task18-logs/
    # vtail-source-probe.log, docker2/test_cad_rerun_docker.log); was the plain kit label before the gust. Master
    # merge: g1_vtail on the NextVision Raptor (payload placement Task 11c) settles on its own kit under the gust (host
    # 3.7713 kg, merge-logs/probe-refs.log), and so does its re-size (merge-logs/docker2/test_cad_rerun_docker.log)
    assert closed.sizing.structure_source == "kit"
    assert closed.passes == host.passes + 1
    assert any(CAD_RERUN_NOTE_MARK in note for note in closed.notes)
    assert not pipeline._backup_path(out_dir).exists()


def test_the_gate_excludes_each_sides_own_gear_on_a_real_cad_ledger(kept_rerun) -> None:
    """K-66 end to end: the CAD's gear is its own (packed leg height), and the gate drops each side's own gear."""
    _, (closed, _, cad), _, _ = kept_rerun
    sizing_gear = closed.sizing.empty_mass_breakdown[GEAR_KEY]
    cad_gear = cad.as_built_ledger[GEAR_KEY]
    sized, built = closed.sizing.mtow_kg - sizing_gear, cad.as_built_mass_kg - cad_gear

    agreement = as_built_agreement(closed.sizing, cad, CASES["g1_vtail"], closed.bom)
    gate = agreement_gate(closed.sizing, cad, CASES["g1_vtail"], closed.bom)

    assert sizing_gear > 0.0 and cad_gear > 0.0
    assert f"{sized:.3f} vs {built:.3f} kg without the landing gear" in agreement.detail
    assert agreement.within == check_mtow_convergence(sized, built, AGREEMENT_TOLERANCE)
    assert gate.gated and gate.passed == (not agreement.blocks) and gate.detail == agreement.detail


def test_a_rerun_that_loses_the_kit_keeps_the_first_cad(db: Path, tmp_path: Path) -> None:
    req = CASES["g1_epp_hand"]
    # Task 18: at its 9.0 m/s rating the EPP closes cycle-resolved (docker2/test_cad_rerun_docker.log); relabelled a
    # plain kit (`_as_plain_kit`, which asserts it is a kit) so K-60's cycle skip does not stop the re-run
    first = _as_plain_kit(_closed("g1_epp_hand", db))
    assert first.sizing.structure_source == KIT_SOURCE
    out_dir = tmp_path / "run"

    closed, _, cad = _run(req, first, out_dir, _resize("g1_epp_hand", db))

    assert cad.cad_reruns == 1
    assert cad.cad_rerun_flag is not None and cad.cad_rerun_flag.startswith(CAD_KEPT_FLAG)
    assert NO_KIT_MARK in cad.cad_rerun_flag and GROUP2_REFUSAL_MARK not in cad.cad_rerun_flag  # review I2
    assert closed is first
    assert cad.as_built_ledger is not None  # the first CAD's kit
    assert (out_dir / FIRST_CAD_MARK).exists() and not pipeline._backup_path(out_dir).exists()


def test_a_forced_resize_past_the_group_2_line_reports_the_resized_design_without_a_kit(db: Path,
                                                                                       tmp_path: Path) -> None:
    """Final review I2 / K-71: past the Group 2 line the re-sized design is reported, with no kit (its second CAD
    is the shell model), and the flag says so."""
    req = CASES["g1"]
    first = _lightened(_as_plain_kit(_closed("g1", db)))  # g1's CAD agrees within CAD_RERUN_TOL: force the trigger
    real = _resize("g1", db)
    out_dir = tmp_path / "run"

    def inflated(ledger: Mapping[str, float], pod_m: tuple[float, float]) -> ClosedDesign:
        return real({**ledger, INFLATED_KEY: ledger[INFLATED_KEY] + FORCED_OVER_CAP_EXTRA_KG}, pod_m)

    closed, _, cad = _run(req, first, out_dir, inflated)

    assert cad.cad_reruns == 1
    assert cad.cad_rerun_flag is not None and cad.cad_rerun_flag.startswith(CAD_CAP_FLAG)
    assert GROUP2_REFUSAL_MARK in cad.cad_rerun_flag
    assert closed is not first and closed.sizing.dod_group == 3 and closed.built is None
    assert closed.sizing.structure_source == AS_BUILT_LEDGER_SOURCE  # re-review N1
    assert cad.as_built_ledger is None and not pipeline._backup_path(out_dir).exists()
