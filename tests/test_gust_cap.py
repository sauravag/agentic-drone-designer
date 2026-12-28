"""Task 13k: the up-gust load factor is capped by what the wing can lift, and V_A need not exceed V_C.

The user, 2026-12-28: "I agree to adopt the gust load cap." n = min(Pratt n, 1.25 (V / V_S)^2): CS-22 Amendment 3,
22.341(b), backed by NACA Report 997's "about 25 percent" dynamic overshoot of maximum lift. g1's figures from the
gust investigation (`gust-basis-check.md`): W/S 12.45 kg/m^2, CL_max 1.179 -> V_S 13.0 m/s; V_C 18.0, V_Cmax 22.68,
V_D 25.2 m/s; caps 2.40 and 3.81, so the manoeuvre n_limit 4.0 governs.
"""

import math

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.structure import GustLoadRecord, StructureChecks
from src.tools.sizing.aero_model import air_properties
from src.tools.structures.gust_basis import GUST_LIFT_OVERSHOOT, GUST_LIFT_OVERSHOOT_BASIS, design_speeds
from src.tools.structures.gust_loads import WingGustBasis, pratt_load_factor, wing_gust_cases
from src.ui.gust_presenters import structure_rows
from src.units import G0

RHO0: float = air_properties(0.0)[0]
G1_WING_LOADING_KG_M2: float = 12.45
G1_CL_MAX: float = 1.179
G1_V_C_MS: float = 18.0
G1_AREA_M2: float = 0.3


def _g1_like(wing_loading_kg_m2: float = G1_WING_LOADING_KG_M2, cl_max: float = G1_CL_MAX,
             v_cruise_ms: float = G1_V_C_MS) -> WingGustBasis:
    """A g1-like wing: AR 10, mean chord from the area."""
    span = math.sqrt(10.0 * G1_AREA_M2)
    return WingGustBasis(wing_loading_kg_m2 * G1_AREA_M2, G1_AREA_M2, G1_AREA_M2 / span, 10.0, v_cruise_ms,
                         cl_max=cl_max)


def test_g1_stall_speed_is_13_m_s() -> None:
    assert _g1_like().stall_speed_ms == pytest.approx(13.0, abs=0.05)


def test_the_cap_by_hand_for_g1_at_v_c_and_v_cmax() -> None:
    """1.25 (18.0 / 13.0)^2 = 2.40 and 1.25 (22.68 / 13.0)^2 = 3.81: both below the manoeuvre n_limit of 4.0."""
    basis = _g1_like()
    v_s = basis.stall_speed_ms
    at_vc, at_vcmax = wing_gust_cases(basis)
    assert at_vc.load_factor == pytest.approx(GUST_LIFT_OVERSHOOT * (18.0 / v_s) ** 2)
    assert at_vc.load_factor == pytest.approx(2.40, abs=0.02)
    assert at_vcmax.load_factor == pytest.approx(3.81, abs=0.02)
    assert at_vc.pratt_load_factor > 5.0 and at_vc.is_capped and at_vcmax.is_capped
    assert max(at_vc.load_factor, at_vcmax.load_factor) < DEFAULT_FABRICATION.n_limit


def test_the_lift_coefficient_the_uncapped_gust_would_need() -> None:
    """CL needed = n W/S g / q: g1's V_C gust at its Pratt n needs about three times the wing's CL_max."""
    at_vc, _ = wing_gust_cases(_g1_like())
    q = 0.5 * RHO0 * 18.0**2
    assert at_vc.cl_needed == pytest.approx(at_vc.pratt_load_factor * G1_WING_LOADING_KG_M2 * G0 / q)
    assert at_vc.cl_needed > 2.5 * G1_CL_MAX


def test_a_heavy_wing_loading_keeps_the_pratt_figure() -> None:
    """60 kg/m^2, CL_max 1.5, V_C 60 m/s (a manned light aircraft's figures): V_S 25.3 m/s, caps 7.0 and 11.2; the
    Pratt n (about 4.9 and 3.5) is below them."""
    basis = _g1_like(wing_loading_kg_m2=60.0, cl_max=1.5, v_cruise_ms=60.0)
    at_vc, at_vcmax = wing_gust_cases(basis)
    for case, speed in ((at_vc, 60.0), (at_vcmax, design_speeds(60.0).v_cmax_ms)):
        pratt = pratt_load_factor(60.0, basis.mean_chord_m, basis.lift_slope_per_rad, speed, case.gust_ms)
        assert case.load_factor == pytest.approx(pratt) and not case.is_capped


