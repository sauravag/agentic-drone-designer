"""Task 8: nest kit parts on bed-sized sheets and write kerf-compensated DXF cut files.
Task 9: the build sheet, parts list and kit solids (`export_kit`, `kit_solids`)."""

import csv
import dataclasses
import math
import re
import time
from itertools import combinations

import build123d as bd
import ezdxf
import pytest
from ezdxf import bbox as dxf_bbox

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.build_kit import assert_unique_labels, build_kit
from src.tools.fabrication.kit import KitPart, KitUnavailable
from src.tools.fabrication import nesting
from src.tools.fabrication.kit_export import (
    PARTS_CSV_COLUMNS,
    build_sheet_text,
    carbon_solids,
    export_kit,
    kit_solids,
    ply_solids,
    write_sheets,
)
from src.tools.fabrication.kit_mass import kit_mass_items, kit_mass_kg, part_item
from src.tools.fabrication.nesting import MM_PER_M, Placement, kerf_outline, nest, placed_outline
from tests.cad_helpers import hole_diameters
from src.tools.fabrication.fuselage_parts import fuselage_parts
from src.tools.fabrication.tubes import PlateLoads
from src.tools.fabrication.wing_parts import wing_ribs
from tests.cad_helpers import _build, _placed

S = DEFAULT_FABRICATION
KERF_M = 0.00015
GAP_TOL_M = 1e-9
G2_NEST_BUDGET_S = 30.0
SLOT_W_M = 0.003


# ------------------------------------------------------------------------------------------- helpers ---
def plate_with_hole(width_m: float, height_m: float, hole_d: float) -> bd.Face:
    return (bd.Rectangle(width_m, height_m) - bd.Pos(width_m / 4, 0) * bd.Circle(hole_d / 2)).faces()[0]


def plate_with_slot(width_m: float, height_m: float, slot_w: float, slot_l: float) -> bd.Face:
    return (bd.Rectangle(width_m, height_m) - bd.Rectangle(slot_w, slot_l)).faces()[0]


def outer_width(face: bd.Face) -> float:
    return face.outer_wire().bounding_box().size.X


def _plate(label: str, w: float, h: float, quantity: int = 1, family: str = "plate") -> KitPart:
    return KitPart(label, family, bd.Rectangle(w, h).faces()[0], bd.Location(), quantity)


def _sheet_boxes(placements: tuple[Placement, ...], sheet: int) -> list[tuple[str, bd.BoundBox]]:
    return [(p.part.label, placed_outline(p, S.kerf_m).bounding_box()) for p in placements if p.sheet == sheet]


def _assert_on_bed_and_apart(placements: tuple[Placement, ...]) -> None:
    m = S.margin_m
    for sheet in sorted({p.sheet for p in placements}):
        boxes = _sheet_boxes(placements, sheet)
        for label, b in boxes:
            assert b.min.X >= m - GAP_TOL_M and b.min.Y >= m - GAP_TOL_M, label
            assert b.max.X <= S.bed_width_m - m + GAP_TOL_M, label
            assert b.max.Y <= S.bed_height_m - m + GAP_TOL_M, label
        for (la, a), (lb, b) in combinations(boxes, 2):
            gap_x = max(b.min.X - a.max.X, a.min.X - b.max.X)
            gap_y = max(b.min.Y - a.max.Y, a.min.Y - b.max.Y)
            assert max(gap_x, gap_y) >= m - GAP_TOL_M, (la, lb, sheet)


@pytest.fixture(scope="module")
def kit(kit_designs, g1_kit_inputs):
    return _build(kit_designs, g1_kit_inputs, "g1")


