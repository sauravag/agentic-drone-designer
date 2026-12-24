"""Boom tubes, boom clamps and motor mount plates for the laser-cut kit (frame convention: see `kit.py`).

- Boom tubes: the tail boom `TB-1` is the design's own tube or R13's (`tail_boom_tube`) where the layout puts it.
  Each lift boom is the smallest stock tube that carries one lift motor's thrust at its farthest hub from the clamp
  (R21). `LB-R` / `LB-L` keep their layout x, y and length; its top sits one plate thickness under the rotor hub plane
  (the layout boom's top), so the motor plates carry the motors at the layout height. Where the spar member is too low
  for that (the clamp needs a MIN_WEB_M web between the two tubes), the boom drops further and the motor plates sit
  under the hub plane by the difference.
- Boom clamps `BC-R1`/`BC-R2` (`BC-L…` mirrored), quadplane only: a laminated pair of 3 mm plates in the boom's
  yz-plane at the spar's x, BC-x1 just ahead of the spar axis and BC-x2 just aft of it (local X -> y, local Y -> z,
  extruded aft like a former). Each plate rings the boom tube (hole = boom OD + fit clearance) and its top edge is the
  saddle the spar member bears on: the member's underside ((OD + clearance) / 2 below its axis, stretched for the
  axis' slope) along the spar axis incl. dihedral. The boom axis sits MIN_WEB_M + hole radius below the lowest point
  of that saddle or lower (above): the plate keeps at least a MIN_WEB_M web between the two tubes and grows taller
  when the boom sits lower. A plate side that would reach a wing rib
  stops one rib-sheet thickness clear of it; the boom hole must still keep MIN_WEB_M there.
- Motor plates `MP-1…4`: discs on top of each lift boom under every rotor hub, with a centre mark hole and a slotted
  cross for 16 / 19 / 25 mm bolt circles; they sit under the motor (`vtol_motor_k` when given).
- V-tail root block `VR-1` (a mirrored tail surface with dihedral): one 3 mm clamp plate in the yz-plane, threaded on
  the tail boom (hole = boom OD + fit clearance), centred chordwise on where the panel spars meet it. Its two upper
  edges are the faces at +-G, square to each panel's span direction at `panel_start_m` from the boom axis. Joint:
  each panel's root rib (a 3 mm rib) is glued flat against one face, and the panel spar, threaded through the root
  rib's hole, butts end-on against the 3 mm face edge; the block carries the spar in compression and through the
  glued rib, it does not grip the spar in a socket.
  Below the faces it keeps CLAMP_CHEEK_M of material beside and under the boom hole, and wide enough that each face
  carries its spar's end (radius + MIN_WEB_M beyond it).
"""

import math
from dataclasses import dataclass, replace
from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME, AircraftLayout, Boom, PlacedTailSurface
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication.formers import station_location
from src.tools.fabrication.fuselage_parts import socket_axis_m
from src.tools.fabrication.kit import KitPart, TubePart, TubeRole
from src.tools.fabrication.rib_outline import Hole, camber_point, circle_face, drill, keeps_web, largest_face, rect_face
from src.tools.fabrication.tubes import (
    FIT_EPS_M, MIN_WEB_M, KitUnavailable, SparPlan, lift_boom_candidates, lift_boom_refusal, tail_boom_tube,
)
from src.tools.fabrication.tail_parts import TailSpars, has_root_block, panel_start_m
from src.tools.fabrication.wing_parts import (RibKeepOut, clear_rib_stations, panel_rib_stations, spar_hole_m,
                                              wing_rib_stations)

