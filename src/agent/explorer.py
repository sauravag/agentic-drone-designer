"""Option explorer (spec 6.1-6.3): single changes that make a failed design close, or sensitivities of a
converged one, judged with sizing + catalog only (`evaluator.evaluate`), never aero/CAD/SITL.

Search kinds: discrete levers are one evaluation; monotone continuous levers check their bound first and then
bisect between the bound and the requested value to the lever's resolution; cruise speed is not monotone, so it
is scanned then bisected at the closing transition nearest the request.

`relative_change` is |new - requested| / |requested| for continuous levers. Discrete levers (propulsion, runway,
group limit) use `DISCRETE_RELATIVE_CHANGE` = 1.0, i.e. "as big as a 100 % relaxation": they rank after any
partial continuous relaxation yet stay comparable with one that has to go all the way.

Basis (rulings K-58, K-67, K-72, K-73): levers are searched on the model estimate and the chosen option is closed on
the run's kit settings; a closure reference that closes on the model estimate but fails as built has its levers
searched on the kit closure instead (the bisect needs a failing request, which only the kit closure gives it).
"""

import math
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Final, Literal, Mapping, Optional

from src.agent.critic import PROPULSION_STAGE
from src.agent.evaluator import Evaluation, evaluate, evaluate_as_run, round_fact, with_reserve_floor
from src.schemas.assumptions import SERIES_HYBRID, DesignAssumptions
from src.schemas.changes import (FIELD_LABELS, AssumptionChanges, ChangeSet, KnobChanges, RequirementChanges,
                                 apply_changes)
from src.schemas.fabrication import FabricationSettings
from src.schemas.knobs import CD0_CORRECTION_KEY
from src.schemas.requirements import CUSTOM_PAYLOAD, OperationalRequirements
from src.schemas.state import DesignState
from src.tools.sizing.topology import resolved_launch_method

ExplorerMode = Literal["closure", "airframe", "improvement", "none"]

