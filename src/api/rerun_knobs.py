"""The solver knobs of a re-run. The values the user approved on the parent (its own change set) are kept; what the
critic moved by itself starts again. The change set states every approved knob, kept or not, so the next re-run knows
them too. Kept free of Streamlit.
"""
from pathlib import Path
from typing import Final, Mapping, Optional

from src.schemas.changes import ChangeSet, KnobChanges
from src.schemas.knobs import (ALL_SERIES_COUNTS_KEY, BATTERY_CLASS_KG_KEY, CD0_CORRECTION_KEY, GUST_RATING_KEY,
                               MIN_POD_DIAMETER_KEY, OVERRIDE_DEFAULTS, ROOT_THICKNESS_SCALE_KEY, TAIL_ARM_CHORDS_KEY)
from src.ui.agent_service import STATUS_CONVERGED, AgentRunView
from src.ui.change_format import approved_knobs
from src.ui.explore_store import read_explored
from src.ui.number_text import exact_text
from src.ui.option_guard import checked_change
from src.ui.plain_labels import CHANGE_LABELS

OPTION: Final[str] = "option"
MANUAL: Final[str] = "manual"
KEPT_NOTE: Final[str] = " Kept from the original: {knobs}."
RESET_NOTE: Final[str] = " Back to the default: {knobs}{reason}."
RESET_REASON: Final[str] = ", because this proposal was checked without {them}"
RESET_KNOB: Final[str] = "{label} {default} (approved as {approved} in the original)"
RESTART_NOTE: Final[str] = " Automatic adjustments start again: {knobs}."
RESTART_KNOB: Final[str] = "{label} from {start} (the original ended at {ended})"
RESTART_KNOB_SAME: Final[str] = "{label} from {start}"  # the new run starts where this one ended
MOVED_BASELINE: Final[str] = "{start} ({kind}; this run ended at {ended})"
UNSTATED: Final[str] = ("this is not the reviewed change, because it leaves out this run's approved value ({value}). "
                        "Review the change again, then re-run")
# Adjustments only the engine's rules make: (label, where they start). They are not in a change set.
RULE_KNOBS: Final[dict[str, tuple[str, str]]] = {
    CD0_CORRECTION_KEY: ("Measured drag correction (m²)", "none"),
    ROOT_THICKNESS_SCALE_KEY: ("Wing root thickness scale", f"{OVERRIDE_DEFAULTS[ROOT_THICKNESS_SCALE_KEY]:g}"),
    MIN_POD_DIAMETER_KEY: ("Minimum pod width (m)", "none"),
    GUST_RATING_KEY: ("Gust rating (m/s)", "none"),
    TAIL_ARM_CHORDS_KEY: ("Tail arm (wing chords)", f"{OVERRIDE_DEFAULTS[TAIL_ARM_CHORDS_KEY]:g}"),
    "reserve_fraction": ("Energy reserve", "the design assumptions"),
    ALL_SERIES_COUNTS_KEY: ("Every battery series count offered (1: yes)", "0"),
    BATTERY_CLASS_KG_KEY: ("Battery class held at this take-off weight (kg)", "none"),
}


def _rounded(value: float) -> str:
    """Where the critic ended: a computed figure (10.434783), shown to four digits."""
    return f"{value:.4g}"


def set_knobs(change: ChangeSet) -> dict[str, float]:
    return change.knobs.model_dump(exclude_none=True)


def starting_knobs(view: AgentRunView) -> dict[str, float]:
    """What each knob of a change set was when the run started: the approved value, else the default."""
    return {**{name: OVERRIDE_DEFAULTS[name] for name in KnobChanges.model_fields}, **approved_knobs(view)}


def _closed_on_the_runs_knobs(view: AgentRunView, change: ChangeSet) -> bool:
    """Whether `change` is the alternative explore closed on its kit with the run's own knobs."""
    if view.status != STATUS_CONVERGED or view.out_dir is None:
        return False
    return any(option.get("kit_closed") is True and checked_change(option) == change
               for option in read_explored(Path(view.out_dir)) or ())


def _checked_without(view: AgentRunView, source: str, proposal: ChangeSet) -> frozenset[str]:
    """The approved knobs `proposal` was checked without. The closure options, the design chat's what-ifs and explore's
    ranking are checked at the default knobs; explore's kit-closed alternative was checked with the run's knobs. A knob
    the proposal sets itself is part of what was checked."""
    missing = frozenset(name for name in approved_knobs(view) if name not in set_knobs(proposal))
    if missing and source == OPTION and _closed_on_the_runs_knobs(view, proposal):
        return frozenset()
    return missing


def proposal_with_knobs(view: AgentRunView, source: str, proposal: ChangeSet) -> ChangeSet:
    """The proposal with every approved knob stated, so that a re-run gives what the proposal promised: one it was
    checked without goes back to its default, the others are kept. A knob the proposal sets wins."""
    return _stating_knobs(view, proposal, _checked_without(view, source, proposal))


