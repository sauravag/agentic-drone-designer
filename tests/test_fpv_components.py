"""FPV part and reference schemas: every figure names a dated https source (spec section 10)."""

import datetime as dt
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import pytest
from pydantic import BaseModel, ValidationError

from src.schemas.fpv_components import FpvSource
from src.tools.database.catalog_variants import MAX_CELL_V
from src.tools.database.cell_voltages import LOADED_MIN_V_CELL
from src.units import G0, INCH_TO_M
from tests import fpv_fixtures as fx

ALL_BUILDERS: tuple[Callable[..., BaseModel], ...] = (
    fx.fixture_motor, fx.fixture_propeller, fx.fixture_esc, fx.fixture_pack, fx.fixture_flight_controller,
    fx.fixture_gps, fx.fixture_receiver, fx.fixture_camera, fx.fixture_vtx, fx.fixture_antenna, fx.fixture_goggles,
    fx.fixture_frame, fx.fixture_build, fx.fixture_thrust_row, fx.fixture_practice_default)


# Each model's figure set, pinned: widening NON_FIGURE_FIELDS must not silently exempt a figure (review M1).
FIGURE_SETS: tuple[tuple[Callable[..., BaseModel], frozenset[str]], ...] = (
    (fx.fixture_motor, frozenset({"mass_kg", "cells_min", "cells_max", "kv", "rm_ohm", "i0_a", "max_current_a",
                                  "max_power_w", "prop_sizes_in", "stator", "shaft_diameter_mm", "mount_pattern"})),
    (fx.fixture_propeller, frozenset({"mass_kg", "family", "size_class_in", "diameter_m", "pitch_m", "blades",
                                      "hub_mount", "hub_shaft_mm"})),
    (fx.fixture_esc, frozenset({"mass_kg", "cells_min", "cells_max", "continuous_current_a", "burst_current_a",
                                "mount_pattern"})),
    (fx.fixture_pack, frozenset({"mass_kg", "chemistry", "series", "capacity_mah", "continuous_c", "burst_c",
                                 "burst_duration_s", "nominal_voltage_v", "connector"})),
    (fx.fixture_flight_controller, frozenset({"mass_kg", "cells_min", "cells_max", "mcu", "ardupilot_board",
                                              "mount_pattern", "has_analog_osd", "power_w"})),
    (fx.fixture_gps, frozenset({"mass_kg", "gnss", "has_compass", "power_w"})),
    (fx.fixture_receiver, frozenset({"mass_kg", "protocol", "band", "power_w"})),
    (fx.fixture_camera, frozenset({"mass_kg", "size_class", "power_w"})),
    (fx.fixture_vtx, frozenset({"mass_kg", "power_levels_mw", "max_level_power_w", "antenna_connector",
                                "mount_pattern"})),
    (fx.fixture_antenna, frozenset({"mass_kg", "connector"})),
    (fx.fixture_goggles, frozenset({"mass_kg", "receiver"})),
    (fx.fixture_frame, frozenset({"prop_size_in", "mass_kg", "wheelbase_mm", "arm_thickness_mm"})),
    (fx.fixture_build, frozenset({"category", "prop_size_in", "all_up_weight_kg", "pack_name"})),
    (fx.fixture_thrust_row, frozenset({"voltage_v", "throttle", "thrust_g", "current_a", "rpm"})),
    (fx.fixture_practice_default, frozenset({"value"})),
)


def _source(**over: Any) -> FpvSource:
    fields: dict[str, Any] = {"url": f"https://{fx.FIXTURE_SOURCE_HOST}/a", "retrieved": dt.date(2026, 1, 1),
                              "figures": ("mass_kg",)}
    return FpvSource(**{**fields, **over})


def test_source_needs_https_a_past_date_and_figures() -> None:
    today = dt.datetime.now(dt.timezone.utc).date()
    assert _source().url.startswith("https://")
    with pytest.raises(ValidationError, match="https://"):
        _source(url=f"http://{fx.FIXTURE_SOURCE_HOST}/a")
    with pytest.raises(ValidationError, match="future"):
        _source(retrieved=today + dt.timedelta(days=2))
    with pytest.raises(ValidationError, match="figures"):
        _source(figures=())