# Rulings K-20/K-22/K-39 (controller's call, spec 6.8): 20 -> 30 -> 45 -> 55 s. The kit-fix pack loop made each sizing
# ~1.6x slower, and K-38 (every design matched at its own MTOW) adds matched passes: REQ_FAILED's full closure search
# (8 levers, 21 evaluations) now takes 41.4-41.9 s on an idle host (three runs), so 45 s left only 1.07x; 55 s keeps
# about a third of headroom (tests/test_explorer_budget.py). Kit-fix Step 3 (Task 17) re-measured it with the kit
# closure in `evaluate`: 40.5-40.6 s, so 55 s stays; with the levers on the model estimate (K-67) 40.5-40.9 s. The
# improvement ranking (K-58, model estimate) takes 7.1 s for g1. Final review I3 (K-72): the reference and its kit
# confirm now run before the deadline starts; a kit-closed lever search (a reference that fails only as built) gets
# the same budget and reports what it cut as "not evaluated (time budget)". The deadline is checked before each probe,
# so the budget can overrun by one kit closure in flight (re-review N3).
# Later-queue Task 15 (rulings L-8, L-14, L-21; cold process, 2026-12-11; tests/test_explorer_budget.py):
# - REQ_FAILED's closure search: 37.0-37.6 s on the idle host, no lever cut. The kit-eligible failing G1 design's search
#   (G1 electric 5 h held to Group 1; its levers' G1 sizings now run the K-36 pod search) is the slowest: 54.1-54.4 s
#   on the idle host and 59.0 s in Docker, where 55 s cut a lever. L-21: the K-22 >= 1.3x rule is held against the
#   worst environment measured (Docker), so CLOSURE_BUDGET_S goes 55 -> 77 s (1.31x Docker, 1.42x host).
# - g1's improvement ranking: 6.6 s. The EPP reference's (g1_epp_hand) ranking: 13.0-13.1 s with no budget; at 10 s it
#   was cut at 10.3 s (`liion_max_c_rate`, now `liion_power_cell_max_c_rate`, not evaluated), so IMPROVEMENT_BUDGET_S goes 10 -> 18 s (1.37x the EPP
#   ranking).
# Worst-case wall times (final review M9), every kit closure outside or in flight past the budget:
# - closure explorer, built-up kit: the confirm (<= 54 s cold) + 77 s + one kit closure in flight (<= 54 s): ~3.1 min;
# - closure explorer, EPP kit-closed lever search (a reference that fails only as built): the confirm (an EPP kit
#   closure, ~100-140 s cold) + 77 s + one EPP kit closure in flight (~140 s): ~6 min. Measured on RAPTOR_EPP_HAND at
#   the old 55 s: the search ran 63.6 s and cut 2 of 7 levers, 74.5 s in all (its confirm was quick, 10.9 s);
# - improvement explorer, EPP: 18 s + up to MAX_KIT_CLOSURE_TRIES (3) EPP kit closures at ~140 s each: ~7.3 min.
#   Measured on g1_epp_hand: two tried closures, 291-294 s in all.
CLOSURE_BUDGET_S: Final[float] = 77.0
IMPROVEMENT_BUDGET_S: Final[float] = 18.0
DISCRETE_RELATIVE_CHANGE: Final[float] = 1.0
TIME_BUDGET_REASON: Final[str] = "not evaluated (time budget)"
OUT_OF_RANGE_REASON: Final[str] = "does not close within range"
CRUISE_SCAN_STEPS: Final[int] = 8
CRUISE_SCAN_FACTOR: Final[float] = 1.2  # scan [1.2 x stall, 1.2 x requested]
CRUISE_MIN_MARGIN_MS: Final[float] = 0.5  # keeps the scan strictly above the schema's exclusive minimum
VALUE_DECIMALS: Final[int] = 6  # snaps grid values (6.0 - 8 x 0.1 -> 5.2)
GROUP_MAX: Final[int] = 3
ELECTRIC: Final[str] = "electric"
AERO_CAD_STAGE: Final[str] = "aero_cad"
AIRFRAME_GATES: Final[frozenset[str]] = frozenset({"static_margin", "lift_to_drag"})
COLLISIONS_AND_GROUP_GATE: Final[str] = "collisions_and_group"
RESERVE_GATE: Final[str] = "reserve"
REFERENCE_LABEL: Final[str] = "Unchanged design"
UNCHANGED_CLOSES_NOTE: Final[str] = "Sizing + catalog close unchanged; the failure is in {where}"
CORRECTED_CLOSES_NOTE: Final[str] = ("Sizing + catalog close with the run's measured drag correction ({area:.3f} m\u00b2 "
                                     "drag area); the failure is in {where}")
# Readable names for stage_error stages whose code name is not plain words (others read "the <stage> stage").
STAGE_LABELS: Final[dict[str, str]] = {PROPULSION_STAGE: "the propulsion matching step"}
# The power cells' current ceiling (Task 13j: the editable pack specific energy is retired; a cell's energy is its
# datasheet's). Its bound is the top of the delivered-energy table, 5C (pack_rules.F_RATE), never extrapolated.
BATTERY_LEVERS: Final[frozenset[str]] = frozenset({"liion_power_cell_max_c_rate"})
# Ruling K-58: a kit closure per lever does not fit IMPROVEMENT_BUDGET_S (g1's cold closure alone takes ~25 s), so the
# improvement levers are ranked on the plain sizing and only the chosen (first-ranked) option is closed on its kit.
# Ruling K-67 applies the same to the closure explorer (a kit-eligible failing design's levers would each cost a 14-54 s
# closure against CLOSURE_BUDGET_S), with the same label.
MODEL_ESTIMATE_BASIS_NOTE: Final[str] = "ranked on the model estimate; kit closure applied to the chosen option"
# Ruling K-72: the label of options searched on the kit closure (the reference closed on the model estimate but failed
# as built, so its levers are bisected against kit-closed feasibility, within CLOSURE_BUDGET_S)
KIT_SEARCH_BASIS_NOTE: Final[str] = "checked on the kit closure (the design fails only as built)"
# Task 17 review M1: a tried option whose kit closure does not close says so before its reason
NOT_AS_BUILT_REASON: Final[str] = "does not close as built"
# Re-review minor 3 (controller's call): a chosen option the kit closure stops closing hands on to the next-ranked one,
# at most this many closures (each up to ~25 s cold), so one unlucky ranking cannot leave the designer with nothing.
MAX_KIT_CLOSURE_TRIES: Final[int] = 3



