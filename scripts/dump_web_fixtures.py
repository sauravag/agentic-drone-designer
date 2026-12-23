"""Write the web tests' fixtures from the real API payloads, so the front end is tested against what the server sends.

    python -m scripts.dump_web_fixtures      (from the repository root)

tests/test_web_fixtures.py fails when a fixture on disk no longer matches the API; rerun this script then.
"""
import json
from pathlib import Path
from typing import Any, Callable, Final

from scripts.report_fixture import build_report_markdown
from scripts.rerun_fixture import build_rerun_draft
from src.api.schema_payload import build_references, build_schema

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
WEB_FIXTURES_DIR: Final[Path] = REPO_ROOT / "web" / "src" / "test" / "fixtures"

FIXTURES: Final[dict[str, Callable[[], Any]]] = {"schema.json": build_schema, "references.json": build_references,
                                                  "rerun_draft.json": build_rerun_draft}
# Plain-text fixtures, written and compared verbatim
TEXT_FIXTURES: Final[dict[str, Callable[[], str]]] = {"report.md": build_report_markdown}


def fixture_text(value: Any) -> str:
    """The exact text written to disk: stable indentation, non-ASCII kept as is, trailing newline."""
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    WEB_FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    for name, build in FIXTURES.items():
        path: Path = WEB_FIXTURES_DIR / name
        text: str = fixture_text(build())
        path.write_text(text, encoding="utf-8")
        print(f"[fixtures] {path.relative_to(REPO_ROOT)} ({len(text)} chars)")
    for name, build_text in TEXT_FIXTURES.items():
        text_path: Path = WEB_FIXTURES_DIR / name
        text_path.write_text(build_text(), encoding="utf-8")
        print(f"[fixtures] {text_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
