"""The parts of the tail panels for the laser-cut kit (frame convention: see `kit.py`): each panel's own frame, where it
starts on the boom or the fuselage skin, its ribs and the fin's mount.

Each tail surface's ribs carry its own stock spar, strength-sized at the root for the R35 tail load
(`tail_spars.tail_spar_tubes`), wherever it fits the local depth. Tail ribs are placed in each panel's own frame
(`panel_planform`, `panel_point`): a V-tail panel runs from the boom axis along its dihedral, its ribs square to it.
"""

import dataclasses
import math
from typing import Callable, Final, Mapping, Optional

import build123d as bd

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.tools.aero_cad.airfoil_geometry import AirfoilShape
from src.tools.aero_cad.layout import (TAIL_CONTROL_CHORD_FRACTION, TAIL_CONTROL_ETA, AircraftLayout,
                                       PlacedTailSurface, SurfacePlanform)
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication.kit import KitPart, Vec3
from src.tools.fabrication.rib_outline import Hole, keeps_web, notched_profile, rect_face
from src.tools.fabrication.surface_holes import oblique_hole
from src.tools.fabrication.tubes import FIT_EPS_M, MIN_WEB_M, KitUnavailable, depth_limit_m, tail_boom_tube
from src.tools.fabrication.wing_parts import (FLAT_ROTATION_DEG, RIB_ROTATION_DEG, _in_span, _label, _mirrored,
                                              _rib_pieces, panel_rib_stations, spar_depth_at)

TAIL_HINGE_FRACTION: Final[float] = 1.0 - TAIL_CONTROL_CHORD_FRACTION
TAIL_MOUNT_LABEL: Final[str] = "TM-1"  # the fin mount on the boom (R20)
TAIL_MOUNT_MIN_WIDTH_M: Final[float] = 0.020
ANGLE_EPS_DEG: Final[float] = 1e-9  # a dihedral this close to 0 is a flat horizontal tail


def _over_root_chord(layout: AircraftLayout, surface: SurfacePlanform) -> float:
    """How far the pod's skin reaches from its axis along the panel, where that is most over the root chord: up for a
    fin, out for a flat tail, along its slope for a V-tail panel (past a flat pod's corner as if it were square)."""
    section = layout.pod.max_section(surface.x_le_root_m, surface.x_le_root_m + surface.root_chord_m)
    if not surface.is_symmetric:
        return section.half_height_m
    if section.is_round or not surface.dihedral_deg:
        return section.half_width_m
    slope = math.radians(abs(surface.dihedral_deg))
    return min(section.half_width_m / math.cos(slope), section.half_height_m / math.sin(slope))


def has_root_block(surface: PlacedTailSurface) -> bool:
    """A mirrored surface with dihedral (the V-tail) meets on the ply root block `VR-1` clamped on the boom; a flat
    horizontal tail and a fin start from the boom or the fuselage skin (R20)."""
    return surface.planform.is_symmetric and not math.isclose(surface.planform.dihedral_deg, 0.0, abs_tol=ANGLE_EPS_DEG)


def is_flat_pair(surface: PlacedTailSurface) -> bool:
    """A flat horizontal tail: two halves across the boom from each other, on one line (no root block); its root
    ribs carry the notch for the servo's lead (`tail_lead_notch`). One test for the joint, the measures and the
    sheet."""
    return surface.planform.is_symmetric and not has_root_block(surface)


def panel_planform(surface: PlacedTailSurface) -> SurfacePlanform:
    """The surface in its own panel frame, the parameter s running along the panel: a V-tail panel's dihedral is
    taken out (its frame turns with it); a horizontal tail and a fin are their own frames."""
    return dataclasses.replace(surface.planform, dihedral_deg=0.0) if has_root_block(surface) else surface.planform


def tail_panels(surface: PlacedTailSurface) -> tuple[tuple[float, str], ...]:
    """(side, name) of each panel: the fin `V`; a horizontal tail `HR`, `HL`; a V-tail `VR`, `VL` (rib prefixes
    `<name>-`, spars `TS-<name>`, edge strips `LE-<name>` / `TE-<name>`)."""
    if not surface.planform.is_symmetric:
        return ((1.0, "V"),)
    letter = "V" if has_root_block(surface) else "H"
    return ((1.0, f"{letter}R"), (-1.0, f"{letter}L"))