# Task 7: saved g2's kit refuses at WR-01 and no reference kit needs pin or socket bosses any more; the export checks
# that ran on g2's bossed D-box kit run on a D-box kit (the stand-in on g1's flat kit since Task 16; was saved
# g1_hand's round kit) plus the bosses its own parts code cuts when they are called for (bossed pin, socket shear over
# the plain plate's bearing limit). Task 16: on the flat kit the socket's boss is the fore tab's second sheet, WM-RT /
# WM-LT, which g1's kit carries itself (the round kit's WM-RD / WM-LD are not cut on a flat pod)
ALL_BOSS_LABELS = ("WM-RPD", "WM-LPD", "WR-PD", "WL-PD", "WM-RT", "WM-LT")
SOCKET_BOSS_SHEAR_FACTOR = 1.5  # x the plain plate's socket bearing capacity: the plates need socket bosses
# Task 16: at g1's own pin station (40 % chord, ahead of its M2.5 bolt at 47.5 %) a root boss crowds the nut plate and
# is refused (test_fabrication_structure::test_g1_pin_is_a_plain_rod_and_bossed_pins_cut_their_bosses); 35 % is the
# station nearest it where both bosses cut (probed on this kit, 2026-12-29: 20-30 % leave the plate no web, 50-70 %
# refuse the root doubler's edge distance)
BOSSED_PIN_CHORD_FRACTION = 0.35


@pytest.fixture(scope="module")
def bossed_kit(dbox_stand_in_designs, dbox_stand_in_kit_inputs):
    # D-box stand-in (Task 17, coordinator ruling): no reference wing needs a D-box under the V_C gust, so this D-box
    # kit is built with cad_helpers.DBOX_STAND_IN_SETTINGS; Task 16: on g1's flat kit (was saved g1_hand's round kit)
    layout, airfoil, spar, settings = dbox_stand_in_kit_inputs
    design = dbox_stand_in_designs
    kit = build_kit(design["g1"][0], layout, airfoil, _placed(design, "g1", layout), settings)
    assert kit.spar.dbox
    bossed = dataclasses.replace(spar, pin=dataclasses.replace(spar.pin, plate_boss=True, root_boss=True,
                                                               chord_fraction=BOSSED_PIN_CHORD_FRACTION))
    plain_bearing_n = settings.ply_bearing_allow_pa / settings.safety_factor * spar.socket.od_m * \
        settings.sheet_for("plate").thickness_m
    loads = PlateLoads(SOCKET_BOSS_SHEAR_FACTOR * plain_bearing_n, 0.0)
    cut = (*fuselage_parts(layout, bossed, (), settings, loads=loads), *wing_ribs(layout, airfoil, bossed, settings))
    own = {p.label for p in kit.parts}  # the kit's own loads may already call for socket bosses
    bosses = tuple(p for p in cut if p.label in ALL_BOSS_LABELS and p.label not in own)
    parts = (*kit.parts, *bosses)
    assert set(ALL_BOSS_LABELS) <= {p.label for p in parts}
    return dataclasses.replace(kit, spar=bossed, parts=parts)


# ------------------------------------------------------------------------------------------- nesting ---
def test_no_part_leaves_the_bed_or_overlaps(kit):
    sheets = nest(kit.parts, S)
    assert set(sheets) <= {s.name for s in S.sheets}
    for placements in sheets.values():
        _assert_on_bed_and_apart(placements)


def test_every_part_lands_on_the_sheet_of_its_family(kit):
    sheets = nest(kit.parts, S)
    for name, placements in sheets.items():
        assert all(S.sheet_for(p.part.family).name == name for p in placements)
    assert sum(len(v) for v in sheets.values()) == sum(p.quantity for p in kit.parts)


def test_bossed_dbox_kit_nests_without_overlap_quickly(bossed_kit):
    start = time.perf_counter()
    sheets = nest(bossed_kit.parts, S)
    elapsed = time.perf_counter() - start
    for placements in sheets.values():
        _assert_on_bed_and_apart(placements)
    assert sum(len(v) for v in sheets.values()) == sum(p.quantity for p in bossed_kit.parts)
    assert elapsed < G2_NEST_BUDGET_S


def test_rotation_used_when_only_90_degrees_fits():
    (placement,) = nest([_plate("BIG", 0.35, 0.55)], S)["Birch ply 3 mm"]
    assert placement.rotated
    box = placed_outline(placement, S.kerf_m).bounding_box()
    assert box.size.X == pytest.approx(0.55 + S.kerf_m) and box.size.Y == pytest.approx(0.35 + S.kerf_m)


