"""Discrete parts as placed solids: construction from the BOM, collision and skin-containment checks.

Arrangement (pod-and-boom): cruise motor at its propeller station (nose bulkhead for a tractor, tail-boom end for
a boom-end pusher); an internal payload on the axis, centred in the constant section (`placed.payload`: moved off
centre only to clear the fixed internal parts and keep one run free for the sliders), an external one in the chin
bay just aft of the nose (EO/IR turret, deliberately protruding); fuel tank centred on the neutral point, generator
directly aft of the tank, battery and avionics bay solved by the packer (the named avionics:
`src.tools.electrical.placement`). Lift motors sit on the VTOL booms. Booms are zero-mass obstacles (their mass is
in the airframe shell).
"""

import math
from dataclasses import replace
from typing import Final, Sequence

import build123d as bd

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.payload_mount import is_internal_mount, mount_of
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import CONSTANT_SECTION_FRACTION, AircraftLayout
from src.tools.aero_cad.placed import (  # noqa: F401  (re-exported: callers import these from here)
    COMPONENT_GAP_M,
    HAND_LAUNCH,
    NOSE_BAY_START_FRACTION,
    Kind,
    PlacedComponent,
    chin_payload,
    internal_payload_box,
    internal_payload_stations,
    internal_payload_x_m,
    overlap_volume_m3,
    payload,
)
from src.tools.clearances import (  # noqa: F401  (re-exported under their names here)
    MIN_WEB_M,
    FUEL_DENSITY_KG_M3,
    TANK_ULLAGE_FACTOR,
    SHELL_FIT_FRACTION as RADIAL_FIT_MARGIN,
    TANK_SECTION_FRACTION as TANK_DIAMETER_FRACTION,
)
from src.tools.electrical.placement import avionics_bay, battery_group
from src.tools.gear import nose_camera_on_wheels
from src.tools.sizing.mass_model import FUEL_SYSTEM_FRACTION, lift_unit_mass_kg
from src.tools.sizing.pod_contents import PodContents
from src.tools.sizing.pod_shape import PodSection, PodShape

COLLISION_VOLUME_TOL_M3: Final[float] = 1e-12
CONTAINMENT_TOL_FRACTION: Final[float] = 0.01  # of part volume allowed outside the OML (boolean noise)

# ------------------------------------------------------------------------------ geometry checks ---
def count_collisions(components: Sequence[PlacedComponent], obstacles: Sequence[PlacedComponent] = ()) -> int:
    """Overlapping pairs among components, and between components and structural obstacles
    (touching faces do not count)."""
    parts = [c.solid() for c in components]
    blocks = [o.solid() for o in obstacles]
    pairs = [(parts[i], parts[j]) for i in range(len(parts)) for j in range(i + 1, len(parts))]
    pairs += [(p, b) for p in parts for b in blocks]
    return sum(1 for a, b in pairs if overlap_volume_m3(a, b) > COLLISION_VOLUME_TOL_M3)


def containment_violations(components: Sequence[PlacedComponent], oml: bd.Shape) -> int:
    """Internal parts with more than CONTAINMENT_TOL_FRACTION of their volume outside the OML."""
    violations: int = 0
    for c in components:
        if not c.is_internal:
            continue
        solid = c.solid()
        if solid.volume - overlap_volume_m3(solid, oml) > CONTAINMENT_TOL_FRACTION * solid.volume:
            violations += 1
    return violations


# A pod sized by `required_fuselage_diameter_m` for exactly this part fits it with no slack: rounding must not refuse.
RADIAL_FIT_EPS_M: Final[float] = 1e-9


def fits_section(item: PlacedComponent, layout: AircraftLayout) -> bool:
    """The box sits in the pod's section scaled by RADIAL_FIT_MARGIN at both its ends (the pod profile is unimodal, so
    the smaller end section bounds it). A cylinder counts as the box around it."""
    _, width, height = item.size_m
    usable: PodSection = layout.pod.min_section(item.x_min, item.x_max).scaled(RADIAL_FIT_MARGIN)
    return usable.holds_box(item.center_m[1], item.center_m[2], width / 2, height / 2, RADIAL_FIT_EPS_M)


# --------------------------------------------------------------------------------------- parts ---
PROPELLER_HUB_M: Final[float] = 0.005  # stand-in: half a propeller's hub, on the front of the motor


