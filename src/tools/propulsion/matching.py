"""Propulsion matching search (spec 6.3-6.4): the series count, motor winding, propeller and ESC for the cruise
propulsor and the lift rotors that meet every rule at every flight point, at the least propulsion + energy-storage
mass.

Rules: throttle <= MAX_MATCH_THROTTLE at the nominal bus, and <= 1.0 at the end-of-reserve loaded bus for
check_sagged points; current <= the motor's max; shaft power within the motor's and the propeller's ratings; tip Mach
<= PROP_TIP_MACH_MAX; cruise diameter <= the layout's limit; lift rotors from the disk-loading minimum diameter up to
LIFT_ROTOR_MAX_OVERSIZE x it (the next size up across a catalogue gap), the objective picks among them; the lightest
ESC with continuous current >= ESC_CURRENT_MARGIN x the highest matched current and voltage >= the charged pack;
series hybrid: only series counts with a generator voltage variant inside the bus window, and every sustained forward
point within what the bus's largest genset carries after sizing's GENERATOR_MARGIN and the BOM's SAFETY_MARGIN.
Ranking uses electrical power only (never prop_efficiency at climb points).

Objective (controller's ruling 3): hardware mass + energy-storage mass for the mission energy at this set's electrical
powers (+ hotel load): battery = energy / specific energy. Hybrid: per point, the power up to the generator's share is
priced as fuel (BSFC x (1 + FUEL_SYSTEM_FRACTION)) and the power above it as buffer battery (`priced_storage_kg`).
Ties: lower hardware mass, then lower series count, then names (deterministic).
"""

import math
from collections import Counter
from dataclasses import dataclass, replace
from typing import Callable, Final, Optional, Union

from src.schemas.assumptions import AUTO_CHEMISTRIES, Chemistry
from src.schemas.components import Cell, Esc, IceGenerator, Propeller
from src.schemas.propulsion import PropulsionMatch
from src.tools.database.catalog_variants import VOLTAGE_EPS_V
from src.tools.database.matcher import SAFETY_MARGIN, generator_fits, genset_preference, pick_genset
from src.tools.database.packs import (LOADED_MIN_V_CELL, PACK_MASS_LIMIT_KG, PackLimitError, bus_window_v,
                                     continuous_pack_mass_kg, current_limited_mass_kg, is_offered,
                                     planning_specific_energy_wh_kg)
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical.ampacity import WiringError
from src.tools.propulsion.match_result import assemble_match, pack_estimate, peak_power_w
from src.tools.propulsion.match_search import (
    MOTOR_OVERSIZE_FACTOR, PROP_OVERSIZE_FACTOR, RULE_MODEL, RULE_OVERSIZE, Bus, Drive, Motor, Option, Rejection,
    drive_for, hardest_ideal_w, option_at, propeller_shafts,
)
from src.tools.propulsion.match_types import (  # noqa: F401  (re-exported: the matching API lives here)
    CRUISE_SPEED_POINT, ESC_CURRENT_MARGIN, MAX_MATCH_THROTTLE, MAX_SAGGED_THROTTLE, PROP_TIP_MACH_MAX, FlightPoint,
    MatchContext, PropulsionMatchError,
)
from src.tools.propulsion.torque_bound import with_torque_bound
from src.tools.sizing.mass_model import FUEL_SYSTEM_FRACTION
from src.tools.sizing.mission_profile import GENERATOR_MARGIN, HYBRID_BUFFER_SOC_FLOOR, generator_power_w
from src.units import KWH_TO_J, WH_TO_J

DIAMETER_TOL_M: Final[float] = 1e-9
LIFT_ROTOR_MAX_OVERSIZE: Final[float] = 1.25  # largest lift rotor considered, x the disk-loading diameter (L2)
TOP_LIMITS_REPORTED: Final[int] = 3
MOTOR_CONSTANTS: Final[tuple[str, ...]] = ("kv", "rm_ohm", "i0_a", "max_current_a")
BusKey = tuple[Chemistry, float, float, int]
VoltageClass = tuple[Chemistry, float, float]


