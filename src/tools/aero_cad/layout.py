"""3D general arrangement derived from the sizing output (SI, x aft from nose, y right, z up).

The layout is the single source of truth for positions: OpenVSP builds the OML from it, Build123d
places ribs/spars from it, and the packer locates components against it. Wing area, span, tail
areas and tail arm are taken verbatim from `SizingOutput` so the 3D model matches the sized design.
"""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.state import SizingOutput, TailSurface
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, camber_at, load_airfoil
from src.tools.aero_cad.root_blend import section_at
from src.tools.database.seed_data import catalog_rows
from src.tools.sizing.layouts import (  # noqa: F401  (re-exported for the kit)
    DEFAULT_WING_STATION,
    HTAIL_ASPECT_RATIO,
    HTAIL_TAPER_RATIO,
    MIN_BOOM_DIAMETER_M,
    QUARTER_CHORD,
    ROTOR_CLEARANCE_FRACTION,
    SPAR_CHORD_STATION,
    TAIL_AIRFOIL_NAME,
    TAIL_BOOM_START_FRACTION,
    VTAIL_ASPECT_RATIO,
    VTAIL_TAPER_RATIO,
    WING_TAPER_RATIO,
    LayoutSpec,
    has_tail_boom,
    layout_spec,
    lift_boom_geometry,
    lift_rotor_half_spacing_m,
    pod_boom_diameter_m,
    pusher_mount_length_m,
    pusher_tail_gap_m,
    tail_boom_root_m,
    boom_past_tail_m,
    tail_root_leading_edge_m,
    tail_sweep_deg,
    trapezoid_mac_m,
    trapezoid_mac_station_m,
    trapezoid_root_chord_m,
)
from src.tools.sizing.pod_record import sized_pod, wing_joint_of
from src.tools.sizing.pod_shape import POD_PROFILE, PodShape
from src.tools.sizing.wing_seat import SOCKET_OD_STEP_MAX_M, WingJoint, wing_z_root_m

WING_DIHEDRAL_DEG: Final[float] = 3.0
WING_STATION_BOUNDS: Final[tuple[float, float]] = (0.10, 0.70)
# Balance search (and the kit pod's wing-box check at each). 0.60 and 0.65 since Task 11b: an internal payload moves
# the balanced station aft (Task 11b: g1_vtail with a 1 kg internal payload balanced near 0.59).
WING_STATION_SCAN: Final[tuple[float, ...]] = (0.15, 0.20, 0.25, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65)
VERTICAL_DIHEDRAL_DEG: Final[float] = 90.0  # a tail surface at this dihedral is a fin


NOSE_BAY_START_FRACTION: Final[float] = 0.04  # the payload (gimbal) bay starts this far aft of the nose
FUSELAGE_PROFILE: Final[tuple[tuple[float, float], ...]] = POD_PROFILE  # (x/L, share of the full section)
CONSTANT_SECTION_FRACTION: Final[float] = 0.55  # full-diameter part of the pod (0.25 L - 0.80 L)
# Where the full-diameter section starts and ends, as fractions of the pod length (from FUSELAGE_PROFILE).
FUSELAGE_CONSTANT_SECTION: Final[tuple[float, float]] = (FUSELAGE_PROFILE[1][0], FUSELAGE_PROFILE[2][0])

# Control surfaces (shared by OpenVSP and the laser-cut kit): span fractions and chord fractions aft of the hinge.
AILERON_ETA: Final[tuple[float, float]] = (0.55, 0.95)
AILERON_CHORD_FRACTION: Final[float] = 0.25
TAIL_CONTROL_ETA: Final[tuple[float, float]] = (0.05, 0.95)
TAIL_CONTROL_CHORD_FRACTION: Final[float] = 0.35


