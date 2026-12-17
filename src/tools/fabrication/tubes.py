"""Stock-tube spar and socket sizing, and the tube structural checks, for the laser-cut airframe kit.

Picks carbon tubes from stock so the spar survives every load case at each station, stepping down telescopically
where the wing thins. A load case is a (bending moment, torque) pair; a tube passes when the interaction
FS * sqrt((sigma / sigma_allow)^2 + (tau / tau_allow)^2) <= 1 (R25), which with no torque is the plain bending rule:
- flight: the exact elliptic moment (R4) with the wing's aerodynamic torque (Cm0 plus the lift's offset from the
  spar, integrated from the tip inboard, at the manoeuvre dynamic pressure, R30);
- hover (quadplane): the boom reaction moment with the pitch-control torque of one rotor at full thrust and its
  fore/aft partner at zero, carried inboard of the boom clamp.
Also here: the centreline overwrap's record (R24/R29; it is sized in `overwrap`), the tail-surface load (R35) that
the tail-boom check (R26) and the tail spars use, the loads each wing-box plate bears (R27/R32) and the anti-rotation
pin that reacts the spar's root torque (R31). All values SI. Must not import from the schemas' consumers.

Limitations:
- R30: flight loads use q at max(V_A, the loiter speed). SizingOutput now carries v_cruise_ms, but the strength
  torsion and tail loads still use that max, so a design cruising faster than V_A = V_stall sqrt(n_limit) has them
  under-estimated.
- R35: a tail surface's load is q_A S CL_max with no extra n_limit factor (CL_max at V_A is already the ceiling of
  tail lift). High-speed gust cases on the tails are not modelled and could exceed it.
"""

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Final, Iterable, Optional, Sequence, TypeVar

import numpy as np

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import MIN_BOOM_DIAMETER_M, QUARTER_CHORD, AircraftLayout, PlacedTailSurface
from src.tools.aero_cad.structure import RIB_PITCH_M, SPAR_CHORD_STATION
from src.tools.fabrication.bolt_stock import DEFAULT_BOLT, BoltPlan
from src.tools.fabrication.limit_text import limit_texts
from src.tools.fabrication.spar_inserts import SparInsert, tube_size_label
from src.tools.sizing.aero_model import air_properties
from src.units import G0

if TYPE_CHECKING:  # wing_stiffness imports this module
    from src.tools.fabrication.wing_stiffness import WingStiffness

MIN_WEB_M: Final[float] = 0.002  # wood left above and below the spar tube
# EPP left above and below a foam core's spar channel (estimate, flagged: the wood web's 2 mm; the foam faces are
# taped over, and no bending or torsion is credited to the foam either way).
FOAM_CHANNEL_WALL_M: Final[float] = 0.002
FIT_EPS_M: Final[float] = 1e-9  # float tolerance on diameter comparisons
RATIO_EPS: Final[float] = 1e-9  # float tolerance on the interaction ratio's limit of 1
HALF_WING_FRACTION: Final[float] = 0.5  # one wing carries half the weight
ELLIPTIC_MOMENT_FACTOR: Final[float] = 2.0 / (3.0 * math.pi)  # prefactor of the exact elliptic moment
ELLIPTIC_SQUARE_OFFSET: Final[float] = 2.0
ELLIPTIC_ACOS_FACTOR: Final[float] = 3.0
ELLIPTIC_LIFT_FACTOR: Final[float] = 4.0 / math.pi  # L'(y) = (4 P / pi b) sqrt(1 - xi^2) integrates to P
BISECTION_ITERATIONS: Final[int] = 50
HOVER_ARMS: Final[int] = 2  # two booms' thrust reacts through the spar per side
HOVER_SHARE: Final[float] = 0.25  # each motor carries a quarter of the weight
ROOT_SPAN_M: Final[float] = 0.0
BOOM_DEFLECTION_FRACTION: Final[float] = 0.01  # R22: lift-boom tip deflection limit, fraction of its arm
CANTILEVER_DEFLECTION_FACTOR: Final[float] = 3.0  # tip load: delta = P L^3 / (3 E I)
DYNAMIC_PRESSURE_FACTOR: Final[float] = 0.5  # q = rho V^2 / 2
SEA_LEVEL_DENSITY_KG_M3: Final[float] = air_properties(0.0)[0]  # SizingOutput.v_stall_ms is a sea-level speed
AIRFOIL_CM0_DEFAULT: Final[float] = -0.10  # no airfoil Cm0 in SizingOutput: conservative for cambered UAV sections
AC_CHORD_FRACTION: Final[float] = QUARTER_CHORD  # aerodynamic centre of the section
TORQUE_INTEGRATION_STEPS: Final[int] = 400  # midpoint rule, tip to station
SIDE_LOAD_EPS: Final[float] = 1e-9  # |sin G| below this: a flat tail panel, no side load
TAIL_CL_MAX: Final[float] = 1.0  # tail surface (NACA 0010, low Re, finite span) maximum lift coefficient
WRAP_LAP_DIAMETERS: Final[float] = 2.0  # the overwrap laps at least 2 socket OD onto each side
WRAP_SIDES: Final[int] = 2  # the wrap laps both socket tubes
NOMINAL_PIN_ROD_M: Final[float] = 0.004  # geometry-only callers' pin (no torsion: NOMINAL_PIN); not the ladder's start
PIN_CHORD_FRACTION: Final[float] = 0.70  # the pin's first (aftmost) chord station; `pin_station` may step it forward
BOSS_THICKNESS_FACTOR: Final[float] = 2.0  # a boss doubler doubles the bearing thickness


class KitUnavailable(Exception):
    """The airframe cannot be built from stock; the message is user-facing."""


def rollup_state(refusal: KitUnavailable) -> Optional[dict[str, tuple]]:
    """The state `all_refused` adds to a refusal (each other root's cause, `root_causes`), for the custom
    `__reduce__` of a refusal with keyword-only attributes: pickle and copy restore it (Task 6g ruling); None
    without."""
    causes = getattr(refusal, "root_causes", None)
    return None if causes is None else {"root_causes": causes}


