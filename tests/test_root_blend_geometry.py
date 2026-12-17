"""Task 6f: the blended (thicker) wing root in the geometry: the layout, the ribs, the spar depth, the D-box, the
flutter panel, the OpenVSP sections and the EPP foam wing (its kit panels and the foam mass sizing books).

One depth envelope everywhere (ruling, Task 6e review): every consumer reads the section of its own station,
`root_blend.section_at(airfoil, semi_span, y, layout.root_thickness_scale)`; at scale 1.0 every path is today's.

g1 is the saved kit design (tests/data/kit_designs/g1) with `root_thickness_scale` set on its sizing record: a
constructed case (a real run that reaches the scale re-sizes, and its drag moves MTOW a little). g1_epp_hand is
sized at the scale (`size_aircraft` with the override), so its sizing books the blended foam itself.
"""

import dataclasses
from typing import Final, NamedTuple, Optional

import numpy as np
import pytest

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.knobs import ROOT_THICKNESS_CAP, ROOT_THICKNESS_SCALE_KEY
from src.schemas.state import SizingOutput
from src.tools.aero_cad import components, root_blend
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.aero_cad.root_blend import blend_volume_weight, section_at
from src.tools.database.matcher import select_bom
from src.tools.fabrication import epp_kit
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.foam_parts import channel_diameter_m
from src.tools.fabrication.fuselage_parts import socket_axis_m
from src.tools.fabrication.kit import Kit
from src.tools.fabrication.spar_choice import _spar_inputs, wing_spar_choice
from src.tools.fabrication.structure_checks import wing_panel_geometry
from src.tools.fabrication.tubes import SparPlan
from src.tools.fabrication.wing_parts import spar_depth_at, wing_ribs
from src.tools.fabrication.wing_stiffness import WingStiffness, dbox_material_m2, wing_stiffness
from src.tools.sizing.epp_mass import airfoil_thickness_ratio, epp_surface_mass_kg, epp_wing_foam_mass_kg
from src.tools.sizing.layouts import WING_TAPER_RATIO
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.structures.spar_tube import epp_wing_spar
from src.ui.examples import G1_EPP_HAND
from tests.cad_helpers import _test_battery, fitted_layout
from tests.reference_designs import saved_kit_design

S: Final[FabricationSettings] = DEFAULT_FABRICATION
SCALE: Final[float] = 1.06  # the spec's probe: x1.06 builds g1 under the gust (16x14 root)
TUBE_16_MM: Final[float] = 0.016
DEPTH_AT_ONE_M: Final[float] = 0.0153  # the options study: g1's joint depth at x1.00 (14 mm the deepest stock)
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
    _, sizing, bom = saved_kit_design("g1")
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
    assert dbox_material_m2(spar, g1.airfoil, wing.semi_span_m, wing.chord_at, S, root_scale=1.0) == area_100
    assert dbox_material_m2(spar, g1.airfoil, wing.semi_span_m, wing.chord_at, S, root_scale=SCALE) > area_100

    def stiffness(dbox_m: Optional[float], scale: float) -> WingStiffness:
        return wing_stiffness(spar, g1.airfoil, dbox_m, g1.sizing.mtow_kg, wing.semi_span_m, wing.chord_at,
                              g1.sizing.aspect_ratio, g1.sizing.v_cruise_ms, S, root_scale=scale)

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
        layout = _blended(self.layout, scale)
        return EppKit(self.sizing, layout, build_kit(self.sizing, layout, load_airfoil(layout.airfoil), self.placed, S))


@pytest.fixture(scope="module")
def epp_design(catalog) -> EppDesign:
    """g1_epp_hand sized at x1.06 (its sizing books the blended foam, and its MTOW moves with it)."""
    sizing = size_aircraft(G1_EPP_HAND, {ROOT_THICKNESS_SCALE_KEY: SCALE})
    bom = select_bom(catalog, component_needs(sizing, G1_EPP_HAND))
    layout = fitted_layout(sizing, bom, with_propeller=True)
    battery = _test_battery(layout).at_x(socket_axis_m(layout, 0.0)[0])
    return EppDesign(sizing, layout, (components.payload(bom, layout), components.cruise_motor(bom, layout), battery))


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
    sizing = epp_blended.sizing
    base_kg = epp_surface_mass_kg(sizing.wing_area_m2, sizing.mean_chord_m, airfoil_thickness_ratio(sizing.airfoil),
                                  sizing.epp_panel_density_kg_m3)
    booked_kg = _booked_wing_foam_kg(sizing)
    # sizing books the blended section on its own planform: the blend's chord-squared-weighted share thicker
    assert booked_kg == pytest.approx(base_kg * (1.0 + (SCALE - 1.0) * blend_volume_weight(WING_TAPER_RATIO)),
                                      rel=1e-6)
    # ... and the kit builds that addition, less the share inside the pod (sizing books the whole planform)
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
