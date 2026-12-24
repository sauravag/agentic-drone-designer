"""The laser-cut kit's parts on a flat-sided pod (pod and boom plan, Task 4): formers, firewall, boom mounts, crutch,
trays, stringers, cover and tail roots follow the pod's rounded rectangle. No design is flat yet, so the parts are built
on two explicit pods against figures worked out here from the pod's width, height, corner radius and profile. A round
pod's parts stay as they were."""

import dataclasses
import math
from typing import Final, Sequence

import build123d as bd
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.tools.aero_cad.layout import AircraftLayout, Boom, PlacedTailSurface, SurfacePlanform
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication import build_kit, covering, fittings, fuselage_parts, wing_parts
from src.tools.fabrication.belly_window import VIEW_COLUMN_REACH_M, view_columns
from src.tools.fabrication.crutch import crutch_part
from src.tools.fabrication.formers import Frame, half_formers, notch_sliver_m, stringer_points
from src.tools.fabrication.kit import KitPart, KitUnavailable, LinearStock
from src.tools.fabrication.kit_pod import crutch_rails_fit, fits_kit, fits_kit_formers, seat_low
from src.tools.fabrication.rib_outline import rect_face
from src.tools.fabrication.skin import pod_solid, section_face
from src.tools.fabrication.tubes import MIN_WEB_M, boom_tube
from src.tools.sizing.pod_shape import PodSection, PodShape
from src.tools.structures.foam_impact import PAD_MAX_THICKNESS_M
from tests.cad_helpers import part_solid
from tests.golden import GOLDEN_DIR

PLAN_POD: Final[PodShape] = PodShape.flat(0.140, 0.120, 0.800)
SLIM_POD: Final[PodShape] = PodShape.flat(0.116, 0.097, 0.682)  # slimmer than the G1's battery needs (121.5 mm)
PODS: Final[tuple[PodShape, ...]] = (PLAN_POD, SLIM_POD)
COVER_M: Final[float] = 0.0015
SIDE_M: Final[float] = S.stringer_side_m
CRUTCH_T_M: Final[float] = 0.003
FORMER_T_M: Final[float] = 0.003
PROFILE: Final[tuple[tuple[float, float], ...]] = ((0.0, 0.0), (0.15, 0.90), (0.25, 1.0), (0.80, 1.0), (0.95, 0.50),
                                                   (1.0, 0.0))  # written out: (x / length, share of the section)
TAB_WIDTH_M: Final[float] = 0.006  # each half has two tabs, half the crutch deep
AREA_TOL_M2: Final[float] = 1e-9


def _share(fraction: float) -> float:
    """The profile's share of the full section, by hand."""
    return next(s0 + (s1 - s0) * (fraction - x0) / (x1 - x0)
                for (x0, s0), (x1, s1) in zip(PROFILE, PROFILE[1:]) if x0 <= fraction <= x1)


def _inside_cover(pod: PodShape, x_m: float) -> tuple[float, float, float]:
    """(width, height, corner radius) of the pod inside its cover at station x."""
    k = _share(x_m / pod.length_m)
    corner = 0.125 * min(pod.width_m, pod.height_m) * k
    return pod.width_m * k - 2 * COVER_M, pod.height_m * k - 2 * COVER_M, max(corner - COVER_M, 0.0)


def _rounded(width: float, height: float, corner: float) -> bd.Face:
    """An independent rounded rectangle: the plain one with its four corners filleted."""
    face = rect_face(-width / 2, -height / 2, width / 2, height / 2)
    return face.fillet_2d(corner, face.vertices()) if corner > 0.0 else face


def _rounded_area(width: float, height: float, corner: float) -> float:
    return width * height - (4.0 - math.pi) * corner**2


def _area(shapes: object) -> float:
    pieces = shapes if isinstance(shapes, list) else ([] if shapes is None else [shapes])
    return sum(f.area for piece in pieces for f in piece.faces())


def _frame(layout: AircraftLayout, stations: Sequence[float], components: Sequence[PlacedComponent] = ()) -> Frame:
    """A frame without a wing box in the way (it stands behind the tail)."""
    behind = layout.pod.length_m + 1.0
    hole = fuselage_parts.Hole(behind, 0.0, 0.01)
    mount = fuselage_parts.Mount(behind, behind + 0.1, (behind, behind + 0.1), (0.01, 0.02), (0.01, 0.02), 0.01, 0.013,
                                 fuselage_parts.PlateHoles(hole, hole, hole))
    return Frame(layout=layout, settings=S, components=tuple(components), stations=tuple(stations), boom_mounts=(),
                 mount=mount, crutch_t_m=CRUTCH_T_M, former_t_m=FORMER_T_M, bulkhead_t_m=0.003)