class InsertionRefusal(KitUnavailable):
    """R14: the spar root does not reach far enough into its socket (`check_insertion`). `cause` "insertion" and the
    needed vs available insertion (skin to centreline) let Task 6g's critic read it as a wing spar refusal at the root,
    which a wider pod relieves."""

    cause: Final[str] = "insertion"

    def __init__(self, message: str, *, needed_m: float, available_m: float) -> None:
        super().__init__(message)
        self.needed_m, self.available_m = needed_m, available_m

    @property
    def shortfall(self) -> float:
        return self.needed_m / self.available_m if self.available_m > 0.0 else math.inf

    def with_message(self, message: str) -> "InsertionRefusal":
        """The same refusal with a longer text (`all_refused`)."""
        return InsertionRefusal(message, needed_m=self.needed_m, available_m=self.available_m)

    def __reduce__(self) -> tuple:  # copy and pickle: the keyword-only attributes are not in `args`
        return _rebuilt_insertion, (str(self), self.needed_m, self.available_m), rollup_state(self)


def _rebuilt_insertion(message: str, needed_m: float, available_m: float) -> InsertionRefusal:
    return InsertionRefusal(message, needed_m=needed_m, available_m=available_m)


class SocketRefusal(KitUnavailable):
    """No stock tube sleeves the spar root as a fuselage socket and carries the centreline moment (`pick_socket`).
    Cause "socket" with no multiplier (Task 6g ruling on concern 3: under overload it is a wing capacity refusal); it
    ranks as a plain refusal in `all_refused` (an insert root's is `spar_insert_plan.socket_refusal`, rank 1)."""

    cause: Final[str] = "socket"


class StationRefusal(KitUnavailable):
    """A wing-box refusal that depends on the pin and bolt stations (the station search tries the next one)."""


class PinOverload(KitUnavailable):
    """No stock rod, even with boss doublers, bears the anti-rotation pin's load (`pin_for_load`)."""


@dataclass(frozen=True)
class SparSegment:
    """One telescoping member from y_start_m to y_end_m, with its bonded flush inserts (none unless the plain tube
    fails at its inboard station: `attach_inserts`). `sleeved` (the EPP root only, `spar_insert_plan.sleeved_members`):
    this member is a bonded sleeve over the next member, which runs through it from the centreline as `inserts[0]`,
    one piece with no R18 overlap; beyond the credit the next member carries alone."""

    tube: TubeStock
    y_start_m: float
    y_end_m: float
    inserts: tuple[SparInsert, ...] = ()
    sleeved: bool = False


@dataclass(frozen=True)
class SparPlan:
    segments: tuple[SparSegment, ...]
    socket: TubeStock
    joint_y_m: float
    insertion_m: float
    centre_moment_nm: float  # socket moment at the centreline (worse of flight and hover): sizes the overwrap
    pin: "PinPlan"  # anti-rotation pin sized for the root torque (R31)
    stiffness: Optional["WingStiffness"] = None  # set by `stiffen_spar` (R43-R45); `plan_spar` is strength-only
    dbox_thickness_m: Optional[float] = None  # the balsa D-box (R45) sheet from the ladder; None: no D-box
    # Wing rib stations of one panel, moved clear of the lift-boom clamps (set by `build_kit.stiffened_spar_plan`);
    # empty for a strength-only plan, whose ribs sit at the nominal pitch.
    rib_stations_m: tuple[float, ...] = ()
    bolt: BoltPlan = DEFAULT_BOLT  # the R36 wing bolt's size and station (K-45: `pin_station` picks them)

    @property
    def dbox(self) -> bool:
        """The balsa D-box (R45) is fitted."""
        return self.dbox_thickness_m is not None


def member_at(segments: Sequence[SparSegment], s_m: float) -> TubeStock:
    """The member at station s (the inboard one on a step); ValueError when no segment holds it."""
    for segment in segments:
        if segment.y_start_m - FIT_EPS_M <= s_m <= segment.y_end_m + FIT_EPS_M:
            return segment.tube
    raise ValueError(f"no spar member at s = {s_m:.4f} m")


def spar_member_at(spar: SparPlan, y_m: float) -> TubeStock:
    """The spar member at y (the inboard one on a step); the socket stays inside the fuselage. The plain tube: the
    stiffness and flutter paths do not credit inserts (spec addendum)."""
    return member_at(spar.segments, y_m)


@dataclass(frozen=True)
class PinPlan:
    """Anti-rotation pin (R31): rod diameter, the bearing load it carries (root torque / pin arm), whether the
    wing-box plate and the wing root doubler need pin boss doublers, and the chord station of its line (K-40: the
    kit steps it forward from PIN_CHORD_FRACTION until the root doubler's pin hole passes, `pin_station`)."""

    rod_m: float
    load_n: float
    plate_boss: bool
    root_boss: bool
    chord_fraction: float = PIN_CHORD_FRACTION


@dataclass(frozen=True)
class PlateLoads:
    """Loads a wing-box plate carries at the socket: the wing's shear in bearing (R27) and the downward load on the
    web under the socket (R32)."""

    shear_n: float
    down_n: float


NO_PLATE_LOADS: Final[PlateLoads] = PlateLoads(shear_n=0.0, down_n=0.0)  # geometry-only callers
NOMINAL_PIN: Final[PinPlan] = PinPlan(rod_m=NOMINAL_PIN_ROD_M, load_n=0.0, plate_boss=False, root_boss=False)


@dataclass(frozen=True)
class SparTorsion:
    """Spar torque sources (R25): the flight torque at a span station, and the hover pitch-control torque carried
    inboard of the boom clamp with the single full-thrust rotor that causes it."""

    flight_torque_at: Callable[[float], float]
    hover_torque_nm: float
    hover_thrust_n: float


