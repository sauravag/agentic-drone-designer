"""The web tests' report fixture: a real `report.render` output for the saved g1 flight-control design, with the
inputs made hostile (markup-like mission name, lineage, notes, narrative) so the renderer meets everything the
generator can emit. Built from report.py's own functions on a constructed ReportInputs (no pipeline run), with the
clock stamp pinned so the text is reproducible.
"""
import json
import re
from pathlib import Path
from typing import Final

from src.agent import report
from src.agent.agent_schemas import ReportNarrative
from src.schemas.changes import AssumptionChanges, ChangeSet, KnobChanges, RequirementChanges
from src.schemas.requirements import OperationalRequirements
from src.schemas.components import SelectedBOM
from src.schemas.state import AeroStabilityOutput, CADArtifacts, RunLineage, SizingOutput

DESIGN_DIR: Final[Path] = Path(__file__).resolve().parents[1] / "tests" / "data" / "flight_control" / "g1"
STAMP: Final[re.Pattern[str]] = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d UTC")
FIXED_STAMP: Final[str] = "2026-12-20 10:15 UTC"
MISSION_NAME: Final[str] = "Survey | tile_7 [north] <b>x</b> Φ22.5*7.6mm vs Φ28*10mm"
HOSTILE_NARRATIVE: Final[ReportNarrative] = ReportNarrative(
    executive_summary="Done. [click](http://evil.example/x) ![p](http://evil.example/i.png) <script>alert(1)</script> "
                      "Φ22.5*7.6mm vs Φ28*10mm.",
    trade_offs="1. Heavier battery\n2. Longer span\n   - sub-bullet\n\n**Bold** and _em_ and `code`.",
    risks_and_next_steps="# not a heading\n- first\n- second with **bold** and `tick`")


def _read(name: str, cls: type) -> object:
    return cls.model_validate(json.loads((DESIGN_DIR / f"{name}.json").read_text()))  # type: ignore[attr-defined]


def build_report_markdown() -> str:
    req: OperationalRequirements = _read("requirements", OperationalRequirements)  # type: ignore[assignment]
    sizing: SizingOutput = _read("sizing", SizingOutput)  # type: ignore[assignment]
    inputs = report.ReportInputs(
        run_id="20261220T101500Z-fixture", out_dir=Path("/nonexistent-report-fixture"),
        requirements=req.model_copy(update={"mission_name": MISSION_NAME}),
        sizing=sizing.model_copy(update={"dod_group": 3}), bom=_read("bom", SelectedBOM),  # type: ignore[arg-type]
        aero=_read("aero", AeroStabilityOutput), cad=_read("cad", CADArtifacts),  # type: ignore[arg-type]
        fcs=None, converged=False, iterations=3,
        final_gates=({"name": "Stall margin", "status": "pass", "detail": "13.0 ± 0.5 m/s at 5 % tolerance | ok"},
                     {"name": "Roll [rate]", "passed": False, "detail": ""}),
        critic_log=({"iteration": 1, "failed": ["Stall margin"], "changes": []},
                    {"iteration": 2, "failed": [], "changes": ["span 2.0 -> 2.2 m", "chord x 1.1"]}),
        assumptions=("Cruise at 18 m/s | gust 3 m/s", "Pod Φ22.5*7.6mm fits [bay] <ok>"),
        warnings=("Margin is **thin** at `cruise`", "Second warning with | pipe"),
        lineage=RunLineage(parent_run_id="20261219T101500Z-parent", change_source="chat",
                           change_set=ChangeSet(label="More battery | _less_ [span] <b>", requirements=RequirementChanges(),
                                                assumptions=AssumptionChanges(), knobs=KnobChanges())))
    text: str = report.render(inputs, HOSTILE_NARRATIVE)
    return STAMP.sub(FIXED_STAMP, text)