@dataclass(frozen=True)
class SurfacePlanform:
    """Trapezoidal lifting surface with a straight leading edge, swept back by `sweep_deg` in the surface's own plane
    (none for a wing or a horizontal tail; `layouts.tail_sweep_deg`). `semi_span_m` is the fin height when
    `is_symmetric` is False (vertical tail)."""

    x_le_root_m: float
    z_root_m: float
    semi_span_m: float
    root_chord_m: float
    tip_chord_m: float
    dihedral_deg: float
    is_symmetric: bool
    sweep_deg: float = 0.0

    @property
    def taper_ratio(self) -> float:
        return self.tip_chord_m / self.root_chord_m

    @property
    def area_m2(self) -> float:
        sides: int = 2 if self.is_symmetric else 1
        return sides * 0.5 * (self.root_chord_m + self.tip_chord_m) * self.semi_span_m

    @property
    def mac_m(self) -> float:
        return trapezoid_mac_m(self.root_chord_m, self.taper_ratio)

    @property
    def y_mac_m(self) -> float:
        return trapezoid_mac_station_m(self.semi_span_m, self.taper_ratio)

    @property
    def x_ac_m(self) -> float:
        """Aerodynamic centre: quarter-chord of the MAC, whose leading edge the sweep moves back."""
        return self.x_le_at(self.y_mac_m) + QUARTER_CHORD * self.mac_m

    def x_le_at(self, y_m: float) -> float:
        """The leading edge at a span station. Everything that places a chord, a rib, a spar or a hole starts here."""
        return self.x_le_root_m + abs(y_m) * math.tan(math.radians(self.sweep_deg))

    def chord_at(self, y_m: float) -> float:
        frac: float = min(abs(y_m) / self.semi_span_m, 1.0)
        return self.root_chord_m + (self.tip_chord_m - self.root_chord_m) * frac

    def z_at(self, y_m: float) -> float:
        return self.z_root_m + abs(y_m) * math.tan(math.radians(self.dihedral_deg))


@dataclass(frozen=True)
class Boom:
    x_start_m: float
    length_m: float
    diameter_m: float
    y_m: float
    z_m: float
    bore_m: Optional[float] = None  # of the stock tube the design chose; None: by the diameter (`tubes.tail_boom_tube`)

    @property
    def x_end_m(self) -> float:
        return self.x_start_m + self.length_m


@dataclass(frozen=True)
class PlacedTailSurface:
    """A tail surface in the layout. `is_vertical` marks a fin standing on the axis (its planform dihedral
    is then 0: the OpenVSP wing is rotated 90 degrees about x instead)."""

    name: str
    control: str
    planform: SurfacePlanform
    is_vertical: bool = False

    @property
    def dihedral_deg(self) -> float:
        """The true dihedral (what TailSurface.dihedral_deg says): 90 for a fin, else the planform dihedral."""
        return VERTICAL_DIHEDRAL_DEG if self.is_vertical else self.planform.dihedral_deg


@dataclass(frozen=True)
class PropellerStation:
    """Where the cruise propeller sits (hub centre, fuselage axes) and its diameter (0 when the layout was built
    without a BOM: a boom-end pusher's station then has no tail gap or motor mount)."""

    x_m: float
    y_m: float
    z_m: float
    is_pusher: bool
    diameter_m: float = 0.0


@dataclass(frozen=True)
class AircraftLayout:
    pod: PodShape
    wing: SurfacePlanform
    tail_surfaces: tuple[PlacedTailSurface, ...]
    tail_booms: tuple[Boom, ...]
    propeller: PropellerStation
    vtol_booms: tuple[Boom, ...]
    rotor_positions: tuple[tuple[float, float, float], ...]  # hub centres
    rotor_diameter_m: float
    airfoil: str
    wing_station: float
    # The blended wing root (`root_blend`): the wing section's thickness scale at the root, faded to 1 along the span.
    root_thickness_scale: float = 1.0

    @property
    def fuselage_length_m(self) -> float:
        return self.pod.length_m

    @property
    def fuselage_diameter_m(self) -> float:
        """The pod's equivalent diameter (a round pod's own diameter)."""
        return self.pod.equivalent_diameter_m

    def wing_section_at(self, airfoil: AirfoilShape, y_m: float) -> AirfoilShape:
        """The wing's section at span station `y_m`: `airfoil` (the base section) blended by the root thickness
        scale there (`root_blend.section_at`); `airfoil` itself at a scale of 1."""
        if self.root_thickness_scale == 1.0:
            return airfoil
        return section_at(airfoil, self.wing.semi_span_m, y_m, self.root_thickness_scale)

    def _planform_named(self, name: str) -> SurfacePlanform:
        for surface in self.tail_surfaces:
            if surface.name == name:
                return surface.planform
        raise ValueError(f"layout has no tail surface named {name!r}; it has {[t.name for t in self.tail_surfaces]}")

    @property
    def htail(self) -> SurfacePlanform:
        return self._planform_named("htail")

    @property
    def vtail(self) -> SurfacePlanform:
        return self._planform_named("vtail")

    @property
    def tail_boom(self) -> Optional[Boom]:
        """The single centre boom, or None when the empennage sits on the fuselage."""
        return self.tail_booms[0] if self.tail_booms else None

    @property
    def boom_end_point(self) -> Optional[tuple[float, float]]:
        """(x, z) of the underside of the centre boom's end; None on a round pod, whose gear does not look at it. What
        the gear keeps off the ground is `tail_contact.tail_point_of`: on a runway aircraft, the wear strip under it."""
        boom = self.tail_boom
        return None if boom is None or self.pod.is_round else (boom.x_end_m, boom.z_m - 0.5 * boom.diameter_m)


