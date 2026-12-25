"""Task 6: `build_kit` assembles every part, tube and strip of the laser-cut kit; `kit_mass_items` weighs it."""

import dataclasses
import math

import numpy as np
import pytest

from src.schemas.fabrication import TubeStock
from src.tools.aero_cad import components
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import FUSELAGE_PROFILE, TAIL_AIRFOIL_NAME, fuselage_radius_at
from src.tools.fabrication.build_kit import MITRE_LABELS, build_kit, socket_end_m, spar_tubes
from src.tools.fabrication.covering import kit_covering
from src.tools.fabrication.fittings import join_notes
from src.tools.fabrication.formers import STRINGER_COUNT
from src.tools.fabrication.fuselage_parts import former_stations, socket_axis_m
from src.tools.fabrication.kit import Kit, KitUnavailable, TubePart
from src.tools.fabrication.kit_export import FORMER_TAB_GLUE_NOTE, build_sheet_text
from src.tools.fabrication.kit_mass import kit_mass_items, kit_mass_kg, residual_gear_item, tube_item
from src.tools.fabrication.tubes import SparPlan, SparSegment
from src.tools.fabrication.boom_parts import boom_parts
from src.tools.fabrication.wing_parts import panel_rib_stations, spar_depth_at, spar_member_at
from src.tools.fabrication.wing_stiffness import dbox_material_m2, dbox_web_x_m
from src.tools.gear import GEAR_FRACTION
from tests.sizing_helpers import sizing_output_gear
from tests.kit_helpers import SETTINGS, USABLE_LONG_M, USABLE_SHORT_M, _assert_kit_clear
from tests.cad_helpers import _build, _placed
from tests.cad_helpers import _fitted_layout, part_solid, tube_solid
from tests.cad_helpers import real_components

MASS_REL = 1e-6
INERTIA_REL = 1e-3
PIN_REACH_M = 0.020  # R18: the pin runs this far outboard of the root doubler
RIM_ALLOWANCE_M = 0.003  # a square-cut tube end may stop this far short so its leaning rim clears a rib


# Task 7: saved g2's kit refuses at WR-01 (`test_saved_g2_kit_refuses_at_its_root_doubler`); g1 keeps this covered.
KIT_CASES: list[str] = ["g1"]
# Task 7 (K-40..K-45): saved g2 (19.4 kg quadplane): with the wing bolt searched too (an M3 forward gives the pin a
# lever it bears), no bolt and pin pair meets the sourced e/d in its root doubler: the best pin hole is at e/d 1.50.
# Task 7 (K-47): the refusal flattened to "WR-01: <bolt reason>; pin: <pin reason>".
G2_PIN_REFUSAL = (
    "WR-01: the best wing bolt, M3 at 35 % chord (M3 to M5, then M2.5 at 27.5 to 50 % searched), passes; pin: no "
    "station from 70 % to 20 % chord passes, the best, 70 % chord, gives e/d 1.49 (anti-rotation pin hole edge "
    "distance 9.7 mm < 16.3 mm (e/d 1.49 < 2.5, ANC-18 2.9050)); the 2 mm fallback pin rod was tried too")
# Task 6 (Task 17 re-pin): e/d 1.50 -> 1.49, the R31 pin takes the gust; master merge: Task 11c's wording (the M2.5
# fallback bolt searched, the 2 mm fallback pin rod tried) with the gust's e/d
def test_saved_g2_kit_refuses_at_its_root_doubler(kit_designs, g2_kit_inputs):
    """Task 7 (replaces the g2 kit fixture): the quadplane's kit is refused, naming the root doubler, its best e/d and
    station."""
    with pytest.raises(KitUnavailable) as err:
        _build(kit_designs, g2_kit_inputs, "g2")
    assert str(err.value) == G2_PIN_REFUSAL


def _items(kit) -> dict[str, mp.MassItem]:
    return {i.name: i for i in kit_mass_items(kit, SETTINGS)}


def _assert_item_matches(item: mp.MassItem, oracle: mp.MassItem, label: str) -> None:
    assert item.mass_kg == pytest.approx(oracle.mass_kg, rel=MASS_REL), label
    scale = max(abs(c) for c in oracle.cg_m)
    assert np.allclose(item.cg_m, oracle.cg_m, rtol=0.0, atol=MASS_REL * scale), label
    tensor, expected = np.array(item.inertia_kgm2), np.array(oracle.inertia_kgm2)
    assert np.abs(tensor - expected).max() <= INERTIA_REL * np.abs(expected).max(), label


