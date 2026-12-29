"""Wing stiffness: tip deflection at 1 g (R44), aileron reversal (R43) and the balsa D-box torsion fallback (R45).

Euler-Bernoulli bending and St-Venant/Bredt torsion on a wing clamped at the spar joint; the section is stepped by
spar segment (the inboard member at a step). Both integrals use the midpoint rule over STIFFNESS_INTEGRATION_STEPS
strips with cumulative sums. Only the carbon tube carries bending; the D-box adds torsion only.

Reversal is strip theory with the spar on the aerodynamic centre (SPAR_CHORD_STATION == QUARTER_CHORD), so the twist
comes only from the aileron's C_m,delta and is linear in q: rolling effectiveness = q A - q^2 B and q_R = A / B.

Limitations (not modelled):
- V_R is an equivalent airspeed (sea-level density) compared with 1.15 x V_NE built from the cruise speed, which is a
  true airspeed at altitude; the comparison is therefore conservative at altitude.
- The D-cell's shear centre lies a little ahead of its web, so with the D-box the elastic axis sits slightly forward
  of the aerodynamic centre: a small divergence tendency that is not modelled.
- Gust loads are not modelled here. The TN 4197 flutter estimate is the caller's (`WingStiffness.flutter`, set by
  the spar choice's check from `torsional_stiffness_nm2_at`); `stiffen_spar` only reads it.
"""
import math
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Callable, Final, Optional

import numpy as np

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.tools.aero_cad.airfoil_geometry import AirfoilShape
from src.tools.aero_cad.layout import AILERON_CHORD_FRACTION, AILERON_ETA
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication.tubes import (
    DYNAMIC_PRESSURE_FACTOR, FIT_EPS_M, MIN_WEB_M, SEA_LEVEL_DENSITY_KG_M3, KitUnavailable, SparPlan,
    elliptic_moment_nm, spar_member_at, tube_size_label, tube_torsional_stiffness_nm2,
)
from src.tools.sizing.aero_model import VNE_TO_CRUISE, helmbold_lift_slope
from src.tools.structures.flutter import FlutterEstimate, flutter_text

REVERSAL_MARGIN: Final[float] = 1.15  # R43: reversal speed must exceed this x V_NE
TIP_DEFLECTION_FRACTION: Final[float] = 0.05  # R44: tip deflection limit, fraction of the semi-span
TIP_DEFLECTION_LOAD_FACTOR: Final[float] = 1.0  # R44: evaluated at 1 g
DBOX_HOLE_ALLOWANCE_M: Final[float] = 0.0005  # oblique-hole growth, so the rib keeps MIN_WEB_M round the real hole
STIFFNESS_INTEGRATION_STEPS: Final[int] = 400  # midpoint rule, joint to tip
HALF: Final[float] = 0.5
# Memoised 1 g moment strips: the EPP spar selection checks several root tubes on the same wing
MOMENT_STRIP_CACHE_SIZE: Final[int] = 1024
STRIP_CHORD_CACHE_SIZE: Final[int] = 8  # one wing's strip chords, read by every root its spar selection tries
BREDT_FACTOR: Final[float] = 4.0  # GJ = 4 A_m^2 G t / p
HINGE_COS_OFFSET: Final[float] = 1.0  # theta_h = acos(2E - 1)
HINGE_COS_FACTOR: Final[float] = 2.0


@dataclass(frozen=True)
class DCell:
    """Unit-chord D-cell ahead of a web at x/c = web_fraction."""
    area_ratio: float  # enclosed area / c^2 (outer contour, closed by the web)
    arc_ratio: float  # contour length web(upper) -> nose -> web(lower), / c
    web_ratio: float  # web height / c


