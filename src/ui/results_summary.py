"""The top of the results: verdict, Asked / Got rows, checks line and run caption (UI improvements, Step 1).

Pure functions over an `AgentRunView`. Every figure comes from a structured field of the run; a value the run did not
compute reads "not computed" ("not run (quick check)" for a skipped stage). The one echo of a request shown as a
result is "E h + R % reserve" (spec B1), and only when the reserve R was computed.
"""
from dataclasses import dataclass
from typing import Any, Callable, Final, Literal, Mapping, Optional, Sequence, get_args

from src.agent.critic import GROUP_UPPER_KG, GateName
from src.agent.report import inline
from src.schemas.changes import ChangeSet
from src.schemas.payload_catalog import booked_mass_power, payload_spec
from src.schemas.payload_mount import is_internal_mount, mount_has_window, mount_of, requirement_mount
from src.schemas.requirements import LAYOUT_LABELS, OperationalRequirements
from src.schemas.state import PropulsionChoice, SizingOutput
from src.tools.aero_cad.payload_fit import (no_growth_row_text, payload_fits_without_growth, payload_pod_growth,
                                            pod_growth_row_text)
from src.tools.sizing.reserve import installed_reserve
from src.tools.sizing.topology import effective_max_stall_speed_ms
from src.ui.agent_service import STATUS_CLARIFY, STATUS_ERROR, AgentRunView
from src.ui.change_format import change_text
from src.ui.cost_presenters import NOT_PRICED_TEXT, total_text
from src.ui.gate_text import (SITL_ABORTED, SITL_FAILED_STATUS, failure_sentence, gate_sentence,
                              run_failure_kind, sitl_sentence)
from src.ui.plain_labels import AIRFRAME_WORDS, CHANGE_LABELS, LAUNCH_WORDS, PROPULSION_ASKED
from src.ui.presenters import payload_display

VerdictKind = Literal["works", "flight_test_failed", "does_not_close", "needs_info", "error"]
VERDICT_LABELS: Final[dict[VerdictKind, str]] = {"works": "Works", "flight_test_failed": "Flight test failed",
                                                 "does_not_close": "Does not close",
                                                 "needs_info": "Needs more information", "error": "Error"}
TOP_FIXES: Final[int] = 2
NOT_COMPUTED: Final[str] = "not computed"
AUTO: Final[str] = "auto"
CHOSEN: Final[str] = " · chosen"
FLIGHT_TIME_PARTS: Final[str] = "(climb, transit there and back, on station)"
SECONDS_PER_HOUR: Final[float] = 3600.0
CONVERGED_STATUSES: Final[frozenset[str]] = frozenset({"converged", SITL_FAILED_STATUS})
PROPULSION_GOT: Final[dict[str, str]] = {"electric": "electric", "series_hybrid": "series hybrid (petrol generator)"}
ELECTRIC_NO_CLOSE: Final[str] = "battery-electric could not close this mission"
OVER_MTOW: Final[str] = "over {max_mtow_kg:g} kg"
OVER_ENDURANCE: Final[str] = "over {max_endurance_h:g} h"
ENVELOPE_LIMITS: Final[dict[Optional[str], str]] = {
    "mtow": OVER_MTOW, "endurance": OVER_ENDURANCE, "both": f"{OVER_MTOW} and {OVER_ENDURANCE}",
    None: f"{OVER_MTOW} or {OVER_ENDURANCE}"}  # a record that predates `limit_tripped` names both limits
NEEDS_INFO_PREFIX: Final[str] = "Needs more information:"
ERROR_SENTENCE: Final[str] = "❌ ISR-Forge could not complete this run."
WORKS_BARE: Final[str] = "✅ Works."
NO_CHECKS_SENTENCE: Final[str] = "❌ Does not pass every check:"
NO_CHECK_DETAILS: Final[str] = "❌ Does not pass every check (no check details recorded)"
SITL_FAILED_PREFIX: Final[str] = "⚠️ Sizes and passes the checks, but the simulated flight failed:"
CHECK_STATUS_WORDS: Final[tuple[tuple[str, str], ...]] = (("pass", "passed"), ("fail", "failed"),
                                                          ("not gated", "not applicable"))
SKIPPABLE_EXCLUDED: Final[str] = "pipeline"  # a failed stage, not one of the checks a quick run skips


@dataclass(frozen=True)
class Verdict:
    kind: VerdictKind
    sentence: str  # the headline line, emoji included
    bullets: tuple[str, ...] = ()  # failed-gate sentences (not_converged with a sizing)
    fixes: tuple[str, ...] = ()  # at most TOP_FIXES closing options, explorer order, already defanged