@dataclass(frozen=True)
class Overwrap:
    """Wet-laid carbon cloth over the centreline socket mitre (R24): `layers` x `layer_thickness_m` on the socket
    OD, lapping `lap_m` onto each socket tube; `od_m` is the wrapped outer diameter."""

    layers: int
    layer_thickness_m: float
    lap_m: float
    od_m: float
    mass_kg: float


LoadCase = tuple[float, float]  # (bending moment N m, torque N m)
Built = TypeVar("Built")  # what `lightest_buildable` builds from a root


# ------------------------------------------------------------------------------------- stresses ---
def elliptic_root_moment_nm(lift_n: float, semi_span_m: float, y_m: float) -> float:
    """Bending moment at station y (from the panel's root line) of a panel carrying `lift_n` spread elliptically
    over its semi-span b: M = (2 P b / 3 pi) [(2 + xi^2) sqrt(1 - xi^2) - 3 xi acos(xi)], xi = y / b."""
    xi = min(max(y_m / semi_span_m, 0.0), 1.0)
    shape = (ELLIPTIC_SQUARE_OFFSET + xi**2) * math.sqrt(1.0 - xi**2) - ELLIPTIC_ACOS_FACTOR * xi * math.acos(xi)
    return ELLIPTIC_MOMENT_FACTOR * lift_n * semi_span_m * shape


def elliptic_moment_nm(mtow_kg: float, n: float, semi_span_m: float, y_m: float) -> float:
    """Wing bending moment at span station y (from the centreline): the elliptic moment of P = n W / 2."""
    return elliptic_root_moment_nm(n * mtow_kg * G0 * HALF_WING_FRACTION, semi_span_m, y_m)


def hover_moment_nm(mtow_kg: float, arm_m: float) -> float:
    """Moment from the motors' thrust on one side acting at the given arm."""
    return HOVER_ARMS * (mtow_kg * G0 * HOVER_SHARE) * max(arm_m, 0.0)


def hover_pitch_torque_nm(thrust_n: float, arm_m: float) -> float:
    """Spar torque when one lift rotor gives `thrust_n` at a fore/aft `arm_m` from the spar and its partner none."""
    return thrust_n * abs(arm_m)


def bending_stress_pa(tube: TubeStock, moment_nm: float) -> float:
    """Outer-fibre bending stress of a tube under a moment."""
    return moment_nm * (tube.od_m / 2.0) / tube.second_moment_m4


def tube_torsional_stiffness_nm2(tube: TubeStock, settings: FabricationSettings) -> float:
    """GJ of a carbon tube or rod: the stock's shear modulus times the section's polar moment."""
    return settings.carbon_shear_modulus_pa * tube.polar_moment_m4


def torsion_stress_pa(tube: TubeStock, torque_nm: float) -> float:
    """Outer-fibre shear stress of a tube under a torque: tau = T (OD / 2) / J."""
    return abs(torque_nm) * (tube.od_m / 2.0) / tube.polar_moment_m4


def interaction_ratio(sigma_pa: float, tau_pa: float, settings: FabricationSettings) -> float:
    """FS sqrt((sigma / sigma_allow)^2 + (tau / tau_allow)^2): at most 1 passes (R25)."""
    return settings.safety_factor * math.hypot(sigma_pa / settings.sigma_allow_pa,
                                               tau_pa / settings.carbon_shear_allow_pa)


def interaction_ok(sigma_pa: float, tau_pa: float, settings: FabricationSettings) -> bool:
    return interaction_ratio(sigma_pa, tau_pa, settings) <= 1.0 + RATIO_EPS


def tube_ratio(tube: TubeStock, cases: tuple[LoadCase, ...], settings: FabricationSettings) -> float:
    """Governing interaction ratio of a tube over its load cases."""
    return max(interaction_ratio(bending_stress_pa(tube, m), torsion_stress_pa(tube, t), settings) for m, t in cases)


def _passes(tube: TubeStock, cases: tuple[LoadCase, ...], settings: FabricationSettings) -> bool:
    return tube_ratio(tube, cases, settings) <= 1.0 + RATIO_EPS


# -------------------------------------------------------------------------------- flight torque ---
def manoeuvre_dynamic_pressure_pa(v_stall_ms: float, settings: FabricationSettings) -> float:
    """q_max at the manoeuvre speed V_A = V_stall sqrt(n_limit), the full-deflection-at-CL_max case (R30)."""
    v_a = v_stall_ms * math.sqrt(settings.n_limit)
    return DYNAMIC_PRESSURE_FACTOR * SEA_LEVEL_DENSITY_KG_M3 * v_a**2


def flight_dynamic_pressure_pa(sizing: SizingOutput, settings: FabricationSettings) -> float:
    """q_max for flight torsion and tail loads: at V_A (R30), or at the loiter speed if that is faster (module
    docstring: SizingOutput has no cruise or dash speed)."""
    loiter = DYNAMIC_PRESSURE_FACTOR * SEA_LEVEL_DENSITY_KG_M3 * sizing.v_loiter_ms**2
    return max(manoeuvre_dynamic_pressure_pa(sizing.v_stall_ms, settings), loiter)


ChordsAt = Callable[[np.ndarray], np.ndarray]  # a planform's chord at an array of span stations


def aero_torque_nm(mtow_kg: float, semi_span_m: float, chord_at: Callable[[float], float], q_pa: float, y_m: float,
                   settings: FabricationSettings, cm0: float = AIRFOIL_CM0_DEFAULT,
                   spar_fraction: float = SPAR_CHORD_STATION, chords_at: Optional[ChordsAt] = None) -> float:
    """Wing torque about the spar at station y, integrated from the tip inboard: q c^2 |Cm0| per unit span plus the
    limit lift's offset from the spar, n L'(s) |x_spar - x_ac| c (elliptic L'). The two are added as magnitudes
    (conservative: their signs depend on the section and the spar station). `chords_at`, when given, is `chord_at`
    over an array of stations (the same values, evaluated at once: sizing calls this inside its MTOW loop)."""
    if y_m >= semi_span_m:
        return 0.0
    half_lift = settings.n_limit * mtow_kg * G0 * HALF_WING_FRACTION
    offset, step = abs(spar_fraction - AC_CHORD_FRACTION), (semi_span_m - y_m) / TORQUE_INTEGRATION_STEPS
    s = y_m + (np.arange(TORQUE_INTEGRATION_STEPS) + 0.5) * step  # midpoint strips, station to tip
    c = chords_at(s) if chords_at is not None else np.fromiter(map(chord_at, s.tolist()), float, s.size)
    lift = ELLIPTIC_LIFT_FACTOR * half_lift / semi_span_m * np.sqrt(np.maximum(1.0 - (s / semi_span_m) ** 2, 0.0))
    return float(np.sum((q_pa * c * c * abs(cm0) + lift * offset * c) * step))


