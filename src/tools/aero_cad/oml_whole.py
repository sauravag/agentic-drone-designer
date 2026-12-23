"""Whether OpenVSP's trimmed STEP holds the whole aircraft, and putting back booms OpenVSP could not trim. OpenVSP can
write no solid, a splinter of one, one whose faces do not close, or one that lacks a boom; each would be packed and
weighed as the aircraft."""

from pathlib import Path
from typing import Final, Sequence

import build123d as bd

from src.tools.aero_cad.layout import AircraftLayout, Boom
from src.tools.aero_cad.oml import load_aircraft_oml, load_oml
from src.tools.aero_cad.packing_errors import CADPackingError, OmlNotWatertightError
from src.tools.aero_cad.placed import overlap_volume_m3

# The STEP's skin over OpenVSP's own measure of it. OpenVSP measures a faceted mesh, which mostly reads low: the ratio
# was 0.9996 to 1.0074 on whole aircraft, the references and random layouts around them (2026-12-23). The band is
# centred there.
# The smallest tail surface is 5.6 % of the skin (G3's H-tail); a tail boom's bare skin is less than the band, so each
# boom is looked for by itself.
OML_SKIN_RATIO: Final[float] = 1.004
OML_SKIN_TOLERANCE: Final[float] = 0.01
# A boom is there when its core, clear of its own skin, lies inside the solid. Keep the core this thick: the CAD kernel
# once fused a "valid" solid that held a 0.5-diameter core and yet put a 0.8-diameter one 0.3 % inside. Why is not
# known, so such a solid is refused.
CORE_LENGTH_FRACTION: Final[float] = 0.98
CORE_DIAMETER_FRACTION: Final[float] = 0.8
CORE_VOLUME_TOLERANCE: Final[float] = 0.01  # boolean noise


def _is_inside(boom: Boom, oml: bd.Shape) -> bool:
    length, diameter = CORE_LENGTH_FRACTION * boom.length_m, CORE_DIAMETER_FRACTION * boom.diameter_m
    start = (boom.x_start_m + (boom.length_m - length) / 2, boom.y_m, boom.z_m)
    core = bd.Solid.make_cylinder(diameter / 2, length, bd.Plane(start, z_dir=(1, 0, 0)))
    return abs(overlap_volume_m3(core, oml) / core.volume - 1.0) <= CORE_VOLUME_TOLERANCE


def _missing_booms(oml: bd.Shape, layout: AircraftLayout) -> list[str]:
    """The booms that are not, or not wholly, in the solid."""
    named = [("tail boom", boom) for boom in layout.tail_booms]
    named += [(f"{'right' if boom.y_m > 0 else 'left'} lift boom", boom) for boom in layout.vtol_booms]
    return [name for name, boom in named if not _is_inside(boom, oml)]


def check_oml_whole(oml_step: Path, openvsp_skin_m2: float, layout: AircraftLayout) -> None:
    """Raise OmlNotWatertightError unless the trimmed STEP holds the whole aircraft: every body of `layout`
    (`load_aircraft_oml`), each boom whole, valid faces, and the skin OpenVSP measures."""
    oml: bd.Shape = load_aircraft_oml(oml_step, layout)
    if not oml.is_valid:
        raise OmlNotWatertightError(f"OML STEP {oml_step} holds a solid with invalid faces")
    missing: list[str] = _missing_booms(oml, layout)
    if missing:
        raise OmlNotWatertightError(f"OML STEP {oml_step} holds a solid without the whole {' and the '.join(missing)}")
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
    whole: bd.Shape = tubes[0].fuse(*tubes[1:], *load_oml(oml_step).solids())
    if not bd.export_step(bd.Compound(whole.solids()), str(oml_step), unit=bd.Unit.M):
        raise CADPackingError(f"STEP export failed: {oml_step}")
