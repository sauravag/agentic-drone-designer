"""design_report.md (SRS 5.7). Every number and table is generated here from tool outputs; the LLM only
supplies the three prose sections (ReportNarrative), and `fallback_narrative` covers runs without an LLM.

Table builders are shared with the web form (src/ui/presenters.py) so both show identical figures.
"""

import json
import logging
import math
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final, Mapping, Optional, Sequence

from src.agent.report_stability import stability_section
from src.agent import critic
from src.agent.agent_schemas import OptionsExplanation, ReportNarrative
from src.agent.explorer import ExploreOption
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.payload_catalog import booked_mass_power
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.schemas.state import AeroStabilityOutput, CADArtifacts, FCSArtifacts, RunLineage, SizingOutput
from src.schemas.structure import StructureChecks
from src.tools.as_built.agreement import KIT_BUILT_SOURCES
from src.tools.as_built.closure import CAD_CAP_FLAG, CYCLE_SKIP_FLAG, margin_note
from src.tools.as_built.closure_notes import NOT_CONVERGED_PREFIX
from src.tools.database.battery_notes import battery_notes
from src.tools.aero_cad.payload_fit import (PAYLOAD_POD_PREFIX, flown_pod_name, growth_text, no_growth_text,
                                            payload_fits_without_growth, payload_pod_growth)
from src.tools.fabrication.foam_assumptions import epp_estimates, hand_launch_estimates
from src.tools.fabrication.kit import UNCHECKED_LOAD_CASES_NOTE
from src.schemas.kit_readiness import NOT_READY_LABEL, kit_fault_headline
from src.tools.fabrication.load_case_basis import GUST_METHOD_BASIS
from src.tools.sizing.topology import hand_launch_limits, resolved_launch_method
from src.ui import cost_presenters
from src.ui import electrical_presenters as electrical
from src.ui import presenters
from src.viewer.build import VIEWER_FILE
from src.units import MM_PER_M

logger = logging.getLogger(__name__)
FABRICATION_FILE: Final[str] = "fabrication.json"  # written by both pipelines
POLAR_ALPHAS_DEG: Final[tuple[float, ...]] = (-4.0, 0.0, 4.0, 8.0, 12.0)  # SRS VSPAERO sweep
NUMBER_PATTERN: Final[re.Pattern[str]] = re.compile(r"\d+(?:\.\d+)?")
TRIVIAL_NUMBERS: Final[frozenset[str]] = frozenset({"0", "1", "2", "3", "4", "5"})  # counts, list items, "Group 2"
CITATION_DECIMALS: Final[int] = 1  # prose often cites a 2-decimal fact at one decimal (16.62 kg -> 16.6 kg)


# Section headings the PDF hangs its figures on (report_pdf.section_figures)
SECTION_SIZING: Final[str] = "Configuration and sizing"
SECTION_ENERGY: Final[str] = "Mission energy budget"
SECTION_POLAR: Final[str] = "Linearised cruise polar"
SECTION_COST: Final[str] = "Cost estimate"
SECTION_SITL: Final[str] = "Flight control and SITL robustness check"
SECTION_AS_BUILT: Final[str] = "As built: sized vs built"
SECTION_STRUCTURE: Final[str] = "Gust loads and flutter"

# Gust-flutter plan Task 7: what the tail gust check is, and that the balancing load is not included. Quoted from
# load_case_basis.GUST_METHOD_BASIS's own sentences so the two cannot drift (kit-fix review M4).
GUST_BASIS_SENTENCES: Final[tuple[str, ...]] = tuple(GUST_METHOD_BASIS.split(". "))
TAIL_GUST_NOTE_OPENINGS: Final[tuple[str, ...]] = (
    "Each tail panel takes", "The yaw radius of gyration K is an estimate", "CS-VLA 425 adds the increment")
TAIL_GUST_NOTE: Final[str] = "Tail gust: " + ". ".join(
    next(s for s in GUST_BASIS_SENTENCES if s.startswith(opening)) for opening in TAIL_GUST_NOTE_OPENINGS) + "."
# Kit-fix spec 5.5: "Fatigue/vibration of ply bearing at the lift-boom joints is not modelled; the report says so."
FATIGUE_NOT_MODELLED_NOTE: Final[str] = (
    "Fatigue and vibration of the ply bearing at the lift-boom joints are not modelled.")