def load_cases(mtow_kg: float, semi_span_m: float, y_m: float, boom_y_m: Optional[float],
               torsion: Optional[SparTorsion], settings: FabricationSettings) -> tuple[LoadCase, ...]:
    """(moment, torque) cases at station y: flight, then hover when there are lift booms. In hover the moment is the
    larger of the balanced reaction (two rotors at MTOW g / 4) and the single full-thrust rotor; the pitch torque
    acts inboard of the boom clamp."""
    flight_torque = 0.0 if torsion is None else torsion.flight_torque_at(y_m)
    flight = (elliptic_moment_nm(mtow_kg, settings.n_limit, semi_span_m, y_m), flight_torque)
    if boom_y_m is None:
        return (flight,)
    arm = boom_y_m - y_m
    thrust = 0.0 if torsion is None else torsion.hover_thrust_n
    moment = max(hover_moment_nm(mtow_kg, arm), thrust * max(arm, 0.0))
    inboard = torsion is not None and y_m <= boom_y_m + FIT_EPS_M
    return flight, (moment, torsion.hover_torque_nm if inboard else 0.0)


# ---------------------------------------------------------------------------------------- booms ---
def joint_y_m(fuselage_radius_m: float, wing_z_m: float) -> float:
    """Span station where the wing spar meets the fuselage skin."""
    return math.sqrt(max(fuselage_radius_m**2 - wing_z_m**2, 0.0))


def boom_tube(diameter_m: float, settings: FabricationSettings) -> TubeStock:
    """Stock tube for a boom of layout `diameter_m`: the largest tube of at least MIN_BOOM_DIAMETER_M that is no
    wider than the layout boom, or, when the layout boom is thinner than that floor, the smallest floor tube."""
    floor_m = MIN_BOOM_DIAMETER_M - FIT_EPS_M
    within = [t for t in settings.tubes if floor_m <= t.od_m <= diameter_m + FIT_EPS_M]
    if within:
        return within[-1]  # tubes are sorted by OD
    floor = next((t for t in settings.tubes if t.od_m >= floor_m), None)
    if floor is None:
        raise KitUnavailable(f"no stock tube for a {diameter_m * 1e3:.0f} mm boom")
    return floor


def cantilever_deflection_m(tube: TubeStock, load_n: float, arm_m: float, settings: FabricationSettings) -> float:
    """Tip deflection of a tube cantilevered over `arm_m` under a tip load: P L^3 / (3 E I)."""
    stiffness = CANTILEVER_DEFLECTION_FACTOR * settings.carbon_modulus_pa * tube.second_moment_m4
    return load_n * max(arm_m, 0.0) ** 3 / stiffness


def _lift_boom_fits(max_diameter_m: float, settings: FabricationSettings) -> tuple[float, list[TubeStock]]:
    """(cap, the stock tubes of at least MIN_BOOM_DIAMETER_M up to it): no wider than the layout boom, or the floor
    when the layout boom is thinner, in (OD, area) order."""
    floor_m, cap_m = MIN_BOOM_DIAMETER_M - FIT_EPS_M, max(max_diameter_m, MIN_BOOM_DIAMETER_M) + FIT_EPS_M
    return cap_m, sorted((t for t in settings.tubes if floor_m <= t.od_m <= cap_m), key=lambda t: (t.od_m, t.area_m2))


def lift_boom_candidates(thrust_n: float, arm_m: float, max_diameter_m: float,
                         settings: FabricationSettings) -> list[TubeStock]:
    """K-36: every stock tube within the layout boom (`_lift_boom_fits`) that carries one lift motor's thrust at
    `arm_m` from the clamp within sigma_allow / safety_factor (R21) and deflects at most BOOM_DEFLECTION_FRACTION x
    arm there (R22), lightest first (ties to the smaller OD)."""
    moment, limit_m = thrust_n * max(arm_m, 0.0), BOOM_DEFLECTION_FRACTION * max(arm_m, 0.0)
    _, fits = _lift_boom_fits(max_diameter_m, settings)
    return lightest_first(t for t in fits if _passes(t, ((moment, 0.0),), settings)
                          and cantilever_deflection_m(t, thrust_n, arm_m, settings) <= limit_m)


def lift_boom_refusal(thrust_n: float, arm_m: float, max_diameter_m: float,
                      settings: FabricationSettings) -> KitUnavailable:
    """D18: the refusal when no stock lift boom passes R21 and R22 (`_lift_boom_failure`)."""
    cap_m, fits = _lift_boom_fits(max_diameter_m, settings)
    return KitUnavailable(_lift_boom_failure(fits, thrust_n, arm_m, cap_m, settings))


def lift_boom_tube(thrust_n: float, arm_m: float, max_diameter_m: float, settings: FabricationSettings) -> TubeStock:
    """The lightest of `lift_boom_candidates` (R21, R22); `lift_boom_refusal` when there is none."""
    candidates = lift_boom_candidates(thrust_n, arm_m, max_diameter_m, settings)
    if not candidates:
        raise lift_boom_refusal(thrust_n, arm_m, max_diameter_m, settings)
    return candidates[0]


