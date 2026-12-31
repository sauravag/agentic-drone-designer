"""OpenVSP OML generation, watertight STEP export, VSPAERO run matrix and ParasiteDrag (SRS 4.3 step 1).

Run matrix (VLM on the lifting surfaces): alpha in {-4, 0, 4, 8, 12} deg; beta = 5 deg; aileron,
elevator and rudder at 10 deg (a V-tail: each ruddervator panel alone at 10 deg instead of elevator and rudder).
Fuselage, booms and rotor discs are excluded from VLM (see stability.py for the handbook fuselage corrections);
booms and fuselage are in the OML/drag set.

Empirical conventions verified against OpenVSP 3.56 / VSPAERO 7.2.2 (and guarded at runtime by
stability._check_control_conventions):
  * equal gains on a mirrored control surface deflect it ANTISYMMETRICALLY, so the elevator's mirror
    gain is -1 and the ailerons keep +1;
  * a mirrored surface's gains are "<surf>_0_Gain" for the main (+y, right) panel and "<surf>_1_Gain" for the planar
    mirror (left), so gains (1, 0) deflect the right panel alone and (0, 1) the left one (a VSPAERO probe of the
    G1 V-tail: (1, 0) yaws nose-right and rolls left for trailing edge down, as only the right panel can);
  * plain EXPORT_STEP assumes feet and writes untrimmed patches, so the OML goes through the
    SurfaceIntersection analysis with CADLenUnit = metres, which yields one trimmed watertight solid.
"""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Optional, Sequence

import aerosandbox as asb
import openvsp as vsp

from src.schemas.requirements import BUILT_UP_WING
from src.schemas.state import AeroStabilityOutput, SizingOutput
from src.tools.aero_cad.airfoil_geometry import load_airfoil, write_selig_dat
from src.tools.aero_cad.layout import (
    AILERON_CHORD_FRACTION,
    AILERON_ETA,
    TAIL_CONTROL_CHORD_FRACTION,
    TAIL_CONTROL_ETA,
    AircraftLayout,
    Boom,
    SurfacePlanform,
)
from src.tools.aero_cad.oml_whole import check_oml_whole, fuse_booms
from src.tools.aero_cad.packing_errors import OmlNotWatertightError
from src.tools.aero_cad.root_blend import ROOT_FADE_END_ETA, ROOT_HOLD_ETA, check_root_scale, scaled_section
from src.tools.aero_cad.stability import (
    AeroAnalysisError,
    AeroCoefficients,
    ReferenceGeometry,
    VspaeroCases,
    derive_stability,
)
from src.tools.sizing.aero_model import (MISC_DRAG_FACTOR, air_properties, camera_drag_area_m2, corner_drag_factor,
                                         nose_drag_area_m2, surface_drag_factor,
                                         with_surface_drag_factor)
from src.tools.gear_drag import layout_gear_drag_m2
from src.tools.sizing.pod_shape import PodSection
from src.tools.sizing.topology import surface_laminar_fraction

logger = logging.getLogger(__name__)

ALPHA_SWEEP_DEG: Final[tuple[float, ...]] = (-4.0, 0.0, 4.0, 8.0, 12.0)
BETA_DEG: Final[float] = 5.0
DEFLECTION_DEG: Final[float] = 10.0
WAKE_ITERATIONS: Final[int] = 3
MIRROR_GAIN_SYMMETRIC: Final[float] = -1.0
ELEVATOR_GAINS: Final[tuple[float, float]] = (1.0, MIRROR_GAIN_SYMMETRIC)  # (main, mirror): symmetric deflection
RIGHT_PANEL_GAINS: Final[tuple[float, float]] = (1.0, 0.0)  # the main (+y) panel alone
LEFT_PANEL_GAINS: Final[tuple[float, float]] = (0.0, 1.0)  # the mirrored (-y) panel alone
DEFAULT_GAIN: Final[float] = 1.0  # OpenVSP's auto-grouped gain, restored after a per-panel case

ROTOR_AXIS_ROTATION_DEG: Final[float] = -90.0  # PROP disc normal from +x to +z (lift rotor)
# OpenVSP splits a tube's skin along its sides, top and bottom. The layout puts a lift boom's top on the wing's chord
# line, so the top split line would meet the wing's leading edge in one point, and the wing's faces there come out
# invalid (g2 and g2_vtail, 2026-12-23). Rolling the round tube changes no geometry and moves the split lines away.
LIFT_BOOM_ROLL_DEG: Final[float] = 45.0
MAX_PLAUSIBLE_CD0: Final[float] = 0.2
COMPONENT_SUM_TOLERANCE: Final[float] = 0.01  # ParasiteDrag component CD0 must add up to the total within 1 %
PERCENT: Final[float] = 100.0  # OpenVSP's PercLam is a percentage

LIFT_SET: Final[int] = vsp.SET_FIRST_USER
OML_SET: Final[int] = vsp.SET_FIRST_USER + 1
SWEEP: Final[str] = "VSPAEROSweep"
COMPUTE_GEOMETRY: Final[str] = "VSPAEROComputeGeometry"
HISTORY: Final[str] = "VSPAERO_History"
COMP_GEOM: Final[str] = "CompGeom"


