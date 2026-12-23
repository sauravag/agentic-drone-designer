"""A flat-sided pod in the real OpenVSP (Docker only: skipped where openvsp is absent): the body it builds is the one
`PodShape` describes, and a wing standing clear of it still trims to solids the packer can use."""

import dataclasses
import math
from pathlib import Path
from typing import Final

import build123d as bd
import pytest

from src.schemas.state import SizingOutput
from src.tools.aero_cad import cad_packer
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.cad_packer import OmlNotWatertightError
from src.tools.aero_cad.layout import WING_STATION_SCAN, AircraftLayout, layout_from_sizing
from src.tools.aero_cad.oml import STEP_IMPORT_TO_M, load_aircraft_oml, load_oml
from src.tools.aero_cad.placed import overlap_volume_m3
from src.tools.fabrication.rib_outline import camber_point
from src.tools.sizing.pod_record import record_of
from src.tools.sizing.pod_shape import POD_PROFILE, PodShape
from tests.cad_helpers import _synthetic_aero
from tests.reference_designs import saved_kit_design
from tests.test_wing_seat import FLAT_PODS, lowest_root_point_m

pytest.importorskip("openvsp")
from src.tools.aero_cad import openvsp_builder as ob  # noqa: E402  (imports openvsp: only after the skip check)
from src.tools.aero_cad.oml_whole import check_oml_whole  # noqa: E402
from tests.test_openvsp_booms_docker import LOOP_LAYOUTS, _loop_layout  # noqa: E402

FLAT: Final[PodShape] = PodShape.flat(0.117, 0.097, 0.680)
ROUND: Final[PodShape] = PodShape.round_pod(0.117, 0.680)
WING_ABOVE_TOP_M: Final[float] = 0.011  # the chord line of a wing on its saddle, above the pod's top
CUTTER_M: Final[float] = 1.0  # larger than the pod's section
SECTION_TOL_M: Final[float] = 2e-5  # OpenVSP writes its sections as splines
END_CAP_NORMAL_X: Final[float] = 0.5  # a cut's end cap faces along x, the pod's skin does not
# Each profile station, where OpenVSP is given the section, and between two equal ones. Not in the nose and tail
# tapers: OpenVSP bulges them past the profile's straight lines, a round pod's too.
FULL_SECTIONS: Final[tuple[float, ...]] = (*(fraction for fraction, _ in POD_PROFILE), 0.50)


def _with_pod(sizing: SizingOutput, pod: PodShape) -> SizingOutput:
    return sizing.model_copy(update={"pod": record_of(pod), "fuselage_diameter_m": pod.equivalent_diameter_m,
                                     "fuselage_length_m": pod.length_m})


def _wing_above_top(layout: AircraftLayout, above_m: float) -> AircraftLayout:
    raised = dataclasses.replace(layout.wing, z_root_m=0.5 * layout.pod.height_m + above_m)
    return dataclasses.replace(layout, wing=raised)


def _raised_wing_layout(station: float, pod: PodShape = FLAT) -> AircraftLayout:
    """Saved g1 on `pod`, its wing's chord line WING_ABOVE_TOP_M above the pod's top."""
    return _wing_above_top(layout_from_sizing(_with_pod(saved_kit_design("g1")[1], pod), station), WING_ABOVE_TOP_M)


def _inside_wing(layout: AircraftLayout) -> bd.Location:
    """On the wing's camber line at 35 % chord, on the centreline."""
    x, z = camber_point(load_airfoil(layout.airfoil), layout.wing.root_chord_m, 0.35)
    return bd.Pos(layout.wing.x_le_root_m + x, 0.0, layout.wing.z_root_m + z)


def _pod_alone(pod: PodShape, out_dir: Path) -> bd.Shape:
    """The pod as OpenVSP writes it to STEP, without the wing, tail and boom."""
    ob.vsp.VSPRenew()
    fuselage = ob._add_fuselage(_raised_wing_layout(0.30, pod))
    ob.vsp.SetSetFlag(fuselage, ob.OML_SET, True)
    return load_oml(ob.export_oml(out_dir)[1])


def _constant_skin_m2(solid: bd.Shape, pod: PodShape) -> float:
    """Skin area of the pod's constant section."""
    start, end = pod.constant_section_m
    cut = solid.intersect(bd.Pos((start + end) / 2, 0.0, 0.0) * bd.Box(end - start, CUTTER_M, CUTTER_M))
    return sum(f.area for f in cut.faces() if abs(f.normal_at(f.center()).X) < END_CAP_NORMAL_X)


