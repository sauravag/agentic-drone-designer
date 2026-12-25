"""A discrete part as a placed solid (the packer's unit), its overlap volume and the payload (inside the constant
section, or the chin turret when it hangs outside): the base that both `components` (the propulsion and slider parts,
collision checks) and `electrical.placement` (the named avionics) build on, so neither imports the other's module to
get it."""

import math
from dataclasses import dataclass, replace
from typing import Final, Literal, Optional, Sequence

import build123d as bd

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, DEFAULT_FUSELAGE_COVER_THICKNESS_M
from src.schemas.payload_mount import is_internal_mount, mount_has_window, mount_of
from src.tools.aero_cad import mass_properties as mp
from src.tools.clearances import COMPONENT_GAP_M, MIN_WEB_M  # noqa: F401  (re-exported: its old home)
from src.tools.aero_cad.layout import (  # noqa: F401  (NOSE_BAY_START_FRACTION re-exported)
    NOSE_BAY_START_FRACTION,
    AircraftLayout,
)
from src.tools.gear import NOSE_CAMERA_BEHIND_M
from src.tools.sizing.pod_shape import PodShape

PAYLOAD_NAME: Final[str] = "payload"
HAND_LAUNCH: Final[str] = "hand"  # `SizingOutput.launch_method` of an aircraft that lands on its belly
PAYLOAD_SCAN_POINTS: Final[int] = 200  # candidate internal-payload stations across the constant section
# Float tolerance on the sliders' free run (Task 11c): required_fuselage_length_m sizes the section exactly, so the run
# beside a payload at a section end equals the reserve and rounding left it 1e-16 short (g1 + SIGINT receiver).
RUN_TOL_M: Final[float] = 1e-9
CAMERA_BEHIND_FIREWALL_M: Final[float] = NOSE_CAMERA_BEHIND_M  # behind the leg's coil and seats (`nose_leg_parts`)
SCREW_HEAD_M: Final[float] = 0.003  # stand-in: room over a camera's plate for the heads of its screws

Kind = Literal["box", "cylinder"]


@dataclass(frozen=True)
class PlacedComponent:
    name: str
    kind: Kind  # cylinders lie along x: size = (length, diameter, diameter)
    mass_kg: float
    size_m: tuple[float, float, float]
    center_m: tuple[float, float, float]
    is_internal: bool = True  # must sit inside the fuselage skin
    has_window: bool = False  # an internal part that looks out through a belly window

    @property
    def x_min(self) -> float:
        return self.center_m[0] - self.size_m[0] / 2

    @property
    def x_max(self) -> float:
        return self.center_m[0] + self.size_m[0] / 2

    @property
    def radial_extent_m(self) -> float:
        """Largest distance from the fuselage axis to any point of the part's cross-section."""
        _, ly, lz = self.size_m
        offset: float = math.hypot(self.center_m[1], self.center_m[2])
        return offset + (ly / 2 if self.kind == "cylinder" else math.hypot(ly, lz) / 2)

    def at_x(self, x_center: float) -> "PlacedComponent":
        return replace(self, center_m=(x_center, self.center_m[1], self.center_m[2]))

    def solid(self) -> bd.Solid:
        lx, ly, lz = self.size_m
        if self.kind == "cylinder":
            plane = bd.Plane(origin=(self.x_min, self.center_m[1], self.center_m[2]), z_dir=(1, 0, 0))
            return bd.Solid.make_cylinder(ly / 2, lx, plane)
        corner = (self.x_min, self.center_m[1] - ly / 2, self.center_m[2] - lz / 2)
        return bd.Solid.make_box(lx, ly, lz, bd.Plane(origin=corner))

    def mass_item(self) -> mp.MassItem:
        if self.kind == "cylinder":
            return mp.cylinder_item(self.name, self.mass_kg, self.center_m, self.size_m[0], self.size_m[1])
        return mp.box_item(self.name, self.mass_kg, self.center_m, self.size_m)


def overlap_volume_m3(a: bd.Shape, b: bd.Shape) -> float:
    """Volume of `a ∩ b`. build123d returns a Shape, a ShapeList (possibly empty) or None."""
    common = a.intersect(b)
    if common is None:
        return 0.0
    shapes = common if isinstance(common, (list, tuple)) else [common]
    return float(sum(s.volume for s in shapes))


# May a camera taller than the pod hang below the belly of an aircraft that lands on it? The user was asked on
# 2026-12-22 and 2026-12-24 and has not answered: until then it stays flush. Only this line decides it.
HAND_LAUNCHED_CAMERA_HANGS: Final[bool] = False


def hung_camera_top_m(pod: PodShape) -> float:
    """The camera's top in a blunt nose: right under its plate (`fabrication.nose_mount`), which lies as high as the
    heads of the screws in it and the pod's rounded upper corners let the hangers' tabs reach."""
    room = pod.full_section.inset(DEFAULT_FUSELAGE_COVER_THICKNESS_M)
    sheet: float = DEFAULT_FABRICATION.sheet_for("plate").thickness_m
    into_corner: float = max(room.corner_radius_m - sheet, 0.0)  # of the cheeks' inner faces
    side_m: float = room.half_height_m - room.corner_radius_m + math.sqrt(room.corner_radius_m**2 - into_corner**2)
    return min(room.half_height_m - SCREW_HEAD_M, side_m) - sheet


def _chin_z_m(pod: PodShape, x_m: float, height_m: float, hand_launched: bool) -> float:
    """Flush with the belly. In a flat pod too low for the camera it hangs from the nose's inner top instead (at the
    middle of its bay, less the cover and a web), unless the aircraft lands on its belly."""
    if pod.has_blunt_nose:
        return hung_camera_top_m(pod) - height_m / 2
    flush: float = -pod.height_m / 2 + height_m / 2
    if pod.is_round or (hand_launched and not HAND_LAUNCHED_CAMERA_HANGS):
        return flush
    inside_m: float = pod.section_at(x_m).half_height_m - DEFAULT_FUSELAGE_COVER_THICKNESS_M - MIN_WEB_M
    return min(flush, inside_m - height_m / 2)


