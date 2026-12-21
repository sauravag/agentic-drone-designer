"""User rulings 2026-12-21 (g1_vtail and g1 end not converged; report them honestly, no new logic): the as-built
agreement's failure text names the real reasons in words a user can act on, with the run's own figures.

- g1_vtail: the CAD re-run built a wider pod than the one its re-size flew (180.9 vs 165.1 mm), and the one CAD re-run
  allowed (K-61) was used, so nothing re-sizes on that pod.
- g1: a cycle-resolved kit is sized on the model's structure breakdown, not on its own kit (K-57), and its as-built
  mass breaks the stall-speed limit; the stall text says what the user can change, as the hand-launch text does."""
import ast
import inspect

import pytest

from src.tools.as_built import agreement as agreement_module, limits
from src.tools.as_built.agreement import as_built_agreement
from src.tools.as_built.closure import CYCLE_RESOLVED_KIT_SOURCE, MAX_CAD_RERUNS
from tests.as_built_fixtures import cad, kit_sizing, sized_on
from tests.matched_design import matched_g1
from tests.reference_designs import G1_ELECTRIC_FW

SIZED_POD_M = 0.1651  # the pod the re-size flew (g1_vtail's run, diag-logs/runs/fix_g1_vtail)
CAD_POD_M = (0.1809, 0.8704)  # the pod the re-run CAD built there
GAP = 1.031  # built / sized, outside the ±3 % tolerance


def _wider_pod_cad(sizing, reruns: int):
    return cad(sizing.mtow_kg * GAP, built_pod_m=CAD_POD_M, fuselage_diameter_m=CAD_POD_M[0], cad_reruns=reruns)


def test_a_kit_whose_cad_pod_grew_past_the_sized_pod_says_so_and_that_the_rerun_was_used() -> None:
    sizing = kit_sizing(3.963).model_copy(update={"built_pod_diameter_m": SIZED_POD_M})
    agreement = as_built_agreement(sizing, _wider_pod_cad(sizing, MAX_CAD_RERUNS), G1_ELECTRIC_FW, matched_g1()[1])
    assert not agreement.within
    assert "the CAD built a 180.9 mm pod, wider than the 165.1 mm pod sizing flew" in agreement.detail
    assert "the one CAD re-run allowed has been used, so nothing re-sizes on that pod" in agreement.detail


def test_without_a_rerun_the_pod_clause_does_not_claim_one() -> None:
    sizing = kit_sizing(3.963).model_copy(update={"built_pod_diameter_m": SIZED_POD_M})
    detail = as_built_agreement(sizing, _wider_pod_cad(sizing, 0), G1_ELECTRIC_FW, matched_g1()[1]).detail
    assert "wider than the 165.1 mm pod sizing flew" in detail and "re-run" not in detail


def test_a_kit_inside_the_tolerance_has_no_pod_clause() -> None:
    sizing = kit_sizing(3.963).model_copy(update={"built_pod_diameter_m": SIZED_POD_M})
    within = cad(sizing.mtow_kg * 1.01, built_pod_m=CAD_POD_M, cad_reruns=MAX_CAD_RERUNS)
    assert "wider than" not in as_built_agreement(sizing, within, G1_ELECTRIC_FW, matched_g1()[1]).detail


def test_a_cycle_resolved_kit_says_it_is_sized_on_the_model_breakdown() -> None:
    sizing = sized_on(3.181, CYCLE_RESOLVED_KIT_SOURCE)
    detail = as_built_agreement(sizing, cad(3.181 * GAP), G1_ELECTRIC_FW, matched_g1()[1]).detail
    assert "sized on the model's structure breakdown, not on its own kit" in detail


def test_a_stall_limit_breach_says_why_and_what_to_change() -> None:
    sizing = matched_g1()[0]
    stall = sizing.v_stall_takeoff_ms or sizing.v_stall_ms
    req = G1_ELECTRIC_FW.model_copy(update={"max_stall_speed_ms": stall})  # sized on its cap, as g1 is
    text = limits._stall(req, sizing, sizing.mtow_kg * GAP)
    assert text is not None and text.startswith("the as-built aircraft is heavier than sized: the wing stalls at ")
    assert f"above the {stall:.2f} m/s stall-speed limit" in text
    assert "give it a bigger wing or a lighter payload, or allow a higher stall speed" in text


@pytest.mark.parametrize("ratio", [1.0, 0.99])
def test_no_stall_text_at_or_under_the_sized_mass(ratio: float) -> None:
    sizing = matched_g1()[0]
    req = G1_ELECTRIC_FW.model_copy(update={"max_stall_speed_ms": sizing.v_stall_takeoff_ms or sizing.v_stall_ms})
    assert limits._stall(req, sizing, sizing.mtow_kg * ratio) is None


def test_the_rerun_clause_counts_from_max_cad_reruns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Review minor 2: the used-re-run words follow MAX_CAD_RERUNS, so they cannot go stale."""
    monkeypatch.setattr(agreement_module, "MAX_CAD_RERUNS", 2)
    sizing = kit_sizing(3.963).model_copy(update={"built_pod_diameter_m": SIZED_POD_M})
    detail = as_built_agreement(sizing, _wider_pod_cad(sizing, 2), G1_ELECTRIC_FW, matched_g1()[1]).detail
    assert "all 2 CAD re-runs allowed have been used, so nothing re-sizes on that pod" in detail
    assert "the one CAD re-run" not in detail


def test_the_agreement_takes_mm_per_m_from_the_units_module() -> None:
    """Review minor 3: one definition of the unit constant (src.units), not a local copy."""
    tree = ast.parse(inspect.getsource(agreement_module))
    assigned = {target.id for node in ast.walk(tree) if isinstance(node, (ast.Assign, ast.AnnAssign))
                for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
                if isinstance(target, ast.Name)}
    assert "MM_PER_M" not in assigned
