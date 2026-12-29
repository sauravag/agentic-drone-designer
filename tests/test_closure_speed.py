"""Task 13n: a faster as-built closure. Every cache returns what the uncached code returns, a changed input misses,
an unchanged one hits, and a cached mutable result comes back as an equal but distinct object."""

import os

import pytest

from src.tools.sizing import aero_model


# ------------------------------------------------------------------ step 1: the atmosphere


def test_the_atmosphere_is_computed_once_per_input() -> None:
    aero_model.air_properties.cache_clear()
    first = aero_model.air_properties(500.0, 10.0)
    again = aero_model.air_properties(500.0, 10.0)
    info = aero_model.air_properties.cache_info()
    assert again == first and (info.hits, info.misses) == (1, 1)
    assert aero_model.air_properties(500.0, 15.0) != first  # a changed input misses
    assert aero_model.air_properties.cache_info().misses == 2


def test_the_cached_atmosphere_is_the_uncached_one() -> None:
    import aerosandbox as asb

    atm = asb.Atmosphere(altitude=1200.0, temperature_deviation=-5.0)
    assert aero_model.air_properties(1200.0, -5.0) == (float(atm.density()), float(atm.dynamic_viscosity()))
    assert aero_model.speed_of_sound_ms(1200.0, -5.0) == float(atm.speed_of_sound())
    aero_model.speed_of_sound_ms.cache_clear()
    aero_model.speed_of_sound_ms(1200.0, -5.0)
    aero_model.speed_of_sound_ms(1200.0, -5.0)
    assert aero_model.speed_of_sound_ms.cache_info().hits == 1


# ------------------------------------------------------------------ step 2: rib outlines reused by value


def _outline_inputs():  # type: ignore[no-untyped-def]
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.aero_cad.airfoil_geometry import load_airfoil

    return load_airfoil("sd7037"), DEFAULT_FABRICATION


def test_an_unchanged_outline_hits_and_comes_back_equal_but_distinct() -> None:
    from src.tools.fabrication import rib_outline

    airfoil, settings = _outline_inputs()
    rib_outline.clear_outline_cache()
    first = rib_outline.notched_profile(airfoil, 0.18, settings)
    again = rib_outline.notched_profile(airfoil, 0.18, settings)
    assert rib_outline.outline_cache_info()["notched_profile"].hits == 1
    assert again is not first and not again.wrapped.IsSame(first.wrapped)
    assert again.area == first.area and again.bounding_box().size == first.bounding_box().size
    moved = first.moved(rib_outline.bd.Location((1.0, 0.0, 0.0)))  # a caller moving its copy moves nothing cached
    assert moved.center().X > 0.5 and rib_outline.notched_profile(airfoil, 0.18, settings).center().X < 0.2


def test_each_input_the_outline_reads_is_in_its_key() -> None:
    from src.tools.fabrication import rib_outline

    airfoil, settings = _outline_inputs()
    rib_outline.clear_outline_cache()
    base = rib_outline.notched_profile(airfoil, 0.18, settings)
    changed = (rib_outline.notched_profile(airfoil, 0.19, settings),
               rib_outline.notched_profile(airfoil, 0.18, settings.model_copy(update={"le_side_m": 0.005})),
               rib_outline.notched_profile(airfoil, 0.18, settings.model_copy(update={"te_chord_m": 0.02})),
               rib_outline.notched_profile(airfoil, 0.18, settings, inset_m=0.0015, inset_end_x_m=0.05),
               rib_outline.notched_profile(airfoil, 0.18, settings, inset_m=0.0015, inset_end_x_m=0.06),
               rib_outline.notched_profile(rib_outline_airfoil("mh32"), 0.18, settings))
    assert rib_outline.outline_cache_info()["notched_profile"].misses == 1 + len(changed)
    assert all(abs(face.area - base.area) > 1e-9 for face in changed)


def rib_outline_airfoil(name: str):  # type: ignore[no-untyped-def]
    from src.tools.aero_cad.airfoil_geometry import load_airfoil

    return load_airfoil(name)


