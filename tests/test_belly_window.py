"""Phase A Task 6: the belly window in the laser-cut kit. A payload that looks out of the pod (`has_window`) gets its
tray cut into a window frame, a zero-mass view column notches the formers below it, the fuselage cover loses the
window's area, stringers crossing the window are split, and the build sheet carries a note.

Task 16 (the round kit retired, 2026-12-29): the kit is g1's flat one, its contents as sizing hands them over
(`pod_fixtures.contents_design`) with a small window camera in place of its gimbal, packed on the flat pod those
contents need (the recipe of `test_flat_packing.test_a_camera_inside_a_flat_pod_packs_and_is_held`; the catalogue's
window payloads find no packing slot on g1's pod). The round kit's belly pad, whose span and energy check the window
cut, went with the round kit; the flat foam pad's window is tested in `test_flat_foam_blocks.py`."""

import dataclasses
import math
from functools import lru_cache
from pathlib import Path
from tempfile import mkdtemp

import pytest

build123d = pytest.importorskip("build123d")

from src.schemas.components import Payload, SelectedBOM  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components  # noqa: E402
from src.tools.aero_cad.belly_landing import pad_crushed_volume_m3  # noqa: E402
from src.tools.aero_cad.cad_packer import pack_layout  # noqa: E402
from src.tools.aero_cad.components import PlacedComponent, overlap_volume_m3  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout  # noqa: E402
from src.tools.fabrication.belly_window import (WINDOW_LEDGE_M, BellyWindow, belly_windows,  # noqa: E402
                                                 crossing_stringers, split_stringers, view_columns, window_note)
from src.tools.fabrication.fittings import VOLUME_EPS_M3  # noqa: E402
from src.tools.fabrication.foam_checks import belly_geometry  # noqa: E402
from src.tools.fabrication.kit import Kit, KitPart, LinearStock, part_solid  # noqa: E402
from src.tools.fabrication.kit_export import build_sheet_text  # noqa: E402
from src.tools.sizing.pod_contents import pod_for  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.tools.structures.foam_impact import PAD_MAX_THICKNESS_M, flat_runner_length_m, runner_line  # noqa: E402
from tests.cad_helpers import _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.pod_fixtures import contents_design, flat_design, flat_layout  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]
Built = tuple[Kit, AircraftLayout, tuple[PlacedComponent, ...], SizingOutput]
# The payloads these tests build (constructed: 60 x 60 x 50 mm, 350 g, as test_flat_packing's window camera). Task 16:
# they were the catalogue's Hyperspectral imager, Mini SAR and SIYI ZT30 on saved g1_hand's round kit.
WINDOW_CAMERA = Payload(name="Window camera", mass_kg=0.35, sensor_type="hyperspectral", mount="internal_window",
                        power_w=5.0, length_m=0.060, width_m=0.060, height_m=0.050)
RF_BOX = WINDOW_CAMERA.model_copy(update={"name": "RF receiver", "sensor_type": "sigint", "mount": "internal"})
PAYLOADS = {"window": WINDOW_CAMERA, "rf": RF_BOX}
STATION = 0.40  # g1's default wing station (tests/data/closed_designs/README.txt)
MIN_WIDTH_M = 0.114  # g1's flat pod at least as wide as the fixtures' (pod_fixtures.FLAT_CASES)
BOX_TOL_M = 1e-6
AREA_TOL_M2 = 1e-9
LOWEST_PAIR = ["ST-6.2", "ST-7.2"]  # the stringers either side of the belly's middle, in the pod's second bay
PAD_T_M = 0.02


def _with_payload(payload: Payload) -> Design:
    sizing, bom = contents_design("g1")
    return sizing, bom.model_copy(update={"payload": payload, "payload_booked": None})


@lru_cache(maxsize=None)
def _packed(name: str) -> Built:
    """g1's contents with the payload `name` (PAYLOADS), packed on the flat pod they need at the default wing
    station; the layout is the packed pod's."""
    sizing, bom = _with_payload(PAYLOADS[name])
    pod = pod_for(components.pod_contents(sizing, bom), True, min_width_m=MIN_WIDTH_M)
    design = flat_design(sizing, bom, pod, STATION)
    layout = flat_layout(design, bom, STATION)
    packed = pack_layout(design, bom, _synthetic_aero(layout), layout, _synthetic_oml(layout, Path(mkdtemp()) / "o.step"),
                         DEFAULT_FABRICATION)
    assert packed.kit is not None, packed.kit_warning
    if packed.pod != pod:  # the packer lengthened it
        design = flat_design(sizing, bom, packed.pod, STATION)
        layout = flat_layout(design, bom, STATION)
    return packed.kit, layout, tuple(packed.components), design


