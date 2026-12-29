"""Task 6f: the blended (thicker) wing root in the geometry: the layout, the ribs, the spar depth, the D-box, the
flutter panel, the OpenVSP sections and the EPP foam wing (its kit panels and the foam mass sizing books).

One depth envelope everywhere (ruling, Task 6e review): every consumer reads the section of its own station,
`root_blend.section_at(airfoil, semi_span, y, layout.root_thickness_scale)`; at scale 1.0 every path is today's.

g1 is the saved kit design (tests/data/kit_designs/g1_custom: the old saved g1 record this file was calibrated on;
saved g1 carries the Raptor since payload placement Task 11c, master merge) with `root_thickness_scale` set on its sizing record: a
constructed case (a real run that reaches the scale re-sizes, and its drag moves MTOW a little). g1_epp_hand is
sized at the scale (`size_aircraft` with the override), so its sizing books the blended foam itself.

Task 16 (the round kit retired, 2026-12-29): what builds a kit runs on flat kits: the EPP kit on g1_epp_hand's synthetic
flat foam kit with the scale set on its pinned record, and the soft-carbon D-box rows on g1's flat kit as the closure
closed it. The saved round g1 stays for the geometry rows, which build no kit.
"""

import dataclasses
import functools
import warnings
from typing import Callable, Final, NamedTuple, Optional

import build123d as bd
import numpy as np
import pytest

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.knobs import ROOT_THICKNESS_CAP, ROOT_THICKNESS_SCALE_KEY
from src.schemas.state import SizingOutput
from src.tools.aero_cad import components, root_blend
from src.tools.aero_cad.placed import chin_payload
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.aero_cad.root_blend import blend_volume_weight, section_at
from src.tools.fabrication import epp_kit
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.foam_parts import channel_diameter_m
from src.tools.fabrication.kit import Kit, KitUnavailable
from src.tools.fabrication.spar_choice import _spar_inputs, wing_spar_choice
from src.tools.fabrication.structure_checks import wing_panel_geometry
from src.tools.fabrication.tubes import SparPlan
from src.tools.fabrication.wing_parts import spar_depth_at, wing_ribs
from src.tools.fabrication.wing_stiffness import WingStiffness, dbox_material_m2, wing_stiffness
from src.tools.fabrication.kit_mass import areal_density_kg_m2
from src.tools.fabrication.rib_outline import airfoil_face
from src.tools.fabrication.spar_choice import _built_up_spar_mass_kg, wing_box_overwrap
from src.tools.fabrication.tubes import plate_loads
from src.tools.fabrication.wing_parts import root_spar_outlines
from src.tools.structures.spar_tube import wing_spar_mass_kg
from src.tools.aero_cad.root_blend import scaled_section
from tests.cad_helpers import real_components
from src.tools.sizing.epp_mass import airfoil_thickness_ratio, epp_surface_mass_kg, epp_wing_foam_mass_kg
from src.tools.sizing.layouts import WING_TAPER_RATIO
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.structures.spar_tube import epp_wing_spar
from src.ui.examples import G1_EPP_HAND
from tests.cad_helpers import fitted_layout
from tests.reference_designs import G1_EPP_HAND_GUST_RATING_MS, rated, saved_kit_design

S: Final[FabricationSettings] = DEFAULT_FABRICATION
SCALE: Final[float] = 1.06  # the spec's probe: x1.06 builds g1 under the gust (16x14 root)
TUBE_16_MM: Final[float] = 0.016
# the options study: g1's joint depth at x1.00 (14 mm the deepest stock), 15.3 mm; Task 17 re-pin: 15.18 mm, the saved
# g1's kit pod widens 165.9 -> 180.9 mm for its gust overwrap and its joint moves outboard (task17-logs/e/soft-dbox-probe.log)
# Re-pinned (flat kit, Task 16: the round kit pod search went; a round pod is the pod its parts need): saved g1's
# fitted pod 165.9 -> 157.1 mm, its joint 71.9 -> 68.0 mm, its depth there 15.25 -> 15.28 mm (a9c698fd -> 6e72d81e)
DEPTH_AT_ONE_M: Final[float] = 0.01528
STATIONS: Final[int] = 41
QUADRATURE_POINTS: Final[int] = 10_001
SECTION_REL: Final[float] = 2e-3  # the scaled section's thickness is the scale x the base within this (Task 6e)
# Sizing books the wing foam over the whole planform, the pod's share too (0.68 t/c x mean chord x area), and so the
# blend's share as well; the kit's panels start at the root rib. On the same geometry the kit's added foam is the
# booked addition's share outboard of the panel start, within this: the ruled loft across the fade (a straight line
# where chord x scale is quadratic), the channel and pocket reliefs and the 0.68 section-area estimate against the
# real section (measured: within 6 % at x1.06 and x1.15, task6f-logs/probe-epp.log).
FOAM_INCREMENT_REL: Final[float] = 0.10
WING_FOAM_PREFIXES: Final[tuple[str, ...]] = ("FP-WR", "FP-WL", "FC-WR", "FC-WL")


