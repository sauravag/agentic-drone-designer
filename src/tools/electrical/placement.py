"""Named avionics placed on the aircraft (spec 7.3, ruling A4): the lumped avionics tray is replaced by the parts
sizing chose (SelectedBOM, taken from SizingOutput.avionics_set), each a solid with its own mass and position.

- Avionics bay (internal): flight controller, companion computer (when fitted), power module, RC receiver and the
  datalink air unit on the bay floor with COMPONENT_GAP_M between them: in two side-by-side lanes when that keeps the
  bay within the battery's cross-section (a short bay leaves the battery room to balance), else end to end. The
  packer slides the bay's envelope (with the battery) for static margin, so the pod is sized from the named boxes.
- GPS (external): on a mast of GPS_MAST_HEIGHT_M on the pod top, in the constant section, clear of the wing root,
  the tail roots, the payload and the propeller disc (`gps_prop_clearance_m`), as near the wing trailing edge as
  allowed.
- Pitot (external, only when an airspeed sensor is fitted): ahead of the nose on the axis for a pusher; for a
  tractor on a mount from the leading edge of the right wing with its tip PITOT_LE_STANDOFF_CHORDS local chords
  ahead (out of the wing's upwash), outboard of the propeller wash and of any lift-rotor disc. The sensor board
  mounts at the pitot base, so the sensor, pitot and tubing mass is booked there.
- Servos/miscellaneous (`SYSTEMS_ITEM`) and the geometric wiring estimate (`WIRING_ITEM`) are not solids: their
  booked masses ride at the bay centre as the old tray carried them, as two items so the routed wiring (Task 5)
  replaces only the wiring.
- The external parts are also checked against the OML solid (wing, tails, pod) by overlap volume
  (`external_interference`), on top of the rule-based bands.

A dimension the vendor does not publish (None in the catalogue) takes the role's ENVELOPE_M estimate (never written
to the catalogue; the parts list does not mark which boxes are estimates); the flight controller and companion rows
carry no dimensions at all. A BOM written before named avionics
(none of GPS, power module, receiver, datalink) keeps the lumped tray (`legacy_tray`), so saved records still pack;
a BOM with only some of them is refused readably (`IncompleteAvionicsError`).
"""

import math
from dataclasses import dataclass, replace
from typing import Final, Optional, Protocol, Sequence

import build123d as bd
import numpy as np

from src.schemas.components import SelectedBOM
from src.schemas.requirements import ARK_JETSON_PAB
from src.schemas.state import SizingOutput
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.layout import FUSELAGE_CONSTANT_SECTION, AircraftLayout
from src.tools.aero_cad.placed import COMPONENT_GAP_M, PlacedComponent, overlap_volume_m3, payload
from src.tools.database.matcher import AVIONICS_REFERENCE
from src.tools.electrical.avionics_set import airspeed_allowance_kg
from src.tools.electrical.run_set import bus
from src.tools.sizing.mass_model import SYSTEMS_FRACTION, booked_systems_kg

Size3 = tuple[float, float, float]
Box = tuple[str, float, Size3]  # (name, mass kg, (length, width, height))

AVIONICS_TRAY_DENSITY_KG_M3: Final[float] = 400.0  # the lumped tray of a pre-avionics BOM (`legacy_tray`)
AVIONICS_TRAY_ASPECT: Final[Size3] = (2.0, 1.5, 1.0)  # lx : ly : lz

# Envelope estimates for a role whose row gives no size (never written to the catalogue).
ARK_STACK_ROLE: Final[str] = "ark_stack"
ENVELOPE_M: Final[dict[str, Size3]] = {
    "flight_controller": (0.095, 0.045, 0.040),  # Cube Orange+ standing on its ADS-B carrier board
    ARK_STACK_ROLE: (0.110, 0.080, 0.045),  # ARK Jetson PAB carrier + ARKV6X + Jetson Orin NX + heatsink
    "companion_computer": (0.100, 0.080, 0.040),  # a separate Jetson Orin NX on its carrier with heatsink
    "gps": (0.068, 0.068, 0.016),  # a round GNSS puck (the catalogue's Here3 size)
    "power_module": (0.050, 0.035, 0.012),
    "rc_receiver": (0.020, 0.015, 0.010),
    "telemetry": (0.090, 0.090, 0.040),  # an amplifier-class air unit: e.g. a radio stacked on a Boost amplifier
}
BAY_ROLES: Final[tuple[str, ...]] = ("flight_controller", "companion_computer", "power_module", "rc_receiver",
                                     "telemetry")