CLAMP_LABELS: Final[tuple[str, ...]] = ("BC-R1", "BC-R2", "BC-L1", "BC-L2")
ROOT_BLOCK_LABEL: Final[str] = "VR-1"
CLAMP_CHEEK_M: Final[float] = 0.005  # plate material beside and below the boom hole
MOTOR_CENTRE_HOLE_M: Final[float] = 0.003  # centre mark hole
MOTOR_BOLT_CIRCLES_M: Final[tuple[float, ...]] = (0.016, 0.019, 0.025)  # common motor bolt patterns
MOTOR_SLOT_WIDTH_M: Final[float] = 0.0032  # M3 clearance
MOTOR_SLOT_ANGLES_DEG: Final[tuple[float, ...]] = (45.0, 135.0, 225.0, 315.0)  # a cross, diagonal to the boom
LIFT_MOTOR_PREFIX: Final[str] = "vtol_motor_"
X_AXIS: Final[tuple[float, float, float]] = (1.0, 0.0, 0.0)
WEB_EPS_M: Final[float] = 1e-12
RIGHT: Final[int] = 1
LEFT: Final[int] = -1


@dataclass(frozen=True)
class _Clamp:
    """One side's clamp geometry, in |y| (outboard positive) and aircraft z."""

    side: int
    x_m: float  # spar axis x at the boom: BC-x1 ends here, BC-x2 starts here
    y_span_m: tuple[float, float]  # plate |y| range
    seat_z_m: tuple[float, float]  # saddle (top edge) z at each end of the span
    bottom_z_m: float
    boom: Hole  # (|y|, z, hole diameter)


# ------------------------------------------------------------------------------------- motor plates ---
def motor_plate_diameter_m(motor_diameter_m: float) -> float:
    """Room for the motor's base and for the outer end of the bolt slots, each with a MIN_WEB_M rim."""
    slots = max(MOTOR_BOLT_CIRCLES_M) + MOTOR_SLOT_WIDTH_M + 2.0 * MIN_WEB_M
    return max(motor_diameter_m + 2.0 * MIN_WEB_M, slots)


def _slot(angle_deg: float) -> bd.Face:
    """Stadium from the smallest to the largest bolt circle along `angle_deg`."""
    r0, r1 = min(MOTOR_BOLT_CIRCLES_M) / 2.0, max(MOTOR_BOLT_CIRCLES_M) / 2.0
    half = MOTOR_SLOT_WIDTH_M / 2.0
    ends = [circle_face(Hole(r, 0.0, MOTOR_SLOT_WIDTH_M)) for r in (r0, r1)]
    stadium = largest_face(rect_face(r0, -half, r1, half).fuse(*ends).clean())
    return stadium.rotate(bd.Axis.Z, angle_deg)


def motor_plate_outline(diameter_m: float) -> bd.Face:
    """Disc centred on the local origin: centre mark hole plus a slotted cross for every bolt circle."""
    disc = circle_face(Hole(0.0, 0.0, diameter_m))
    cutters = [circle_face(Hole(0.0, 0.0, MOTOR_CENTRE_HOLE_M)), *(_slot(a) for a in MOTOR_SLOT_ANGLES_DEG)]
    return largest_face(disc.cut(*cutters))


def _lift_motor_diameter_m(components: Sequence[PlacedComponent], index: int) -> float:
    motor = next((c for c in components if c.name == f"{LIFT_MOTOR_PREFIX}{index}"), None)
    return 0.0 if motor is None else motor.size_m[0]


def _motor_plates(layout: AircraftLayout, boom_z: dict[int, float], boom_od: dict[int, float],
                  components: Sequence[PlacedComponent], settings: FabricationSettings) -> list[KitPart]:
    """`MP-k` on top of its boom under rotor hub k (hub z is the motor's underside)."""
    t, plates = settings.sheet_for("plate").thickness_m, []
    for k, (x, y, z_hub) in enumerate(layout.rotor_positions, start=1):
        side = RIGHT if y > 0 else LEFT
        if side not in boom_z:
            raise KitUnavailable(f"MP-{k}: rotor hub at y = {y:.3f} m has no lift boom under it")
        top = boom_z[side] + boom_od[side] / 2.0
        if top + t > z_hub + FIT_EPS_M:  # equal by construction when the spar doesn't force the boom down
            raise KitUnavailable(f"MP-{k}: the motor plate on the lowered boom would reach into the lift motor")
        outline = motor_plate_outline(motor_plate_diameter_m(_lift_motor_diameter_m(components, k - 1)))
        plates.append(KitPart(f"MP-{k}", "plate", outline, bd.Location((x, y, top))))
    return plates


