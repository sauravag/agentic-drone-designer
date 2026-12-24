"""How stiff the root of a flat pod's tail boom is (SI): one angular spring in bending and one in twist, between the
wing's spar and the middle of the tail cone's mount, for a flutter estimate to put in series with the free boom behind it.

- **Bent,** nose-up or nose-down, by a moment at that mount: the pod's cover from the spar back, without its top where a
  hatch is open; the cone's cover, sheared between the two mounts; and the boom between them, held at both ends.
- **Twisted:** the boom from the mount that it is glued in, at the end of the full section; and the pod's cover ahead of
  that, a closed tube but for the hatch. There two sides and the belly are left, which hardly resist twist as a tube.
  Its two sides then bend and shear past each other, held upright at both ends of the opening.

The lids are not counted, nor stringers, crutch and side plates, which stiffen it; nor what the glue lines and the
bulkheads give, which softens it."""

import math
from dataclasses import dataclass
from typing import Final, Sequence

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication.wood_basis import BALSA_STIFFNESS_PA
from src.tools.sizing.pod_shape import PodSection

RECTANGLE_SHEAR: Final[float] = 1.2  # a rectangle's shear deflection over that of an even shear stress
WALLS: Final[int] = 2
Span = tuple[float, float]


@dataclass(frozen=True)
class RootStiffness:
    """`bending_nm_rad` and `twist_nm_rad` at the station `at_m`; the free boom starts there."""

    bending_nm_rad: float
    twist_nm_rad: float
    at_m: float


def open_shell(section: PodSection, cover_m: float) -> tuple[float, float]:
    """(second moment, section modulus) of the cover without its top, bent up and down: two sides and the belly."""
    tall, wide = 2.0 * section.half_height_m - cover_m, 2.0 * section.half_width_m - cover_m
    drop = wide * 0.5 * tall / (WALLS * tall + wide)  # of the neutral line under the middle
    second = cover_m * (WALLS * (tall**3 / 12.0 + tall * drop**2) + wide * (0.5 * tall - drop) ** 2)
    return second, second / (0.5 * tall + drop)


def closed_shell(section: PodSection, cover_m: float) -> tuple[float, float]:
    tall, wide = 2.0 * section.half_height_m - cover_m, 2.0 * section.half_width_m - cover_m
    second = cover_m * (WALLS * tall**3 / 12.0 + 2.0 * wide * (0.5 * tall) ** 2)
    return second, second / (0.5 * tall)


def closed_shear_pa(section: PodSection, cover_m: float, push_n: float) -> float:
    """The greatest shear stress, V Q / (2 I t), in a closed thin tube pushed across, the worse of up and sideways. Its
    corners count as the quarter circles they are."""
    middle = section.inset(0.5 * cover_m)
    r, found = middle.corner_radius_m, []
    for up, along in ((middle.half_height_m, middle.half_width_m), (middle.half_width_m, middle.half_height_m)):
        side, flat = up - r, along - r
        first = 2.0 * flat * up + side**2 + 2.0 * r * (0.5 * math.pi * side + r)  # Q / t of one half
        second = 4.0 * (flat * up**2 + side**3 / 3.0
                        + r * (0.5 * math.pi * side**2 + 2.0 * side * r + 0.25 * math.pi * r**2))  # I / t
        found += [push_n * first / (2.0 * second * cover_m)]
    return max(found)


def closed_twist_nm2(section: PodSection, cover_m: float, settings: FabricationSettings) -> float:
    """Torque over twist per metre of a closed thin tube, 4 A^2 G t / perimeter."""
    middle = section.inset(0.5 * cover_m)
    return 4.0 * middle.area_m2**2 * settings.balsa_shear_modulus_pa * cover_m / middle.perimeter_m