def test_the_down_gust_stays_uncapped() -> None:
    """The app has no negative CL_max (its polar sweep stops at -5 degrees): the down gust is 2 - the Pratt n."""
    at_vc, _ = wing_gust_cases(_g1_like())
    assert at_vc.negative_load_factor == pytest.approx(2.0 - at_vc.pratt_load_factor)


def test_the_basis_quotes_both_sources() -> None:
    assert GUST_LIFT_OVERSHOOT == 1.25
    for words in ("CS-22", "22.341(b)", "need not exceed", "NACA Report 997", "25 percent"):
        assert words in GUST_LIFT_OVERSHOOT_BASIS


def test_v_a_need_not_exceed_v_c() -> None:
    """14 CFR 23.335(c) / CS-VLA 335(c): V_A = min(V_S sqrt(n), V_C). g1: 13.0 x 2 = 26.0 m/s, above V_C 18.0."""
    from src.tools.fabrication.tubes import manoeuvre_speed_ms

    assert manoeuvre_speed_ms(13.0, 18.0, DEFAULT_FABRICATION) == pytest.approx(18.0)
    assert manoeuvre_speed_ms(8.0, 18.0, DEFAULT_FABRICATION) == pytest.approx(16.0)  # V_S sqrt(4) below V_C


def test_the_flight_torsion_speed_is_never_above_v_d() -> None:
    """The R30 torsion is evaluated at V_A or the loiter speed, whichever is faster, and never above V_D."""
    from src.tools.fabrication.tubes import torsion_speed_ms

    v_d = design_speeds(18.0).v_d_ms
    assert torsion_speed_ms(13.0, 18.0, 30.0, DEFAULT_FABRICATION) == pytest.approx(v_d)
    assert torsion_speed_ms(13.0, 18.0, 15.0, DEFAULT_FABRICATION) == pytest.approx(18.0)


def _records(basis: WingGustBasis) -> tuple[GustLoadRecord, ...]:
    return tuple(GustLoadRecord(case=c.label, speed_ms=c.speed_ms, gust_ms=c.gust_ms, load_factor=c.load_factor,
                                alleviation=c.alleviation, pratt_load_factor=c.pratt_load_factor,
                                cl_needed=c.cl_needed, cl_max=c.cl_max) for c in wing_gust_cases(basis))


def _report_text(records: tuple[GustLoadRecord, ...]) -> str:
    rows = structure_rows(StructureChecks(altitude_m=500.0, wing_gust=records, tail_gust=(), flutter=(), notes=()),
                          n_limit=DEFAULT_FABRICATION.n_limit)
    return " ".join(" ".join(row.values()) for row in rows)


def test_the_report_says_what_the_cap_did() -> None:
    """The loads section: the gust n before and after the cap, the CL the uncapped gust would need against the wing's
    maximum, the rule and its source, and which case governs the wing: on g1 the uncapped down gust, 2 - 6.0."""
    records = _records(_g1_like())
    text = _report_text(records)
    for words in ("capped", "CS-22 Amdt 3 22.341(b)", "NACA Report 997", "1.25 (V/V_S)²", "would need CL",
                  "V_C down gust", "governs the wing", "no negative CL_max"):
        assert words in text, words
    assert f"{records[0].pratt_load_factor:.2f}" in text and f"{records[0].load_factor:.2f}" in text


def test_the_report_names_the_manoeuvre_case_when_it_governs() -> None:
    """A wing whose gusts (up capped, down uncapped) all stay within n_limit 4: 60 kg/m^2 at 30 m/s."""
    text = _report_text(_records(_g1_like(wing_loading_kg_m2=60.0, cl_max=1.5, v_cruise_ms=30.0)))
    assert "manoeuvre n_limit 4 governs the wing" in text


def test_the_spar_bends_on_the_larger_of_the_capped_up_and_the_uncapped_down_gust() -> None:
    """g1's V_C case: up 2.40 (capped), down 2 - 6.0 (uncapped): the bending takes the down gust's magnitude."""
    at_vc, _ = wing_gust_cases(_g1_like())
    assert at_vc.bending_load_factor == pytest.approx(abs(2.0 - at_vc.pratt_load_factor))
    assert at_vc.bending_load_factor > DEFAULT_FABRICATION.n_limit > at_vc.load_factor
