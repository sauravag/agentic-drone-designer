"""A V-tail pusher has no wheels (user decision 2026-12-26: "No wheels"; Task 13g). Its propeller, at the end of the
tail boom, must clear the ground at take-off, which needs landing gear so tall that the aircraft tips over. So the
layout may not take off from a runway: it is launched by hand or vertically, and every picker says so."""
from typing import Any, Final

import pytest
from pydantic import ValidationError

from src.agent.agent_schemas import RequirementsDraft
from src.agent.parsing import _airframe_fields
from src.api.errors import ApiError
from src.api.run_service import RunRequest, build_spec
from src.schemas.requirements import OperationalRequirements, broken_rules
from src.tools.sizing.topology import launch_note, resolved_launch_method, select_airframe
from src.ui.examples import EXAMPLE_MISSIONS
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.field_help import FIELD_HELP
from src.ui.presenters import form_defaults

VTAIL: Final[str] = "single_boom_vtail_pusher"
TRACTOR: Final[str] = "pod_boom_tractor"
REFUSED: Final[str] = "cannot take off from a runway"
SHEET: Final[dict[str, Any]] = form_defaults(G1_ELECTRIC_FW)
SHEET_WORDS: Final[str] = (
    "Launch: a Single-boom V-tail pusher cannot take off from a runway: its propeller, at the end of the tail boom, "
    "would need wheels so tall to clear the ground that it would tip over; choose hand launch, quadplane as the "
    "Airframe, or Pod-and-boom tractor for a runway take-off")


def _with(**changes: object) -> OperationalRequirements:
    return OperationalRequirements(**{**G1_ELECTRIC_FW.model_dump(), **changes})


# (topology, launch, runway): a stated runway launch, which a V-tail pusher is refused
STATED_RUNWAY: Final[list[tuple[str, str, bool]]] = [("fixed_wing", "runway", True), ("auto", "runway", True)]
# ... and auto with a runway: a tractor takes off from it, a V-tail pusher is thrown (the ruling of fix round 1)
AUTO_WITH_A_RUNWAY: Final[list[tuple[str, str, bool]]] = [("auto", "auto", True), ("fixed_wing", "auto", True)]
RUNWAY_TAKE_OFFS: Final[list[tuple[str, str, bool]]] = [*STATED_RUNWAY, *AUTO_WITH_A_RUNWAY]


@pytest.mark.parametrize("topology, launch, runway", STATED_RUNWAY)
def test_a_vtail_pusher_is_refused_a_runway_take_off(topology: str, launch: str, runway: bool) -> None:
    with pytest.raises(ValidationError, match=REFUSED):
        _with(airframe_layout=VTAIL, airframe_topology=topology, launch_method=launch, runway_available=runway)


@pytest.mark.parametrize("topology, launch, runway", AUTO_WITH_A_RUNWAY)
def test_auto_launches_a_vtail_pusher_by_hand_even_beside_a_runway(topology: str, launch: str, runway: bool) -> None:
    req = _with(airframe_layout=VTAIL, airframe_topology=topology, launch_method=launch, runway_available=runway)
    assert resolved_launch_method(req) == "hand" and select_airframe(req) == "fixed_wing"
    note = launch_note(req)
    assert note is not None and "hand launch" in note
    assert "too heavy to throw, choose VTOL or the tractor layout" in note


def test_only_auto_on_a_vtail_pusher_gets_the_note() -> None:
    assert launch_note(G1_ELECTRIC_FW) is None  # the tractor takes off from its runway
    assert launch_note(_with(airframe_layout=VTAIL, launch_method="hand", runway_available=False)) is None
    assert launch_note(_with(airframe_layout=VTAIL, runway_available=False)) is None  # a vertical quadplane
    assert resolved_launch_method(_with(airframe_layout=VTAIL, runway_available=False)) == "vertical"


@pytest.mark.parametrize("topology, launch, runway", RUNWAY_TAKE_OFFS)
def test_the_tractor_still_takes_off_from_a_runway(topology: str, launch: str, runway: bool) -> None:
    assert _with(airframe_layout=TRACTOR, airframe_topology=topology, launch_method=launch,
                 runway_available=runway).airframe_layout == TRACTOR


