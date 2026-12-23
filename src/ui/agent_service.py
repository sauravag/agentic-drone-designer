"""Web form <-> design agent (M6). Builds the AgentContext, runs the LangGraph critic loop, and flattens the
final DesignState into an immutable view for app.py. Kept free of Streamlit so it is unit-testable.

An LLM is optional: a natural-language request needs one (parser), while structured form input runs the
same loop with the rule-table critic and a template narrative when no API key is configured. The provider
and model come only from the environment (.env) via src/agent/providers.py; the form cannot change them.
"""

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Final, Literal, Mapping, Optional, Sequence

from src import pipeline
from src.agent.critic_text import gates_with_flight_gust, iteration_label
from src.agent.graph import run_agent
from src.agent import providers
from src.agent.design_chat import ChatContext, ChatMessage, answer
from src.agent.evaluator import evaluate_as_run
from src.agent.explorer import ExploreOption, RunBasis, explore_improvement
from src.agent.report import inline
from src.agent.llm import StructuredLLM
from src.agent.nodes import (MAX_ITERATIONS, AgentContext, ArtifactCallback, non_convergence_note, pinned_requirements,
                             run_status, run_warnings)
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.changes import ChangeSet, apply_changes
from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings, changed_fields
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import AeroStabilityOutput, CADArtifacts, DesignState, FCSArtifacts, RunLineage, SizingOutput

STATUS_CONVERGED: Final[str] = "converged"
STATUS_CLARIFY: Final[str] = "clarification"
STATUS_ERROR: Final[str] = "error"
CHAT_KNOBS_MODE: Final[str] = "airframe"  # knob changes are allowed only after an airframe failure (spec 6.1)
# The design chat's request limits. The SDK defaults (a 600 s timeout, 2 retries) let a hung provider hold the run's
# chat gate and a side-pool worker (shared with /parse) for about 30 minutes; a chat round is far shorter. Design runs
# and /parse keep the defaults. A timeout is an LLMError, which the chat shows in LLM_FAILURE's words (a 502 on the web).
CHAT_TIMEOUT_S: Final[float] = 120.0
CHAT_MAX_RETRIES: Final[int] = 1
NO_LLM_TEMPLATE: Final[str] = ("Designing from a description needs an LLM: {problem} (in .env for Docker Compose, "
                               "or in your shell on the host), or fill in the mission fields by hand instead.")


@dataclass(frozen=True)
class AgentRunView:
    status: str  # converged | not_converged | converged_sitl_failed | clarification | error
    message: Optional[str] = None  # the clarification question or the error
    run_id: Optional[str] = None
    out_dir: Optional[Path] = None
    requirements: Optional[OperationalRequirements] = None
    sizing: Optional[SizingOutput] = None
    bom: Optional[SelectedBOM] = None
    aero: Optional[AeroStabilityOutput] = None
    cad: Optional[CADArtifacts] = None
    fcs: Optional[FCSArtifacts] = None
    iterations: int = 0
    warnings: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    gates: tuple[dict[str, Any], ...] = ()
    critic_log: tuple[dict[str, Any], ...] = ()
    report_path: Optional[Path] = None
    used_llm: bool = False
    design_assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS
    # False when a reopened run has no readable assumptions.json: `design_assumptions` is then the default, not the run's
    assumptions_recorded: bool = True
    fabrication: FabricationSettings = DEFAULT_FABRICATION
    # False when a reopened run has no readable fabrication.json, so `fabrication` is the default, not what it recorded
    fabrication_recorded: bool = True
    explorer_mode: str = "none"
    options: tuple[dict[str, Any], ...] = ()
    options_explanation: Optional[str] = None
    explorer_note: Optional[str] = None  # why a failed design gets no closure options (it closes unchanged)
    lineage: Optional[RunLineage] = None
    cost: Optional[CostEstimate] = None  # the run's cost.json snapshot; None for a design saved before costs
    sizing_overrides: Mapping[str, float] = field(default_factory=dict)  # the critic knobs the run was sized with
    propulsion_pinned: Optional[str] = None  # the "auto" run's powertrain, once pinned
    # {"aero_cad", "sitl"}: the stages the run was asked to do; None when unknown (a design saved before this)
    run_stages: Optional[Mapping[str, bool]] = None
    non_convergence: Optional[str] = None  # the critic's raw "did not pass every gate" note; shown as technical detail
    validation_errors: tuple[str, ...] = ()  # the failed gates' details the note was built from

    @property
    def has_design(self) -> bool:
        return self.status not in (STATUS_CLARIFY, STATUS_ERROR)


