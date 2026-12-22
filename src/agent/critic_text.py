"""The critic's gate records and their texts, light enough for the UI (gust-flutter Task 17).

`src.agent.critic` re-exports every name here. The UI's presenters import them from this module, never through
`critic`: its capacity levers (`wing_levers`) reach the kit builder and build123d, which the UI side must not need
(test_fabrication_ui: test_kit_file_names_come_from_one_dependency_free_module, regression from d30e30d). Keep it
that way: nothing imported here may reach `src.tools.fabrication`.
"""
from dataclasses import asdict, dataclass
from typing import Any, Final, Literal, Mapping, Optional, Sequence

from src.schemas.state import NOT_FLOWN, FailureKind, FCSArtifacts, GustCaseResult
from src.schemas.structure import FlutterRecord
from src.tools.structures.gust_basis import TN4197_PANEL_AR_RANGE, TN4197_THICKNESS_RANGE
from src.units import PERCENT

GateStatus = Literal["pass", "fail", "not gated"]
NOT_GATED: Final[GateStatus] = "not gated"
GateName = Literal["static_margin", "lift_to_drag", "collisions_and_group", "reserve", "as_built_agreement",
                   "wing_capacity", "flutter", "flight_gust", "pipeline"]  # flight_gust: the SITL gust gate (Task 15)
# A gated short record that carries no `fix_tried` (a record saved before it existed): no search is claimed
FLUTTER_NO_FIX_RECORDED: Final[str] = "no fix tried is recorded for it"
FLIGHT_GUST_GATE: Final[GateName] = "flight_gust"
AFTER_FLIGHT_KEY: Final[str] = "after_flight"  # a critic-log entry written when SITL sent the design back
AFTER_FLIGHT_LABEL: Final[str] = "after the simulated flight"


@dataclass(frozen=True)
class GateResult:
    name: GateName
    passed: bool
    detail: str
    side: Literal["", "low", "high"] = ""  # which side of a two-sided band a failed value fell on
    # L/D gate, low side: whether VSPAERO's extra drag at the worst point is mostly zero-lift (parasite) or induced
    # also "propulsion": no catalogue set matches, which no sizing knob can change
    driver: Literal["", "induced", "parasite", "propulsion"] = ""
    # False for a gate that does not apply (the as-built agreement of a design without a kit, review M3): it never
    # blocks (`passed` stays True) and its status reads "not gated"
    gated: bool = True
    # a failed "pipeline" gate: the kind of failure, taken from the exception type (empty for every other gate)
    failure_kind: FailureKind | Literal[""] = ""
    # a passing gate that carries a non-blocking warning (a cycle-resolved kit's sized-vs-built gap)
    warned: bool = False
    # a failed "pipeline" gate: the stage that failed (stage_error["stage"]); empty for every other gate
    stage: str = ""
    # the as-built agreement gate: the mission limits a heavier cycle-resolved kit breaks at its as-built mass
    limit_failures: tuple[str, ...] = ()
    # the as-built agreement gate: False when those limits could not be re-checked (`limit_failures` then names what
    # is missing, never a breach)
    limits_checked: bool = True
    # the flutter gate (and the flight-gust gate, Task 15): the surfaces or cases that failed, in order
    failed_cases: tuple[str, ...] = ()


def outside_range(record: FlutterRecord) -> str:
    """Which TN 4197 range an advisory panel falls outside, e.g. "panel AR 5.6 outside TN 4197's 0.5–3"."""
    ar_min, ar_max = TN4197_PANEL_AR_RANGE
    t_min, t_max = TN4197_THICKNESS_RANGE
    parts: list[str] = []
    if not ar_min <= record.panel_aspect_ratio <= ar_max:
        parts.append(f"panel AR {record.panel_aspect_ratio:.1f} outside TN 4197's {ar_min:g}–{ar_max:g}")
    if not t_min <= record.thickness_ratio <= t_max:
        parts.append(f"t/c {record.thickness_ratio * PERCENT:.1f} % outside TN 4197's {t_min * PERCENT:g}–"
                     f"{t_max * PERCENT:g} %")
    return " and ".join(parts)