@pytest.mark.parametrize("builder", ALL_BUILDERS, ids=lambda b: b.__name__)
def test_every_fixture_builder_returns_a_valid_row(builder: Callable[..., BaseModel]) -> None:
    row = builder()
    assert row.model_config.get("frozen") is True
    assert all(s.url.startswith(f"https://{fx.FIXTURE_SOURCE_HOST}/") for s in row.sources)


def test_figure_sets_cover_every_model() -> None:
    assert {b.__name__ for b, _ in FIGURE_SETS} == {b.__name__ for b in ALL_BUILDERS}


@pytest.mark.parametrize(("builder", "expected"), FIGURE_SETS, ids=lambda v: getattr(v, "__name__", ""))
def test_each_model_figure_set_is_pinned(builder: Callable[..., BaseModel], expected: frozenset[str]) -> None:
    model = type(builder())
    assert model.NON_FIGURE_FIELDS <= set(model.model_fields)
    assert frozenset(model.figure_fields()) == expected


def test_every_figure_needs_a_source() -> None:
    with pytest.raises(ValidationError, match="kv has no source"):
        fx.fixture_motor(sources=(fx.fixture_source("mass_kg", "rm_ohm", "i0_a", "max_current_a"),))


def test_source_cannot_name_an_unknown_figure() -> None:
    with pytest.raises(ValidationError, match="kvv"):
        fx.fixture_motor(sources=(fx.fixture_source(*fx.figures_of(fx.fixture_motor()), "kvv"),))


def test_source_cannot_name_a_non_figure_field() -> None:
    with pytest.raises(ValidationError, match="vendor"):
        fx.fixture_motor(sources=(fx.fixture_source(*fx.figures_of(fx.fixture_motor()), "vendor"),))


def test_figures_may_be_split_across_sources() -> None:
    figures = fx.figures_of(fx.fixture_motor())
    motor = fx.fixture_motor(sources=(fx.fixture_source(*figures[:3]), fx.fixture_source(*figures[3:])))
    assert len(motor.sources) == 2


def test_unset_optional_figure_needs_no_source() -> None:
    figures = tuple(f for f in fx.figures_of(fx.fixture_motor()) if f != "max_power_w")
    motor = fx.fixture_motor(max_power_w=None, sources=(fx.fixture_source(*figures),))
    assert motor.max_power_w is None


def test_part_needs_a_source_and_a_plausible_mass() -> None:
    with pytest.raises(ValidationError, match="sources"):
        fx.fixture_motor(sources=())
    with pytest.raises(ValidationError, match="mass_kg"):
        fx.fixture_motor(mass_kg=30.0)  # grams typed as kilograms
    with pytest.raises(ValidationError, match="extra"):
        fx.fixture_motor(colour="red")


def test_parts_are_frozen() -> None:
    motor = fx.fixture_motor()
    with pytest.raises(ValidationError):
        motor.kv = 1.0  # type: ignore[misc]


def test_pack_derived_quantities() -> None:
    p = fx.fixture_pack(series=6, capacity_mah=1300.0, continuous_c=100.0, nominal_voltage_v=22.2)
    assert p.capacity_wh == pytest.approx(1.3 * 22.2)
    assert p.max_continuous_a == pytest.approx(130.0)
    assert p.charged_voltage_v == pytest.approx(6 * MAX_CELL_V)
    assert p.sagged_voltage_v == pytest.approx(6 * LOADED_MIN_V_CELL["lipo"])


def test_pack_burst_rating_is_optional_and_needs_its_duration_to_count() -> None:
    assert fx.fixture_pack().max_burst_a is None
    no_duration = fx.fixture_pack(capacity_mah=1300.0, continuous_c=100.0, burst_c=200.0)
    assert no_duration.max_burst_a is None  # a burst rating with no published duration is not used
    rated = fx.fixture_pack(capacity_mah=1300.0, continuous_c=100.0, burst_c=200.0, burst_duration_s=10.0)
    assert rated.max_burst_a == pytest.approx(260.0)


def test_pack_burst_duration_without_a_burst_rating_is_refused() -> None:
    with pytest.raises(ValidationError, match="burst_duration_s"):
        fx.fixture_pack(burst_duration_s=10.0)