@pytest.fixture(scope="module")
def flat_pod(tmp_path_factory: pytest.TempPathFactory) -> bd.Shape:
    return _pod_alone(FLAT, tmp_path_factory.mktemp("flat"))


@pytest.mark.parametrize("fraction", FULL_SECTIONS)
def test_openvsps_section_is_the_pods(flat_pod: bd.Shape, fraction: float) -> None:
    """Width, height and corner radius. The corner is read from the outline's length, as each rounded corner takes
    (2 - pi / 2) radii off the rectangle's: OCC's area of a face cut from these splines is not reliable."""
    x = fraction * FLAT.length_m
    section = FLAT.section_at(x)
    outline = flat_pod.intersect(bd.Plane(origin=(x, 0.0, 0.0), z_dir=(1.0, 0.0, 0.0))).faces()[0].outer_wire()
    size = outline.bounding_box().size
    assert size.Y == pytest.approx(2 * section.half_width_m, abs=SECTION_TOL_M)
    assert size.Z == pytest.approx(2 * section.half_height_m, abs=SECTION_TOL_M)
    corner = (2 * (size.Y + size.Z) - outline.length) / (8.0 - 2.0 * math.pi)
    assert corner == pytest.approx(section.corner_radius_m, abs=SECTION_TOL_M)


def test_openvsps_skin_is_the_pods(flat_pod: bd.Shape, tmp_path: Path) -> None:
    """The constant section's skin is the pod's outline over its length. The whole body's is more than
    `wetted_area_m2`, whose 0.75 is sizing's own stand-in, but by the same share for a flat pod as for a round one."""
    start, end = FLAT.constant_section_m
    assert _constant_skin_m2(flat_pod, FLAT) == pytest.approx(FLAT.full_section.perimeter_m * (end - start), rel=2e-3)
    round_pod = _pod_alone(ROUND, tmp_path)
    assert flat_pod.area / FLAT.wetted_area_m2 == pytest.approx(round_pod.area / ROUND.wetted_area_m2, rel=0.01)


@pytest.mark.parametrize("station", [0.20, 0.30, 0.40, 0.55])
def test_a_flat_pod_with_a_raised_wing_trims_to_valid_solids(station: float, tmp_path: Path) -> None:
    """The wing stands clear of the pod, so OpenVSP writes two solids. The packer's OML must hold both undamaged:
    fusing them left an invalid face and lost 0.7 % of the pod's volume."""
    layout = _raised_wing_layout(station)
    ob.build_model(layout, tmp_path)
    step = ob.export_oml(tmp_path)[1]
    written = bd.import_step(str(step)).solids()
    oml = load_oml(step)
    solids = oml.solids()
    assert 1 <= len(solids) <= 2 and all(s.is_valid and s.volume > 0.0 for s in solids)
    assert oml.volume == pytest.approx(sum(s.volume for s in written) * STEP_IMPORT_TO_M**3, rel=1e-6)
    assert oml.area == pytest.approx(sum(s.area for s in written) * STEP_IMPORT_TO_M**2, rel=1e-6)
    assert load_aircraft_oml(step, layout).volume == oml.volume  # every body is there: nothing to refuse
    probe = bd.Box(0.004, 0.004, 0.004)
    gap_z = 0.5 * FLAT.height_m + 0.0035  # between the pod's top and the wing's underside
    x_mid = layout.wing.x_le_root_m + 0.5 * layout.wing.root_chord_m
    assert overlap_volume_m3(bd.Pos(x_mid, 0.0, 0.0) * probe, oml) == pytest.approx(probe.volume, rel=1e-6)
    assert overlap_volume_m3(_inside_wing(layout) * probe, oml) == pytest.approx(probe.volume, rel=1e-6)
    assert overlap_volume_m3(bd.Pos(x_mid, 0.0, gap_z) * probe, oml) == pytest.approx(0.0, abs=1e-12)


GAP_TOL_M: Final[float] = 2e-4  # OpenVSP's spline through the section's points, against the straight lines between them


