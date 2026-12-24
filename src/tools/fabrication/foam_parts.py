"""EPP foam parts of the kit (spec 6.5; frame and `FoamPart`: see `kit.py`).

Panels: one foam core per wing half and per tail panel, from its root station to the tip, split into equal segments
no longer than `epp_max_panel_length_m` (`panel_spans`), slid on the continuous spar and glued. A wing core starts at
the plywood root rib's outboard face (the rib stays at the fuselage joint, bonded to the foam root face); a tail core
at its panel's root station (`tail_parts.panel_start_m`: the tail root, the fin start or the V-tail root block's
face). Each segment is its airfoil lofted (ruled) between its end sections, each section placed as a rib at that
station would be, then relieved for every kit tube that runs through it (spar members, tail spars, the R31 pin), each
channel the tube's OD plus the fit clearance (the clearance `tubes.foam_channel_depth_m` reserves; channels follow
the actual, stepped tubes and run out through the root face), and for the root rib's nut plate and pin boss.
Control surfaces (ailerons over AILERON_ETA; elevator, rudder or ruddervators over TAIL_CONTROL_ETA) are cut from the
same core at the hinge line and bevelled underneath by HINGE_BEVEL_DEG, for a tape hinge on top; each segment's piece
is its own part. Each wing half has a servo pocket through the panel at the middle of the aileron span, the built-up
kit's servo cut-out (a 9 g servo is about as tall as the foam is thick; control hardware sizing is a later feature).
Left panels are exact y-mirrors of the right ones.

Blocks (block density), from the nose bay (`nose_bay_m`: an external payload's chin gimbal bay, its x range; with
the payload inside the pod, the point NOSE_BAY_START_FRACTION of the length aft of the nose where that bay would
start), sized by the impact rules (`structures.foam_impact`; the settings' sizes are minimums):
- Belly pad, `pad_thickness_m` thick (`foam_checks.pad_thickness_m` steps it up from `epp_belly_pad_thickness_m`)
  and conformal to the pod skin, half the pod wide (`foam_impact.pad_width_m`; under a flat belly a slab, never wider
  than the flat between the corners), from the bay's aft end to the wing root's trailing
  edge (`belly_pad_span_m`). A belly window's view column (`belly_window`) is cut through it: a window narrower than
  the pad leaves one pad round the hole; one as wide splits it into pieces fore and aft of the window, still the one
  part FB-BELLY (its crush check counts only the foam left, `foam_checks.pad_result`); and a full-width window over
  an end of the span stops the pad short of the window (the span ends there, so the checks read the pad as built).
  One over the pad's front end, at the nose bay, so leaves a gap the window's length between FB-NOSE and FB-BELLY.
- Nose block, ahead of the bay (a belly window reaching into it is a readable no-kit naming the window: the crash
  block is not cut open) (at least to the pod's nose tip) and reaching down to the belly pad's line, relieved
  for the pod: a pusher's is a cap over the pod nose, a disc or a flat-sided pod's own section grown by the
  pad's thickness; a tractor's a chin bumper under the motor mount, as wide as the pad, from the axis down. Its length
  steps up from `epp_nose_block_length_m` by NOSE_LENGTH_STEP_M, the block rebuilt at each step, until the nose-in
  check the caller passes holds; the cap is NOSE_MAX_LENGTH_M, and
  for a tractor also the room under the motor mount (its front no farther forward than the cruise motor's front
  face: the propeller is ahead of it). None passing is a readable no-kit naming the block and the cap.
Both blocks are cut clear of the placed components (bar an external gimbal, which they are fitted to; an internal
payload and its view column are cut round) and of every kit part and tube they reach.

Labels: panels `FP-<panel><k>` (`FP-WR1`, `FP-WL2`, `FP-HR1`, `FP-V1`, `FP-VR1`), the control surface cut from that
segment `FC-<panel><k>`, blocks `FB-NOSE` and `FB-BELLY`.
"""

import math
from dataclasses import dataclass, replace
from typing import Callable, Final, Mapping, Optional, Sequence

import build123d as bd
import numpy as np

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.airfoil_geometry import AirfoilShape
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import (
    AILERON_ETA,
    NOSE_BAY_START_FRACTION,
    TAIL_CONTROL_ETA,
    AircraftLayout,
    PlacedTailSurface,
    SurfacePlanform,
)
from src.tools.aero_cad.root_blend import ROOT_FADE_END_ETA, ROOT_HOLD_ETA
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.aero_cad.placed import PAYLOAD_NAME
from src.tools.fabrication.belly_window import VIEW_COLUMN_SUFFIX, BellyWindow, belly_windows
from src.tools.fabrication.fittings import CRUISE_MOTOR_NAME
from src.tools.fabrication.kit import FoamKind, FoamPart, KitPart, KitUnavailable, TubePart, part_solid, tube_solid
from src.tools.fabrication.rib_outline import airfoil_face
from src.tools.fabrication.skin import pod_solid, revolved, ruled_loft, section_bar
from src.tools.fabrication.tubes import FIT_EPS_M, FOAM_CHANNEL_WALL_M, SparPlan, SparSegment, spar_member_at
from src.tools.fabrication.tail_parts import (TAIL_HINGE_FRACTION, has_root_block, panel_planform, panel_point,
                                              panel_start_m, tail_panels)