def _cruise_limits() -> tuple[float, float]:
    """The requirements schema's cruise-speed bounds (exclusive minimum plus a margin, inclusive maximum)."""
    meta = OperationalRequirements.model_fields["cruise_speed_ms"].metadata
    low = next(m.gt for m in meta if getattr(m, "gt", None) is not None)
    high = next(m.le for m in meta if getattr(m, "le", None) is not None)
    return float(low) + CRUISE_MIN_MARGIN_MS, float(high)


CRUISE_MIN_MS, CRUISE_MAX_MS = _cruise_limits()
Section = Literal["requirements", "assumptions"]
Probe = Callable[[float], Optional[Evaluation]]


@dataclass(frozen=True)
class Lever:
    field: str
    section: Section
    bound: Optional[float]  # search limit; None = searched both ways (cruise speed)
    resolution: float
    improvement_step: float  # its sign is the relaxing direction


LEVERS: Final[dict[str, Lever]] = {
    "endurance": Lever("endurance_hours", "requirements", 0.5, 0.1, -1.0),
    "combat_radius": Lever("combat_radius_km", "requirements", 5.0, 1.0, -10.0),
    "payload_mass": Lever("payload_mass_kg", "requirements", 0.1, 0.1, -0.5),
    "cruise_speed": Lever("cruise_speed_ms", "requirements", None, 1.0, -2.0),
    "liion_power_cell_max_c_rate": Lever("liion_power_cell_max_c_rate", "assumptions", 5.0, 0.5, 1.0),
}


@dataclass(frozen=True)
class ExploreOption:
    lever: str
    change: ChangeSet
    result: Evaluation
    relative_change: float
    closes: bool
    mtow_saved_kg: Optional[float]  # improvement mode only
    group_drop: bool
    basis: str = ""  # how the option was evaluated (MODEL_ESTIMATE_BASIS_NOTE, K-58/K-67; KIT_SEARCH_BASIS_NOTE, K-72)
    kit_closed: bool = False  # its `result` is the kit-closed evaluation (a chosen option, or a K-72 kit search)
    kit_closed_saved_kg: Optional[float] = None  # K-59: base closed MTOW - this option's closed MTOW (chosen only)

    def to_json(self) -> dict[str, object]:
        return {
            "lever": self.lever, "change": self.change.model_dump(), "result": self.result.as_facts(),
            "relative_change": self.relative_change, "closes": self.closes,
            "mtow_saved_kg": round_fact(self.mtow_saved_kg), "group_drop": self.group_drop,
            "basis": self.basis, "kit_closed": self.kit_closed,
            "kit_closed_saved_kg": round_fact(self.kit_closed_saved_kg),
        }


@dataclass(frozen=True)
class RunBasis:
    """The converged run the improvement options are measured against (K-59): its critic knobs and its closed MTOW on
    the host closure (None when that closure failed: no kit-closed saving); its reserves are the explorer's
    `assumptions`, its kit settings the explorer's `settings`."""

    overrides: Mapping[str, float]
    closed_mtow_kg: Optional[float]


