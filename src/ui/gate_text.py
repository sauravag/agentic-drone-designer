"""One plain sentence for every critic gate and every failure kind.

Numbers come from structured view fields (`view.cad`, `view.sizing`, the layout's band), never from a gate's `detail`
text. A missing input never raises: the sentence says the stage was not run, or drops the figure it cannot give.
The raw detail always stays one click away in the Critic tab / "Technical detail"; an unknown gate shows it, labelled.
"""
from typing import Any, Callable, Final, Mapping, Optional

from src.agent.explorer import AERO_CAD_STAGE
from src.agent.critic import GROUP_UPPER_KG, FailureKind
from src.agent.critic_text import gust_failures
from src.agent.wing_levers import CapacityReading, levers_end_text
from src.schemas.payload_catalog import booked_mass_power
from src.schemas.state import CADArtifacts, SizingOutput
from src.schemas.structure import FlutterRecord
from src.tools.as_built.agreement import AGREEMENT_TOLERANCE
from src.tools.aero_cad.stability import LD_DEVIATION_TOLERANCE
from src.tools.sizing import layouts
from src.tools.sizing.reserve import RESERVE_MIN, installed_reserve
from src.tools.sizing.topology import GROUP3_UPPER_KG, select_airframe
from src.tools.structures.flutter import WING_SURFACE as WING
from src.tools.structures.gust_basis import FLUTTER_MARGIN_ON_VD
from src.tools.structures.gust_loads import GUST_RATING_CAVEAT
from src.units import PERCENT
from src.ui.agent_service import AgentRunView
from src.ui.gust_presenters import rated_flight_text
from src.ui.plain_labels import AIRFRAME_WORDS

TECHNICAL_LABEL: Final[str] = "(technical)"
NO_DETAIL: Final[str] = "(no detail)"
QUICK_CHECK: Final[str] = "(quick check)"
NOT_RUN: Final[str] = f"not run {QUICK_CHECK}"
DEFAULT_KIND: Final[FailureKind] = "other"
POWERTRAIN_WORDS: Final[dict[str, str]] = {"electric": "battery-electric", "series_hybrid": "series hybrid"}
UNDECIDED_POWERTRAIN: Final[str] = "battery-electric or series hybrid"  # propulsion "auto": either was tried

FAILURE_SENTENCES: Final[dict[str, str]] = {
    "beyond_group3": (f"The design closes only above Group 3 (over {GROUP3_UPPER_KG:g} kg), "
                      "which ISR-Forge does not design."),
    "neither_powertrain": "Neither battery-electric nor hybrid closes this mission.",
    "no_propulsion_match": "No motor and propeller in the catalogue match this aircraft; no sizing change can fix that.",
    "avionics_wiring": "The avionics cannot be wired or powered as specified (wiring, datalink or power module).",
    "wing_capacity": "The wing spar cannot carry the gust at the root even with bonded inserts.",
    "other": "Sizing did not close.",
}
MASS_SPIRAL_TEMPLATE: Final[str] = ("ISR-Forge found no {propulsion} {airframe} that does {E:g} h with {P:g} kg: "
                                    "its weight kept growing.")
MASS_SPIRAL_GENERIC: Final[str] = "ISR-Forge found no design that closes this mission: its weight kept growing."
AERO_CAD_SENTENCE: Final[str] = "The 3D model could not be built or balanced."
SITL_PASSED: Final[str] = "Simulated flight passed (take-off and roll/pitch steps)."
SITL_FAILED: Final[str] = "Simulated flight failed: the roll/pitch response is outside the limits."
SITL_ABORTED: Final[str] = "Simulated flight could not complete."
SITL_FAILED_STATUS: Final[str] = "converged_sitl_failed"
AGREEMENT_TOLERANCE_TEXT: Final[str] = f"±{AGREEMENT_TOLERANCE * PERCENT:g} %"
LD_BAND: Final[str] = f"±{LD_DEVIATION_TOLERANCE:.0%}"


def failure_sentence(kind: str, view: AgentRunView) -> str:
    """The plain sentence for a failure kind; an unrecognised kind reads as "other"."""
    if kind == "wing_capacity":
        return _capacity_failure_sentence(view)
    if kind != "mass_spiral":
        return FAILURE_SENTENCES.get(kind, FAILURE_SENTENCES[DEFAULT_KIND])
    req = view.requirements
    if req is None:
        return MASS_SPIRAL_GENERIC
    payload_kg, _ = booked_mass_power(req.payload_model, req.payload_mass_kg, req.payload_power_w)
    return MASS_SPIRAL_TEMPLATE.format(
        propulsion=POWERTRAIN_WORDS.get(req.propulsion_type, UNDECIDED_POWERTRAIN),
        airframe=AIRFRAME_WORDS.get(select_airframe(req), "aircraft"), E=req.endurance_hours, P=payload_kg)


