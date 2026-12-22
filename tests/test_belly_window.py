"""Phase A Task 6: the belly window in the laser-cut kit. A payload that looks out of the pod (`has_window`) gets its
tray cut into a window frame, a zero-mass view column notches the formers below it, the fuselage cover loses the
window's area, stringers crossing the window are split, and the build sheet carries a note."""

import dataclasses
import math

import pytest

build123d = pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.schemas.payload_catalog import payload_spec  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.components import PlacedComponent, overlap_volume_m3  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout  # noqa: E402
from src.tools.fabrication.belly_window import (WINDOW_LEDGE_M, BellyWindow, crossing_stringers,  # noqa: E402
                                                 split_stringers, view_columns, window_note)
from src.tools.fabrication.build_kit import build_kit  # noqa: E402
from src.tools.fabrication.fittings import VOLUME_EPS_M3  # noqa: E402
from src.tools.fabrication.fuselage_parts import STRINGER_COUNT  # noqa: E402
from src.tools.fabrication.kit import Kit, KitPart, LinearStock, part_solid  # noqa: E402
from src.tools.fabrication.kit_export import build_sheet_text  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.cad_helpers import _fitted_layout, real_components  # noqa: E402
from src.tools.aero_cad.belly_landing import pad_crushed_volume_m3  # noqa: E402
from src.tools.fabrication.belly_window import belly_windows  # noqa: E402
from src.tools.fabrication.foam_checks import belly_pad_energy_check  # noqa: E402
from src.tools.fabrication.foam_parts import belly_pad_span_m, nose_bay_m  # noqa: E402
from src.tools.structures.foam_impact import PAD_MAX_THICKNESS_M  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]
Built = tuple[Kit, AircraftLayout, tuple[PlacedComponent, ...]]
# The belly-window payload these tests build: the Hyperspectral imager stands in for the LiDAR (removed from the
# catalogue 2026-12-17); at 0.25 x 0.15 m its window is longer and wider than the LiDAR's 0.15 x 0.10 m was.
WINDOW_MODEL, MINI_SAR, ZT30 = "Hyperspectral imager", "Mini SAR", "SIYI ZT30"
BOX_TOL_M = 1e-6
AREA_TOL_M2 = 1e-9
LOWEST_PAIR = ["ST-6", "ST-7"]  # the stringers either side of the bottom centreline (fuselage_parts angles)


def _with_payload(design: Design, model: str) -> Design:
    sizing, bom = design
    return sizing, bom.model_copy(update={"payload": payload_spec(model), "payload_booked": None})


def _placed(design: Design, layout: AircraftLayout) -> tuple[PlacedComponent, ...]:
    """As tests/golden.py `_kit_text`: the payload, cruise motor and test battery, plus the VTOL motors."""
    return (*real_components({"g1": design}, "g1", layout), *components.vtol_motors(design[1], layout))


def _built(design: Design, windowed: bool = True) -> Built:
    layout = _fitted_layout(*design)
    placed = _placed(design, layout)
    if not windowed:
        placed = tuple(dataclasses.replace(c, has_window=False) for c in placed)
    return build_kit(design[0], layout, load_airfoil(layout.airfoil), placed, DEFAULT_FABRICATION), layout, placed


@pytest.fixture(scope="module")
def windowed_design(kit_designs: dict) -> Design:
    """Saved g1_hand with the window payload: since Task 11c the saved g1 carries the 0.64 kg Raptor, and its smaller
    wing (3.06 kg) leaves rib WR-03 no room for the spar hole once the 0.25 m imager sizes the pod."""
    return _with_payload(kit_designs["g1_hand"], WINDOW_MODEL)


@pytest.fixture(scope="module")
def windowed(windowed_design: Design) -> Built:
    return _built(windowed_design)


def _part(kit: Kit, label: str) -> KitPart:
    return next(p for p in kit.parts if p.label == label)


def _fuselage_cover_m2(kit: Kit) -> float:
    return sum(c.area_m2 for c in kit.covering if c.kind == "fuselage")


def test_a_window_payload_kit_has_one_belly_window(windowed: Built) -> None:
    kit = windowed[0]
    spec = payload_spec(WINDOW_MODEL)  # the catalogue envelope, x by y
    assert len(kit.windows) == 1
    window = kit.windows[0]
    assert window.label == "BW-1" and window.component == "payload"
    assert 2.0 * window.half_width_m == pytest.approx(spec.width_m - 2.0 * WINDOW_LEDGE_M, abs=BOX_TOL_M)
    assert window.x1_m - window.x0_m == pytest.approx(spec.length_m - 2.0 * WINDOW_LEDGE_M, abs=BOX_TOL_M)