def llm_problem() -> Optional[str]:
    """Why designing from a description is unavailable, or None when an LLM is configured.
    Only checks that a key is present; the key itself is read by the provider SDK, never shown."""
    problem: Optional[str] = providers.config_problem()
    return None if problem is None else NO_LLM_TEMPLATE.format(problem=problem)


def llm_configured() -> bool:
    return llm_problem() is None


def llm_label() -> str:
    """`provider · model` for the form; raises providers.LLMConfigError on a bad setting."""
    return providers.describe()


def make_llm() -> Optional[StructuredLLM]:
    """The LLM configured in the environment, or None when no key is set.
    Raises providers.LLMConfigError for an invalid provider or model id."""
    return providers.make_llm() if llm_configured() else None


def _optional_path(value: Optional[str]) -> Optional[Path]:
    return Path(value) if value else None


def to_view(state: DesignState, used_llm: bool) -> AgentRunView:
    if state.get("fatal_error"):
        return AgentRunView(STATUS_ERROR, state["fatal_error"], run_id=state.get("run_id"), used_llm=used_llm)
    if state.get("clarification_needed"):
        return AgentRunView(STATUS_CLARIFY, state["clarification_needed"], used_llm=used_llm)
    return AgentRunView(
        status=run_status(state), run_id=state.get("run_id"), out_dir=_optional_path(state.get("out_dir")),
        requirements=state.get("requirements"), sizing=state.get("sizing_results"), bom=state.get("selected_bom"),
        aero=state.get("aero_stability"), cad=state.get("cad_artifacts"), fcs=state.get("fcs_artifacts"),
        iterations=state.get("iteration_count", 0), warnings=tuple(run_warnings(state, include_non_convergence=False)),
        non_convergence=non_convergence_note(state), validation_errors=tuple(state.get("validation_errors", [])),
        assumptions=tuple(state.get("assumptions", [])),
        gates=gates_with_flight_gust(state.get("gate_results", []), state.get("fcs_artifacts")),
        critic_log=tuple(state.get("critic_log", [])), report_path=_optional_path(state.get("final_report_path")),
        used_llm=used_llm, design_assumptions=state.get("design_assumptions") or DEFAULT_ASSUMPTIONS,
        explorer_mode=state.get("explorer_mode", "none"), options=tuple(state.get("explore_options", [])),
        options_explanation=state.get("options_explanation"), explorer_note=state.get("explorer_note"),
        lineage=state.get("lineage"), fabrication=state.get("fabrication") or DEFAULT_FABRICATION,
        cost=state.get("cost_estimate"), sizing_overrides=dict(state.get("sizing_overrides") or {}),
        propulsion_pinned=state.get("propulsion_pinned"),
    )


NO_CHANGE: Final[str] = "'{label}' does not change anything in this design"


class NoChangeError(ValueError):
    """A re-run was requested that alters nothing: neither the change nor the kit settings differ from the run."""


def _run_agent(ctx_args: dict[str, Any], prompt: str, requirements: Optional[OperationalRequirements],
               sizing_overrides: Optional[dict[str, float]], design_assumptions: Optional[DesignAssumptions],
               lineage: Optional[RunLineage], llm: Optional[StructuredLLM],
               fabrication: Optional[FabricationSettings] = None,
               parse_notes: Sequence[str] = ()) -> AgentRunView:
    ctx = AgentContext(llm=llm, **ctx_args)
    view = to_view(run_agent(ctx, prompt, requirements, sizing_overrides, design_assumptions, lineage, fabrication,
                             parse_notes),
                   used_llm=llm is not None)
    return replace(view, run_stages={"aero_cad": ctx.with_aero_cad, "sitl": ctx.with_sitl})