def _lift_boom_failure(fits: Sequence[TubeStock], thrust_n: float, arm_m: float, cap_m: float,
                       settings: FabricationSettings) -> str:
    """D18: why no lift boom fits, named by the check the stiffest candidate fails (stress first)."""
    head = f"no stock lift boom up to {cap_m * 1e3:.0f} mm carries {thrust_n:.0f} N at a {arm_m * 1e3:.0f} mm arm"
    if not fits:
        return f"{head}: no stock tube of that size"
    stiffest = max(fits, key=lambda t: t.second_moment_m4)
    limit_m = BOOM_DEFLECTION_FRACTION * max(arm_m, 0.0)
    if not _passes(stiffest, ((thrust_n * max(arm_m, 0.0), 0.0),), settings):
        sigma = bending_stress_pa(stiffest, thrust_n * max(arm_m, 0.0))
        allow = settings.sigma_allow_pa / settings.safety_factor
        return (f"{head}: too weak: even {tube_size_label(stiffest)} sees {sigma / 1e6:.0f} MPa "
                f"(allowable {allow / 1e6:.0f} MPa)")
    deflection = cantilever_deflection_m(stiffest, thrust_n, arm_m, settings)
    return (f"{head}: too flexible: even {tube_size_label(stiffest)} deflects {deflection * 1e3:.1f} mm at the hub "
            f"(limit {limit_m * 1e3:.1f} mm)")


def tail_surface_load_n(sizing: SizingOutput, area_m2: float, settings: FabricationSettings) -> float:
    """R35: the most a tail surface of `area_m2` can lift, q_max S CL_max (q_max at V_A, R30), with no n_limit
    factor; the safety factor applies through the allowable. High-speed gusts are not modelled (module docstring)."""
    return flight_dynamic_pressure_pa(sizing, settings) * area_m2 * TAIL_CL_MAX


def lightest_first(stock: Iterable[TubeStock]) -> list[TubeStock]:
    """K-35: stock ranked by mass per length (section area), lightest first, ties to the smaller diameter. Pickers
    take the first passing member in this order, so a heavier stock option that passes never changes the choice."""
    return sorted(stock, key=lambda t: (t.area_m2, t.od_m))


def smallest_passing(cases: tuple[LoadCase, ...], depth_m: float,
                     settings: FabricationSettings) -> Optional[TubeStock]:
    """The lightest stock tube or rod (K-35; ties to the smaller OD) no wider than `depth_m` that carries the load
    cases."""
    rods = tuple(TubeStock(od_m=r, id_m=0.0) for r in settings.rods_m)
    stock = lightest_first((*settings.tubes, *rods))
    return next((t for t in stock if t.od_m <= depth_m + FIT_EPS_M and _passes(t, cases, settings)), None)


@dataclass(frozen=True)
class BoomTipMass:
    """A mass carried at the tail boom's end (a boom-end pusher's motor and propeller): kg, and its CG station x."""

    mass_kg: float
    x_m: float


def tail_panel_count(surface: PlacedTailSurface) -> int:
    """Panels of a tail surface: two for a mirrored one (H-tail, V-tail), one for a fin."""
    return 2 if surface.planform.is_symmetric else 1


def tail_panel_load_n(sizing: SizingOutput, surface: PlacedTailSurface, settings: FabricationSettings) -> float:
    """R35 load of one panel, normal to its plane: q_max S_panel CL_max."""
    return tail_surface_load_n(sizing, surface.planform.area_m2 / tail_panel_count(surface), settings)


def _side_lever_m(surface: PlacedTailSurface, boom_z_m: float) -> float:
    """Distance from the boom axis to the line of a panel's lift (normal to the panel, through its MAC station): the
    panel rises from (0, z_root) along its dihedral; a fin's lever is its MAC height above the axis."""
    plan, gamma = surface.planform, math.radians(surface.dihedral_deg)
    return abs(plan.y_mac_m + (plan.z_root_m - boom_z_m) * math.sin(gamma))


def tail_boom_loads(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                    tip_mass: Optional[BoomTipMass] = None) -> LoadCase:
    """(moment, torque) on the tail boom (R26, loads per R35): each tail panel lifts L = q_max S_panel CL_max normal
    to its plane. Its components L |cos G| (pitch) and L |sin G| (side) are summed over the panels, and their
    resultant bends the boom over the arm from its root (where the cone first holds it, conservative) to the tails'
    aerodynamic centre; a boom-end `tip_mass` adds its weight at n_limit g over its own arm. Every panel that takes
    a side load (sin G != 0: a fin, a V-tail panel) twists the boom by its full lift at its lift line's distance from
    the boom axis, the antisymmetric (yaw) case, conservatively at full L (`_side_lever_m`; a fin: L times its MAC
    height); a flat horizontal tail loads symmetrically and does not twist it. (0, 0) when the tail sits on the
    fuselage."""
    boom = layout.tail_boom
    if boom is None:
        return 0.0, 0.0
    pitch = side = torque = 0.0
    for surface in layout.tail_surfaces:
        load = tail_panel_count(surface) * tail_panel_load_n(sizing, surface, settings)
        gamma = math.radians(surface.dihedral_deg)
        pitch += load * abs(math.cos(gamma))
        side += load * abs(math.sin(gamma))
        if not math.isclose(math.sin(gamma), 0.0, abs_tol=SIDE_LOAD_EPS):
            torque += load * _side_lever_m(surface, boom.z_m)
    arm = max(t.planform.x_ac_m for t in layout.tail_surfaces) - boom.x_start_m
    moment = math.hypot(pitch, side) * max(arm, 0.0)
    if tip_mass is not None:
        moment += tip_mass.mass_kg * G0 * settings.n_limit * max(tip_mass.x_m - boom.x_start_m, 0.0)
    return moment, torque


def tail_boom_ratio(tube: TubeStock, sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                    tip_mass: Optional[BoomTipMass] = None) -> float:
    return tube_ratio(tube, (tail_boom_loads(sizing, layout, settings, tip_mass),), settings)


