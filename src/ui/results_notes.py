"""The run page's note texts, Streamlit-free; `results_summary` re-exports them."""

from typing import Any, Final, Mapping

from src.ui.agent_service import AgentRunView
from src.ui.plain_labels import CHANGE_LABELS

ASSUMPTIONS_DEFAULT_TEXT: Final[str] = "Assumptions used: defaults"
ASSUMPTIONS_NOT_RECORDED_TEXT: Final[str] = "Assumptions used: not recorded"
CRITIC_NOTE_LLM: Final[str] = "the LLM proposes knob changes; "
CRITIC_NOTE_RULES: Final[str] = "bounded rule-table steps are applied and always win on failed gates."


def gate_status(gate: Mapping[str, Any]) -> str:
    """The gate's status; a gate dict saved without one is read from `passed`."""
    return gate.get("status") or ("pass" if gate.get("passed") else "fail")


def technical_line_texts(view: AgentRunView) -> list[str]:
    """The raw failure text, unescaped: the critic note, then every failed gate's detail (a legacy gate without a
    status is read from `passed`, as the verdict reads it)."""
    # the note carries every validation_errors entry, so they are filtered only when the note is shown; a failed
    # gate's detail that is not one of them (or any, with no note: a converged run whose flight test failed) is listed
    lines: list[str] = [view.non_convergence] if view.non_convergence else []
    covered: tuple[str, ...] = view.validation_errors if view.non_convergence else ()
    return lines + [str(g["detail"]) for g in view.gates
                    if gate_status(g) == "fail" and g.get("detail") and g["detail"] not in covered]


def assumptions_used_text(view: AgentRunView) -> str:
    """The run's own design assumptions that differ from the defaults (not the panel's current values)."""
    if not view.assumptions_recorded:
        return ASSUMPTIONS_NOT_RECORDED_TEXT
    changed = view.design_assumptions.non_default()
    if not changed:
        return ASSUMPTIONS_DEFAULT_TEXT
    return "Assumptions used: " + ", ".join(f"{CHANGE_LABELS.get(name, name)} {value:g} (default {default:g})"
                                            for name, (default, value) in changed.items())


def critic_note(view: AgentRunView) -> str:
    """The caption under the critic iterations."""
    return "Critic: " + (CRITIC_NOTE_LLM if view.used_llm else "") + CRITIC_NOTE_RULES