def d_cell(airfoil: AirfoilShape, web_fraction: float) -> DCell:
    """D-cell of the airfoil ahead of the web (Selig order: upper TE -> LE, then lower LE -> TE)."""
    if not 0.0 < web_fraction < 1.0:
        raise ValueError(f"web_fraction must lie strictly between 0 and 1, got {web_fraction}")
    pts = np.asarray(airfoil.coordinates, dtype=float)
    nose = int(np.argmin(pts[:, 0]))
    upper = pts[: nose + 1][::-1]  # LE -> TE
    lower = pts[nose:]
    z_up = float(np.interp(web_fraction, upper[:, 0], upper[:, 1]))
    z_lo = float(np.interp(web_fraction, lower[:, 0], lower[:, 1]))
    fore_up = upper[1:][upper[1:, 0] < web_fraction][::-1]  # toward the nose
    fore_lo = lower[1:][lower[1:, 0] < web_fraction]
    contour = np.vstack([[web_fraction, z_up], fore_up, upper[:1], fore_lo, [[web_fraction, z_lo]]])
    x, z = contour[:, 0], contour[:, 1]
    area = HALF * abs(float(np.dot(x, np.roll(z, -1)) - np.dot(z, np.roll(x, -1))))
    arc = float(np.hypot(np.diff(x), np.diff(z)).sum())
    return DCell(area_ratio=area, arc_ratio=arc, web_ratio=z_up - z_lo)


def dbox_web_x_m(chord_m: float, od_m: float, settings: FabricationSettings) -> float:
    """Chordwise position of the D-box web: ahead of the spar hole, leaving MIN_WEB_M of rib round it."""
    hole_m = od_m + settings.fit_clearance_m
    return SPAR_CHORD_STATION * chord_m - (HALF * hole_m + MIN_WEB_M + DBOX_HOLE_ALLOWANCE_M)


def dbox_gj_nm2(cell: DCell, chord_m: float, thickness_m: float, settings: FabricationSettings) -> float:
    """Bredt torsional stiffness of the single-cell D-box of `thickness_m` balsa sheet, midline area."""
    t = thickness_m
    perimeter = (cell.arc_ratio + cell.web_ratio) * chord_m
    area_mid = cell.area_ratio * chord_m**2 - HALF * t * perimeter
    return BREDT_FACTOR * area_mid**2 * settings.balsa_shear_modulus_pa * t / perimeter


def dbox_cell_at(airfoil: AirfoilShape, chord_m: float, od_m: float, y_m: float,
                 settings: FabricationSettings) -> DCell:
    """D-cell of the airfoil ahead of the web at span station y; KitUnavailable when the spar is so large for the
    chord that the web would fall ahead of the leading edge."""
    web_x_m = dbox_web_x_m(chord_m, od_m, settings)
    if web_x_m <= 0.0:
        raise KitUnavailable(f"the spar is too large for a leading-edge D-box at y = {y_m:.3f} m")
    return d_cell(airfoil, web_x_m / chord_m)


def _strips(root_m: float, semi_span_m: float) -> tuple[np.ndarray, float]:
    """Midpoints of the integration strips from the joint to the tip, and their width."""
    dy = (semi_span_m - root_m) / STIFFNESS_INTEGRATION_STEPS
    return root_m + (np.arange(STIFFNESS_INTEGRATION_STEPS) + HALF) * dy, dy


SectionOf = Callable[[float], Optional[AirfoilShape]]  # the wing's section at a span station


def section_of_y(airfoil: Optional[AirfoilShape], section_of: Optional[SectionOf]) -> SectionOf:
    """The section at each span station: `section_of` (the kit passes its layout's blended root,
    `functools.partial(layout.wing_section_at, airfoil)`), or `airfoil` everywhere when None (a scale-1 wing, or a
    tube-alone check without an airfoil)."""
    return section_of if section_of is not None else (lambda y_m: airfoil)


def dbox_material_m2(spar: SparPlan, airfoil: AirfoilShape, semi_span_m: float,
                     chord_at: Callable[[float], float], settings: FabricationSettings, *,
                     section_of: Optional[SectionOf] = None) -> float:
    """Balsa sheet and shear web of both panels' D-boxes: 2 x sum (arc + web) c dy over the same midpoint strips as
    the stiffness integrals, each strip's D-cell at its own web fraction on the section there (`section_of_y`)."""
    y, dy = _strips(spar.joint_y_m, semi_span_m)
    section_of = section_of_y(airfoil, section_of)
    total = 0.0
    for station in y:
        chord = chord_at(float(station))
        cell = dbox_cell_at(section_of(float(station)), chord, spar_member_at(spar, float(station)).od_m,
                            float(station), settings)
        total += (cell.arc_ratio + cell.web_ratio) * chord * dy
    return 2.0 * total


