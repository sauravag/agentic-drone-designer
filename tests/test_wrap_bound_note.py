"""The wing joint's wrap length is an upper bound over the spars its rounds tried, and where that bound is what widened
a pod the report says so with the figures (rb-faults (f), ruling of 2026-12-29: inform, do not optimise)."""

import pytest

from src.schemas.state import OverwrapPodGrowth


def test_the_line_gives_the_bound_the_wrap_cut_and_the_excess_by_hand():
    """A pod widened from 95.0 to 102.0 mm for a wrap bound of 82.0 mm where the kit cuts 64.8 mm: 17.2 mm over."""
    from src.agent.report_pod import wrap_bound_line  # noqa: PLC0415

    growth = OverwrapPodGrowth(pod_without_m=0.095, pod_m=0.102, mass_kg=0.004, cd0_delta=0.0001,
                               wrap_bound_m=0.0820, wrap_cut_m=0.0648)
    line = wrap_bound_line(growth)
    assert line is not None
    assert "82.0 mm" in line and "64.8 mm" in line and "17.2 mm" in line and "upper bound" in line


def test_no_line_without_the_figures_or_when_the_bound_is_the_wrap_cut():
    from src.agent.report_pod import wrap_bound_line  # noqa: PLC0415

    bare = OverwrapPodGrowth(pod_without_m=0.095, pod_m=0.102, mass_kg=0.004, cd0_delta=0.0001)
    assert wrap_bound_line(bare) is None
    same = bare.model_copy(update={"wrap_bound_m": 0.0648, "wrap_cut_m": 0.0648})
    assert wrap_bound_line(same) is None


def test_a_record_without_the_figures_is_written_as_before():
    bare = OverwrapPodGrowth(pod_without_m=0.095, pod_m=0.102, mass_kg=0.004, cd0_delta=0.0001)
    assert set(bare.model_dump()) == {"pod_without_m", "pod_m", "mass_kg", "cd0_delta"}


def test_g1s_kit_cuts_a_shorter_wrap_than_its_joint_asks_for():
    """By hand, g1 on its 110 mm built pod: the joint's bound is the strength-only spar's 82.0 mm (14 mm sleeve, five
    layers, 41.0 mm laps); the kit's own spar has a 16 mm sleeve and four layers, so it cuts 2 x 32.41 = 64.8 mm."""
    pytest.importorskip("build123d")
    from src.tools.as_built.pod_growth import wrap_cut_m  # noqa: PLC0415
    from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: PLC0415
    from src.tools.sizing.pod_shape import PodShape  # noqa: PLC0415
    from tests.pod_fixtures import closed_design  # noqa: PLC0415

    sizing, bom = closed_design("g1")
    assert sizing.wing_joint is not None and sizing.wing_joint.wrap_length_m == pytest.approx(0.08237, abs=1e-5)
    assert wrap_cut_m(sizing, bom, PodShape.flat(0.110, 0.112, 0.759), S) == pytest.approx(0.06499, abs=1e-5)