# Every estimate behind the matched propulsion set, listed so none goes unflagged (spec section 4)
PROPULSION_ESTIMATES: Final[tuple[str, ...]] = (
    "Generic blade shape: one chord distribution and the NACA 4409 section stand in for every propeller; real "
    "propellers of the same diameter and pitch differ by several percent in efficiency.",
    "Motor constants (winding resistance, no-load current, maximum current) and the KV and ratings derived from "
    "them are catalogue estimates; a lift motor's continuous power is taken as 70 % of its peak, and lift thrust "
    "ratings are re-derived from that.",
    "ESC efficiencies and current classes are estimates.",
    "Cell data (capacity, current limit, voltages) are generic estimates, not a manufacturer's datasheet.",
    "The hover figure of merit may be about 4-6 % optimistic against published large-rotor data (T-Motor 30-42 in).",
    "Windmilling drag is not modelled: a propeller gives zero thrust beyond its zero-thrust advance ratio.",
    "Propeller tables cover tip Mach up to 0.80 and air from 10 km on an ISA+40 day (the highest ceiling and hottest "
    "day the requirements allow) to a -30 C sea-level day.",
)


@dataclass(frozen=True)
class ReportInputs:
    run_id: str
    out_dir: Path
    requirements: OperationalRequirements
    sizing: Optional[SizingOutput]
    bom: Optional[SelectedBOM]
    aero: Optional[AeroStabilityOutput]
    cad: Optional[CADArtifacts]
    fcs: Optional[FCSArtifacts]
    converged: bool
    iterations: int
    final_gates: Sequence[dict[str, Any]] = ()
    critic_log: Sequence[dict[str, Any]] = ()
    assumptions: Sequence[str] = ()
    design_assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS
    warnings: Sequence[str] = field(default_factory=tuple)
    options: Sequence[ExploreOption] = ()
    options_explanation: Optional[OptionsExplanation] = None
    lineage: Optional[RunLineage] = None
    options_facts: str = ""  # what the explanation was given (its numbers are audited against this)
    explorer_note: Optional[str] = None  # why a failed design gets no closure options
    cost: Optional[CostEstimate] = None  # the run's cost.json snapshot; None shows "not priced"
    # the closed design's warning notes (cycle resolution, CAD re-run; `ClosedDesign.warning_notes`)
    closure_notes: Sequence[str] = ()
    sizing_overrides: Mapping[str, float] = field(default_factory=dict)  # the critic knobs the design was sized with
    # the run's fabrication.json, read once per report (`load_run_fabrication`); None: read when the report needs it
    fabrication: Optional["RunFabrication"] = None


def cell(value: Any) -> str:
    """One markdown table cell: LLM- or user-supplied text cannot break the table or inject markup."""
    text: str = "" if value is None else str(value)
    return " ".join(text.split()).replace("|", "\\|").replace("`", "'")


def defang(text: str) -> str:
    """Neutralise markdown link/image syntax in LLM- or user-authored text: a rendered `![](https://...)`
    would make the viewer's browser fetch an attacker-chosen URL (data exfiltration via prompt injection)."""
    return text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]").replace("<", "&lt;")


def inline(text: str) -> str:
    """A single line of user/LLM text for headings and bullets (no newlines, heading markers or links)."""
    return defang(" ".join(text.split()).lstrip("#").strip())


def table(rows: Sequence[dict[str, Any]]) -> str:
    if not rows:
        return "_none_\n"
    headers: list[str] = list(rows[0])
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(cell(row[h]) for h in headers) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def stray_numbers(text: str, facts_text: str) -> list[str]:
    """Numbers in LLM prose that do not appear in the facts it was given (Zero-LLM-Math audit)."""
    known: set[str] = set(NUMBER_PATTERN.findall(facts_text))
    return sorted({n for n in NUMBER_PATTERN.findall(text) if n not in known and n not in TRIVIAL_NUMBERS})


def citable(facts_text: str) -> str:
    """`facts_text` plus each finer-grained number rounded to CITATION_DECIMALS, for `stray_numbers`: citing a
    fact at that coarser precision is still citing the fact, not inventing one."""
    finer = [n for n in NUMBER_PATTERN.findall(facts_text) if len(n.partition(".")[2]) > CITATION_DECIMALS]
    return " ".join([facts_text, *sorted({str(round(float(n), CITATION_DECIMALS)) for n in finer})])


def unsupported_numbers(narrative: ReportNarrative, facts_text: str) -> list[str]:
    prose: str = " ".join((narrative.executive_summary, narrative.trade_offs, narrative.risks_and_next_steps))
    return stray_numbers(prose, facts_text)


def pairs(rows: Sequence[tuple[str, str]]) -> str:
    return table([{"Quantity": k, "Value": v} for k, v in rows])


