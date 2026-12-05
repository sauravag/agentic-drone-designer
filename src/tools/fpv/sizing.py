"""FPV sizing (plan Task 11): every catalogued part set at a prop size, evaluated at its own MTOW (Task 10's
`evaluate_drive`), the feasible ones ranked by the profile's objective, and `auto` over every prop size.

- A set is feasible when it passes every evaluation rule, its T/W is at least the minimum, its flight time is at least
  the requirement (when one is stated) and, for freestyle, its MTOW is within the weight cap.
- Scout: the lightest feasible set. Freestyle: the highest T/W to TW_RANK_DECIMALS, then the lightest.
- A size is skipped (a `SizeFailure`) when it has no frame stand-in (ruling PF-9), no offered (gate-passed) propeller
  (rulings FR-25/FR-28: its PROPULSION_GAPS reason is given), no usable freestyle cap (Review Focus 1 and 3) or no
  feasible set (its limiting rules with their set counts: the requirement misses first, then the evaluation rules).
  Every size-level gap is listed, not only the first.
- `auto` returns the lightest of the per-size bests and notes each skipped size; when no size closes, the error lists
  each size's reasons (Review Focus 5). An explicit size that fails raises with its reasons.
"""

import itertools
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Final, Optional, Union

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.fpv_catalog.motors import PROPULSION_GAPS
from src.schemas.fpv_components import FpvPropeller
from src.schemas.fpv_references import CommercialFrame
from src.schemas.fpv_requirements import PROP_SIZES_IN, FpvRequirements
from src.schemas.fpv_state import FpvSizingOutput
from src.tools.database.catalog_variants import ESC_EFFICIENCY_SMALL
from src.tools.database.fpv_seed import FpvCatalog, fpv_catalog
from src.tools.fpv.candidate import (ROTORS, FpvElectronics, FpvEvaluation, FpvRejection, evaluate_drive,
                                     lightest_electronics)
from src.tools.fpv.drive import FpvSite, fpv_site
from src.tools.fpv.limits import (FREESTYLE, SCOUT, FpvSizeUnavailable, FpvSizingError, Stated, frame_stand_in,
                                  resolved_flight_time, resolved_thrust_to_weight, weight_cap)
from src.tools.fpv.prop_gate import gate_notes, offered_propellers
from src.tools.sizing.topology import classify_group

__all__ = ["RULE_FLIGHT_TIME", "RULE_THRUST_TO_WEIGHT", "RULE_WEIGHT_CAP", "TW_RANK_DECIMALS", "SizeFailure",
           "best_at_size", "freestyle_key", "scout_key", "size_fpv"]

TW_RANK_DECIMALS: Final[int] = 2  # freestyle sets are ranked on T/W to 0.01, then on mass (plan Global Constraints)
AUTO: Final[str] = "auto"
RULE_THRUST_TO_WEIGHT: Final[str] = "thrust-to-weight"
RULE_FLIGHT_TIME: Final[str] = "flight time"
RULE_WEIGHT_CAP: Final[str] = "weight cap"
NO_OFFERED_PROPELLERS: Final[str] = "no offered propellers"
NO_PART_SET: Final[str] = "no catalogued motor and pack to pair with the offered propellers"
CALIBRATED_PROPELLER_GAP: Final[str] = "calibrated propeller"  # the PROPULSION_GAPS role of the gate
FRAME_STAND_IN_NOTE: Final[str] = ("phase 1: commercial frame {name} stands in; replaced by the designed frame in "
                                   "step 2")
FRAME_FIT_NOTE: Final[str] = ("frame fit: the stand-in is a {size}-inch-class frame, the propeller is {size}-inch "
                              "class; prop clearance is not checked")
ESC_EFFICIENCY_NOTE: Final[str] = (f"ESC efficiency {ESC_EFFICIENCY_SMALL:g}: the existing small-ESC class value "
                                   f"(ESC_EFFICIENCY_SMALL, an estimate in catalog_variants), used as the 4-in-1 ESC "
                                   f"efficiency")


def scout_key(ev: FpvEvaluation) -> tuple[float, tuple[str, ...]]:
    """Scout objective: the lightest set (names break ties)."""
    return ev.mtow_kg, ev.parts.names