# ------------------------------------------------------------------------------------------ group ---
def test_group_3_is_unavailable(kit_designs, g1_kit_inputs):
    sizing = kit_designs["g3"][0]
    assert sizing.dod_group == 3
    layout, airfoil = g1_kit_inputs[0], g1_kit_inputs[1]
    with pytest.raises(KitUnavailable, match="Group 1–2"):
        build_kit(sizing, layout, airfoil, (), SETTINGS)


@pytest.mark.parametrize("case", KIT_CASES)
def test_every_reference_design_in_group_1_2_gets_a_kit(case, request):
    """g1 (4.1 kg fixed wing) and g2 (19.4 kg quadplane) with real components: nothing intersects but the
    centreline mitre of the sockets and the spar roots inside them (R14)."""
    kit = request.getfixturevalue(f"{case}_kit")
    spar = request.getfixturevalue(f"{case}_kit_inputs")[2]
    assert kit.spar == spar
    assert kit.parts and kit.tubes and kit.linear
    _assert_kit_clear(kit)


def test_only_the_centreline_mitre_is_exempt():
    assert set(MITRE_LABELS) == {"SK-R", "SK-L", "SP-R1", "SP-L1"}


@pytest.mark.parametrize("case", KIT_CASES)
def test_same_side_socket_and_spar_root_do_not_intersect(case, request):
    kit = request.getfixturevalue(f"{case}_kit")
    by = {t.label: t for t in kit.tubes}
    for side in "RL":
        common = tube_solid(by[f"SK-{side}"]).intersect(tube_solid(by[f"SP-{side}1"]))
        pieces = common if isinstance(common, list) else ([] if common is None else [common])
        assert sum(p.volume for p in pieces) < 1e-12


def test_every_part_fits_the_bed(g1_kit, g1_hand_kit):
    # Task 7: saved g2's kit refuses at WR-01 (`test_saved_g2_kit_refuses_at_its_root_doubler`); g1 keeps this covered; g1_hand's D-box kit replaces it
    for kit in (g1_kit, g1_hand_kit):
        for part in kit.parts:
            size = part.outline.bounding_box().size
            long, short = max(size.X, size.Y), min(size.X, size.Y)
            assert long <= USABLE_LONG_M + 1e-9 and short <= USABLE_SHORT_M + 1e-9, part.label


def test_joins_describe_every_split(g1_kit, g1_hand_kit):
    # Task 7: saved g2's kit refuses at WR-01 (`test_saved_g2_kit_refuses_at_its_root_doubler`).
    # Task 8: K-51 -- g1's crutch fitted the bed whole (its nose rail slivers trimmed: 601.0 -> 586.8 mm). Task 6
    # (Task 17 re-pin): saved g1's kit pod widens 165.9 -> 180.9 mm for its 6-layer overwrap under the V_C gust, its
    # crutch grows to 596.3 mm (> the 590 mm usable bed) and splits again (task17-logs/d/saved-g1-kit-probe.log).
    # Payload placement Phase A split it too (the LiDAR inside). Master merge: saved g1 on the Raptor at root x1.06
    # (conftest `kit_designs`) splits at x = 0.398 m (merge-logs/g1-kits-probe.log)
    assert g1_kit.joins == ("C-1a + C-1b: dovetail + doubler C-1-D1 at x = 0.398 m",)
    for kit in (g1_kit, g1_hand_kit):
        assert kit.joins == join_notes(kit.parts) and len({p.label for p in kit.parts}) == len(kit.parts)
    assert g1_hand_kit.joins


def test_kit_is_deterministic(kit_designs, g1_kit_inputs, g1_kit):
    again = _build(kit_designs, g1_kit_inputs, "g1")
    assert [p.label for p in again.parts] == [p.label for p in g1_kit.parts]
    assert [p.area_m2 for p in again.parts] == [p.area_m2 for p in g1_kit.parts]
    assert [t.label for t in again.tubes] == [t.label for t in g1_kit.tubes]
    assert [(i.name, i.mass_kg) for i in kit_mass_items(again, SETTINGS)] == [
        (i.name, i.mass_kg) for i in kit_mass_items(g1_kit, SETTINGS)
    ]