def tip_deflection_m(ei_at: Callable[[float], float], moment_at: Callable[[float], float],
                     root_m: float, semi_span_m: float) -> float:
    """delta = integral_root^s M(y) (s - y) / EI(y) dy for a wing clamped at root_m."""
    y, dy = _strips(root_m, semi_span_m)
    moments = np.array([moment_at(v) for v in y])
    return _deflection_from_strips(y, dy, moments, np.array([ei_at(v) for v in y]), semi_span_m)


def _deflection_from_strips(y: np.ndarray, dy: float, moments: np.ndarray, ei: np.ndarray,
                            semi_span_m: float) -> float:
    """`tip_deflection_m` on the strips' moments and bending stiffnesses."""
    return float(np.sum(moments * (semi_span_m - y) / ei) * dy)


@lru_cache(maxsize=MOMENT_STRIP_CACHE_SIZE)
def strip_moments_nm(mtow_kg: float, semi_span_m: float, root_m: float) -> np.ndarray:
    """The 1 g elliptic bending moment at each strip from `root_m` to the tip (read-only: it is shared)."""
    y, _ = _strips(root_m, semi_span_m)
    moments = np.array([elliptic_moment_nm(mtow_kg, TIP_DEFLECTION_LOAD_FACTOR, semi_span_m, v) for v in y])
    moments.flags.writeable = False
    return moments


SECTION_LIFT_SLOPE_PER_RAD: Final[float] = 2.0 * math.pi  # thin-airfoil section slope for the flap moment


def flap_derivatives(chord_fraction: float, lift_slope: float) -> tuple[float, float]:
    """Thin-airfoil flap theory: (C_L,delta, C_m,delta about the quarter chord) per radian."""
    theta = math.acos(HINGE_COS_FACTOR * chord_fraction - HINGE_COS_OFFSET)
    cl_delta = lift_slope / math.pi * (math.pi - theta + math.sin(theta))
    cm_delta = -lift_slope / math.tau * HALF * math.sin(theta) * (1.0 - math.cos(theta))
    return cl_delta, cm_delta


def reversal_speed_ms(gj_at: Callable[[float], float], chord_at: Callable[[float], float], root_m: float,
                      semi_span_m: float, aileron_m: tuple[float, float], lift_slope: float,
                      cl_delta: float, cm_delta: float) -> float:
    """Equivalent airspeed at which aileron rolling effectiveness q A - q^2 B reaches zero (math.inf if B <= 0).

    Arms y are from the aircraft centreline; theta per unit q is the cumulative midpoint sum of T / GJ."""
    y, dy = _strips(root_m, semi_span_m)
    chord = np.array([chord_at(v) for v in y])
    return _reversal_from_strips(y, dy, chord, np.array([gj_at(v) for v in y]), aileron_m, lift_slope, cl_delta,
                                 cm_delta)


def _reversal_from_strips(y: np.ndarray, dy: float, chord: np.ndarray, gj: np.ndarray, aileron_m: tuple[float, float],
                          lift_slope: float, cl_delta: float, cm_delta: float) -> float:
    """`reversal_speed_ms` on the strips' chords and torsional stiffnesses."""
    # fraction of each strip inside the aileron span (strips straddling an aileron edge count partially)
    overlap = np.clip(np.minimum(y + HALF * dy, aileron_m[1]) - np.maximum(y - HALF * dy, aileron_m[0]), 0.0, dy)
    weight = overlap / dy
    moment_strip = weight * chord**2 * cm_delta * dy
    torque = np.cumsum(moment_strip[::-1])[::-1] - HALF * moment_strip  # tip-inward, half the own strip
    twist_strip = torque / gj * dy
    twist = np.cumsum(twist_strip) - HALF * twist_strip  # midpoint: half the own strip
    a_term = float(np.sum(weight * chord * cl_delta * y * dy))
    b_term = -float(np.sum(chord * lift_slope * twist * y * dy))
    if b_term <= 0.0:
        return math.inf
    q_reversal = a_term / b_term
    return math.sqrt(q_reversal / (DYNAMIC_PRESSURE_FACTOR * SEA_LEVEL_DENSITY_KG_M3))


