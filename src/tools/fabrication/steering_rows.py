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
from src.tools.fabrication.nose_leg_strength import NYLON_SHEAR_PA, ROD_AT_M, STEEL_E_PA, LegSpring  # noqa: F401
from src.tools.electrical.run_set import AVIONICS_RAIL_V
from src.tools.fabrication.nose_mount import (CAP_HIGH_M, CAP_LABELS, FAMILY, SHELF, STOP_LABELS, TRAY_MARGIN_M,
                                              TRAY_SHEETS, TRAY_SPARE_M)
from src.tools.fabrication.side_plate_tabs import TabCheck, ply_glue_pa
from src.tools.fabrication.steering_room import ROD_M
from src.tools.fabrication.wood_basis import BIRCH_FLAT_CRUSH_PA

BEARING_SHARE: Final[float] = 2.0 / 3.0  # the triangle's resultant, from the ears
NYLON_SHEAR_BASIS: Final[str] = (
    "cast nylon 6 in shear, ASTM D732: 10,000 to 11,000 psi for Cast Nylons Ltd's NYCAST 6PA (69 to 76 MPa), 76 MPa for "
    "Mitsubishi's Nylatron MC 907, by a search of their data sheets on 2026-12-30; the lowest is taken, dry as tested")
LOAD_BASIS: Final[str] = (
    "review-17d C1, the controller's ruling of 2026-12-31: what the servo loads the structure with is its highest "
    "sourced stall (`servo_record.SG92R.stall_high_nm`, 2.5 kg cm at 4.8 V), scaled to the servo rail the wiring gives "
    "it (`run_set.AVIONICS_RAIL_V`, 5.0 V; no stall at 5 or 6 V is sourced): a stated scaling, a DC motor's stall "
    "torque going with its voltage. What it can do (whether it turns the wheel) stays the lowest sourced")
SLAB_M: Final[float] = 1e-4  # the slab the block's section is read in
OUT: Final[str] = "the steering servo stalled at full turn, its rod pushing the horn outward (the body on the stop)"
IN: Final[str] = "the steering servo stalled at full turn, its rod pulling the horn inward (the ears holding)"


def rod_force_n() -> float:
    """The rod's force at a stall at full turn: the load torque over the horn's lever there."""
    return load_torque_nm() / (ROD_AT_M * math.cos(math.radians(STEER_DEG)))


def front_share() -> float:
    """The front ear screw's share of a force at the servo's shaft (review-17d M1): the shaft stands nearer it."""
    holes_middle = SG92R.long_m / 2.0  # from the body's front end; the holes about the body's middle
    from_front = SG92R.shaft_from_end_m - (holes_middle - 0.5 * SG92R.holes_apart_m)
    return 1.0 - from_front / SG92R.holes_apart_m


def below_m() -> float:
    """The horn below the ears' upper face, where NV-1 lies."""
    return HORN_UNDER_M + SG92R.high_m - SG92R.ears_up_m


def _stop_high_m() -> float:
    return SG92R.high_m - SG92R.ears_up_m