@dataclass(frozen=True)
class _Search:
    req: OperationalRequirements
    assumptions: DesignAssumptions
    db_path: Path
    deadline: float  # time.monotonic() value
    settings: FabricationSettings  # the run's kit settings, for every kit closure (K-73)
    kit_closure: bool = False  # True: closed on the kit (`settings`); False: the plain sizing (K-58)
    base_knobs: Mapping[str, float] = field(default_factory=dict)  # knobs under every change (the run's correction)

    def probe(self, change: ChangeSet) -> Optional[Evaluation]:
        """Evaluate one change set; None once the time budget is spent."""
        if time.monotonic() >= self.deadline:
            return None
        try:
            req, assumptions, knobs = apply_changes(self.req, self.assumptions, change)
        except ValueError as exc:  # pydantic ValidationError is a ValueError
            return Evaluation(False, None, None, None, None, None, f"invalid change: {exc}")
        return evaluate(req, assumptions, {**self._base_knobs_for(change), **knobs}, self.db_path,
                        self.settings if self.kit_closure else None)

    def _base_knobs_for(self, change: ChangeSet) -> Mapping[str, float]:
        """`base_knobs` under `change`: a change of powertrain drops the measured drag correction, which holds only on
        the powertrain it was measured on (the run's pinned one)."""
        if change.requirements.propulsion_type is None:
            return self.base_knobs
        return {k: v for k, v in self.base_knobs.items() if k != CD0_CORRECTION_KEY}


# ------------------------------------------------------------------ mode ---
def explorer_mode(state: DesignState) -> ExplorerMode:
    """Which explorer fits why the run ended. Sizing-gate failures win over airframe ones (no airframe
    advice helps while sizing itself does not close)."""
    if state.get("fatal_error") or state.get("clarification_needed"):
        return "none"
    if state.get("converged"):
        return "improvement"
    stage_error = state.get("stage_error")
    if stage_error:
        return "airframe" if stage_error["stage"] == AERO_CAD_STAGE else "closure"
    failed = {gate["name"] for gate in state.get("gate_results") or [] if not gate["passed"]}
    cad = state.get("cad_artifacts")
    if RESERVE_GATE in failed:
        return "closure"
    if COLLISIONS_AND_GROUP_GATE in failed:
        return "airframe" if cad is not None and cad.collision_count > 0 else "closure"
    return "airframe" if failed & AIRFRAME_GATES else "closure"


def unchanged_closes(req: OperationalRequirements, assumptions: DesignAssumptions, db_path: Path,
                     settings: FabricationSettings, knobs: Optional[Mapping[str, float]] = None) -> bool:
    """True when the design closes with sizing + catalog as it stands (default knobs plus `knobs`, the run's measured
    drag correction if any; floored reserve), closed on its kit with the run's `settings`: its failure then lies
    outside what the closure explorer can change."""
    return evaluate(req, assumptions, dict(knobs or {}), db_path, settings).closes


def unchanged_closes_note(state: DesignState) -> str:
    """Says where the failure is for a design that closes as it stands: the failed stage, else the failed gates. A run
    with a measured drag correction closed with it, so the note names it rather than "unchanged"."""
    stage_error = state.get("stage_error")
    failed = [f"{gate['name']} ({gate['detail']})" if gate.get("detail") else gate["name"]
              for gate in state.get("gate_results") or [] if not gate["passed"]]
    where = _stage_label(stage_error["stage"]) if stage_error else "; ".join(failed) or "the final checks"
    area: float = (state.get("sizing_overrides") or {}).get(CD0_CORRECTION_KEY, 0.0)
    if area != 0.0:
        return CORRECTED_CLOSES_NOTE.format(area=area, where=where)
    return UNCHANGED_CLOSES_NOTE.format(where=where)


# --------------------------------------------------------------- helpers ---
def _stage_label(stage: str) -> str:
    """The failed stage in words: "the propulsion matching step", else "the <stage> stage"."""
    return STAGE_LABELS.get(stage, f"the {stage} stage")


def _change(label: str, requirements: Optional[dict] = None, assumptions: Optional[dict] = None) -> ChangeSet:
    return ChangeSet(label=label, requirements=RequirementChanges(**(requirements or {})),
                     assumptions=AssumptionChanges(**(assumptions or {})), knobs=KnobChanges())


def _lever_change(lever: Lever, value: float, req: OperationalRequirements) -> ChangeSet:
    fields: dict[str, object] = {lever.field: value}
    if lever.field == "payload_mass_kg" and req.payload_model != CUSTOM_PAYLOAD:
        fields["payload_model"] = CUSTOM_PAYLOAD  # a lighter payload is a different unit, not an edited catalogue one
    return _change(f"{FIELD_LABELS[lever.field]} → {value:g}", **{lever.section: fields})