@pytest.fixture(params=PODS, ids=("140x120", "116x97"))
def pod(request: pytest.FixtureRequest) -> PodShape:
    return request.param


@pytest.fixture()
def layout(g1_layout: AircraftLayout, pod: PodShape) -> AircraftLayout:
    return dataclasses.replace(g1_layout, pod=pod)


def _stations(pod: PodShape) -> tuple[float, ...]:
    """The firewall, then a former on the nose taper, two on the constant section and one on the tail cone."""
    return tuple(f * pod.length_m for f in (0.10, 0.20, 0.40, 0.60, 0.88))


# --------------------------------------------------------------------------------------------- formers ---
def test_flat_former_outline_is_the_section_less_the_cover(g1_layout: AircraftLayout) -> None:
    """The plan's own figures: a 140 x 120 mm pod's former is 137 x 117 mm, its corners 13.5 mm."""
    frame = _frame(dataclasses.replace(g1_layout, pod=PLAN_POD), _stations(PLAN_POD))
    pair = {p.label: p.outline.bounding_box() for p in half_formers(frame) if p.label in ("F-02U", "F-02L")}
    assert pair["F-02U"].size.X == pytest.approx(0.137, abs=1e-9)
    assert pair["F-02U"].max.Y - pair["F-02L"].min.Y == pytest.approx(0.117, abs=1e-9)
    inner = section_face(PLAN_POD.full_section.inset(COVER_M))
    assert inner.area == pytest.approx(0.137 * 0.117 - (4.0 - math.pi) * 0.0135**2, abs=1e-12)
    assert _area(inner.cut(_rounded(0.137, 0.117, 0.0135))) == pytest.approx(0.0, abs=1e-12)


def test_half_formers_fill_the_pod_inside_its_cover(layout: AircraftLayout, pod: PodShape) -> None:
    """Upper and lower half, the crutch between them, the stringer notches and the lightening holes make up the whole
    section inside the cover, at the smaller of the former's two faces, and nothing stands outside it."""
    stations = _stations(pod)
    parts = {p.label: p for p in half_formers(_frame(layout, stations))}
    for i, x in enumerate(stations[1:], start=1):
        width, height, corner = min(_inside_cover(pod, x), _inside_cover(pod, x + FORMER_T_M))
        halves = [parts[f"F-{i:02d}U"].outline, parts[f"F-{i:02d}L"].outline]
        assert all(_area(h.cut(_rounded(width, height, corner))) < AREA_TOL_M2 for h in halves), x
        solid = sum(bd.Face(h.outer_wire()).area for h in halves)
        band = CRUTCH_T_M * width - 4 * TAB_WIDTH_M * CRUTCH_T_M / 2
        assert solid + band + 8 * SIDE_M**2 == pytest.approx(_rounded_area(width, height, corner), abs=AREA_TOL_M2), x



def test_flat_pod_stringers_sit_two_per_face_clear_of_the_crutch() -> None:
    """140 x 120 mm, 137 x 117 mm inside the cover: at a quarter of the width on the top and bottom, a quarter of the
    height on each side, their outer faces on the cover."""
    points = stringer_points(PLAN_POD.full_section.inset(COVER_M), SIDE_M)
    y_side, z_top = 0.0685 - SIDE_M / 2, 0.0585 - SIDE_M / 2
    expected = {(y_side, 0.02925, 0.0), (0.03425, z_top, 90.0), (-0.03425, z_top, 90.0), (-y_side, 0.02925, 0.0),
                (-y_side, -0.02925, 0.0), (-0.03425, -z_top, 90.0), (0.03425, -z_top, 90.0), (y_side, -0.02925, 0.0)}
    assert len(points) == 8
    for want in expected:
        assert any(got[:2] == pytest.approx(want[:2], abs=1e-12) and got[2] % 90.0 == 0.0 for got in points), want
    assert all(abs(z) - SIDE_M / 2 > CRUTCH_T_M / 2 + MIN_WEB_M for _, z, _ in points)