def polar_rows(aero: AeroStabilityOutput, sizing: SizingOutput) -> list[dict[str, Any]]:
    """Linearised polar from the VSPAERO derivatives: CL = CL0 + CLa*a, CD = CD0 + CL^2 / (pi e AR)."""
    k: float = 1.0 / (math.pi * sizing.oswald_e * sizing.aspect_ratio)
    rows: list[dict[str, Any]] = []
    for alpha in POLAR_ALPHAS_DEG:
        cl: float = aero.cl0 + aero.cl_alpha_per_rad * math.radians(alpha)
        cd: float = aero.cd0 + k * cl**2
        rows.append({"alpha (deg)": alpha, "CL": round(cl, 3), "CD": round(cd, 4), "L/D": round(cl / cd, 1)})
    return rows


def requirement_rows(req: OperationalRequirements) -> list[tuple[str, str]]:
    mass, power = booked_mass_power(req.payload_model, req.payload_mass_kg, req.payload_power_w)  # booked, not edited
    values: dict[str, Any] = {**presenters.form_defaults(req), **presenters.avionics_values(req),
                              "payload_model": presenters.payload_display(req),
                              "payload_mass_kg": mass, "payload_power_w": power}
    return [(label, str(values[key])) for key, label in presenters.FIELD_LABELS.items()]


def design_assumption_rows(assumptions: DesignAssumptions) -> list[dict[str, Any]]:
    """All assumption fields with value, default and a marker for the ones the designer changed."""
    defaults: DesignAssumptions = DesignAssumptions()
    return [{"Assumption": name, "Value": getattr(assumptions, name), "Default": getattr(defaults, name),
             "Changed": "yes" if getattr(assumptions, name) != getattr(defaults, name) else ""}
            for name in DesignAssumptions.model_fields]


def design_assumptions_section(assumptions: DesignAssumptions) -> list[str]:
    section: list[str] = ["## Design assumptions\n", table(design_assumption_rows(assumptions))]
    return section


def propulsion_section(sizing: SizingOutput) -> list[str]:
    """The matched set's operating points and its flagged estimates (empty for a design sized before matching)."""
    match = sizing.propulsion_match
    if match is None:
        return []
    return ["## Propulsion match\n", table(presenters.propulsion_match_rows(match)),
            "Hover efficiency is the figure of merit (FM); forward flight is thrust power over shaft power.\n",
            "### Propulsion estimates\n", "\n".join(f"- {estimate}" for estimate in PROPULSION_ESTIMATES) + "\n"]


def battery_section(sizing: SizingOutput) -> list[str]:
    """The pack's cell in words (Task 13j): a tentative sheet, a class only used when asked for, and the cold as flight
    time (`battery_notes`); empty for a design without a matched cell."""
    cell_name = sizing.battery_cell_name or (sizing.propulsion_match.cell_name if sizing.propulsion_match else None)
    if cell_name is None:
        return []
    flight_s: float = sum(phase.duration_s for phase in sizing.phases)
    return ["## Battery\n", "\n".join(f"- {note}" for note in battery_notes(cell_name, flight_s)) + "\n"]


def electrical_section(inputs: "ReportInputs") -> list[str]:
    """The named avionics' link budget, power budget, wiring and pod, and their notes (plan Task 7); empty for a design
    sized before named avionics."""
    sizing, req = inputs.sizing, inputs.requirements
    if sizing is None or sizing.avionics_set is None:
        return []
    aset = sizing.avionics_set
    notes: list[str] = (electrical.avionics_note_lines(inputs.bom, sizing.regulated_rails, inputs.cost,
                                                       power_module_gap=electrical.power_module_gap_of(sizing))
                        if inputs.bom is not None else [*aset.budget_notes, *sizing.regulated_rails])
    rc_loss = electrical.rc_loss_text(inputs.fcs.rc_loss_script_path if inputs.fcs else None)
    return [f"## {electrical.SECTION_ELECTRICAL}\n", "### Link budget\n", pairs(electrical.link_budget_rows(req, aset)),
            "### Power budget\n", table(electrical.power_budget_rows(aset, presenters.booked_payload_power_w(req),
                                                                    sizing.avionics_power_w)),
            "### Wiring and pod\n", pairs([*electrical.wiring_rows(sizing, inputs.cad),
                                           *electrical.pod_rows(sizing, inputs.cad)]),
            "### Avionics notes\n", "\n".join(f"- {inline(note)}" for note in notes) or "_none_", "\n",
            *([rc_loss + "\n"] if rc_loss else [])]


