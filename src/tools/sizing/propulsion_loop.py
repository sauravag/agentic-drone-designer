"""Outer sizing loop around propulsion matching (spec 6.5).

Pass 0 sizes with the seed efficiencies. After each converged sizing the propulsion set is matched at that design's
flight points, and the design is re-sized with that record frozen: its efficiencies per phase, its part masses, its
operating points and its propeller and rotor diameters. The loop stops when the re-match repeats the record the design
was sized with: the same set and cell, with the operating points equal within the sizing tolerance, so every design is
matched at its own MTOW (ruling K-38). A repeated set with another cell or other operating points re-sizes. A cycle
(sets A -> B -> A, or one set's records A1 -> A2 -> A1) resolves to the member with the lowest sized MTOW whose record
was matched at a mass at least that MTOW (self-consistent: it meets the points of a heavier design), reusing its sized
evaluation (ruling K-10); when no member of a cycle of sets is, or the solver gives no `mtow_of`, it takes the heavier
set, which is feasible at both masses, and re-sizes once with it. Either is noted. No settled record within
MAX_PROPULSION_PASSES matches is a readable sizing failure.

Ruling R2: this module never imports mission_solver. The solver hands in `size_pass` and `context_for` callables, so
the loop stays generic in the solver's evaluation type.
"""

import logging
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Final, Generic, Optional, TypeVar, Union

from src.schemas.assumptions import Chemistry, DesignAssumptions
from src.schemas.pack_draw import PackDraw
from src.schemas.propulsion import OperatingPoint, PropulsionMatch, SetKey
from src.schemas.state import PhaseResult
from src.tools.database.packs import bus_window_v
from src.tools.database.seed_data import catalog_rows
from src.tools.propulsion.match_types import FlightPoint, MatchContext, PropulsionMatchError
from src.tools.propulsion.matching import match_propulsion
from src.tools.sizing.aero_model import air_properties, speed_of_sound_ms
from src.tools.sizing.bus_closure import BusClosure
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.layouts import LayoutSpec
from src.tools.sizing.mass_model import MatchedHardware, lift_unit_mass_kg
from src.tools.sizing.mission_profile import (FORWARD_PHASES, VTOL_THRUST_TO_WEIGHT, PhaseSpec,
                                              PropulsionEfficiencies)
from src.units import G0

logger: logging.Logger = logging.getLogger(__name__)

# Raised from 6 under spec 6.8 (tuned for closure). Ruling K-38 (matched at own MTOW): g3 settles in 8 matched passes
# (a climb through four sets, then the record settling at its own mass), g2_vtail and g1_hand in 4, the others 1-2
# (tests/test_matched_at_own_mass.py pins g3's count, so headroom erosion is caught).
MAX_PROPULSION_PASSES: Final[int] = 12
# Largest cruise propeller the layout's clearance allows, as a multiple of the weight-based reference diameter
# (`mass_model.prop_reference_diameter_m`; controller's call D3; tunable per spec 6.8). The matched
# diameter then drives the gear, pusher gap and clearance checks.
PROP_MAX_TO_FUSELAGE_DIAMETER_RATIO: Final[float] = 3.0
# Ruling K-38/K-39: a re-match is the record a design was sized with when every operating-point float agrees within
# this relative tolerance. Basis: measured dMTOW/MTOW ~ 1.6e-3 x the relative change in the points (K-38 review,
# g3/g2_vtail/g1_hand), so 1e-6 moves the MTOW by ~1.6e-9, about mission_solver.MTOW_REL_TOL on mass.
OPERATING_POINT_REL_TOL: Final[float] = 1e-6
HOVER_POINT: Final[str] = "Hover"
HOVER_PEAK_POINT: Final[str] = "Hover_Peak"
HYBRID_BUFFER_CHEMISTRY: Final[str] = "lipo"  # the hybrid buffer needs LiPo discharge rates, unless asked otherwise

E = TypeVar("E")


@dataclass(frozen=True)
class MatchedSizing(Generic[E]):
    evaluation: E  # the design sized with `match` frozen
    match: PropulsionMatch
    passes: int  # sizing passes with a matched set (pass 0 not counted)