def freestyle_key(ev: FpvEvaluation) -> tuple[float, float, tuple[str, ...]]:
    """Freestyle objective: the highest T/W to TW_RANK_DECIMALS, then the lightest (names break ties)."""
    return -round(ev.thrust_to_weight, TW_RANK_DECIMALS), ev.mtow_kg, ev.parts.names


OBJECTIVES: Final[dict[str, Callable[[FpvEvaluation], tuple]]] = {SCOUT: scout_key, FREESTYLE: freestyle_key}


@dataclass(frozen=True)
class SizeFailure:
    size_in: int
    reasons: tuple[str, ...]
    lightest_mtow_kg: Optional[float]  # the lightest set meeting every rule but the weight cap, if any


@dataclass(frozen=True)
class _SizeSetup:
    frame: CommercialFrame
    propellers: tuple[FpvPropeller, ...]
    electronics: FpvElectronics
    cap: Optional[Stated]


@dataclass(frozen=True)
class _Limits:
    thrust_to_weight: Stated
    flight_time: Optional[Stated]
    cap: Optional[Stated]


def _no_offered(size_in: int) -> str:
    gap: Optional[str] = PROPULSION_GAPS.get((CALIBRATED_PROPELLER_GAP, size_in))
    return NO_OFFERED_PROPELLERS if gap is None else f"{NO_OFFERED_PROPELLERS}: {gap}"


def _frame(catalog: FpvCatalog, size_in: int) -> Union[CommercialFrame, str]:
    """The frame stand-in, or the reason the size has none."""
    try:
        return frame_stand_in(catalog, size_in)
    except FpvSizeUnavailable as error:
        return error.reason


def _cap(req: FpvRequirements, catalog: FpvCatalog, size_in: int) -> Union[Optional[Stated], str]:
    """The freestyle cap (None for a scout), or the reason it is refused or missing."""
    try:
        return weight_cap(req, catalog, size_in)
    except FpvSizingError as error:
        return str(error)


def _setup(req: FpvRequirements, catalog: FpvCatalog, size_in: int) -> Union[_SizeSetup, SizeFailure]:
    """The size's frame stand-in, offered propellers, freestyle cap and electronics, or every reason the size is
    skipped (each gap is listed, so a refused cap is reported beside a propeller gap)."""
    frame, cap = _frame(catalog, size_in), _cap(req, catalog, size_in)
    propellers = offered_propellers(catalog, size_in)
    electronics = lightest_electronics(catalog, req.resolved_gps)
    gaps: list[str] = [] if propellers else [_no_offered(size_in)]
    gaps += [found for found in (frame, cap) if isinstance(found, str)]
    if isinstance(electronics, FpvRejection):
        gaps.append(f"{electronics.rule}: {electronics.detail}")
    if gaps or isinstance(frame, str) or isinstance(cap, str) or isinstance(electronics, FpvRejection):
        return SizeFailure(size_in, tuple(gaps), None)
    return _SizeSetup(frame, propellers, electronics, cap)


def _site(req: FpvRequirements) -> FpvSite:
    return fpv_site(req.takeoff_altitude_m, req.isa_temperature_offset_c)


def _evaluate_all(req: FpvRequirements, catalog: FpvCatalog, size_in: int, setup: _SizeSetup,
                  assumptions: DesignAssumptions) -> tuple[list[FpvEvaluation], Counter[str]]:
    """Every motor (rated for the size) x offered propeller x pack, each at its own MTOW; rejections by rule."""
    site = _site(req)
    motors = [m for m in catalog.motors if size_in in m.prop_sizes_in]
    evaluations: list[FpvEvaluation] = []
    rejected: Counter[str] = Counter()
    for motor, propeller, pack in itertools.product(motors, setup.propellers, catalog.packs):
        ev = evaluate_drive(motor, propeller, pack, setup.frame, setup.electronics, catalog, req, site,
                            assumptions.battery_reserve_fraction)
        if isinstance(ev, FpvRejection):
            rejected[ev.rule] += 1
        else:
            evaluations.append(ev)
    return evaluations, rejected