def cost_section(inputs: ReportInputs) -> list[str]:
    """The cost estimate: subtotals, per-line detail, the estimate's own warnings and the basis footnote; a design
    without a snapshot says it is not priced."""
    cost = inputs.cost
    if cost is None:
        return [f"## {SECTION_COST}\n", cost_presenters.NOT_PRICED_TEXT + "\n"]
    warnings = [f"- {inline(w)}" for w in cost.warnings]
    return [f"## {SECTION_COST}\n", table(cost_presenters.cost_summary_rows(cost)),
            "### Cost detail\n", table(cost_presenters.cost_detail_rows(cost)),
            *(["\n".join(warnings) + "\n"] if warnings else []),
            inline(cost_presenters.cost_footnote(cost)) + "\n"]


@dataclass(frozen=True)
class RunFabrication:
    """The fabrication settings a report shows, and whether the run recorded them (False: the defaults stand in)."""
    settings: FabricationSettings
    recorded: bool


def load_run_fabrication(out_dir: Path) -> RunFabrication:
    """The fabrication settings the run used (`fabrication.json` in its folder); the defaults, logged and marked not
    recorded, when the file is missing or unreadable."""
    path = out_dir / FABRICATION_FILE
    try:
        return RunFabrication(FabricationSettings.model_validate_json(path.read_text(encoding="utf-8")), True)
    except (OSError, ValueError) as exc:  # ValueError covers a pydantic ValidationError
        logger.warning("no usable %s (%s); the report shows the default fabrication settings", path, exc)
        return RunFabrication(DEFAULT_FABRICATION, False)


def run_fabrication_settings(out_dir: Path) -> FabricationSettings:
    """`load_run_fabrication`'s settings alone."""
    return load_run_fabrication(out_dir).settings


def _needs_fabrication(inputs: "ReportInputs") -> bool:
    """Whether a section reads the settings: the EPP estimates (any sized design) or the structure table's n_limit."""
    return inputs.sizing is not None or (inputs.cad is not None and inputs.cad.structure_checks is not None)


def with_fabrication(inputs: "ReportInputs") -> "ReportInputs":
    """The inputs with the run's fabrication settings read once, when a section needs them (kept when already read),
    so a missing file is logged once per report (Task 16 review minor 4)."""
    if inputs.fabrication is not None or not _needs_fabrication(inputs):
        return inputs
    return replace(inputs, fabrication=load_run_fabrication(inputs.out_dir))


def _run_fabrication(inputs: "ReportInputs") -> RunFabrication:
    return inputs.fabrication or load_run_fabrication(inputs.out_dir)


def epp_section(sizing: SizingOutput, settings: FabricationSettings) -> list[str]:
    """The EPP foam wing's flagged estimates, for an EPP design only, with the run's fabrication settings."""
    panel, block = sizing.epp_panel_density_kg_m3, sizing.epp_block_density_kg_m3
    if sizing.wing_material != EPP_WING or panel is None or block is None:
        return []
    estimates = epp_estimates(panel, block, settings)
    return ["### EPP foam wing estimates\n", "\n".join(f"- {estimate}" for estimate in estimates) + "\n"]


def hand_launch_section(requirements: OperationalRequirements) -> list[str]:
    """The hand-launch limits of every hand-launched design (spec 6.2: listed in the report's assumptions)."""
    if resolved_launch_method(requirements) != "hand":
        return []
    estimates = hand_launch_estimates(hand_launch_limits(requirements))
    return ["### Hand-launch limits\n", "\n".join(f"- {estimate}" for estimate in estimates) + "\n"]


def _pod_mm(diameter_m: float, length_m: float) -> str:
    return f"{diameter_m * MM_PER_M:.1f} × {length_m * MM_PER_M:.1f} mm"


def _built_pod_line(sizing: SizingOutput, cad: Optional[CADArtifacts], bom: Optional[SelectedBOM]) -> str:
    """The built pod the closure sized on and, when the CAD packed a kit, the CAD's (balanced wing station)."""
    if sizing.built_pod_diameter_m is None or sizing.built_pod_length_m is None:
        return "built pod: none (no kit)"
    if sizing.kit_pod_anchor_m is None:  # no kit: sizing flies the pod the design needs (payload_fit, final review M2)
        return (f"built pod: none (no kit); flown pod (D × L): "
                f"{_pod_mm(sizing.built_pod_diameter_m, sizing.built_pod_length_m)} ({flown_pod_name(sizing, bom)})")
    line = f"built pod (D × L): {_pod_mm(sizing.built_pod_diameter_m, sizing.built_pod_length_m)} (sizing closure)"
    if cad is not None and cad.built_pod_m is not None:
        line += f"; {_pod_mm(*cad.built_pod_m)} (CAD)"
    return line