COWL_LIP_M: Final[float] = 0.003
COWL_LIP_BASIS: Final[str] = (
    "stand-in, no source read; the builder checks the lip holds: the least soft foam the cowl keeps round its air, at "
    "its lip and round the motor's bore. It is the 3 mm that COWL_FRONT_M had over its stated 5 mm round a 40 mm "
    "spinner since it came (55067193, 2026-12-24) with no reason given")
# Half the cowl's opening, on its smaller side: half the 40 mm spinner (`nose_extras.SPINNER_M`), 5 mm of air
# (`nose_extras.RING_M`) and the foam lip.
COWL_FRONT_M: Final[float] = 0.020 + 0.005 + COWL_LIP_M
MOTOR_AHEAD_M: Final[float] = 0.005  # the motor's front, and the spinner's back, ahead of the cowl's opening
MOTOR_AHEAD_BASIS: Final[str] = (
    "stand-in, no source read: the gap drawn between the spinner's back and the cowl's front, so that the spinner "
    "goes on with the cowl's outline; it came with the blunt nose (55067193, 2026-12-24) with no reason given")
OPENING_TOL_M: Final[float] = 1e-7  # where the cowl opens, found by halving
# What sets how far back a motor in a blunt nose stands (`nose_motor_most_back_m`): BOX_ROOM_BASIS.
BOX_ROOM_M: Final[float] = 0.0144  # the motor's box's sides ahead of its two front plates, to the firewall
BOX_ROOM_BASIS: Final[str] = (
    "task 17d, 2026-12-30: 14.4 mm, the room the steering servo's shelf took on the firewall's front (its depth 12.2 "
    "mm, 0.2 mm round it and MIN_WEB_M of wood) until the servo moved behind the firewall. Nothing now asks for it: the "
    "motor's box is what stands there, MB-F and the plate MP-C ahead of its sides. Kept, so the motor does not move in "
    "that change; the slack, up to 14.4 mm the motor could stand further back before MB-F met the firewall, is said "
    "and not taken (a shorter box changes the motor's checks, the cowl and the balance)")


def _motor_group_kg(bom: SelectedBOM) -> float:
    esc_kg: float = bom.cruise_esc.mass_kg if bom.cruise_esc is not None else 0.0
    return bom.cruise_motor.mass_kg + bom.cruise_propeller.mass_kg + esc_kg


def cowl_opening_m(pod: PodShape) -> float:
    """Where a blunt nose's cowl opens for the air round the spinner: the station at which the pod's outline is
    COWL_FRONT_M from its axis on its smaller side (a round opening); the firewall's when it never is."""
    if _half_m(pod, pod.nose_length_m) < COWL_FRONT_M:
        return pod.nose_length_m
    low, high = 0.0, pod.nose_length_m  # the outline grows all the way to the firewall, width and height together
    while high - low > OPENING_TOL_M:
        middle = 0.5 * (low + high)
        low, high = (middle, high) if _half_m(pod, middle) < COWL_FRONT_M else (low, middle)
    return high


def _half_m(pod: PodShape, x_m: float) -> float:
    section = pod.section_at(x_m)
    return min(section.half_width_m, section.half_height_m)


def nose_motor_most_back_m(pod: PodShape) -> float:
    """The furthest back a motor in a blunt nose stands: its box's two front plates BOX_ROOM_M ahead of the firewall
    (BOX_ROOM_BASIS). The parts are placed with the default plate, as the packer places them."""
    return pod.nose_length_m - BOX_ROOM_M - 2.0 * DEFAULT_FABRICATION.sheet_for("plate").thickness_m


def _nose_motor_back_m(bom: SelectedBOM, layout: AircraftLayout) -> float:
    """The back of a motor in a blunt nose, on the plate of its box (`fabrication.nose_mount`): its front
    MOTOR_AHEAD_M ahead of where the cowl opens, so that its spinner goes on with the cowl's outline, and never so near
    the firewall that its box's front plates reach the steering servo's shelf (`fabrication.cowl_fit` refuses a motor
    that this leaves too far out)."""
    front: float = cowl_opening_m(layout.pod) - MOTOR_AHEAD_M
    return min(front + bom.cruise_motor.length_m, nose_motor_most_back_m(layout.pod))


