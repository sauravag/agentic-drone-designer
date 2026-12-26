"""The limit loads on a flat pod's tail boom where the tail cone's mount holds it (SI, aircraft frame), from the sized
design and the kit's own masses (`boom_end` checks the mounts with them).

- **The tail's greatest load:** its lift in pitch and in yaw together with its full twist, as the boom's own strength
  check has them (`tail_boom`); with it everything behind the mount at the limit load factor, a motor's full thrust, its
  torque and its turning moment, all pushing the same way.
- **The nose slapping down:** the spring of the nose wheel's leg pushes with its peak (`nose_loads`), so the aircraft
  turns about its middle and throws the tail down.
- **A landing on the main wheels:** at the least load factor of 14 CFR 23.473, because the kit knows no spring there.

In a landing each mass counts with the size of its own acceleration and its weight on top, whichever way they point: on
the safe side. A push along the wheels is left out: it turns the nose down, which takes something off.

**A tail strike.** The aircraft turns nose-up about its main wheels until something at the back touches (`tail_strike`):
the tail's ground point (`tail_contact`: on a runway aircraft its tail skid) or a pusher's propeller."""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import SERVO_KG
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication.load_case_basis import LANDING_LOAD_FACTOR_FLOOR
from src.tools.fabrication.nose_loads import MotorLoads, motor_loads, nose_loads
from src.tools.fabrication.tail_boom import tail_boom_loads, tail_boom_push_n, tail_panel_count
from src.tools.sizing.layouts import layout_spec
from src.tools.fabrication.tail_skid import SKID_LOAD_BASIS, TailSkid, tail_skid as skid_of
from src.tools.gear import LEG_GIVE_M, GearGeometry, GearInputs, PropellerDisc, landing_gear
from src.tools.tail_contact import tail_point_of
from src.units import G0

TAIL: Final[str] = "the tail's greatest load"
SLAP: Final[str] = "the nose slapping down"
MAIN_WHEELS: Final[str] = "a landing on the main wheels"
SKID: Final[str] = "a tail-first touch on the tail skid"
SKID_BASIS: Final[str] = SKID_LOAD_BASIS
STRIKE: Final[str] = "nose-up on the main wheels"
HANDLING_PUSH_N: Final[float] = 40.0
HANDLING_BASIS: Final[str] = (
    "stand-in, 2026-12-25: what a knock or a grip at the boom's end may come to on the ground and in transport, "
    "about 4 kg, as much as the whole aircraft weighs. No rule was found")
WIRES_KG_M: Final[float] = 0.09
SERVO_LEAD_KG_M: Final[float] = 0.02
UNBOOKED_BASIS: Final[str] = (
    "stand-in, 2026-12-24: what runs along the boom and the kit's own list leaves out. A servo at the tail for each of "
    "its control surfaces, 9 g as the one of the nose wheel (`nose_gear.SERVO_KG`), its lead at 19 g/m, and for a "
    "motor behind the tail the pair of 12 AWG wires that the wiring table gives g1_vtail, 86 g/m; both rounded up")


@dataclass(frozen=True)
class BoomCase:
    """What the boom does to its mounts, seen at the station of the tail cone's: a push across it, its bending moment
    there, its twist and a pull along it. All positive: every one can point either way."""

    name: str
    push_n: float
    moment_nm: float
    torque_nm: float = 0.0
    along_n: float = 0.0


@dataclass(frozen=True)
class TailStrike:
    """The nose-up angle on the main wheels at which the first thing behind them touches the ground, and what it is."""

    angle_deg: float
    what: str
    boom_angle_deg: float  # at which the end of the boom itself would
    bent_deg: float  # `angle_deg` in a landing whose main legs give `give_m`
    give_m: float = LEG_GIVE_M  # the main legs' give in the landing (`GearGeometry.main_give_m`)


def tail_servos(layout: AircraftLayout) -> list[tuple[float, float]]:
    """(kg, x) of the servos at the tail and of their leads (UNBOOKED_BASIS)."""
    boom, found = layout.tail_boom, []
    for surface in (() if boom is None else layout.tail_surfaces):
        servos, x = tail_panel_count(surface) if surface.dihedral_deg not in (0.0,) else 1, surface.planform.x_ac_m
        found += [(servos * SERVO_KG, x), (servos * SERVO_LEAD_KG_M * (x - boom.x_start_m), 0.5 * (x + boom.x_start_m))]
    return found