def _rerun_text(cad: Optional[CADArtifacts]) -> str:
    """The CAD re-run count read with its flag (the count includes a re-run that was not kept, K-60/K-63)."""
    if cad is None:
        return "CAD re-run not run"
    if cad.cad_rerun_flag is None:
        return f"CAD re-run {cad.cad_reruns}"
    # a skipped re-run, or one kept without a kit past the Group 2 line (K-71), is not a discarded one
    shown = cad.cad_rerun_flag == CYCLE_SKIP_FLAG or cad.cad_rerun_flag.startswith(CAD_CAP_FLAG)
    kept: str = "" if shown else "not kept: "
    return f"CAD re-run {cad.cad_reruns} ({kept}{cad.cad_rerun_flag})"


def _pack_line(sizing: SizingOutput, bom: Optional[SelectedBOM]) -> str:
    pack: str = ("pack: not rounded (sized before the pack loop)" if sizing.battery_pack_name is None else
                 f"pack {sizing.battery_pack_name}, cell {sizing.battery_cell_name}")
    reserve: str = ("installed reserve not available (no BOM)" if bom is None else
                    f"installed reserve {critic.installed_reserve(sizing, bom):.0%}")
    return f"{pack}; {reserve}"


def _scope_notes(sizing: SizingOutput) -> list[str]:
    """The kit's unchecked load cases (K-54), the tail gust check and, with lift booms, the fatigue note (spec 5.5)."""
    if sizing.structure_source not in KIT_BUILT_SOURCES:
        return []
    fatigue: list[str] = [FATIGUE_NOT_MODELLED_NOTE] if sizing.airframe_topology == "quadplane_vtol" else []
    return [UNCHECKED_LOAD_CASES_NOTE, TAIL_GUST_NOTE, *fatigue]


def _pod_growth_lines(inputs: ReportInputs) -> list[str]:
    """The payload-pod line (spec decision 4): the growth when an internal payload grows the pod, else that it fits."""
    sizing, bom = inputs.sizing, inputs.bom
    if sizing is None or bom is None or inputs.requirements is None:
        return []
    growth = payload_pod_growth(sizing, bom, inputs.requirements)
    if growth is None:
        return [no_growth_text(sizing, bom, inputs.requirements)] if payload_fits_without_growth(
            sizing, bom, inputs.requirements) else []
    return [growth_text(growth, sizing)]


def _warnings(inputs: ReportInputs) -> Sequence[str]:
    """The run's warnings, less a payload-pod line the as-built section already states (final review M3: the
    past-cap growth sentence appears once in the report)."""
    if not (as_built_section(inputs) and _pod_growth_lines(inputs)):
        return inputs.warnings
    return [w for w in inputs.warnings if not w.startswith(PAYLOAD_POD_PREFIX)]


def not_converged_lines(inputs: ReportInputs) -> list[str]:
    """The closure's statement that it did not converge (review 13q item 5), as a paragraph to open the sections whose
    figures are one pass of the cycle; empty for a closure that settled."""
    return [f"{inline(note)}\n" for note in inputs.closure_notes if note.startswith(NOT_CONVERGED_PREFIX)]


def as_built_section(inputs: ReportInputs) -> list[str]:
    """Sized vs built (kit-fix spec 5.2): structure, pods, passes, pack and reserve, the agreement gate, the cycle and
    re-run notes, the margins to the lines and the scope notes. Empty for a design sized before the closure."""
    sizing, cad = inputs.sizing, inputs.cad
    if sizing is None or sizing.structure_source is None:
        return []
    agreement: str = ("agreement: not checked (no CAD)" if cad is None else
                      f"agreement: {critic.agreement_gate(sizing, cad, inputs.requirements, inputs.bom).detail}")
    lines: list[str] = [
        f"structure: {sizing.structure_source}",
        f"sized pod (D × L): {_pod_mm(sizing.fuselage_diameter_m, sizing.fuselage_length_m)}",
        _built_pod_line(sizing, cad, inputs.bom),
        f"passes: pack {sizing.pack_passes or '-'}, built {sizing.built_mass_passes or '-'}, {_rerun_text(cad)}",
        _pack_line(sizing, inputs.bom), agreement, *_pod_growth_lines(inputs),
        f"cycle and re-run notes: {'; '.join(inputs.closure_notes) or 'none'}",
        margin_note(sizing.mtow_kg), *_scope_notes(sizing)]
    return [f"## {SECTION_AS_BUILT}\n", *not_converged_lines(inputs),
            "\n".join(f"- {inline(line)}" for line in lines) + "\n"]


def _structure_rows(inputs: ReportInputs, checks: StructureChecks) -> list[dict[str, str]]:
    """The structure table with the run's n_limit (its fabrication settings) and the design's gust rating."""
    rating = inputs.sizing.gust_rating_ms if inputs.sizing else None
    run = _run_fabrication(inputs)
    return presenters.structure_rows(checks, run.settings.n_limit, rating, run.recorded)