def open_twist_rad_nm(section: PodSection, cover_m: float, long_m: float, settings: FabricationSettings) -> float:
    """Twist over torque of `long_m` of the cover without its top: its two sides pushed past each other, each held
    upright at both ends (12 E I / L^3 and G A / 1.2 L in series)."""
    if long_m <= 0.0:
        return 0.0
    tall, apart = 2.0 * section.half_height_m - cover_m, 2.0 * section.half_width_m - cover_m
    second = cover_m * tall**3 / 12.0
    give = (long_m**3 / (12.0 * BALSA_STIFFNESS_PA * second)
            + RECTANGLE_SHEAR * long_m / (settings.balsa_shear_modulus_pa * cover_m * tall))
    return 2.0 * give / apart**2


def _open_m(hatches: Sequence[Span], from_m: float, to_m: float) -> float:
    return sum(max(0.0, min(b, to_m) - max(a, from_m)) for a, b in hatches)


def cone_twist_nm_rad(layout: AircraftLayout, mounts_m: Span, settings: FabricationSettings) -> float:
    """The tail cone's cover twisted between the two mounts, at its middle section."""
    cover = settings.fuselage_cover_thickness_m
    section = layout.pod.section_at(0.5 * sum(mounts_m))
    return closed_twist_nm2(section, cover, settings) / (mounts_m[1] - mounts_m[0])


def boom_twist_nm_rad(tube: TubeStock, long_m: float, settings: FabricationSettings) -> float:
    return settings.carbon_shear_modulus_pa * 2.0 * tube.second_moment_m4 / long_m


def root_stiffness(layout: AircraftLayout, tube: TubeStock, mounts_m: Span, hatches: Sequence[Span],
                   settings: FabricationSettings) -> RootStiffness:
    """`mounts_m`: the middles of the full section's mount and of the cone's; `hatches`: the openings in the top."""
    full_m, cone_m = mounts_m
    apart, cover, pod = cone_m - full_m, settings.fuselage_cover_thickness_m, layout.pod
    spar_m = layout.wing.x_ac_m
    opened = _open_m(hatches, spar_m, full_m)
    closed = max(full_m - spar_m, 0.0) - opened
    full, middle = pod.full_section, pod.section_at(0.5 * (full_m + cone_m))
    sides_n = settings.balsa_shear_modulus_pa * WALLS * 2.0 * middle.half_height_m * cover / RECTANGLE_SHEAR
    bent = (opened / (BALSA_STIFFNESS_PA * open_shell(full, cover)[0])
            + closed / (BALSA_STIFFNESS_PA * closed_shell(full, cover)[0])
            + 1.0 / (sides_n * apart)
            + apart / (3.0 * settings.carbon_modulus_pa * tube.second_moment_m4))
    twisted = (1.0 / boom_twist_nm_rad(tube, apart, settings)
               + closed / closed_twist_nm2(full, cover, settings)
               + open_twist_rad_nm(full, cover, opened, settings))
    return RootStiffness(1.0 / bent, 1.0 / twisted, cone_m)


def as_free_boom_m(stiffness: RootStiffness, tube: TubeStock, settings: FabricationSettings) -> tuple[float, float]:
    """The length of free boom that gives as much, bent by a moment and twisted."""
    ei = settings.carbon_modulus_pa * tube.second_moment_m4
    gj = settings.carbon_shear_modulus_pa * 2.0 * tube.second_moment_m4
    return ei / stiffness.bending_nm_rad, gj / stiffness.twist_nm_rad




def tap_hz(root: RootStiffness, tube: TubeStock, behind: Sequence[tuple[float, float]],
           settings: FabricationSettings) -> float:
    """How often the boom swings in a second when its end is tapped, `behind` = (kg, x) of what it carries: each mass
    alone on the boom and its root, their squared periods added (Dunkerley's rule, which comes out a little low)."""
    bend = settings.carbon_modulus_pa * tube.second_moment_m4
    squares = sum(kg * ((x - root.at_m) ** 3 / (3.0 * bend) + (x - root.at_m) ** 2 / root.bending_nm_rad)
                  for kg, x in behind if x > root.at_m)
    return 1.0 / (math.tau * math.sqrt(squares)) if squares > 0.0 else math.inf