def test_payload_tray_is_the_window_frame(windowed: Built) -> None:
    kit = windowed[0]
    window = kit.windows[0]
    tray = _part(kit, "P-payload")
    inner = tray.outline.inner_wires()
    assert len(inner) == 1
    box = inner[0].bounding_box()
    at = tray.location.position  # the tray's local origin is the component centre (x, y)
    assert (box.min.X + at.X, box.max.X + at.X) == pytest.approx((window.x0_m, window.x1_m), abs=BOX_TOL_M)
    assert (box.min.Y + at.Y, box.max.Y + at.Y) == pytest.approx((-window.half_width_m, window.half_width_m),
                                                                 abs=BOX_TOL_M)


def test_no_ply_part_or_stringer_blocks_the_view(windowed: Built) -> None:
    kit, layout, placed = windowed
    window = kit.windows[0]
    column = view_columns(placed, layout)[0].solid()
    blocking = [p.label for p in kit.parts if overlap_volume_m3(part_solid(p, DEFAULT_FABRICATION), column)
                > VOLUME_EPS_M3]
    assert blocking == []
    for s in kit.linear:
        if s.kind != "stringer":
            continue
        lo, hi = sorted((s.start_m[0], s.end_m[0]))
        misses_x = hi <= window.x0_m + BOX_TOL_M or lo >= window.x1_m - BOX_TOL_M
        clears_y = min(abs(s.start_m[1]), abs(s.end_m[1])) > window.half_width_m
        above = min(s.start_m[2], s.end_m[2]) > 0.0  # over the top of the pod: not in a belly window's view
        assert misses_x or clears_y or above, s.label


def test_cover_area_loses_the_window(windowed_design: Design, windowed: Built) -> None:
    kit = windowed[0]
    windowless = _built(windowed_design, windowed=False)[0]
    assert windowless.windows == ()
    assert _fuselage_cover_m2(kit) == pytest.approx(_fuselage_cover_m2(windowless) - kit.windows[0].area_m2,
                                                    abs=AREA_TOL_M2)


def test_split_stringers_keep_their_line(windowed: Built) -> None:
    """The split pieces of a stringer lie on its straight line, ending at the window's x0 and starting at its x1."""
    kit = windowed[0]
    window = kit.windows[0]
    pieces = {s.label: s for s in kit.linear if s.kind == "stringer"}
    split = sorted(label[:-1] for label in pieces if label.endswith("a"))
    assert split, "the lowest stringer pair crosses the window"
    for base in split:
        a, b = pieces[f"{base}a"], pieces[f"{base}b"]
        assert a.end_m[0] == pytest.approx(window.x0_m) and b.start_m[0] == pytest.approx(window.x1_m)
        assert a.length_m == pytest.approx(math.dist(a.start_m, a.end_m))
        assert b.length_m == pytest.approx(math.dist(b.start_m, b.end_m))


def test_only_the_stringers_under_the_window_are_split(windowed: Built) -> None:
    """The window is in the belly: a stringer over the top of the pod, at the same |y|, keeps its full length."""
    stringers = [s for s in windowed[0].linear if s.kind == "stringer"]
    whole = {f"ST-{k}" for k in range(1, STRINGER_COUNT + 1)}
    split = sorted({s.label[:-1] for s in stringers if s.label not in whole})
    assert split == LOWEST_PAIR  # 247.5 and 292.5 deg: y = +-0.38 r, under the payload
    assert all(s.label in whole for s in stringers if s.start_m[2] > 0.0)


def test_window_note_is_on_the_build_sheet(windowed: Built) -> None:
    """The kit's own note, pinned whole (Task 11 review Minor 2): the window cut, its x range, the frame, the split
    stringers and what is not checked."""
    notes = [n for n in windowed[0].notes if n.startswith("Belly window BW-1:")]
    assert notes == [
        "Belly window BW-1: cut 246 x 146 mm in the fuselage cover under the payload (x = 646-892 mm); "
        "P-payload is its frame (2 mm ledge, an estimate); stringers ST-6, ST-7 end at the window; window mounting "
        "and the stringer load path are not checked"]
    sheet = build_sheet_text(windowed[0], DEFAULT_FABRICATION, {})
    assert f"**Note:** {notes[0]}." in sheet and "checked.." not in sheet  # the sheet adds the full stop


