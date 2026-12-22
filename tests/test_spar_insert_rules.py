"""Insert placement rules on constructed members, the refusal causes, and the root fallbacks (Task 6b fix round 1).

Moments are given in multiples of M1, the pure-bending moment a plain 14x12 carries (interaction ratio 1). Bonded,
14x10 carries x1.607 and 14x8 x1.941 (section modulus ratios, Task 6a study values).
"""

from typing import Callable

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, STOCK_DECIMALS, TubeStock
from src.tools.fabrication.spar_insert_plan import (
    WingCapacityRefusal,
    attach_inserts,
    capacity_refusal,
)
from src.tools.fabrication.tubes import (
    KitUnavailable,
    LoadCase,
    SparSegment,
    all_refused,
    plan_spar,
    telescoping_members,
    tube_ratio,
)

S = DEFAULT_FABRICATION


def T(od_mm: float, id_mm: float) -> TubeStock:
    return TubeStock(od_m=round(od_mm * 1e-3, STOCK_DECIMALS), id_m=round(id_mm * 1e-3, STOCK_DECIMALS))


M1 = 1.0 / tube_ratio(T(14, 12), ((1.0, 0.0),), S)  # ~41.33 N·m


def bending(moment_of_y: Callable[[float], float]) -> Callable[[float], tuple[LoadCase, ...]]:
    """Pure-bending cases from a moment profile in multiples of M1."""
    return lambda y: ((moment_of_y(y) * M1, 0.0),)


# ------------------------------------------------------------------------- rule 5: strength ---
def test_rule5_the_inboard_bonded_section_failing_is_a_strength_refusal():
    segments = (SparSegment(T(14, 12), 0.10, 0.70),)
    with pytest.raises(WingCapacityRefusal) as info:
        attach_inserts(segments, 0.10, bending(lambda y: 2.1), S)  # above 14x8's x1.941
    refusal = info.value
    assert refusal.cause == "strength" and refusal.y_m == pytest.approx(0.10)
    assert refusal.multiplier == pytest.approx(2.1 / 1.941, rel=2e-3)
    assert "needs ×1.08 its bending capacity" in str(refusal)


def _spiked(peak: float) -> Callable[[float], float]:
    """1.2 M1 inboard, `peak` over 0.25-0.35 m (the rib station at 0.30 m), 1.1 to 0.45 m, then 0.5."""
    def moment(y: float) -> float:
        if y < 0.25:
            return 1.2
        if y < 0.35:
            return peak
        return 1.1 if y < 0.45 else 0.5
    return moment


def test_rule5_a_credited_station_the_bonded_section_fails_refuses_there():
    segments = (SparSegment(T(14, 12), 0.10, 0.70),)
    with pytest.raises(WingCapacityRefusal) as info:
        attach_inserts(segments, 0.10, bending(_spiked(2.1)), S)
    assert info.value.cause == "strength" and info.value.y_m == pytest.approx(0.30)
    assert info.value.multiplier > 1.0


def test_rule5_takes_a_second_insert_when_one_fails_a_credited_station():
    segments = (SparSegment(T(14, 12), 0.10, 0.70),)
    (member,) = attach_inserts(segments, 0.10, bending(_spiked(1.8)), S)  # 14x10 fails at 0.30, 14x8 carries it
    assert tuple(i.tube for i in member.inserts) == (T(12, 10), T(10, 8))


# ------------------------------------------------------------------------- rule 6: bond length ---
def test_rule6_a_joint_too_short_for_the_bond_refuses_with_the_lengths():
    segments = (SparSegment(T(14, 12), 0.02, 0.70),)  # 20 mm from the centreline to the joint
    with pytest.raises(WingCapacityRefusal) as info:
        attach_inserts(segments, 0.02, bending(lambda y: 1.2 * max(0.0, 1.0 - y / 0.5)), S)
    # hand: 1.152 M1 = 47.6 N·m, share 0.37782, FS 1.5, r 6 mm, 6.89 MPa -> 34.6 mm
    assert info.value.cause == "bond_length" and info.value.multiplier is None
    assert "needs 34.6 mm of bond; 20.0 mm is available" in str(info.value)
    assert "×" not in str(info.value)


def test_two_inserts_load_the_outer_bond_with_their_summed_share():
    # 1.8 M1 needs two inserts. The outer bond carries 12x10's and 10x8's shares (0.3128 + 0.1720): 69.4 mm. With its
    # own share only it would need 44.8 mm (the inner bond 35.5 mm), so a 55 mm joint would wrongly pass.
    segments = (SparSegment(T(14, 12), 0.055, 0.70),)
    with pytest.raises(WingCapacityRefusal) as info:
        attach_inserts(segments, 0.055, bending(lambda y: 1.8 if y < 0.10 else 0.5), S)
    assert info.value.cause == "bond_length"
    assert "needs 69.4 mm of bond; 55.0 mm is available" in str(info.value)


