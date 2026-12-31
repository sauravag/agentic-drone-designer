"""Rewrite `DERIVED_MOTOR_RATINGS` in src/tools/database/seed_data.py from the propulsor model
(`motor_ratings.table_lines`) on the propeller tables of this environment. Run it in the image after a deliberate change
of the pinned AeroSandbox / NeuralFoil / NumPy (the tables are keyed on them) or of the model; tests/test_motor_ratings.py
checks every stored row against the model, so a stale table shows there.
    python scripts/regenerate_motor_ratings.py
"""

import sys
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.tools.propulsion.motor_ratings import table_lines  # noqa: E402

SEED_DATA: Final[Path] = Path(__file__).resolve().parents[1] / "src" / "tools" / "database" / "seed_data.py"
OPENING: Final[str] = "DERIVED_MOTOR_RATINGS: Final[dict[str, tuple[float, float, Optional[float]]]] = {\n"
CLOSING: Final[str] = "\n}\n"


def rewritten(source: str, lines: list[str]) -> str:
    """`source` with the body of the DERIVED_MOTOR_RATINGS literal replaced by `lines`."""
    start: int = source.index(OPENING) + len(OPENING)
    end: int = source.index(CLOSING, start)
    return source[:start] + "\n".join(lines) + source[end:]


def main() -> None:
    lines: list[str] = table_lines()
    SEED_DATA.write_text(rewritten(SEED_DATA.read_text(), lines))
    print(f"[Tool] regenerate_motor_ratings: wrote {len(lines)} frames to {SEED_DATA}")


if __name__ == "__main__":
    main()
