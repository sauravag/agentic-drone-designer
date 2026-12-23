"""The display card of each stage file a run writes, for the Designing moment's `stage` events.

Every figure on a card is a display string from an existing presenter or a source constant; nothing is computed or
invented here (spec Goal 5). `stage_card` never raises: a file without a card, or one that is missing, unreadable or
invalid, gives None.
"""
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Final, Literal, Mapping, Optional

from src.agent.critic_text import AFTER_FLIGHT_KEY, AFTER_FLIGHT_LABEL
from src.api.tables import cell_text
from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.fabrication import FabricationSettings
from src.schemas.state import AeroStabilityOutput, CADArtifacts, SizingOutput
from src.schemas.kit_readiness import NOT_READY_LABEL, kit_fault
from src.tools.flight_control.runtime import (MAX_OVERSHOOT, MAX_SETTLING_S, MAX_STEADY_STATE_ERROR,
                                              MAX_TRANSITION_ALT_LOSS_M)
from src.ui.cost_presenters import AIR_TOTAL_LABEL, COST_COLUMN, SUMMARY_ITEM, cost_summary_rows
from src.ui.presenters import aero_rows, bom_rows, cad_rows, format_measure, gate_rows, sizing_summary
from src.ui.progress import StepId
from src.ui.run_folder import CAD_PATH_FIELDS, load_stage, read_json

logger = logging.getLogger(__name__)

CardTone = Literal["ok", "fail", "info"]

SIZING_CARD_LABELS: Final = ("MTOW", "Wingspan", "Wing area", "Battery mass", "Fuel mass", "Cruise power",
                             "Stall speed (SL)")
AERO_CARD_SYMBOLS: Final = ("L/D", "CD0", "Cmα", "Cnβ", "X_np")
PARTS_TOTAL_LABEL: Final[str] = "Total"  # the presenter's closing bom_rows row, which is not a part
HARDWARE_MASS_LABEL: Final[str] = "Hardware mass"


@dataclass(frozen=True)
class StageCard:
    stage: StepId
    title: str
    tone: CardTone
    headline: str
    lines: tuple[tuple[str, str], ...]
    notes: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        return {"stage": self.stage, "title": self.title, "tone": self.tone, "headline": self.headline,
                "lines": [{"label": label, "value": value} for label, value in self.lines],
                "notes": list(self.notes)}


# ------------------------------------------------------------- model-backed cards ---
def _sizing_card(run_dir: Path) -> Optional[StageCard]:
    sizing = load_stage(run_dir, "sizing.json", SizingOutput)
    if sizing is None:
        return None
    summary = dict(sizing_summary(sizing))
    lines = tuple((label, summary[label]) for label in SIZING_CARD_LABELS if label in summary)
    return StageCard("size", "Sizing", "info", f"MTOW {summary['MTOW']}, wingspan {summary['Wingspan']}", lines)


def _parts_card(run_dir: Path) -> Optional[StageCard]:
    bom = load_stage(run_dir, "bom.json", SelectedBOM)
    if bom is None:
        return None
    rows = bom_rows(bom)
    total = next(row for row in rows if row["Part"] == PARTS_TOTAL_LABEL)
    parts = tuple((cell_text(row["Part"]), cell_text(row["Item"])) for row in rows if row["Part"] != PARTS_TOTAL_LABEL)
    mass = f"{cell_text(total['Mass (kg)'])} kg"
    return StageCard("parts", "Parts", "info", f"{len(parts)} parts, {mass} of hardware",
                     (*parts, (HARDWARE_MASS_LABEL, mass)))


def _aero_card(run_dir: Path) -> Optional[StageCard]:
    aero = load_stage(run_dir, "aero.json", AeroStabilityOutput)
    if aero is None:
        return None
    by_symbol = {row["Symbol"]: row for row in aero_rows(aero)}
    lines = tuple((f"{by_symbol[s]['Quantity']} ({s})", f"{by_symbol[s]['Value']} {by_symbol[s]['Unit']}".strip())
                  for s in AERO_CARD_SYMBOLS)
    return StageCard("aero_cad", "Aerodynamics (VSPAERO)", "info", f"Cruise L/D {by_symbol['L/D']['Value']}", lines)


def _cad_card(run_dir: Path) -> Optional[StageCard]:
    cad = load_stage(run_dir, "cad.json", CADArtifacts, CAD_PATH_FIELDS)
    if cad is None:
        return None
    rows = cad_rows(cad, load_stage(run_dir, "fabrication.json", FabricationSettings))
    values = dict(rows)
    headline = f"Static margin {values['Static margin']}, as-built mass {values['As-built mass']}"
    if kit_fault(cad) is not None:
        return StageCard("aero_cad", "3D model and kit", "fail", f"{NOT_READY_LABEL}. {headline}", tuple(rows))
    return StageCard("aero_cad", "3D model and kit", "info", headline, tuple(rows))