def _blended(layout: AircraftLayout, scale: float = SCALE) -> AircraftLayout:
    return dataclasses.replace(layout, root_thickness_scale=scale)


def _sections(layout: AircraftLayout, airfoil: AirfoilShape, scale: float) -> Callable[[float], AirfoilShape]:
    """The layout's section function at `scale` (what the kit's callers pass the stiffness functions)."""
    return functools.partial(_blended(layout, scale).wing_section_at, airfoil)


def _thickness_extent(shape: AirfoilShape) -> float:
    """The section's z extent at unit chord (the rib's height)."""
    z = np.asarray(shape.coordinates)[:, 1]
    return float(z.max() - z.min())


class G1(NamedTuple):
    sizing: SizingOutput
    bom: SelectedBOM
    layout: AircraftLayout
    airfoil: AirfoilShape
    spar: SparPlan
    joint_m: float


@pytest.fixture(scope="module")
def g1() -> G1:
    _, sizing, bom = saved_kit_design("g1_custom")
    layout = fitted_layout(sizing, bom)
    airfoil = load_airfoil(layout.airfoil)
    spar = wing_spar_choice(sizing, layout, airfoil, S)
    return G1(sizing, bom, layout, airfoil, spar, _spar_inputs(sizing, layout, airfoil, S).joint_m)


# --------------------------------------------------------------------------------------- layout ---
def test_layout_carries_the_scale_from_sizing(g1: G1) -> None:
    blended = g1.sizing.model_copy(update={"root_thickness_scale": SCALE})
    assert layout_from_sizing(blended).root_thickness_scale == SCALE
    assert layout_from_sizing(g1.sizing).root_thickness_scale == 1.0


# ------------------------------------------------------------------------------------ spar depth ---
def test_g1_joint_depth_admits_a_16mm_tube_at_1_06(g1: G1) -> None:
    wing, semi = g1.layout.wing, g1.layout.wing.semi_span_m
    depth_100 = spar_depth_at(wing, g1.airfoil, S, root_doubler_m=g1.joint_m)
    depth_106 = spar_depth_at(wing, g1.airfoil, S, root_doubler_m=g1.joint_m, root_scale=SCALE)
    # study: 15.3 mm at 1.00 (14 mm the deepest stock that fits); x1.06 -> >= 16 mm
    assert depth_100(g1.joint_m) == pytest.approx(DEPTH_AT_ONE_M, abs=1e-4)
    assert depth_100(g1.joint_m) < TUBE_16_MM <= depth_106(g1.joint_m)
    assert depth_106(0.5 * semi) == depth_100(0.5 * semi)  # outboard of eta 0.40: unchanged


def test_the_spar_choice_reads_the_layouts_blended_depth(g1: G1) -> None:
    blended = _blended(g1.layout)
    inputs = _spar_inputs(g1.sizing, blended, g1.airfoil, S)
    expected = spar_depth_at(blended.wing, g1.airfoil, S, root_doubler_m=g1.joint_m, root_scale=SCALE)
    assert all(inputs.depth_at(y) == expected(y) for y in np.linspace(g1.joint_m, blended.wing.semi_span_m, STATIONS))


def test_the_blended_depth_follows_the_blend_law_between_the_hold_and_the_fade_end(g1: G1) -> None:
    wing, semi = g1.layout.wing, g1.layout.wing.semi_span_m
    depth_100 = spar_depth_at(wing, g1.airfoil, S, root_doubler_m=None)
    depth_106 = spar_depth_at(wing, g1.airfoil, S, root_doubler_m=None, root_scale=SCALE)
    gain = [depth_106(eta * semi) - depth_100(eta * semi) for eta in (0.05, 0.10, 0.25, 0.39)]
    assert gain[0] > 0.0 and gain[1] > 0.0
    assert gain[1] > gain[2] > gain[3] > 0.0  # the fade
    assert depth_106(0.40 * semi) == depth_100(0.40 * semi)