def _unmet(ev: FpvEvaluation, limits: _Limits) -> Optional[str]:
    """The first requirement (cap aside) the set misses, or None."""
    if ev.thrust_to_weight < limits.thrust_to_weight.value:
        return RULE_THRUST_TO_WEIGHT
    if limits.flight_time is not None and ev.flight_time_min < limits.flight_time.value:
        return RULE_FLIGHT_TIME
    return None


def _ranked(counts: Counter[str]) -> list[str]:
    return [f"{rule} ({count} sets)" for rule, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]


def _reasons(misses: Counter[str], rejected: Counter[str]) -> tuple[str, ...]:
    """Every limiting rule with its set count: the requirement misses (sets that passed every evaluation rule) first,
    then the evaluation rules, each group most frequent first."""
    return tuple(_ranked(misses) + _ranked(rejected)) or (NO_PART_SET,)


def _best(req: FpvRequirements, size_in: int, evaluations: list[FpvEvaluation], rejected: Counter[str],
          limits: _Limits) -> Union[FpvEvaluation, SizeFailure]:
    """The objective's best feasible set, or the size's failure with its limiting rules."""
    misses = Counter(rule for rule in (_unmet(ev, limits) for ev in evaluations) if rule is not None)
    meeting = [ev for ev in evaluations if _unmet(ev, limits) is None]
    cap = limits.cap
    within = [ev for ev in meeting if cap is None or ev.mtow_kg <= cap.value]
    if within:
        return min(within, key=OBJECTIVES[req.fpv_profile])
    over_cap: Counter[str] = Counter({RULE_WEIGHT_CAP: len(meeting)}) if meeting else Counter()
    lightest: Optional[float] = min((ev.mtow_kg for ev in meeting), default=None)
    return SizeFailure(size_in, _reasons(misses + over_cap, rejected), lightest)


def best_at_size(req: FpvRequirements, catalog: FpvCatalog, size_in: int,
                 assumptions: DesignAssumptions) -> Union[FpvEvaluation, SizeFailure]:
    """The objective's best feasible set at `size_in`, or why the size has none. A missing T/W or scout flight-time
    default raises FpvSizingError (a requirements problem, not a size problem)."""
    thrust_to_weight = resolved_thrust_to_weight(req, catalog)
    flight_time = resolved_flight_time(req, catalog)
    setup = _setup(req, catalog, size_in)
    if isinstance(setup, SizeFailure):
        return setup
    evaluations, rejected = _evaluate_all(req, catalog, size_in, setup, assumptions)
    return _best(req, size_in, evaluations, rejected, _Limits(thrust_to_weight, flight_time, setup.cap))


def _failure_text(failure: SizeFailure) -> str:
    text = f"{failure.size_in}-inch: {'; '.join(failure.reasons)}"
    if failure.lightest_mtow_kg is None:
        return text
    return f"{text}; the lightest feasible set is {failure.lightest_mtow_kg:.3f} kg MTOW, over weight_cap_kg"


def _mass_breakdown(ev: FpvEvaluation, payload_kg: float) -> dict[str, float]:
    parts, electronics = ev.parts, ev.parts.electronics
    return {"frame": parts.frame.mass_kg, "motors": ROTORS * parts.motor.mass_kg,
            "propellers": ROTORS * parts.propeller.mass_kg, "esc": parts.esc.mass_kg, "pack": parts.pack.mass_kg,
            "flight_controller": parts.flight_controller.mass_kg,
            "gps": 0.0 if electronics.gps is None else electronics.gps.mass_kg,
            "receiver": electronics.receiver.mass_kg, "camera": electronics.camera.mass_kg,
            "vtx": electronics.vtx.mass_kg, "antenna": electronics.antenna.mass_kg, "payload": payload_kg}


