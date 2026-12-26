"""A motor on the tail boom's end loads the boom (Task 13g, fix round 1). No flat, wheeled pod carries a pusher, but the
foam pod (feat/foam-pod) carries the hand-launched V-tail pusher on its boom and reads `boom_loads.boom_cases` and
`boom_flutter.flexible_boom`: the motor's thrust, torque and turning, and the wires that run to it, must stay in them.
The inputs are g1's packed flat kit with its propeller made a pusher's (a synthetic pusher on a real boom)."""

import dataclasses
from typing import Any

import pytest

pytest.importorskip("build123d")

from src.tools.aero_cad import components  # noqa: E402
from src.tools.fabrication import boom_end, boom_loads, nose_loads  # noqa: E402
from src.tools.fabrication.boom_loads import TAIL  # noqa: E402
from src.tools.structures import boom_flutter  # noqa: E402
from tests.pod_fixtures import S  # noqa: E402
from tests.test_nose_mount import packed  # noqa: E402


def _as_pusher(layout: Any) -> Any:
    return dataclasses.replace(layout, propeller=dataclasses.replace(layout.propeller, is_pusher=True))


def _tail_case(layout: Any) -> boom_loads.BoomCase:
    p = packed("g1")
    at, _ = boom_end.hold_of(p.kit, p.layout, S)
    assert at is not None
    cases = boom_loads.boom_cases(p.sizing, layout, p.result.components, p.result.mass_items, at.cone_m, S)
    return next(case for case in cases if case.name == TAIL)


def test_a_motor_on_the_booms_end_pushes_twists_and_turns_it() -> None:
    p = packed("g1")
    layout = components.with_bom_propeller(p.layout, p.bom)
    tractor, pusher = _tail_case(layout), _tail_case(_as_pusher(layout))
    motor = nose_loads.motor_loads(p.sizing, layout, p.result.components)  # the same rule, as if in the nose
    assert motor is not None and motor.thrust_n > 0.0
    assert tractor.along_n == 0.0 and pusher.along_n == pytest.approx(motor.thrust_n)
    assert pusher.torque_nm == pytest.approx(tractor.torque_nm + motor.torque_nm)
    assert pusher.moment_nm - tractor.moment_nm > motor.gyro_nm  # its turning, and the wires' weight on top
    assert pusher.push_n > tractor.push_n  # the wires behind the mount


def test_the_wires_to_a_motor_on_the_booms_end_are_carried_behind_the_mount() -> None:
    p = packed("g1")
    boom = p.layout.tail_boom
    at = boom.x_start_m
    plain = boom_loads.carried_behind((), p.layout, at)
    wired = boom_loads.carried_behind((), _as_pusher(p.layout), at)
    assert len(wired) == len(plain) + 1
    (extra,) = [item for item in wired if item not in plain]
    assert extra == pytest.approx((boom_loads.WIRES_KG_M * boom.length_m, 0.5 * (boom.x_start_m + boom.x_end_m)))


def test_the_flutter_estimate_swings_the_wires_with_the_boom() -> None:
    p = packed("g1")
    at, _ = boom_end.hold_of(p.kit, p.layout, S)
    assert at is not None
    plain = boom_flutter.flexible_boom(p.layout, at.tube, p.kit.boom.stiffness, S)
    wired = boom_flutter.flexible_boom(_as_pusher(p.layout), at.tube, p.kit.boom.stiffness, S)
    assert wired.kg_m > plain.kg_m
    assert wired.kg_m - plain.kg_m == pytest.approx(boom_loads.WIRES_KG_M)