def panel_point(surface: PlacedTailSurface, side: float, s_m: float, x_m: float, w_m: float) -> Vec3:
    """Aircraft point at chordwise x, panel station s and thickness offset w (up from the chord plane) of one panel.
    A fin's s is its height; a horizontal tail's s is y (the planform's dihedral height, `z_at`); a V-tail panel
    runs from the boom axis along (0, side cos G, sin G), its thickness direction (0, -side sin G, cos G)."""
    plan = surface.planform
    if not plan.is_symmetric:
        return x_m, w_m, plan.z_root_m + s_m
    if not has_root_block(surface):
        return x_m, side * s_m, plan.z_at(s_m) + w_m
    g = math.radians(plan.dihedral_deg)
    return x_m, side * (s_m * math.cos(g) - w_m * math.sin(g)), plan.z_root_m + s_m * math.sin(g) + w_m * math.cos(g)


def root_block_face_m(layout: AircraftLayout, settings: FabricationSettings) -> float:
    """Distance from the boom axis to each face of the V-tail root block: the boom hole's radius plus a MIN_WEB_M
    web (the block rings the boom)."""
    boom = layout.tail_boom
    if boom is None:
        raise KitUnavailable("the V-tail root block needs a tail boom to clamp on")
    return (tail_boom_tube(boom, settings).od_m + settings.fit_clearance_m) / 2.0 + MIN_WEB_M


def _root_radius_m(layout: AircraftLayout, surface: SurfacePlanform) -> float:
    boom = layout.tail_boom.diameter_m / 2.0 if layout.tail_boom is not None else 0.0
    return max(boom, _over_root_chord(layout, surface))


def tail_root_radius_m(layout: AircraftLayout) -> float:
    """R20: the horizontal-tail root ribs start outside both the boom and the fuselage skin over the whole root
    chord (as the wing starts at the skin joint)."""
    return _root_radius_m(layout, layout.htail)


def _boom_top_m(layout: AircraftLayout) -> Optional[float]:
    boom = layout.tail_boom
    return None if boom is None else boom.z_m + boom.diameter_m / 2.0


def _fin_has_mount(layout: AircraftLayout, fin: SurfacePlanform) -> bool:
    top = _boom_top_m(layout)
    return top is not None and top >= _over_root_chord(layout, fin)


def has_fin_mount(layout: AircraftLayout) -> bool:
    """R20: `TM-1` exists only where the boom, not the fuselage skin, limits the fin root."""
    return _fin_has_mount(layout, layout.vtail)


def _fin_start_m(layout: AircraftLayout, fin: SurfacePlanform, settings: FabricationSettings) -> float:
    skin, boom = _over_root_chord(layout, fin), _boom_top_m(layout)
    if boom is None:
        return skin - fin.z_root_m
    if boom >= skin:  # the boom limits the fin root, which sits on TM-1
        return boom + settings.sheet_for("plate").thickness_m - fin.z_root_m
    return skin - fin.z_root_m


def fin_start_m(layout: AircraftLayout, settings: FabricationSettings) -> float:
    """Height of the first fin rib above the fin root: on the fin mount `TM-1` on the boom (R9) where the boom is
    the limit, else on the fuselage skin over the root chord, bonded to the covering (R20)."""
    return _fin_start_m(layout, layout.vtail, settings)


def panel_start_m(layout: AircraftLayout, surface: PlacedTailSurface, settings: FabricationSettings) -> float:
    """Station of a tail panel's root rib: the fin start (height), the horizontal tail's root radius (y), or, along a
    V-tail panel, the root block's face or the fuselage skin over the root chord, whichever is farther out."""
    plan = surface.planform
    if not plan.is_symmetric:
        return _fin_start_m(layout, plan, settings)
    if not has_root_block(surface):
        return _root_radius_m(layout, plan)
    return max(root_block_face_m(layout, settings), _over_root_chord(layout, plan))


TailSpars = Mapping[str, TubeStock]  # R35: each tail surface's stock spar (one for all its panels), by surface name


@dataclasses.dataclass(frozen=True)
class RibSeat:
    """Where one panel of a flat pod's tail has its ribs, its spar and its root rib's other holes (`tail_joint`)."""

    stations: tuple[float, ...]
    shift_m: float  # the spar behind its line
    root_holes: tuple[Hole, ...]
    carries: Optional[int] = None  # how many of the first stations carry the spar; None: all

    @property
    def carried(self) -> int:
        return len(self.stations) if self.carries is None else self.carries


