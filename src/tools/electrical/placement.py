"""Named avionics placed on the aircraft (spec 7.3, ruling A4): the lumped avionics tray is replaced by the parts
sizing chose (SelectedBOM, taken from SizingOutput.avionics_set), each a solid with its own mass and position.

- Avionics bay (internal): flight controller, companion computer (when fitted), power module, RC receiver and the
  datalink air unit on the bay floor with COMPONENT_GAP_M between them: in two side-by-side lanes when that keeps the
  bay within the battery's cross-section (a short bay leaves the battery room to balance), else end to end. The
  packer slides the bay's envelope (with the battery) for static margin, so the pod is sized from the named boxes.
- GPS (external): on a mast of GPS_MAST_HEIGHT_M on the pod top, in the constant section, clear of the wing root,
  the tail roots, the payload and the propeller disc (PROP_CLEARANCE_M), as near the wing trailing edge as allowed.
- Pitot (external, only when an airspeed sensor is fitted): ahead of the nose on the axis for a pusher; for a
  tractor ahead of the leading edge of the right wing, outboard of the propeller wash and of any lift-rotor disc.
  The sensor board mounts at the pitot base, so the sensor, pitot and tubing mass is booked there.
- Systems and wiring (servos, miscellaneous, the geometric wiring estimate) are not solids: their booked mass rides
  at the bay centre as the old tray carried it, until the routed wiring (Task 5) books the wiring where it runs.

A dimension the vendor does not publish (None in the catalogue) takes the role's ENVELOPE_M estimate, labelled as
such; the flight controller and companion rows carry no dimensions at all. A BOM written before named avionics
(no GPS/power module/receiver/datalink) keeps the lumped tray (`legacy_tray`), so saved records still pack.
"""

import math
from dataclasses import dataclass, replace
from typing import Final, Optional, Sequence

import numpy as np

from src.schemas.components import SelectedBOM
from src.schemas.requirements import ARK_JETSON_PAB
from src.schemas.state import SizingOutput
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.components import (AVIONICS_TRAY_ASPECT, AVIONICS_TRAY_DENSITY_KG_M3, COMPONENT_GAP_M,
                                           PlacedComponent, payload)
from src.tools.aero_cad.layout import FUSELAGE_PROFILE, AircraftLayout
from src.tools.database.matcher import AVIONICS_REFERENCE
from src.tools.electrical.avionics_set import airspeed_allowance_kg
from src.tools.sizing.mass_model import booked_systems_kg

__all__ = ["airspeed_allowance_kg"]  # re-exported: the pitot books the sensor's like-for-like allowance

Size3 = tuple[float, float, float]

# Envelope estimates for a role whose row gives no size (labelled ENVELOPE_LABEL; never written to the catalogue).
ENVELOPE_LABEL: Final[str] = "estimate — vendor gives no size"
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
LEGACY_TRAY_NAME: Final[str] = "avionics_tray"
SYSTEMS_ITEM: Final[str] = "systems_and_wiring"

GPS_MAST_HEIGHT_M: Final[float] = 0.10  # estimate: a typical fixed GNSS mast, puck 100 mm above the pod top
GPS_MAST_SIDE_M: Final[float] = 0.012  # square envelope of the mast tube (estimate); its mass is in systems (mounts)
# The mast foot's mount pad: the kit cuts former openings round a part's box grown by half the gap, so a foot this
# far above the skin keeps the mast's openings outside the formers (no notch in the rim).
GPS_MAST_FOOT_M: Final[float] = COMPONENT_GAP_M / 2.0
PROP_CLEARANCE_M: Final[float] = 0.05  # GPS kept this far from the propeller disc (fore/aft, or above its tip)
GPS_SCAN_POINTS: Final[int] = 400
CONSTANT_SECTION_M: Final[tuple[float, float]] = (FUSELAGE_PROFILE[1][0], FUSELAGE_PROFILE[2][0])  # of the length

