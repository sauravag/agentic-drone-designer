"""EPP foam wing and tail structure mass for sizing (spec 6.4).

A foam surface is its foam volume times the panel density, plus one carbon spar tube; there is no film, rib,
stringer or D-box share. Foam volume per unit planform area is `FOAM_VOLUME_FACTOR` x t/c x mean chord (research
6.1: the section area of a thin cambered airfoil is about 0.68 of the t x c rectangle). The belly pad and nose
block (60 kg/m^3 blocks) are small, and are booked as one `foam_blocks` item so the kit's as-built mass can
agree with the sizing mass (the as-built vs sizing gate, `pipeline.MASS_CONVERGENCE_TOLERANCE`).
"""

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Final

import aerosandbox as asb

FOAM_VOLUME_FACTOR: Final[float] = 0.68  # airfoil section area / (t x c)

# Carbon spar tube allowance [kg per kg of MTOW per m of wingspan]. Bending moment scales with MTOW x span and
# the stiffness-sized tube (EPP gets no foam credit, spec 6.5) grows with it. 0.005 gives ~0.12 kg for a 7 kg,
# 3.5 m hand-launched wing (~0.035 kg/m averaged over the span, a 12/10 mm carbon tube). It is the largest round
# value at which the G1 hand-launch EPP design still closes (0.006 does not: foam wing + tail mass grows ~MTOW^1.5
# and the mass spiral has no root); a stiffness-stepped kit tube heavier than this needs a ruling (Task 4).
SPAR_ALLOWANCE_KG_PER_KG_M: Final[float] = 0.005

# Block sizes, matching the fabrication defaults (`epp_belly_pad_thickness_m` 15 mm, `epp_nose_block_length_m`
# 40 mm); sizing cannot see FabricationSettings. The pad runs under the pod from the gimbal bay to the wing
# trailing edge (about half its length) at half its diameter wide; the nose block is the pod's frontal disc.
BELLY_PAD_THICKNESS_M: Final[float] = 0.015
BELLY_PAD_LENGTH_FRACTION: Final[float] = 0.5  # of the fuselage length
BELLY_PAD_WIDTH_FRACTION: Final[float] = 0.5  # of the fuselage diameter
NOSE_BLOCK_LENGTH_M: Final[float] = 0.040


@dataclass(frozen=True)
class EppFoam:
    """What sizing needs to mass an EPP airframe: both foam densities [kg/m^3] and the wing airfoil's t/c (the
    tail shares the wing's section)."""

    panel_density_kg_m3: float
    block_density_kg_m3: float
    thickness_ratio: float


@lru_cache(maxsize=64)
def airfoil_thickness_ratio(name: str) -> float:
    """Maximum thickness / chord of the named airfoil."""
    return float(asb.Airfoil(name).max_thickness())


def epp_surface_mass_kg(area_m2: float, mean_chord_m: float, thickness_ratio: float, density_kg_m3: float) -> float:
    """Foam mass of a planform [kg]: 0.68 x t/c x mean chord x area x density."""
    return FOAM_VOLUME_FACTOR * thickness_ratio * mean_chord_m * area_m2 * density_kg_m3


def epp_spar_allowance_kg(span_m: float, mtow_kg: float) -> float:
    """Carbon spar tube allowance [kg] of the wing: `SPAR_ALLOWANCE_KG_PER_KG_M` x MTOW x span."""
    return SPAR_ALLOWANCE_KG_PER_KG_M * mtow_kg * span_m


def epp_block_mass_kg(fuselage_length_m: float, fuselage_diameter_m: float, density_kg_m3: float) -> float:
    """Belly pad plus nose block mass [kg] on a pod of this size."""
    pad: float = (BELLY_PAD_LENGTH_FRACTION * fuselage_length_m * BELLY_PAD_WIDTH_FRACTION * fuselage_diameter_m
                  * BELLY_PAD_THICKNESS_M)
    nose: float = math.pi / 4.0 * fuselage_diameter_m**2 * NOSE_BLOCK_LENGTH_M
    return (pad + nose) * density_kg_m3