# ------------------------------------------------------------------ flight points


def _forward_point(spec: PhaseSpec, phase: PhaseResult, efficiency: float, isa_offset_c: float) -> FlightPoint:
    """Thrust = the phase's mean propulsive power x the efficiency it was sized with / its airspeed."""
    _, mu = air_properties(spec.altitude_m, isa_offset_c)
    return FlightPoint(
        name=spec.name, is_hover=False, airspeed_ms=spec.speed_ms, rho=spec.rho, mu=mu,
        speed_of_sound_ms=speed_of_sound_ms(spec.altitude_m, isa_offset_c),
        thrust_n=phase.propulsive_power_w * efficiency / spec.speed_ms, duration_s=spec.duration_s,
        check_sagged=spec.climb_rate_ms > 0.0,
    )


def _hover_points(hover: Sequence[PhaseSpec], weight_n: float, rotor_count: int,
                  isa_offset_c: float) -> tuple[FlightPoint, ...]:
    """Per rotor at T/W 1 (the hover phases' energy) and at VTOL_THRUST_TO_WEIGHT (installed peak, no duration),
    both at the take-off site and both re-checked on the sagged pack."""
    site: PhaseSpec = hover[0]
    _, mu = air_properties(site.altitude_m, isa_offset_c)
    sound: float = speed_of_sound_ms(site.altitude_m, isa_offset_c)
    per_rotor: float = weight_n / rotor_count
    duration: float = sum(s.duration_s for s in hover)
    return tuple(
        FlightPoint(name=name, is_hover=True, airspeed_ms=0.0, rho=site.rho, mu=mu, speed_of_sound_ms=sound,
                    thrust_n=ratio * per_rotor, duration_s=seconds, check_sagged=True)
        for name, ratio, seconds in ((HOVER_POINT, 1.0, duration), (HOVER_PEAK_POINT, VTOL_THRUST_TO_WEIGHT, 0.0))
    )


def flight_points(plan: Sequence[PhaseSpec], phases: Sequence[PhaseResult], efficiencies: PropulsionEfficiencies,
                  mtow_kg: float, rotor_count: int, isa_offset_c: float) -> tuple[FlightPoint, ...]:
    """The points the propulsion must meet for one sized design (spec 6.4): each forward phase at its mean power,
    and for lift rotors the hover points at the take-off weight."""
    results: dict[str, PhaseResult] = {p.name: p for p in phases}
    forward: tuple[FlightPoint, ...] = tuple(
        _forward_point(spec, results[spec.name], efficiencies.forward_for(spec.name), isa_offset_c)
        for spec in plan if not spec.is_hover)
    hover: list[PhaseSpec] = [spec for spec in plan if spec.is_hover]
    if not hover or rotor_count == 0:
        return forward
    return forward + _hover_points(hover, mtow_kg * G0, rotor_count, isa_offset_c)


VTAIL_FOLDING_BASIS: Final[str] = (
    "the user, 2026-12-26: 'On a V tail, the propeller should be a folding propeller, and even if it breaks on "
    "landing, I don't care.' A V-tail is a pusher, launched by hand or vertically, never from a runway (the user, "
    "2026-12-26: 'No wheels'; `requirements.VTAIL_PUSHER_NO_RUNWAY`): a hand-launched one is belly-landed and folds by "
    "the hand launch's rule; a vertical launch's V-tail lands on its legs and is left as it was until asked. The "
    "folding propellers are the catalogue's (`catalog_variants`: each cruise propeller with its hub and hinge, 1.3 "
    "times its mass, an estimate); the matching gives them the same efficiency, and no folded drag is modelled, "
    "since in flight the propeller turns. Letting the propeller strike in a landing departs from 23.925(b) by the "
    "user's decision of 2026-12-26")


def needs_folding_prop(is_hand_launch: bool) -> bool:
    """A hand launch's propeller folds, and with it every belly-landed V-tail's (VTAIL_FOLDING_BASIS)."""
    return is_hand_launch


