"""EPP foam wing and tail structure mass for sizing (spec 6.4).

A foam surface is its foam volume times the panel density, plus its carbon spar tube(s); there is no film, rib,
stringer or D-box share. Foam volume per unit planform area is `FOAM_VOLUME_FACTOR` x t/c x mean chord (research
6.1: the section area of a thin cambered airfoil is about 0.68 of the t x c rectangle). The spar tubes come from the
SAME selection the kit uses (`structures.spar_tube`: strength + tube-alone stiffness for the wing, strength for the
tails), with the fabrication default stock and carbon properties. The belly pad and nose block (60 kg/m^3 blocks)
are small and booked as one `foam_blocks` item, so the kit's as-built mass can agree with the sizing mass (the
as-built vs sizing gate, `pipeline.MASS_CONVERGENCE_TOLERANCE`).
"""

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Final

import aerosandbox as asb

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.state import TailSurface
from src.tools.sizing.errors import SparTubeError
from src.tools.sizing.layouts import WING_TAPER_RATIO, WING_Z_FRACTION, trapezoid_root_chord_m

if TYPE_CHECKING:  # the spar selection imports the kit's tube checks (and so the CAD stack): loaded lazily below
    from src.tools.structures.spar_tube import WingSparInputs

FOAM_VOLUME_FACTOR: Final[float] = 0.68  # airfoil section area / (t x c)

# Block sizes, matching the fabrication defaults (`epp_belly_pad_thickness_m` 15 mm, `epp_nose_block_length_m`
# 40 mm); sizing cannot see FabricationSettings. The pad runs under the pod from the gimbal bay to the wing
# trailing edge (about half its length) at half its diameter wide; the nose block is the pod's frontal disc.
BELLY_PAD_THICKNESS_M: Final[float] = 0.015
BELLY_PAD_LENGTH_FRACTION: Final[float] = 0.5  # of the fuselage length
BELLY_PAD_WIDTH_FRACTION: Final[float] = 0.5  # of the fuselage diameter
NOSE_BLOCK_LENGTH_M: Final[float] = 0.040
POD_WIDEST_RADIUS_FRACTION: Final[float] = 0.5  # the wing station sits on the pod's constant section: r = D / 2


@dataclass(frozen=True)
class EppFoam:
    """What sizing needs to mass an EPP airframe: both foam densities [kg/m^3], the wing and tail airfoils' t/c, and
    the speeds the spar tubes are selected at ([m/s]: cruise for the reversal check, the design stall and the
    loiter speed for the tail load)."""

    panel_density_kg_m3: float
    block_density_kg_m3: float
    thickness_ratio: float
    tail_thickness_ratio: float
    v_cruise_ms: float
    v_stall_ms: float
    v_loiter_ms: float


@lru_cache(maxsize=64)
def airfoil_thickness_ratio(name: str) -> float:
    """Maximum thickness / chord of the named airfoil."""
    return float(asb.Airfoil(name).max_thickness())


def epp_surface_mass_kg(area_m2: float, mean_chord_m: float, thickness_ratio: float, density_kg_m3: float) -> float:
    """Foam mass of a planform [kg]: 0.68 x t/c x mean chord x area x density."""
    return FOAM_VOLUME_FACTOR * thickness_ratio * mean_chord_m * area_m2 * density_kg_m3


def epp_block_mass_kg(fuselage_length_m: float, fuselage_diameter_m: float, density_kg_m3: float) -> float:
    """Belly pad plus nose block mass [kg] on a pod of this size."""
    pad: float = (BELLY_PAD_LENGTH_FRACTION * fuselage_length_m * BELLY_PAD_WIDTH_FRACTION * fuselage_diameter_m
                  * BELLY_PAD_THICKNESS_M)
    nose: float = math.pi / 4.0 * fuselage_diameter_m**2 * NOSE_BLOCK_LENGTH_M
    return (pad + nose) * density_kg_m3


def wing_spar_inputs(mtow_kg: float, wing_area_m2: float, wingspan_m: float, aspect_ratio: float,
                     fuselage_diameter_m: float, v_cruise_ms: float) -> "WingSparInputs":
    """The wing's spar-selection inputs from sizing geometry: the CAD wing's taper and root chord, and the joint
    where the spar meets a pod of this diameter at wing height (`tubes.joint_y_m`)."""
    from src.tools.fabrication.tubes import joint_y_m  # noqa: PLC0415 (lazy: the CAD stack is optional for sizing)
    from src.tools.structures.spar_tube import WingSparInputs  # noqa: PLC0415

    radius = POD_WIDEST_RADIUS_FRACTION * fuselage_diameter_m
    return WingSparInputs(
        mtow_kg=mtow_kg, semi_span_m=wingspan_m / 2.0, joint_y_m=joint_y_m(radius, WING_Z_FRACTION * fuselage_diameter_m),
        root_chord_m=trapezoid_root_chord_m(wing_area_m2, wingspan_m, WING_TAPER_RATIO), aspect_ratio=aspect_ratio,
        v_cruise_ms=v_cruise_ms)


def epp_wing_spar_mass_kg(wing: "WingSparInputs", settings: FabricationSettings = DEFAULT_FABRICATION) -> float:
    """Both wing spar tubes plus the fuselage socket [kg], from the shared selection."""
    from src.tools.structures.spar_tube import epp_wing_spar, socket_mass_kg  # noqa: PLC0415 (lazy, see above)

    spar = epp_wing_spar(wing, settings)
    return spar.tube_mass_kg(settings) + socket_mass_kg(wing, spar.tube, settings)


def epp_tail_spar_mass_kg(surface: TailSurface, foam: EppFoam,
                          settings: FabricationSettings = DEFAULT_FABRICATION) -> float:
    """Spar tubes of one tail surface [kg]: one tube per panel (two for a mirrored surface, one for a fin), each
    strength-sized for its panel load and running the whole panel from the axis."""
    from src.tools.structures.spar_tube import epp_tail_spar_tube, tail_panel_load_n  # noqa: PLC0415 (lazy)

    panels = 2 if surface.is_symmetric else 1
    semi_span = surface.span_m / 2.0 if surface.is_symmetric else surface.span_m
    load = tail_panel_load_n(surface.area_m2 / panels, foam.v_stall_ms, foam.v_loiter_ms, settings)
    tube = epp_tail_spar_tube(load, semi_span, settings)
    return panels * tube.area_m2 * semi_span * settings.carbon_density_kg_m3


__all__ = ["EppFoam", "SparTubeError", "airfoil_thickness_ratio", "epp_block_mass_kg", "epp_surface_mass_kg",
           "epp_tail_spar_mass_kg", "epp_wing_spar_mass_kg", "wing_spar_inputs"]