def _lever_probe(search: _Search, lever: Lever) -> Probe:
    return lambda value: search.probe(_lever_change(lever, value, search.req))


def _current(search: _Search, lever: Lever) -> float:
    source = search.req if lever.section == "requirements" else search.assumptions
    return float(getattr(source, lever.field))


def _relative(requested: float, value: float) -> float:
    return abs(value - requested) / abs(requested)


def _option(search: _Search, lever: str, change: ChangeSet, result: Evaluation, relative: float) -> ExploreOption:
    final = with_reserve_floor(change, result, search.assumptions)
    return ExploreOption(lever, final, result, relative, result.closes, None, False)


def _not_as_built(result: Evaluation) -> Evaluation:
    """`result` failing as built, its reason led by NOT_AS_BUILT_REASON (no trailing ": " for an empty reason)."""
    reason = f"{NOT_AS_BUILT_REASON}: {result.reason}" if result.reason else NOT_AS_BUILT_REASON
    return replace(result, reason=reason)


def _unevaluated(lever: str, change: ChangeSet, relative: float) -> ExploreOption:
    result = Evaluation(False, None, None, None, None, None, TIME_BUDGET_REASON)
    return ExploreOption(lever, change, result, relative, False, None, False)


def _out_of_range(result: Evaluation) -> Evaluation:
    return replace(result, reason=f"{OUT_OF_RANGE_REASON}: {result.reason}" if result.reason else OUT_OF_RANGE_REASON)


def _bisect(probe: Probe, closing: float, closing_result: Evaluation, failing: float,
            resolution: float) -> tuple[float, Evaluation]:
    """Closing grid value (step `resolution` from `closing`) nearest `failing`, assumed not to close.
    Stops early on an exhausted budget, keeping the best closing value found so far."""
    sign = 1.0 if failing > closing else -1.0
    lo, hi = 0, math.ceil(round(abs(failing - closing) / resolution, VALUE_DECIMALS))
    best = closing_result

    def grid(step: int) -> float:
        return round(closing + sign * step * resolution, VALUE_DECIMALS)

    while hi - lo > 1:
        mid = (lo + hi) // 2
        result = probe(grid(mid))
        if result is None:
            break
        if result.closes:
            lo, best = mid, result
        else:
            hi = mid
    return grid(lo), best


# -------------------------------------------------------------- searches ---
def _search_discrete(search: _Search, lever: str, change: ChangeSet) -> ExploreOption:
    result = search.probe(change)
    if result is None:
        return _unevaluated(lever, change, DISCRETE_RELATIVE_CHANGE)
    return _option(search, lever, change, result, DISCRETE_RELATIVE_CHANGE)


def _discrete_candidates(req: OperationalRequirements) -> list[tuple[str, ChangeSet]]:
    """Propulsion flips to the other powertrain; the runway lever is skipped if already fixed-wing with runway."""
    target = ELECTRIC if req.propulsion_type == SERIES_HYBRID else SERIES_HYBRID
    candidates = [("propulsion", _change(f"Propulsion → {target}", {"propulsion_type": target}))]
    is_hand_launched: bool = resolved_launch_method(req) == "hand"  # a thrown fixed-wing has no runway to allow
    if not (is_hand_launched or (req.runway_available and req.airframe_topology == "fixed_wing")):
        runway = {"runway_available": True, "airframe_topology": "fixed_wing"}
        candidates.append(("runway", _change("Allow runway, fixed-wing instead of VTOL", runway)))
    return candidates