def run_failure_kind(view: AgentRunView) -> FailureKind:
    """The first pipeline gate's failure kind, else "other"."""
    for gate in view.gates:
        if gate.get("name") == "pipeline" and gate.get("failure_kind"):
            return gate["failure_kind"]
    return DEFAULT_KIND


def sitl_sentence(view: AgentRunView) -> Optional[str]:
    """The simulated-flight outcome in words; None when there is nothing to say (the check was skipped)."""
    if view.fcs is not None:
        return SITL_PASSED if view.fcs.passed else SITL_FAILED
    return SITL_ABORTED if view.status == SITL_FAILED_STATUS else None


def _group(view: AgentRunView) -> Optional[int]:
    req, sizing = view.requirements, view.sizing
    if req is not None and req.group_constraint:
        return req.group_constraint
    return None if sizing is None else sizing.dod_group


def _static_margin(gate: Mapping[str, Any], view: AgentRunView) -> str:
    cad, sizing = view.cad, view.sizing
    if cad is None:
        return f"Stability in pitch: {NOT_RUN}." if gate.get("passed") else "Not stable in pitch."
    band = layouts.static_margin_band(sizing.airframe_layout) if sizing is not None else None
    span = "" if band is None else f"{band.minimum}–{band.maximum}"
    if gate.get("passed"):
        return f"Stable in pitch (static margin {cad.static_margin:.0%}" + (f", band {span})." if span else ").")
    return f"Not stable in pitch: static margin {cad.static_margin:.0%} is outside {span or 'its band'}."


LD_LOW: Final[dict[str, str]] = {
    "induced": "The 3D model finds more wing drag than sizing assumed; a longer, slimmer wing may fix it.",
    "parasite": "The 3D model finds more body drag than sizing assumed; no wing change fixes it.",
}
LD_LOW_OTHER: Final[str] = "The 3D model finds more drag than sizing assumed, outside the agreement band."


def _lift_to_drag(gate: Mapping[str, Any], view: AgentRunView) -> str:
    if gate.get("passed"):
        return f"The 3D aerodynamic model agrees with the sizing's glide ratio (within {LD_BAND})."
    if gate.get("side") == "low":
        return LD_LOW.get(gate.get("driver", ""), LD_LOW_OTHER)
    return f"The 3D model finds less drag than sizing assumed, outside the {LD_BAND} agreement band."


def _clashes(cad: CADArtifacts) -> str:
    strike = "; prop strike" if cad.prop_strike else ""
    return f"{cad.collision_count} part clash(es) in the 3D model{strike}."


def _collisions_and_group(gate: Mapping[str, Any], view: AgentRunView) -> str:
    group, cad, sizing = _group(view), view.cad, view.sizing
    limit = None if group is None else GROUP_UPPER_KG[group]
    where = "its size class" if group is None else f"Group {group}"
    under = f" (under {limit} kg)" if limit is not None else ""
    over = f" vs limit {limit} kg" if limit is not None else ""
    if cad is None:
        if gate.get("passed"):
            return f"Sized weight stays in {where}{under}; fit not checked {QUICK_CHECK}."
        mass = "weight" if sizing is None else f"{sizing.mtow_kg:.2f} kg"
        return f"Too heavy for {where}: sized {mass}{over}."
    if gate.get("passed"):
        return f"Parts fit without clashes, and the built weight stays in {where}{under}."
    if cad.collision_count:
        return _clashes(cad)
    return f"Too heavy for {where}: built {cad.as_built_mass_kg:.2f} kg{over}."


def _reserve(gate: Mapping[str, Any], view: AgentRunView) -> str:
    sizing: Optional[SizingOutput] = view.sizing
    store = "fuel" if sizing is not None and sizing.propulsion_type == "series_hybrid" else "battery"
    left = ""
    if sizing is not None and view.bom is not None:
        left = f"{installed_reserve(sizing, view.bom):.0%}"
    if gate.get("passed"):
        return f"{left + ' of the' if left else 'The'} {store} left at landing (minimum {RESERVE_MIN:.0%})."
    return f"Not enough {store} left at landing{': ' + left if left else ''}, needs {RESERVE_MIN:.0%}."


LEGACY_AGREEMENT_SENTENCE: Final[str] = "The kit fails the as-built check (see Technical detail)."