@dataclass(frozen=True)
class _RoleResult:
    best: dict[BusKey, Option]  # the best option per bus
    rejections: tuple[Rejection, ...]  # one per candidate that met no bus


def match_propulsion(context: MatchContext) -> PropulsionMatch:
    """The lightest feasible set (hardware + estimated energy storage), or PropulsionMatchError naming the limit."""
    classes: dict[VoltageClass, tuple[Cell, ...]] = _voltage_classes(context)
    buses: tuple[Bus, ...] = _buses(context, classes)
    cruise: _RoleResult = _role(context, False, buses)
    lift: Optional[_RoleResult] = _role(context, True, buses) if context.lift_rotor_count else None
    ranked: list[tuple[Option, Optional[Option]]] = _ranked_sets(context, buses, cruise, lift, classes)
    if not ranked:
        raise PropulsionMatchError(f"{_failure(context, cruise, lift)}{_offered_text(context)}")
    pack_limits: list[str] = []
    for cruise_option, lift_option in ranked:  # best first; a bus whose pack breaks the part limit is rejected
        cells = classes[cruise_option.bus.key[:3]]
        try:
            match = assemble_match(context, cruise_option, lift_option, cells,
                                   _hotel_kg(context, cruise_option.bus), _skipped_propellers(cruise, lift))
        except PackLimitError as exc:
            pack_limits.append(str(exc))
            continue
        return with_torque_bound(context, cruise_option, match)  # once, on the set returned
    raise PropulsionMatchError(f"no propulsion set meets every matching rule; limiting constraints - "
                               f"{pack_limits[0]} (every one of the {len(ranked)} feasible buses)")


def _skipped_propellers(cruise: _RoleResult, lift: Optional[_RoleResult]) -> tuple[str, ...]:
    """Catalogue propellers left out because their table could not be built (kept loud in the match notes)."""
    prefix: str = f"{RULE_MODEL}: "
    rejections = cruise.rejections + (lift.rejections if lift is not None else ())
    return tuple(sorted({r.rule[len(prefix):] for r in rejections if r.rule.startswith(prefix)}))


# ---------------------------------------------------------------- buses


def _pack_kg_per_j(context: MatchContext, cells: tuple[Cell, ...], series: int) -> float:
    """A bus's pack mass per joule the mission draws, per voltage class (never another class's figure): the lightest
    CONTINUOUS pack of the class's cells for the last pass's draw (`MatchContext.draw`; `packs.continuous_pack_mass_kg`:
    cells counted without rounding to whole strings, at the overhead of their own count and the delivered fraction at
    their own currents) over its energy. Fix round 2: a rounded pack's price jumped by a whole string as the draw
    moved between passes and flipped the choice; the continuous price moves only with the delivered fraction and the
    overhead's steps (6 / 35 cells). The rounding is sizing's, and a flat pod's ranking buys it (`storage_as_bought`).
    The series count does not enter. Without a draw, the chemistry's best delivered large-pack figure. inf when even the
    continuous pack is over the part limit."""
    draw = context.draw
    if draw is None:
        return 1.0 / (planning_specific_energy_wh_kg(cells[0].chemistry, context.assumptions) * WH_TO_J)
    mass: float = continuous_pack_mass_kg(cells, draw, context.assumptions)
    return mass / draw.energy_j if mass <= PACK_MASS_LIMIT_KG else math.inf


def _storage_kg_per_j(context: MatchContext, cells: tuple[Cell, ...], series: int) -> float:
    if context.is_hybrid:
        return context.assumptions.bsfc_kg_per_kwh / KWH_TO_J * (1.0 + FUEL_SYSTEM_FRACTION)
    return _pack_kg_per_j(context, cells, series)


def _buffer_kg_per_j(context: MatchContext, cells: tuple[Cell, ...], series: int) -> Optional[float]:
    """Hybrid: the buffer's mass per joule above the generator (its draw keeps HYBRID_BUFFER_SOC_FLOOR unused)."""
    return _pack_kg_per_j(context, cells, series) if context.is_hybrid else None