def _context_args(outputs_root: Path, db_path: Path, with_aero_cad: Optional[bool], with_sitl: Optional[bool],
                  progress: Callable[[str], None], max_iterations: int,
                  on_artifact: Optional[ArtifactCallback] = None) -> dict[str, Any]:
    stages: dict[str, bool] = pipeline.resolve_stages(with_aero_cad, with_sitl)
    return {"outputs_root": outputs_root, "db_path": db_path, "with_aero_cad": stages["aero_cad"],
            "with_sitl": stages["sitl"], "max_iterations": max_iterations, "progress": progress,
            "on_artifact": on_artifact}


def run(outputs_root: Path, db_path: Path, with_aero_cad: Optional[bool], with_sitl: Optional[bool],
        progress: Callable[[str], None], prompt: str = "", requirements: Optional[OperationalRequirements] = None,
        max_iterations: int = MAX_ITERATIONS,
        design_assumptions: Optional[DesignAssumptions] = None,
        fabrication: Optional[FabricationSettings] = None,
        parse_notes: Sequence[str] = (), on_artifact: Optional[ArtifactCallback] = None) -> AgentRunView:
    """Run the agent on a description (`prompt`) or on validated form input (`requirements`), with the
    designer's `design_assumptions` and validated laser-cut `fabrication` settings (defaults when omitted).
    Raises pipeline.PipelineError when a requested stage's toolchain is missing and
    providers.LLMConfigError for an invalid provider or model setting."""
    if bool(prompt.strip()) == (requirements is not None):
        raise ValueError("give either a description or structured requirements")
    if parse_notes and requirements is None:
        raise ValueError("parse notes go with structured requirements")
    args = _context_args(outputs_root, db_path, with_aero_cad, with_sitl, progress, max_iterations, on_artifact)
    llm: Optional[StructuredLLM] = make_llm()
    if requirements is None and llm is None:
        return AgentRunView(STATUS_ERROR, llm_problem())
    return _run_agent(args, prompt.strip(), requirements, None, design_assumptions, None, llm, fabrication,
                      parse_notes)


def rerun(view: AgentRunView, change: ChangeSet, source: Literal["option", "chat", "manual"], outputs_root: Path,
          db_path: Path, with_aero_cad: Optional[bool], with_sitl: Optional[bool],
          progress: Callable[[str], None], max_iterations: int = MAX_ITERATIONS,
          fabrication: Optional[FabricationSettings] = None,
          on_artifact: Optional[ArtifactCallback] = None,
          parent_knobs: Optional[Mapping[str, float]] = None) -> AgentRunView:
    """Apply `change` to the view's design and run the structured path again, linked to the parent run.

    The run uses `fabrication` (the parent's when omitted; Streamlit always passes the parent's), and the lineage
    records which kit settings differ from the parent's. The critic starts from default knobs (the change's knobs, if
    any, are the only overrides). `on_artifact` hears of each file the new run writes, as `run`'s does. Raises
    NoChangeError when neither the inputs nor the kit settings would differ (a knob is compared with `parent_knobs`,
    else with its default; nothing is taken from them), ValueError for a view without
    requirements, pydantic ValidationError / ValueError for out-of-bounds values, and pipeline.PipelineError for a
    missing toolchain."""
    if view.requirements is None or view.run_id is None:
        raise ValueError("this run has no requirements to change")
    settings = view.fabrication if fabrication is None else fabrication
    kit_changes = changed_fields(view.fabrication, settings)
    if not kit_changes and not change.describe(view.requirements, view.design_assumptions, parent_knobs):
        raise NoChangeError(NO_CHANGE.format(label=inline(change.label)))
    req, assumptions, knobs = apply_changes(view.requirements, view.design_assumptions, change)
    args = _context_args(outputs_root, db_path, with_aero_cad, with_sitl, progress, max_iterations, on_artifact)
    lineage = RunLineage(parent_run_id=view.run_id, change_set=change, change_source=source,
                         fabrication_changes=kit_changes)
    return _run_agent(args, "", req, knobs, assumptions, lineage, make_llm(), settings)