def fuselage_radius_at(layout: AircraftLayout, x_m: float) -> float:
    """Skin radius of a round pod at station x (0 at the nose and tail); a flat pod has none (`PodShape.section_at`)."""
    if not layout.pod.is_round:
        raise ValueError(f"a flat-sided pod ({layout.pod}) has no skin radius: read its section instead")
    return layout.pod.section_at(x_m).half_width_m


def wing_root_z_m(pod: PodShape, airfoil: str, root_thickness_scale: float, root_chord_m: float,
                  joint: Optional[WingJoint]) -> float:
    """The wing root's height on the pod (`wing_seat`). A round pod's does not depend on the airfoil, which is then not
    looked up: an old record may name one this installation does not know. In a flat pod the design's own joint sets it;
    without one (no kit) the fattest sleeve the root can need does, since the spar's tube lies inside the root."""
    if pod.is_round:
        return wing_z_root_m(pod, 0.0, 0.0, WING_DIHEDRAL_DEG)
    shape: AirfoilShape = load_airfoil(airfoil)
    camber_z_m: float = camber_at(shape, SPAR_CHORD_STATION) * root_chord_m
    if joint is None:
        thickness_m: float = root_thickness_scale * shape.thickness_ratio * root_chord_m
        return wing_z_root_m(pod, thickness_m + SOCKET_OD_STEP_MAX_M, camber_z_m, WING_DIHEDRAL_DEG)
    return wing_z_root_m(pod, joint.socket_od_m, camber_z_m, WING_DIHEDRAL_DEG, joint.wood_over_m, joint.boss_m)


def wing_planform(wing_area_m2: float, wingspan_m: float, wing_station: float, pod: PodShape, z_root_m: float
                  ) -> SurfacePlanform:
    """The CAD wing (taper WING_TAPER_RATIO, dihedral WING_DIHEDRAL_DEG) with its leading edge at `wing_station` of
    the pod's length and its root at `z_root_m` (`wing_root_z_m`)."""
    root: float = trapezoid_root_chord_m(wing_area_m2, wingspan_m, WING_TAPER_RATIO)
    return SurfacePlanform(
        x_le_root_m=wing_station * pod.length_m, z_root_m=z_root_m, semi_span_m=wingspan_m / 2, root_chord_m=root,
        tip_chord_m=WING_TAPER_RATIO * root, dihedral_deg=WING_DIHEDRAL_DEG, is_symmetric=True,
    )


def _main_wing(sizing: SizingOutput, wing_station: float, pod: PodShape) -> SurfacePlanform:
    root: float = trapezoid_root_chord_m(sizing.wing_area_m2, sizing.wingspan_m, WING_TAPER_RATIO)
    z_root: float = wing_root_z_m(pod, sizing.airfoil, sizing.root_thickness_scale, root, wing_joint_of(sizing))
    return wing_planform(sizing.wing_area_m2, sizing.wingspan_m, wing_station, pod, z_root)


def _tail_planform(area: float, full_span: float, taper: float, x_ac: float, symmetric: bool, dihedral_deg: float,
                   pod: PodShape) -> SurfacePlanform:
    """Trapezoid of `area` and tip-to-tip `full_span` whose MAC quarter-chord lands on `x_ac`, the way round that this
    pod's tails stand (`layouts.tail_sweep_deg`)."""
    root: float = trapezoid_root_chord_m(area, full_span, taper)
    semi: float = full_span / 2 if symmetric else full_span
    sweep: float = tail_sweep_deg(pod, dihedral_deg, root, taper * root, semi)
    return SurfacePlanform(
        x_le_root_m=tail_root_leading_edge_m(x_ac, root, taper, semi, sweep), z_root_m=0.0,
        semi_span_m=semi, root_chord_m=root, tip_chord_m=taper * root,
        dihedral_deg=0.0, is_symmetric=symmetric, sweep_deg=sweep,
    )