BAY_NAME: Final[str] = "avionics_bay"
BATTERY_NAME: Final[str] = "battery"
BATTERY_GROUP_NAME: Final[str] = "battery_group"  # the battery slider with an in-line power module
LEGACY_TRAY_NAME: Final[str] = "avionics_tray"
SYSTEMS_ITEM: Final[str] = "systems"  # servos and miscellaneous (SYSTEMS_FRACTION), booked at the bay
WIRING_ITEM: Final[str] = "wiring"  # sizing's geometric wiring estimate, booked at the bay until it is routed
EXTERNAL_NAMES: Final[tuple[str, ...]] = ("gps_mast", "gps", "pitot")
EXTERNAL_OVERLAP_TOL_FRACTION: Final[float] = 0.01  # of an external part's volume inside the OML (boolean noise)

GPS_MAST_HEIGHT_M: Final[float] = 0.10  # estimate: a typical fixed GNSS mast, puck 100 mm above the pod top
GPS_MAST_SIDE_M: Final[float] = 0.012  # square envelope of the mast tube (estimate); its mass is in systems (mounts)
# The mast foot's mount pad: the kit cuts former openings round a part's box grown by half the gap, so a foot this
# far above the skin keeps the mast's openings outside the formers (no notch in the rim).
GPS_MAST_FOOT_M: Final[float] = COMPONENT_GAP_M / 2.0
# GPS kept clear of the propeller disc (fore/aft of its plane, or above its tip) by a quarter of the diameter, at
# least 0.10 m (estimate): outside the blade-passage pressure field and tip vortices, and away from the motor's
# magnetic field for the GPS unit's compass.
GPS_PROP_CLEARANCE_DIAMETERS: Final[float] = 0.25
GPS_PROP_CLEARANCE_MIN_M: Final[float] = 0.10
GPS_SCAN_POINTS: Final[int] = 400
CONSTANT_SECTION_M: Final[tuple[float, float]] = FUSELAGE_CONSTANT_SECTION  # of the length

PITOT_LENGTH_ESTIMATE_M: Final[float] = 0.09  # when the row lists no pitot (a typical pitot-static tube, estimate)
PITOT_DIAMETER_ESTIMATE_M: Final[float] = 0.004
PITOT_SPAN_FRACTION: Final[float] = 0.5  # a tractor's preferred pitot station, of the semi-span
PROP_WASH_RADIUS_FACTOR: Final[float] = 1.0  # slipstream radius as a fraction of the disc radius (it contracts aft)
PITOT_WASH_MARGIN_M: Final[float] = 0.05
PITOT_ROTOR_MARGIN_M: Final[float] = 0.05  # outside every lift-rotor disc by this
PITOT_TIP_MARGIN_M: Final[float] = 0.05  # inboard of the wing tip by this
# A tractor's pitot tip this many local chords ahead of the leading edge (estimate): the wing's bound-vortex upwash,
# about C_L c / (4 pi r) rad at r ahead of the quarter chord, is then under ~4 deg up to C_L 1 - a probe at the leading
# edge would sit in the stagnation/upwash field. The mount tube between LE and pitot is in the systems mass.
PITOT_LE_STANDOFF_CHORDS: Final[float] = 1.0


class IncompleteAvionicsError(ValueError):
    """A BOM with some, but not all, of the named avionics: neither a pre-avionics record nor a complete set."""