from src.tools.fabrication.wing_parts import (AILERON_HINGE_FRACTION, FLAT_ROTATION_DEG, RIB_ROTATION_DEG,
                                              ROOT_PIN_BOSS_LABEL, SERVO_CHORD_FRACTION, SERVO_CUTOUT_CHORD_M,
                                              SERVO_CUTOUT_SPAN_M)
from src.tools.fabrication.wing_retention import NUT_PLATE_LABELS
from src.tools.sizing.pod_shape import PodShape
from src.tools.structures.flat_landing import RUNNER_WIDTH_M, STRIP_THICKNESS_M
from src.tools.structures.foam_impact import (NOSE_LENGTH_STEP_M, NOSE_MAX_LENGTH_M, nose_reach_m, pad_width_m,
                                              stepped_size)
from src.units import MM_PER_M

__all__ = ["FoamPart", "channel_diameter_m", "check_servo_pocket", "foam_blocks", "foam_panels", "member_od_along",
           "panel_spans", "servo_pocket_web_m", "wing_panel_start_m", "belly_pad_span_m",
           "front_slice_volume_m3", "external_payload_of", "nose_bay_m", "nose_length_cap_m"]

HINGE_BEVEL_DEG: Final[float] = 45.0  # control-surface underside bevel from the hinge line (deflection room)
CUT_MARGIN_M: Final[float] = 0.010  # cutting solids reach this far past the faces they must cut through
SPLIT_EPS: Final[float] = 1e-9  # a half exactly n x the panel limit splits into n segments, not n + 1
PIECE_EPS_M3: Final[float] = 1e-9  # a boolean sliver below this volume is not a second piece of foam
PLANE_TOL_M: Final[float] = 1e-7  # an end face lies on its section plane to this tolerance
# Tubes that run through the foam: an EPP root sleeve is the widest tube there (its inserts sit inside a host).
CHANNEL_ROLES: Final[frozenset[str]] = frozenset({"spar", "spar_sleeve", "pin", "tail_spar"})
ROOT_FITTING_LABELS: Final[frozenset[str]] = frozenset({ROOT_PIN_BOSS_LABEL, "WL-PD", *NUT_PLATE_LABELS.values()})
NOSE_LABEL: Final[str] = "FB-NOSE"
WING_PANEL_NAME: Final[str] = "WR"  # the right wing panel (its mirror is "WL")
WING_MIRROR_NAME: Final[str] = "WL"
BELLY_LABEL: Final[str] = "FB-BELLY"

SectionAt = Callable[[float], bd.Location]  # section plane at a panel station: local x aft, local y thickness
Outline = Callable[[float], Sequence[tuple[float, float]]]  # a closed polygon in a section's local XY


def panel_spans(start_m: float, end_m: float, max_length_m: float) -> tuple[tuple[float, float], ...]:
    """Equal segments from `start_m` to `end_m`, as few as keep each no longer than `max_length_m`."""
    if end_m <= start_m + FIT_EPS_M:
        raise KitUnavailable(f"EPP foam: no panel left between stations {start_m:.3f} and {end_m:.3f} m")
    count = max(1, math.ceil((end_m - start_m) / max_length_m - SPLIT_EPS))
    step = (end_m - start_m) / count
    return tuple((start_m + k * step, start_m + (k + 1) * step) for k in range(count))


def channel_diameter_m(od_m: float, settings: FabricationSettings) -> float:
    """Spar channel cut in the foam: the tube OD plus the glue (fit) clearance the foam depth rule reserves."""
    return od_m + settings.fit_clearance_m


# ------------------------------------------------------------------------------------------ panels ---
@dataclass(frozen=True)
class _Panel:
    """One right (or single) foam panel: its planform in its own frame, where its sections lie, and its control
    surface. `mirror_name` names the left panel built as its y-mirror (None for a fin)."""

    name: str
    mirror_name: Optional[str]
    plan: SurfacePlanform
    airfoil: AirfoilShape
    start_m: float
    section: SectionAt
    member_od_at: Callable[[float], float]
    hinge_fraction: float
    control_eta: tuple[float, float]
    has_servo: bool = False
    # The section at a panel station (the wing's blended root, `AircraftLayout.wing_section_at`; None: `airfoil`
    # everywhere) and the stations where the blend law kinks, at which the core is lofted through an extra section.
    section_of: Optional[Callable[[float], AirfoilShape]] = None
    section_breaks: tuple[float, ...] = ()

    def section_at(self, s_m: float) -> AirfoilShape:
        return self.airfoil if self.section_of is None else self.section_of(s_m)


@dataclass(frozen=True)
class _Relief:
    """Kit parts the foam is cut around: the tubes running through it and the root rib's fittings."""

    tubes: tuple[TubePart, ...]
    fittings: tuple[bd.Solid, ...]


def _flat_section(plan: SurfacePlanform) -> SectionAt:
    """Wing and flat horizontal tail: sections at y = s, thickness up (as their ribs)."""
    def at(s_m: float) -> bd.Location:
        return bd.Location((plan.x_le_at(s_m), s_m, plan.z_at(s_m)), RIB_ROTATION_DEG)
    return at


def _tail_section(surface: PlacedTailSurface) -> SectionAt:
    """A fin's sections stand at height s (thickness along y); a V-tail panel's square to its span (as its ribs)."""
    plan = panel_planform(surface)
    if not plan.is_symmetric:
        def fin(s_m: float) -> bd.Location:
            return bd.Location((plan.x_le_at(s_m), 0.0, plan.z_root_m + s_m), FLAT_ROTATION_DEG)
        return fin
    if not has_root_block(surface):
        return _flat_section(plan)
    tilt = (RIB_ROTATION_DEG[0] + surface.planform.dihedral_deg, RIB_ROTATION_DEG[1], RIB_ROTATION_DEG[2])

    def vee(s_m: float) -> bd.Location:
        return bd.Location(panel_point(surface, 1.0, s_m, plan.x_le_at(s_m), 0.0), tilt)
    return vee