def _voltage_classes(context: MatchContext) -> dict[VoltageClass, tuple[Cell, ...]]:
    """Cells grouped by (chemistry, nominal, max voltage): a class fixes every bus voltage of a series count."""
    groups: dict[VoltageClass, tuple[Cell, ...]] = {}
    for cell in catalog_rows("cells"):
        if (_offered_chemistry(context, cell.chemistry) and _in_pinned_class(context, cell)
                and (is_offered(cell, context.assumptions) or cell.name == context.pinned_cell)):
            key: VoltageClass = (cell.chemistry, cell.nominal_voltage_v, cell.max_voltage_v)
            groups = {**groups, key: groups.get(key, ()) + (cell,)}
    if not groups:
        wanted: str = f"{context.chemistry} " if context.chemistry is not None else ""
        raise PropulsionMatchError(f"no {wanted}cells in the catalogue to build the pack from")
    return groups


def buses_of(context: MatchContext, series: frozenset[int]) -> tuple[tuple[int, str], ...]:
    """Every bus of these series counts the matching may use (`sizing.bus_closure`): (series, a cell of the voltage
    class), one per class whose series counts include it."""
    return tuple((count, cells[0].name) for (_, _, top), cells in _voltage_classes(context).items()
                 for count in sorted(series) if count in _series_counts(context, top))


def on_bus(context: MatchContext, bus: tuple[int, str]) -> MatchContext:
    """The context limited to one bus: its series count and its cell's voltage class (a closure's pinned cell kept)."""
    series, cell = bus
    return replace(context, offered_series=(series,), pinned_cell=context.pinned_cell or cell)


def _offered_chemistry(context: MatchContext, chemistry: str) -> bool:
    """The chemistry asked for, or without one an automatic one (high-voltage LiPo and semi-solid-state are never
    chosen automatically: a user asks for them)."""
    return chemistry == context.chemistry if context.chemistry is not None else chemistry in AUTO_CHEMISTRIES


def _in_pinned_class(context: MatchContext, cell: Cell) -> bool:
    """A cell of the pinned cell's voltage class (`MatchContext.pinned_cell`), or any cell without a pin."""
    if context.pinned_cell is None:
        return True
    pinned = next(c for c in catalog_rows("cells") if c.name == context.pinned_cell)
    return (cell.chemistry, cell.nominal_voltage_v, cell.max_voltage_v) == (
        pinned.chemistry, pinned.nominal_voltage_v, pinned.max_voltage_v)


def _max_series(max_cell_v: float) -> int:
    ratings: list[float] = [m.voltage_v for table in ("cruise_motors", "vtol_motors") for m in catalog_rows(table)]
    return max(int(math.floor((v + VOLTAGE_EPS_V) / max_cell_v)) for v in ratings)  # no cell lost to float noise


def _generator_cap_w(cell: Cell, series: int, generators: tuple[IceGenerator, ...]) -> float:
    """Most continuous power among generator variants whose output sits inside the bus window (0 when none), by
    the BOM's own window rule."""
    window: tuple[float, float] = bus_window_v(cell, series)
    return max((g.continuous_power_w for g in generators if generator_fits(g, 0.0, window)), default=0.0)


def _sustained_cap_w(bus: Bus, hotel_w: float) -> float:
    """The most a sustained forward point may draw on this hybrid bus. Sizing asks the BOM for a genset of
    GENERATOR_MARGIN x (cruise + hotel) and the BOM adds its SAFETY_MARGIN, so a bus whose largest genset covers
    both margins is one select_bom can always fit."""
    return bus.generator_cap_w / (SAFETY_MARGIN * GENERATOR_MARGIN) - hotel_w


