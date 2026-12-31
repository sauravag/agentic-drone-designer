"""Task 16 (the user's decision of 2026-12-29: round kits are off the table): no laser-cut kit is built on a round pod.
`build_kit` and the kit gate refuse every round pod with one typed refusal, whose reason is `pod_pass`'s sentence, and
a round design closes once, on the model estimate, with that refusal."""

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.aero_cad.layout import layout_from_sizing
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.kit_gate import kit_refusal_cause
from src.tools.fabrication.round_pod_kit import NO_ROUND_KIT, ROUND_POD_CAUSE, RoundPodKitRefusal
from src.tools.sizing.pod_pass import ROUND_FOR_BELLY, round_pod_reason, round_pod_reason_for
from src.tools.sizing.pod_record import sized_pod
from src.tools.sizing.topology import GROUP1_UPPER_KG
from tests.reference_designs import G1_HAND_LAUNCH, saved_kit_design
from tests.test_hand_launched_flat_pod import BUILT_UP_PUSHER

# Since the owner's decision of 2026-12-31 the hand-launched EPP pusher (g1_epp_hand) is flat: test_hand_launched_flat_pod
HAND = ("it lands on its belly, and a flat pod that lands on its belly is made only for a pusher with its propeller at "
        "the end of the tail boom and an EPP wing")


def test_the_reason_for_a_hand_launched_round_pod_promises_no_foam_pod() -> None:
    assert ROUND_FOR_BELLY == HAND
    assert round_pod_reason(G1_HAND_LAUNCH) == round_pod_reason(BUILT_UP_PUSHER) == HAND
    assert "foam" not in HAND


@pytest.mark.parametrize(("launch", "inside", "mtow", "words"), [
    ("hand", False, 3.0, "lands on its belly"), ("vertical", False, 3.0, "lift booms"),
    ("runway", True, 3.0, "rides inside"), ("runway", False, GROUP1_UPPER_KG + 1.0, "past Group 1"),
    ("runway", False, 3.0, None)])
def test_one_source_gives_why_a_pod_is_round(launch: str, inside: bool, mtow: float, words: str) -> None:
    reason = round_pod_reason_for(launch, "pod_boom_tractor", "built_up", inside, mtow)
    assert reason is None if words is None else words in reason


def test_build_kit_refuses_a_round_pod_before_any_geometry_with_the_plain_reason() -> None:
    # Arrange: saved g1_hand, a hand-launched design on a round pod; no airfoil and no parts are given, so any kit
    # geometry would fail first
    _, sizing, _ = saved_kit_design("g1_hand")
    layout = layout_from_sizing(sizing)
    assert layout.pod.is_round
    # Act
    with pytest.raises(RoundPodKitRefusal) as refused:
        build_kit(sizing, layout, None, (), DEFAULT_FABRICATION)  # type: ignore[arg-type]
    # Assert
    assert refused.value.cause == ROUND_POD_CAUSE and refused.value.grows is None
    assert str(refused.value) == f"{NO_ROUND_KIT} The pod is round because {HAND}."


def test_the_kit_gate_refuses_a_round_pod_with_its_cause() -> None:
    _, sizing, bom = saved_kit_design("g1_hand")
    assert kit_refusal_cause(sizing, bom, sized_pod(sizing), DEFAULT_FABRICATION) == ROUND_POD_CAUSE


@pytest.mark.parametrize("req", [BUILT_UP_PUSHER, G1_HAND_LAUNCH], ids=["built_up_pusher", "g1_hand"])
def test_a_round_design_closes_once_on_the_model_estimate_with_the_refusal(req, tmp_path) -> None:
    """The hand-launched round designs (the nose tractor g1_hand, and the pusher with a built-up wing) through the
    app's own closure: round, so no kit pass, no kit-model re-size, no kit / no-kit cycle, and the round-pod
    refusal."""
    from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
    from src.tools.as_built.closure import MODEL_ESTIMATE, size_as_built
    from src.tools.database.seed_data import seed_database
    # Act
    closed = size_as_built(req, None, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION,
                           seed_database(tmp_path / "c.db"))
    # Assert
    assert closed.built is None and closed.sizing.structure_source == MODEL_ESTIMATE
    assert closed.passes == 1 and closed.refusal == f"{NO_ROUND_KIT} The pod is round because {HAND}."
    assert closed.notes[0].startswith(f"structure: {MODEL_ESTIMATE} (no kit: {NO_ROUND_KIT}")
    assert "kit-model re-size" not in closed.notes[0]
    assert not any("cycle" in note or "not ready" in note for note in closed.notes)