def with_bom_propeller(layout: AircraftLayout, bom: SelectedBOM) -> AircraftLayout:
    """The layout with the BOM's propeller diameter on its station (a layout built without the BOM has 0 there), and on
    a blunt nose the propeller on the front of its motor."""
    station = replace(layout.propeller, diameter_m=bom.cruise_propeller.diameter_m)
    if layout.pod.has_blunt_nose and not station.is_pusher:
        station = replace(station, x_m=_nose_motor_back_m(bom, layout) - bom.cruise_motor.length_m - PROPELLER_HUB_M)
    return replace(layout, propeller=station)


def cruise_motor(bom: SelectedBOM, layout: AircraftLayout) -> PlacedComponent:
    """Cruise motor + propeller + ESC just ahead of the propeller station: a tractor's ahead of the nose bulkhead (x =
    0; on a blunt nose on its box ahead of the firewall), a boom-end pusher's between the boom end and the hub (the
    mount length leaves room for any catalog motor; a longer one runs into the boom and counts as a collision). A
    pre-matching bom.json has no ESC."""
    m = bom.cruise_motor
    station = layout.propeller
    if layout.pod.has_blunt_nose and not station.is_pusher:
        x_m = _nose_motor_back_m(bom, layout) - m.length_m / 2  # its speed controller: `nose_gear.nose_fittings`
        return PlacedComponent("cruise_motor", "cylinder", m.mass_kg + bom.cruise_propeller.mass_kg,
                               (m.length_m, m.diameter_m, m.diameter_m), (x_m, station.y_m, station.z_m), False)
    mass: float = _motor_group_kg(bom)
    aft_face: float = station.x_m if station.is_pusher else station.x_m - COMPONENT_GAP_M
    return PlacedComponent("cruise_motor", "cylinder", mass, (m.length_m, m.diameter_m, m.diameter_m),
                           (aft_face - m.length_m / 2, station.y_m, station.z_m), False)


def hybrid_parts(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout, x_np: float) -> list[PlacedComponent]:
    """Conformal fuel tank centred on the neutral point (a cylinder in a round pod, a box in a flat one) and the
    generator directly aft of it."""
    if bom.ice_generator is None or sizing.fuel_mass_kg <= 0:
        return []
    section: PodSection = layout.pod.full_section
    size = (_tank_length_m(sizing, section), *_tank_width_height_m(section))
    tank_mass: float = sizing.fuel_mass_kg * (1 + FUEL_SYSTEM_FRACTION)
    tank = PlacedComponent("fuel_tank", "cylinder" if section.is_round else "box", tank_mass, size, (x_np, 0.0, 0.0))
    g = bom.ice_generator
    x_gen: float = tank.x_max + COMPONENT_GAP_M + g.length_m / 2
    gen = PlacedComponent("generator", "box", g.mass_kg, (g.length_m, g.width_m, g.height_m), (x_gen, 0.0, 0.0))
    return [tank, gen]


def vtol_motors(bom: SelectedBOM, layout: AircraftLayout) -> list[PlacedComponent]:
    """Lift motor + propeller + ESC with the mount allowance (`lift_unit_mass_kg`, what sizing books) on each hub."""
    if bom.vtol_motor is None or bom.vtol_propeller is None:
        return []
    m = bom.vtol_motor
    esc_kg: float = bom.vtol_esc.mass_kg if bom.vtol_esc is not None else 0.0
    mass: float = lift_unit_mass_kg(m.mass_kg, bom.vtol_propeller.mass_kg, esc_kg)
    return [
        PlacedComponent(f"vtol_motor_{i}", "box", mass, (m.diameter_m, m.diameter_m, m.length_m),
                        (x, y, z + m.length_m / 2), False)
        for i, (x, y, z) in enumerate(layout.rotor_positions)
    ]


def sliders(sizing: SizingOutput, bom: SelectedBOM) -> tuple[PlacedComponent, PlacedComponent]:
    """The battery group (`placement.battery_group`: with an in-line power module) and the avionics bay's envelope
    on the fuselage axis (`placement.avionics_bay`: the named boxes, or a
    pre-avionics BOM's lumped tray); the packer solves their x positions."""
    return battery_group(sizing, bom).envelope, avionics_bay(sizing, bom).envelope


