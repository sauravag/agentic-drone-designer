"""Task 6: `build_kit` assembles every part, tube and strip of the laser-cut kit; `kit_mass_items` weighs it."""

import dataclasses
import math

import numpy as np
import pytest

from src.schemas.fabrication import TubeStock
from src.tools.aero_cad import components
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME
from src.tools.fabrication.build_kit import MITRE_LABELS, build_kit, socket_end_m, spar_tubes
from src.tools.fabrication.covering import kit_covering
from src.tools.fabrication.fittings import join_notes
from src.tools.fabrication.fuselage_parts import socket_axis_m
from src.tools.fabrication.kit import Kit, KitUnavailable, TubePart
from src.tools.fabrication.kit_export import FORMER_TAB_GLUE_NOTE, build_sheet_text
from src.tools.fabrication.kit_mass import kit_mass_items, kit_mass_kg, residual_gear_item, tube_item
from src.tools.fabrication.tubes import SparPlan, SparSegment
from src.tools.fabrication.wing_parts import panel_rib_stations, spar_depth_at, spar_member_at
from src.tools.fabrication.wing_stiffness import dbox_material_m2, dbox_web_x_m
from src.tools.gear import GEAR_FRACTION
from tests.sizing_helpers import sizing_output_gear
from tests.kit_helpers import SETTINGS, USABLE_LONG_M, USABLE_SHORT_M
from tests.cad_helpers import _build, _placed
from tests.cad_helpers import _fitted_layout, part_solid, tube_solid
from tests.cad_helpers import real_components

MASS_REL = 1e-6
INERTIA_REL = 1e-3
PIN_REACH_M = 0.020  # R18: the pin runs this far outboard of the root doubler
RIM_ALLOWANCE_M = 0.003  # a square-cut tube end may stop this far short so its leaning rim clears a rib


# Task 7: saved g2's kit refuses at WR-01 (`test_saved_g2_kit_refuses_at_its_root_doubler`); g1 keeps this covered.
KIT_CASES: list[str] = ["g1"]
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
    _assert_flat_kit_clear(kit)


# The flat kit's tail rods through the boom (`tail_joint`): the boom's holes for them are drilled by hand and are not
# modelled, so each shares 14 to 33 mm^3 with TB-1 by design. Named here, nothing else is exempt.
THROUGH_BOOM_RODS = frozenset({"TS-HR", "TS-HL", "TP-H", "TS-V", "TP-V", "TJ-V"})


def _flat_tail_allowance(label_a: str, label_b: str, kit) -> float:
    """What two of `kit`'s solids may share (m^3) above the 1e-12 of round-off: a through-boom rod and the boom, all
    of it; a tail root rib resting on the boom (`_resting_on_the_boom_m3`); a tail rod whose square-cut end rests on a
    tail rib's or plate's face, the wedge the product's own check allows (`tail_clash`); else nothing."""
    from src.tools.fabrication import tail_clash  # noqa: PLC0415

    if {label_a, label_b} & THROUGH_BOOM_RODS and "TB-1" in (label_a, label_b):
        return math.inf
    tubes, parts = {t.label: t for t in kit.tubes}, {p.label: p for p in kit.parts}
    if "TB-1" in (label_a, label_b):
        root = parts.get(label_b if label_a == "TB-1" else label_a)
        if root is not None and root.label in ROOTS_ON_THE_BOOM:
            return _resting_on_the_boom_m3(root, tubes["TB-1"])
    for rod_label, part_label in ((label_a, label_b), (label_b, label_a)):
        rod, part = tubes.get(rod_label), parts.get(part_label)
        if rod is not None and part is not None and rod_label.startswith(tail_clash.ROD_PREFIXES):
            return tail_clash._end_allowance_m3(rod, part, SETTINGS)
    return 0.0


# A tail's root rib stands with its flat face on the boom's crest (coordinator's ruling, 2026-12-29: HL-01 touches TB-1
# by 0.25 um, 0.0022 mm^3, a resting contact, not a clash). The fin's root part does not rest on it.
ROOTS_ON_THE_BOOM = frozenset({"HR-01", "HL-01"})