def explore(view: AgentRunView, db_path: Path) -> tuple[ExploreOption, ...]:
    """On-demand improvement mode: what shrinks a converged design the most per stated step."""
    if view.status != STATUS_CONVERGED or view.requirements is None or view.sizing is None:
        raise ValueError("improvement options need a converged design with sizing results")
    req = pinned_requirements(view.requirements, view.propulsion_pinned)  # a correction holds only on its powertrain
    closed_mtow = _host_closed_mtow_kg(view, req, view.sizing, db_path)
    basis = RunBasis(view.sizing_overrides, closed_mtow)
    return tuple(explore_improvement(req, view.design_assumptions, db_path, view.fabrication,
                                     run_basis=basis))


def _host_closed_mtow_kg(view: AgentRunView, req: OperationalRequirements, sizing: SizingOutput,
                         db_path: Path) -> Optional[float]:
    """The run's MTOW on the host kit/mass closure (its knobs, reserves and kit settings), the basis the chosen option
    is closed on (K-59). The run's sizing is that closure unless a CAD re-run was attempted (final review M6): a kept
    re-run re-sized on the CAD ledger, so the host closure is evaluated again (cached in this process)."""
    if view.cad is None or view.cad.cad_reruns == 0:
        return sizing.mtow_kg
    return evaluate_as_run(req, view.design_assumptions, view.sizing_overrides, view.fabrication, db_path).mtow_kg


def _texts(value: object) -> list[str]:
    """The strings in a list read from critic_log.json; anything else in a damaged file is left out."""
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _critic_line(entry: dict[str, Any]) -> str:
    """One critic pass for the chat briefing: iteration, failed gates, knob changes."""
    failed = ", ".join(_texts(entry.get("failed"))) or "none"
    changes = "; ".join(_texts(entry.get("changes"))) or "none"
    return f"iteration {iteration_label(entry)}: failed {failed}; changes {changes}"


def failed_gates(gates: Sequence[Mapping[str, Any]]) -> list[tuple[str, str]]:
    """(name, detail) of each gate the run failed; a gate with no recorded result, or without a string name (a
    malformed critic_log.json), is not listed; a missing detail reads as empty."""
    return [(g["name"], str(g.get("detail", ""))) for g in gates
            if g.get("passed") is False and isinstance(g.get("name"), str)]


def chat(view: AgentRunView, history: tuple[ChatMessage, ...], message: str, db_path: Path) -> ChatMessage:
    """The design assistant's answer to `message`, with its what-ifs checked by the solver.

    Raises ValueError for a view without requirements or when no LLM is configured, providers.LLMConfigError
    for an invalid provider setting; LLMError from the model propagates."""
    if view.requirements is None:
        raise ValueError("this run has no requirements to discuss")
    llm: Optional[StructuredLLM] = make_llm()
    if llm is None:
        raise ValueError(f"the design chat needs an LLM: {providers.config_problem()}")
    llm = providers.with_call_limits(llm, CHAT_TIMEOUT_S, CHAT_MAX_RETRIES)
    failed = tuple(f"{name}: {detail}" for name, detail in failed_gates(view.gates))
    ctx = ChatContext(requirements=view.requirements, assumptions=view.design_assumptions, failed_gates=failed,
                      options=view.options, allow_knobs=view.explorer_mode == CHAT_KNOBS_MODE, db_path=db_path,
                      critic_summary=tuple(_critic_line(entry) for entry in view.critic_log))
    return answer(llm, ctx, history, message)