class _Sized(Protocol):
    """A catalogue row with optional published dimensions."""

    @property
    def length_m(self) -> Optional[float]: ...

    @property
    def width_m(self) -> Optional[float]: ...

    @property
    def height_m(self) -> Optional[float]: ...


class AvionicsPlacementError(ValueError):
    """A named avionics part has no place on this layout (the message says which and why); user-facing."""


@dataclass(frozen=True)
class AvionicsBay:
    """The bay's envelope (the packer's slider; its mass includes `systems_kg` and `wiring_kg`) and its members,
    positioned about the envelope centre at the origin."""

    envelope: PlacedComponent
    members: tuple[PlacedComponent, ...]
    systems_kg: float = 0.0
    wiring_kg: float = 0.0

    @property
    def cg_offset_m(self) -> float:
        """x of the bay's composite CG (members at their own x, systems and wiring at the centre) from its centre:
        the packer books the envelope's mass there (review M4)."""
        mass: float = self.envelope.mass_kg
        return 0.0 if mass <= 0.0 else sum(m.mass_kg * m.center_m[0] for m in self.members) / mass

    def placed(self, center_m: Sequence[float]) -> tuple[PlacedComponent, ...]:
        """The members with the envelope centred on `center_m`."""
        return tuple(replace(m, center_m=_add(m.center_m, center_m)) for m in self.members)

    def systems_items(self, center_m: Sequence[float]) -> tuple[mp.MassItem, ...]:
        """The servo/miscellaneous and wiring masses booked at the bay (none for the lumped tray, which carries
        them)."""
        booked = ((SYSTEMS_ITEM, self.systems_kg), (WIRING_ITEM, self.wiring_kg))
        return tuple(mp.box_item(name, kg, tuple(center_m), self.envelope.size_m) for name, kg in booked if kg > 0.0)


def _add(a: Sequence[float], b: Sequence[float]) -> Size3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def has_named_avionics(bom: SelectedBOM) -> bool:
    """True for a complete named set, False for a bom.json written before named avionics (none of them); a partial
    set raises IncompleteAvionicsError (review M10)."""
    named = {"flight_controller": bom.flight_controller, "gps": bom.gps, "power_module": bom.power_module,
             "rc_receiver": bom.rc_receiver, "telemetry_link": bom.telemetry_link}
    catalogue = ("gps", "power_module", "rc_receiver", "telemetry_link")
    if all(named[k] is None for k in catalogue):
        return False
    missing = [k for k, part in named.items() if part is None]
    if missing:
        raise IncompleteAvionicsError(f"the BOM names only some of its avionics (missing: {', '.join(missing)}); "
                                      "re-run the selection to name all of them")
    return True


def _dims(part: Optional[_Sized], role: str) -> Size3:
    """(length, width, height): the row's own figures, a missing one (or a row with no dimensions) from the role's
    envelope estimate."""
    envelope: Size3 = ENVELOPE_M[role]
    if part is None:
        return envelope
    given = (part.length_m, part.width_m, part.height_m)
    return (given[0] or envelope[0], given[1] or envelope[1], given[2] or envelope[2])


def pm_at_battery(sizing: SizingOutput, bom: SelectedBOM) -> bool:
    """Ruling T5-5: the power module rides in-line at the battery when the matched pack is within its rating (else it
    stays in the bay on the DC-DC's LV avionics bus)."""
    if sizing.propulsion_match is None or bom.power_module is None or not has_named_avionics(bom):
        return False
    return bus(sizing.propulsion_match).charged_v <= bom.power_module.max_voltage_v


