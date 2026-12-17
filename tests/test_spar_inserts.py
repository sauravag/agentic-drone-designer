"""Bonded nested spar inserts: the flush section, the chain, the shares and the bond length (Task 6a)."""

import math

import pytest

from src.schemas.fabrication import (
    DEFAULT_EPOXY_LAP_SHEAR_PA,
    DEFAULT_EPOXY_LAP_SHEAR_PSI,
    DEFAULT_FABRICATION,
    EPOXY_LAP_SHEAR_BASIS,
    EPOXY_LAP_SHEAR_SOURCED,
    STOCK_DECIMALS,
    TubeStock,
)
from src.tools.fabrication.load_case_basis import PSI_TO_PA
from src.tools.fabrication.spar_inserts import (
    FLUSH_EPS_M,
    MAX_INSERTS_PER_MEMBER,
    UNVERIFIED_BOND_WARNING,
    SparInsert,
    bond_share,
    bonded_section,
    development_length_m,
    flush_insert,
    insert_bond_length_m,
    insert_chain,
    insert_share,
)

S = DEFAULT_FABRICATION


def T(od_mm: float, id_mm: float) -> TubeStock:
    """A tube from whole-mm sizes, rounded the way the stock catalogue is."""
    return TubeStock(od_m=round(od_mm * 1e-3, STOCK_DECIMALS), id_m=round(id_mm * 1e-3, STOCK_DECIMALS))


def test_constants_are_the_specs():
    assert MAX_INSERTS_PER_MEMBER == 2
    assert UNVERIFIED_BOND_WARNING == "relies on a bonded insert (unverified bond)"
    assert FLUSH_EPS_M == 1e-9


def test_flush_insert_of_a_14x12_is_the_12x10():
    assert flush_insert(T(14, 12), S) == T(12, 10)


def test_a_rod_has_no_insert():
    assert flush_insert(T(4, 0), S) is None


def test_no_stock_tube_of_the_host_bore_means_no_insert():
    assert flush_insert(T(6, 4), S) is None  # no 4 mm OD tube in stock


def test_flush_insert_takes_the_smallest_id_when_several_fit():
    assert flush_insert(T(24, 20), S) == T(20, 16)  # 20x18 and 20x16 both fit the 20 mm bore


def test_insert_chain_nests_flush_inserts():
    assert insert_chain(T(14, 12), 1, S) == (T(12, 10),)
    assert insert_chain(T(14, 12), 2, S) == (T(12, 10), T(10, 8))


def test_insert_chain_is_none_when_the_chain_breaks():
    assert insert_chain(T(8, 6), 2, S) is None  # 8x6 -> 6x4 -> nothing of 4 mm OD


def test_insert_chain_refuses_counts_outside_one_to_the_max():
    with pytest.raises(ValueError):
        insert_chain(T(14, 12), 0, S)
    with pytest.raises(ValueError):
        insert_chain(T(14, 12), MAX_INSERTS_PER_MEMBER + 1, S)


def test_bonded_section_is_the_host_od_and_the_innermost_id():
    assert bonded_section(T(14, 12), (T(12, 10),)) == T(14, 10)
    assert bonded_section(T(14, 12), insert_chain(T(14, 12), 2, S)) == T(14, 8)


def test_section_modulus_gains_match_the_study():
    z = lambda t: t.second_moment_m4 / (t.od_m / 2)
    assert z(T(14, 10)) / z(T(14, 12)) == pytest.approx(1.607, rel=1e-3)
    assert z(T(18, 14)) / z(T(18, 16)) == pytest.approx(1.688, rel=1e-3)


def test_a_loose_insert_is_refused():
    with pytest.raises(ValueError):
        bonded_section(T(14, 12), (T(10, 8),))


def test_a_loose_second_insert_is_refused():
    with pytest.raises(ValueError):
        bonded_section(T(14, 12), (T(12, 10), T(8, 6)))


def test_bonded_section_needs_an_insert():
    with pytest.raises(ValueError):
        bonded_section(T(14, 12), ())


