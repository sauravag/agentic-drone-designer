"""A tail fault is reported as itself, not hidden behind a thin-web refusal, and no pod is grown for what no pod cures
(rb-faults review I1, 2026-12-29)."""

import dataclasses

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.fabrication import build_kit as bk  # noqa: E402
from src.tools.fabrication.kit import KitPart  # noqa: E402
from src.tools.fabrication.rib_outline import rect_face  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable  # noqa: E402
from tests.pod_fixtures import S, flat_kit  # noqa: E402


def test_a_tail_without_its_pin_is_reported_as_such_through_build_kit(monkeypatch):
    """g1 built with its tailplane pin TP-H left out: the kit is built and says the panels have no pin; the thin webs
    beside the pin's holes (covered on g1 by the pin's own row) do not refuse it first."""
    built = flat_kit("g1")
    joined = bk.tail_joint.joined_rods

    def without_pin(*args, **kwargs):
        return tuple(rod for rod in joined(*args, **kwargs) if rod.label != "TP-H")
    monkeypatch.setattr(bk.tail_joint, "joined_rods", without_pin)
    kit = bk.build_kit(built.sizing, built.layout, load_airfoil(built.layout.airfoil), built.components, S)
    assert kit.tail is not None and "no pin behind the spar" in (kit.tail.fault or "")
    assert kit.side_plates is not None and not kit.side_plates.is_ready


@pytest.mark.parametrize("family, grows", [("rib", None), ("bulkhead", "width")])
def test_a_thin_web_asks_a_wider_pod_only_where_the_pod_sizes_the_part(g1_kit, family, grows):
    """A web too thin in a part the pod does not size is cured by no pod (as `WingRibRefusal`); in a firewall, a former
    or the crutch, which the pod's width sizes, a wider pod is asked for (review N2)."""
    from src.tools.fabrication.kit_webs import check_webs  # noqa: PLC0415

    face = rect_face(0.0, 0.0, 0.040, 0.040).cut(rect_face(0.033, 0.020, 0.039, 0.024))
    kit = dataclasses.replace(g1_kit, parts=(KitPart("T-3", family, face.faces()[0], bd.Location()),),
                              web_covers=())
    with pytest.raises(KitUnavailable) as refusal:
        check_webs(kit)
    assert refusal.value.grows == grows


def test_a_tail_panel_without_a_tip_rib_asks_no_pod_to_grow():
    from src.tools.fabrication.tail_rib_rule import check_ribbed  # noqa: PLC0415

    with pytest.raises(KitUnavailable) as refusal:
        check_ribbed("HR", (0.0125, 0.0759, 0.1393), 0.1975, 0.0015, is_centred=True)
    assert refusal.value.grows is None
