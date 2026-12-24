"""What holds a flat pod's tail on its boom, checked on the kit as cut (pod and boom plan, Task 11c, fix round 1)."""

import dataclasses
from typing import Any, Final

import pytest

pytest.importorskip("build123d")

from src.tools.fabrication import flat_wing_box, kit_gate  # noqa: E402
from src.tools.fabrication.tubes import plate_loads  # noqa: E402
from tests.pod_fixtures import FlatKit, S, flat_kit  # noqa: E402

CASES: Final[tuple[str, ...]] = ("g1", "g1_vtail")
PANELS: Final[dict[str, tuple[str, ...]]] = {"g1": ("HR", "HL", "V"), "g1_vtail": ("VR", "VL")}


def test_a_kit_whose_tail_nobody_looked_at_is_not_ready() -> None:
    built = flat_kit("g1")
    bare = dataclasses.replace(built.kit, tail=None)
    report, _, _ = flat_wing_box._checked(bare, built.layout, *_box_inputs(built))
    assert not report.is_ready and flat_wing_box.UNSEEN_TAIL in str(report.fault)


def _box_inputs(built: FlatKit) -> tuple[Any, ...]:
    loads = plate_loads(built.sizing, S)
    chosen = flat_wing_box.choose_box(built.sizing, built.layout, built.kit.spar, built.components, S, loads)
    return chosen, built.components, loads, S


@pytest.mark.parametrize("case", CASES)
def test_a_tail_that_only_butts_on_the_boom_is_refused(case: str) -> None:
    kit = flat_kit(case).kit
    assert kit.tail is not None and kit.tail.fault is not None and kit.side_plates is not None
    assert "what holds its tail on the boom is too weak or loose" in kit.tail.fault
    for name in PANELS[case]:
        assert f"the spar TS-{name} ends" in kit.tail.fault
    assert kit.tail.fault in str(kit.side_plates.fault) and not kit.side_plates.is_ready
    assert kit_gate._not_ready(kit).grows is None