def tail_boom_check(tube: TubeStock, sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                    tip_mass: Optional[BoomTipMass] = None) -> None:
    """Raises KitUnavailable when the stock tail boom (R13: the largest tube within the layout diameter) fails the
    tail loads' (and any boom-end motor's) bending + torsion interaction."""
    ratio = tail_boom_ratio(tube, sizing, layout, settings, tip_mass)
    if ratio > 1.0 + RATIO_EPS:
        moment, torque = tail_boom_loads(sizing, layout, settings, tip_mass)
        motor = "" if tip_mass is None else f" and the {tip_mass.mass_kg * 1e3:.0f} g boom-end motor"
        raise KitUnavailable(
            f"tail boom {tube.od_m * 1e3:.0f}x{tube.id_m * 1e3:.0f} mm is too weak for the tail loads{motor} "
            f"({moment:.0f} N·m bending, {torque:.0f} N·m torsion; interaction {ratio:.2f} > 1)"
        )


# --------------------------------------------------------------------------------------- wing box ---
def wing_shear_n(sizing: SizingOutput, settings: FabricationSettings) -> float:
    """Shear each wing-box plate bears (R27): the wing's limit lift n MTOW g / 2, or in hover its two lift rotors
    at full thrust, whichever is larger."""
    flight = settings.n_limit * sizing.mtow_kg * G0 * HALF_WING_FRACTION
    return max(flight, HOVER_ARMS * sizing.vtol_thrust_per_motor_n)


def plate_loads(sizing: SizingOutput, settings: FabricationSettings) -> PlateLoads:
    """R27 shear, and the R32 downward load (hard landing or negative g) of magnitude n MTOW g / 2."""
    down = settings.n_limit * sizing.mtow_kg * G0 * HALF_WING_FRACTION
    return PlateLoads(shear_n=wing_shear_n(sizing, settings), down_n=down)


def _bears(force_n: float, rod_m: float, thickness_m: float, settings: FabricationSettings) -> bool:
    return force_n / (rod_m * thickness_m) <= settings.ply_bearing_allow_pa / settings.safety_factor * (1.0 + RATIO_EPS)


def size_pin(torque_nm: float, arm_m: float, settings: FabricationSettings) -> PinPlan:
    """R31: the pin reacts the spar's root torque at `arm_m` from the spar axis, F = T / arm (`pin_for_load`)."""
    return pin_for_load(abs(torque_nm) / arm_m, settings)


def pin_for_load(force: float, settings: FabricationSettings) -> PinPlan:
    """R31 bearing sigma_b = F / (d t) <= ply_bearing_allow_pa / FS in the wing-box plate and in the wing root
    doubler. Ladder (K-42: from the smallest stock rod, whose small hole meets the sourced edge distance in a shallow
    root doubler): the smallest stock rod that bears F plainly; else the smallest that bears it with pin bosses
    doubling the thickness on whichever side needs one; else KitUnavailable."""
    t_plate, t_root = settings.sheet_for("plate").thickness_m, settings.sheet_for("doubler").thickness_m
    rods = sorted(settings.rods_m)  # never empty: the settings require at least one rod
    for rod in rods:
        if _bears(force, rod, t_plate, settings) and _bears(force, rod, t_root, settings):
            return PinPlan(rod_m=rod, load_n=force, plate_boss=False, root_boss=False)
    k = BOSS_THICKNESS_FACTOR
    for rod in rods:
        if _bears(force, rod, k * t_plate, settings) and _bears(force, rod, k * t_root, settings):
            return PinPlan(rod_m=rod, load_n=force, plate_boss=not _bears(force, rod, t_plate, settings),
                           root_boss=not _bears(force, rod, t_root, settings))
    raise PinOverload(
        f"anti-rotation pin: {force:.0f} N from the spar's root torque overloads even a {rods[-1] * 1e3:.0f} mm rod "
        f"with boss doublers"
    )


# ------------------------------------------------------------------------------------------ spar ---
def usable_depth_m(local_thickness_m: float, settings: FabricationSettings) -> float:
    """Room for a spar tube once the top and bottom webs and the hole's fit clearance are reserved."""
    return local_thickness_m - 2.0 * MIN_WEB_M - settings.fit_clearance_m


def foam_channel_depth_m(local_thickness_m: float, settings: FabricationSettings) -> float:
    """Room for a spar tube in a foam core's channel (EPP): the foam walls above and below and the fit clearance
    reserved. No rib, so no wood web and no oblique-hole growth."""
    return local_thickness_m - 2.0 * FOAM_CHANNEL_WALL_M - settings.fit_clearance_m


def unavailable_at(y_m: float) -> KitUnavailable:
    """The refusal when no stock tube fits (and carries) the wing at station y."""
    return KitUnavailable(f"no stock tube fits the wing at y = {y_m:.3f} m")


def root_candidates(depth_m: float, cases: tuple[LoadCase, ...],
                    settings: FabricationSettings) -> tuple[TubeStock, ...]:
    """Every stock tube no wider than `depth_m` that carries the load cases, in `settings.tubes` (OD) order: the
    roots a spar may start from (`plan_spar` takes the first; `lightest_buildable` chooses among them, K-36)."""
    return tuple(t for t in settings.tubes if t.od_m <= depth_m + FIT_EPS_M and _passes(t, cases, settings))