def hours_text(hours: float) -> str:
    """'2.0' for a whole number of hours, else the shortest exact form ('2.25')."""
    text = f"{hours:g}"
    return text if "." in text else f"{hours:.1f}"


def gate_status(gate: Mapping[str, Any]) -> str:
    """The gate's status; a gate dict saved without one is read from `passed`."""
    return gate.get("status") or ("pass" if gate.get("passed") else "fail")


def _works(view: AgentRunView) -> Verdict:
    req, sizing = view.requirements, view.sizing
    if req is None or sizing is None:
        return Verdict("works", WORKS_BARE)
    payload_kg, _ = booked_mass_power(req.payload_model, req.payload_mass_kg, req.payload_power_w)
    power = PROPULSION_ASKED[sizing.propulsion_type].capitalize()
    return Verdict("works", f"✅ Works: {payload_kg:g} kg for {req.endurance_hours:g} h on station, "
                            f"{req.combat_radius_km:g} km radius. {power}, {LAUNCH_WORDS[sizing.launch_method]}.")


def closing_fix_texts(view: AgentRunView) -> tuple[str, ...]:
    """The closing options' text, unescaped (the web API returns it verbatim; `Verdict.fixes` is the markdown form)."""
    closing = [o for o in view.options if o.get("closes")][:TOP_FIXES]
    return tuple(change_text(ChangeSet.model_validate(o["change"]), view, plain=True) for o in closing)


def _closing_fixes(view: AgentRunView) -> tuple[str, ...]:
    return tuple(inline(text) for text in closing_fix_texts(view))


def _refusal(view: AgentRunView) -> Verdict:
    return Verdict("does_not_close", f"❌ {failure_sentence(run_failure_kind(view), view)}",
                   fixes=_closing_fixes(view))


def _failed_checks(view: AgentRunView) -> Verdict:
    bullets = tuple(gate_sentence(g, view) for g in view.gates if gate_status(g) == "fail")
    if not bullets:
        return Verdict("does_not_close", NO_CHECK_DETAILS)
    return Verdict("does_not_close", NO_CHECKS_SENTENCE, bullets=bullets)


def verdict(view: AgentRunView) -> Verdict:
    """The headline for a run: what it is, in one sentence, plus the failed checks or the closest fixes."""
    if view.status == STATUS_CLARIFY:
        message = inline(view.message or "")  # LLM-written text: defanged here, once, at composition
        return Verdict("needs_info", f"{NEEDS_INFO_PREFIX} {message}" if message else NEEDS_INFO_PREFIX)
    if view.status == STATUS_ERROR:
        message = inline(view.message or "")
        return Verdict("error", f"❌ {message}" if message else ERROR_SENTENCE)
    if view.status == SITL_FAILED_STATUS:
        return Verdict("flight_test_failed", f"{SITL_FAILED_PREFIX} {sitl_sentence(view) or SITL_ABORTED}")
    if view.status in CONVERGED_STATUSES:
        return _works(view)
    return _failed_checks(view) if view.sizing is not None else _refusal(view)


# ------------------------------------------------------------- the rows ---
def time_on_station_text(view: AgentRunView) -> Optional[str]:
    """'2.0 h + 23% reserve': the hours only together with the computed reserve; None when it was not computed."""
    if view.requirements is None or view.sizing is None or view.bom is None:
        return None
    reserve = installed_reserve(view.sizing, view.bom)
    return f"{hours_text(view.requirements.endurance_hours)} h + {reserve:.0%} reserve"


def _row(name: str, asked: str, got: str) -> dict[str, str]:
    return {"Row": name, "Asked": asked, "Got": got}


def _row_time_on_station(view: AgentRunView) -> dict[str, str]:
    asked = "" if view.requirements is None else f"{hours_text(view.requirements.endurance_hours)} h"
    return _row("Time on station", asked, time_on_station_text(view) or NOT_COMPUTED)


def _row_total_flight_time(view: AgentRunView) -> dict[str, str]:
    if view.sizing is None:
        return _row("Total flight time", "", NOT_COMPUTED)
    hours = sum(p.duration_s for p in view.sizing.phases) / SECONDS_PER_HOUR
    return _row("Total flight time", "", f"{hours:.1f} h {FLIGHT_TIME_PARTS}")


def _row_range(view: AgentRunView) -> dict[str, str]:
    asked = "" if view.requirements is None else f"{view.requirements.combat_radius_km:g} km radius"
    return _row("Range", asked, "sized for it" if view.sizing is not None else NOT_COMPUTED)