def _resting_on_the_boom_m3(root, boom) -> float:
    """What a flat face pressed `tail_clash.ON_FACE_M` (the product's own "rests on it" tolerance) into the boom's
    cylinder shares with it: L (2/3) c d, a parabolic segment of depth d and chord c = 2 sqrt(2 R d) along the contact
    length L (the rib's length along the boom), R the boom's outer radius. Check on g1: d = 0.25 um, R = 12.5 mm,
    L = 74 mm gives 0.0019 mm^3, the 0.0022 mm^3 measured; at 1 um, about 0.016 mm^3."""
    from src.tools.fabrication.tail_clash import ON_FACE_M  # noqa: PLC0415

    radius, depth = 0.5 * boom.tube.od_m, ON_FACE_M
    box = part_solid(root, SETTINGS).bounding_box()
    chord = 2.0 * math.sqrt(2.0 * radius * depth)
    return (box.max.X - box.min.X) * (2.0 / 3.0) * chord * depth


def _assert_flat_kit_clear(kit) -> None:
    """`kit_helpers._assert_kit_clear` (no two parts or tubes share more than 1e-12 m^3 but the centreline mitre and a
    spar root in its socket, `build_kit.clash_exempt`) with the flat kit's two allowances (`_flat_tail_allowance`)."""
    import itertools  # noqa: PLC0415

    from src.tools.fabrication.build_kit import clash_exempt  # noqa: PLC0415
    from tests.test_fabrication_fuselage import _common_volume  # noqa: PLC0415

    tubes = {t.label: t for t in kit.tubes}
    solids = [(p.label, part_solid(p, SETTINGS)) for p in kit.parts] + [(t.label, tube_solid(t)) for t in kit.tubes]
    for (la, a), (lb, b) in itertools.combinations(solids, 2):
        if la in tubes and lb in tubes and clash_exempt(tubes[la], tubes[lb], kit.spar):
            continue
        ba, bb = a.bounding_box(), b.bounding_box()
        if any(lo_a >= hi_b or lo_b >= hi_a for lo_a, hi_a, lo_b, hi_b in zip(ba.min, ba.max, bb.min, bb.max)):
            continue
        volume = _common_volume(a, b)
        assert volume < 1e-12 + _flat_tail_allowance(la, lb, kit), f"{la} intersects {lb}: {volume:.3e} m^3"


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


def test_every_part_fits_the_bed(g1_kit):
    # Task 7: saved g2's kit refuses at WR-01 (`test_saved_g2_kit_refuses_at_its_root_doubler`); g1 keeps this covered; g1_hand's D-box kit replaces it
    for kit in (g1_kit,):  # Task 16: g1_hand's round kit retired
        for part in kit.parts:
            size = part.outline.bounding_box().size
            long, short = max(size.X, size.Y), min(size.X, size.Y)
            assert long <= USABLE_LONG_M + 1e-9 and short <= USABLE_SHORT_M + 1e-9, part.label


def test_joins_describe_every_split(g1_kit):
    """Every split part's join is described, and labels are unique. Task 16: on g1's flat kit, whose crutch fits the
    bed whole (`test_fabrication_fittings.test_g1_crutch_fits_the_bed_whole`); the split itself is tested on plain plates
    there. (It was saved g1's and g1_hand's round kits, whose crutches split.)"""
    assert g1_kit.joins == join_notes(g1_kit.parts) and len({p.label for p in g1_kit.parts}) == len(g1_kit.parts)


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
        # Task 16: g1's flat kit at the default knobs: a 3 mm rod at 40 % chord, behind an M2.5 at 47.5 %
        assert pin.role == "pin" and (pin.tube.od_m, pin.tube.id_m) == (0.003, 0.0)
        assert spar.pin.chord_fraction == pytest.approx(0.40)
        station = spar.pin.chord_fraction
        assert pin.start_m == pytest.approx(tuple(_axis_point(layout, side, inner, station)), abs=1e-9)
        assert _tube_end(pin) == pytest.approx(_axis_point(layout, side, outer, station), abs=1e-9)


def test_booms_and_tail_spars_are_in_the_kit(g1_kit):
    def labels(tubes) -> list[str]:
        return sorted(t.label for t in tubes if t.role in ("tail_boom", "lift_boom", "tail_spar"))

    # Task 16: g1's flat kit; its tail spars run through the boom with their pins and the fin's joint (TP-, TJ-). The
    # lift booms of round g2 are retired with its kit (no kit for a VTOL design)
    assert labels(g1_kit.tubes) == ["TB-1", "TJ-V", "TP-H", "TP-V", "TS-HL", "TS-HR", "TS-V"]


