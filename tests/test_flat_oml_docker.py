"""A flat-sided pod in the real OpenVSP (Docker only: skipped where openvsp is absent): the body it builds is the one
`PodShape` describes, and a wing standing clear of it still trims to solids the packer can use."""

import dataclasses
import math
from pathlib import Path
from typing import Final

import build123d as bd
import pytest

from src.tools.aero_cad.cad_packer import STEP_IMPORT_TO_M, _load_oml
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.aero_cad.placed import overlap_volume_m3
from src.tools.sizing.pod_record import record_of
from src.tools.sizing.pod_shape import POD_PROFILE, PodShape
from tests.reference_designs import saved_kit_design

pytest.importorskip("openvsp")
from src.tools.aero_cad import openvsp_builder as ob  # noqa: E402  (imports openvsp: only after the skip check)

FLAT: Final[PodShape] = PodShape.flat(0.117, 0.097, 0.680)
ROUND: Final[PodShape] = PodShape.round_pod(0.117, 0.680)
WING_ABOVE_TOP_M: Final[float] = 0.011  # the chord line of a wing on its saddle, above the pod's top
CUTTER_M: Final[float] = 1.0  # larger than the pod's section
SECTION_TOL_M: Final[float] = 2e-5  # OpenVSP writes its sections as splines
END_CAP_NORMAL_X: Final[float] = 0.5  # a cut's end cap faces along x, the pod's skin does not
# Each profile station, where OpenVSP is given the section, and between two equal ones. Not in the nose and tail
# tapers: OpenVSP bulges them past the profile's straight lines, a round pod's too.
FULL_SECTIONS: Final[tuple[float, ...]] = (*(fraction for fraction, _ in POD_PROFILE), 0.50)


def _raised_wing_layout(station: float, pod: PodShape = FLAT) -> AircraftLayout:
    """Saved g1 on `pod`, its wing's chord line WING_ABOVE_TOP_M above the pod's top."""
    sizing = saved_kit_design("g1")[1].model_copy(update={
        "pod": record_of(pod), "fuselage_diameter_m": pod.equivalent_diameter_m, "fuselage_length_m": pod.length_m})
    layout = layout_from_sizing(sizing, station)
    raised = dataclasses.replace(layout.wing, z_root_m=0.5 * pod.height_m + WING_ABOVE_TOP_M)
    return dataclasses.replace(layout, wing=raised)


def _pod_alone(pod: PodShape, out_dir: Path) -> bd.Shape:
    """The pod as OpenVSP writes it to STEP, without the wing, tail and boom."""
    ob.vsp.VSPRenew()
    fuselage = ob._add_fuselage(_raised_wing_layout(0.30, pod))
    ob.vsp.SetSetFlag(fuselage, ob.OML_SET, True)
    return _load_oml(ob.export_oml(out_dir)[1])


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
    oml = _load_oml(step)
    solids = oml.solids()
    assert 1 <= len(solids) <= 2 and all(s.is_valid and s.volume > 0.0 for s in solids)
    assert oml.volume == pytest.approx(sum(s.volume for s in written) * STEP_IMPORT_TO_M**3, rel=1e-6)
    assert oml.area == pytest.approx(sum(s.area for s in written) * STEP_IMPORT_TO_M**2, rel=1e-6)
    probe = bd.Box(0.004, 0.004, 0.004)
    gap_z = 0.5 * FLAT.height_m + 0.0035  # between the pod's top and the wing's underside
    x_mid = layout.wing.x_le_root_m + 0.5 * layout.wing.root_chord_m
    assert overlap_volume_m3(bd.Pos(x_mid, 0.0, 0.0) * probe, oml) == pytest.approx(probe.volume, rel=1e-6)
    assert overlap_volume_m3(bd.Pos(x_mid, 0.0, gap_z) * probe, oml) == pytest.approx(0.0, abs=1e-12)