# ------------------------------------------------------------------------------------------ ribs ---
def _hole_centres(outline: object) -> list[tuple[float, float]]:
    return sorted((round(w.center().X, 9), round(w.center().Y, 9)) for w in outline.inner_wires())


def test_root_rib_is_thicker_and_tip_rib_unchanged(g1: G1) -> None:
    plain = {p.label: p for p in wing_ribs(g1.layout, g1.airfoil, g1.spar, S)}
    thick = {p.label: p for p in wing_ribs(_blended(g1.layout), g1.airfoil, g1.spar, S)}
    assert plain.keys() == thick.keys()
    section = section_at(g1.airfoil, g1.layout.wing.semi_span_m, g1.joint_m, SCALE)
    expected = _thickness_extent(section) / _thickness_extent(g1.airfoil)
    root_ratio = thick["WR-01"].outline.bounding_box().size.Y / plain["WR-01"].outline.bounding_box().size.Y
    assert root_ratio == pytest.approx(expected, rel=1e-3)
    assert root_ratio > 1.05
    numbered = [label for label in plain if label.startswith("WR-") and label[3:].isdigit()]
    tip = max(numbered, key=lambda label: int(label[3:]))
    assert thick[tip].outline.area == plain[tip].outline.area
    # the spar, pin and bolt lines are the base camber line's (camber is kept): the root's spar hole has not moved
    assert set(_hole_centres(plain["WR-01"].outline)[:1]) <= set(_hole_centres(thick["WR-01"].outline))


def test_scale_one_layout_and_ribs_are_unchanged(g1: G1) -> None:
    assert g1.layout.root_thickness_scale == 1.0  # the default
    explicit = _blended(g1.layout, 1.0)
    assert explicit == g1.layout
    semi = g1.layout.wing.semi_span_m
    assert all(section_at(g1.airfoil, semi, y, 1.0) is g1.airfoil for y in np.linspace(0.0, semi, STATIONS))
    plain = spar_depth_at(g1.layout.wing, g1.airfoil, S, root_doubler_m=g1.joint_m)
    at_one = spar_depth_at(g1.layout.wing, g1.airfoil, S, root_doubler_m=g1.joint_m, root_scale=1.0)
    assert all(plain(y) == at_one(y) for y in np.linspace(g1.joint_m, semi, STATIONS))

    def ribs(layout: AircraftLayout) -> list[tuple[str, float, tuple[float, float, float]]]:
        return [(p.label, p.outline.area, tuple(p.location.position))
                for p in wing_ribs(layout, g1.airfoil, g1.spar, S)]

    assert ribs(explicit) == ribs(g1.layout)


# ----------------------------------------------------------------------------------- D-box, GJ ---
def test_the_dbox_sheet_and_its_torsion_follow_the_section_of_y(g1: G1) -> None:
    wing = g1.layout.wing
    sheet_m = min(S.dbox_sheet_thickness_m)
    spar = dataclasses.replace(g1.spar, dbox_thickness_m=sheet_m)
    area_100 = dbox_material_m2(spar, g1.airfoil, wing.semi_span_m, wing.chord_at, S)
    assert dbox_material_m2(spar, g1.airfoil, wing.semi_span_m, wing.chord_at, S,
                            section_of=_sections(g1.layout, g1.airfoil, 1.0)) == area_100
    assert dbox_material_m2(spar, g1.airfoil, wing.semi_span_m, wing.chord_at, S,
                            section_of=_sections(g1.layout, g1.airfoil, SCALE)) > area_100

    def stiffness(dbox_m: Optional[float], scale: float) -> WingStiffness:
        return wing_stiffness(spar, g1.airfoil, dbox_m, g1.sizing.mtow_kg, wing.semi_span_m, wing.chord_at,
                              g1.sizing.aspect_ratio, g1.sizing.v_cruise_ms, S,
                              section_of=_sections(g1.layout, g1.airfoil, scale))

    assert stiffness(sheet_m, SCALE).reversal_speed_ms > stiffness(sheet_m, 1.0).reversal_speed_ms
    assert stiffness(None, SCALE) == stiffness(None, 1.0)  # the tube alone: no section in it