# ------------------------------------------------------------------------------------------ tubes ---
def _axis_point(layout, side: float, y: float, fraction: float = 0.25):
    x, z = socket_axis_m(layout, y, fraction)
    return np.array([x, side * y, z])


def _tube_end(tube: TubePart):
    return np.array(tube.start_m) + tube.length_m * np.array(tube.axis)


@pytest.mark.parametrize("case", KIT_CASES)
def test_spar_members_telescope_with_bonded_overlaps(case, request):
    """R18: each inner member reaches min_insertion_diameters x its OD into its outer member; the root runs
    from the centreline (inside the socket) to the first step."""
    kit = request.getfixturevalue(f"{case}_kit")
    layout, _, spar, _ = request.getfixturevalue(f"{case}_kit_inputs")
    by = {t.label: t for t in kit.tubes}
    for side, name in ((1.0, "R"), (-1.0, "L")):
        assert f"SP-{name}{len(spar.segments) + 1}" not in by
        previous_end = _axis_point(layout, side, 0.0)
        for k, seg in enumerate(spar.segments):
            member = by[f"SP-{name}{k + 1}"]
            assert member.role == "spar" and member.tube == seg.tube
            end = _tube_end(member)
            assert np.allclose(np.cross(end - _axis_point(layout, side, 0.0), member.axis), 0.0, atol=1e-9)
            assert seg.y_end_m - RIM_ALLOWANCE_M <= abs(end[1]) <= seg.y_end_m + 1e-9  # trimmed clear of a rib
            overlap = 0.0 if k == 0 else SETTINGS.min_insertion_diameters * seg.tube.od_m
            start = previous_end - overlap * np.array(member.axis)  # from the outer member's actual end
            assert member.start_m == pytest.approx(tuple(start), abs=1e-9)
            previous_end = end


@pytest.mark.parametrize("case", KIT_CASES)
def test_sockets_run_from_the_centreline_to_the_skin_joint(case, request):
    kit = request.getfixturevalue(f"{case}_kit")
    layout, _, spar, _ = request.getfixturevalue(f"{case}_kit_inputs")
    by = {t.label: t for t in kit.tubes}
    for side, name in ((1.0, "R"), (-1.0, "L")):
        socket = by[f"SK-{name}"]
        assert socket.role == "socket" and socket.tube == spar.socket
        assert socket.start_m == pytest.approx(tuple(_axis_point(layout, side, 0.0)), abs=1e-9)
        end = socket_end_m(layout, spar)
        assert spar.joint_y_m - RIM_ALLOWANCE_M < end < spar.joint_y_m
        assert _tube_end(socket) == pytest.approx(_axis_point(layout, side, end), abs=1e-9)


def test_pins_run_from_the_plate_to_past_the_root_doubler(g1_kit, g1_kit_inputs):
    layout, _, spar, _ = g1_kit_inputs
    parts, by = {p.label: p for p in g1_kit.parts}, {t.label: t for t in g1_kit.tubes}
    t_plate, t_doubler = SETTINGS.sheet_for("plate").thickness_m, SETTINGS.sheet_for("doubler").thickness_m
    inner = parts["WM-R"].location.position.Y - t_plate
    outer = spar.joint_y_m + t_doubler + PIN_REACH_M
    for side, name in ((1.0, "R"), (-1.0, "L")):
        pin = by[f"PN-{name}"]
        # Task 7: K-42's 3 mm rod at 45 % chord behind an M3 bolt (K-45). Task 11c: saved g1 on the NextVision
        # Raptor has a root too shallow for them at e/d 2.5, so it takes the fallbacks: a 2 mm rod at 50 %, behind an
        # M2.5 at 40 %
        # Master merge: saved g1 at root x1.06 under the gust: the 2 mm fallback rod at 60 %, behind an M2.5 at 45 %
        # (merge-logs/g1-kits-probe.log)
        assert pin.role == "pin" and (pin.tube.od_m, pin.tube.id_m) == (0.002, 0.0)
        assert spar.pin.chord_fraction == pytest.approx(0.60)
        station = spar.pin.chord_fraction
        assert pin.start_m == pytest.approx(tuple(_axis_point(layout, side, inner, station)), abs=1e-9)
        assert _tube_end(pin) == pytest.approx(_axis_point(layout, side, outer, station), abs=1e-9)