# Component names OpenVSP shows for the tail surfaces (kept stable for stored models).
VSP_TAIL_NAMES: Final[dict[str, str]] = {"htail": "HTail", "vtail": "VTail", "vtail_pair": "VTailPair"}
# Tail control sets the run matrix knows how to deflect.
SUPPORTED_TAIL_CONTROLS: Final[tuple[frozenset[str], ...]] = (frozenset({"elevator", "rudder"}),
                                                               frozenset({"ruddervator"}))


@dataclass(frozen=True)
class VspModel:
    wing: str
    tail_controls: tuple[tuple[str, str], ...]  # (control kind, OpenVSP component name) of each tail surface
    tail_ids: tuple[str, ...] = ()  # OpenVSP geom ID of each tail surface (ParasiteDrag rows are keyed by ID)
    fuselage: str = ""  # OpenVSP geom ID of the pod
    tail_boom_ids: tuple[str, ...] = ()  # OpenVSP geom ID of each tail boom
    lift_boom_ids: tuple[str, ...] = ()  # and of each lift boom

    @property
    def boom_ids(self) -> tuple[str, ...]:
        return (*self.tail_boom_ids, *self.lift_boom_ids)

    def tail_named(self, control: str) -> str:
        """The OpenVSP component carrying `control`."""
        return next(name for kind, name in self.tail_controls if kind == control)


@dataclass(frozen=True)
class FlightCondition:
    altitude_m: float
    vinf_ms: float
    rho: float
    mach: float
    re_cref: float
    x_ref_m: float
    z_ref_m: float


# ------------------------------------------------------------------------------------ geometry ---
def _set_subsurf(ss_id: str, name: str, value: float) -> None:
    pid: Optional[str] = next((p for p in vsp.GetSubSurfParmIDs(ss_id) if vsp.GetParmName(p) == name), None)
    if pid is None:
        raise AeroAnalysisError(f"OpenVSP sub-surface has no parameter {name!r}")
    vsp.SetParmVal(pid, value)


def _add_control(geom: str, eta: tuple[float, float], chord_fraction: float) -> None:
    ss: str = vsp.AddSubSurf(geom, vsp.SS_CONTROL)
    for name, value in (("EtaFlag", 1.0), ("EtaStart", eta[0]), ("EtaEnd", eta[1]),
                        ("Length_C_Start", chord_fraction), ("Length_C_End", chord_fraction)):
        _set_subsurf(ss, name, value)


def wing_sections(layout: AircraftLayout) -> tuple[tuple[float, float], ...]:
    """(eta, thickness scale) of each wing section (spec addendum, "The blended root section"): the root and the tip
    at a scale of 1 (today's single segment), else the root and eta ROOT_HOLD_ETA at the root scale, then
    ROOT_FADE_END_ETA and the tip at 1 (three segments; the blend is linear between the inboard two)."""
    scale = layout.root_thickness_scale
    if scale == 1.0:
        return ((0.0, 1.0), (1.0, 1.0))
    check_root_scale(scale)
    return ((0.0, scale), (ROOT_HOLD_ETA, scale), (ROOT_FADE_END_ETA, 1.0), (1.0, 1.0))


def _section_dats(layout: AircraftLayout, out_dir: Path) -> tuple[tuple[float, Path], ...]:
    """Each wing section's (eta, Selig file): the base airfoil's, or its thickened copy (`root_blend.scaled_section`,
    named `<airfoil>_t<scale>.dat`) where the scale is above 1."""
    shape = load_airfoil(layout.airfoil)
    dats: list[tuple[float, Path]] = []
    for eta, scale in wing_sections(layout):
        section = scaled_section(shape, scale)
        dats.append((eta, write_selig_dat(section, out_dir / "airfoils" / f"{section.name}.dat")))
    return tuple(dats)


def _set_segment(gid: str, index: int, p: SurfacePlanform, eta: tuple[float, float]) -> None:
    """Wing segment `index` (XSec_<index>) from span fraction eta[0] to eta[1]: its span and its end chords."""
    y0, y1 = eta[0] * p.semi_span_m, eta[1] * p.semi_span_m
    vsp.SetDriverGroup(gid, index, vsp.SPAN_WSECT_DRIVER, vsp.ROOTC_WSECT_DRIVER, vsp.TIPC_WSECT_DRIVER)
    for parm, value in (("Span", y1 - y0), ("Root_Chord", p.chord_at(y0)), ("Tip_Chord", p.chord_at(y1)),
                        ("Sweep", p.sweep_deg), ("Sweep_Location", 0.0), ("Dihedral", p.dihedral_deg)):
        vsp.SetParmVal(gid, parm, f"XSec_{index}", value)


