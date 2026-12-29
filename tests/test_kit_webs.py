"""Every hole and slot of every cut sheet keeps MIN_WEB_M of wood to the sheet's edge and to every other opening, unless
a strength row of the kit's own checks covers that web on its actual width and passes (rb-faults (c), ruling of
2026-12-29); and a tail root rib without the hole for its servo's lead is a fault, never silent."""

import dataclasses

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.tools.fabrication import tail_hold  # noqa: E402
from src.tools.fabrication.kit import KitPart  # noqa: E402
from src.tools.fabrication.rib_outline import Hole, circle_face, rect_face  # noqa: E402
from src.tools.fabrication.side_plate_tabs import TabCheck  # noqa: E402
from src.tools.fabrication.slider_mounts import MountReport  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable  # noqa: E402
from tests.pod_fixtures import flat_kit  # noqa: E402


def _sheet() -> KitPart:
    """By hand: a 40 mm square with two 4 mm slots 0.7 mm apart (x 10-14 and 14.7-20 mm), a slot 1.0 mm from the right
    edge (x 33-39 mm) and a 4 mm hole 8 mm from the top: two webs under 2 mm."""
    face = rect_face(0.0, 0.0, 0.040, 0.040).cut(rect_face(0.010, 0.010, 0.014, 0.014),
                                                 rect_face(0.0147, 0.010, 0.020, 0.014),
                                                 rect_face(0.033, 0.020, 0.039, 0.024),
                                                 circle_face(Hole(0.020, 0.030, 0.004)))
    return KitPart("T-1", "bulkhead", face.faces()[0], bd.Location())


def test_the_webs_under_the_minimum_by_hand():
    from src.tools.fabrication.kit_webs import thin_webs  # noqa: PLC0415

    found = sorted(thin_webs(_sheet()), key=lambda web: web.web_m)
    assert [round(web.web_m, 6) for web in found] == [0.0007, 0.001]
    assert found[1].between[1] == "the sheet's edge"


def test_a_thin_web_refuses_the_kit_naming_the_part_and_both_openings(g1_kit):
    from src.tools.fabrication.kit_webs import check_webs  # noqa: PLC0415

    kit = dataclasses.replace(g1_kit, parts=(_sheet(),), web_covers=())
    with pytest.raises(KitUnavailable, match=r"T-1: the opening at \(12\.0, 12\.0\) mm and the opening at "
                                             r"\(17\.[34], 12\.0\) mm leave 0\.70 mm of wood"):
        check_webs(kit)


def _edge_only() -> KitPart:
    face = rect_face(0.0, 0.0, 0.040, 0.040).cut(rect_face(0.033, 0.020, 0.039, 0.024))
    return KitPart("T-2", "bulkhead", face.faces()[0], bd.Location())


@pytest.mark.parametrize("cover_web_m, ratio, is_covered", [(0.001, 0.5, True), (0.0015, 0.5, False),
                                                             (0.001, 1.2, False)])
def test_a_web_is_covered_only_by_a_passing_row_on_its_actual_width(g1_kit, cover_web_m, ratio, is_covered):
    """The slot 1.0 mm from the edge, covered by a row computed on 1.0 mm that passes; not by one computed on a wider,
    nominal web, nor by one that fails."""
    from src.tools.fabrication.kit import WebCover  # noqa: PLC0415
    from src.tools.fabrication.kit_webs import uncovered  # noqa: PLC0415

    cover = WebCover("T-2", (0.036, 0.022), cover_web_m, "the test row", ratio)
    kit = dataclasses.replace(g1_kit, parts=(_edge_only(),), web_covers=(cover,),
                              tail=MountReport((TabCheck("the test row", ratio, "a case", 1.0),)))
    assert (uncovered(kit) == []) is is_covered


# ----------------------------------------------------------------------------------------------- g1 ---
def test_g1s_kit_has_no_uncovered_thin_web_and_says_where_one_is_covered(g1_kit):
    """g1: the only webs under 2 mm are beside the tailplane pin TP-H's hole in HR-RP (1.73 mm) and HR-01 (1.82 mm),
    which the tail-hold row "plywood beside TP-H sheared out" covers on its actual width; the sheet says so."""
    from src.tools.fabrication.kit_webs import covered, uncovered  # noqa: PLC0415

    assert uncovered(g1_kit) == []
    assert sorted(web.part for web, _ in covered(g1_kit)) == ["HR-01", "HR-RP"]
    line = next(n for n in g1_kit.notes if "under the 2 mm" in n)
    assert "HR-RP 1.73 mm" in line and "HR-01 1.82 mm" in line and "TP-H" in line


def test_the_pin_row_uses_the_web_as_cut(g1_kit, g1_kit_inputs):
    """The shear-out row's web is the least of the two as cut (HR-RP's 1.73 mm), not a nominal one."""
    from src.tools.fabrication.kit_webs import covered  # noqa: PLC0415

    webs = {web.part: web.web_m for web, _ in covered(g1_kit)}
    assert webs["HR-RP"] == pytest.approx(0.00173, abs=1e-5) and webs["HR-01"] == pytest.approx(0.00182, abs=1e-5)
    holds, _ = tail_hold.tail_holds(g1_kit, g1_kit_inputs[0], S)
    assert next(at for at in holds if at.name == "HR").web_m == pytest.approx(webs["HR-RP"], abs=2e-6)


# ------------------------------------------------------------------------------------------- the lead ---
def test_a_root_rib_without_its_lead_hole_is_a_fault():
    """HR-01 without its 4 mm hole: the servo in HR has no way out for its lead (the root rib closes the panel at the
    boom), so the kit says which rib and why, and is not to be built."""
    built = flat_kit("g1")
    rib = next(p for p in built.kit.parts if p.label == "HR-01")
    kept = [w for w in rib.outline.inner_wires() if abs(w.bounding_box().size.X - 0.004) > 1e-5]
    assert len(kept) == len(rib.outline.inner_wires()) - 1
    bare = dataclasses.replace(rib, outline=bd.Face(rib.outline.outer_wire(), kept))
    kit = dataclasses.replace(built.kit, parts=tuple(bare if p.label == "HR-01" else p for p in built.kit.parts))
    found = tail_hold.with_tail(kit, built.sizing, built.layout, built.components, S).tail
    assert found.fault is not None and "HR-01 has no hole for the lead of the servo in HR" in found.fault