def _buses(context: MatchContext, classes: dict[VoltageClass, tuple[Cell, ...]]) -> tuple[Bus, ...]:
    generators: tuple[IceGenerator, ...] = tuple(catalog_rows("ice_generators"))
    buses: list[Bus] = []
    for (chem, nominal, top), cells in classes.items():
        for series in _series_counts(context, top):
            cap: float = _generator_cap_w(cells[0], series, generators) if context.is_hybrid else math.inf
            if cap > 0.0:
                buses.append(Bus(chem, nominal, top, series, _storage_kg_per_j(context, cells, series), cap,
                                 _buffer_kg_per_j(context, cells, series)))
    if not buses:
        raise PropulsionMatchError(f"{_no_bus_message(classes, generators)}{_offered_text(context)}")
    return tuple(buses)


def _series_counts(context: MatchContext, max_cell_v: float) -> tuple[int, ...]:
    """The series counts tried on a voltage class: every one the motors' ratings allow, or of them the offered ones."""
    counts = range(1, _max_series(max_cell_v) + 1)
    return tuple(s for s in counts if context.offered_series is None or s in context.offered_series)


def _offered_text(context: MatchContext) -> str:
    """What a refusal adds when only some series counts were offered (the user's battery rule)."""
    if context.offered_series is None:
        return ""
    counts = ", ".join(f"{count}S" for count in context.offered_series)
    return (f" (series counts offered: {counts}; the others are off by default and switched on by the rule-level "
            "setting all_series_counts)")


def _no_bus_message(classes: dict[VoltageClass, tuple[Cell, ...]], generators: tuple[IceGenerator, ...]) -> str:
    offered = sorted({g.output_voltage_v for g in generators if g.output_voltage_v is not None})
    windows = ", ".join(f"{chem}: S x {LOADED_MIN_V_CELL[chem]:g}-{top:g} V for S = 1-{_max_series(top)}"
                        for chem, _, top in classes)
    return (f"series hybrid: no generator output voltage lies inside the bus window (end-of-reserve loaded to "
            f"charged pack voltage) of any series count ({windows}); generator voltages offered: "
            f"{', '.join(f'{v:g} V' for v in offered) or 'none'}")


# ---------------------------------------------------------------- candidates


def _cruise_propellers(context: MatchContext) -> tuple[Propeller, ...]:
    props = tuple(p for p in catalog_rows("propellers") if p.application == "cruise"
                  and p.is_folding == context.require_folding_prop
                  and p.diameter_m <= context.max_cruise_prop_diameter_m + DIAMETER_TOL_M)
    if not props:
        kind: str = "folding " if context.require_folding_prop else ""
        raise PropulsionMatchError(f"diameter: no {kind}cruise propeller in the catalogue fits the layout's "
                                   f"{context.max_cruise_prop_diameter_m:.3f} m diameter limit")
    return props


def _lift_rotors(context: MatchContext) -> tuple[Propeller, ...]:
    """Every catalogue lift rotor (all pitches) from the disk-loading diameter up to LIFT_ROTOR_MAX_OVERSIZE x it
    (fix ruling L2); across a catalogue gap wider than that, the next size up. The objective picks among them."""
    minimum: float = context.min_lift_rotor_diameter_m
    rotors = [p for p in catalog_rows("propellers") if p.application == "vtol"
              and p.diameter_m >= minimum - DIAMETER_TOL_M]
    if not rotors:
        raise PropulsionMatchError(f"diameter: no lift rotor in the catalogue reaches the disk-loading diameter "
                                   f"{minimum:.3f} m")
    limit: float = max(LIFT_ROTOR_MAX_OVERSIZE * minimum, min(p.diameter_m for p in rotors))
    return tuple(p for p in rotors if p.diameter_m <= limit + DIAMETER_TOL_M)


def _matchable(motor: Motor) -> bool:
    return all(getattr(motor, name) is not None for name in MOTOR_CONSTANTS)


