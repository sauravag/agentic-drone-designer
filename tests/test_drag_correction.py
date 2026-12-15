"""The cd0 drag-area correction override: inert by default, booked as area / S_wing, validated, never an LLM knob."""

import typing

import pytest

from src.agent.agent_schemas import Knob
from src.schemas.changes import KnobChanges
from src.schemas.knobs import CD0_CORRECTION_KEY, cd0_buildup
from src.tools.sizing.mission_solver import size_aircraft
from tests.reference_designs import G1_ELECTRIC_FW

CORRECTION_M2: float = 0.01


def test_default_correction_leaves_sizing_identical() -> None:
    base = size_aircraft(G1_ELECTRIC_FW, {})
    zero = size_aircraft(G1_ELECTRIC_FW, {CD0_CORRECTION_KEY: 0.0})
    assert base.model_dump() == zero.model_dump()


def test_correction_adds_area_over_wing_area() -> None:
    base = size_aircraft(G1_ELECTRIC_FW, {})
    overrides = {CD0_CORRECTION_KEY: CORRECTION_M2}
    corrected = size_aircraft(G1_ELECTRIC_FW, overrides)
    assert corrected.cd0 == pytest.approx(cd0_buildup(corrected, overrides) + CORRECTION_M2 / corrected.wing_area_m2)
    assert corrected.cd0 > base.cd0 - 1e-12
    assert corrected.mtow_kg > base.mtow_kg


def test_correction_override_is_validated() -> None:
    with pytest.raises(ValueError):
        size_aircraft(G1_ELECTRIC_FW, {CD0_CORRECTION_KEY: 9.0})


def test_correction_is_not_an_llm_knob() -> None:
    assert CD0_CORRECTION_KEY not in typing.get_args(Knob)
    assert CD0_CORRECTION_KEY not in KnobChanges.model_fields