def test_booms_and_tail_spars_are_in_the_kit(g1_kit, g2_lift_booms):
    def labels(tubes) -> list[str]:
        return sorted(t.label for t in tubes if t.role in ("tail_boom", "lift_boom", "tail_spar"))

    assert labels(g1_kit.tubes) == ["TB-1", "TS-HL", "TS-HR", "TS-V"]
    # Task 7: saved g2's kit refuses at WR-01; its lift booms are still cut from its spar plan (`boom_parts`)
    assert labels(g2_lift_booms) == ["LB-L", "LB-R"]


@pytest.mark.parametrize("case", KIT_CASES)
def test_tail_spars_run_out_as_far_as_the_tail_depth_admits(case, request):
    """Each tail spar reaches the tip, or the station where the tail grows too thin for it (never 'one rib')."""
    kit = request.getfixturevalue(f"{case}_kit")
    layout = request.getfixturevalue(f"{case}_kit_inputs")[0]
    tail = load_airfoil(TAIL_AIRFOIL_NAME)
    by = {t.label: t for t in kit.tubes}
    for label, surface, coord, origin in (("TS-HR", layout.htail, 1, 0.0), ("TS-V", layout.vtail, 2, layout.vtail.z_root_m)):
        spar = by[label]
        reach = _tube_end(spar)[coord] - origin
        depth = spar_depth_at(surface, tail, SETTINGS, root_doubler_m=None)
        assert depth(reach) >= spar.tube.od_m - 1e-6, label
        assert reach == pytest.approx(surface.semi_span_m, abs=1e-6) or depth(reach + 0.005) < spar.tube.od_m, label


# ----------------------------------------------------------------------------------------- linear ---
def test_stringers_run_between_the_first_and_last_former(kit_designs, g1_kit, g1_kit_inputs):
    layout, _, spar, _ = g1_kit_inputs
    stations = former_stations(layout, spar, SETTINGS, _placed(kit_designs, "g1", layout))
    stringers = [s for s in g1_kit.linear if s.kind == "stringer"]
    runs: dict[str, list] = {}  # Phase A Task 6: a stringer under g1's LiDAR belly window comes in pieces a, b
    for s in stringers:
        runs.setdefault(s.label.rstrip("ab"), []).append(s)
    assert len(runs) == STRINGER_COUNT
    t_former, side = SETTINGS.sheet_for("former").thickness_m, SETTINGS.stringer_side_m
    first, last = stations[1], stations[-1] + t_former
    for pieces in runs.values():
        start, end = min(pieces, key=lambda s: s.start_m[0]).start_m, max(pieces, key=lambda s: s.end_m[0]).end_m
        assert start[0] == pytest.approx(first) and end[0] == pytest.approx(last)
        for x, (_, y, z) in ((first, start), (last, end)):
            r_in = fuselage_radius_at(layout, x) - SETTINGS.fuselage_cover_thickness_m
            assert math.hypot(y, z) == pytest.approx(r_in - side / 2.0, abs=1e-9)
    for s in stringers:
        assert s.section_area_m2 == pytest.approx(side**2)
        assert s.length_m == pytest.approx(math.dist(s.start_m, s.end_m))


def test_le_and_te_strips_per_panel_and_tail_surface(g1_kit):
    for kind in ("le", "te"):
        strips = sorted(s.label for s in g1_kit.linear if s.kind == kind)
        assert strips == sorted(f"{kind.upper()}-{s}" for s in ("WR", "WL", "HR", "HL", "V"))


# ------------------------------------------------------------------------------------------- mass ---
def test_plate_mass_matches_extruded_solid(g1_kit):
    items = _items(g1_kit)
    for part in g1_kit.parts:
        density = SETTINGS.sheet_for(part.family).density_kg_m3
        oracle = mp.solid_item(part.label, part_solid(part, SETTINGS), density)
        _assert_item_matches(items[part.label], oracle, part.label)