def _legacy_tail_surfaces(sizing: SizingOutput) -> tuple[TailSurface, ...]:
    """Tail of a record saved before `tail_surfaces` existed: H-tail and fin from the area fields."""
    h, v = sizing.horizontal_tail_area_m2, sizing.vertical_tail_area_m2
    arm: float = sizing.tail_arm_m
    return (
        TailSurface(name="htail", control="elevator", area_m2=h, span_m=math.sqrt(h * HTAIL_ASPECT_RATIO),
                    taper_ratio=HTAIL_TAPER_RATIO, dihedral_deg=0.0, arm_m=arm, is_symmetric=True),
        TailSurface(name="vtail", control="rudder", area_m2=v, span_m=math.sqrt(v * VTAIL_ASPECT_RATIO),
                    taper_ratio=VTAIL_TAPER_RATIO, dihedral_deg=VERTICAL_DIHEDRAL_DEG, arm_m=arm, is_symmetric=False),
    )


def place_tail_surfaces(surfaces: tuple[TailSurface, ...], wing: SurfacePlanform, pod: PodShape
                        ) -> tuple[PlacedTailSurface, ...]:
    """Each tail surface with its MAC quarter-chord its arm behind the wing's AC (`_tail_planform`)."""
    placed: list[PlacedTailSurface] = []
    for t in surfaces:
        is_vertical: bool = math.isclose(t.dihedral_deg, VERTICAL_DIHEDRAL_DEG)
        planform = _tail_planform(t.area_m2, t.span_m, t.taper_ratio, wing.x_ac_m + t.arm_m, t.is_symmetric,
                                  t.dihedral_deg, pod)
        if not is_vertical:
            planform = dataclasses.replace(planform, dihedral_deg=t.dihedral_deg)
        placed.append(PlacedTailSurface(t.name, t.control, planform, is_vertical))
    return tuple(placed)


def _place_tail(sizing: SizingOutput, wing: SurfacePlanform, pod: PodShape) -> tuple[PlacedTailSurface, ...]:
    return place_tail_surfaces(sizing.tail_surfaces or _legacy_tail_surfaces(sizing), wing, pod)


def tail_trailing_edge_m(tail: tuple[PlacedTailSurface, ...]) -> float:
    """Aft-most root trailing edge of the tail surfaces; no trailing edge goes further back towards the tip."""
    if not tail:
        raise ValueError("layout has no tail surfaces to size a tail boom for")
    return max(t.planform.x_le_root_m + t.planform.root_chord_m for t in tail)


def _tail_booms(spec: LayoutSpec, pod: PodShape, tail: tuple[PlacedTailSurface, ...],
                propeller_diameter_m: float = 0.0, tube_m: Optional[tuple[float, float]] = None) -> tuple[Boom, ...]:
    """The centre boom from its buried root to the tail trailing edge (plus the propeller gap for a boom-end
    pusher), when `has_tail_boom` (a boom-end pusher's disc ending up ahead of the pod's tail is a clearance
    failure, not a missing boom). `tube_m`: the design's own tube, outside and inside; None: the pod's rule."""
    if spec.booms != "centre":
        raise ValueError(f"no tail-boom placement for {spec.booms!r} booms yet")
    start: float = tail_boom_root_m(pod)
    end: float = tail_trailing_edge_m(tail) + boom_past_tail_m(pod, spec.propeller)
    if spec.propeller == "pusher_boom_end":
        end += pusher_tail_gap_m(propeller_diameter_m)
    if not has_tail_boom(spec, start, end, pod.length_m):
        return ()  # empennage fits on the fuselage itself
    diameter, bore = (pod_boom_diameter_m(pod), None) if tube_m is None else tube_m
    return (Boom(x_start_m=start, length_m=end - start, diameter_m=diameter, y_m=0.0, z_m=0.0, bore_m=bore),)


def _matched_motor_length_m(sizing: SizingOutput) -> float:
    """The matched cruise motor's length; 0 for a record without a match (the mount length's fraction holds then)."""
    match = sizing.propulsion_match
    if match is None:
        return 0.0
    return next((m.length_m for m in catalog_rows("cruise_motors") if m.name == match.cruise_motor), 0.0)


