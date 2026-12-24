"""Named avionics placed on the aircraft (spec 7.3, ruling A4): the lumped avionics tray is replaced by the parts
sizing chose (SelectedBOM, taken from SizingOutput.avionics_set), each a solid with its own mass and position.

- Avionics bay (internal): flight controller, companion computer (when fitted), power module, RC receiver and the
  datalink air unit on the bay floor with COMPONENT_GAP_M between them: in two side-by-side lanes when that keeps the
  bay within the battery's cross-section (a short bay leaves the battery room to balance), else end to end. The
  packer slides the bay's envelope (with the battery) for static margin, so the pod is sized from the named boxes.
- GPS (external): on a mast of GPS_MAST_HEIGHT_M on the pod top, in the constant section, clear of the wing root,
  the tail roots, the payload and the propeller disc (`gps_prop_clearance_m`), as near the wing trailing edge as
  allowed. In a flat pod the wing ends at the sides and does not block the top, and the hatches' lids do. Where they
  leave no place for the whole puck, its mast stands between them and the puck over them: lids and battery come out
  under it (`fabrication.joint_access` looks). Where that fails too, on the gentle taper just ahead of the constant
  section, its foot on the top there.
- Pitot (external, only when an airspeed sensor is fitted): ahead of the nose on the axis for a pusher; for a
  tractor on a mount from the leading edge of the right wing with its tip PITOT_LE_STANDOFF_CHORDS local chords
  ahead (out of the wing's upwash), outboard of the propeller wash and of any lift-rotor disc. The sensor board
  mounts at the pitot base, so the sensor, pitot and tubing mass is booked there.
- Servos/miscellaneous (`SYSTEMS_ITEM`) and the geometric wiring estimate (`WIRING_ITEM`) are not solids: their
  booked masses ride at the bay centre as the old tray carried them, as two items so the routed wiring (Task 5)
  replaces only the wiring.
- The external parts are also checked against the OML solid (wing, tails, pod) by overlap volume
  (`external_interference`), on top of the rule-based bands.

The boxes and their arithmetic are in `avionics_boxes`, which sizing shares. A dimension the vendor does not publish
(None in the catalogue) takes the role's `ENVELOPE_M` estimate there (never written to the catalogue; the parts list
does not mark which boxes are estimates); the flight controller and companion rows carry no dimensions at all. A BOM
written before named avionics (none of GPS, power module, receiver, datalink) keeps the lumped tray (`legacy_tray`),
so saved records still pack; a BOM with only some of them is refused readably (`IncompleteAvionicsError`).
"""

import math
from dataclasses import dataclass, replace
from typing import Final, Optional, Sequence

import build123d as bd
import numpy as np

from src.schemas.components import SelectedBOM
from src.schemas.state import SizingOutput
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.layout import FUSELAGE_CONSTANT_SECTION, AircraftLayout
from src.tools.aero_cad.placed import COMPONENT_GAP_M, PlacedComponent, overlap_volume_m3, payload
from src.tools.electrical.avionics_boxes import (BAY_ROLES, BayLayout, NamedBox, Size3, battery_group_size, bay_boxes,
                                                 bay_layouts, module_rides_in_line, part_size)
from src.tools.electrical.avionics_set import airspeed_allowance_kg
from src.tools.sizing.mass_model import SYSTEMS_FRACTION, booked_systems_kg

AVIONICS_TRAY_DENSITY_KG_M3: Final[float] = 400.0  # the lumped tray of a pre-avionics BOM (`legacy_tray`)
AVIONICS_TRAY_ASPECT: Final[Size3] = (2.0, 1.5, 1.0)  # lx : ly : lz

Band = tuple[str, float, float]  # (what, x0, x1) along the pod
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
PITOT_BESIDE_LEG_M: Final[tuple[float, float]] = (-0.025, 0.020)  # (y, z) ahead of a blunt nose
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


def pm_at_battery(sizing: SizingOutput, bom: SelectedBOM) -> bool:
    """Ruling T5-5: the power module rides in-line at the battery when the matched pack is within its rating (else it
    stays in the bay on the DC-DC's LV avionics bus)."""
    if sizing.propulsion_match is None or bom.power_module is None or not has_named_avionics(bom):
        return False
    return module_rides_in_line(sizing.propulsion_match, bom.power_module)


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
    pm_size: Size3 = part_size(pm, BAY_ROLES[2])
    envelope_size: Size3 = battery_group_size(size, pm)
    lx, _, lz = envelope_size
    members = (PlacedComponent(BAY_ROLES[2], "box", pm.mass_kg, pm_size,
                               (-lx / 2.0 + pm_size[0] / 2.0, 0.0, lz / 2.0 - pm_size[2] / 2.0)),
               PlacedComponent(BATTERY_NAME, "box", b.mass_kg, size, (-lx / 2.0 + size[0] / 2.0, 0.0,
                                                                     -lz / 2.0 + size[2] / 2.0)))
    envelope = PlacedComponent(BATTERY_GROUP_NAME, "box", b.mass_kg + pm.mass_kg, envelope_size, (0.0, 0.0, 0.0))
    return AvionicsBay(envelope, members)


