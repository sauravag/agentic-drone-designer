"""The solver knobs of a re-run. The values the user approved on the parent (its own change set) are kept; what the
critic moved by itself starts again. The change set states every approved knob, kept or not, so the next re-run knows
them too. Kept free of Streamlit.
"""
from pathlib import Path
from typing import Final, Mapping, Optional

from src.schemas.changes import ChangeSet, KnobChanges
from src.schemas.knobs import (CD0_CORRECTION_KEY, GUST_RATING_KEY, MIN_POD_DIAMETER_KEY, OVERRIDE_DEFAULTS,
                               ROOT_THICKNESS_SCALE_KEY)
from src.ui.agent_service import STATUS_CONVERGED, AgentRunView
from src.ui.change_format import approved_knobs
from src.ui.explore_store import read_explored
from src.ui.option_guard import checked_change
from src.ui.plain_labels import CHANGE_LABELS

OPTION: Final[str] = "option"
MANUAL: Final[str] = "manual"
KEPT_NOTE: Final[str] = " Kept from this run: {knobs}."
RESET_NOTE: Final[str] = " Back to the default: {knobs}, because this proposal was checked without {them}."
RESET_KNOB: Final[str] = "{label} {default} (approved as {approved} in this run)"
RESTART_NOTE: Final[str] = " Automatic adjustments start again: {knobs}."
RESTART_KNOB: Final[str] = "{label} from {start} (this run ended at {ended})"
MOVED_BASELINE: Final[str] = "{start} ({kind}; this run ended at {ended})"
UNSTATED: Final[str] = "this run has the approved value {value}; the change must say whether it stays"
# Adjustments only the engine's rules make: (label, where they start). They are not in a change set.
RULE_KNOBS: Final[dict[str, tuple[str, str]]] = {
    CD0_CORRECTION_KEY: ("Measured drag correction (m²)", "none"),
    ROOT_THICKNESS_SCALE_KEY: ("Wing root thickness scale", f"{OVERRIDE_DEFAULTS[ROOT_THICKNESS_SCALE_KEY]:g}"),
    MIN_POD_DIAMETER_KEY: ("Minimum pod width (m)", "none"),
    GUST_RATING_KEY: ("Gust rating (m/s)", "none"),
    "reserve_fraction": ("Energy reserve", "the design assumptions"),
}


def exact(value: float) -> str:
    return f"{value:.12g}"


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


def proposal_with_knobs(view: AgentRunView, source: str, change: ChangeSet) -> ChangeSet:
    """The proposal with every approved knob stated, so that a re-run gives what the proposal promised. The closure
    options, the design chat's what-ifs and explore's ranking are checked at the default knobs, so there an approved
    knob goes back to its default; explore's kit-closed alternative was checked with the run's knobs and keeps them. A
    knob the proposal sets wins."""
    approved = approved_knobs(view)
    missing = [name for name in approved if name not in set_knobs(change)]
    if not missing:
        return change
    keeps = source == OPTION and _closed_on_the_runs_knobs(view, change)
    stated = {name: approved[name] if keeps else OVERRIDE_DEFAULTS[name] for name in missing}
    return change.model_copy(update={"knobs": change.knobs.model_copy(update=stated)})


def unstated_knobs(view: AgentRunView, change: ChangeSet) -> list[str]:
    """A problem for each approved knob the change leaves out: it would go back to its default without a word."""
    return [f"{CHANGE_LABELS[name]}: {UNSTATED.format(value=exact(value))}"
            for name, value in approved_knobs(view).items() if name not in set_knobs(change)]


def _critic_moved(view: AgentRunView, starts: Mapping[str, float]) -> dict[str, float]:
    """knob -> where the run ended, for each that ended elsewhere than it started."""
    return {name: view.sizing_overrides[name] for name, start in starts.items()
            if name in view.sizing_overrides and _rounded(view.sizing_overrides[name]) != _rounded(start)}


def moved_baselines(view: AgentRunView) -> dict[str, str]:
    """label -> the review's "This run" cell, for each knob the critic moved from where the run started."""
    starts, approved = starting_knobs(view), approved_knobs(view)
    return {CHANGE_LABELS[name]: MOVED_BASELINE.format(start=exact(starts[name]), ended=_rounded(ended),
                                                       kind="approved" if name in approved else "default")
            for name, ended in _critic_moved(view, starts).items()}


def _restarts(view: AgentRunView, new_starts: Mapping[str, float]) -> list[str]:
    knobs = [RESTART_KNOB.format(label=CHANGE_LABELS[name], start=exact(new_starts[name]), ended=_rounded(ended))
             for name, ended in _critic_moved(view, starting_knobs(view)).items()]
    rules = [RESTART_KNOB.format(label=label, start=start, ended=_rounded(view.sizing_overrides[name]))
             for name, (label, start) in RULE_KNOBS.items() if name in view.sizing_overrides
             and view.sizing_overrides[name] != OVERRIDE_DEFAULTS.get(name)]
    return [*knobs, *rules]


def knob_notes(view: AgentRunView, source: str, change: ChangeSet) -> str:
    """The caption's sentences about knobs, each only when it applies: the approved values kept, those a proposal puts
    back to the default, and the critic's adjustments that start again."""
    approved = approved_knobs(view)
    new_starts = {**starting_knobs(view), **set_knobs(change)}  # the change states every approved knob
    kept = [f"{CHANGE_LABELS[name]} {exact(value)}" for name, value in approved.items() if new_starts[name] == value]
    reset = [RESET_KNOB.format(label=CHANGE_LABELS[name], default=exact(OVERRIDE_DEFAULTS[name]), approved=exact(value))
             for name, value in approved.items()
             if source != MANUAL and new_starts[name] == OVERRIDE_DEFAULTS[name]]
    restarts = _restarts(view, new_starts)
    them = "it" if len(reset) == 1 else "them"
    return "".join((KEPT_NOTE.format(knobs=", ".join(kept)) if kept else "",
                    RESET_NOTE.format(knobs=", ".join(reset), them=them) if reset else "",
                    RESTART_NOTE.format(knobs=", ".join(restarts)) if restarts else ""))