def _tail_surface_ribs(
    prefix: str, surface: SurfacePlanform, place: Callable[[int, float], bd.Location], start_m: float,
    airfoil: AirfoilShape, tube: TubeStock, settings: FabricationSettings, seat: Optional[RibSeat] = None,
) -> list[KitPart]:
    """Ribs of one tail surface; the spar hole appears only where it keeps the minimum web (the spar ends
    inboard of thinner ribs), and the root rib must carry it."""
    parts: list[KitPart] = []
    stations = panel_rib_stations(start_m, surface.semi_span_m) if seat is None else seat.stations
    for index, span in enumerate(stations):
        label, chord = _label(prefix, index), surface.chord_at(span)
        profile = notched_profile(airfoil, chord, settings)
        hole = tail_spar_hole(surface, airfoil, tube, index, span, settings, 0.0 if seat is None else seat.shift_m)
        is_past = seat is not None and index >= seat.carried  # outboard of the spar's end: no hole for it
        holes = [hole] if not is_past and keeps_web(profile, hole, []) else []
        if index == 0 and not holes:
            raise KitUnavailable(f"the tail spar does not fit rib {label} with a {MIN_WEB_M * 1e3:.0f} mm web")
        holes += seat.root_holes if seat is not None and index == 0 else ()
        hinge = TAIL_HINGE_FRACTION * chord if _in_span(span / surface.semi_span_m, TAIL_CONTROL_ETA) else None
        parts += _rib_pieces(label, "rib", profile, chord, holes, hinge, airfoil, place(index, span))
    return parts


def tail_rib_mid_m(surface: SurfacePlanform, index: int, span_m: float, thickness_m: float) -> float:
    """Slab mid-plane of a tail rib: fin ribs extrude up from their station, a horizontal-tail root rib lies
    outboard of its station, the other horizontal-tail ribs are centred on it (R8)."""
    if not surface.is_symmetric or index == 0:
        return span_m + thickness_m / 2.0
    return span_m


def tail_spar_hole(surface: SurfacePlanform, airfoil: AirfoilShape, tube: TubeStock, index: int, span_m: float,
                   settings: FabricationSettings, shift_m: float = 0.0) -> Hole:
    """R19 spar hole in tail rib `index` at `span_m`; the spar runs `shift_m` behind its line."""
    t = settings.sheet_for("rib").thickness_m
    mid = tail_rib_mid_m(surface, index, span_m, t)
    hole = oblique_hole(surface, airfoil, SPAR_CHORD_STATION, span_m, mid, tube.od_m, t, settings)
    return hole if shift_m == 0.0 else dataclasses.replace(hole, x_m=hole.x_m + shift_m)


def first_rib_without_hole(surface: SurfacePlanform, start_m: float, airfoil: AirfoilShape, tube: TubeStock,
                           settings: FabricationSettings) -> Optional[float]:
    """Station of the first tail rib too thin to carry the spar hole with the minimum web (the rule
    `_tail_surface_ribs` drills by), or None when every rib carries it."""
    for index, s in enumerate(panel_rib_stations(start_m, surface.semi_span_m)):
        hole = tail_spar_hole(surface, airfoil, tube, index, s, settings)
        if not keeps_web(notched_profile(airfoil, surface.chord_at(s), settings), hole, []):
            return s
    return None


def tail_spar_depth_end_m(surface: SurfacePlanform, start_m: float, tube: TubeStock, airfoil: AirfoilShape,
                          settings: FabricationSettings) -> float:
    """Outermost station where the tail's spar depth still admits `tube`: the tip, or the depth limit inboard of it."""
    depth = spar_depth_at(surface, airfoil, settings, root_doubler_m=None)
    tip = surface.semi_span_m
    return tip if depth(tip) >= tube.od_m - FIT_EPS_M else depth_limit_m(depth, tube.od_m, start_m, tip)


def _fin_mount(layout: AircraftLayout, fin: SurfacePlanform) -> tuple[KitPart, ...]:
    """Ply saddle on top of the tail boom under the fin root (only where the boom is the limit, R20)."""
    boom = layout.tail_boom
    if boom is None or not _fin_has_mount(layout, fin):
        return ()
    width = max(boom.diameter_m, TAIL_MOUNT_MIN_WIDTH_M)
    outline = rect_face(0.0, -width / 2.0, fin.root_chord_m, width / 2.0)
    location = bd.Location((fin.x_le_root_m, 0.0, boom.z_m + boom.diameter_m / 2.0), FLAT_ROTATION_DEG)
    return (KitPart(TAIL_MOUNT_LABEL, "plate", outline, location),)


def _rib_top_m(index: int, span_m: float, thickness_m: float) -> float:
    """Station of a right-panel rib's +y-most face: the root rib lies outboard of its station, the others centred."""
    return span_m + (thickness_m if index == 0 else thickness_m / 2.0)


