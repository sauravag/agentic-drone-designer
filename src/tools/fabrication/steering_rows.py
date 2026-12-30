"""The nose wheel's steering servo's mount behind the firewall under its real loads (SI; task 17d step 3), the safety
factor in each row.

The stall at full turn: the horn and the leg's arm are the same length and parallel (`nose_gear.STEERING_BASIS`), the
rod across the pod, so its force is the servo's torque over the horn's lever at STEER_DEG, across the pod, at the horn,
`below_m` under the ears' upper face. Both ways:
- outward, the servo's body bears on the stop NV-2, the bearing rising from nothing at the ears to most at the stop's
  foot (as the old shelf's servo on the firewall, BEARING_SHARE); the ears take what is left, and the torque's couple
  across their holes;
- inward, only the ears hold it: on their screws' shanks, and the couple about the pod's axis pivots each ear about its
  plate's far edge, pulling its screw out of NV-1 (the thread's cylinder sheared in the plywood) and bending NV-1's pad
  under it; NV-1 and the stop, glued to the cheek, take the whole couple across the stop's glued top face.
The leg's block, cut away at the arm's height for the arm's swing and the rod (`nose_leg_parts.POCKET_M`), carries the
bushings' push between them through what is left of its section there, in shear, against cast nylon (NYLON_SHEAR_PA).
The steering servo's and the steering pin's own rows (`nose_checks._leg_checks`) stand at the servo's torque: the
linkage turns the leg as the servo does."""

import math
from typing import Final

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.nose_gear import ARM_M, HORN_UNDER_M, ROD_LONG_M, NoseLeg
from src.tools.aero_cad.servo_record import SG92R
from src.tools.fabrication.load_case_basis import PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.nose_leg_parts import STEER_DEG, leg_solids
from src.tools.fabrication.nose_leg_strength import ROD_AT_M, STEEL_E_PA, LegSpring
from src.tools.fabrication.nose_mount import FAMILY, SHELF, STOP_LABELS, TRAY_MARGIN_M, TRAY_SPARE_M
from src.tools.fabrication.side_plate_tabs import TabCheck, ply_glue_pa
from src.tools.fabrication.steering_room import ROD_M
from src.tools.fabrication.wood_basis import BIRCH_FLAT_CRUSH_PA

BEARING_SHARE: Final[float] = 2.0 / 3.0  # the triangle's resultant, from the ears
NYLON_SHEAR_PA: Final[float] = 69e6
NYLON_SHEAR_BASIS: Final[str] = (
    "cast nylon 6 in shear, ASTM D732: 10,000 to 11,000 psi for Cast Nylons Ltd's NYCAST 6PA (69 to 76 MPa), 76 MPa for "
    "Mitsubishi's Nylatron MC 907, by a search of their data sheets on 2026-12-30; the lowest is taken, dry as tested")
SLAB_M: Final[float] = 1e-4  # the slab the block's section is read in
OUT: Final[str] = "the steering servo stalled at full turn, its rod pushing the horn outward (the body on the stop)"
IN: Final[str] = "the steering servo stalled at full turn, its rod pulling the horn inward (the ears holding)"


def rod_force_n() -> float:
    """The rod's force at a stall at full turn: the torque over the horn's lever there."""
    return SG92R.torque_nm / (ROD_AT_M * math.cos(math.radians(STEER_DEG)))


def below_m() -> float:
    """The horn below the ears' upper face, where NV-1 lies."""
    return HORN_UNDER_M + SG92R.high_m - SG92R.ears_up_m


def _stop_high_m() -> float:
    return SG92R.high_m - SG92R.ears_up_m