def test_tube_mass_matches_hollow_solid(g1_kit):
    # Task 7: saved g2's kit refuses at WR-01 (`test_saved_g2_kit_refuses_at_its_root_doubler`); g1 keeps this covered
    items = _items(g1_kit)
    for tube in g1_kit.tubes:
        oracle = mp.solid_item(tube.label, tube_solid(tube), SETTINGS.carbon_density_kg_m3)
        _assert_item_matches(items[tube.label], oracle, tube.label)


def test_tube_item_follows_an_oblique_axis():
    direction = np.array([0.3, 0.8, -0.2])
    axis = tuple(float(v) for v in direction / np.linalg.norm(direction))
    tube = TubePart("T", "spar", SETTINGS.tubes[5], 0.4, (0.1, -0.2, 0.05), axis)
    density = SETTINGS.carbon_density_kg_m3
    item = tube_item("T", tube.tube.area_m2 * tube.length_m * density, tube.start_m, tube.axis, tube.length_m,
                     tube.tube.od_m, tube.tube.id_m)
    _assert_item_matches(item, mp.solid_item("T", tube_solid(tube), density), "oblique tube")


def _frustum_area(layout) -> float:
    length = layout.fuselage_length_m
    xs = [0.0, *(f * length for f, _ in FUSELAGE_PROFILE), length]
    rs = [fuselage_radius_at(layout, x) for x in xs]
    return sum(math.pi * (r0 + r1) * math.hypot(x1 - x0, r1 - r0) for x0, x1, r0, r1 in zip(xs, xs[1:], rs, rs[1:]))


@pytest.mark.parametrize("case", KIT_CASES)
def test_kit_mass_is_sum_of_parts_tubes_stock_covering_and_glue(case, request):
    kit = request.getfixturevalue(f"{case}_kit")
    layout = request.getfixturevalue(f"{case}_kit_inputs")[0]
    items = kit_mass_items(kit, SETTINGS)
    by = {i.name: i for i in items}
    assert len(by) == len(items)
    assert kit_mass_kg(kit, SETTINGS) == pytest.approx(sum(i.mass_kg for i in items), rel=1e-12)
    structure = [by[p.label] for p in kit.parts] + [by[t.label] for t in kit.tubes] + [by[s.label] for s in kit.linear]
    structure += [by[c.label] for c in kit.covering if c.kind == "dbox"]  # glued balsa joins the glue base
    glue = by["glue_hardware"]
    assert glue.mass_kg == pytest.approx(SETTINGS.glue_fraction * sum(i.mass_kg for i in structure), rel=1e-12)
    assert glue.cg_m == pytest.approx(mp.combine(structure).cg_m, abs=1e-12)
    assert kit.film_area_m2 == pytest.approx(2.0 * _exposed_planform_m2(layout, kit), rel=1e-9)  # M3
    assert kit.film_area_m2 < 2.0 * (layout.wing.area_m2 + layout.htail.area_m2 + layout.vtail.area_m2)
    windows_m2 = sum(w.area_m2 for w in kit.windows)  # Phase A Task 6: g1's LiDAR belly window is cut out
    assert kit.fuselage_cover_area_m2 == pytest.approx(_frustum_area(layout) - windows_m2, rel=1e-6)
    film = sum(i.mass_kg for n, i in by.items() if n.startswith("film_"))
    assert film == pytest.approx(SETTINGS.film_kg_m2 * kit.film_area_m2, rel=1e-9)
    cover = SETTINGS.fuselage_cover_kg_m2 * kit.fuselage_cover_area_m2
    assert by["fuselage_cover"].mass_kg == pytest.approx(cover, rel=1e-9)
    named = {p.label for p in kit.parts} | {t.label for t in kit.tubes} | {s.label for s in kit.linear}
    expected_extra = {"glue_hardware", "fuselage_cover", "film_wing", "film_htail", "film_vtail", "OW-1"}
    assert set(by) - named == expected_extra | ({"dbox_wing"} if kit.spar.dbox else set())
    assert by["OW-1"].mass_kg == pytest.approx(kit.overwrap.mass_kg, rel=1e-12)  # R24: its own mass, glue-free