# ------------------------------------------------------------------------------------------ clamps ---
def _rib_bands(spar: SparPlan, layout: AircraftLayout, settings: FabricationSettings,
               prefix: str) -> list[tuple[str, float, float]]:
    """(label, |y| from, |y| to) of each rib slab of one panel: centred on its station, the root doubler outboard."""
    t_rib, t_root = settings.sheet_for("rib").thickness_m, settings.sheet_for("doubler").thickness_m
    bands = []
    for i, y in enumerate(wing_rib_stations(spar, layout.wing.semi_span_m)):
        lo, hi = (y, y + t_root) if i == 0 else (y - t_rib / 2.0, y + t_rib / 2.0)
        bands.append((f"{prefix}{i + 1:02d}", lo, hi))
    return bands


def _clear_of_ribs(label: str, y_boom: float, span: tuple[float, float], tube_od_m: float,
                   spar: SparPlan, layout: AircraftLayout, settings: FabricationSettings) -> tuple[float, float]:
    """Plate span trimmed one rib-sheet thickness clear of every rib slab it would reach."""
    gap, (lo, hi) = settings.sheet_for("rib").thickness_m, span
    prefix = "WR-" if label.startswith("BC-R") else "WL-"
    for rib, r0, r1 in _rib_bands(spar, layout, settings, prefix):
        if r0 < y_boom + tube_od_m / 2.0 and r1 > y_boom - tube_od_m / 2.0:
            raise KitUnavailable(f"the lift boom at {label} runs through rib {rib}")
        if r0 >= y_boom:
            hi = min(hi, r0 - gap)
        else:
            lo = max(lo, r1 + gap)
    return lo, hi


def _seat_z(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings,
            span: tuple[float, float], y_boom: float) -> tuple[float, float]:
    """Spar member underside at both ends of the span: the largest member over it, (OD + clearance) / 2 below the
    axis, stretched by the axis' slope (dihedral and camber growth) so it clears the member everywhere."""
    radius = max(spar_hole_m(spar, y, settings) for y in (*span, y_boom)) / 2.0
    z0, z1 = (socket_axis_m(layout, y)[1] for y in span)
    stretch = math.hypot(1.0, (z1 - z0) / (span[1] - span[0]))
    return z0 - radius * stretch, z1 - radius * stretch


def _hole_d(tube: TubeStock, settings: FabricationSettings) -> float:
    return tube.od_m + settings.fit_clearance_m


def _clamp_keep_out(y_boom: float, tube: TubeStock, settings: FabricationSettings) -> RibKeepOut:
    """Where a regular rib centre would leave the clamp less than MIN_WEB_M beside the boom hole (the BC-R1 check):
    hole half-width + web + the rib-sheet gap `_clear_of_ribs` keeps + half the rib slab."""
    t_rib = settings.sheet_for("rib").thickness_m
    return RibKeepOut(y_boom, _hole_d(tube, settings) / 2.0 + MIN_WEB_M + t_rib + t_rib / 2.0)


def lift_boom_keep_out(layout: AircraftLayout, settings: FabricationSettings, lift_thrust_n: Optional[float],
                       spar: SparPlan) -> tuple[RibKeepOut, ...]:
    """One keep-out zone per lift boom (none for a fixed-wing layout), from the tube `lift_boom_choice` picks for it
    on `spar` (K-36, ruling L-3)."""
    thrust = _lift_thrust_n(layout, lift_thrust_n)
    return tuple(_clamp_keep_out(abs(b.y_m), lift_boom_choice(b, layout, thrust, spar, settings), settings)
                 for b in layout.vtol_booms)