def match_context(points: tuple[FlightPoint, ...], *, is_hybrid: bool, lift_rotor_count: int,
                  rotor_diameter_m: float, prop_reference_m: float, is_hand_launch: bool, spec: LayoutSpec,
                  hotel_w: float, assumptions: DesignAssumptions,
                  generator_w: Optional[float] = None, energy_reserve: Optional[float] = None,
                  chemistry: Optional[str] = None, draw: Optional[PackDraw] = None,
                  v_cruise_ms: Optional[float] = None) -> MatchContext:
    """The matching inputs (controller's rulings D3): cruise D up to PROP_MAX_TO_FUSELAGE_DIAMETER_RATIO x the
    weight-based reference diameter; folding propellers for a hand launch; lift rotors at least the disk-loading
    diameter; the pusher installation factor for any pusher layout; the chemistry the user asked for (`chemistry`), else
    LiPo for a hybrid buffer, else the search picks among the automatic ones."""
    return MatchContext(
        points=points, chemistry=chemistry or (HYBRID_BUFFER_CHEMISTRY if is_hybrid else None), is_hybrid=is_hybrid,
        lift_rotor_count=lift_rotor_count, min_lift_rotor_diameter_m=rotor_diameter_m,
        max_cruise_prop_diameter_m=PROP_MAX_TO_FUSELAGE_DIAMETER_RATIO * prop_reference_m,
        require_folding_prop=needs_folding_prop(is_hand_launch),
        pusher_factor=1.0 if spec.propeller == "tractor_nose" else assumptions.pusher_efficiency_factor,
        hotel_w=hotel_w, assumptions=assumptions, generator_w=generator_w if is_hybrid else None,
        energy_reserve=None if is_hybrid else energy_reserve, draw=draw, v_cruise_ms=v_cruise_ms,
    )


# ------------------------------------------------------------------ what a matched set feeds back


def efficiencies_from(match: PropulsionMatch, seed: PropulsionEfficiencies) -> PropulsionEfficiencies:
    """The matched set's efficiency per phase. Without lift rotors the hover values are never used: the seed's are
    kept so the record stays valid."""
    eff = match.efficiencies
    return PropulsionEfficiencies({name: eff[name] for name in FORWARD_PHASES},
                                  eff.get(HOVER_POINT, seed.hover), eff.get(HOVER_PEAK_POINT, seed.hover_peak))


def _part(table: str, name: str) -> Any:
    found = next((row for row in catalog_rows(table) if row.name == name), None)
    if found is None:
        raise PropulsionMatchError(f"matched part {name!r} is not in the {table} catalogue")
    return found


def _stored_or_catalogue(stored: Optional[float], table: str, name: str, field: str) -> float:
    return stored if stored is not None else getattr(_part(table, name), field)


def _cell_chemistry(match: PropulsionMatch) -> Chemistry:
    return match.cell_chemistry or _part("cells", match.cell_name).chemistry


def matched_hardware(match: PropulsionMatch, lift_rotor_count: int) -> MatchedHardware:
    """Part masses, diameters and cell chemistry of the matched set: as stored on the match, or (records written
    before they were stored) from the catalogue by name."""
    m = match
    cruise_kg: float = (_stored_or_catalogue(m.cruise_motor_kg, "cruise_motors", m.cruise_motor, "mass_kg")
                        + _stored_or_catalogue(m.cruise_propeller_kg, "propellers", m.cruise_propeller, "mass_kg")
                        + _stored_or_catalogue(m.cruise_esc_kg, "escs", m.cruise_esc, "mass_kg"))
    cruise_d: float = _stored_or_catalogue(m.cruise_propeller_diameter_m, "propellers", m.cruise_propeller,
                                           "diameter_m")
    chemistry: str = _cell_chemistry(m)
    window: tuple[float, float] = bus_window_v(_part("cells", m.cell_name), m.series)
    if m.lift_motor is None or m.lift_rotor is None or m.lift_esc is None or lift_rotor_count == 0:
        return MatchedHardware(cruise_kg, 0.0, cruise_d, cell_chemistry=chemistry, bus_window_v=window)
    unit: float = lift_unit_mass_kg(_stored_or_catalogue(m.lift_motor_kg, "vtol_motors", m.lift_motor, "mass_kg"),
                                    _stored_or_catalogue(m.lift_rotor_kg, "propellers", m.lift_rotor, "mass_kg"),
                                    _stored_or_catalogue(m.lift_esc_kg, "escs", m.lift_esc, "mass_kg"))
    rotor_d: float = _stored_or_catalogue(m.lift_rotor_diameter_m, "propellers", m.lift_rotor, "diameter_m")
    return MatchedHardware(cruise_kg, lift_rotor_count * unit, cruise_d, rotor_d, chemistry, window)


