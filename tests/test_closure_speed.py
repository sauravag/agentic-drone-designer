"""Task 13n: a faster as-built closure. Every cache returns what the uncached code returns, a changed input misses,
an unchanged one hits, and a cached mutable result comes back as an equal but distinct object."""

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
