"""The aircraft's outer skin (OML) as OpenVSP's trimmed STEP holds it, read into the solids parts are checked against.

Solids only: the STEP also carries wire-edge compounds, and a boolean against the whole compound returns the probe
itself (every part would look inside the OML: interference and containment checks break).
"""

from itertools import combinations
from pathlib import Path
from typing import Final, Sequence

import build123d as bd

from src.tools.aero_cad.components import COLLISION_VOLUME_TOL_M3, overlap_volume_m3
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.packing_errors import OmlNotWatertightError

STEP_IMPORT_TO_M: Final[float] = 1e-3  # OCC's STEP reader always returns millimetres
PROBE_SIZE_M: Final[float] = 0.002  # smaller than any pod or wing chord
# The wing's probe is a thin upright bar just outboard of the pod's side (inboard of any lift boom, whose rotor clears
# the pod), at the chord station where every section is thick, and tall enough to cross the wing's camber and dihedral.
WING_PROBE_CHORD_FRACTION: Final[float] = 0.30
WING_PROBE_OUTBOARD_CHORDS: Final[float] = 0.10
WING_PROBE_HALF_HEIGHT_CHORDS: Final[float] = 0.10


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
    """The bar through one wing half (see WING_PROBE_CHORD_FRACTION)."""
    wing, chord = layout.wing, layout.wing.root_chord_m
    y = layout.pod.width_m / 2 + WING_PROBE_OUTBOARD_CHORDS * chord
    x = wing.x_le_root_m + WING_PROBE_CHORD_FRACTION * wing.chord_at(y)
    height = 2.0 * WING_PROBE_HALF_HEIGHT_CHORDS * chord
    return bd.Pos(x, side * y, wing.z_at(y)) * bd.Box(PROBE_SIZE_M, PROBE_SIZE_M, height)


def load_aircraft_oml(oml_step: Path, layout: AircraftLayout) -> bd.Shape:
    """`load_oml`, refused when the trim lost the pod or a wing half: OpenVSP then still writes the bodies that are
    left (the lift booms), and every part would be checked against those alone."""
    oml = load_oml(oml_step)
    probes = {"pod": _pod_probe(layout), "right wing": _wing_probe(layout, 1.0), "left wing": _wing_probe(layout, -1.0)}
    lost = [name for name, probe in probes.items() if overlap_volume_m3(probe, oml) <= 0.0]
    if lost:
        raise OmlNotWatertightError(f"OML STEP {oml_step} lacks the {', the '.join(lost)}: OpenVSP's trim lost it")
    return oml