def _cost_card(run_dir: Path) -> Optional[StageCard]:
    cost = load_stage(run_dir, "cost.json", CostEstimate)
    if cost is None:
        return None
    rows = cost_summary_rows(cost)
    total = next(row[COST_COLUMN] for row in rows if row[SUMMARY_ITEM] == AIR_TOTAL_LABEL)
    return StageCard("report", "Parts cost", "info", f"{AIR_TOTAL_LABEL}: {total}",
                     tuple((row[SUMMARY_ITEM], row[COST_COLUMN]) for row in rows))


# ------------------------------------------------------------- design check ---
def _check_headline(failed: list[str], gate_count: int) -> str:
    """Failures counted against the gates actually listed; without a usable gate list there is no "of n"."""
    if not failed:
        return "Every check passed"
    names = ", ".join(failed)
    if gate_count < len(failed):
        return f"{len(failed)} {'check' if len(failed) == 1 else 'checks'} failed: {names}"
    return f"{len(failed)} of {gate_count} checks failed: {names}"


def _check_card(entry: Mapping[str, Any], title: str) -> StageCard:
    """The card of one `critic_log.json` entry under `title`."""
    gates = gate_rows(entry.get("gates") or [])
    failed = [str(name) for name in entry.get("failed") or []]
    headline = _check_headline(failed, len(gates))
    lines = tuple((row["Gate"], f"{row['Status']}: {row['Detail']}" if row["Detail"] else row["Status"])
                  for row in gates)
    summary = entry.get("summary")
    notes = (*(str(change) for change in entry.get("changes") or []), *((str(summary),) if summary else ()))
    return StageCard("check", title, "fail" if failed else "ok", headline, lines, notes)


def _check_title(entry: Mapping[str, Any], number: int) -> str:
    """"Design check <n>", and for the pass SITL sent back "(after the simulated flight)" (Phase 4 carry M2): it shares
    its iteration number with the pass before the flight (`critic_text.iteration_label`)."""
    return f"Design check {number}" + (f" ({AFTER_FLIGHT_LABEL})" if entry.get(AFTER_FLIGHT_KEY) else "")


def _critic_card(run_dir: Path) -> Optional[StageCard]:
    """The live card: the last pass, numbered by its position in the log as the history numbers it (a later pass can
    share an iteration number); None when the log's last entry is missing or not an object."""
    log = read_json(run_dir / "critic_log.json")
    if not isinstance(log, list) or not log or not isinstance(log[-1], dict):
        logger.warning("critic_log.json in %s has no entries; no card", run_dir)
        return None
    return _check_card(log[-1], _check_title(log[-1], len(log)))  # numbered as `critic_pass_cards` numbers it


def critic_pass_cards(run_dir: Path) -> list[StageCard]:
    """One card per `critic_log.json` entry, numbered by position in the log (a later pass can share an iteration number).

    A non-object entry is skipped with a warning; a missing or malformed log gives no cards."""
    log = read_json(run_dir / "critic_log.json")
    if not isinstance(log, list):
        return []
    cards: list[StageCard] = []
    for position, entry in enumerate(log, start=1):
        if not isinstance(entry, dict):
            logger.warning("critic_log.json in %s: entry %d is not an object; skipped", run_dir, position)
            continue
        try:
            cards.append(_check_card(entry, _check_title(entry, position)))
        except Exception:  # one malformed entry costs its own card only
            logger.warning("critic_log.json in %s: entry %d is malformed; skipped", run_dir, position, exc_info=True)
    return cards


# ------------------------------------------------------------- simulated flight test ---
def _limits(report: Mapping[str, Any]) -> dict[str, float]:
    found = report.get("thresholds")
    found = found if isinstance(found, Mapping) else {}
    return {"max_overshoot": found.get("max_overshoot", MAX_OVERSHOOT),
            "max_settling_s": found.get("max_settling_s", MAX_SETTLING_S),
            "max_steady_state_error": found.get("max_steady_state_error", MAX_STEADY_STATE_ERROR),
            "max_transition_alt_loss_m": found.get("max_transition_alt_loss_m", MAX_TRANSITION_ALT_LOSS_M)}


