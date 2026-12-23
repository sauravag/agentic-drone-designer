"""Pod search characterisation (plan ruling K8, settled by ruling K-49).

The kit pod search steps the POD_GROWTH_STEP grid from its anchor, stops at the first grid pod at which the kit
builds and bisects only between it and the refused grid pod just below. That is the whole-grid scan K8 asked for:
it returns a passing pod no larger than the smallest passing grid pod, never a refused one, even when the kit checks
are not monotonic in the diameter (pinned on a synthetic non-monotonic gate). On the MT11 EPP pod (the case K8 named)
no grid pod within the MAX_POD_GROWTH cap builds the kit; since ruling K-52 the search also tries the cap pod itself,
where it does build, and that pod is pinned here exactly."""

import tempfile
from functools import cache
from pathlib import Path
from typing import Optional

import pytest

pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.fabrication import kit_pod  # noqa: E402
from src.tools.fabrication.kit_gate import kit_refusal  # noqa: E402
from src.tools.fabrication.kit_pod import (  # noqa: E402
    MAX_POD_GROWTH,
    POD_GROWTH_STEP,
    _slider_fit_diameter_m,
    kit_pod as search_kit_pod,
    round_pod_for,
)
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.ui.examples import G1_EPP_HAND  # noqa: E402
from tests.reference_designs import G1_EPP_HAND_GUST_RATING_MS, rated  # noqa: E402

MT11_PAYLOAD_MODEL = "SIYI UniPod MT11"
MAX_GATE_CALLS = 25  # K8: the whole-grid scan was costed at about 21 kit_refusal calls
# K-49: the MT11 EPP pod at HEAD (3.351 kg, sized pod 117.6 mm, cap 176.4 mm): refused at every grid pod; the search
# settles on the smallest pod refused only by the check that still refuses at the cap (the payload's crutch rail).
# Task 8: K-52 -- the search also tries the cap pod (176.37 mm), between the last grid pod and the next; the MT11 EPP
# kit builds there (from 176.2 mm), and the bisection's 0.5 mm tolerance stops at the cap itself.
# Task 17 re-pins: the design at g1_epp_hand's 9.0 m/s rating (cap 177.17 mm); task17-logs/e/mt11-rated-values.log
MT11_POD_M = 0.1763862947741765  # was the cap, 0.17636871673438473 (Task 8: K-52; was 161.4 mm, refused)
MT11_LAST_REFUSED_POD_M = 0.1762  # Task 17: refused at 176.2 mm, builds from 176.3 mm (Task 8: 176.1 / 176.2 mm)
RAIL_DROP_PODS_M = (0.174, 0.175, 0.176)  # where the reported rail once fell 7.9 -> 2.4 mm (Task 8 probe)
# Task 8: K-51 -- the rails' sliver tips are trimmed, so the payload rail refuses only while it never reaches 8 mm;
# the MT11 EPP kit builds from 176.2 mm, in the cap's last 0.17 mm, between grid pods (see the notes).
MT11_FIRST_BUILT_POD_M = 0.1763  # Task 17 re-pin (was 176.2 mm)
# A synthetic non-monotonic gate on a 100 mm start / 150 mm cap: refused below 121 mm, a pass band 121-124 mm (holding
# the 121.9 mm grid pod), refused 124-135 mm, then passing again; and a refused band 120.0-121.0 mm inside the final
# bracket with a pass sliver 119.6-120.0 mm under it.
START_M, CAP_M = 0.10, 0.15
PASS_BANDS_M = ((0.1196, 0.1200), (0.1210, 0.1240), (0.1350, 1.0))


def pod_grid(sizing: SizingOutput, bom: SelectedBOM) -> tuple[float, ...]:
    """The pods the kit gate steps through: from its anchor (the slider-fit pod, never below the sized/COTS pod) by
    POD_GROWTH_STEP up to the MAX_POD_GROWTH cap over the sized/COTS pod (as `kit_pod.kit_pod` sets them)."""
    base: float = components.required_fuselage_diameter_m(sizing, bom)
    start: float = max(base, sizing.fuselage_diameter_m)
    anchor: float = max(_slider_fit_diameter_m(sizing, bom, base, start, DEFAULT_FABRICATION), start)
    return _grid(anchor, start * MAX_POD_GROWTH)


def _grid(anchor_m: float, cap_m: float) -> tuple[float, ...]:
    grid: list[float] = []
    d: float = anchor_m
    while d <= cap_m:
        grid.append(d)
        d *= 1.0 + POD_GROWTH_STEP
    return tuple(grid)