def test_the_cached_outline_is_the_uncached_one() -> None:
    from src.tools.fabrication import rib_outline

    airfoil, settings = _outline_inputs()
    rib_outline.clear_outline_cache()
    cached = rib_outline.notched_profile(airfoil, 0.21, settings, inset_m=0.0015, inset_end_x_m=0.06)
    plain = rib_outline.notched_profile.__wrapped__(airfoil, 0.21, settings, inset_m=0.0015, inset_end_x_m=0.06)
    assert cached.area == plain.area
    assert [tuple(v) for v in cached.vertices()] == [tuple(v) for v in plain.vertices()]
    face = rib_outline.airfoil_face(airfoil, 0.21)
    assert face is not rib_outline.airfoil_face(airfoil, 0.21)
    assert [tuple(v) for v in face.vertices()] == [tuple(v) for v in
                                                       rib_outline.airfoil_face.__wrapped__(airfoil, 0.21).vertices()]


# ------------------------------------------------------------------ step 2: wing ribs reused across tail-boom tubes


@pytest.fixture(scope="module")
def g1_wing():  # type: ignore[no-untyped-def]
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.aero_cad.airfoil_geometry import load_airfoil
    from src.tools.aero_cad.layout import layout_from_sizing
    from src.tools.fabrication.build_kit import stiffened_spar_plan
    from src.tools.sizing.mission_solver import size_aircraft
    from tests.reference_designs import CASES

    sizing = size_aircraft(CASES["g1"], {})
    layout = layout_from_sizing(sizing)
    airfoil = load_airfoil(layout.airfoil)
    return layout, airfoil, stiffened_spar_plan(sizing, layout, airfoil, DEFAULT_FABRICATION, strict_pin=False)


def _rib_summary(parts):  # type: ignore[no-untyped-def]
    return [(p.label, round(p.outline.area, 12), tuple(round(v, 9) for v in p.location.position)) for p in parts]


def test_wing_ribs_on_another_tail_boom_tube_hit_and_come_back_distinct(g1_wing) -> None:  # type: ignore[no-untyped-def]
    from src.schemas.fabrication import DEFAULT_FABRICATION, TubeStock
    from src.tools.fabrication import wing_parts
    from src.tools.fabrication.boom_choice import on_tube

    layout, airfoil, spar = g1_wing
    wing_parts.clear_wing_rib_cache()
    first = wing_parts.wing_ribs(layout, airfoil, spar, DEFAULT_FABRICATION)
    other_tube = on_tube(layout, TubeStock(od_m=0.020, id_m=0.018))
    again = wing_parts.wing_ribs(other_tube, airfoil, spar, DEFAULT_FABRICATION)
    assert wing_parts.wing_rib_cache_info().hits == 1
    assert again is not first and all(a.outline is not b.outline for a, b in zip(again, first))
    assert _rib_summary(again) == _rib_summary(first)
    assert _rib_summary(first) == _rib_summary(wing_parts.wing_ribs.__wrapped__(other_tube, airfoil, spar,
                                                                                  DEFAULT_FABRICATION))


def test_wing_ribs_miss_on_what_they_read(g1_wing) -> None:  # type: ignore[no-untyped-def]
    import dataclasses

    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.fabrication import wing_parts

    layout, airfoil, spar = g1_wing
    wing_parts.clear_wing_rib_cache()
    wing_parts.wing_ribs(layout, airfoil, spar, DEFAULT_FABRICATION)
    wider = dataclasses.replace(layout, wing=dataclasses.replace(layout.wing, root_chord_m=layout.wing.root_chord_m * 1.05))
    wing_parts.wing_ribs(wider, airfoil, spar, DEFAULT_FABRICATION)
    wing_parts.wing_ribs(layout, airfoil, spar, DEFAULT_FABRICATION.model_copy(update={"le_side_m": 0.005}))
    assert wing_parts.wing_rib_cache_info().misses == 3


# ------------------------------------------------------------------ step 3: no repeated sizings, one price-folder look