def _ribs_clear_of(spar: SparPlan, layout: AircraftLayout, keep_out: Sequence[RibKeepOut]) -> SparPlan:
    """`spar` with its wing ribs at the nominal pitch moved clear of `keep_out` (as `build_kit.stiffened_spar_plan`
    places them); a wing with only its root rib (EPP, spec 6.5) has none to move."""
    semi = layout.wing.semi_span_m
    if len(wing_rib_stations(spar, semi)) <= 1:
        return spar
    nominal = panel_rib_stations(spar.joint_y_m, semi)
    return replace(spar, rib_stations_m=clear_rib_stations(nominal, keep_out, semi))


def _clamp(boom: Boom, tube: TubeStock, layout: AircraftLayout, spar: SparPlan,
           settings: FabricationSettings) -> _Clamp:
    side, y_boom = (RIGHT if boom.y_m > 0 else LEFT), abs(boom.y_m)
    label = f"BC-{'R' if side == RIGHT else 'L'}1"
    od = tube.od_m
    hole_d = _hole_d(tube, settings)
    reach = hole_d / 2.0 + CLAMP_CHEEK_M
    span = _clear_of_ribs(label, y_boom, (y_boom - reach, y_boom + reach), od, spar, layout, settings)
    if min(y_boom - span[0], span[1] - y_boom) - hole_d / 2.0 < MIN_WEB_M - WEB_EPS_M:
        raise KitUnavailable(f"{label}: a wing rib leaves less than {MIN_WEB_M * 1e3:.0f} mm beside the boom hole")
    seat = _seat_z(layout, spar, settings, span, y_boom)
    under_hub = boom.z_m + boom.diameter_m / 2.0 - settings.sheet_for("plate").thickness_m - od / 2.0
    boom_z = min(under_hub, min(seat) - MIN_WEB_M - hole_d / 2.0)
    return _Clamp(side, socket_axis_m(layout, y_boom)[0], span, seat,
                  boom_z - hole_d / 2.0 - CLAMP_CHEEK_M, Hole(y_boom, boom_z, hole_d))


def _clamp_outline(clamp: _Clamp, label: str) -> bd.Face:
    """Local X = aircraft y (signed), local Y = z: bottom edge, saddle top edge, boom hole."""
    s = clamp.side
    (y0, z0), (y1, z1) = sorted(zip((s * y for y in clamp.y_span_m), clamp.seat_z_m))
    corners = [(y0, clamp.bottom_z_m, 0.0), (y1, clamp.bottom_z_m, 0.0), (y1, z1, 0.0), (y0, z0, 0.0)]
    plain = bd.Face(bd.Wire.make_polygon(corners, close=True))
    hole = Hole(s * clamp.boom.x_m, clamp.boom.y_m, clamp.boom.diameter_m)
    if not keeps_web(plain, hole, []):
        raise KitUnavailable(f"{label}: no {MIN_WEB_M * 1e3:.0f} mm web round the boom hole")
    return drill(plain, (hole,), label)


def _clamp_plates(clamp: _Clamp, settings: FabricationSettings) -> list[KitPart]:
    t, name = settings.sheet_for("clamp").thickness_m, "R" if clamp.side == RIGHT else "L"
    outline = _clamp_outline(clamp, f"BC-{name}1")
    return [KitPart(f"BC-{name}1", "clamp", outline, station_location(clamp.x_m - t)),
            KitPart(f"BC-{name}2", "clamp", outline, station_location(clamp.x_m))]


