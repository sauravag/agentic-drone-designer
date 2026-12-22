"""NACA TN 4197 flutter estimate against AEP-83 UL.8.

Hand-worked case: A = 2, t/c = 0.1, lambda = 1, sea level: X = 39.3*8/(0.001*4) = 78,600 psi; G_E = X gives Vf = a.
"""

import math

import pytest

from src.tools.fabrication.load_case_basis import PSI_TO_PA
from src.tools.sizing.aero_model import air_properties, speed_of_sound_ms
from src.tools.structures import flutter
from src.tools.structures.flutter import (
    FlutterEstimate,
    PanelGeometry,
    effective_shear_modulus_pa,
    estimate_flutter,
    flutter_parameter_pa,
    flutter_speed_ms,
    in_calibrated_range,
    pressure_ratio,
    required_flutter_speed_ms,
)
from src.tools.structures.gust_basis import FLUTTER_MARGIN_ON_VD, VNE_TO_CRUISE

PANEL = PanelGeometry(length_m=0.4, mid_chord_m=0.2, thickness_ratio=0.1, taper_ratio=1.0)
X_HAND_PA = 78_600 * PSI_TO_PA


def test_eq18_hand_worked_case_flutters_at_the_speed_of_sound():
    assert PANEL.aspect_ratio == pytest.approx(2.0)
    assert flutter_parameter_pa(2.0, 0.1) == pytest.approx(X_HAND_PA)
    assert flutter_speed_ms(X_HAND_PA, PANEL, 0.0) == pytest.approx(speed_of_sound_ms(0.0))


def test_four_times_the_modulus_doubles_the_flutter_speed():
    base = flutter_speed_ms(X_HAND_PA, PANEL, 0.0)
    assert flutter_speed_ms(4 * X_HAND_PA, PANEL, 0.0) == pytest.approx(2 * base)


def test_quarter_pressure_doubles_the_flutter_speed(monkeypatch):
    base = flutter_speed_ms(X_HAND_PA, PANEL, 0.0)
    monkeypatch.setattr(flutter, "pressure_ratio", lambda altitude_m: 0.25)
    assert flutter_speed_ms(X_HAND_PA, PANEL, 0.0) == pytest.approx(2 * base)


def test_taper_ratio_enters_as_lambda_plus_one_over_two():
    tapered = PanelGeometry(length_m=0.4, mid_chord_m=0.2, thickness_ratio=0.1, taper_ratio=0.5)
    # (lambda + 1)/2 = 0.75 -> Vf rises by 1/sqrt(0.75)
    assert flutter_speed_ms(X_HAND_PA, tapered, 0.0) == pytest.approx(speed_of_sound_ms(0.0) / math.sqrt(0.75))


def test_pressure_ratio_is_isa_and_falls_with_altitude():
    assert pressure_ratio(0.0) == pytest.approx(1.0)
    assert 0.6 < pressure_ratio(3000.0) < 0.8


def test_eq12_effective_modulus():
    assert effective_shear_modulus_pa(1.0, 0.2, 0.02) == pytest.approx(6 / (0.2 * 8e-6))


def test_required_speed_is_1_22_vd_in_tas():
    v_cruise = 20.0
    sea_level = FLUTTER_MARGIN_ON_VD * VNE_TO_CRUISE * v_cruise
    assert required_flutter_speed_ms(v_cruise, 0.0) == pytest.approx(sea_level)
    rho0, rho = air_properties(0.0)[0], air_properties(3000.0)[0]
    assert required_flutter_speed_ms(v_cruise, 3000.0) == pytest.approx(sea_level * math.sqrt(rho0 / rho))
    assert required_flutter_speed_ms(v_cruise, 3000.0) > sea_level


def _panel(length_m=0.75, thickness_ratio=0.10):  # chord 0.25 m: 0.75/0.25 is exactly 3.0 in binary floating point
    return PanelGeometry(length_m=length_m, mid_chord_m=0.25, thickness_ratio=thickness_ratio, taper_ratio=1.0)


def test_range_edges_are_inclusive():
    assert in_calibrated_range(_panel(length_m=0.75))  # AR exactly 3.0, t/c 0.10
    assert not in_calibrated_range(_panel(length_m=0.7525))  # AR 3.01
    assert in_calibrated_range(_panel(length_m=0.125))  # AR exactly 0.5
    assert not in_calibrated_range(_panel(length_m=0.1125))  # AR 0.45
    assert in_calibrated_range(_panel(thickness_ratio=0.01))
    assert not in_calibrated_range(_panel(thickness_ratio=0.009))
    assert not in_calibrated_range(_panel(thickness_ratio=0.11))


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
@pytest.mark.parametrize("field", ["length_m", "mid_chord_m", "thickness_ratio", "taper_ratio"])
def test_bad_geometry_raises(field, bad):
    kwargs = dict(length_m=0.4, mid_chord_m=0.2, thickness_ratio=0.1, taper_ratio=1.0)
    kwargs[field] = bad
    with pytest.raises(ValueError):
        PanelGeometry(**kwargs)


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_bad_stiffness_raises(bad):
    with pytest.raises(ValueError):
        estimate_flutter("wing", bad, PANEL, 20.0, 0.0)


def test_estimate_reports_margin_and_shortfall():
    stiff = estimate_flutter("wing", 1.0e6, PANEL, 20.0, 0.0)
    assert isinstance(stiff, FlutterEstimate)
    assert stiff.gated and stiff.surface == "wing"
    assert stiff.passes and stiff.margin >= 1.0 and stiff.shortfall_ms == 0.0
    soft = estimate_flutter("wing", 1.0e-3, PANEL, 20.0, 0.0)
    assert not soft.passes and soft.margin < 1.0
    assert soft.shortfall_ms == pytest.approx(soft.required_ms - soft.flutter_speed_ms)
    assert not estimate_flutter("wing", 1.0, _panel(length_m=2.0), 20.0, 0.0).gated


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_non_finite_altitude_raises(bad):
    with pytest.raises(ValueError):
        estimate_flutter("wing", 1.0, PANEL, 20.0, bad)
