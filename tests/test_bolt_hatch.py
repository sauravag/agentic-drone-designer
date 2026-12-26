"""The wing bolt stands where its own hatch reaches it (ruling R2 of Task 13e, fix round 1).

The retired g1_vtail's settled kit was not ready: with the battery behind the wing box the bolts get an opening of their own, which
starts LEAST_LAP_M (the nut strip's lap) behind the aft socket former F-03; the bolt stood 4.1 mm behind F-03's aft face
(its washer from 316.6 mm), the opening from 324.5 mm. The wing box now places the bolt at least F-03's aft face +
LEAST_LAP_M + the washer's radius + HATCH_CLEARANCE_M aft: a station closer is refused, and the station search (K-45),
with every check it runs at a station, takes the next. Flat pods only: round designs keep their results."""

from types import SimpleNamespace
from typing import Any

import pytest

from src.tools.fabrication import bolt_hatch
from src.tools.fabrication.bolt_hatch import HATCH_CLEARANCE_M, LEAST_LAP_M, bolt_hatch_reason, least_bolt_x_m
from src.tools.fabrication.hatch import HATCH_CLEARANCE_M as HATCH_OWN, LEAST_LAP_M as LAP_OWN

FORMER_T = 0.003
WASHER = 0.007


def _layout(is_round: bool = False) -> Any:
    return SimpleNamespace(pod=SimpleNamespace(is_round=is_round))


def _spar() -> Any:
    return SimpleNamespace(bolt=SimpleNamespace(size=SimpleNamespace(washer_diameter_m=WASHER), chord_fraction=0.375))


def _settings() -> Any:
    return SimpleNamespace(sheet_for=lambda family: SimpleNamespace(thickness_m=FORMER_T))


def _place(monkeypatch: pytest.MonkeyPatch, bolt_x_m: float) -> None:
    monkeypatch.setattr(bolt_hatch, "mount_stations", lambda layout, spar: (0.2753, 0.313, 0.3488))
    holes = SimpleNamespace(bolt=SimpleNamespace(x_m=bolt_x_m))
    monkeypatch.setattr(bolt_hatch, "wing_box_mount", lambda layout, spar, settings: SimpleNamespace(holes=holes))


def test_the_hatch_keeps_its_own_lap_and_clearance() -> None:
    assert (HATCH_OWN, LAP_OWN) == (HATCH_CLEARANCE_M, LEAST_LAP_M)


def test_the_least_place_is_the_former_face_the_lap_the_washer_and_the_clearance(monkeypatch: pytest.MonkeyPatch) -> None:
    _place(monkeypatch, 0.3201)
    assert least_bolt_x_m(_layout(), _spar(), _settings()) == pytest.approx(
        0.313 + FORMER_T + LEAST_LAP_M + 0.5 * WASHER + HATCH_CLEARANCE_M)


def test_a_bolt_4_mm_behind_f03_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _place(monkeypatch, 0.3201)
    reason = bolt_hatch_reason(_layout(), _spar(), _settings())
    assert reason is not None and "37.5 % chord" in reason and "4.1 mm" in reason and "14.0 mm" in reason


def test_a_bolt_far_enough_aft_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    _place(monkeypatch, 0.313 + FORMER_T + LEAST_LAP_M + 0.5 * WASHER + HATCH_CLEARANCE_M + 1e-6)
    assert bolt_hatch_reason(_layout(), _spar(), _settings()) is None


def test_a_round_pod_has_no_such_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    _place(monkeypatch, 0.3201)
    assert bolt_hatch_reason(_layout(is_round=True), _spar(), _settings()) is None