def _polygon(points: Sequence[tuple[float, float]]) -> bd.Wire:
    return bd.Wire.make_polygon([(x, y, 0.0) for x, y in points], close=True)


def _prism(panel: _Panel, span: tuple[float, float], outline: Outline) -> bd.Solid:
    """Ruled solid between the outline's polygons on the sections at the span's two stations."""
    return ruled_loft([_polygon(outline(s)).moved(panel.section(s)) for s in span])


def _core(panel: _Panel, s0: float, s1: float) -> bd.Solid:
    """The segment's foam core: its sections ruled from `s0` to `s1`, through the blend law's kinks between them.

    Across the fade (eta 0.10 to 0.40) the local thickness is chord x scale, both linear in span, so quadratic; the
    ruled loft is linear between the fade's end sections, which overstates it by about dc x ds / 4 at mid-fade (dc,
    ds: the relative chord and scale changes across the fade): about 0.25 % at x1.06 and 0.6 % at the x1.15 cap on a
    taper-0.5 wing. The foam is thicker than the law there, so the channel keeps at least its wall (conservative)."""
    inside = tuple(b for b in panel.section_breaks if s0 + FIT_EPS_M < b < s1 - FIT_EPS_M)
    wires = [airfoil_face(panel.section_at(s), panel.plan.chord_at(s)).outer_wire().moved(panel.section(s))
             for s in (s0, *inside, s1)]
    return ruled_loft(wires)


def _reach(ends: tuple[float, float], lo: float, hi: float) -> tuple[float, float]:
    """Cutter span for [lo, hi] inside the segment `ends`: where it reaches a segment end it runs CUT_MARGIN_M past
    it, so no cutter face coincides with the segment's own end faces."""
    s0, s1 = ends
    return (lo if lo > s0 + FIT_EPS_M else s0 - CUT_MARGIN_M), (hi if hi < s1 - FIT_EPS_M else s1 + CUT_MARGIN_M)


def _control_range(panel: _Panel, ends: tuple[float, float]) -> Optional[tuple[float, float]]:
    """The control surface's span inside the segment, or None."""
    lo, hi = (eta * panel.plan.semi_span_m for eta in panel.control_eta)
    s0, s1 = ends
    if hi <= s0 + FIT_EPS_M or lo >= s1 - FIT_EPS_M:
        return None
    return max(lo, s0), min(hi, s1)


def _upper_surface(airfoil: AirfoilShape, x_over_c: float) -> float:
    """Upper-surface height z/c at chord fraction x/c (Selig order: trailing edge over the top to the nose)."""
    nose = min(range(len(airfoil.coordinates)), key=lambda i: airfoil.coordinates[i][0])
    xs, zs = zip(*sorted(airfoil.coordinates[: nose + 1]))
    return float(np.interp(x_over_c, xs, zs))


def _control_region(panel: _Panel) -> Outline:
    """Everything aft of the hinge line (a straight line: the chord is linear in span)."""
    reach = panel.plan.root_chord_m

    def outline(s: float) -> Sequence[tuple[float, float]]:
        chord = panel.plan.chord_at(s)
        hinge = panel.hinge_fraction * chord
        return ((hinge, -reach), (chord + CUT_MARGIN_M, -reach), (chord + CUT_MARGIN_M, reach), (hinge, reach))
    return outline


def _bevel(panel: _Panel) -> Outline:
    """The underside bevel: a wedge from the hinge line's top-surface point, HINGE_BEVEL_DEG aft of vertical."""
    reach, slope = panel.plan.root_chord_m, math.tan(math.radians(HINGE_BEVEL_DEG))
    top = _upper_surface(panel.airfoil, panel.hinge_fraction)

    def outline(s: float) -> Sequence[tuple[float, float]]:
        chord = panel.plan.chord_at(s)
        hinge, apex = panel.hinge_fraction * chord, top * chord
        return ((hinge, apex), (hinge, apex - reach), (hinge + reach * slope, apex - reach))
    return outline


def servo_pocket_web_m(chord_m: float, channel_diameter: float) -> float:
    """Foam left between the spar channel (on the SPAR_CHORD_STATION line) and the servo pocket's fore edge."""
    pocket_fore = SERVO_CHORD_FRACTION * chord_m - SERVO_CUTOUT_CHORD_M / 2.0
    return pocket_fore - (SPAR_CHORD_STATION * chord_m + channel_diameter / 2.0)


def check_servo_pocket(label: str, chord_m: float, channel_diameter: float) -> None:
    """Refuse (readably) a servo pocket that would leave less than a FOAM_CHANNEL_WALL_M web to the spar channel."""
    web = servo_pocket_web_m(chord_m, channel_diameter)
    if web < FOAM_CHANNEL_WALL_M - FIT_EPS_M:
        raise KitUnavailable(f"EPP foam part {label}: the aileron servo pocket would break into the spar channel "
                             f"({web * MM_PER_M:.1f} mm of foam between them, {FOAM_CHANNEL_WALL_M * MM_PER_M:.0f} mm "
                             f"needed)")