def test_the_stringers_lie_in_the_former_notches(layout: AircraftLayout, pod: PodShape) -> None:
    """Each stringer strip runs through the notch cut for it in the formers of the constant section."""
    stations = tuple(f * pod.length_m for f in (0.10, 0.30, 0.45, 0.60))
    formers = [p for p in half_formers(_frame(layout, stations)) if p.label.startswith("F-02")]
    strips = build_kit._stringers(layout, stations, S)
    assert [s.label for s in strips] == [f"ST-{k}" for k in range(1, 9)]
    assert len({(round(s.start_m[1], 6), round(s.start_m[2], 6)) for s in strips}) == 8
    for strip in strips:
        assert strip.start_m[1:] == pytest.approx(strip.end_m[1:], abs=1e-12)  # the section does not change here
        _, y, z = strip.start_m
        assert abs(y) + SIDE_M / 2 <= pod.width_m / 2 - COVER_M + 1e-12
        assert abs(z) + SIDE_M / 2 <= pod.height_m / 2 - COVER_M + 1e-12
        square = rect_face(y - SIDE_M / 2, z - SIDE_M / 2, y + SIDE_M / 2, z + SIDE_M / 2)
        assert all(_area(square.intersect(f.outline)) < AREA_TOL_M2 for f in formers), strip.label


def _at(strips: Sequence[LinearStock], x_m: float) -> tuple[float, float]:
    """(y, z) of one stringer's pieces at station x."""
    piece = next(s for s in strips if s.start_m[0] - 1e-9 <= x_m <= s.end_m[0] + 1e-9)
    f = (x_m - piece.start_m[0]) / (piece.end_m[0] - piece.start_m[0])
    return tuple(a + f * (b - a) for a, b in zip(piece.start_m[1:], piece.end_m[1:]))  # type: ignore[return-value]


def test_a_stringer_sits_in_every_notch_from_the_nose_taper_to_the_tail_cone(layout: AircraftLayout,
                                                                             pod: PodShape) -> None:
    """One straight strip from a former on the nose taper would run inside the notches of the constant section. The
    pieces follow the notches: at both faces of every former a stringer is no deeper than its notch, and within half a
    millimetre of it sideways."""
    fractions = (0.10, 0.17, 0.30, 0.45, 0.60, 0.88)
    stations = tuple(f * pod.length_m for f in fractions)
    strips = build_kit._stringers(layout, stations, S)
    for k in range(1, 9):
        pieces = [s for s in strips if s.label.split(".")[0] == f"ST-{k}"]
        assert pieces[0].start_m[0] == pytest.approx(stations[1])
        assert pieces[-1].end_m[0] == pytest.approx(stations[-1] + FORMER_T_M)
        assert all(a.end_m == b.start_m for a, b in zip(pieces, pieces[1:]))
        for x in stations[1:]:
            width, height, _ = min(_inside_cover(pod, x), _inside_cover(pod, x + FORMER_T_M))
            on_side = abs(_at(pieces, x)[0]) > width / 3  # else on the top or bottom, a quarter of the width out
            notch = ((width - SIDE_M) / 2, height / 4) if on_side else ((height - SIDE_M) / 2, width / 4)
            for face in (x, x + FORMER_T_M):
                y, z = (abs(v) for v in _at(pieces, face))
                out, along = (y, z) if on_side else (z, y)
                assert out >= notch[0] - 1e-9, (k, x)
                assert along == pytest.approx(notch[1], abs=5e-4), (k, x)
    assert len(strips) == 8 * 3  # nose taper, constant section, tail cone


def test_a_thin_band_along_a_flat_side_is_a_sliver() -> None:
    """A notch through the top whose side stops 1 mm short of the pod's flat side leaves a 1 mm band as long as the
    notch is deep; 3 mm short leaves a web."""
    section = PLAN_POD.full_section.inset(COVER_M)  # 68.5 mm half width, 58.5 mm half height, 13.5 mm corners
    assert notch_sliver_m(section, (-0.02, 0.010, 0.0675, 0.070)) == pytest.approx(
        0.045 - 0.010 + math.sqrt(0.0135**2 - 0.0125**2), abs=1e-9)  # from the notch's foot to where the corner ends it
    assert notch_sliver_m(section, (-0.02, 0.010, 0.0400, 0.070)) == 0.0
    assert notch_sliver_m(section, (-0.02, 0.0100, 0.0400, 0.0575)) == pytest.approx(0.060, abs=1e-9)  # 1 mm at the top
    tall = PodShape.flat(0.120, 0.140, 0.800).full_section.inset(COVER_M)  # the same section on its side
    assert notch_sliver_m(tall, (-0.02, 0.0100, 0.0400, 0.0675)) == pytest.approx(0.060, abs=1e-9)