@pytest.fixture(scope="module")
def windowed() -> Built:
    return _packed("window")


def _part(kit: Kit, label: str) -> KitPart:
    return next(p for p in kit.parts if p.label == label)


def _fuselage_cover_m2(kit: Kit) -> float:
    return sum(c.area_m2 for c in kit.covering if c.kind == "fuselage")


def _window_split(kit: Kit) -> list[str]:
    """The stringers the window cut: a fore piece ending at its x0 and an aft piece starting at its x1."""
    window, pieces = kit.windows[0], {s.label: s for s in kit.linear if s.kind == "stringer"}
    bases = (label[:-1] for label in pieces if label.endswith("a"))
    return sorted(base for base in bases if f"{base}b" in pieces
                  and abs(pieces[f"{base}a"].end_m[0] - window.x0_m) < BOX_TOL_M
                  and abs(pieces[f"{base}b"].start_m[0] - window.x1_m) < BOX_TOL_M)


def test_a_window_payload_kit_has_one_belly_window(windowed: Built) -> None:
    kit = windowed[0]
    assert len(kit.windows) == 1
    window = kit.windows[0]
    assert window.label == "BW-1" and window.component == "payload"
    assert 2.0 * window.half_width_m == pytest.approx(WINDOW_CAMERA.width_m - 2.0 * WINDOW_LEDGE_M, abs=BOX_TOL_M)
    assert window.x1_m - window.x0_m == pytest.approx(WINDOW_CAMERA.length_m - 2.0 * WINDOW_LEDGE_M, abs=BOX_TOL_M)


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
    kit, layout, placed, _ = windowed
    window = kit.windows[0]
    column = view_columns([c for c in placed if c.name == "payload"], layout)[0].solid()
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


def test_cover_area_loses_the_window(windowed: Built) -> None:
    """Against the same kit with a payload of the same box that does not look out (packed on the same pod)."""
    kit = windowed[0]
    windowless, layout, *_ = _packed("rf")
    assert windowless.windows == () and layout.pod == windowed[1].pod
    assert _fuselage_cover_m2(kit) == pytest.approx(_fuselage_cover_m2(windowless) - kit.windows[0].area_m2,
                                                    abs=AREA_TOL_M2)


def test_split_stringers_keep_their_line(windowed: Built) -> None:
    """The split pieces of a stringer lie on its straight line, ending at the window's x0 and starting at its x1."""
    kit = windowed[0]
    pieces = {s.label: s for s in kit.linear if s.kind == "stringer"}
    split = _window_split(kit)
    assert split, "the lowest stringer pair crosses the window"
    for base in split:
        a, b = pieces[f"{base}a"], pieces[f"{base}b"]
        assert a.length_m == pytest.approx(math.dist(a.start_m, a.end_m))
        assert b.length_m == pytest.approx(math.dist(b.start_m, b.end_m))
        assert math.dist(a.start_m, b.end_m) == pytest.approx(  # one straight line through the gap
            math.dist(a.start_m, a.end_m) + math.dist(a.end_m, b.start_m) + math.dist(b.start_m, b.end_m))


def test_only_the_stringers_under_the_window_are_split(windowed: Built) -> None:
    """The window is in the belly: it cuts the lowest pair only. (Task 16: on the flat kit the top stringers are cut
    too, at the hatch's opening, by the hatch's own rule; so this asks which stringers end at the window.)"""
    kit = windowed[0]
    assert _window_split(kit) == LOWEST_PAIR
    assert crossing_stringers([s for s in kit.linear if s.kind == "stringer"], kit.windows[0],
                              DEFAULT_FABRICATION.stringer_side_m) == []  # nothing is left crossing it


# Task 16 re-pin (flat kit): measured on g1's flat kit with the window camera. Was, on saved g1_hand's round kit with
# the Hyperspectral imager: "cut 246 x 146 mm ... (x = 646-892 mm) ...; stringers ST-6, ST-7 end at the window".
WINDOW_NOTE = ("Belly window BW-1: cut 56 x 56 mm in the fuselage cover under the payload (x = 586-642 mm); P-payload "
               "is its frame (2 mm ledge, an estimate); stringers ST-6.2, ST-7.2 end at the window; window mounting "
               "and the stringer load path are not checked")