PITOT_LENGTH_ESTIMATE_M: Final[float] = 0.09  # when the row lists no pitot (a typical pitot-static tube, estimate)
PITOT_DIAMETER_ESTIMATE_M: Final[float] = 0.004
PITOT_SPAN_FRACTION: Final[float] = 0.5  # a tractor's preferred pitot station, of the semi-span
PROP_WASH_RADIUS_FACTOR: Final[float] = 1.0  # slipstream radius as a fraction of the disc radius (it contracts aft)
PITOT_WASH_MARGIN_M: Final[float] = 0.05
PITOT_ROTOR_MARGIN_M: Final[float] = 0.05  # outside every lift-rotor disc by this
PITOT_TIP_MARGIN_M: Final[float] = 0.05  # inboard of the wing tip by this


class AvionicsPlacementError(ValueError):
    """A named avionics part has no place on this layout (the message says which and why); user-facing."""


@dataclass(frozen=True)
class AvionicsBay:
    """The bay's envelope (the packer's slider; its mass includes `systems_kg`) and its members, positioned about the
    envelope centre at the origin."""

    envelope: PlacedComponent
    members: tuple[PlacedComponent, ...]
    systems_kg: float

    def placed(self, center_m: Sequence[float]) -> tuple[PlacedComponent, ...]:
        """The members with the envelope centred on `center_m`."""
        return tuple(replace(m, center_m=_add(m.center_m, center_m)) for m in self.members)

    def systems_items(self, center_m: Sequence[float]) -> tuple[mp.MassItem, ...]:
        """The systems and wiring mass booked at the bay (none for the lumped tray, which carries it)."""
        if self.systems_kg <= 0.0:
            return ()
        return (mp.box_item(SYSTEMS_ITEM, self.systems_kg, tuple(center_m), self.envelope.size_m),)


def _add(a: Sequence[float], b: Sequence[float]) -> Size3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def has_named_avionics(bom: SelectedBOM) -> bool:
    """The BOM carries the named avionics (a bom.json written before them does not)."""
    return all(p is not None for p in (bom.flight_controller, bom.gps, bom.power_module, bom.rc_receiver,
                                       bom.telemetry_link))


def _dims(part: object, role: str) -> Size3:
    """(length, width, height): the row's own figures, a missing one from the role's envelope estimate."""
    envelope: Size3 = ENVELOPE_M[role]
    given = (getattr(part, "length_m", None), getattr(part, "width_m", None), getattr(part, "height_m", None))
    return tuple(g if g is not None else e for g, e in zip(given, envelope))  # type: ignore[return-value]


def _bay_parts(bom: SelectedBOM) -> list[tuple[str, object, str]]:
    """(name, part, envelope role) of each bay member present, fore to aft."""
    fc = bom.flight_controller
    fc_role = ARK_STACK_ROLE if fc is not None and fc.name == AVIONICS_REFERENCE[ARK_JETSON_PAB][0] else BAY_ROLES[0]
    parts = (fc, bom.companion_computer, bom.power_module, bom.rc_receiver, bom.telemetry_link)
    roles = (fc_role, *BAY_ROLES[1:])
    return [(name, part, role) for name, part, role in zip(BAY_ROLES, parts, roles) if part is not None]


def legacy_tray(sizing: SizingOutput) -> PlacedComponent:
    """The lumped tray of a pre-avionics BOM: the avionics, systems and wiring sizing booked, one box at
    AVIONICS_TRAY_DENSITY_KG_M3."""
    mass: float = sizing.avionics_mass_kg + booked_systems_kg(sizing.empty_mass_breakdown, sizing.mtow_kg)
    unit: float = (mass / AVIONICS_TRAY_DENSITY_KG_M3 / float(np.prod(AVIONICS_TRAY_ASPECT))) ** (1 / 3)
    lx, ly, lz = (a * unit for a in AVIONICS_TRAY_ASPECT)
    return PlacedComponent(LEGACY_TRAY_NAME, "box", mass, (lx, ly, lz), (0.0, 0.0, 0.0))