def test_round_sections_give_the_circles_the_kit_always_cut() -> None:
    """Exact figures, not nearly equal ones: the kit's files must not change."""
    radius = 0.0731
    section = PodSection(radius, radius, radius)
    edge, = section_face(section).edges()
    assert edge.geom_type == bd.GeomType.CIRCLE and edge.radius == radius
    angles = [22.5 + 45.0 * k for k in range(8)]
    centre = radius - SIDE_M / 2.0
    assert stringer_points(section, SIDE_M) == tuple(
        (centre * math.cos(math.radians(a)), centre * math.sin(math.radians(a)), a) for a in angles)


def test_round_parts_are_unchanged() -> None:
    """Every ply part of the light G1's round kit: its corners, place and family equal the stored kit golden."""
    from tests import golden  # noqa: PLC0415

    assert golden._kit_text("g1_kit") == (GOLDEN_DIR / "g1_kit" / "kit.json").read_text()


# ---------------------------------------------------------------------------- bulkheads, boom, crutch ---
def test_the_firewall_and_boom_mounts_are_the_section_inside_the_cover(layout: AircraftLayout, pod: PodShape) -> None:
    boom = Boom(x_start_m=0.82 * pod.length_m, length_m=0.8, diameter_m=0.020, y_m=0.0, z_m=0.0)
    with_boom = dataclasses.replace(layout, tail_booms=(boom,))
    mounts = fuselage_parts._boom_mount_stations(with_boom, S)
    frame = dataclasses.replace(_frame(with_boom, _stations(pod)), boom_mounts=mounts)
    first, second = fuselage_parts._firewall(frame)
    size = _inside_cover(pod, 0.10 * pod.length_m)
    for disc in (first, second):
        assert disc.area_m2 == pytest.approx(_rounded_area(*size), abs=AREA_TOL_M2)
    hole = boom_tube(boom.diameter_m, S).od_m + S.fit_clearance_m
    for part, x in zip(fuselage_parts._boom_mount_parts(frame), mounts):
        size = _inside_cover(pod, x + 0.003)
        assert part.area_m2 == pytest.approx(_rounded_area(*size) - math.pi * hole**2 / 4, abs=AREA_TOL_M2)
    # The aft mount stands where the lower of the pod's two dimensions leaves just a web round the hole.
    assert _inside_cover(pod, mounts[1] + 0.003)[1] / 2 - hole / 2 == pytest.approx(MIN_WEB_M, abs=1e-6)


def test_a_tail_cone_too_shallow_for_the_boom_is_refused(layout: AircraftLayout, pod: PodShape) -> None:
    """The height decides, though the pod is wide enough."""
    boom = Boom(x_start_m=0.82 * pod.length_m, length_m=0.8, diameter_m=0.025, y_m=0.0, z_m=0.0)
    shallow = dataclasses.replace(layout, pod=PodShape.flat(pod.width_m, 0.030, pod.length_m), tail_booms=(boom,))
    with pytest.raises(KitUnavailable, match="BM-1: the tail cone is too thin"):
        fuselage_parts._boom_mount_stations(shallow, S)


def test_the_crutch_is_as_wide_as_the_pod_inside_its_cover(layout: AircraftLayout, pod: PodShape) -> None:
    frame = dataclasses.replace(_frame(layout, _stations(pod)), layout=dataclasses.replace(layout, tail_booms=()))
    crutch = crutch_part(frame)
    x0 = crutch.location.position.X
    outline = bd.Face(crutch.outline.outer_wire())
    corners = sorted({(round(v.X + x0, 9), round(v.Y, 9)) for v in outline.vertices() if v.Y > 0.0})
    for x, half_width in corners:
        assert half_width == pytest.approx(_inside_cover(pod, x)[0] / 2, abs=1e-8), x
    assert {round(x / pod.length_m, 6) for x, _ in corners} >= {0.15, 0.25, 0.80}