def _add_surface(name: str, p: SurfacePlanform, airfoil_dat: Optional[Path], vertical: bool = False,
                 sections: Optional[tuple[tuple[float, Path], ...]] = None) -> str:
    """A lifting surface: one segment with `airfoil_dat` at both ends (None: OpenVSP's default section), or, with
    `sections` ((eta, Selig file) from root to tip), one segment between each pair, each section its own file."""
    gid: str = vsp.AddGeom("WING")
    vsp.SetGeomName(gid, name)
    if sections is None:
        vsp.SetDriverGroup(gid, 1, vsp.SPAN_WSECT_DRIVER, vsp.ROOTC_WSECT_DRIVER, vsp.TIPC_WSECT_DRIVER)
        for parm, value in (("Span", p.semi_span_m), ("Root_Chord", p.root_chord_m), ("Tip_Chord", p.tip_chord_m),
                            ("Sweep", p.sweep_deg), ("Sweep_Location", 0.0), ("Dihedral", p.dihedral_deg)):
            vsp.SetParmVal(gid, parm, "XSec_1", value)
    else:
        for _ in range(len(sections) - 2):  # the new geom has one segment; each insert adds one
            vsp.InsertXSec(gid, 1, vsp.XS_FILE_AIRFOIL)
        vsp.Update()  # the inserted segments take their drivers only once the geom is updated
        for index in range(1, len(sections)):
            _set_segment(gid, index, p, (sections[index - 1][0], sections[index][0]))
            vsp.Update()
    vsp.SetParmVal(gid, "X_Rel_Location", "XForm", p.x_le_root_m)
    vsp.SetParmVal(gid, "Z_Rel_Location", "XForm", p.z_root_m)
    if vertical:
        vsp.SetParmVal(gid, "X_Rel_Rotation", "XForm", 90.0)
        vsp.SetParmVal(gid, "Sym_Planar_Flag", "Sym", 0.0)
    dats = [airfoil_dat] * 2 if sections is None else [dat for _, dat in sections]
    if dats[0] is not None:
        surf = vsp.GetXSecSurf(gid, 0)
        for i in range(vsp.GetNumXSec(surf)):
            vsp.ChangeXSecShape(surf, i, vsp.XS_FILE_AIRFOIL)
            vsp.ReadFileAirfoil(vsp.GetXSec(surf, i), str(dats[i]))
    vsp.Update()
    return gid


def _shape_section(surf: str, index: int, section: PodSection) -> None:
    """Fuselage section `index` as the pod's `section`: a circle for a round pod, else a rectangle with rounded
    corners."""
    if section.is_round:
        shape, parms = vsp.XS_CIRCLE, (("Circle_Diameter", 2.0 * section.half_width_m),)
    else:
        shape, parms = vsp.XS_ROUNDED_RECTANGLE, (("RoundedRect_Width", 2.0 * section.half_width_m),
                                                  ("RoundedRect_Height", 2.0 * section.half_height_m),
                                                  ("RoundRectXSec_Radius", section.corner_radius_m))
    vsp.ChangeXSecShape(surf, index, shape)
    xsec = vsp.GetXSec(surf, index)
    for name, value in parms:
        vsp.SetParmVal(vsp.GetXSecParm(xsec, name), value)


def _add_fuselage(layout: AircraftLayout) -> str:
    profile = layout.pod.profile
    fid: str = vsp.AddGeom("FUSELAGE")
    vsp.SetGeomName(fid, "Fuselage")
    vsp.SetParmVal(fid, "Length", "Design", layout.fuselage_length_m)
    surf = vsp.GetXSecSurf(fid, 0)
    while vsp.GetNumXSec(surf) - 2 < len(profile):  # keep the nose and tail points closed
        vsp.InsertXSec(fid, 1, vsp.XS_CIRCLE)
    if vsp.GetNumXSec(surf) - 2 != len(profile):
        raise AeroAnalysisError(f"fuselage has {vsp.GetNumXSec(surf) - 2} interior sections, profile needs {len(profile)}")
    for i, (x_frac, scale) in enumerate(profile, start=1):
        _shape_section(surf, i, layout.pod.full_section.scaled(scale))
        vsp.SetParmVal(vsp.GetXSecParm(vsp.GetXSec(surf, i), "XLocPercent"), x_frac)
    vsp.Update()
    return fid


def _add_boom(name: str, boom: Boom, roll_deg: float = 0.0) -> str:
    """A boom as the constant-diameter tube sizing books: a FUSELAGE of two equal circles joined by straight lines, its
    ends closed flat. (OpenVSP's POD is a spindle, pointed at both ends, with 0.72 of the tube's skin.) `roll_deg`
    turns the tube about its axis (LIFT_BOOM_ROLL_DEG)."""
    bid: str = vsp.AddGeom("FUSELAGE")
    vsp.SetGeomName(bid, name)
    vsp.SetParmVal(bid, "Length", "Design", boom.length_m)
    surf = vsp.GetXSecSurf(bid, 0)
    while vsp.GetNumXSec(surf) > 2:
        vsp.CutXSec(bid, 1)
    for i in range(2):
        vsp.ChangeXSecShape(surf, i, vsp.XS_CIRCLE)
        xsec = vsp.GetXSec(surf, i)
        vsp.SetParmVal(vsp.GetXSecParm(xsec, "Circle_Diameter"), boom.diameter_m)
        vsp.SetXSecContinuity(xsec, 0)
        vsp.SetXSecTanAngles(xsec, vsp.XSEC_BOTH_SIDES, 0.0, 0.0, 0.0, 0.0)  # straight sides: no bulge between them
    for cap in ("CapUMinOption", "CapUMaxOption"):
        vsp.SetParmVal(bid, cap, "EndCap", float(vsp.FLAT_END_CAP))
    for axis, value in (("X", boom.x_start_m), ("Y", boom.y_m), ("Z", boom.z_m)):
        vsp.SetParmVal(bid, f"{axis}_Rel_Location", "XForm", value)
    vsp.SetParmVal(bid, "X_Rel_Rotation", "XForm", roll_deg)
    vsp.Update()
    return bid


