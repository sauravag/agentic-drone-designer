"""The order of assembly says when the nose's motor is screwed on as the build sheet's nose words do (rb-faults,
2026-12-29): from behind MB-F, before the cowl goes on. The nose wheel's leg stands behind the firewall."""

import pytest

pytest.importorskip("build123d")


def _order(kit) -> str:
    return next(n for n in kit.notes if n.startswith("Order of assembly of the wing joint:"))


def test_the_motor_step_agrees_with_the_nose_words(g1_kit):
    order = _order(g1_kit)
    assert "screw the motor on MB-F from behind with its hexagon head screws, before the cowl goes on" in order
    assert "before the nose wheel's leg goes on the firewall" not in order
    assert any("Screw the motor on before the cowl goes on" in n for n in g1_kit.notes)
