"""Radio links chosen by rated range and radio horizon; RC receiver chosen for the local zone."""
import math

import pytest

from src.schemas.changes import RequirementChanges
from src.schemas.components import RcReceiver, TelemetryLink
from src.schemas.requirements import ARK_JETSON_PAB, CUBE_ORANGE_PLUS, OperationalRequirements
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical.links import (GROUND_ANTENNA_BOUNDS_M, LINK_RANGE_MARGIN, RC_LOCAL_RANGE_KM, LinkError,
                                        radio_horizon_km, select_receiver, select_telemetry)
from src.tools.sizing.errors import SizingDivergenceError
from src.ui import presenters
from src.ui.examples import EXAMPLE_MISSIONS
from tests.reference_designs import REQ_FAILED

LINKS = catalog_rows("telemetry_links")
RECEIVERS = catalog_rows("rc_receivers")


def _req(radius_km: float, ceiling_m: float = 500.0, **extra: float) -> OperationalRequirements:
    return REQ_FAILED.model_copy(update={"combat_radius_km": radius_km, "service_ceiling_m": ceiling_m,
                                         "takeoff_altitude_m": 0.0, **extra})


def test_horizon_formula() -> None:
    assert radio_horizon_km(2.0, 500.0) == pytest.approx(4.12 * (math.sqrt(2.0) + math.sqrt(500.0)))
    assert radio_horizon_km(2.0, 500.0) == pytest.approx(97.97, abs=0.05)


def test_link_covers_radius_with_margin() -> None:
    link = select_telemetry(_req(30.0), LINKS)
    assert link.rated_range_km >= LINK_RANGE_MARGIN * 30.0


def test_lightest_adequate_link_chosen() -> None:
    assert select_telemetry(_req(10.0), LINKS).name == "Doodle Labs Mini Mesh Rider"  # 34 g, 50 km (e097465)
    adequate = [lk for lk in LINKS if lk.rated_range_km >= LINK_RANGE_MARGIN * 60.0]
    assert select_telemetry(_req(60.0), LINKS).mass_kg == min(lk.mass_kg for lk in adequate)


def test_ties_break_by_power_then_name() -> None:
    a = TelemetryLink(name="B", mass_kg=0.1, power_w=5, band="x", rated_range_km=50, serial_protocol=2)
    b = a.model_copy(update={"name": "A", "power_w": 9.0})
    c = a.model_copy(update={"name": "C"})
    assert select_telemetry(_req(10.0), [b, a, c]).name == "B"  # lowest power wins the mass tie
    assert select_telemetry(_req(10.0), [c, a.model_copy(update={"name": "A"})]).name == "A"  # then name


def test_radius_beyond_every_link_is_readable() -> None:
    req = _req(150.0, ceiling_m=4000.0)  # horizon ~ 270 km, 1.25 x 150 = 187.5 km: only BluSDR-200 reaches
    assert select_telemetry(req, LINKS).name.endswith("BluSDR-200")
    short = [lk for lk in LINKS if lk.rated_range_km < 187.5]
    with pytest.raises(LinkError) as exc:
        select_telemetry(req, short)
    assert isinstance(exc.value, SizingDivergenceError)
    msg = str(exc.value)
    assert "150" in msg and "187.5" in msg and max(short, key=lambda lk: lk.rated_range_km).name in msg


def test_radius_beyond_horizon_is_readable() -> None:
    with pytest.raises(LinkError) as exc:
        select_telemetry(_req(100.0), LINKS)  # horizon ~98 km at 500 m ceiling
    msg = str(exc.value)
    assert "horizon" in msg and "98.0 km" in msg and "2 m" in msg and "500 m" in msg


def test_aircraft_height_is_ceiling_above_takeoff_and_antenna_height_counts() -> None:
    high = _req(100.0, ceiling_m=1500.0, takeoff_altitude_m=1000.0)
    with pytest.raises(LinkError):
        select_telemetry(high, LINKS)  # only 500 m above the ground station
    assert select_telemetry(high.model_copy(update={"ground_antenna_height_m": 30.0}), LINKS)


def test_receiver_covers_local_zone() -> None:
    rx = select_receiver(RECEIVERS, CUBE_ORANGE_PLUS)
    assert rx.rated_range_km is not None and rx.rated_range_km >= RC_LOCAL_RANGE_KM
    assert select_receiver(RECEIVERS, ARK_JETSON_PAB).name == rx.name


def test_receiver_with_unknown_range_is_not_eligible() -> None:
    unknown = [r for r in RECEIVERS if r.rated_range_km is None]
    assert unknown, "catalogue has an ELRS receiver without a range"
    with pytest.raises(LinkError, match="2 km"):
        select_receiver(unknown, CUBE_ORANGE_PLUS)


def test_receiver_refusal_names_receivers_excluded_for_unknown_range() -> None:
    unknown = [r for r in RECEIVERS if r.rated_range_km is None]
    with pytest.raises(LinkError, match="range not published") as exc:
        select_receiver(unknown, CUBE_ORANGE_PLUS)
    assert unknown[0].name in str(exc.value)


def test_no_height_above_ground_station_is_readable() -> None:
    flat = _req(10.0).model_copy(update={"takeoff_altitude_m": 600.0})  # ceiling 500 m: unreachable when validated
    with pytest.raises(LinkError, match="not above the take-off altitude"):
        select_telemetry(flat, LINKS)


def test_receiver_must_be_lightest_with_protocol_support() -> None:
    light = RcReceiver(name="Light", mass_kg=0.0001, protocol="CRSF", rc_protocols_bit=9, rated_range_km=5.0)
    foreign = light.model_copy(update={"name": "Foreign", "mass_kg": 0.00001, "rc_protocols_bit": 3})
    assert select_receiver([*RECEIVERS, light, foreign], CUBE_ORANGE_PLUS).name == "Light"


def test_ground_antenna_field_in_form() -> None:
    lo, hi = GROUND_ANTENNA_BOUNDS_M
    assert (lo, hi) == (0.5, 30.0) and OperationalRequirements.model_fields["ground_antenna_height_m"].default == 2.0
    fields = {f[0]: f for section in presenters.NUMBER_FIELDS.values() for f in section}
    _, form_lo, form_hi, _, _ = fields["ground_antenna_height_m"]
    assert (form_lo, form_hi) == (lo, hi)  # the form's bounds are the schema's
    assert "ground_antenna_height_m" in fields and "ground_antenna_height_m" in presenters.FIELD_LABELS
    for bad in (0.4, 30.1):
        with pytest.raises(ValueError):
            OperationalRequirements.model_validate({**REQ_FAILED.model_dump(), "ground_antenna_height_m": bad})
    assert all(p.ground_antenna_height_m == 2.0 for p in EXAMPLE_MISSIONS.values())


def test_airspeed_sensor_fitted_defaults_to_fitted_and_legacy_loads() -> None:
    legacy = {k: v for k, v in REQ_FAILED.model_dump().items()
              if k not in ("airspeed_sensor_fitted", "ground_antenna_height_m")}
    req = OperationalRequirements(**legacy)
    assert req.airspeed_sensor_fitted is True and req.ground_antenna_height_m == 2.0
    assert "airspeed_sensor_fitted" in presenters.FIELD_LABELS
    assert {"airspeed_sensor_fitted", "ground_antenna_height_m"} <= set(RequirementChanges.model_fields)
