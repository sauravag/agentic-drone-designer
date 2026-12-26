"""Faults no pod cures stop the pod search (review I2 of Task 13e, fix round 1).

`kit_gate.not_ready` turned every fault of a flat kit that was neither a mount's nor a weakness into a width refusal,
so "the wing bolt cannot be reached: no opening in the pod is over it" had the search build a kit at every width up to
REACH_GROWTH, every pass (g1_vtail: 237 s of 377). The access check says what a fault is: one that a wider pod may
cure (a hand or a key with too little room), or one that no pod cures (no opening over the bolt, a part in its way out).
"""

from types import SimpleNamespace

from src.tools.fabrication.joint_access import AccessFault
from src.tools.fabrication.kit_gate import not_ready
from src.tools.fabrication.side_plate_tabs import TabReport


def test_an_access_fault_is_a_sentence_with_its_kind() -> None:
    fault = AccessFault("the wing bolt of WM-R cannot be reached from outside: no opening in the pod is over it", None)
    assert fault.startswith("the wing bolt") and fault.grows is None
    assert "; ".join([fault, AccessFault("a hand", "width")]).endswith("a hand")
    assert AccessFault("a hand", "width").grows == "width"


def test_a_fault_no_pod_cures_stops_the_search() -> None:
    report = TabReport(None, "Do not build this kit as drawn: the wing bolt of WM-R cannot be reached", None, None)
    refused = not_ready(SimpleNamespace(side_plates=report))
    assert refused is not None and refused.grows is None


def test_a_fault_a_wider_pod_may_cure_is_still_searched() -> None:
    report = TabReport(None, "Do not build this kit as drawn: a hand cannot reach", None, "width")
    refused = not_ready(SimpleNamespace(side_plates=report))
    assert refused is not None and refused.grows == "width" and refused.most_growth is not None