def test_lower_height_orientation_chosen_when_both_fit():
    (tall,) = nest([_plate("TALL", 0.05, 0.30)], S)["Birch ply 3 mm"]
    (wide,) = nest([_plate("WIDE", 0.30, 0.05)], S)["Birch ply 3 mm"]
    assert tall.rotated and not wide.rotated


def test_part_too_big_for_the_bed_is_unavailable():
    with pytest.raises(KitUnavailable, match="HUGE"):
        nest([_plate("HUGE", 0.45, 0.45)], S)


def test_short_parts_fill_the_strip_beside_a_tall_part():
    parts = [_plate("TALL", 0.40, 0.30), _plate("S", 0.15, 0.10, quantity=3)]
    placements = nest(parts, S)["Birch ply 3 mm"]
    assert {p.sheet for p in placements} == {1}
    _assert_on_bed_and_apart(placements)


def test_g1_three_mm_parts_fit_two_sheets(kit):
    # Payload placement Phase A (Tasks 3-4) made it 3 sheets (the 1 kg internal payload grew the pod to 1.040 m);
    # Task 11c: saved g1 carries the external NextVision Raptor (3.06 kg), so its 3 mm parts fit two sheets again
    assert max(p.sheet for p in nest(kit.parts, S)["Birch ply 3 mm"]) == 2


def test_quantity_places_copies_and_overflows_to_more_sheets():
    placements = nest([_plate("Q", 0.25, 0.18, quantity=6)], S)["Birch ply 3 mm"]
    assert len(placements) == 6
    assert {p.sheet for p in placements} == {1, 2}  # 2 x 2 per 600 x 400 sheet with margins
    _assert_on_bed_and_apart(placements)


def test_nesting_is_deterministic(kit):
    def key(sheets):
        return {k: [(p.part.label, p.sheet, p.x_m, p.y_m, p.rotated) for p in v] for k, v in sheets.items()}

    assert key(nest(kit.parts, S)) == key(nest(kit.parts, S))


# ---------------------------------------------------------------------------------------------- kerf ---
def test_kerf_grows_outlines_and_shrinks_holes():
    f = plate_with_hole(0.1, 0.05, hole_d=0.01)
    k = kerf_outline(f, KERF_M)
    assert outer_width(k) == pytest.approx(0.10015) and hole_diameters(k)[0] == pytest.approx(0.00985)


def test_kerf_narrows_slots_by_exactly_one_kerf():
    k = kerf_outline(plate_with_slot(0.1, 0.05, SLOT_W_M, 0.02), KERF_M)
    (slot,) = k.inner_wires()
    assert slot.bounding_box().size.X == pytest.approx(SLOT_W_M - KERF_M)
    assert slot.bounding_box().size.Y == pytest.approx(0.02 - KERF_M)


def test_kerf_narrows_open_notches_by_exactly_one_kerf():
    plate = (bd.Rectangle(0.1, 0.05) - bd.Pos(0, 0.025) * bd.Rectangle(SLOT_W_M, 0.02)).faces()[0]
    k = kerf_outline(plate, KERF_M)
    section = k.intersect(bd.Pos(0, 0.02) * bd.Rectangle(0.2, 1e-6).faces()[0])  # a thin band across the notch
    xs = sorted((e.bounding_box().min.X, e.bounding_box().max.X) for e in section.faces())
    assert len(xs) == 2 and xs[1][0] - xs[0][1] == pytest.approx(SLOT_W_M - KERF_M)


def test_zero_kerf_leaves_the_outline_unchanged():
    f = plate_with_hole(0.1, 0.05, hole_d=0.01)
    assert kerf_outline(f, 0.0).area == pytest.approx(f.area)


# ----------------------------------------------------------------------------------------------- DXF ---
def test_dxf_round_trip_layers_and_units(kit, tmp_path):
    doc = ezdxf.readfile(write_sheets(nest(kit.parts, S), S, tmp_path)[0])
    assert {"CUT_INNER", "CUT_OUTER", "ENGRAVE"} <= {l.dxf.name for l in doc.layers}
    assert doc.header["$INSUNITS"] == 4  # millimetres