def _exposed_m2(surface, start_m: float) -> float:
    """Surface area outboard of `start_m` (both panels of a symmetric surface): a trapezoid per panel, in its
    dihedral plane (the film covers the true surface, 1 / cos(dihedral) more than the projected planform)."""
    panels = 2.0 if surface.is_symmetric else 1.0
    slope = 1.0 / math.cos(math.radians(surface.dihedral_deg)) if surface.is_symmetric else 1.0
    return panels * slope * 0.5 * (surface.chord_at(start_m) + surface.chord_at(surface.semi_span_m)) * (
        surface.semi_span_m - start_m)


def _exposed_planform_m2(layout, kit) -> float:
    from src.tools.fabrication.tail_parts import fin_start_m, tail_root_radius_m

    return (_exposed_m2(layout.wing, kit.spar.joint_y_m) + _exposed_m2(layout.htail, tail_root_radius_m(layout))
            + _exposed_m2(layout.vtail, fin_start_m(layout, SETTINGS)))


def test_film_sits_on_the_exposed_wing_planform_centroid(g1_kit, g1_kit_inputs):
    """M3: the film covers the planform outboard of the skin joint, not the part inside the pod."""
    wing = g1_kit_inputs[0].wing
    c0, c1 = wing.chord_at(g1_kit.spar.joint_y_m), wing.chord_at(wing.semi_span_m)
    x_centroid = wing.x_le_root_m + (c0 * c0 + c0 * c1 + c1 * c1) / (3 * (c0 + c1))
    item = _items(g1_kit)["film_wing"]
    assert item.cg_m[0] == pytest.approx(x_centroid, rel=1e-9)
    assert item.cg_m[1] == pytest.approx(0.0, abs=1e-12)


def test_residual_gear_item_is_the_gear_fraction_over_the_pod(kit_designs, g2_kit_inputs):
    sizing, layout = kit_designs["g2"][0], g2_kit_inputs[0]
    item = residual_gear_item(sizing, layout, sizing_output_gear(sizing))
    assert item.name == "landing_gear"
    assert item.mass_kg == pytest.approx(GEAR_FRACTION[sizing.airframe_topology] * sizing.mtow_kg)
    assert item.cg_m == pytest.approx((layout.fuselage_length_m / 2.0, 0.0, 0.0))
    expected = mp.cylinder_item("landing_gear", item.mass_kg, item.cg_m, layout.fuselage_length_m,
                                layout.fuselage_diameter_m)
    assert np.allclose(item.inertia_kgm2, expected.inertia_kgm2, rtol=1e-12, atol=0.0)


# ------------------------------------------------------------------------------------ fix round ---

def test_kit_requires_its_covering_and_derives_the_areas(g1_kit):
    field = next(f for f in dataclasses.fields(Kit) if f.name == "covering")
    assert field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING
    assert {f.name for f in dataclasses.fields(Kit)}.isdisjoint({"film_area_m2", "fuselage_cover_area_m2"})
    assert g1_kit.film_area_m2 == sum(c.area_m2 for c in g1_kit.covering if c.kind == "film")
    assert g1_kit.fuselage_cover_area_m2 == sum(c.area_m2 for c in g1_kit.covering if c.kind == "fuselage")


def test_inner_member_overlap_survives_a_trimmed_outer_end(g1_kit_inputs):
    """R18 after a trim: a step just inboard of a rib pulls the outer end in; the inner member still reaches
    min_insertion_diameters x its OD inside the outer member's actual end."""
    layout, _, spar, settings = g1_kit_inputs
    joint, semi = spar.joint_y_m, layout.wing.semi_span_m
    station = panel_rib_stations(joint, semi)[2]
    step = station - settings.sheet_for("rib").thickness_m / 2.0 + 0.0002  # the rib's inner face is inboard of it
    outer, inner = TubeStock(od_m=0.012, id_m=0.010), TubeStock(od_m=0.010, id_m=0.008)
    plan = SparPlan((SparSegment(outer, joint, step), SparSegment(inner, step, semi)), spar.socket, joint, joint,
                    spar.centre_moment_nm, spar.pin)
    by = {t.label: t for t in spar_tubes(layout, plan, settings)}
    end = _tube_end(by["SP-R1"])
    assert end[1] < step - 1e-6  # trimmed
    axis = np.array(by["SP-R2"].axis)
    overlap = float(np.dot(end - np.array(by["SP-R2"].start_m), axis))
    assert overlap >= settings.min_insertion_diameters * inner.od_m - 1e-9


