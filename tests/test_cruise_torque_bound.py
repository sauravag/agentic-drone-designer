"""The cruise motor's torque bound, saved on the propulsion match (ruling (a), 2026-12-29): sizing in this code always
records it, a saved record keeps it, the kit reads it, and without it the kit says the torque is not checked."""

import pytest

from src.schemas.propulsion import PropulsionMatch
from src.tools.fabrication.nose_loads import TORQUE_NOT_CHECKED, motor_loads, torque_bound_nm
from src.tools.propulsion.prop_tables import propeller_table
from src.tools.propulsion.torque_bound import SPEEDS, torque_bound, unreached_note
from src.tools.sizing.mission_solver import size_aircraft
from tests.reference_designs import CASES

G1_PROP: tuple[float, float] = (0.254, 0.254)  # the closed g1's 10 x 10 in propeller (m)


@pytest.fixture(scope="module")
def g1_plain():
    return size_aircraft(CASES["g1"])


def test_a_sizing_in_this_code_records_the_bound_on_its_match(g1_plain) -> None:
    """Condition (3): a kit is built from a sizing; g1 sized here carries the bound, and the kit's reader returns it."""
    bound = g1_plain.propulsion_match.cruise_torque_bound_nm
    assert bound is not None and bound > 0.0
    assert torque_bound_nm(g1_plain) == bound
    assert not any(n.startswith("cruise torque bound") for n in g1_plain.propulsion_match.notes)  # every speed reached


def test_a_saved_record_keeps_the_bound_and_equals_the_live_one(g1_plain) -> None:
    match = g1_plain.propulsion_match
    saved = match.model_dump_json()
    assert '"cruise_torque_bound_nm":' in saved
    loaded = PropulsionMatch.model_validate_json(saved)
    assert loaded == match and loaded.cruise_torque_bound_nm == match.cruise_torque_bound_nm


def test_a_record_written_before_the_bound_loads_without_it(g1_plain) -> None:
    old = g1_plain.propulsion_match.model_dump(mode="json")
    del old["cruise_torque_bound_nm"]
    assert PropulsionMatch.model_validate(old).cruise_torque_bound_nm is None


def test_speeds_the_propellers_table_does_not_reach_are_said_not_skipped() -> None:
    """A slow motor: at rest its no-load speed is on the table, but as the air comes faster the propeller's table
    starts above it (the propeller would windmill). Those speeds are named, the rest still bound the torque."""
    table = propeller_table(*G1_PROP)
    found = torque_bound(table, 4000.0, 40.0, 1.225)
    assert 0 < len(found.unreached_ms) < SPEEDS and found.torque_nm > 0.0
    assert min(found.unreached_ms) > 0.0
    said = unreached_note(found.unreached_ms)
    assert f"at {len(found.unreached_ms)} of its {SPEEDS} airspeeds" in said and "40.0 m/s" in said


def test_without_a_bound_the_motor_s_torque_is_not_checked_and_said(monkeypatch) -> None:
    """Condition (3): no silent fallback. A record without the bound: the torque counted is none, and flagged so."""
    from types import SimpleNamespace  # noqa: PLC0415

    from src.tools.fabrication import nose_checks  # noqa: PLC0415
    from src.tools.fabrication.nose_loads import MotorLoads, NoseLoads  # noqa: PLC0415

    match = SimpleNamespace(cruise_torque_bound_nm=None, operating_points=(SimpleNamespace(
        propulsor="cruise", electrical_power_w=500.0, motor_efficiency=0.8, throttle=0.8, rpm=9000.0),))
    sizing = SimpleNamespace(propulsion_match=match)
    layout = SimpleNamespace(propeller=SimpleNamespace(is_pusher=False, diameter_m=0.254))
    motor = SimpleNamespace(name="cruise_motor", mass_kg=0.15, center_m=(0.05, 0.0, 0.0))
    monkeypatch.setattr("src.tools.fabrication.nose_loads.CRUISE_MOTOR_NAME", "cruise_motor")
    loads = motor_loads(sizing, layout, (motor,))
    assert loads is not None and loads.torque_nm == 0.0 and not loads.has_torque
    nose = NoseLoads(loads, None, (), 0.0, 0.0)
    assert nose_checks._not_checked(nose)[0] == TORQUE_NOT_CHECKED
    held = NoseLoads(MotorLoads(30.0, 0.9, 0.1, 0.15, 0.05), None, (), 0.0, 0.0)
    assert TORQUE_NOT_CHECKED not in nose_checks._not_checked(held)