def _unbooked(layout: AircraftLayout) -> list[tuple[float, float]]:
    """(kg, x) of servos and wires (UNBOOKED_BASIS)."""
    boom = layout.tail_boom
    if boom is None or not layout.propeller.is_pusher:
        return tail_servos(layout)
    return [*tail_servos(layout), (WIRES_KG_M * boom.length_m, 0.5 * (boom.x_start_m + boom.x_end_m))]


def carried_behind(masses: Sequence[mp.MassItem], layout: AircraftLayout, at_m: float) -> list[tuple[float, float]]:
    """(kg, x) of everything the boom carries behind the station: what lies in the pod's own tail cone counts too, though
    its cover holds that."""
    held = [(item.mass_kg, item.cg_m[0]) for item in masses if item.mass_kg > 0.0] + _unbooked(layout)
    return [(kg, x) for kg, x in held if x > at_m]


def _inertial(name: str, masses: Sequence[tuple[float, float]], at_m: float, accel_ms2: Sequence[float]) -> BoomCase:
    pushes = [(kg * a, x - at_m) for (kg, x), a in zip(masses, accel_ms2)]
    return BoomCase(name, sum(n for n, _ in pushes), sum(n * arm for n, arm in pushes))


def _pusher(sizing: SizingOutput, layout: AircraftLayout,
            components: Sequence[PlacedComponent]) -> Optional[MotorLoads]:
    """A motor on the boom's end, by the rule for one in the nose (`nose_loads.motor_loads`), which asks for a tractor."""
    if not layout.propeller.is_pusher:
        return None
    as_tractor = dataclasses.replace(layout, propeller=dataclasses.replace(layout.propeller, is_pusher=False))
    return motor_loads(sizing, as_tractor, components)


def _tail_case(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
               masses: Sequence[tuple[float, float]], at_m: float, settings: FabricationSettings) -> BoomCase:
    boom = layout.tail_boom
    assert boom is not None
    moment, torque = tail_boom_loads(sizing, layout, settings)
    push = tail_boom_push_n(sizing, layout, settings)
    held = _inertial(TAIL, masses, at_m, [settings.n_limit * G0] * len(masses))
    motor = _pusher(sizing, layout, components)
    thrust, turn, gyro = (0.0, 0.0, 0.0) if motor is None else (motor.thrust_n, motor.torque_nm, motor.gyro_nm)
    return BoomCase(TAIL, push + held.push_n, moment - push * (at_m - boom.x_start_m) + held.moment_nm + gyro,
                    torque + turn, thrust)


def gear_of(sizing: SizingOutput, layout: AircraftLayout, x_cg_m: float,
            z_cg_m: Optional[float] = None) -> GearGeometry:
    """The landing gear on the pod the kit is built on, as `nose_loads` has it; `z_cg_m`: the packed CG's height."""
    prop = layout.propeller
    return landing_gear(GearInputs(sizing.launch_method, layout.pod, sizing.mean_chord_m, sizing.wingspan_m, x_cg_m,
                                   PropellerDisc(prop.x_m, prop.z_m, prop.diameter_m),
                                   tail_point_of(layout, sizing.launch_method),
                                   sizing.mtow_kg, z_cg_m))


