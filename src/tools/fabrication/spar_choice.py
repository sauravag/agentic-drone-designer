"""K-36: the wing spar the kit builds, chosen as the lightest root tube that passes every downstream check.

`kit_spar_plan` sizes a strength plan with its pin and bolt (`place_pin`) on a given or the first passing root;
`wing_spar_choice` runs each root that fits the joint and carries its loads through the whole chain the kit build runs
on the wing root (ruling L-7, findings D): members, socket, insertion, pin and bolt stations, the stiffness checks and
D-box ladder, the centreline overwrap between the wing-box plates, the root doubler's holes and the wing-box plates
with their bosses. The lightest result (spar + sockets + overwrap + D-box sheet) wins, ties to the smaller root.

- Pruning (review M3): `stiffen_spar` never changes a tube and the D-box and overwrap only add mass, so a root's bare
  strength-plan spar mass bounds its total from below; roots are built in bound order and the search stops once the
  bound reaches the best built mass.
- The pod search (ruling L-6) asks leniently (`strict_pin=False`), but takes the strict choice whenever any root
  passes it, so pod and kit see the same root; only when none does is the lenient chain run, which stands a pin no
  station takes at its best station and skips the pin-dependent root-doubler and plate checks.
- Memoised on every input (`model_dump_json` / `repr`, as `pin_station` keys its search): the pod search asks the
  same layouts again.
- Flutter (Task 9; spec decision 2 and its critic fixes): every stiffness check also carries the wing's NACA TN 4197
  estimate at the service ceiling (`structure_checks.wing_flutter`, `flutter_altitude_m`). Where the panel is inside
  the TN's calibrated range (gated), a root's rung is accepted only when the flutter meets 1.22 V_D: the D-box ladder
  first, then the next root, the stiffer spar (`require_flutter`; the lightest closing build wins, as for every other
  check). When no root closes it, the choice made without the requirement is kept: its `stiffness.flutter` carries
  the shortfall and `stiffness.flutter_best_fix` the best fix tried (the thickest D-box on its root, the roots
  tried) for the critic's flutter gate. A flutter shortfall never refuses the kit and never moves the capacity levers
  or the gust rating (they read only the refusals, which are unchanged). An advisory panel (outside the range: every
  reference wing) is never gated: its chain runs once, unchanged.
"""

import copy
import functools
import math
import threading
from collections import OrderedDict
from dataclasses import dataclass, replace
from typing import Callable, Final, Hashable, Optional, Sequence, Union

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad.airfoil_geometry import AirfoilShape
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication import epp_kit
from src.tools.fabrication.aileron_load import wing_aileron_load
from src.tools.fabrication.fuselage_parts import fuselage_parts, socket_axis_m, wing_box_plate_gap_m
from src.tools.fabrication.kit_mass import areal_density_kg_m2
from src.tools.fabrication.pin_station import longest_pin_arm_m, overload_refusal, place_pin
from src.tools.fabrication.tubes import (
    KitUnavailable,
    Overwrap,
    PinOverload,
    PlateLoads,
    SparPlan,
    SparTorsion,
    aero_torque_nm,
    design_gust_cases,
    flight_dynamic_pressure_pa,
    hover_pitch_torque_nm,
    lightest_buildable,
    load_cases,
    plan_spar,
    plate_loads,
    root_candidates,
    root_torque_nm,
    spar_gusts,
    tube_ratio,
    wing_gust_torques,
)
from src.tools.fabrication.overwrap import size_overwrap
from src.tools.fabrication.spar_insert_plan import capacity_refusal, first_group_that_builds, insert_root_groups
from src.tools.fabrication.structure_checks import flutter_altitude_m, wing_flutter, wing_panel_geometry
from src.tools.fabrication.wing_parts import root_doubler, spar_depth_at
from src.tools.fabrication.wing_stiffness import (
    FlutterFix, WingStiffness, dbox_material_m2, stiffen_spar, wing_stiffness,
)
from src.tools.structures import flutter
from src.tools.structures.spar_tube import wing_spar_mass_kg

CHOICE_CACHE_SIZE: Final[int] = 64  # distinct (design, layout, settings, strictness, flutter) choices kept
NO_CRUISE_SPEED_REFUSAL: Final[str] = ("the design has no cruise speed (it predates the wing stiffness checks); "
                                       "re-run it to build a kit")