def _agreement_failure(limit_failures: tuple[str, ...], limits_checked: Optional[bool]) -> str:
    """A kit gap beyond the tolerance, or a heavier cycle-resolved kit that breaks a mission limit (or could not be
    cleared against them: the gate's structured `limits_checked`), named from the gate's `limit_failures`. A gate
    saved without the flag cannot say which, so it reads neutrally and never claims a breach."""
    if not limit_failures:
        return f"The sized and built weights disagree beyond the {AGREEMENT_TOLERANCE_TEXT} tolerance."
    if limits_checked is None:
        return LEGACY_AGREEMENT_SENTENCE
    if not limits_checked:
        return f"As built, the kit could not be cleared against the mission limits ({limit_failures[0]})."
    return f"As built, the kit breaks a mission limit: {'; '.join(limit_failures)}."


def _as_built_agreement(gate: Mapping[str, Any], view: AgentRunView) -> str:
    if gate.get("gated") is False or gate.get("status") == "not gated":
        return "Kit weight check: not applicable (no laser-cut kit)."
    if not gate.get("passed"):
        return _agreement_failure(gate.get("limit_failures") or (), gate.get("limits_checked"))
    if gate.get("warned"):
        return "The kit's built weight differs from the sizing; shown as a warning, not a failure."
    return "The laser-cut kit's built weight matches the sizing."


WING_CAPACITY_LEAD: Final[str] = "The wing spar cannot carry the gust at the root even with bonded inserts: "
# What each wing spar refusal cause means (`spar_insert_plan.CAPACITY_CAUSES`); a geometric cause quotes no multiplier.
CAPACITY_CAUSE_WORDS: Final[dict[str, str]] = {
    "strength": "it is too weak in bending", "torsion": "it fails in torsion", "no_tube_fits": "no stock tube fits",
    "bond_length": "a bonded insert or sleeve has too little bond length",
    "overlap_reach": "a bonded insert cannot reach far enough along its tube",
    "sleeve_reach": "the bonded sleeve cannot reach far enough into the foam",
    "socket": "no fuselage socket carries the centreline moment",
    "insertion": "the spar does not reach far enough into its fuselage socket",
    "overwrap_gap": "the centreline overwrap does not fit between the wing-box plates",
}


def _capacity_records(view: AgentRunView) -> list[Mapping[str, Any]]:
    return [entry["wing_capacity"] for entry in view.critic_log if isinstance(entry.get("wing_capacity"), Mapping)]


def _capacity_failure_sentence(view: AgentRunView) -> str:
    """A stage refused on the wing spar (review minor 3): the lead sentence, then, from the last pass's lever record
    in the critic log, the refusal's cause and, once no lever moves, where the levers ended."""
    lead = FAILURE_SENTENCES["wing_capacity"]
    records = _capacity_records(view)
    if not records or "reading" not in records[-1]:
        return lead
    record = records[-1]
    reading = CapacityReading(**record["reading"])
    parts = [CAPACITY_CAUSE_WORDS[reading.cause]] if reading.cause in CAPACITY_CAUSE_WORDS else []
    if not record.get("lever") and reading.refused:
        parts.append(levers_end_text(reading))
    return f"{lead.removesuffix('.')}: {'; '.join(parts)}." if parts else lead


def _root_tried(view: AgentRunView) -> bool:
    """Whether the run ever stepped the root (a "root" lever in the critic log)."""
    return any("root" in str(record.get("lever", "")).split("+") for record in _capacity_records(view))


def _wing_capacity(gate: Mapping[str, Any], view: AgentRunView) -> str:
    """The kit's wing spar refusal (its multiplier or cause, from the CAD record), or the pod the overwrap grew."""
    cad, sizing = view.cad, view.sizing
    growth = None if sizing is None else sizing.overwrap_pod_growth
    if gate.get("gated") is False or gate.get("status") == "not gated":
        return "The wing spar carries the loads at the root."
    if cad is not None and cad.wing_capacity_multiplier is not None:
        return f"{WING_CAPACITY_LEAD}it needs ×{cad.wing_capacity_multiplier:.2f} its bending capacity."
    if cad is not None and cad.wing_capacity_cause is not None:
        return f"{WING_CAPACITY_LEAD}{CAPACITY_CAUSE_WORDS.get(cad.wing_capacity_cause, 'it is refused')}."
    size = "" if growth is None else f" {growth.growth_m * 1e3:.1f} mm"
    grew = f"The pod grew{size} for the centreline overwrap"
    if gate.get("passed"):  # "would not": the forecast kept the root where it was (review minor 4)
        return f"{grew}; a thicker wing root {'did' if _root_tried(view) else 'would'} not reduce it."
    return f"{grew}; a thicker wing root is tried first."


def _named(gate: Mapping[str, Any]) -> str:
    """The gate's failed surfaces or cases (`GateResult.failed_cases`), e.g. "htail, vtail"."""
    return ", ".join(str(case) for case in gate.get("failed_cases") or ()) or "see the technical detail"