def _add_rotor(index: int, hub: tuple[float, float, float], diameter: float) -> str:
    rid: str = vsp.AddGeom("PROP")
    vsp.SetGeomName(rid, f"LiftRotor{index}")
    vsp.SetParmVal(rid, "PropMode", "Design", float(vsp.PROP_DISK))
    vsp.SetParmVal(rid, "Diameter", "Design", diameter)
    for axis, value in zip("XYZ", hub):
        vsp.SetParmVal(rid, f"{axis}_Rel_Location", "XForm", value)
    vsp.SetParmVal(rid, "Y_Rel_Rotation", "XForm", ROTOR_AXIS_ROTATION_DEG)
    return rid


def _set_laminar_fraction(surfaces: tuple[str, ...], laminar_fraction: Optional[float]) -> None:
    """ParasiteDrag's laminar share on the lifting surfaces (bodies and booms stay fully turbulent)."""
    if laminar_fraction is None:
        return
    for geom in surfaces:
        vsp.SetParmVal(vsp.GetParm(geom, "PercLam", "ParasiteDragProps"), PERCENT * laminar_fraction)


def build_model(layout: AircraftLayout, out_dir: Path, laminar_fraction: Optional[float] = None) -> VspModel:
    """Fresh OpenVSP model of `layout`, with lifting surfaces in LIFT_SET and the OML in OML_SET. The lifting
    surfaces carry `laminar_fraction` for ParasiteDrag (`topology.surface_laminar_fraction`; None keeps OpenVSP's
    fully turbulent default), so the exported .vsp3 reproduces the analysis."""
    vsp.VSPRenew()
    if layout.root_thickness_scale == 1.0:  # today's single segment, byte for byte
        dat: Path = write_selig_dat(load_airfoil(layout.airfoil), out_dir / "airfoils" / f"{layout.airfoil}.dat")
        fuselage = _add_fuselage(layout)
        wing = _add_surface("Wing", layout.wing, dat)
    else:  # the blended root: three segments, the thickened sections inboard
        sections = _section_dats(layout, out_dir)
        fuselage = _add_fuselage(layout)
        wing = _add_surface("Wing", layout.wing, None, sections=sections)
    controls: frozenset[str] = frozenset(t.control for t in layout.tail_surfaces)
    if controls not in SUPPORTED_TAIL_CONTROLS or len(layout.tail_surfaces) != len(controls):
        raise ValueError(f"no VSPAERO run matrix for tail controls {sorted(t.control for t in layout.tail_surfaces)}; "
                         f"supported: {[sorted(c) for c in SUPPORTED_TAIL_CONTROLS]}")
    tail: dict[str, str] = {
        t.name: _add_surface(VSP_TAIL_NAMES.get(t.name, t.name), t.planform, None, vertical=t.is_vertical)
        for t in layout.tail_surfaces
    }
    _add_control(wing, AILERON_ETA, AILERON_CHORD_FRACTION)
    for gid in tail.values():
        _add_control(gid, TAIL_CONTROL_ETA, TAIL_CONTROL_CHORD_FRACTION)
    tail_booms = [_add_boom("TailBoom" if i == 0 else f"TailBoom{i}", b) for i, b in enumerate(layout.tail_booms)]
    lift_booms = [_add_boom(f"VtolBoom{i}", b, LIFT_BOOM_ROLL_DEG) for i, b in enumerate(layout.vtol_booms)]
    for i, hub in enumerate(layout.rotor_positions):
        _add_rotor(i, hub, layout.rotor_diameter_m)  # shown in the .vsp3; not part of the OML or VLM
    for gid in (wing, *tail.values()):
        vsp.SetSetFlag(gid, LIFT_SET, True)
    for gid in (fuselage, wing, *tail.values(), *tail_booms, *lift_booms):
        vsp.SetSetFlag(gid, OML_SET, True)
    _set_laminar_fraction((wing, *tail.values()), laminar_fraction)
    vsp.Update()
    vsp.AutoGroupVSPAEROControlSurfaces()
    return VspModel(wing=wing, tail_controls=tuple((t.control, VSP_TAIL_NAMES.get(t.name, t.name))
                                                   for t in layout.tail_surfaces), tail_ids=tuple(tail.values()),
                    fuselage=fuselage, tail_boom_ids=tuple(tail_booms), lift_boom_ids=tuple(lift_booms))