def _propeller_station(spec: LayoutSpec, tail_booms: tuple[Boom, ...], diameter_m: float,
                       motor_length_m: float = 0.0, plate_m: Optional[float] = None) -> PropellerStation:
    """Nose hub for a tractor; for a boom-end pusher, on the boom axis the motor-mount length behind the boom end (at
    least the motor and the mount plate, the run's or else the default sheet, `layouts.pusher_mount_length_m`)."""
    if spec.propeller == "tractor_nose":
        return PropellerStation(x_m=0.0, y_m=0.0, z_m=0.0, is_pusher=False, diameter_m=diameter_m)
    if spec.propeller == "pusher_boom_end":
        boom = tail_booms[0]  # `_tail_booms` always builds a boom-end pusher's boom
        plate = DEFAULT_FABRICATION.sheet_for("plate").thickness_m if plate_m is None else plate_m
        mount_m = pusher_mount_length_m(diameter_m, motor_length_m, plate)
        return PropellerStation(x_m=boom.x_end_m + mount_m, y_m=boom.y_m, z_m=boom.z_m,
                                is_pusher=True, diameter_m=diameter_m)
    raise ValueError(f"propeller placement {spec.propeller!r} is not built yet")


def _vtol_arrangement(sizing: SizingOutput, wing: SurfacePlanform,
                      pod_width_m: float) -> tuple[tuple[Boom, ...], tuple]:
    """Two longitudinal booms carrying four lift rotors, centred on the wing AC so the hover thrust
    centroid sits near the CG, with every disc clear of the wing and fuselage."""
    rotor_d: float = sizing.rotor_diameter_m
    y_boom: float = pod_width_m / 2 + rotor_d / 2 + ROTOR_CLEARANCE_FRACTION * rotor_d
    x_mid: float = wing.x_ac_m
    half: float = lift_rotor_half_spacing_m(rotor_d, wing.root_chord_m, wing.x_le_root_m, x_mid)
    boom_length, boom_d = lift_boom_geometry(rotor_d, wing.root_chord_m, wing.x_le_root_m, x_mid)
    z_hub: float = wing.z_at(y_boom)
    booms = tuple(
        Boom(x_start_m=x_mid - boom_length / 2, length_m=boom_length, diameter_m=boom_d,
             y_m=side * y_boom, z_m=z_hub - boom_d / 2)
        for side in (1.0, -1.0)
    )
    rotors = tuple((x_mid + sign * half, side * y_boom, z_hub) for side in (1.0, -1.0) for sign in (-1.0, 1.0))
    return booms, rotors


def layout_from_sizing(sizing: SizingOutput, wing_station: float = DEFAULT_WING_STATION,
                       min_pod: Optional[PodShape] = None, propeller_diameter_m: float = 0.0,
                       plate_m: Optional[float] = None) -> AircraftLayout:
    """General arrangement for `sizing`. `wing_station` slides the wing+tail group along the
    fuselage; `min_pod` grows the pod in each dimension it exceeds, so the internal COTS parts fit (SRS 4.3: the
    pod is sized to house payload, tank and avionics). Tail arm stays the sized absolute value.
    `propeller_diameter_m` (the BOM's cruise propeller) sets a boom-end pusher's tail gap and motor mount."""
    lo, hi = WING_STATION_BOUNDS
    if not lo <= wing_station <= hi:
        raise ValueError(f"wing_station {wing_station:.3f} must be within [{lo}, {hi}] of fuselage length")
    sized: PodShape = sized_pod(sizing)
    pod: PodShape = sized if min_pod is None else sized.grown_to(min_pod)
    wing: SurfacePlanform = _main_wing(sizing, wing_station, pod)
    tail = _place_tail(sizing, wing, pod)
    spec: LayoutSpec = layout_spec(sizing.airframe_layout)
    tail_booms = _tail_booms(spec, pod, tail, propeller_diameter_m, sizing.tail_boom_tube_m)
    is_quad: bool = sizing.airframe_topology == "quadplane_vtol"
    booms, rotors = _vtol_arrangement(sizing, wing, pod.width_m) if is_quad else ((), ())
    return AircraftLayout(
        pod=pod, wing=wing, tail_surfaces=tail, tail_booms=tail_booms,
        propeller=_propeller_station(spec, tail_booms, propeller_diameter_m, _matched_motor_length_m(sizing), plate_m),
        vtol_booms=booms, rotor_positions=rotors, rotor_diameter_m=sizing.rotor_diameter_m if is_quad else 0.0,
        airfoil=sizing.airfoil, wing_station=wing_station, root_thickness_scale=sizing.root_thickness_scale,
    )