def _servo_pocket(panel: _Panel, ends: tuple[float, float], label: str,
                  settings: FabricationSettings) -> Optional[bd.Solid]:
    """Through-pocket for the aileron servo at the middle of the aileron span, in the segment that holds it, clear
    of the spar channel (`check_servo_pocket` at both pocket ends; the chord, so the room, shrinks outboard)."""
    centre = 0.5 * sum(panel.control_eta) * panel.plan.semi_span_m
    if not panel.has_servo or not ends[0] <= centre <= ends[1]:
        return None
    for s in (centre - SERVO_CUTOUT_SPAN_M / 2.0, centre + SERVO_CUTOUT_SPAN_M / 2.0):
        check_servo_pocket(label, panel.plan.chord_at(s), channel_diameter_m(panel.member_od_at(s), settings))
    reach, half = panel.plan.root_chord_m, SERVO_CUTOUT_CHORD_M / 2.0

    def outline(s: float) -> Sequence[tuple[float, float]]:
        x = SERVO_CHORD_FRACTION * panel.plan.chord_at(s)
        return ((x - half, -reach), (x + half, -reach), (x + half, reach), (x - half, reach))
    span = _reach(ends, centre - SERVO_CUTOUT_SPAN_M / 2.0, centre + SERVO_CUTOUT_SPAN_M / 2.0)
    return _prism(panel, span, outline)


def _boxes_overlap(a: bd.Shape, b: bd.Shape) -> bool:
    ba, bb = a.bounding_box(), b.bounding_box()
    return all(lo_a < hi_b and lo_b < hi_a for lo_a, hi_a, lo_b, hi_b in zip(ba.min, ba.max, bb.min, bb.max))


def _channel(tube: TubePart, settings: FabricationSettings) -> bd.Solid:
    """The tube's channel (OD + clearance), reaching CUT_MARGIN_M back past its start so it opens the root face."""
    start = tuple(p - CUT_MARGIN_M * a for p, a in zip(tube.start_m, tube.axis))
    radius = channel_diameter_m(tube.tube.od_m, settings) / 2.0
    return bd.Solid.make_cylinder(radius, tube.length_m + CUT_MARGIN_M, bd.Plane(origin=start, z_dir=tube.axis))


def _reliefs(core: bd.Solid, relief: _Relief, settings: FabricationSettings) -> list[bd.Solid]:
    """Channels for the tubes and the root fittings that reach into this core."""
    channels = [_channel(t, settings) for t in relief.tubes]
    return [s for s in (*channels, *relief.fittings) if _boxes_overlap(core, s)]


def _solids(shape: Optional[bd.Shape | list]) -> list[bd.Solid]:
    if shape is None:
        return []
    return list(bd.Compound(shape).solids() if isinstance(shape, list) else shape.solids())


def _one_solid(shape: Optional[bd.Shape | list], label: str) -> bd.Solid:
    """The single solid a boolean left (slivers below PIECE_EPS_M3 dropped); refused when none or several."""
    pieces = sorted(_solids(shape), key=lambda s: s.volume, reverse=True)
    if not pieces:
        raise KitUnavailable(f"EPP foam part {label}: nothing left after its cuts")
    if sum(p.volume for p in pieces[1:]) > PIECE_EPS_M3:
        raise KitUnavailable(f"EPP foam part {label}: the cuts split it into {len(pieces)} pieces")
    return pieces[0]


def _end_profile(solid: bd.Solid, at: bd.Location, label: str) -> bd.Face:
    """The part's end face on the section plane `at`, in that section's local XY."""
    local = solid.moved(at.inverse())
    faces = [f for f in local.faces() if f.geom_type == bd.GeomType.PLANE and abs(f.center().Z) < PLANE_TOL_M
             and abs(abs(f.normal_at().Z) - 1.0) < PLANE_TOL_M]
    if not faces:
        raise KitUnavailable(f"EPP foam part {label}: no end face at its section")
    return max(faces, key=lambda f: f.area)


@dataclass(frozen=True)
class _Cut:
    """A piece cut from a segment: what it is, its solid, where it ends and its channel and hinge."""

    label: str
    kind: FoamKind
    solid: bd.Solid
    ends: tuple[float, float]
    channel_od_m: float
    hinge: Optional[float]


def _foam_part(panel: _Panel, cut: _Cut, density_kg_m3: float) -> FoamPart:
    s0, s1 = cut.ends
    return FoamPart(label=cut.label, kind=cut.kind, solid=cut.solid, density_kg_m3=density_kg_m3,
                    root_profile=_end_profile(cut.solid, panel.section(s0), cut.label),
                    tip_profile=_end_profile(cut.solid, panel.section(s1), cut.label), span_m=s1 - s0,
                    root_chord_m=panel.plan.chord_at(s0), tip_chord_m=panel.plan.chord_at(s1),
                    channel_od_m=cut.channel_od_m, hinge_fraction=cut.hinge)


def _segment_cuts(panel: _Panel, k: int, ends: tuple[float, float], relief: _Relief,
                  settings: FabricationSettings) -> list[_Cut]:
    """Segment k's core (relieved and pocketed) and the control surface cut from it at the hinge, bevelled."""
    base = _core(panel, *ends)
    control = _control_range(panel, ends)
    region = None if control is None else _prism(panel, _reach(ends, *control), _control_region(panel))
    label, hinge = f"FP-{panel.name}{k + 1}", None if control is None else panel.hinge_fraction
    pocket = _servo_pocket(panel, ends, label, settings)
    cutters = [c for c in (region, pocket) if c is not None] + _reliefs(base, relief, settings)
    channel = channel_diameter_m(panel.member_od_at(ends[0] + FIT_EPS_M), settings)
    cuts = [_Cut(label, "panel", _one_solid(base.cut(*cutters), label), ends, channel, hinge)]
    if region is not None and control is not None:
        surface = f"FC-{panel.name}{k + 1}"
        bevel = _prism(panel, _reach(ends, *control), _bevel(panel))
        piece = _one_solid(_one_solid(base.intersect(region), surface).cut(bevel), surface)
        cuts.append(_Cut(surface, "control_surface", piece, control, 0.0, hinge))
    return cuts