def test_window_note_names_the_cut_and_the_split_stringers() -> None:
    window = BellyWindow("BW-1", "payload", 0.4732, 0.6192, 0.048)
    assert window_note(window, ["ST-6", "ST-7"]) == (
        "Belly window BW-1: cut 146 x 96 mm in the fuselage cover under the payload (x = 473-619 mm); P-payload is its "
        "frame (2 mm ledge, an estimate); stringers ST-6, ST-7 end at the window; window mounting and the stringer "
        "load path are not checked")
    assert "stringers none end" in window_note(window, [])


@pytest.mark.parametrize("model", [MINI_SAR, ZT30])
def test_no_window_for_rf_or_external_payloads(kit_designs: dict, model: str) -> None:
    # Master merge: under the V_C wing gust (gust-flutter Task 6) saved g1 (the 3.06 kg Raptor record) builds no wing
    # with these payloads ("no stock tube fits the wing at y = 0.510 m"), so the premise moves to saved g1_hand, the
    # design the windowed tests build (merge-logs/full1/shard_ae.log)
    kit = _built(_with_payload(kit_designs["g1_hand"], model))[0]
    assert kit.windows == ()
    if model == MINI_SAR:
        assert _part(kit, "P-payload").outline.inner_wires() == []


def _stringer(label: str, x0: float, x1: float, y: float = -0.03, z: float = -0.07) -> LinearStock:
    return LinearStock(label, "stringer", 9e-6, 160.0, x1 - x0, (x0, y, z), (x1, y, z))


WINDOW = BellyWindow("BW-1", "payload", 0.40, 0.55, 0.048)


def test_a_stringer_starting_inside_the_window_keeps_only_its_aft_piece() -> None:
    """The window may start ahead of the first former after the firewall (where the stringers start): the stringer
    is cut back to the window's aft edge, not refused (a refusal would grow the pod in the kit gate)."""
    (aft,) = split_stringers([_stringer("ST-6", 0.45, 0.90)], [WINDOW], 0.003)
    assert (aft.label, aft.start_m[0], aft.end_m[0]) == ("ST-6b", 0.55, 0.90)
    assert aft.length_m == pytest.approx(0.35)


def test_a_stringer_ending_inside_the_window_keeps_only_its_fore_piece() -> None:
    (fore,) = split_stringers([_stringer("ST-7", 0.10, 0.50)], [WINDOW], 0.003)
    assert (fore.label, fore.start_m[0], fore.end_m[0]) == ("ST-7a", 0.10, 0.40)


def test_a_stringer_wholly_inside_the_window_is_dropped_and_others_pass_through() -> None:
    inside, beside, above = (_stringer("ST-6", 0.42, 0.53), _stringer("ST-8", 0.1, 0.9, y=-0.07, z=-0.03),
                             _stringer("ST-3", 0.1, 0.9, y=-0.03, z=0.07))
    assert split_stringers([inside, beside, above], [WINDOW], 0.003) == [beside, above]
    assert crossing_stringers([inside, beside, above], WINDOW, 0.003) == ["ST-6"]


# ------------------------------------------------------------------------------- fix round 1 (M1-M3) ---
def test_a_window_off_the_axis_splits_the_stringers_under_it() -> None:
    """M1: the window carries its y centre; the stringer rule measures from it, as the tray and the column do."""
    window = BellyWindow("BW-1", "payload", 0.40, 0.55, 0.02, y_m=0.05)
    under, beside = _stringer("ST-6", 0.1, 0.9, y=0.05), _stringer("ST-7", 0.1, 0.9, y=0.0)
    assert [s.label for s in split_stringers([under, beside], [window], 0.003)] == ["ST-6a", "ST-6b", "ST-7"]
    off_axis = PlacedComponent("payload", "box", 1.0, (0.15, 0.10, 0.10), (0.5, 0.03, 0.0), has_window=True)
    assert belly_windows([off_axis])[0].y_m == 0.03


def test_the_view_column_reaches_past_the_thickest_belly_pad(windowed: Built) -> None:
    """M2: the column runs below the skin plus the pad cap, also on a pod thinner than twice the cap."""
    _, layout, placed = windowed
    # radius 30 mm < the 40 mm pad cap
    thin = dataclasses.replace(layout, pod=PodShape.round_pod(0.06, layout.fuselage_length_m))
    for pod in (layout, thin):
        column = view_columns(placed, pod)[0]
        bottom = column.center_m[2] - column.size_m[2] / 2.0
        assert bottom < -(pod.fuselage_diameter_m / 2.0 + PAD_MAX_THICKNESS_M)