def test_pack_burst_rating_below_continuous_is_refused() -> None:
    with pytest.raises(ValidationError, match="burst_c"):
        fx.fixture_pack(continuous_c=100.0, burst_c=50.0)


def test_li_ion_pack_sags_to_the_li_ion_floor() -> None:
    p = fx.fixture_pack(chemistry="li_ion", series=4)
    assert p.sagged_voltage_v == pytest.approx(4 * LOADED_MIN_V_CELL["li_ion"])


def test_prop_class_follows_rounded_diameter() -> None:
    assert fx.fixture_propeller(size_class_in=5, diameter_m=5.1 * INCH_TO_M).size_class_in == 5
    with pytest.raises(ValidationError, match="size class"):
        fx.fixture_propeller(size_class_in=5, diameter_m=7.0 * INCH_TO_M)
    # Half-open classes: an x.5 in propeller belongs to the class above, never to both.
    assert fx.fixture_propeller(size_class_in=6, diameter_m=5.5 * INCH_TO_M).size_class_in == 6
    assert fx.fixture_propeller(size_class_in=5, diameter_m=4.5 * INCH_TO_M).size_class_in == 5
    with pytest.raises(ValidationError, match="size class"):
        fx.fixture_propeller(size_class_in=5, diameter_m=5.5 * INCH_TO_M)
    with pytest.raises(ValidationError, match="size_class_in"):
        fx.fixture_propeller(size_class_in=8, diameter_m=8.0 * INCH_TO_M)
    with pytest.raises(ValidationError, match="blades"):
        fx.fixture_propeller(blades=5)


@pytest.mark.parametrize("builder", (fx.fixture_motor, fx.fixture_esc, fx.fixture_flight_controller),
                         ids=lambda b: b.__name__)
def test_cell_range_must_be_ordered(builder: Callable[..., BaseModel]) -> None:
    with pytest.raises(ValidationError, match="cells_min"):
        builder(cells_min=7, cells_max=6)


def test_thrust_row_units() -> None:
    row = fx.fixture_thrust_row(thrust_g=1000.0)
    assert row.thrust_n == pytest.approx(G0)
    assert fx.fixture_thrust_row(voltage_v=None).voltage_v is None
    with pytest.raises(ValidationError, match="throttle"):
        fx.fixture_thrust_row(throttle=0.0)
    with pytest.raises(ValidationError, match="throttle"):
        fx.fixture_thrust_row(throttle=1.1)


def test_gps_without_compass_is_refused() -> None:
    with pytest.raises(ValidationError, match="compass"):
        fx.fixture_gps(has_compass=False)


def test_flight_controller_mcu_is_f405_or_h743() -> None:
    assert fx.fixture_flight_controller(mcu="H743").mcu == "H743"
    with pytest.raises(ValidationError, match="mcu"):
        fx.fixture_flight_controller(mcu="F722")


def test_stack_mount_is_a_known_pattern() -> None:
    with pytest.raises(ValidationError, match="mount_pattern"):
        fx.fixture_esc(mount_pattern="16x16")


def test_reference_rows_check_their_figures() -> None:
    with pytest.raises(ValidationError, match="wheelbase_mm has no source"):
        fx.fixture_frame(sources=(fx.fixture_source("prop_size_in", "mass_kg"),))
    assert fx.fixture_frame(id=3).id == 3
    with pytest.raises(ValidationError, match="value has no source"):
        fx.fixture_practice_default(sources=(fx.fixture_source("thrust_g"),))
    with pytest.raises(ValidationError, match="category"):
        fx.fixture_build(category="racing")
    with pytest.raises(ValidationError, match="all_up_weight_kg"):
        fx.fixture_build(all_up_weight_kg=650.0)  # grams typed as kilograms


def test_fpv_schemas_do_not_import_the_pack_builder_or_seed_data() -> None:
    code = ("import sys, src.schemas.fpv_components, src.schemas.fpv_references\n"
            "for name in ('src.tools.database.packs', 'src.tools.database.seed_data'):\n"
            "    assert name not in sys.modules, name")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False,
                            cwd=Path(__file__).resolve().parents[1])
    assert result.returncode == 0, result.stderr