def _bay_boxes(sizing: SizingOutput, bom: SelectedBOM) -> list[NamedBox]:
    """The bay's boxes (`avionics_boxes.bay_boxes`), without the power module when it is in-line at the battery."""
    module = None if pm_at_battery(sizing, bom) else bom.power_module
    return bay_boxes(bom.flight_controller, bom.companion_computer, module, bom.rc_receiver, bom.telemetry_link)


def legacy_tray(sizing: SizingOutput) -> PlacedComponent:
    """The lumped tray of a pre-avionics BOM: the avionics, systems and wiring sizing booked, one box at
    AVIONICS_TRAY_DENSITY_KG_M3."""
    mass: float = sizing.avionics_mass_kg + booked_systems_kg(sizing.empty_mass_breakdown, sizing.mtow_kg)
    unit: float = (mass / AVIONICS_TRAY_DENSITY_KG_M3 / float(np.prod(AVIONICS_TRAY_ASPECT))) ** (1 / 3)
    lx, ly, lz = (a * unit for a in AVIONICS_TRAY_ASPECT)
    return PlacedComponent(LEGACY_TRAY_NAME, "box", mass, (lx, ly, lz), (0.0, 0.0, 0.0))


def _radial(size: Size3) -> float:
    """Radial extent of an envelope on the axis (as PlacedComponent.radial_extent_m for a box)."""
    return math.hypot(size[1], size[2]) / 2.0


def _bay_layout(sizing: SizingOutput, bom: SelectedBOM) -> BayLayout:
    """The lanes sizing chose for the bay (`SizingOutput.avionics_lanes`, a flat pod's choice); without one, two when
    that bay is no wider (radially) than the battery or a single lane already is, else one."""
    single, double = bay_layouts(_bay_boxes(sizing, bom))
    if sizing.avionics_lanes is not None:
        return single if sizing.avionics_lanes == 1 else double
    b = bom.battery
    allowed: float = max(_radial((b.length_m, b.width_m, b.height_m)), _radial(single.size_m))
    return double if _radial(double.size_m) <= allowed and double.size_m[0] < single.size_m[0] else single


def avionics_bay(sizing: SizingOutput, bom: SelectedBOM) -> AvionicsBay:
    """The bay: the named boxes on a common floor, in the lanes `_bay_layout` gives (a shorter bay leaves the battery
    more room to balance); plus the booked systems and wiring mass. A pre-avionics BOM gets its lumped tray as the only
    member."""
    if not has_named_avionics(bom):
        tray = legacy_tray(sizing)
        return AvionicsBay(tray, (tray,))
    layout = _bay_layout(sizing, bom)
    members = tuple(PlacedComponent(name, "box", mass, size, center) for (name, mass, size), center in layout.placed)
    breakdown = sizing.empty_mass_breakdown
    systems: float = breakdown.get("systems", SYSTEMS_FRACTION * sizing.mtow_kg)
    wiring: float = booked_systems_kg(breakdown, sizing.mtow_kg) - systems
    envelope = PlacedComponent(BAY_NAME, "box", sum(m.mass_kg for m in members) + systems + wiring, layout.size_m,
                               (0.0, 0.0, 0.0))
    return AvionicsBay(envelope, members, systems, wiring)


# ------------------------------------------------------------------------------------------- GPS ---
def _reaches_the_mast(item: PlacedComponent, base_z_m: float) -> bool:
    """An external payload (the chin turret) always blocks the mast's band; an internal one only when its top comes
    within COMPONENT_GAP_M of the mast's foot."""
    return not item.is_internal or item.center_m[2] + item.size_m[2] / 2 + COMPONENT_GAP_M > base_z_m