@dataclass(frozen=True)
class FlutterFix:
    """The best fix a gated flutter shortfall was tried with when none closed it (fix round 1, Minor 3): `root` with
    the `dbox_thickness_m` balsa D-box (the ladder's thickest; None on a foam wing, which has none), its TN 4197
    estimate, and every root the choice tried (`roots_tried`)."""
    root: TubeStock
    dbox_thickness_m: Optional[float]
    estimate: FlutterEstimate
    roots_tried: tuple[TubeStock, ...]


def fix_text(fix: FlutterFix) -> str:
    """e.g. "best fix tried: the 14x12 mm root with the 3 mm balsa D-box: flutter 28.9 m/s < ...; roots tried:
    12x10 mm, 14x12 mm"."""
    sheet = (f"with the {fix.dbox_thickness_m * 1e3:g} mm balsa D-box" if fix.dbox_thickness_m is not None
             else "bare (no D-box)")
    roots = ", ".join(tube_size_label(tube) for tube in fix.roots_tried)
    return (f"best fix tried: the {tube_size_label(fix.root)} root {sheet}: {flutter_text(fix.estimate)}; "
            f"roots tried: {roots}")


@dataclass(frozen=True)
class WingStiffness:
    """Result of the stiffness checks: tip deflection at 1 g (R44) and aileron reversal speed (R43), each with
    its limit, whether the balsa D-box (R45) was counted in the torsional stiffness, and the wing's NACA TN 4197
    flutter estimate on the same structure (None when the caller made none)."""
    tip_deflection_m: float
    tip_deflection_limit_m: float
    reversal_speed_ms: float
    reversal_required_ms: float
    dbox: bool
    flutter: Optional[FlutterEstimate] = None
    flutter_best_fix: Optional[FlutterFix] = None  # set only on a gated shortfall no fix closed

    @property
    def deflection_ok(self) -> bool:
        return self.tip_deflection_m <= self.tip_deflection_limit_m

    @property
    def reversal_ok(self) -> bool:
        return self.reversal_speed_ms > self.reversal_required_ms

    @property
    def passes(self) -> bool:
        """The hard checks only (R43, R44); flutter is `flutter_ok`."""
        return self.deflection_ok and self.reversal_ok

    @property
    def flutter_ok(self) -> bool:
        """No estimate, an advisory one (outside TN 4197's calibrated range, spec decision 2), or a gated one that
        meets 1.22 V_D."""
        return self.flutter is None or not self.flutter.gated or self.flutter.passes


def _member_index(spar: SparPlan, y: np.ndarray) -> np.ndarray:
    """Index of `spar_member_at` at each station: the first (inboard) segment whose span holds it."""
    starts = np.array([s.y_start_m for s in spar.segments])[:, None] - FIT_EPS_M
    ends = np.array([s.y_end_m for s in spar.segments])[:, None] + FIT_EPS_M
    inside = (starts <= y[None, :]) & (y[None, :] <= ends)
    if not inside.any(axis=0).all():
        raise ValueError("a stiffness strip lies outside the spar's members")
    return np.argmax(inside, axis=0)


def _dbox_gj_at(airfoil: AirfoilShape, chord_at: Callable[[float], float], od_m: float, y_m: float,
                thickness_m: float, settings: FabricationSettings) -> float:
    chord = chord_at(y_m)
    return dbox_gj_nm2(dbox_cell_at(airfoil, chord, od_m, y_m, settings), chord, thickness_m, settings)


def torsional_stiffness_nm2_at(spar: SparPlan, airfoil: AirfoilShape, dbox_thickness_m: Optional[float],
                               chord_at: Callable[[float], float], y_m: float, settings: FabricationSettings) -> float:
    """GJ of the built wing at station y: the spar member there (the inboard one on a step), plus the balsa D-box
    of `dbox_thickness_m` sheet when it is not None. The same arithmetic as `strip_gj_nm2`, one station at a time."""
    tube = spar_member_at(spar, y_m)
    gj = tube_torsional_stiffness_nm2(tube, settings)
    if dbox_thickness_m is None:
        return gj
    return gj + _dbox_gj_at(airfoil, chord_at, tube.od_m, y_m, dbox_thickness_m, settings)