# ------------------------------------------------------------------ the loop


def _describe(match: PropulsionMatch) -> str:
    lift: str = f", {match.lift_motor} on {match.lift_rotor}" if match.lift_motor else ""
    return f"{match.series}S {match.cruise_motor} on {match.cruise_propeller}{lift} ({match.propulsion_mass_kg:.3f} kg)"


def _same_point(sized: OperatingPoint, again: OperatingPoint, rel_tol: float) -> bool:
    other: dict[str, Any] = again.model_dump()
    return all(math.isclose(value, other[name], rel_tol=rel_tol, abs_tol=0.0) if isinstance(value, float)
               else value == other[name] for name, value in sized.model_dump().items())


def _same_record(sized: PropulsionMatch, again: PropulsionMatch, rel_tol: float) -> bool:
    """Ruling K-38: the re-match keeps the set and the cell, and every operating point agrees within `rel_tol` (so the
    record a design was sized with is the match made at that design's own MTOW)."""
    if (sized.set_key, sized.cell_name) != (again.set_key, again.cell_name):
        return False
    if len(sized.operating_points) != len(again.operating_points):
        return False
    return all(_same_point(p, q, rel_tol) for p, q in zip(sized.operating_points, again.operating_points))


def _cycle_choice(found: PropulsionMatch, history: tuple[PropulsionMatch, ...]) -> PropulsionMatch:
    """The heaviest set of the cycle (from the earlier visit of `found`'s set to now), with a note."""
    start: int = next(i for i, m in enumerate(history) if m.set_key == found.set_key)
    latest: dict[SetKey, PropulsionMatch] = {m.set_key: m for m in (*history[start:], found)}
    heaviest: PropulsionMatch = max(latest.values(), key=lambda m: (m.propulsion_mass_kg, m.set_key))
    note: str = (f"propulsion sets cycled between {' / '.join(_describe(m) for m in latest.values())}; using the "
                 f"heavier set {_describe(heaviest)}, which is feasible at both masses")
    logger.warning(note)
    return heaviest.model_copy(update={"notes": (*heaviest.notes, note)})


@dataclass(frozen=True)
class _Visit(Generic[E]):
    """One matched record: the mass it was matched at, and the evaluation sized with it."""
    match: PropulsionMatch
    matched_at_kg: float
    evaluation: E


@dataclass(frozen=True)
class _Cycle:
    """Where a cycle starts in the history, and whether it is a cycle of one set's records (K-38) or of sets."""
    start: int
    of_records: bool


def _cycle(found: PropulsionMatch, history: tuple[PropulsionMatch, ...], rel_tol: float) -> Optional[_Cycle]:
    """A re-match of the last set is a re-size (K-38) unless it repeats an earlier record of that set's trailing run
    (a cycle of records); a set seen before another set is a cycle of sets; else None."""
    run: int = len(history)
    while run > 0 and history[run - 1].set_key == found.set_key:
        run -= 1
    if run < len(history):
        return next((_Cycle(i, True) for i in range(run, len(history) - 1)
                     if _same_record(history[i], found, rel_tol)), None)
    start: Optional[int] = next((i for i, m in enumerate(history) if m.set_key == found.set_key), None)
    return None if start is None else _Cycle(start, False)