# -------------------------------------------------------------------------------------- V-tail root ---
def _root_block_outline(layout: AircraftLayout, surface: PlacedTailSurface, spar: TubeStock, hole_d_m: float,
                        settings: FabricationSettings) -> bd.Face:
    """Local X = aircraft y, local Y = z: the faces p . (+-cos G, sin G) = face from the root point (0, z_root), the
    sides and bottom CLAMP_CHEEK_M round the boom hole (sides wide enough to carry each spar end), the boom hole."""
    boom, plan = layout.tail_boom, surface.planform
    g, face = math.radians(plan.dihedral_deg), panel_start_m(layout, surface, settings)
    half_spar = (spar.od_m + settings.fit_clearance_m) / 2.0
    side = max(hole_d_m / 2.0 + CLAMP_CHEEK_M, face * math.cos(g) + (half_spar + MIN_WEB_M) * math.sin(g))
    bottom = boom.z_m - hole_d_m / 2.0 - CLAMP_CHEEK_M
    apex = plan.z_root_m + face / math.sin(g)
    shoulder = plan.z_root_m + (face - side * math.cos(g)) / math.sin(g)
    if shoulder <= bottom:
        raise KitUnavailable(f"{ROOT_BLOCK_LABEL}: the V-tail faces at {plan.dihedral_deg:.1f} deg leave no room "
                             f"for the boom clamp")
    corners = [(0.0, apex, 0.0), (side, shoulder, 0.0), (side, bottom, 0.0), (-side, bottom, 0.0),
               (-side, shoulder, 0.0)]
    plain = bd.Face(bd.Wire.make_polygon(corners, close=True))
    hole = Hole(0.0, boom.z_m, hole_d_m)  # a centre boom (`tail_root_blocks`)
    if not keeps_web(plain, hole, []):
        raise KitUnavailable(f"{ROOT_BLOCK_LABEL}: no {MIN_WEB_M * 1e3:.0f} mm web round the boom hole")
    return drill(plain, (hole,), ROOT_BLOCK_LABEL)


def tail_root_blocks(layout: AircraftLayout, spars: TailSpars, settings: FabricationSettings) -> tuple[KitPart, ...]:
    """`VR-1` for a V-tail (none for a horizontal tail and fin): a clamp plate whose faces the root ribs are glued
    to and the panel spars butt against (module docstring)."""
    surfaces = [t for t in layout.tail_surfaces if has_root_block(t)]
    if not surfaces:
        return ()
    if len(surfaces) > 1 or layout.tail_boom is None:
        raise KitUnavailable(f"{ROOT_BLOCK_LABEL}: the kit has a root block for one V-tail on a centre boom only")
    surface, boom = surfaces[0], layout.tail_boom
    plan, t = surface.planform, settings.sheet_for("clamp").thickness_m
    hole_d = _hole_d(tail_boom_tube(boom, settings), settings)
    start = panel_start_m(layout, surface, settings)
    spar_x = plan.x_le_at(start) + camber_point(load_airfoil(TAIL_AIRFOIL_NAME), plan.chord_at(start),
                                             SPAR_CHORD_STATION)[0]
    if not (boom.x_start_m <= spar_x - t / 2.0 and spar_x + t / 2.0 <= boom.x_end_m):
        raise KitUnavailable(f"{ROOT_BLOCK_LABEL}: the V-tail root at x = {spar_x:.3f} m is off the tail boom")
    outline = _root_block_outline(layout, surface, spars[surface.name], hole_d, settings)
    return (KitPart(ROOT_BLOCK_LABEL, "clamp", outline, station_location(spar_x - t / 2.0)),)


# ------------------------------------------------------------------------------------------- tubes ---
def _tube(label: str, role: TubeRole, tube: TubeStock, boom: Boom, z_m: float) -> TubePart:
    return TubePart(label, role, tube, boom.length_m, (boom.x_start_m, boom.y_m, z_m), X_AXIS)


def _tail_tubes(layout: AircraftLayout, settings: FabricationSettings) -> list[TubePart]:
    boom: Optional[Boom] = layout.tail_boom
    return [] if boom is None else [_tube("TB-1", "tail_boom", tail_boom_tube(boom, settings), boom, boom.z_m)]