def strip_gj_nm2(spar: SparPlan, airfoil: AirfoilShape, dbox_thickness_m: Optional[float],
                 chord_at: Callable[[float], float], y: np.ndarray, settings: FabricationSettings,
                 section_of: Optional[SectionOf] = None) -> np.ndarray:
    """GJ at each station of `y` (vectorised over the spar's members): what `wing_stiffness` integrates. Each
    station's D-cell is on its section (`section_of_y`)."""
    return _gj_strips(spar, section_of_y(airfoil, section_of), dbox_thickness_m, chord_at, y,
                      _member_index(spar, y), settings)


def _gj_strips(spar: SparPlan, section_of: SectionOf,
               dbox_thickness_m: Optional[float], chord_at: Callable[[float], float], y: np.ndarray,
               member: np.ndarray, settings: FabricationSettings) -> np.ndarray:
    """`strip_gj_nm2` on the stations' member indices (`_member_index`), each D-cell on its station's section."""
    tubes = [segment.tube for segment in spar.segments]
    gj = np.array([tube_torsional_stiffness_nm2(tube, settings) for tube in tubes])[member]
    if dbox_thickness_m is not None:
        gj = gj + np.array([_dbox_gj_at(section_of(float(v)), chord_at, tubes[k].od_m, v, dbox_thickness_m,
                                        settings) for v, k in zip(y, member)])
    return gj


@lru_cache(maxsize=STRIP_CHORD_CACHE_SIZE)
def _memoised_strip_chords(chord_at: Callable[[float], float], root_m: float, semi_span_m: float) -> np.ndarray:
    y, _ = _strips(root_m, semi_span_m)
    chords = np.array([chord_at(v) for v in y])
    chords.flags.writeable = False
    return chords


def clear_strip_memos() -> None:
    """Empty the per-wing strip memos (`strip_moments_nm`, `_strip_chords`), for a cold timing."""
    strip_moments_nm.cache_clear()
    _memoised_strip_chords.cache_clear()


def _strip_chords(chord_at: Callable[[float], float], root_m: float, semi_span_m: float) -> np.ndarray:
    """The chord at each strip (read-only), worked out once per wing: every root an EPP spar selection tries reads
    the same strips (rebaseline fixes 2, item (e)). The same values as the list it replaces; a chord function that
    cannot be hashed is read each time. The memo keys on `chord_at` itself (by its equality: a bound method of an
    equal wing is the same key), so `chord_at` must be a pure function of its wing: the same chords for as long as it
    lives (`wing_stiffness`'s contract)."""
    try:
        hash(chord_at)
    except TypeError:
        y, _ = _strips(root_m, semi_span_m)
        return np.array([chord_at(v) for v in y])
    return _memoised_strip_chords(chord_at, root_m, semi_span_m)


def wing_stiffness(spar: SparPlan, airfoil: AirfoilShape, dbox_thickness_m: Optional[float], mtow_kg: float,
                   semi_span_m: float, chord_at: Callable[[float], float], aspect_ratio: float, v_cruise_ms: float,
                   settings: FabricationSettings, *, section_of: Optional[SectionOf] = None) -> WingStiffness:
    """Tip deflection at 1 g and aileron reversal of the wing built on `spar`, with a D-box of `dbox_thickness_m`
    balsa sheet, or none when it is None; each D-cell on the section of its station (`section_of_y`). `chord_at` must
    be a pure function of the wing (its strip chords are memoised on it, `_strip_chords`)."""
    y, dy = _strips(spar.joint_y_m, semi_span_m)
    member = _member_index(spar, y)
    tubes = [segment.tube for segment in spar.segments]
    ei = settings.carbon_modulus_pa * np.array([tube.second_moment_m4 for tube in tubes])[member]
    gj = _gj_strips(spar, section_of_y(airfoil, section_of), dbox_thickness_m, chord_at, y, member, settings)
    chord = _strip_chords(chord_at, spar.joint_y_m, semi_span_m)
    lift_slope = helmbold_lift_slope(aspect_ratio)
    cl_delta, cm_delta = flap_derivatives(AILERON_CHORD_FRACTION, lift_slope)
    aileron = (AILERON_ETA[0] * semi_span_m, AILERON_ETA[1] * semi_span_m)
    return WingStiffness(
        tip_deflection_m=_deflection_from_strips(y, dy, strip_moments_nm(mtow_kg, semi_span_m, spar.joint_y_m), ei,
                                                 semi_span_m),
        tip_deflection_limit_m=TIP_DEFLECTION_FRACTION * semi_span_m,
        reversal_speed_ms=_reversal_from_strips(y, dy, chord, gj, aileron, lift_slope, cl_delta, cm_delta),
        reversal_required_ms=REVERSAL_MARGIN * VNE_TO_CRUISE * v_cruise_ms,
        dbox=dbox_thickness_m is not None,
    )


