"""The aircraft's outer skin (OML) as OpenVSP's trimmed STEP holds it, read into the solids parts are checked against.

Solids only: the STEP also carries wire-edge compounds, and a boolean against the whole compound returns the probe
itself (every part would look inside the OML: interference and containment checks break).
"""

import math
from itertools import combinations
from pathlib import Path
from typing import Final, Iterator, Optional, Sequence

import build123d as bd

from src.tools.aero_cad.components import COLLISION_VOLUME_TOL_M3, overlap_volume_m3
from src.tools.aero_cad.layout import AircraftLayout, PlacedTailSurface
from src.tools.aero_cad.packing_errors import OmlNotWatertightError

STEP_IMPORT_TO_M: Final[float] = 1e-3  # OCC's STEP reader always returns millimetres
PROBE_SIZE_M: Final[float] = 0.002  # smaller than any pod or wing chord
# The wing's probe is a thin upright bar just outboard of the pod's side (inboard of any lift boom, whose rotor clears
# the pod), at the chord station where every section is thick, and tall enough to cross the wing's camber and dihedral.
PROBE_CHORD_FRACTION: Final[float] = 0.30
WING_PROBE_OUTBOARD_CHORDS: Final[float] = 0.10
PROBE_HALF_HEIGHT_CHORDS: Final[float] = 0.10
TAIL_PROBE_SPAN_SHARE: Final[float] = 0.5  # a tail panel's bar stands at mid-span, clear of the pod and the boom
# The tail boom's probe is a small box low in the boom, below a tail surface that crosses its axis, a little way behind
# the pod. OpenVSP's boom tapers to a point, so there is none on a boom that is nearly all inside the pod.
BOOM_PROBE_BEHIND_POD: Final[float] = 0.10  # share of the boom's length
BOOM_PROBE_LAST: Final[float] = 0.82  # share of the boom's length from its root; the taper is too thin past it
BOOM_PROBE_DEPTH_RADII: Final[float] = 0.85


def _overlapping_groups(solids: Sequence[bd.Solid]) -> list[list[bd.Solid]]:
    """The solids in groups that hang together by overlapping, each in the file's order."""
    groups: list[list[int]] = [[i] for i in range(len(solids))]
    for a, b in combinations(range(len(solids)), 2):
        if overlap_volume_m3(solids[a], solids[b]) > COLLISION_VOLUME_TOL_M3:
            joined = sorted({i for group in groups if a in group or b in group for i in group})
            groups = [*(g for g in groups if a not in g and b not in g), joined]
    return [[solids[i] for i in group] for group in sorted(groups)]


def _fused(group: Sequence[bd.Solid]) -> bd.Shape:
    return group[0] if len(group) == 1 else group[0].fuse(*group[1:]).clean()


def load_oml(oml_step: Path) -> bd.Shape:
    """The STEP's solids in metres. Overlapping ones (an unfused wing root in the pod) are fused, so the overlap is
    counted once, never summed. Separate ones (a wing standing clear of the pod) are kept as written: OCC's fuse
    damaged such a pod's skin."""
    if not oml_step.is_file():
        raise FileNotFoundError(f"OML STEP not found: {oml_step}")
    solids = bd.import_step(str(oml_step)).scale(STEP_IMPORT_TO_M).solids()
    if not solids:
        raise OmlNotWatertightError(f"OML STEP {oml_step} has no solid: the surface is not watertight")
    bodies = [_fused(group) for group in _overlapping_groups(solids)]
    return bodies[0] if len(bodies) == 1 else bd.Compound([s for body in bodies for s in body.solids()])


def _pod_probe(layout: AircraftLayout) -> bd.Shape:
    """A small box on the pod's axis, midway along its constant section."""
    return bd.Pos(sum(layout.pod.constant_section_m) / 2, 0.0, 0.0) * bd.Box(PROBE_SIZE_M, PROBE_SIZE_M, PROBE_SIZE_M)


def _wing_probe(layout: AircraftLayout, side: float) -> bd.Shape:
    """The bar through one wing half (see PROBE_CHORD_FRACTION)."""
    wing, chord = layout.wing, layout.wing.root_chord_m
    y = layout.pod.width_m / 2 + WING_PROBE_OUTBOARD_CHORDS * chord
    x = wing.x_le_root_m + PROBE_CHORD_FRACTION * wing.chord_at(y)
    height = 2.0 * PROBE_HALF_HEIGHT_CHORDS * chord
    return bd.Pos(x, side * y, wing.z_at(y)) * bd.Box(PROBE_SIZE_M, PROBE_SIZE_M, height)


def _tail_probe(surface: PlacedTailSurface, side: float) -> bd.Shape:
    """A bar through one tail panel at mid-span, square to it: turned with a V-tail's dihedral, flat for a fin."""
    plan = surface.planform
    span = TAIL_PROBE_SPAN_SHARE * plan.semi_span_m
    chord, angle = plan.chord_at(span), math.radians(surface.dihedral_deg)
    at = (plan.x_le_root_m + PROBE_CHORD_FRACTION * chord, side * span * math.cos(angle),
          plan.z_root_m + span * math.sin(angle))
    bar = bd.Box(PROBE_SIZE_M, PROBE_SIZE_M, 2.0 * PROBE_HALF_HEIGHT_CHORDS * chord)
    return bd.Pos(*at) * bd.Rot(side * surface.dihedral_deg, 0.0, 0.0) * bar


def _boom_probe(layout: AircraftLayout) -> Optional[bd.Shape]:
    """A small box in the tail boom behind the pod; None without a boom, or with one that hardly leaves the pod."""
    boom = layout.tail_boom
    if boom is None:
        return None
    x = max(layout.pod.length_m, boom.x_start_m) + BOOM_PROBE_BEHIND_POD * boom.length_m
    if x > boom.x_start_m + BOOM_PROBE_LAST * boom.length_m:
        return None
    low = boom.z_m - BOOM_PROBE_DEPTH_RADII * boom.diameter_m / 2
    return bd.Pos(x, boom.y_m, low) * bd.Box(PROBE_SIZE_M, PROBE_SIZE_M, PROBE_SIZE_M)


def _probes(layout: AircraftLayout) -> Iterator[tuple[str, bd.Shape]]:
    """(name, probe) of each body the OML must hold."""
    yield "pod", _pod_probe(layout)
    yield "right wing", _wing_probe(layout, 1.0)
    yield "left wing", _wing_probe(layout, -1.0)
    for surface in layout.tail_surfaces:
        name = surface.name.replace("_", " ")
        if not surface.planform.is_symmetric:
            yield name, _tail_probe(surface, 1.0)
            continue
        yield f"right {name}", _tail_probe(surface, 1.0)
        yield f"left {name}", _tail_probe(surface, -1.0)
    boom = _boom_probe(layout)
    if boom is not None:
        yield "tail boom", boom


def load_aircraft_oml(oml_step: Path, layout: AircraftLayout) -> bd.Shape:
    """`load_oml`, refused when the trim lost the pod, a wing half, a tail panel or the tail boom: OpenVSP then still
    writes the bodies that are left, and every part would be checked against those alone."""
    oml = load_oml(oml_step)
    lost = [name for name, probe in _probes(layout) if overlap_volume_m3(probe, oml) <= 0.0]
    if lost:
        raise OmlNotWatertightError(f"OML STEP {oml_step} lacks the {', the '.join(lost)}: OpenVSP's trim lost it")
    return oml