def test_the_wing_box_plates_reach_up_to_the_flat_top(g1_kit_inputs: tuple) -> None:
    """Today's wing box on a flat pod: under the straight part of the top the plates stop a web short of the cover."""
    layout, _, spar, settings = g1_kit_inputs
    mount = fuselage_parts.wing_box_mount(dataclasses.replace(layout, pod=PLAN_POD), spar, settings)
    assert mount.y_outer_m < PLAN_POD.width_m / 2 - 0.015  # inboard of the corner
    assert mount.z_m[1] == pytest.approx(PLAN_POD.height_m / 2 - COVER_M - MIN_WEB_M, abs=1e-12)


def test_only_a_part_inside_the_rounded_corner_moves_the_firewall(layout: AircraftLayout, pod: PodShape) -> None:
    """A part tucked into the square corner outside the pod's curve is not in the pod."""
    corner = 0.125 * min(pod.width_m, pod.height_m)
    outside = 0.28 * corner  # the curve leaves (1 - 1 / sqrt 2) of the radius free along the diagonal
    x = 0.30 * pod.length_m

    def tucked(size: float) -> PlacedComponent:
        return PlacedComponent("part", "box", 0.1, (0.4 * pod.length_m, size, size),
                               (x, pod.width_m / 2 - size / 2, pod.height_m / 2 - size / 2))
    assert not fuselage_parts._in_pod(layout, tucked(outside))
    assert fuselage_parts._in_pod(layout, tucked(0.32 * corner))
    bulkheads = 2 * S.sheet_for("bulkhead").thickness_m
    ahead = dataclasses.replace(tucked(0.02), center_m=(0.26 * pod.length_m, 0.0, 0.0))  # starts at 0.06 of the length
    assert fuselage_parts.firewall_station(layout, S, (ahead,)) == pytest.approx(
        0.06 * pod.length_m - 0.010 - bulkheads, abs=1e-12)


# ----------------------------------------------------------------------------------- trays, windows ---
def _box(size: tuple[float, float, float], centre: tuple[float, float, float], **kw: bool) -> PlacedComponent:
    return PlacedComponent("payload", "box", 0.3, size, centre, **kw)


def test_a_tray_is_clipped_where_the_flat_pods_corner_curves_in(layout: AircraftLayout, pod: PodShape) -> None:
    """A payload as wide as the pod inside its cover, low enough that its tray stands in the rounded corners."""
    width, height, corner = _inside_cover(pod, 0.5 * pod.length_m)
    tray_low = -height / 2 + corner / 4  # the tray's underside: a quarter of the corner up from the floor
    item = _box((0.10, width, 0.03), (0.5 * pod.length_m, 0.0, tray_low + 0.003 + 0.015))
    tray, = fittings.component_plates((item,), dataclasses.replace(layout, tail_booms=(), vtol_booms=()), S)
    half = width / 2 - corner + math.sqrt(corner**2 - (0.75 * corner) ** 2)
    assert tray.outline.bounding_box().size.Y == pytest.approx(2 * half, abs=1e-8)
    assert part_solid(tray, S).bounding_box().min.Z == pytest.approx(tray_low, abs=1e-9)


def test_a_view_column_reaches_below_the_flat_belly(layout: AircraftLayout, pod: PodShape) -> None:
    item = _box((0.06, 0.05, 0.04), (0.5 * pod.length_m, 0.0, 0.0), has_window=True)
    column, = view_columns((item,), layout)
    assert column.solid().bounding_box().min.Z == pytest.approx(
        -(pod.height_m / 2 + PAD_MAX_THICKNESS_M + VIEW_COLUMN_REACH_M), abs=1e-9)


# --------------------------------------------------------------------------------------------- cover ---
def _lateral_area(pod: PodShape) -> float:
    """The pod's skin by hand: between two profile stations each flat side is a trapezoid (its slant height set by how
    far that side moves in), and each corner a piece of a cone, integrated over its quarter turn."""
    a, b, c = pod.width_m / 2, pod.height_m / 2, 0.125 * min(pod.width_m, pod.height_m)
    turns = 2000  # midpoint rule over a quarter turn
    total = 0.0
    for (x0, s0), (x1, s1) in zip(PROFILE, PROFILE[1:]):
        run, drop, mean = (x1 - x0) * pod.length_m, s1 - s0, (s0 + s1) / 2
        flats = 4 * (a - c) * math.hypot(run, drop * b) + 4 * (b - c) * math.hypot(run, drop * a)
        slants = (math.hypot(run, drop * ((a - c) * math.cos(t) + (b - c) * math.sin(t) + c))
                  for t in ((k + 0.5) * math.pi / 2 / turns for k in range(turns)))
        total += mean * (flats + 4 * c * math.fsum(slants) * math.pi / 2 / turns)
    return total