def test_the_price_folder_is_looked_at_once_per_closure(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from src.tools.cost import price_list

    (tmp_path / "a.csv").write_text("x")
    outside = price_list._file_state(tmp_path)
    with price_list.frozen_file_state():
        seen = price_list._file_state(tmp_path)
        (tmp_path / "b.csv").write_text("y")
        assert price_list._file_state(tmp_path) == seen == outside  # one look for the closure
    assert price_list._file_state(tmp_path) != outside  # outside a closure every look is fresh


def test_a_first_pass_sizing_is_reused_within_one_closure_as_a_fresh_copy(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from pathlib import Path

    from pydantic import BaseModel

    from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.as_built import closure, pass_memo
    from tests.reference_designs import CASES

    class Fake(BaseModel):
        mtow_kg: float

    calls: list[dict] = []

    def size(req, overrides, *args, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(dict(overrides))
        return Fake(mtow_kg=3.0 + overrides.get("root_thickness_scale", 1.0))

    monkeypatch.setattr(closure, "size_aircraft", size)
    monkeypatch.setattr(closure, "component_needs", lambda sizing, req: ())
    monkeypatch.setattr(closure, "select_bom", lambda db, needs, assumptions: Fake(mtow_kg=0.0))
    inputs = closure._Inputs(CASES["g1"], {}, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, Path("unused.db"))
    with pass_memo.closure_scope():
        first, _ = closure._sized(inputs, None)
        again, _ = closure._sized(inputs, None)
        other, _ = closure._sized(closure.replace(inputs, overrides={"root_thickness_scale": 1.03}), None)
    assert len(calls) == 2 and again == first and again is not first and other.mtow_kg == 4.03
    closure._sized(inputs, None)
    assert len(calls) == 3  # outside a closure nothing is kept


# ------------------------------------------------------------------ step 3: the main legs' mount at the deepest beam


def _old_main_leaf(lever_m, drop_m, mtow_kg, static_n, most_give_m, pod_width_m=0.0):  # type: ignore[no-untyped-def]
    """The reference: main_leaf as it was before Task 13n (the mount checked at the depth `beam_high_m` finds)."""
    from src.tools import main_leaf as ml

    holding = [leaf for strip in range(len(ml.STRIPS_M)) for n in range(1, ml.MOST_STRIPS + 1)
               if (leaf := ml._leaf(strip, n, lever_m, drop_m, mtow_kg, static_n)).ratio <= 1.0]
    if not holding:
        return None
    mounted = [leaf for leaf in holding if pod_width_m <= 0.0
               or max(r for _, r, _, _ in ml.mount_rows(leaf, mtow_kg, static_n, pod_width_m)) * ml.ULTIMATE <= 1.0]
    fits = [leaf for leaf in mounted if ml.is_within_room(leaf, most_give_m)]
    if fits:
        return min(fits, key=lambda leaf: (round(sum(ml.leaf_drag_m2(leaf, ml.RANKING_PER_M)), 9), leaf.mass_kg))
    return min(mounted or holding, key=lambda leaf: leaf.give_m)


def test_the_main_leaf_with_the_mount_checked_at_the_deepest_beam_is_the_old_one() -> None:
    import itertools

    from src.tools import main_leaf as ml
    from src.units import G0

    ml.main_leaf.cache_clear()
    checked = 0
    for lever, drop, mtow, give, pod in itertools.product((0.06, 0.12, 0.2), (0.05, 0.1, 0.18), (2.0, 4.0, 9.0, 18.0),
                                                           (0.01, 0.03), (0.0, 0.06, 0.12, 0.3)):
        static = 0.45 * mtow * G0
        assert ml.main_leaf(lever, drop, mtow, static, give, pod) == _old_main_leaf(lever, drop, mtow, static, give,
                                                                                     pod)
        checked += 1
    assert checked == 288


def test_the_mount_holds_at_the_deepest_beam_exactly_when_it_holds_at_the_found_depth() -> None:
    import itertools

    from src.tools import main_leaf as ml
    from src.units import G0

    verdicts = []
    for lever, drop, mtow, pod in itertools.product((0.06, 0.12, 0.2), (0.05, 0.18), (2.0, 9.0, 18.0), (0.06, 0.3)):
        static = 0.45 * mtow * G0
        for strip, n in itertools.product(range(len(ml.STRIPS_M)), range(1, ml.MOST_STRIPS + 1)):
            leaf = ml._leaf(strip, n, lever, drop, mtow, static)
            old = max(r for _, r, _, _ in ml.mount_rows(leaf, mtow, static, pod)) * ml.ULTIMATE <= 1.0
            assert ml._mount_holds(leaf, mtow, pod) == old
            verdicts.append(old)
    assert any(verdicts) and not all(verdicts)


# ------------------------------------------------------------------ step 4: the worker pool


def _square_or_refuse(n: int) -> int:
    """A synthetic candidate: refuses (a typed refusal) at 3, fails (a plain error) at 5, else its square."""
    from src.tools.fabrication.refusals import KitUnavailable

    if n == 3:
        raise KitUnavailable("candidate 3 is refused")
    if n == 5:
        raise ZeroDivisionError("candidate 5 fails")
    return n * n


def test_the_worker_count_comes_from_one_setting(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    monkeypatch.setenv(parallel.WORKERS_ENV, "3")
    assert parallel.worker_count() == 3
    monkeypatch.setenv(parallel.WORKERS_ENV, "1")
    assert parallel.worker_count() == 1
    monkeypatch.delenv(parallel.WORKERS_ENV)
    assert 1 <= parallel.worker_count() <= parallel.MAX_DEFAULT_WORKERS
    monkeypatch.setenv(parallel.WORKERS_ENV, "0")
    with pytest.raises(ValueError, match=parallel.WORKERS_ENV):
        parallel.worker_count()


def test_the_test_suite_runs_sequentially_unless_a_test_asks() -> None:
    from src.tools import parallel

    assert parallel.worker_count() == 1


@pytest.mark.parametrize("workers", ["1", "3"])
def test_parallel_outcomes_are_the_sequential_ones_in_order(monkeypatch, workers) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel
    from src.tools.fabrication.refusals import KitUnavailable

    monkeypatch.setenv(parallel.WORKERS_ENV, workers)
    with parallel.pool_scope():
        outcomes = parallel.outcomes_in_order(_square_or_refuse, range(7))
    assert [o.value for o in outcomes if o.error is None] == [0, 1, 4, 16, 36]
    errors = {i: o.error for i, o in enumerate(outcomes) if o.error is not None}
    assert set(errors) == {3, 5}
    assert isinstance(errors[3], KitUnavailable) and str(errors[3]) == "candidate 3 is refused"
    assert isinstance(errors[5], ZeroDivisionError)
    with pytest.raises(KitUnavailable, match="candidate 3"):
        outcomes[3].result()


def test_the_pool_is_started_lazily_and_a_failed_closure_lets_go_of_its_jobs(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    parallel.shut_down_pool()
    monkeypatch.setenv(parallel.WORKERS_ENV, "2")
    with pytest.raises(RuntimeError, match="the closure failed"):
        with parallel.pool_scope() as scope:
            assert scope.executor is None and parallel.shared_pool() is None  # nothing started before the work
            parallel.outcomes_in_order(_square_or_refuse, range(4))
            started = scope.executor
            assert started is not None and started is parallel.shared_pool()
            raise RuntimeError("the closure failed")
    assert scope.futures == []  # its jobs let go; the shared pool stays warm for the next closure (fix round 1, I2)
    assert parallel.shared_pool() is started


def test_without_a_scope_the_work_runs_here(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    monkeypatch.setenv(parallel.WORKERS_ENV, "4")
    assert [o.value for o in parallel.outcomes_in_order(_square_or_refuse, (1, 2))] == [1, 4]


# ------------------------------------------------------------------ step 4 (iii): the pod search looked ahead


def _passes_above_0_3137(d: float) -> bool:
    """A synthetic pod check: passes from 0.3137 m, with a hole (fails again) at 0.330-0.335 m, raises at 0.349 m."""
    if 0.3489 < d < 0.3491:
        raise ZeroDivisionError("check fails to run")
    return d >= 0.3137 and not 0.330 <= d <= 0.335


def _sequential_bisect(lo: float, hi: float, tol: float) -> float:
    from src.tools.fabrication.kit_pod import _bisect

    return _bisect(_passes_above_0_3137, lo, hi, tol)


@pytest.mark.parametrize("workers", ["1", "2", "5", "8"])
@pytest.mark.parametrize("lo,hi", [(0.30, 0.32), (0.30, 0.34), (0.25, 0.40), (0.31, 0.3138)])
def test_the_bisection_looked_ahead_is_the_sequential_one(monkeypatch, workers, lo, hi) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel
    from src.tools.fabrication import search_ahead

    monkeypatch.setenv(parallel.WORKERS_ENV, workers)
    with parallel.pool_scope():
        ahead = search_ahead.bisect(_passes_above_0_3137, lo, hi, 1e-4)
    assert ahead == _sequential_bisect(lo, hi, 1e-4)


def test_a_check_that_fails_in_the_look_ahead_fails_where_the_sequential_one_does(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel
    from src.tools.fabrication import search_ahead

    monkeypatch.setenv(parallel.WORKERS_ENV, "4")
    with pytest.raises(ZeroDivisionError):
        _sequential_bisect(0.3, 0.398, 1e-4)  # its first mid is 0.349
    with parallel.pool_scope(), pytest.raises(ZeroDivisionError, match="fails to run"):
        search_ahead.bisect(_passes_above_0_3137, 0.3, 0.398, 1e-4)
    with parallel.pool_scope():  # a node the sequential path never reaches does not fail the search
        assert search_ahead.bisect(_passes_above_0_3137, 0.30, 0.3492, 1e-4) == _sequential_bisect(0.30, 0.3492, 1e-4)


@pytest.mark.parametrize("workers", ["1", "3"])
def test_the_first_passing_step_looked_ahead_is_the_sequential_one(monkeypatch, workers) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel
    from src.tools.fabrication import search_ahead

    steps = [0.25 * 1.02**k for k in range(40)]
    monkeypatch.setenv(parallel.WORKERS_ENV, workers)
    with parallel.pool_scope():
        assert search_ahead.first_passing(_passes_above_0_3137, steps) == next(
            i for i, d in enumerate(steps) if _passes_above_0_3137(d))
        assert search_ahead.first_passing(_passes_above_0_3137, steps[:5]) is None


class _Unpicklable(Exception):
    def __reduce__(self):  # type: ignore[no-untyped-def]
        raise TypeError("cannot pickle this refusal")


def _raises_unpicklable(n: int) -> int:
    if n == 1:
        raise _Unpicklable("only here")
    return n


def test_an_exception_that_does_not_pickle_is_met_in_the_parent(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    monkeypatch.setenv(parallel.WORKERS_ENV, "2")
    with parallel.pool_scope():
        outcomes = parallel.outcomes_in_order(_raises_unpicklable, range(3))
    assert outcomes[0].value == 0 and outcomes[2].value == 2 and isinstance(outcomes[1].error, _Unpicklable)


def test_a_broken_pool_runs_the_work_here_in_order(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    monkeypatch.setenv(parallel.WORKERS_ENV, "2")
    with parallel.pool_scope() as scope:
        assert [o.value for o in parallel.outcomes_in_order(_quiet_number, range(3))] == [0, 1, 2]
        broken = parallel.outcomes_in_order(_kill_the_worker_in_a_worker_only, range(3))
        assert [o.value for o in broken] == [0, 1, 2]  # read in order: the break is met, the rest run here
        assert scope.is_broken
        assert [o.value for o in parallel.outcomes_in_order(_quiet_number, range(2))] == [0, 1]
    broken_pool = scope.executor
    with parallel.pool_scope() as after:  # the next closure starts a fresh pool
        assert [o.value for o in parallel.outcomes_in_order(_quiet_number, range(3))] == [0, 1, 2]
        assert after.executor is not None and after.executor is not broken_pool and not after.is_broken


def _quiet_number(n: int) -> int:
    return n


def _kill_the_worker_in_a_worker_only(n: int) -> int:
    import multiprocessing

    if n == 1 and multiprocessing.parent_process() is not None:
        os._exit(3)  # a worker that dies abruptly (as one whose parent script is not guarded)
    return n


def _length(item) -> int:  # type: ignore[no-untyped-def]
    return len(item)


def test_a_job_that_does_not_pickle_runs_here(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import types

    from src.tools import parallel

    monkeypatch.setenv(parallel.WORKERS_ENV, "2")
    proxy = types.MappingProxyType({"a": 1, "b": 2})  # as a sizing record's nested mappings: it does not pickle
    with parallel.pool_scope():
        assert [o.value for o in parallel.outcomes_in_order(_length, [proxy, "abc"])] == [2, 3]


# ------------------------------------------------------------------ step 4 (i): the tail-boom tubes' kits built ahead


def _typed(value):  # type: ignore[no-untyped-def]
    """A kept kit or refusal as compared: its type, its words and every typed field (fix round 1, M5). Task 17b: g1's
    tubes now build whole kits, whose text names their parts' outlines by their place in memory; a kit is compared by
    each part's label, area and place, its tubes, its notes and its report instead."""
    from src.tools.fabrication.kit import Kit

    if isinstance(value, Kit):
        parts = tuple((p.label, p.family, round(p.outline.area, 12), tuple(round(c, 9) for c in p.location.position))
                      for p in value.parts)
        return "Kit", parts, repr(value.tubes), value.notes, repr(value.side_plates)
    fields = sorted((k, repr(v)) for k, v in vars(value).items() if k != "__notes__") if isinstance(
        value, BaseException) else ()
    return type(value).__name__, str(value), tuple(fields)


def _tube_choice_on_g1(catalog_path):  # type: ignore[no-untyped-def]
    """g1's tube choice on its kit pod: (the refusal's type and words, or the tube chosen), and the kits kept."""
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.database.matcher import select_bom
    from src.tools.fabrication import closure_kit
    from src.tools.fabrication.kit_pod import kit_pod
    from src.tools.fabrication.spar_choice import clear_spar_choice_cache
    from src.tools.sizing.mission_solver import component_needs, size_aircraft
    from tests.reference_designs import CASES

    closure_kit.forget_kits()
    clear_spar_choice_cache()
    sizing = size_aircraft(CASES["g1"], {})
    bom = select_bom(catalog_path, component_needs(sizing, CASES["g1"]))
    pod = kit_pod(sizing, bom, DEFAULT_FABRICATION).pod
    try:
        found = closure_kit._chosen(sizing, bom, pod, DEFAULT_FABRICATION)
        outcome = ("chosen", found[0].tube)
    except Exception as exc:  # noqa: BLE001 - the refusal is the result compared
        outcome = _typed(exc)
    kept = {key[-2:]: _typed(v) for key, v in closure_kit._KITS.items()}
    closure_kit.forget_kits()
    return outcome, kept


def test_the_tube_kits_built_ahead_give_the_sequential_choice(monkeypatch, catalog) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    sequential = _tube_choice_on_g1(catalog)
    monkeypatch.setenv(parallel.WORKERS_ENV, "4")
    with parallel.pool_scope() as scope:
        ahead = _tube_choice_on_g1(catalog)
        assert scope.executor is not None  # the kits were built ahead in the workers
    assert ahead[0] == sequential[0]
    assert ahead[1] == sequential[1]


# ------------------------------------------------------------------ step 5: the quick weighing, measured only


def test_a_pass_that_builds_a_kit_records_its_quick_and_built_weight(caplog) -> None:  # type: ignore[no-untyped-def]
    import logging
    from types import SimpleNamespace

    from src.tools.as_built import quick_weight
    from src.tools.sizing.built_mass import BuiltMass
    from src.tools.sizing.pod_shape import PodShape

    sizing = SimpleNamespace(empty_mass_breakdown={"wing": 0.50, "fuselage": 0.40, "avionics": 0.2})
    built = BuiltMass({"wing": 0.55, "fuselage": 0.38}, PodShape.round_pod(0.13, 0.9), 0.13,
                      tail_boom_tube_m=(0.012, 0.010), kit_refusal="not ready")
    with caplog.at_level(logging.DEBUG, logger=quick_weight.__name__):
        quick_weight.record_weighing(sizing, built, True)  # type: ignore[arg-type]
        quick_weight.record_weighing(sizing, None, False)  # type: ignore[arg-type]
    (record,) = [r for r in caplog.records if hasattr(r, "weighing")]
    found = record.weighing
    assert found.items == (("wing", 0.50, 0.55), ("fuselage", 0.40, 0.38))
    assert abs(found.quick_kg - 0.90) < 1e-12 and abs(found.built_kg - 0.93) < 1e-12
    assert found.tail_boom_tube_m == (0.012, 0.010) and found.kit_refusal == "not ready" and found.first_pass