def test_window_note_is_on_the_build_sheet(windowed: Built) -> None:
    """The kit's own note, pinned whole (Task 11 review Minor 2): the window cut, its x range, the frame, the split
    stringers and what is not checked."""
    notes = [n for n in windowed[0].notes if n.startswith("Belly window BW-1:")]
    assert notes == [WINDOW_NOTE]
    sheet = build_sheet_text(windowed[0], DEFAULT_FABRICATION, {})
    assert f"**Note:** {notes[0]}." in sheet and "checked.." not in sheet  # the sheet adds the full stop


def test_window_note_names_the_cut_and_the_split_stringers() -> None:
    window = BellyWindow("BW-1", "payload", 0.4732, 0.6192, 0.048)
    assert window_note(window, ["ST-6", "ST-7"]) == (
        "Belly window BW-1: cut 146 x 96 mm in the fuselage cover under the payload (x = 473-619 mm); P-payload is its "
        "frame (2 mm ledge, an estimate); stringers ST-6, ST-7 end at the window; window mounting and the stringer "
        "load path are not checked")
    assert "stringers none end" in window_note(window, [])


def test_no_window_for_an_rf_payload() -> None:
    """An internal payload that does not look out gets no window, and its tray no aperture. (Task 16: the flat kit's tray
    has two smaller holes of its own, off its middle, so this asks that none is the window's aperture.)"""
    kit = _packed("rf")[0]
    assert kit.windows == ()
    aperture = WINDOW_CAMERA.length_m - 2.0 * WINDOW_LEDGE_M
    holes = [w.bounding_box().size for w in _part(kit, "P-payload").outline.inner_wires()]
    assert all(size.X < aperture - BOX_TOL_M or size.Y < aperture - BOX_TOL_M for size in holes)


def test_no_window_for_an_external_payload(g1_kit: Kit) -> None:
    """g1's own payload, the NextVision Raptor, is a gimbal under the nose: no window."""
    assert g1_kit.windows == ()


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
    """M2: the column runs below the skin plus the pad cap, also on a pod lower than twice the cap (Task 16: on the
    flat pod; it was the round pod's diameter)."""
    _, layout, placed, _ = windowed
    camera = [c for c in placed if c.name == "payload"]
    thin = dataclasses.replace(layout, pod=PodShape.flat(layout.pod.width_m, 0.06, layout.pod.length_m))
    for pod in (layout, thin):
        column = view_columns(camera, pod)[0]
        bottom = column.center_m[2] - column.size_m[2] / 2.0
        assert bottom < -(pod.pod.height_m / 2.0 + PAD_MAX_THICKNESS_M)


PAD_LINE = ((0.30, -0.10), (0.60, -0.10))  # a flat pad bottom 300 mm long, 100 mm below the axis
PAD_WIDTH_M = 0.08


def test_the_pad_crushed_volume_is_net_of_a_window_hole() -> None:
    """M3: a hole through the pad removes its width from the crushed volume over the hole's x range."""
    full = pad_crushed_volume_m3(PAD_LINE, PAD_WIDTH_M, PAD_T_M / 2.0)
    holed = pad_crushed_volume_m3(PAD_LINE, PAD_WIDTH_M, PAD_T_M / 2.0, holes=((0.40, 0.50, 0.0, 0.02),))
    whole_span = pad_crushed_volume_m3(PAD_LINE, PAD_WIDTH_M, PAD_T_M / 2.0, holes=((0.0, 1.0, 0.0, 0.05),))
    assert 0.0 < holed < full and whole_span == 0.0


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


def test_an_internal_payload_is_no_turret_strike(windowed: Built) -> None:
    """The belly-landing strike candidates name a gimbal turret only for an external payload: an internal one sits
    inside the pod, behind the pad and the skin (Task 16: at the flat pod's runners; it was the round pad's line)."""
    _, layout, placed, design = windowed
    line = runner_line(layout.pod, flat_runner_length_m(design.mtow_kg, DEFAULT_FABRICATION.epp_block_crush_allow_pa),
                       PAD_T_M)
    assert belly_geometry(design, layout, placed, line).turret == ()