# ------------------------------------------------------------------------- rule 7: overlap reach ---
def test_rule7_an_insert_reaching_the_next_members_overlap_refuses_with_the_room():
    segments = (SparSegment(T(14, 12), 0.10, 0.20), SparSegment(T(12, 10), 0.20, 0.70))
    with pytest.raises(WingCapacityRefusal) as info:
        attach_inserts(segments, 0.10, bending(lambda y: 1.2 * max(0.0, 1.0 - (y - 0.10) / 0.3)), S)
    # plain 14x12 fails to 0.150 m, + 42 mm development = 92 mm of the member; the 12 mm member's overlap leaves 64 mm
    assert info.value.cause == "overlap_reach" and info.value.multiplier is None
    assert "needs 92.0 mm of the member; 64.0 mm is clear before the next member's overlap" in str(info.value)


# ------------------------------------------------------------------------- refusal causes ---
def test_a_torsion_refusal_names_torsion_not_an_infinite_bending_multiplier():
    refusal = capacity_refusal(0.059, 0.0153, ((1.0, 1e3),), S)
    assert refusal.cause == "torsion" and refusal.multiplier is None
    assert str(refusal) == ("no stock tube fits the wing at y = 0.059 m (the 14 mm tube with 2 bonded inserts fails "
                            "in torsion alone)")


def test_no_tube_that_fits_the_depth_is_its_own_cause():
    refusal = capacity_refusal(0.059, 0.001, ((1.0, 0.0),), S)
    assert (refusal.cause, refusal.od_m, refusal.multiplier) == ("no_tube_fits", None, None)
    assert str(refusal) == "no stock tube fits the wing at y = 0.059 m"


def test_the_telescoping_refusal_names_a_tube_that_nests_in_the_member():
    def depth(y: float) -> float:
        return 0.0145 if y < 0.2 else 0.0125

    with pytest.raises(WingCapacityRefusal) as info:
        telescoping_members(T(14, 12), 0.10, 0.70, depth, bending(lambda y: 3.0), S, with_inserts=True)
    assert info.value.od_m == pytest.approx(0.012) and info.value.cause == "strength"


def test_all_refused_leads_with_the_capacity_refusal_over_a_socket_one():
    socket = KitUnavailable("no stock tube can sleeve the 16 mm spar tube as a fuselage socket")
    capacity = capacity_refusal(0.1, 0.0153, ((2.5 * M1, 0.0),), S)
    joined = all_refused([(T(16, 14), socket), (T(14, 12), capacity)])
    assert isinstance(joined, WingCapacityRefusal) and joined.multiplier == capacity.multiplier
    assert str(joined).startswith(str(capacity)) and "16x14 mm: no stock tube can sleeve" in str(joined)


def test_all_refused_without_a_capacity_refusal_keeps_the_first():
    first, other = KitUnavailable("a"), KitUnavailable("b")
    assert str(all_refused([(T(16, 14), first), (T(14, 12), other)])).startswith("a (the 16x14 mm root")


# ------------------------------------------------------------------------- root fallbacks ---
# Stock with no sleeve for a 16 mm root, and a 20x14 socket for a 14 mm one.
SPARSE = S.model_copy(update={"tubes": (T(10, 8), T(12, 10), T(14, 12), T(16, 14), T(20, 14)), "n_limit": 9.0})


def _sparse_depth(y: float) -> float:
    return 0.0165 if y < 0.15 else (0.0145 if y < 0.4 else 0.0125)


def test_two_insert_roots_are_tried_when_every_one_insert_root_is_refused():
    # At n 9 (1.77 M1 at the joint) only 16x14 carries it with one insert, and its member (to 0.15 m) leaves no room
    # before the 14 mm overlap; 14x12 with two inserts builds.
    plan = plan_spar(5.0, 1.0, 0.10, _sparse_depth, None, SPARSE)
    root = plan.segments[0]
    assert root.tube == T(14, 12) and tuple(i.tube for i in root.inserts) == (T(12, 10), T(10, 8))
    assert plan.socket == T(20, 14)


def test_an_insert_roots_missing_socket_is_a_socket_refusal():
    no_socket = SPARSE.model_copy(update={"tubes": SPARSE.tubes[:-1]})
    with pytest.raises(WingCapacityRefusal) as info:
        plan_spar(5.0, 1.0, 0.10, _sparse_depth, None, no_socket, root=T(14, 12))
    assert info.value.cause == "socket" and info.value.multiplier is None
    assert "fuselage socket" in str(info.value)