def battery_group(sizing: SizingOutput, bom: SelectedBOM) -> AvionicsBay:
    """The battery slider: the battery alone, or (ruling T5-5) the battery with the in-line power module on top of it
    at its forward end, COMPONENT_GAP_M above (members about the envelope centre). On top rather than ahead: the pack
    keeps its length, so the kit's former and crutch openings stay as they were (end to end, the module's opening
    left the crutch no joint web on the EPP example)."""
    b = bom.battery
    size: Size3 = (b.length_m, b.width_m, b.height_m)
    if not pm_at_battery(sizing, bom):
        alone = PlacedComponent(BATTERY_NAME, "box", b.mass_kg, size, (0.0, 0.0, 0.0))
        return AvionicsBay(alone, (alone,))
    pm = bom.power_module
    pm_size: Size3 = _dims(pm, BAY_ROLES[2])
    envelope_size: Size3 = (max(size[0], pm_size[0]), max(size[1], pm_size[1]),
                            size[2] + COMPONENT_GAP_M + pm_size[2])
    lx, _, lz = envelope_size
    members = (PlacedComponent(BAY_ROLES[2], "box", pm.mass_kg, pm_size,
                               (-lx / 2.0 + pm_size[0] / 2.0, 0.0, lz / 2.0 - pm_size[2] / 2.0)),
               PlacedComponent(BATTERY_NAME, "box", b.mass_kg, size, (-lx / 2.0 + size[0] / 2.0, 0.0,
                                                                     -lz / 2.0 + size[2] / 2.0)))
    envelope = PlacedComponent(BATTERY_GROUP_NAME, "box", b.mass_kg + pm.mass_kg, envelope_size, (0.0, 0.0, 0.0))
    return AvionicsBay(envelope, members)


def _bay_boxes(sizing: SizingOutput, bom: SelectedBOM) -> list[Box]:
    """(name, mass, size) of each bay member present, fore to aft (the power module only when it is not in-line at
    the battery). The flight controller and companion rows carry no dimensions (envelope estimates)."""
    fc, companion = bom.flight_controller, bom.companion_computer
    fc_role = ARK_STACK_ROLE if fc is not None and fc.name == AVIONICS_REFERENCE[ARK_JETSON_PAB] else BAY_ROLES[0]
    boxes: list[Box] = []
    if fc is not None:
        boxes.append((BAY_ROLES[0], fc.mass_kg, _dims(None, fc_role)))
    if companion is not None:
        boxes.append((BAY_ROLES[1], companion.mass_kg, _dims(None, BAY_ROLES[1])))
    in_line: bool = pm_at_battery(sizing, bom)
    for name, part in zip(BAY_ROLES[2:], (bom.power_module, bom.rc_receiver, bom.telemetry_link)):
        if part is not None and not (in_line and name == BAY_ROLES[2]):
            boxes.append((name, part.mass_kg, _dims(part, name)))
    return boxes


def legacy_tray(sizing: SizingOutput) -> PlacedComponent:
    """The lumped tray of a pre-avionics BOM: the avionics, systems and wiring sizing booked, one box at
    AVIONICS_TRAY_DENSITY_KG_M3."""
    mass: float = sizing.avionics_mass_kg + booked_systems_kg(sizing.empty_mass_breakdown, sizing.mtow_kg)
    unit: float = (mass / AVIONICS_TRAY_DENSITY_KG_M3 / float(np.prod(AVIONICS_TRAY_ASPECT))) ** (1 / 3)
    lx, ly, lz = (a * unit for a in AVIONICS_TRAY_ASPECT)
    return PlacedComponent(LEGACY_TRAY_NAME, "box", mass, (lx, ly, lz), (0.0, 0.0, 0.0))



def _lanes(boxes: Sequence[Box]) -> list[list[Box]]:
    """Two side-by-side lanes along x: longest box first, each into the lane that is shorter so far."""
    lanes: list[list[Box]] = [[], []]
    for box in sorted(boxes, key=lambda b: -b[2][0]):
        min(lanes, key=lambda lane: sum(b[2][0] + COMPONENT_GAP_M for b in lane)).append(box)
    return [lane for lane in lanes if lane]