Box = tuple[str, float, Size3]  # (name, mass kg, (length, width, height))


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
        return AvionicsBay(tray, (tray,), 0.0)
    boxes: list[Box] = [(name, part.mass_kg, _dims(part, role))  # type: ignore[attr-defined]
                        for name, part, role in _bay_parts(bom)]
    single = _arrange([boxes])
    double = _arrange(_lanes(boxes))
    b = bom.battery
    allowed: float = max(_radial((b.length_m, b.width_m, b.height_m)), _radial(single[1]))
    members, size = double if _radial(double[1]) <= allowed and double[1][0] < single[1][0] else single
    systems: float = booked_systems_kg(sizing.empty_mass_breakdown, sizing.mtow_kg)
    envelope = PlacedComponent(BAY_NAME, "box", sum(m.mass_kg for m in members) + systems, size, (0.0, 0.0, 0.0))
    return AvionicsBay(envelope, members, systems)


# ------------------------------------------------------------------------------------------- GPS ---
def _blocked_bands(bom: SelectedBOM, layout: AircraftLayout, base_z_m: float) -> list[tuple[str, float, float]]:
    """(what, x0, x1) bands of the pod top the GPS mast must stay clear of."""
    wing = layout.wing
    item = payload(bom, layout)
    bands = [("wing root", wing.x_le_root_m, wing.x_le_root_m + wing.root_chord_m),
             ("payload", item.x_min, item.x_max)]
    bands += [(f"{t.name} root", t.planform.x_le_root_m, t.planform.x_le_root_m + t.planform.root_chord_m)
              for t in layout.tail_surfaces]
    prop = layout.propeller
    if base_z_m - prop.z_m < prop.diameter_m / 2.0 + PROP_CLEARANCE_M:  # the disc reaches up to the mast
        bands.append(("propeller disc", prop.x_m - PROP_CLEARANCE_M + COMPONENT_GAP_M,
                      prop.x_m + PROP_CLEARANCE_M - COMPONENT_GAP_M))
    return bands


def _gps_x(bom: SelectedBOM, layout: AircraftLayout, half_m: float, base_z_m: float) -> float:
    """Mast centre x in the constant section clear of every blocked band, nearest the wing trailing edge."""
    length = layout.fuselage_length_m
    lo, hi = CONSTANT_SECTION_M[0] * length + half_m, CONSTANT_SECTION_M[1] * length - half_m
    bands = _blocked_bands(bom, layout, base_z_m)
    wing = layout.wing
    preferred: float = wing.x_le_root_m + wing.root_chord_m + COMPONENT_GAP_M + half_m
    gap = COMPONENT_GAP_M
    free = [float(x) for x in np.linspace(lo, hi, GPS_SCAN_POINTS) if hi >= lo
            and all(x + half_m + gap <= b0 or x - half_m >= b1 + gap for _, b0, b1 in bands)]
    if not free:
        names = ", ".join(f"{what} {b0:.3f}-{b1:.3f} m" for what, b0, b1 in bands)
        raise AvionicsPlacementError(
            f"no clear spot on the pod top for the GPS mast: the constant section {lo - half_m:.3f}-"
            f"{hi + half_m:.3f} m is blocked by {names}")
    return min(free, key=lambda x: abs(x - preferred))


def gps_parts(bom: SelectedBOM, layout: AircraftLayout) -> tuple[PlacedComponent, PlacedComponent]:
    """(mast, GPS): the mast on its foot on the pod top, the GPS puck on the mast."""
    gps = bom.gps
    if gps is None:
        raise ValueError("the BOM has no GPS to place")
    size = _dims(gps, "gps")
    base_z: float = layout.fuselage_diameter_m / 2.0 + GPS_MAST_FOOT_M  # the constant section's top
    x: float = _gps_x(bom, layout, max(size[0], GPS_MAST_SIDE_M) / 2.0, base_z)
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
    x_le: float = wing.x_le_root_m + y * math.tan(math.radians(wing.sweep_deg))
    return PlacedComponent("pitot", "cylinder", mass, size, (x_le - length / 2.0, y, wing.z_at(y)), False)


# ------------------------------------------------------------------------------------------ all ---
def external_avionics(bom: SelectedBOM, layout: AircraftLayout) -> tuple[PlacedComponent, ...]:
    """The fixed external parts: GPS mast, GPS and (when fitted) the pitot; none for a pre-avionics BOM."""
    if not has_named_avionics(bom):
        return ()
    probe = pitot(bom, layout)
    return (*gps_parts(bom, layout), *(() if probe is None else (probe,)))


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