def _blocked_bands(bom: SelectedBOM, layout: AircraftLayout, base_z_m: float,
                   payload_item: Optional[PlacedComponent] = None,
                   lids: Sequence[Band] = ()) -> list[Band]:
    """(what, x0, x1) bands of the pod top the GPS mast must stay clear of. `payload_item`: the payload where the
    packer placed it (default `payload(bom, layout)`). `lids`: the kit's hatches (`fabrication.hatch.Hatch.lid_m`)."""
    wing = layout.wing
    item = payload(bom, layout) if payload_item is None else payload_item
    root = [("wing root", wing.x_le_root_m, wing.x_le_root_m + wing.root_chord_m)] if layout.pod.is_round else []
    bands = [*root, *lids]
    # In a blunt nose the screws of a camera's plate go in through the top over it (`fabrication.nose_mount`).
    if _reaches_the_mast(item, base_z_m) or (layout.pod.has_blunt_nose and not item.is_internal):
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
           payload_item: Optional[PlacedComponent] = None, lids: Sequence[Band] = ()) -> float:
    """Mast centre x in the constant section clear of every blocked band, nearest the wing trailing edge, or on a pod
    with a blunt nose the foremost; in a flat pod without such a place, where only the mast is clear of the lids, or on
    the gentle taper just ahead of the section."""
    start, end = layout.pod.constant_section_m
    lo, hi = start + half_m, end - half_m
    if hi < lo:
        raise AvionicsPlacementError(
            f"no room on the pod top for the GPS mast: the constant section ({hi - lo + 2 * half_m:.3f} m) is shorter "
            f"than the {2 * half_m:.3f} m GPS footprint")
    bands = _blocked_bands(bom, layout, base_z_m, payload_item, lids)
    wing = layout.wing
    preferred: float = wing.x_le_root_m + wing.root_chord_m + COMPONENT_GAP_M + half_m
    gap = COMPONENT_GAP_M
    if layout.pod.has_blunt_nose:  # as far forward as it can, for the balance
        preferred = lo

    def free_between(x0: float, x1: float, off_lids_m: float = half_m) -> list[float]:
        reach = [(off_lids_m if band in lids else half_m, band) for band in bands]
        return [float(x) for x in np.linspace(x0, x1, GPS_SCAN_POINTS)
                if all(x + half + gap <= b0 or x - half >= b1 + gap for half, (_, b0, b1) in reach)]
    free = free_between(lo, hi)
    if not free and not layout.pod.is_round:
        free = free_between(lo, hi, 0.5 * GPS_MAST_SIDE_M)
        if not free and not layout.pod.has_blunt_nose:  # whose front edges are too round for a foot
            free = free_between(layout.pod.breaks[0][0] + half_m, lo)
    if not free:
        names = ", ".join(f"{what} {b0:.3f}-{b1:.3f} m" for what, b0, b1 in bands)
        raise AvionicsPlacementError(
            f"no clear spot on the pod top for the GPS mast: the constant section {lo - half_m:.3f}-"
            f"{hi + half_m:.3f} m is blocked by {names}")
    return min(free, key=lambda x: abs(x - preferred))


def gps_parts(bom: SelectedBOM, layout: AircraftLayout,
              payload_item: Optional[PlacedComponent] = None,
              lids: Sequence[Band] = ()) -> tuple[PlacedComponent, PlacedComponent]:
    """(mast, GPS): the mast on its foot on the pod top, the GPS puck on the mast (clear of `payload_item`, the
    placed payload, when it reaches the mast; default `payload(bom, layout)`; and of the hatches' `lids`)."""
    gps = bom.gps
    if gps is None:
        raise ValueError("the BOM has no GPS to place")
    size = part_size(gps, "gps")
    base_z: float = layout.pod.height_m / 2.0 + GPS_MAST_FOOT_M  # the constant section's top
    x: float = _gps_x(bom, layout, max(size[0], GPS_MAST_SIDE_M) / 2.0, base_z, payload_item, lids)
    if x < layout.pod.constant_section_m[0]:  # on the taper: on the top under the mast's own foot, at its higher edge
        base_z = layout.pod.section_at(x + GPS_MAST_SIDE_M / 2.0).half_height_m + GPS_MAST_FOOT_M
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
        if layout.pod.has_blunt_nose:  # beside the leg, on a tube through the cowl (`nose_gear.pitot_tube`)
            return PlacedComponent("pitot", "cylinder", mass, size, (-length / 2.0, *PITOT_BESIDE_LEG_M), False)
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
                      payload_item: Optional[PlacedComponent] = None,
                      lids: Sequence[Band] = ()) -> tuple[PlacedComponent, ...]:
    """The fixed external parts: GPS mast, GPS and (when fitted) the pitot; none for a pre-avionics BOM.
    `payload_item`: the payload where the caller placed it (default `payload(bom, layout)`). `lids`: the kit's hatches,
    which the mast keeps off."""
    if not has_named_avionics(bom):
        return ()
    probe = pitot(bom, layout)
    return (*gps_parts(bom, layout, payload_item, lids), *(() if probe is None else (probe,)))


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
