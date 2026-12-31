"""Ruling K-38 (re-scoped): every design is matched at its own MTOW.

A design is self-consistent when its pack repeats, its re-match keeps the set and the cell, and the operating points it
was sized with come from a match made at that MTOW (within `propulsion_loop.OPERATING_POINT_REL_TOL`, ruling K-39). The
outer loop therefore no longer stops on a repeated set key alone: a re-match with another cell or other operating
points re-sizes the design (kit-fix rebaseline notes, "K-38")."""

import math
from dataclasses import dataclass
from typing import Optional

import pytest

from src.schemas.propulsion import PropulsionMatch
from src.tools.propulsion.match_types import PropulsionMatchError
from src.tools.sizing import propulsion_loop as loop
from src.tools.sizing.layouts import layout_spec
from src.tools.sizing.mission_profile import seed_efficiencies
from tests.cad_helpers import epp_requirements
from tests.reference_designs import G1_HAND_LAUNCH, G3_HYBRID_VTOL
from tests.test_propulsion_loop import _match, _sequence_matcher

BUS_CLOSED_NOTE: str = "were closed to their own take-off mass"  # `propulsion_loop._closure_note`

SEED = seed_efficiencies(layout_spec("pod_boom_tractor"), 0.95)
OTHER_CELL = "Molicel INR-18650-M35A"
# The light-pusher variant at the endurance where the stale 2.9744 kg design appeared (K-37).
STALE_ENDURANCE_H = 0.75
# K-39: g3's matched passes (a climb through four sets, then its record settling at its own mass), measured.
# Later-queue Task 11 (bec8198, L-10): the genset booked from the catalogue rows adds one pass (8 -> 9); L-17 keeps 9.
# Payload placement Phase A Task 5 (4197bd1): g3's internal untyped Custom payload is wired from the constant section
# (wiring 7.10 -> 6.50 kg), so it settles lighter (296.689 -> 290.065 kg, buffer pack 50S9P 5Ah -> 49S20P 2.2Ah) in 6.
# Task 17a (g3 not worked on; measured as it now sizes, 300.486 kg on a 50S5P Tattu G-Tech pack): 9.
G3_MATCHED_PASSES = 9


def _with_current(match: PropulsionMatch, current_a: float) -> PropulsionMatch:
    points = tuple(p.model_copy(update={"current_a": current_a}) for p in match.operating_points)
    return match.model_copy(update={"operating_points": points})


@dataclass(frozen=True)
class _Sized:
    record: Optional[PropulsionMatch]
    mtow_kg: float


def _run(sequence: list[PropulsionMatch], mtow_by_current: dict[Optional[float], float], rel_tol: float = 0.0):
    calls: list[Optional[PropulsionMatch]] = []

    def size_pass(_efficiencies, match: Optional[PropulsionMatch]) -> _Sized:
        calls.append(match)
        current = None if match is None else match.operating_points[0].current_a
        return _Sized(match, mtow_by_current[current])

    fake, _ = _sequence_matcher(sequence)
    result = loop.size_with_matching(size_pass, lambda ev: ev, SEED, fake, mtow_of=lambda ev: ev.mtow_kg,
                                     rel_tol=rel_tol)
    return result, calls


# ------------------------------------------------------------------ the loop (fake matching)


def test_a_repeated_set_with_another_cell_is_resized_with_the_rematch() -> None:
    a = _match("A", 0.3)
    a_cell = a.model_copy(update={"cell_name": OTHER_CELL})

    result, calls = _run([a, a_cell, a_cell], {None: 4.0, 8.0: 4.2})

    assert calls == [None, a, a_cell]
    assert result.match.cell_name == OTHER_CELL and result.evaluation.record == a_cell and result.passes == 2


def test_a_repeated_set_with_other_operating_points_is_resized_with_the_rematch() -> None:
    a = _match("A", 0.3)
    a_heavier = _with_current(a, 9.0)

    result, calls = _run([a, a_heavier, a_heavier], {None: 4.0, 8.0: 4.2, 9.0: 4.3})

    assert calls == [None, a, a_heavier]
    assert result.match == a_heavier and result.evaluation.mtow_kg == 4.3


def test_operating_points_within_the_tolerance_are_the_same_record() -> None:
    a = _match("A", 0.3)
    a_noise = _with_current(a, 8.0 * (1.0 + loop.OPERATING_POINT_REL_TOL / 10.0))

    result, calls = _run([a, a_noise], {None: 4.0, 8.0: 4.2}, rel_tol=loop.OPERATING_POINT_REL_TOL)

    assert calls == [None, a] and result.match == a