def test_flat_cover_area_is_the_lateral_area_of_the_pod_solid(layout: AircraftLayout, pod: PodShape) -> None:
    solid = pod_solid(pod)
    cover = covering.fuselage_cover(layout)
    assert solid.is_valid
    assert cover.area_m2 == pytest.approx(solid.area, abs=1e-6)  # closed to points: the solid has no end faces
    assert cover.area_m2 == pytest.approx(_lateral_area(pod), abs=1e-6)
    assert cover.surface.area == pytest.approx(cover.area_m2, abs=1e-9)
    size = solid.bounding_box().size
    assert (size.X, size.Y, size.Z) == pytest.approx((pod.length_m, pod.width_m, pod.height_m), abs=1e-6)
    prisms = sum((x1 - x0) * (s0**2 + s0 * s1 + s1**2) / 3 for (x0, s0), (x1, s1) in zip(PROFILE, PROFILE[1:]))
    assert solid.volume == pytest.approx(pod.full_section.area_m2 * pod.length_m * prisms, rel=1e-6)


def test_sizings_wetted_area_is_about_a_tenth_under_the_cover(layout: AircraftLayout, pod: PodShape) -> None:
    """A known gap, not an error of the cover: sizing books the pod's skin as 0.75 of a straight tube of the full
    section (`POD_WETTED_FACTOR`, a stand-in kept so no design moves), while the profile's own average scale along the
    length is 0.8375. That alone makes 0.75 / 0.8375 = 0.896; the slant of the tapers, which neither figure counts, adds
    about 2 % to the cover and takes it to 0.88."""
    tube = pod.full_section.perimeter_m * pod.length_m
    cover = covering.fuselage_cover(layout).area_m2
    assert sum((x1 - x0) * (s0 + s1) / 2 for (x0, s0), (x1, s1) in zip(PROFILE, PROFILE[1:])) == pytest.approx(0.8375)
    assert 0.8375 < cover / tube < 0.8375 * 1.025
    assert pod.wetted_area_m2 / cover == pytest.approx(0.88, abs=0.005)


# ------------------------------------------------------------------------------------- tail, sliders ---
def test_tail_roots_start_at_the_flat_pods_own_side_and_top(layout: AircraftLayout, pod: PodShape) -> None:
    """Where the pod is wider than the boom, a flat tail starts at the pod's side, a fin on its top and a V-tail panel
    where its line leaves the pod."""
    bare = dataclasses.replace(layout, tail_booms=())
    x0 = 0.60 * pod.length_m  # the root chord reaches back over the tail cone: its widest section is the full one
    flat = SurfacePlanform(x0, 0.0, 0.3, 0.3 * pod.length_m, 0.1, 0.0, True)
    assert wing_parts._root_radius_m(bare, flat) == pytest.approx(pod.width_m / 2, abs=1e-12)
    fin = dataclasses.replace(flat, is_symmetric=False)
    assert wing_parts._fin_start_m(bare, fin, S) == pytest.approx(pod.height_m / 2, abs=1e-12)
    boom = Boom(x_start_m=0.82 * pod.length_m, length_m=0.8, diameter_m=0.020, y_m=0.0, z_m=0.0)
    for dihedral, reach in ((20.0, pod.width_m / 2 / math.cos(math.radians(20.0))),  # out through the side
                            (60.0, pod.height_m / 2 / math.sin(math.radians(60.0)))):  # out through the top
        vee = PlacedTailSurface("vtail", "ruddervator", dataclasses.replace(flat, dihedral_deg=dihedral))
        start = wing_parts.panel_start_m(dataclasses.replace(layout, tail_booms=(boom,)), vee, S)
        assert start == pytest.approx(reach, abs=1e-12)


