"""Sourced gust, flutter and crosswind figures (AEP-83 Ed A, CS-VLA, NACA TN 4197): values, citations, design speeds."""

import math

import pytest

from src.schemas.requirements import OperationalRequirements
from src.tools.sizing.aero_model import VNE_TO_CRUISE
from src.tools.structures import gust_basis
from src.tools.structures.gust_basis import (
    AEP83_EDITION,
    CROSSWIND_KT,
    CROSSWIND_MS,
    FLUTTER_MARGIN_ON_VD,
    GUST_GRADIENT_CHORDS,
    GUST_UDE_AT_VC_MS,
    GUST_UDE_AT_VC_MS_BASIS,
    GUST_UDE_AT_VCMAX_MS,
    ISA_SEA_LEVEL_PRESSURE_PA,
    KG_DENOMINATOR_OFFSET,
    KG_NUMERATOR,
    KNOT_MS,
    TN4197_GE_FACTOR,
    TN4197_PANEL_AR_RANGE,
    TN4197_THICKNESS_RANGE,
    TN4197_X_COEFF_PSI,
    ULTIMATE_FOS_HAZARDOUS,
    VCMAX_TO_VD,
    DesignSpeeds,
    default_service_ceiling_m,
    design_speeds,
    figures,
    fos_warning,
)


def test_design_speeds_follow_ul2_1_and_vne_to_cruise():
    s = design_speeds(20.0)
    assert (s.v_c_ms, s.v_d_ms, s.v_cmax_ms) == pytest.approx((20.0, 28.0, 25.2))
    assert s.v_d_ms >= 1.25 * s.v_c_ms  # CS-VLA 335


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_design_speeds_refuse_a_non_positive_cruise(bad):
    with pytest.raises(ValueError):
        design_speeds(bad)


def test_design_speeds_are_immutable():
    with pytest.raises(AttributeError):
        design_speeds(20.0).v_c_ms = 1.0  # type: ignore[misc]
    assert isinstance(design_speeds(20.0), DesignSpeeds)


def test_gust_speeds_are_ed_a_ul5_3():
    assert (GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS) == (15.2, 7.6)
    assert "Ed. A" in GUST_UDE_AT_VC_MS_BASIS and "UL5.3" in GUST_UDE_AT_VC_MS_BASIS
    assert "6096" in GUST_UDE_AT_VC_MS_BASIS and "not applied" in GUST_UDE_AT_VC_MS_BASIS


def test_other_sourced_values_match_the_sources_brief():
    assert AEP83_EDITION == "AEP-83 Ed. A v1, Ratification Draft 1 (2014)"
    assert (VCMAX_TO_VD, FLUTTER_MARGIN_ON_VD, ULTIMATE_FOS_HAZARDOUS) == (0.9, 1.22, 1.5)
    assert (KG_NUMERATOR, KG_DENOMINATOR_OFFSET, GUST_GRADIENT_CHORDS) == (0.88, 5.3, 12.5)
    assert (TN4197_X_COEFF_PSI, TN4197_GE_FACTOR) == (39.3, 6.0)
    assert TN4197_PANEL_AR_RANGE == (0.5, 3.0) and TN4197_THICKNESS_RANGE == (0.01, 0.10)
    assert ISA_SEA_LEVEL_PRESSURE_PA == 101325.0


def test_crosswind_is_ten_knots():
    assert CROSSWIND_KT == 10.0
    assert KNOT_MS == pytest.approx(1852.0 / 3600.0)
    assert CROSSWIND_MS == pytest.approx(5.144, abs=1e-3)
    assert "borrowed" in gust_basis.CROSSWIND_KT_BASIS and "CS-VLA 233" in gust_basis.CROSSWIND_KT_BASIS


def test_fos_warning_only_below_ul2_3():
    assert fos_warning(1.5) is None
    assert fos_warning(2.0) is None
    assert "1.5" in fos_warning(1.25) and "UL2.3" in fos_warning(1.25)


def test_every_figure_names_its_source():
    rows = figures()
    assert len(rows) >= 15
    for name, value, basis in rows:
        assert math.isfinite(value), name
        assert any(tag in basis for tag in ("AEP-83", "CS-VLA", "TN 4197", "ISA", "knot")), name


def test_every_basis_constant_is_listed_in_figures():
    listed = {name for name, _, _ in figures()}
    bases = {n[: -len("_BASIS")] for n in vars(gust_basis) if n.endswith("_BASIS")}
    assert bases <= listed | {"TN4197_PANEL_AR_RANGE", "TN4197_THICKNESS_RANGE"}


def test_default_ceiling_is_the_requirement_default():
    assert default_service_ceiling_m() == 3000.0
    assert default_service_ceiling_m() == OperationalRequirements.model_fields["service_ceiling_m"].default


def test_vd_reuses_the_shared_vne_to_cruise():
    assert design_speeds(10.0).v_d_ms == pytest.approx(VNE_TO_CRUISE * 10.0)