def _prop_drives(prop: Propeller, motors: tuple[Motor, ...], points: tuple[FlightPoint, ...],
                 installation: float, is_lift: bool) -> tuple[tuple[Drive, ...], tuple[Rejection, ...]]:
    """Every motor winding on one propeller: drives, and one rejection per failed candidate. Pruned by power
    BEFORE the propeller's table is built. Lift rotors are never pruned as oversized: the disk-loading rule (and
    LIFT_ROTOR_MAX_OVERSIZE) already bounds their size, and a lightly loaded large rotor is what it asks for."""
    ideal_w, hardest = hardest_ideal_w(prop, points, installation)
    if prop.max_power_w < ideal_w:
        return (), (Rejection("power (propeller rating)", hardest),)
    if not is_lift and prop.max_power_w > PROP_OVERSIZE_FACTOR * ideal_w:
        return (), (Rejection(RULE_OVERSIZE, ""),)  # skipped, not a limit (reported only if nothing else is left)
    sized = [m for m in motors if m.max_power_w <= MOTOR_OVERSIZE_FACTOR * ideal_w]
    weak = tuple(Rejection("power (motor rating)", hardest) for m in sized if m.max_power_w < ideal_w)
    usable = [m for m in sized if m.max_power_w >= ideal_w]
    if not usable:
        return (), weak or (Rejection(RULE_OVERSIZE, ""),)
    shafts = propeller_shafts(prop, points, installation)
    if isinstance(shafts, Rejection):
        return (), weak + (shafts,)
    results = [drive_for(prop, m, shafts) for m in usable]
    return (tuple(r for r in results if isinstance(r, Drive)),
            weak + tuple(r for r in results if isinstance(r, Rejection)))


def _drive_options(drive: Drive, buses: tuple[Bus, ...], escs: tuple[Esc, ...], count: int,
                   cap_w: Callable[[Bus], float],
                   share_w: Callable[[Bus], float]) -> tuple[tuple[Option, ...], Optional[Rejection]]:
    """The drive on every bus (buses run by rising series count). Without any, one rejection for the drive: the
    LAST one that is not the winding's voltage rating (which only says S went too high), i.e. the limit at the
    highest S the winding allows; if every bus hit the voltage rating, the first of those."""
    options: list[Option] = []
    telling: Optional[Rejection] = None
    for bus in buses:
        result: Union[Option, Rejection] = option_at(drive, bus, escs, count, cap_w(bus), share_w(bus))
        if isinstance(result, Option):
            options.append(result)
        elif telling is None or not result.rule.startswith("motor voltage"):
            telling = result
    return tuple(options), (None if options else telling)


def _rank(option: Option) -> tuple[float, float, int, tuple[str, str, str]]:
    return option.objective_kg, option.hardware_kg, option.bus.series, option.names


def _role(context: MatchContext, is_lift: bool, buses: tuple[Bus, ...]) -> _RoleResult:
    """The best option per bus for the cruise propulsor (is_lift False) or the lift rotor set."""
    points = context.hover_points if is_lift else context.forward_points
    props = _lift_rotors(context) if is_lift else _cruise_propellers(context)
    motors = tuple(m for m in catalog_rows("vtol_motors" if is_lift else "cruise_motors") if _matchable(m))
    installation: float = 1.0 if is_lift else context.pusher_factor
    count: int = context.lift_rotor_count if is_lift else 1
    escs: tuple[Esc, ...] = tuple(sorted(catalog_rows("escs"), key=lambda e: (e.mass_kg, e.name)))

    def cap_w(bus: Bus) -> float:  # a hybrid's generator carries the cruise propulsor and the hotel load
        return math.inf if is_lift else _sustained_cap_w(bus, context.hotel_w)

    def share_w(bus: Bus) -> float:  # what the generator gives this role at a point (the rest is buffer)
        if not context.is_hybrid:
            return math.inf
        rating: float = bus.generator_cap_w if context.generator_w is None else context.generator_w
        return max(rating - context.hotel_w, 0.0)

    best: dict[BusKey, Option] = {}
    rejections: list[Rejection] = []
    for prop in props:
        drives, rejected = _prop_drives(prop, motors, points, installation, is_lift)
        rejections.extend(rejected)
        for drive in drives:
            options, why = _drive_options(drive, buses, escs, count, cap_w, share_w)
            rejections.extend([why] if why is not None else [])
            better = {o.bus.key: o for o in options if o.bus.key not in best or _rank(o) < _rank(best[o.bus.key])}
            best = {**best, **better}
    return _RoleResult(best, tuple(rejections))