def structure_section(inputs: ReportInputs) -> list[str]:
    """The kit's wing gust cases, tail gust loads and flutter estimates with their flagged estimates (gust-flutter
    Task 16); empty without them (no kit, or a record saved before them). n_limit is the run's fabrication setting."""
    checks = inputs.cad.structure_checks if inputs.cad else None
    if checks is None:
        return []
    rating = inputs.sizing.gust_rating_ms if inputs.sizing else None
    return [f"## {SECTION_STRUCTURE}\n", table(_structure_rows(inputs, checks)), "### Gust and flutter estimates\n",
            "\n".join(f"- {estimate}" for estimate in presenters.structure_estimates(rating)) + "\n"]


def gust_flight_section(fcs: FCSArtifacts) -> list[str]:
    """The SITL gust cases, one row per plant x case, with the characterisation note; empty without them."""
    if not fcs.gust_cases:
        return []
    return ["### Gust and crosswind cases (AUTO leg)\n", table(presenters.gust_case_rows(fcs)),
            presenters.gust_flight_note(fcs) + "\n"]


def cost_facts(cost: CostEstimate) -> dict[str, Any]:
    """The cost totals as the narrative must quote them (ruling F-2): the shared total text, never a bare range."""
    totals = cost.totals
    return {"cost_air_vehicle": cost_presenters.total_text(cost),
            "cost_lines_not_priced": totals.lines_not_priced - totals.ground_kit_not_priced,
            "cost_excludes_airframe": totals.excludes_airframe,
            "cost_ground_kit": cost_presenters.ground_text(cost)}


def aero_check_section(sizing: SizingOutput) -> list[str]:
    """Task 13r: where sizing put its balance (AeroSandbox's lattice) and AeroSandbox's two cross-checks, with their
    notes. Nothing for a record sized before them."""
    b, a = sizing.balance, sizing.aero_check
    if b is None or a is None:
        return []
    lines = [f"Neutral point {b.np_aft_of_wing_ac_mac:.3f} MAC aft of the wing's aerodynamic centre (AeroSandbox's "
             f"vortex lattice on the lifting surfaces, {b.surfaces_np_aft_of_wing_ac_mac:.3f}, with the handbook pod "
             f"term); sizing's CG, which places the gear and the battery, {b.cg_aft_of_wing_ac_mac:.3f} MAC aft of it: "
             f"static margin {b.static_margin:.3f} (target {b.target_static_margin:.2f})",
             f"Drag, sizing / AeroSandbox: cruise {a.cd_sizing_cruise:.4f} / {a.cd_asb_cruise:.4f}, loiter "
             f"{a.cd_sizing_loiter:.4f} / {a.cd_asb_loiter:.4f}; wing CL_max {a.cl_max_sizing:.3f} / "
             f"{a.cl_max_asb_wing:.3f}. Sizing's figures are the ones used",
             *a.notes]
    return ["### Balance and aerodynamic cross-check\n", "\n".join(f"- {inline(line)}" for line in lines) + "\n"]


def _sizing_rows(inputs: ReportInputs, sizing: SizingOutput) -> list[tuple[str, str]]:
    """The sizing table rows, with the run's booked VSPAERO drag correction shown as its own CD0 row."""
    return presenters.sizing_summary(sizing, presenters.correction_area_m2(inputs.sizing_overrides))


def facts(inputs: ReportInputs) -> str:
    """Compact JSON of the computed results, given to the LLM as the only source of numbers."""
    inputs = with_fabrication(inputs)
    data: dict[str, Any] = {"requirements": inputs.requirements.to_context_json(),
                            "avionics": presenters.avionics_summary(inputs.requirements, inputs.design_assumptions),
                            "converged": inputs.converged, "iterations": inputs.iterations,
                            "gates": list(inputs.final_gates), "assumptions": list(inputs.assumptions),
                            "non_default_design_assumptions": {k: list(v) for k, v in
                                                               inputs.design_assumptions.non_default().items()},
                            "warnings": list(inputs.warnings)}
    if inputs.sizing:
        data["sizing"] = dict(_sizing_rows(inputs, inputs.sizing))
    if inputs.bom:
        data["bom_total_mass_kg"] = round(inputs.bom.total_hardware_mass_kg, 3)
    if inputs.cost:
        data.update(cost_facts(inputs.cost))
    if inputs.aero:
        data["aero"] = {r["Symbol"]: r["Value"] for r in presenters.aero_rows(inputs.aero)}
    if inputs.cad:
        data["cad"] = dict(presenters.cad_rows(inputs.cad))
    if inputs.fcs:
        data["sitl"] = {r["Check"]: f"{r['Result']} ({'pass' if r['Pass'] == 'yes' else 'fail'})"
                        for r in presenters.fcs_rows(inputs.fcs)}
        if inputs.fcs.gust_cases:
            data["sitl_gust_cases"] = presenters.gust_case_rows(inputs.fcs)
    if inputs.cad and inputs.cad.structure_checks:
        data["gust_loads_and_flutter"] = _structure_rows(inputs, inputs.cad.structure_checks)
    return json.dumps(data, indent=1)