def test_sheet_files_are_named_by_stock_slug(tmp_path):
    parts = [_plate("Q", 0.25, 0.18, quantity=6), _plate("R", 0.05, 0.02, family="rib")]
    paths = write_sheets(nest(parts, S), S, tmp_path)
    names = sorted(p.relative_to(tmp_path).as_posix() for p in paths)
    assert names == ["kit/sheets/birch-ply-1-5-mm-1.dxf", "kit/sheets/birch-ply-3-mm-1.dxf",
                     "kit/sheets/birch-ply-3-mm-2.dxf"]


def test_dxf_geometry_is_kerf_compensated_in_millimetres(tmp_path):
    part = KitPart("H", "plate", plate_with_hole(0.1, 0.05, hole_d=0.01), bd.Location())
    (path,) = write_sheets(nest([part], S), S, tmp_path)
    msp = ezdxf.readfile(path).modelspace()
    (circle,) = msp.query("CIRCLE[layer=='CUT_INNER']")
    assert 2.0 * circle.dxf.radius == pytest.approx(9.85)
    outer = dxf_bbox.extents(msp.query("*[layer=='CUT_OUTER']"))
    assert outer.size.x == pytest.approx(100.15) and outer.size.y == pytest.approx(50.15)
    assert outer.extmin.x == pytest.approx(S.margin_m * MM_PER_M)


def test_rewriting_removes_stale_sheets(tmp_path):
    first = write_sheets(nest([_plate("Q", 0.25, 0.18, quantity=6)], S), S, tmp_path)
    keep = tmp_path / "kit" / "sheets" / "notes.txt"
    keep.write_text("not a sheet")
    second = write_sheets(nest([_plate("Q", 0.25, 0.18)], S), S, tmp_path)
    assert len(first) == 2 and len(second) == 1
    assert sorted((tmp_path / "kit" / "sheets").glob("*.dxf")) == list(second) and keep.exists()


def test_kerf_offset_is_computed_once_per_part(tmp_path, monkeypatch):
    calls: list[str] = []
    placements = nest([_plate("Q", 0.05, 0.05, quantity=3)], S)
    real = nesting.kerf_outline
    monkeypatch.setattr(nesting, "kerf_outline", lambda face, kerf: calls.append("k") or real(face, kerf))
    write_sheets(placements, S, tmp_path)
    assert len(calls) == 1


def test_dxf_writing_is_deterministic(kit, tmp_path):
    first = write_sheets(nest(kit.parts, S), S, tmp_path / "a")
    second = write_sheets(nest(kit.parts, S), S, tmp_path / "b")
    for a, b in zip(first, second):
        ents = [ezdxf.readfile(p).modelspace() for p in (a, b)]
        assert [e.dxftype() for e in ents[0]] == [e.dxftype() for e in ents[1]]
        assert dxf_bbox.extents(ents[0]).extmax.isclose(dxf_bbox.extents(ents[1]).extmax)


def test_curves_other_than_arcs_are_flattened_into_the_outline(tmp_path):
    part = KitPart("E", "plate", bd.Ellipse(0.04, 0.02).faces()[0], bd.Location())
    (path,) = write_sheets(nest([part], S), S, tmp_path)
    (poly,) = ezdxf.readfile(path).modelspace().query("LWPOLYLINE[layer=='CUT_OUTER']")
    assert poly.closed and len(poly) > 4
    outer = dxf_bbox.extents([poly])
    assert outer.size.x == pytest.approx(80.15, abs=0.05) and outer.size.y == pytest.approx(40.15, abs=0.05)


# ------------------------------------------------------------------------- label and kerf guards ---
def test_write_sheets_rejects_two_different_parts_with_one_label(tmp_path):
    a, b = _plate("P-1", 0.05, 0.05), _plate("P-1", 0.08, 0.05)
    placements = {"Birch ply 3 mm": (Placement(a, 1, 0.005, 0.005, False), Placement(b, 1, 0.1, 0.005, False))}
    with pytest.raises(KitUnavailable, match="P-1"):
        write_sheets(placements, S, tmp_path)


