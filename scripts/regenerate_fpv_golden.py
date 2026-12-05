"""Write the FPV golden snapshots under tests/data/golden/fpv/ (step 1: fpv7_scout only). Only for a deliberate
baseline; otherwise a changed snapshot means the code is wrong.

    .venv/bin/python scripts/regenerate_fpv_golden.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.golden import FPV_GOLDEN_DIR, fpv_snapshot  # noqa: E402
from tests.reference_designs import FPV_CASES  # noqa: E402


def main() -> None:
    for case in FPV_CASES:
        folder = FPV_GOLDEN_DIR / case
        folder.mkdir(parents=True, exist_ok=True)
        for key, text in fpv_snapshot(case).items():
            (folder / f"{key}.json").write_text(text)
            print(f"[golden] {case}/{key}.json ({len(text)} chars)")


if __name__ == "__main__":
    main()
