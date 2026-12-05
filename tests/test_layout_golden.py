"""Gate: every reference output is unchanged.

The stored snapshots were re-baselined deliberately in airframe-layout phase 2 (explicit boom tubes and boom drag)
and again on 2026-11-25 for propulsion matching (scripts/regenerate_layout_golden.py; what moved and why:
docs/superpowers/plans/2026-11-24-propulsion-rebaseline-notes.md). If one of these fails, the code is wrong: fix the
code, never the snapshot.
"""

import pytest

from tests.golden import GOLDEN_DIR, snapshot, stored_snapshot

VSP_KEYS = ("sizing", "layout", "params", "jsbsim", "kit", "vsp_geometry")
EXPECTED = {**{case: set(VSP_KEYS) for case in ("g1", "g2")}, "g3": {"sizing", "layout"}, "g1_kit": {"kit"}}
STORED = sorted(GOLDEN_DIR.glob("*/*.json"))
# Task 7 (kit-fix, K-40..K-42): these kit snapshots move (g1's anti-rotation pin at 40 % chord on the 3 mm rod, the
# wing-box plates ending aft of the bolt). Task 8 (K-51) moves them again: the crutch's nose rail slivers are trimmed
# (g1's C-1 is 586.8 mm and no longer split). Goldens regenerate only at the Task 12 re-baseline (K-31); strict, so Task 12
# must regenerate them (an unexpected pass fails).
MOVED_AT_TASK_12: frozenset[str] = frozenset({"g1-kit", "g1_kit-kit"})


def _param(path):
    test_id = f"{path.parent.name}-{path.stem}"
    marks = [pytest.mark.xfail(strict=True, reason="Tasks 7 and 8 (K-40..K-42, K-51): kit golden regenerated at the Task 12 re-baseline")] \
        if test_id in MOVED_AT_TASK_12 else []  # Task 8 (K-51): their crutch noses are trimmed too
    return pytest.param(path, id=test_id, marks=marks)


@pytest.fixture(scope="module")
def snapshots() -> dict[str, dict[str, str]]:
    return {}  # case -> snapshot, filled lazily so each case is computed once


@pytest.mark.parametrize("path", [_param(p) for p in STORED])
def test_reference_outputs_unchanged(path, snapshots):
    case, key = path.parent.name, path.stem
    if key == "vsp_geometry":
        pytest.importorskip("openvsp")
    if case not in snapshots:
        snapshots[case] = snapshot(case)
    stored = path.read_text()
    assert snapshots[case][key] == (stored_snapshot(stored) if key == "sizing" else stored)


def test_every_expected_snapshot_is_stored():
    stored = {case: {p.stem for p in (GOLDEN_DIR / case).glob("*.json")} for case in EXPECTED}
    assert stored == EXPECTED
    assert {p.name for p in GOLDEN_DIR.iterdir()} == set(EXPECTED)
