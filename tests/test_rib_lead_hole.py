"""Important 1 (coordinator, 2026-12-26): a rib too thin for the aileron lead's plug takes the 4 mm bare-wire hole on
any pod, and a rib that cannot take even that is a wing fault no pod cures: the pod search does not grow for it."""
import pytest

pytest.importorskip("build123d")

from src.tools.fabrication import control_servos, kit_pod, wing_parts  # noqa: E402
from src.tools.fabrication.kit_gate import PodRefusal  # noqa: E402
from src.tools.fabrication.refusals import KitUnavailable  # noqa: E402
from src.tools.fabrication.rib_outline import Hole  # noqa: E402
from src.tools.fabrication.surface_holes import LEAD_HOLE_M  # noqa: E402


def _thin(monkeypatch, room_m: float) -> None:
    def placed(profile, section, chord, fractions, diameter_m, others, label):
        if diameter_m > room_m:
            raise KitUnavailable(f"no room for a {diameter_m * 1e3:.1f} mm hole in rib {label}")
        return Hole(0.0, 0.0, diameter_m)
    monkeypatch.setattr(wing_parts, "placed_hole", placed)


def test_a_thin_rib_on_a_round_pod_takes_the_bare_wire_hole(monkeypatch) -> None:
    _thin(monkeypatch, 0.005)
    hole = wing_parts._lead_hole(None, None, 0.1, [], "WR-04")
    assert hole.diameter_m == LEAD_HOLE_M


def test_a_rib_with_no_room_even_for_bare_wire_is_a_wing_fault(monkeypatch) -> None:
    _thin(monkeypatch, 0.003)
    with pytest.raises(KitUnavailable) as refused:
        wing_parts._lead_hole(None, None, 0.1, [], "WR-04")
    assert refused.value.grows is None and "wing rib" in str(refused.value)


def test_the_pod_search_does_not_grow_for_a_fault_no_pod_cures(monkeypatch) -> None:
    asked = []

    def refusal(sizing, bom, pod, settings, fit_overwrap=True):
        asked.append(pod)
        return PodRefusal("no room in rib WR-04 (a wing rib: no pod cures it)", None)
    monkeypatch.setattr(kit_pod, "pod_refusal", refusal)
    monkeypatch.setattr(kit_pod, "round_pod_for", lambda sizing, bom, m: m)
    assert kit_pod._kit_gate_diameter_m(None, None, 0.12, 0.2, None) == 0.12
    assert len(asked) == 1


def test_the_sheet_says_how_to_thread_bare_wires() -> None:
    words = control_servos.thin_rib_words(["WR-04", "WL-04"])
    assert "4 mm hole in WR-04, WL-04" in words and "take the pins out of its plug" in words


def test_a_kit_without_room_for_its_avionics_bay_says_what_room_it_lacks() -> None:
    """Round 3, item 5: a plain finding naming the bay, its size and the room found beside the battery (the kit's
    refusal since Task 13i, item 4)."""
    from src.tools.fabrication import closure_kit
    words = closure_kit.no_bay_note((0.080, 0.060, 0.040), 0.031, 0.012, 0.004)
    for said in ("Do not build this kit as drawn", "avionics bay", "80 x 60 x 40 mm", "31 mm behind the battery",
                 "12 mm ahead of it to the next packed component (structure not counted)", "needs 88 mm",
                 "no place passed the kit's fit", "pod branch"):
        assert said in words
    assert "free" not in words  # fix round 4: the room counts packed components only