def test_write_sheets_reports_a_kerf_failure_like_nest(tmp_path, monkeypatch):
    part = _plate("P-2", 0.05, 0.05)
    placements = nest([part], S)

    def broken(face, kerf_m):
        raise ValueError("offset failed")

    monkeypatch.setattr("src.tools.fabrication.nesting.kerf_outline", broken)
    with pytest.raises(KitUnavailable, match="P-2"):
        write_sheets(placements, S, tmp_path)


def test_build_kit_rejects_duplicate_labels():
    with pytest.raises(KitUnavailable, match="P-3"):
        assert_unique_labels([_plate("P-3", 0.05, 0.05), _plate("P-3", 0.05, 0.05)], [])


# ---------------------------------------------------------------------- Task 9: build sheet, parts list ---
BUILD_SHEET_SECTIONS = ("Summary", "Parts", "Tubes", "Linear stock", "Joins", "Centreline joint", "Covering",
                        "Wing stiffness", "Hardware")
MASS_TOL_KG = 1e-6
VOLUME_MASS_REL = 1e-6


@pytest.fixture(scope="module")
def kit_files(kit, tmp_path_factory):
    return export_kit(kit, S, tmp_path_factory.mktemp("kit_g1"))


@pytest.fixture(scope="module")
def bossed_kit_files(bossed_kit, tmp_path_factory):
    return export_kit(bossed_kit, S, tmp_path_factory.mktemp("kit_bossed"))


def _section(text: str, heading: str) -> str:
    """The body of `## heading` up to the next `## `."""
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    assert match, f"no section {heading!r}"
    return match.group(1)


def test_export_kit_writes_the_sheets_build_sheet_and_parts_list(kit_files):
    assert kit_files.kit_dir.name == "kit" and kit_files.build_sheet == kit_files.kit_dir / "build_sheet.md"
    assert kit_files.parts_csv == kit_files.kit_dir / "parts.csv"
    assert kit_files.sheets and all(p.exists() and p.parent == kit_files.kit_dir / "sheets" for p in kit_files.sheets)
    assert kit_files.build_sheet.exists() and kit_files.parts_csv.exists()


def test_build_sheet_lists_every_label(kit, kit_files):
    text = kit_files.build_sheet.read_text()
    for label in [p.label for p in kit.parts] + [t.label for t in kit.tubes]:
        assert f"| {label} |" in text, label


def test_build_sheet_sections_come_in_order(kit_files):
    headings = re.findall(r"^## (.+)$", kit_files.build_sheet.read_text(), re.M)
    assert tuple(headings) == BUILD_SHEET_SECTIONS


def test_build_sheet_summary_carries_the_packing_kit_mass_and_sheet_counts(kit, kit_files):
    summary = _section(kit_files.build_sheet.read_text(), "Summary")
    total = float(re.search(r"Kit mass: \*\*([0-9.]+) kg\*\*", summary).group(1))
    assert total == pytest.approx(kit_mass_kg(kit, S), abs=5e-5)
    mass_table = summary.split("| Item | Mass (g) |")[1].split("\n\n")[0]
    grams = [float(g) for g in re.findall(r"^\| [^|]+ \| ([0-9.]+) \|$", mass_table, re.M)]
    # Task 16 (flat kit): 8 rows, the flat kit's battery strap and nose (cowl, leg's spring and steering) added to the 6
    assert len(grams) == 8
    assert sum(grams) / 1000 == pytest.approx(kit_mass_kg(kit, S), abs=1e-4)  # breakdown adds up, tubes included
    for stock, placements in nest(kit.parts, S).items():
        assert f"| {stock} | {len({p.sheet for p in placements})} |" in summary


