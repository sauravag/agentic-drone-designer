"""FPV sizing (plan Task 11): every catalogued part set at a prop size, evaluated at its own MTOW (Task 10's
`evaluate_drive`), the feasible ones ranked by the profile's objective, and `auto` over every prop size.

- A set is feasible when it passes every evaluation rule, its T/W is at least the minimum, its flight time is at least
  the requirement (when one is stated) and, for freestyle, its MTOW is within the weight cap.
- Scout: the lightest feasible set. Freestyle: the highest T/W to TW_RANK_DECIMALS, then the lightest.
- A size is skipped (a `SizeFailure`) when it has no frame stand-in (ruling PF-9), no offered (gate-passed) propeller
  (rulings FR-25/FR-28: its PROPULSION_GAPS reason is given), no usable freestyle cap (Review Focus 1 and 3) or no
  feasible set (its limiting rules with their set counts: the requirement misses first, then the evaluation rules).
  Every size-level gap is listed, not only the first.
- `auto` ranks the per-size bests by the profile's objective, then size (ruling FR-33), and notes each skipped size;
  when no size closes, the error lists each size's reasons (Review Focus 5).
  An explicit size that fails raises with its reasons.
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
from src.tools.database.cell_voltages import LOADED_MIN_V_CELL
from src.tools.database.fpv_seed import FpvCatalog, fpv_catalog
from src.tools.fpv.calibration import CalibrationSet, motor_family, stored_calibration
from src.tools.fpv.candidate import (RULE_CALIBRATION, ROTORS, FpvElectronics, FpvEvaluation, FpvRejection,
                                     evaluate_drive, lightest_electronics)
from src.tools.fpv.drive import FpvSite, fpv_site
from src.tools.fpv.limits import (FREESTYLE, SCOUT, FpvSizeUnavailable, FpvSizingError, Stated, frame_stand_in,
                                  resolved_flight_time, resolved_thrust_to_weight, weight_cap)
from src.tools.fpv.prop_gate import gate_notes, offered_propellers
from src.tools.sizing.topology import classify_group
from src.units import G_TO_KG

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
# Sizing tries offered (calibrated) propellers only, so a calibration refusal here is an uncalibrated motor family
# (review M-5: "calibration (54 sets)" read as a model failure).
RULE_EXPLANATIONS: Final[dict[str, str]] = {RULE_CALIBRATION: "motor family not calibrated"}
FRAME_STAND_IN_NOTE: Final[str] = ("phase 1: commercial frame {name} stands in; replaced by the designed frame in "
                                   "step 2 ({mass_g:g} g, upper median of {count} sourced {size}-in frames)")
FRAME_MASS_DECIMALS_G: Final[int] = 1  # the stand-in mass is reported to 0.1 g
FRAME_FIT_NOTE: Final[str] = ("frame fit: the stand-in is a {size}-inch-class frame, the propeller is {size}-inch "
                              "class; prop clearance is not checked")
ESC_EFFICIENCY_NOTE: Final[str] = (f"ESC efficiency {ESC_EFFICIENCY_SMALL:g}: the existing small-ESC class value "
                                   f"(ESC_EFFICIENCY_SMALL, an estimate in catalog_variants), used as the 4-in-1 ESC "
                                   f"efficiency")
TW_SAG_NOTE: Final[str] = ("T/W: full throttle on the pack sagged to {volts_cell:g} V per cell ({chemistry} "
                           "end-of-reserve floor LOADED_MIN_V_CELL, the controller's call shared with fixed-wing), "
                           "not the sag at the full-throttle draw; the pack current limit rests on the maker's "
                           "published C rating")
CURRENT_NOTE: Final[str] = ("full-throttle pack current {pack_a:.1f} A against {limit_a:.1f} A ({basis}); hover "
                            "{hover_a:.1f} A on the sagged pack; each current is the worst of the take-off site air "
                            "and sea-level ISA air (user decision 2026-12-05, review I-1), full throttle worst in "
                            "{air}")
CALIBRATION_NOTE: Final[str] = ("calibration applied (fitted, not sourced): {propeller} thrust factor {k_t:g}, power "
                                "factor {k_p:g}; {family} series resistance {r_s:g} ohm, throttle exponent {gamma:g} "
                                "({provenance})")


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
class _Requirements:
    """The T/W and flight-time requirements, resolved once per sizing run."""

    thrust_to_weight: Stated
    flight_time: Optional[Stated]


@dataclass(frozen=True)
class _Limits:
    thrust_to_weight: Stated
    flight_time: Optional[Stated]
    cap: Optional[Stated]


@dataclass(frozen=True)
class _SizeBest:
    """A size's best set with the cap it was held to (None for a scout)."""

    evaluation: FpvEvaluation
    cap: Optional[Stated]