def _mirrored(part: FoamPart, name: str, mirror_name: str) -> FoamPart:
    """The left panel's part: the y-mirror of the right one (the same end profiles, read from its own side)."""
    return replace(part, label=part.label.replace(name, mirror_name, 1), solid=part.solid.mirror(bd.Plane.XZ))


def _panel_parts(panel: _Panel, relief: _Relief, density_kg_m3: float,
                 settings: FabricationSettings) -> list[FoamPart]:
    spans = panel_spans(panel.start_m, panel.plan.semi_span_m, settings.epp_max_panel_length_m)
    right = [_foam_part(panel, cut, density_kg_m3)
             for k, ends in enumerate(spans) for cut in _segment_cuts(panel, k, ends, relief, settings)]
    if panel.mirror_name is None:
        return right
    return right + [_mirrored(p, panel.name, panel.mirror_name) for p in right]


def _wing_panel(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan,
                settings: FabricationSettings) -> _Panel:
    root_face = wing_panel_start_m(spar, settings)

    def member_od(y_m: float) -> float:
        return spar_member_at(spar, y_m).od_m

    def section_of(y_m: float) -> AirfoilShape:
        return layout.wing_section_at(airfoil, y_m)
    blended = layout.root_thickness_scale != 1.0
    breaks = tuple(eta * layout.wing.semi_span_m for eta in (ROOT_HOLD_ETA, ROOT_FADE_END_ETA)) if blended else ()
    return _Panel(WING_PANEL_NAME, WING_MIRROR_NAME, layout.wing, airfoil, root_face, _flat_section(layout.wing),
                  member_od, AILERON_HINGE_FRACTION, AILERON_ETA, has_servo=True,
                  section_of=section_of if blended else None, section_breaks=breaks)


def wing_panel_start_m(spar: SparPlan, settings: FabricationSettings) -> float:
    """Where a wing foam core starts: the plywood root rib's outboard face."""
    return spar.joint_y_m + settings.sheet_for("doubler").thickness_m


def member_od_along(segments: Sequence[SparSegment]) -> Callable[[float], float]:
    """The OD of the spar member at a panel station (stations as the segments')."""
    def member_od(s_m: float) -> float:
        return next((seg.tube.od_m for seg in segments if seg.y_end_m > s_m), segments[-1].tube.od_m)
    return member_od


def _tail_panel(layout: AircraftLayout, surface: PlacedTailSurface, airfoil: AirfoilShape,
                segments: Sequence[SparSegment], settings: FabricationSettings) -> _Panel:
    names = [name for _, name in tail_panels(surface)]
    mirror = names[1] if len(names) > 1 else None
    return _Panel(names[0], mirror, panel_planform(surface), airfoil, panel_start_m(layout, surface, settings),
                  _tail_section(surface), member_od_along(segments), TAIL_HINGE_FRACTION, TAIL_CONTROL_ETA)


def _relief(parts: Sequence[KitPart], tubes: Sequence[TubePart], settings: FabricationSettings) -> _Relief:
    fittings = tuple(part_solid(p, settings) for p in parts if p.label in ROOT_FITTING_LABELS)
    return _Relief(tuple(t for t in tubes if t.role in CHANNEL_ROLES), fittings)


def foam_panels(layout: AircraftLayout, wing_airfoil: AirfoilShape, tail_airfoil: AirfoilShape, spar: SparPlan,
                tail_spars: Mapping[str, Sequence[SparSegment]], parts: Sequence[KitPart],
                tubes: Sequence[TubePart], density_kg_m3: float, settings: FabricationSettings) -> tuple[FoamPart, ...]:
    """Wing panels (right then left), then each tail surface's panels, each with its control surfaces (module
    docstring). `tail_spars` are each tail surface's spar members (by surface name, stations from its root line);
    `parts` and `tubes` are the kit's, which the foam is relieved for."""
    relief = _relief(parts, tubes, settings)
    panels = [_wing_panel(layout, wing_airfoil, spar, settings),
              *(_tail_panel(layout, t, tail_airfoil, tail_spars[t.name], settings) for t in layout.tail_surfaces)]
    return tuple(p for panel in panels for p in _panel_parts(panel, relief, density_kg_m3, settings))


# ------------------------------------------------------------------------------------------ blocks ---
def _box(lo: tuple[float, float, float], hi: tuple[float, float, float]) -> bd.Solid:
    return bd.Solid.make_box(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2], bd.Plane(origin=lo))


def _payload_of(components: Sequence[PlacedComponent]) -> PlacedComponent:
    payload = next((c for c in components if c.name == PAYLOAD_NAME), None)
    if payload is None:
        raise KitUnavailable("EPP foam blocks: no gimbal payload placed to fit the nose block and belly pad to")
    return payload