def test_wing_panel_t_over_c_is_the_section_at_its_mid_station(g1: G1, monkeypatch: pytest.MonkeyPatch) -> None:
    layout, semi = _blended(g1.layout), g1.layout.wing.semi_span_m
    mid = g1.joint_m + 0.5 * (semi - g1.joint_m)
    # Every real panel's 50 % station lies outboard of eta 0.40, so its t/c is the base section's ...
    assert wing_panel_geometry(layout, g1.airfoil, g1.joint_m).thickness_ratio == g1.airfoil.thickness_ratio
    # ... a constructed fade reaching the mid station shows the panel reads the section there
    monkeypatch.setattr(root_blend, "ROOT_FADE_END_ETA", 0.9)
    panel = wing_panel_geometry(layout, g1.airfoil, g1.joint_m)
    assert panel.thickness_ratio == section_at(g1.airfoil, semi, mid, SCALE).thickness_ratio
    assert panel.thickness_ratio > g1.airfoil.thickness_ratio


# -------------------------------------------------------------------------------------- OpenVSP ---
def test_vsp_wing_has_one_segment_at_one_and_three_when_blended(g1: G1, tmp_path) -> None:
    vsp = pytest.importorskip("openvsp")  # Docker
    import aerosandbox as asb

    from src.tools.aero_cad.openvsp_builder import build_model, wing_sections

    plain = layout_from_sizing(g1.sizing)
    blended = _blended(plain)
    assert wing_sections(plain) == ((0.0, 1.0), (1.0, 1.0))
    assert wing_sections(blended) == ((0.0, SCALE), (root_blend.ROOT_HOLD_ETA, SCALE),
                                      (root_blend.ROOT_FADE_END_ETA, 1.0), (1.0, 1.0))

    def xsecs_and_area(layout: AircraftLayout, folder: str) -> tuple[int, float]:
        model = build_model(layout, tmp_path / folder)
        count = vsp.GetNumXSec(vsp.GetXSecSurf(model.wing, 0))
        return count, vsp.GetParmVal(model.wing, "TotalArea", "WingGeom")

    count_1, area_1 = xsecs_and_area(plain, "plain")
    count_b, area_b = xsecs_and_area(blended, "blended")
    assert (count_1, count_b) == (2, 4)
    assert area_b == pytest.approx(area_1, rel=1e-9)  # the same planform, in three segments
    dat = tmp_path / "blended" / "airfoils" / f"{plain.airfoil}_t{SCALE:.2f}.dat"
    rows = [tuple(map(float, line.split())) for line in dat.read_text().splitlines()[1:]]
    root = float(asb.Airfoil(name="root", coordinates=np.array(rows)).max_thickness())
    assert root == pytest.approx(SCALE * load_airfoil(plain.airfoil).thickness_ratio, rel=SECTION_REL)
    # XSecs 0 and 1 read the thickened file, 2 and 3 the base one: their upper surfaces' peaks
    model = build_model(blended, tmp_path / "xsecs")
    surf = vsp.GetXSecSurf(model.wing, 0)
    peaks = [max(p.y() for p in vsp.GetAirfoilUpperPnts(vsp.GetXSec(surf, i))) for i in range(4)]  # 2D: x, y

    def upper_peak(path) -> float:
        lines = path.read_text().splitlines()[1:]
        points = [tuple(map(float, line.split())) for line in lines]
        nose = min(range(len(points)), key=lambda k: points[k][0])
        return max(z for _, z in points[: nose + 1])

    thick, base = upper_peak(dat), upper_peak(tmp_path / "blended" / "airfoils" / f"{plain.airfoil}.dat")
    assert thick > base
    assert peaks[0] == pytest.approx(thick, rel=1e-4) and peaks[1] == pytest.approx(thick, rel=1e-4)
    assert peaks[2] == pytest.approx(base, rel=1e-4) and peaks[3] == pytest.approx(base, rel=1e-4)


# ------------------------------------------------------------------------------------- EPP wing ---
class EppKit(NamedTuple):
    sizing: SizingOutput
    layout: AircraftLayout
    kit: Kit


class EppDesign(NamedTuple):
    sizing: SizingOutput
    layout: AircraftLayout
    placed: tuple

    def kit(self, scale: float) -> EppKit:
        sizing = self.sizing.model_copy(update={"root_thickness_scale": scale})
        layout = _blended(self.layout, scale)
        return EppKit(sizing, layout, build_kit(sizing, layout, load_airfoil(layout.airfoil), self.placed, S))


