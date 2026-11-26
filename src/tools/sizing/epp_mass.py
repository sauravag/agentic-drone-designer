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

from src.schemas.fabrication import (DEFAULT_EPP_BELLY_PAD_THICKNESS_M, DEFAULT_EPP_NOSE_BLOCK_LENGTH_M,
                                     DEFAULT_FABRICATION, FabricationSettings)
from src.schemas.state import TailSurface
from src.tools.sizing.errors import SparTubeError
from src.tools.sizing.layouts import TAIL_AIRFOIL_NAME, WING_TAPER_RATIO, WING_Z_FRACTION, trapezoid_root_chord_m

if TYPE_CHECKING:  # the spar selection imports the kit's tube checks (and so the CAD stack): loaded lazily below
    from src.tools.structures.spar_tube import TailPanelInputs, WingSparInputs

FOAM_VOLUME_FACTOR: Final[float] = 0.68  # airfoil section area / (t x c)

# Block sizes, matching the fabrication defaults (`epp_belly_pad_thickness_m` 15 mm, `epp_nose_block_length_m`
# 40 mm); sizing cannot see FabricationSettings. The pad runs under the pod from the gimbal bay to the wing
# trailing edge (about half its length) at half its diameter wide; the nose block is the pod's frontal disc.
BELLY_PAD_THICKNESS_M: Final[float] = DEFAULT_EPP_BELLY_PAD_THICKNESS_M
BELLY_PAD_LENGTH_FRACTION: Final[float] = 0.5  # of the fuselage length
BELLY_PAD_WIDTH_FRACTION: Final[float] = 0.5  # of the fuselage diameter
NOSE_BLOCK_LENGTH_M: Final[float] = DEFAULT_EPP_NOSE_BLOCK_LENGTH_M
POD_WIDEST_RADIUS_FRACTION: Final[float] = 0.5  # the wing station sits on the pod's constant section: r = D / 2
TAIL_PANELS_MIRRORED: Final[int] = 2  # an H-tail or V-tail has two panels, a fin one


@dataclass(frozen=True)
class EppFoam:
    """What sizing needs to mass an EPP airframe: both foam densities [kg/m^3], the wing and tail airfoils' t/c (foam
    volume), the speeds the spar tubes are selected at ([m/s]: cruise for the reversal check, the design stall and
    the loiter speed for the torque and tail loads) and the airfoils' names (the spar's foam depth)."""

    panel_density_kg_m3: float
    block_density_kg_m3: float
    thickness_ratio: float
    tail_thickness_ratio: float
    v_cruise_ms: float
    v_stall_ms: float
    v_loiter_ms: float
    wing_airfoil: str
    tail_airfoil: str = TAIL_AIRFOIL_NAME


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
                     fuselage_diameter_m: float, v_cruise_ms: float, airfoil_name: str, *, v_stall_ms: float,
                     v_loiter_ms: float, settings: FabricationSettings = DEFAULT_FABRICATION) -> "WingSparInputs":
    """The wing's spar-selection inputs from sizing geometry: the CAD wing's taper and root chord, the joint where the
    spar meets a pod of this diameter at wing height (`tubes.joint_y_m`), the airfoil's thickness at the spar station
    (the foam depth bound) and the R30 dynamic pressure of the aerodynamic torque. Sizing and the kit both build the
    inputs here, so they select the same spar."""
    from src.tools.fabrication.tubes import joint_y_m  # noqa: PLC0415 (lazy: the CAD stack is optional for sizing)
    from src.tools.structures.spar_tube import (  # noqa: PLC0415
        WingSparInputs, flight_q_pa, spar_station_thickness_ratio)

    radius = POD_WIDEST_RADIUS_FRACTION * fuselage_diameter_m
    return WingSparInputs(
        mtow_kg=mtow_kg, semi_span_m=wingspan_m / 2.0, joint_y_m=joint_y_m(radius, WING_Z_FRACTION * fuselage_diameter_m),
        root_chord_m=trapezoid_root_chord_m(wing_area_m2, wingspan_m, WING_TAPER_RATIO), aspect_ratio=aspect_ratio,
        v_cruise_ms=v_cruise_ms, spar_thickness_ratio=spar_station_thickness_ratio(airfoil_name),
        flight_q_pa=flight_q_pa(v_stall_ms, v_loiter_ms, settings))


def epp_wing_spar_mass_kg(wing: "WingSparInputs", settings: FabricationSettings = DEFAULT_FABRICATION) -> float:
    """Both wing panels' spar members and socket tubes as the kit cuts them [kg], from the shared selection."""
    from src.tools.structures.spar_tube import epp_wing_spar  # noqa: PLC0415 (lazy, see above)

    return epp_wing_spar(wing, settings).mass_kg(settings)


def tail_panel_inputs(surface: TailSurface, foam: EppFoam,
                      settings: FabricationSettings = DEFAULT_FABRICATION) -> "TailPanelInputs":
    """One panel of a tail surface as the spar selection sees it: its R35 load, length from the axis, the CAD
    planform's root chord and taper, and the tail airfoil's thickness at the spar station."""
    from src.tools.structures.spar_tube import (  # noqa: PLC0415 (lazy)
        TailPanelInputs, spar_station_thickness_ratio, tail_panel_load_n)

    panels = TAIL_PANELS_MIRRORED if surface.is_symmetric else 1
    return TailPanelInputs(
        load_n=tail_panel_load_n(surface.area_m2 / panels, foam.v_stall_ms, foam.v_loiter_ms, settings),
        semi_span_m=surface.span_m / panels,
        root_chord_m=trapezoid_root_chord_m(surface.area_m2, surface.span_m, surface.taper_ratio),
        taper_ratio=surface.taper_ratio, spar_thickness_ratio=spar_station_thickness_ratio(foam.tail_airfoil))


def epp_tail_spar_mass_kg(surface: TailSurface, foam: EppFoam,
                          settings: FabricationSettings = DEFAULT_FABRICATION) -> float:
    """Spar tubes of one tail surface [kg]: one spar per panel (two for a mirrored surface, one for a fin), each
    strength-sized for its panel load, fitting the foam (telescoping down where needed) and running the whole panel
    from the axis."""
    from src.tools.structures.spar_tube import epp_tail_spar, tail_spar_mass_kg  # noqa: PLC0415 (lazy)

    panels = TAIL_PANELS_MIRRORED if surface.is_symmetric else 1
    return panels * tail_spar_mass_kg(epp_tail_spar(tail_panel_inputs(surface, foam, settings), settings), settings)


__all__ = ["EppFoam", "SparTubeError", "airfoil_thickness_ratio", "epp_block_mass_kg", "epp_surface_mass_kg",
           "epp_tail_spar_mass_kg", "epp_wing_spar_mass_kg", "tail_panel_inputs", "wing_spar_inputs"]