def _members(found_at_kg: float, visits: tuple["_Visit[E]", ...], cycle: _Cycle) -> tuple["_Visit[E]", ...]:
    """The cycle's members: every record of a one-set cycle, else each set's latest visit. The member `found` repeats
    is re-dated to the mass `found` was matched at (it meets the points of that design)."""
    span: tuple[_Visit[E], ...] = visits[cycle.start:]
    if cycle.of_records:
        return (replace(span[0], matched_at_kg=found_at_kg), *span[1:])
    found_key: SetKey = visits[cycle.start].match.set_key
    latest: dict[SetKey, _Visit[E]] = {v.match.set_key: v for v in span}
    return tuple(replace(v, matched_at_kg=found_at_kg) if key == found_key else v for key, v in latest.items())


def _consistent_choice(members: tuple["_Visit[E]", ...], mtow_of: Callable[[E], float]) -> Optional["_Visit[E]"]:
    """Ruling K-10: of the cycle's members, the one with the lowest sized MTOW whose record was matched at a mass >=
    that MTOW, with a note; None when no member is self-consistent."""
    consistent = [v for v in members if v.matched_at_kg >= mtow_of(v.evaluation)]
    if not consistent:
        return None
    best: _Visit[E] = min(consistent, key=lambda v: (mtow_of(v.evaluation), v.match.set_key))
    note: str = (f"propulsion sets cycled between {' / '.join(_describe(v.match) for v in members)}; using "
                 f"{_describe(best.match)}, the lightest design ({mtow_of(best.evaluation):.3f} kg) whose set was "
                 f"matched at a mass at least its own ({best.matched_at_kg:.3f} kg)")
    logger.warning(note)
    return replace(best, match=best.match.model_copy(update={"notes": (*best.match.notes, note)}))


def _resolve_cycle(found: PropulsionMatch, history: tuple[PropulsionMatch, ...], members: tuple["_Visit[E]", ...],
                   of_records: bool, mtow_of: Optional[Callable[[E], float]]) -> Optional["_Visit[E]"]:
    """K-10's member, else (a cycle of sets) None for the heavier-set fallback; a cycle of one set's records with no
    self-consistent member is a readable failure."""
    visit = _consistent_choice(members, mtow_of) if mtow_of is not None else None
    if visit is not None or not of_records:
        return visit
    raise PropulsionMatchError(f"the operating points of {_describe(found)} did not settle: its re-matches cycled "
                               f"with no design matched at its own mass ({len(history)} passes)")


def size_with_matching(size_pass: Callable[[PropulsionEfficiencies, Optional[PropulsionMatch]], E],
                       context_for: Callable[[E], MatchContext], seed: PropulsionEfficiencies,
                       match: Callable[[MatchContext], PropulsionMatch] = match_propulsion,
                       mtow_of: Optional[Callable[[E], float]] = None,
                       rel_tol: float = OPERATING_POINT_REL_TOL,
                       buses: Optional[BusClosure] = None) -> MatchedSizing[E]:
    """Size, match, re-size with the record frozen, until the re-match repeats the record the design was sized with
    (ruling K-38: same set and cell, operating points within `rel_tol`). PropulsionMatchError when the matching finds
    no set, or when nothing settles within MAX_PROPULSION_PASSES matches. `mtow_of` enables the self-consistent cycle
    choice (ruling K-10); with `buses` as well, the settled design is closed again on every bus with a lighter real
    pack, and the lightest take-off mass wins (`_Loop.close_on_buses`, fix round 2)."""
    loop: _Loop[E] = _Loop(size_pass, context_for, seed, match, mtow_of, rel_tol, buses)
    return loop.settle(size_pass(seed, None))


@dataclass(frozen=True)
class _Passes(Generic[E]):
    """What the passes ended on: the result, and for a cycle of sets its self-consistent members and series counts."""
    result: MatchedSizing[E]
    others: tuple[MatchedSizing[E], ...] = ()
    cycle: str = ""  # the cycle's sets, for the note
    series: Optional[frozenset[int]] = None


