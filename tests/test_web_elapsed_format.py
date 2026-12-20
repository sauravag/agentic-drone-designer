"""The web client's formatElapsed mirrors progress.format_elapsed; both are checked against one shared fixture."""
import json
from pathlib import Path
from typing import Final

from src.ui.progress import format_elapsed

ELAPSED_CASES: Final[Path] = (
    Path(__file__).resolve().parent.parent / "web" / "src" / "test" / "fixtures" / "elapsed_cases.json"
)


def test_python_format_elapsed_matches_the_shared_fixture():
    cases = json.loads(ELAPSED_CASES.read_text(encoding="utf-8"))["cases"]
    assert cases, "the fixture must hold cases"
    assert [(c["seconds"], format_elapsed(c["seconds"])) for c in cases] == [(c["seconds"], c["text"]) for c in cases]