def _arrange(lanes: Sequence[Sequence[Box]]) -> tuple[tuple[PlacedComponent, ...], Size3]:
    """Members laid in `lanes` (each end to end along x from the bay front, lanes side by side in y, all on the bay
    floor) and the bay envelope's size."""
    lane_lengths = [sum(b[2][0] for b in lane) + COMPONENT_GAP_M * (len(lane) - 1) for lane in lanes]
    lane_widths = [max(b[2][1] for b in lane) for lane in lanes]
    length, height = max(lane_lengths), max(b[2][2] for lane in lanes for b in lane)
    width: float = sum(lane_widths) + COMPONENT_GAP_M * (len(lanes) - 1)
    members: list[PlacedComponent] = []
    y_edge: float = -width / 2.0
    for lane, lane_width in zip(lanes, lane_widths):
        x: float = -length / 2.0
        for name, mass, size in lane:
            center = (x + size[0] / 2.0, y_edge + lane_width / 2.0, (size[2] - height) / 2.0)
            members.append(PlacedComponent(name, "box", mass, size, center))
            x += size[0] + COMPONENT_GAP_M
        y_edge += lane_width + COMPONENT_GAP_M
    return tuple(members), (length, width, height)


def _radial(size: Size3) -> float:
    """Radial extent of an envelope on the axis (as PlacedComponent.radial_extent_m for a box)."""
    return math.hypot(size[1], size[2]) / 2.0


def avionics_bay(sizing: SizingOutput, bom: SelectedBOM) -> AvionicsBay:
    """The bay: the named boxes on a common floor, in two side-by-side lanes when that bay is no wider (radially)
    than the battery or a single lane already is (a shorter bay leaves the battery more room to balance), else end to
    end; plus the booked systems and wiring mass. A pre-avionics BOM gets its lumped tray as the only member."""
    if not has_named_avionics(bom):
        tray = legacy_tray(sizing)
        return AvionicsBay(tray, (tray,))
    boxes: list[Box] = _bay_boxes(sizing, bom)
    single = _arrange([boxes])
    double = _arrange(_lanes(boxes))
    b = bom.battery
    allowed: float = max(_radial((b.length_m, b.width_m, b.height_m)), _radial(single[1]))
    members, size = double if _radial(double[1]) <= allowed and double[1][0] < single[1][0] else single
    breakdown = sizing.empty_mass_breakdown
    systems: float = breakdown.get("systems", SYSTEMS_FRACTION * sizing.mtow_kg)
    wiring: float = booked_systems_kg(breakdown, sizing.mtow_kg) - systems
    envelope = PlacedComponent(BAY_NAME, "box", sum(m.mass_kg for m in members) + systems + wiring, size,
                               (0.0, 0.0, 0.0))
    return AvionicsBay(envelope, members, systems, wiring)


# ------------------------------------------------------------------------------------------- GPS ---
def _reaches_the_mast(item: PlacedComponent, base_z_m: float) -> bool:
    """An external payload (the chin turret) always blocks the mast's band; an internal one only when its top comes
    within COMPONENT_GAP_M of the mast's foot."""
    return not item.is_internal or item.center_m[2] + item.size_m[2] / 2 + COMPONENT_GAP_M > base_z_m


def _blocked_bands(bom: SelectedBOM, layout: AircraftLayout, base_z_m: float,
                   payload_item: Optional[PlacedComponent] = None) -> list[tuple[str, float, float]]:
    """(what, x0, x1) bands of the pod top the GPS mast must stay clear of. `payload_item`: the payload where the
    packer placed it (default `payload(bom, layout)`)."""
    wing = layout.wing
    item = payload(bom, layout) if payload_item is None else payload_item
    bands = [("wing root", wing.x_le_root_m, wing.x_le_root_m + wing.root_chord_m)]
    if _reaches_the_mast(item, base_z_m):
        bands.append(("payload", item.x_min, item.x_max))
    bands += [(f"{t.name} root", t.planform.x_le_root_m, t.planform.x_le_root_m + t.planform.root_chord_m)
              for t in layout.tail_surfaces]
    prop = layout.propeller
    clearance: float = gps_prop_clearance_m(prop.diameter_m)
    if base_z_m - prop.z_m < prop.diameter_m / 2.0 + clearance:  # the disc reaches up to the mast
        bands.append(("propeller disc", prop.x_m - clearance + COMPONENT_GAP_M, prop.x_m + clearance - COMPONENT_GAP_M))
    return bands