def external_payload_of(components: Sequence[PlacedComponent]) -> Optional[PlacedComponent]:
    """The placed payload when it rides outside the pod (the chin gimbal the blocks are fitted to), else None."""
    payload = next((c for c in components if c.name == PAYLOAD_NAME), None)
    return payload if payload is not None and not payload.is_internal else None


def nose_bay_m(components: Sequence[PlacedComponent], layout: AircraftLayout) -> tuple[float, float]:
    """The x range the blocks are anchored on (module docstring): an external payload's (its chin gimbal bay), or,
    with the payload inside the pod, the point NOSE_BAY_START_FRACTION of the length aft of the nose, twice."""
    payload = _payload_of(components)
    if not payload.is_internal:
        return payload.x_min, payload.x_max
    start = NOSE_BAY_START_FRACTION * layout.fuselage_length_m
    return start, start


def _block(label: str, kind: FoamKind, solid: bd.Solid, density_kg_m3: float) -> FoamPart:
    box = solid.bounding_box()
    return FoamPart(label=label, kind=kind, solid=solid, density_kg_m3=density_kg_m3, root_profile=None,
                    tip_profile=None, span_m=box.size.X, root_chord_m=box.size.Y, tip_chord_m=box.size.Y,
                    channel_od_m=0.0)


NoseFailure = Callable[[FoamPart], Optional[str]]  # a built nose block's check: the failure message, None if it holds


def _nose_envelope(layout: AircraftLayout, x0: float, x1: float, pad_thickness_m: float) -> bd.Solid:
    """A pusher's cap over the pod nose (a disc, or a flat-sided pod's own section grown by the pad's thickness), a
    tractor's chin bumper under the motor mount (module docstring), both reaching down to the belly pad's line."""
    pod = layout.pod
    low = pod.height_m / 2.0 + pad_thickness_m
    if layout.propeller.is_pusher:
        if not pod.is_round:
            return section_bar(pod.full_section.inset(-pad_thickness_m), x0, x1)
        return bd.Solid.make_cylinder(low, x1 - x0, bd.Plane(origin=(x0, 0.0, 0.0), z_dir=(1.0, 0.0, 0.0)))
    half = pad_width_m(pod) / 2.0
    return _box((x0, -half, -low), (x1, half, 0.0))


@dataclass(frozen=True)
class _BlockSite:
    """What the blocks are fitted to (the nose bay's x range, the belly windows) and cut clear of: `obstacles` keep
    each block one piece, the belly windows' `views` (each window with its view column's solid) may split the pad and
    must not reach the nose block (module docstring)."""

    bay_m: tuple[float, float]
    windows: tuple[BellyWindow, ...]
    obstacles: tuple[bd.Solid, ...]
    views: tuple[tuple[BellyWindow, bd.Solid], ...]
    pod: bd.Solid


def _nose_block(layout: AircraftLayout, site: _BlockSite, length_m: float, pad_thickness_m: float,
                density_kg_m3: float) -> FoamPart:
    """From `length_m` ahead of the nose bay (or the pod's nose tip, x = 0, when that is farther forward: a long
    pod's bay starts well aft of the tip, which the block must still cover) to the bay."""
    x1 = site.bay_m[0]
    envelope = _nose_envelope(layout, min(x1 - length_m, 0.0), x1, pad_thickness_m)
    _require_clear_of_views(envelope, site.views)
    cutters = [site.pod, *(s for s in site.obstacles if _boxes_overlap(envelope, s))]
    return _block(NOSE_LABEL, "nose_block", _one_solid(envelope.cut(*cutters), NOSE_LABEL), density_kg_m3)


def _require_clear_of_views(envelope: bd.Solid, views: Sequence[tuple[BellyWindow, bd.Solid]]) -> None:
    """A readable no-kit when a belly window's view column reaches into the nose block (module docstring)."""
    for window, view in views:
        if _boxes_overlap(envelope, view) and sum(s.volume for s in _solids(envelope.intersect(view))) > PIECE_EPS_M3:
            x0, x1 = window.x0_m * MM_PER_M, window.x1_m * MM_PER_M
            raise KitUnavailable(f"EPP foam part {NOSE_LABEL}: the belly window {window.label} under the "
                                 f"{window.component} (x = {x0:.0f}-{x1:.0f} mm) reaches into the nose block, which "
                                 f"ends at x = "
                                 f"{envelope.bounding_box().max.X * MM_PER_M:.0f} mm; the payload must sit aft of it")


def nose_length_cap_m(layout: AircraftLayout, bay_m: tuple[float, float],
                      components: Sequence[PlacedComponent]) -> float:
    """The longest nose block: NOSE_MAX_LENGTH_M, and for a tractor no farther forward than the cruise motor's front
    face (the chin bumper sits under the motor mount; the propeller is ahead of the motor)."""
    motor = next((c for c in components if c.name == CRUISE_MOTOR_NAME), None)
    if layout.propeller.is_pusher or motor is None:
        return NOSE_MAX_LENGTH_M
    # If this cap is ever relaxed past the motor's front face, the folded propeller blades' envelope (they lie back
    # along the pod from the hub) must be added to the obstacles the chin bumper is cut clear of.
    return min(NOSE_MAX_LENGTH_M, bay_m[0] - motor.x_min)