def export_oml(out_dir: Path) -> tuple[Path, Path]:
    """Write `oml.vsp3` and the trimmed, watertight `oml.step` (metres)."""
    vsp3: Path = out_dir / "oml.vsp3"
    vsp.WriteVSPFile(str(vsp3))
    return vsp3, _trim_oml(out_dir / "oml.step")


def _trim_oml(step: Path) -> Path:
    """Trim the OML set's surfaces against each other into `step` (metres)."""
    step.unlink(missing_ok=True)
    si = "SurfaceIntersection"
    vsp.SetAnalysisInputDefaults(si)
    vsp.SetIntAnalysisInput(si, "SelectedSetIndex", [OML_SET])
    vsp.SetIntAnalysisInput(si, "STEPFileFlag", [1])
    vsp.SetIntAnalysisInput(si, "IGESFileFlag", [0])
    vsp.SetIntAnalysisInput(si, "CADLenUnit", [vsp.LEN_M])
    vsp.SetIntAnalysisInput(si, "STEPRepresentation", [vsp.STEP_BREP])
    vsp.SetStringAnalysisInput(si, "STEPFileName", [str(step)])
    vsp.ExecAnalysis(si)
    if not step.is_file() or step.stat().st_size == 0:
        raise OmlNotWatertightError(f"OpenVSP SurfaceIntersection did not write {step}")
    return step


def oml_skin_m2() -> float:
    """The OML's outer skin by OpenVSP's own mesh (CompGeom). It adds that mesh to the model, which changes a later
    VSPAERO result, so it is measured last."""
    vsp.SetAnalysisInputDefaults(COMP_GEOM)
    for key, value in (("Set", OML_SET), ("WriteCSVFlag", 0), ("WriteTXTFlag", 0)):
        vsp.SetIntAnalysisInput(COMP_GEOM, key, [value])
    return float(vsp.GetDoubleResults(vsp.ExecAnalysis(COMP_GEOM), "Total_Wet_Area")[0])


def _trim_without(geoms: Sequence[str], step: Path) -> None:
    """Trim the aircraft without `geoms`, which stay in the OML set."""
    for geom in geoms:
        vsp.SetSetFlag(geom, OML_SET, False)
    try:
        _trim_oml(step)
    finally:
        for geom in geoms:
            vsp.SetSetFlag(geom, OML_SET, True)


FIN_SUNK_M: Final[float] = 0.001
FIN_SUNK_BASIS: Final[str] = (
    "measured in OpenVSP 3.56, 2026-12-25: an upright fin's root begins ahead of the horizontal tail. Where it is "
    "thicker than the boom, its open underside there lies in the very plane of the horizontal tail's leading edge, and "
    "the trim fails. With the fin 0.5, 1, 2 or 3 mm deeper in the boom all 13 hulls of g1_hand tried close, 12 of "
    "which did not")


def _trim_with_fin_sunk(model: VspModel, layout: AircraftLayout, step: Path) -> bool:
    """Trim again with a flat pod's fin FIN_SUNK_M deeper in the boom, for the hull alone: the model gets it back where
    it was. False when there is no such fin."""
    fins = [geom for geom, tail in zip(model.tail_ids, layout.tail_surfaces) if tail.is_vertical]
    if layout.pod.is_round or not fins:
        return False
    heights = [vsp.GetParmVal(geom, "Z_Rel_Location", "XForm") for geom in fins]

    def put(down_m: float) -> None:
        for geom, height in zip(fins, heights):
            vsp.SetParmVal(geom, "Z_Rel_Location", "XForm", height - down_m)
        vsp.Update()
    put(FIN_SUNK_M)
    try:
        _trim_oml(step)
    finally:
        put(0.0)
    return True


def _boom_fallbacks(model: VspModel, layout: AircraftLayout) -> list[tuple[str, tuple[str, ...], tuple[Boom, ...]]]:
    """(name, OpenVSP geoms, tubes) of the booms to leave out of the trim, in the order to try them."""
    lift = ("lift booms", model.lift_boom_ids, layout.vtol_booms)
    tail = ("tail boom", model.tail_boom_ids, layout.tail_booms)
    if not (model.lift_boom_ids and model.tail_boom_ids):
        return [boom_set for boom_set in (lift, tail) if boom_set[1]]
    return [lift, ("tail and lift booms", (*tail[1], *lift[1]), (*tail[2], *lift[2]))]