def fallback_narrative(inputs: ReportInputs, reason: str) -> ReportNarrative:
    status: str = "meets all critic gates" if inputs.converged else "did not pass every critic gate"
    return ReportNarrative(
        executive_summary=f"ISR-Forge designed '{inputs.requirements.mission_name}'; the design {status} after "
                          f"{inputs.iterations} critic iteration(s). (Narrative generated without an LLM: {reason}.)",
        trade_offs="See the tables below; no LLM narrative was generated for this run.",
        risks_and_next_steps="Review the warnings section and the SITL report before building hardware.",
    )


OPTIONS_NOTE: Final[str] = "Checked with sizing + catalog only (no aero, CAD or flight test)."


def option_rows(options: Sequence[ExploreOption], inputs: ReportInputs) -> list[dict[str, Any]]:
    sizing_gap: str = "does not close"
    rows: list[dict[str, Any]] = []
    for option in options:
        result = option.result
        change: str = "; ".join(f"{label}: {old} -> {new}" for label, old, new in
                                option.change.describe(inputs.requirements, inputs.design_assumptions))
        rows.append({
            "Change": change or option.change.label, "Closes": "yes" if option.closes else "no",
            "MTOW (kg)": "-" if result.mtow_kg is None else f"{result.mtow_kg:.2f}",
            "DoD group": "-" if result.dod_group is None else result.dod_group,
            "Battery / fuel (kg)": _energy_mass(result.battery_mass_kg, result.fuel_mass_kg),
            "Relative change": f"{option.relative_change:.0%}" if option.closes else "-",
            "Note": "group drops" if option.closes and option.group_drop else
                    ("" if option.closes else result.reason or sizing_gap)})
    return rows


def _energy_mass(battery_kg: Optional[float], fuel_kg: Optional[float]) -> str:
    parts: list[str] = [f"battery {m:.2f}" for m in (battery_kg,) if m] + [f"fuel {m:.2f}" for m in (fuel_kg,) if m]
    return ", ".join(parts) or "-"


def options_section(inputs: ReportInputs) -> list[str]:
    if inputs.explorer_note:
        return ["## Design options\n", inline(inputs.explorer_note) + "\n"]
    if not inputs.options:
        return []
    s: list[str] = ["## Options that close the design\n", OPTIONS_NOTE + "\n", table(option_rows(inputs.options, inputs))]
    explanation = inputs.options_explanation
    if explanation:
        s += [defang(explanation.why_it_failed) + "\n", defang(explanation.trade_offs) + "\n"]
    return s