def test_build_sheet_summary_says_which_load_cases_are_not_checked(kit_files):
    """Ruling K-54: kit-fix Tasks 9-11 were skipped, so the build sheet says what the kit was not checked for."""
    # Arrange / Act
    summary = _section(kit_files.build_sheet.read_text(), "Summary")
    # Assert: the built g1 kit's sheet carries the line, naming every unchecked case
    assert ("**Note:** Load cases not checked: cruise-speed torsion and landing loads (gear attachment, "
            "battery retention).") in summary


def test_build_sheet_tubes_give_od_id_and_length_in_mm(kit, kit_files):
    tubes = _section(kit_files.build_sheet.read_text(), "Tubes")
    spar = next(t for t in kit.tubes if t.label == "SP-R1")
    # 14 x 12 root step since the 2026-11-23 boom re-baseline (G1 MTOW 4.07 -> 4.16 kg); 12 x 10 before, and again
    # since Task 11c (saved g1 on the NextVision Raptor: 3.06 kg); Task 16: 14 x 12 on the flat g1 as closed (3.979 kg)
    assert f"| SP-R1 | spar | 14.0 × 12.0 | {spar.length_m * 1000:.1f} |" in tubes


def test_build_sheet_linear_stock_totals_each_kind(kit, kit_files):
    linear = _section(kit_files.build_sheet.read_text(), "Linear stock")
    stringers = sum(s.length_m for s in kit.linear if s.kind == "stringer")
    assert f"| stringer | 3.0 × 3.0 mm | {stringers * 1000:.0f} |" in linear


def test_build_sheet_joins_and_covering(kit, kit_files):
    text = kit_files.build_sheet.read_text()
    assert all(join in _section(text, "Joins") for join in kit.joins)
    covering = _section(text, "Covering")
    assert f"{kit.film_area_m2:.3f} m²" in covering and f"{kit.film_area_m2 * S.film_kg_m2 * 1000:.1f} g" in covering
    assert f"{kit.fuselage_cover_area_m2:.3f} m²" in covering


def test_centreline_joint_gives_the_overwrap_and_the_lay_up_order(kit, kit_files):
    joint = _section(kit_files.build_sheet.read_text(), "Centreline joint")
    wrap = kit.overwrap
    assert f"{wrap.layers} layers" in joint and "0.25 mm" in joint and "200 g/m² carbon" in joint
    assert f"{wrap.lap_m * 1000:.1f} mm per side" in joint and f"{wrap.od_m * 1000:.1f} mm" in joint
    assert f"{wrap.mass_kg * 1000:.1f} g" in joint
    # Task 16 (flat kit): the mitre is glued and wrapped on the bench and the wing box built round it (the round kit
    # inserted the sockets first and wrapped between the plates); the socket's bosses are the fore tabs' second sheets
    steps = [joint.index(s) for s in ("Glue the mitre", "Wrap it", "Build the wing box round it")]
    assert steps == sorted(steps)
    assert "Do not glue the spar roots: the wings must stay detachable." in joint
    assert "| WM-RT |" in joint and "| WM-LT |" in joint  # g1's socket bosses


def test_build_sheet_cloth_comes_from_the_settings(kit, tmp_path):
    from src.tools.fabrication.kit_export import build_sheet_text

    heavy = S.model_copy(update={"overwrap_cloth_g_m2": 300.0})
    joint = _section(build_sheet_text(kit, heavy, nest(kit.parts, S)), "Centreline joint")
    assert "300 g/m² carbon" in joint and "200 g/m²" not in joint


