"""The web client's finished-design statuses mirror the server's, so the two cannot drift apart silently."""
import re
from pathlib import Path
from typing import Final

from src.ui.agent_service import STATUS_CLARIFY
from src.ui.run_folder import FINISHED_DESIGN_STATUSES

RUN_OUTCOME_TS: Final[Path] = Path(__file__).resolve().parent.parent / "web" / "src" / "run" / "runOutcome.ts"


def _source() -> str:
    return RUN_OUTCOME_TS.read_text(encoding="utf-8")


def test_web_finished_design_statuses_match_the_server():
    match = re.search(r"const FINISHED_DESIGN_STATUSES: ReadonlySet<string> = new Set\(\[([^\]]*)\]\)", _source())
    assert match, "runOutcome.ts must declare FINISHED_DESIGN_STATUSES as a Set of string literals"
    web = set(re.findall(r'"([^"]+)"', match.group(1)))
    assert web, "FINISHED_DESIGN_STATUSES in runOutcome.ts parsed as empty"
    assert web == set(FINISHED_DESIGN_STATUSES), "update runOutcome.ts FINISHED_DESIGN_STATUSES to match src/ui/run_folder.py"


def test_web_clarification_status_matches_the_server():
    match = re.search(r'const CLARIFICATION_STATUS = "([^"]+)";', _source())
    assert match, "runOutcome.ts must declare CLARIFICATION_STATUS"
    assert match.group(1) == STATUS_CLARIFY, "update CLARIFICATION_STATUS to match agent_service.STATUS_CLARIFY"