def _lift_arm_m(boom: Boom, layout: AircraftLayout) -> float:
    """R21 arm: from the clamp (the spar axis) to the hub on this boom farthest from it."""
    clamp_x = socket_axis_m(layout, abs(boom.y_m))[0]
    hubs = [x for x, y, _ in layout.rotor_positions if (y > 0) == (boom.y_m > 0)]
    return max((abs(x - clamp_x) for x in hubs), default=0.0)


def lift_boom_choice(boom: Boom, layout: AircraftLayout, thrust_n: float, spar: SparPlan,
                     settings: FabricationSettings) -> TubeStock:
    """K-36, ruling L-3: the first of `lift_boom_candidates` (R21/R22, lightest first) whose clamp can be cut against
    the wing ribs moved clear of that tube's own keep-out (`_ribs_clear_of`). None: `lift_boom_refusal` when no tube
    passes R21/R22, else the clamp refusal of the tube the OD-first pick took (the smallest, then lightest).
    The keep-out puts the candidate at every boom: the layout places lift booms in mirrored pairs (same |y|, diameter
    and hub arms), so both sides choose the same tube and one panel's ribs serve both (review M7, pinned by
    tests/test_root_choice.py)."""
    arm = _lift_arm_m(boom, layout)
    candidates = lift_boom_candidates(thrust_n, arm, boom.diameter_m, settings)
    if not candidates:
        raise lift_boom_refusal(thrust_n, arm, boom.diameter_m, settings)
    refusals: list[KitUnavailable] = []
    for tube in candidates:
        keep_out = tuple(_clamp_keep_out(abs(b.y_m), tube, settings) for b in layout.vtol_booms)
        try:
            _clamp(boom, tube, layout, _ribs_clear_of(spar, layout, keep_out), settings)
        except KitUnavailable as exc:
            refusals.append(exc)
            continue
        return tube
    od_first = min(range(len(candidates)), key=lambda k: (candidates[k].od_m, candidates[k].area_m2))
    raise refusals[od_first]


def _lift_thrust_n(layout: AircraftLayout, lift_thrust_n: Optional[float]) -> float:
    """The thrust per lift motor that sizes the lift booms (R21): required, and positive (D19), when there are any;
    0 for a fixed-wing layout, which has none."""
    if not layout.vtol_booms:
        return 0.0
    if lift_thrust_n is None or lift_thrust_n <= 0.0:
        raise ValueError(f"lift_thrust_n must be a positive thrust per lift motor to size the lift booms (R21), "
                         f"got {lift_thrust_n}")
    return lift_thrust_n


def boom_parts(
    layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings,
    components: Sequence[PlacedComponent] = (), lift_thrust_n: Optional[float] = None,
) -> tuple[tuple[KitPart, ...], tuple[TubePart, ...]]:
    """Clamp plates `BC-…`, motor plates `MP-1…4` and tubes (`TB-1`, `LB-R`, `LB-L`).

    Fixed-wing layouts get only the tail-boom tube (R13). Lift booms are strength-sized (R21) from
    `lift_thrust_n` (thrust per lift motor), which a layout with lift booms must supply. `components` (optional)
    supplies the lift motors (`vtol_motor_k`), whose diameter sizes the motor plates.
    """
    thrust = _lift_thrust_n(layout, lift_thrust_n)
    tubes, parts = _tail_tubes(layout, settings), []
    boom_z: dict[int, float] = {}
    boom_od: dict[int, float] = {}
    for boom in layout.vtol_booms:
        stock = lift_boom_choice(boom, layout, thrust, spar, settings)
        clamp = _clamp(boom, stock, layout, spar, settings)
        boom_z[clamp.side], boom_od[clamp.side] = clamp.boom.y_m, stock.od_m
        parts += _clamp_plates(clamp, settings)
        tubes.append(_tube(f"LB-{'R' if clamp.side == RIGHT else 'L'}", "lift_boom", stock, boom, clamp.boom.y_m))
    if layout.vtol_booms:
        parts += _motor_plates(layout, boom_z, boom_od, components, settings)
    return tuple(parts), tuple(tubes)
