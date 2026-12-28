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