def _misses(attempt: Mapping[str, Any], limits: Mapping[str, float]) -> list[str]:
    """The checks at or over their limit, in the stated order; an axis that was not flown is skipped."""
    checks: list[tuple[str, Optional[float], float, str]] = []  # (name, value, limit, unit)
    for axis in ("roll", "pitch"):
        step = attempt.get(axis)
        if isinstance(step, Mapping):
            checks += [(f"{axis} overshoot", step.get("overshoot"), limits["max_overshoot"], "%"),
                       (f"{axis} settling time", step.get("settling_s"), limits["max_settling_s"], "s"),
                       (f"{axis} steady offset", step.get("steady_state_error"),
                        limits["max_steady_state_error"], "%")]
    checks.append(("transition altitude loss", attempt.get("transition_alt_loss_m"),
                   limits["max_transition_alt_loss_m"], "m"))
    steps = [f"{name} {format_measure(value, unit)} (limit < {format_measure(limit, unit)})"
             for name, value, limit, unit in checks if value is not None and value >= limit]
    return steps + _gust_misses(attempt)


def _gust_misses(attempt: Mapping[str, Any]) -> list[str]:
    """The gust cases an attempt failed (gust-flutter: `AttemptResult.gust`, gated on safety only), with the reason the
    score records; a case that held is not a miss, and an attempt flown without the gust leg has none."""
    misses: list[str] = []
    for score in attempt.get("gust") or []:
        if not isinstance(score, Mapping) or score.get("passed"):
            continue
        name = f"gust case {score.get('case', '?')}"
        if score.get("error"):
            misses.append(f"{name}: not flown ({score['error']})")
            continue
        reasons = ((["bank or pitch outside the flown limits"] if score.get("attitude_limit_exceeded") else [])
                   + (["stalled at the end of its window"] if score.get("stalled") else []))
        misses.append(f"{name}: {' and '.join(reasons) or 'failed'}")
    return misses


def _attempt_text(attempt: Mapping[str, Any], limits: Mapping[str, float]) -> str:
    gain = f"rate gains ×{attempt.get('gain_scale', 0.0):.3f}"
    if attempt.get("passed"):
        return f"{gain}: passed"
    if attempt.get("error"):
        return f"{gain}: did not fly ({attempt['error']})"
    misses = _misses(attempt, limits)
    return f"{gain}: missed {'; '.join(misses) if misses else 'the limits'}"


def sitl_attempt_lines(report: Mapping[str, Any]) -> list[tuple[str, str]]:
    """One ("Attempt <i>", text) per attempt of a `sitl_report.json`, with the limit each miss was over."""
    limits = _limits(report)
    return [(f"Attempt {index}", _attempt_text(attempt, limits))
            for index, attempt in enumerate(report.get("attempts") or [], start=1)]


def _flight_card(run_dir: Path) -> Optional[StageCard]:
    report = read_json(run_dir / "sitl_report.json")
    if not isinstance(report, dict):
        return None
    attempts = report.get("attempts") or []
    passed = bool(report.get("passed"))
    if not attempts:
        headline = "No flight attempts were recorded"
    elif passed:
        first = next((i for i, a in enumerate(attempts, start=1) if a.get("passed")), None)
        headline = ("Report says passed, but no attempt passed" if first is None
                    else f"Passed on attempt {first} of {len(attempts)}")
        passed = first is not None  # a contradictory report is not shown as a pass
    else:
        headline = ("Missed the limits on its only attempt" if len(attempts) == 1
                    else f"Missed the limits on all {len(attempts)} attempts")
    return StageCard("flight", "Simulated flight test", "ok" if passed else "fail", headline,
                     tuple(sitl_attempt_lines(report)))


CARD_BUILDERS: Final[Mapping[str, Callable[[Path], Optional[StageCard]]]] = {
    "sizing.json": _sizing_card, "bom.json": _parts_card, "aero.json": _aero_card, "cad.json": _cad_card,
    "critic_log.json": _critic_card, "sitl_report.json": _flight_card, "cost.json": _cost_card}


def stage_card(run_dir: Path, name: str) -> Optional[StageCard]:
    """The card for stage file `name`, or None (no card for that file, or it is missing, unreadable or invalid)."""
    builder = CARD_BUILDERS.get(name)
    if builder is None:
        return None
    try:
        return builder(run_dir)
    except Exception:  # a card is decoration: whatever is wrong with the file, the run goes on
        logger.exception("could not build the card for %s in %s", name, run_dir)
        return None


RESULT_STAGE_FILES: Final[tuple[str, ...]] = ("sizing.json", "bom.json", "aero.json", "cad.json")


def results_stage_cards(run_dir: Path) -> list[StageCard]:
    """Every card of a finished run in pipeline order: the stage files, one card per critic pass, the simulated
    flight test, then the parts cost. A card that cannot be built is left out; this never raises."""
    cards = [card for name in RESULT_STAGE_FILES if (card := stage_card(run_dir, name)) is not None]
    try:
        cards.extend(critic_pass_cards(run_dir))
    except Exception:  # the same rule as `stage_card`: a card is decoration
        logger.exception("could not build the critic cards in %s", run_dir)
    cards.extend(card for name in ("sitl_report.json", "cost.json") if (card := stage_card(run_dir, name)) is not None)
    return cards