def _sized_nose_block(layout: AircraftLayout, components: Sequence[PlacedComponent], site: _BlockSite,
                      pad_thickness_m: float, density_kg_m3: float, nose_failure: NoseFailure,
                      settings: FabricationSettings) -> FoamPart:
    """The shortest nose block (stepped from the settings' minimum to the cap) whose nose-in check holds."""
    cap = nose_length_cap_m(layout, site.bay_m, components)
    built: dict[float, FoamPart] = {}

    def holds(length_m: float) -> bool:
        built[length_m] = _nose_block(layout, site, length_m, pad_thickness_m, density_kg_m3)
        return nose_failure(built[length_m]) is None
    length = stepped_size(settings.epp_nose_block_length_m, NOSE_LENGTH_STEP_M, cap, holds)
    if length is not None:
        return built[length]
    longest = built[max(built)]
    raise KitUnavailable(f"{nose_failure(longest)}; no nose block up to the {cap * MM_PER_M:.0f} mm cap holds "
                         f"(built {longest.span_m * MM_PER_M:.0f} mm long)")


def front_slice_volume_m3(block: FoamPart, depth_m: float) -> float:
    """Foam in the block's first `depth_m` from its front face (what a nose-in crush of that depth crushes)."""
    box = block.solid.bounding_box()
    slab = _box((box.min.X, box.min.Y - CUT_MARGIN_M, box.min.Z - CUT_MARGIN_M),
                (box.min.X + depth_m, box.max.Y + CUT_MARGIN_M, box.max.Z + CUT_MARGIN_M))
    return sum(s.volume for s in _solids(block.solid.intersect(slab)))


def _spans_pad(window: BellyWindow, half_width_m: float) -> bool:
    """The window is at least as wide as the pad (no foam left beside it)."""
    return window.y_m - window.half_width_m <= -half_width_m and window.y_m + window.half_width_m >= half_width_m


def _trimmed_span(x0: float, x1: float, windows: Sequence[BellyWindow], half_width_m: float) -> tuple[float, float]:
    """(x0, x1) stopped short of each full-width window over either end (the foam there is all cut away); windows
    in order along x, so a run of them over one end is stepped past in turn."""
    full = sorted((w for w in windows if _spans_pad(w, half_width_m)), key=lambda w: w.x0_m)
    start = x0
    for w in full:
        start = w.x1_m if w.x0_m <= start < w.x1_m else start
    end = x1
    for w in reversed(full):
        end = w.x0_m if w.x0_m < end <= w.x1_m else end
    return start, end


def belly_pad_span_m(layout: AircraftLayout, bay_m: tuple[float, float],
                     windows: Sequence[BellyWindow] = ()) -> tuple[float, float]:
    """The pad's x range: the nose bay's aft end to the wing root's trailing edge, stopped short of a full-width
    belly window over either end (module docstring)."""
    x0, x1 = bay_m[1], layout.wing.x_le_root_m + layout.wing.root_chord_m
    if x1 <= x0 + FIT_EPS_M:
        raise KitUnavailable(f"EPP belly pad: the nose bay (to x = {x0:.3f} m) reaches past the wing root's "
                             f"trailing edge (x = {x1:.3f} m)")
    x0, x1 = _trimmed_span(x0, x1, windows, pad_width_m(layout.pod) / 2.0)
    if x1 <= x0 + FIT_EPS_M:
        raise KitUnavailable(f"EPP belly pad: the belly windows leave no pad between the nose bay and the wing root's "
                             f"trailing edge (x = {layout.wing.x_le_root_m + layout.wing.root_chord_m:.3f} m)")
    return x0, x1


def _pad_pieces(pad: bd.Solid, views: Sequence[bd.Solid]) -> bd.Solid | bd.Compound:
    """The pad less the views cut through it: one solid, or a compound of the pieces a full-width window leaves fore
    and aft of it (slivers below PIECE_EPS_M3 dropped)."""
    cutters = [v for v in views if _boxes_overlap(pad, v)]
    if not cutters:
        return pad
    pieces = [p for p in _solids(pad.cut(*cutters)) if p.volume > PIECE_EPS_M3]
    if not pieces:
        raise KitUnavailable(f"EPP foam part {BELLY_LABEL}: nothing left after its cuts")
    return pieces[0] if len(pieces) == 1 else bd.Compound(pieces)


def _flat_slab(pod: PodShape, x0: float, x1: float, thickness_m: float) -> bd.Solid:
    """The pad under a flat belly: equally thick along the belly's skin, `pad_width_m` wide, and no wider anywhere than
    the flat between the corners there (the pod's nose and tail are narrower)."""
    sections = [(x, pod.section_at(x)) for x in pod.stations(x0, x1)]
    half = pad_width_m(pod) / 2.0
    side = [*((x, 0.0, -s.half_height_m) for x, s in sections),
            *((x, 0.0, -s.half_height_m - thickness_m) for x, s in reversed(sections))]
    slab = bd.Solid.extrude(bd.Face(bd.Wire.make_polygon(side, close=True)).moved(bd.Location((0.0, -half, 0.0))),
                            bd.Vector(0.0, 2.0 * half, 0.0))
    flats = [(x, s.half_width_m - s.corner_radius_m) for x, s in sections]
    if all(flat >= half - FIT_EPS_M for _, flat in flats):
        return slab
    low = -(pod.height_m / 2.0 + thickness_m + CUT_MARGIN_M)
    plan = [*((x, y, low) for x, y in flats), *((x, -y, low) for x, y in reversed(flats))]
    belly = bd.Solid.extrude(bd.Face(bd.Wire.make_polygon(plan, close=True)), bd.Vector(0.0, 0.0, -low))
    return _one_solid(slab.intersect(belly), BELLY_LABEL)