def chin_centre_m(pod: PodShape, size_m: tuple[float, float, float],
                  hand_launched: bool = False) -> tuple[float, float, float]:
    """Where a payload of `size_m` outside the pod has its centre."""
    # PHASE B SEAM: the external turret placement replaces this
    front: float = NOSE_BAY_START_FRACTION * pod.length_m
    if pod.has_blunt_nose:  # behind the firewall's two sheets and clear of the leg's spring (`nose_leg_parts`)
        front = pod.nose_length_m + 2 * DEFAULT_FABRICATION.sheet_for("bulkhead").thickness_m + CAMERA_BEHIND_FIREWALL_M
    x: float = front + size_m[0] / 2
    return x, 0.0, _chin_z_m(pod, x, size_m[2], hand_launched)


def chin_payload(bom: SelectedBOM, layout: AircraftLayout, hand_launched: bool = False) -> PlacedComponent:
    """The chin payload at the booked mass (ruling K-17), in its catalogue envelope."""
    p = bom.built_payload
    size: tuple[float, float, float] = (p.length_m, p.width_m, p.height_m)
    return PlacedComponent(PAYLOAD_NAME, "box", p.mass_kg, size, chin_centre_m(layout.pod, size, hand_launched), False)


Band = tuple[float, float]


def _overlaps(a: Band, b: Band) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _longest_free_run_m(blocked: Sequence[Band], x0: float, x1: float) -> float:
    """Longest stretch of [x0, x1] that no blocked band covers."""
    best, cursor = 0.0, x0
    for lo, hi in sorted(blocked):
        best = max(best, min(lo, x1) - cursor)
        cursor = max(cursor, hi)
    return max(best, x1 - cursor)


def internal_payload_stations(length_m: float, layout: AircraftLayout) -> list[float]:
    """Candidate centre x of an internal payload `length_m` long, nearest the constant section's centre first: the
    centre and PAYLOAD_SCAN_POINTS stations spread over the section with COMPONENT_GAP_M kept at its ends. Only the
    centre when the payload is longer than the section (fits_section / containment report it)."""
    gap: float = COMPONENT_GAP_M
    x0, x1 = layout.pod.constant_section_m
    centre, half = (x0 + x1) / 2, length_m / 2
    lo, hi = x0 + gap + half, x1 - gap - half
    if hi < lo:
        return [centre]
    step: float = (hi - lo) / (PAYLOAD_SCAN_POINTS - 1)
    stations = [lo + i * step for i in range(PAYLOAD_SCAN_POINTS)] + [min(max(centre, lo), hi)]
    return sorted(stations, key=lambda x: (abs(x - centre), x))


def internal_payload_x_m(length_m: float, layout: AircraftLayout, keep_clear: Sequence[PlacedComponent],
                         reserve_m: float, stations: Optional[Sequence[float]] = None) -> float:
    """Centre x of an internal payload `length_m` long in the constant section: of `stations` (default
    `internal_payload_stations`, nearest the centre first) the first that clears every internal `keep_clear` part by
    a gap and leaves a free run of at least `reserve_m` (the sliders' run), else the first clear one, else the first
    station (it does not fit: the collision count reports it)."""
    gap: float = COMPONENT_GAP_M
    x0, x1 = layout.pod.constant_section_m
    half: float = length_m / 2
    candidates = internal_payload_stations(length_m, layout) if stations is None else list(stations)
    bands: list[Band] = [(o.x_min - gap, o.x_max + gap) for o in keep_clear if o.is_internal]
    clear = [x for x in candidates if not any(_overlaps(b, (x - half, x + half)) for b in bands)]
    roomy = (x for x in clear  # RUN_TOL_M: a pod sized exactly for the payload and the sliders has no slack to round
             if _longest_free_run_m([*bands, (x - half - gap, x + half + gap)], x0, x1) + RUN_TOL_M >= reserve_m)
    return next(roomy, clear[0] if clear else candidates[0])


def internal_payload_box(bom: SelectedBOM) -> Optional[PlacedComponent]:
    """The payload's box on the axis at x = 0 when it rides inside the pod (looking out through a belly window when
    its sensor needs one), else None (an external turret: `chin_payload`)."""
    p = bom.built_payload
    mount = mount_of(p)
    if not is_internal_mount(mount):
        return None
    return PlacedComponent(PAYLOAD_NAME, "box", p.mass_kg, (p.length_m, p.width_m, p.height_m), (0.0, 0.0, 0.0),
                           is_internal=True, has_window=mount_has_window(mount))


def payload(bom: SelectedBOM, layout: AircraftLayout, keep_clear: Sequence[PlacedComponent] = (),
            reserve_m: float = 0.0, x_m: Optional[float] = None, hand_launched: bool = False) -> PlacedComponent:
    """The payload at the booked mass (ruling K-17), in its catalogue envelope: an internal one on the axis in the
    constant section, at `x_m` when given (the station the packer solved), else at `internal_payload_x_m` (clear of
    `keep_clear` with `reserve_m` left for the sliders); an external one at the chin (`chin_payload`, whatever
    `x_m`: the turret's station is fixed; how low it hangs may depend on `hand_launched`)."""
    box = internal_payload_box(bom)
    if box is None:
        return chin_payload(bom, layout, hand_launched)
    x: float = internal_payload_x_m(box.size_m[0], layout, keep_clear, reserve_m) if x_m is None else x_m
    return box.at_x(x)
