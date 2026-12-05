"""Gate: the step-1 FPV reference design (`fpv7_scout`, ruling FR-28: 7 in only) is unchanged. The stored snapshots
under tests/data/golden/fpv/ were written by scripts/regenerate_fpv_golden.py; if one fails, the code is wrong."""

import pytest

from src.schemas.fpv_catalog.motors import PROPULSION_GAPS
from src.schemas.fpv_requirements import FpvRequirements
from src.tools.fpv.limits import FpvSizingError
from src.tools.fpv.sizing import CALIBRATED_PROPELLER_GAP, size_fpv
from tests.golden import FPV_GOLDEN_DIR, FPV_SNAPSHOT_KEYS, fpv_snapshot
from tests.reference_designs import FPV7_SCOUT, FPV_CASES, FPV_REFERENCE_BASIS

STORED_FPV = sorted(FPV_GOLDEN_DIR.glob("*/*.json"))
FIVE_INCH_SIZE_IN = 5
USER_STATED_FIELD = "flight_time_min"


@pytest.fixture(scope="module")
def snapshots() -> dict[str, dict[str, str]]:
    return {}  # case -> snapshot, filled lazily so each case is computed once


@pytest.mark.parametrize("path", STORED_FPV, ids=[f"{p.parent.name}-{p.stem}" for p in STORED_FPV])
def test_fpv_reference_outputs_unchanged(path, snapshots):
    case = path.parent.name
    if case not in snapshots:
        snapshots[case] = fpv_snapshot(case)
    assert snapshots[case][path.stem] == path.read_text()


def test_every_fpv_snapshot_is_stored():
    stored = {c: {p.stem for p in (FPV_GOLDEN_DIR / c).glob("*.json")} for c in FPV_CASES}
    assert stored == {c: set(FPV_SNAPSHOT_KEYS) for c in FPV_CASES}
    assert {p.name for p in FPV_GOLDEN_DIR.iterdir()} == set(FPV_CASES)


def test_step_1_has_only_the_7_inch_scout_reference():
    assert set(FPV_CASES) == {"fpv7_scout"} and FPV_CASES["fpv7_scout"] is FPV7_SCOUT


def test_fpv7_scout_meets_its_goals():
    s = size_fpv(FPV7_SCOUT)
    assert s.prop_size_in == 7 and s.gps_name
    assert s.flight_time_min >= s.flight_time_min_required and s.thrust_to_weight >= s.thrust_to_weight_min


def test_reference_basis_is_sourced_or_user_stated():
    for fields in FPV_REFERENCE_BASIS.values():
        for basis in fields.values():
            assert basis.startswith(("sourced: https://", "user-stated"))


def test_scout_flight_time_is_labelled_user_stated_and_set_on_the_requirement():
    assert FPV7_SCOUT.flight_time_min is not None
    assert FPV_REFERENCE_BASIS["fpv7_scout"][USER_STATED_FIELD].startswith("user-stated")
    assert FPV_REFERENCE_BASIS["fpv7_scout"]["thrust_to_weight_min"].startswith("sourced: https://")
    assert FPV7_SCOUT.thrust_to_weight_min is None  # the sourced default (3.0) applies


def test_5_inch_freestyle_is_refused_naming_the_missing_calibrated_prop():
    req = FpvRequirements(mission_name="FPV 5-inch freestyle", fpv_profile="freestyle",
                          prop_size_in=FIVE_INCH_SIZE_IN)
    with pytest.raises(FpvSizingError) as caught:
        size_fpv(req)
    assert PROPULSION_GAPS[(CALIBRATED_PROPELLER_GAP, FIVE_INCH_SIZE_IN)] in str(caught.value)