def _resolved(req: FpvRequirements, catalog: FpvCatalog) -> _Requirements:
    """Resolve the requirement-level limits; a missing default raises FpvSizingError before any size is tried."""
    return _Requirements(resolved_thrust_to_weight(req, catalog), resolved_flight_time(req, catalog))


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
    # `gaps` alone decides; the isinstance checks repeat it only so a type checker narrows frame, cap and electronics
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


def _ranked(counts: Counter[str], details: dict[str, str]) -> list[str]:
    """"rule (N sets)", or "rule (N sets: detail)" for a rule with a detail, most frequent first."""
    def text(rule: str, count: int) -> str:
        detail: Optional[str] = details.get(rule)
        return f"{rule} ({count} sets{'' if detail is None else ': ' + detail})"
    return [text(rule, count) for rule, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]


def _best_flight_time(evaluations: list[FpvEvaluation], limits: _Limits) -> dict[str, str]:
    """The flight-time miss's detail: the best flight time of the sets meeting the T/W minimum (review M-5)."""
    times: list[float] = [ev.flight_time_min for ev in evaluations
                          if ev.thrust_to_weight >= limits.thrust_to_weight.value]
    if limits.flight_time is None or not times:
        return {}
    best: float = max(times)
    return {RULE_FLIGHT_TIME: f"best {best:.2f} min against {limits.flight_time.value:g} min"}


def _reasons(misses: Counter[str], rejected: Counter[str], miss_details: dict[str, str]) -> tuple[str, ...]:
    """Every limiting rule with its set count: the requirement misses (sets that passed every evaluation rule) first,
    then the evaluation rules, each group most frequent first."""
    return tuple(_ranked(misses, miss_details) + _ranked(rejected, RULE_EXPLANATIONS)) or (NO_PART_SET,)


def _best(req: FpvRequirements, size_in: int, evaluations: list[FpvEvaluation], rejected: Counter[str],
          limits: _Limits) -> Union[_SizeBest, SizeFailure]:
    """The objective's best feasible set, or the size's failure with its limiting rules."""
    verdicts = [(ev, _unmet(ev, limits)) for ev in evaluations]
    misses = Counter(rule for _, rule in verdicts if rule is not None)
    meeting = [ev for ev, rule in verdicts if rule is None]
    cap = limits.cap
    within = [ev for ev in meeting if cap is None or ev.mtow_kg <= cap.value]
    if within:
        return _SizeBest(min(within, key=OBJECTIVES[req.fpv_profile]), cap)
    over_cap: Counter[str] = Counter({RULE_WEIGHT_CAP: len(meeting)}) if meeting else Counter()
    lightest: Optional[float] = min((ev.mtow_kg for ev in meeting), default=None)
    return SizeFailure(size_in, _reasons(misses + over_cap, rejected, _best_flight_time(evaluations, limits)),
                       lightest)


def _best_at_size(req: FpvRequirements, catalog: FpvCatalog, size_in: int, assumptions: DesignAssumptions,
                  limits: _Requirements) -> Union[_SizeBest, SizeFailure]:
    """`best_at_size` on already-resolved requirements, keeping the cap the best set was held to."""
    setup = _setup(req, catalog, size_in)
    if isinstance(setup, SizeFailure):
        return setup
    evaluations, rejected = _evaluate_all(req, catalog, size_in, setup, assumptions)
    return _best(req, size_in, evaluations, rejected,
                 _Limits(limits.thrust_to_weight, limits.flight_time, setup.cap))


def best_at_size(req: FpvRequirements, catalog: FpvCatalog, size_in: int,
                 assumptions: DesignAssumptions) -> Union[FpvEvaluation, SizeFailure]:
    """The objective's best feasible set at `size_in`, or why the size has none. A missing T/W or scout flight-time
    default raises FpvSizingError (a requirements problem, not a size problem)."""
    found = _best_at_size(req, catalog, size_in, assumptions, _resolved(req, catalog))
    return found.evaluation if isinstance(found, _SizeBest) else found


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