def test_insert_share_is_the_second_moment_fraction():
    host, inserts = T(14, 12), (T(12, 10), T(10, 8))
    total = 14**4 - 8**4
    assert insert_share(host, inserts, 0) == pytest.approx((12**4 - 10**4) / total, rel=1e-9)
    assert insert_share(host, inserts, 1) == pytest.approx((10**4 - 8**4) / total, rel=1e-9)


def test_bond_length_hand_worked():
    # g1 joint, V_C gust: M = 45.7 N·m, T = 0.
    # share = (12^4 - 10^4) / (14^4 - 10^4) = 10736 / 28416 = 0.377815
    # M_i = 45.7 × 0.377815 = 17.2661 N·m;  π r² = π × 0.006² = 1.130973e-4 m²  ->  M_i / (π r²) = 152,665 N/m
    # τ = 1,000 psi × 6,894.757 Pa/psi = 6.894757 MPa (DP460 Off-White on FRP, substrate failure)
    # L = 1.5 × 152,665 / 6.894757e6 = 0.033214 m (33.2 mm; below 3 × 14 mm = 42 mm, so L_dev stays 42 mm)
    s = S.model_copy(update={"safety_factor": 1.5})
    assert insert_bond_length_m(45.7, 0.0, T(14, 12), (T(12, 10),), s) == pytest.approx(0.033214, rel=1e-4)
    assert development_length_m(45.7, 0.0, T(14, 12), (T(12, 10),), s) == pytest.approx(0.042)


def test_insert_bond_ignores_a_user_epoxy_lap_shear_override():
    host, inserts = T(14, 12), (T(12, 10),)
    other = S.model_copy(update={"epoxy_lap_shear_pa": 30e6})
    assert insert_bond_length_m(45.7, 0.0, host, inserts, other) == insert_bond_length_m(45.7, 0.0, host, inserts, S)


def test_bond_allowable_is_the_sourced_composite_row_shared_by_insert_and_overwrap():
    from src.tools.fabrication import spar_inserts, tubes
    assert DEFAULT_EPOXY_LAP_SHEAR_PSI == 1000.0
    assert DEFAULT_EPOXY_LAP_SHEAR_PA == pytest.approx(1000.0 * PSI_TO_PA)  # 6.89 MPa
    assert S.epoxy_lap_shear_pa == DEFAULT_EPOXY_LAP_SHEAR_PA  # the overwrap reads it through the settings default
    # One source of truth: neither module keeps a bond allowable of its own (the insert bond reads the constant).
    assert not hasattr(spar_inserts, "INSERT_BOND_SHEAR_PA") and not hasattr(tubes, "INSERT_BOND_SHEAR_PA")
    assert spar_inserts.DEFAULT_EPOXY_LAP_SHEAR_PA is DEFAULT_EPOXY_LAP_SHEAR_PA
    for phrase in ("DP460 Off-White", "Fiber-Reinforced Plastic", "substrate failure", "substrate-limited",
                   "typical", "22 °C", "no temperature knock-down", "ASTM D1002"):
        assert phrase in EPOXY_LAP_SHEAR_BASIS, phrase


def test_torque_counts_half_as_much_as_moment():
    host, inserts = T(14, 12), (T(12, 10),)
    assert insert_bond_length_m(0.0, 20.0, host, inserts, S) == pytest.approx(
        insert_bond_length_m(10.0, 0.0, host, inserts, S), rel=1e-12)


def test_a_down_load_needs_the_same_bond_as_an_up_load():
    host, inserts = T(14, 12), (T(12, 10),)
    assert insert_bond_length_m(-45.7, -3.0, host, inserts, S) == pytest.approx(
        insert_bond_length_m(45.7, 3.0, host, inserts, S), rel=1e-12)


def test_bond_share_is_the_sum_of_the_inserts_it_loads():
    # The inner insert takes load only through the outer insert's bond (ruling 2026-12-17).
    host, inserts = T(14, 12), (T(12, 10), T(10, 8))
    assert bond_share(host, inserts, 0) == pytest.approx((12**4 - 8**4) / (14**4 - 8**4), rel=1e-12)  # 0.484848
    assert bond_share(host, inserts, 1) == pytest.approx(insert_share(host, inserts, 1), rel=1e-12)  # 0.172028
    assert bond_share(host, inserts, 0) == pytest.approx(0.4848, abs=1e-4)


