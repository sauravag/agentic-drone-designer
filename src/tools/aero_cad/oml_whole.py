"""Whether OpenVSP's trimmed STEP holds the whole aircraft, and putting back booms OpenVSP could not trim. OpenVSP can
write no solid, a splinter of one, one whose faces do not close, or one that lacks a boom; each would be packed and
weighed as the aircraft."""

from pathlib import Path
from typing import Final, Sequence

import build123d as bd

from src.tools.aero_cad.cad_packer import CADPackingError, OmlNotWatertightError, _load_oml
from src.tools.aero_cad.layout import AircraftLayout, Boom

# The STEP's skin over OpenVSP's own measure of it. OpenVSP measures a faceted mesh, which mostly reads low: the ratio
# was 0.9996 to 1.0074 on whole aircraft, the references and random layouts around them (2026-12-23). The band is
# centred there.
# The smallest tail surface is 5.6 % of the skin (G3's H-tail); a tail boom's bare skin is less than the band, so each
# boom is looked for by itself.
OML_SKIN_RATIO: Final[float] = 1.004
OML_SKIN_TOLERANCE: Final[float] = 0.01
# Where a boom is looked for, in its diameters: just inside its end and below its axis, clear of the tail surfaces (they
# stand on or above the axis and are thin at their trailing edges, where the tail boom ends).
PROBE_INSET_DIAMETERS: Final[float] = 0.1
PROBE_DROP_DIAMETERS: Final[float] = 0.35


def _probes(boom: Boom, both_ends: bool) -> tuple[tuple[float, float, float], ...]:
    inset, z = PROBE_INSET_DIAMETERS * boom.diameter_m, boom.z_m - PROBE_DROP_DIAMETERS * boom.diameter_m
    aft = (boom.x_end_m - inset, boom.y_m, z)
    return ((boom.x_start_m + inset, boom.y_m, z), aft) if both_ends else (aft,)


def _missing_booms(oml: bd.Shape, layout: AircraftLayout) -> list[str]:
    """Booms with an end outside the solid. The tail boom's root is inside the pod: only its aft end tells."""
    named = [("tail boom", boom, False) for boom in layout.tail_booms]
    named += [(f"{'right' if boom.y_m > 0 else 'left'} lift boom", boom, True) for boom in layout.vtol_booms]
    solids = oml.solids()
    return [name for name, boom, both_ends in named
            if not all(any(s.is_inside(point) for s in solids) for point in _probes(boom, both_ends))]


def check_oml_whole(oml_step: Path, openvsp_skin_m2: float, layout: AircraftLayout) -> None:
    """Raise OmlNotWatertightError unless the trimmed STEP holds the whole aircraft: a solid with valid faces, every
    boom of `layout`, and the skin OpenVSP measures."""
    oml: bd.Shape = _load_oml(oml_step)
    if not oml.is_valid:
        raise OmlNotWatertightError(f"OML STEP {oml_step} holds a solid with invalid faces")
    missing: list[str] = _missing_booms(oml, layout)
    if missing:
        raise OmlNotWatertightError(f"OML STEP {oml_step} holds a solid without the {' and the '.join(missing)}")
    if abs(oml.area / openvsp_skin_m2 - OML_SKIN_RATIO) > OML_SKIN_TOLERANCE:
        raise OmlNotWatertightError(f"OML STEP {oml_step} holds a solid with {oml.area:.4f} m2 of the aircraft's "
                                    f"{openvsp_skin_m2:.4f} m2 of skin: the surface is not watertight")


def fuse_booms(oml_step: Path, booms: Sequence[Boom]) -> None:
    """Rewrite the trimmed STEP of an aircraft without `booms` with those tubes fused on. Each tube's seam runs along
    its bottom, clear of the wing and tail roots: on top, where a lift boom touches the wing's chord line, it leaves
    invalid faces in the wing once the STEP is read back."""
    tubes = [bd.Solid.make_cylinder(b.diameter_m / 2, b.length_m,
                                    bd.Plane((b.x_start_m, b.y_m, b.z_m), x_dir=(0, 0, -1), z_dir=(1, 0, 0)))
             for b in booms]
    whole: bd.Shape = tubes[0].fuse(*tubes[1:], *_load_oml(oml_step).solids())
    if not bd.export_step(bd.Compound(whole.solids()), str(oml_step), unit=bd.Unit.M):
        raise CADPackingError(f"STEP export failed: {oml_step}")