def _mount_rows(settings: FabricationSettings) -> list[TabCheck]:
    sf, sheet = settings.safety_factor, settings.sheet_for(FAMILY).thickness_m
    force, couple_nm = rod_force_n(), rod_force_n() * below_m()
    held = SG92R.torque_nm / SG92R.holes_apart_m  # each screw, the torque's couple across the holes
    bearing = force * below_m() / (BEARING_SHARE * _stop_high_m())
    screw = SG92R.screw_m * sheet
    pull = couple_nm / (0.5 * SG92R.ear_width_m) / 2.0
    pad_m = SG92R.ear_m + TRAY_MARGIN_M - TRAY_SPARE_M  # NV-1 beside the notch, under one ear
    tray_m = SG92R.over_ears_m + 2.0 * TRAY_MARGIN_M
    stop_w = len(STOP_LABELS) * sheet
    glued = 6.0 * couple_nm / (SG92R.long_m * stop_w**2) + force / (tray_m * sheet)
    out_q, in_q = 0.5 * abs(bearing - force) + held, 0.5 * force + held
    shanks = f"the steering servo's ear screws in {SHELF}, on their shanks"
    return [
        TabCheck(f"the stop {STOP_LABELS[0][:4]} crushed by the servo's body",
                 sf * 2.0 * bearing / (SG92R.long_m * _stop_high_m()) / BIRCH_FLAT_CRUSH_PA, OUT, bearing),
        TabCheck(shanks, sf * out_q / screw / settings.ply_bearing_allow_pa, OUT, out_q),
        TabCheck(shanks, sf * in_q / screw / settings.ply_bearing_allow_pa, IN, in_q),
        TabCheck(f"the steering servo's ear screws pulled out of {SHELF}",
                 sf * pull / (math.pi * SG92R.screw_m * sheet) / settings.ply_shear_allow_pa, IN, pull),
        TabCheck(f"{SHELF} bent under the servo's ear", sf * 6.0 * 0.5 * couple_nm / (pad_m * sheet**2)
                 / PLY_TENSILE_ALLOW_PA, IN, 0.5 * couple_nm),
        TabCheck(f"the glue of {SHELF} and {STOP_LABELS[0][:4]} to the cheek", sf * glued / ply_glue_pa(settings), IN,
                 force),
        TabCheck(f"{SHELF} bent where it meets the stop and the cheek",
                 sf * 6.0 * couple_nm / (tray_m * sheet**2) / PLY_TENSILE_ALLOW_PA, IN, couple_nm)]


def block_section_m2(leg: NoseLeg, spring: LegSpring, wire_m: float) -> float:
    """The leg's block's section at the middle of the arm's height, as cut."""
    block = leg_solids(leg, spring, wire_m)["block"]
    box = block.bounding_box()
    z = leg.foot_m + 0.5 * sum(ARM_M)
    slab = bd.Location((0.5 * (box.min.X + box.max.X), 0.5 * (box.min.Y + box.max.Y), z)) * bd.Box(
        box.size.X + 0.01, box.size.Y + 0.01, SLAB_M)
    common = block.intersect(slab)
    pieces = list(common) if isinstance(common, bd.ShapeList) else [common]
    return sum(piece.volume for piece in pieces if piece is not None) / SLAB_M


def steering_rows(leg: NoseLeg, spring: LegSpring, wire_m: float, bushing_n: float, case: str,
                  settings: FabricationSettings) -> list[TabCheck]:
    """Every row of the steering servo's mount; `bushing_n`: the most a bushing pushes on the block, in `case`."""
    area = block_section_m2(leg, spring, wire_m)
    block = TabCheck("the nose leg's block beside the steering rod's slot, in shear",
                     settings.safety_factor * bushing_n / area / NYLON_SHEAR_PA, case, bushing_n)
    return [*_mount_rows(settings), block, _rod_row(settings)]


def _rod_row(settings: FabricationSettings) -> TabCheck:
    """The steering rod, music wire (`nose_extras`), pinned at its clevises ROD_LONG_M apart, pushed at the stall:
    Euler's load, pi^2 E I / L^2."""
    second = math.pi * ROD_M**4 / 64.0
    critical = math.pi**2 * STEEL_E_PA * second / ROD_LONG_M**2
    return TabCheck("the steering rod buckled", settings.safety_factor * rod_force_n() / critical, OUT, rod_force_n())