@pytest.mark.parametrize("station", [WING_STATION_SCAN[0], 0.40, WING_STATION_SCAN[-1]])  # front, middle, back
@pytest.mark.parametrize("case", ["g1", "g1_epp_hand", "g2_vtail"])
def test_a_references_wing_stands_on_its_flat_pod(designs: dict, case: str, station: float, tmp_path: Path) -> None:
    """With the height `wing_seat` gives: two valid solids, the pod (with its boom and tail) and
    the wing (with its lift booms), and the designed gap between the pod's top and the wing's lowest point over it."""
    pod = FLAT_PODS[case]
    layout = layout_from_sizing(_with_pod(designs[case][0], pod), station)
    ob.build_model(layout, tmp_path)
    step = ob.export_oml(tmp_path)[1]
    check_oml_whole(step, ob.oml_skin_m2(), layout)  # every body, valid faces, OpenVSP's own skin within 1 %
    oml = load_oml(step)
    solids = oml.solids()
    assert len(solids) == 2
    probe = bd.Box(0.004, 0.004, 0.004)
    in_pod, in_wing = bd.Pos(0.5 * pod.length_m, 0.0, 0.0) * probe, _inside_wing(layout) * probe
    body = next(s for s in solids if overlap_volume_m3(in_pod, s) > 0.99 * probe.volume)
    wing = next(s for s in solids if overlap_volume_m3(in_wing, s) > 0.99 * probe.volume)
    assert body is not wing
    assert wing.is_valid, "the wing's solid has an invalid face"
    assert body.is_valid, "the solid of pod, boom and tail has an invalid face"
    chord, x_mid = layout.wing.root_chord_m, layout.wing.x_le_root_m + 0.5 * layout.wing.root_chord_m
    over_pod = wing.intersect(bd.Pos(x_mid, 0.0, 0.0) * bd.Box(1.2 * chord, pod.width_m, 4.0 * pod.height_m))
    top = 0.5 * pod.height_m
    gap = min(face.bounding_box().min.Z for face in over_pod.faces()) - top
    assert gap == pytest.approx(lowest_root_point_m(layout) - top, abs=GAP_TOL_M) and gap > 0.005


@pytest.mark.parametrize("station", [0.30, 0.40])
def test_an_oml_that_lost_the_pod_and_the_wing_is_refused(station: float, tmp_path: Path) -> None:
    """Saved g2 with the wing's chord line exactly at the pod's top and its lift booms below it: OpenVSP's trim drops
    the main body and writes the two lift booms only, both valid solids."""
    _, sizing, bom = saved_kit_design("g2")
    flat = _with_pod(sizing, PodShape.flat(0.233, 0.190, 1.400))
    seated = layout_from_sizing(flat, station, propeller_diameter_m=bom.cruise_propeller.diameter_m)
    lowered = 0.25 * flat.fuselage_diameter_m - seated.wing.z_root_m  # the lift booms at a round pod's wing height
    booms = tuple(dataclasses.replace(boom, z_m=boom.z_m + lowered) for boom in seated.vtol_booms)
    layout = _wing_above_top(dataclasses.replace(seated, vtol_booms=booms), 0.0)
    ob.build_model(layout, tmp_path)
    step = ob.export_oml(tmp_path)[1]
    written = bd.import_step(str(step)).solids()
    assert len(written) == 2 and all(abs(s.center().Y) > 0.5 * FLAT.width_m for s in written)
    with pytest.raises(OmlNotWatertightError, match="lacks the pod, the right wing, the left wing"):
        cad_packer.pack_layout(flat, bom, _synthetic_aero(layout), layout, step)


def test_a_solid_that_touches_only_the_wing_leaves_the_pod_as_written(tmp_path: Path) -> None:
    """The raised-wing OML with a body overlapping the wing only: those two are fused, the pod is not touched."""
    layout = _raised_wing_layout(0.30)
    ob.build_model(layout, tmp_path)
    written = bd.import_step(str(ob.export_oml(tmp_path)[1])).solids()
    pod = min(written, key=lambda s: s.bounding_box().size.Y)
    wing = layout.wing
    above_mm = (1e3 * (wing.x_le_root_m + 0.4 * wing.root_chord_m), 0.0, 1e3 * wing.z_root_m + 20.0)
    block = bd.Pos(*above_mm) * bd.Box(30, 30, 40)
    assert overlap_volume_m3(block, pod) == 0.0
    step = tmp_path / "with_block.step"
    bd.export_step(bd.Compound([*written, *block.solids()]), str(step))
    in_file = bd.import_step(str(step)).solids()
    assert len(in_file) == 3
    solids = load_oml(step).solids()
    assert len(solids) == 2 and all(s.is_valid for s in solids)
    pod = max(in_file, key=lambda s: s.bounding_box().size.X)
    loaded_pod = max(solids, key=lambda s: s.bounding_box().size.X)
    assert loaded_pod.volume == pytest.approx(pod.volume * STEP_IMPORT_TO_M**3, rel=1e-6)
    assert loaded_pod.area == pytest.approx(pod.area * STEP_IMPORT_TO_M**2, rel=1e-6)