@pytest.mark.parametrize("changes", [
    {"launch_method": "hand", "runway_available": False},
    {"launch_method": "hand", "runway_available": True},  # a runway nearby does not matter to a thrown aircraft
    {"airframe_topology": "quadplane_vtol", "runway_available": True},
    {"runway_available": False},  # auto without a runway: a vertical quadplane
])
def test_a_vtail_pusher_launched_by_hand_or_vertically_is_accepted(changes: dict[str, object]) -> None:
    assert _with(airframe_layout=VTAIL, **changes).airframe_layout == VTAIL


def test_the_refusal_says_why_and_what_to_choose() -> None:
    values = {**G1_ELECTRIC_FW.model_dump(), "airframe_layout": VTAIL, "launch_method": "runway"}
    message, = [m for m in broken_rules(values) if REFUSED in m]
    assert "tip over" in message and "launch_method='hand'" in message
    assert "quadplane" in message and TRACTOR in message


def test_a_runway_launch_without_a_runway_is_one_refusal_not_two() -> None:
    """A fixed-wing with no runway and no hand launch is the launch rule's: the pusher's is not said on top."""
    values = {**G1_ELECTRIC_FW.model_dump(), "airframe_layout": VTAIL, "airframe_topology": "fixed_wing",
              "runway_available": False}
    assert [m for m in broken_rules(values) if REFUSED in m] == []


def test_the_web_puts_it_on_the_launch_in_the_sheets_words() -> None:
    with pytest.raises(ApiError) as refused:
        on_a_runway = {**SHEET, "airframe_layout": VTAIL, "launch_method": "runway"}
        build_spec(RunRequest(requirements=on_a_runway, depth="quick"), False, False)
    assert list(refused.value.field_errors) == [SHEET_WORDS]


def test_no_example_is_a_vtail_pusher_on_wheels() -> None:
    for name, req in EXAMPLE_MISSIONS.items():
        assert not (req.airframe_layout == VTAIL and resolved_launch_method(req) == "runway"), name


def test_the_form_help_says_a_vtail_pusher_never_takes_off_from_a_runway() -> None:
    assert "never from a runway" in FIELD_HELP["airframe_layout"]
    assert "V-tail pusher" in FIELD_HELP["launch_method"]


def test_the_parser_throws_a_vtail_pusher_that_need_not_take_off_vertically() -> None:
    """Without a runway stated and VTOL not wanted, a tractor is assumed to take off from a runway; a V-tail pusher
    is assumed hand-launched, and the note says why."""
    notes: list[str] = []
    draft = RequirementsDraft(mission_name="V", airframe_layout=VTAIL, vtol_required=False)
    fields = _airframe_fields(draft, notes)
    assert fields["launch_method"] == "hand" and fields["runway_available"] is False
    assert any("hand launch" in note and "runway" in note for note in notes)
    assert _with(**fields).airframe_layout == VTAIL


def test_the_parser_refuses_a_vtail_pusher_the_user_puts_on_a_runway() -> None:
    draft = RequirementsDraft(mission_name="V", airframe_layout=VTAIL, launch_method="runway")
    with pytest.raises(ValidationError, match=REFUSED):
        _with(**_airframe_fields(draft, []))


def test_the_parser_is_told_a_vtail_pusher_never_takes_off_from_a_runway() -> None:
    from src.agent.prompts import PARSER_SYSTEM

    layout = RequirementsDraft.model_fields["airframe_layout"].description or ""
    assert "never from a runway" in layout and "never from a runway" in PARSER_SYSTEM


def test_the_run_says_the_auto_launch_was_planned_as_a_hand_launch() -> None:
    from src import pipeline

    auto = _with(airframe_layout=VTAIL)  # auto, with a runway
    assert launch_note(auto) in pipeline.launch_warnings(auto)
    assert pipeline.launch_warnings(G1_ELECTRIC_FW) == ()
