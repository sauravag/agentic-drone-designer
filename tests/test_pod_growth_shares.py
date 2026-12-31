"""Master merge (gust-flutter branch x payload placement): a kit pod that grows both for an internal payload (payload
placement's `payload_fit`, spec decision 4) and for the centreline overwrap (gust-flutter Task 6f2,
`pod_growth.overwrap_pod_growth`) states each growth as its own share of one chain of pods: the payload's line runs
from the pod the other parts need to the pod without the overwrap's growth, and the overwrap's line from there to the
built pod. Neither line claims the other's growth."""

import pytest

build123d = pytest.importorskip("build123d")

from src.schemas.state import OverwrapPodGrowth, SizingOutput  # noqa: E402
from src.tools.aero_cad.payload_fit import growth_text, payload_pod_growth, pod_growth_row_text  # noqa: E402
from src.tools.as_built.pod_growth import overwrap_growth_warning  # noqa: E402
from src.units import MM_PER_M  # noqa: E402
from tests.test_payload_pod_growth import _hyperspectral  # noqa: E402

OVERWRAP_GROWTH_M = 0.020  # a constructed overwrap growth on top of the payload's pod (test input only)


def _kit_with_both(round_designs: dict) -> tuple:
    """g1 with the hyperspectral Custom payload, as a kit closure would book it: its built pod is the payload's pod
    plus OVERWRAP_GROWTH_M that the overwrap drove (constructed, as test_flown_pod_quotes_the_built_pod builds its
    kit pod)."""
    req, (sizing, bom) = _hyperspectral(round_designs)
    free = payload_pod_growth(sizing, bom, req)
    assert free is not None
    without = free.with_payload_m.width_m
    built = without + OVERWRAP_GROWTH_M
    overwrap = OverwrapPodGrowth(pod_without_m=without, pod_m=built, mass_kg=0.010, cd0_delta=0.0005)
    kit: SizingOutput = sizing.model_copy(update={"built_pod_diameter_m": built,
                                                  "kit_pod_anchor_m": free.base_m.width_m,
                                                  "built_pod_length_m": free.with_payload_m.length_m,
                                                  "overwrap_pod_growth": overwrap})
    return req, kit, bom, without, built


def test_the_payload_share_ends_where_the_overwrap_share_starts(round_designs: dict) -> None:
    req, kit, bom, without, built = _kit_with_both(round_designs)
    growth = payload_pod_growth(kit, bom, req)
    assert growth is not None
    # not the built pod: the overwrap's growth is its own
    assert growth.with_payload_m.width_m == pytest.approx(without)
    assert growth.overwrap_pod_m == pytest.approx(built)
    payload_line, overwrap_line = growth_text(growth, kit), overwrap_growth_warning(kit)
    assert overwrap_line is not None
    assert f"{without * MM_PER_M:.1f} → {built * MM_PER_M:.1f} mm" in overwrap_line  # the overwrap's share
    assert f"needs {without * MM_PER_M:.0f} ×" in payload_line and "is built at" not in payload_line
    assert f"the centreline overwrap then widens the pod on to {built * MM_PER_M:.0f} mm" in payload_line
    assert "the centreline overwrap then widens" in pod_growth_row_text(growth)  # the results row says the same


def test_without_an_overwrap_growth_the_payload_line_owns_the_built_pod(round_designs: dict) -> None:
    req, kit, bom, without, built = _kit_with_both(round_designs)
    plain = kit.model_copy(update={"overwrap_pod_growth": None})
    growth = payload_pod_growth(plain, bom, req)
    assert growth is not None and growth.overwrap_pod_m is None
    assert growth.with_payload_m.width_m == pytest.approx(built)
    assert f"is built at {built * MM_PER_M:.0f} ×" in growth_text(growth, plain)
    assert "overwrap" not in growth_text(growth, plain) and overwrap_growth_warning(plain) is None