def _notes(req: FpvRequirements, catalog: FpvCatalog, size_in: int, ev: FpvEvaluation,
           skipped: tuple[str, ...]) -> tuple[str, ...]:
    unpowered: str = ", ".join(ev.unpowered) or "none"
    return skipped + (
        FRAME_STAND_IN_NOTE.format(name=ev.parts.frame.name), FRAME_FIT_NOTE.format(size=size_in),
        *ev.left_out, ESC_EFFICIENCY_NOTE,
        f"draw unpublished, left out of hotel power (never estimated): {unpowered}",
        f"full-throttle pack current {ev.pack_current_a:.1f} A against {ev.pack_current_limit_a:.1f} A "
        f"({ev.pack_current_basis}); hover {ev.hover_pack_current_a:.1f} A on the sagged pack",
        f"take-off site: {req.takeoff_altitude_m:g} m, ISA {req.isa_temperature_offset_c:+g} C",
    ) + gate_notes(catalog)


def _part_names(ev: FpvEvaluation) -> dict[str, Optional[str]]:
    parts, electronics = ev.parts, ev.parts.electronics
    return {"motor_name": parts.motor.name, "propeller_name": parts.propeller.name, "esc_name": parts.esc.name,
            "pack_name": parts.pack.name, "flight_controller_name": parts.flight_controller.name,
            "gps_name": None if electronics.gps is None else electronics.gps.name,
            "receiver_name": electronics.receiver.name, "camera_name": electronics.camera.name,
            "vtx_name": electronics.vtx.name, "antenna_name": electronics.antenna.name,
            "frame_stand_in_name": parts.frame.name}


def _output(req: FpvRequirements, catalog: FpvCatalog, size_in: int, ev: FpvEvaluation,
            skipped: tuple[str, ...]) -> FpvSizingOutput:
    thrust_to_weight = resolved_thrust_to_weight(req, catalog)
    flight_time = resolved_flight_time(req, catalog)
    cap = weight_cap(req, catalog, size_in)
    return FpvSizingOutput(
        fpv_profile=req.fpv_profile, prop_size_in=size_in, mtow_kg=ev.mtow_kg, dod_group=classify_group(ev.mtow_kg),
        mass_breakdown=_mass_breakdown(ev, req.payload_mass_kg), thrust_to_weight=ev.thrust_to_weight,
        thrust_to_weight_min=thrust_to_weight.value, thrust_to_weight_basis=thrust_to_weight.basis,
        flight_time_min=ev.flight_time_min,
        flight_time_min_required=None if flight_time is None else flight_time.value,
        flight_time_basis=None if flight_time is None else flight_time.basis,
        weight_cap_kg=None if cap is None else cap.value, weight_cap_basis=None if cap is None else cap.basis,
        hover_throttle=ev.hover_throttle, hover_power_w=ROTORS * ev.hover.electrical_power_w,
        hotel_power_w=ev.hotel_power_w, full_throttle_current_a=ev.full_throttle_current_a,
        pack_current_a=ev.pack_current_a, **_part_names(ev), notes=_notes(req, catalog, size_in, ev, skipped))


def size_fpv(req: FpvRequirements, assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS,
             catalog: Optional[FpvCatalog] = None) -> FpvSizingOutput:
    """The FPV quad sized for `req` at its prop size (or the lightest closing size for `auto`); FpvSizingError, with
    every tried size's reasons, when none closes."""
    catalog = fpv_catalog() if catalog is None else catalog
    resolved_thrust_to_weight(req, catalog)  # requirement-level gaps raise before any size is tried
    resolved_flight_time(req, catalog)
    sizes: tuple[int, ...] = PROP_SIZES_IN if req.prop_size_in == AUTO else (int(req.prop_size_in),)
    results = [(size, best_at_size(req, catalog, size, assumptions)) for size in sizes]
    found = [(size, r) for size, r in results if isinstance(r, FpvEvaluation)]
    failures = [r for _, r in results if isinstance(r, SizeFailure)]
    if not found:
        prefix: str = "no prop size closes: " if req.prop_size_in == AUTO else "no feasible design at "
        raise FpvSizingError(prefix + " | ".join(_failure_text(f) for f in failures))
    size_in, best = min(found, key=lambda item: (item[1].mtow_kg, item[0]))
    skipped = tuple(f"{f.size_in}-inch skipped: {'; '.join(f.reasons)}" for f in failures)
    return _output(req, catalog, size_in, best, skipped)