def flight_gust_gate(fcs: Optional[FCSArtifacts]) -> Optional[GateResult]:
    """The SITL gust gate (Task 15): None before SITL has flown or for a record flown without the gust cases (gusts
    off, or saved before Task 14). It fails when any case failed: on safety only (user ruling 2026-12-19: bank or
    pitch outside the limits the case was judged against, or a stall still there at the end of the window), or because
    the case was not flown or not scored, which is said as such and never as a limit. Recovery times and the in-pulse
    alpha are reported by the SITL report, never here. `failed_cases`: the failed case names, in flight order, once."""
    if fcs is None or not fcs.gust_cases:
        return None
    failed = [c for c in fcs.gust_cases if not c.passed]
    if not failed:
        plants = ", ".join(dict.fromkeys(c.plant for c in fcs.gust_cases))
        return GateResult(FLIGHT_GUST_GATE, True, f"all {len(fcs.gust_cases)} gust and crosswind cases ({plants}) "
                          "stayed within their bank and pitch limits and ended unstalled")
    detail = (f"{len(failed)} of {len(fcs.gust_cases)} gust and crosswind cases failed: "
              + "; ".join(f"{c.plant} {c.case}: {_gust_case_text(c)}" for c in failed))
    return GateResult(FLIGHT_GUST_GATE, False, detail, failed_cases=tuple(dict.fromkeys(c.case for c in failed)))


def _gust_case_text(case: GustCaseResult) -> str:
    """Why one case failed: not flown or not scored (its error), else each breach against the limit it was judged
    against (the same comparisons gust_flight scored it with), with the cut-window note when there is one."""
    if case.error is not None:
        return case.error if case.error.startswith(NOT_FLOWN) else f"not scored: {case.error}"
    roll, up, down, stall = case.roll_limit_deg, case.pitch_max_deg, case.pitch_min_deg, case.stall_alpha_deg
    if roll is None or up is None or down is None or stall is None:
        return (f"failed (its limits were not recorded): bank {case.peak_bank_deg:.1f}°, pitch "
                f"{case.peak_pitch_deg:.1f}°/{case.min_pitch_deg:.1f}°" + (", stalled" if case.stalled else ""))
    breaches = [text for breached, text in (
        (case.peak_bank_deg > roll, f"bank {case.peak_bank_deg:.1f}° > {roll:g}° limit"),
        (case.peak_pitch_deg > up, f"pitch {case.peak_pitch_deg:.1f}° > {up:g}° limit"),
        (case.min_pitch_deg < down, f"pitch {case.min_pitch_deg:.1f}° < {down:g}° limit"),
        (case.stalled, f"stall still present at the end of the window (stall alpha {stall:.1f}°)"),
    ) if breached]
    text = ", ".join(breaches) or "failed with no breach recorded"
    return text if case.detail is None else f"{text} ({case.detail})"


def gust_failures(fcs: Optional[FCSArtifacts]) -> tuple[tuple[str, ...], tuple[GustCaseResult, ...]]:
    """The failed gust cases split by why: the case names that breached a limit (in flight order, once each), and the
    cases not flown or not scored (their `error`), which are never a breach."""
    if fcs is None:
        return (), ()
    failed = [c for c in fcs.gust_cases if not c.passed]
    return tuple(dict.fromkeys(c.case for c in failed if c.error is None)), tuple(c for c in failed if c.error)


def iteration_label(entry: dict) -> int | str:
    """A critic-log entry's iteration for the tables: the number, or "<n> (after the simulated flight)" for the pass
    SITL sent back, which shares its number with the design pass before the flight."""
    iteration = entry.get("iteration", "?")
    return f"{iteration} ({AFTER_FLIGHT_LABEL})" if entry.get(AFTER_FLIGHT_KEY) else iteration


def gate_status(gate: GateResult) -> GateStatus:
    """"not gated" for a gate that does not apply, else "pass" or "fail" (review M3)."""
    if not gate.gated:
        return NOT_GATED
    return "pass" if gate.passed else "fail"


def gates_as_dicts(gates: list[GateResult]) -> list[dict[str, object]]:
    return [asdict(g) | {"status": gate_status(g)} for g in gates]


def gates_with_flight_gust(gates: Sequence[Mapping[str, Any]],
                           fcs: Optional[FCSArtifacts]) -> tuple[Mapping[str, Any], ...]:
    """The gates with the flight-gust row added when the record flew the gust cases and the gates lack it: the critic
    sees SITL only on a failure, so a passing run would otherwise show no row (Task 15 concern 1). A row the critic
    recorded is kept as it is, and records without the gust cases come back unchanged."""
    gate = flight_gust_gate(fcs)
    if gate is None or any(g.get("name") == FLIGHT_GUST_GATE for g in gates):
        return tuple(gates)
    return (*gates, *gates_as_dicts([gate]))
