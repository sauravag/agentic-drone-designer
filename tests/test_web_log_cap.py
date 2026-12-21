"""The web client's log cap is derived from the server's, so the two cannot drift apart silently."""
import re
from pathlib import Path
from typing import Final

from src.api.jobs import LOG_EVENTS_MAX

PROGRESS_STATE_TS: Final[Path] = Path(__file__).resolve().parent.parent / "web" / "src" / "progress" / "progressState.ts"


def test_web_client_log_cap_matches_the_server():
    source = PROGRESS_STATE_TS.read_text(encoding="utf-8")
    match = re.search(r"export const SERVER_LOG_EVENTS_MAX = (\d+);", source)
    assert match, "progressState.ts must declare SERVER_LOG_EVENTS_MAX"
    assert int(match.group(1)) == LOG_EVENTS_MAX, "update SERVER_LOG_EVENTS_MAX to match src/api/jobs.py LOG_EVENTS_MAX"