def _failures(report: WingStiffness) -> str:
    """Each failing check with its value and limit (D18 style), joined with '; '."""
    found: list[str] = []
    if not report.deflection_ok:
        found.append(f"tip deflection {report.tip_deflection_m * 1e3:.0f} mm at {TIP_DEFLECTION_LOAD_FACTOR:g} g "
                     f"(limit {report.tip_deflection_limit_m * 1e3:.0f} mm, "
                     f"{TIP_DEFLECTION_FRACTION:.0%} of the semi-span)")
    if not report.reversal_ok:
        found.append(f"aileron reversal at {report.reversal_speed_ms:.1f} m/s "
                     f"(needs above {report.reversal_required_ms:.1f} m/s = {REVERSAL_MARGIN:.2f} x V_NE)")
    return "; ".join(found)


failures_text = _failures  # public name for the shared EPP spar selection (`structures.spar_tube`)


class FlutterShortfall(KitUnavailable):
    """A spar whose gated TN 4197 flutter estimate no rung closes (`stiffen_spar` with `require_flutter`). The spar
    choice then tries a stiffer root, and when none closes it keeps its choice without the requirement, whose
    `stiffness.flutter` carries the shortfall: flutter is a critic gate, never a kit refusal. Its `cause` lets a
    roll-up of refusals (`tubes.all_refused`'s `root_causes`) tell a flutter-only refusal apart."""
    cause: Final[str] = "flutter"


def _accepted(report: WingStiffness, require_flutter: bool) -> bool:
    return report.passes and (report.flutter_ok or not require_flutter)


def stiffen_spar(spar: SparPlan, check: Callable[[SparPlan, Optional[float]], WingStiffness],
                 settings: FabricationSettings, *, require_flutter: bool = False) -> SparPlan:
    """Spar with its stiffness report: the bare tube when it passes, else the balsa D-box (R45) of the thinnest
    ladder sheet (`settings.dbox_sheet_thickness_m`, ascending) that cures the aileron reversal. A tip deflection
    failure has no fallback (the D-box adds no bending stiffness). With `require_flutter` a rung is accepted only
    when its gated flutter estimate also passes (`WingStiffness.flutter_ok`): the D-box is the spec's first flutter
    fix (decision 2; critic fixes); `FlutterShortfall` when the thickest sheet still leaves it short."""
    report = check(spar, None)
    if not report.deflection_ok:
        raise KitUnavailable(f"the wing spar is too flexible: {_failures(report)}")
    if _accepted(report, require_flutter):
        return replace(spar, stiffness=report, dbox_thickness_m=None)
    ladder = sorted(settings.dbox_sheet_thickness_m)  # thinnest first even for unvalidated (model_copy) settings
    for thickness_m in ladder:
        report = check(spar, thickness_m)
        if _accepted(report, require_flutter):
            return replace(spar, stiffness=report, dbox_thickness_m=thickness_m)
    thickest_m = ladder[-1]
    if report.passes and report.flutter is not None:  # only the gated flutter is short
        raise FlutterShortfall(f"the wing flutter is short even with the {thickest_m * 1e3:g} mm balsa D-box: "
                               f"{flutter_text(report.flutter)}")
    raise KitUnavailable(f"the wing is too flexible even with the {thickest_m * 1e3:g} mm balsa D-box: "
                         f"{_failures(report)}")