def _predates_placement(view: AgentRunView) -> bool:
    """A saved Custom parts list from before payload placement (Phase A): its built part carries no mount (a named
    model's catalogue row derives its mount, so it is never judged by this)."""
    named: bool = view.requirements is not None and payload_spec(view.requirements.payload_model) is not None
    return view.bom is not None and view.bom.built_payload.mount is None and not named


def _payload_place_text(view: AgentRunView) -> str:
    """Where the payload sits, read from the parts list it was built with (the requirements only without one, final
    review I3), and what that does to the pod when it is inside (spec decision 4). A parts list from before payload
    placement gets no pod clause: its pod was not sized around the payload."""
    mount = requirement_mount(view.requirements) if view.bom is None else mount_of(view.bom.built_payload)
    if not is_internal_mount(mount):
        return "; external chin turret"
    place = "; inside the pod, belly window" if mount_has_window(mount) else "; inside the pod"
    if view.bom is None or view.sizing is None or _predates_placement(view):
        return place
    growth = payload_pod_growth(view.sizing, view.bom, view.requirements)
    if growth is not None:
        return f"{place}; {pod_growth_row_text(growth)}"
    return f"{place}; {no_growth_row_text(view.sizing, view.bom)}" if payload_fits_without_growth(
        view.sizing, view.bom, view.requirements) else place


def _row_payload(view: AgentRunView) -> dict[str, str]:
    req, sizing, bom = view.requirements, view.sizing, view.bom
    if req is None:
        return _row("Payload", "", NOT_COMPUTED)
    asked = f"{payload_display(req)} {req.payload_mass_kg:g} kg, {req.payload_power_w:g} W"
    if sizing is None:
        return _row("Payload", asked, NOT_COMPUTED)
    mass, power = booked_mass_power(req.payload_model, req.payload_mass_kg, req.payload_power_w)
    got = f"sized for {mass:g} kg, {power:g} W"
    if bom is not None and bom.payload_booked is not None:
        part = bom.payload
        got += (f" (parts list uses the {part.name} class ({part.mass_kg:g} kg, {part.power_w:g} W) "
                "as a size reference)")
    return _row("Payload", asked, got + _payload_place_text(view))


def _row_stall(view: AgentRunView) -> dict[str, str]:
    req, sizing = view.requirements, view.sizing
    asked = ""
    if req is not None:
        cap = effective_max_stall_speed_ms(req)
        asked = f"≤ {cap:.1f} m/s" + (" (hand-launch cap)" if cap < req.max_stall_speed_ms else "")
    if sizing is None:
        return _row("Stall speed", asked, NOT_COMPUTED)
    if sizing.v_stall_takeoff_ms is not None:
        return _row("Stall speed", asked, f"{sizing.v_stall_takeoff_ms:.1f} m/s")
    return _row("Stall speed", asked, f"{sizing.v_stall_ms:.1f} m/s (sea level)")


def envelope_reason(choice: PropulsionChoice) -> str:
    """Why auto left battery-electric, naming only the electric limit that tripped; limits from the recorded choice."""
    if choice.reason == "electric_did_not_close":
        return ELECTRIC_NO_CLOSE
    limits = ENVELOPE_LIMITS[choice.limit_tripped].format(max_mtow_kg=choice.max_mtow_kg,
                                                          max_endurance_h=choice.max_endurance_h)
    closes = "" if choice.electric_mtow_kg is None else f"closes at {choice.electric_mtow_kg:.1f} kg but "
    return f"battery-electric {closes}is outside the electric envelope ({limits})"


def _propulsion_got(req: OperationalRequirements, sizing: SizingOutput) -> str:
    got = PROPULSION_GOT[sizing.propulsion_type]
    if req.propulsion_type != AUTO:
        return got
    choice = sizing.propulsion_choice
    reason = "" if choice is None or choice.reason is None else f": {envelope_reason(choice)}"
    return f"{got}{CHOSEN}{reason}"


def _row_propulsion(view: AgentRunView) -> dict[str, str]:
    req, sizing = view.requirements, view.sizing
    asked = "" if req is None else PROPULSION_ASKED.get(req.propulsion_type, AUTO)
    got = NOT_COMPUTED if req is None or sizing is None else _propulsion_got(req, sizing)
    return _row("Propulsion", asked, got)


def _choice_row(name: str, asked_raw: Optional[str], asked: str, got_raw: Optional[str],
                got: str) -> list[dict[str, str]]:
    """A choice row, shown when Asked is auto (a choice was made) or differs from Got; never without a request."""
    if asked_raw is None:
        return []
    if got_raw is None:
        return [_row(name, asked, NOT_COMPUTED)] if asked_raw == AUTO else []
    if asked_raw != AUTO and asked_raw == got_raw:
        return []
    return [_row(name, asked, got + (CHOSEN if asked_raw == AUTO else ""))]