def gps_prop_clearance_m(propeller_diameter_m: float) -> float:
    """How far the GPS keeps from the propeller disc: GPS_PROP_CLEARANCE_DIAMETERS of it, at least the minimum."""
    return max(GPS_PROP_CLEARANCE_DIAMETERS * propeller_diameter_m, GPS_PROP_CLEARANCE_MIN_M)


def _gps_x(bom: SelectedBOM, layout: AircraftLayout, half_m: float, base_z_m: float,
           payload_item: Optional[PlacedComponent] = None) -> float:
    """Mast centre x in the constant section clear of every blocked band, nearest the wing trailing edge."""
    length = layout.fuselage_length_m
    lo, hi = CONSTANT_SECTION_M[0] * length + half_m, CONSTANT_SECTION_M[1] * length - half_m
    if hi < lo:
        raise AvionicsPlacementError(
            f"no room on the pod top for the GPS mast: the constant section ({hi - lo + 2 * half_m:.3f} m) is shorter "
            f"than the {2 * half_m:.3f} m GPS footprint")
    bands = _blocked_bands(bom, layout, base_z_m, payload_item)
    wing = layout.wing
    preferred: float = wing.x_le_root_m + wing.root_chord_m + COMPONENT_GAP_M + half_m
    gap = COMPONENT_GAP_M
    free = [float(x) for x in np.linspace(lo, hi, GPS_SCAN_POINTS)
            if all(x + half_m + gap <= b0 or x - half_m >= b1 + gap for _, b0, b1 in bands)]
    if not free:
        names = ", ".join(f"{what} {b0:.3f}-{b1:.3f} m" for what, b0, b1 in bands)
        raise AvionicsPlacementError(
            f"no clear spot on the pod top for the GPS mast: the constant section {lo - half_m:.3f}-"
            f"{hi + half_m:.3f} m is blocked by {names}")
    return min(free, key=lambda x: abs(x - preferred))


def gps_parts(bom: SelectedBOM, layout: AircraftLayout,
              payload_item: Optional[PlacedComponent] = None) -> tuple[PlacedComponent, PlacedComponent]:
    """(mast, GPS): the mast on its foot on the pod top, the GPS puck on the mast (clear of `payload_item`, the
    placed payload, when it reaches the mast; default `payload(bom, layout)`)."""
    gps = bom.gps
    if gps is None:
        raise ValueError("the BOM has no GPS to place")
    size = _dims(gps, "gps")
    base_z: float = layout.fuselage_diameter_m / 2.0 + GPS_MAST_FOOT_M  # the constant section's top
    x: float = _gps_x(bom, layout, max(size[0], GPS_MAST_SIDE_M) / 2.0, base_z, payload_item)
    mast = PlacedComponent("gps_mast", "box", 0.0, (GPS_MAST_SIDE_M, GPS_MAST_SIDE_M, GPS_MAST_HEIGHT_M),
                           (x, 0.0, base_z + GPS_MAST_HEIGHT_M / 2.0), False)
    puck = PlacedComponent("gps", "box", gps.mass_kg, size, (x, 0.0, base_z + GPS_MAST_HEIGHT_M + size[2] / 2.0),
                           False)
    return mast, puck


# ----------------------------------------------------------------------------------------- pitot ---
def _pitot_span_y(layout: AircraftLayout) -> float:
    """A tractor's pitot station: PITOT_SPAN_FRACTION of the semi-span, pushed outboard of the propeller wash and
    of every lift-rotor disc; refused when that leaves the wing."""
    wing, prop = layout.wing, layout.propeller
    wash: float = abs(prop.y_m) + PROP_WASH_RADIUS_FACTOR * prop.diameter_m / 2.0 + PITOT_WASH_MARGIN_M
    y: float = max(PITOT_SPAN_FRACTION * wing.semi_span_m, wash)
    reach: float = layout.rotor_diameter_m / 2.0 + PITOT_ROTOR_MARGIN_M
    for rotor_y in sorted({abs(r[1]) for r in layout.rotor_positions}):
        if abs(y - rotor_y) < reach:
            y = rotor_y + reach
    limit: float = wing.semi_span_m - PITOT_TIP_MARGIN_M
    if y > limit:
        raise AvionicsPlacementError(
            f"no wing station for the pitot out of the propeller wash and rotor discs: it needs y >= {y:.3f} m, "
            f"the {wing.semi_span_m:.3f} m semi-span allows up to {limit:.3f} m")
    return y