def ensure_whole_oml(model: VspModel, layout: AircraftLayout, step: Path) -> str:
    """Make sure `step` holds the whole aircraft, or raise `packing_errors.OmlNotWatertightError`. Returns the booms the
    CAD kernel had to fuse on ("" when OpenVSP trimmed them all). Call it last (`oml_skin_m2`).

    OpenVSP cannot always trim a thin boom: where the H-tail and fin roots are together as wide as the boom, they pinch
    off a patch of its bare skin behind the pod, OpenVSP takes the patch for a hole ("STEP cutout lies in no face") and
    writes no solid (g1_hand's final layout, stations 0.32-0.36; 2026-12-23). It is then asked to trim the aircraft
    without the booms at fault, and the CAD kernel fuses the same tubes on. The lift booms are tried first, by
    themselves: a tail that stands clear of the pod is lost without its tail boom.

    On a flat pod with a fin it is first asked again with the fin a millimetre deeper in the boom (FIN_SUNK_BASIS).

    Known limit: a tail that stands clear of the pod cannot be saved when its own boom is at fault, so the station is
    refused."""
    skin: float = oml_skin_m2()
    try:
        check_oml_whole(step, skin, layout)
        return ""
    except OmlNotWatertightError as exc:
        failure = exc
    try:
        if _trim_with_fin_sunk(model, layout, step):
            check_oml_whole(step, skin, layout)
            logger.info("[Tool] openvsp_builder: %s; trimmed with the fin %.0f mm deeper in the boom", failure,
                        FIN_SUNK_M * 1e3)
            return ""
    except OmlNotWatertightError as exc:
        logger.info("[Tool] openvsp_builder: %s; with the fin %.0f mm deeper in the boom: %s", failure,
                    FIN_SUNK_M * 1e3, exc)
        failure = exc
    for name, geoms, booms in _boom_fallbacks(model, layout):
        logger.info("[Tool] openvsp_builder: %s; trimming without the %s and fusing them on", failure, name)
        try:
            _trim_without(geoms, step)
            fuse_booms(step, booms)
            check_oml_whole(step, skin, layout)
            return name
        except OmlNotWatertightError as exc:
            failure = exc
    raise failure


# ------------------------------------------------------------------------------------ analysis ---
def flight_condition(layout: AircraftLayout, sizing: SizingOutput, altitude_m: float,
                     temperature_offset_c: float = 0.0) -> FlightCondition:
    """Loiter (max-L/D) speed at the service ceiling on the design day (ISA + temperature_offset_c): sets the VSPAERO
    Reynolds and Mach numbers. The L/D the critic compares is taken from the polar at the sizing CLs
    (`stability.ld_deviations`), not at this speed."""
    atm = asb.Atmosphere(altitude=altitude_m, temperature_deviation=temperature_offset_c)
    rho, mu, a = float(atm.density()), float(atm.dynamic_viscosity()), float(atm.speed_of_sound())
    v: float = sizing.v_loiter_ms
    return FlightCondition(altitude_m=altitude_m, vinf_ms=v, rho=rho, mach=v / a,
                           re_cref=rho * v * layout.wing.mac_m / mu,
                           x_ref_m=layout.wing.x_ac_m, z_ref_m=layout.wing.z_root_m)


def _control_group(geom_name: str) -> tuple[str, list[str]]:
    """(deflection parm, gain parms) of the auto-generated VSPAERO control group for a geom; the gains in panel order
    (main +y panel first, then its mirror), by their "_<index>_Gain" names."""
    for gid in vsp.GetControlSurfaceGroupIDVec():
        if vsp.GetVSPAEROControlGroupNameByID(gid).startswith(f"{geom_name}_"):
            pids = list(vsp.FindContainerParmIDs(gid))
            deflection = next(p for p in pids if vsp.GetParmName(p) == "DeflectionAngle")
            return deflection, sorted((p for p in pids if vsp.GetParmName(p).endswith("_Gain")), key=vsp.GetParmName)
    raise AeroAnalysisError(f"no VSPAERO control-surface group for {geom_name}")


def _sweep_inputs(model: VspModel, cond: FlightCondition, alphas: tuple[float, ...], beta: float, log: Path) -> None:
    vsp.SetAnalysisInputDefaults(SWEEP)
    ints = {"GeomSet": vsp.SET_NONE, "ThinGeomSet": LIFT_SET, "AlphaNpts": len(alphas), "BetaNpts": 1,
            "MachNpts": 1, "ReCrefNpts": 1, "RefFlag": vsp.COMPONENT_REF, "MACFlag": 1,
            "WakeNumIter": WAKE_ITERATIONS, "UnsteadyType": vsp.STABILITY_OFF}
    doubles = {"AlphaStart": alphas[0], "AlphaEnd": alphas[-1], "BetaStart": beta, "MachStart": cond.mach,
               "ReCref": cond.re_cref, "Vinf": cond.vinf_ms, "Rho": cond.rho,
               "Xcg": cond.x_ref_m, "Ycg": 0.0, "Zcg": cond.z_ref_m}
    for key, value in ints.items():
        vsp.SetIntAnalysisInput(SWEEP, key, [int(value)])
    for key, value in doubles.items():
        vsp.SetDoubleAnalysisInput(SWEEP, key, [float(value)])
    vsp.SetStringAnalysisInput(SWEEP, "WingID", [model.wing])
    vsp.SetStringAnalysisInput(SWEEP, "RedirectFile", [str(log)])


def _last(rid: str, key: str) -> float:
    return float(vsp.GetDoubleResults(rid, key)[-1])