def _landing_cases(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                   masses: Sequence[mp.MassItem], behind: Sequence[tuple[float, float]], at_m: float,
                   settings: FabricationSettings) -> list[BoomCase]:
    whole = mp.combine([item for item in masses if item.mass_kg > 0.0])
    x_cg, inertia = whole.cg_m[0], float(whole.inertia_kgm2[1][1])
    gear = gear_of(sizing, layout, x_cg, whole.cg_m[2])

    def case(name: str, up_n: float, x_push_m: float) -> BoomCase:
        accel = [abs(up_n / whole.mass_kg + up_n * (x_cg - x_push_m) * (x_cg - x) / inertia) + G0 for _, x in behind]
        return _inertial(name, behind, at_m, accel)
    mains = [c for c in gear.contacts if not c.steerable]
    found = [case(MAIN_WHEELS, LANDING_LOAD_FACTOR_FLOOR * whole.mass_kg * G0, mains[0].x_m)] if mains else []
    contact = skid_contact_of(sizing, layout)
    if gear.main_leaf is not None and contact is not None and layout.tail_boom is not None:  # SKID_BASIS
        skid = skid_of(whole.mass_kg, inertia, contact[0] - x_cg)
        down = layout.tail_boom.z_m - contact[1]  # the drag along the ground acts this far under the boom's axis
        found += [BoomCase(SKID, skid.push_n, skid.push_n * (contact[0] - at_m) + skid.along_n * down, 0.0,
                           skid.along_n)]
    if mains and layout.pod.has_blunt_nose:
        loads = nose_loads(sizing, layout, components, settings, masses)
        if loads.leg is not None and loads.spring is not None:
            found += [case(SLAP, loads.spring.peak_n, loads.leg.x_m)]
    return found


def skid_contact_of(sizing: SizingOutput, layout: AircraftLayout) -> Optional[tuple[float, float]]:
    """Where the tail skid touches (`tail_contact`); None on an aircraft that carries none."""
    point, end = tail_point_of(layout, sizing.launch_method), layout.boom_end_point
    return None if point is None or point == end else point


def skid_at(layout: AircraftLayout, masses: Sequence[mp.MassItem], give_m: float) -> TailSkid:
    """The tail skid of the packed runway aircraft `masses` with `give_m` of give (`tail_skid`), its lever to the
    skid's contact."""
    contact = tail_point_of(layout, "runway")
    assert contact is not None
    whole = mp.combine([item for item in masses if item.mass_kg > 0.0])
    return skid_of(whole.mass_kg, float(whole.inertia_kgm2[1][1]), contact[0] - whole.cg_m[0], give_m)


def boom_cases(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
               masses: Sequence[mp.MassItem], at_m: float, settings: FabricationSettings) -> tuple[BoomCase, ...]:
    """Every case, at the middle `at_m` of the tail cone's mount. `masses`: the kit's parts and what is packed in it."""
    behind = carried_behind(masses, layout, at_m)
    return (_tail_case(sizing, layout, components, behind, at_m, settings),
            *_landing_cases(sizing, layout, components, masses, behind, at_m, settings))


def tail_strike(sizing: SizingOutput, layout: AircraftLayout, masses: Sequence[mp.MassItem],
                boom_od_m: float) -> Optional[TailStrike]:
    """None without main wheels or a tail boom. The tail touches at its ground point (`tail_contact`): on a runway
    aircraft its skid; `boom_od_m`, the kit's tube, places the boom's end."""
    boom, prop = layout.tail_boom, layout.propeller
    whole = mp.combine([item for item in masses if item.mass_kg > 0.0])
    gear = gear_of(sizing, layout, whole.cg_m[0], whole.cg_m[2])
    main = next((c for c in gear.contacts if not c.steerable), None)
    if main is None or boom is None:
        return None
    end = ("the end of the tail boom", boom.x_end_m, boom.z_m - 0.5 * boom_od_m)
    skid = skid_contact_of(sizing, layout)
    points = [end] if skid is None else [("the tail skid", *skid)]
    points += [("the propeller", prop.x_m, prop.z_m - 0.5 * prop.diameter_m)] if prop.is_pusher else []

    def angles(give_m: float, near: Sequence[tuple[str, float, float]]) -> list[tuple[float, str]]:
        return [(math.degrees(math.atan2(z - main.z_m - give_m, x - main.x_m)), what) for what, x, z in near]
    sag = 0.0 if gear.main_leaf is None else gear.main_leaf.clear_sag_m  # CLEARANCE_G_BASIS
    standing = angles(sag, points)
    landing = points[:1] if layout_spec(sizing.airframe_layout).tail in ("v", "inverted_v") else points  # VTAIL_FOLDING
    return TailStrike(*min(standing), angles(sag, [end])[0][0], min(angles(gear.main_give_m, landing))[0],
                      gear.main_give_m)