def _stating_knobs(view: AgentRunView, proposal: ChangeSet, without: frozenset[str]) -> ChangeSet:
    stated = {name: OVERRIDE_DEFAULTS[name] if name in without else value
              for name, value in approved_knobs(view).items() if name not in set_knobs(proposal)}
    return proposal.model_copy(update={"knobs": proposal.knobs.model_copy(update=stated)}) if stated else proposal


def proposals_as_drafted(view: AgentRunView, source: str, proposal: ChangeSet) -> tuple[ChangeSet, ...]:
    """Every form in which the page may have been given `proposal`, today's first. Exploring again can change which
    alternative is closed on the kit, and so whether an alternative keeps the approved knobs; a sheet drafted before
    that still shows the other form. The two cannot be told apart, so either counts as what was proposed."""
    today = proposal_with_knobs(view, source, proposal)
    if source != OPTION or view.status != STATUS_CONVERGED:
        return (today,)
    forms = (_stating_knobs(view, proposal, without) for without in (frozenset(), frozenset(approved_knobs(view))))
    return (today, *(form for form in forms if form != today))


def unstated_knobs(view: AgentRunView, change: ChangeSet) -> list[str]:
    """A problem for each approved knob the change leaves out: it would go back to its default without a word."""
    return [f"{CHANGE_LABELS[name]}: {UNSTATED.format(value=exact_text(value))}"
            for name, value in approved_knobs(view).items() if name not in set_knobs(change)]


def _critic_moved(view: AgentRunView, starts: Mapping[str, float]) -> dict[str, float]:
    """knob -> where the run ended, for each that ended elsewhere than it started."""
    return {name: view.sizing_overrides[name] for name, start in starts.items()
            if name in view.sizing_overrides and _rounded(view.sizing_overrides[name]) != _rounded(start)}


def moved_baselines(view: AgentRunView) -> dict[str, str]:
    """label -> the review's "This run" cell, for each knob the critic moved from where the run started."""
    starts, approved = starting_knobs(view), approved_knobs(view)
    return {CHANGE_LABELS[name]: MOVED_BASELINE.format(start=exact_text(starts[name]), ended=_rounded(ended),
                                                       kind="approved" if name in approved else "default")
            for name, ended in _critic_moved(view, starts).items()}


def _restarts(view: AgentRunView, new_starts: Mapping[str, float]) -> list[str]:
    knobs = [(RESTART_KNOB_SAME if _rounded(new_starts[name]) == _rounded(ended) else RESTART_KNOB).format(
                 label=CHANGE_LABELS[name], start=exact_text(new_starts[name]), ended=_rounded(ended))
             for name, ended in _critic_moved(view, starting_knobs(view)).items()]
    rules = [RESTART_KNOB.format(label=label, start=start, ended=_rounded(view.sizing_overrides[name]))
             for name, (label, start) in RULE_KNOBS.items() if name in view.sizing_overrides
             and view.sizing_overrides[name] != OVERRIDE_DEFAULTS.get(name)]
    return [*knobs, *rules]


def _reset_notes(view: AgentRunView, proposal: ChangeSet, source: str, new_starts: Mapping[str, float]) -> list[str]:
    """A sentence for the approved knobs that go back to the default: one without a reason for those the proposal or
    the user set there, one with it for those the proposal was checked without."""
    without = _checked_without(view, source, proposal)
    reset = {name: RESET_KNOB.format(label=CHANGE_LABELS[name], default=exact_text(OVERRIDE_DEFAULTS[name]),
                                     approved=exact_text(value))
             for name, value in approved_knobs(view).items() if new_starts[name] == OVERRIDE_DEFAULTS[name]}
    chosen = [text for name, text in reset.items() if name not in without]
    unchecked = [text for name, text in reset.items() if name in without]
    reason = RESET_REASON.format(them="it" if len(unchecked) == 1 else "them")
    return [RESET_NOTE.format(knobs=", ".join(knobs), reason=words)
            for knobs, words in ((chosen, ""), (unchecked, reason)) if knobs]


def knob_notes(view: AgentRunView, source: str, proposal: Optional[ChangeSet], change: ChangeSet) -> str:
    """The caption's sentences about knobs, each only when it applies: the approved values kept, those that go back to
    the default in the review of a `proposal` (None for the user's own edit, whose rows say it), and the critic's
    adjustments that start again."""
    new_starts = {**starting_knobs(view), **set_knobs(change)}  # the change states every approved knob
    kept = [f"{CHANGE_LABELS[name]} {exact_text(value)}" for name, value in approved_knobs(view).items()
            if new_starts[name] == value]
    resets = [] if proposal is None else _reset_notes(view, proposal, source, new_starts)
    restarts = _restarts(view, new_starts)
    return "".join((KEPT_NOTE.format(knobs=", ".join(kept)) if kept else "", *resets,
                    RESTART_NOTE.format(knobs=", ".join(restarts)) if restarts else ""))