def _round_slab(pod: PodShape, x0: float, x1: float, thickness_m: float) -> bd.Solid:
    """The pad under a round belly: the pod's skin thickened, cut to the pad's width."""
    skin = [(x, pod.section_at(x).half_height_m) for x in pod.stations(x0, x1)]
    ring = revolved([*skin, *((x, r + thickness_m) for x, r in reversed(skin))])
    half, low = pad_width_m(pod) / 2.0, pod.height_m / 2.0 + thickness_m
    keep = _box((x0 - CUT_MARGIN_M, -half, -low - CUT_MARGIN_M), (x1 + CUT_MARGIN_M, half, 0.0))
    return _one_solid(ring.intersect(keep), BELLY_LABEL)


RUNNER_LABELS: Final[dict[int, str]] = {1: "FB-RUN-R", -1: "FB-RUN-L"}


def runner_y_m(pod: PodShape) -> tuple[float, float]:
    """From where to where the right runner stands across the pod: on the outermost flat of the belly, clear of the
    battery and the avionics above it."""
    outer = pod.full_section.half_width_m - pod.corner_radius_m
    return outer - RUNNER_WIDTH_M, outer


def _flat_belly(layout: AircraftLayout, site: _BlockSite, pad_thickness_m: float, density_kg_m3: float,
                runners_x_m: tuple[float, float]) -> tuple[FoamPart, ...]:
    """A flat pod's foam: the thin strip `FB-BELLY` from the nose bay to the runners, and the two runners that take the
    landing. A camera's view goes through the strip. A runner is never cut: `belly_backing` looks at what is there."""
    pod, (x0, x1) = layout.pod, runners_x_m
    z1, (y0, y1) = -pod.height_m / 2.0, runner_y_m(pod)
    start, end = _trimmed_span(site.bay_m[1], x0, site.windows, pad_width_m(pod) / 2.0)
    strip = _pad_pieces(_flat_slab(pod, start, end, STRIP_THICKNESS_M), [view for _, view in site.views])
    runners = [_block(label, "belly_pad", _box((x0, min(side * y0, side * y1), z1 - pad_thickness_m),
                                               (x1, max(side * y0, side * y1), z1)), density_kg_m3)
               for side, label in RUNNER_LABELS.items()]
    return _block(BELLY_LABEL, "belly_pad", strip, density_kg_m3), *runners


def _belly_pad(layout: AircraftLayout, site: _BlockSite, pad_thickness_m: float, density_kg_m3: float) -> FoamPart:
    x0, x1 = belly_pad_span_m(layout, site.bay_m, site.windows)
    pad = _round_slab(layout.pod, x0, x1, pad_thickness_m)
    cutters = [s for s in site.obstacles if _boxes_overlap(pad, s)]
    pad = _one_solid(pad.cut(*cutters), BELLY_LABEL) if cutters else pad
    return _block(BELLY_LABEL, "belly_pad", _pad_pieces(pad, [view for _, view in site.views]), density_kg_m3)


def _is_view(c: PlacedComponent) -> bool:
    return c.name.endswith(VIEW_COLUMN_SUFFIX)


def _views(components: Sequence[PlacedComponent],
           windows: Sequence[BellyWindow]) -> tuple[tuple[BellyWindow, bd.Solid], ...]:
    """Each view column's solid with its window (matched by the windowed component's name)."""
    by_component = {f"{w.component}{VIEW_COLUMN_SUFFIX}": w for w in windows}
    return tuple((by_component[c.name], c.solid()) for c in components if _is_view(c))


def _obstacles(components: Sequence[PlacedComponent], parts: Sequence[KitPart], tubes: Sequence[TubePart],
               settings: FabricationSettings) -> tuple[bd.Solid, ...]:
    """Every solid a block must keep out of, whole: the placed components (bar an external gimbal, which the blocks
    are fitted to, and the belly windows' view columns, `_BlockSite.views`) and the kit's ply parts and tubes (a
    tractor's motor plate sits right above the chin bumper). An internal payload is one of them."""
    gimbal = external_payload_of(components)
    return (*(c.solid() for c in components if c is not gimbal and not _is_view(c)),
            *(part_solid(p, settings) for p in parts), *(tube_solid(t) for t in tubes))


def foam_blocks(layout: AircraftLayout, components: Sequence[PlacedComponent], parts: Sequence[KitPart],
                tubes: Sequence[TubePart], density_kg_m3: float, settings: FabricationSettings,
                pad_thickness_m: float, nose_failure: NoseFailure,
                runners_x_m: Optional[tuple[float, float]] = None) -> tuple[FoamPart, ...]:
    """The nose block and the belly pad (module docstring), fitted to the nose bay and cut clear of the components,
    the belly windows' view columns and the kit's parts and tubes: the pad at `pad_thickness_m`, the nose block the
    shortest whose `nose_failure` check holds. `runners_x_m`: where a flat pod's runners stand; None on a round pod."""
    windows = belly_windows(components)
    site = _BlockSite(nose_bay_m(components, layout), windows, _obstacles(components, parts, tubes, settings),
                      _views(components, windows), pod_solid(layout.pod))
    reach = nose_reach_m(layout.pod, pad_thickness_m, settings.epp_belly_pad_thickness_m)
    nose = _sized_nose_block(layout, components, site, reach, density_kg_m3, nose_failure, settings)
    if runners_x_m is None:
        return nose, _belly_pad(layout, site, pad_thickness_m, density_kg_m3)
    return nose, *_flat_belly(layout, site, pad_thickness_m, density_kg_m3, runners_x_m)
