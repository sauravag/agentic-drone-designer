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
from src.schemas.state import SizingOutput
from src.tools.sizing import propulsion_loop as loop
from src.tools.sizing.layouts import layout_spec
from src.tools.sizing.mission_profile import seed_efficiencies
from tests.cad_helpers import epp_requirements
from tests.reference_designs import G1_HAND_LAUNCH, G3_HYBRID_VTOL
from tests.test_propulsion_loop import _match, _sequence_matcher

SEED = seed_efficiencies(layout_spec("pod_boom_tractor"), 0.95)
OTHER_CELL = "Li-ion 18650 power 3.0Ah"
# The light-pusher variant at the endurance where the stale 2.9744 kg design appeared (K-37).
STALE_ENDURANCE_H = 0.75
STALE_MTOW_KG = 2.9744
# K-38 matched at own mass: measured MTOWs of the 0.75 h light pusher per tail order (rebaseline notes, "K-38").
# Task 17 group (e) stand-in: since Task 10 a gated EPP tail panel takes the first spar in candidate order that closes
# its flutter requirement, and on this light pusher both tail orders reach the same tube (3.540172 kg each, at the full
# gust and at 11.3 / 9.6 / 8.0 m/s ratings; task17-logs/e/tail-order-probe.log), so K-35's lightest-first strength pick
# is tested with the tail flutter gating switched off (`_light_pusher`): 3.2712 / 3.2938 kg before the gust cases,
# now 3.32874 / 3.61967 kg (Task 7's gust-sized tail spars; task17-logs/e/tail-order-unflagged-probe.log)
LIGHTEST_FIRST_MTOW_KG = 3.3287
OD_FIRST_MTOW_KG = 3.6197
MTOW_ABS_KG = 1e-4
# K-39: g3's matched passes (a climb through four sets, then its record settling at its own mass), measured.
# Later-queue Task 11 (bec8198, L-10): the genset booked from the catalogue rows adds one pass (8 -> 9); L-17 keeps 9.
# Payload placement Phase A Task 5 (4197bd1): g3's internal untyped Custom payload is wired from the constant section
# (wiring 7.10 -> 6.50 kg), so it settles lighter (296.689 -> 290.065 kg, buffer pack 50S9P 5Ah -> 49S20P 2.2Ah) in 6.
G3_MATCHED_PASSES = 6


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
    from src.tools.propulsion.matching import match_propulsion  # noqa: PLC0415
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
    return _Converged(evaluation, result.match, match_propulsion(captured["context_for"](evaluation)),
                      ms._pick_pack(evaluation), result.passes)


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


def _light_pusher(od_first: bool) -> SizingOutput:
    from src.tools.sizing.mission_solver import size_aircraft  # noqa: PLC0415
    from src.tools.structures import spar_tube  # noqa: PLC0415

    req = epp_requirements("single_boom_vtail_pusher", endurance_hours=STALE_ENDURANCE_H)

    def od_first_order(settings):  # the tail order before K-35: by OD, then lighter
        rods = tuple(spar_tube.TubeStock(od_m=r, id_m=0.0) for r in settings.rods_m)
        return sorted((*settings.tubes, *rods), key=lambda t: (t.od_m, t.area_m2))

    with pytest.MonkeyPatch.context() as patch:
        # stand-in (Task 17, see LIGHTEST_FIRST_MTOW_KG): the tail spar choice only (not the wing's) runs with its
        # flutter requirement off, so the strength pick decides
        real_tail_spar = spar_tube.epp_tail_spar
        patch.setattr(spar_tube, "epp_tail_spar",
                      lambda panel, settings, **kw: real_tail_spar(panel, settings, **{**kw, "require_flutter": False}))
        if od_first:
            patch.setattr(spar_tube, "_tail_stock", od_first_order)
        return size_aircraft(req)


@pytest.fixture(scope="module")
def light_pusher_by_tail_order() -> dict[str, SizingOutput]:
    return {"lightest_first": _light_pusher(False), "od_first": _light_pusher(True)}


def test_a_lighter_tail_sizes_a_lighter_light_pusher(light_pusher_by_tail_order: dict[str, SizingOutput]) -> None:
    light, od = light_pusher_by_tail_order["lightest_first"], light_pusher_by_tail_order["od_first"]

    assert light.mtow_kg < od.mtow_kg
    assert light.mtow_kg == pytest.approx(LIGHTEST_FIRST_MTOW_KG, abs=MTOW_ABS_KG)
    assert od.mtow_kg == pytest.approx(OD_FIRST_MTOW_KG, abs=MTOW_ABS_KG)


def test_the_od_first_variant_no_longer_reports_the_stale_design(
        light_pusher_by_tail_order: dict[str, SizingOutput]) -> None:
    od = light_pusher_by_tail_order["od_first"]

    assert od.mtow_kg != pytest.approx(STALE_MTOW_KG, abs=MTOW_ABS_KG)
    # matched at 2.97 kg the 4S3P pack no longer held the energy (4P); Task 7 (Task 17 re-pin): at 3.62 kg with the
    # gust-sized tail spars it is matched as 3P (notes, Task 7 table)
    assert od.battery_parallel == 3