def test_a_cycle_of_records_of_one_set_is_resolved_by_k10() -> None:
    # A1 sized at 5.0 kg re-matches to A2 (matched at 5.0); A2 sized at 4.9 kg re-matches to A1 again (at 4.9).
    # A2 was matched at 5.0 >= its own 4.9 kg: the lightest self-consistent member, its evaluation reused.
    a1 = _match("A", 0.3)
    a2 = _with_current(a1, 7.5)

    result, calls = _run([a1, a2, a1], {None: 4.8, 8.0: 5.0, 7.5: 4.9})

    assert calls == [None, a1, a2]
    assert result.evaluation.mtow_kg == 4.9 and result.match.operating_points == a2.operating_points
    assert any("matched at a mass at least" in note for note in result.match.notes)


def test_points_still_moving_at_the_cap_name_the_record_not_the_sets() -> None:
    drifting = [_with_current(_match("A", 0.3), 8.0 + i) for i in range(loop.MAX_PROPULSION_PASSES + 1)]
    mtow_by_current = {None: 4.0, **{8.0 + i: 4.0 + i / 100 for i in range(len(drifting))}}

    with pytest.raises(PropulsionMatchError, match="operating points were still moving") as raised:
        _run(drifting, mtow_by_current)
    assert "sets tried" not in str(raised.value)


# ------------------------------------------------------------------ real sizing


@dataclass(frozen=True)
class _Converged:
    evaluation: object
    record: PropulsionMatch
    rematch: PropulsionMatch
    repick: object
    passes: int


def _converged(req) -> _Converged:
    """Size `req`, then re-match and re-pick at the final design's own evaluation."""
    from src.tools.propulsion.matching import match_propulsion, on_bus  # noqa: PLC0415
    from src.tools.sizing import mission_solver as ms  # noqa: PLC0415

    captured: dict[str, object] = {}
    real = ms.size_with_matching

    def spy(size_pass, context_for, seed, *args, **kwargs):
        result = real(size_pass, context_for, seed, *args, **kwargs)
        captured.update(context_for=context_for, result=result)
        return result

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ms, "size_with_matching", spy)
        ms.size_aircraft(req)
    result = captured["result"]
    evaluation = result.evaluation
    context = captured["context_for"](evaluation)
    if any(BUS_CLOSED_NOTE in note for note in result.match.notes):
        # rebaseline fixes 2 (t): the bus closure chose this bus by take-off mass; it is matched on its own bus
        context = on_bus(context, (result.match.series, result.match.cell_name))
    return _Converged(evaluation, result.match, match_propulsion(context), ms._pick_pack(evaluation), result.passes)


def _close(a: float, b: float, rel_tol: float) -> bool:
    return math.isclose(a, b, rel_tol=rel_tol, abs_tol=0.0)


@pytest.mark.parametrize("req", [epp_requirements("single_boom_vtail_pusher", endurance_hours=STALE_ENDURANCE_H),
                                 G1_HAND_LAUNCH], ids=["light_pusher_0.75h", "g1_hand"])
def test_the_final_design_is_matched_at_its_own_mass(req) -> None:
    done = _converged(req)

    assert done.repick.name == done.evaluation.design.pack.name  # the pack repeats
    assert (done.rematch.set_key, done.rematch.cell_name) == (done.record.set_key, done.record.cell_name)
    assert len(done.rematch.operating_points) == len(done.record.operating_points)
    for again, sized in zip(done.rematch.operating_points, done.record.operating_points):
        assert _close(again.current_a, sized.current_a, loop.OPERATING_POINT_REL_TOL)
        assert _close(again.electrical_power_w, sized.electrical_power_w, loop.OPERATING_POINT_REL_TOL)


def test_g3_settles_in_its_measured_matched_passes() -> None:
    done = _converged(G3_HYBRID_VTOL)

    assert done.passes == G3_MATCHED_PASSES < loop.MAX_PROPULSION_PASSES


def test_the_tail_root_candidates_are_tried_lightest_first() -> None:
    # K-35: new stock never makes a tail heavier. Task 17a: on the cell-built packs the 0.75 h light pusher takes the
    # same tail spar in either order (2.9224 kg both, even with the tail flutter gating off), so the sizing-level
    # stand-in no longer tells the orders apart; the order itself is checked here
    from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: PLC0415
    from src.tools.structures import spar_tube  # noqa: PLC0415

    stock = spar_tube._tail_stock(DEFAULT_FABRICATION)
    areas = [t.area_m2 for t in stock]
    assert areas == sorted(areas)
    assert len(stock) == len(DEFAULT_FABRICATION.tubes) + len(DEFAULT_FABRICATION.rods_m)