def lightest_buildable(roots: Sequence[TubeStock], build: Callable[[TubeStock], Built],
                       mass_kg: Callable[[Built], float], *, none_fits: KitUnavailable,
                       bound: Optional[Callable[[TubeStock], float]] = None) -> Built:
    """K-36: run the whole downstream chain (`build`) on each root and return the built result of least `mass_kg`,
    ties to the smaller root OD. A root whose build raises KitUnavailable is skipped. With `bound` (a cheap lower
    bound on a root's `mass_kg`, which may itself refuse the root), roots are built in bound order and the search
    stops at the first whose bound reaches the best built mass. When none builds, the first root's refusal is raised
    (`roots` in OD order: the refusal the OD-first pick gave), followed by every other root's (`all_refused`); with
    no roots at all, `none_fits`. At most one build per root, so it is bounded by the stock list."""
    if not roots:
        raise none_fits
    refusals: dict[int, KitUnavailable] = {}
    order: list[tuple[float, float, int]] = []  # (bound, OD, index into roots)
    for k, root in enumerate(roots):
        try:
            order.append((bound(root) if bound is not None else 0.0, root.od_m, k))
        except KitUnavailable as exc:
            refusals[k] = exc
    order.sort()
    best: Optional[tuple[float, float, Built]] = None
    for low, _, k in order:
        if best is not None and bound is not None and low >= best[0]:
            break  # this root, and every later one, weighs at least the best already built
        try:
            built = build(roots[k])
        except KitUnavailable as exc:
            refusals[k] = exc
            continue
        mass = mass_kg(built)
        if best is None or (mass, roots[k].od_m) < (best[0], best[1]):
            best = (mass, roots[k].od_m, built)
    if best is not None:
        return best[2]
    raise all_refused([(roots[k], refusals[k]) for k in sorted(refusals)])


def refusal_rank(refusal: KitUnavailable) -> int:
    """How much a refusal says about the wing's capacity (`spar_insert_plan.CAUSE_RANK`); 0 for a plain one."""
    return getattr(refusal, "rank", 0)


def all_refused(refusals: Sequence[tuple[TubeStock, KitUnavailable]]) -> KitUnavailable:
    """Review M1: the lead refusal (its type kept), followed by each other root's, named by its size. The lead is
    the first of the strongest (`refusal_rank`): a capacity refusal over a socket one; with only plain refusals,
    the first root's."""
    lead = max(range(len(refusals)), key=lambda k: refusal_rank(refusals[k][1]))
    root, first = refusals[lead]
    others = [refusal for k, refusal in enumerate(refusals) if k != lead]
    if not others:
        return first
    tried = "; ".join(f"{tube_size_label(other)}: {exc}" for other, exc in others)
    text = f"{first} (the {tube_size_label(root)} root; the other roots tried were refused too: {tried})"
    rebuild = getattr(first, "with_message", None)  # a `WingCapacityRefusal` keeps its cause and multiplier
    combined = rebuild(text) if rebuild is not None else type(first)(text)
    # each other root's cause (review M-4, 6f2): an overwrap gap behind a plain lead still reaches Task 6g's critic
    # (`spar_insert_plan.refusal_capacity`); read in process, right after the kit is refused
    combined.root_causes = tuple(getattr(exc, "cause", None) for _, exc in others)
    return combined


def _stations(joint_m: float, semi_span_m: float) -> list[float]:
    """Joint, every rib pitch outboard strictly inside the span, then the tip."""
    count = int(math.floor((semi_span_m - joint_m) / RIB_PITCH_M))
    inner = [joint_m + k * RIB_PITCH_M for k in range(1, count + 1)]
    return [joint_m] + [y for y in inner if y < semi_span_m - FIT_EPS_M] + [semi_span_m]


def _nested_fits(stock: Sequence[TubeStock], current: TubeStock, depth_m: float,
                 settings: FabricationSettings) -> list[TubeStock]:
    """The stock that slides inside `current` and fits the depth, largest first."""
    def nests(tube: TubeStock) -> bool:
        return (tube.od_m <= current.id_m + FIT_EPS_M
                and current.id_m - tube.od_m <= settings.fit_clearance_m + FIT_EPS_M)

    return [t for t in sorted(stock, key=lambda t: (t.od_m, t.id_m), reverse=True)
            if nests(t) and t.od_m <= depth_m + FIT_EPS_M]


def _step_down(
    current: TubeStock, depth_m: float, cases: tuple[LoadCase, ...], settings: FabricationSettings
) -> Optional[TubeStock]:
    """Largest stock tube or rod that slides inside `current`, fits the depth and carries the load cases."""
    rods = tuple(TubeStock(od_m=r, id_m=0.0) for r in settings.rods_m)
    return next((t for t in _nested_fits(settings.tubes + rods, current, depth_m, settings)
                 if _passes(t, cases, settings)), None)


def pick_socket(root: TubeStock, moment_nm: float, settings: FabricationSettings) -> TubeStock:
    """The lightest stock tube that sleeves the root member and carries the centreline moment."""
    for tube in lightest_first(settings.tubes):
        sleeves = tube.id_m >= root.od_m - FIT_EPS_M and tube.id_m - root.od_m <= settings.fit_clearance_m + FIT_EPS_M
        if sleeves and _passes(tube, ((moment_nm, 0.0),), settings):
            return tube
    raise SocketRefusal(
        f"no stock tube can sleeve the {root.od_m * 1e3:.0f} mm spar tube as a fuselage socket and carry the "
        f"{moment_nm:.0f} N·m centreline moment"
    )


def check_insertion(insertion_m: float, root: TubeStock, settings: FabricationSettings) -> None:
    """The spar root must reach far enough into the socket (skin to centreline) to carry its moment."""
    needed = settings.min_insertion_diameters * root.od_m
    if insertion_m < needed - FIT_EPS_M:
        shown, limit = limit_texts(insertion_m * 1e3, needed * 1e3, 0, 0)
        raise InsertionRefusal(
            f"spar insertion {shown} mm (fuselage skin to centreline) is shorter than the "
            f"{limit} mm needed for the {root.od_m * 1e3:.0f} mm spar tube", needed_m=needed, available_m=insertion_m)


def depth_limit_m(depth_at: Callable[[float], float], od_m: float, inboard_m: float, outboard_m: float) -> float:
    """Outermost y in [inboard, outboard) where the depth still admits `od_m` (depth is non-increasing)."""
    lo, hi = inboard_m, outboard_m
    for _ in range(BISECTION_ITERATIONS):
        mid = 0.5 * (lo + hi)
        if depth_at(mid) >= od_m - FIT_EPS_M:
            lo = mid
        else:
            hi = mid
    return lo