def _run_sweep(model: VspModel, cond: FlightCondition, alphas: tuple[float, ...], beta: float,
               log: Path) -> tuple[tuple[AeroCoefficients, ...], ReferenceGeometry]:
    _sweep_inputs(model, cond, alphas, beta, log)
    rid: str = vsp.ExecAnalysis(SWEEP)
    histories = [r for r in vsp.GetStringResults(rid, "ResultsVec") if vsp.GetResultsName(r) == HISTORY] if rid else []
    if len(histories) != len(alphas):
        raise AeroAnalysisError(f"VSPAERO returned {len(histories)} cases for {len(alphas)} requested (see {log})")
    cases = tuple(
        AeroCoefficients(alpha_deg=_last(h, "Alpha"), beta_deg=_last(h, "Beta"), cl=_last(h, "CLtot"),
                         cdi=_last(h, "CDi"), cmx=_last(h, "CMxtot"), cmy=_last(h, "CMytot"), cmz=_last(h, "CMztot"))
        for h in histories
    )
    h = histories[0]
    ref = ReferenceGeometry(sref_m2=_last(h, "FC_Sref_"), cref_m=_last(h, "FC_Cref_"),
                            bref_m=_last(h, "FC_Bref_"), x_ref_m=cond.x_ref_m)
    return cases, ref


def _deflected_case(model: VspModel, cond: FlightCondition, geom_name: str, log: Path,
                    panel_gains: Optional[tuple[float, float]] = None) -> AeroCoefficients:
    """One DEFLECTION_DEG case of a geom's control group. `panel_gains` (main, mirror) for a mirrored surface; None
    keeps OpenVSP's equal gains (antisymmetric on a mirrored surface). The gains are restored afterwards."""
    deflection, gains = _control_group(geom_name)
    if panel_gains is not None:
        if len(gains) != len(panel_gains):
            raise AeroAnalysisError(f"{geom_name} has {len(gains)} control gains, expected a mirrored pair")
        for pid, gain in zip(gains, panel_gains):
            vsp.SetParmVal(pid, gain)
    vsp.SetParmVal(deflection, DEFLECTION_DEG)
    vsp.Update()
    try:
        (case,), _ = _run_sweep(model, cond, (0.0,), 0.0, log)
    finally:
        vsp.SetParmVal(deflection, 0.0)
        for pid in gains:
            vsp.SetParmVal(pid, DEFAULT_GAIN)
        vsp.Update()
    return case


def _tail_cases(model: VspModel, cond: FlightCondition, log: Path) -> dict[str, AeroCoefficients]:
    """The tail deflection cases by VspaeroCases field: elevator and rudder, or each ruddervator panel alone."""
    controls: frozenset[str] = frozenset(kind for kind, _ in model.tail_controls)
    if "ruddervator" in controls:
        pair: str = model.tail_named("ruddervator")
        return {"ruddervator_left": _deflected_case(model, cond, pair, log, LEFT_PANEL_GAINS),
                "ruddervator_right": _deflected_case(model, cond, pair, log, RIGHT_PANEL_GAINS)}
    return {"elevator": _deflected_case(model, cond, model.tail_named("elevator"), log, ELEVATOR_GAINS),
            "rudder": _deflected_case(model, cond, model.tail_named("rudder"), log)}