@pytest.fixture(scope="module")
def epp_design() -> EppDesign:
    """Task 16 (the round kit retired): g1_epp_hand's synthetic flat foam kit (`test_flat_foam_blocks`: the pinned
    record on the pod the kit pod search finds, its camera and motor), its root scale set on the record (constructed:
    the record is not re-sized at the scale; sizing's own booking at the scale is tested on the sized design). It was
    g1_epp_hand sized at x1.06 on its round pod."""
    from tests.test_flat_foam_blocks import CASE, _found  # noqa: PLC0415
    from tests.pod_fixtures import contents_design, flat_design, flat_layout  # noqa: PLC0415

    design, bom = contents_design(CASE)
    sizing = flat_design(design, bom, _found().pod, EPP_STATION)
    layout = flat_layout(sizing, bom, EPP_STATION)
    return EppDesign(sizing, layout, (components.cruise_motor(bom, layout), chin_payload(bom, layout)))


EPP_STATION: Final[float] = 0.30  # the middle of the flat foam kit's wing stations (test_flat_foam_blocks.PLACES)


@pytest.fixture(scope="module")
def epp_blended(epp_design: EppDesign) -> EppKit:
    return epp_design.kit(SCALE)


@pytest.fixture(scope="module")
def epp_thin(epp_design: EppDesign) -> EppKit:
    """The same design built on the thin section (constructed: it isolates what the blend adds to the kit)."""
    return epp_design.kit(1.0)


def _wing_foam_kg(kit: Kit) -> float:
    return sum(p.mass_kg for p in kit.foam if p.label.startswith(WING_FOAM_PREFIXES))


def _booked_wing_foam_kg(sizing: SizingOutput) -> float:
    """The wing foam sizing booked: its "wing" item less the spar it selected (its own joint, no insertion)."""
    spar_kg = epp_wing_spar(epp_kit.kit_wing_spar_inputs(sizing, S), S).mass_kg(S)
    return sizing.empty_mass_breakdown["wing"] - spar_kg


def test_an_epp_kit_builds_on_the_blended_root(epp_blended: EppKit) -> None:
    sizing, layout, kit = epp_blended
    assert layout.root_thickness_scale == SCALE
    # the spar: the shared selection on the blended foam envelope, at the kit pod's joint
    wing = dataclasses.replace(epp_kit.kit_wing_spar_inputs(sizing, S), joint_y_m=epp_kit.layout_joint_y_m(layout))
    assert wing.root_thickness_scale == SCALE
    assert kit.spar.segments == epp_wing_spar(wing, S, insertion=True).plan.segments
    # the foam: the first wing panel's root face is the blended section at its station, the channel inside it
    panel = next(p for p in kit.foam if p.label == "FP-WR1")
    start = kit.spar.joint_y_m + S.sheet_for("doubler").thickness_m
    base = load_airfoil(layout.airfoil)
    chord = layout.wing.chord_at(start)
    height = panel.root_profile.bounding_box().size.Y  # the end face in its section's local XY
    section = section_at(base, layout.wing.semi_span_m, start, SCALE)
    assert height == pytest.approx(_thickness_extent(section) * chord, rel=1e-3)
    assert height > 1.05 * _thickness_extent(base) * chord
    channel = channel_diameter_m(kit.spar.segments[0].tube.od_m, S)
    assert any(w.bounding_box().size.X == pytest.approx(channel, rel=1e-2)
               for w in panel.root_profile.inner_wires())  # the spar channel did not break out of the foam


def test_the_epp_root_rib_is_the_blended_section(epp_thin: EppKit, epp_blended: EppKit) -> None:
    def root_height(kit: Kit) -> float:
        return next(p for p in kit.parts if p.label == "WR-01").outline.bounding_box().size.Y

    base = load_airfoil(epp_blended.layout.airfoil)
    section = epp_blended.layout.wing_section_at(base, epp_blended.kit.spar.joint_y_m)
    expected = _thickness_extent(section) / _thickness_extent(base)
    assert root_height(epp_blended.kit) / root_height(epp_thin.kit) == pytest.approx(expected, rel=1e-3)


def _outboard_share(start_eta: float, taper: float) -> float:
    """The blend's foam-volume weight outboard of `start_eta` over its whole-span weight (quadrature)."""
    eta = np.linspace(0.0, 1.0, QUADRATURE_POINTS)
    weight = np.array([root_blend.thickness_scale_at(e, 2.0) - 1.0 for e in eta]) * (1.0 + (taper - 1.0) * eta) ** 2
    return float(np.trapezoid(np.where(eta >= start_eta, weight, 0.0), eta) / np.trapezoid(weight, eta))