def _search_group(search: _Search) -> list[ExploreOption]:
    """Raise the group limit. Probed at the loosest limit (sizing ignores the limit, only the gate uses it);
    a closing option names the smallest limit above the current one that still holds the sized MTOW."""
    current = search.req.group_constraint
    if current is None or current >= GROUP_MAX:
        return []
    loosest = _change(f"Group limit → {GROUP_MAX}", {"group_constraint": GROUP_MAX})
    option = _search_discrete(search, "group", loosest)
    if not option.closes or option.result.dod_group is None:
        return [option]
    group = max(option.result.dod_group, current + 1)
    change = _change(f"Group limit → {group}", {"group_constraint": group})
    return [_option(search, "group", change, option.result, DISCRETE_RELATIVE_CHANGE)]


def _search_monotone(search: _Search, name: str, lever: Lever) -> Optional[ExploreOption]:
    requested, bound = _current(search, lever), float(lever.bound)
    if (bound - requested) * lever.improvement_step <= 0:
        return None  # already at (or past) the bound
    probe = _lever_probe(search, lever)
    at_bound = probe(bound)
    if at_bound is None:
        return _unevaluated(name, _lever_change(lever, bound, search.req), _relative(requested, bound))
    if not at_bound.closes:
        return _option(search, name, _lever_change(lever, bound, search.req), _out_of_range(at_bound), _relative(requested, bound))
    value, result = _bisect(probe, bound, at_bound, requested, lever.resolution)
    return _option(search, name, _lever_change(lever, value, search.req), result, _relative(requested, value))


def _cruise_floor(req: OperationalRequirements) -> float:
    # the schema needs cruise above the design wind: never spend a probe on a speed it would reject
    return max(CRUISE_SCAN_FACTOR * req.max_stall_speed_ms, CRUISE_MIN_MS, req.design_wind_ms + CRUISE_MIN_MARGIN_MS)


def _cruise_scan_points(req: OperationalRequirements) -> list[float]:
    low = _cruise_floor(req)
    high = min(CRUISE_SCAN_FACTOR * req.cruise_speed_ms, CRUISE_MAX_MS)
    span = (high - low) / (CRUISE_SCAN_STEPS - 1)
    return sorted({round(low + i * span, VALUE_DECIMALS) for i in range(CRUISE_SCAN_STEPS)})


def _search_cruise(search: _Search, name: str, lever: Lever) -> ExploreOption:
    requested = search.req.cruise_speed_ms
    probe = _lever_probe(search, lever)
    points = _cruise_scan_points(search.req)
    scanned: list[tuple[float, Evaluation]] = []
    for value in points:
        result = probe(value)
        if result is None:
            break
        scanned.append((value, result))
    if not scanned:
        return _unevaluated(name, _lever_change(lever, points[0], search.req), _relative(requested, points[0]))
    closing = [(value, result) for value, result in scanned if result.closes]
    if not closing:
        value, result = min(scanned, key=lambda pair: abs(pair[0] - requested))
        return _option(search, name, _lever_change(lever, value, search.req), _out_of_range(result), _relative(requested, value))
    value, result = min(closing, key=lambda pair: abs(pair[0] - requested))
    # the failing end: the request, or a nearer non-closing scan point between it and the closing point
    between = [v for v, r in scanned if not r.closes and min(value, requested) < v < max(value, requested)]
    failing = min([requested, *between], key=lambda v: abs(v - value))
    value, result = _bisect(probe, value, result, failing, lever.resolution)
    return _option(search, name, _lever_change(lever, value, search.req), result, _relative(requested, value))


def _closes_as_built(search: _Search) -> bool:
    """K-69: the unchanged design closed on its kit, so "no options needed" is never reported for a design that fails
    as built. Unbounded: K-72 runs this confirm before the lever deadline starts."""
    closed = replace(search, kit_closure=True, deadline=math.inf).probe(_change(REFERENCE_LABEL))
    return closed is not None and closed.closes


def _ranked_closure_options(search: _Search) -> list[ExploreOption]:
    """Every closure lever searched with `search`: closing first by relative change, then the rest."""
    options = [_search_discrete(search, name, change) for name, change in _discrete_candidates(search.req)]
    options += _search_group(search)
    for name, lever in LEVERS.items():
        option = _search_cruise(search, name, lever) if lever.bound is None else _search_monotone(search, name, lever)
        if option is not None:
            options.append(option)
    return sorted(options, key=lambda o: (not o.closes, o.relative_change if o.closes else 0.0))