def test_the_belly_pad_runs_from_the_nose_bay_under_the_view(windowed: Built) -> None:
    """M3, Task 7: the EPP belly pad of an internal payload runs from the nose bay (`nose_bay_m`), so a payload on the
    pad has its view column cut through it (the pad's crush check counts the hole). Was: the pad ran from the payload's
    aft end, and g1's internal LiDAR (then), aft of the wing's trailing edge, refused it outright."""
    _, layout, placed = windowed
    payload = next(c for c in placed if c.name == "payload").at_x(layout.wing.x_le_root_m)
    column = view_columns((payload,), layout)[0]
    x0, x1 = belly_pad_span_m(layout, nose_bay_m((payload,), layout))
    assert x0 < column.x_min < column.x_max < x1


PAD_LINE = ((0.30, -0.10), (0.60, -0.10))  # a flat pad bottom 300 mm long, 100 mm below the axis
PAD_WIDTH_M, PAD_T_M = 0.08, 0.02


def test_the_pad_crushed_volume_is_net_of_a_window_hole() -> None:
    """M3: a hole through the pad removes its width from the crushed volume over the hole's x range."""
    full = pad_crushed_volume_m3(PAD_LINE, PAD_WIDTH_M, PAD_T_M / 2.0)
    holed = pad_crushed_volume_m3(PAD_LINE, PAD_WIDTH_M, PAD_T_M / 2.0, holes=((0.40, 0.50, 0.0, 0.02),))
    whole_span = pad_crushed_volume_m3(PAD_LINE, PAD_WIDTH_M, PAD_T_M / 2.0, holes=((0.0, 1.0, 0.0, 0.05),))
    assert 0.0 < holed < full and whole_span == 0.0


def test_the_pad_energy_check_counts_the_window_hole() -> None:
    plain = belly_pad_energy_check(2.0, PAD_LINE, PAD_WIDTH_M, PAD_T_M, DEFAULT_FABRICATION)
    holed = belly_pad_energy_check(2.0, PAD_LINE, PAD_WIDTH_M, PAD_T_M, DEFAULT_FABRICATION,
                                   holes=((0.40, 0.50, 0.0, 0.02),))
    assert holed.value_pa > plain.value_pa


# ------------------------------------------------------------------- Task 7: overlapping window holes ---
def test_overlapping_holes_are_counted_once() -> None:
    """Carried from Task 6: two holes over the same foam must not take it off twice (the hole widths at a strip are
    their union, so the crushed volume never goes below the one hole's, nor below zero)."""
    one = pad_crushed_volume_m3(PAD_LINE, PAD_WIDTH_M, PAD_T_M / 2.0, holes=((0.40, 0.50, 0.0, 0.02),))
    twice = pad_crushed_volume_m3(PAD_LINE, PAD_WIDTH_M, PAD_T_M / 2.0,
                                  holes=((0.40, 0.50, 0.0, 0.02), (0.40, 0.50, 0.0, 0.02)))
    union = pad_crushed_volume_m3(PAD_LINE, PAD_WIDTH_M, PAD_T_M / 2.0, holes=((0.40, 0.50, -0.01, 0.03),))
    overlapping = pad_crushed_volume_m3(PAD_LINE, PAD_WIDTH_M, PAD_T_M / 2.0,
                                        holes=((0.40, 0.50, -0.02, 0.02), (0.40, 0.50, 0.0, 0.02)))
    wide = pad_crushed_volume_m3(PAD_LINE, PAD_WIDTH_M, PAD_T_M / 2.0,
                                 holes=((0.0, 1.0, 0.0, 0.05), (0.0, 1.0, 0.01, 0.05)))
    assert twice == pytest.approx(one, rel=1e-12)
    assert overlapping == pytest.approx(union, rel=1e-12)
    assert wide == 0.0


def test_an_internal_payload_is_no_turret_strike(windowed: Built, windowed_design: Design) -> None:
    """The belly-landing strike candidates name a gimbal turret only for an external payload: an internal one sits
    inside the pod, behind the pad and the skin."""
    from src.tools.fabrication.foam_checks import belly_geometry, pad_line  # noqa: PLC0415

    _, layout, placed = windowed
    line = pad_line(layout, belly_pad_span_m(layout, nose_bay_m(placed, layout)), PAD_T_M)
    assert belly_geometry(windowed_design[0], layout, placed, line).turret == ()