def _airframe_rows(view: AgentRunView) -> list[dict[str, str]]:
    req, sizing = view.requirements, view.sizing
    asked_raw = None if req is None else req.airframe_topology
    asked = AUTO if asked_raw in (None, AUTO) else AIRFRAME_WORDS[asked_raw]
    got = None if sizing is None else (
        f"{AIRFRAME_WORDS[sizing.airframe_topology]} ({LAYOUT_LABELS[sizing.airframe_layout].lower()})")
    return _choice_row("Airframe", asked_raw, asked, None if sizing is None else sizing.airframe_topology, got or "")


def _launch_rows(view: AgentRunView) -> list[dict[str, str]]:
    req, sizing = view.requirements, view.sizing
    asked_raw = None if req is None else req.launch_method
    asked = AUTO if asked_raw in (None, AUTO) else LAUNCH_WORDS[asked_raw]
    got_raw = None if sizing is None else sizing.launch_method
    return _choice_row("Launch", asked_raw, asked, got_raw, LAUNCH_WORDS.get(got_raw or "", ""))


def _size_class_rows(view: AgentRunView) -> list[dict[str, str]]:
    req, sizing = view.requirements, view.sizing
    asked_raw = None if req is None else (AUTO if req.group_constraint is None else str(req.group_constraint))
    asked = AUTO if asked_raw == AUTO or asked_raw is None else f"Group {asked_raw}"
    got_raw = None if sizing is None else str(sizing.dod_group)
    got = "" if sizing is None else f"Group {sizing.dod_group} (US DoD, under {GROUP_UPPER_KG[sizing.dod_group]:g} kg)"
    return _choice_row("Size class", asked_raw, asked, got_raw, got)


def weight_text(view: AgentRunView) -> Optional[str]:
    """'12.3 kg': the sizing's take-off mass; None when the run has no sizing."""
    return None if view.sizing is None else f"{view.sizing.mtow_kg:.1f} kg"


def parts_cost_text(view: AgentRunView) -> Optional[str]:
    """The air-vehicle parts total; None when the run has no sizing (nothing to price)."""
    if view.sizing is None:
        return None
    return NOT_PRICED_TEXT if view.cost is None else total_text(view.cost)


def _row_weight_span(view: AgentRunView) -> dict[str, str]:
    sizing = view.sizing
    if sizing is None:
        return _row("Weight / span", "", NOT_COMPUTED)
    # "as built" only when the CAD packed a kit (its mass is then the kit's); without one it is the shell model's
    cad = view.cad
    built = "" if cad is None or cad.kit_mass_kg is None else f" · {cad.as_built_mass_kg:.2f} kg as built"
    return _row("Weight / span", "", f"{weight_text(view)} / {sizing.wingspan_m:.2f} m{built}")


def _row_parts_cost(view: AgentRunView) -> dict[str, str]:
    return _row("Parts cost", "", parts_cost_text(view) or NOT_COMPUTED)


RowBuilder = Callable[[AgentRunView], list[dict[str, str]]]


def _single(builder: Callable[[AgentRunView], dict[str, str]]) -> RowBuilder:
    return lambda view: [builder(view)]


ROW_BUILDERS: Final[tuple[RowBuilder, ...]] = (
    _single(_row_time_on_station), _single(_row_total_flight_time), _single(_row_range), _single(_row_payload),
    _single(_row_stall), _single(_row_propulsion), _airframe_rows, _size_class_rows, _launch_rows,
    _single(_row_weight_span), _single(_row_parts_cost))


def asked_got_rows(view: AgentRunView) -> list[dict[str, str]]:
    """The Asked / Got table, one dict per row with keys "Row", "Asked", "Got"."""
    return [row for builder in ROW_BUILDERS for row in builder(view)]


# ------------------------------------------------------ checks and caption ---
def _earlier_step_failed(view: AgentRunView) -> bool:
    """A stage failed (or sizing never closed) before the checks that are missing could run."""
    return view.sizing is None or any(g.get("name") == SKIPPABLE_EXCLUDED and gate_status(g) == "fail"
                                      for g in view.gates)