def test_sizing_books_the_epp_wing_foam_on_the_blended_section(epp_thin: EppKit, epp_blended: EppKit) -> None:
    sized = size_aircraft(G1_EPP_HAND, {ROOT_THICKNESS_SCALE_KEY: SCALE, **rated(G1_EPP_HAND_GUST_RATING_MS)})
    base_kg = epp_surface_mass_kg(sized.wing_area_m2, sized.mean_chord_m, airfoil_thickness_ratio(sized.airfoil),
                                  sized.epp_panel_density_kg_m3)
    # sizing books the blended section on its own planform: the blend's chord-squared-weighted share thicker
    assert _booked_wing_foam_kg(sized) == pytest.approx(
        base_kg * (1.0 + (SCALE - 1.0) * blend_volume_weight(WING_TAPER_RATIO)), rel=1e-6)
    # ... and the kit builds that addition, less the share inside the pod (sizing books the whole planform). Task 16:
    # the kit is the flat foam kit's (its record not re-sized at the scale), so the addition is what sizing's rule
    # books on that record's own wing
    sizing = epp_blended.sizing
    base_kg = epp_surface_mass_kg(sizing.wing_area_m2, sizing.mean_chord_m, airfoil_thickness_ratio(sizing.airfoil),
                                  sizing.epp_panel_density_kg_m3)
    booked_kg = epp_wing_foam_mass_kg(sizing.wing_area_m2, sizing.mean_chord_m, airfoil_thickness_ratio(sizing.airfoil),
                                      sizing.epp_panel_density_kg_m3, root_thickness_scale=SCALE)
    start = epp_blended.kit.spar.joint_y_m + S.sheet_for("doubler").thickness_m
    share = _outboard_share(start / epp_blended.layout.wing.semi_span_m, WING_TAPER_RATIO)
    kit_added_kg = _wing_foam_kg(epp_blended.kit) - _wing_foam_kg(epp_thin.kit)
    assert kit_added_kg > 0.0
    assert kit_added_kg == pytest.approx((booked_kg - base_kg) * share, rel=FOAM_INCREMENT_REL)


def test_the_wing_foam_mass_is_todays_at_one_and_grows_with_the_blend() -> None:
    args = (0.5, 0.2, 0.092, 30.0)
    assert epp_wing_foam_mass_kg(*args) == epp_surface_mass_kg(*args)
    assert epp_wing_foam_mass_kg(*args, root_thickness_scale=1.0) == epp_surface_mass_kg(*args)
    at_cap = epp_wing_foam_mass_kg(*args, root_thickness_scale=ROOT_THICKNESS_CAP)
    assert at_cap == pytest.approx(epp_surface_mass_kg(*args) * (
        1.0 + (ROOT_THICKNESS_CAP - 1.0) * blend_volume_weight(WING_TAPER_RATIO)), rel=1e-12)


@pytest.mark.parametrize("taper", [0.5, 1.0])
def test_blend_volume_weight_matches_quadrature(taper: float) -> None:
    """The blend's share of the foam volume: local section area ~ t x c ~ scale x c^2, so w weighted by c^2."""
    eta = np.linspace(0.0, 1.0, QUADRATURE_POINTS)
    weight = np.array([root_blend.thickness_scale_at(e, 2.0) - 1.0 for e in eta])  # w(eta) = scale - 1 at scale 2
    chord_sq = (1.0 + (taper - 1.0) * eta) ** 2
    expected = np.trapezoid(weight * chord_sq, eta) / np.trapezoid(chord_sq, eta)
    assert blend_volume_weight(taper) == pytest.approx(float(expected), rel=1e-4)


# ----------------------------------------------------------------------- fix round 1 (6f review) ---
SOFT: Final[FabricationSettings] = S.model_copy(
    update={"carbon_shear_modulus_pa": S.carbon_shear_modulus_pa * 0.5})
