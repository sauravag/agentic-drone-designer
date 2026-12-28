"""Task 13n: a faster as-built closure. Every cache returns what the uncached code returns, a changed input misses,
an unchanged one hits, and a cached mutable result comes back as an equal but distinct object."""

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