@pytest.mark.parametrize("case", KIT_CASES)
def test_tail_spars_run_out_as_far_as_the_tail_depth_admits(case, request):
    """Each tail spar reaches the tip, or the station where the tail grows too thin for it (never 'one rib').
    Rewritten after Task 16 (the flat kit, rb-faults 2026-12-29): a horizontal tail spar through the boom is moved off
    its line so that the two pass each other (`tail_joint`; g1's TS-HR 5.78 mm ahead), so the depth is measured where
    the spar is: its last rib keeps the web round it there, and the tip, the depth end, or a rib one step
    (`tail_joint.STEP_M`) further out that could not, stops it; the spar ends a rib and `tail_joint.PAST_M` past that
    rib (the measure on the unmoved line, before, asked TS-HR for 158 mm where its rib holds only to 139.29 mm). The
    fin's spar is not moved: its depth on its own line."""
    from src.tools.aero_cad.structure import SPAR_CHORD_STATION  # noqa: PLC0415
    from src.tools.fabrication import tail_joint  # noqa: PLC0415
    from src.tools.fabrication.rib_outline import camber_point, keeps_web, notched_profile  # noqa: PLC0415
    from src.tools.fabrication.tail_parts import (panel_planform, panel_start_m, tail_spar_depth_end_m,  # noqa: PLC0415
                                                  tail_spar_hole)

    kit = request.getfixturevalue(f"{case}_kit")
    layout = request.getfixturevalue(f"{case}_kit_inputs")[0]
    tail = load_airfoil(TAIL_AIRFOIL_NAME)
    by = {t.label: t for t in kit.tubes}
    surface = next(t for t in layout.tail_surfaces if t.name == "htail")
    plan, t_rib = panel_planform(surface), SETTINGS.sheet_for("rib").thickness_m
    for label, side in (("TS-HR", 1.0), ("TS-HL", -1.0)):
        rod = by[label]
        last = side * _tube_end(rod)[1] - t_rib - tail_joint.PAST_M  # the panel station of its last rib
        line = plan.x_le_at(last) + camber_point(tail, plan.chord_at(last), SPAR_CHORD_STATION)[0]
        shift = rod.start_m[0] + rod.axis[0] * (side * last - rod.start_m[1]) / rod.axis[1] - line

        def holds(station: float) -> bool:
            hole = tail_spar_hole(plan, tail, rod.tube, 1, station, SETTINGS, shift)  # noqa: B023
            return keeps_web(notched_profile(tail, plan.chord_at(station), SETTINGS), hole, [])
        start = panel_start_m(layout, surface, SETTINGS)
        limit = min(plan.semi_span_m - t_rib - tail_joint.PAST_M,
                    tail_spar_depth_end_m(plan, start, rod.tube, tail, SETTINGS))
        assert holds(last), label
        assert last == pytest.approx(limit, abs=1e-9) or not holds(last + tail_joint.STEP_M), label
    fin, spar = layout.vtail, by["TS-V"]
    reach = _tube_end(spar)[2] - fin.z_root_m
    depth = spar_depth_at(fin, tail, SETTINGS, root_doubler_m=None)
    assert depth(reach) >= spar.tube.od_m - 1e-6
    assert reach == pytest.approx(fin.semi_span_m, abs=1e-6) or depth(reach + 0.005) < spar.tube.od_m


# ----------------------------------------------------------------------------------------- linear ---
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
    # Task 16: the cover's area against a round frustum went with the round kit; the flat pod's cover: test_flat_pod_kit
    film = sum(i.mass_kg for n, i in by.items() if n.startswith("film_"))
    assert film == pytest.approx(SETTINGS.film_kg_m2 * kit.film_area_m2, rel=1e-9)
    cover = SETTINGS.fuselage_cover_kg_m2 * kit.fuselage_cover_area_m2
    assert by["fuselage_cover"].mass_kg == pytest.approx(cover, rel=1e-9)
    named = {p.label for p in kit.parts} | {t.label for t in kit.tubes} | {s.label for s in kit.linear}
    expected_extra = {"glue_hardware", "fuselage_cover", "film_wing", "film_htail", "film_vtail", "OW-1",
                      # Task 16 (flat kit): its battery strap, nose leg fittings, cowl, spinner and tail wear strip
                      "BS-1", "lower spring seat", "nose cowl", "nose leg block", "nose leg bushings", "nose leg spring",
                      "nose steering", "nose wheel", "spinner", "spring collar", "tail wear strip", "upper spring seat",
                      "motor screws"}  # the nose lane's motor screws (3a3bf91b)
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