def _kit_searched(option: ExploreOption) -> ExploreOption:
    """An option of the K-72 kit search, labelled so: evaluated ones are kit-closed (a failing one says it does not
    close as built); a lever the budget cut keeps its "not evaluated (time budget)" result."""
    if option.result.reason == TIME_BUDGET_REASON:  # re-review N2: never evaluated, so no "checked" basis
        return replace(option, basis="")
    result = option.result if option.closes else _not_as_built(option.result)
    return replace(option, result=result, basis=KIT_SEARCH_BASIS_NOTE, kit_closed=True)


def explore_closure(req: OperationalRequirements, assumptions: DesignAssumptions, db_path: Path,
                    settings: FabricationSettings, time_budget_s: float = CLOSURE_BUDGET_S,
                    knobs: Optional[Mapping[str, float]] = None) -> list[ExploreOption]:
    """Single changes that make `req` close; closing first by relative change, then non-closing. None when the
    unchanged design already closes (any option would only look like a fix; see `unchanged_closes`).
    The reference is sized on the model estimate, outside the budget. If it fails there, the levers are searched on
    the model estimate (K-67) and the first-ranked closing option is closed on its kit (`_close_chosen`, as K-58). If it
    closes there, it is kit-closed once to confirm (K-69), outside the budget (K-72); failing as built, its levers are
    then bisected on the kit closure within the budget (K-72), each option kit-closed. Kit closures use `settings`.
    `knobs` (the run's measured drag correction, if any) sit under every evaluation."""
    unbounded = _Search(req, assumptions, db_path, math.inf, settings, base_knobs=dict(knobs or {}))
    reference = unbounded.probe(_change(REFERENCE_LABEL))
    fails_only_as_built = reference is not None and reference.closes
    if fails_only_as_built and _closes_as_built(unbounded):
        return []
    search = replace(unbounded, deadline=time.monotonic() + time_budget_s, kit_closure=fails_only_as_built)
    ranked = _ranked_closure_options(search)
    if fails_only_as_built:
        return [_kit_searched(option) for option in ranked]
    return _close_chosen(search, ranked, None)


# ----------------------------------------------------------- improvement ---
def _improvement_target(search: _Search, lever: Lever) -> Optional[float]:
    """Current value plus the lever's step, clipped to its limit; None if no step is possible."""
    current = _current(search, lever)
    limit = _cruise_floor(search.req) if lever.bound is None else lever.bound  # cruise: stall-based floor
    stepped = current + lever.improvement_step
    target = round(max(stepped, limit) if lever.improvement_step < 0 else min(stepped, limit), VALUE_DECIMALS)
    return target if (target - current) * lever.improvement_step > 0 else None


def _improve_lever(search: _Search, name: str, lever: Lever,
                   reference: Optional[Evaluation]) -> Optional[ExploreOption]:
    """One step of `lever`, compared against `reference` (the unchanged design through the same evaluator)."""
    is_hybrid = reference is not None and reference.propulsion == SERIES_HYBRID
    target = _improvement_target(search, lever)
    if target is None or (is_hybrid and name in BATTERY_LEVERS):  # battery constants are no-ops on a hybrid
        return None
    change, relative = _lever_change(lever, target, search.req), _relative(_current(search, lever), target)
    result = search.probe(change)
    if result is None:
        return _unevaluated(name, change, relative)
    has_reference = reference is not None and reference.mtow_kg is not None and result.mtow_kg is not None
    saved = reference.mtow_kg - result.mtow_kg if has_reference else None
    drop = has_reference and result.dod_group is not None and reference.dod_group is not None \
        and result.dod_group < reference.dod_group
    return replace(_option(search, name, change, result, relative), mtow_saved_kg=saved, group_drop=bool(drop))