@pytest.mark.parametrize("body", ["htail", "vtail", "tail_boom"])
def test_an_oml_that_lost_a_tail_surface_or_the_boom_is_refused(body: str, tmp_path: Path) -> None:
    """Saved g1 as OpenVSP builds it, one body left out of the trim: the rest is a valid solid all the same."""
    layout = layout_from_sizing(saved_kit_design("g1")[1], 0.50)
    ob.build_model(layout, tmp_path)
    assert load_aircraft_oml(ob.export_oml(tmp_path)[1], layout).is_valid
    geom = next(g for g in ob.vsp.FindGeoms()
                if ob.vsp.GetGeomName(g).lower().replace("_", "") == body.replace("_", ""))
    ob.vsp.SetSetFlag(geom, ob.OML_SET, False)
    with pytest.raises(OmlNotWatertightError, match=f"lacks the .*{body.replace('_', ' ')}"):
        load_aircraft_oml(ob.export_oml(tmp_path)[1], layout)


# ---------------------------------------------------------- the wing through the pod's sides (option B, 2026-12-23) ---
# Depth of the wing root's chord line below the pod's top: the plan's trial for the G1s; for g2_vtail, which has no kit
# to set it, a stand-in in the upper half of the pod.
CHORD_LINE_DEPTH_M: Final[dict[str, float]] = {"g1": 0.030, "g1_epp_hand": 0.037, "g2_vtail": 0.066}


def _wing_through_pod(layout: AircraftLayout, depth_m: float) -> AircraftLayout:
    """`layout` with its wing's chord line `depth_m` below the pod's top, the lift booms moved along with the wing."""
    lowered = _wing_above_top(layout, -depth_m)
    drop = lowered.wing.z_root_m - layout.wing.z_root_m
    booms = tuple(dataclasses.replace(boom, z_m=boom.z_m + drop) for boom in layout.vtol_booms)
    return dataclasses.replace(lowered, vtol_booms=booms)


def _reference_through_pod(designs: dict, case: str, station: float) -> AircraftLayout:
    layout = layout_from_sizing(_with_pod(designs[case][0], FLAT_PODS[case]), station)
    return _wing_through_pod(layout, CHORD_LINE_DEPTH_M[case])


@pytest.mark.parametrize("station", [WING_STATION_SCAN[0], 0.40, WING_STATION_SCAN[-1]])  # front, middle, back
@pytest.mark.parametrize("case", sorted(CHORD_LINE_DEPTH_M))
def test_a_wing_through_a_flat_pod_gives_one_whole_solid(designs: dict, case: str, station: float,
                                                         tmp_path: Path) -> None:
    layout = _reference_through_pod(designs, case, station)
    ob.build_model(layout, tmp_path)
    step = ob.export_oml(tmp_path)[1]
    check_oml_whole(step, ob.oml_skin_m2(), layout)
    assert len(load_oml(step).solids()) == 1


@pytest.mark.parametrize(("case", "body", "named"), [
    ("g1", "Fuselage", "pod"), ("g1", "Wing", "right wing, the left wing"), ("g1", "HTail", "right htail, the left htail"),
    ("g1", "VTail", "vtail"), ("g1", "TailBoom", "tail boom"),
    ("g2_vtail", "VTailPair", "right vtail pair, the left vtail pair"), ("g2_vtail", "VtolBoom1", "left lift boom")])
