"""The cd0 drag-area correction override: inert by default, booked as area / S_wing, validated, never an LLM knob."""

import dataclasses
import typing

import pytest

from src.agent.agent_schemas import Knob
from src.schemas.changes import KnobChanges
from src.schemas.knobs import CD0_CORRECTION_KEY, cd0_buildup
from src.tools.sizing import mission_solver
from src.tools.sizing.mission_solver import size_aircraft
from tests.reference_designs import G1_ELECTRIC_FW

CORRECTION_M2: float = 0.01


def test_default_correction_leaves_sizing_identical() -> None:
    base = size_aircraft(G1_ELECTRIC_FW, {})
    zero = size_aircraft(G1_ELECTRIC_FW, {CD0_CORRECTION_KEY: 0.0})
    assert base.model_dump() == zero.model_dump()


def test_aero_state_adds_correction_over_wing_area_at_fixed_mtow(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[float, mission_solver._Design]] = []
    real = mission_solver._aero_state

    def spy(mtow: float, design: mission_solver._Design):  # records the last design sizing evaluated
        seen.append((mtow, design))
        return real(mtow, design)

    monkeypatch.setattr(mission_solver, "_aero_state", spy)
    size_aircraft(G1_ELECTRIC_FW, {})
    mtow, design = seen[-1]
    without = real(mtow, design)[0]
    booked = dataclasses.replace(design, params={**design.params, CD0_CORRECTION_KEY: CORRECTION_M2})
    with_correction = real(mtow, booked)[0]
    assert with_correction.geom.wing_area_m2 == pytest.approx(without.geom.wing_area_m2)
    assert with_correction.cd0 - without.cd0 == pytest.approx(CORRECTION_M2 / without.geom.wing_area_m2)


def test_correction_raises_mtow() -> None:
    base = size_aircraft(G1_ELECTRIC_FW, {})
    corrected = size_aircraft(G1_ELECTRIC_FW, {CD0_CORRECTION_KEY: CORRECTION_M2})
    assert corrected.mtow_kg > base.mtow_kg
    assert corrected.cd0 > base.cd0


def test_correction_override_is_validated() -> None:
    with pytest.raises(ValueError):
        size_aircraft(G1_ELECTRIC_FW, {CD0_CORRECTION_KEY: 9.0})


def test_correction_is_not_an_llm_knob() -> None:
    assert CD0_CORRECTION_KEY not in typing.get_args(Knob)
    assert CD0_CORRECTION_KEY not in KnobChanges.model_fields


@pytest.mark.parametrize("value", [0.0, 5.0])
def test_correction_bounds_accept_edges(value: float) -> None:
    mission_solver._validate_overrides({CD0_CORRECTION_KEY: value})


@pytest.mark.parametrize("value", [-0.01, 5.01])
def test_correction_bounds_reject_outside(value: float) -> None:
    with pytest.raises(ValueError):
        mission_solver._validate_overrides({CD0_CORRECTION_KEY: value})