@cache
def _mt11_design() -> tuple[SizingOutput, SelectedBOM]:
    """The EPP hand-launch reference carrying the MT11, sized with the propulsion match, its BOM from a freshly
    seeded catalogue."""
    req = G1_EPP_HAND.model_copy(update={"payload_model": MT11_PAYLOAD_MODEL})
    # Task 17 group (e): at the full V_C gust no pod up to the cap builds this kit (the centreline overwrap, 112 mm,
    # does not fit the 83 mm plates), so it is sized at g1_epp_hand's gust rating (Task 6 decision A), where the
    # K-52 premise holds again: no grid pod builds, the cap does (task17-logs/e/mt11-probe.log, mt11-rating-probe.log)
    sizing: SizingOutput = size_aircraft(req, rated(G1_EPP_HAND_GUST_RATING_MS))
    db_path: Path = seed_database(Path(tempfile.mkdtemp(prefix="mt11_pod_")) / "catalog.db")
    return sizing, select_bom(db_path, component_needs(sizing, req))


@pytest.fixture(scope="module")
def mt11_design() -> tuple[SizingOutput, SelectedBOM]:
    return _mt11_design()


def _synthetic_refusal(d: float) -> Optional[str]:
    return None if any(lo <= d < hi for lo, hi in PASS_BANDS_M) else f"{d * 1e3:.1f} mm pod: C-1 rail too narrow"


def test_non_monotonic_gate_returns_the_smallest_passing_grid_pod(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[float] = []

    def counted(_sizing: object, _bom: object, pod: PodShape, _settings: object, **_: object) -> Optional[str]:
        calls.append(pod.width_m)
        return _synthetic_refusal(pod.width_m)

    monkeypatch.setattr(kit_pod, "round_pod_for", lambda _s, _b, d: PodShape.round_pod(d, 1.0))
    monkeypatch.setattr(kit_pod, "kit_refusal", counted)
    chosen = kit_pod._kit_gate_diameter_m(None, None, START_M, CAP_M, DEFAULT_FABRICATION)  # type: ignore[arg-type]
    grid = _grid(START_M, CAP_M)
    smallest_passing = min(d for d in grid if _synthetic_refusal(d) is None)
    assert _synthetic_refusal(chosen) is None  # never a refused pod
    assert chosen <= smallest_passing
    assert all(_synthetic_refusal(d) is not None for d in grid if d < chosen)
    assert len(calls) <= MAX_GATE_CALLS


def test_mt11_epp_pod_builds_just_under_the_cap(mt11_design) -> None:
    """K-49: no grid pod up to the cap builds the MT11 EPP kit. Task 8: K-52 -- the cap pod itself does, so the search
    returns the smallest building pod between the last grid pod and the cap (it used to refuse at 161.4 mm)."""
    sizing, bom = mt11_design

    def refusal_at(diameter_m: float) -> Optional[str]:
        return kit_refusal(sizing, bom, round_pod_for(sizing, bom, diameter_m), DEFAULT_FABRICATION)
    assert all(refusal_at(d) is not None for d in pod_grid(sizing, bom))
    chosen = search_kit_pod(sizing, bom).pod.width_m
    assert chosen == pytest.approx(MT11_POD_M, rel=1e-9)
    assert refusal_at(chosen) is None and refusal_at(MT11_LAST_REFUSED_POD_M) is not None


def test_cap_pod_is_tried_when_no_grid_pod_builds(monkeypatch: pytest.MonkeyPatch) -> None:
    """Task 8: K-52 -- a kit that builds only in the band between the last grid pod and the cap is found there."""
    band_start = CAP_M - 0.001
    monkeypatch.setattr(kit_pod, "round_pod_for", lambda _s, _b, d: PodShape.round_pod(d, 1.0))
    monkeypatch.setattr(kit_pod, "kit_refusal",
                        lambda _s, _b, pod, _f, **_: None if pod.width_m >= band_start else "C-1: rail too narrow")
    chosen = kit_pod._kit_gate_diameter_m(None, None, START_M, CAP_M, DEFAULT_FABRICATION)  # type: ignore[arg-type]
    assert band_start <= chosen <= band_start + kit_pod.POD_DIAMETER_TOLERANCE_M


def _rail_mm(refusal: Optional[str]) -> float:
    assert refusal is not None and "side rail beside the payload" in refusal, refusal
    return float(refusal.split(" is ")[1].split(" mm")[0])


def test_reported_payload_rail_grows_with_the_pod_until_the_kit_builds(mt11_design) -> None:
    """The rail refusal no longer jumps with the probes (Task 8 root cause: it reported the first probe under the
    minimum, and the rails' sliver tips counted only when they fell on a probe). Task 8: K-51 -- with the tips trimmed
    the refusal is the widest the rail gets (it never reaches 8 mm), growing with the pod, and the kit builds once it
    does."""
    sizing, bom = mt11_design
    pods = [round_pod_for(sizing, bom, d) for d in RAIL_DROP_PODS_M]
    rails = [_rail_mm(kit_refusal(sizing, bom, pod, DEFAULT_FABRICATION)) for pod in pods]
    assert rails == sorted(rails) == [6.9, 7.4, 7.9]  # Task 17 re-pin at the 9.0 m/s rating (was [7.0, 7.4, 7.9])
    assert kit_refusal(sizing, bom, round_pod_for(sizing, bom, MT11_FIRST_BUILT_POD_M), DEFAULT_FABRICATION) is None