def _sections(inputs: ReportInputs) -> list[str]:
    s: list[str] = []
    s += ["## Operational requirements\n", pairs(requirement_rows(inputs.requirements))]
    s += ["### Assumptions\n", "\n".join(f"- {inline(a)}" for a in inputs.assumptions) or "_none_", "\n"]
    s += design_assumptions_section(inputs.design_assumptions)
    s += ["## Design compliance (critic gates)\n", table(presenters.gate_rows(inputs.final_gates))]
    s += ["### Critic iterations\n", table(presenters.critic_rows(inputs.critic_log))]
    if inputs.sizing:
        s += [f"## {SECTION_SIZING}\n", *not_converged_lines(inputs), pairs(_sizing_rows(inputs, inputs.sizing))]
        s += aero_check_section(inputs.sizing)
        s += [f"## {SECTION_ENERGY}\n", *not_converged_lines(inputs), table(presenters.phase_rows(inputs.sizing))]
        s += propulsion_section(inputs.sizing)
        s += battery_section(inputs.sizing)
        s += epp_section(inputs.sizing, _run_fabrication(inputs).settings)
    s += hand_launch_section(inputs.requirements)
    if inputs.bom:
        s += ["## Bill of materials\n", table(presenters.bom_rows(inputs.bom, inputs.cost))]
        s += cost_section(inputs)
    s += electrical_section(inputs)
    if inputs.aero and inputs.sizing:
        s += ["## Aerodynamics and stability (VSPAERO)\n", table(presenters.aero_rows(inputs.aero))]
        s += [f"### {SECTION_POLAR}\n", table(polar_rows(inputs.aero, inputs.sizing))]
    s += stability_section(inputs.sizing, inputs.aero, inputs.cad, inputs.fcs, inputs.requirements.cruise_speed_ms,
                           inputs.bom, inputs.design_assumptions)
    if inputs.cad:
        s += ["## CAD, mass properties and packaging\n", pairs(presenters.cad_rows(inputs.cad))]
        s += [f"Files: `{Path(inputs.cad.oml_step_path).name}`, `{Path(inputs.cad.assembly_step_path).name}`, "
              f"`{Path(inputs.cad.oml_vsp3_path).name}`"
              + (f", `{VIEWER_FILE}` (3D viewer)" if (inputs.out_dir / VIEWER_FILE).is_file() else "") + "\n"]
        if inputs.cad.oml_fused_booms:
            s += [f"OpenVSP could not trim the {inputs.cad.oml_fused_booms} into the outer shape; the CAD kernel fused "
                  "the same tubes on.\n"]
        s += structure_section(inputs)
    s += as_built_section(inputs)
    if inputs.fcs:
        s += [f"## {SECTION_SITL}\n", table(presenters.fcs_rows(inputs.fcs))]
        s += [f"Parameters: `{Path(inputs.fcs.param_path).name}`; telemetry: `{Path(inputs.fcs.sitl_report_path).name}`"
               + (f"; RC-loss script: `{Path(inputs.fcs.rc_loss_script_path).name}` (copy to APM/scripts on the SD card)"
                  if inputs.fcs.rc_loss_script_path else "") + "\n"]
        s += gust_flight_section(inputs.fcs)
    return s


def _lineage_line(inputs: ReportInputs) -> list[str]:
    lineage = inputs.lineage
    if lineage is None:
        return []
    return [f"Derived from run {lineage.parent_run_id} ({lineage.change_source}): {inline(lineage.change_set.label)}\n"]


def _experimental_lines(inputs: ReportInputs) -> list[str]:
    """The experimental-group note, as a blockquote under the title, for a Group 3 design."""
    banner = presenters.experimental_banner(inputs.sizing) if inputs.sizing else None
    return [f"> **{banner}**\n"] if banner else []


def _kit_lines(inputs: ReportInputs) -> list[str]:
    """A kit that must not be built as drawn, as a blockquote under the title; its warning gives the figures."""
    fault = kit_fault_headline(inputs.cad)
    return [] if fault is None else [f"> **{NOT_READY_LABEL}.** {inline(fault)}\n"]


def render(inputs: ReportInputs, narrative: ReportNarrative) -> str:
    inputs = with_fabrication(inputs)
    status: str = "CONVERGED" if inputs.converged else "NOT CONVERGED"
    stamp: str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    head: list[str] = [f"# Design report: {inline(inputs.requirements.mission_name)}\n",
                       f"Run `{inputs.run_id}` · {stamp} · status **{status}** after {inputs.iterations} critic "
                       f"iteration(s)\n", *_experimental_lines(inputs), *_kit_lines(inputs), *_lineage_line(inputs),
                       "## Executive summary\n",
                       "_Narrative written by the LLM from the computed results; the tables are authoritative._\n",
                       defang(narrative.executive_summary) + "\n"]
    tail: list[str] = options_section(inputs) + ["## Trade-offs\n", defang(narrative.trade_offs) + "\n",
                       "## Risks and next steps\n", defang(narrative.risks_and_next_steps) + "\n",
                       "## Warnings\n", "\n".join(f"- {inline(w)}" for w in _warnings(inputs)) or "_none_", "\n"]
    return "\n".join(head + _sections(inputs) + tail)


def write_report(inputs: ReportInputs, narrative: ReportNarrative) -> Path:
    inputs = with_fabrication(inputs)
    stray: list[str] = unsupported_numbers(narrative, facts(inputs))
    if stray:
        inputs = replace(inputs, warnings=(*inputs.warnings, "The LLM narrative mentions figures not in the computed "
                                           f"results (treat as unverified): {', '.join(stray)}"))
    expl = inputs.options_explanation
    if expl:
        stray_options: list[str] = stray_numbers(f"{expl.why_it_failed} {expl.trade_offs}",
                                                     citable(inputs.options_facts))
        if stray_options:
            inputs = replace(inputs, warnings=(*inputs.warnings, "The LLM explanation of the options mentions figures "
                                               f"not in the computed results (treat as unverified): {', '.join(stray_options)}"))
    path: Path = inputs.out_dir / "design_report.md"
    path.write_text(render(inputs, narrative))
    return path