def explore_improvement(req: OperationalRequirements, assumptions: DesignAssumptions, db_path: Path,
                        settings: FabricationSettings, time_budget_s: float = IMPROVEMENT_BUDGET_S,
                        run_basis: Optional[RunBasis] = None) -> list[ExploreOption]:
    """Per-lever sensitivity of a converged design: MTOW saved for one stated step, ranked by MTOW saved per
    relative change (closing first).

    Savings and group drops are measured against the unchanged design evaluated once through the same path
    (reserve floor, default knobs; counts against the budget), not against the run's own sizing: that may use
    unfloored reserves and critic-adjusted knobs, so comparing to it would mix two different evaluations.
    Ruling K-58: the reference and the levers use the plain sizing (model estimate); the chosen option is then
    closed on its kit (the run's `settings`, K-73), outside the budget (`_close_chosen`). With `run_basis` (the run's
    knobs and its closed MTOW on the host closure) the chosen option is closed on the run's basis and carries its
    kit-closed saving against that MTOW (K-59)."""
    search = _Search(req, assumptions, db_path, time.monotonic() + time_budget_s, settings)
    reference = search.probe(_change(REFERENCE_LABEL))
    options = [o for name, lever in LEVERS.items() if (o := _improve_lever(search, name, lever, reference))]

    def rank(option: ExploreOption) -> tuple[bool, float]:
        saved = option.mtow_saved_kg
        return (not option.closes, -saved / option.relative_change if saved is not None else math.inf)

    return _close_chosen(search, sorted(options, key=rank), run_basis)


def _kit_closed_evaluation(search: _Search, option: ExploreOption, basis: Optional[RunBasis]) -> Evaluation:
    """`option` closed on its kit with the search's settings: on the run's basis when there is one, else through
    `evaluate` (floored reserve, default knobs)."""
    if basis is None:
        closed = replace(search, kit_closure=True, deadline=math.inf).probe(option.change)
        return closed if closed is not None else Evaluation(False, None, None, None, None, None, TIME_BUDGET_REASON)
    try:
        req, assumptions, knobs = apply_changes(search.req, search.assumptions, option.change)
    except ValueError as exc:  # pydantic ValidationError is a ValueError
        return Evaluation(False, None, None, None, None, None, f"invalid change: {exc}")
    return evaluate_as_run(req, assumptions, {**basis.overrides, **knobs}, search.settings, search.db_path)


def _closed_option(search: _Search, option: ExploreOption, basis: Optional[RunBasis]) -> ExploreOption:
    """`option` with its kit-closed result; its `mtow_saved_kg` stays the model-estimate ranking value, its kit-closed
    saving is the run's closed MTOW minus its own (None without a run basis or a closed MTOW)."""
    closed = _kit_closed_evaluation(search, option, basis)
    if not closed.closes:
        closed = _not_as_built(closed)
    reference = None if basis is None else basis.closed_mtow_kg
    saved = None if reference is None or closed.mtow_kg is None else reference - closed.mtow_kg
    return replace(option, result=closed, closes=closed.closes, kit_closed=True, kit_closed_saved_kg=saved)


def _close_chosen(search: _Search, options: list[ExploreOption], basis: Optional[RunBasis]) -> list[ExploreOption]:
    """Every option labelled MODEL_ESTIMATE_BASIS_NOTE. The first-ranked option that closes on the model estimate is
    closed on its kit; if the kit closure stops it closing, the next one is tried, up to MAX_KIT_CLOSURE_TRIES. The
    closing option comes first, then the tried ones that do not close, then the rest in ranked order."""
    labelled = [replace(o, basis=MODEL_ESTIMATE_BASIS_NOTE) for o in options]
    tried: dict[int, ExploreOption] = {}
    for index in [i for i, o in enumerate(labelled) if o.closes][:MAX_KIT_CLOSURE_TRIES]:
        tried[index] = _closed_option(search, labelled[index], basis)
        if tried[index].closes:
            break
    closed_first = sorted((tried[i] for i in sorted(tried)), key=lambda o: not o.closes)
    return [*closed_first, *(o for i, o in enumerate(labelled) if i not in tried)]