def boom_obstacles(layout: AircraftLayout) -> list[PlacedComponent]:
    """Zero-mass solids for the tail boom (incl. its buried root) and the VTOL booms."""
    booms = [*layout.tail_booms, *layout.vtol_booms]
    return [
        PlacedComponent(f"boom_{i}", "cylinder", 0.0, (b.length_m, b.diameter_m, b.diameter_m),
                        (b.x_start_m + b.length_m / 2, b.y_m, b.z_m), False)
        for i, b in enumerate(booms)
    ]


def slider_run_m(sizing: SizingOutput, bom: SelectedBOM) -> float:
    """Axial room the sliders need in one run: the battery group and the avionics bay end to end, with a gap before,
    between and after them."""
    battery, bay = sliders(sizing, bom)
    return battery.size_m[0] + bay.size_m[0] + 3 * COMPONENT_GAP_M


def required_fuselage_diameter_m(sizing: SizingOutput, bom: SelectedBOM, include_payload: bool = True) -> float:
    """Smallest round pod's diameter whose constant section houses the internal COTS parts, an internal payload included
    unless `include_payload` is False (the conformal tank scales with the pod, so it never sets the diameter)."""
    internal: list[PlacedComponent] = list(sliders(sizing, bom))
    gen = bom.ice_generator
    if gen is not None:
        internal.append(PlacedComponent("generator", "box", gen.mass_kg,
                                        (gen.length_m, gen.width_m, gen.height_m), (0.0, 0.0, 0.0)))
    payload_box = internal_payload_box(bom) if include_payload else None
    if payload_box is not None:
        internal.append(payload_box)
    return 2 * max(c.radial_extent_m for c in internal) / RADIAL_FIT_MARGIN


def pod_contents(sizing: SizingOutput, bom: SelectedBOM, include_payload: bool = True) -> PodContents:
    """What rides inside a flat pod, for `pod_contents.pod_for`: the boxes the round pod's rules above count, an
    internal payload included unless `include_payload` is False."""
    battery, bay = sliders(sizing, bom)
    payload_box = internal_payload_box(bom) if include_payload else None
    gen = bom.ice_generator
    is_fuelled: bool = gen is not None and sizing.fuel_mass_kg > 0
    has_nose_camera: bool = not is_internal_mount(mount_of(bom.built_payload))
    return PodContents(battery.size_m, bay.size_m, None if payload_box is None else payload_box.size_m,
                       None if gen is None else (gen.length_m, gen.width_m, gen.height_m),
                       sizing.fuel_mass_kg / FUEL_DENSITY_KG_M3 if is_fuelled else 0.0,
                       nose_camera_on_wheels(sizing.launch_method, has_nose_camera))


def _tank_width_height_m(section: PodSection) -> tuple[float, float]:
    """The conformal tank's width and height in a pod of constant section `section`."""
    return TANK_DIAMETER_FRACTION * (2 * section.half_width_m), TANK_DIAMETER_FRACTION * (2 * section.half_height_m)


def _tank_length_m(sizing: SizingOutput, section: PodSection) -> float:
    width, height = _tank_width_height_m(section)
    area: float = math.pi * width**2 / 4 if section.is_round else width * height
    return sizing.fuel_mass_kg / FUEL_DENSITY_KG_M3 * TANK_ULLAGE_FACTOR / area


def required_fuselage_length_m(sizing: SizingOutput, bom: SelectedBOM, fuselage_diameter_m: float,
                               include_payload: bool = True) -> float:
    """Length of a round pod of `fuselage_diameter_m` whose constant section can hold the internal parts end to end with
    a gap before, between and after them, an internal payload included unless `include_payload` is False. The payload
    counts one gap more: it stands between the sliders' run (`slider_run_m`, its own end gaps) and the section end with
    a gap each side, as `internal_payload_x_m` keeps it, so the sliders have room to slide for balance rather than one
    exact abutment."""
    lengths: list[float] = [c.size_m[0] for c in sliders(sizing, bom)]
    if bom.ice_generator is not None and sizing.fuel_mass_kg > 0:
        radius: float = fuselage_diameter_m / 2
        lengths += [bom.ice_generator.length_m, _tank_length_m(sizing, PodSection(radius, radius, radius))]
    gaps: int = len(lengths) + 1
    payload_box = internal_payload_box(bom) if include_payload else None
    if payload_box is not None:
        lengths.append(payload_box.size_m[0])
        gaps += 2
    return (sum(lengths) + gaps * COMPONENT_GAP_M) / CONSTANT_SECTION_FRACTION