def _mount_rows(settings: FabricationSettings, packing_m: float = 0.0) -> list[TabCheck]:
    sf, sheet = settings.safety_factor, settings.sheet_for(FAMILY).thickness_m
    tray = TRAY_SHEETS * sheet  # NV-1 and NV-1b
    force, couple_nm, share = rod_force_n(), rod_force_n() * below_m(), front_share()
    held = load_torque_nm() / SG92R.holes_apart_m  # each screw, the torque's couple across the holes
    bearing = force * below_m() / (BEARING_SHARE * _stop_high_m())
    screw = SG92R.screw_m * tray
    pull = share * couple_nm / (0.5 * SG92R.ear_width_m)
    pad_m = SG92R.ear_m + TRAY_MARGIN_M - TRAY_SPARE_M  # NV-1 beside the notch, under one ear
    tray_m = SG92R.over_ears_m + 2.0 * TRAY_MARGIN_M
    stop_w = len(STOP_LABELS) * sheet
    held_n = couple_nm / (stop_w / 3.0)  # review-17d I4: the tray between stop and cap, two triangles over stop_w
    out_q, in_q = share * abs(bearing - force) + held, share * force + held
    shanks = f"the steering servo's front ear screw in {SHELF}, on its shank"
    packed = f"(the body on the stop, packed {packing_m * 1e3:.1f} mm)"
    out = OUT if packing_m <= TRAY_SPARE_M else OUT.replace("(the body on the stop)", packed)
    return [
        TabCheck(f"the stop {STOP_LABELS[0][:4]} crushed by the servo's body",
                 sf * 2.0 * bearing / (SG92R.long_m * _stop_high_m()) / BIRCH_FLAT_CRUSH_PA, out, bearing),
        TabCheck(shanks, sf * out_q / screw / settings.ply_bearing_allow_pa, out, out_q),
        TabCheck(shanks, sf * in_q / screw / settings.ply_bearing_allow_pa, IN, in_q),
        TabCheck(f"the steering servo's front ear screw pulled out of {SHELF}",
                 sf * pull / (math.pi * SG92R.screw_m * tray) / settings.ply_shear_allow_pa, IN, pull),
        TabCheck(f"{SHELF} bent under the servo's front ear", sf * 6.0 * share * couple_nm / (pad_m * tray**2)
                 / PLY_TENSILE_ALLOW_PA, IN, share * couple_nm),
        TabCheck(f"{SHELF} pressed on the stop {STOP_LABELS[0][:4]} and into the cap {CAP_LABELS[0][:4]}",
                 sf * 2.0 * held_n / (SG92R.long_m * stop_w) / BIRCH_FLAT_CRUSH_PA, IN, held_n),
        TabCheck(f"the glue of the cap {CAP_LABELS[0][:4]} to the cheek, in shear",
                 sf * held_n / (SG92R.long_m * CAP_HIGH_M) / ply_glue_pa(settings), IN, held_n),
        TabCheck(f"the glue of the stop {STOP_LABELS[0][:4]} to the cheek, in shear",
                 sf * held_n / (SG92R.long_m * _stop_high_m()) / ply_glue_pa(settings), IN, held_n),
        TabCheck(f"{SHELF} bent where it meets the stop and the cheek",
                 sf * 6.0 * couple_nm / (tray_m * tray**2) / PLY_TENSILE_ALLOW_PA, IN, couple_nm)]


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
                  settings: FabricationSettings, packing_m: float = 0.0) -> list[TabCheck]:
    """Every row of the steering servo's mount; `bushing_n`: the most a bushing pushes on the block, in `case`."""
    area = block_section_m2(leg, spring, wire_m)
    block = TabCheck("the nose leg's block beside the steering rod's slot, in shear",
                     settings.safety_factor * bushing_n / area / NYLON_SHEAR_PA, case, bushing_n)
    return [*_mount_rows(settings, packing_m), block, _rod_row(settings)]


def _rod_row(settings: FabricationSettings) -> TabCheck:
    """The steering rod, music wire (`nose_extras`), pinned at its clevises ROD_LONG_M apart, pushed at the stall:
    Euler's load, pi^2 E I / L^2."""
    second = math.pi * ROD_M**4 / 64.0
    critical = math.pi**2 * STEEL_E_PA * second / ROD_LONG_M**2
    return TabCheck("the steering rod buckled", settings.safety_factor * rod_force_n() / critical, OUT, rod_force_n())


def ear_screw_m(settings: FabricationSettings) -> float:
    """The least length of each ear screw (review-17d C1): through the ear and both sheets of the tray."""
    return SG92R.ear_thick_m + TRAY_SHEETS * settings.sheet_for(FAMILY).thickness_m

def load_torque_nm() -> float:
    """The most the servo can turn what holds it with (LOAD_BASIS): its highest sourced stall, scaled to the rail."""
    return SG92R.stall_high_nm * max(1.0, AVIONICS_RAIL_V / SG92R.stall_high_v)