def panel_rib_location(surface: PlacedTailSurface, side: float, top_m: float, thickness_m: float,
                       x_m: float) -> bd.Location:
    """A mirrored panel's rib slab ending at station `top_m`, its leading edge at `x_m`, square to the panel:
    the right one extrudes inboard from `top_m` (turned 90 + G about x), the left one, its mirror, outboard to `top_m`
    (turned 90 - G)."""
    plan = surface.planform
    dihedral = plan.dihedral_deg if has_root_block(surface) else 0.0
    origin = top_m if side > 0 else top_m - thickness_m
    return bd.Location(panel_point(surface, side, origin, x_m, 0.0),
                       (RIB_ROTATION_DEG[0] + side * dihedral, RIB_ROTATION_DEG[1], RIB_ROTATION_DEG[2]))


def _mirrored_panel(part: KitPart, surface: PlacedTailSurface, side_from: str, side_to: str,
                    settings: FabricationSettings) -> KitPart:
    """Left-panel copy of a right V-tail panel part: same outline, placed so its solid is the exact y-mirror."""
    pos, g = part.location.position, math.radians(surface.planform.dihedral_deg)
    top = pos.Y * math.cos(g) + (pos.Z - surface.planform.z_root_m) * math.sin(g)  # the origin's panel station
    location = panel_rib_location(surface, -1.0, top, settings.sheet_for(part.family).thickness_m, pos.X)
    return dataclasses.replace(part, label=part.label.replace(side_from, side_to, 1), location=location)


def surface_ribs(layout: AircraftLayout, surface: PlacedTailSurface, airfoil: AirfoilShape, tube: TubeStock,
                 settings: FabricationSettings, seats: Optional[Mapping[str, RibSeat]] = None) -> list[KitPart]:
    """One tail surface's ribs: the fin's `V-…` extrude up from their station; a mirrored surface's right panel
    (`HR-…` / `VR-…`) then its left mirror (`HL-…` / `VL-…`). `seats`: by panel, where a flat pod's tail has them."""
    plan, start = panel_planform(surface), panel_start_m(layout, surface, settings)
    t_rib = settings.sheet_for("rib").thickness_m
    panels = tail_panels(surface)
    if not plan.is_symmetric:
        def fin_at(index: int, h: float) -> bd.Location:
            return bd.Location((plan.x_le_at(h), 0.0, plan.z_root_m + h), FLAT_ROTATION_DEG)
        return _tail_surface_ribs(f"{panels[0][1]}-", plan, fin_at, start, airfoil, tube, settings,
                                  None if seats is None else seats[panels[0][1]])

    def right_at(index: int, s: float) -> bd.Location:
        return panel_rib_location(surface, 1.0, _rib_top_m(index, s, t_rib), t_rib, plan.x_le_at(s))

    (_, right_name), (_, left_name) = panels
    def built(name: str) -> list[KitPart]:
        return _tail_surface_ribs(f"{right_name}-", plan, right_at, start, airfoil, tube, settings,
                                  None if seats is None else seats[name])
    right = built(right_name)
    other = right if seats is None else built(left_name)
    return [*right, *(mirrored_tail_part(p, surface, settings) for p in other)]


def mirrored_tail_part(part: KitPart, surface: PlacedTailSurface, settings: FabricationSettings) -> KitPart:
    """A mirrored surface's right-hand part as the left panel has it."""
    (_, right), (_, left) = tail_panels(surface)
    if has_root_block(surface):
        return _mirrored_panel(part, surface, f"{right}-", f"{left}-", settings)
    return _mirrored(part, f"{right}-", f"{left}-", settings)


def fin_mounts(layout: AircraftLayout) -> tuple[KitPart, ...]:
    """The fin mount `TM-1` of each fin whose root the boom limits (R20); an EPP fin is bonded to it too."""
    fins = (t.planform for t in layout.tail_surfaces if not t.planform.is_symmetric)
    return tuple(m for fin in fins for m in _fin_mount(layout, fin))


def tail_ribs(layout: AircraftLayout, airfoil: AirfoilShape, spars: TailSpars,
              settings: FabricationSettings) -> tuple[KitPart, ...]:
    """Each tail surface's ribs in layout order (horizontal tail `HR-…`/`HL-…`, fin `V-…`, V-tail `VR-…`/`VL-…`,
    split at the hinge), each carrying its surface's spar from `spars` (`tail_spars.tail_spar_tubes`), then, where
    the boom limits a fin root, the fin mount `TM-1` (R20).

    `airfoil` is the tail section (`layout.TAIL_AIRFOIL_NAME` for OpenVSP-built tails). Fin ribs start on top of
    the mount plate, or on the fuselage skin; V-tail panels start at the root block's faces (or the skin).
    """
    ribs = [p for t in layout.tail_surfaces for p in surface_ribs(layout, t, airfoil, spars[t.name], settings)]
    return (*ribs, *fin_mounts(layout))