def run_vspaero(model: VspModel, cond: FlightCondition, work_dir: Path) -> tuple[VspaeroCases, ReferenceGeometry]:
    """The SRS run matrix: alpha sweep, beta = 5 deg, and 10 deg aileron / elevator / rudder (or each ruddervator)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    model_file: Path = work_dir / "model.vsp3"
    vsp.WriteVSPFile(str(model_file))
    vsp.SetVSP3FileName(str(model_file))  # VSPAERO writes its working files next to this
    log: Path = work_dir / "vspaero.log"
    vsp.SetAnalysisInputDefaults(COMPUTE_GEOMETRY)
    vsp.SetIntAnalysisInput(COMPUTE_GEOMETRY, "GeomSet", [vsp.SET_NONE])
    vsp.SetIntAnalysisInput(COMPUTE_GEOMETRY, "ThinGeomSet", [LIFT_SET])
    vsp.ExecAnalysis(COMPUTE_GEOMETRY)
    sweep, ref = _run_sweep(model, cond, ALPHA_SWEEP_DEG, 0.0, log)
    (beta,), _ = _run_sweep(model, cond, (0.0,), BETA_DEG, log)
    cases = VspaeroCases(sweep=sweep, beta=beta, aileron=_deflected_case(model, cond, "Wing", log),
                         deflection_deg=DEFLECTION_DEG, **_tail_cases(model, cond, log))
    return cases, ref


def _component_cd0(rid: str, wanted: Sequence[str], total_cd0: float) -> dict[str, float]:
    """CD0 of the `wanted` components of a ParasiteDrag result, by OpenVSP geom ID. The result has one row
    per OML component (`Comp_ID`, `Comp_CD`: verified in Docker on the G1 model: Fuselage, Wing, HTail, VTail,
    TailBoom), whose CD0 sum to `Total_CD_Total` (checked, so a different row layout is refused, not mis-summed)."""
    ids: list[str] = list(vsp.GetStringResults(rid, "Comp_ID"))
    cds: list[float] = [float(v) for v in vsp.GetDoubleResults(rid, "Comp_CD")]
    if len(ids) != len(cds) or abs(sum(cds) - total_cd0) > COMPONENT_SUM_TOLERANCE * total_cd0:
        raise AeroAnalysisError(f"OpenVSP ParasiteDrag component CD0 ({sum(cds):.5f} over {len(ids)} rows) does not "
                                f"add up to its total ({total_cd0:.5f})")
    missing: list[str] = [g for g in wanted if g not in ids]
    if missing:
        raise AeroAnalysisError(f"OpenVSP ParasiteDrag has no CD0 row for the component(s) {missing}")
    return {g: cds[ids.index(g)] for g in wanted}


def parasite_cd0(model: VspModel, cond: FlightCondition, wing_material: str = BUILT_UP_WING,
                 pod_factor: float = 1.0) -> float:
    """Component build-up zero-lift drag of the OML set, referenced to the wing area (with the laminar fraction the
    model was built with). The wing and tail components carry the bare-foam factor of `wing_material` (EPP), the
    sizing's `EPP_SURFACE_DRAG_FACTOR`, and the fuselage carries `pod_factor`, sizing's `corner_drag_factor` of a flat
    pod: ParasiteDrag has no profile-drag multiplier, so both are applied here."""
    pd = "ParasiteDrag"
    vsp.SetAnalysisInputDefaults(pd)
    for key, value in (("GeomSet", OML_SET), ("RefFlag", vsp.COMPONENT_REF), ("LengthUnit", vsp.LEN_M),
                       ("VelocityUnit", vsp.V_UNIT_M_S), ("AltLengthUnit", vsp.LEN_M),
                       ("FreestreamPropChoice", vsp.ATMOS_TYPE_US_STANDARD_1976)):
        vsp.SetIntAnalysisInput(pd, key, [int(value)])
    vsp.SetDoubleAnalysisInput(pd, "Altitude", [cond.altitude_m])
    vsp.SetDoubleAnalysisInput(pd, "Vinf", [cond.vinf_ms])
    vsp.SetStringAnalysisInput(pd, "WingID", [model.wing])
    rid: str = vsp.ExecAnalysis(pd)
    if not rid:
        raise AeroAnalysisError("OpenVSP ParasiteDrag analysis failed to run")
    cd0: float = float(vsp.GetDoubleResults(rid, "Total_CD_Total")[0])
    if not 0.0 < cd0 < MAX_PLAUSIBLE_CD0:
        raise AeroAnalysisError(f"OpenVSP ParasiteDrag returned non-physical CD0 = {cd0:.4g}")
    factored: float = cd0
    for geoms, factor in (((model.wing, *model.tail_ids), surface_drag_factor(wing_material)),
                          ((model.fuselage,), pod_factor)):
        if factor != 1.0:
            factored = with_surface_drag_factor(factored, _component_cd0(rid, geoms, cd0), geoms, factor)
    return factored


def analyse_layout(layout: AircraftLayout, sizing: SizingOutput, cruise_altitude_m: float,
                   out_dir: Path, temperature_offset_c: float = 0.0,
                   camera_open_m2: float = 0.0) -> tuple[AeroStabilityOutput, Path, Path, str]:
    """Build the OML, export vsp3/STEP, run VSPAERO + ParasiteDrag and derive the stability set. The last
    item names the booms the CAD kernel fused on (`ensure_whole_oml`). Raises
    `packing_errors.OmlNotWatertightError` when the STEP does not hold the whole aircraft."""
    out_dir.mkdir(parents=True, exist_ok=True)
    logger.info("[Tool] openvsp_builder: wing station %.3f", layout.wing_station)
    model: VspModel = build_model(layout, out_dir, surface_laminar_fraction(sizing.launch_method))
    vsp3, step = export_oml(out_dir)
    cond: FlightCondition = flight_condition(layout, sizing, cruise_altitude_m, temperature_offset_c)
    cases, ref = run_vspaero(model, cond, out_dir / "vspaero")
    cd0: float = parasite_cd0(model, cond, sizing.wing_material, pod_factor=corner_drag_factor(layout.pod))
    clean: float = cd0  # ParasiteDrag knows neither a blunt nose nor a camera: both as sizing books them
    if layout.pod.has_blunt_nose:
        cd0 += MISC_DRAG_FACTOR * nose_drag_area_m2(layout.pod) / sizing.wing_area_m2
    if camera_open_m2 > 0.0:
        others_m2: float = clean * sizing.wing_area_m2 / MISC_DRAG_FACTOR
        cd0 += camera_drag_area_m2(camera_open_m2, others_m2) / sizing.wing_area_m2
    _, mu = air_properties(cruise_altitude_m, temperature_offset_c)  # the landing gear in the open, as sizing books it
    cd0 += layout_gear_drag_m2(layout, sizing, cond.vinf_ms, cond.rho, mu) / sizing.wing_area_m2
    fused: str = ensure_whole_oml(model, layout, step)
    if sizing.cl_cruise is None:
        raise AeroAnalysisError("the sizing record predates the same-CL L/D check; re-run the sizing")
    return derive_stability(cases, ref, layout, cd0, sizing.cl_cruise), vsp3, step, fused  # L/D at the sizing CL
