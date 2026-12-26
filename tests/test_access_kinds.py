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


# ------------------------------------------------------------------------------- fix round 2, item 1 ---
from src.schemas.fabrication import FabricationSettings  # noqa: E402
from src.tools.fabrication import closure_kit, joint_assembly  # noqa: E402
from src.tools.fabrication.flat_wing_box import cured_by  # noqa: E402
from src.tools.fabrication.kit_gate import PodRefusal  # noqa: E402
from src.tools.fabrication.kit_pod import KitPod  # noqa: E402

ORDER_FAULT = "Do not build this kit as drawn: CD-R1 cannot get to its place: NC-R is in the way"
REACH_FAULT = "Do not build this kit as drawn: a hand cannot reach the bolt of WM-R: the gap is"


def test_a_part_in_the_way_in_the_order_of_assembly_is_cured_by_no_pod() -> None:
    # Arrange: a scene in which NC-R stands in CD-R1's way in
    scene = SimpleNamespace(in_the_way=lambda label, by, others: "NC-R" if others else None, solids={})
    moves = [joint_assembly.Move("the nose cheek", ("NC-R",)),
             joint_assembly.Move("the cross-dowel", ("CD-R1",), (0.0, 0.0, 0.05))]
    # Act
    faults = joint_assembly.blocked(moves, scene, (), ())
    # Assert: an arrangement fault, which no wider pod cures
    assert faults == ("CD-R1 cannot get to its place: NC-R is in the way",)
    assert getattr(faults[0], "grows", "width") is None


def test_a_mount_fault_beside_a_stuck_part_stops_the_width_search() -> None:
    # the nose leg's clamp touching the firewall is an arrangement no pod cures, even with a reach fault beside it
    assert cured_by([AccessFault("a hand cannot reach the bolt", "width")],
                    "the nose leg's clamp touches the firewall") is None
    assert cured_by([AccessFault("a hand cannot reach the bolt", "width")], None) == "width"
    assert cured_by([AccessFault("no opening over the bolt", None)], None) is None


def _quick(monkeypatch, refusal: PodRefusal, cap_m: float = 0.15) -> list[str]:
    searched: list[str] = []
    monkeypatch.setattr(closure_kit, "pod_before_kit", lambda *a: KitPod(SimpleNamespace()))
    monkeypatch.setattr(closure_kit, "flat_width_cap_m", lambda *a: cap_m)
    monkeypatch.setattr(closure_kit, "_choice", lambda *a: (SimpleNamespace(kit="the kit", tube="the tube"), None,
                                                           None, False))
    monkeypatch.setattr(closure_kit, "not_ready", lambda kit: refusal)
    monkeypatch.setattr(closure_kit, "_searched", lambda *a: searched.append("searched") or "the search's")
    return searched


def test_a_fault_the_last_pass_could_not_cure_is_not_searched_again(monkeypatch) -> None:
    # Arrange: this pass's kit is refused for what refused the last pass's pod at the width cap (other numbers)
    now = f"{REACH_FAULT} 12.0 mm"
    searched = _quick(monkeypatch, PodRefusal(now, "width"))
    # Act
    found = closure_kit.flat_closure_kit(None, None, FabricationSettings(), 0.1, None,
                                         refused_before=f"{REACH_FAULT} 11.4 mm", cap_before_m=0.15)
    # Assert: no search; the kit is booked, not ready, with its reason, and the last search's cap carried on
    assert searched == [] and found.kit == "the kit" and found.refusal == now and found.search_cap_m == 0.15


def test_another_fault_is_searched(monkeypatch) -> None:
    searched = _quick(monkeypatch, PodRefusal(f"{REACH_FAULT} 12.0 mm", "width"))
    found = closure_kit.flat_closure_kit(None, None, FabricationSettings(), 0.1, None, refused_before=ORDER_FAULT,
                                         cap_before_m=0.15)
    assert searched == ["searched"] and found == "the search's"


def test_the_same_fault_is_searched_again_where_this_passs_width_cap_is_larger(monkeypatch) -> None:
    # Arrange: the same check refuses, but this pass's search may widen the pod further than the last one could
    searched = _quick(monkeypatch, PodRefusal(f"{REACH_FAULT} 12.0 mm", "width"), cap_m=0.16)
    # Act
    found = closure_kit.flat_closure_kit(None, None, FabricationSettings(), 0.1, None,
                                         refused_before=f"{REACH_FAULT} 11.4 mm", cap_before_m=0.15)
    # Assert: searched again (a cap 10 mm larger is past POD_DIAMETER_TOLERANCE_M)
    assert searched == ["searched"] and found == "the search's"


def test_the_same_fault_within_the_tolerance_of_the_last_cap_is_not_searched_again(monkeypatch) -> None:
    searched = _quick(monkeypatch, PodRefusal(f"{REACH_FAULT} 12.0 mm", "width"), cap_m=0.1503)
    found = closure_kit.flat_closure_kit(None, None, FabricationSettings(), 0.1, None,
                                         refused_before=f"{REACH_FAULT} 11.4 mm", cap_before_m=0.15)
    assert searched == [] and found.refusal == f"{REACH_FAULT} 12.0 mm"


def test_a_fault_with_no_cap_on_record_is_searched_again(monkeypatch) -> None:
    searched = _quick(monkeypatch, PodRefusal(f"{REACH_FAULT} 12.0 mm", "width"))
    found = closure_kit.flat_closure_kit(None, None, FabricationSettings(), 0.1, None,
                                         refused_before=f"{REACH_FAULT} 11.4 mm", cap_before_m=None)
    assert searched == ["searched"] and found == "the search's"


# --------------------------------------------------------------------------- Task 13b fix round 1, item 1 ---
MOUNT_FAULT = "Do not build or fly this kit: the nose leg's clamp touches MB-F"


def test_a_first_pass_fault_no_pod_cures_is_not_searched(monkeypatch) -> None:
    # Arrange: the first pass (nothing refused before) whose contents-pod kit has a mount fault: no pod cures it
    searched = _quick(monkeypatch, PodRefusal(MOUNT_FAULT, None))
    # Act
    found = closure_kit.flat_closure_kit(None, None, FabricationSettings(), 0.1, None)
    # Assert: booked as it is, not ready, without the pod search's kits
    assert searched == [] and found.kit == "the kit" and found.refusal == MOUNT_FAULT


def test_a_first_pass_fault_a_pod_may_cure_is_still_searched(monkeypatch) -> None:
    searched = _quick(monkeypatch, PodRefusal(f"{REACH_FAULT} 12.0 mm", "width"))
    assert closure_kit.flat_closure_kit(None, None, FabricationSettings(), 0.1, None) == "the search's"
    assert searched == ["searched"]
