"""The cruise motor's torque bound, saved on the propulsion match (ruling (a), 2026-12-29): sizing in this code always
records it, a saved record keeps it, the kit reads it, and without it the kit says the torque is not checked."""

import math

import pytest

from src.schemas.propulsion import PropulsionMatch
from src.tools.fabrication.nose_loads import TORQUE_NOT_CHECKED, motor_loads, torque_bound_nm
from src.tools.propulsion.prop_tables import propeller_table
from src.tools.propulsion.torque_bound import torque_bound, unreached_note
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
    starts above it (the propeller would windmill). Those speeds are named, from where the table's last J is reached at
    the no-load speed, 4000 rpm x 0.254 m x J / 60; the rest still bound the torque."""
    table = propeller_table(*G1_PROP)
    found = torque_bound(table, 4000.0, 40.0, 1.225)
    reach = 4000.0 * 0.254 * table.j[-1] / 60.0
    assert found.torque_nm is not None and found.torque_nm > 0.0
    assert found.notes == (unreached_note(reach, 40.0),) and f"from {reach:.1f} to 40.0 m/s" in found.notes[0]


def test_without_a_bound_the_motor_s_torque_is_not_checked_and_said(monkeypatch) -> None:
    """Condition (3): no silent fallback. A record without the bound: the torque counted is none, and flagged so."""
    from types import SimpleNamespace  # noqa: PLC0415

    from src.tools.fabrication import nose_checks  # noqa: PLC0415
    from src.tools.fabrication.nose_loads import MotorLoads, NoseLoads  # noqa: PLC0415

    match = SimpleNamespace(cruise_torque_bound_nm=None, cruise_no_load_rpm=None, operating_points=(SimpleNamespace(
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


# ----------------------------------------------------------------------- review-kit-r2: T1 to T6 (tests first) ---
AIR = (1.225, 1.789e-5, 340.3)


def _sweep_max(table, no_load_rpm: float, v: float, steps: int = 2000) -> float:
    """The most torque over a dense even sweep of rpm from the table's bottom up to the no-load speed."""
    from src.tools.propulsion.propulsor import rpm_window  # noqa: PLC0415

    lo, _ = rpm_window(table, v, *AIR)
    return max(table.torque_nm(lo + (no_load_rpm - lo) * k / steps, v, *AIR) for k in range(steps + 1))


def _driving(table, rpm: float, v: float) -> float:
    """The torque at `rpm`; minus infinity where the table holds none (past zero thrust: the propeller windmills)."""
    try:
        return table.torque_nm(rpm, v, *AIR)
    except ValueError:
        return -math.inf


STEPS: tuple[tuple[float, float, float, float], ...] = (  # propeller (m), airspeed, rpm just past a downward step
    (0.3, 0.15, 10.0, 2676.0), (0.254, 0.127, 15.0, 4603.0))


@pytest.mark.parametrize("d, p, v, rpm", STEPS)
def test_the_bound_is_the_most_torque_up_to_the_no_load_speed_not_the_torque_at_it(d, p, v, rpm) -> None:
    """T2: these two catalogue propellers' tables step down as the rpm rises (found 2026-12-30, at the airspeed and
    rpm given, where the propeller still turns but barely drives); the bound at an airspeed is the greatest torque over
    the speeds of rotation up to the no-load speed, not the torque at it."""
    from src.tools.propulsion.torque_bound import most_torque_nm  # noqa: PLC0415

    table = propeller_table(d, p)
    swept = max(_driving(table, rpm - 400.0 + 400.0 * k / 2000, v) for k in range(2001))
    assert most_torque_nm(table, rpm, v, AIR[0]) >= swept


def test_a_no_load_speed_past_the_table_gives_no_bound_and_says_where() -> None:
    """T1: the table's top is under the no-load speed: the torque there is not known, so there is no bound (the kit then
    says not checked), and the note says why, with both speeds."""
    from src.tools.propulsion.propulsor import rpm_window  # noqa: PLC0415

    table = propeller_table(*G1_PROP)
    no_load = 1.1 * rpm_window(table, 0.0, *AIR)[1]
    found = torque_bound(table, no_load, 25.0, AIR[0])
    assert found.torque_nm is None
    assert len(found.notes) == 1 and "runs past the propeller's table" in found.notes[0]
    assert f"{no_load:.0f} rpm" in found.notes[0]


def test_the_bound_is_the_most_torque_anywhere_from_rest_to_the_dive_speed() -> None:
    """The bound is exact over the whole region, not sampled over airspeed: no point of a dense grid of airspeeds and
    rpms up to the no-load speed holds more (g1's 10 x 10 in, and the two tables with steps)."""
    for prop, no_load in ((G1_PROP, 15100.0), ((0.3, 0.15), 9000.0), ((0.254, 0.127), 12000.0)):
        table = propeller_table(*prop)
        found = torque_bound(table, no_load, 25.2, AIR[0]).torque_nm
        dense = max(_driving(table, 2000.0 + (no_load - 2000.0) * a / 120, 25.2 * b / 60)
                    for a in range(121) for b in range(61))
        assert found >= dense * (1.0 - 1e-12)


def test_the_record_says_what_the_bound_is_and_is_not() -> None:
    """T3, T4: the driving torque only, kv as catalogued."""
    said = PropulsionMatch.model_fields["cruise_torque_bound_nm"].description
    assert "driving torque" in said and "windmilling" in said and "kv as the catalogue gives it" in said
    assert "cruise_no_load_rpm" in PropulsionMatch.model_fields


def test_the_gyroscopic_moment_turns_at_the_no_load_speed() -> None:
    """T6: the propeller's spin in the gyro term is the bound's own speed, the motor's no-load speed."""
    from tests.test_nose_motor_bound import g1_bound as _  # noqa: F401,PLC0415
    from src.tools.aero_cad import components  # noqa: PLC0415
    from src.tools.fabrication.nose_loads import PROPELLER_SHARE, YAW_RATE_RAD_S  # noqa: PLC0415
    from tests.cad_helpers import _fitted_layout  # noqa: PLC0415
    from tests.pod_fixtures import closed_design  # noqa: PLC0415
    from tests.test_nose_motor_bound import with_its_bound  # noqa: PLC0415

    sizing, bom = closed_design("g1")
    sizing = with_its_bound(sizing, bom)
    layout = _fitted_layout(sizing, bom)
    motor = components.cruise_motor(bom, layout)
    loads = motor_loads(sizing, layout, (motor,))
    spin = sizing.propulsion_match.cruise_no_load_rpm * 2.0 * math.pi / 60.0
    inertia = PROPELLER_SHARE * motor.mass_kg * layout.propeller.diameter_m ** 2 / 12.0
    assert loads.gyro_nm == pytest.approx(inertia * spin * YAW_RATE_RAD_S, rel=1e-12)


def test_without_a_bound_the_rows_that_use_the_motor_s_moments_are_not_checked_and_named(g1_kit) -> None:
    """T5: the saved g1 has no bound; no row that the torque or the gyro moment loads is printed as passed, and the
    nose's not-checked words name each one."""
    names = {c.name for c in g1_kit.nose.checks}
    assert "the motor's screws against its box" not in names
    note = next(n for n in g1_kit.notes if "Not checked:" in n and "firewall" in n)
    assert "the motor's screws against its box" in note.split("Not checked:")[1]