def telescoping_members(root: TubeStock, joint_m: float, semi_span_m: float, depth_at: Callable[[float], float],
                        cases: Callable[[float], tuple[LoadCase, ...]],
                        settings: FabricationSettings, *, with_inserts: bool = False) -> tuple[SparSegment, ...]:
    """Telescoping members from the joint to the tip: step down wherever the depth stops admitting the current tube,
    to the tube that passes the load cases at the step. With `with_inserts` (the kit's `plan_spar`, which then runs
    `attach_inserts`), a step no plain tube carries takes the deepest nested tube that carries it with flush inserts,
    else refuses with `capacity_refusal`. Off (the EPP spar until it attaches inserts too), today's rule."""
    from src.tools.fabrication.spar_insert_plan import step_down_with_inserts, step_refusal  # it imports this

    segments: list[SparSegment] = []
    current, start = root, joint_m
    for y in _stations(joint_m, semi_span_m)[1:]:
        while depth_at(y) < current.od_m - FIT_EPS_M:
            y_step = depth_limit_m(depth_at, current.od_m, start, y)
            if y_step <= start + FIT_EPS_M:
                raise unavailable_at(y)
            depth, step_cases = depth_at(y_step), cases(y_step)
            smaller = _step_down(current, depth, step_cases, settings)
            if smaller is None and with_inserts:
                smaller = step_down_with_inserts(current, depth, step_cases, settings)
                if smaller is None:
                    raise step_refusal(y_step, current, depth, step_cases, settings)
            if smaller is None:
                raise unavailable_at(y)
            segments.append(SparSegment(current, start, y_step))
            current, start = smaller, y_step
    segments.append(SparSegment(current, start, semi_span_m))
    return tuple(segments)


def root_torque_nm(mtow_kg: float, semi_span_m: float, joint_m: float, boom_y_m: Optional[float],
                   torsion: Optional[SparTorsion], settings: FabricationSettings) -> float:
    """R31: the spar's worst-case torque at the fuselage joint (`load_cases`), which the anti-rotation pin reacts."""
    return max(t for _, t in load_cases(mtow_kg, semi_span_m, joint_m, boom_y_m, torsion, settings))


def plan_spar(
    mtow_kg: float,
    semi_span_m: float,
    joint_m: float,
    depth_at: Callable[[float], float],
    boom_y_m: Optional[float],
    settings: FabricationSettings,
    torsion: Optional[SparTorsion] = None,
    pin_arm_m: Optional[float] = None,
    root: Optional[TubeStock] = None,
) -> SparPlan:
    """Size a telescoping tube spar from the fuselage joint to the tip, plus its socket and anti-rotation pin. Each
    member is the tube that passes every load case (`load_cases`, with `torsion` when given) at its inboard end,
    where moment and torque are greatest; that also covers the boom clamp. The pin carries the root torque at
    `pin_arm_m` (R31), which `torsion` requires; with no torsion there is no torque and the pin is NOMINAL_PIN.
    A forced `root` (K-36: `lightest_buildable` trying each of `root_candidates`) replaces the first passing root
    tube; the rest is unchanged. Inserts are a fallback only (`spar_insert_plan`): with no plain root the insert
    roots are built in turn, one-insert ones first, until one builds (else the strongest refusal, or
    `capacity_refusal` with none); a step no plain tube carries takes a nested one that carries it with inserts, and
    `attach_inserts` bonds them in. The socket, insertion and pin size on the host tube; an insert root's socket
    refusal is a `socket` capacity refusal."""
    if boom_y_m is not None and boom_y_m < 0.0:
        raise ValueError(f"boom_y_m must be a distance from the centreline, got {boom_y_m}")
    if semi_span_m <= joint_m + FIT_EPS_M:  # D8: no exposed span, so no spar member would have any length
        raise KitUnavailable(f"the wing's semi-span ({semi_span_m:.3f} m) does not reach past the fuselage joint "
                             f"(y = {joint_m:.3f} m)")
    if torsion is not None and pin_arm_m is None:
        raise ValueError("pin_arm_m is required with torsion: the anti-rotation pin reacts the root torque")

    from src.tools.fabrication import spar_insert_plan as inserts  # it imports this module

    def cases(y: float) -> tuple[LoadCase, ...]:
        return load_cases(mtow_kg, semi_span_m, y, boom_y_m, torsion, settings)

    root_depth, root_cases = depth_at(joint_m), cases(joint_m)
    # No torsion, no torque: the nominal rod, whose stock is checked where its holes are cut (`pin_hole_m`).
    pin = NOMINAL_PIN if pin_arm_m is None else pin_for_load(max(t for _, t in root_cases) / pin_arm_m, settings)
    if root is None:
        root = next(iter(root_candidates(root_depth, root_cases, settings)), None)
    if root is None:  # the insert roots, one-insert ones first, until one builds (review M3)
        groups = inserts.insert_root_groups(root_depth, root_cases, settings)
        return inserts.first_that_builds(
            [tube for group in groups for tube in group],
            lambda tube: plan_spar(mtow_kg, semi_span_m, joint_m, depth_at, boom_y_m, settings, torsion, pin_arm_m,
                                   tube),
            none_fits=inserts.capacity_refusal(joint_m, root_depth, root_cases, settings))

    members = telescoping_members(root, joint_m, semi_span_m, depth_at, cases, settings, with_inserts=True)
    segments = inserts.attach_inserts(members, joint_m, cases, settings)
    # The socket carries the bending moment "as above" (flight vs the balanced hover reaction) at the centreline.
    centre_moment = max(m for m, _ in load_cases(mtow_kg, semi_span_m, ROOT_SPAN_M, boom_y_m, None, settings))
    try:
        socket = pick_socket(root, centre_moment, settings)
    except KitUnavailable as exc:
        if not segments[0].inserts:
            raise
        raise inserts.socket_refusal(exc, joint_m, root) from exc
    check_insertion(joint_m, root, settings)
    # The socket spans the fuselage only; each spar root plugs in from the skin to the centreline.
    return SparPlan(segments, socket, joint_m, joint_m, centre_moment, pin)
