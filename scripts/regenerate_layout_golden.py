"""Write the golden snapshots under tests/data/golden/propulsion_matching/ (run on the host and again in Docker, which
adds `vsp_geometry`). Only for a deliberate re-baseline (the last: 2026-12-21, the gust-flutter branch's merge of
master (payload placement, PR #2), recorded in docs/superpowers/plans/2026-12-16-gust-flutter-notes.md; before it
2026-12-20, gust-flutter Task 17, the V_C gust cases and flutter-driven tubes; 2026-12-17, Task 11c: the G1 references
carry the NextVision Raptor, and a shallow wing root takes the WR-01 fallback bolt and pin; 2026-12-15, payload
placement Phase A: internal payloads inside the pod, the pod sized for them, the kit's belly window; both in
docs/superpowers/plans/2026-12-15-payload-placement-rebaseline-notes.md. Before them the later-queue re-baselines,
2026-12-05 kit-fix Step 2 / Task 12, kit-fix Step 1, 2026-12-02 electrical/avionics phase 2 and 2026-11-25
propulsion matching phase 1); otherwise a changed snapshot means the code is wrong.

    .venv/bin/python scripts/regenerate_layout_golden.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.golden import GOLDEN_DIR, KIT_CASES, SIZING_CASES, snapshot  # noqa: E402


def main() -> None:
    for case in (*SIZING_CASES, *KIT_CASES):
        folder = GOLDEN_DIR / case
        folder.mkdir(parents=True, exist_ok=True)
        for key, text in snapshot(case).items():
            (folder / f"{key}.json").write_text(text)
            print(f"[golden] {case}/{key}.json ({len(text)} chars)")


if __name__ == "__main__":
    main()