def test_nested_bond_length_hand_worked():
    # 14x12 host + 12x10 + 10x8; M = 45.7 N·m, T = 0; FS 1.5; τ = 1,000 psi × 6,894.757 = 6.894757 MPa.
    # ΣI ∝ 14^4 - 8^4 = 34320.
    # Outer bond (r 6 mm) carries both inserts: (12^4 - 8^4) / 34320 = 16640 / 34320 = 0.484848
    #   M_b = 45.7 × 0.484848 = 22.1576 N·m;  M_b / (π × 0.006²) = 195,916 N/m
    #   L = 1.5 × 195,916 / 6.894757e6 = 42.62 mm
    # Inner bond (r 5 mm) carries the 10x8 only: (10^4 - 8^4) / 34320 = 5904 / 34320 = 0.172028
    #   M_b = 45.7 × 0.172028 = 7.8617 N·m;  M_b / (π × 0.005²) = 100,098 N/m
    #   L = 1.5 × 100,098 / 6.894757e6 = 21.78 mm
    # The required length is the larger: 42.62 mm (the outer bond).
    s = S.model_copy(update={"safety_factor": 1.5})
    assert insert_bond_length_m(45.7, 0.0, T(14, 12), (T(12, 10), T(10, 8)), s) == pytest.approx(0.042623, rel=1e-4)


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_a_non_finite_load_is_refused(bad):
    host, inserts = T(14, 12), (T(12, 10),)
    with pytest.raises(ValueError, match="finite"):
        insert_bond_length_m(bad, 0.0, host, inserts, S)
    with pytest.raises(ValueError, match="finite"):
        development_length_m(0.0, bad, host, inserts, S)


def test_bond_length_without_an_insert_is_a_clear_error():
    with pytest.raises(ValueError, match="at least one insert"):
        insert_bond_length_m(45.7, 0.0, T(14, 12), (), S)


def test_development_length_is_at_least_three_host_diameters():
    assert development_length_m(0.1, 0.0, T(14, 12), (T(12, 10),), S) == pytest.approx(3 * 0.014)


def test_development_length_is_the_bond_length_when_that_is_longer():
    bond = insert_bond_length_m(100.0, 0.0, T(14, 12), (T(12, 10),), S)  # 72.7 mm at 6.89 MPa
    assert bond > 3 * 0.014
    assert development_length_m(100.0, 0.0, T(14, 12), (T(12, 10),), S) == pytest.approx(bond)


def test_spar_insert_records_its_extent_and_credit():
    ins = SparInsert(tube=T(12, 10), y_start_m=0.0, y_end_m=0.30, credited_to_m=0.25)
    assert (ins.tube, ins.y_start_m, ins.y_end_m, ins.credited_to_m) == (T(12, 10), 0.0, 0.30, 0.25)


def test_spar_insert_refuses_an_inverted_extent_or_credit():
    with pytest.raises(ValueError):
        SparInsert(tube=T(12, 10), y_start_m=0.3, y_end_m=0.1, credited_to_m=0.2)
    with pytest.raises(ValueError):
        SparInsert(tube=T(12, 10), y_start_m=0.0, y_end_m=0.3, credited_to_m=0.4)


def test_lap_shear_basis_names_its_source_or_flags_it():
    assert (("ASTM D1002" in EPOXY_LAP_SHEAR_BASIS or "ISO 4587" in EPOXY_LAP_SHEAR_BASIS)
            if EPOXY_LAP_SHEAR_SOURCED else "estimate" in EPOXY_LAP_SHEAR_BASIS)


def test_lap_shear_default_is_the_composite_row_not_the_aluminium_round_down():
    # 3M DP460 Off-White TDS (June 2024), FRP row: 1000 psi = 6.89 MPa, substrate failure (user decision 2026-12-17).
    assert EPOXY_LAP_SHEAR_SOURCED is True
    assert DEFAULT_EPOXY_LAP_SHEAR_PA == pytest.approx(6.894757e6)
    assert DEFAULT_EPOXY_LAP_SHEAR_PA != 15e6