# A constructed case (probe, task6f-logs/fix1-probe-dbox.log): with half the carbon shear modulus g1's spar needs a
# D-box against aileron reversal: the 3 mm sheet on the thin root, the 2 mm sheet on the x1.06 root (its D-cells are
# deeper), so the stiffness check's section shows in the sheet the root choice takes.
# Task 17 re-pin: under the V_C gust the thin root is a 14x12 with a bonded insert and takes the 2.5 mm sheet (was 3 mm);
# the x1.06 root (16x14) still takes 2 mm (task17-logs/e/soft-dbox-probe.log).
# Rewritten (Task 16; gust cap, cbee9ada): these three run on g1's flat kit as the closure closed it (the round g1's kit
# is gone). There, with half the shear modulus, the thin root is refused even with the 3 mm sheet (aileron reversal at
# 28.2 m/s, 29.0 needed) and the x1.06 root takes the 3 mm sheet (measured); on the saved round g1 the gust cap had
# already left the thin root refused (29.0 m/s against 29.0) and the blended one on 2.5 mm.
SOFT_SHEET_BLENDED_M: Final[float] = 0.003


@pytest.fixture(scope="module")
def g1_flat() -> G1:
    from tests.cad_helpers import _fitted_layout  # noqa: PLC0415
    from tests.pod_fixtures import closed_design  # noqa: PLC0415

    sizing, bom = closed_design("g1")
    layout = _fitted_layout(sizing, bom)
    airfoil = load_airfoil(layout.airfoil)
    spar = wing_spar_choice(sizing, layout, airfoil, S)
    return G1(sizing, bom, layout, airfoil, spar, _spar_inputs(sizing, layout, airfoil, S).joint_m)


@pytest.fixture(scope="module")
def g1_soft(g1_flat: G1) -> SparPlan:
    return wing_spar_choice(g1_flat.sizing, _blended(g1_flat.layout), g1_flat.airfoil, SOFT)


def test_the_root_choice_checks_the_stiffness_on_the_blended_section(g1_flat: G1, g1_soft: SparPlan) -> None:
    g1 = g1_flat
    with pytest.raises(KitUnavailable, match="too flexible even with the 3 mm balsa D-box"):
        wing_spar_choice(g1.sizing, g1.layout, g1.airfoil, SOFT)  # the thin section: no sheet saves it
    assert g1_soft.dbox_thickness_m == SOFT_SHEET_BLENDED_M
    wing = g1.layout.wing
    # Task 9: the spar choice also carries the wing's TN 4197 estimate on `stiffness.flutter` (`wing_stiffness` alone
    # leaves it None), so the deflection and reversal checks are compared with it set aside (Task 17)
    assert g1_soft.stiffness.flutter is not None
    assert dataclasses.replace(g1_soft.stiffness, flutter=None) == wing_stiffness(
        g1_soft, g1.airfoil, SOFT_SHEET_BLENDED_M, g1.sizing.mtow_kg, wing.semi_span_m, wing.chord_at,
        g1.sizing.aspect_ratio, g1.sizing.v_cruise_ms, SOFT, section_of=_sections(g1.layout, g1.airfoil, SCALE))


def _choice_dbox_kg(g1: G1, spar: SparPlan) -> float:
    """The D-box sheet the root choice books (K-36): its mass less the spar, sockets and overwrap."""
    layout = _blended(g1.layout)
    overwrap = wing_box_overwrap(layout, spar, plate_loads(g1.sizing, SOFT), SOFT)
    total = _built_up_spar_mass_kg(spar, overwrap, layout, g1.airfoil, SOFT)
    return total - wing_spar_mass_kg(spar, SOFT) - overwrap.mass_kg


def test_the_root_choice_books_the_blended_dbox_sheet(g1_flat: G1, g1_soft: SparPlan) -> None:
    g1 = g1_flat
    wing = g1.layout.wing
    area = dbox_material_m2(g1_soft, g1.airfoil, wing.semi_span_m, wing.chord_at, SOFT,
                            section_of=_sections(g1.layout, g1.airfoil, SCALE))
    density = areal_density_kg_m2("dbox", SOFT, SOFT_SHEET_BLENDED_M)
    assert _choice_dbox_kg(g1, g1_soft) == pytest.approx(density * area, rel=1e-12)
    assert area > dbox_material_m2(g1_soft, g1.airfoil, wing.semi_span_m, wing.chord_at, SOFT)