@pytest.fixture(scope="module")
def g2_lift_booms(kit_designs, g2_kit_inputs) -> list[TubePart]:
    """Task 7: saved g2's kit refuses at WR-01; its lift booms come from its spar plan as `build_kit` cuts them."""
    layout, _, spar, settings = g2_kit_inputs
    motors = tuple(components.vtol_motors(kit_designs["g2"][1], layout))
    _, tubes = boom_parts(layout, spar, settings, motors, lift_thrust_n=kit_designs["g2"][0].vtol_thrust_per_motor_n)
    return [t for t in tubes if t.role == "lift_boom"]


def test_g2_lift_booms_are_strength_sized(g2_lift_booms):
    lift = g2_lift_booms
    mass = sum(t.tube.area_m2 * t.length_m * SETTINGS.carbon_density_kg_m3 for t in lift)
    assert len(lift) == 2 and mass < 1.0  # R13's widest stock tube weighed 1.18 kg


def test_g2_lift_booms_are_stiff_enough(g2_lift_booms):
    """R22: the hand estimate (68.8 N at 0.691 m needs I >= 1.56e-8 m^4) gives 32 x 28 mm."""
    for tube in g2_lift_booms:
        assert (round(tube.tube.od_m * 1e3), round(tube.tube.id_m * 1e3)) == (32, 28)


# ------------------------------------------------------------------------------------------- D-box (R45) ---
def test_dbox_covering_area_and_mass(dbox_stand_in_designs, dbox_stand_in_kit_inputs):
    # Arrange: a non-default wood density, so a missing areal-density mapping cannot pass by coincidence
    # Task 7: on saved g1_hand's D-box wing (saved g2's kit refuses at WR-01). D-box stand-in (Task 17, coordinator
    # ruling): under the V_C gust no reference wing needs a D-box; see cad_helpers.DBOX_STAND_IN_SETTINGS
    layout, airfoil, _, stand_in = dbox_stand_in_kit_inputs
    settings = stand_in.model_copy(update={"stringer_density_kg_m3": 200.0})
    design = dbox_stand_in_designs
    kit = build_kit(design["g1_hand"][0], layout, airfoil, _placed(design, "g1_hand", layout), settings)
    # Act
    by = {i.name: i for i in kit_mass_items(kit, settings)}
    # Assert: the area is the D-box material area (independently integrated in test_wing_stiffness)
    assert kit.spar.dbox and kit.dbox_area_m2 == pytest.approx(
        dbox_material_m2(kit.spar, airfoil, layout.wing.semi_span_m, layout.wing.chord_at, settings), rel=1e-9)
    assert kit.spar.dbox_thickness_m in settings.dbox_sheet_thickness_m
    dbox_kg = kit.dbox_area_m2 * kit.spar.dbox_thickness_m * 200.0
    assert by["dbox_wing"].mass_kg == pytest.approx(dbox_kg, rel=1e-9)
    structure = [by[p.label] for p in kit.parts] + [by[t.label] for t in kit.tubes] + [by[s.label] for s in kit.linear]
    glue_base = sum(i.mass_kg for i in structure) + dbox_kg  # glued wood; film and fuselage cover are not
    assert by["glue_hardware"].mass_kg == pytest.approx(settings.glue_fraction * glue_base, rel=1e-9)


@pytest.fixture(scope="module")
def dbox_stand_in_kit(dbox_stand_in_designs, dbox_stand_in_kit_inputs):
    """Saved g1_hand's kit with the D-box stand-in settings (Task 17, coordinator ruling: under the V_C gust no
    reference wing needs a D-box; `cad_helpers.DBOX_STAND_IN_SETTINGS`)."""
    layout, airfoil, _, settings = dbox_stand_in_kit_inputs
    design = dbox_stand_in_designs
    return build_kit(design["g1_hand"][0], layout, airfoil, _placed(design, "g1_hand", layout), settings)