_CHOICE_CACHE: "OrderedDict[Hashable, Union[SparPlan, KitUnavailable]]" = OrderedDict()
# Final review M1: Streamlit sessions run on threads, so every read and write of the memo holds this lock. The choice
# itself is computed outside it: `_choose` may ask for another choice (the lenient path caches the strict one).
_CHOICE_LOCK: Final[threading.Lock] = threading.Lock()


def kit_spar_torsion(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> SparTorsion:
    """R25 torque sources: the flight torque at the flight dynamic pressure (R30) with the default airfoil Cm0 and
    the aileron's pitching-moment increment (`aileron_load`, Task 13k fix round 2),
    hover pitch control, one lift rotor at full thrust times the longer fore/aft arm from the spar at the boom
    station (none without lift booms), and the design's wing gust cases (`design_gust_cases`: V_C and V_Cmax, each
    torque at its own q with its n_gust lift; none for a record without a cruise speed)."""
    wing, q = layout.wing, flight_dynamic_pressure_pa(sizing, settings)
    aileron = wing_aileron_load(wing.semi_span_m, sizing.v_stall_ms, sizing.v_loiter_ms, settings, sizing.v_cruise_ms)

    def flight(y: float) -> float:
        return aero_torque_nm(sizing.mtow_kg, wing.semi_span_m, wing.chord_at, q, y, settings, aileron=aileron)

    gusts = wing_gust_torques(design_gust_cases(sizing), sizing.mtow_kg, wing.semi_span_m, wing.chord_at, settings)
    boom_y = max((abs(b.y_m) for b in layout.vtol_booms), default=None)
    if boom_y is None:
        return SparTorsion(flight, hover_torque_nm=0.0, hover_thrust_n=0.0, gusts=gusts)
    spar_x = socket_axis_m(layout, boom_y)[0]
    arm = max(abs(x - spar_x) for x, _, _ in layout.rotor_positions)
    thrust = sizing.vtol_thrust_per_motor_n
    return SparTorsion(flight, hover_torque_nm=hover_pitch_torque_nm(thrust, arm), hover_thrust_n=thrust,
                       gusts=gusts)


def spar_strength_worst(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
                        settings: FabricationSettings) -> tuple[str, float]:
    """The spar's worst strength ratio at sizing's take-off mass, with what it is: each plain member at its inboard
    end against the load cases it was chosen on (`tubes.load_cases`, gusts included) and the fuselage socket against
    the centreline moment. A member with bonded inserts is left out (its plain tube is not what carries it; the
    inserts were sized on the same cases). Review of Task 13r: what the CAD stage scales to the as-built mass."""
    torsion = kit_spar_torsion(sizing, layout, settings)
    boom_y = max((abs(b.y_m) for b in layout.vtol_booms), default=None)
    found = [(f"the fuselage socket ({spar.socket.od_m * 1e3:.0f} mm) under the centreline moment",
              tube_ratio(spar.socket, ((spar.centre_moment_nm, 0.0),), settings))]
    for segment in spar.segments:
        if segment.inserts or segment.sleeved:
            continue
        cases = load_cases(sizing.mtow_kg, layout.wing.semi_span_m, segment.y_start_m, boom_y, torsion, settings,
                           gusts=spar_gusts(torsion))
        found.append((f"the spar's {segment.tube.od_m * 1e3:.0f} mm member at y = {segment.y_start_m:.3f} m",
                      tube_ratio(segment.tube, cases, settings)))
    return max(found, key=lambda item: item[1])


@dataclass(frozen=True)
class _SparInputs:
    """What `kit_spar_plan` sizes the spar from: the skin joint, the outermost lift boom's station (None without
    booms), the spar depth along the span and the torque sources."""

    joint_m: float
    boom_y_m: Optional[float]
    depth_at: Callable[[float], float]
    torsion: SparTorsion


def _spar_inputs(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape,
                 settings: FabricationSettings) -> _SparInputs:
    joint = epp_kit.layout_joint_y_m(layout)
    boom_y = max((abs(b.y_m) for b in layout.vtol_booms), default=None)
    depth = spar_depth_at(layout.wing, airfoil, settings, root_doubler_m=joint,
                          root_scale=layout.root_thickness_scale)
    return _SparInputs(joint, boom_y, depth, kit_spar_torsion(sizing, layout, settings))


def _strength_plan(sizing: SizingOutput, layout: AircraftLayout, inputs: _SparInputs, settings: FabricationSettings,
                   pin_arm_m: float, root: Optional[TubeStock]) -> SparPlan:
    return plan_spar(sizing.mtow_kg, layout.wing.semi_span_m, inputs.joint_m, inputs.depth_at, inputs.boom_y_m,
                     settings, torsion=inputs.torsion, pin_arm_m=pin_arm_m, root=root)


def kit_spar_plan(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape,
                  settings: FabricationSettings, *, strict_pin: bool = True,
                  root: Optional[TubeStock] = None) -> SparPlan:
    """Spar plan with the joint where the spar leaves the pod (`wing_seat.wing_joint_y_m`: a round pod's skin at the
    wing's height, a flat pod's side), sized against bending and torsion, with its anti-rotation pin sized for the
    root torque at the pin's chordwise arm to the wing bolt (R31, K-41), at the first chord station the root doubler
    takes (K-40, `place_pin`). With `strict_pin` False (the pod search's wing-box floor) a pin no station takes sits at
    its best station instead of refusing: the kit build still refuses it, but every pod no longer looks infeasible for
    it. A forced `root` (K-36, `wing_spar_choice`) is passed to `plan_spar`; None: its first passing root."""
    inputs = _spar_inputs(sizing, layout, airfoil, settings)
    arm = longest_pin_arm_m(layout, inputs.joint_m)  # the lightest pin load: plan_spar refuses only what none bears
    try:
        plan = _strength_plan(sizing, layout, inputs, settings, arm, root)
    except PinOverload as exc:  # even the longest arm's load: no station bears it (K-41)
        if strict_pin:
            raise overload_refusal(exc) from exc
        # the pod search's lenient ask: plan the spar with the pin unloaded; `place_pin` stands in its geometry
        plan = _strength_plan(sizing, layout, inputs, settings, math.inf, root)
    torque = root_torque_nm(sizing.mtow_kg, layout.wing.semi_span_m, inputs.joint_m, inputs.boom_y_m, inputs.torsion,
                            settings)  # m1
    return place_pin(plan, torque, layout, airfoil, settings, strict_pin)


def require_cruise_speed(sizing: SizingOutput) -> float:
    """The design's cruise speed, which the wing stiffness checks need; a legacy design without one is refused."""
    if sizing.v_cruise_ms is None:
        raise KitUnavailable(NO_CRUISE_SPEED_REFUSAL)
    return sizing.v_cruise_ms


def wing_box_overwrap(layout: AircraftLayout, spar: SparPlan, loads: PlateLoads,
                      settings: FabricationSettings, *, fit: bool = True) -> Overwrap:
    """R24 between the wing-box plates (or socket bosses) as `fuselage_parts` builds them for the same loads (`fit`
    False: its fit between them unchecked, `size_overwrap`)."""
    return size_overwrap(spar.centre_moment_nm, spar.socket, wing_box_plate_gap_m(layout, spar, settings, loads),
                         settings, fit=fit)


def _built_up_spar_mass_kg(spar: SparPlan, overwrap: Overwrap, layout: AircraftLayout, airfoil: AirfoilShape,
                           settings: FabricationSettings) -> float:
    """What a root choice costs (K-36): the spar members and sockets, the centreline overwrap and the D-box sheet
    (its ladder sheet over the area `covering._dbox` books)."""
    mass = wing_spar_mass_kg(spar, settings) + overwrap.mass_kg
    if spar.dbox_thickness_m is None:
        return mass
    wing = layout.wing
    area_m2 = dbox_material_m2(spar, airfoil, wing.semi_span_m, wing.chord_at, settings,
                               section_of=functools.partial(layout.wing_section_at, airfoil))
    return mass + areal_density_kg_m2("dbox", settings, spar.dbox_thickness_m) * area_m2


def _wing_gated(layout: AircraftLayout, airfoil: AirfoilShape) -> bool:
    """Whether the wing panel lies inside TN 4197's calibrated range: the panel (joint to tip, `wing_panel_geometry`)
    is the same for every root, so it is read once, before the chain."""
    return flutter.in_calibrated_range(wing_panel_geometry(layout, airfoil, epp_kit.layout_joint_y_m(layout)))


def _lightest_root(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape,
                   settings: FabricationSettings, strict: bool, fit_overwrap: bool = True,
                   require_flutter: bool = True) -> SparPlan:
    """The built-up wing's lightest root through the whole chain (module docstring); `strict` as `kit_spar_plan`,
    and only a strict chain runs the pin-dependent root-doubler and plate checks; `fit_overwrap` False leaves the
    overwrap's fit between the plates out of the chain (the pod search's counterfactual, `kit_pod`). With
    `require_flutter` on a gated wing, a flutter shortfall refuses a root's rung (`stiffen_spar`); when every root
    refuses, the chain runs again without the requirement (its own refusal stands if it refuses too) and the choice
    carries the best fix tried (`_with_best_fix`). An advisory wing runs the chain once, without it."""
    if not (require_flutter and _wing_gated(layout, airfoil)):
        return _root_chain(sizing, layout, airfoil, settings, strict, fit_overwrap, require_flutter=False)[0]
    try:
        return _root_chain(sizing, layout, airfoil, settings, strict, fit_overwrap, require_flutter=True)[0]
    except KitUnavailable:
        spar, roots = _root_chain(sizing, layout, airfoil, settings, strict, fit_overwrap, require_flutter=False)
        return _with_best_fix(spar, sizing, layout, airfoil, settings, roots)


def _with_best_fix(spar: SparPlan, sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape,
                   settings: FabricationSettings, roots: tuple[TubeStock, ...]) -> SparPlan:
    """`spar` (the choice without the flutter requirement) with the best fix the gated chain tried recorded: its
    root with the ladder's thickest D-box sheet (the bare tube when that sheet does not fit the section)."""
    thickest_m = max(settings.dbox_sheet_thickness_m)
    v_cruise_ms, altitude_m = require_cruise_speed(sizing), flutter_altitude_m(sizing)
    try:
        sheet_m: Optional[float] = thickest_m
        estimate = wing_flutter(replace(spar, dbox_thickness_m=thickest_m), layout, airfoil, settings, v_cruise_ms,
                                altitude_m)
    except KitUnavailable:  # the spar is too large for a leading-edge D-box (`dbox_cell_at`)
        sheet_m = None
        estimate = wing_flutter(replace(spar, dbox_thickness_m=None), layout, airfoil, settings, v_cruise_ms,
                                altitude_m)
    fix = FlutterFix(spar.segments[0].tube, sheet_m, estimate, roots)
    return replace(spar, stiffness=replace(spar.stiffness, flutter_best_fix=fix))


def _root_chain(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, settings: FabricationSettings,
                strict: bool, fit_overwrap: bool, require_flutter: bool) -> tuple[SparPlan, tuple[TubeStock, ...]]:
    """One run of the chain (`_lightest_root`): the lightest root that builds, and every candidate root it had."""
    v_cruise_ms = require_cruise_speed(sizing)
    wing, loads = layout.wing, plate_loads(sizing, settings)
    inputs = _spar_inputs(sizing, layout, airfoil, settings)
    altitude_m = flutter_altitude_m(sizing)

    def check(spar: SparPlan, dbox_thickness_m: Optional[float]) -> WingStiffness:
        report = wing_stiffness(spar, airfoil, dbox_thickness_m, sizing.mtow_kg, wing.semi_span_m, wing.chord_at,
                                sizing.aspect_ratio, v_cruise_ms, settings,
                                section_of=functools.partial(layout.wing_section_at, airfoil))
        estimate = wing_flutter(replace(spar, dbox_thickness_m=dbox_thickness_m), layout, airfoil, settings,
                                v_cruise_ms, altitude_m)
        return replace(report, flutter=estimate)

    def bound(root: TubeStock) -> float:  # members and sockets only: the stiffness and pin never change a tube
        return wing_spar_mass_kg(_strength_plan(sizing, layout, inputs, settings, math.inf, root), settings)

    def build(root: TubeStock) -> tuple[SparPlan, Overwrap]:
        spar = stiffen_spar(kit_spar_plan(sizing, layout, airfoil, settings, strict_pin=strict, root=root), check,
                            settings, require_flutter=require_flutter)
        overwrap = wing_box_overwrap(layout, spar, loads, settings, fit=fit_overwrap)  # its fit is the check
        if strict:  # L-7: the root doubler's holes, then the wing-box plates and their bosses (no components yet)
            root_doubler(layout, spar, airfoil, settings)
            fuselage_parts(layout, spar, (), settings, loads=loads, plates_only=True)
        return spar, overwrap

    cases = load_cases(sizing.mtow_kg, wing.semi_span_m, inputs.joint_m, inputs.boom_y_m, inputs.torsion, settings,
                       gusts=inputs.torsion.gusts)
    depth = inputs.depth_at(inputs.joint_m)
    none_fits = capacity_refusal(inputs.joint_m, depth, cases, settings)
    plain = root_candidates(depth, cases, settings)
    # Inserts are a fallback only: the one-insert roots, then (when all refuse) the two-insert roots (review M3).
    groups = (plain,) if plain else insert_root_groups(depth, cases, settings)

    def lightest(roots: Sequence[TubeStock]) -> tuple[SparPlan, Overwrap]:
        return lightest_buildable(roots, build, lambda b: _built_up_spar_mass_kg(*b, layout, airfoil, settings),
                                  none_fits=none_fits, bound=bound)

    spar, _ = first_group_that_builds(groups, lightest, none_fits=none_fits)
    return spar, tuple(dict.fromkeys(root for group in groups for root in group))


def _choose(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, settings: FabricationSettings,
            strict_pin: bool, fit_overwrap: bool, require_flutter: bool) -> SparPlan:
    if epp_kit.is_epp(sizing):  # foam wing: the shared spar sizing booked, never the D-box (spec 6.5)
        require_cruise_speed(sizing)
        return epp_kit.epp_spar_plan(sizing, layout, settings, require_flutter=require_flutter)
    if strict_pin:
        return _lightest_root(sizing, layout, airfoil, settings, strict=True, fit_overwrap=fit_overwrap,
                              require_flutter=require_flutter)
    try:  # L-6: the strict choice whenever one exists (memoised under its own key, re-review N3), so the pod search
        return wing_spar_choice(sizing, layout, airfoil, settings, strict_pin=True,  # sees the root the kit builds
                                fit_overwrap=fit_overwrap, require_flutter=require_flutter)
    except KitUnavailable:
        return _lightest_root(sizing, layout, airfoil, settings, strict=False, fit_overwrap=fit_overwrap,
                              require_flutter=require_flutter)


def clear_spar_choice_cache() -> None:
    """Forget every memoised `wing_spar_choice` (tests/conftest.py clears it before each test)."""
    with _CHOICE_LOCK:
        _CHOICE_CACHE.clear()


def _cached_choice(key: Hashable) -> Optional[Union[SparPlan, KitUnavailable]]:
    """The memoised choice for `key`, marked most recent, or None (under the lock)."""
    with _CHOICE_LOCK:
        cached = _CHOICE_CACHE.get(key)
        if cached is not None:
            _CHOICE_CACHE.move_to_end(key)
        return cached


def _remember_choice(key: Hashable, choice: Union[SparPlan, KitUnavailable]) -> None:
    """Memoise `choice` as the most recent, evicting the oldest past CHOICE_CACHE_SIZE (under the lock)."""
    with _CHOICE_LOCK:
        _CHOICE_CACHE[key] = choice
        _CHOICE_CACHE.move_to_end(key)
        while len(_CHOICE_CACHE) > CHOICE_CACHE_SIZE:
            _CHOICE_CACHE.popitem(last=False)


def wing_spar_choice(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape,
                     settings: FabricationSettings, *, strict_pin: bool = True, fit_overwrap: bool = True,
                     require_flutter: bool = True) -> SparPlan:
    """K-36: the wing spar the kit builds (module docstring): the lightest built-up root that passes the whole chain,
    or the shared EPP selection (`epp_kit.epp_spar_plan`) for a foam wing. Refused when the design has no cruise
    speed; when every root refuses, the OD-first root's refusal followed by each other root's. `strict_pin` False
    (the pod search): the strict choice when there is one, else the lenient chain's. `fit_overwrap` False: the
    overwrap's fit between the plates left out (Task 6f2's counterfactual pod). `require_flutter` (Task 9, module
    docstring): a gated flutter shortfall is fixed by the D-box, then a stiffer root, else reported on the choice made
    without it; False: that choice directly. Memoised, refusals included (re-raised as a fresh copy, re-review N1)."""
    key = (sizing.model_dump_json(), repr(layout), airfoil.name, airfoil.coordinates, settings.model_dump_json(),
           strict_pin, fit_overwrap, require_flutter)
    cached: Optional[Union[SparPlan, KitUnavailable]] = _cached_choice(key)
    if cached is None:
        try:
            cached = _choose(sizing, layout, airfoil, settings, strict_pin, fit_overwrap, require_flutter)
        except KitUnavailable as exc:
            cached = exc.with_traceback(None)
        _remember_choice(key, cached)
    if isinstance(cached, KitUnavailable):
        # a copy (same type, args and attributes: `tubes.rollup_state`), never the memoised instance, so no two
        # callers share one exception's traceback or context
        raise copy.copy(cached).with_traceback(None)
    return cached