def test_the_kit_dbox_is_the_blended_area_the_root_choice_booked(g1_flat: G1, g1_soft: SparPlan) -> None:
    g1 = g1_flat
    layout = _blended(g1.layout)
    kit = build_kit(g1.sizing, layout, g1.airfoil, real_components({"g1": (g1.sizing, g1.bom)}, "g1", layout), SOFT)
    assert kit.spar.dbox_thickness_m == SOFT_SHEET_BLENDED_M
    dbox = next(c for c in kit.covering if c.kind == "dbox")
    wing = layout.wing
    assert dbox.area_m2 == dbox_material_m2(kit.spar, g1.airfoil, wing.semi_span_m, wing.chord_at, SOFT,
                                            section_of=_sections(g1.layout, g1.airfoil, SCALE))
    # sizing's booking (the root choice) and the kit's sheet agree at x1.06
    density = areal_density_kg_m2("dbox", SOFT, SOFT_SHEET_BLENDED_M)
    assert dbox.area_m2 * density == pytest.approx(_choice_dbox_kg(g1, kit.spar), rel=1e-12)


def test_the_pin_and_bolt_search_reads_the_blended_root_doubler(g1: G1) -> None:
    plain, _ = root_spar_outlines(g1.layout, g1.airfoil, g1.spar, S)
    thick, _ = root_spar_outlines(_blended(g1.layout), g1.airfoil, g1.spar, S)
    section = section_at(g1.airfoil, g1.layout.wing.semi_span_m, g1.spar.joint_y_m, SCALE)
    expected = _thickness_extent(section) / _thickness_extent(g1.airfoil)
    assert thick.bounding_box().size.Y / plain.bounding_box().size.Y == pytest.approx(expected, rel=1e-3)


def test_the_pin_boss_and_nut_plate_fit_inside_the_blended_root(g1: G1, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.tools.fabrication import wing_parts

    seen: list[str] = []
    real = wing_parts._fit_profile

    def spy(airfoil: AirfoilShape, chord_m: float, settings: FabricationSettings) -> object:
        seen.append(airfoil.name)
        return real(airfoil, chord_m, settings)

    monkeypatch.setattr(wing_parts, "_fit_profile", spy)
    layout = _blended(g1.layout)
    # g1's pin needs no boss: force one to reach the boss's fit check (its nut plate would then clash with it, so
    # the nut plate is checked on g1's own plan)
    boss = dataclasses.replace(g1.spar, pin=dataclasses.replace(g1.spar.pin, root_boss=True))
    assert wing_parts._root_pin_boss(layout, g1.airfoil, boss, S)
    wing_parts._nut_plate(layout, g1.airfoil, g1.spar, S)
    assert len(seen) == 2  # the pin boss, then the nut plate
    assert set(seen) == {f"{g1.airfoil.name}_t{SCALE:.2f}"}


def test_the_shell_fallback_ribs_are_the_blended_section(g1: G1) -> None:
    from src.tools.aero_cad.structure import build_wing_structure, rib_stations

    plain = build_wing_structure(g1.layout, g1.airfoil)
    thick = build_wing_structure(_blended(g1.layout), g1.airfoil)
    root_y = rib_stations(g1.layout)[0]
    expected = (_thickness_extent(section_at(g1.airfoil, g1.layout.wing.semi_span_m, root_y, SCALE))
                / _thickness_extent(g1.airfoil))
    ratio = thick.ribs[0].bounding_box().size.Z / plain.ribs[0].bounding_box().size.Z
    assert ratio == pytest.approx(expected, rel=2e-3)
    count = len(plain.ribs) // 2
    assert thick.ribs[count - 1].volume == plain.ribs[count - 1].volume  # the tip rib
    assert [s.volume for s in thick.spars] == [s.volume for s in plain.spars]  # the spar stays the base's


def test_the_ruled_loft_is_the_deprecated_make_lofts_solid() -> None:
    from src.tools.fabrication.foam_parts import ruled_loft

    base = load_airfoil("sd7037")
    wires = [airfoil_face(section, chord).outer_wire().moved(bd.Location((0.0, y, 0.0), (90.0, 0.0, 0.0)))
             for section, chord, y in ((scaled_section(base, SCALE), 0.22, 0.05), (base, 0.2, 0.3), (base, 0.15, 0.6))]
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        solid = ruled_loft(wires)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        reference = bd.Solid.make_loft(wires, ruled=True)
    assert solid.volume == reference.volume


def test_the_stiffness_section_function_is_the_layouts() -> None:
    from src.tools.fabrication.wing_stiffness import section_of_y

    base = load_airfoil("sd7037")
    assert section_of_y(base, None)(0.3) is base
    layout = layout_from_sizing(saved_kit_design("g1_custom")[1])
    sections = _sections(layout, base, SCALE)
    assert section_of_y(base, sections) is sections