def test_export_failure_leaves_no_partial_kit_files(kit, tmp_path, monkeypatch):
    from src.tools.fabrication import kit_export

    def broken(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(kit_export, "_write_parts_csv", broken)
    with pytest.raises(OSError, match="disk full"):
        export_kit(kit, S, tmp_path)
    kit_dir = tmp_path / "kit"
    assert not list((kit_dir / "sheets").glob("*.dxf"))
    assert not (kit_dir / "build_sheet.md").exists() and not (kit_dir / "parts.csv").exists()


def test_copies_of_a_part_are_one_solid_carrying_the_quantity(kit):
    """Copies (quantity > 1) have no placement of their own: one solid per part, mass still quantity-weighted."""
    import dataclasses

    plate = _plate("P-Q", 0.05, 0.04, quantity=3)
    twin = dataclasses.replace(kit, parts=(plate,))
    (solid,) = ply_solids(twin, S)
    sheet = S.sheet_for("plate")
    assert solid.volume * sheet.density_kg_m3 * plate.quantity == pytest.approx(part_item(plate, S).mass_kg,
                                                                               rel=VOLUME_MASS_REL)


def test_build_sheet_lists_the_pin_bosses_and_the_pin_size(bossed_kit, bossed_kit_files):
    text = bossed_kit_files.build_sheet.read_text()
    joint = _section(text, "Centreline joint")
    for label in ("WM-RPD", "WM-LPD", "WR-PD", "WL-PD"):
        assert f"| {label} |" in joint, label
    assert "2 × 3 mm anti-rotation pins" in _section(text, "Hardware")  # Task 7: K-42's 3 mm rod (g2's took 5 mm)


def test_g1_hardware_lists_the_fixed_items_and_its_bolt_and_pin(kit_files):
    hardware = _section(kit_files.build_sheet.read_text(), "Hardware")
    # Task 7: K-42 starts the pin ladder at the 3 mm stock rod (g1's pin was 4 mm); K-45 sizes the bolt (M3, was M5).
    # Task 11c: saved g1 on the Raptor had a root too shallow for M3 / 3 mm at e/d 2.5, so it took the fallbacks. Task 16:
    # the flat g1 as closed takes the 3 mm stock rod at 40 % (was the 2 mm fallback rod) and the M2.5 bolt at 47.5 %
    for item in ("2 nylon wing bolts M2.5 ×", "2 M2.5 nuts, one captive in each nut plate",
                 "2 × 3 mm anti-rotation pins", "2 wing connectors"):
        assert item in hardware
    # K-47: the bolt's shear is checked and said so; its bending across the cover gap is not, and the sheet says so
    assert "Wing bolt strength: the M2.5 nylon bolt's shear at the plate/doubler interface, " in hardware
    assert "Bending of the bolt's shank across the fuselage cover gap is not checked." in hardware
    assert "The rating is for nylon conditioned at 50 % RH; it does not cover water-saturated nylon." in hardware


def test_parts_csv_mass_sums_to_part_mass(kit, kit_files):
    with kit_files.parts_csv.open(newline="") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
    assert tuple(reader.fieldnames) == PARTS_CSV_COLUMNS
    assert [r["label"] for r in rows] == [p.label for p in kit.parts]
    assert sum(float(r["mass_g"]) for r in rows) / 1000 == pytest.approx(
        sum(part_item(p, S).mass_kg for p in kit.parts), abs=MASS_TOL_KG)
    assert all(r["sheet"] for r in rows)
    rib = next(r for r in rows if r["family"] == "rib")
    assert rib["stock"] == "Birch ply 1.5 mm" and float(rib["thickness_mm"]) == 1.5


def test_parts_csv_includes_the_doublers(bossed_kit, bossed_kit_files):
    with bossed_kit_files.parts_csv.open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    labels = {r["label"] for r in rows}
    assert set(ALL_BOSS_LABELS) <= labels  # Task 16: the flat kit's socket bosses are WM-RT / WM-LT (were WM-RD / WM-LD)
    assert sum(float(r["mass_g"]) for r in rows) / 1000 == pytest.approx(
        sum(part_item(p, S).mass_kg for p in bossed_kit.parts), abs=MASS_TOL_KG)


def test_kit_solid_volume_matches_part_mass(kit):
    ply = ply_solids(kit, S)
    carbon = carbon_solids(kit)
    tubes = carbon[:len(kit.tubes)]
    weights = [S.sheet_for(p.family).density_kg_m3 * p.quantity for p in kit.parts]  # one solid per part
    solid_mass = sum(s.volume * w for s, w in zip(ply, weights, strict=True))
    solid_mass += sum(s.volume for s in tubes) * S.carbon_density_kg_m3
    items = {i.name: i.mass_kg for i in kit_mass_items(kit, S)}
    expected = sum(items[p.label] for p in kit.parts) + sum(items[t.label] for t in kit.tubes)
    assert solid_mass == pytest.approx(expected, rel=VOLUME_MASS_REL)
    assert len(kit_solids(kit, S)) == len(ply) + len(carbon)


def test_overwrap_halves_are_solids_round_the_sockets(kit):
    halves = carbon_solids(kit)[len(kit.tubes):]
    wrap = kit.overwrap
    socket_od = next(t.tube.od_m for t in kit.tubes if t.role == "socket")
    annulus = math.pi / 4 * (wrap.od_m**2 - socket_od**2)
    assert len(halves) == 2
    assert sum(h.volume for h in halves) == pytest.approx(2 * annulus * wrap.lap_m, rel=VOLUME_MASS_REL)


# ---------------------------------------------------------------------------- wing stiffness section ---
def test_build_sheet_has_a_wing_stiffness_section(bossed_kit, bossed_kit_files):
    # Arrange
    text = bossed_kit_files.build_sheet.read_text()
    report, t_mm = bossed_kit.spar.stiffness, bossed_kit.spar.dbox_thickness_m * 1000
    # Act
    section = _section(text, "Wing stiffness")
    headings = re.findall(r"^## (.+)$", text, re.M)
    # Assert
    assert headings[headings.index("Covering"):headings.index("Covering") + 3] == ["Covering", "Wing stiffness",
                                                                                   "Hardware"]
    assert f"{report.tip_deflection_m * 1000:.1f} mm" in section
    assert f"{report.tip_deflection_limit_m * 1000:.1f} mm" in section
    assert f"{report.reversal_speed_ms:.1f} m/s" in section
    assert f"{report.reversal_required_ms:.1f} m/s" in section and "1.15 x V_NE" in section
    assert "D-box: yes" in section
    mass_g = bossed_kit.dbox_area_m2 * bossed_kit.spar.dbox_thickness_m * S.stringer_density_kg_m3 * 1000
    assert f"D-box sheet: {t_mm:g} mm balsa" in section
    assert f"{bossed_kit.dbox_area_m2:.3f} m²" in section and f"{mass_g:.1f} g" in section
    assert f"glue {t_mm:g} mm balsa sheet, grain spanwise" in section
    assert f"Glue a {t_mm:g} mm balsa shear web, grain vertical" in section
    assert f"Leading-edge D-box (balsa): {bossed_kit.dbox_area_m2:.3f} m², {mass_g:.1f} g" in _section(text, "Covering")


def test_build_sheet_says_no_dbox_without_a_dbox_covering(bossed_kit):
    # Arrange: the spar flag still says D-box, but the kit carries no D-box covering: the covering decides
    plain = dataclasses.replace(bossed_kit, covering=tuple(c for c in bossed_kit.covering if c.kind != "dbox"))
    # Act
    text = build_sheet_text(plain, S, {})
    # Assert
    section = _section(text, "Wing stiffness")
    assert plain.spar.dbox and plain.dbox_area_m2 == 0.0
    assert "D-box: no" in section and "Leading-edge D-box" not in text and "balsa sheet" not in section


def test_build_sheet_refuses_a_dbox_covering_without_a_sheet_thickness(bossed_kit):
    # Arrange: the covering carries the D-box while the spar names no ladder sheet (its mass is unknowable)
    boxed = dataclasses.replace(bossed_kit, spar=dataclasses.replace(bossed_kit.spar, dbox_thickness_m=None))
    # Act / Assert
    with pytest.raises(ValueError, match="D-box covering but its spar names no D-box sheet thickness"):
        build_sheet_text(boxed, S, {})


def test_build_sheet_says_not_checked_without_a_report(kit):
    # Arrange
    unchecked = dataclasses.replace(kit, spar=dataclasses.replace(kit.spar, stiffness=None))  # D-box kept: g1 has one
    # Act
    section = _section(build_sheet_text(unchecked, S, {}), "Wing stiffness")
    # Assert
    assert section.strip() == "Wing stiffness: not checked"