# ---------------------------------------------------------------- choice and failure


def _hotel_kg(context: MatchContext, bus: Bus) -> float:
    return context.hotel_w * context.mission_duration_s * bus.storage_kg_per_j


def _current_limited_kg(context: MatchContext, options: tuple[Option, ...], cells: tuple[Cell, ...]) -> float:
    """Ruling K-13: the continuous pack mass the peak draw needs on the class's lightest cell at its current ceiling
    (`packs.current_limited_mass_kg`). Hybrid: 0 (the buffer keeps its energy pricing)."""
    if context.is_hybrid:
        return 0.0
    return current_limited_mass_kg(cells, peak_power_w(context, options), context.assumptions)


def _set_objective_kg(context: MatchContext, c: Option, lo: Optional[Option], bus: Bus,
                      cells: tuple[Cell, ...]) -> float:
    """Hardware + continuous storage: the priced energy, or the current-limited pack mass when that is heavier
    (rulings K-8, K-13: continuous, no string rounding); with `storage_as_bought`, the rounded pack instead."""
    options: tuple[Option, ...] = (c,) if lo is None else (c, lo)
    if context.storage_as_bought and not context.is_hybrid:
        try:
            return sum(o.hardware_kg for o in options) + pack_estimate(context, options, cells)[1].mass_kg
        except PackLimitError:  # no whole pack of this class holds it: never the pick
            return math.inf
    energy_kg: float = sum(o.storage_kg for o in options) + _hotel_kg(context, bus)
    storage_kg: float = max(energy_kg, _current_limited_kg(context, options, cells))
    return sum(o.hardware_kg for o in options) + storage_kg


def _wiring_kg(context: MatchContext, c: Option, lo: Optional[Option], cells: tuple[Cell, ...]) -> float:
    """The wire this set needs (`MatchContext.wiring_kg`), 0 when it is not counted. A set whose pack breaks the part
    limit counts none: the search refuses it when it is picked, as before; one that no gauge carries is never picked."""
    if context.wiring_kg is None:
        return 0.0
    try:
        return context.wiring_kg(assemble_match(context, c, lo, cells, _hotel_kg(context, c.bus)))
    except PackLimitError:
        return 0.0
    except WiringError:
        return math.inf


def _set_generator_w(context: MatchContext, c: Option) -> float:
    """The generator power the BOM picks this set's genset at. A pass that gives it (`context.generator_w`, the power
    sizing books, which `component_needs` hands the BOM and sizing's `matched_genset` uses) is taken as is, so the bus
    ranking weighs the BOM's own genset (final-review note: the set's estimate differs, g3 by 1.7 %). Without it, the
    generator sizing would ask of this set (`mission_profile.generator_power_w` on its cruise-speed power)."""
    if context.generator_w is not None:
        return context.generator_w
    cruise_w: float = max((c.electrical_w(i) for i, shaft in enumerate(c.drive.shafts)
                           if shaft.point.name == CRUISE_SPEED_POINT), default=0.0)
    return generator_power_w(cruise_w, context.hotel_w)


def _bus_genset(context: MatchContext, c: Option, bus: Bus, cells: tuple[Cell, ...],
                generators: tuple[IceGenerator, ...]) -> Optional[IceGenerator]:
    """Ruling L-19: the genset the BOM would put on this bus for this set (`matcher.pick_genset`), or None when no
    in-window genset carries it (the bus cannot be built)."""
    return pick_genset(generators, _set_generator_w(context, c), bus_window_v(cells[0], bus.series))