def pitot(bom: SelectedBOM, layout: AircraftLayout) -> Optional[PlacedComponent]:
    """The pitot (with the sensor and tubing mass), or None when no airspeed sensor is fitted."""
    sensor = bom.airspeed_sensor
    if sensor is None:
        return None
    length: float = sensor.pitot_length_m or PITOT_LENGTH_ESTIMATE_M
    diameter: float = sensor.pitot_diameter_m or PITOT_DIAMETER_ESTIMATE_M
    mass: float = sensor.mass_kg + airspeed_allowance_kg(sensor)
    size: Size3 = (length, diameter, diameter)
    if layout.propeller.is_pusher:
        return PlacedComponent("pitot", "cylinder", mass, size, (-length / 2.0, 0.0, 0.0), False)
    wing = layout.wing
    y: float = _pitot_span_y(layout)
    reach: float = max(length, PITOT_LE_STANDOFF_CHORDS * wing.chord_at(y))  # LE to the probe tip
    x_le: float = leading_edge_x_m(layout, y)
    return PlacedComponent("pitot", "cylinder", mass, (reach, diameter, diameter), (x_le - reach / 2.0, y,
                                                                                   wing.z_at(y)), False)


def leading_edge_x_m(layout: AircraftLayout, y_m: float) -> float:
    """The main wing's leading edge at span station y (straight, swept leading edge)."""
    wing = layout.wing
    return wing.x_le_root_m + abs(y_m) * math.tan(math.radians(wing.sweep_deg))


# ------------------------------------------------------------------------------------------ all ---
def external_avionics(bom: SelectedBOM, layout: AircraftLayout,
                      payload_item: Optional[PlacedComponent] = None) -> tuple[PlacedComponent, ...]:
    """The fixed external parts: GPS mast, GPS and (when fitted) the pitot; none for a pre-avionics BOM.
    `payload_item`: the payload where the caller placed it (default `payload(bom, layout)`)."""
    if not has_named_avionics(bom):
        return ()
    probe = pitot(bom, layout)
    return (*gps_parts(bom, layout, payload_item), *(() if probe is None else (probe,)))


def external_interference(components: Sequence[PlacedComponent], oml: bd.Shape) -> int:
    """External avionics (mast, GPS, pitot) with more than EXTERNAL_OVERLAP_TOL_FRACTION of their volume inside the
    OML solid (the pod, wing and tails): a solid check on top of the placement bands (review M9)."""
    count: int = 0
    for c in (c for c in components if c.name in EXTERNAL_NAMES):
        solid = c.solid()
        if overlap_volume_m3(solid, oml) > EXTERNAL_OVERLAP_TOL_FRACTION * solid.volume:
            count += 1
    return count


def default_bay_center_m(layout: AircraftLayout) -> Size3:
    """The middle of the constant section, on the axis (where the bay sits before the packer slides it)."""
    return (0.5 * sum(CONSTANT_SECTION_M) * layout.fuselage_length_m, 0.0, 0.0)


def avionics_components(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout,
                        bay_center_m: Optional[Sequence[float]] = None) -> list[PlacedComponent]:
    """Every avionics solid: the bay members with the bay centred on `bay_center_m` (default
    `default_bay_center_m`; the packer solves it), then the GPS mast, GPS and pitot. Raises AvionicsPlacementError
    when a part has no place on `layout`."""
    center = default_bay_center_m(layout) if bay_center_m is None else bay_center_m
    return [*avionics_bay(sizing, bom).placed(center), *external_avionics(bom, layout)]