def test_a_body_openvsp_lost_from_a_flat_pod_is_refused_by_name(designs: dict, case: str, body: str, named: str,
                                                                tmp_path: Path) -> None:
    layout = _reference_through_pod(designs, case, 0.40)
    ob.build_model(layout, tmp_path)
    (geom,) = ob.vsp.FindGeomsWithName(body)
    ob.vsp.SetSetFlag(geom, ob.OML_SET, False)
    step = ob.export_oml(tmp_path)[1]
    ob.vsp.SetSetFlag(geom, ob.OML_SET, True)
    with pytest.raises(OmlNotWatertightError, match=f"(lacks|without) the (whole )?.*{named}"):
        check_oml_whole(step, ob.oml_skin_m2(), layout)


# The hand-launched G1 with the long boom this reshape gives it. Spindle booms left OpenVSP without a solid at every
# station of both designs.
HAND_POD: Final[PodShape] = PodShape.flat(0.123, 0.115, 0.770)
HAND_CHORD_LINE_DEPTH_M: Final[float] = 0.041
HAND_ARM_CHORDS: Final[float] = 4.5
HAND_STATIONS: Final[tuple[float, ...]] = (0.15, 0.30, 0.38)


def _hand_final(station: float) -> AircraftLayout:
    """The design the app reaches today (4.42 kg, `loop_layouts.json`)."""
    entry = LOOP_LAYOUTS["g1_hand_final"]
    arm = HAND_ARM_CHORDS * entry["sizing"]["wing_area_m2"] / entry["sizing"]["wingspan_m"]
    tails = [{**tail, "arm_m": arm} for tail in entry["sizing"]["tail_surfaces"]]
    long_boom = {**entry, "sizing": {**entry["sizing"], "tail_surfaces": tails}}
    return _wing_through_pod(_loop_layout(long_boom, station, HAND_POD), HAND_CHORD_LINE_DEPTH_M)


def _hand_saved(station: float) -> AircraftLayout:
    """An older one (4.29 kg, `kit_designs`), with a bigger fin on the same boom."""
    _, sizing, bom = saved_kit_design("g1_hand")
    arm = HAND_ARM_CHORDS * sizing.mean_chord_m
    tails = tuple(tail.model_copy(update={"arm_m": arm}) for tail in sizing.tail_surfaces)
    layout = layout_from_sizing(_with_pod(sizing, HAND_POD).model_copy(update={"tail_surfaces": tails}), station,
                                propeller_diameter_m=bom.cruise_propeller.diameter_m)
    return _wing_through_pod(layout, HAND_CHORD_LINE_DEPTH_M)


@pytest.mark.parametrize("station", HAND_STATIONS)
def test_the_hand_launched_g1s_long_boom_trims(station: float, tmp_path: Path) -> None:
    layout = _hand_final(station)
    model = ob.build_model(layout, tmp_path)
    step = ob.export_oml(tmp_path)[1]
    assert ob.ensure_whole_oml(model, layout, step) == ""  # OpenVSP trims it by itself
    oml = load_oml(step)
    assert len(oml.solids()) == 1 and oml.is_valid


@pytest.mark.parametrize("station", HAND_STATIONS)
def test_a_big_fin_on_a_thin_boom_clear_of_the_pod_is_refused_by_name(station: float, tmp_path: Path) -> None:
    """A known limit (2026-12-23): OpenVSP writes no solid with the saved design's fin on its boom, and without the
    boom it loses the tail, which stands clear of the pod. Six roll angles of the boom did not help; a boom 5 % thicker
    did. The station is lost, and must be said to be. If this passes, move the design to the test above."""
    layout = _hand_saved(station)
    model = ob.build_model(layout, tmp_path)
    step = ob.export_oml(tmp_path)[1]
    with pytest.raises(OmlNotWatertightError, match="lacks the right htail, the left htail, the vtail"):
        ob.ensure_whole_oml(model, layout, step)


INVALID_FACE_ROLL_DEG: Final[float] = 30.0  # this roll of that design's boom makes OpenVSP write a solid with bad faces


def test_a_real_solid_with_invalid_faces_is_refused_on_a_flat_pod(tmp_path: Path) -> None:
    layout = _hand_saved(0.30)
    model = ob.build_model(layout, tmp_path)
    ob.vsp.SetParmVal(model.tail_boom_ids[0], "X_Rel_Rotation", "XForm", INVALID_FACE_ROLL_DEG)
    ob.vsp.Update()
    step = ob.export_oml(tmp_path)[1]
    with pytest.raises(OmlNotWatertightError, match="invalid faces"):
        check_oml_whole(step, ob.oml_skin_m2(), layout)
