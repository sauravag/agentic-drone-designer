"""Kit-fix final review minors (M3, M4, M7, M8, M9) and the Task 17 re-review's empty-reason guard. M1 is
tests/test_payload_booking.py, M2 tests/test_ui.py, M5 tests/test_as_built_gate.py, M6 tests/test_explorer_kit_basis.py.
"""

import ast
import inspect
import re
from pathlib import Path
from typing import Final

from src import pipeline
from src.agent import explorer, report
from src.agent.evaluator import Evaluation
from src.tools.as_built import closure, closure_notes
from src.tools.fabrication import build_kit, load_case_basis
from src.tools.fabrication.kit_export import BOLT_STRENGTH_NOTE
from src.tools.sizing.pack_loop import SIZING_BUDGET

SRC: Final[Path] = Path(__file__).resolve().parents[1] / "src"
RULING_ID: Final[re.Pattern[str]] = re.compile(r"\bK-?\d+\b")
# Sites that ask whether a design gets a kit (spec 5.6 names them for the future cap change)
KIT_CAP_SITES: Final[tuple[str, ...]] = ("tools/fabrication/kit_pod.py", "tools/fabrication/build_kit.py",
                                         "tools/aero_cad/build.py", "tools/aero_cad/cad_packer.py")


# ------------------------------------------------------------------------------------------------- M3 ---
def test_user_facing_texts_carry_no_ruling_ids() -> None:
    texts = [closure.CAD_CAP_FLAG, closure.CYCLE_SKIP_FLAG, closure.margin_note(4.0), report.TAIL_GUST_NOTE,
             BOLT_STRENGTH_NOTE, closure.CAD_KEPT_FLAG, closure.CAD_FAILED_FLAG]
    assert not [t for t in texts if RULING_ID.search(t)]


# ------------------------------------------------------------------------------------------------- M4 ---
def test_the_closure_states_its_whole_sizing_budget() -> None:
    whole = (closure.MAX_BUILT_PASSES + closure.MAX_CAD_RERUNS) * SIZING_BUDGET
    assert f"= {whole} sizings" in closure.budget_note() and f"x {SIZING_BUDGET} sizings each" in closure.budget_note()
    assert "budget_note(" in inspect.getsource(closure._structure_note)


def test_the_round_budget_counts_no_kit_model_resize() -> None:
    """Task 16 (2026-12-29): the kit-structure model went with the round kit, so an EPP design no longer gets a kit-model
    re-size: a round design's whole budget is (12 + 1) x 156 = 2028 sizings, whatever its wing."""
    assert not hasattr(closure, "KIT_MODEL_RESIZES")
    assert closure.budget_note() == (
        f"closure budget (12 closure passes + 1 CAD re-size) x {SIZING_BUDGET} sizings each = 2028 sizings")


def test_the_structure_note_states_the_budget_of_its_pod() -> None:
    """The note's budget follows the pod, not the wing material any more (the EPP kit-model re-size went with the
    round kit, Task 16): a round pod's is the plain budget for an EPP and a built-up wing alike."""
    from types import SimpleNamespace

    from src.schemas.requirements import BUILT_UP_WING, EPP_WING

    def note(wing_material: str) -> str:
        sizing = SimpleNamespace(wing_material=wing_material, pod=None, fuselage_diameter_m=0.1, fuselage_length_m=0.7)
        state = SimpleNamespace(sizing=sizing, refusal="test", pod_cap_m=None)  # a round pod's budget
        return closure._structure_note(state, None, 3)  # type: ignore[arg-type]

    assert note(EPP_WING).endswith(f"; {closure.budget_note()}")
    assert note(BUILT_UP_WING).endswith(f"; {closure.budget_note()}")
    assert note(EPP_WING).endswith("= 2028 sizings")


def test_the_closure_pass_cap_is_twelve_with_its_reason() -> None:
    """Ruling L-14: the cap is 12 closure passes (a monotone, shrinking sequence still settling: g1_epp_hand on the
    kit-structure model), and the budget note states it."""
    assert closure.MAX_BUILT_PASSES == 12
    assert "(12 closure passes + 1 CAD re-size)" in closure.budget_note()
    # the cap and its reason moved to closure_notes with the budget (review 13p-b M5)
    assert "a monotone, shrinking sequence still settling" in inspect.getsource(closure_notes)


# ------------------------------------------------------------------------------------------------- M7 ---
def test_basis_texts_do_not_describe_checks_the_skipped_tasks_never_built() -> None:
    for text in (load_case_basis.LANDING_SINK_RATE_FLOOR_MS_BASIS, load_case_basis.ENVELOPE_SPEED_BASIS,
                 load_case_basis.BATTERY_STRAP_ALLOW_N_BASIS, load_case_basis.GEAR_STROKE_M_BASIS):
        assert "(Task 9)" not in text and "(Task 10)" not in text
    assert "no check uses it" in load_case_basis.ENVELOPE_SPEED_BASIS
    readme = (Path(__file__).parent / "data" / "kit_designs" / "README.txt").read_text().splitlines()[0]
    assert "still build" not in readme


# ------------------------------------------------------------------------------------------------- M8 ---
def test_every_kit_cap_site_calls_the_one_predicate() -> None:
    for site in KIT_CAP_SITES:
        source = (SRC / site).read_text()
        # the flat pod search asks on its design's sizing (`kit_eligible(design.sizing)`, `self.sizing`)
        assert re.search(r"kit_eligible\((\w+\.)?sizing\)", source), site
        assert not re.search(r"dod_group\s*[<>]=?\s*MAX_DOD_GROUP", source), site
    assert build_kit.kit_covers_group(2) and not build_kit.kit_covers_group(3)


# ------------------------------------------------------------------------------------------------- M9 ---
def test_dead_and_duplicated_code_is_gone() -> None:
    assert not hasattr(closure, "_settled")
    restore_calls = [n for n in ast.walk(ast.parse(inspect.getsource(pipeline)))
                     if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_restore"]
    assert len(restore_calls) == 1  # one restore block (`_restored`) for keep-first and restore-before-raise
    defined = [p for p in SRC.rglob("*.py") if re.search(r"^(M_TO_MM|PERCENT): Final", p.read_text(), re.M)]
    changed = {"tools/as_built/closure.py", "agent/report.py", "tools/fabrication/pin_holes.py",
               "tools/fabrication/pin_station.py", "tools/as_built/agreement.py", "agent/evaluator.py"}
    assert not {str(p.relative_to(SRC)) for p in defined} & changed


# ------------------------------------------------------------------------- Task 17 re-review leftover ---
def test_an_empty_reason_does_not_leave_a_dangling_colon() -> None:
    empty = Evaluation(False, None, None, None, None, None, "")
    assert explorer._not_as_built(empty).reason == explorer.NOT_AS_BUILT_REASON
    named = Evaluation(False, None, None, None, None, None, "reserve 12 %")
    assert explorer._not_as_built(named).reason == f"{explorer.NOT_AS_BUILT_REASON}: reserve 12 %"