def test_a_part_on_a_flat_pod_sits_on_the_floor_of_its_formers(layout: AircraftLayout, pod: PodShape) -> None:
    """The opening (the box and half a gap all round) comes down to the cover, a web and a stringer above the skin,
    whatever the width, while it stays between the corners."""
    margin = COVER_M + MIN_WEB_M + SIDE_M
    item = _box((0.05, 0.05, 0.04), (0.5 * pod.length_m, 0.0, 0.0))
    low = seat_low(item, pod, S)
    assert low.center_m[2] - 0.020 - 0.005 == pytest.approx(-pod.height_m / 2 + margin, abs=1e-12)
    assert fits_kit_formers(low, layout, S)
    dropped = dataclasses.replace(low, center_m=(low.center_m[0], 0.0, low.center_m[2] - 1e-5))
    assert not fits_kit_formers(dropped, layout, S)
    assert not fits_kit_formers(low.at_x(0.06), layout, S)  # on the nose taper the floor is higher
    assert not fits_kit_formers(low.at_x(0.25 * pod.length_m), layout, S)  # nor with only its nose end there


def test_crutch_rails_leave_the_flat_pods_former_tabs_their_room(layout: AircraftLayout, pod: PodShape) -> None:
    """Beside the opening the crutch holds a former's tab: 3 mm in from the edge, 6 mm wide, and a 2 mm web, 11 mm in
    all. That is more than the 8 mm rail."""
    widest = pod.width_m - 2 * COVER_M - 2 * 0.011 - 0.010  # less half a component gap each side
    assert crutch_rails_fit(_box((0.05, widest - 1e-6, 0.03), (0.5 * pod.length_m, 0.0, 0.0)), layout, S)
    assert not crutch_rails_fit(_box((0.05, widest + 1e-4, 0.03), (0.5 * pod.length_m, 0.0, 0.0)), layout, S)


G1_BATTERY: Final[tuple[float, float, float]] = (0.173, 0.0865, 0.073)
BATTERIES: Final[tuple[tuple[float, float, float], ...]] = (G1_BATTERY, (0.130, 0.060, 0.050), (0.150, 0.045, 0.080))
WIDTH_STEP_M: Final[float] = 0.0005


def _battery(size: tuple[float, float, float], x_m: float, pod: PodShape) -> PlacedComponent:
    return seat_low(PlacedComponent("battery", "box", 0.9, size, (x_m, 0.0, 0.0)), pod, S)


def _builds_with(layout: AircraftLayout, battery: PlacedComponent, formers: Sequence[float]) -> bool:
    """The formers and the crutch round `battery`, with a former at each of the stations."""
    frame = _frame(layout, (0.03 * layout.pod.length_m, *formers), (battery,))
    try:
        half_formers(frame)
        crutch_part(frame)
    except KitUnavailable:
        return False
    return True


def _builds(layout: AircraftLayout, battery: PlacedComponent) -> bool:
    """With a former at each place that is hardest on the battery's opening: its aft edge just past the opening's fore
    end, its front face just short of the aft end, and one between."""
    edge = 1e-5
    fore, aft = battery.x_min - 0.005 - FORMER_T_M + edge, battery.x_max + 0.005 - edge
    return _builds_with(layout, battery, (fore, battery.center_m[0], aft))


@pytest.mark.parametrize("size", BATTERIES)
@pytest.mark.parametrize("room_m", [(0.032, 0.030), (0.050, 0.050), (0.090, 0.026)])
def test_whatever_the_fit_check_accepts_builds(g1_layout: AircraftLayout, size: tuple[float, float, float],
                                               room_m: tuple[float, float]) -> None:
    """Pods wider and taller than the battery by `room_m`, the battery in the middle and at the foremost and aftmost
    stations the check accepts (its ends then stand on the tapers)."""
    pod = PodShape.flat(size[1] + room_m[0] + 0.004, size[2] + room_m[1], 0.682)
    layout = dataclasses.replace(g1_layout, pod=pod)
    stations = [k * 1e-3 for k in range(90, 640)]
    accepted = [x for x in stations if fits_kit(_battery(size, x, pod), layout, S)]
    assert accepted and accepted[0] < 0.5 * pod.length_m < accepted[-1]
    for x in (accepted[0], 0.5 * pod.length_m, accepted[-1]):
        assert _builds(layout, _battery(size, x, pod)), (pod, x)