@dataclass(frozen=True)
class _Loop(Generic[E]):
    size_pass: Callable[[PropulsionEfficiencies, Optional[PropulsionMatch]], E]
    context_for: Callable[[E], MatchContext]
    seed: PropulsionEfficiencies
    match: Callable[[MatchContext], PropulsionMatch]
    mtow_of: Optional[Callable[[E], float]]
    rel_tol: float
    buses: Optional[BusClosure]

    def settle(self, evaluation: E) -> MatchedSizing[E]:
        """The passes, then the bus closure. A refusal with a last design that could be sized falls back to the other
        buses; one without (the pass limit, a cycle that does not resolve) propagates from `passes` as it is."""
        ended: Union[_Passes[E], _RefusedPass] = self._attempt(evaluation)
        if isinstance(ended, _RefusedPass):
            if self.buses is None or self.mtow_of is None:
                raise ended.refusal
            return self.fall_back(ended, self.buses, self.mtow_of)
        if self.buses is None or self.mtow_of is None:
            return ended.result
        return self.close_on_buses(ended, self.buses, self.mtow_of)

    def _attempt(self, evaluation: E) -> Union[_Passes[E], "_RefusedPass"]:
        try:
            return self.passes(evaluation)
        except _RefusedPass as refused:
            return refused

    def fall_back(self, refused_pass: "_RefusedPass", buses: BusClosure,
                  mtow_of: Callable[[E], float]) -> MatchedSizing[E]:
        """Fix round 3: the matched bus refused (a wall, or no set); every other bus (`BusClosure.all_buses`, lightest
        real pack first) is closed from the last design that could be sized, and the lightest take-off mass wins,
        with a note naming the refusal and every bus. Only when every bus refuses is the design refused, with the
        matched bus's refusal and (fix round 4) each other bus's refusal on a line of its own."""
        refusal: Exception = refused_pass.refusal
        start: E = refused_pass.last_evaluation
        refused_set: Optional[PropulsionMatch] = refused_pass.refused_match
        closed: list[MatchedSizing[E]] = []
        refused: list[str] = []
        for bus in buses.all_buses(start, refused_set):
            result = self._on_bus(buses, bus, start)
            if isinstance(result, str):
                refused.append(result)
            else:
                closed.append(result)
        if not closed:
            if not refused:
                raise refusal
            raise _every_bus_refused(refusal, refused) from refusal
        best: MatchedSizing[E] = min(closed, key=lambda c: (mtow_of(c.evaluation), c.match.set_key,
                                                            c.match.cell_name))
        named: str = _describe(refused_set) if refused_set is not None else "the matched set"
        others: str = "; ".join(f"{_describe(c.match)}, {c.match.cell_name}: {mtow_of(c.evaluation):.3f} kg"
                                for c in _unique(sorted(closed, key=lambda c: mtow_of(c.evaluation)), mtow_of))
        no_set: str = f"; refused: {'; '.join(refused)}" if refused else ""
        note: str = (f"{named} refused ({refusal}); the other buses were closed from the last design that could be "
                     f"sized ({others}){no_set}; using the lightest, {_describe(best.match)} with "
                     f"{best.match.cell_name} ({mtow_of(best.evaluation):.3f} kg)")
        logger.warning(note)
        return replace(best, match=best.match.model_copy(update={"notes": (*best.match.notes, note)}))

    def passes(self, evaluation: E) -> _Passes[E]:
        """The matched passes from `evaluation` until the record repeats, or a cycle is resolved."""
        history: tuple[PropulsionMatch, ...] = ()
        visits: tuple[_Visit[E], ...] = ()
        for pass_no in range(1, MAX_PROPULSION_PASSES + 1):
            try:
                found: PropulsionMatch = self.match(self.context_for(evaluation))
            except PropulsionMatchError as exc:
                raise _RefusedPass(exc, evaluation, None) from exc
            found_at: float = self.mtow_of(evaluation) if self.mtow_of is not None else math.nan
            if history and _same_record(history[-1], found, self.rel_tol):
                return _Passes(MatchedSizing(evaluation, history[-1], pass_no - 1))
            cycle: Optional[_Cycle] = _cycle(found, history, self.rel_tol)
            if cycle is not None:
                return self._resolve(found, history, _members(found_at, visits, cycle), cycle.of_records, pass_no)
            if pass_no == MAX_PROPULSION_PASSES:
                break
            logger.info("Propulsion pass %d: %s, cell %s", pass_no, _describe(found), found.cell_name)
            try:
                sized: E = self.size_pass(efficiencies_from(found, self.seed), found)
            except (PropulsionMatchError, SizingDivergenceError) as exc:
                raise _RefusedPass(exc, evaluation, found) from exc
            evaluation = sized
            history = (*history, found)
            visits = (*visits, _Visit(found, found_at, evaluation))
        raise PropulsionMatchError(_unsettled(found, history))

    def _resolve(self, found: PropulsionMatch, history: tuple[PropulsionMatch, ...], members: tuple[_Visit[E], ...],
                 of_records: bool, pass_no: int) -> _Passes[E]:
        """K-10's member, else the heavier set re-sized once; a cycle of sets also hands on its other
        self-consistent members and its series counts."""
        visit = _resolve_cycle(found, history, members, of_records, self.mtow_of)
        if visit is not None:
            result: MatchedSizing[E] = MatchedSizing(visit.evaluation, visit.match, pass_no - 1)
        else:
            chosen: PropulsionMatch = _cycle_choice(found, history)
            result = MatchedSizing(self.size_pass(efficiencies_from(chosen, self.seed), chosen), chosen, pass_no)
        if of_records or self.mtow_of is None:
            return _Passes(result)
        mtow_of = self.mtow_of
        others = tuple(MatchedSizing(v.evaluation, v.match, pass_no - 1) for v in members
                       if v.matched_at_kg >= mtow_of(v.evaluation) and v.evaluation is not result.evaluation)
        return _Passes(result, others, " / ".join(_describe(v.match) for v in members),
                       frozenset(v.match.series for v in members))

    def close_on_buses(self, ended: _Passes[E], buses: BusClosure, mtow_of: Callable[[E], float]) -> MatchedSizing[E]:
        """Fix round 2: every bus `buses` names for the design the passes ended on (`bus_closure`) is closed on its
        own from that design, to its own fixed point and matched at its own mass (a
        loop limited to that bus, which settles its own cycles by K-10). With a cycle's other self-consistent members,
        the lightest take-off mass wins. Buses are closed one at a time, the most promising first; a lighter design (a
        smaller draw) becomes the start, and the buses it names are looked at anew. A note names every candidate and
        its mass."""
        current: MatchedSizing[E] = ended.result
        candidates: list[MatchedSizing[E]] = [current, *ended.others]
        refused: list[str] = []
        tried: set[Any] = set()  # the buses closed from the current design
        closed_once: set[Any] = set()  # the buses closed once only, from any design
        while True:
            fresh = [bus for bus, once in buses.buses(current.evaluation, ended.series)
                     if bus not in tried and not (once and bus in closed_once)]
            if not fresh:
                break
            tried.add(fresh[0])  # the most promising first (`BusClosure.buses` order)
            closed_once.add(fresh[0])
            closed = self._on_bus(buses, fresh[0], current.evaluation)
            if isinstance(closed, str):
                refused.append(closed)
                continue
            candidates.append(replace(closed, passes=current.passes + closed.passes))
            if mtow_of(closed.evaluation) < mtow_of(current.evaluation):
                current, tried = candidates[-1], set()  # a lighter design draws less: its buses are looked at anew
        current = min(candidates, key=lambda c: (mtow_of(c.evaluation), c.match.set_key, c.match.cell_name))
        if len(candidates) == 1 and not refused:
            return current
        note: str = _closure_note(ended, candidates, refused, current, mtow_of)
        logger.warning(note)
        return replace(current, match=current.match.model_copy(update={"notes": (*current.match.notes, note)}))

    def _on_bus(self, buses: BusClosure, bus: Any, start: E) -> Union[MatchedSizing[E], str]:
        """The design closed on one bus from `start`, or why it does not close there."""
        on_one: _Loop[E] = replace(self, context_for=lambda ev: buses.restrict(self.context_for(ev), bus), buses=None)
        try:
            return on_one.passes(start).result
        except (PropulsionMatchError, SizingDivergenceError, _RefusedPass) as exc:
            return f"{_bus_text(bus)}: {exc}"