def test_dbox_strip_spans_the_leading_edge_to_the_web_on_both_panels(dbox_stand_in_kit, dbox_stand_in_kit_inputs):
    # Arrange (Task 7: on saved g1_hand's D-box wing; saved g2's kit refuses at WR-01). D-box stand-in (Task 17)
    layout, _, spar, settings = dbox_stand_in_kit_inputs
    cover = next(c for c in dbox_stand_in_kit.covering if c.kind == "dbox")
    wing, root = layout.wing, spar.joint_y_m
    c_root = wing.chord_at(root)
    web_x = wing.x_le_root_m + dbox_web_x_m(c_root, spar_member_at(spar, root).od_m, settings)
    # Act
    box = cover.surface.bounding_box()
    root_edge = [v for v in cover.surface.vertices() if abs(abs(v.Y) - root) < 1e-9]
    # Assert: both panels, from the joint to the tip, from the leading edge back to the root web
    assert cover.label == "dbox_wing"
    assert box.max.Y == pytest.approx(wing.semi_span_m, abs=1e-9) and box.min.Y == pytest.approx(-wing.semi_span_m, abs=1e-9)
    assert sorted(v.X for v in root_edge if v.Y > 0) == pytest.approx(
        [wing.x_le_root_m, web_x], abs=1e-9)
    assert cover.area_m2 > 2.0 * cover.surface.area  # the web and both faces of the sheet


def test_kit_without_dbox_has_no_dbox_covering(g1_hand_kit_inputs, g1_hand_kit):
    # Arrange: the g1_hand inputs with the D-box switched off, independent of any design's reversal margin (Task 7:
    # saved g2's kit refuses at WR-01)
    layout, airfoil, spar, settings = g1_hand_kit_inputs
    plain_spar = dataclasses.replace(spar, dbox_thickness_m=None)
    # Act
    covering = kit_covering(layout, airfoil, plain_spar, settings)
    plain = dataclasses.replace(g1_hand_kit, spar=plain_spar, covering=covering)
    # Assert
    assert "dbox" not in {c.kind for c in covering} and plain.dbox_area_m2 == 0.0
    assert "dbox_wing" not in {i.name for i in kit_mass_items(plain, SETTINGS)}


# The matched-propulsion reference designs whose kit is refused (user, 2026-11-25: "accept, kit fixes later"); the kit
# tests above run on their saved pre-matching records (conftest `kit_designs`).
# 2026-12-02 electrical re-baseline: g1 builds its kit again (named avionics placed individually, 4.11 kg), so it left
# this list (`test_g1_builds_its_kit_again`).
# Step 1 re-baseline (kit-fix spec §5.1): g2 books its rounded 12S20P pack, sizes to 25.107 kg (Group 3) and is
# refused for its group before the pin check (was: anti-rotation pin overloads even a 5 mm rod).
# Task 6 (kit-fix, ruling K-31): g1_hand left this list. The D-box ladder's 3 mm sheet cures its aileron reversal, and
# its kit nests and exports (`test_dbox_ladder.test_g1_hand_ladder_kit_nests_and_exports`).
MATCHED_NO_KIT_REASONS: dict[str, str] = {
    "g2": "laser-cut construction covers Group 1",
    "g2_vtail": "laser-cut construction covers Group 1",
}


@pytest.mark.parametrize("case", sorted(MATCHED_NO_KIT_REASONS))
def test_matched_reference_designs_build_no_kit_and_say_why(case, designs):
    sizing, bom = designs[case]
    layout = _fitted_layout(sizing, bom, with_propeller=sizing.airframe_layout != "pod_boom_tractor")
    placed = (*real_components(designs, case, layout), *components.vtol_motors(bom, layout))
    with pytest.raises(KitUnavailable, match=MATCHED_NO_KIT_REASONS[case]):
        build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, SETTINGS)


def test_g1_builds_its_kit_again(round_lever_end_designs):
    """Task 17 group (d): at the default knobs the V_C gust refuses the live g1's kit (no socket sleeves its insert
    roots); at its capacity levers' end, root x1.06 (`LEVER_END_KNOBS`), it builds again."""
    sizing, bom = round_lever_end_designs["g1"]
    layout = _fitted_layout(sizing, bom)
    placed = (*real_components(round_lever_end_designs, "g1", layout), *components.vtol_motors(bom, layout))
    assert build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, SETTINGS).parts


def test_build_sheet_says_to_glue_the_former_tabs_into_the_crutch(g1_kit):
    """Ruling K-53: the crutch rail minimum (R28) counts a former-tab slot as closed by its glued tab."""
    assert FORMER_TAB_GLUE_NOTE in build_sheet_text(g1_kit, SETTINGS, {})