def _ranked_sets(context: MatchContext, buses: tuple[Bus, ...], cruise: _RoleResult, lift: Optional[_RoleResult],
                 classes: dict[VoltageClass, tuple[Cell, ...]]) -> list[tuple[Option, Optional[Option]]]:
    """Every bus's (cruise, lift) set, best first: least objective (a hybrid's includes the genset that bus carries,
    ruling L-19), then a sourced genset before an estimate one, then hardware, S, names. A hybrid bus whose window
    holds no genset for its set is left out."""
    generators: tuple[IceGenerator, ...] = tuple(catalog_rows("ice_generators")) if context.is_hybrid else ()
    choices: list[tuple[tuple[object, ...], Option, Optional[Option]]] = []
    unbuildable: list[str] = []  # hybrid buses whose window holds no genset for their set
    for bus in buses:
        c: Optional[Option] = cruise.best.get(bus.key)
        lo: Optional[Option] = lift.best.get(bus.key) if lift is not None else None
        if c is None or (lift is not None and lo is None):
            continue
        cells: tuple[Cell, ...] = classes[bus.key[:3]]
        total: float = _set_objective_kg(context, c, lo, bus, cells) + _wiring_kg(context, c, lo, cells)
        is_estimate: bool = False
        if context.is_hybrid:
            genset: Optional[IceGenerator] = _bus_genset(context, c, bus, cells, generators)
            if genset is None:
                unbuildable.append(f"{bus.series}S {bus.chemistry} ({_set_generator_w(context, c):.0f} W)")
                continue
            total, is_estimate = total + genset.mass_kg, genset_preference(genset)[1]
        hardware: float = c.hardware_kg + (lo.hardware_kg if lo else 0.0)
        choices.append(((total, is_estimate, hardware, bus.series, c.names, lo.names if lo else ()), c, lo))
    if not choices and unbuildable:
        raise PropulsionMatchError("series hybrid: no catalogue genset fits the bus window of any feasible set: "
                                   + ", ".join(unbuildable))
    return [(c, lo) for _, c, lo in sorted(choices, key=lambda item: item[0])]


def _limits(rejections: tuple[Rejection, ...]) -> str:
    limits = tuple(r for r in rejections if r.rule != RULE_OVERSIZE)
    if not limits and rejections:
        return (f"all candidates rated above {PROP_OVERSIZE_FACTOR:g}x ideal power (oversize prune): the thrust is "
                f"below what the catalogue's smallest propellers and motors are meant for")
    if not limits:
        return "no catalogue motor with matching constants or propeller survived pruning"
    unmodelled = sorted({r.rule[len(RULE_MODEL) + 2:] for r in limits if r.rule.startswith(RULE_MODEL)})
    others = [r for r in limits if not r.rule.startswith(RULE_MODEL)]
    counted = Counter((r.rule, r.point) for r in others).most_common(TOP_LIMITS_REPORTED)
    parts = [f"{rule}{' at ' + point if point else ''} ({n} of {len(limits)} candidates)"
             for (rule, point), n in counted]
    if unmodelled:  # one entry, so table failures never crowd the physical limits out of the report
        model_count: int = len(limits) - len(others)
        parts.append(f"{RULE_MODEL} for {', '.join(unmodelled)} ({model_count} of {len(limits)} candidates)")
    return "; ".join(parts)


def _failure(context: MatchContext, cruise: _RoleResult, lift: Optional[_RoleResult]) -> PropulsionMatchError:
    if cruise.best and lift is not None and lift.best:
        cruise_s = sorted({k[3] for k in cruise.best})
        lift_s = sorted({k[3] for k in lift.best})
        return PropulsionMatchError(f"no common bus voltage: the cruise propulsor works at S={cruise_s}, the lift "
                                    f"rotors at S={lift_s}")
    scopes = ((f"cruise propulsor (propellers up to {context.max_cruise_prop_diameter_m:.3f} m diameter)", cruise),
              (f"lift rotors (at least {context.min_lift_rotor_diameter_m:.3f} m diameter)", lift))
    parts: list[str] = [f"{scope}: {_limits(result.rejections)}" for scope, result in scopes
                        if result is not None and not result.best]
    return PropulsionMatchError("no propulsion set meets every matching rule; limiting constraints - "
                                + " | ".join(parts))