class _RefusedPass(Exception):
    """A refusal inside the passes that has a last design that could be sized (fix round 4): it carries that design
    and the set that refused beside the refusal, for `_Loop.fall_back`, and leaves the refusal itself unchanged.
    Its message is the refusal's. It never leaves `_Loop`: `settle` falls back, or re-raises the refusal."""

    def __init__(self, refusal: Exception, last_evaluation: Any, refused_match: Optional[PropulsionMatch]) -> None:
        super().__init__(str(refusal))
        self.refusal: Exception = refusal
        self.last_evaluation: Any = last_evaluation
        self.refused_match: Optional[PropulsionMatch] = refused_match


def _every_bus_refused(refusal: Exception, refused: list[str]) -> Exception:
    """The matched bus's refusal, then each other bus's on a line of its own, as a new exception of the refusal's
    type (its family, PropulsionMatchError or SizingDivergenceError, when that type takes more than a message)."""
    text: str = "\n".join((f"{refusal}", "the other buses refused too:", *(f"- {line}" for line in refused)))
    try:
        return type(refusal)(text)
    except TypeError:  # e.g. FpvSizingError(size_in, reason)
        family = PropulsionMatchError if isinstance(refusal, PropulsionMatchError) else SizingDivergenceError
        return family(text)


def _unique(candidates: list[MatchedSizing[E]], mtow_of: Callable[[E], float]) -> list[MatchedSizing[E]]:
    """Each closed design once (fix round 3: the same bus closed from two starts gave the same design twice)."""
    seen: set[tuple[Any, ...]] = set()
    kept: list[MatchedSizing[E]] = []
    for c in candidates:
        key = (c.match.set_key, c.match.cell_name, round(mtow_of(c.evaluation), 9))
        if key not in seen:
            seen.add(key)
            kept.append(c)
    return kept


