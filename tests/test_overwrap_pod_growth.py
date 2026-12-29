"""Task 6f2 (ruling 2026-12-18): the pod search keeps widening the pod for the centreline overwrap; the growth it
drives is measured (the pod with the overwrap's fit unchecked is the counterfactual), costed (pod mass and CD0) and
reported in the pod rows (report and results panel) and the run warnings. 6g's critic reads
`SizingOutput.overwrap_pod_growth.growth_m`. A design whose pod the overwrap does not drive is byte-identical."""

from pathlib import Path
from typing import Final

import pytest

pytest.importorskip("build123d")

from src.pipeline import design_warnings  # noqa: E402
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.schemas.state import OverwrapPodGrowth, SizingOutput  # noqa: E402
from src.tools.as_built import closure  # noqa: E402
from src.tools.as_built.pod_growth import (OVERWRAP_GROWTH_LABEL, overwrap_growth_text,  # noqa: E402
                                           overwrap_pod_growth)
from src.tools.fabrication import kit_pod  # noqa: E402
from src.tools.sizing.built_mass import BuiltMass  # noqa: E402
from src.tools.sizing.pod_record import built_pod, record_of  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.ui.electrical_presenters import pod_rows  # noqa: E402
from tests.pod_fixtures import closed_design  # noqa: E402
from tests.reference_designs import CASES, saved_kit_design  # noqa: E402

S = DEFAULT_FABRICATION
# Task 16 (the round kit retired, 2026-12-29): a round pod gets no kit, so no pod search and no overwrap growth on it.
# The round search's growth tests (g1_hand's default pod, g1 at n 6.3, the undriven g1 at root x1.09, the costing on a
# round pod and the live round g1_hand) went with it; a flat pod's growth and its cost:
# test_kit_pod_flat::test_the_growth_for_the_wrap_is_a_flat_pods_width_and_costs_skin and
# ::test_a_pod_as_the_contents_leave_it_fits_the_kit_unless_the_wrap_does_not; no growth where the battery sets the
# width: test_pod_switch::test_a_design_whose_battery_sets_the_width_has_no_growth.


@pytest.fixture(scope="module")
def g1_hand() -> tuple:
    """The old saved g1_hand record (g1_hand_custom): its sizing record only, for the record and text tests."""
    _, sizing, bom = saved_kit_design("g1_hand_custom")
    return sizing, bom


@pytest.fixture(scope="module")
def g1_flat() -> tuple:
    """g1 as the closure closed it on its flat pod (tests/data/closed_designs) and a built mass on its built pod."""
    sizing, bom = closed_design("g1")
    pod = built_pod(sizing)
    return sizing, bom, BuiltMass({}, pod, pod.width_m)


def test_sizings_own_pod_is_never_overwrap_growth(monkeypatch: pytest.MonkeyPatch, g1_flat: tuple) -> None:
    """The pod without the overwrap is at least the pod sizing's contents ask for: what sizing gave is not the
    overwrap's growth (Task 16: on g1's flat pod; it was saved g1_hand's round pod)."""
    sizing, bom, built = g1_flat
    contents_m = sizing.contents_pod_width_m
    assert contents_m is not None and contents_m < built.pod.width_m
    # the search's pod without the overwrap, narrower than the contents' pod
    narrow = PodShape.flat(0.05, built.pod.height_m, built.pod.length_m, built.pod.nose_length_m)
    monkeypatch.setattr(kit_pod, "overwrap_free_pod", lambda *_, **__: narrow)
    growth = overwrap_pod_growth(sizing, bom, CASES["g1"], S, built)
    assert growth is not None and growth.pod_without_m == pytest.approx(contents_m)
    wide = sizing.model_copy(update={"pod": record_of(built.pod), "contents_pod_width_m": built.pod.width_m})
    assert overwrap_pod_growth(wide, bom, CASES["g1"], S, built) is None


GROWTH: Final[OverwrapPodGrowth] = OverwrapPodGrowth(pod_without_m=0.1743, pod_m=0.1910, mass_kg=0.021,
                                                     cd0_delta=0.0004)


def test_the_sizing_record_carries_the_growth_and_leaves_no_key_without_it(g1_hand: tuple) -> None:
    sizing, _ = g1_hand
    assert sizing.overwrap_pod_growth is None and "overwrap_pod_growth" not in sizing.model_dump_json()
    grown = sizing.model_copy(update={"overwrap_pod_growth": GROWTH})
    again = SizingOutput.model_validate_json(grown.model_dump_json())
    assert again.overwrap_pod_growth == GROWTH and again.overwrap_pod_growth.growth_m == pytest.approx(0.0167)


def test_the_growth_text_states_both_pods_and_its_cost() -> None:
    text = overwrap_growth_text(GROWTH, 0.04)
    assert text == ("174.3 → 191.0 mm (+16.7 mm) in the kit pod search at the default wing station, so the "
                    "centreline overwrap fits between the wing-box plates; cost about +21 g of pod (at the kit pod's 1.54 kg/m² "
                    "areal density, frozen 2026-12-29) and CD0 +0.00040 (+1.0 %)")  # Task 16: was "scripts/derive_kit_pod_density.py"


def test_the_pod_rows_and_the_warnings_name_the_overwrap(g1_hand: tuple) -> None:
    sizing, _ = g1_hand
    plain_rows, plain_warnings = pod_rows(sizing, None), design_warnings(sizing, None, None)
    grown = sizing.model_copy(update={"overwrap_pod_growth": GROWTH})
    text = overwrap_growth_text(GROWTH, sizing.cd0)
    assert pod_rows(grown, None) == [*plain_rows, (OVERWRAP_GROWTH_LABEL, text)]
    assert design_warnings(grown, None, None) == (*plain_warnings, f"Pod widened for the centreline overwrap: {text}.")
    assert all(OVERWRAP_GROWTH_LABEL not in row[0] for row in plain_rows)


def test_the_closure_books_the_growth_once_on_the_closed_design(monkeypatch: pytest.MonkeyPatch,
                                                                 g1_flat: tuple) -> None:
    """Measured once, on the closed design (review M-5), not on every pass; none without a kit (Task 16: on g1's flat
    built pod; it was saved g1_hand's round one)."""
    sizing, bom, built = g1_flat
    calls: list[float] = []

    def measured(_sizing: object, _bom: object, _req: object, _settings: object, kit: BuiltMass) -> OverwrapPodGrowth:
        calls.append(kit.pod.width_m)
        return GROWTH

    monkeypatch.setattr(closure, "overwrap_pod_growth", measured)
    inputs = closure._Inputs(CASES["g1"], {}, DEFAULT_ASSUMPTIONS, S, Path("unused.db"))
    closed = closure.ClosedDesign(sizing, bom, built, 3, ("structure", "margins"))
    assert closure._with_overwrap_growth(closed, inputs).sizing.overwrap_pod_growth == GROWTH
    assert calls == [built.pod.width_m]
    no_kit = closure.ClosedDesign(sizing, bom, None, 3, ("structure", "margins"))
    assert closure._with_overwrap_growth(no_kit, inputs) is no_kit and len(calls) == 1