def test_residual_gear_item_is_the_gear_fraction_over_the_pod(kit_designs):
    """A round pod's residual gear (the CAD's mass for a design without a kit). Task 16: on saved g2's round layout
    alone, without its retired kit's spar plan."""
    sizing, layout = kit_designs["g2"][0], _fitted_layout(*kit_designs["g2"])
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


# ------------------------------------------------------------------------------------------- D-box (R45) ---
def test_dbox_covering_area_and_mass(dbox_stand_in_designs, dbox_stand_in_kit_inputs):
    # Arrange: a non-default wood density, so a missing areal-density mapping cannot pass by coincidence
    # Task 7: on saved g1_hand's D-box wing (saved g2's kit refuses at WR-01). D-box stand-in (Task 17, coordinator
    # ruling): under the V_C gust no reference wing needs a D-box; see cad_helpers.DBOX_STAND_IN_SETTINGS
    layout, airfoil, _, stand_in = dbox_stand_in_kit_inputs
    settings = stand_in.model_copy(update={"stringer_density_kg_m3": 200.0})
    design = dbox_stand_in_designs  # Task 16: on g1's flat kit (was saved g1_hand_custom's round kit)
    kit = build_kit(design["g1"][0], layout, airfoil, _placed(design, "g1", layout), settings)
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
    design = dbox_stand_in_designs  # Task 16: on g1's flat kit (was saved g1_hand_custom's round kit)
    return build_kit(design["g1"][0], layout, airfoil, _placed(design, "g1", layout), settings)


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


def test_kit_without_dbox_has_no_dbox_covering(g1_kit_inputs, g1_kit):
    # Arrange: the g1_hand inputs with the D-box switched off, independent of any design's reversal margin (Task 7:
    # saved g2's kit refuses at WR-01)
    layout, airfoil, spar, settings = g1_kit_inputs  # Task 16: on g1's flat kit (was saved g1_hand's round kit)
    plain_spar = dataclasses.replace(spar, dbox_thickness_m=None)
    # Act
    covering = kit_covering(layout, airfoil, plain_spar, settings)
    plain = dataclasses.replace(g1_kit, spar=plain_spar, covering=covering)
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
MATCHED_NO_KIT_REASONS: dict[str, str] = {  # Task 16: refused as round pods first (lift booms)
    "g2": "No laser-cut kit is made for this aircraft: its pod is round",
    "g2_vtail": "No laser-cut kit is made for this aircraft: its pod is round",
}


@pytest.mark.parametrize("case", sorted(MATCHED_NO_KIT_REASONS))
def test_matched_reference_designs_build_no_kit_and_say_why(case, designs):
    sizing, bom = designs[case]
    layout = _fitted_layout(sizing, bom, with_propeller=sizing.airframe_layout != "pod_boom_tractor")
    placed = (*real_components(designs, case, layout), *components.vtol_motors(bom, layout))
    with pytest.raises(KitUnavailable, match=MATCHED_NO_KIT_REASONS[case]):
        build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, SETTINGS)


def test_g1_builds_its_kit_again(kit_designs):
    """Task 16 (rewritten): g1 at the default knobs, as the closure closed it, builds its kit on its flat pod and the
    kit is ready (it was g1 at its lever end on the round pod)."""
    sizing, bom = kit_designs["g1"]
    layout = _fitted_layout(sizing, bom)
    kit = build_kit(sizing, layout, load_airfoil(layout.airfoil), real_components(kit_designs, "g1", layout), SETTINGS)
    assert kit.parts and kit.side_plates is not None and kit.side_plates.is_ready


def test_build_sheet_says_to_glue_the_former_tabs_into_the_crutch(g1_kit):
    """Ruling K-53: the crutch rail minimum (R28) counts a former-tab slot as closed by its glued tab."""
    assert FORMER_TAB_GLUE_NOTE in build_sheet_text(g1_kit, SETTINGS, {})