def _bus_text(bus: Any) -> str:
    """A bus as a note names it: (series, a cell of its voltage class) -> '6S on the <cell> voltage class'."""
    if isinstance(bus, tuple) and len(bus) == 2:
        return f"{bus[0]}S on the {bus[1]} voltage class"
    return str(bus)


def _closure_note(ended: _Passes[E], candidates: list[MatchedSizing[E]], refused: list[str], best: MatchedSizing[E],
                  mtow_of: Callable[[E], float]) -> str:
    closed: str = "; ".join(f"{_describe(c.match)}, {c.match.cell_name}: {mtow_of(c.evaluation):.3f} kg"
                            for c in _unique(sorted(candidates, key=lambda c: mtow_of(c.evaluation)), mtow_of))
    why: str = (f"propulsion sets cycled between {ended.cycle}" if ended.cycle
                else "the propulsion passes settled")
    no_set: str = f"; no closed design on {'; '.join(refused)}" if refused else ""
    return (f"{why}: the buses that could give a lighter aircraft were closed to their own take-off mass ({closed})"
            f"{no_set}; using "
            f"the lightest, {_describe(best.match)} with {best.match.cell_name} ({mtow_of(best.evaluation):.3f} kg)")


def _unsettled(found: PropulsionMatch, history: tuple[PropulsionMatch, ...]) -> str:
    """The cap error: the record of one set whose operating points were still moving, or the sets tried."""
    if history and found.set_key == history[-1].set_key:
        return (f"the record of {_describe(found)} did not settle in {MAX_PROPULSION_PASSES} passes (the set repeated "
                f"but its operating points were still moving)")
    tried: str = "; ".join(_describe(m) for m in (*history, found))
    return f"the propulsion set did not settle in {MAX_PROPULSION_PASSES} passes (sets tried: {tried})"