def _flutter(gate: Mapping[str, Any], view: AgentRunView) -> str:
    """A gated surface short of the AEP-83 UL.8 margin on V_D (named with its figures), or an advisory estimate below
    it (a warning)."""
    margin = f"{FLUTTER_MARGIN_ON_VD:g} × the design dive speed"
    if gate.get("gated") is False or gate.get("status") == "not gated":
        if view.cad is None or view.cad.structure_checks is None:
            return "Flutter: not assessed (no laser-cut kit)."
        below = f"; an advisory estimate is below {margin} (a warning)" if gate.get("warned") else ""
        return f"Flutter: every surface is outside NACA TN 4197's calibrated range (advisory estimates only){below}."
    if not gate.get("passed"):
        return _flutter_failure(gate, view, margin)
    if gate.get("warned"):
        return (f"Every gated surface clears {margin}; an advisory flutter estimate is below it (a warning, not a "
                "failure).")
    return f"Every surface clears {margin} for flutter (NACA TN 4197, estimate)."


def _flutter_failure(gate: Mapping[str, Any], view: AgentRunView, margin: str) -> str:
    """The short gated surfaces, each with its estimate against its requirement from the CAD record (the gate's names
    alone when the record is not on the view)."""
    names = tuple(str(case) for case in gate.get("failed_cases") or ())
    subject = "The wing" if names == (WING,) else "A surface" if WING in names else "A tail surface"
    checks = None if view.cad is None else view.cad.structure_checks
    records = {} if checks is None else {r.surface: r for r in checks.flutter}
    parts = [_flutter_figure(name, records.get(name)) for name in names]
    return f"{subject} may flutter below {margin}: {', '.join(parts) or _named(gate)}."


def _flutter_figure(name: str, record: Optional[FlutterRecord]) -> str:
    if record is None:
        return name
    if record.note is not None:
        return f"{name} (not assessed)"
    return f"{name} ({record.flutter_speed_ms:.1f} m/s against {record.required_ms:.1f} m/s)"


def _flight_gust(gate: Mapping[str, Any], view: AgentRunView) -> str:
    """The SITL gust gate: held, breached (the case names), or not flown or not scored (never worded as a breach)."""
    if gate.get("gated") is False or gate.get("status") == "not gated":
        return "Gust and crosswind flight: not run."
    rated = rated_flight_text(view.fcs)  # a gust-rated design flew its own rating (ruling 2026-12-20)
    flown = "" if rated is None else f" ({rated}; {GUST_RATING_CAVEAT})"
    if gate.get("passed"):
        return f"The aircraft held the AUTO leg through the gust and crosswind cases{flown}."
    breached, unflown = gust_failures(view.fcs)
    if not breached and not unflown:  # no record with the gate (it was not kept): the gate's names, neutrally
        return f"The gust and crosswind flight failed: {_named(gate)}."
    count = len(unflown)
    plural = "s" if count != 1 else ""
    names = ", ".join(dict.fromkeys(c.case for c in unflown))
    if not breached:  # never worded as a breach: nothing went past a limit (review, Task 15)
        return f"{count} gust case{plural} could not be flown or scored ({names})."
    held = f"The aircraft did not hold the AUTO leg through the gust or crosswind{flown}: {', '.join(breached)}"
    return f"{held}; {count} more gust case{plural} could not be flown or scored ({names})." if count else f"{held}."


def _pipeline(gate: Mapping[str, Any], view: AgentRunView) -> str:
    if gate.get("stage") == AERO_CAD_STAGE:
        return AERO_CAD_SENTENCE
    return failure_sentence(gate.get("failure_kind") or DEFAULT_KIND, view)


GATE_WRITERS: Final[dict[str, Callable[[Mapping[str, Any], AgentRunView], str]]] = {
    "static_margin": _static_margin, "lift_to_drag": _lift_to_drag, "collisions_and_group": _collisions_and_group,
    "reserve": _reserve, "as_built_agreement": _as_built_agreement, "wing_capacity": _wing_capacity,
    "flutter": _flutter, "flight_gust": _flight_gust, "pipeline": _pipeline,
}


STRUCTURE_GATES: Final[tuple[str, ...]] = ("flutter", "flight_gust")  # their sentences show in the Critic tab


def structure_gate_sentences(view: AgentRunView) -> list[str]:
    """The flutter and flight-gust gates' sentences, in gate order; none for a record saved before them."""
    return [gate_sentence(g, view) for g in view.gates if g.get("name") in STRUCTURE_GATES]


def gate_sentence(gate: Mapping[str, Any], view: AgentRunView) -> str:
    """One plain sentence for a gate dict; an unknown gate shows its raw detail, labelled technical."""
    writer = GATE_WRITERS.get(str(gate.get("name", "")))
    if writer is None:
        return f"{gate.get('detail') or NO_DETAIL} {TECHNICAL_LABEL}"
    return writer(gate, view)