@pytest.mark.parametrize("size", BATTERIES)
@pytest.mark.parametrize("room_m", [(0.035, 0.0235), (0.036, 0.030), (0.050, 0.050)])
def test_a_former_standing_clear_of_the_opening_builds_too(g1_layout: AircraftLayout,
                                                           size: tuple[float, float, float],
                                                           room_m: tuple[float, float]) -> None:
    """The crutch slot of a former beside the opening shares its web with the opening up to 2 mm off. Formers from
    touching the opening to past that web, ahead of it and behind it, at the foremost and aftmost accepted stations."""
    pod = PodShape.flat(size[1] + room_m[0], size[2] + room_m[1], 0.682)
    layout = dataclasses.replace(g1_layout, pod=pod)
    accepted = [x for x in (k * 1e-4 for k in range(900, 6400)) if fits_kit(_battery(size, x, pod), layout, S)]
    for x in (accepted[0], 0.5 * pod.length_m, accepted[-1]):
        battery = _battery(size, x, pod)
        for off in (0.0, 1e-4, 5e-4, 1e-3, 1.9e-3, 2.1e-3):
            fore, aft = battery.x_min - 0.005 - off - FORMER_T_M, battery.x_max + 0.005 + off
            assert _builds_with(layout, battery, (fore, x, aft)), (pod, x, off)


@pytest.mark.parametrize(("x_m", "side", "off_m"), [(0.4491, "aft", 1e-4), (0.4491, "aft", 1e-3),
                                                    (0.265, "fore", 1e-4), (0.265, "fore", 2e-4)])
def test_the_g1_batterys_known_slivers_are_refused_not_accepted(g1_layout: AircraftLayout, x_m: float, side: str,
                                                                off_m: float) -> None:
    """The reviewer's cases on the G1's 121.5 x 96.5 x 682 mm pod: the crutch cannot be cut, so the check says no."""
    pod = PodShape.flat(0.1215, 0.0965, 0.682)
    layout, battery = dataclasses.replace(g1_layout, pod=pod), _battery(G1_BATTERY, x_m, pod)
    former = battery.x_max + 0.005 + off_m if side == "aft" else battery.x_min - 0.005 - off_m - FORMER_T_M
    assert not _builds_with(layout, battery, (former,))
    assert not fits_kit(battery, layout, S)


@pytest.mark.parametrize("size", BATTERIES)
def test_the_narrowest_accepted_pod_is_the_narrowest_that_builds(g1_layout: AircraftLayout,
                                                                 size: tuple[float, float, float]) -> None:
    def layout_of(width: float) -> AircraftLayout:
        return dataclasses.replace(g1_layout, pod=PodShape.flat(width, size[2] + 0.040, 0.682))

    widths = [size[1] + 0.010 + k * WIDTH_STEP_M for k in range(80)]
    narrowest = next(w for w in widths
                     if fits_kit(_battery(size, 0.341, layout_of(w).pod), layout_of(w), S))
    assert _builds(layout_of(narrowest), _battery(size, 0.341, layout_of(narrowest).pod))
    slimmer = layout_of(narrowest - WIDTH_STEP_M)
    assert not _builds(slimmer, _battery(size, 0.341, slimmer.pod))
    assert narrowest == pytest.approx(size[1] + 0.010 + 2 * (COVER_M + 0.011), abs=WIDTH_STEP_M)  # G1: 121.5 mm


def test_every_flat_former_is_one_piece_with_its_tabs(layout: AircraftLayout, pod: PodShape) -> None:
    """A battery through the pod opens the formers it crosses and leaves each half in one piece. The opening is 5 mm
    larger all round, but below it ends right under the 3 mm tray, which stands on the lower former."""
    battery = PlacedComponent("battery", "box", 0.9, (0.3 * pod.length_m, 0.6 * pod.width_m, 0.6 * pod.height_m),
                              (0.5 * pod.length_m, 0.0, 0.0))
    parts: list[KitPart] = half_formers(_frame(layout, _stations(pod), (battery,)))
    assert [p.label for p in parts] == [f"F-{i:02d}{s}" for i in range(1, 5) for s in "UL"]
    half_y, half_z = 0.3 * pod.width_m, 0.3 * pod.height_m
    opening = rect_face(-half_y - 0.005, -half_z - 0.003, half_y + 0.005, half_z + 0.005)
    assert all(_area(p.outline.intersect(opening)) < AREA_TOL_M2 for p in parts if p.label.startswith("F-02"))
    seat = rect_face(-half_y - 0.005, -half_z - 0.004, half_y + 0.005, -half_z - 0.003)
    assert _area(next(p for p in parts if p.label == "F-02L").outline.intersect(seat)) == pytest.approx(seat.area)