def _not_run_reason(view: AgentRunView, stage: str) -> str:
    """The true reason a check or the flight did not run: a failed earlier step, the quick depth, or SITL off.
    Empty when the run does not say (a design saved before `run_stages`)."""
    if _earlier_step_failed(view):
        return " (an earlier step failed)"
    stages = view.run_stages
    if stages is None:
        return ""
    if not stages["aero_cad"]:
        return " (quick check)"
    return " (simulated flight off)" if stage == "sitl" and not stages["sitl"] else ""


def _sitl_part(view: AgentRunView) -> str:
    if view.fcs is not None:
        return "passed" if view.fcs.passed else "failed"
    if view.status == SITL_FAILED_STATUS:
        return "could not complete"
    return f"not run{_not_run_reason(view, 'sitl')}"


def _not_run_count(view: AgentRunView) -> int:
    """Checks that are absent: every gate but the pipeline stage, only when no CAD was built for a sized design."""
    if view.cad is not None or view.sizing is None:
        return 0
    present = {g.get("name") for g in view.gates}
    return sum(1 for name in get_args(GateName) if name != SKIPPABLE_EXCLUDED and name not in present)


def _counts_text(view: AgentRunView) -> str:
    statuses = [gate_status(g) for g in view.gates]
    warned = sum(1 for g in view.gates if gate_status(g) == "pass" and g.get("warned"))
    parts = []
    for status, word in CHECK_STATUS_WORDS:
        count = statuses.count(status)
        if count or status == "pass":  # the passed count always shows
            note = f" ({warned} with a warning)" if status == "pass" and warned else ""
            parts.append(f"{count} {word}{note}")
    return " · ".join(parts)


def checks_line(view: AgentRunView) -> str:
    """'Checks: 2 passed · 3 not run (quick check) · simulated flight: not run (quick check)'."""
    parts = [_counts_text(view)]
    if missing := _not_run_count(view):
        parts.append(f"{missing} not run{_not_run_reason(view, 'checks')}")
    return "Checks: " + " · ".join([*parts, f"simulated flight: {_sitl_part(view)}"])


def run_number(runs: Sequence[AgentRunView], run_id: Optional[str]) -> Optional[int]:
    """The 1-based position of `run_id` in the session's runs; None when it is not there."""
    ids = [r.run_id for r in runs]
    return ids.index(run_id) + 1 if run_id is not None and run_id in ids else None


def run_caption(view: AgentRunView, number: Optional[int]) -> str:
    """'Run #3 · `<run_id>`'; without a number or an id, the parts that exist."""
    label = "Run" if number is None else f"Run #{number}"
    return label if view.run_id is None else f"{label} · `{view.run_id}`"


# ---- texts the Streamlit page and the web UI both show (kept here, Streamlit-free) ---
NONE_CLOSE: Final[str] = "No single change closes it"
ASSUMPTIONS_DEFAULT_TEXT: Final[str] = "Assumptions used: defaults"
CRITIC_NOTE_LLM: Final[str] = "the LLM proposes knob changes; "
CRITIC_NOTE_RULES: Final[str] = "bounded rule-table steps are applied and always win on failed gates."


def technical_line_texts(view: AgentRunView) -> list[str]:
    """The raw failure text, unescaped: the critic note, then every failed gate's detail (a legacy gate without a
    status is read from `passed`, as the verdict reads it)."""
    # the note carries every validation_errors entry, so they are filtered only when the note is shown; a failed
    # gate's detail that is not one of them (or any, with no note: a converged run whose flight test failed) is listed
    lines: list[str] = [view.non_convergence] if view.non_convergence else []
    covered: tuple[str, ...] = view.validation_errors if view.non_convergence else ()
    return lines + [str(g["detail"]) for g in view.gates
                    if gate_status(g) == "fail" and g.get("detail") and g["detail"] not in covered]


def fixes_note(view: AgentRunView) -> Optional[str]:
    """`NONE_CLOSE` for a refusal that has no closing option and no sizing to show; otherwise None."""
    found = verdict(view)
    if found.kind == "does_not_close" and not found.fixes and view.sizing is None:
        return NONE_CLOSE
    return None


def assumptions_used_text(view: AgentRunView) -> str:
    """The run's own design assumptions that differ from the defaults (not the panel's current values)."""
    changed = view.design_assumptions.non_default()
    if not changed:
        return ASSUMPTIONS_DEFAULT_TEXT
    return "Assumptions used: " + ", ".join(f"{CHANGE_LABELS.get(name, name)} {value:g} (default {default:g})"
                                            for name, (default, value) in changed.items())


def critic_note(view: AgentRunView) -> str:
    """The caption under the critic iterations."""
    return "Critic: " + (CRITIC_NOTE_LLM if view.used_llm else "") + CRITIC_NOTE_RULES