def _calibration_note(ev: FpvEvaluation, calibration: CalibrationSet) -> str:
    """The fitted figures the chosen propeller and motor family run on, with their provenance (review M-2)."""
    propeller: str = ev.parts.propeller.name
    family: str = motor_family(ev.parts.motor.name)
    factors, terms = calibration.prop(propeller), calibration.drive(family)
    if factors is None or terms is None:  # unreachable: evaluate_drive refuses an uncalibrated pair
        raise ValueError(f"{propeller} + {family}: the chosen set has no stored calibration")
    return CALIBRATION_NOTE.format(propeller=propeller, k_t=factors.thrust_factor, k_p=factors.power_factor,
                                   family=family, r_s=terms.series_resistance_ohm, gamma=terms.throttle_exponent,
                                   provenance=calibration.provenance)


def _electrical_notes(ev: FpvEvaluation) -> tuple[str, ...]:
    """The T/W sag basis (review M-7) and the currents with the airs they were checked in (review I-1)."""
    chemistry: str = ev.parts.pack.chemistry
    return (TW_SAG_NOTE.format(volts_cell=LOADED_MIN_V_CELL[chemistry], chemistry=chemistry),
            CURRENT_NOTE.format(pack_a=ev.pack_current_a, limit_a=ev.pack_current_limit_a,
                                basis=ev.pack_current_basis, hover_a=ev.hover_pack_current_a, air=ev.current_air),
            _calibration_note(ev, stored_calibration().final))


def _notes(req: FpvRequirements, catalog: FpvCatalog, size_in: int, ev: FpvEvaluation,
           skipped: tuple[str, ...]) -> tuple[str, ...]:
    unpowered: str = ", ".join(ev.unpowered) or "none"
    frame = ev.parts.frame
    count: int = sum(1 for f in catalog.frames if f.prop_size_in == size_in)
    stand_in: str = FRAME_STAND_IN_NOTE.format(name=frame.name, count=count, size=size_in,
                                               mass_g=round(frame.mass_kg / G_TO_KG, FRAME_MASS_DECIMALS_G))
    return skipped + (
        stand_in, FRAME_FIT_NOTE.format(size=size_in),
        *ev.left_out, ESC_EFFICIENCY_NOTE,
        f"draw unpublished, left out of hotel power (never estimated): {unpowered}",
        *_electrical_notes(ev),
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


def _output(req: FpvRequirements, catalog: FpvCatalog, size_in: int, best: _SizeBest, limits: _Requirements,
            skipped: tuple[str, ...]) -> FpvSizingOutput:
    ev, cap = best.evaluation, best.cap
    thrust_to_weight, flight_time = limits.thrust_to_weight, limits.flight_time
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
        pack_current_a=ev.pack_current_a, **_part_names(ev), unpowered=ev.unpowered, left_out=ev.left_out,
        notes=_notes(req, catalog, size_in, ev, skipped))


def size_fpv(req: FpvRequirements, assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS,
             catalog: Optional[FpvCatalog] = None) -> FpvSizingOutput:
    """The FPV quad sized for `req` at its prop size (for `auto`, the size whose best set ranks first on the
    profile's objective, ties to the smaller size); FpvSizingError, with every tried size's reasons, when none
    closes."""
    catalog = fpv_catalog() if catalog is None else catalog
    limits = _resolved(req, catalog)
    sizes: tuple[int, ...] = PROP_SIZES_IN if req.prop_size_in == AUTO else (int(req.prop_size_in),)
    results = [(size, _best_at_size(req, catalog, size, assumptions, limits)) for size in sizes]
    found = [(size, r) for size, r in results if isinstance(r, _SizeBest)]
    failures = [r for _, r in results if isinstance(r, SizeFailure)]
    if not found:
        prefix: str = "no prop size closes: " if req.prop_size_in == AUTO else "no feasible design at "
        raise FpvSizingError(prefix + " | ".join(_failure_text(f) for f in failures))
    objective = OBJECTIVES[req.fpv_profile]  # ruling FR-33: sizes ranked by the profile's objective, then size
    size_in, best = min(found, key=lambda item: (*objective(item[1].evaluation), item[0]))
    skipped = tuple(f"{f.size_in}-inch skipped: {'; '.join(f.reasons)}" for f in failures)
    return _output(req, catalog, size_in, best, limits, skipped)
