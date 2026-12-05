"""FIXTURE rows for the FPV schemas. Every value here is a test input, not a sourced figure: the sources point at
the reserved `.invalid` host so a fixture can never pass for a real catalogue row."""

import dataclasses
import datetime as dt
from typing import Any, Final, TypeVar

from src.schemas.fpv_components import (FpvAntenna, FpvCamera, FpvEsc, FpvFlightController, FpvGoggles, FpvGps,
                                        FpvMotor, FpvPack, FpvPropeller, FpvReceiver, FpvSource, FpvVtx, SourcedRow)
from src.schemas.fpv_references import CommercialBuild, CommercialFrame, PracticeDefault, ThrustTableRow
from src.tools.database.fpv_seed import FpvCatalog
from src.units import INCH_TO_M

FIXTURE_SOURCE_HOST: Final[str] = "fixture.invalid"
FIXTURE_RETRIEVED: Final[dt.date] = dt.date(2026, 1, 1)
FIXTURE_NOTE: Final[str] = "FIXTURE"

RowT = TypeVar("RowT", bound=SourcedRow)


def fixture_source(*figures: str) -> FpvSource:
    return FpvSource(url=f"https://{FIXTURE_SOURCE_HOST}/source", retrieved=FIXTURE_RETRIEVED, figures=figures,
                     note=FIXTURE_NOTE)


def figures_of(row: SourcedRow) -> tuple[str, ...]:
    return type(row).figure_fields()


def _build(model: type[RowT], defaults: dict[str, Any], over: dict[str, Any]) -> RowT:
    """Defaults overlaid with `over`; unless `over` gives sources, one FIXTURE source backs every figure."""
    fields = {**defaults, **over}
    if "sources" not in over:
        fields["sources"] = (fixture_source(*model.figure_fields()),)
    return model(**fields)


def _part(name: str, mass_kg: float) -> dict[str, Any]:
    return {"name": name, "vendor": "FIXTURE vendor", "mass_kg": mass_kg}


def fixture_motor(**over: Any) -> FpvMotor:
    return _build(FpvMotor, {**_part("FIXTURE 2207 motor", 0.032), "kv": 1950.0, "rm_ohm": 0.07, "i0_a": 1.2,
                             "max_current_a": 40.0, "max_power_w": 900.0, "cells_min": 4, "cells_max": 6,
                             "prop_sizes_in": (5,), "stator": "2207", "shaft_diameter_mm": 5.0,
                             "mount_pattern": "16x16 M3"}, over)


def fixture_propeller(**over: Any) -> FpvPropeller:
    return _build(FpvPropeller, {**_part("FIXTURE 5x4.3x3", 0.0045), "family": "FIXTURE", "size_class_in": 5,
                                 "diameter_m": 5.0 * INCH_TO_M, "pitch_m": 4.3 * INCH_TO_M, "blades": 3,
                                 "hub_mount": "5 mm", "hub_shaft_mm": 5.0}, over)


def fixture_esc(**over: Any) -> FpvEsc:
    return _build(FpvEsc, {**_part("FIXTURE 4in1 ESC", 0.012), "continuous_current_a": 50.0,
                           "burst_current_a": 60.0, "cells_min": 3, "cells_max": 6, "mount_pattern": "30.5x30.5"},
                  over)


def fixture_pack(**over: Any) -> FpvPack:
    return _build(FpvPack, {**_part("FIXTURE 6S pack", 0.22), "chemistry": "lipo", "series": 6,
                            "capacity_mah": 1300.0, "continuous_c": 100.0, "nominal_voltage_v": 22.2,
                            "connector": "XT60"}, over)


def fixture_flight_controller(**over: Any) -> FpvFlightController:
    return _build(FpvFlightController, {**_part("FIXTURE F405 FC", 0.008), "mcu": "F405",
                                        "ardupilot_board": "FIXTUREF405", "cells_min": 3, "cells_max": 6,
                                        "mount_pattern": "30.5x30.5", "has_analog_osd": True, "power_w": 1.0},
                  over)


def fixture_gps(**over: Any) -> FpvGps:
    return _build(FpvGps, {**_part("FIXTURE GPS", 0.01), "gnss": "M10", "has_compass": True, "power_w": 0.5},
                  over)


def fixture_receiver(**over: Any) -> FpvReceiver:
    return _build(FpvReceiver, {**_part("FIXTURE ELRS RX", 0.001), "protocol": "ELRS", "band": "2.4GHz",
                                "power_w": 0.3}, over)


def fixture_camera(**over: Any) -> FpvCamera:
    return _build(FpvCamera, {**_part("FIXTURE camera", 0.006), "size_class": "micro", "power_w": 1.0}, over)


def fixture_vtx(**over: Any) -> FpvVtx:
    return _build(FpvVtx, {**_part("FIXTURE VTX", 0.006), "power_levels_mw": (25, 200, 400),
                           "max_level_power_w": 4.0, "antenna_connector": "MMCX", "mount_pattern": "20x20"}, over)


def fixture_antenna(**over: Any) -> FpvAntenna:
    return _build(FpvAntenna, {**_part("FIXTURE antenna", 0.005), "connector": "MMCX"}, over)


def fixture_goggles(**over: Any) -> FpvGoggles:
    return _build(FpvGoggles, {**_part("FIXTURE goggles", 0.4), "receiver": "analog 5.8GHz"}, over)


def fixture_frame(**over: Any) -> CommercialFrame:
    return _build(CommercialFrame, {"name": "FIXTURE 5in frame", "vendor": "FIXTURE vendor", "prop_size_in": 5,
                                    "mass_kg": 0.12, "wheelbase_mm": 225.0, "arm_thickness_mm": 5.0}, over)


def fixture_build(**over: Any) -> CommercialBuild:
    return _build(CommercialBuild, {"name": "FIXTURE 5in build", "vendor": "FIXTURE vendor",
                                    "category": "freestyle", "prop_size_in": 5, "all_up_weight_kg": 0.65,
                                    "pack_name": "FIXTURE 6S pack"}, over)


def fixture_thrust_row(**over: Any) -> ThrustTableRow:
    return _build(ThrustTableRow, {"motor_name": "FIXTURE 2207 motor", "propeller_name": "FIXTURE 5x4.3x3",
                                   "voltage_v": 24.0, "throttle": 1.0, "thrust_g": 1500.0, "current_a": 40.0,
                                   "rpm": 30000.0},
                  over)


def fixture_practice_default(**over: Any) -> PracticeDefault:
    return _build(PracticeDefault, {"profile": "freestyle", "field": "thrust_to_weight_min", "value": 4.0}, over)


def fixture_catalog(**over: Any) -> FpvCatalog:
    """One FIXTURE row per table and reference kind; `over` replaces whole tuples (e.g. `motors=(...)`)."""
    catalog = FpvCatalog(
        motors=(fixture_motor(),), propellers=(fixture_propeller(),), escs=(fixture_esc(),), packs=(fixture_pack(),),
        flight_controllers=(fixture_flight_controller(),), gps_units=(fixture_gps(),),
        receivers=(fixture_receiver(),), cameras=(fixture_camera(),), vtxs=(fixture_vtx(),),
        antennas=(fixture_antenna(),), goggles=(fixture_goggles(),), frames=(fixture_frame(),),
        builds=(fixture_build(),), thrust_tables=(fixture_thrust_row(),), practice=(fixture_practice_default(),))
    return dataclasses.replace(catalog, **over)
